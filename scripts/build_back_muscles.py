"""
AnatoPose / ATLAS - Standalone Back Muscle Pack Builder (v28.0)

Builds a standalone regional GLB pack `muscles/back.glb` containing:
- A flat 21-bone `AnatoPose_Rig` (`Root` + 20 deform bones `Pelvis`, `L5..L1`, `Thorax`,
  `Ribcage`, `C7..C1`, `Skull`, `Clavicle_L/R`, `Scapula_L/R`, `Humerus_L/R`, ALL
  parented directly to `Root` so `muscleEngine.js` synchronizes each world-relative
  transform without double-applying parent rotations).
- 17 curated BioDigital-aligned bilateral Back muscle pairs (34 SkinnedMeshes):
  * Layer 1 (Deep Intrinsic, 11 pairs): Rotatores, Interspinales back, Intertransversarii
    lumborum, Levatores costarum, Multifidus lumborum & thoracis, Semispinalis thoracis,
    Spinalis thoracis, Longissimus thoracis, Iliocostalis thoracis & lumborum.
  * Layer 2 (Intermediate Extrinsic, 4 pairs): Serratus posterior superior & inferior,
    Rhomboid minor & major.
  * Layer 3 (Superficial Extrinsic, 2 pairs): Unified 3-part Trapezius (speculum rhomboideum
    central diamond aponeurosis + acromial rim) and Latissimus dorsi (thoracolumbar
    aponeurosis + Swing-Twist decoupled humeral insertion tendon).
- Unified linear vertex colors (#d15c54 belly -> #f4ebe2 tendon-aponeurosis), layer-ordered
  BVH collision resolution, top-4 normalized skinning weights, outer-wall-safe morph targets
  (`SK_Contract`, `SK_Female`, `SK_Male`, `SK_Lean`, `SK_Muscular`), zero-SK stripping, and
  4-byte-aligned `KHR_mesh_quantization` INT16 morph targets.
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
BACK_PACK_GLB = os.path.join(OUT_DIR, 'back.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

ROOT_PIVOT_GLTF = [0.0, 0.960, -0.028]
BONE_PIVOTS_GLTF = {
    'Pelvis':     ([0.0, 0.960, -0.028], 0.080),
    'L5':         ([0.0, 0.962, -0.015], 0.050),
    'L4':         ([0.0, 0.996, -0.005], 0.050),
    'L3':         ([0.0, 1.030, -0.001], 0.050),
    'L2':         ([0.0, 1.066, -0.001], 0.050),
    'L1':         ([0.0, 1.100, -0.005], 0.050),
    'Thorax':     ([0.0, 1.132, -0.013], 0.080),
    'Ribcage':    ([0.0, 1.132, -0.013], 0.080),
    'C7':         ([0.0, 1.442, -0.019], 0.045),
    'C6':         ([0.0, 1.456, -0.014], 0.045),
    'C5':         ([0.0, 1.470, -0.010], 0.045),
    'C4':         ([0.0, 1.486, -0.009], 0.045),
    'C3':         ([0.0, 1.503, -0.008], 0.045),
    'C2':         ([0.0, 1.518, -0.009], 0.045),
    'C1':         ([0.0, 1.535, -0.015], 0.045),
    'Skull':      ([0.0, 1.548, -0.020], 0.172),
    'Clavicle_L': ([0.016, 1.391, 0.034], 0.060),
    'Clavicle_R': ([-0.016, 1.391, 0.034], 0.060),
    'Scapula_L':  ([0.160, 1.380, -0.022], 0.080),
    'Scapula_R':  ([-0.160, 1.380, -0.022], 0.080),
    'Humerus_L':  ([0.160, 1.380, -0.022], 0.080),
    'Humerus_R':  ([-0.160, 1.380, -0.022], 0.080),
}

SKEL_BACK_NODES = (
    ['sacrum', 'coccyx', 'hip_l', 'hip_r', 'occipital', 'temporal_l', 'temporal_r',
     'clavicle_l', 'clavicle_r', 'scapula_l', 'scapula_r', 'humerus_l', 'humerus_r',
     'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7',
     'l1', 'l2', 'l3', 'l4', 'l5']
    + [f't{i}' for i in range(1, 13)]
    + [f'rib{i}_{s}' for i in range(1, 13) for s in ('l', 'r')]
)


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


SPINE_FULL_Y_CHAIN = [
    ('Pelvis', 0.935), ('L5', 0.962), ('L4', 0.996), ('L3', 1.030),
    ('L2', 1.066), ('L1', 1.100), ('Thorax', 1.140), ('Thorax', 1.425),
    ('C7', 1.442), ('C6', 1.456), ('C5', 1.470), ('C4', 1.486),
    ('C3', 1.503), ('C2', 1.518), ('C1', 1.535), ('Skull', 1.564),
]

LUMBAR_THORAX_CHAIN = [
    ('Pelvis', 0.955), ('L5', 0.972), ('L4', 1.002), ('L3', 1.034),
    ('L2', 1.068), ('L1', 1.102), ('Thorax', 1.140),
]

BACK_SPECS = [
    # ===========================================
    # Layer 1: Deep Intrinsic Back (11 pairs)
    # ===========================================
    {
        'key': 'rotatores', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0338', 'idRight': 'STR-MUS-0339',
        'sourcesL': ['STR-MUS-0338'], 'sourcesR': ['STR-MUS-0339'],
        'originM': [0.024, 0.890, -0.075], 'insertM': [0.012, 1.518, -0.045],
        'origTendonBand': 0.06, 'insTendonBand': 0.06,
        'chain': SPINE_FULL_Y_CHAIN, 'noMorphs': True, 'clearMm': 0.65, 'taubin': 2,
    },
    {
        'key': 'interspinales_back', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0174', 'idRight': 'STR-MUS-0175',
        'sourcesL': ['STR-MUS-0174', 'STR-MUS-0176'], 'sourcesR': ['STR-MUS-0175', 'STR-MUS-0177'],
        'originM': [0.004, 0.988, -0.072], 'insertM': [0.004, 1.426, -0.088],
        'origTendonBand': 0.06, 'insTendonBand': 0.06,
        'chain': [('L5', 0.975), ('L4', 1.002), ('L3', 1.032), ('L2', 1.066), ('L1', 1.100), ('Thorax', 1.140)],
        'noMorphs': True, 'clearMm': 0.60, 'taubin': 1,
    },
    {
        'key': 'intertransversarii_lumborum', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0068', 'idRight': 'STR-MUS-0069',
        'sourcesL': ['STR-MUS-0068', 'STR-MUS-0459'], 'sourcesR': ['STR-MUS-0069', 'STR-MUS-0460'],
        'originM': [0.028, 0.992, -0.040], 'insertM': [0.032, 1.146, -0.035],
        'origTendonBand': 0.08, 'insTendonBand': 0.08,
        'chain': [('L5', 0.972), ('L4', 1.002), ('L3', 1.032), ('L2', 1.066), ('L1', 1.100), ('Thorax', 1.138)],
        'noMorphs': True, 'clearMm': 0.65, 'taubin': 1,
    },
    {
        'key': 'levatores_costarum', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0200', 'idRight': 'STR-MUS-0201',
        'sourcesL': ['STR-MUS-0200', 'STR-MUS-0202'], 'sourcesR': ['STR-MUS-0201', 'STR-MUS-0203'],
        'originM': [0.025, 1.448, -0.060], 'insertM': [0.068, 1.135, -0.060],
        'origTendonBand': 0.08, 'insTendonBand': 0.08,
        'rigMode': 'medial_lat_rib', 'medX': 0.030, 'latX': 0.056, 'medBone': 'Thorax',
        'noMorphs': True, 'clearMm': 0.65, 'taubin': 1,
    },
    {
        'key': 'multifidus_lumborum', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0240', 'idRight': 'STR-MUS-0241',
        'sourcesL': ['STR-MUS-0240'], 'sourcesR': ['STR-MUS-0241'],
        'originM': [0.030, 0.994, -0.050], 'insertM': [0.008, 1.152, -0.064],
        'origTendonBand': 0.12, 'insTendonBand': 0.10,
        'chain': LUMBAR_THORAX_CHAIN, 'clearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.75, 'female': -0.2, 'lean': -0.2, 'muscular': 1.2, 'contract': 1.0},
    },
    {
        'key': 'multifidus_thoracis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0242', 'idRight': 'STR-MUS-0243',
        'sourcesL': ['STR-MUS-0242'], 'sourcesR': ['STR-MUS-0243'],
        'originM': [0.024, 1.148, -0.068], 'insertM': [0.006, 1.448, -0.068],
        'origTendonBand': 0.08, 'insTendonBand': 0.08,
        'chain': [('Thorax', 1.415), ('C7', 1.445)], 'clearMm': 0.70, 'taubin': 2,
        'bulk': {'male': 0.5, 'female': -0.15, 'lean': -0.15, 'muscular': 0.8, 'contract': 0.65},
    },
    {
        'key': 'semispinalis_thoracis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0354', 'idRight': 'STR-MUS-0355',
        'sourcesL': ['STR-MUS-0354'], 'sourcesR': ['STR-MUS-0355'],
        'originM': [0.026, 1.152, -0.072], 'insertM': [0.006, 1.428, -0.086],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chain': [('Thorax', 1.400), ('C7', 1.428)], 'clearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.85, 'contract': 0.7},
    },
    {
        'key': 'spinalis_thoracis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0374', 'idRight': 'STR-MUS-0375',
        'sourcesL': ['STR-MUS-0374'], 'sourcesR': ['STR-MUS-0375'],
        'originM': [0.006, 1.036, -0.076], 'insertM': [0.006, 1.410, -0.095],
        'origTendonBand': 0.12, 'insTendonBand': 0.10,
        'chain': [('L2', 1.066), ('L1', 1.100), ('Thorax', 1.138)], 'clearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.65, 'female': -0.2, 'lean': -0.2, 'muscular': 1.0, 'contract': 0.85},
    },
    {
        'key': 'longissimus_thoracis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0214', 'idRight': 'STR-MUS-0215',
        'sourcesL': ['STR-MUS-0214'], 'sourcesR': ['STR-MUS-0215'],
        'originM': [0.026, 0.905, -0.068], 'insertM': [0.036, 1.445, -0.068],
        'origTendonBand': 0.14, 'insTendonBand': 0.10,
        'colorMode': 'erector_base', 'tendonY': 0.995,
        'chain': [('Pelvis', 0.935), ('L5', 0.966), ('L4', 0.998), ('L3', 1.032), ('L2', 1.066), ('L1', 1.100), ('Thorax', 1.138)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 1.1, 'female': -0.3, 'lean': -0.3, 'muscular': 1.7, 'contract': 1.5},
    },
    {
        'key': 'iliocostalis_thoracis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0152', 'idRight': 'STR-MUS-0153',
        'sourcesL': ['STR-MUS-0152'], 'sourcesR': ['STR-MUS-0153'],
        'originM': [0.072, 1.125, -0.070], 'insertM': [0.056, 1.438, -0.048],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chain': [('Ribcage', 1.200)], 'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.85, 'female': -0.25, 'lean': -0.25, 'muscular': 1.3, 'contract': 1.1},
    },
    {
        'key': 'iliocostalis_lumborum', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0150', 'idRight': 'STR-MUS-0151',
        'sourcesL': ['STR-MUS-0150'], 'sourcesR': ['STR-MUS-0151'],
        'originM': [0.034, 0.888, -0.066], 'insertM': [0.078, 1.272, -0.072],
        'origTendonBand': 0.14, 'insTendonBand': 0.10,
        'colorMode': 'erector_base', 'tendonY': 0.985,
        'chain': [('Pelvis', 0.935), ('L5', 0.966), ('L4', 0.998), ('L3', 1.032), ('L2', 1.066), ('L1', 1.100), ('Ribcage', 1.135)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 1.05, 'female': -0.25, 'lean': -0.25, 'muscular': 1.6, 'contract': 1.4},
    },

    # =============================================
    # Layer 2: Intermediate Extrinsic Back (4 pairs)
    # =============================================
    {
        'key': 'serratus_posterior_superior', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0362', 'idRight': 'STR-MUS-0363',
        'sourcesL': ['STR-MUS-0362'], 'sourcesR': ['STR-MUS-0363'],
        'originM': [0.006, 1.445, -0.068], 'insertM': [0.095, 1.342, -0.056],
        'origTendonBand': 0.22, 'insTendonBand': 0.10,
        'rigMode': 'medial_lat_rib', 'medX': 0.024, 'latX': 0.058, 'medBone': 'Thorax', 'cervicalTopY': 1.430,
        'clearMm': 0.90, 'deepClearMm': 0.60, 'taubin': 3,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.7, 'contract': 0.6},
    },
    {
        'key': 'serratus_posterior_inferior', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0360', 'idRight': 'STR-MUS-0361',
        'sourcesL': ['STR-MUS-0360'], 'sourcesR': ['STR-MUS-0361'],
        'originM': [0.008, 1.045, -0.072], 'insertM': [0.105, 1.195, -0.072],
        'origTendonBand': 0.24, 'insTendonBand': 0.10,
        'rigMode': 'serratus_post_inf',
        'clearMm': 0.90, 'deepClearMm': 0.60, 'taubin': 3,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.7, 'contract': 0.6},
    },
    {
        'key': 'rhomboid_minor', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0334', 'idRight': 'STR-MUS-0335',
        'sourcesL': ['STR-MUS-0334'], 'sourcesR': ['STR-MUS-0335'],
        'originM': [0.005, 1.445, -0.080], 'insertM': [0.062, 1.365, -0.092],
        'origTendonBand': 0.12, 'insTendonBand': 0.10,
        'rigMode': 'medial_lat_scap', 'medX': 0.016, 'latX': 0.052, 'medBone': 'C7',
        'clearMm': 0.90, 'deepClearMm': 0.60, 'taubin': 3,
        'bulk': {'male': 0.7, 'female': -0.2, 'lean': -0.2, 'muscular': 1.1, 'contract': 1.0},
    },
    {
        'key': 'rhomboid_major', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0332', 'idRight': 'STR-MUS-0333',
        'sourcesL': ['STR-MUS-0332'], 'sourcesR': ['STR-MUS-0333'],
        'originM': [0.006, 1.385, -0.098], 'insertM': [0.084, 1.265, -0.098],
        'origTendonBand': 0.14, 'insTendonBand': 0.10,
        'rigMode': 'medial_lat_scap', 'medX': 0.018, 'latX': 0.068, 'medBone': 'Thorax',
        'clearMm': 0.90, 'deepClearMm': 0.65, 'taubin': 3,
        'bulk': {'male': 0.95, 'female': -0.25, 'lean': -0.25, 'muscular': 1.5, 'contract': 1.3},
    },

    # =============================================
    # Layer 3: Superficial Extrinsic Back (2 pairs)
    # =============================================
    {
        # Unified 3-part Trapezius: Ascending/Upper (0031/32) + Transverse/Middle (0443/44) + Descending/Lower (0061/62)
        'key': 'trapezius', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0031', 'idRight': 'STR-MUS-0032',
        'sourcesL': ['STR-MUS-0031', 'STR-MUS-0443', 'STR-MUS-0061'],
        'sourcesR': ['STR-MUS-0032', 'STR-MUS-0444', 'STR-MUS-0062'],
        'originM': [0.010, 1.560, -0.060], 'insertM': [0.150, 1.400, -0.045],
        'isFan': True, 'fanNormalM': [0.0, 0.25, -0.96],
        'origTendonBand': 0.08, 'insTendonBand': 0.10,
        'rigMode': 'trapezius', 'colorMode': 'trapezius', 'uvMode': 'trapezius',
        'clearMm': 1.60, 'deepClearMm': 0.85, 'maxPushM': 0.0045,
        'tLo': -0.10, 'tHi': 0.98, 'taubin': 4, 'weldJoinDist': 0.0008,
        'bulk': {'male': 1.4, 'female': -0.3, 'lean': -0.3, 'muscular': 2.3, 'contract': 1.9},
    },
    {
        'key': 'latissimus_dorsi', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0188', 'idRight': 'STR-MUS-0189',
        'sourcesL': ['STR-MUS-0188'], 'sourcesR': ['STR-MUS-0189'],
        'originM': [0.025, 0.960, -0.075], 'insertM': [0.176, 1.320, -0.022],
        'isFan': True, 'fanNormalM': [0.35, 0.0, -0.94],
        'origTendonBand': 0.18, 'insTendonBand': 0.14,
        'rigMode': 'latissimus', 'colorMode': 'latissimus', 'uvMode': 'latissimus',
        'clearMm': 2.20, 'deepClearMm': 0.90, 'maxPushM': 0.0055,
        'tLo': -0.10, 'tHi': 0.97, 'taubin': 3,
        'bulk': {'male': 1.4, 'female': -0.35, 'lean': -0.35, 'muscular': 2.3, 'contract': 1.9},
    },
]


def create_back_armature():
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
    rem = tmp.modifiers.new(name='VoxelBackSkel', type='REMESH')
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


def build_back_mesh_from_sources(spec, raw_map, target_name, side):
    sids = spec['sourcesL'] if side == 'left' else spec['sourcesR']
    dups = [build_clean_submesh_bake(raw_map[sid], weld_dist=0.00018) for sid in sids]

    bpy.ops.object.select_all(action='DESELECT')
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = dups[0]
    if len(dups) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = target_name

    if len(sids) > 1 and spec.get('weldJoinDist', 0.0) > 0.0:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=spec['weldJoinDist'])
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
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
    sign = 1.0 if side == 'left' else -1.0
    uv_mode = spec.get('uvMode')
    if uv_mode == 'trapezius':
        # Fiber flow radiates laterally toward acromion/clavicle apex (just lateral to max mesh x ~0.168)
        conv = gltf_to_blender([sign * 0.188, 1.405, -0.025])
        dists = [(v.co - conv).length for v in verts]
        d_min, d_max = min(dists), max(dists)
        return [1.0 - clamp((d - d_min) / max(0.01, d_max - d_min), 0.0, 1.0) for d in dists]
    if uv_mode == 'latissimus':
        # Fiber flow converges to the intertubercular humeral apex (beyond max mesh x ~0.185)
        conv = gltf_to_blender([sign * 0.205, 1.335, -0.015])
        dists = [(v.co - conv).length for v in verts]
        d_min, d_max = min(dists), max(dists)
        return [1.0 - clamp((d - d_min) / max(0.01, d_max - d_min), 0.0, 1.0) for d in dists]

    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((1, 0, 0)) if v_axis.length < 1e-4 else v_axis.normalized()
    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.01, p_max - p_min)
    return [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]


def taubin_smooth_back(obj, spec, side, iterations=3):
    me = obj.data
    n = len(me.vertices)
    if n < 8 or iterations <= 0:
        return
    nbrs, _ = build_nbrs_polys(me)
    t_vals = compute_t_vals(obj, spec, side)
    if spec.get('noMorphs'):
        pin_w = [0.40] * n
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


def seal_posterior_midline(obj, spec):
    """Gently close any thin midline spinous gap between left and right Trapezius / Latissimus dorsi."""
    key = spec['key']
    if key not in ('trapezius', 'latissimus_dorsi'):
        return
    for v in obj.data.vertices:
        gx, gy, gz = blender_to_gltf(v.co)
        if gz > -0.04:
            continue
        if key == 'trapezius' and 1.12 <= gy <= 1.56 and abs(gx) < 0.012:
            w_mid = 1.0 - smoothstep(abs(gx), 0.002, 0.012)
            v.co.x *= (1.0 - 0.95 * w_mid)
        elif key == 'latissimus_dorsi' and 0.93 <= gy <= 1.24 and abs(gx) < 0.014:
            w_mid = 1.0 - smoothstep(abs(gx), 0.003, 0.014)
            v.co.x *= (1.0 - 0.95 * w_mid)
    obj.data.update()


def compute_back_uv_and_colors(obj, spec, side):
    me = obj.data
    verts = me.vertices
    n_verts = len(verts)
    t_vals = compute_t_vals(obj, spec, side)
    sign = 1.0 if side == 'left' else -1.0
    uv_mode = spec.get('uvMode')

    u_vals = [0.0] * n_verts
    if uv_mode == 'trapezius':
        conv = gltf_to_blender([sign * 0.188, 1.405, -0.025])
        ang_arr = [math.atan2(v.co.z - conv.z, sign * (conv.x - v.co.x)) for v in verts]
        a_min, a_max = min(ang_arr), max(ang_arr)
        a_span = max(0.2, a_max - a_min)
        u_vals = [clamp((a - a_min) / a_span, 0.0, 1.0) * 0.90 for a in ang_arr]
    elif uv_mode == 'latissimus':
        conv = gltf_to_blender([sign * 0.205, 1.335, -0.015])
        ang_arr = [math.atan2(v.co.z - conv.z, sign * (conv.x - v.co.x)) for v in verts]
        a_min, a_max = min(ang_arr), max(ang_arr)
        a_span = max(0.2, a_max - a_min)
        u_vals = [clamp((a - a_min) / a_span, 0.0, 1.0) * 0.90 for a in ang_arr]
    else:
        p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
        p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
        v_axis = p_ins - p_orig
        v_axis = Vector((1, 0, 0)) if v_axis.length < 1e-4 else v_axis.normalized()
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
    apon_mask = [1.0] * n_verts

    for i in range(n_verts):
        gx, gy, _gz = blender_to_gltf(verts[i].co)
        ax = abs(gx)

        if color_mode == 'trapezius':
            # Classic BioDigital central diamond aponeurosis (C6-T3 speculum rhomboideum)
            # + thin spinous midline aponeurosis + scapular spine/acromial tendinous attachment
            blend = 1.0
            dy_diam = abs(gy - 1.410) / 0.075
            if dy_diam < 1.2:
                x_lim = max(0.008, 0.036 * max(0.0, 1.0 - 0.80 * dy_diam))
                diam_b = smoothstep(ax, x_lim * 0.55, x_lim * 1.15)
                blend = min(blend, 0.14 + 0.86 * diam_b)
            if gy > 1.540:
                blend = min(blend, 1.0 - 0.72 * smoothstep(gy, 1.540, 1.572))
            if gy < 1.160:
                blend = min(blend, 0.18 + 0.82 * smoothstep(gy, 1.120, 1.165))
            if ax > 0.128 and 1.36 <= gy <= 1.455:
                blend = min(blend, 1.0 - 0.78 * smoothstep(ax, 0.128, 0.165))
            if ax < 0.012:
                blend = min(blend, 0.25 + 0.75 * smoothstep(ax, 0.003, 0.012))
        elif color_mode == 'latissimus':
            # Iconic diamond-shaped white thoracolumbar fascia + humeral insertion tendon
            blend = 1.0
            if gy < 1.195:
                y_fac = smoothstep(gy, 0.945, 1.195)
                apon_w = 0.095 * (1.0 - 0.72 * y_fac)
                ap_b = smoothstep(ax, max(0.010, apon_w - 0.018), apon_w + 0.020)
                blend = min(blend, 0.08 + 0.92 * max(ap_b, smoothstep(gy, 1.155, 1.205)))
            if ax > 0.150 and gy > 1.275:
                blend = min(blend, 1.0 - 0.85 * smoothstep(ax, 0.150, 0.182))
        elif color_mode == 'erector_base':
            # Sacroiliac thoracolumbar origin tendon below `tendonY`
            blend = smoothstep(gy, spec['tendonY'] - 0.06, spec['tendonY'] + 0.025)
        else:
            tf = clamp(t_vals[i] + 0.016 * math.sin(u_vals[i] * math.pi * 40.0), 0.0, 1.0)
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


def resolve_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.04, t_hi=0.96, max_push=0.0040, blend=0.82):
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
        deltas = smooth_delta_field(deltas, nbrs, t_vals, t_lo=t_lo, t_hi=t_hi, passes=6, factor=0.52)
    return [verts[i] + deltas[i] for i in range(n)]


def chain_weights(val, chain, side_suffix):
    pts = [(bname + side_suffix if bname in ('Clavicle', 'Scapula', 'Humerus') else bname, pos) for bname, pos in chain]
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
    ax = abs(gx)
    sfx = '_L' if side == 'left' else '_R'
    rig_mode = spec.get('rigMode')

    if rig_mode == 'medial_lat_rib':
        med_b = spec['medBone']
        w_lat = smoothstep(ax, spec['medX'], spec['latX'])
        if 'cervicalTopY' in spec:
            w_c7 = smoothstep(gy, spec['cervicalTopY'] - 0.028, spec['cervicalTopY'] + 0.028)
            raw = {'C7': (1.0 - w_lat) * w_c7, med_b: (1.0 - w_lat) * (1.0 - w_c7), 'Ribcage': w_lat}
        else:
            raw = {med_b: 1.0 - w_lat, 'Ribcage': w_lat}
    elif rig_mode == 'serratus_post_inf':
        w_lat = smoothstep(ax, 0.026, 0.064)
        spine_w = chain_weights(gy, [('L3', 1.030), ('L2', 1.066), ('L1', 1.100), ('Thorax', 1.138)], sfx)
        raw = {'Ribcage': w_lat}
        for k, v in spine_w.items():
            raw[k] = raw.get(k, 0.0) + v * (1.0 - w_lat)
    elif rig_mode == 'medial_lat_scap':
        w_lat = smoothstep(ax, spec['medX'], spec['latX'])
        raw = {spec['medBone']: 1.0 - w_lat, f'Scapula{sfx}': w_lat}
    elif rig_mode == 'trapezius':
        spine_w = chain_weights(gy, [
            ('Thorax', 1.415), ('C7', 1.442), ('C5', 1.470),
            ('C3', 1.503), ('C1', 1.535), ('Skull', 1.564),
        ], sfx)
        # Anterior clavicular margin blends to Clavicle_L/R; scapular spine/acromion blends to Scapula_L/R
        w_clav = smoothstep(gy, 1.400, 1.430) * smoothstep(gz, -0.042, -0.012) * smoothstep(ax, 0.045, 0.100)
        w_scap = smoothstep(ax, 0.052, 0.115) * (1.0 - smoothstep(gy, 1.435, 1.475)) * (1.0 - w_clav)
        w_spine = max(0.0, 1.0 - w_clav - w_scap)
        raw = {f'Clavicle{sfx}': w_clav, f'Scapula{sfx}': w_scap}
        for k, v in spine_w.items():
            raw[k] = raw.get(k, 0.0) + v * w_spine
    elif rig_mode == 'latissimus':
        lumbar_w = chain_weights(gy, [
            ('Pelvis', 0.945), ('L5', 0.972), ('L4', 1.002), ('L3', 1.034),
            ('L2', 1.066), ('L1', 1.096), ('Ribcage', 1.124),
        ], sfx)
        # Lateral costal arch (ribs 9-12) tracks Ribcage scale identically in Male/Female
        w_lat_rib = smoothstep(ax, 0.055, 0.105) * smoothstep(gy, 1.060, 1.105)
        base_w = {'Ribcage': w_lat_rib}
        for k, v in lumbar_w.items():
            base_w[k] = base_w.get(k, 0.0) + v * (1.0 - w_lat_rib)
        # Restrict Humerus strictly to upper intertubercular tendon tip to prevent 170-190 deg DQS wing
        w_hum = 0.72 * smoothstep(ax, 0.162, 0.184) * smoothstep(gy, 1.300, 1.338) * smoothstep(gz, -0.055, -0.022)
        w_scap = 0.25 * smoothstep(ax, 0.105, 0.150) * smoothstep(gy, 1.22, 1.30) * (1.0 - w_hum)
        w_base = max(0.0, 1.0 - w_scap - w_hum)
        raw = {f'Scapula{sfx}': w_scap, f'Humerus{sfx}': w_hum}
        for k, v in base_w.items():
            raw[k] = raw.get(k, 0.0) + v * w_base
    else:
        raw = chain_weights(gy, spec['chain'], sfx)

    items = [(k, v) for k, v in raw.items() if v > 1e-4]
    if not items:
        return {'Thorax': 1.0}
    items.sort(key=lambda kv: -kv[1])
    items = items[:4]
    total = sum(v for _, v in items)
    return {k: v / total for k, v in items}


def assign_back_weights(obj, spec, side, bone_names, nbrs):
    for bname in bone_names:
        if bname not in obj.vertex_groups:
            obj.vertex_groups.new(name=bname)
    vg_map = {vg.name: vg for vg in obj.vertex_groups}
    verts = obj.data.vertices
    n_verts = len(verts)
    cur = [compute_vertex_bone_weights(v.co, spec, side) for v in verts]

    # 6 passes of topological Laplacian weight smoothing (top-4 renormalized per vertex)
    for _ in range(6):
        nxt = []
        for i in range(n_verts):
            nb = nbrs[i]
            if not nb:
                nxt.append(cur[i])
                continue
            accum = {}
            for k, v in cur[i].items():
                accum[k] = accum.get(k, 0.0) + v * 0.50
            inv_n = 0.50 / len(nb)
            for j in nb:
                for k, v in cur[j].items():
                    accum[k] = accum.get(k, 0.0) + v * inv_n
            items = [(k, v) for k, v in accum.items() if v > 1e-4]
            items.sort(key=lambda kv: -kv[1])
            items = items[:4]
            tot = sum(v for _, v in items) or 1.0
            nxt.append({k: v / tot for k, v in items})
        cur = nxt

    for vi, w_dict in enumerate(cur):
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
            n.y = 1.0
    return normals


def reset_back_arm_pose(arm_obj):
    if arm_obj is None:
        return
    for pb in arm_obj.pose.bones:
        pb.location = Vector((0.0, 0.0, 0.0))
        pb.rotation_mode = 'QUATERNION'
        pb.rotation_quaternion = Quaternion((1.0, 0.0, 0.0, 0.0))
        pb.scale = Vector((1.0, 1.0, 1.0))


def build_skin_3x3_inv(obj, arm_obj):
    me = obj.data
    n_verts = len(me.vertices)
    inv_mats = [Matrix.Identity(3) for _ in range(n_verts)]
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


def add_back_shape_keys(obj, spec, side, t_vals, apon_mask, nbrs, polys, collider_bvh, arm_obj=None):
    if spec.get('noMorphs'):
        return
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)
    sign = 1.0 if side == 'left' else -1.0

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
            d_vec = norms[i] * (d_mm * 0.001)
            if sk_name == 'SK_Male' and spec['key'] == 'latissimus_dorsi':
                gx, gy, gz = blender_to_gltf(base[i])
                if 1.05 <= gy <= 1.28 and abs(gx) > 0.055:
                    costal_boost = smoothstep(gy, 1.05, 1.10) * (1.0 - smoothstep(gy, 1.24, 1.29)) * smoothstep(abs(gx), 0.055, 0.105)
                    rad_b = Vector((gx, -(gz - (-0.013)), 0.0))
                    if rad_b.length > 1e-4:
                        rad_b.normalize()
                        d_vec += rad_b * (0.0032 * costal_boost)
            elif sk_name == 'SK_Male' and spec['key'] == 'trapezius':
                _, gy, _ = blender_to_gltf(base[i])
                if 1.16 <= gy <= 1.46:
                    # Subtle posterior (-Z in glTF = +Y in Blender) clearance over spinous processes & scapula spine
                    d_vec += Vector((0.0, 0.0015, 0.0))
            deltas.append(d_vec)
        for _ in range(3):
            nxt = list(deltas)
            for i in range(len(base)):
                if nbrs[i]:
                    avg = sum((deltas[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                    nxt[i] = deltas[i].lerp(avg, 0.45)
            deltas = nxt
        for vi in range(len(base)):
            sk.data[vi].co = base[vi] + deltas[vi]

    # Posed-DQS Straight-Chord corrective tuck on Latissimus dorsi for 90-190 deg shoulder abduction
    if spec['key'] == 'latissimus_dorsi' and arm_obj is not None:
        am = obj.modifiers.get('Armature')
        prev_dqs = am.use_deform_preserve_volume if am else False
        if am:
            am.use_deform_preserve_volume = True
        sfx = '_L' if side == 'left' else '_R'
        depsgraph = bpy.context.evaluated_depsgraph_get()
        n = len(base)

        pose_cfgs = (
            ('SK_Abduct90',  95.0,  (0.0, sign * 5.0, sign * 18.0), (0.0, -sign * 3.0, sign * 12.0)),
            ('SK_Abduct140', 160.0, (0.0, sign * 8.0, sign * 28.0), (0.0, -sign * 5.0, sign * 18.0)),
        )
        for sk_name, hum_deg, scap_deg, clav_deg in pose_cfgs:
            sk = obj.shape_key_add(name=sk_name, from_mix=False)
            sk.value = 0.0
            reset_back_arm_pose(arm_obj)
            arm_obj.pose.bones['Humerus' + sfx].rotation_quaternion = Euler((0.0, 0.0, sign * math.radians(hum_deg)), 'YXZ').to_quaternion()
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
            for vi, p in enumerate(p_dqs):
                gx_p, gy_p, gz_p = blender_to_gltf(p)
                if gy_p <= 1.18:
                    continue
                ax_p = abs(gx_p)
                x_lim = 0.144 + 0.036 * smoothstep(gy_p, 1.22, 1.40)
                if ax_p > x_lim:
                    over = ax_p - x_lim
                    w_y = smoothstep(gy_p, 1.18, 1.24)
                    dx_g = -sign * over * 0.92 * w_y
                    dz_g = (min(0.012, over * 0.35) * w_y) if gz_p < -0.028 else 0.0
                    deltas_p[vi] = Vector((dx_g, -dz_g, 0.0))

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
                if d_rest.length > 0.065:
                    d_rest = d_rest.normalized() * 0.065
                sk.data[vi].co = base[vi] + d_rest

        reset_back_arm_pose(arm_obj)
        if am:
            am.use_deform_preserve_volume = prev_dqs
        depsgraph.update()


def create_back_material():
    mat = bpy.data.materials.new('BackMuscleMat')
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

    # 1. Build clean flat 21-bone Back Armature (matches Humerus_L/R pivots for Swing-Twist proxy)
    arm_obj = create_back_armature()
    deform_bones = list(BONE_PIVOTS_GLTF.keys())
    print(f'[BackBuild] Created standalone {1 + len(deform_bones)}-bone AnatoPose_Rig.')

    # 2. Import Skeletal Colliders (Spine, Ribs, Pelvis, Scapula, Clavicle, Cranial Base, Humerus)
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}
    col_objs = [skel_by_name[n] for n in SKEL_BACK_NODES if n in skel_by_name]
    bvh_skel = eval_solid_bvh_from_objects(col_objs, voxel_size=0.0020)

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import Raw Z-Anatomy Back Muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    built = []  # (obj, spec, side, t_vals, apon_mask, nbrs, polys)
    for spec in BACK_SPECS:
        for side in ('left', 'right'):
            mid = spec['idLeft'] if side == 'left' else spec['idRight']
            obj = build_back_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_back(obj, spec, side, iterations=spec.get('taubin', 2))
            seal_posterior_midline(obj, spec)
            t_vals, apon_mask = compute_back_uv_and_colors(obj, spec, side)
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
            verts = resolve_against_bvh(
                verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001,
                t_lo=spec.get('tLo', 0.04), t_hi=spec.get('tHi', 0.96),
            )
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
        t_lo = spec.get('tLo', 0.04)
        t_hi = spec.get('tHi', 0.96)
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l1 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l1, deep_clear, t_lo=t_lo, t_hi=t_hi, max_push=0.0032, blend=0.80)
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
        t_lo = spec.get('tLo', -0.10)
        t_hi = spec.get('tHi', 0.98)
        max_push = spec.get('maxPushM', 0.0050)
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi, max_push=max_push)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l2 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l2, deep_clear, t_lo=t_lo, t_hi=t_hi, max_push=max_push, blend=0.80)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 5. Rig to Spine/Pelvis/Ribcage/Shoulder/Skull/Humerus, Bake Morphs, Strip Zero SKs
    back_mat = create_back_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        assign_back_weights(obj, spec, side, deform_bones, nbrs)
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        add_back_shape_keys(obj, spec, side, t_vals, apon_mask, nbrs, polys, bvh_skel, arm_obj=arm_obj)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(back_mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 6. Export Standalone Back Pack (`muscles/back.glb`) & Quantize Morphs
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj, *_ in built:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=BACK_PACK_GLB,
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
    raw_mb = os.path.getsize(BACK_PACK_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(BACK_PACK_GLB)
    opt_mb = os.path.getsize(BACK_PACK_GLB) / (1024 * 1024)
    print(f'[BackBuild] SUCCESS! Exported {len(built)} back muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {BACK_PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
