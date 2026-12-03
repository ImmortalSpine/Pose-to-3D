"""
AnatoPose / ATLAS - Wave 1 Chest & Shoulder Refinement Builder (v33.0)

Reads the canonical backup `z-anatomy-muscles-rigged.glb` (never modifying it in place),
extracts the 18 `chest` + `shoulder` SkinnedMeshes and 8 flat bones (`Root`, `Ribcage`,
`Clavicle_L/R`, `Scapula_L/R`, `Humerus_L/R`), applies Wave 1 anatomical fixes:
  1. Smooths sharp skinning weight cliffs (`maxEdgeDiff < 0.25`) across `Pectoralis major`,
     `Deltoid`, and `Teres major` (6-pass topological Laplacian smoother, top-4 renormalized).
  2. Anchors `Pectoralis major` clavicular head cleanly to `Clavicle/Ribcage` (eliminating
     anterior deltopectoral/clavicle tunnel drop) and restricts `Teres major` distal
     `Humerus` transition (`t0=0.42..0.92`) to prevent inferior scapular over-stretching.
  3. Refines `SK_Abduct90` & `SK_Abduct140`: tames anterior `Pectoralis major` shelf curling,
     softens extreme `Deltoid` acromial compression, and closes the posterior `Deltoid` -
     `Infraspinatus` scapular gap while preserving strict skeleton BVH clearance.
  4. Exports `muscles/chest_shoulder.glb` with Draco level 6, zero morph normals, and
     4-byte-aligned INT16 quantized morph targets.
"""

import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Quaternion, Euler, Euler
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
from split_and_optimize_muscles import (
    parse_id_to_region,
    strip_zero_shape_keys,
    quantize_glb_morph_positions,
)

ROOT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))
SRC_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles-rigged.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')
CONFIG_JS = os.path.join(ROOT_DIR, 'medicalMuscleConfig.js')
OUT_DIR = os.path.join(ROOT_DIR, 'muscles')
OUT_GLB = os.path.join(OUT_DIR, 'chest_shoulder.glb')

KEEP_BONES = [
    'Root', 'Ribcage',
    'Clavicle_L', 'Clavicle_R',
    'Scapula_L', 'Scapula_R',
    'Humerus_L', 'Humerus_R',
]

SKEL_SHOULDER_NODES = (
    ['sternum', 'clavicle_l', 'clavicle_r', 'scapula_l', 'scapula_r', 'humerus_l', 'humerus_r']
    + [f't{i}' for i in range(1, 13)]
    + [f'rib{i}_{s}' for i in range(1, 11) for s in ('l', 'r')]
)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def smoothstep(x, edge0, edge1):
    if abs(edge1 - edge0) < 1e-8:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def blender_to_gltf(co):
    return (co.x, co.z, -co.y)


def gltf_to_blender(v):
    return Vector((v[0], -v[2], v[1]))


def build_nbrs(me):
    n = len(me.vertices)
    nbrs = [[] for _ in range(n)]
    for e in me.edges:
        a, b = e.vertices[0], e.vertices[1]
        nbrs[a].append(b)
        nbrs[b].append(a)
    return nbrs


def laplacian_smooth_weights(obj, nbrs, passes=6, factor=0.50):
    me = obj.data
    n = len(me.vertices)
    vg_names = [vg.name for vg in obj.vertex_groups]

    cur = []
    for v in me.vertices:
        d = {}
        for g in v.groups:
            if g.weight > 1e-5:
                bn = vg_names[g.group]
                d[bn] = g.weight
        if not d:
            d = {'Ribcage': 1.0}
        cur.append(d)

    for _ in range(passes):
        nxt = []
        for i in range(n):
            nb = nbrs[i]
            if not nb:
                nxt.append(cur[i])
                continue
            accum = {}
            self_w = 1.0 - factor
            for k, w in cur[i].items():
                accum[k] = accum.get(k, 0.0) + w * self_w
            nb_w = factor / len(nb)
            for j in nb:
                for k, w in cur[j].items():
                    accum[k] = accum.get(k, 0.0) + w * nb_w
            items = [(k, w) for k, w in accum.items() if w > 1e-4]
            items.sort(key=lambda kv: -kv[1])
            items = items[:4]
            tot = sum(w for _, w in items) or 1.0
            nxt.append({k: w / tot for k, w in items})
        cur = nxt

    for vg in obj.vertex_groups:
        vg.remove(list(range(n)))
    vg_map = {vg.name: vg for vg in obj.vertex_groups}
    for vi, wd in enumerate(cur):
        for bn, w in wd.items():
            if bn in vg_map:
                vg_map[bn].add([vi], w, 'REPLACE')


def rebalance_pectoralis_weights(obj, side):
    """Anchor clavicular head cleanly to Clavicle/Ribcage so anterior arm raise doesn't pull a tunnel gap."""
    sfx = '_L' if side == 'left' else '_R'
    clav_b = f'Clavicle{sfx}'
    hum_b = f'Humerus{sfx}'
    vg_names = [vg.name for vg in obj.vertex_groups]
    vg_map = {vg.name: vg for vg in obj.vertex_groups}

    verts = obj.data.vertices
    n = len(verts)
    new_w = []
    for v in verts:
        d = {}
        for g in v.groups:
            if g.weight > 1e-5:
                d[vg_names[g.group]] = g.weight
        gx, gy, gz = blender_to_gltf(v.co)
        ax = abs(gx)
        # Keep sternocostal belly & clavicular head anchored to Ribcage/Clavicle; Humerus only at narrow tendon
        clav_hold = smoothstep(gy, 1.350, 1.385) * (1.0 - smoothstep(ax, 0.142, 0.180))
        inf_scale = 0.45 + 0.55 * smoothstep(gy, 1.280, 1.312)
        hum_gate = smoothstep(ax, 0.142, 0.192) * (1.0 - 0.65 * clav_hold) * inf_scale
        cur_hum = d.get(hum_b, 0.0)
        target_hum = min(cur_hum, hum_gate) if ax < 0.182 else max(cur_hum, hum_gate)
        rem = 1.0 - target_hum
        w_clav = smoothstep(gy, 1.340, 1.388) * smoothstep(ax, 0.032, 0.088)
        w_rib = 1.0 - w_clav
        wd = {
            'Ribcage': rem * w_rib,
            clav_b: rem * w_clav,
            hum_b: target_hum,
        }
        new_w.append({k: val for k, val in wd.items() if val > 1e-4})

    for vg in obj.vertex_groups:
        vg.remove(list(range(n)))
    for vi, wd in enumerate(new_w):
        for bn, w in wd.items():
            vg_map[bn].add([vi], w, 'REPLACE')


def rebalance_teres_major_weights(obj, side):
    """Tighten Scapula attachment along inferior axillary border to prevent 1.39x over-stretch."""
    sign = 1.0 if side == 'left' else -1.0
    sfx = '_L' if side == 'left' else '_R'
    scap_b = f'Scapula{sfx}'
    hum_b = f'Humerus{sfx}'
    vg_map = {vg.name: vg for vg in obj.vertex_groups}

    p0 = gltf_to_blender([sign * 0.110, 1.255, -0.075])
    p1 = gltf_to_blender([sign * 0.178, 1.328, -0.015])
    axis = (p1 - p0).normalized()
    verts = obj.data.vertices
    n = len(verts)
    proj = [(v.co - p0).dot(axis) for v in verts]
    pmin, pmax = min(proj), max(proj)
    span = max(0.01, pmax - pmin)

    for vg in obj.vertex_groups:
        vg.remove(list(range(n)))
    for vi in range(n):
        t = clamp((proj[vi] - pmin) / span, 0.0, 1.0)
        w_hum = smoothstep(t, 0.44, 0.94)
        w_scap = 1.0 - w_hum
        if w_scap > 1e-4:
            vg_map[scap_b].add([vi], w_scap, 'REPLACE')
        if w_hum > 1e-4:
            vg_map[hum_b].add([vi], w_hum, 'REPLACE')


def diffuse_vectors(vecs, nbrs, passes=5, factor=0.50):
    cur = [v.copy() for v in vecs]
    for _ in range(passes):
        nxt = list(cur)
        for i, nb in enumerate(nbrs):
            if nb:
                avg = sum((cur[j] for j in nb), Vector()) / len(nb)
                nxt[i] = cur[i].lerp(avg, factor)
        cur = nxt
    return cur


def clamp_sk_outside_bvh(coords, basis, bvh, min_clear=0.0018, max_push=0.006):
    if bvh is None:
        return coords
    out = []
    for i, p in enumerate(coords):
        loc, norm, _idx, _dist = bvh.find_nearest(p, 0.018)
        if loc is not None:
            sd = (p - loc).dot(norm)
            if sd < min_clear:
                push = min(max_push, min_clear - sd)
                out.append(p + norm * push)
                continue
        out.append(p)
    return out


def reset_arm_pose(arm_obj):
    if arm_obj is None:
        return
    for pb in arm_obj.pose.bones:
        pb.location = Vector((0.0, 0.0, 0.0))
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
        pb.scale = Vector((1.0, 1.0, 1.0))


def build_skin_3x3_inv(obj, arm_obj):
    me = obj.data
    n = len(me.vertices)
    inv_mats = [Matrix.Identity(3) for _ in range(n)]
    pose_mats = {}
    for pb in arm_obj.pose.bones:
        if pb.bone.use_deform:
            pose_mats[pb.name] = (pb.matrix @ pb.bone.matrix_local.inverted()).to_3x3()
    vg_names = [vg.name for vg in obj.vertex_groups]
    for vi, v in enumerate(me.vertices):
        accum = Matrix(((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
        wsum = 0.0
        for g in v.groups:
            if g.weight < 1e-5:
                continue
            bn = vg_names[g.group]
            if bn in pose_mats:
                accum += pose_mats[bn] * g.weight
                wsum += g.weight
        if wsum > 1e-4:
            try:
                inv_mats[vi] = accum.inverted()
            except ValueError:
                inv_mats[vi] = Matrix.Identity(3)
    return inv_mats


def refine_abduction_shape_keys(obj, mid, side, nbrs, skel_bvh, arm_obj=None):
    sk = obj.data.shape_keys
    if not sk or 'Basis' not in sk.key_blocks:
        return
    basis = [d.co.copy() for d in sk.key_blocks['Basis'].data]
    sign = 1.0 if side == 'left' else -1.0
    n = len(basis)

    # Posed-DQS straight-chord bake for Pec major + axillary Teres major/minor + Subscapularis
    axilla_cfgs = {
        'STR-MUS-0382': ('pec', 0.045),
        'STR-MUS-0383': ('pec', 0.045),
        'STR-MUS-0426': ('teres_major', 0.065),
        'STR-MUS-0427': ('teres_major', 0.065),
        'STR-MUS-0428': ('teres_minor', 0.055),
        'STR-MUS-0429': ('teres_minor', 0.055),
        'STR-MUS-0396': ('subscap', 0.055),
        'STR-MUS-0397': ('subscap', 0.055),
    }
    if mid in axilla_cfgs and arm_obj is not None:
        role_k, cap_m = axilla_cfgs[mid]
        am = obj.modifiers.get('Armature')
        prev_dqs = am.use_deform_preserve_volume if am else False
        if am:
            am.use_deform_preserve_volume = True
        sfx = '_L' if side == 'left' else '_R'
        depsgraph = bpy.context.evaluated_depsgraph_get()
        for kb_name in ('SK_Abduct90', 'SK_Abduct140'):
            if kb_name in sk.key_blocks:
                kb = sk.key_blocks[kb_name]
                for i in range(n):
                    kb.data[i].co = basis[i]
                kb.value = 0.0

        hum140 = (-20.0, 0.0, sign * 135.0) if role_k == 'pec' else (-25.0, 0.0, sign * 145.0)
        pose_cfgs = (
            ('SK_Abduct90',  0.60, (0.0, 0.0, sign * 90.0), (0.0, sign * 5.0, sign * 16.0), (0.0, -sign * 3.0, sign * 11.0)),
            ('SK_Abduct140', 1.00, hum140,                 (0.0, sign * 8.0, sign * 28.0), (0.0, -sign * 5.0, sign * 18.0)),
        )
        for sk_name, s_val, hum_deg, scap_deg, clav_deg in pose_cfgs:
            if sk_name not in sk.key_blocks:
                continue
            kb = sk.key_blocks[sk_name]
            reset_arm_pose(arm_obj)
            arm_obj.pose.bones['Humerus' + sfx].rotation_quaternion = Euler(tuple(math.radians(a) for a in hum_deg), 'YXZ').to_quaternion()
            arm_obj.pose.bones['Scapula' + sfx].rotation_quaternion = Euler(tuple(math.radians(a) for a in scap_deg), 'XYZ').to_quaternion()
            arm_obj.pose.bones['Clavicle' + sfx].rotation_quaternion = Euler(tuple(math.radians(a) for a in clav_deg), 'YXZ').to_quaternion()
            depsgraph.update()

            eval_obj = obj.evaluated_get(depsgraph)
            em = eval_obj.to_mesh()
            mw = eval_obj.matrix_world
            p_dqs = [mw @ v.co for v in em.vertices]
            eval_obj.to_mesh_clear()
            inv_mats = build_skin_3x3_inv(obj, arm_obj)

            deltas_p = [Vector((0.0, 0.0, 0.0)) for _ in range(n)]
            for i, p in enumerate(p_dqs):
                gx_p, gy_p, gz_p = blender_to_gltf(p)
                ax_p = abs(gx_p)
                dx_g, dy_g, dz_g = 0.0, 0.0, 0.0
                if role_k == 'pec':
                    x_lim = 0.148 + 0.044 * smoothstep(gy_p, 1.24, 1.40)
                    if ax_p > x_lim:
                        dx_g -= sign * (ax_p - x_lim) * 0.90
                    if ax_p > 0.105 and gy_p < 1.345 and gz_p > 0.055:
                        m_shelf = smoothstep(ax_p, 0.105, 0.155) * (1.0 - smoothstep(gy_p, 1.30, 1.345))
                        dz_g -= (gz_p - 0.055) * 0.72 * m_shelf
                    m_clav = smoothstep(ax_p, 0.080, 0.145) * smoothstep(gy_p, 1.31, 1.36)
                    if m_clav > 1e-4:
                        dy_g += 0.0030 * s_val * m_clav
                else:
                    if role_k == 'teres_major':
                        x_lim = 0.148 + 0.036 * smoothstep(gy_p, 1.24, 1.40)
                    elif role_k == 'teres_minor':
                        x_lim = 0.154 + 0.036 * smoothstep(gy_p, 1.28, 1.42)
                    else:  # subscap
                        x_lim = 0.145 + 0.038 * smoothstep(gy_p, 1.24, 1.40)
                    if ax_p > x_lim:
                        over = ax_p - x_lim
                        dx_g -= sign * over * 0.92
                        if role_k == 'teres_major' and gz_p < -0.025:
                            dz_g += min(0.014, over * 0.35)
                deltas_p[i] = Vector((dx_g, -dz_g, dy_g))

            deltas_p = diffuse_vectors(deltas_p, nbrs, passes=6, factor=0.50)
            p_target = [p_dqs[i] + deltas_p[i] for i in range(n)]
            p_target = clamp_sk_outside_bvh(p_target, p_dqs, skel_bvh, min_clear=0.0020, max_push=0.005)

            for i in range(n):
                d_rest = inv_mats[i] @ (p_target[i] - p_dqs[i])
                if d_rest.length > cap_m:
                    d_rest = d_rest.normalized() * cap_m
                kb.data[i].co = basis[i] + d_rest

        reset_arm_pose(arm_obj)
        if am:
            am.use_deform_preserve_volume = prev_dqs
        depsgraph.update()
        return

    for sk_name, s_val in (('SK_Abduct90', 0.60), ('SK_Abduct140', 1.00)):
        if sk_name not in sk.key_blocks:
            continue
        kb = sk.key_blocks[sk_name]
        deltas = [kb.data[i].co - basis[i] for i in range(n)]

        if mid in ('STR-MUS-0017', 'STR-MUS-0018'):  # Deltoid
            adj = [Vector((0.0, 0.0, 0.0)) for _ in range(n)]
            for i in range(n):
                gx, gy, gz = blender_to_gltf(basis[i])
                ax = abs(gx)
                # Soften excessive lateral-acromial vertical compression at 140 deg
                m_acro = smoothstep(ax, 0.145, 0.195) * smoothstep(gy, 1.28, 1.37) * (1.0 - smoothstep(gy, 1.40, 1.425))
                if sk_name == 'SK_Abduct140' and m_acro > 1e-4:
                    scale_f = 1.0 - 0.22 * m_acro
                    deltas[i] *= scale_f
                # Close posterior spinal deltoid <-> infraspinatus scapular boundary
                m_post = (
                    smoothstep(-gz, 0.044, 0.068)
                    * smoothstep(gy, 1.310, 1.350)
                    * (1.0 - smoothstep(gy, 1.385, 1.415))
                )
                if m_post > 1e-4:
                    dx_g = -sign * 0.0042 * s_val * m_post
                    dy_g = -0.0030 * s_val * m_post
                    dz_g = -0.0036 * s_val * m_post
                    adj[i] = Vector((dx_g, -dz_g, dy_g))
            adj = diffuse_vectors(adj, nbrs, passes=5, factor=0.50)
            deltas = [deltas[i] + adj[i] for i in range(n)]

        elif mid in ('STR-MUS-0164', 'STR-MUS-0165'):  # Infraspinatus
            adj = [Vector((0.0, 0.0, 0.0)) for _ in range(n)]
            for i in range(n):
                gx, gy, gz = blender_to_gltf(basis[i])
                ax = abs(gx)
                m_lat = (
                    smoothstep(ax, 0.112, 0.155)
                    * smoothstep(gy, 1.315, 1.355)
                    * smoothstep(-gz, 0.042, 0.072)
                )
                if m_lat > 1e-4:
                    dx_g = +sign * 0.0020 * s_val * m_lat
                    dy_g = +0.0024 * s_val * m_lat
                    dz_g = -0.0028 * s_val * m_lat
                    adj[i] = Vector((dx_g, -dz_g, dy_g))
            adj = diffuse_vectors(adj, nbrs, passes=4, factor=0.50)
            deltas = [deltas[i] + adj[i] for i in range(n)]

        final_coords = [basis[i] + deltas[i] for i in range(n)]
        final_coords = clamp_sk_outside_bvh(final_coords, basis, skel_bvh, min_clear=0.0018, max_push=0.005)
        for i in range(n):
            d = final_coords[i] - basis[i]
            if d.length > 0.095:
                d = d.normalized() * 0.095
            kb.data[i].co = basis[i] + d


def build_skel_bvh():
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    imported = [o for o in bpy.data.objects if o not in before]
    keep_set = set(SKEL_SHOULDER_NODES)
    col_dups = []
    for o in imported:
        if o.type == 'MESH' and o.name in keep_set:
            d = o.copy()
            d.data = o.data.copy()
            d.data.transform(o.matrix_world)
            d.parent = None
            d.matrix_world = Matrix.Identity(4)
            bpy.context.collection.objects.link(d)
            col_dups.append(d)
    for o in imported:
        me_o = o.data if o.type == 'MESH' else None
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o and me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    if not col_dups:
        return None
    bpy.ops.object.select_all(action='DESELECT')
    for d in col_dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = col_dups[0]
    if len(col_dups) > 1:
        bpy.ops.object.join()
    tmp = bpy.context.view_layer.objects.active
    rem = tmp.modifiers.new(name='VoxelSkel', type='REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = 0.0022
    bpy.ops.object.modifier_apply(modifier=rem.name)
    m = tmp.data
    bvh = BVHTree.FromPolygons([v.co for v in m.vertices], [list(p.vertices) for p in m.polygons], all_triangles=False)
    bpy.data.objects.remove(tmp, do_unlink=True)
    if m.users == 0:
        bpy.data.meshes.remove(m)
    return bvh


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    id_to_reg = parse_id_to_region(CONFIG_JS)

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=SRC_GLB)

    arm_obj = bpy.data.objects.get('AnatoPose_Rig')
    if arm_obj is None:
        raise RuntimeError('AnatoPose_Rig missing in source GLB')

    keep_bones = set(KEEP_BONES)
    pack_meshes = []
    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            continue
        base_id = o.name.split('_')[0].split('.')[0]
        reg = id_to_reg.get(base_id)
        if o.parent == arm_obj and reg in ('chest', 'shoulder'):
            o.name = base_id
            pack_meshes.append(o)
        else:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me and me.users == 0:
                bpy.data.meshes.remove(me)

    # Prune Armature to flat 8-bone Chest/Shoulder set
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    for eb in list(arm_obj.data.edit_bones):
        if eb.name not in keep_bones:
            arm_obj.data.edit_bones.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')

    skel_bvh = build_skel_bvh()

    stripped_sk = 0
    for obj in pack_meshes:
        mid = obj.name
        side = 'left' if int(mid.split('-')[-1]) % 2 == 0 or mid in ('STR-MUS-0017', 'STR-MUS-0395') else 'right'
        # Use exact side from left/right pair parity in chest_shoulder
        left_ids = {'STR-MUS-0382', 'STR-MUS-0284', 'STR-MUS-0394', 'STR-MUS-0017', 'STR-MUS-0416', 'STR-MUS-0164', 'STR-MUS-0396', 'STR-MUS-0428', 'STR-MUS-0426'}
        side = 'left' if mid in left_ids else 'right'

        for vg in list(obj.vertex_groups):
            if vg.name not in keep_bones:
                obj.vertex_groups.remove(vg)

        nbrs = build_nbrs(obj.data)
        if mid in ('STR-MUS-0382', 'STR-MUS-0383'):
            rebalance_pectoralis_weights(obj, side)
            laplacian_smooth_weights(obj, nbrs, passes=6, factor=0.50)
        elif mid in ('STR-MUS-0017', 'STR-MUS-0018'):
            laplacian_smooth_weights(obj, nbrs, passes=6, factor=0.50)
        elif mid in ('STR-MUS-0426', 'STR-MUS-0427'):
            rebalance_teres_major_weights(obj, side)
            laplacian_smooth_weights(obj, nbrs, passes=6, factor=0.50)
        else:
            laplacian_smooth_weights(obj, nbrs, passes=3, factor=0.45)

        refine_abduction_shape_keys(obj, mid, side, nbrs, skel_bvh, arm_obj=arm_obj)
        stripped_sk += strip_zero_shape_keys(obj, eps_m=0.00005)
        for mod in obj.modifiers:
            if mod.type == 'ARMATURE':
                mod.use_deform_preserve_volume = False

    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj in pack_meshes:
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
        export_morph_normal=False,
        export_morph_tangent=False,
        export_draco_mesh_compression_enable=True,
        export_draco_mesh_compression_level=6,
    )
    raw_mb = os.path.getsize(OUT_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(OUT_GLB)
    opt_mb = os.path.getsize(OUT_GLB) / (1024 * 1024)
    print(
        f'[ChestShoulderWave1] SUCCESS! {len(pack_meshes)} meshes, {len(arm_obj.data.bones)} bones, '
        f'strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt} | noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB'
    )


if __name__ == '__main__':
    main()
