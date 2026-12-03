"""
AnatoPose / ATLAS - Standalone Thorax & Abdomen Core Muscle Pack Builder (v27.0)

Builds a standalone regional GLB pack `muscles/torso_abdomen.glb` containing:
- A flat 11-bone `AnatoPose_Rig` (`Root` + 10 deform bones `Pelvis`, `L5..L1`, `Thorax`,
  `Ribcage`, `Scapula_L/R`, ALL parented directly to `Root` so `muscleEngine.js` syncs each
  world-relative transform without double-applying parent rotations).
- 25 curated BioDigital-aligned Thorax & Abdomen Core SkinnedMeshes (12 bilateral pairs + 1
  midline `Diaphragm`): External/Internal/Innermost Intercostals, Transversus thoracis,
  Diaphragm (trefoil central tendon), Serratus anterior, Quadratus lumborum, Transversus abdominis,
  Rectus abdominis (with 3 tendinous intersections), Pyramidalis, Internal & External abdominal
  obliques (with anterior rectus sheath / linea alba aponeurosis).
- Zero morph targets on rigid intercostals / transversus_thoracis / diaphragm; full quantized
  INT16 morphs (`SK_Contract`, `SK_Female`, `SK_Male`, `SK_Lean`, `SK_Muscular`) on abdominal
  wall, serratus anterior, and quadratus lumborum.
"""

import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Quaternion, Euler
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
from split_and_optimize_muscles import strip_zero_shape_keys, quantize_glb_morph_positions

ROOT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))
OUT_DIR = os.path.join(ROOT_DIR, 'muscles')
TORSO_PACK_GLB = os.path.join(OUT_DIR, 'torso_abdomen.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

# Exact pivot coordinates in glTF Y-up meters matching GLB_PIVOTS_M
ROOT_PIVOT_GLTF = [0.0, 0.960, -0.028]
BONE_PIVOTS_GLTF = {
    'Pelvis':    ([0.0, 0.960, -0.028], 0.080),
    'L5':        ([0.0, 0.962, -0.015], 0.050),
    'L4':        ([0.0, 0.996, -0.005], 0.050),
    'L3':        ([0.0, 1.030, -0.001], 0.050),
    'L2':        ([0.0, 1.066, -0.001], 0.050),
    'L1':        ([0.0, 1.100, -0.005], 0.050),
    'Thorax':    ([0.0, 1.132, -0.013], 0.080),
    'Ribcage':   ([0.0, 1.132, -0.013], 0.080),
    'Scapula_L': ([0.160, 1.380, -0.022], 0.080),
    'Scapula_R': ([-0.160, 1.380, -0.022], 0.080),
}

SKEL_TORSO_NODES = (
    ['sacrum', 'coccyx', 'hip_l', 'hip_r', 'interpubic_disc',
     'l1', 'l2', 'l3', 'l4', 'l5',
     't1', 't2', 't3', 't4', 't5', 't6', 't7', 't8', 't9', 't10', 't11', 't12',
     'sternum', 'scapula_l', 'scapula_r']
    + [f'rib{i}_{s}' for i in range(1, 13) for s in ('l', 'r')]
    + [f'cc{i}_{s}' for i in range(1, 11) for s in ('l', 'r')]
)

SKEL_RIB_SCAP_NODES = (
    ['sternum', 'scapula_l', 'scapula_r']
    + [f'rib{i}_{s}' for i in range(1, 11) for s in ('l', 'r')]
    + [f'cc{i}_{s}' for i in range(1, 11) for s in ('l', 'r')]
)

SKEL_SPINE_PELVIS_NODES = [
    'sacrum', 'hip_l', 'hip_r', 'l1', 'l2', 'l3', 'l4', 'l5', 't11', 't12',
    'rib11_l', 'rib11_r', 'rib12_l', 'rib12_r',
]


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


def semilunaris_x(gy):
    """Lateral border of rectus sheath (linea semilunaris) in glTF meters as a smooth function of height."""
    t = clamp((gy - 0.88) / (1.24 - 0.88), 0.0, 1.0)
    return 0.025 + 0.056 * math.sin(math.pi * (0.18 + 0.68 * t))


LUMBAR_Y_CHAIN = [
    ('Pelvis', 0.935), ('L5', 0.962), ('L4', 0.996),
    ('L3', 1.030), ('L2', 1.062), ('L1', 1.092), ('Ribcage', 1.118),
]

TORSO_SPECS = [
    # =======================================
    # Layer 1: Deep Thorax Wall & Inner Core
    # =======================================
    {
        'key': 'innermost_intercostals', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0166', 'idRight': 'STR-MUS-0167',
        'sourcesL': ['STR-MUS-0166'], 'sourcesR': ['STR-MUS-0167'],
        'originM': [0.050, 1.400, -0.020], 'insertM': [0.095, 1.100, 0.060],
        'origTendonBand': 0.04, 'insTendonBand': 0.04,
        'rigMode': 'ribcage', 'noMorphs': True, 'bvh': 'none', 'clearMm': 0.0, 'taubin': 1,
    },
    {
        'key': 'internal_intercostals', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0170', 'idRight': 'STR-MUS-0171',
        'sourcesL': ['STR-MUS-0170'], 'sourcesR': ['STR-MUS-0171'],
        'originM': [0.040, 1.400, -0.020], 'insertM': [0.095, 1.090, 0.075],
        'origTendonBand': 0.05, 'insTendonBand': 0.06,
        'rigMode': 'ribcage', 'noMorphs': True, 'bvh': 'none', 'clearMm': 0.0, 'taubin': 1,
    },
    {
        'key': 'transversus_thoracis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0447', 'idRight': 'STR-MUS-0448',
        'sourcesL': ['STR-MUS-0447'], 'sourcesR': ['STR-MUS-0448'],
        'originM': [0.008, 1.240, 0.098], 'insertM': [0.082, 1.345, 0.062],
        'isFan': True, 'fanNormalM': [0.0, 0.0, 1.0],
        'origTendonBand': 0.14, 'insTendonBand': 0.10,
        'rigMode': 'ribcage', 'noMorphs': True, 'bvh': 'none', 'clearMm': 0.0, 'taubin': 2,
    },
    {
        'key': 'diaphragm', 'buildLayer': 1, 'uiLayer': 'deep',
        'id': 'STR-MUS-0468', 'side': 'midline', 'sourcesM': ['STR-MUS-0468'],
        'originM': [0.0, 1.100, -0.050], 'insertM': [0.0, 1.255, 0.030],
        'rigMode': 'diaphragm', 'colorMode': 'diaphragm', 'uvMode': 'diaphragm',
        'noMorphs': True, 'bvh': 'none', 'clearMm': 0.0, 'taubin': 2,
    },
    {
        'key': 'quadratus_lumborum', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0314', 'idRight': 'STR-MUS-0315',
        'sourcesL': ['STR-MUS-0314'], 'sourcesR': ['STR-MUS-0315'],
        'originM': [0.058, 0.945, -0.048], 'insertM': [0.032, 1.142, -0.056],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'chain': [('Pelvis', 0.948), ('L5', 0.972), ('L4', 1.002), ('L3', 1.036), ('L2', 1.072), ('L1', 1.106), ('Ribcage', 1.138)],
        'bvh': 'spine_pelvis', 'clearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.7, 'female': -0.2, 'lean': -0.2, 'muscular': 1.1, 'contract': 0.9},
    },
    {
        'key': 'transversus_abdominis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0445', 'idRight': 'STR-MUS-0446',
        'sourcesL': ['STR-MUS-0445'], 'sourcesR': ['STR-MUS-0446'],
        'originM': [0.120, 1.060, -0.045], 'insertM': [0.008, 1.060, 0.100],
        'origTendonBand': 0.08, 'insTendonBand': 0.12,
        'uvMode': 'circumferential', 'colorMode': 'transversus_abdominis',
        'chain': LUMBAR_Y_CHAIN,
        'bvh': 'torso_skel', 'clearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.65, 'female': -0.2, 'lean': -0.2, 'muscular': 1.0, 'contract': 0.8},
    },

    # ==================================================
    # Layer 2: External Intercostals, Serratus & Abs L2
    # ==================================================
    {
        'key': 'external_intercostals', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0096', 'idRight': 'STR-MUS-0097',
        'sourcesL': ['STR-MUS-0096'], 'sourcesR': ['STR-MUS-0097'],
        'originM': [0.040, 1.430, -0.025], 'insertM': [0.095, 1.075, 0.065],
        'origTendonBand': 0.05, 'insTendonBand': 0.06,
        'rigMode': 'ribcage', 'noMorphs': True, 'bvh': 'none', 'clearMm': 0.0, 'taubin': 1,
    },
    {
        'key': 'serratus_anterior', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0358', 'idRight': 'STR-MUS-0359',
        'sourcesL': ['STR-MUS-0358'], 'sourcesR': ['STR-MUS-0359'],
        'originM': [0.092, 1.240, 0.056], 'insertM': [0.072, 1.325, -0.105],
        'origTendonBand': 0.12, 'insTendonBand': 0.10,
        'isFan': True, 'fanNormalM': [0.95, 0.0, 0.30],
        'rigMode': 'serratus', 'bvh': 'rib_scap', 'clearMm': 0.85, 'taubin': 3,
        'bulk': {'male': 1.0, 'female': -0.25, 'lean': -0.25, 'muscular': 1.6, 'contract': 1.3},
    },
    {
        'key': 'rectus_abdominis', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0320', 'idRight': 'STR-MUS-0321',
        'sourcesL': ['STR-MUS-0320'], 'sourcesR': ['STR-MUS-0321'],
        'originM': [0.014, 0.855, 0.054], 'insertM': [0.052, 1.254, 0.098],
        'origTendonBand': 0.10, 'insTendonBand': 0.08,
        'colorMode': 'rectus_abdominis', 'uvMode': 'vertical',
        'chain': LUMBAR_Y_CHAIN,
        'bvh': 'torso_skel', 'deepBvh': 'ab_layer1', 'clearMm': 0.80, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 1.5, 'female': -0.35, 'lean': -0.35, 'muscular': 2.4, 'contract': 2.0},
    },
    {
        'key': 'pyramidalis', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0310', 'idRight': 'STR-MUS-0311',
        'sourcesL': ['STR-MUS-0310'], 'sourcesR': ['STR-MUS-0311'],
        'originM': [0.015, 0.854, 0.054], 'insertM': [0.005, 0.920, 0.072],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'rigMode': 'pelvis',
        'bvh': 'torso_skel', 'clearMm': 0.60, 'taubin': 2,
        'bulk': {'male': 0.4, 'female': -0.1, 'lean': -0.1, 'muscular': 0.65, 'contract': 0.55},
    },
    {
        'key': 'internal_abdominal_oblique', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0168', 'idRight': 'STR-MUS-0169',
        'sourcesL': ['STR-MUS-0168'], 'sourcesR': ['STR-MUS-0169'],
        'originM': [0.108, 0.935, -0.028], 'insertM': [0.014, 1.185, 0.112],
        'origTendonBand': 0.08, 'insTendonBand': 0.10,
        'isFan': True, 'fanNormalM': [0.65, 0.0, 0.75],
        'colorMode': 'internal_oblique',
        'chain': LUMBAR_Y_CHAIN,
        'bvh': 'torso_skel', 'deepBvh': 'ab_layer1', 'clearMm': 0.80, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 0.9, 'female': -0.25, 'lean': -0.25, 'muscular': 1.4, 'contract': 1.2},
    },

    # =============================================
    # Layer 3: External Abdominal Oblique Sheet
    # =============================================
    {
        'key': 'external_abdominal_oblique', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0092', 'idRight': 'STR-MUS-0093',
        'sourcesL': ['STR-MUS-0092'], 'sourcesR': ['STR-MUS-0093'],
        'originM': [0.128, 1.210, 0.020], 'insertM': [0.012, 0.935, 0.095],
        'origTendonBand': 0.05, 'insTendonBand': 0.06,
        'isFan': True, 'fanNormalM': [0.60, 0.0, 0.80],
        'colorMode': 'external_oblique',
        'chain': LUMBAR_Y_CHAIN,
        'bvh': 'torso_skel', 'deepBvh': 'ab_layer2',
        'clearMm': 2.40, 'deepClearMm': 0.90, 'maxPushM': 0.0060,
        'tLo': -0.10, 'tHi': 0.98, 'taubin': 3,
        'bulk': {'male': 1.2, 'female': -0.3, 'lean': -0.3, 'muscular': 1.9, 'contract': 1.6},
    },
]


def create_torso_armature():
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


def eval_solid_bvh_from_objects(objs, voxel_size=0.0020):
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
    rem = tmp.modifiers.new(name='VoxelTorsoSkel', type='REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = voxel_size
    bpy.ops.object.modifier_apply(modifier=rem.name)
    m = tmp.data
    bvh = BVHTree.FromPolygons([v.co for v in m.vertices], [list(p.vertices) for p in m.polygons], all_triangles=False)
    bpy.data.objects.remove(tmp, do_unlink=True)
    if m.users == 0:
        bpy.data.meshes.remove(m)
    return bvh


def build_clean_submesh_bake(src_obj, weld_dist=0.00018):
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


def build_torso_mesh_from_sources(spec, raw_map, target_name, side):
    sids = spec['sourcesM'] if side == 'midline' else (spec['sourcesL'] if side == 'left' else spec['sourcesR'])
    dups = [build_clean_submesh_bake(raw_map[sid], weld_dist=0.00018) for sid in sids]

    bpy.ops.object.select_all(action='DESELECT')
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = dups[0]
    if len(dups) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = target_name

    # Close thin midline aponeurosis slit at linea alba so left & right sheaths meet seamlessly at x=0
    if spec['key'] in ('external_abdominal_oblique', 'internal_abdominal_oblique', 'transversus_abdominis'):
        for v in obj.data.vertices:
            gx, gy, gz = blender_to_gltf(v.co)
            if gz > 0.035 and 0.88 <= gy <= 1.23 and abs(gx) < 0.016:
                w_mid = 1.0 - smoothstep(abs(gx), 0.004, 0.016)
                v.co.x *= (1.0 - 0.96 * w_mid)
        obj.data.update()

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
    sign = 0.0 if side == 'midline' else (1.0 if side == 'left' else -1.0)
    uv_mode = spec.get('uvMode', 'linear')
    if uv_mode == 'diaphragm':
        radii = [math.hypot(v.co.x / 0.12, (v.co.y + 0.015) / 0.09) for v in verts]
        rmax = max(0.01, max(radii))
        return [clamp(r / rmax, 0.0, 1.0) for r in radii]
    if uv_mode == 'circumferential':
        s = 1.0 if side == 'left' else -1.0
        out = []
        for v in verts:
            gx, _gy, gz = blender_to_gltf(v.co)
            ang = math.atan2(s * gx, gz - 0.008)
            out.append(clamp(1.0 - abs(ang) / math.pi, 0.0, 1.0))
        return out
    if uv_mode == 'vertical':
        ys = [v.co.z for v in verts]
        y_min, y_max = min(ys), max(ys)
        return [clamp((y - y_min) / max(0.01, y_max - y_min), 0.0, 1.0) for y in ys]

    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((0, -1, 0)) if v_axis.length < 1e-4 else v_axis.normalized()
    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.01, p_max - p_min)
    return [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]


def taubin_smooth_torso(obj, spec, side, iterations=3):
    me = obj.data
    n = len(me.vertices)
    if n < 8 or iterations <= 0:
        return
    nbrs, _ = build_nbrs_polys(me)
    t_vals = compute_t_vals(obj, spec, side)
    if spec.get('noMorphs'):
        pin_w = [0.45] * n
    else:
        pin_w = [smoothstep(t, 0.02, 0.12) * (1.0 - smoothstep(t, 0.88, 0.98)) for t in t_vals]

    coords = [v.co.copy() for v in me.vertices]
    for _ in range(iterations):
        for factor in (0.40, -0.38):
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


def compute_torso_uv_and_colors(obj, spec, side):
    me = obj.data
    verts = me.vertices
    n_verts = len(verts)
    t_vals = compute_t_vals(obj, spec, side)
    sign = 0.0 if side == 'midline' else (1.0 if side == 'left' else -1.0)
    uv_mode = spec.get('uvMode', 'linear')

    u_vals = [0.0] * n_verts
    if uv_mode == 'diaphragm':
        for i, v in enumerate(verts):
            gx, _, gz = blender_to_gltf(v.co)
            u_vals[i] = 0.5 + math.atan2(gx, gz - 0.015) / (2.0 * math.pi) * 0.75
    elif uv_mode == 'circumferential':
        ys = [v.co.z for v in verts]
        y_min, y_max = min(ys), max(ys)
        y_span = max(0.01, y_max - y_min)
        u_vals = [clamp((y - y_min) / y_span, 0.0, 1.0) * 0.85 for y in ys]
    elif uv_mode == 'vertical':
        xs = [abs(v.co.x) for v in verts]
        x_min, x_max = min(xs), max(xs)
        x_span = max(0.008, x_max - x_min)
        u_vals = [clamp((x - x_min) / x_span, 0.0, 1.0) * 0.85 for x in xs]
    elif spec.get('isFan'):
        p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
        p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
        v_axis = (p_ins - p_orig).normalized()
        fn = gltf_to_blender([sign * spec['fanNormalM'][0], spec['fanNormalM'][1], spec['fanNormalM'][2]]).normalized()
        fan_spread = fn.cross(v_axis)
        fan_spread = Vector((0, 0, 1)) if fan_spread.length < 1e-4 else fan_spread.normalized()
        apex = p_ins + v_axis * max(0.03, (p_ins - p_orig).length * 0.45)
        th_arr = [math.atan2((v.co - apex).dot(fan_spread), max(0.01, -(v.co - apex).dot(v_axis))) for v in verts]
        th_min, th_max = min(th_arr), max(th_arr)
        th_span = max(0.08, th_max - th_min)
        u_vals = [clamp((th - th_min) / th_span, 0.0, 1.0) * 0.85 for th in th_arr]
    else:
        p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
        p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
        v_axis = p_ins - p_orig
        v_axis = Vector((0, -1, 0)) if v_axis.length < 1e-4 else v_axis.normalized()
        ref = Vector((0, 0, 1)) if abs(v_axis.z) < 0.85 else Vector((1, 0, 0))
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
    ins_band = spec.get('insTendonBand', 0.10)
    color_mode = spec.get('colorMode')

    aponeurosis_mask = [1.0] * n_verts  # 1.0 = red muscle belly, 0.0 = tendinous / aponeurosis

    for i in range(n_verts):
        gx, gy, gz = blender_to_gltf(verts[i].co)
        ax = abs(gx)
        semi_x = semilunaris_x(gy)

        if color_mode == 'diaphragm':
            # Central trefoil tendon sits on the superior dome (y > 1.205)
            ellipse_r = math.hypot(gx / 0.068, (gz - 0.024) / 0.048)
            h_frac = smoothstep(gy, 1.205, 1.235)
            tendon_dome = (1.0 - smoothstep(ellipse_r, 0.78, 1.12)) * h_frac
            blend = 1.0 - 0.92 * tendon_dome
        elif color_mode == 'rectus_abdominis':
            # Base belly with inferior pubic tendon + superior costal slip + 3 tendinous intersections
            blend = 1.0
            if gy < 0.895:
                blend = min(blend, smoothstep(gy, 0.855, 0.895))
            if gy > 1.232:
                blend = min(blend, 1.0 - smoothstep(gy, 1.232, 1.260))
            for y_band in (1.186, 1.116, 1.046):
                wave_y = y_band + 0.004 * math.sin(ax * 42.0)
                d_band = abs(gy - wave_y)
                if d_band < 0.012:
                    band_belly = smoothstep(d_band, 0.0035, 0.012)
                    blend = min(blend, 0.10 + 0.90 * band_belly)
        elif color_mode == 'external_oblique':
            # Muscular flank laterally & superiorly; pearlescent anterior rectus sheath medially & in inguinal fold
            blend = 1.0
            if gy > 1.175 and ax > 0.085:
                # Subtle tendon rim at costal interdigitations
                blend = min(blend, 1.0 - 0.35 * smoothstep(gy, 1.235, 1.275))
            if gz > 0.020:
                linea_w = smoothstep(ax, semi_x - 0.012, semi_x + 0.018)
                blend = min(blend, linea_w)
            if gy < 0.935:
                inguinal_w = smoothstep(gy, 0.880, 0.935)
                blend = min(blend, inguinal_w)
        elif color_mode in ('internal_oblique', 'transversus_abdominis'):
            blend = 1.0
            if gz > 0.028:
                linea_w = smoothstep(ax, semi_x - 0.010, semi_x + 0.018)
                blend = min(blend, linea_w)
            if gy < 0.905:
                blend = min(blend, smoothstep(gy, 0.860, 0.905))
            if color_mode == 'transversus_abdominis' and gz < -0.036:
                blend = min(blend, smoothstep(-gz, 0.056, 0.036))
        else:
            tf = clamp(t_vals[i] + 0.016 * math.sin(u_vals[i] * math.pi * 40.0), 0.0, 1.0)
            blend = 1.0
            if orig_band > 0.001 and tf < orig_band:
                blend = smoothstep(tf, 0.0, orig_band)
            elif ins_band > 0.001 and tf > 1.0 - ins_band:
                blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)

        aponeurosis_mask[i] = blend
        col_attr.data[i].color = (
            C_TENDON[0] + (C_BELLY[0] - C_TENDON[0]) * blend,
            C_TENDON[1] + (C_BELLY[1] - C_TENDON[1]) * blend,
            C_TENDON[2] + (C_BELLY[2] - C_TENDON[2]) * blend,
            1.0,
        )

    me.update()
    return t_vals, aponeurosis_mask


def smooth_delta_field(deltas, nbrs, t_vals, t_lo=0.04, t_hi=0.96, passes=6, factor=0.52):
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
            w_t = smoothstep(t, t_lo, min(t_lo + 0.06, 0.25)) * (1.0 - smoothstep(t, max(t_hi - 0.06, 0.72), t_hi))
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


def resolve_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.04, t_hi=0.96, max_push=0.0038, blend=0.82):
    if bvh is None or clear_m <= 0.0:
        return verts
    n = len(verts)
    deltas = [Vector((0, 0, 0)) for _ in range(n)]
    for i in range(n):
        t = t_vals[i]
        w_lo = 1.0 if t_lo < 0.0 else smoothstep(t, t_lo, min(t_lo + 0.06, 0.25))
        w_hi = 1.0 if t_hi > 1.0 else (1.0 - smoothstep(t, max(t_hi - 0.06, 0.72), t_hi))
        w_t = w_lo * w_hi
        if w_t < 1e-3:
            continue
        p = verts[i]
        loc, norm, _idx, _d = bvh.find_nearest(p, 0.020)
        if loc is None:
            continue
        sd = (p - loc).dot(norm)
        if sd < clear_m:
            need = min(max_push, (clear_m - sd) * w_t * blend)
            if need > 1e-5:
                push_dir = norm if sd >= -0.0025 else ((loc - p).normalized() if (loc - p).dot(norm) > 0 else norm)
                deltas[i] = push_dir * need
    if any(d.length > 1e-6 for d in deltas):
        deltas = smooth_delta_field(deltas, nbrs, t_vals, t_lo=max(0.0, t_lo), t_hi=min(1.0, t_hi), passes=6, factor=0.52)
    return [verts[i] + deltas[i] for i in range(n)]


def chain_weights(val, chain, side_suffix):
    pts = [(bname + side_suffix if bname in ('Clavicle', 'Scapula') else bname, pos) for bname, pos in chain]
    if val <= pts[0][1]:
        return {pts[0][0]: 1.0}
    if val >= pts[-1][1]:
        return {pts[-1][0]: 1.0}
    for i in range(len(pts) - 1):
        b0, p0 = pts[i]
        b1, p1 = pts[i + 1]
        if p0 <= val <= p1:
            t = (val - p0) / max(1e-6, p1 - p0)
            w = {}
            w[b0] = w.get(b0, 0.0) + (1.0 - t)
            w[b1] = w.get(b1, 0.0) + t
            return w
    return {pts[-1][0]: 1.0}


def compute_vertex_bone_weights(co_blender, spec, side):
    gx, gy, gz = blender_to_gltf(co_blender)
    sfx = '_L' if side == 'left' else '_R'
    rig_mode = spec.get('rigMode')

    if rig_mode == 'ribcage':
        return {'Ribcage': 1.0}
    elif rig_mode == 'pelvis':
        return {'Pelvis': 1.0}
    elif rig_mode == 'diaphragm':
        # Posterior lumbar crura track L2 -> L1 -> Thorax; costal dome tracks Ribcage
        w_crura = smoothstep(-gz, 0.015, 0.038) * (1.0 - smoothstep(gy, 1.115, 1.148))
        if w_crura < 1e-4:
            return {'Ribcage': 1.0}
        spine_w = chain_weights(gy, [('L2', 1.060), ('L1', 1.100), ('Thorax', 1.132)], '')
        raw = {'Ribcage': 1.0 - w_crura}
        for k, v in spine_w.items():
            raw[k] = raw.get(k, 0.0) + v * w_crura
    elif rig_mode == 'serratus':
        # Posterior insertion near medial scapular border (z <= -0.078) tracks Scapula_L/R
        w_scap = smoothstep(-gz, 0.034, 0.078)
        raw = {f'Scapula{sfx}': w_scap, 'Ribcage': 1.0 - w_scap}
    else:
        raw = chain_weights(gy, spec['chain'], sfx)
        # Lateral costal arch (ribs 8-12 & costal cartilages 7-10) & iliac crest pelvic anchor:
        # bind both so Male/Female ribcage and pelvis scaling move abdominal wall cleanly without seams.
        if spec['key'] in ('external_abdominal_oblique', 'internal_abdominal_oblique', 'transversus_abdominis'):
            w_lat_rib = smoothstep(abs(gx), 0.050, 0.100) * smoothstep(gy, 1.055, 1.095)
            w_lat_pelvis = smoothstep(abs(gx), 0.065, 0.105) * (1.0 - smoothstep(gy, 0.965, 1.015))
            w_lat = min(1.0, w_lat_rib + w_lat_pelvis)
            if w_lat > 1e-4:
                raw = {k: v * (1.0 - w_lat) for k, v in raw.items()}
                if w_lat_rib > 1e-4:
                    raw['Ribcage'] = raw.get('Ribcage', 0.0) + w_lat_rib * (w_lat / (w_lat_rib + w_lat_pelvis))
                if w_lat_pelvis > 1e-4:
                    raw['Pelvis'] = raw.get('Pelvis', 0.0) + w_lat_pelvis * (w_lat / (w_lat_rib + w_lat_pelvis))

    items = [(k, v) for k, v in raw.items() if v > 1e-4]
    if not items:
        return {'L3': 1.0}
    items.sort(key=lambda kv: -kv[1])
    items = items[:4]
    total = sum(v for _, v in items)
    return {k: v / total for k, v in items}


def smooth_weights_laplacian(w_list, nbrs, passes=6, factor=0.50):
    n = len(w_list)
    cur = [dict(w) for w in w_list]
    for _ in range(passes):
        nxt = [None] * n
        for i in range(n):
            nb = nbrs[i]
            if not nb:
                nxt[i] = cur[i]
                continue
            acc = {k: v * (1.0 - factor) for k, v in cur[i].items()}
            inv_nb = factor / len(nb)
            for j in nb:
                for k, v in cur[j].items():
                    acc[k] = acc.get(k, 0.0) + v * inv_nb
            items = [(k, v) for k, v in acc.items() if v > 1e-4]
            items.sort(key=lambda kv: -kv[1])
            items = items[:4]
            tot = sum(v for _, v in items)
            nxt[i] = {k: v / tot for k, v in items} if tot > 1e-6 else dict(cur[i])
        cur = nxt
    return cur


def assign_torso_weights(obj, spec, side, bone_names, nbrs=None):
    for bname in bone_names:
        if bname not in obj.vertex_groups:
            obj.vertex_groups.new(name=bname)
    vg_map = {vg.name: vg for vg in obj.vertex_groups}
    w_list = [compute_vertex_bone_weights(v.co, spec, side) for v in obj.data.vertices]
    if nbrs is not None and spec.get('rigMode') not in ('ribcage', 'pelvis'):
        w_list = smooth_weights_laplacian(w_list, nbrs, passes=6, factor=0.50)
    for vi, w_dict in enumerate(w_list):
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


def reset_torso_arm_pose(arm_obj):
    if arm_obj is None:
        return
    for pb in arm_obj.pose.bones:
        pb.location = Vector((0.0, 0.0, 0.0))
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
        pb.scale = Vector((1.0, 1.0, 1.0))


def build_torso_skin_3x3_inv(obj, arm_obj):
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


def add_torso_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, collider_bvh, side='left', arm_obj=None):
    if spec.get('noMorphs'):
        return
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)

    # Dampen bulk inflation slightly over thin anterior aponeurosis so linea alba stays taut
    bw = [
        (math.sin(math.pi * clamp(t, 0.0, 1.0)) ** 1.15) * (0.28 + 0.72 * apon_mask[i])
        for i, t in enumerate(t_vals)
    ]

    out_mask = [1.0] * len(base)
    if collider_bvh is not None:
        for i, p in enumerate(base):
            loc, cnorm, _idx, _d = collider_bvh.find_nearest(p, 0.045)
            if loc is not None:
                out_mask[i] = smoothstep(norms[i].dot(cnorm), 0.0, 0.45)

    bulk = spec.get('bulk', {})
    sk_defs = [
        ('SK_Contract', float(bulk.get('contract', 0.8))),
        ('SK_Female', float(bulk.get('female', -0.2))),
        ('SK_Male', float(bulk.get('male', 0.8))),
        ('SK_Lean', float(bulk.get('lean', -0.2))),
        ('SK_Muscular', float(bulk.get('muscular', 1.2))),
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
            delta_vec = norms[i] * (d_mm * 0.001)
            if sk_name == 'SK_Male' and spec['key'] in ('external_abdominal_oblique', 'internal_abdominal_oblique'):
                gx, gy, gz = blender_to_gltf(base[i])
                if 1.05 <= gy <= 1.25 and abs(gx) > 0.045:
                    costal_boost = smoothstep(gy, 1.05, 1.10) * (1.0 - smoothstep(gy, 1.21, 1.26)) * smoothstep(abs(gx), 0.045, 0.095)
                    # Push BOTH inner and outer sheet faces strictly radially outward from thorax axis
                    rad_b = Vector((gx, -(gz - (-0.013)), 0.0))
                    if rad_b.length > 1e-4:
                        rad_b.normalize()
                        delta_vec += rad_b * (0.0038 * costal_boost)
            deltas.append(delta_vec)
        for _ in range(3):
            nxt = list(deltas)
            for i in range(len(base)):
                if nbrs[i]:
                    avg = sum((deltas[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                    nxt[i] = deltas[i].lerp(avg, 0.45)
            deltas = nxt
        for vi in range(len(base)):
            sk.data[vi].co = base[vi] + deltas[vi]

    # Posed-DQS ribcage-hugging tuck for Serratus anterior under Scapula elevation
    if spec['key'] == 'serratus_anterior' and arm_obj is not None and side in ('left', 'right'):
        sign = 1.0 if side == 'left' else -1.0
        sfx = '_L' if side == 'left' else '_R'
        am = obj.modifiers.get('Armature')
        prev_dqs = am.use_deform_preserve_volume if am else False
        if am:
            am.use_deform_preserve_volume = True
        depsgraph = bpy.context.evaluated_depsgraph_get()
        n = len(base)

        for sk_name, scap_deg in (('SK_Abduct90', (0.0, sign * 5.0, sign * 18.0)), ('SK_Abduct140', (0.0, sign * 8.0, sign * 30.0))):
            sk = obj.shape_key_add(name=sk_name, from_mix=False)
            sk.value = 0.0
            reset_torso_arm_pose(arm_obj)
            arm_obj.pose.bones['Scapula' + sfx].rotation_quaternion = Euler(tuple(math.radians(a) for a in scap_deg), 'XYZ').to_quaternion()
            depsgraph.update()

            eval_obj = obj.evaluated_get(depsgraph)
            em = eval_obj.to_mesh()
            mw = eval_obj.matrix_world
            p_dqs = [mw @ v.co for v in em.vertices]
            eval_obj.to_mesh_clear()
            inv_mats = build_torso_skin_3x3_inv(obj, arm_obj)

            deltas_p = [Vector((0.0, 0.0, 0.0)) for _ in range(n)]
            for vi, p in enumerate(p_dqs):
                gx_p, gy_p, gz_p = blender_to_gltf(p)
                if gy_p <= 1.12:
                    continue
                ax_p = abs(gx_p)
                x_lim = 0.142 + 0.024 * smoothstep(gy_p, 1.18, 1.36)
                if ax_p > x_lim:
                    dx_g = -sign * (ax_p - x_lim) * 0.90
                    deltas_p[vi] = Vector((dx_g, 0.0, 0.0))

            for _ in range(6):
                nxt = list(deltas_p)
                for i in range(n):
                    if nbrs[i]:
                        avg = sum((deltas_p[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                        nxt[i] = deltas_p[i].lerp(avg, 0.50)
                deltas_p = nxt

            p_target = [p_dqs[i] + deltas_p[i] for i in range(n)]
            if collider_bvh is not None:
                p_target = resolve_against_bvh(
                    p_target, t_vals, nbrs, collider_bvh, 0.0020,
                    t_lo=-0.10, t_hi=0.98, max_push=0.005, blend=0.90
                )

            for vi in range(n):
                d_rest = inv_mats[vi] @ (p_target[vi] - p_dqs[vi])
                if d_rest.length > 0.045:
                    d_rest = d_rest.normalized() * 0.045
                sk.data[vi].co = base[vi] + d_rest

        reset_torso_arm_pose(arm_obj)
        if am:
            am.use_deform_preserve_volume = prev_dqs
        depsgraph.update()


def create_torso_material():
    mat = bpy.data.materials.new('TorsoMuscleMat')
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

    # 1. Build clean flat 11-bone Torso/Abdomen Armature
    arm_obj = create_torso_armature()
    deform_bones = list(BONE_PIVOTS_GLTF.keys())
    print(f'[TorsoBuild] Created standalone {1 + len(deform_bones)}-bone AnatoPose_Rig.')

    # 2. Import Skeletal Colliders (Thorax, Ribs, Lumbar Spine, Pelvis, Scapula)
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}

    bvh_map = {
        'none': None,
        'torso_skel': eval_solid_bvh_from_objects([skel_by_name[n] for n in SKEL_TORSO_NODES if n in skel_by_name], voxel_size=0.0022),
        'rib_scap': eval_solid_bvh_from_objects([skel_by_name[n] for n in SKEL_RIB_SCAP_NODES if n in skel_by_name], voxel_size=0.0020),
        'spine_pelvis': eval_solid_bvh_from_objects([skel_by_name[n] for n in SKEL_SPINE_PELVIS_NODES if n in skel_by_name], voxel_size=0.0020),
    }

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import Raw Z-Anatomy Thorax & Abdomen Muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    built = []  # (obj, spec, side, t_vals, apon_mask, nbrs, polys)
    for spec in TORSO_SPECS:
        sides = ['midline'] if spec.get('side') == 'midline' else ['left', 'right']
        for side in sides:
            mid = spec['id'] if side == 'midline' else (spec['idLeft'] if side == 'left' else spec['idRight'])
            obj = build_torso_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_torso(obj, spec, side, iterations=spec.get('taubin', 2))
            if spec['key'] in ('external_abdominal_oblique', 'internal_abdominal_oblique', 'transversus_abdominis'):
                for v in obj.data.vertices:
                    gx, gy, gz = blender_to_gltf(v.co)
                    if gz > 0.035 and 0.88 <= gy <= 1.24 and abs(gx) < 0.016:
                        w_mid = 1.0 - smoothstep(abs(gx), 0.004, 0.016)
                        v.co.x *= (1.0 - 0.96 * w_mid)
                obj.data.update()
            t_vals, apon_mask = compute_torso_uv_and_colors(obj, spec, side)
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
    ab_l1_verts, ab_l1_polys, ab_l1_off = [], [], 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        if spec['buildLayer'] != 1:
            continue
        col_bvh = bvh_map[spec.get('bvh', 'none')]
        verts = [v.co.copy() for v in obj.data.vertices]
        if col_bvh is not None and spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(
                verts, t_vals, nbrs, col_bvh, spec['clearMm'] * 0.001,
                t_lo=spec.get('tLo', 0.04), t_hi=spec.get('tHi', 0.96),
            )
            for vi, v in enumerate(obj.data.vertices):
                v.co = verts[vi]
            obj.data.update()
        if spec['key'] in ('transversus_abdominis', 'quadratus_lumborum'):
            ab_l1_verts.extend(verts)
            for p in polys:
                ab_l1_polys.append([vi + ab_l1_off for vi in p])
            ab_l1_off += len(verts)

    bvh_map['ab_layer1'] = BVHTree.FromPolygons(ab_l1_verts, ab_l1_polys, all_triangles=False) if ab_l1_polys else None

    ab_l2_verts, ab_l2_polys, ab_l2_off = list(ab_l1_verts), list(ab_l1_polys), ab_l1_off
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        if spec['buildLayer'] != 2:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        col_bvh = bvh_map[spec.get('bvh', 'none')]
        deep_bvh = bvh_map.get(spec.get('deepBvh', 'none'))
        t_lo = spec.get('tLo', 0.04)
        t_hi = spec.get('tHi', 0.96)
        if col_bvh is not None and spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, col_bvh, spec['clearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi)
        if deep_bvh is not None and spec.get('deepClearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, deep_bvh, spec['deepClearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi, max_push=0.0032, blend=0.80)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()
        if spec['key'] in ('rectus_abdominis', 'internal_abdominal_oblique', 'pyramidalis'):
            ab_l2_verts.extend(verts)
            for p in polys:
                ab_l2_polys.append([vi + ab_l2_off for vi in p])
            ab_l2_off += len(verts)

    bvh_map['ab_layer2'] = BVHTree.FromPolygons(ab_l2_verts, ab_l2_polys, all_triangles=False) if ab_l2_polys else None

    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        if spec['buildLayer'] != 3:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        col_bvh = bvh_map[spec.get('bvh', 'none')]
        deep_bvh = bvh_map.get(spec.get('deepBvh', 'none'))
        t_lo = spec.get('tLo', 0.03)
        t_hi = spec.get('tHi', 0.97)
        max_push = spec.get('maxPushM', 0.0028)
        if col_bvh is not None and spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, col_bvh, spec['clearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi, max_push=max_push)
        if deep_bvh is not None and spec.get('deepClearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, deep_bvh, spec['deepClearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi, max_push=max_push, blend=0.80)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 5. Rig to Pelvis/Lumbar/Thorax/Ribcage/Scapula, Bake Morphs, Strip Zero SKs
    torso_mat = create_torso_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        assign_torso_weights(obj, spec, side, deform_bones, nbrs=nbrs)
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        col_bvh = bvh_map.get(spec.get('bvh', 'none'))
        add_torso_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, col_bvh, side=side, arm_obj=arm_obj)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(torso_mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 6. Export Standalone Torso & Abdomen Pack (`muscles/torso_abdomen.glb`) & Quantize Morphs
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj, *_ in built:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=TORSO_PACK_GLB,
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
    raw_mb = os.path.getsize(TORSO_PACK_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(TORSO_PACK_GLB)
    opt_mb = os.path.getsize(TORSO_PACK_GLB) / (1024 * 1024)
    print(f'[TorsoBuild] SUCCESS! Exported {len(built)} torso/abdomen muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {TORSO_PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
