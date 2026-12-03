"""
AnatoPose / ATLAS - Standalone Hip, Pelvis & Thigh Muscle Pack Builder (v29.0)

Builds a standalone regional GLB pack `muscles/hip_thigh.glb` containing:
- A flat 12-bone `AnatoPose_Rig` (`Root` + 11 deform bones `Pelvis`, `L5..L1`, `Thorax`,
  `Femur_L/R`, `Tibia_L/R`, ALL parented directly to `Root` so `muscleEngine.js` syncs each
  world-relative transform without double-applying parent rotations).
- 28 curated BioDigital-aligned bilateral Hip, Pelvis & Thigh muscle pairs (56 SkinnedMeshes):
  * Layer 1 (Deep Pelvic Floor, Iliopsoas, Lateral Rotators, Deep Adductors & Vastus
    Intermedius, 15 pairs): Coccygeus, Iliococcygeus, Pubococcygeus, Psoas major, Iliacus,
    Gluteus minimus, Piriformis, Obturator internus, Obturator externus, Superior gemellus,
    Inferior gemellus, Quadratus femoris, Adductor brevis, unified Adductor magnus
    (with Adductor minimus), Vastus intermedius.
  * Layer 2 (Middle Thigh & Gluteus Medius, 6 pairs): Gluteus medius, Pectineus,
    Adductor longus, Vastus lateralis, Vastus medialis, Semimembranosus.
  * Layer 3 (Outermost Superficial Gluteals, Straps & Hamstrings, 7 pairs): Gluteus maximus,
    Tensor fasciae latae, Sartorius, Rectus femoris, Gracilis, unified 2-head Biceps femoris,
    Semitendinosus.
- Unified linear vertex colors (#d15c54 belly -> #f4ebe2 tendon/aponeurosis), fibrous UVs,
  layer-ordered BVH collision separation, top-4 normalized skinning weights, outer-wall-safe
  morph targets (`SK_Contract`, `SK_Female`, `SK_Male`, `SK_Lean`, `SK_Muscular`), zero-SK
  stripping, and 4-byte-aligned `KHR_mesh_quantization` INT16 morph targets.
"""

import os
import sys
import math
import bpy
import bmesh
from mathutils import Vector, Matrix, Quaternion
from mathutils.bvhtree import BVHTree

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if SCRIPT_DIR not in sys.path:
    sys.path.insert(0, SCRIPT_DIR)
from split_and_optimize_muscles import strip_zero_shape_keys, quantize_glb_morph_positions

ROOT_DIR = os.path.abspath(os.path.join(SCRIPT_DIR, '..'))
OUT_DIR = os.path.join(ROOT_DIR, 'muscles')
HIP_PACK_GLB = os.path.join(OUT_DIR, 'hip_thigh.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

ROOT_PIVOT_GLTF = [0.0, 0.960, -0.028]
BONE_PIVOTS_GLTF = {
    'Pelvis':  ([0.0, 0.960, -0.028], 0.080),
    'L5':      ([0.0, 0.962, -0.015], 0.050),
    'L4':      ([0.0, 0.996, -0.005], 0.050),
    'L3':      ([0.0, 1.030, -0.001], 0.050),
    'L2':      ([0.0, 1.066, -0.001], 0.050),
    'L1':      ([0.0, 1.100, -0.005], 0.050),
    'Thorax':  ([0.0, 1.132, -0.013], 0.080),
    'Femur_L': ([0.0705, 0.864, -0.0073], 0.080),
    'Femur_R': ([-0.0705, 0.864, -0.0073], 0.080),
    'Tibia_L': ([0.072, 0.4335, -0.030], 0.080),
    'Tibia_R': ([-0.072, 0.4335, -0.030], 0.080),
}

SKEL_HIP_NODES = [
    'sacrum', 'coccyx', 'hip_l', 'hip_r', 'interpubic_disc',
    'l1', 'l2', 'l3', 'l4', 'l5', 't12',
    'femur_l', 'femur_r', 'patella_l', 'patella_r',
    'tibia_l', 'tibia_r', 'fibula_l', 'fibula_r',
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


HIP_SPECS = [
    # ==========================================================
    # Layer 1: Deep Pelvic Floor, Iliopsoas, Rotators & Core (15 pairs)
    # ==========================================================
    {
        'key': 'coccygeus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0043', 'idRight': 'STR-MUS-0044',
        'sourcesL': ['STR-MUS-0043'], 'sourcesR': ['STR-MUS-0044'],
        'originM': [0.045, 0.858, -0.055], 'insertM': [0.005, 0.840, -0.072],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'rigMode': 'pelvis', 'noMorphs': True, 'clearMm': 0.0, 'taubin': 1,
    },
    {
        'key': 'iliococcygeus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0146', 'idRight': 'STR-MUS-0147',
        'sourcesL': ['STR-MUS-0146'], 'sourcesR': ['STR-MUS-0147'],
        'originM': [0.044, 0.865, -0.015], 'insertM': [0.005, 0.825, -0.055],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'rigMode': 'pelvis', 'noMorphs': True, 'clearMm': 0.0, 'taubin': 1,
    },
    {
        'key': 'pubococcygeus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0308', 'idRight': 'STR-MUS-0309',
        'sourcesL': ['STR-MUS-0308'], 'sourcesR': ['STR-MUS-0309'],
        'originM': [0.015, 0.855, 0.015], 'insertM': [0.005, 0.822, -0.070],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'rigMode': 'pelvis', 'noMorphs': True, 'clearMm': 0.0, 'taubin': 1,
    },
    {
        'key': 'psoas_major', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0304', 'idRight': 'STR-MUS-0305',
        'sourcesL': ['STR-MUS-0304'], 'sourcesR': ['STR-MUS-0305'],
        'originM': [0.018, 1.150, -0.025], 'insertM': [0.088, 0.780, -0.012],
        'origTendonBand': 0.10, 'insTendonBand': 0.14,
        'chain': [('Femur', 0.810), ('Pelvis', 0.910), ('L5', 0.962), ('L4', 0.996), ('L3', 1.030), ('L2', 1.066), ('L1', 1.100), ('Thorax', 1.135)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.8, 'female': -0.2, 'lean': -0.2, 'muscular': 1.25, 'contract': 1.1},
    },
    {
        'key': 'iliacus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0144', 'idRight': 'STR-MUS-0145',
        'sourcesL': ['STR-MUS-0144'], 'sourcesR': ['STR-MUS-0145'],
        'originM': [0.095, 1.000, -0.025], 'insertM': [0.088, 0.775, -0.012],
        'origTendonBand': 0.08, 'insTendonBand': 0.14,
        'chain': [('Femur', 0.805), ('Pelvis', 0.905)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.7, 'female': -0.2, 'lean': -0.2, 'muscular': 1.1, 'contract': 1.0},
    },
    {
        'key': 'gluteus_minimus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0132', 'idRight': 'STR-MUS-0133',
        'sourcesL': ['STR-MUS-0132'], 'sourcesR': ['STR-MUS-0133'],
        'originM': [0.105, 0.962, -0.015], 'insertM': [0.146, 0.840, -0.010],
        'origTendonBand': 0.08, 'insTendonBand': 0.16,
        'chain': [('Femur', 0.856), ('Pelvis', 0.915)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.7, 'female': -0.2, 'lean': -0.2, 'muscular': 1.1, 'contract': 0.95},
    },
    {
        'key': 'piriformis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0286', 'idRight': 'STR-MUS-0287',
        'sourcesL': ['STR-MUS-0286'], 'sourcesR': ['STR-MUS-0287'],
        'originM': [0.026, 0.915, -0.055], 'insertM': [0.132, 0.858, -0.022],
        'origTendonBand': 0.10, 'insTendonBand': 0.22,
        'rigMode': 'x_pelvis_femur', 'medX': 0.055, 'latX': 0.108,
        'clearMm': 0.70, 'taubin': 2,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.75, 'contract': 0.65},
    },
    {
        'key': 'obturator_internus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0260', 'idRight': 'STR-MUS-0261',
        'sourcesL': ['STR-MUS-0260'], 'sourcesR': ['STR-MUS-0261'],
        'originM': [0.032, 0.860, 0.015], 'insertM': [0.118, 0.850, -0.022],
        'isFan': True, 'fanNormalM': [0.0, 1.0, 0.0],
        'origTendonBand': 0.08, 'insTendonBand': 0.22,
        'rigMode': 'x_pelvis_femur', 'medX': 0.068, 'latX': 0.105,
        'clearMm': 0.70, 'taubin': 2,
        'bulk': {'male': 0.4, 'female': -0.1, 'lean': -0.1, 'muscular': 0.65, 'contract': 0.55},
    },
    {
        'key': 'obturator_externus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0258', 'idRight': 'STR-MUS-0259',
        'sourcesL': ['STR-MUS-0258'], 'sourcesR': ['STR-MUS-0259'],
        'originM': [0.030, 0.825, 0.020], 'insertM': [0.122, 0.844, -0.028],
        'origTendonBand': 0.08, 'insTendonBand': 0.18,
        'rigMode': 'x_pelvis_femur', 'medX': 0.068, 'latX': 0.105,
        'clearMm': 0.70, 'taubin': 2,
        'bulk': {'male': 0.4, 'female': -0.1, 'lean': -0.1, 'muscular': 0.65, 'contract': 0.55},
    },
    {
        'key': 'superior_gemellus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0404', 'idRight': 'STR-MUS-0405',
        'sourcesL': ['STR-MUS-0404'], 'sourcesR': ['STR-MUS-0405'],
        'originM': [0.045, 0.870, -0.050], 'insertM': [0.125, 0.852, -0.018],
        'origTendonBand': 0.10, 'insTendonBand': 0.18,
        'rigMode': 'x_pelvis_femur', 'medX': 0.068, 'latX': 0.105,
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.1, 'lean': -0.1, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'inferior_gemellus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0154', 'idRight': 'STR-MUS-0155',
        'sourcesL': ['STR-MUS-0154'], 'sourcesR': ['STR-MUS-0155'],
        'originM': [0.056, 0.835, -0.058], 'insertM': [0.126, 0.848, -0.016],
        'origTendonBand': 0.10, 'insTendonBand': 0.18,
        'rigMode': 'x_pelvis_femur', 'medX': 0.072, 'latX': 0.108,
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.1, 'lean': -0.1, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'quadratus_femoris', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0312', 'idRight': 'STR-MUS-0313',
        'sourcesL': ['STR-MUS-0312'], 'sourcesR': ['STR-MUS-0313'],
        'originM': [0.056, 0.798, -0.036], 'insertM': [0.120, 0.834, -0.028],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'rigMode': 'x_pelvis_femur', 'medX': 0.072, 'latX': 0.105,
        'clearMm': 0.70, 'taubin': 2,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.7, 'contract': 0.6},
    },
    {
        'key': 'adductor_brevis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0019', 'idRight': 'STR-MUS-0020',
        'sourcesL': ['STR-MUS-0019'], 'sourcesR': ['STR-MUS-0020'],
        'originM': [0.022, 0.836, 0.036], 'insertM': [0.095, 0.672, -0.005],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'chain': [('Femur', 0.745), ('Pelvis', 0.822)],
        'clearMm': 0.80, 'taubin': 3,
        'bulk': {'male': 0.7, 'female': -0.2, 'lean': -0.2, 'muscular': 1.1, 'contract': 0.95},
    },
    {
        # Unified Adductor magnus + Adductor minimus (0003/0004)
        'key': 'adductor_magnus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0023', 'idRight': 'STR-MUS-0024',
        'sourcesL': ['STR-MUS-0023', 'STR-MUS-0003'], 'sourcesR': ['STR-MUS-0024', 'STR-MUS-0004'],
        'originM': [0.045, 0.815, -0.010], 'insertM': [0.068, 0.468, -0.015],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'isFan': True, 'fanNormalM': [0.35, 0.0, 0.93],
        'chain': [('Femur', 0.725), ('Pelvis', 0.805)],
        'clearMm': 0.90, 'taubin': 3,
        'bulk': {'male': 1.25, 'female': -0.3, 'lean': -0.3, 'muscular': 2.0, 'contract': 1.7},
    },
    {
        'key': 'vastus_intermedius', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0453', 'idRight': 'STR-MUS-0454',
        'sourcesL': ['STR-MUS-0453'], 'sourcesR': ['STR-MUS-0454'],
        'originM': [0.095, 0.802, 0.005], 'insertM': [0.088, 0.402, 0.032],
        'origTendonBand': 0.08, 'insTendonBand': 0.18,
        'chain': [('Tibia', 0.402), ('Femur', 0.448)],
        'clearMm': 1.20, 'taubin': 3,
        'bulk': {'male': 1.1, 'female': -0.25, 'lean': -0.25, 'muscular': 1.8, 'contract': 1.5},
    },

    # ==========================================================
    # Layer 2: Middle Thigh & Gluteus Medius (6 pairs)
    # ==========================================================
    {
        'key': 'gluteus_medius', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0130', 'idRight': 'STR-MUS-0131',
        'sourcesL': ['STR-MUS-0130'], 'sourcesR': ['STR-MUS-0131'],
        'originM': [0.105, 0.992, -0.025], 'insertM': [0.148, 0.832, -0.008],
        'origTendonBand': 0.16, 'insTendonBand': 0.14,
        'isFan': True, 'fanNormalM': [0.85, 0.0, -0.52],
        'colorMode': 'gluteus_med',
        'chain': [('Femur', 0.840), ('Pelvis', 0.925)],
        'clearMm': 1.10, 'deepClearMm': 0.65, 'taubin': 3,
        'bulk': {'male': 1.15, 'female': -0.25, 'lean': -0.25, 'muscular': 1.8, 'contract': 1.5},
    },
    {
        'key': 'pectineus', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0282', 'idRight': 'STR-MUS-0283',
        'sourcesL': ['STR-MUS-0282'], 'sourcesR': ['STR-MUS-0283'],
        'originM': [0.022, 0.862, 0.052], 'insertM': [0.095, 0.736, -0.002],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'chain': [('Femur', 0.765), ('Pelvis', 0.840)],
        'clearMm': 0.90, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 0.65, 'female': -0.15, 'lean': -0.15, 'muscular': 1.0, 'contract': 0.9},
    },
    {
        'key': 'adductor_longus', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0021', 'idRight': 'STR-MUS-0022',
        'sourcesL': ['STR-MUS-0021'], 'sourcesR': ['STR-MUS-0022'],
        'originM': [0.015, 0.840, 0.050], 'insertM': [0.092, 0.580, 0.002],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Femur', 0.745), ('Pelvis', 0.822)],
        'clearMm': 1.00, 'deepClearMm': 0.65, 'taubin': 3,
        'bulk': {'male': 1.0, 'female': -0.25, 'lean': -0.25, 'muscular': 1.6, 'contract': 1.4},
    },
    {
        'key': 'vastus_lateralis', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0455', 'idRight': 'STR-MUS-0456',
        'sourcesL': ['STR-MUS-0455'], 'sourcesR': ['STR-MUS-0456'],
        'originM': [0.135, 0.835, -0.005], 'insertM': [0.096, 0.390, 0.036],
        'origTendonBand': 0.18, 'insTendonBand': 0.16,
        'colorMode': 'vastus_lat',
        'chain': [('Tibia', 0.398), ('Femur', 0.446)],
        'clearMm': 1.40, 'deepClearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 1.6, 'female': -0.35, 'lean': -0.35, 'muscular': 2.6, 'contract': 2.2},
    },
    {
        'key': 'vastus_medialis', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0457', 'idRight': 'STR-MUS-0458',
        'sourcesL': ['STR-MUS-0457'], 'sourcesR': ['STR-MUS-0458'],
        'originM': [0.092, 0.788, 0.002], 'insertM': [0.078, 0.390, 0.038],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'colorMode': 'vastus_med',
        'chain': [('Tibia', 0.398), ('Femur', 0.446)],
        'clearMm': 1.30, 'deepClearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 1.5, 'female': -0.3, 'lean': -0.3, 'muscular': 2.4, 'contract': 2.0},
    },
    {
        'key': 'semimembranosus', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0350', 'idRight': 'STR-MUS-0351',
        'sourcesL': ['STR-MUS-0350'], 'sourcesR': ['STR-MUS-0351'],
        'originM': [0.056, 0.800, -0.038], 'insertM': [0.048, 0.388, -0.025],
        'origTendonBand': 0.24, 'insTendonBand': 0.16,
        'chain': [('Tibia', 0.402), ('Femur', 0.448), ('Femur', 0.730), ('Pelvis', 0.785)],
        'clearMm': 1.10, 'deepClearMm': 0.65, 'taubin': 3,
        'bulk': {'male': 1.25, 'female': -0.3, 'lean': -0.3, 'muscular': 2.0, 'contract': 1.7},
    },

    # ==========================================================
    # Layer 3: Superficial Gluteals, Straps & Hamstrings (7 pairs)
    # ==========================================================
    {
        'key': 'gluteus_maximus', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0128', 'idRight': 'STR-MUS-0129',
        'sourcesL': ['STR-MUS-0128'], 'sourcesR': ['STR-MUS-0129'],
        'originM': [0.015, 0.960, -0.088], 'insertM': [0.142, 0.715, -0.022],
        'isFan': True, 'fanNormalM': [0.35, 0.0, -0.94],
        'origTendonBand': 0.14, 'insTendonBand': 0.16,
        'rigMode': 'glut_max', 'colorMode': 'glut_max',
        'clearMm': 1.80, 'deepClearMm': 0.80, 'maxPushM': 0.0045, 'tLo': -0.10, 'tHi': 0.98, 'taubin': 4,
        'bulk': {'male': 1.5, 'female': -0.25, 'lean': -0.35, 'muscular': 2.4, 'contract': 2.1},
    },
    {
        'key': 'tensor_fasciae_latae', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0424', 'idRight': 'STR-MUS-0425',
        'sourcesL': ['STR-MUS-0424'], 'sourcesR': ['STR-MUS-0425'],
        'originM': [0.122, 0.962, 0.044], 'insertM': [0.148, 0.805, 0.016],
        'origTendonBand': 0.08, 'insTendonBand': 0.22,
        'chain': [('Femur', 0.835), ('Pelvis', 0.925)],
        'clearMm': 1.20, 'deepClearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.85, 'female': -0.2, 'lean': -0.2, 'muscular': 1.4, 'contract': 1.2},
    },
    {
        'key': 'sartorius', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0340', 'idRight': 'STR-MUS-0341',
        'sourcesL': ['STR-MUS-0340'], 'sourcesR': ['STR-MUS-0341'],
        'originM': [0.118, 0.945, 0.055], 'insertM': [0.042, 0.352, -0.018],
        'origTendonBand': 0.08, 'insTendonBand': 0.16,
        'chain': [('Tibia', 0.395), ('Femur', 0.445), ('Femur', 0.835), ('Pelvis', 0.915)],
        'clearMm': 1.20, 'deepClearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.8, 'female': -0.2, 'lean': -0.2, 'muscular': 1.3, 'contract': 1.1},
    },
    {
        'key': 'rectus_femoris', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0324', 'idRight': 'STR-MUS-0325',
        'sourcesL': ['STR-MUS-0324'], 'sourcesR': ['STR-MUS-0325'],
        'originM': [0.108, 0.912, 0.032], 'insertM': [0.085, 0.375, 0.045],
        'origTendonBand': 0.14, 'insTendonBand': 0.18,
        'chain': [('Tibia', 0.395), ('Femur', 0.442), ('Femur', 0.835), ('Pelvis', 0.895)],
        'clearMm': 1.30, 'deepClearMm': 0.80, 'taubin': 3,
        'bulk': {'male': 1.45, 'female': -0.3, 'lean': -0.3, 'muscular': 2.3, 'contract': 2.0},
    },
    {
        'key': 'gracilis', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0134', 'idRight': 'STR-MUS-0135',
        'sourcesL': ['STR-MUS-0134'], 'sourcesR': ['STR-MUS-0135'],
        'originM': [0.014, 0.835, 0.040], 'insertM': [0.042, 0.348, -0.022],
        'origTendonBand': 0.10, 'insTendonBand': 0.24,
        'chain': [('Tibia', 0.395), ('Femur', 0.445), ('Femur', 0.765), ('Pelvis', 0.820)],
        'clearMm': 1.10, 'deepClearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.75, 'female': -0.2, 'lean': -0.2, 'muscular': 1.2, 'contract': 1.0},
    },
    {
        # Unified Biceps femoris (Long head 0206/0207 + Short head 0366/0367)
        'key': 'biceps_femoris', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0206', 'idRight': 'STR-MUS-0207',
        'sourcesL': ['STR-MUS-0206', 'STR-MUS-0366'], 'sourcesR': ['STR-MUS-0207', 'STR-MUS-0367'],
        'originM': [0.058, 0.818, -0.042], 'insertM': [0.118, 0.398, -0.036],
        'origTendonBand': 0.14, 'insTendonBand': 0.22,
        'chain': [('Tibia', 0.405), ('Femur', 0.448), ('Femur', 0.725), ('Pelvis', 0.775)],
        'clearMm': 1.30, 'deepClearMm': 0.75, 'taubin': 3, 'weldJoinDist': 0.0005,
        'bulk': {'male': 1.35, 'female': -0.3, 'lean': -0.3, 'muscular': 2.2, 'contract': 1.9},
    },
    {
        'key': 'semitendinosus', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0356', 'idRight': 'STR-MUS-0357',
        'sourcesL': ['STR-MUS-0356'], 'sourcesR': ['STR-MUS-0357'],
        'originM': [0.056, 0.808, -0.042], 'insertM': [0.042, 0.354, -0.022],
        'origTendonBand': 0.12, 'insTendonBand': 0.30,
        'chain': [('Tibia', 0.398), ('Femur', 0.448), ('Femur', 0.735), ('Pelvis', 0.790)],
        'clearMm': 1.25, 'deepClearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 1.15, 'female': -0.25, 'lean': -0.25, 'muscular': 1.85, 'contract': 1.6},
    },
]


def create_hip_armature():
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


def eval_solid_bvh_from_objects(objs, voxel_size=0.0020, extra_xforms=None):
    dups = []
    for o in objs:
        d = o.copy()
        d.data = o.data.copy()
        xf = extra_xforms.get(o.name) @ o.matrix_world if (extra_xforms and o.name in extra_xforms) else o.matrix_world
        d.data.transform(xf)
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
    rem = tmp.modifiers.new(name='VoxelHipSkel', type='REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = voxel_size
    bpy.ops.object.modifier_apply(modifier=rem.name)
    m = tmp.data
    bvh = BVHTree.FromPolygons([v.co for v in m.vertices], [list(p.vertices) for p in m.polygons], all_triangles=False)
    bpy.data.objects.remove(tmp, do_unlink=True)
    if m.users == 0:
        bpy.data.meshes.remove(m)
    return bvh


def eval_posed_knee_bvh(skel_by_name, side, flex_deg=130.0, voxel_size=0.0020):
    s_char = 'l' if side == 'left' else 'r'
    sign = 1.0 if side == 'left' else -1.0
    pivot_b = gltf_to_blender([sign * 0.072, 0.4335, -0.030])
    rot_m = Matrix.Translation(pivot_b) @ Matrix.Rotation(math.radians(flex_deg), 4, 'X') @ Matrix.Translation(-pivot_b)
    objs = []
    extra = {}
    for bname in (f'femur_{s_char}',):
        if bname in skel_by_name:
            objs.append(skel_by_name[bname])
    troch_b = gltf_to_blender([sign * 0.072, 0.454, -0.012])
    pat_name = f'patella_{s_char}'
    if pat_name in skel_by_name:
        objs.append(skel_by_name[pat_name])
        extra[pat_name] = (
            Matrix.Translation(troch_b)
            @ Matrix.Rotation(math.radians(0.45 * flex_deg), 4, 'X')
            @ Matrix.Translation(-troch_b)
        )
    for bname in (f'tibia_{s_char}', f'fibula_{s_char}'):
        if bname in skel_by_name:
            objs.append(skel_by_name[bname])
            extra[bname] = rot_m
    if not objs:
        return None
    return eval_solid_bvh_from_objects(objs, voxel_size=voxel_size, extra_xforms=extra)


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


def build_hip_mesh_from_sources(spec, raw_map, target_name, side):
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
    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()
    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.01, p_max - p_min)
    return [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]


def taubin_smooth_hip(obj, spec, side, iterations=3):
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


def compute_hip_uv_and_colors(obj, spec, side):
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
    if spec.get('isFan'):
        fn = gltf_to_blender([sign * spec['fanNormalM'][0], spec['fanNormalM'][1], spec['fanNormalM'][2]]).normalized()
        fan_spread = fn.cross(v_axis)
        fan_spread = Vector((1, 0, 0)) if fan_spread.length < 1e-4 else fan_spread.normalized()
        apex = p_ins + v_axis * max(0.025, (p_ins - p_orig).length * 0.45)
        th_arr = [math.atan2((v.co - apex).dot(fan_spread), max(0.01, -(v.co - apex).dot(v_axis))) for v in verts]
        th_min, th_max = min(th_arr), max(th_arr)
        th_span = max(0.08, th_max - th_min)
        u_vals = [clamp((th - th_min) / th_span, 0.0, 1.0) * 0.85 for th in th_arr]
    else:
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
    ins_band = spec.get('insTendonBand', 0.12)
    color_mode = spec.get('colorMode')
    apon_mask = [1.0] * n_verts

    for i in range(n_verts):
        gx, gy, _gz = blender_to_gltf(verts[i].co)
        ax = abs(gx)
        tf = clamp(t_vals[i] + 0.016 * math.sin(u_vals[i] * math.pi * 40.0), 0.0, 1.0)
        blend = 1.0
        if orig_band > 0.001 and tf < orig_band:
            blend = smoothstep(tf, 0.0, orig_band)
        elif ins_band > 0.001 and tf > 1.0 - ins_band:
            blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)

        if color_mode == 'gluteus_med':
            # Superficial iliac crest gluteal aponeurosis + greater trochanter tendon
            if gy > 0.958:
                blend = min(blend, 1.0 - 0.80 * smoothstep(gy, 0.958, 0.992))
        elif color_mode == 'glut_max':
            # Sacroiliac thoracolumbar origin + lateral IT-tract insertion
            if ax < 0.028:
                blend = min(blend, 0.12 + 0.88 * smoothstep(ax, 0.008, 0.028))
            if ax > 0.122:
                blend = min(blend, 1.0 - 0.82 * smoothstep(ax, 0.122, 0.145))
        elif color_mode in ('vastus_lat', 'vastus_med'):
            # Lateral fascial sheen & distal patellar quadriceps tendon
            if color_mode == 'vastus_lat' and gy > 0.725 and ax > 0.132:
                blend = min(blend, 1.0 - 0.55 * smoothstep(gy, 0.725, 0.820))
            if gy < 0.456:
                blend = min(blend, smoothstep(gy, 0.395, 0.456))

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


def resolve_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.04, t_hi=0.96, max_push=0.0042, blend=0.82):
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
    pts = [(bname + side_suffix if bname in ('Femur', 'Tibia') else bname, pos) for bname, pos in chain]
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
    gx, gy, _gz = blender_to_gltf(co_blender)
    ax = abs(gx)
    sfx = '_L' if side == 'left' else '_R'
    rig_mode = spec.get('rigMode')

    if rig_mode == 'pelvis':
        return {'Pelvis': 1.0}
    elif rig_mode == 'x_pelvis_femur':
        w_lat = smoothstep(ax, spec['medX'], spec['latX'])
        raw = {'Pelvis': 1.0 - w_lat, f'Femur{sfx}': w_lat}
    elif rig_mode == 'glut_max':
        # Diagonal hip-joint transition: medial/superior sacroiliac -> Pelvis, lateral/inferior IT-band -> Femur
        w_fem_x = smoothstep(ax, 0.075, 0.135)
        w_fem_y = 1.0 - smoothstep(gy, 0.755, 0.865)
        w_fem = max(w_fem_x, w_fem_y) * (1.0 - smoothstep(gy, 0.905, 0.955) * (1.0 - smoothstep(ax, 0.085, 0.130)))
        raw = {'Pelvis': 1.0 - w_fem, f'Femur{sfx}': w_fem}
    else:
        raw = chain_weights(gy, spec['chain'], sfx)

    items = [(k, v) for k, v in raw.items() if v > 1e-4]
    if not items:
        return {f'Femur{sfx}': 1.0}
    items.sort(key=lambda kv: -kv[1])
    items = items[:4]
    total = sum(v for _, v in items)
    return {k: v / total for k, v in items}


def smooth_weights_laplacian(w_list, nbrs, passes=5, factor=0.50):
    n = len(w_list)
    cur = [dict(w) for w in w_list]
    for _ in range(passes):
        nxt = [None] * n
        for i in range(n):
            nb = nbrs[i]
            if not nb:
                nxt[i] = cur[i]
                continue
            acc = {}
            for k, v in cur[i].items():
                acc[k] = v * (1.0 - factor)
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


def assign_hip_weights(obj, spec, side, bone_names, nbrs=None):
    for bname in bone_names:
        if bname not in obj.vertex_groups:
            obj.vertex_groups.new(name=bname)
    vg_map = {vg.name: vg for vg in obj.vertex_groups}
    w_list = [compute_vertex_bone_weights(v.co, spec, side) for v in obj.data.vertices]
    if nbrs is not None and spec.get('rigMode') != 'pelvis':
        w_list = smooth_weights_laplacian(w_list, nbrs, passes=5, factor=0.50)
    for vi, w_dict in enumerate(w_list):
        for bname, w in w_dict.items():
            vg_map[bname].add([vi], w, 'REPLACE')
    return w_list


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


def add_hip_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, collider_bvh, side, knee_bvh=None, weight_list=None):
    if spec.get('noMorphs'):
        return
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)
    sign = 1.0 if side == 'left' else -1.0
    sfx = '_L' if side == 'left' else '_R'

    bw = [
        (math.sin(math.pi * clamp(t, 0.0, 1.0)) ** 1.15) * (0.30 + 0.70 * apon_mask[i])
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
        ('SK_Contract', float(bulk.get('contract', 1.0))),
        ('SK_Female', float(bulk.get('female', -0.25))),
        ('SK_Male', float(bulk.get('male', 1.0))),
        ('SK_Lean', float(bulk.get('lean', -0.25))),
        ('SK_Muscular', float(bulk.get('muscular', 1.6))),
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
            # Male Femur caliber expands boneRadiusScale=1.04 (~1.5mm); give thigh bellies subtle radial safety
            if sk_name == 'SK_Male' and spec['key'] in ('vastus_lateralis', 'vastus_medialis', 'vastus_intermedius', 'rectus_femoris', 'biceps_femoris', 'semimembranosus'):
                gx, gy, gz = blender_to_gltf(base[i])
                if 0.41 <= gy <= 0.84:
                    rad_b = Vector((gx - sign * 0.071, -(gz - (-0.018)), 0.0))
                    if rad_b.length > 1e-4:
                        rad_b.normalize()
                        d_vec += rad_b * (0.0014 * smoothstep(gy, 0.40, 0.48))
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

    knee_keys = (
        'rectus_femoris', 'vastus_lateralis', 'vastus_medialis', 'vastus_intermedius',
        'biceps_femoris', 'semitendinosus', 'semimembranosus', 'sartorius', 'gracilis',
    )
    quad_keys = ('rectus_femoris', 'vastus_lateralis', 'vastus_medialis', 'vastus_intermedius')
    if knee_bvh is not None and weight_list is not None and spec['key'] in knee_keys:
        theta = math.radians(145.0)
        q_fem = Quaternion((1.0, 0.0, 0.0, 0.0))
        q_tib = Quaternion((math.cos(0.5 * theta), math.sin(0.5 * theta), 0.0, 0.0))
        p_knee_b = gltf_to_blender([sign * 0.072, 0.4335, -0.030])
        tib_name = f'Tibia{sfx}'
        is_quad = spec['key'] in quad_keys
        clear_m = 0.0025 if is_quad else 0.0020
        q_blend_arr = []
        p_posed_arr = []
        deltas_posed = [Vector((0.0, 0.0, 0.0)) for _ in range(len(base))]
        def smooth_posed(arr, passes, factor):
            cur = list(arr)
            for _ in range(passes):
                nxt = list(cur)
                for i in range(len(base)):
                    if nbrs[i]:
                        avg_d = sum((cur[j] for j in nbrs[i]), Vector((0.0, 0.0, 0.0))) / len(nbrs[i])
                        nxt[i] = cur[i].lerp(avg_d, factor)
                cur = nxt
            return cur

        def taubin_posed(arr, passes, lam=0.33, mu=-0.34):
            cur = list(arr)
            for _ in range(passes):
                for fac in (lam, mu):
                    nxt = list(cur)
                    for i in range(len(base)):
                        if nbrs[i]:
                            avg_d = sum((cur[j] for j in nbrs[i]), Vector((0.0, 0.0, 0.0))) / len(nbrs[i])
                            nxt[i] = cur[i] + (avg_d - cur[i]) * fac
                    cur = nxt
            return cur

        def sagittal_inward(p):
            v = Vector((0.0, p.y - p_knee_b.y, p.z - p_knee_b.z))
            return -v.normalized() if v.length > 1e-6 else Vector((0.0, 1.0, 0.0))

        gy_arr = [0.0] * len(base)
        band_w_arr = [0.0] * len(base)
        tuck_w_arr = [0.0] * len(base)
        target_sd_arr = [0.0] * len(base)

        for i, p_rest in enumerate(base):
            w_t = weight_list[i].get(tib_name, 0.0)
            w_f = 1.0 - w_t
            q_blend = (q_fem * w_f + q_tib * w_t)
            if q_blend.magnitude > 1e-6:
                q_blend.normalize()
            else:
                q_blend = q_fem.copy()
            p_posed = p_knee_b + (q_blend @ (p_rest - p_knee_b))
            q_blend_arr.append(q_blend)
            p_posed_arr.append(p_posed)
            _, gy, gz = blender_to_gltf(p_rest)
            gy_arr[i] = gy
            if gy < 0.33 or gy > 0.56:
                continue
            band_w = smoothstep(gy, 0.33, 0.37) * (1.0 - smoothstep(gy, 0.51, 0.56))
            band_w_arr[i] = band_w
            if is_quad:
                rest_sd = 0.0060
                if collider_bvh is not None:
                    rloc, rcnorm, _ridx, _rd = collider_bvh.find_nearest(p_rest, 0.10)
                    if rloc is not None:
                        rest_sd = (p_rest - rloc).dot(rcnorm)
                tuck_w = (
                    smoothstep(gy, 0.358, 0.388)
                    * (1.0 - smoothstep(gy, 0.455, 0.505))
                    * smoothstep(gz, -0.026, -0.005)
                )
                target_sd = max(0.0036, rest_sd + 0.0005)
                tuck_w_arr[i] = tuck_w
                target_sd_arr[i] = target_sd
                loc, cnorm, _idx, _d = knee_bvh.find_nearest(p_posed, 0.15)
                if loc is not None:
                    posed_sd = (p_posed - loc).dot(cnorm)
                    if posed_sd > target_sd and tuck_w > 1e-4:
                        tuck_mag = min(0.048, (posed_sd - target_sd) * 0.95 * tuck_w)
                        deltas_posed[i] += sagittal_inward(p_posed) * tuck_mag
                    elif posed_sd < 0.0025:
                        need = min(0.022, (0.0025 - posed_sd) * band_w)
                        if need > 1e-5:
                            p_dir = cnorm if posed_sd >= -0.004 else ((loc - p_posed).normalized() if (loc - p_posed).dot(cnorm) > 0 else cnorm)
                            deltas_posed[i] += p_dir * need
            else:
                loc, cnorm, _idx, _d = knee_bvh.find_nearest(p_posed, 0.025)
                if loc is not None:
                    sd = (p_posed - loc).dot(cnorm)
                    if sd < clear_m:
                        need = min(0.022, (clear_m - sd) * band_w)
                        if need > 1e-5:
                            p_dir = cnorm if sd >= -0.004 else ((loc - p_posed).normalized() if (loc - p_posed).dot(cnorm) > 0 else cnorm)
                            deltas_posed[i] += p_dir * need

        if any(d.length > 1e-6 for d in deltas_posed):
            if is_quad:
                # Iteration 1-3 sagittal radial tuck + Taubin relaxation
                deltas_posed = taubin_posed(deltas_posed, 5, 0.34, -0.35)
                for i in range(len(base)):
                    if gy_arr[i] < 0.33 or gy_arr[i] > 0.56 or tuck_w_arr[i] <= 1e-4:
                        continue
                    p_cur = p_posed_arr[i] + deltas_posed[i]
                    loc, cnorm, _idx, _d = knee_bvh.find_nearest(p_cur, 0.15)
                    if loc is not None:
                        sd_cur = (p_cur - loc).dot(cnorm)
                        if sd_cur > target_sd_arr[i]:
                            res_mag = min(0.030, (sd_cur - target_sd_arr[i]) * 0.90 * tuck_w_arr[i])
                            deltas_posed[i] += sagittal_inward(p_cur) * res_mag
                deltas_posed = taubin_posed(deltas_posed, 4, 0.33, -0.34)
                for i in range(len(base)):
                    if gy_arr[i] < 0.34 or gy_arr[i] > 0.52 or tuck_w_arr[i] <= 1e-4:
                        continue
                    p_cur = p_posed_arr[i] + deltas_posed[i]
                    loc, cnorm, _idx, _d = knee_bvh.find_nearest(p_cur, 0.15)
                    if loc is not None:
                        sd_cur = (p_cur - loc).dot(cnorm)
                        if sd_cur > target_sd_arr[i] + 0.0018:
                            ceil_mag = min(0.018, (sd_cur - (target_sd_arr[i] + 0.0010)) * 0.85 * tuck_w_arr[i])
                            deltas_posed[i] += sagittal_inward(p_cur) * ceil_mag
                deltas_posed = taubin_posed(deltas_posed, 3, 0.32, -0.33)
                for i in range(len(base)):
                    env_w = smoothstep(gy_arr[i], 0.32, 0.35) * (1.0 - smoothstep(gy_arr[i], 0.53, 0.57))
                    deltas_posed[i] *= env_w
            else:
                deltas_posed = smooth_posed(deltas_posed, 6, 0.50)

            floor_m = 0.0028 if is_quad else 0.0025
            for i in range(len(base)):
                if gy_arr[i] < 0.31 or gy_arr[i] > 0.58:
                    continue
                p_final = p_posed_arr[i] + deltas_posed[i]
                loc2, cnorm2, _idx2, _d2 = knee_bvh.find_nearest(p_final, 0.030)
                if loc2 is not None:
                    sd2 = (p_final - loc2).dot(cnorm2)
                    if sd2 < floor_m:
                        p_dir2 = cnorm2 if sd2 >= -0.004 else ((loc2 - p_final).normalized() if (loc2 - p_final).dot(cnorm2) > 0 else cnorm2)
                        deltas_posed[i] += p_dir2 * min(0.016, floor_m - sd2)

            deltas_posed = taubin_posed(deltas_posed, 2, 0.28, -0.29) if is_quad else smooth_posed(deltas_posed, 1, 0.30)

            max_sd3_push = 0.008 if is_quad else 0.012
            for i in range(len(base)):
                if gy_arr[i] < 0.31 or gy_arr[i] > 0.58:
                    continue
                p_final = p_posed_arr[i] + deltas_posed[i]
                loc3, cnorm3, _idx3, _d3 = knee_bvh.find_nearest(p_final, 0.025)
                if loc3 is not None:
                    sd3 = (p_final - loc3).dot(cnorm3)
                    if sd3 < 0.0018:
                        p_dir3 = cnorm3 if sd3 >= -0.004 else ((loc3 - p_final).normalized() if (loc3 - p_final).dot(cnorm3) > 0 else cnorm3)
                        deltas_posed[i] += p_dir3 * min(max_sd3_push, 0.0018 - sd3)

            sk_knee = obj.shape_key_add(name='SK_Knee120', from_mix=False)
            sk_knee.value = 0.0
            for vi in range(len(base)):
                d_rest = q_blend_arr[vi].inverted() @ deltas_posed[vi] if deltas_posed[vi].length > 1e-6 else Vector((0.0, 0.0, 0.0))
                sk_knee.data[vi].co = base[vi] + d_rest


def create_hip_material():
    mat = bpy.data.materials.new('HipThighMuscleMat')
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

    # 1. Build clean flat 12-bone Hip/Thigh Armature
    arm_obj = create_hip_armature()
    deform_bones = list(BONE_PIVOTS_GLTF.keys())
    print(f'[HipBuild] Created standalone {1 + len(deform_bones)}-bone AnatoPose_Rig.')

    # 2. Import Lower-Limb + Pelvis + Lumbar Skeletal Colliders
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}
    col_objs = [skel_by_name[n] for n in SKEL_HIP_NODES if n in skel_by_name]
    bvh_skel = eval_solid_bvh_from_objects(col_objs, voxel_size=0.0020)
    bvh_knee120 = {
        'left': eval_posed_knee_bvh(skel_by_name, 'left', flex_deg=145.0, voxel_size=0.0020),
        'right': eval_posed_knee_bvh(skel_by_name, 'right', flex_deg=145.0, voxel_size=0.0020),
    }

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import Raw Z-Anatomy Hip & Thigh Muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    built = []  # (obj, spec, side, t_vals, apon_mask, nbrs, polys)
    for spec in HIP_SPECS:
        for side in ('left', 'right'):
            mid = spec['idLeft'] if side == 'left' else spec['idRight']
            obj = build_hip_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_hip(obj, spec, side, iterations=spec.get('taubin', 2))
            t_vals, apon_mask = compute_hip_uv_and_colors(obj, spec, side)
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
        if spec['key'] not in ('coccygeus', 'iliococcygeus', 'pubococcygeus'):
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
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l1, deep_clear, t_lo=t_lo, t_hi=t_hi, max_push=0.0034, blend=0.80)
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
        t_lo = spec.get('tLo', 0.04)
        t_hi = spec.get('tHi', 0.96)
        max_push = spec.get('maxPushM', 0.0042)
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001, t_lo=t_lo, t_hi=t_hi, max_push=max_push)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l2 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l2, deep_clear, t_lo=t_lo, t_hi=t_hi, max_push=max_push, blend=0.80)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 5. Rig to Pelvis/Lumbar/Thorax/Femur/Tibia, Bake Morphs, Strip Zero SKs
    hip_mat = create_hip_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        w_list = assign_hip_weights(obj, spec, side, deform_bones, nbrs=nbrs)
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        add_hip_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, bvh_skel, side, knee_bvh=bvh_knee120.get(side), weight_list=w_list)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(hip_mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 6. Export Standalone Hip & Thigh Pack (`muscles/hip_thigh.glb`) & Quantize Morphs
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj, *_ in built:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=HIP_PACK_GLB,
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
    raw_mb = os.path.getsize(HIP_PACK_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(HIP_PACK_GLB)
    opt_mb = os.path.getsize(HIP_PACK_GLB) / (1024 * 1024)
    print(f'[HipBuild] SUCCESS! Exported {len(built)} hip/thigh muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {HIP_PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
