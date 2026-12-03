"""
AnatoPose / ATLAS - Standalone Neck Muscle Pack Builder (v26.0)

Builds a standalone regional GLB pack `muscles/neck.glb` containing:
- A flat 15-bone `AnatoPose_Rig` (`Root` + 14 deform bones `Ribcage`, `Thorax`, `C7..C1`,
  `Skull`, `Clavicle_L/R`, `Scapula_L/R`, ALL parented directly to `Root` so `muscleEngine.js`
  synchronizes each world-relative transform without double-applying parent rotations).
- 32 curated BioDigital-aligned bilateral neck muscle pairs (64 SkinnedMeshes: superficial platysma,
  sternocleidomastoid, digastric, stylohyoid, sternohyoid, omohyoid, splenius capitis, levator scapulae
  + 24 deep hyoid, scalene, prevertebral, deep posterior cervical, and suboccipital pairs).
- Unified linear vertex colors (#d15c54 belly -> #f4ebe2 tendon), fibrous UVs, layer-ordered BVH
  bone & deep-muscle collision separation, top-4 normalized skinning weights, outer-wall-safe
  morph targets (`SK_Contract`, `SK_Female`, `SK_Male`, `SK_Lean`, `SK_Muscular`), zero-SK stripping,
  and 4-byte-aligned `KHR_mesh_quantization` INT16 morph targets.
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
NECK_PACK_GLB = os.path.join(OUT_DIR, 'neck.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

# Exact pivot coordinates in glTF Y-up meters matching GLB_PIVOTS_M
ROOT_PIVOT_GLTF = [0.0, 0.960, -0.028]
BONE_PIVOTS_GLTF = {
    'Ribcage':    ([0.0, 1.132, -0.013], 0.080),
    'Thorax':     ([0.0, 1.132, -0.013], 0.080),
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
}

SKEL_NECK_NODES = [
    'c1', 'c2', 'c3', 'c4', 'c5', 'c6', 'c7',
    't1', 't2', 't3', 't4', 't5', 't6',
    'rib1_l', 'rib1_r', 'rib2_l', 'rib2_r', 'rib3_l', 'rib3_r', 'rib4_l', 'rib4_r',
    'cc1_l', 'cc1_r', 'cc2_l', 'cc2_r', 'cc3_l', 'cc3_r',
    'sternum', 'clavicle_l', 'clavicle_r', 'scapula_l', 'scapula_r',
    'hyoid', 'mandible', 'occipital', 'temporal_l', 'temporal_r', 'sphenoid',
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


# 32 Curated BioDigital-aligned Neck Muscle Pairs (64 SkinnedMeshes)
# Anchors define piecewise-linear bone chains along `y` (default) or `z` (`chainAxis: 'z'`).
# Special rigModes handle multi-attachment muscles: 'scm', 'digastric', 'omohyoid', 'platysma'.
NECK_SPECS = [
    # =======================
    # Layer 1: Deep (24 pairs)
    # =======================
    {
        'key': 'mylohyoid', 'layer': 1, 'idLeft': 'STR-MUS-0244', 'idRight': 'STR-MUS-0245',
        'sourcesL': ['STR-MUS-0244'], 'sourcesR': ['STR-MUS-0245'],
        'originM': [0.008, 1.500, 0.040], 'insertM': [0.022, 1.522, 0.062],
        'origTendonBand': 0.12, 'insTendonBand': 0.08,
        'chain': [('C3', 1.500), ('Skull', 1.522)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.5, 'contract': 0.5},
    },
    {
        'key': 'geniohyoid', 'layer': 1, 'idLeft': 'STR-MUS-0126', 'idRight': 'STR-MUS-0127',
        'sourcesL': ['STR-MUS-0126'], 'sourcesR': ['STR-MUS-0127'],
        'originM': [0.006, 1.502, 0.032], 'insertM': [0.006, 1.509, 0.068],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chainAxis': 'z', 'chain': [('C3', 0.034), ('Skull', 0.066)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.1, 'lean': -0.1, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'sternothyroid', 'layer': 1, 'idLeft': 'STR-MUS-0386', 'idRight': 'STR-MUS-0387',
        'sourcesL': ['STR-MUS-0386'], 'sourcesR': ['STR-MUS-0387'],
        'originM': [0.012, 1.383, 0.034], 'insertM': [0.014, 1.476, 0.016],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chain': [('Ribcage', 1.388), ('C7', 1.425), ('C6', 1.450), ('C5', 1.474)],
        'clearMm': 0.70, 'taubin': 3,
        'bulk': {'male': 0.3, 'female': -0.1, 'lean': -0.1, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'thyrohyoid', 'layer': 1, 'idLeft': 'STR-MUS-0432', 'idRight': 'STR-MUS-0433',
        'sourcesL': ['STR-MUS-0432'], 'sourcesR': ['STR-MUS-0433'],
        'originM': [0.014, 1.469, 0.018], 'insertM': [0.014, 1.495, 0.025],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chain': [('C5', 1.470), ('C4', 1.482), ('C3', 1.494)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.25, 'female': -0.05, 'lean': -0.05, 'muscular': 0.4, 'contract': 0.35},
    },
    {
        'key': 'scalenus_anterior', 'layer': 1, 'idLeft': 'STR-MUS-0342', 'idRight': 'STR-MUS-0343',
        'sourcesL': ['STR-MUS-0342'], 'sourcesR': ['STR-MUS-0343'],
        'originM': [0.050, 1.414, 0.004], 'insertM': [0.024, 1.492, -0.004],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Ribcage', 1.416), ('C6', 1.445), ('C5', 1.468), ('C4', 1.490)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.85, 'contract': 0.8},
    },
    {
        'key': 'scalenus_medius', 'layer': 1, 'idLeft': 'STR-MUS-0344', 'idRight': 'STR-MUS-0345',
        'sourcesL': ['STR-MUS-0344'], 'sourcesR': ['STR-MUS-0345'],
        'originM': [0.050, 1.422, -0.012], 'insertM': [0.026, 1.516, -0.014],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Ribcage', 1.424), ('C6', 1.450), ('C5', 1.472), ('C4', 1.492), ('C3', 1.514)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.85, 'contract': 0.8},
    },
    {
        'key': 'scalenus_posterior', 'layer': 1, 'idLeft': 'STR-MUS-0346', 'idRight': 'STR-MUS-0347',
        'sourcesL': ['STR-MUS-0346'], 'sourcesR': ['STR-MUS-0347'],
        'originM': [0.068, 1.426, -0.032], 'insertM': [0.028, 1.475, -0.018],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Ribcage', 1.428), ('C6', 1.452), ('C5', 1.472)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.7, 'contract': 0.65},
    },
    {
        'key': 'longus_colli', 'layer': 1, 'idLeft': 'STR-MUS-0218', 'idRight': 'STR-MUS-0219',
        'sourcesL': ['STR-MUS-0218'], 'sourcesR': ['STR-MUS-0219'],
        'originM': [0.012, 1.392, -0.020], 'insertM': [0.010, 1.542, -0.004],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'chain': [('Thorax', 1.400), ('C7', 1.438), ('C6', 1.456), ('C5', 1.472), ('C4', 1.488), ('C3', 1.504), ('C2', 1.522), ('C1', 1.540)],
        'clearMm': 0.65, 'taubin': 3,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.55, 'contract': 0.5},
    },
    {
        'key': 'longus_capitis', 'layer': 1, 'idLeft': 'STR-MUS-0216', 'idRight': 'STR-MUS-0217',
        'sourcesL': ['STR-MUS-0216'], 'sourcesR': ['STR-MUS-0217'],
        'originM': [0.022, 1.462, -0.006], 'insertM': [0.008, 1.566, -0.004],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'chain': [('C6', 1.464), ('C5', 1.482), ('C4', 1.500), ('C3', 1.518), ('C2', 1.535), ('C1', 1.548), ('Skull', 1.564)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.1, 'lean': -0.1, 'muscular': 0.5, 'contract': 0.45},
    },
    {
        'key': 'rectus_capitis_anterior', 'layer': 1, 'idLeft': 'STR-MUS-0322', 'idRight': 'STR-MUS-0323',
        'sourcesL': ['STR-MUS-0322'], 'sourcesR': ['STR-MUS-0323'],
        'originM': [0.024, 1.547, -0.006], 'insertM': [0.008, 1.564, -0.001],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chain': [('C1', 1.547), ('Skull', 1.564)],
        'clearMm': 0.60, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.25},
    },
    {
        'key': 'rectus_capitis_lateralis', 'layer': 1, 'idLeft': 'STR-MUS-0326', 'idRight': 'STR-MUS-0327',
        'sourcesL': ['STR-MUS-0326'], 'sourcesR': ['STR-MUS-0327'],
        'originM': [0.036, 1.542, -0.017], 'insertM': [0.036, 1.560, -0.017],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'chain': [('C1', 1.543), ('Skull', 1.560)],
        'clearMm': 0.60, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.25},
    },
    {
        'key': 'splenius_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0378', 'idRight': 'STR-MUS-0379',
        'sourcesL': ['STR-MUS-0378'], 'sourcesR': ['STR-MUS-0379'],
        'originM': [0.008, 1.290, -0.095], 'insertM': [0.038, 1.538, -0.020],
        'origTendonBand': 0.14, 'insTendonBand': 0.14,
        'chain': [('Thorax', 1.360), ('C7', 1.436), ('C6', 1.456), ('C5', 1.474), ('C4', 1.492), ('C3', 1.510), ('C2', 1.526), ('C1', 1.540)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.9, 'contract': 0.8},
    },
    {
        'key': 'semispinalis_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0352', 'idRight': 'STR-MUS-0353',
        'sourcesL': ['STR-MUS-0352'], 'sourcesR': ['STR-MUS-0353'],
        'originM': [0.024, 1.365, -0.068], 'insertM': [0.008, 1.500, -0.048],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Thorax', 1.385), ('C7', 1.436), ('C6', 1.456), ('C5', 1.472), ('C4', 1.486), ('C3', 1.500)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.5, 'female': -0.15, 'lean': -0.15, 'muscular': 0.85, 'contract': 0.7},
    },
    {
        'key': 'spinalis_capitis', 'layer': 1, 'idLeft': 'STR-MUS-0370', 'idRight': 'STR-MUS-0371',
        'sourcesL': ['STR-MUS-0370'], 'sourcesR': ['STR-MUS-0371'],
        'originM': [0.018, 1.452, -0.056], 'insertM': [0.024, 1.568, -0.060],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('C6', 1.456), ('C5', 1.472), ('C4', 1.488), ('C3', 1.506), ('C2', 1.524), ('C1', 1.542), ('Skull', 1.566)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.85, 'contract': 0.75},
    },
    {
        'key': 'spinalis_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0372', 'idRight': 'STR-MUS-0373',
        'sourcesL': ['STR-MUS-0372'], 'sourcesR': ['STR-MUS-0373'],
        'originM': [0.005, 1.410, -0.072], 'insertM': [0.005, 1.510, -0.052],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'chain': [('Thorax', 1.412), ('C7', 1.440), ('C6', 1.458), ('C5', 1.474), ('C4', 1.490), ('C3', 1.508)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.55, 'contract': 0.45},
    },
    {
        'key': 'longissimus_capitis', 'layer': 1, 'idLeft': 'STR-MUS-0210', 'idRight': 'STR-MUS-0211',
        'sourcesL': ['STR-MUS-0210'], 'sourcesR': ['STR-MUS-0211'],
        'originM': [0.036, 1.416, -0.048], 'insertM': [0.056, 1.566, -0.026],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Thorax', 1.418), ('C7', 1.442), ('C6', 1.460), ('C5', 1.476), ('C4', 1.492), ('C3', 1.510), ('C2', 1.528), ('C1', 1.545), ('Skull', 1.566)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.5, 'female': -0.15, 'lean': -0.15, 'muscular': 0.8, 'contract': 0.7},
    },
    {
        'key': 'longissimus_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0212', 'idRight': 'STR-MUS-0213',
        'sourcesL': ['STR-MUS-0212'], 'sourcesR': ['STR-MUS-0213'],
        'originM': [0.034, 1.334, -0.082], 'insertM': [0.028, 1.518, -0.016],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Thorax', 1.380), ('C7', 1.438), ('C6', 1.456), ('C5', 1.472), ('C4', 1.488), ('C3', 1.504), ('C2', 1.518)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.75, 'contract': 0.65},
    },
    {
        # Z-Anatomy Note: STR-MUS-0469 is +X (left side), STR-MUS-0149 is -X (right side)
        'key': 'iliocostalis_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0469', 'idRight': 'STR-MUS-0149',
        'sourcesL': ['STR-MUS-0469'], 'sourcesR': ['STR-MUS-0149'],
        'originM': [0.068, 1.320, -0.085], 'insertM': [0.028, 1.490, -0.016],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'chain': [('Ribcage', 1.365), ('C7', 1.438), ('C6', 1.456), ('C5', 1.472), ('C4', 1.488)],
        'clearMm': 0.75, 'taubin': 3,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.7, 'contract': 0.6},
    },
    {
        'key': 'multifidus_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0238', 'idRight': 'STR-MUS-0239',
        'sourcesL': ['STR-MUS-0238'], 'sourcesR': ['STR-MUS-0239'],
        'originM': [0.020, 1.444, -0.036], 'insertM': [0.004, 1.536, -0.040],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'chain': [('C7', 1.444), ('C6', 1.458), ('C5', 1.472), ('C4', 1.488), ('C3', 1.504), ('C2', 1.520), ('C1', 1.536)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.55, 'contract': 0.45},
    },
    {
        'key': 'interspinales_cervicis', 'layer': 1, 'idLeft': 'STR-MUS-0172', 'idRight': 'STR-MUS-0173',
        'sourcesL': ['STR-MUS-0172'], 'sourcesR': ['STR-MUS-0173'],
        'originM': [0.004, 1.448, -0.062], 'insertM': [0.004, 1.536, -0.048],
        'origTendonBand': 0.08, 'insTendonBand': 0.08,
        'chain': [('C7', 1.448), ('C6', 1.460), ('C5', 1.474), ('C4', 1.488), ('C3', 1.504), ('C2', 1.520), ('C1', 1.536)],
        'clearMm': 0.60, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.25},
    },
    {
        'key': 'rectus_capitis_posterior_major', 'layer': 1, 'idLeft': 'STR-MUS-0328', 'idRight': 'STR-MUS-0329',
        'sourcesL': ['STR-MUS-0328'], 'sourcesR': ['STR-MUS-0329'],
        'originM': [0.004, 1.516, -0.048], 'insertM': [0.032, 1.559, -0.056],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'chain': [('C2', 1.518), ('C1', 1.538), ('Skull', 1.558)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.55, 'contract': 0.45},
    },
    {
        'key': 'rectus_capitis_posterior_minor', 'layer': 1, 'idLeft': 'STR-MUS-0330', 'idRight': 'STR-MUS-0331',
        'sourcesL': ['STR-MUS-0330'], 'sourcesR': ['STR-MUS-0331'],
        'originM': [0.003, 1.540, -0.050], 'insertM': [0.020, 1.562, -0.066],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'chain': [('C1', 1.541), ('Skull', 1.561)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.05, 'lean': -0.05, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'obliquus_capitis_superior', 'layer': 1, 'idLeft': 'STR-MUS-0256', 'idRight': 'STR-MUS-0257',
        'sourcesL': ['STR-MUS-0256'], 'sourcesR': ['STR-MUS-0257'],
        'originM': [0.038, 1.542, -0.022], 'insertM': [0.036, 1.562, -0.058],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'chain': [('C1', 1.543), ('Skull', 1.562)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.05, 'lean': -0.05, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'obliquus_capitis_inferior', 'layer': 1, 'idLeft': 'STR-MUS-0254', 'idRight': 'STR-MUS-0255',
        'sourcesL': ['STR-MUS-0254'], 'sourcesR': ['STR-MUS-0255'],
        'originM': [0.005, 1.513, -0.048], 'insertM': [0.038, 1.540, -0.018],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'chain': [('C2', 1.514), ('C1', 1.538)],
        'clearMm': 0.65, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.5, 'contract': 0.45},
    },

    # =============================
    # Layer 2: Superficial (7 pairs)
    # =============================
    {
        'key': 'sternocleidomastoid', 'layer': 2, 'idLeft': 'STR-MUS-0380', 'idRight': 'STR-MUS-0381',
        'sourcesL': ['STR-MUS-0380'], 'sourcesR': ['STR-MUS-0381'],
        'originM': [0.025, 1.388, 0.048], 'insertM': [0.058, 1.568, -0.032],
        'origTendonBand': 0.16, 'insTendonBand': 0.15,
        'rigMode': 'scm',
        'clearMm': 0.90, 'deepClearMm': 0.65, 'taubin': 4,
        'bulk': {'male': 1.2, 'female': -0.3, 'lean': -0.3, 'muscular': 1.8, 'contract': 1.7},
    },
    {
        # Unified Anterior (0027/0028) + Posterior (0296/0297) belly with pale intermediate hyoid tendon
        'key': 'digastric', 'layer': 2, 'idLeft': 'STR-MUS-0027', 'idRight': 'STR-MUS-0028',
        'sourcesL': ['STR-MUS-0027', 'STR-MUS-0296'], 'sourcesR': ['STR-MUS-0028', 'STR-MUS-0297'],
        'originM': [0.056, 1.564, -0.022], 'insertM': [0.008, 1.503, 0.068],
        'origTendonBand': 0.12, 'insTendonBand': 0.12,
        'rigMode': 'digastric', 'colorMode': 'digastric',
        'clearMm': 0.85, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.7, 'contract': 0.65},
    },
    {
        'key': 'stylohyoid', 'layer': 2, 'idLeft': 'STR-MUS-0390', 'idRight': 'STR-MUS-0391',
        'sourcesL': ['STR-MUS-0390'], 'sourcesR': ['STR-MUS-0391'],
        'originM': [0.039, 1.560, -0.005], 'insertM': [0.012, 1.501, 0.032],
        'origTendonBand': 0.14, 'insTendonBand': 0.14,
        'chain': [('C3', 1.503), ('Skull', 1.556)],
        'clearMm': 0.80, 'deepClearMm': 0.50, 'taubin': 2,
        'bulk': {'male': 0.3, 'female': -0.1, 'lean': -0.1, 'muscular': 0.45, 'contract': 0.4},
    },
    {
        'key': 'sternohyoid', 'layer': 2, 'idLeft': 'STR-MUS-0384', 'idRight': 'STR-MUS-0385',
        'sourcesL': ['STR-MUS-0384'], 'sourcesR': ['STR-MUS-0385'],
        'originM': [0.022, 1.392, 0.028], 'insertM': [0.007, 1.496, 0.034],
        'origTendonBand': 0.12, 'insTendonBand': 0.10,
        'chain': [('Ribcage', 1.396), ('C6', 1.435), ('C5', 1.462), ('C4', 1.480), ('C3', 1.494)],
        'clearMm': 0.85, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 0.4, 'female': -0.1, 'lean': -0.1, 'muscular': 0.6, 'contract': 0.55},
    },
    {
        'key': 'omohyoid', 'layer': 2, 'idLeft': 'STR-MUS-0264', 'idRight': 'STR-MUS-0265',
        'sourcesL': ['STR-MUS-0264'], 'sourcesR': ['STR-MUS-0265'],
        'originM': [0.098, 1.396, -0.056], 'insertM': [0.016, 1.496, 0.030],
        'origTendonBand': 0.12, 'insTendonBand': 0.10,
        'rigMode': 'omohyoid',
        'clearMm': 0.85, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 0.4, 'female': -0.1, 'lean': -0.1, 'muscular': 0.65, 'contract': 0.6},
    },
    {
        'key': 'splenius_capitis', 'layer': 2, 'idLeft': 'STR-MUS-0376', 'idRight': 'STR-MUS-0377',
        'sourcesL': ['STR-MUS-0376'], 'sourcesR': ['STR-MUS-0377'],
        'originM': [0.005, 1.362, -0.095], 'insertM': [0.056, 1.564, -0.044],
        'origTendonBand': 0.14, 'insTendonBand': 0.15,
        'chain': [('Thorax', 1.385), ('C7', 1.438), ('C6', 1.458), ('C5', 1.474), ('C4', 1.492), ('C3', 1.512), ('C2', 1.530), ('Skull', 1.558)],
        'clearMm': 0.90, 'deepClearMm': 0.65, 'taubin': 4,
        'bulk': {'male': 0.9, 'female': -0.25, 'lean': -0.25, 'muscular': 1.4, 'contract': 1.3},
    },
    {
        'key': 'levator_scapulae', 'layer': 2, 'idLeft': 'STR-MUS-0198', 'idRight': 'STR-MUS-0199',
        'sourcesL': ['STR-MUS-0198'], 'sourcesR': ['STR-MUS-0199'],
        'originM': [0.028, 1.534, -0.015], 'insertM': [0.082, 1.392, -0.090],
        'origTendonBand': 0.14, 'insTendonBand': 0.12,
        'chain': [('Scapula', 1.402), ('C6', 1.442), ('C5', 1.466), ('C4', 1.488), ('C3', 1.508), ('C2', 1.526), ('C1', 1.536)],
        'clearMm': 0.90, 'deepClearMm': 0.60, 'taubin': 4,
        'bulk': {'male': 0.85, 'female': -0.2, 'lean': -0.2, 'muscular': 1.3, 'contract': 1.2},
    },

    # =============================================
    # Layer 3: Outermost Superficial Sheet (1 pair)
    # =============================================
    {
        'key': 'platysma', 'layer': 3, 'idLeft': 'STR-MUS-0292', 'idRight': 'STR-MUS-0293',
        'sourcesL': ['STR-MUS-0292'], 'sourcesR': ['STR-MUS-0293'],
        'originM': [0.068, 1.402, 0.036], 'insertM': [0.036, 1.536, 0.064],
        'isFan': True, 'fanNormalM': [0.35, 0.25, 0.90],
        'origTendonBand': 0.10, 'insTendonBand': 0.08,
        'rigMode': 'platysma',
        'clearMm': 1.10, 'deepClearMm': 1.00, 'tLo': 0.04, 'tHi': 0.96, 'taubin': 4,
        'bulk': {'male': 0.35, 'female': -0.1, 'lean': -0.1, 'muscular': 0.55, 'contract': 0.65},
    },
]


def create_neck_armature():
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


def eval_solid_bvh_from_objects(objs, voxel_size=0.0018):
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
    rem = tmp.modifiers.new(name='VoxelNeckSkel', type='REMESH')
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


def build_neck_mesh_from_sources(spec, raw_map, target_name, side):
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

    # Smooth any tiny seam if uniting Digastric Anterior + Posterior bellies
    if len(sids) > 1:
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
    v_axis = Vector((0, 0, 1)) if v_axis.length < 1e-4 else v_axis.normalized()
    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.008, p_max - p_min)
    return [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]


def taubin_smooth_neck(obj, spec, side, iterations=3):
    me = obj.data
    n = len(me.vertices)
    if n < 8 or iterations <= 0:
        return
    nbrs, _ = build_nbrs_polys(me)
    t_vals = compute_t_vals(obj, spec, side)
    pin_w = [smoothstep(t, 0.03, 0.14) * (1.0 - smoothstep(t, 0.86, 0.97)) for t in t_vals]

    coords = [v.co.copy() for v in me.vertices]
    for _ in range(iterations):
        for factor in (0.42, -0.40):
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


def compute_neck_uv_and_colors(obj, spec, side):
    me = obj.data
    verts = me.vertices
    n_verts = len(verts)
    t_vals = compute_t_vals(obj, spec, side)
    sign = 1.0 if side == 'left' else -1.0

    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((0, 0, 1)) if v_axis.length < 1e-4 else v_axis.normalized()

    u_vals = [0.0] * n_verts
    if spec.get('isFan'):
        fn = gltf_to_blender([sign * spec['fanNormalM'][0], spec['fanNormalM'][1], spec['fanNormalM'][2]]).normalized()
        fan_spread = fn.cross(v_axis)
        fan_spread = Vector((1, 0, 0)) if fan_spread.length < 1e-4 else fan_spread.normalized()
        apex = p_ins + v_axis * max(0.02, (p_ins - p_orig).length * 0.45)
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
    orig_band = spec.get('origTendonBand', 0.12)
    ins_band = spec.get('insTendonBand', 0.12)
    is_digastric = (spec.get('colorMode') == 'digastric')

    for i in range(n_verts):
        tf = clamp(t_vals[i] + 0.018 * math.sin(u_vals[i] * math.pi * 40.0), 0.0, 1.0)
        blend = 1.0
        if orig_band > 0.001 and tf < orig_band:
            blend = smoothstep(tf, 0.0, orig_band)
        elif ins_band > 0.001 and tf > 1.0 - ins_band:
            blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)

        if is_digastric:
            _, gy, gz = blender_to_gltf(verts[i].co)
            # Intermediate hyoid tendon between Z ~ 0.025..0.043 and lower mandible/hyoid region
            if 0.022 <= gz <= 0.044 and gy <= 1.515:
                d_mid = abs(gz - 0.034) / 0.011
                hyoid_tendon = smoothstep(d_mid, 0.20, 1.0)
                blend = min(blend, hyoid_tendon)

        col_attr.data[i].color = (
            C_TENDON[0] + (C_BELLY[0] - C_TENDON[0]) * blend,
            C_TENDON[1] + (C_BELLY[1] - C_TENDON[1]) * blend,
            C_TENDON[2] + (C_BELLY[2] - C_TENDON[2]) * blend,
            1.0,
        )

    me.update()
    return t_vals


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


def resolve_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.05, t_hi=0.95, max_push=0.0042, blend=0.85):
    if bvh is None or clear_m <= 0.0:
        return verts
    n = len(verts)
    deltas = [Vector((0, 0, 0)) for _ in range(n)]
    for i in range(n):
        t = t_vals[i]
        w_t = smoothstep(t, t_lo, min(t_lo + 0.06, 0.25)) * (1.0 - smoothstep(t, max(t_hi - 0.06, 0.72), t_hi))
        if w_t < 1e-3:
            continue
        p = verts[i]
        loc, norm, _idx, _d = bvh.find_nearest(p, 0.018)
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
    """Piecewise-linear interpolation along sorted scalar chain [(boneKey, pos), ...]."""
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

    if rig_mode == 'scm':
        # Inferior sternal vs clavicular heads split smoothly by |x|; superior blends C6->C4->C2->Skull
        ax = abs(gx)
        w_clav_head = smoothstep(ax, 0.022, 0.036)
        inf_w = {'Ribcage': 1.0 - w_clav_head, f'Clavicle{sfx}': w_clav_head}
        w_sup = smoothstep(gy, 1.415, 1.565)
        if gy <= 1.430:
            raw = dict(inf_w)
            w_mid = smoothstep(gy, 1.400, 1.430) * 0.35
            raw['Ribcage'] = raw.get('Ribcage', 0.0) * (1.0 - w_mid)
            raw[f'Clavicle{sfx}'] = raw.get(f'Clavicle{sfx}', 0.0) * (1.0 - w_mid)
            raw['C6'] = w_mid
        elif gy >= 1.545:
            t_sk = smoothstep(gy, 1.545, 1.565)
            raw = {'C2': 1.0 - t_sk, 'Skull': t_sk}
        else:
            spine_w = chain_weights(gy, [('C6', 1.448), ('C4', 1.484), ('C2', 1.520), ('Skull', 1.555)], sfx)
            w_inf = 1.0 - smoothstep(gy, 1.418, 1.455)
            raw = {}
            for k, v in inf_w.items():
                raw[k] = raw.get(k, 0.0) + v * w_inf
            for k, v in spine_w.items():
                raw[k] = raw.get(k, 0.0) + v * (1.0 - w_inf)
    elif rig_mode == 'digastric':
        # Anterior tip (mandible, z>=0.056) -> Skull; intermediate tendon (hyoid, y<=1.514, 0.020<=z<=0.046) -> C3;
        # Posterior mastoid tip (y>=1.540 or z<=-0.010) -> Skull
        w_ant = smoothstep(gz, 0.044, 0.060)
        w_post = max(smoothstep(gy, 1.522, 1.548), smoothstep(-gz, 0.002, 0.016))
        w_skull = clamp(max(w_ant, w_post), 0.0, 1.0)
        raw = {'Skull': w_skull, 'C3': 1.0 - w_skull}
    elif rig_mode == 'omohyoid':
        # Inferior scapular belly (|x|>=0.058 or z<=-0.020) -> Scapula; intermediate tendon -> C6/C5; superior -> C3
        w_scap = max(smoothstep(abs(gx), 0.048, 0.072), smoothstep(-gz, 0.012, 0.032)) * (1.0 - smoothstep(gy, 1.445, 1.478))
        spine_w = chain_weights(gy, [('C6', 1.428), ('C5', 1.456), ('C3', 1.485)], sfx)
        raw = {f'Scapula{sfx}': w_scap}
        for k, v in spine_w.items():
            raw[k] = raw.get(k, 0.0) + v * (1.0 - w_scap)
    elif rig_mode == 'platysma':
        # Broad sheet: inferior fascia blends Ribcage medial (|x|<0.045) + Clavicle lateral (|x|>0.065);
        # mid-neck smoothly tracks C5 -> C3; superior border (>=1.508) anchors to mandible (Skull)
        ax = abs(gx)
        w_clav = smoothstep(ax, 0.042, 0.070)
        inf_w = {'Ribcage': 1.0 - w_clav, f'Clavicle{sfx}': w_clav}
        w_inf = 1.0 - smoothstep(gy, 1.415, 1.462)
        upper_w = chain_weights(gy, [('C5', 1.462), ('C3', 1.490), ('Skull', 1.515)], sfx)
        raw = {}
        for k, v in inf_w.items():
            raw[k] = raw.get(k, 0.0) + v * w_inf
        for k, v in upper_w.items():
            raw[k] = raw.get(k, 0.0) + v * (1.0 - w_inf)
    else:
        val = gz if spec.get('chainAxis') == 'z' else gy
        raw = chain_weights(val, spec['chain'], sfx)

    # Prune tiny weights, keep top-4, normalize strictly to 1.0
    items = [(k, v) for k, v in raw.items() if v > 1e-4]
    if not items:
        return {'C4': 1.0}
    items.sort(key=lambda kv: -kv[1])
    items = items[:4]
    total = sum(v for _, v in items)
    return {k: v / total for k, v in items}


def assign_neck_weights(obj, spec, side, bone_names):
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
            n.z = 1.0
    return normals


def add_neck_shape_keys(obj, spec, t_vals, nbrs, polys, collider_bvh):
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)
    bw = [math.sin(math.pi * clamp(t, 0.0, 1.0)) ** 1.25 for t in t_vals]

    out_mask = [1.0] * len(base)
    if collider_bvh is not None:
        for i, p in enumerate(base):
            loc, cnorm, _idx, _d = collider_bvh.find_nearest(p, 0.035)
            if loc is not None:
                out_mask[i] = smoothstep(norms[i].dot(cnorm), 0.0, 0.45)

    bulk = spec.get('bulk', {})
    sk_defs = [
        ('SK_Contract', float(bulk.get('contract', 0.4))),
        ('SK_Female', float(bulk.get('female', -0.1))),
        ('SK_Male', float(bulk.get('male', 0.4))),
        ('SK_Lean', float(bulk.get('lean', -0.1))),
        ('SK_Muscular', float(bulk.get('muscular', 0.6))),
    ]
    for sk_name, delta_mm in sk_defs:
        sk = obj.shape_key_add(name=sk_name, from_mix=False)
        sk.value = 0.0
        if abs(delta_mm) < 1e-4:
            for vi in range(len(base)):
                sk.data[vi].co = base[vi]
            continue
        deltas = [
            norms[i] * (delta_mm * 0.001 * bw[i] * (out_mask[i] if delta_mm < 0 else (0.35 + 0.65 * out_mask[i])))
            for i in range(len(base))
        ]
        for _ in range(3):
            nxt = list(deltas)
            for i in range(len(base)):
                if nbrs[i]:
                    avg = sum((deltas[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                    nxt[i] = deltas[i].lerp(avg, 0.45)
            deltas = nxt
        for vi in range(len(base)):
            sk.data[vi].co = base[vi] + deltas[vi]


def create_neck_material():
    mat = bpy.data.materials.new('NeckMuscleMat')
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

    # 1. Build clean flat 15-bone Neck Armature
    arm_obj = create_neck_armature()
    deform_bones = list(BONE_PIVOTS_GLTF.keys())
    print(f'[NeckBuild] Created standalone {1 + len(deform_bones)}-bone AnatoPose_Rig.')

    # 2. Import Neck, Upper Thorax, Clavicle, Scapula, Hyoid & Cranial Base colliders
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}
    col_objs = [skel_by_name[n] for n in SKEL_NECK_NODES if n in skel_by_name]
    bvh_skel = eval_solid_bvh_from_objects(col_objs, voxel_size=0.0018)

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import Raw Z-Anatomy Neck Muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    built = []  # (obj, spec, side, t_vals, nbrs, polys)
    for spec in NECK_SPECS:
        for side in ('left', 'right'):
            mid = spec['idLeft'] if side == 'left' else spec['idRight']
            obj = build_neck_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_neck(obj, spec, side, iterations=spec.get('taubin', 3))
            t_vals = compute_neck_uv_and_colors(obj, spec, side)
            nbrs, polys = build_nbrs_polys(obj.data)
            built.append((obj, spec, side, t_vals, nbrs, polys))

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
    for obj, spec, side, t_vals, nbrs, polys in built:
        if spec['layer'] != 1:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        verts = resolve_against_bvh(
            verts, t_vals, nbrs, bvh_skel, spec.get('clearMm', 0.7) * 0.001,
            t_lo=spec.get('tLo', 0.05), t_hi=spec.get('tHi', 0.95),
        )
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()
        l1_verts.extend(verts)
        for p in polys:
            l1_polys.append([vi + l1_off for vi in p])
        l1_off += len(verts)

    bvh_layer1 = BVHTree.FromPolygons(l1_verts, l1_polys, all_triangles=False) if l1_polys else None

    l2_verts, l2_polys, l2_off = list(l1_verts), list(l1_polys), l1_off
    for obj, spec, side, t_vals, nbrs, polys in built:
        if spec['layer'] != 2:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        t_lo = spec.get('tLo', 0.05)
        t_hi = spec.get('tHi', 0.95)
        verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec.get('clearMm', 0.85) * 0.001, t_lo=t_lo, t_hi=t_hi)
        deep_clear = spec.get('deepClearMm', 0.55) * 0.001
        if deep_clear > 0.0 and bvh_layer1 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_layer1, deep_clear, t_lo=max(t_lo, 0.08), t_hi=min(t_hi, 0.92), max_push=0.0032, blend=0.80)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()
        l2_verts.extend(verts)
        for p in polys:
            l2_polys.append([vi + l2_off for vi in p])
        l2_off += len(verts)

    bvh_layer2 = BVHTree.FromPolygons(l2_verts, l2_polys, all_triangles=False) if l2_polys else None

    for obj, spec, side, t_vals, nbrs, polys in built:
        if spec['layer'] != 3:
            continue
        verts = [v.co.copy() for v in obj.data.vertices]
        t_lo = spec.get('tLo', 0.04)
        t_hi = spec.get('tHi', 0.96)
        verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec.get('clearMm', 1.1) * 0.001, t_lo=t_lo, t_hi=t_hi)
        deep_clear = spec.get('deepClearMm', 1.0) * 0.001
        if deep_clear > 0.0 and bvh_layer2 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_layer2, deep_clear, t_lo=max(t_lo, 0.06), t_hi=min(t_hi, 0.94), max_push=0.0040, blend=0.82)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 5. Rig to Cervical/Thorax/Clavicle/Scapula/Skull Bones, Bake Morphs, Strip Zero SKs
    neck_mat = create_neck_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, nbrs, polys in built:
        assign_neck_weights(obj, spec, side, deform_bones)
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        add_neck_shape_keys(obj, spec, t_vals, nbrs, polys, bvh_skel)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(neck_mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 6. Export Standalone Neck Pack (`muscles/neck.glb`) & Quantize Morphs
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj, *_ in built:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=NECK_PACK_GLB,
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
    raw_mb = os.path.getsize(NECK_PACK_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(NECK_PACK_GLB)
    opt_mb = os.path.getsize(NECK_PACK_GLB) / (1024 * 1024)
    print(f'[NeckBuild] SUCCESS! Exported {len(built)} neck muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {NECK_PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
