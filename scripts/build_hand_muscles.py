"""
AnatoPose / ATLAS - Standalone Hand Intrinsic Muscle Pack Builder (v31.0)

Builds the 9th and final standalone regional GLB pack `muscles/hand.glb` containing:
- A flat 13-bone `AnatoPose_Rig` (`Root` + 12 deform bones `Hand_L/R`, `Thumb_MCP_L/R`,
  `Index_MCP_L/R`, `Middle_MCP_L/R`, `Ring_MCP_L/R`, `Little_MCP_L/R`, ALL parented
  directly to `Root` so `muscleEngine.js` syncs each world-relative transform without
  double-applying parent rotations).
- 10 curated BioDigital-aligned bilateral Hand intrinsic muscle pairs (20 SkinnedMeshes):
  * Layer 1 (Deep Thenar, Hypothenar & Interossei, 4 pairs): Opponens pollicis,
    Opponens digiti minimi of hand, Palmar interossei of hand, Dorsal interossei of hand.
  * Layer 2 (Mid-Layer Thenar, Hypothenar & Lumbricals, 4 pairs): Unified 2-head
    Adductor pollicis (Oblique + Transverse), Unified 2-head Flexor pollicis brevis
    (Superficial + Deep), Flexor digiti minimi brevis of hand, Lumbricals of hand.
  * Layer 3 (Superficial Thenar & Hypothenar, 2 pairs): Abductor pollicis brevis,
    Abductor digiti minimi of hand.
- Unified linear vertex colors (#d15c54 belly -> #f4ebe2 tendon/aponeurosis), fibrous UVs,
  layer-ordered BVH collision separation against all 27 hand bones + distal forearm per side,
  top-4 normalized skinning weights across Hand + finger MCPs, outer-wall-safe morph targets,
  zero-SK stripping, and 4-byte-aligned `KHR_mesh_quantization` INT16 morph targets.
"""

import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector, Matrix
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
from split_and_optimize_muscles import strip_zero_shape_keys, quantize_glb_morph_positions

ROOT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))
OUT_DIR = os.path.join(ROOT_DIR, 'muscles')
PACK_GLB = os.path.join(OUT_DIR, 'hand.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

ROOT_PIVOT_GLTF = [0.0, 0.960, -0.028]
BONE_PIVOTS_GLTF = {
    'Hand_L':       ([0.2640, 0.8580, 0.0135], 0.045),
    'Hand_R':       ([-0.2640, 0.8580, 0.0135], 0.045),
    'Thumb_MCP_L':  ([0.3181, 0.8156, 0.0508], 0.025),
    'Thumb_MCP_R':  ([-0.3181, 0.8156, 0.0508], 0.025),
    'Index_MCP_L':  ([0.3008, 0.7704, 0.0397], 0.025),
    'Index_MCP_R':  ([-0.3008, 0.7704, 0.0397], 0.025),
    'Middle_MCP_L': ([0.2759, 0.7716, 0.0423], 0.025),
    'Middle_MCP_R': ([-0.2759, 0.7716, 0.0423], 0.025),
    'Ring_MCP_L':   ([0.2547, 0.7768, 0.0436], 0.025),
    'Ring_MCP_R':   ([-0.2547, 0.7768, 0.0436], 0.025),
    'Little_MCP_L': ([0.2345, 0.7840, 0.0451], 0.025),
    'Little_MCP_R': ([-0.2345, 0.7840, 0.0451], 0.025),
}

FINGER_MCP_Y = {
    'Index': 0.7704,
    'Middle': 0.7716,
    'Ring': 0.7768,
    'Little': 0.7840,
}

_HAND_BASE_NAMES = [
    'radius', 'ulna',
    'scaphoid', 'lunate', 'triquetrum', 'pisiform',
    'trapezium', 'trapezoid', 'capitate', 'hamate',
    'mc1', 'mc2', 'mc3', 'mc4', 'mc5',
    'pph1_hand', 'pph2_hand', 'pph3_hand', 'pph4_hand', 'pph5_hand',
    'mph2_hand', 'mph3_hand', 'mph4_hand', 'mph5_hand',
    'dph1_hand', 'dph2_hand', 'dph3_hand', 'dph4_hand', 'dph5_hand',
]
SKEL_HAND_NODES = [f'{b}_{s}' for s in ('l', 'r') for b in _HAND_BASE_NAMES]


def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


C_BELLY = (srgb_to_linear(0.820), srgb_to_linear(0.361), srgb_to_linear(0.329), 1.0)
C_TENDON = (srgb_to_linear(0.957), srgb_to_linear(0.922), srgb_to_linear(0.886), 1.0)


def gltf_to_blender(v):
    return Vector((v[0], -v[2], v[1]))


def blender_to_gltf(co):
    return (co.x, co.z, -co.y)


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def smoothstep(x, edge0, edge1):
    if abs(edge1 - edge0) < 1e-8:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


HAND_SPECS = [
    # ==========================================================
    # Layer 1: Deep Thenar, Hypothenar & Interossei (4 pairs)
    # ==========================================================
    {
        'key': 'opponens_pollicis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0268', 'idRight': 'STR-MUS-0269',
        'sourcesL': ['STR-MUS-0268'], 'sourcesR': ['STR-MUS-0269'],
        'originM': [0.275, 0.842, 0.030], 'insertM': [0.308, 0.818, 0.048],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'rigMode': 'hand', 'noMorphs': True, 'clearMm': 0.35, 'taubin': 1,
    },
    {
        'key': 'opponens_digiti_minimi_hand', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0266', 'idRight': 'STR-MUS-0267',
        'sourcesL': ['STR-MUS-0266'], 'sourcesR': ['STR-MUS-0267'],
        'originM': [0.244, 0.838, 0.032], 'insertM': [0.240, 0.794, 0.038],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'rigMode': 'hand', 'noMorphs': True, 'clearMm': 0.35, 'taubin': 1,
    },
    {
        'key': 'palmar_interossei_hand', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0276', 'idRight': 'STR-MUS-0277',
        'sourcesL': ['STR-MUS-0276'], 'sourcesR': ['STR-MUS-0277'],
        'originM': [0.245, 0.815, 0.034], 'insertM': [0.244, 0.778, 0.042],
        'origTendonBand': 0.10, 'insTendonBand': 0.14,
        'rigMode': 'hand', 'noMorphs': True, 'clearMm': 0.25, 'taubin': 1,
    },
    {
        'key': 'dorsal_interossei_hand', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0066', 'idRight': 'STR-MUS-0067',
        'sourcesL': ['STR-MUS-0066'], 'sourcesR': ['STR-MUS-0067'],
        'originM': [0.275, 0.832, 0.025], 'insertM': [0.275, 0.768, 0.038],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'finger_mcp', 'clearMm': 0.35, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.10, 'lean': -0.10, 'muscular': 0.55, 'contract': 0.45},
    },

    # ==========================================================
    # Layer 2: Mid-Layer Thenar, Hypothenar & Lumbricals (4 pairs)
    # ==========================================================
    {
        # Unified 2-head Adductor pollicis (Oblique 0250/0251 + Transverse 0441/0442)
        'key': 'adductor_pollicis', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0250', 'idRight': 'STR-MUS-0251',
        'sourcesL': ['STR-MUS-0250', 'STR-MUS-0441'], 'sourcesR': ['STR-MUS-0251', 'STR-MUS-0442'],
        'originM': [0.270, 0.822, 0.030], 'insertM': [0.308, 0.810, 0.044],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'thumb_mcp', 'clearMm': 0.45, 'deepClearMm': 0.25, 'taubin': 2,
        'bulk': {'male': 0.40, 'female': -0.10, 'lean': -0.10, 'muscular': 0.65, 'contract': 0.55},
    },
    {
        # Unified 2-head Flexor pollicis brevis (Superficial 0398/0399 + Deep 0049/0050)
        'key': 'flexor_pollicis_brevis', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0398', 'idRight': 'STR-MUS-0399',
        'sourcesL': ['STR-MUS-0398', 'STR-MUS-0049'], 'sourcesR': ['STR-MUS-0399', 'STR-MUS-0050'],
        'originM': [0.272, 0.848, 0.036], 'insertM': [0.312, 0.820, 0.050],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'thumb_mcp', 'clearMm': 0.45, 'deepClearMm': 0.30, 'taubin': 2,
        'bulk': {'male': 0.40, 'female': -0.10, 'lean': -0.10, 'muscular': 0.65, 'contract': 0.55},
    },
    {
        'key': 'flexor_digiti_minimi_brevis_hand', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0110', 'idRight': 'STR-MUS-0111',
        'sourcesL': ['STR-MUS-0110'], 'sourcesR': ['STR-MUS-0111'],
        'originM': [0.244, 0.840, 0.036], 'insertM': [0.236, 0.782, 0.044],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'little_mcp', 'clearMm': 0.40, 'deepClearMm': 0.25, 'taubin': 2,
        'bulk': {'male': 0.30, 'female': -0.08, 'lean': -0.08, 'muscular': 0.50, 'contract': 0.40},
    },
    {
        'key': 'lumbricals_hand', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0222', 'idRight': 'STR-MUS-0223',
        'sourcesL': ['STR-MUS-0222'], 'sourcesR': ['STR-MUS-0223'],
        'originM': [0.268, 0.822, 0.036], 'insertM': [0.270, 0.734, 0.052],
        'origTendonBand': 0.10, 'insTendonBand': 0.22,
        'rigMode': 'finger_mcp', 'clearMm': 0.35, 'deepClearMm': 0.25, 'taubin': 1,
        'bulk': {'male': 0.25, 'female': -0.08, 'lean': -0.08, 'muscular': 0.40, 'contract': 0.35},
    },

    # ==========================================================
    # Layer 3: Superficial Thenar & Hypothenar (2 pairs)
    # ==========================================================
    {
        'key': 'abductor_pollicis_brevis', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0013', 'idRight': 'STR-MUS-0014',
        'sourcesL': ['STR-MUS-0013'], 'sourcesR': ['STR-MUS-0014'],
        'originM': [0.276, 0.855, 0.032], 'insertM': [0.310, 0.822, 0.050],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'thumb_mcp', 'clearMm': 0.55, 'deepClearMm': 0.35, 'taubin': 2,
        'bulk': {'male': 0.45, 'female': -0.12, 'lean': -0.12, 'muscular': 0.75, 'contract': 0.60},
    },
    {
        'key': 'abductor_digiti_minimi_hand', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0009', 'idRight': 'STR-MUS-0010',
        'sourcesL': ['STR-MUS-0009'], 'sourcesR': ['STR-MUS-0010'],
        'originM': [0.240, 0.842, 0.034], 'insertM': [0.232, 0.780, 0.044],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'little_mcp', 'clearMm': 0.55, 'deepClearMm': 0.35, 'taubin': 2,
        'bulk': {'male': 0.45, 'female': -0.12, 'lean': -0.12, 'muscular': 0.75, 'contract': 0.60},
    },
]


def create_hand_armature():
    arm_data = bpy.data.armatures.new('AnatoPose_Rig')
    arm_obj = bpy.data.objects.new('AnatoPose_Rig', arm_data)
    bpy.context.collection.objects.link(arm_obj)

    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')

    eb_root = arm_data.edit_bones.new('Root')
    eb_root.head = gltf_to_blender(ROOT_PIVOT_GLTF)
    eb_root.tail = eb_root.head + Vector((0.0, 0.0, 0.100))
    eb_root.roll = 0.0
    eb_root.use_deform = False

    for bname, (pos_gltf, tail_len) in BONE_PIVOTS_GLTF.items():
        eb = arm_data.edit_bones.new(bname)
        eb.head = gltf_to_blender(pos_gltf)
        eb.tail = eb.head + Vector((0.0, 0.0, tail_len))
        eb.roll = 0.0
        eb.parent = eb_root  # Strictly flat under Root!
        eb.use_deform = True

    bpy.ops.object.mode_set(mode='OBJECT')
    return arm_obj


def eval_solid_bvh_from_objects(objs, voxel_size=0.0014):
    dups = []
    for o in objs:
        d = o.copy()
        d.data = o.data.copy()
        d.data.transform(o.matrix_world)
        d.parent = None
        d.matrix_world = Matrix.Identity(4)
        bpy.context.collection.objects.link(d)
        dups.append(d)
    bpy.ops.object.select_all(action='DESELECT')
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = dups[0]
    if len(dups) > 1:
        bpy.ops.object.join()
    tmp = bpy.context.view_layer.objects.active
    rem = tmp.modifiers.new(name='VoxelHandSkel', type='REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = voxel_size
    bpy.ops.object.modifier_apply(modifier=rem.name)
    m = tmp.data
    bvh = BVHTree.FromPolygons([v.co for v in m.vertices], [list(p.vertices) for p in m.polygons], all_triangles=False)
    bpy.data.objects.remove(tmp, do_unlink=True)
    if m.users == 0:
        bpy.data.meshes.remove(m)
    return bvh


def build_clean_submesh_bake(src_obj, weld_dist=0.00014):
    dup = src_obj.copy()
    dup.data = src_obj.data.copy()
    bpy.context.collection.objects.link(dup)
    mw = Matrix.Scale(0.001, 4) @ dup.matrix_world
    det = mw.determinant()
    dup.data.transform(mw)
    dup.parent = None
    dup.matrix_world = Matrix.Identity(4)
    bm = bmesh.new()
    bm.from_mesh(dup.data)
    if det < 0:
        bmesh.ops.reverse_faces(bm, faces=bm.faces)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=weld_dist)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(dup.data)
    bm.free()
    dup.data.update()
    return dup


def build_mesh_from_sources(spec, raw_map, target_name, side):
    sids = spec['sourcesL'] if side == 'left' else spec['sourcesR']
    dups = [build_clean_submesh_bake(raw_map[sid], weld_dist=0.00014) for sid in sids]

    bpy.ops.object.select_all(action='DESELECT')
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = dups[0]
    if len(dups) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = target_name

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_smooth()
    return obj


def build_nbrs_polys(me):
    n = len(me.vertices)
    nbrs = [[] for _ in range(n)]
    for e in me.edges:
        a, b = e.vertices[0], e.vertices[1]
        nbrs[a].append(b)
        nbrs[b].append(a)
    polys = [list(p.vertices) for p in me.polygons]
    return nbrs, polys


def compute_t_vals(obj, spec, side):
    verts = obj.data.vertices
    n_verts = len(verts)
    if n_verts == 0:
        return []
    sign = 1.0 if side == 'left' else -1.0
    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()
    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.008, p_max - p_min)
    return [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]


def taubin_smooth_muscle(obj, spec, side, iterations=1):
    me = obj.data
    n = len(me.vertices)
    if n < 8 or iterations <= 0:
        return
    nbrs, _ = build_nbrs_polys(me)
    t_vals = compute_t_vals(obj, spec, side)
    if spec.get('noMorphs'):
        pin_w = [0.30] * n
    else:
        pin_w = [smoothstep(t, 0.02, 0.12) * (1.0 - smoothstep(t, 0.88, 0.98)) for t in t_vals]

    coords = [v.co.copy() for v in me.vertices]
    for _ in range(iterations):
        for factor in (0.35, -0.33):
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


def compute_uv_and_colors(obj, spec, side):
    me = obj.data
    verts = me.vertices
    n_verts = len(verts)
    t_vals = compute_t_vals(obj, spec, side)
    sign = 1.0 if side == 'left' else -1.0

    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()

    u_vals = [0.0] * n_verts
    ref = Vector((0, 1, 0)) if abs(v_axis.y) < 0.85 else Vector((1, 0, 0))
    pa = v_axis.cross(ref).normalized()
    pb = v_axis.cross(pa).normalized()
    for i, v in enumerate(verts):
        proj = (v.co - p_orig).dot(v_axis)
        r = v.co - (p_orig + v_axis * proj)
        u_vals[i] = math.atan2(r.dot(pb), r.dot(pa)) / (2.0 * math.pi) + 0.5

    while len(me.uv_layers) > 0:
        me.uv_layers.remove(me.uv_layers[0])
    uv_layer = me.uv_layers.new(name='UVMap')
    for poly in me.polygons:
        for loop_idx in poly.loop_indices:
            vi = me.loops[loop_idx].vertex_index
            uv_layer.data[loop_idx].uv = (u_vals[vi], t_vals[vi])

    while len(me.color_attributes) > 0:
        me.color_attributes.remove(me.color_attributes[0])
    col_attr = me.color_attributes.new(name='Color', type='FLOAT_COLOR', domain='POINT')
    orig_band = spec.get('origTendonBand', 0.10)
    ins_band = spec.get('insTendonBand', 0.16)
    apon_mask = [1.0] * n_verts

    for i in range(n_verts):
        wave = 0.014 * math.sin(u_vals[i] * math.pi * 28.0)
        tf = clamp(t_vals[i] + wave, 0.0, 1.0)
        blend = 1.0
        if orig_band > 0.001 and tf < orig_band:
            blend = smoothstep(tf, 0.0, orig_band)
        elif ins_band > 0.001 and tf > 1.0 - ins_band:
            blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)

        apon_mask[i] = blend
        col_attr.data[i].color = (
            C_TENDON[0] + (C_BELLY[0] - C_TENDON[0]) * blend,
            C_TENDON[1] + (C_BELLY[1] - C_TENDON[1]) * blend,
            C_TENDON[2] + (C_BELLY[2] - C_TENDON[2]) * blend,
            1.0,
        )

    me.update()
    return t_vals, apon_mask


def smooth_delta_field(deltas, nbrs, t_vals, t_lo=0.04, t_hi=0.96, passes=4, factor=0.48):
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
            w_lo = 1.0 if t_lo < 0.0 else smoothstep(t, t_lo, min(t_lo + 0.06, 0.25))
            w_hi = 1.0 if t_hi > 1.0 else (1.0 - smoothstep(t, max(t_hi - 0.06, 0.72), t_hi))
            w_t = w_lo * w_hi
            if w_t < 1e-3:
                nxt[i] = Vector((0, 0, 0))
                continue
            avg_d = sum((cur[j] for j in nb), Vector((0, 0, 0))) / len(nb)
            blended = cur[i].lerp(avg_d, factor) * w_t
            if blended.length < hard_mag[i] and cur[i].length > 1e-6:
                blended = cur[i].normalized() * hard_mag[i]
            nxt[i] = blended
        cur = nxt
    return cur


def resolve_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.03, t_hi=0.97, max_push=0.0020, blend=0.80):
    if bvh is None or clear_m <= 0.0:
        return verts
    n = len(verts)
    deltas = [Vector((0, 0, 0)) for _ in range(n)]
    for i in range(n):
        t = t_vals[i]
        w_lo = 1.0 if t_lo < 0.0 else smoothstep(t, t_lo, min(t_lo + 0.05, 0.22))
        w_hi = 1.0 if t_hi > 1.0 else (1.0 - smoothstep(t, max(t_hi - 0.05, 0.75), t_hi))
        w_t = w_lo * w_hi
        if w_t < 1e-3:
            continue
        p = verts[i]
        loc, norm, _idx, _d = bvh.find_nearest(p, 0.012)
        if loc is None:
            continue
        sd = (p - loc).dot(norm)
        if sd < clear_m:
            need = min(max_push, (clear_m - sd) * w_t * blend)
            if need > 1e-5:
                push_dir = norm if sd >= -0.0014 else ((loc - p).normalized() if (loc - p).dot(norm) > 0 else norm)
                deltas[i] = push_dir * need
    if any(d.length > 1e-6 for d in deltas):
        deltas = smooth_delta_field(deltas, nbrs, t_vals, t_lo=t_lo, t_hi=t_hi, passes=4, factor=0.48)
    return [verts[i] + deltas[i] for i in range(n)]


def compute_vertex_bone_weights(co_blender, spec, side):
    gx, gy, _gz = blender_to_gltf(co_blender)
    ax = abs(gx)
    sfx = '_L' if side == 'left' else '_R'
    rig_mode = spec.get('rigMode', 'hand')

    if rig_mode == 'hand':
        return {f'Hand{sfx}': 1.0}
    elif rig_mode == 'thumb_mcp':
        w_thumb = 0.55 * smoothstep(ax, 0.298, 0.314) * (1.0 - smoothstep(gy, 0.814, 0.832))
        if w_thumb < 1e-4:
            return {f'Hand{sfx}': 1.0}
        return {f'Hand{sfx}': 1.0 - w_thumb, f'Thumb_MCP{sfx}': w_thumb}
    elif rig_mode == 'little_mcp':
        w_lit = 0.80 * (1.0 - smoothstep(gy, 0.778, 0.794))
        if w_lit < 1e-4:
            return {f'Hand{sfx}': 1.0}
        return {f'Hand{sfx}': 1.0 - w_lit, f'Little_MCP{sfx}': w_lit}
    elif rig_mode == 'finger_mcp':
        if ax >= 0.288:
            fname = 'Index'
        elif ax >= 0.265:
            fname = 'Middle'
        elif ax >= 0.244:
            fname = 'Ring'
        else:
            fname = 'Little'
        mcp_y = FINGER_MCP_Y[fname]
        w_f = 1.0 - smoothstep(gy, mcp_y - 0.008, mcp_y + 0.006)
        if w_f < 1e-4:
            return {f'Hand{sfx}': 1.0}
        if w_f > 0.999:
            return {f'{fname}_MCP{sfx}': 1.0}
        return {f'Hand{sfx}': 1.0 - w_f, f'{fname}_MCP{sfx}': w_f}
    return {f'Hand{sfx}': 1.0}


def assign_weights(obj, spec, side, bone_names):
    for bname in bone_names:
        if bname not in obj.vertex_groups:
            obj.vertex_groups.new(name=bname)
    vg_map = {vg.name: vg for vg in obj.vertex_groups}
    for vi, v in enumerate(obj.data.vertices):
        w_dict = compute_vertex_bone_weights(v.co, spec, side)
        for bname, w in w_dict.items():
            vg_map[bname].add([vi], w, 'REPLACE')


def compute_normals(verts, polys):
    normals = [Vector((0, 0, 0)) for _ in range(len(verts))]
    for poly in polys:
        if len(poly) < 3:
            continue
        p0, p1, p2 = verts[poly[0]], verts[poly[1]], verts[poly[2]]
        fn = (p1 - p0).cross(p2 - p0)
        for vi in poly:
            normals[vi] += fn
    for n in normals:
        if n.length > 1e-8:
            n.normalize()
        else:
            n.y = -1.0
    return normals


def add_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, collider_bvh):
    if spec.get('noMorphs'):
        return
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)

    bw = [
        (math.sin(math.pi * clamp(t, 0.0, 1.0)) ** 1.15) * (0.28 + 0.72 * apon_mask[i])
        for i, t in enumerate(t_vals)
    ]

    out_mask = [1.0] * len(base)
    if collider_bvh is not None:
        for i, p in enumerate(base):
            loc, cnorm, _idx, _d = collider_bvh.find_nearest(p, 0.020)
            if loc is not None:
                out_mask[i] = smoothstep(norms[i].dot(cnorm), 0.0, 0.45)

    bulk = spec.get('bulk', {})
    sk_defs = [
        ('SK_Contract', float(bulk.get('contract', 0.45))),
        ('SK_Female', float(bulk.get('female', -0.10))),
        ('SK_Male', float(bulk.get('male', 0.35))),
        ('SK_Lean', float(bulk.get('lean', -0.10))),
        ('SK_Muscular', float(bulk.get('muscular', 0.55))),
    ]
    for sk_name, delta_mm in sk_defs:
        sk = obj.shape_key_add(name=sk_name, from_mix=False)
        sk.value = 0.0
        if abs(delta_mm) < 1e-4:
            for vi in range(len(base)):
                sk.data[vi].co = base[vi]
            continue
        deltas = []
        for i in range(len(base)):
            d_mm = delta_mm * bw[i] * (out_mask[i] if delta_mm < 0 else (0.35 + 0.65 * out_mask[i]))
            deltas.append(norms[i] * (d_mm * 0.001))
        for _ in range(2):
            nxt = list(deltas)
            for i in range(len(base)):
                if nbrs[i]:
                    avg = sum((deltas[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                    nxt[i] = deltas[i].lerp(avg, 0.40)
            deltas = nxt
        for vi in range(len(base)):
            sk.data[vi].co = base[vi] + deltas[vi]


def create_material():
    mat = bpy.data.materials.new('HandIntrinsicMuscleMat')
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = next((n for n in nt.nodes if n.type == 'BSDF_PRINCIPLED'), None)
    if bsdf is not None:
        attr_node = nt.nodes.new('ShaderNodeAttribute')
        attr_node.attribute_name = 'Color'
        nt.links.new(attr_node.outputs['Color'], bsdf.inputs['Base Color'])
    return mat


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    # 1. Build flat 13-bone AnatoPose_Rig
    arm_obj = create_hand_armature()
    deform_bones = list(BONE_PIVOTS_GLTF.keys())
    print(f'[HandBuild] Created standalone {1 + len(deform_bones)}-bone AnatoPose_Rig.')

    # 2. Import Hand Skeletal Colliders
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}
    col_objs = [skel_by_name[n] for n in SKEL_HAND_NODES if n in skel_by_name]
    print(f'[HandBuild] Building skeletal BVH from {len(col_objs)} hand & distal forearm bones...')
    bvh_skel = eval_solid_bvh_from_objects(col_objs, voxel_size=0.0014)

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import Raw Z-Anatomy Hand Muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    built = []
    for spec in HAND_SPECS:
        for side in ('left', 'right'):
            mid = spec['idLeft'] if side == 'left' else spec['idRight']
            obj = build_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_muscle(obj, spec, side, iterations=spec.get('taubin', 1))
            t_vals, apon_mask = compute_uv_and_colors(obj, spec, side)
            nbrs, polys = build_nbrs_polys(obj.data)
            built.append((obj, spec, side, t_vals, apon_mask, nbrs, polys))

    # Discard unused raw meshes
    built_set = {item[0] for item in built}
    for o in raw_objs:
        if o not in built_set:
            me_o = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me_o.users == 0:
                bpy.data.meshes.remove(me_o)

    # 4. Layer-Ordered BVH Collision Resolution (L1 -> L2 -> L3)
    l1_verts, l1_polys, l1_off = [], [], 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        if spec['buildLayer'] != 1:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001)
            for vi, v in enumerate(obj.data.vertices):
                v.co = verts[vi]
            obj.data.update()
        l1_verts.extend(verts)
        for p in polys:
            l1_polys.append([vi + l1_off for vi in p])
        l1_off += len(verts)

    bvh_l1 = BVHTree.FromPolygons(l1_verts, l1_polys, all_triangles=False) if l1_polys else None

    l2_verts, l2_polys, l2_off = list(l1_verts), list(l1_polys), l1_off
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        if spec['buildLayer'] != 2:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l1 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l1, deep_clear, max_push=0.0018, blend=0.78)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()
        l2_verts.extend(verts)
        for p in polys:
            l2_polys.append([vi + l2_off for vi in p])
        l2_off += len(verts)

    bvh_l2 = BVHTree.FromPolygons(l2_verts, l2_polys, all_triangles=False) if l2_polys else None

    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        if spec['buildLayer'] != 3:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l2 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l2, deep_clear, max_push=0.0020, blend=0.78)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 5. Rig to Hand + Finger MCPs, Bake Morphs, Strip Zero SKs
    mat = create_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        assign_weights(obj, spec, side, deform_bones)
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        add_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, bvh_skel)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 6. Export Standalone Pack (`muscles/hand.glb`) & Quantize Morphs
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj, *_ in built:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=PACK_GLB,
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
    raw_mb = os.path.getsize(PACK_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(PACK_GLB)
    opt_mb = os.path.getsize(PACK_GLB) / (1024 * 1024)
    print(f'[HandBuild] SUCCESS! Exported {len(built)} hand muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
