"""
AnatoPose 3D - Blender 5.3 Smooth Lean-Calibrated & Layered BVH Muscle Pipeline (v15.0)

Upgrades `z-anatomy-muscles-rigged.glb` from `skeleton.glb`, `z-anatomy-joints.glb`, and `z-anatomy-muscles.glb`:
  1. Cleanly trims distal finger tendons (`bisect_plane` + hole fill + carpal taper — zero crumpled wrist wads).
  2. Applies Volume-Preserving Taubin Fairing (`taubin_smooth_mesh`) to remove Z-Anatomy high-frequency scan wrinkles.
  3. Calibrates a slimmer, crisp Standard Art-Reference baseline (`sculpt_slimmer_basis`) that keeps clavicles,
     acromion, epicondyles, and forearm landmarks readable, with strict Layer-0 Bone + Capsule BVH clamping.
  4. Replaces discontinuous local pushes with a C^2 Diffusive Delta Field (`smooth_delta_field`) and sequential
     Layer 0 (Bones+Capsules) -> Layer 1 -> Layer 2 -> Layer 3 BVH resolution.
  5. Orthogonalizes Forearm Pronation (`SK_Pronate90`, `SK_Pronate160`) from pure Elbow Flexion (`SK_Elbow120`
     at `twist=0.0`), eliminating Radius-Ulna split gaps and WebGL LBS candy-wrapper collapse across all twists.
  6. Bakes `SK_RestClean`, `SK_Abduct90`, `SK_Abduct140`, `SK_FlexInRot`, `SK_Elbow120`, `SK_Pronate90`,
     `SK_Pronate160`, `SK_Female`, `SK_Male`, `SK_Lean`, and `SK_Muscular` Morph Targets.
"""

import os
import re
import math
import json
import bpy
import bmesh
from mathutils import Vector, Matrix, Quaternion, Euler
from mathutils.bvhtree import BVHTree

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')
JOINTS_GLB = os.path.join(ROOT_DIR, 'z-anatomy-joints.glb')
MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
CONFIG_JS = os.path.join(ROOT_DIR, 'medicalMuscleConfig.js')
OUT_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles-rigged.glb')

PIVOTS_M = {
    'ribcage': [0.0, 1.132, -0.013],
    'clavicle_l': [0.016, 1.391, 0.034],
    'clavicle_r': [-0.016, 1.391, 0.034],
    'scapula_l': [0.160, 1.380, -0.022],
    'scapula_r': [-0.160, 1.380, -0.022],
    'humerus_l': [0.160, 1.380, -0.022],
    'humerus_r': [-0.160, 1.380, -0.022],
    'ulna_l': [0.214, 1.104, -0.038],
    'ulna_r': [-0.214, 1.104, -0.038],
    'radius_l': [0.240, 1.092, -0.025],
    'radius_r': [-0.240, 1.092, -0.025],
    'hand_l': [0.264, 0.858, 0.0135],
    'hand_r': [-0.264, 0.858, 0.0135],
}

TAILS_M = {
    'ribcage': [0.0, 1.430, -0.013],
    'clavicle_l': [0.155, 1.400, -0.015],
    'clavicle_r': [-0.155, 1.400, -0.015],
    'scapula_l': [0.075, 1.240, -0.095],
    'scapula_r': [-0.075, 1.240, -0.095],
    'humerus_l': [0.214, 1.104, -0.038],
    'humerus_r': [-0.214, 1.104, -0.038],
    'ulna_l': [0.245, 0.858, 0.011],
    'ulna_r': [-0.245, 0.858, 0.011],
    'radius_l': [0.283, 0.858, 0.016],
    'radius_r': [-0.283, 0.858, 0.016],
    'hand_l': [0.275, 0.770, 0.042],
    'hand_r': [-0.275, 0.770, 0.042],
}

ROTATOR_KEYS = {'supraspinatus', 'infraspinatus', 'subscapularis', 'teres_minor'}
DELTOID_KEYS = {'deltoid_clavicular', 'deltoid_acromial', 'deltoid_spinal'}
PEC_MAJOR_KEYS = {'pectoralis_major_clavicular', 'pectoralis_major_sternocostal', 'pectoralis_major_abdominal'}


def get_muscle_layer(tmpl):
    k = tmpl['key']
    if k in DELTOID_KEYS or k in PEC_MAJOR_KEYS:
        return 3
    if tmpl['layer'] == 'deep':
        return 1
    return 2


def gltf_to_blender(v):
    return Vector((v[0], -v[2], v[1]))


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def smoothstep(x, edge0, edge1):
    if abs(edge1 - edge0) < 1e-8:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def parse_muscle_config(js_path):
    with open(js_path, 'r', encoding='utf-8') as f:
        src = f.read()
    m = re.search(r'export const PHASE1_MUSCLE_TEMPLATES\s*=\s*(\[.*?\]);', src, re.DOTALL)
    if not m:
        raise RuntimeError('Failed to locate PHASE1_MUSCLE_TEMPLATES in medicalMuscleConfig.js')
    body = m.group(1)
    lines = []
    for line in body.splitlines():
        line = re.sub(r'//.*$', '', line)
        if line.strip():
            lines.append(line)
    clean = '\n'.join(lines)
    clean = re.sub(r"([\{,\s])([a-zA-Z_][a-zA-Z0-9_]*)\s*:", r'\1"\2":', clean)
    clean = clean.replace("'", '"')
    clean = re.sub(r",\s*([\]\}])", r"\1", clean)
    return json.loads(clean)


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def bake_object_world_scale(obj, scale_factor=1.0):
    mw = Matrix.Scale(scale_factor, 4) @ obj.matrix_world
    det = mw.determinant()
    me = obj.data
    me.transform(mw)
    if det < 0:
        bm = bmesh.new()
        bm.from_mesh(me)
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        bm.free()
    obj.parent = None
    obj.matrix_world = Matrix.Identity(4)
    me.update()


def clean_mesh_geometry(obj):
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=0.00025)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_smooth()


def join_objects(objs, name):
    if not objs:
        return None
    dups = []
    for src in objs:
        d = src.copy()
        d.data = src.data.copy()
        bpy.context.collection.objects.link(d)
        dups.append(d)
    bpy.ops.object.select_all(action='DESELECT')
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = dups[0]
    if len(dups) > 1:
        bpy.ops.object.join()
    joined = bpy.context.view_layer.objects.active
    joined.name = name
    return joined


def trim_forearm_finger_tendons(obj, carpals_collider):
    """
    Cleanly bisect over-long distal finger tendons at wrist level (`z = 0.822m`), cap boundary holes,
    and smoothly shrinkwrap distal carpal insertion stumps onto carpals (zero crumpled polygon wads!).
    """
    me = obj.data
    cutoff_z = 0.822
    bm = bmesh.new()
    bm.from_mesh(me)
    has_below = any(v.co.z < cutoff_z - 0.003 for v in bm.verts)
    if has_below:
        geom = list(bm.verts) + list(bm.edges) + list(bm.faces)
        bmesh.ops.bisect_plane(
            bm,
            geom=geom,
            plane_co=Vector((0.0, 0.0, cutoff_z)),
            plane_no=Vector((0.0, 0.0, 1.0)),
            dist=0.0001,
            clear_inner=False,
            clear_outer=False,
        )
        bm.verts.ensure_lookup_table()
        del_verts = [v for v in bm.verts if v.co.z < cutoff_z - 1e-5]
        if del_verts:
            bmesh.ops.delete(bm, geom=del_verts, context='VERTS')
        bm.edges.ensure_lookup_table()
        b_edges = [e for e in bm.edges if e.is_boundary]
        if b_edges:
            bmesh.ops.holes_fill(bm, edges=b_edges, sides=0)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(me)
        me.update()
    bm.free()

    if carpals_collider is not None:
        vg = obj.vertex_groups.new(name='_wrist_wrap')
        vg_name = vg.name
        for v in me.vertices:
            if v.co.z < 0.860:
                w = smoothstep(0.860 - v.co.z, 0.0, 0.038)
                if w > 1e-3:
                    vg.add([v.index], w * 0.72, 'REPLACE')
        sw = obj.modifiers.new(name='WristSnap', type='SHRINKWRAP')
        sw.target = carpals_collider
        sw.wrap_method = 'NEAREST_SURFACEPOINT'
        sw.wrap_mode = 'OUTSIDE_SURFACE'
        sw.offset = 0.0014
        sw.vertex_group = vg_name
        bpy.ops.object.select_all(action='DESELECT')
        obj.select_set(True)
        bpy.context.view_layer.objects.active = obj
        bpy.ops.object.modifier_apply(modifier=sw.name)
        vg_stale = obj.vertex_groups.get(vg_name)
        if vg_stale is not None:
            obj.vertex_groups.remove(vg_stale)

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_smooth()


def taubin_smooth_mesh(obj, tmpl, side, iterations=6):
    """Volume-preserving Taubin smooth (+0.52 / -0.48) removing raw scan lumps while pinning tendon anchors."""
    me = obj.data
    n = len(me.vertices)
    if n < 8:
        return
    sign = 1.0 if side == 'left' else -1.0
    p_orig = gltf_to_blender([sign * tmpl['originM'][0], tmpl['originM'][1], tmpl['originM'][2]])
    p_ins = gltf_to_blender([sign * tmpl['insertM'][0], tmpl['insertM'][1], tmpl['insertM'][2]])
    v_axis = (p_ins - p_orig)
    v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()

    proj = [(v.co - p_orig).dot(v_axis) for v in me.vertices]
    p_min, p_max = min(proj), max(proj)
    span = max(0.01, p_max - p_min)
    pin_w = []
    for p in proj:
        t = clamp((p - p_min) / span, 0.0, 1.0)
        pin_w.append(smoothstep(t, 0.02, 0.14) * (1.0 - smoothstep(t, 0.86, 0.98)))

    nbrs = [[] for _ in range(n)]
    for e in me.edges:
        a, b = e.vertices[0], e.vertices[1]
        nbrs[a].append(b)
        nbrs[b].append(a)

    coords = [v.co.copy() for v in me.vertices]
    for _ in range(iterations):
        for factor in (0.52, -0.48):
            nxt = list(coords)
            for i in range(n):
                nb = nbrs[i]
                w = pin_w[i]
                if not nb or w < 1e-4:
                    continue
                avg = sum((coords[j] for j in nb), Vector()) / len(nb)
                nxt[i] = coords[i] + (avg - coords[i]) * (factor * w)
            coords = nxt

    for i, v in enumerate(me.vertices):
        v.co = coords[i]
    me.update()
    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()


def compute_fiber_params_and_uv_colors(obj, tmpl, side):
    sign = 1.0 if side == 'left' else -1.0
    p_orig = gltf_to_blender([sign * tmpl['originM'][0], tmpl['originM'][1], tmpl['originM'][2]])
    p_ins = gltf_to_blender([sign * tmpl['insertM'][0], tmpl['insertM'][1], tmpl['insertM'][2]])
    v_axis = (p_ins - p_orig)
    v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()

    me = obj.data
    verts = me.vertices
    n_verts = len(verts)
    if n_verts == 0:
        return []

    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.01, p_max - p_min)
    t_vals = [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]

    is_fan = bool(tmpl.get('isFan', False))
    ref_up = Vector((0, 1, 0)) if abs(v_axis.y) < 0.85 else Vector((1, 0, 0))
    perp_a = v_axis.cross(ref_up).normalized()
    perp_b = v_axis.cross(perp_a).normalized()

    if 'fanNormalM' in tmpl:
        fn = gltf_to_blender([sign * tmpl['fanNormalM'][0], tmpl['fanNormalM'][1], tmpl['fanNormalM'][2]]).normalized()
    else:
        fn = Vector((0, -1, 0)) if tmpl['region'] == 'chest' else Vector((sign, 0, 0))
    fan_spread = fn.cross(v_axis)
    fan_spread = perp_a.copy() if fan_spread.length < 1e-4 else fan_spread.normalized()

    ins_pts = [v.co for i, v in enumerate(verts) if t_vals[i] > 0.86]
    anchor_ins = (sum(ins_pts, Vector()) / len(ins_pts)) if ins_pts else p_ins.copy()
    orig_pts = [v.co for i, v in enumerate(verts) if t_vals[i] < 0.14]
    anchor_orig = (sum(orig_pts, Vector()) / len(orig_pts)) if orig_pts else p_orig.copy()
    chord_len = max(0.015, (anchor_ins - anchor_orig).length)

    u_vals = [0.0] * n_verts
    if is_fan:
        apex_ext = chord_len * (0.34 if tmpl['region'] == 'chest' else 0.48)
        apex = anchor_ins + v_axis * apex_ext
        th_arr = [0.0] * n_verts
        th_min, th_max = 1e9, -1e9
        for i, v in enumerate(verts):
            r = v.co - apex
            d_fwd = max(0.01, -r.dot(v_axis))
            th = math.atan2(r.dot(fan_spread), d_fwd)
            th_arr[i] = th
            if th < th_min:
                th_min = th
            if th > th_max:
                th_max = th
        th_span = max(0.08, th_max - th_min)
        scale_u = 1.55 if tmpl['region'] == 'chest' else 0.72
        for i in range(n_verts):
            u_vals[i] = clamp((th_arr[i] - th_min) / th_span, 0.0, 1.0) * scale_u
    else:
        for i, v in enumerate(verts):
            c = p_orig + v_axis * proj[i]
            r = v.co - c
            u_vals[i] = math.atan2(r.dot(perp_b), r.dot(perp_a)) / (math.pi * 2.0) + 0.5

    while len(me.uv_layers) > 0:
        me.uv_layers.remove(me.uv_layers[0])
    uv_layer = me.uv_layers.new(name='UVMap')
    for poly in me.polygons:
        for loop_idx in poly.loop_indices:
            vi = me.loops[loop_idx].vertex_index
            uv_layer.data[loop_idx].uv = (u_vals[vi], t_vals[vi])

    while len(me.color_attributes) > 0:
        me.color_attributes.remove(me.color_attributes[0])
    col_attr = me.color_attributes.new(name='Col', type='FLOAT_COLOR', domain='POINT')
    c_belly = (0.820, 0.361, 0.329, 1.0)
    c_tendon = (0.957, 0.922, 0.886, 1.0)
    orig_band = tmpl.get('origTendonBand', 0.08 if tmpl['key'] == 'pectoralis_major_abdominal' else 0.13)
    ins_band = tmpl.get('insTendonBand', 0.14)
    for i in range(n_verts):
        tf = clamp(t_vals[i] + 0.022 * math.sin(u_vals[i] * math.pi * 48.0), 0.0, 1.0)
        blend = 1.0
        if tf < orig_band:
            blend = smoothstep(tf, 0.0, orig_band)
        elif tf > 1.0 - ins_band:
            blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)
        col_attr.data[i].color = (
            c_tendon[0] + (c_belly[0] - c_tendon[0]) * blend,
            c_tendon[1] + (c_belly[1] - c_tendon[1]) * blend,
            c_tendon[2] + (c_belly[2] - c_tendon[2]) * blend,
            1.0
        )

    me.update()
    return t_vals


def bone_name_for_role(role, side):
    if role == 'ribcage':
        return 'Ribcage'
    suf = '_L' if side == 'left' else '_R'
    return {
        'clavicle': 'Clavicle' + suf,
        'scapula': 'Scapula' + suf,
        'humerus': 'Humerus' + suf,
        'ulna': 'Ulna' + suf,
        'radius': 'Radius' + suf,
        'hand': 'Hand' + suf,
    }[role]


def _link_joint_band_weight(verts, pivot_m, axis_dir_gltf, band_m):
    p_j = gltf_to_blender(pivot_m)
    axis = gltf_to_blender(axis_dir_gltf)
    axis = Vector((0, 0, -1)) if axis.length < 1e-4 else axis.normalized()
    hb = max(0.015, float(band_m))
    return [smoothstep((v.co - p_j).dot(axis), -hb, hb) for v in verts]


def _joint_axis_gltf(prev_role, cur_role, side, tmpl, sign):
    suf = '_l' if side == 'left' else '_r'
    if cur_role == 'humerus':
        p0, p1 = PIVOTS_M['humerus' + suf], TAILS_M['humerus' + suf]
        return [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]]
    if cur_role in ('ulna', 'radius') and prev_role == 'humerus':
        p0, p1 = PIVOTS_M[cur_role + suf], TAILS_M[cur_role + suf]
        return [p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]]
    o = [sign * tmpl['originM'][0], tmpl['originM'][1], tmpl['originM'][2]]
    ins = [sign * tmpl['insertM'][0], tmpl['insertM'][1], tmpl['insertM'][2]]
    return [ins[0] - o[0], ins[1] - o[1], ins[2] - o[2]]


def assign_smooth_bone_weights(obj, tmpl, side, t_vals):
    chain = tmpl['chain']
    chain_len = len(chain)
    bnames = [bone_name_for_role(link['role'], side) for link in chain]
    vgroups = {bn: obj.vertex_groups.new(name=bn) for bn in bnames}
    verts = obj.data.vertices
    sign = 1.0 if side == 'left' else -1.0

    def get_piv_m(link_idx):
        link = chain[link_idx]
        if 'jointPivotM' in link:
            jp = link['jointPivotM']
            return [sign * jp[0], jp[1], jp[2]]
        role = link['role']
        if role == 'ribcage':
            return PIVOTS_M['ribcage']
        return PIVOTS_M[role + ('_l' if side == 'left' else '_r')]

    use_joint_plane_1 = (chain_len >= 2 and 'jointPivotM' in chain[1])
    if use_joint_plane_1:
        axis1 = _joint_axis_gltf(chain[0]['role'], chain[1]['role'], side, tmpl, sign)
        w_b1_plane = _link_joint_band_weight(verts, get_piv_m(1), axis1, chain[1].get('bandM', 0.036))

    use_joint_plane_2 = (chain_len >= 3 and tmpl['region'] != 'forearm' and 'jointPivotM' in chain[2])
    if use_joint_plane_2:
        axis2 = _joint_axis_gltf(chain[1]['role'], chain[2]['role'], side, tmpl, sign)
        w_b2_plane = _link_joint_band_weight(verts, get_piv_m(2), axis2, chain[2].get('bandM', 0.034))

    if tmpl['key'].startswith('deltoid_'):
        t0, t1 = 0.08, 0.68
    elif tmpl['key'] in ROTATOR_KEYS:
        t0, t1 = 0.34, 0.90
    elif tmpl['key'] == 'teres_major':
        t0, t1 = 0.32, 0.86
    else:
        t0 = chain[1].get('transitionStart', 0.45 if tmpl['region'] == 'chest' else 0.14) if chain_len >= 2 else 0.0
        t1 = chain[1].get('transitionEnd', 0.94 if tmpl['region'] == 'chest' else 0.78) if chain_len >= 2 else 1.0

    for i, t in enumerate(t_vals):
        if chain_len == 1:
            vgroups[bnames[0]].add([i], 1.0, 'REPLACE')
        elif chain_len == 2:
            w1 = w_b1_plane[i] if use_joint_plane_1 else smoothstep(t, t0, t1)
            w0 = 1.0 - w1
            if w0 > 1e-4:
                vgroups[bnames[0]].add([i], w0, 'REPLACE')
            if w1 > 1e-4:
                vgroups[bnames[1]].add([i], w1, 'REPLACE')
        elif chain_len == 3:
            p1 = w_b1_plane[i] if use_joint_plane_1 else smoothstep(t, chain[1].get('transitionStart', 0.08), chain[1].get('transitionEnd', 0.30))
            if tmpl['region'] == 'forearm':
                p2 = smoothstep(t, 0.48, 0.96)
            elif use_joint_plane_2:
                p2 = w_b2_plane[i]
            else:
                p2 = smoothstep(t, chain[2].get('transitionStart', 0.72), chain[2].get('transitionEnd', 0.94))
            w0 = 1.0 - p1
            w1 = p1 * (1.0 - p2)
            w2 = p1 * p2
            if w0 > 1e-4:
                vgroups[bnames[0]].add([i], w0, 'REPLACE')
            if w1 > 1e-4:
                vgroups[bnames[1]].add([i], w1, 'REPLACE')
            if w2 > 1e-4:
                vgroups[bnames[2]].add([i], w2, 'REPLACE')

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.vertex_group_limit_total(group_select_mode='ALL', limit=4)
    bpy.ops.object.vertex_group_normalize_all(group_select_mode='ALL', lock_active=False)


def create_armature():
    arm_data = bpy.data.armatures.new('AnatoPose_Rig_Data')
    arm_obj = bpy.data.objects.new('AnatoPose_Rig', arm_data)
    bpy.context.collection.objects.link(arm_obj)
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')

    root = arm_data.edit_bones.new('Root')
    root.head = Vector((0.0, 0.0, 0.960))
    root.tail = Vector((0.0, 0.0, 1.060))
    root.use_deform = False

    for bkey, piv in PIVOTS_M.items():
        bname = 'Ribcage' if bkey == 'ribcage' else (bkey.split('_')[0].capitalize() + '_' + bkey.split('_')[1].upper())
        eb = arm_data.edit_bones.new(bname)
        eb.head = gltf_to_blender(piv)
        eb.tail = eb.head + Vector((0.0, 0.0, 0.08))
        eb.roll = 0.0
        eb.parent = root
        eb.use_deform = True

    bpy.ops.object.mode_set(mode='OBJECT')
    return arm_obj


def reset_pose(arm_obj):
    for pb in arm_obj.pose.bones:
        pb.location = Vector((0, 0, 0))
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = Quaternion((1, 0, 0, 0))
        pb.scale = Vector((1, 1, 1))


def euler_gltf_to_bone_quat(euler_order, rx, ry, rz):
    return Euler((rx, ry, rz), euler_order).to_quaternion()


def get_align_quats(side):
    p_sh = Vector(PIVOTS_M['humerus_' + ('l' if side == 'left' else 'r')])
    p_el = Vector(PIVOTS_M['ulna_' + ('l' if side == 'left' else 'r')])
    p_wr = Vector(PIVOTS_M['hand_' + ('l' if side == 'left' else 'r')])
    q_align_arm = (p_el - p_sh).normalized().rotation_difference(Vector((0, -1, 0)))
    q_align_fore = (p_wr - p_el).normalized().rotation_difference(Vector((0, -1, 0)))
    return q_align_arm, q_align_fore


def set_arm_pose(arm_obj, side, arm_roll=0.0, arm_pitch=0.0, arm_yaw=0.0, elbow_flex=0.0, forearm_twist=0.0, include_align=True):
    reset_pose(arm_obj)
    sign = 1.0 if side == 'left' else -1.0
    suf = '_L' if side == 'left' else '_R'
    q_align_arm, q_align_fore = get_align_quats(side)

    elev = max(0.0, math.hypot(arm_pitch, arm_roll) - 0.35)
    scap_rot = min(0.55, elev * 0.32)
    scap_elev = scap_rot * 0.75

    pb_clav = arm_obj.pose.bones['Clavicle' + suf]
    pb_clav.rotation_mode = 'QUATERNION'
    pb_clav.rotation_quaternion = euler_gltf_to_bone_quat('YXZ', 0.0, -sign * scap_rot * 0.18, sign * scap_rot * 0.65)

    pb_scap = arm_obj.pose.bones['Scapula' + suf]
    dx_m = sign * (scap_rot * 0.20) / 28.0
    dy_m = scap_elev / 28.0
    dz_m = (scap_rot * 0.15) / 28.0
    pb_scap.location = Vector((dx_m, dy_m, dz_m))
    pb_scap.rotation_mode = 'QUATERNION'
    pb_scap.rotation_quaternion = euler_gltf_to_bone_quat('XYZ', 0.0, sign * scap_rot * 0.15, sign * scap_rot)

    q_gh = euler_gltf_to_bone_quat('YXZ', arm_pitch, arm_yaw, arm_roll)
    q_hum_world = (q_gh @ q_align_arm) if include_align else q_gh

    pb_hum = arm_obj.pose.bones['Humerus' + suf]
    pb_hum.location = Vector((dx_m, dy_m, dz_m))
    pb_hum.rotation_mode = 'QUATERNION'
    pb_hum.rotation_quaternion = q_hum_world

    p_sh = Vector(PIVOTS_M['humerus_' + ('l' if side == 'left' else 'r')])
    p_el = Vector(PIVOTS_M['ulna_' + ('l' if side == 'left' else 'r')])
    p_rp = Vector(PIVOTS_M['radius_' + ('l' if side == 'left' else 'r')])
    p_wr = Vector(PIVOTS_M['hand_' + ('l' if side == 'left' else 'r')])
    p_ud = Vector((sign * 0.245, 0.858, 0.011))

    arm_len = (p_el - p_sh).length
    el_cur = p_sh + Vector((dx_m, dy_m, dz_m)) + (q_gh @ Vector((0, -arm_len, 0)))

    q_elbow_local = euler_gltf_to_bone_quat('XYZ', -elbow_flex, 0.0, 0.0)
    q_el_frame = q_gh @ q_elbow_local
    q_ulna_world = (q_el_frame @ q_align_fore) if include_align else q_el_frame

    pb_ulna = arm_obj.pose.bones['Ulna' + suf]
    pb_ulna.location = el_cur - p_el
    pb_ulna.rotation_mode = 'QUATERNION'
    pb_ulna.rotation_quaternion = q_ulna_world

    rad_prox_el = q_align_fore @ (p_rp - p_el)
    ulna_dist_el = q_align_fore @ (p_ud - p_el)
    wr_el = q_align_fore @ (p_wr - p_el)
    pron_axis_el = (rad_prox_el - ulna_dist_el).normalized()
    q_pron_el = Quaternion(pron_axis_el, -sign * forearm_twist)

    rad_cur = el_cur + (q_el_frame @ rad_prox_el)
    q_rad_frame = q_el_frame @ q_pron_el
    q_rad_world = (q_rad_frame @ q_align_fore) if include_align else q_rad_frame

    pb_rad = arm_obj.pose.bones['Radius' + suf]
    pb_rad.location = rad_cur - p_rp
    pb_rad.rotation_mode = 'QUATERNION'
    pb_rad.rotation_quaternion = q_rad_world

    wr_cur = rad_cur + (q_rad_frame @ (wr_el - rad_prox_el))
    pb_hand = arm_obj.pose.bones['Hand' + suf]
    pb_hand.location = wr_cur - p_wr
    pb_hand.rotation_mode = 'QUATERNION'
    pb_hand.rotation_quaternion = q_rad_world


def eval_object_world_verts(obj, depsgraph):
    eval_obj = obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    mw = eval_obj.matrix_world
    coords = [mw @ v.co for v in eval_mesh.vertices]
    eval_obj.to_mesh_clear()
    return coords


def build_mesh_neighbors(me):
    n = len(me.vertices)
    nbrs = [[] for _ in range(n)]
    for e in me.edges:
        a, b = e.vertices[0], e.vertices[1]
        nbrs[a].append(b)
        nbrs[b].append(a)
    return nbrs


def build_bvh_from_verts_polys(verts, polys):
    if not verts or not polys:
        return None
    return BVHTree.FromPolygons(verts, polys, all_triangles=False)


def eval_solid_bvh(posed_obj, depsgraph, voxel_size=0.0030):
    """Evaluate posed Layer-0 object into a 100% closed watertight solid collision volume (zero open backfaces)."""
    eval_obj = posed_obj.evaluated_get(depsgraph)
    eval_mesh = eval_obj.to_mesh()
    solid_me = eval_mesh.copy()
    eval_obj.to_mesh_clear()
    solid_me.transform(posed_obj.matrix_world)
    tmp_obj = bpy.data.objects.new('_TmpSolidL0', solid_me)
    bpy.context.collection.objects.link(tmp_obj)
    rem = tmp_obj.modifiers.new(name='VoxelCol', type='REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = voxel_size
    bpy.ops.object.select_all(action='DESELECT')
    tmp_obj.select_set(True)
    bpy.context.view_layer.objects.active = tmp_obj
    bpy.ops.object.modifier_apply(modifier=rem.name)
    m = tmp_obj.data
    bvh = BVHTree.FromPolygons([v.co for v in m.vertices], [list(p.vertices) for p in m.polygons], all_triangles=False)
    bpy.data.objects.remove(tmp_obj, do_unlink=True)
    if m.users == 0:
        bpy.data.meshes.remove(m)
    return bvh


def compute_posed_normals(verts, polys):
    normals = [Vector((0, 0, 0)) for _ in range(len(verts))]
    for poly in polys:
        if len(poly) < 3:
            continue
        p0, p1, p2 = verts[poly[0]], verts[poly[1]], verts[poly[2]]
        fn = (p1 - p0).cross(p2 - p0)
        for vi in poly:
            normals[vi] += fn
    for i, n in enumerate(normals):
        if n.length > 1e-8:
            n.normalize()
        else:
            normals[i] = Vector((0, 0, 1))
    return normals


def smooth_delta_field(deltas, nbrs, t_vals, t_lo=0.03, t_hi=0.97, passes=10, factor=0.58):
    """
    Diffuse displacement vectors across ALL mesh vertices (preserving any hard collision minimum)
    so relief becomes a C^2 smooth cushion instead of localized lumpy creases.
    """
    n = len(deltas)
    cur = [d.copy() for d in deltas]
    hard_mag = [d.length for d in deltas]
    for _ in range(passes):
        nxt = [d.copy() for d in cur]
        for i in range(n):
            nb = nbrs[i]
            if not nb:
                continue
            t = t_vals[i]
            w_t = smoothstep(t, t_lo, min(t_lo + 0.06, 0.30)) * (1.0 - smoothstep(t, max(t_hi - 0.08, 0.65), t_hi))
            if w_t < 1e-3:
                nxt[i] = Vector((0, 0, 0))
                continue
            avg_d = sum((cur[j] for j in nb), Vector((0, 0, 0))) / len(nb)
            blended = cur[i].lerp(avg_d, factor) * w_t
            # Never under-clear a vertex that originally penetrated
            if blended.length < hard_mag[i] and cur[i].length > 1e-6:
                blended = cur[i].lerp(avg_d, 0.25)
                if blended.length < hard_mag[i]:
                    blended = cur[i].normalized() * hard_mag[i]
            nxt[i] = blended
        cur = nxt
    return cur


def resolve_against_bvh(
    verts, t_vals, nbrs, target_bvh, min_clear_m,
    t_lo=0.04, t_hi=0.96, max_dist_m=0.025, max_push_m=0.014,
    mode='outside', blend=0.90, diff_passes=10
):
    if target_bvh is None:
        return verts
    n = len(verts)
    deltas = [Vector((0, 0, 0)) for _ in range(n)]

    for i in range(n):
        t = t_vals[i]
        w_t = smoothstep(t, t_lo, min(t_lo + 0.06, 0.30)) * (1.0 - smoothstep(t, max(t_hi - 0.08, 0.65), t_hi))
        if w_t < 1e-3:
            continue
        p = verts[i]
        loc, norm, _idx, _dist = target_bvh.find_nearest(p, max_dist_m)
        if loc is None:
            continue
        sd = (p - loc).dot(norm)
        if mode == 'outside':
            if sd < min_clear_m:
                need = min(max_push_m, (min_clear_m - sd) * w_t * blend)
                if need > 1e-5:
                    push_dir = norm if sd >= -0.004 else ((loc - p).normalized() if (loc - p).dot(norm) > 0 else norm)
                    deltas[i] = push_dir * need
        elif mode == 'inside':
            if sd > -min_clear_m:
                need = min(max_push_m, (sd + min_clear_m) * w_t * blend)
                if need > 1e-5:
                    deltas[i] = (-norm) * need

    if any(d.length > 1e-6 for d in deltas):
        deltas = smooth_delta_field(deltas, nbrs, t_vals, t_lo=t_lo, t_hi=t_hi, passes=diff_passes, factor=0.58)
    return [verts[i] + deltas[i] for i in range(n)]


def outer_wall_slim_deltas(verts, norms, bw, l0_bvh, delta_m, min_safe_dist_m=0.0060):
    """
    When slimming (`delta_m < 0`), ONLY move skin-facing outer walls (`v_normal . l0_norm > 0.12`)
    that sit safely away from bones/capsules (`dist > min_safe_dist_m`), preventing thin sheet
    shells like Clavicular Deltoid from inverting or pinching through underlying ligaments.
    """
    n = len(verts)
    if abs(delta_m) < 1e-6:
        return [Vector((0, 0, 0)) for _ in range(n)]
    deltas = []
    for vi in range(n):
        vn = norms[vi]
        scale = 1.0
        if delta_m < 0.0 and l0_bvh is not None:
            loc, l0_norm, _idx, dist = l0_bvh.find_nearest(verts[vi], 0.08)
            if loc is not None:
                facing = smoothstep(vn.dot(l0_norm), 0.12, 0.48)
                dist_ok = smoothstep(dist, min_safe_dist_m, min_safe_dist_m + 0.0065)
                scale = facing * dist_ok
        deltas.append(vn * (delta_m * bw[vi] * scale))
    return deltas


def sculpt_slimmer_basis(muscle_objs, templates, l0_bvh_by_side, t_cache, belly_cache, nbr_cache, polys_cache):
    """
    Calibrate overly bulky Z-Anatomy cadaver meshes into a crisp, lean-athletic art-anatomy Basis
    while preserving full natural shell volume on Deltoid & Rotator Cuff over the shoulder capsule,
    with C^2 diffusive BVH relief outside Layer 0 -> Layer 1 -> Layer 2 -> Layer 3.
    """
    side_templates = sorted([(t, get_muscle_layer(t)) for t in templates], key=lambda pair: pair[1])
    for side in ('left', 'right'):
        l0_bvh = l0_bvh_by_side[side]
        layer_bvhs = {0: [l0_bvh], 1: [], 2: [], 3: []}

        # Initial slim inward calibration on thick outer bellies only
        target_map = {}
        for tmpl, layer in side_templates:
            mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
            me = muscle_objs[mid].data
            verts = [v.co.copy() for v in me.vertices]
            norms = compute_posed_normals(verts, polys_cache[mid])
            bw = belly_cache[mid]
            reg = tmpl['region']
            key = tmpl['key']
            if key in DELTOID_KEYS or layer == 1:
                slim_mm = 0.0
            elif key in PEC_MAJOR_KEYS:
                slim_mm = -2.4
            elif reg == 'arm' and layer == 2:
                slim_mm = -2.0
            elif reg == 'forearm' and layer == 2:
                slim_mm = -1.4
            else:
                slim_mm = -1.5
            deltas = outer_wall_slim_deltas(verts, norms, bw, l0_bvh, slim_mm * 0.001, min_safe_dist_m=0.0065)
            deltas = smooth_delta_field(deltas, nbr_cache[mid], t_cache[mid], passes=8, factor=0.55)
            target_map[mid] = [verts[vi] + deltas[vi] for vi in range(len(verts))]

        # Resolve sequentially Layer 1 -> Layer 2 -> Layer 3 outside bones/capsules + inner layers
        for l_idx in (1, 2, 3):
            grp_verts, grp_polys = [], []
            v_off = 0
            for tmpl, layer in side_templates:
                if layer != l_idx:
                    continue
                mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                tv = target_map[mid]
                t_vals = t_cache[mid]
                nbrs = nbr_cache[mid]
                clear_l0 = 0.0034 if tmpl['key'] in DELTOID_KEYS else (0.0020 if l_idx == 3 else (0.0014 if l_idx == 2 else 0.0010))
                lo_t = 0.015 if tmpl['key'] in DELTOID_KEYS else 0.04
                tv = resolve_against_bvh(
                    tv, t_vals, nbrs, l0_bvh, clear_l0,
                    t_lo=lo_t, t_hi=0.96, max_dist_m=0.025, max_push_m=0.014, mode='outside', blend=0.95, diff_passes=10
                )
                for il in range(1, l_idx):
                    for ibvh in layer_bvhs[il]:
                        tv = resolve_against_bvh(
                            tv, t_vals, nbrs, ibvh, 0.0015,
                            t_lo=0.05, t_hi=0.95, max_dist_m=0.020, max_push_m=0.011, mode='outside', blend=0.88, diff_passes=10
                        )
                target_map[mid] = tv
                grp_verts.extend(tv)
                for poly in polys_cache[mid]:
                    grp_polys.append([vi + v_off for vi in poly])
                v_off += len(tv)
            bvh = build_bvh_from_verts_polys(grp_verts, grp_polys)
            if bvh is not None:
                layer_bvhs[l_idx] = [bvh]

        # Ensure deep rotator cuff tucks smoothly inside Layer 3 Deltoid on Basis too
        for tmpl, layer in side_templates:
            if tmpl['key'] in ROTATOR_KEYS:
                mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                tv = target_map[mid]
                for dbvh in layer_bvhs[3]:
                    tv = resolve_against_bvh(
                        tv, t_cache[mid], nbr_cache[mid], dbvh, 0.0014,
                        t_lo=0.16, t_hi=0.94, max_dist_m=0.018, max_push_m=0.008, mode='inside', blend=0.75, diff_passes=8
                    )
                target_map[mid] = tv

        # Commit slimmer smooth Basis back into meshes
        for tmpl, _l in side_templates:
            mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
            me = muscle_objs[mid].data
            tv = target_map[mid]
            for vi, v in enumerate(me.vertices):
                v.co = tv[vi]
            me.update()


def build_rigged_skin_3x3_inv(obj, arm_obj):
    me = obj.data
    n_verts = len(me.vertices)
    inv_mats = [Matrix.Identity(3) for _ in range(n_verts)]
    pose_mats = {}
    for pb in arm_obj.pose.bones:
        if not pb.bone.use_deform:
            continue
        m_def = pb.matrix @ pb.bone.matrix_local.inverted()
        pose_mats[pb.name] = m_def.to_3x3()

    vg_names = [vg.name for vg in obj.vertex_groups]
    for vi, v in enumerate(me.vertices):
        accum = Matrix(((0, 0, 0), (0, 0, 0), (0, 0, 0)))
        wsum = 0.0
        for g in v.groups:
            if g.weight < 1e-5:
                continue
            bname = vg_names[g.group]
            if bname in pose_mats:
                accum += pose_mats[bname] * g.weight
                wsum += g.weight
        if wsum > 1e-4:
            try:
                inv_mats[vi] = accum.inverted()
            except ValueError:
                inv_mats[vi] = Matrix.Identity(3)
    return inv_mats


def compute_belly_weights(tmpl, t_vals):
    pow_v = 1.15 if tmpl.get('isFan') else 1.45
    return [math.pow(max(0.0, math.sin(math.pi * t)), pow_v) for t in t_vals]


def bake_bulk_and_gender_shape_keys(muscle_objs, templates, l0_bvh_by_side, t_cache, belly_cache, nbr_cache, polys_cache):
    """
    Bake `SK_Female`, `SK_Male`, `SK_Lean`, and `SK_Muscular` Morph Targets with diffusive delta
    smoothing + Layer-0 Bones & Capsules BVH clamping so even `-100% Lean` or `Female` never clips!
    """
    side_templates = sorted([(t, get_muscle_layer(t)) for t in templates], key=lambda pair: pair[1])
    profiles = [
        ('SK_Female',   lambda t, l:  0.0     if (t['key'] in DELTOID_KEYS or l == 1) else -0.0011, 0.0014),
        ('SK_Male',     lambda t, l:  0.0005  if l == 1 else (0.0014 if l == 3 else 0.0010),      0.0014),
        ('SK_Lean',     lambda t, l: -0.0010  if l == 1 else (-0.0038 if t['key'] in PEC_MAJOR_KEYS else (-0.0028 if l == 3 else -0.0028)), 0.0012),
        ('SK_Muscular', lambda t, l:  0.0016  if l == 1 else (0.0072 if l == 3 else 0.0048),      0.0018),
    ]

    for side in ('left', 'right'):
        l0_bvh = l0_bvh_by_side[side]
        for sk_name, delta_fn, l0_clear in profiles:
            layer_bvhs = {0: [l0_bvh], 1: [], 2: [], 3: []}
            out_map = {}
            for l_idx in (1, 2, 3):
                grp_verts, grp_polys = [], []
                v_off = 0
                for tmpl, layer in side_templates:
                    if layer != l_idx:
                        continue
                    mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                    me = muscle_objs[mid].data
                    base_verts = [v.co.copy() for v in me.vertices]
                    norms = compute_posed_normals(base_verts, polys_cache[mid])
                    bw = belly_cache[mid]
                    d_m = delta_fn(tmpl, l_idx)
                    deltas = outer_wall_slim_deltas(base_verts, norms, bw, l0_bvh, d_m, min_safe_dist_m=0.0058)
                    deltas = smooth_delta_field(deltas, nbr_cache[mid], t_cache[mid], passes=8, factor=0.55)
                    tv = [base_verts[vi] + deltas[vi] for vi in range(len(base_verts))]

                    # Strict Layer-0 Bone & Joint-Capsule clearance clamp (protect Deltoid over capsule!)
                    eff_clear = 0.0034 if tmpl['key'] in DELTOID_KEYS else l0_clear
                    lo_t = 0.015 if tmpl['key'] in DELTOID_KEYS else 0.04
                    tv = resolve_against_bvh(
                        tv, t_cache[mid], nbr_cache[mid], l0_bvh, eff_clear,
                        t_lo=lo_t, t_hi=0.96, max_dist_m=0.025, max_push_m=0.014, mode='outside', blend=0.95, diff_passes=10
                    )
                    if l_idx >= 2:
                        for il in range(1, l_idx):
                            for ibvh in layer_bvhs[il]:
                                tv = resolve_against_bvh(
                                    tv, t_cache[mid], nbr_cache[mid], ibvh, 0.0012,
                                    t_lo=0.05, t_hi=0.95, max_dist_m=0.020, max_push_m=0.010, mode='outside', blend=0.88, diff_passes=10
                                )
                    out_map[mid] = tv
                    grp_verts.extend(tv)
                    for poly in polys_cache[mid]:
                        grp_polys.append([vi + v_off for vi in poly])
                    v_off += len(tv)
                bvh = build_bvh_from_verts_polys(grp_verts, grp_polys)
                if bvh is not None:
                    layer_bvhs[l_idx] = [bvh]

            for tmpl, _l in side_templates:
                mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                obj = muscle_objs[mid]
                me = obj.data
                if me.shape_keys is None:
                    obj.shape_key_add(name='Basis', from_mix=False)
                sk = obj.shape_key_add(name=sk_name, from_mix=False)
                sk.value = 0.0
                tv = out_map[mid]
                for vi in range(len(me.vertices)):
                    sk.data[vi].co = tv[vi]


def main():
    clear_scene()
    templates = parse_muscle_config(CONFIG_JS)
    print(f'[HybridBuild-v15] Parsed {len(templates)} muscle templates ({len(templates)*2} heads).')

    # 1. Import skeleton.glb in world meters
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in bpy.data.objects if o.type == 'MESH']
    for o in skel_objs:
        bake_object_world_scale(o, 1.0)
    skel_by_name = {o.name: o for o in skel_objs}

    # 2. Import z-anatomy-joints.glb (capsules & ligaments!) in world meters
    joint_objs = []
    if os.path.exists(JOINTS_GLB):
        before_set = set(bpy.data.objects)
        bpy.ops.import_scene.gltf(filepath=JOINTS_GLB)
        for o in list(bpy.data.objects):
            if o not in before_set and o.type == 'MESH':
                bake_object_world_scale(o, 1.0)
                joint_objs.append(o)
        print(f'[HybridBuild-v15] Imported {len(joint_objs)} joint capsules/ligaments for Layer-0 collision.')

    # 3. Import z-anatomy-muscles.glb and bake 74 Phase-1 muscles into meters (* 0.001)
    before_mus = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=MUSCLE_GLB)
    needed_ids = {t['idLeft'] for t in templates} | {t['idRight'] for t in templates}
    muscle_objs = {}
    for o in list(bpy.data.objects):
        if o in before_mus:
            continue
        if o.type == 'MESH' and o.name in needed_ids:
            bake_object_world_scale(o, 0.001)
            muscle_objs[o.name] = o
        elif o.type == 'MESH':
            bpy.data.objects.remove(o, do_unlink=True)

    for o in list(bpy.data.objects):
        if o.type == 'EMPTY':
            bpy.data.objects.remove(o, do_unlink=True)

    # 4. Build carpals colliders, cleanly bisect wrist tendons, Taubin smooth scan lumps, compute UVs/colors
    carpals_list = ['scaphoid', 'lunate', 'triquetrum', 'pisiform', 'trapezium', 'trapezoid', 'capitate', 'hamate',
                    'mc1', 'mc2', 'mc3', 'mc4', 'mc5']
    carpals_colliders = {}
    for side, s in (('left', 'l'), ('right', 'r')):
        c_parts = [skel_by_name[f'{nm}_{s}'] for nm in carpals_list if f'{nm}_{s}' in skel_by_name]
        carpals_colliders[side] = join_objects(c_parts, f'_Collider_Hand_{side}')

    t_cache = {}
    belly_cache = {}
    nbr_cache = {}
    polys_cache = {}
    for tmpl in templates:
        for side in ('left', 'right'):
            mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
            obj = muscle_objs[mid]
            clean_mesh_geometry(obj)
            if tmpl['region'] == 'forearm' and tmpl['chain'][-1]['role'] == 'hand':
                trim_forearm_finger_tendons(obj, carpals_colliders[side])
            taubin_iters = 2 if tmpl['key'] in DELTOID_KEYS else 6
            taubin_smooth_mesh(obj, tmpl, side, iterations=taubin_iters)
            t_vals = compute_fiber_params_and_uv_colors(obj, tmpl, side)
            t_cache[mid] = t_vals
            belly_cache[mid] = compute_belly_weights(tmpl, t_vals)
            nbr_cache[mid] = build_mesh_neighbors(obj.data)
            polys_cache[mid] = [list(p.vertices) for p in obj.data.polygons]

    for side in ('left', 'right'):
        if carpals_colliders[side] is not None:
            bpy.data.objects.remove(carpals_colliders[side], do_unlink=True)

    # 5. Create Armature & rig Layer-0 Bone + Joint Capsule colliders
    arm_obj = create_armature()
    posed_layer0_by_side = {}
    for side, s in (('left', 'l'), ('right', 'r')):
        parts = []
        bone_map = {
            f'scapula_{s}': bone_name_for_role('scapula', side),
            f'clavicle_{s}': bone_name_for_role('clavicle', side),
            f'humerus_{s}': bone_name_for_role('humerus', side),
            f'ulna_{s}': bone_name_for_role('ulna', side),
            f'radius_{s}': bone_name_for_role('radius', side),
        }
        for sk_nm, bn in bone_map.items():
            if sk_nm not in skel_by_name:
                continue
            cp = skel_by_name[sk_nm].copy()
            cp.data = skel_by_name[sk_nm].data.copy()
            bpy.context.collection.objects.link(cp)
            vg = cp.vertex_groups.new(name=bn)
            vg.add(list(range(len(cp.data.vertices))), 1.0, 'REPLACE')
            parts.append(cp)

        p_sh = gltf_to_blender(PIVOTS_M['humerus_' + s])
        p_el = gltf_to_blender(PIVOTS_M['ulna_' + s])
        for jo in joint_objs:
            center = sum((v.co for v in jo.data.vertices), Vector()) / max(1, len(jo.data.vertices))
            if abs(center.x) < 0.015:
                continue
            if side == 'left' and center.x <= 0:
                continue
            if side == 'right' and center.x >= 0:
                continue
            if center.z < 0.78 or center.z > 1.48:
                continue
            cp = jo.copy()
            cp.data = jo.data.copy()
            bpy.context.collection.objects.link(cp)
            sol = cp.modifiers.new(name='SolidLig', type='SOLIDIFY')
            sol.thickness = 0.0036
            sol.offset = 0.0
            bpy.ops.object.select_all(action='DESELECT')
            cp.select_set(True)
            bpy.context.view_layer.objects.active = cp
            bpy.ops.object.modifier_apply(modifier=sol.name)
            if (center - p_sh).length < 0.085:
                vg0 = cp.vertex_groups.new(name=bone_name_for_role('scapula', side))
                vg1 = cp.vertex_groups.new(name=bone_name_for_role('humerus', side))
                for vi, v in enumerate(cp.data.vertices):
                    w1 = smoothstep(p_sh.z - v.co.z, -0.025, 0.025)
                    vg0.add([vi], 1.0 - w1, 'REPLACE')
                    vg1.add([vi], w1, 'REPLACE')
            elif center.z > 1.04:
                vg0 = cp.vertex_groups.new(name=bone_name_for_role('humerus', side))
                vg1 = cp.vertex_groups.new(name=bone_name_for_role('ulna', side))
                for vi, v in enumerate(cp.data.vertices):
                    w1 = smoothstep(p_el.z - v.co.z, -0.025, 0.025)
                    vg0.add([vi], 1.0 - w1, 'REPLACE')
                    vg1.add([vi], w1, 'REPLACE')
            else:
                vg0 = cp.vertex_groups.new(name=bone_name_for_role('ulna', side))
                vg1 = cp.vertex_groups.new(name=bone_name_for_role('radius', side))
                n_jv = len(cp.data.vertices)
                vg0.add(list(range(n_jv)), 0.5, 'REPLACE')
                vg1.add(list(range(n_jv)), 0.5, 'REPLACE')
            parts.append(cp)

        if 'sternum' in skel_by_name:
            for rn in ['sternum'] + [f'rib{i}_{s}' for i in range(1, 11)]:
                if rn in skel_by_name:
                    cp = skel_by_name[rn].copy()
                    cp.data = skel_by_name[rn].data.copy()
                    bpy.context.collection.objects.link(cp)
                    vg = cp.vertex_groups.new(name='Ribcage')
                    vg.add(list(range(len(cp.data.vertices))), 1.0, 'REPLACE')
                    parts.append(cp)

        bpy.ops.object.select_all(action='DESELECT')
        for p in parts:
            p.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]
        bpy.ops.object.join()
        l0 = bpy.context.view_layer.objects.active
        l0.name = f'_PosedLayer0_{side}'
        l0.parent = arm_obj
        am = l0.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = True
        posed_layer0_by_side[side] = l0

    for o in skel_objs + joint_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 6. Calibrate Slimmer Art-Anatomy Basis BEFORE assigning Armature modifiers & baking Shape Keys
    depsgraph = bpy.context.evaluated_depsgraph_get()
    reset_pose(arm_obj)
    depsgraph.update()
    rest_l0_bvh = {
        side: eval_solid_bvh(posed_layer0_by_side[side], depsgraph, voxel_size=0.0030)
        for side in ('left', 'right')
    }
    print('[HybridBuild-v16] Sculpting lean Standard Basis against watertight solid Layer-0 Collider Volume...')
    sculpt_slimmer_basis(muscle_objs, templates, rest_l0_bvh, t_cache, belly_cache, nbr_cache, polys_cache)

    # Bind muscles to Armature now that Basis is calibrated
    for tmpl in templates:
        for side in ('left', 'right'):
            mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
            obj = muscle_objs[mid]
            assign_smooth_bone_weights(obj, tmpl, side, t_cache[mid])
            obj.parent = arm_obj
            am = obj.modifiers.new(name='Armature', type='ARMATURE')
            am.object = arm_obj
            am.use_deform_preserve_volume = False

    # 7. Bake Orthogonal Pose Corrective Shape Keys
    # Forearm twist (SK_Pronate90 / SK_Pronate160) is completely orthogonal to SK_RestClean & SK_Elbow120 (`forearm_twist=0.0`)!
    pose_defs = [
        ('SK_RestClean',  lambda s: {'arm_roll': s * 0.12, 'arm_pitch': 0.0, 'arm_yaw': 0.0, 'elbow_flex': 0.15, 'forearm_twist': 0.0, 'include_align': True},
         {'deltoid_bulge': 0.3, 'biceps_bulge': 0.0, 'pectoral_bulge': 0.2}, ('chest', 'shoulder', 'arm')),
        ('SK_Abduct90',   lambda s: {'arm_roll': s * math.radians(90), 'arm_pitch': 0.0, 'arm_yaw': 0.0, 'elbow_flex': 0.15, 'forearm_twist': 0.0, 'include_align': True},
         {'deltoid_bulge': 2.4, 'biceps_bulge': 0.0, 'pectoral_bulge': 0.5}, ('chest', 'shoulder', 'arm')),
        ('SK_Abduct140',  lambda s: {'arm_roll': s * math.radians(135), 'arm_pitch': math.radians(-20), 'arm_yaw': s * math.radians(25), 'elbow_flex': math.radians(30), 'forearm_twist': 0.0, 'include_align': True},
         {'deltoid_bulge': 2.8, 'biceps_bulge': 0.0, 'pectoral_bulge': 0.5}, ('chest', 'shoulder', 'arm')),
        ('SK_FlexInRot',  lambda s: {'arm_roll': s * math.radians(28), 'arm_pitch': math.radians(-50), 'arm_yaw': -s * math.radians(42), 'elbow_flex': math.radians(45), 'forearm_twist': 0.0, 'include_align': True},
         {'deltoid_bulge': 1.8, 'biceps_bulge': 0.8, 'pectoral_bulge': 2.0}, ('chest', 'shoulder', 'arm')),
        ('SK_Elbow120',   lambda s: {'arm_roll': s * 0.12, 'arm_pitch': 0.0, 'arm_yaw': 0.0, 'elbow_flex': math.radians(120), 'forearm_twist': 0.0, 'include_align': True},
         {'deltoid_bulge': 0.0, 'biceps_bulge': 3.5, 'pectoral_bulge': 0.0}, ('arm', 'forearm')),
        ('SK_Pronate90',  lambda s: {'arm_roll': s * 0.12, 'arm_pitch': 0.0, 'arm_yaw': 0.0, 'elbow_flex': math.radians(25), 'forearm_twist': 1.48, 'include_align': True},
         {'deltoid_bulge': 0.0, 'biceps_bulge': 0.0, 'pectoral_bulge': 0.0}, ('arm', 'forearm')),
        ('SK_Pronate160', lambda s: {'arm_roll': s * 0.12, 'arm_pitch': 0.0, 'arm_yaw': 0.0, 'elbow_flex': math.radians(25), 'forearm_twist': math.radians(160), 'include_align': True},
         {'deltoid_bulge': 0.0, 'biceps_bulge': 0.0, 'pectoral_bulge': 0.0}, ('arm', 'forearm')),
    ]

    side_templates = sorted([(t, get_muscle_layer(t)) for t in templates], key=lambda pair: pair[1])

    for side in ('left', 'right'):
        sign = 1.0 if side == 'left' else -1.0
        print(f'[HybridBuild-v15] Solving C^2 diffusive layered collisions & Shape Keys for {side}...')

        for sk_name, pose_fn, bulge_cfg, active_regions in pose_defs:
            pargs = pose_fn(sign)
            set_arm_pose(arm_obj, side, **pargs)

            depsgraph.update()
            l0_bvh = eval_solid_bvh(posed_layer0_by_side[side], depsgraph, voxel_size=0.0030)

            active_list = [(t, l) for (t, l) in side_templates if t['region'] in active_regions]
            lbs_verts_map = {}
            target_verts_map = {}
            inv_mats_map = {}

            for tmpl, layer in active_list:
                mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                obj = muscle_objs[mid]
                am = obj.modifiers.get('Armature')
                am.use_deform_preserve_volume = False
                depsgraph.update()
                lbs_verts_map[mid] = eval_object_world_verts(obj, depsgraph)
                inv_mats_map[mid] = build_rigged_skin_3x3_inv(obj, arm_obj)

                am.use_deform_preserve_volume = True
                depsgraph.update()
                tv = eval_object_world_verts(obj, depsgraph)

                bulge_mm = 0.0
                if tmpl['key'] in DELTOID_KEYS:
                    bulge_mm = bulge_cfg['deltoid_bulge']
                elif tmpl['key'] in PEC_MAJOR_KEYS:
                    bulge_mm = bulge_cfg['pectoral_bulge']
                elif tmpl['key'] in ('biceps_long_head', 'biceps_short_head', 'brachialis') and sk_name == 'SK_Elbow120':
                    bulge_mm = bulge_cfg['biceps_bulge']

                if abs(bulge_mm) > 1e-4:
                    norms = compute_posed_normals(tv, polys_cache[mid])
                    bw = belly_cache[mid]
                    for vi in range(len(tv)):
                        tv[vi] = tv[vi] + norms[vi] * (bulge_mm * 0.001 * bw[vi])
                target_verts_map[mid] = tv

            # Two sequential passes across Layer 1 -> Layer 2 -> Layer 3 with IMMEDIATE BVH rebuild per layer!
            resolved_bvh_by_layer = {0: [l0_bvh], 1: [], 2: [], 3: []}
            for iter_pass in range(2):
                for l_idx in (1, 2, 3):
                    grp_verts, grp_polys = [], []
                    v_off = 0
                    for tmpl, layer in active_list:
                        if layer != l_idx:
                            continue
                        mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                        tv = target_verts_map[mid]
                        t_vals = t_cache[mid]
                        nbrs = nbr_cache[mid]

                        clear_l0 = 0.0035 if tmpl['key'] in DELTOID_KEYS else (0.0022 if layer == 3 else (0.0015 if layer == 2 else 0.0011))
                        lo_t = 0.015 if tmpl['key'] in DELTOID_KEYS else 0.04
                        tv = resolve_against_bvh(
                            tv, t_vals, nbrs, l0_bvh, clear_l0,
                            t_lo=lo_t, t_hi=0.96, max_dist_m=0.025, max_push_m=0.014, mode='outside', blend=0.95, diff_passes=10
                        )
                        if layer >= 2:
                            for il in range(1, layer):
                                for ibvh in resolved_bvh_by_layer[il]:
                                    tv = resolve_against_bvh(
                                        tv, t_vals, nbrs, ibvh, 0.0014,
                                        t_lo=0.05, t_hi=0.95, max_dist_m=0.020, max_push_m=0.011, mode='outside', blend=0.86, diff_passes=10
                                    )
                        if iter_pass == 1 and tmpl['key'] in ROTATOR_KEYS:
                            for dbvh in resolved_bvh_by_layer[3]:
                                tv = resolve_against_bvh(
                                    tv, t_vals, nbrs, dbvh, 0.0014,
                                    t_lo=0.18, t_hi=0.94, max_dist_m=0.018, max_push_m=0.008, mode='inside', blend=0.72, diff_passes=8
                                )
                        if tmpl['key'] == 'teres_major' and sk_name in ('SK_Abduct90', 'SK_Abduct140'):
                            for _sm in range(6):
                                sm_tv = list(tv)
                                for vi in range(len(tv)):
                                    w = smoothstep(t_vals[vi], 0.12, 0.30) * (1.0 - smoothstep(t_vals[vi], 0.70, 0.90))
                                    if w > 1e-3 and nbrs[vi]:
                                        avg = sum((tv[j] for j in nbrs[vi]), Vector()) / len(nbrs[vi])
                                        sm_tv[vi] = tv[vi].lerp(avg, 0.45 * w)
                                tv = sm_tv

                        target_verts_map[mid] = tv
                        grp_verts.extend(tv)
                        for poly in polys_cache[mid]:
                            grp_polys.append([vi + v_off for vi in poly])
                        v_off += len(tv)

                    bvh = build_bvh_from_verts_polys(grp_verts, grp_polys)
                    if bvh is not None:
                        resolved_bvh_by_layer[l_idx] = [bvh]

            for tmpl, _layer in active_list:
                mid = tmpl['idLeft'] if side == 'left' else tmpl['idRight']
                obj = muscle_objs[mid]
                me = obj.data
                if me.shape_keys is None:
                    obj.shape_key_add(name='Basis', from_mix=False)
                sk = obj.shape_key_add(name=sk_name, from_mix=False)
                sk.value = 0.0
                tv = target_verts_map[mid]
                lv = lbs_verts_map[mid]
                invs = inv_mats_map[mid]
                for vi, v in enumerate(me.vertices):
                    d_posed = tv[vi] - lv[vi]
                    d_rest = invs[vi] @ d_posed
                    if d_rest.length > 0.10:
                        d_rest = d_rest.normalized() * 0.10
                    sk.data[vi].co = v.co + d_rest

    # 8. Reset pose and bake Female / Male / Lean / Muscular Shape Keys
    reset_pose(arm_obj)
    depsgraph.update()
    bake_bulk_and_gender_shape_keys(muscle_objs, templates, rest_l0_bvh, t_cache, belly_cache, nbr_cache, polys_cache)

    for side in ('left', 'right'):
        ob = posed_layer0_by_side[side]
        me_ob = ob.data
        bpy.data.objects.remove(ob, do_unlink=True)
        bpy.data.meshes.remove(me_ob)

    mat = bpy.data.materials.new('MuscleBase')
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None:
        attr_node = nt.nodes.new('ShaderNodeAttribute')
        attr_node.attribute_name = 'Col'
        nt.links.new(attr_node.outputs['Color'], bsdf.inputs['Base Color'])

    for obj in muscle_objs.values():
        obj.data.materials.clear()
        obj.data.materials.append(mat)
        obj.modifiers.get('Armature').use_deform_preserve_volume = False

    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj in muscle_objs.values():
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=OUT_GLB,
        export_format='GLB',
        use_selection=True,
        export_yup=True,
        export_skins=True,
        export_all_influences=False,
        export_morph=True,
        export_morph_normal=True,
        export_morph_tangent=False,
        export_draco_mesh_compression_enable=True,
        export_draco_mesh_compression_level=6,
    )
    print(f'[HybridBuild-v16] SUCCESS! Exported {OUT_GLB} ({os.path.getsize(OUT_GLB)} bytes).')


if __name__ == '__main__':
    main()
