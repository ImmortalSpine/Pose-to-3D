"""
AnatoPose / ATLAS - Wave 2 Arm & Forearm Refinement Builder (v34.0)

Reads the canonical backup `z-anatomy-muscles-rigged.glb` (never modifying it in place),
extracts the 48 `arm` + `forearm` SkinnedMeshes and 11 flat bones (`Root`, `Scapula_L/R`,
`Humerus_L/R`, `Ulna_L/R`, `Radius_L/R`, `Hand_L/R`), applies Wave 2 anatomical fixes:
  1. Orthogonalizes `SK_Elbow120`, `SK_Pronate90`, and `SK_Pronate160` into pure additive
     corrective deltas relative to `SK_RestClean`, so `muscleEngine.js` can apply
     `SK_RestClean=1.0 + SK_Elbow120 + SK_Pronate90/160` simultaneously without killing
     pronation correction during elbow flexion.
  2. Applies 4-pass topological Laplacian weight smoothing (top-4 renormalized) across
     multi-bone elbow/forearm muscles to soften Ulna <-> Radius candy-wrapper transitions.
  3. Reinforces `SK_Elbow120` posterior olecranon wrap & posed 120-deg bone BVH clearance on
     `Triceps brachii` (`STR-MUS-0208/0209`) and `Anconeus` (`STR-MUS-0025/0026`) so the
     olecranon tip never pokes through during deep flexion.
  4. Reinforces `SK_Pronate160` posed 155-deg bone BVH clearance across all forearm muscles
     and relaxes transverse mid-belly stretch on `Pronator quadratus` (`STR-MUS-0302/0303`).
  5. Recomputes transverse anatomical UV fiber coordinates on `Pronator quadratus`
     (`STR-MUS-0302/0303`) so striations run horizontally between Ulna and Radius.
  6. Strips zero-delta shape keys, exports `muscles/arm_forearm.glb` (Draco level 6,
     `export_morph_normal=False`), and quantizes morph deltas to aligned INT16.
"""

import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Quaternion, Euler

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)

from split_and_optimize_muscles import (
    parse_id_to_region,
    strip_zero_shape_keys,
    quantize_glb_morph_positions,
)
from build_hybrid_muscles import (
    SKEL_GLB,
    OUT_GLB as RIGGED_SRC_GLB,
    CONFIG_JS,
    PIVOTS_M,
    parse_muscle_config,
    gltf_to_blender,
    clamp,
    smoothstep,
    bake_object_world_scale,
    bone_name_for_role,
    reset_pose,
    euler_gltf_to_bone_quat,
    get_align_quats,
    eval_object_world_verts,
    build_mesh_neighbors,
    eval_solid_bvh,
    resolve_against_bvh,
    build_rigged_skin_3x3_inv,
)

ROOT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))
OUT_DIR = os.path.join(ROOT_DIR, 'muscles')
OUT_GLB = os.path.join(OUT_DIR, 'arm_forearm.glb')

KEEP_BONES = [
    'Root',
    'Scapula_L', 'Scapula_R',
    'Humerus_L', 'Humerus_R',
    'Ulna_L', 'Ulna_R',
    'ForearmRoll1_L', 'ForearmRoll1_R',
    'ForearmRoll2_L', 'ForearmRoll2_R',
    'Radius_L', 'Radius_R',
    'Hand_L', 'Hand_R',
]


def set_arm_limb_pose(arm_obj, side, arm_roll=0.12, arm_pitch=0.0, arm_yaw=0.0, elbow_flex=0.0, forearm_twist=0.0):
    reset_pose(arm_obj)
    sign = 1.0 if side == 'left' else -1.0
    suf = '_L' if side == 'left' else '_R'
    q_align_arm, q_align_fore = get_align_quats(side)

    q_gh = euler_gltf_to_bone_quat('YXZ', arm_pitch, arm_yaw, arm_roll)
    q_hum_world = q_gh @ q_align_arm

    pb_hum = arm_obj.pose.bones['Humerus' + suf]
    pb_hum.location = Vector((0.0, 0.0, 0.0))
    pb_hum.rotation_mode = 'QUATERNION'
    pb_hum.rotation_quaternion = q_hum_world

    p_sh = Vector(PIVOTS_M['humerus_' + ('l' if side == 'left' else 'r')])
    p_el = Vector(PIVOTS_M['ulna_' + ('l' if side == 'left' else 'r')])
    p_rp = Vector(PIVOTS_M['radius_' + ('l' if side == 'left' else 'r')])
    p_wr = Vector(PIVOTS_M['hand_' + ('l' if side == 'left' else 'r')])
    p_ud = Vector((sign * 0.245, 0.858, 0.011))

    arm_len = (p_el - p_sh).length
    el_cur = p_sh + (q_gh @ Vector((0, -arm_len, 0)))

    q_elbow_local = euler_gltf_to_bone_quat('XYZ', -elbow_flex, 0.0, 0.0)
    q_el_frame = q_gh @ q_elbow_local
    q_ulna_world = q_el_frame @ q_align_fore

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
    for roll_name, frac in ((f'ForearmRoll1{suf}', 1.0 / 3.0), (f'ForearmRoll2{suf}', 2.0 / 3.0)):
        if roll_name in arm_obj.pose.bones:
            q_roll_el = Quaternion(pron_axis_el, -sign * forearm_twist * frac)
            pb_roll = arm_obj.pose.bones[roll_name]
            pb_roll.location = rad_cur - p_rp
            pb_roll.rotation_mode = 'QUATERNION'
            pb_roll.rotation_quaternion = (q_el_frame @ q_roll_el) @ q_align_fore

    q_rad_frame = q_el_frame @ q_pron_el
    q_rad_world = q_rad_frame @ q_align_fore

    pb_rad = arm_obj.pose.bones['Radius' + suf]
    pb_rad.location = rad_cur - p_rp
    pb_rad.rotation_mode = 'QUATERNION'
    pb_rad.rotation_quaternion = q_rad_world

    wr_cur = rad_cur + (q_rad_frame @ (wr_el - rad_prox_el))
    pb_hand = arm_obj.pose.bones['Hand' + suf]
    pb_hand.location = wr_cur - p_wr
    pb_hand.rotation_mode = 'QUATERNION'
    pb_hand.rotation_quaternion = q_rad_world


def laplacian_smooth_weights(obj, nbrs, passes=4, factor=0.45):
    me = obj.data
    n = len(me.vertices)
    vg_names = [vg.name for vg in obj.vertex_groups]
    if len(vg_names) <= 1:
        return

    cur = []
    for v in me.vertices:
        d = {}
        for g in v.groups:
            if g.weight > 1e-5:
                d[vg_names[g.group]] = g.weight
        if not d:
            d = {vg_names[0]: 1.0}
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


def orthogonalize_shape_keys_to_rest_clean(obj):
    """
    Convert `SK_Elbow120`, `SK_Pronate90`, `SK_Pronate160` from absolute-from-Basis targets
    (which include `SK_RestClean`) into pure additive deltas relative to `SK_RestClean`,
    allowing `SK_RestClean=1.0 + SK_Elbow120 + SK_Pronate90/160` to sum cleanly.
    """
    sk = obj.data.shape_keys
    if not sk or 'Basis' not in sk.key_blocks or 'SK_RestClean' not in sk.key_blocks:
        return
    basis = [d.co.copy() for d in sk.key_blocks['Basis'].data]
    rest_clean = [d.co.copy() for d in sk.key_blocks['SK_RestClean'].data]
    n = len(basis)
    for kname in ('SK_Elbow120', 'SK_Pronate90', 'SK_Pronate160'):
        if kname not in sk.key_blocks:
            continue
        kb = sk.key_blocks[kname]
        for i in range(n):
            kb.data[i].co = basis[i] + (kb.data[i].co - rest_clean[i])
        kb.value = 0.0


def fix_pronator_quadratus_uv(obj, side):
    """Align `Pronator quadratus` V axis strictly along transverse Ulna -> Radius fibers."""
    sign = 1.0 if side == 'left' else -1.0
    p_orig = gltf_to_blender([sign * 0.244, 0.885, 0.010])
    p_ins = gltf_to_blender([sign * 0.278, 0.885, 0.014])
    v_trans = (p_ins - p_orig).normalized()

    p_el = gltf_to_blender(PIVOTS_M['ulna_' + ('l' if side == 'left' else 'r')])
    p_wr = gltf_to_blender(PIVOTS_M['hand_' + ('l' if side == 'left' else 'r')])
    fore_axis = (p_wr - p_el).normalized()
    # Orthogonalize fore_axis against v_trans in the planar sheet
    u_axis = (fore_axis - v_trans * fore_axis.dot(v_trans)).normalized()

    me = obj.data
    verts = me.vertices
    proj_v = [(v.co - p_orig).dot(v_trans) for v in verts]
    proj_u = [(v.co - p_orig).dot(u_axis) for v in verts]
    v_min, v_max = min(proj_v), max(proj_v)
    u_min, u_max = min(proj_u), max(proj_u)
    v_span = max(0.008, v_max - v_min)
    u_span = max(0.008, u_max - u_min)

    t_vals = [clamp((pv - v_min) / v_span, 0.0, 1.0) for pv in proj_v]
    u_vals = [clamp((pu - u_min) / u_span, 0.0, 1.0) * 0.90 for pu in proj_u]

    while len(me.uv_layers) > 0:
        me.uv_layers.remove(me.uv_layers[0])
    uv_layer = me.uv_layers.new(name='UVMap')
    for poly in me.polygons:
        for loop_idx in poly.loop_indices:
            vi = me.loops[loop_idx].vertex_index
            uv_layer.data[loop_idx].uv = (u_vals[vi], t_vals[vi])
    me.update()
    return t_vals


def build_rigged_arm_skel_colliders(arm_obj):
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    imported = [o for o in bpy.data.objects if o not in before]
    skel_by_name = {}
    for o in imported:
        if o.type == 'MESH':
            bake_object_world_scale(o, 1.0)
            skel_by_name[o.name] = o

    colliders = {}
    for side, s in (('left', 'l'), ('right', 'r')):
        parts = []
        for sk_nm, bn in (
            (f'scapula_{s}', bone_name_for_role('scapula', side)),
            (f'humerus_{s}', bone_name_for_role('humerus', side)),
            (f'ulna_{s}', bone_name_for_role('ulna', side)),
            (f'radius_{s}', bone_name_for_role('radius', side)),
        ):
            if sk_nm not in skel_by_name:
                continue
            cp = skel_by_name[sk_nm].copy()
            cp.data = skel_by_name[sk_nm].data.copy()
            bpy.context.collection.objects.link(cp)
            vg = cp.vertex_groups.new(name=bn)
            vg.add(list(range(len(cp.data.vertices))), 1.0, 'REPLACE')
            parts.append(cp)

        bpy.ops.object.select_all(action='DESELECT')
        for p in parts:
            p.select_set(True)
        bpy.context.view_layer.objects.active = parts[0]
        if len(parts) > 1:
            bpy.ops.object.join()
        l0 = bpy.context.view_layer.objects.active
        l0.name = f'_Wave2Skel_{side}'
        l0.parent = arm_obj
        am = l0.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = True
        colliders[side] = l0

    for o in imported:
        me_o = o.data if o.type == 'MESH' else None
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o and me_o.users == 0:
            bpy.data.meshes.remove(me_o)
    return colliders


def compute_posed_normals(verts, polys):
    normals = [Vector((0.0, 0.0, 0.0)) for _ in range(len(verts))]
    for poly in polys:
        if len(poly) < 3:
            continue
        fn = (verts[poly[1]] - verts[poly[0]]).cross(verts[poly[2]] - verts[poly[0]])
        for vi in poly:
            normals[vi] += fn
    for n in normals:
        if n.length > 1e-8:
            n.normalize()
        else:
            n.y = 1.0
    return normals


def diffuse_vectors(vecs, nbrs, passes=6, factor=0.52):
    cur = [v.copy() for v in vecs]
    for _ in range(passes):
        nxt = list(cur)
        for i, nb in enumerate(nbrs):
            if nb:
                avg = sum((cur[j] for j in nb), Vector()) / len(nb)
                nxt[i] = cur[i].lerp(avg, factor)
        cur = nxt
    return cur


def compute_t_vals_for_tmpl(obj, tmpl, side):
    sign = 1.0 if side == 'left' else -1.0
    p0 = gltf_to_blender([sign * tmpl['originM'][0], tmpl['originM'][1], tmpl['originM'][2]])
    p1 = gltf_to_blender([sign * tmpl['insertM'][0], tmpl['insertM'][1], tmpl['insertM'][2]])
    ax = p1 - p0
    ax = Vector((0, 0, -1)) if ax.length < 1e-4 else ax.normalized()
    proj = [(v.co - p0).dot(ax) for v in obj.data.vertices]
    pmin, pmax = min(proj), max(proj)
    span = max(0.01, pmax - pmin)
    return [clamp((p - pmin) / span, 0.0, 1.0) for p in proj]


def reinforce_posed_morph(
    obj, arm_obj, sk_name, skel_bvh, t_vals, nbrs, polys, clear_m, cap_m,
    olecranon_side=None, relax_passes=0,
    t_lo=0.04, t_hi=0.96, max_push_m=0.009, blend=0.95, diff_passes=6, post_rest_smooth=0,
):
    sk = obj.data.shape_keys
    if not sk or sk_name not in sk.key_blocks or 'Basis' not in sk.key_blocks:
        return
    kb = sk.key_blocks[sk_name]
    kb_rest = sk.key_blocks.get('SK_RestClean')

    for block in sk.key_blocks:
        if block.name != 'Basis':
            block.value = 0.0
    if kb_rest is not None:
        kb_rest.value = 1.0
    kb.value = 1.0

    am = obj.modifiers.get('Armature')
    if am:
        am.use_deform_preserve_volume = True

    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()

    p_dqs = eval_object_world_verts(obj, depsgraph)
    inv_mats = build_rigged_skin_3x3_inv(obj, arm_obj)
    n = len(p_dqs)
    p_target = [p.copy() for p in p_dqs]

    # Optional olecranon posterior-inferior wrap cushion for Triceps / Anconeus in SK_Elbow120
    if olecranon_side is not None:
        sign = 1.0 if olecranon_side == 'left' else -1.0
        # Compute posed elbow pivot in Blender space from Ulna pivot offset
        p_el_gltf = PIVOTS_M['ulna_' + ('l' if olecranon_side == 'left' else 'r')]
        pb_ulna = arm_obj.pose.bones['Ulna_' + ('L' if olecranon_side == 'left' else 'R')]
        el_posed_gltf = [p_el_gltf[0] + pb_ulna.location.x, p_el_gltf[1] + pb_ulna.location.y, p_el_gltf[2] + pb_ulna.location.z]
        el_bl = gltf_to_blender(el_posed_gltf)
        norms = compute_posed_normals(p_target, polys)
        cush = [Vector((0.0, 0.0, 0.0)) for _ in range(n)]
        for i, p in enumerate(p_target):
            d_el = (p - el_bl).length
            if d_el < 0.056:
                m_el = 1.0 - smoothstep(d_el, 0.018, 0.056)
                # Push outward along posed normal + posterior (-Z glTF = +Y Blender)
                n_post = (norms[i] + Vector((0.0, 0.55, -0.25))).normalized()
                cush[i] = n_post * (0.0042 * m_el)
        cush = diffuse_vectors(cush, nbrs, passes=6, factor=0.52)
        p_target = [p_target[i] + cush[i] for i in range(n)]

    # Optional transverse relaxation (tames Pronator quadratus 1.61x over-stretch)
    if relax_passes > 0:
        cur = [p.copy() for p in p_target]
        for _ in range(relax_passes):
            nxt = list(cur)
            for i in range(n):
                nb = nbrs[i]
                if not nb:
                    continue
                w = smoothstep(t_vals[i], 0.14, 0.34) * (1.0 - smoothstep(t_vals[i], 0.66, 0.86))
                if w > 1e-3:
                    avg = sum((cur[j] for j in nb), Vector()) / len(nb)
                    nxt[i] = cur[i].lerp(avg, 0.42 * w)
            cur = nxt
        p_target = cur

    # Strict posed bone BVH push-out
    p_target = resolve_against_bvh(
        p_target, t_vals, nbrs, skel_bvh, clear_m,
        t_lo=t_lo, t_hi=t_hi, max_dist_m=0.025, max_push_m=max_push_m,
        mode='outside', blend=blend, diff_passes=diff_passes,
    )

    # Map residual posed correction back into shape key relative to Basis
    basis_block = obj.data.shape_keys.key_blocks['Basis']
    new_deltas = []
    for i in range(n):
        cur_delta = kb.data[i].co - basis_block.data[i].co
        d_posed = p_target[i] - p_dqs[i]
        if d_posed.length >= 1e-6:
            d_rest = inv_mats[i] @ d_posed
            cur_delta = cur_delta + d_rest
            if cur_delta.length > cap_m:
                cur_delta = cur_delta.normalized() * cap_m
        new_deltas.append(cur_delta)
    if post_rest_smooth > 0:
        new_deltas = diffuse_vectors(new_deltas, nbrs, passes=post_rest_smooth, factor=0.45)
        for i in range(n):
            if new_deltas[i].length > cap_m:
                new_deltas[i] = new_deltas[i].normalized() * cap_m
    for i in range(n):
        kb.data[i].co = basis_block.data[i].co + new_deltas[i]

    for block in sk.key_blocks:
        if block.name != 'Basis':
            block.value = 0.0
    if am:
        am.use_deform_preserve_volume = False


def _smooth_profile_1d(vals, passes, keep_max=False):
    m = len(vals)
    cur = list(vals)
    for _ in range(passes):
        sm = []
        for b in range(m):
            prev_v = cur[max(0, b - 1)]
            next_v = cur[min(m - 1, b + 1)]
            v = prev_v * 0.25 + cur[b] * 0.5 + next_v * 0.25
            sm.append(max(cur[b], v) if keep_max else v)
        cur = sm
    return cur


def _smooth_vec_bins(vecs, passes):
    m = len(vecs)
    cur = [v.copy() for v in vecs]
    for _ in range(passes):
        nxt = []
        for b in range(m):
            v = cur[max(0, b - 1)] * 0.25 + cur[b] * 0.5 + cur[min(m - 1, b + 1)] * 0.25
            nxt.append(v.normalized() if v.length > 1e-8 else cur[b].copy())
        cur = nxt
    return cur


def resolve_forearm_pronation_coherent(
    obj, arm_obj, sk_name, skel_bvh, rest_verts, rest_sds, side, t_vals, is_pq, clear_m, cap_m, pq_ulna_dir=None
):
    """Lift penetrating forearm slices coherently along smoothed cross-sectional outward vectors."""
    sk = obj.data.shape_keys
    if not sk or sk_name not in sk.key_blocks or 'Basis' not in sk.key_blocks:
        return
    kb = sk.key_blocks[sk_name]
    kb_rest = sk.key_blocks.get('SK_RestClean')

    for block in sk.key_blocks:
        if block.name != 'Basis':
            block.value = 0.0
    if kb_rest is not None:
        kb_rest.value = 1.0
    kb.value = 1.0

    am = obj.modifiers.get('Armature')
    if am:
        am.use_deform_preserve_volume = True

    depsgraph = bpy.context.evaluated_depsgraph_get()
    depsgraph.update()

    p_dqs = eval_object_world_verts(obj, depsgraph)
    inv_mats = build_rigged_skin_3x3_inv(obj, arm_obj)
    n = len(p_dqs)

    sign = 1.0 if side == 'left' else -1.0
    s_char = 'l' if side == 'left' else 'r'
    suf = '_L' if side == 'left' else '_R'
    p_el_b = gltf_to_blender(PIVOTS_M['ulna_' + s_char])
    p_wr_b = gltf_to_blender(PIVOTS_M['hand_' + s_char])
    p_ud_b = gltf_to_blender([sign * 0.245, 0.858, 0.011])
    p_rad_b = gltf_to_blender(PIVOTS_M['radius_' + s_char])
    p_rd_b = gltf_to_blender([sign * 0.283, 0.858, 0.016])

    fore_vec = p_wr_b - p_el_b
    L_fore = max(0.05, fore_vec.length)
    u_fore = fore_vec.normalized()

    pose_mats = {}
    for pb in arm_obj.pose.bones:
        if pb.bone.use_deform:
            pose_mats[pb.name] = (pb.matrix @ pb.bone.matrix_local.inverted()).to_3x3()

    ax_fore_posed = (pose_mats[f'Ulna{suf}'] @ u_fore).normalized()

    n_bins = 8 if is_pq else 24
    bin_verts = [[] for _ in range(n_bins)]
    rest_rad_off = []
    s_fore = []
    sum_global = Vector((0.0, 0.0, 0.0))
    for i in range(n):
        rv = rest_verts[i]
        s_raw = (rv - p_el_b).dot(u_fore) / L_fore
        s_fore.append(s_raw)
        s_i = clamp(s_raw, 0.0, 1.0)
        b0 = (p_el_b.lerp(p_ud_b, s_i) + p_rad_b.lerp(p_rd_b, s_i)) * 0.5
        diff = rv - b0
        perp = diff - u_fore * diff.dot(u_fore)
        rest_rad_off.append(perp)
        sum_global += perp
        b = min(n_bins - 1, max(0, int(t_vals[i] * n_bins)))
        bin_verts[b].append(i)

    d_rest_global = sum_global.normalized() if sum_global.length > 1e-6 else Vector((0.0, -1.0, 0.0))

    d_rest = []
    for b in range(n_bins):
        v_b = sum((rest_rad_off[i] for i in bin_verts[b]), Vector((0.0, 0.0, 0.0)))
        if bin_verts[b]:
            v_b /= len(bin_verts[b])
        if v_b.length > 0.002:
            d_rest.append((v_b.normalized() * 0.75 + d_rest_global * 0.25).normalized())
        else:
            d_rest.append(d_rest_global.copy())
    d_rest = _smooth_vec_bins(d_rest, 4)

    if is_pq and pq_ulna_dir is not None:
        v_p = pose_mats[f'Ulna{suf}'] @ pq_ulna_dir
        v_p = v_p - ax_fore_posed * v_p.dot(ax_fore_posed)
        v_p = v_p.normalized() if v_p.length > 1e-6 else d_rest_global.copy()
        d_posed = [v_p.copy() for _ in range(n_bins)]
    else:
        vg_names = [vg.name for vg in obj.vertex_groups]
        me_verts = obj.data.vertices
        fallback_mat = pose_mats.get(f'ForearmRoll2{suf}', pose_mats[f'Radius{suf}'])
        d_posed = []
        for b in range(n_bins):
            m_accum = Matrix(((0.0, 0.0, 0.0), (0.0, 0.0, 0.0), (0.0, 0.0, 0.0)))
            w_accum = 0.0
            for i in bin_verts[b]:
                for g in me_verts[i].groups:
                    if g.weight < 1e-5:
                        continue
                    bn = vg_names[g.group]
                    if bn in pose_mats:
                        m_accum += pose_mats[bn] * g.weight
                        w_accum += g.weight
            m_bin = (m_accum * (1.0 / w_accum)) if w_accum > 1e-4 else fallback_mat
            v_p = m_bin @ d_rest[b]
            v_p = v_p - ax_fore_posed * v_p.dot(ax_fore_posed)
            d_posed.append(v_p.normalized() if v_p.length > 1e-6 else d_rest[b].copy())
        d_posed = _smooth_vec_bins(d_posed, 2)

    if is_pq:
        w_end = [0.60 + 0.40 * math.sin(math.pi * clamp(t, 0.0, 1.0)) for t in t_vals]
    else:
        w_end = [
            smoothstep(t_vals[i], 0.02, 0.12)
            * (1.0 - smoothstep(t_vals[i], 0.88, 0.98))
            * (1.0 - 0.50 * smoothstep(s_fore[i], 0.78, 0.95))
            * (1.0 - smoothstep(s_fore[i], 0.97, 1.05))
            for i in range(n)
        ]

    shift = [0.0] * n_bins

    def sample_shift_vec(t):
        u = clamp(t, 0.0, 1.0) * (n_bins - 1)
        i0 = min(n_bins - 2, int(math.floor(u)))
        f = u - i0
        return (d_posed[i0] * shift[i0]) * (1.0 - f) + (d_posed[i0 + 1] * shift[i0 + 1]) * f

    for it in range(12):
        bin_add = [0.0] * n_bins
        for i in range(n):
            we = w_end[i]
            if we <= 0.15:
                continue
            p_cur = p_dqs[i] + sample_shift_vec(t_vals[i]) * we
            loc, norm, _, _ = skel_bvh.find_nearest(p_cur, 0.025)
            if loc is None:
                continue
            sd = (p_cur - loc).dot(norm)
            rsd = rest_sds[i]
            target_c = min(clear_m, rsd + 0.0005) if rsd < 0.0 else clear_m
            if sd < target_c:
                b = min(n_bins - 1, max(0, int(t_vals[i] * n_bins)))
                proj = norm.dot(d_posed[b])
                raw_need = ((target_c - sd) / max(0.40, proj)) if proj > 0.25 else ((target_c - sd) + 0.0035)
                step_need = min(0.0040, (raw_need / max(0.45, we)) * 0.80)
                if step_need > bin_add[b]:
                    bin_add[b] = step_need
                if b > 0 and 0.5 * step_need > bin_add[b - 1]:
                    bin_add[b - 1] = 0.5 * step_need
                if b < n_bins - 1 and 0.5 * step_need > bin_add[b + 1]:
                    bin_add[b + 1] = 0.5 * step_need
        if max(bin_add) < 1e-5:
            break
        for b in range(n_bins):
            shift[b] = min(cap_m, shift[b] + bin_add[b])
        shift = _smooth_profile_1d(shift, 2, keep_max=(it < 10))

    shift = _smooth_profile_1d(shift, 3, keep_max=False)

    basis_block = sk.key_blocks['Basis']
    for i in range(n):
        d_posed_v = sample_shift_vec(t_vals[i]) * w_end[i]
        if d_posed_v.length >= 1e-6:
            d_rest_v = inv_mats[i] @ d_posed_v
            if d_rest_v.length > cap_m:
                d_rest_v = d_rest_v.normalized() * cap_m
        else:
            d_rest_v = Vector((0.0, 0.0, 0.0))
        kb.data[i].co = basis_block.data[i].co + d_rest_v

    for block in sk.key_blocks:
        if block.name != 'Basis':
            block.value = 0.0
    if am:
        am.use_deform_preserve_volume = False


def roll_chain_weights(u, suf):
    """Distribute normalized roll fraction u in [0, 1] across adjacent stops of the 4-bone forearm chain."""
    chain = (f'Ulna{suf}', f'ForearmRoll1{suf}', f'ForearmRoll2{suf}', f'Radius{suf}')
    s = clamp(u, 0.0, 1.0) * 3.0
    i0 = min(2, int(math.floor(s)))
    frac = s - i0
    out = {}
    if 1.0 - frac > 1e-5:
        out[chain[i0]] = 1.0 - frac
    if frac > 1e-5:
        out[chain[i0 + 1]] = frac
    return out


def assign_unified_forearm_roll_weights(obj, tmpl, side):
    """Replace divergent Ulna/Radius binary weights with a coherent 4-stop antebrachial-fascia twist gradient."""
    sign = 1.0 if side == 'left' else -1.0
    s_char = 'l' if side == 'left' else 'r'
    suf = '_L' if side == 'left' else '_R'
    key = tmpl['key']

    req_bones = (f'Humerus{suf}', f'Ulna{suf}', f'ForearmRoll1{suf}', f'ForearmRoll2{suf}', f'Radius{suf}', f'Hand{suf}')
    for bn in req_bones:
        if bn not in obj.vertex_groups:
            obj.vertex_groups.new(name=bn)

    p_el_b = gltf_to_blender(PIVOTS_M['ulna_' + s_char])
    p_wr_b = gltf_to_blender(PIVOTS_M['hand_' + s_char])
    fore_vec = p_wr_b - p_el_b
    L_fore = max(0.05, fore_vec.length)
    u_fore = fore_vec.normalized()

    p_ud_b = gltf_to_blender([sign * 0.245, 0.858, 0.011])
    p_rad_b = gltf_to_blender(PIVOTS_M['radius_' + s_char])
    p_rd_b = gltf_to_blender([sign * 0.283, 0.858, 0.016])

    p0_pt = gltf_to_blender([sign * tmpl['originM'][0], tmpl['originM'][1], tmpl['originM'][2]])
    p1_pt = gltf_to_blender([sign * tmpl['insertM'][0], tmpl['insertM'][1], tmpl['insertM'][2]])
    pt_vec = p1_pt - p0_pt
    L_pt = max(0.02, pt_vec.length)
    u_pt = pt_vec.normalized()

    radial_keys = ('brachioradialis', 'ecrl', 'ecrb', 'abductor_pollicis_longus', 'extensor_pollicis_brevis')
    central_keys = (
        'extensor_digitorum', 'extensor_digiti_minimi', 'extensor_pollicis_longus', 'extensor_indicis',
        'flexor_carpi_radialis', 'palmaris_longus', 'flexor_digitorum_superficialis',
    )
    ulnar_keys = ('extensor_carpi_ulnaris', 'flexor_carpi_ulnaris')
    humeral_origin_keys = (
        'brachioradialis', 'ecrl', 'ecrb', 'extensor_digitorum', 'extensor_digiti_minimi', 'extensor_carpi_ulnaris',
        'pronator_teres', 'flexor_carpi_radialis', 'palmaris_longus', 'flexor_digitorum_superficialis', 'flexor_carpi_ulnaris',
    )
    no_hand_keys = ('brachioradialis', 'pronator_teres', 'supinator', 'pronator_quadratus')

    has_hum_orig = key in humeral_origin_keys
    has_hand_ins = key not in no_hand_keys

    me = obj.data
    n = len(me.vertices)
    for vg in obj.vertex_groups:
        vg.remove(list(range(n)))
    vg_map = {vg.name: vg for vg in obj.vertex_groups}

    soft_ramp = lambda x, a, b: 0.65 * clamp((x - a) / max(1e-5, b - a), 0.0, 1.0) + 0.35 * smoothstep(x, a, b)

    for vi, v in enumerate(me.vertices):
        s = clamp((v.co - p_el_b).dot(u_fore) / L_fore, -0.25, 1.15)
        if key in radial_keys:
            u_roll = soft_ramp(s, 0.06, 0.88)
        elif key in central_keys:
            u_roll = soft_ramp(s, 0.10, 0.92)
        elif key in ulnar_keys:
            u_roll = soft_ramp(s, 0.16, 0.95)
        elif key == 'flexor_pollicis_longus':
            u_roll = soft_ramp(s, 0.02, 0.28)
        elif key == 'flexor_digitorum_profundus':
            u_roll = soft_ramp(s, 0.42, 0.92)
        elif key == 'pronator_teres':
            t_pt = clamp((v.co - p0_pt).dot(u_pt) / L_pt, 0.0, 1.0)
            u_roll = soft_ramp(t_pt, 0.15, 0.92)
        else:
            # supinator & pronator_quadratus: full 0 -> 1 transverse ulna -> radius twist range
            a = clamp(s, 0.0, 1.0)
            pu = p_el_b.lerp(p_ud_b, a)
            pr = p_rad_b.lerp(p_rd_b, a)
            span = pr - pu
            t_tr = clamp((v.co - pu).dot(span) / max(1e-5, span.length_squared), 0.0, 1.0)
            u_roll = smoothstep(t_tr, 0.08, 0.92)

        w = roll_chain_weights(u_roll, suf)

        if has_hum_orig:
            w_hum = (1.0 - smoothstep(s, -0.02, 0.20)) if key in ('brachioradialis', 'ecrl') else (1.0 - smoothstep(s, -0.06, 0.14))
            if w_hum > 1e-4:
                rem = 1.0 - w_hum
                w = {bn: wt * rem for bn, wt in w.items()}
                w[f'Humerus{suf}'] = w_hum

        if has_hand_ins:
            rad_name = f'Radius{suf}'
            w_rad = w.get(rad_name, 0.0)
            if w_rad > 1e-4:
                w_hand = smoothstep(s, 0.88, 1.02)
                if w_hand > 1e-4:
                    take = w_rad * w_hand
                    w[rad_name] = w_rad - take
                    w[f'Hand{suf}'] = w.get(f'Hand{suf}', 0.0) + take

        items = sorted(((bn, wt) for bn, wt in w.items() if wt > 1e-4), key=lambda kv: -kv[1])[:4]
        tot = sum(wt for _, wt in items) or 1.0
        for bn, wt in items:
            vg_map[bn].add([vi], wt / tot, 'REPLACE')


def migrate_biceps_to_roll1(obj, side):
    """Redirect distal biceps Radius weight onto ForearmRoll1 (33% twist) to prevent bicipital tuberosity corkscrew."""
    suf = '_L' if side == 'left' else '_R'
    rad_name = f'Radius{suf}'
    r1_name = f'ForearmRoll1{suf}'
    vg_rad = obj.vertex_groups.get(rad_name)
    if vg_rad is None:
        return
    vg_r1 = obj.vertex_groups.get(r1_name) or obj.vertex_groups.new(name=r1_name)
    r_idx = vg_rad.index
    for v in obj.data.vertices:
        for g in v.groups:
            if g.group == r_idx and g.weight > 1e-5:
                vg_r1.add([v.index], g.weight, 'ADD')
    obj.vertex_groups.remove(vg_rad)


def reset_pronation_shape_keys(obj):
    """Clear legacy broken-rig SK_Pronate90 / SK_Pronate160 deltas before clean 15-bone re-bake."""
    sk = obj.data.shape_keys
    if not sk or 'Basis' not in sk.key_blocks:
        return
    basis = [d.co.copy() for d in sk.key_blocks['Basis'].data]
    n = len(basis)
    for kname in ('SK_Pronate90', 'SK_Pronate160'):
        if kname not in sk.key_blocks:
            continue
        kb = sk.key_blocks[kname]
        for i in range(n):
            kb.data[i].co = basis[i]
        kb.value = 0.0


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    id_to_reg = parse_id_to_region(CONFIG_JS)
    templates = parse_muscle_config(CONFIG_JS)
    tmpl_by_id = {}
    for t in templates:
        if 'idLeft' in t:
            tmpl_by_id[t['idLeft']] = (t, 'left')
        if 'idRight' in t:
            tmpl_by_id[t['idRight']] = (t, 'right')

    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=RIGGED_SRC_GLB)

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
        if o.parent == arm_obj and reg in ('arm', 'forearm'):
            o.name = base_id
            pack_meshes.append(o)
        else:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me and me.users == 0:
                bpy.data.meshes.remove(me)

    # Prune Armature and insert ForearmRoll1/2 cloning Radius_L/R rest bones
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    eb_root = arm_obj.data.edit_bones.get('Root')
    for suf in ('_L', '_R'):
        eb_rad = arm_obj.data.edit_bones.get('Radius' + suf)
        if eb_rad is not None:
            for r_name in (f'ForearmRoll1{suf}', f'ForearmRoll2{suf}'):
                eb_new = arm_obj.data.edit_bones.new(r_name)
                eb_new.head = eb_rad.head.copy()
                eb_new.tail = eb_rad.tail.copy()
                eb_new.roll = eb_rad.roll
                eb_new.parent = eb_root
    for eb in list(arm_obj.data.edit_bones):
        if eb.name not in keep_bones:
            arm_obj.data.edit_bones.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')

    skel_colliders = build_rigged_arm_skel_colliders(arm_obj)

    nbr_cache = {}
    poly_cache = {}
    t_cache = {}
    for obj in pack_meshes:
        mid = obj.name
        tmpl, side = tmpl_by_id[mid]
        for vg in list(obj.vertex_groups):
            if vg.name not in keep_bones:
                obj.vertex_groups.remove(vg)

        nbrs = build_mesh_neighbors(obj.data)
        nbr_cache[mid] = nbrs
        poly_cache[mid] = [list(p.vertices) for p in obj.data.polygons]

        if tmpl['region'] == 'forearm':
            assign_unified_forearm_roll_weights(obj, tmpl, side)
        elif tmpl['key'] == 'biceps_brachii':
            migrate_biceps_to_roll1(obj, side)

        smooth_passes = 5 if (tmpl['region'] == 'forearm' or tmpl['key'] == 'biceps_brachii') else 4
        laplacian_smooth_weights(obj, nbrs, passes=smooth_passes, factor=0.45)
        orthogonalize_shape_keys_to_rest_clean(obj)
        if tmpl['region'] == 'forearm':
            reset_pronation_shape_keys(obj)

        if tmpl['key'] == 'pronator_quadratus':
            t_cache[mid] = fix_pronator_quadratus_uv(obj, side)
        else:
            t_cache[mid] = compute_t_vals_for_tmpl(obj, tmpl, side)

    depsgraph = bpy.context.evaluated_depsgraph_get()
    for side in ('left', 'right'):
        sign = 1.0 if side == 'left' else -1.0
        side_meshes = [o for o in pack_meshes if tmpl_by_id[o.name][1] == side]
        forearm_meshes = [o for o in side_meshes if tmpl_by_id[o.name][0]['region'] == 'forearm']

        # Baseline Rest 0-deg evaluation (bind pose with SK_RestClean=1.0) for rest geometry & rest_sds
        reset_pose(arm_obj)
        for obj in forearm_meshes:
            sk = obj.data.shape_keys
            if sk:
                for b in sk.key_blocks:
                    if b.name != 'Basis':
                        b.value = 0.0
                if 'SK_RestClean' in sk.key_blocks:
                    sk.key_blocks['SK_RestClean'].value = 1.0
            am = obj.modifiers.get('Armature')
            if am:
                am.use_deform_preserve_volume = True
        depsgraph.update()
        bvh_rest = eval_solid_bvh(skel_colliders[side], depsgraph, voxel_size=0.0022)
        rest_verts = {}
        rest_sds = {}
        for obj in forearm_meshes:
            rv = eval_object_world_verts(obj, depsgraph)
            rest_verts[obj.name] = rv
            sds = []
            for p in rv:
                loc, cn, _, _ = bvh_rest.find_nearest(p, 0.025)
                sds.append((p - loc).dot(cn) if loc is not None else 0.025)
            rest_sds[obj.name] = sds
            sk = obj.data.shape_keys
            if sk:
                for b in sk.key_blocks:
                    if b.name != 'Basis':
                        b.value = 0.0
            am = obj.modifiers.get('Armature')
            if am:
                am.use_deform_preserve_volume = False

        # 1. Posed 120-deg elbow flexion BVH -> reinforce Triceps brachii & Anconeus olecranon cover
        set_arm_limb_pose(arm_obj, side, arm_roll=sign * 0.12, elbow_flex=math.radians(120), forearm_twist=0.0)
        depsgraph.update()
        bvh_flex = eval_solid_bvh(skel_colliders[side], depsgraph, voxel_size=0.0022)
        for obj in side_meshes:
            tmpl, _ = tmpl_by_id[obj.name]
            if tmpl['key'] in ('triceps_brachii', 'anconeus'):
                reinforce_posed_morph(
                    obj, arm_obj, 'SK_Elbow120', bvh_flex,
                    t_cache[obj.name], nbr_cache[obj.name], poly_cache[obj.name],
                    clear_m=0.0026, cap_m=0.035, olecranon_side=side,
                )

        dorsal_ext_keys = (
            'extensor_digiti_minimi', 'extensor_indicis', 'extensor_carpi_ulnaris',
            'extensor_digitorum', 'extensor_pollicis_longus', 'abductor_pollicis_longus', 'extensor_pollicis_brevis',
        )

        # 2. Posed 90-deg pronation BVH -> bake coherent belly-slice clearance into SK_Pronate90
        set_arm_limb_pose(arm_obj, side, arm_roll=sign * 0.12, elbow_flex=0.0, forearm_twist=math.radians(90))
        depsgraph.update()
        bvh_p90 = eval_solid_bvh(skel_colliders[side], depsgraph, voxel_size=0.0022)
        for obj in forearm_meshes:
            tmpl, _ = tmpl_by_id[obj.name]
            if tmpl['key'] == 'supinator':
                continue
            is_pq = (tmpl['key'] == 'pronator_quadratus')
            cap90 = 0.019 if is_pq else (0.006 if tmpl['key'] in dorsal_ext_keys else 0.015)
            resolve_forearm_pronation_coherent(
                obj, arm_obj, 'SK_Pronate90', bvh_p90,
                rest_verts[obj.name], rest_sds[obj.name], side, t_cache[obj.name],
                is_pq=is_pq,
                clear_m=(0.0014 if is_pq else 0.0018),
                cap_m=cap90,
                pq_ulna_dir=(Vector((-sign * 0.82, -0.57, 0.0)).normalized() if is_pq else None),
            )

        # 3. Posed 155-deg pronation BVH -> bake coherent belly-slice clearance into SK_Pronate160
        set_arm_limb_pose(arm_obj, side, arm_roll=sign * 0.12, elbow_flex=math.radians(20), forearm_twist=math.radians(155))
        depsgraph.update()
        bvh_pron = eval_solid_bvh(skel_colliders[side], depsgraph, voxel_size=0.0022)
        for obj in forearm_meshes:
            tmpl, _ = tmpl_by_id[obj.name]
            if tmpl['key'] == 'supinator':
                continue
            is_pq = (tmpl['key'] == 'pronator_quadratus')
            if is_pq:
                cap160 = 0.024
            elif tmpl['key'] == 'flexor_digitorum_profundus':
                cap160 = 0.021
            elif tmpl['key'] in dorsal_ext_keys:
                cap160 = 0.006
            else:
                cap160 = 0.015
            resolve_forearm_pronation_coherent(
                obj, arm_obj, 'SK_Pronate160', bvh_pron,
                rest_verts[obj.name], rest_sds[obj.name], side, t_cache[obj.name],
                is_pq=is_pq,
                clear_m=(0.0014 if is_pq else 0.0018),
                cap_m=cap160,
                pq_ulna_dir=(Vector((0.0, -1.0, 0.0)) if is_pq else None),
            )

    reset_pose(arm_obj)
    depsgraph.update()
    for l0 in skel_colliders.values():
        me_l0 = l0.data
        bpy.data.objects.remove(l0, do_unlink=True)
        if me_l0 and me_l0.users == 0:
            bpy.data.meshes.remove(me_l0)

    stripped_sk = 0
    for obj in pack_meshes:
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
        f'[ArmForearmWave2] SUCCESS! {len(pack_meshes)} meshes, {len(arm_obj.data.bones)} bones, '
        f'strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt} | noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB'
    )


if __name__ == '__main__':
    main()
