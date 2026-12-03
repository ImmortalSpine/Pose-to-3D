"""
AnatoPose / ATLAS - Standalone Lower Leg & Foot Muscle Pack Builder (v30.0)

Builds a standalone regional GLB pack `muscles/lower_leg_foot.glb` containing:
- A flat 7-bone `AnatoPose_Rig` (`Root` + 6 deform bones `Femur_L/R`, `Tibia_L/R`,
  `Foot_L/R`, ALL parented directly to `Root` so `muscleEngine.js` syncs each
  world-relative transform without double-applying parent rotations).
- 26 curated BioDigital-aligned bilateral Lower Leg & Foot muscle pairs (52 SkinnedMeshes):
  * Layer 1 (Deep Posterior, Deep Anterior & Deep Plantar Foot, 11 pairs): Popliteus,
    Tibialis posterior, Flexor digitorum longus, Flexor hallucis longus, Extensor
    hallucis longus, unified 2-head Flexor hallucis brevis, unified 2-head Adductor
    hallucis, Flexor digiti minimi brevis of foot, Opponens digiti minimi of foot,
    Plantar interossei of foot, Dorsal interossei of foot.
  * Layer 2 (Soleus w/ deep Achilles slip, Plantaris, Middle Anterior/Lateral & Mid Foot,
    9 pairs): Soleus, Plantaris, Extensor digitorum longus, Fibularis tertius,
    Fibularis brevis, Extensor digitorum brevis, Extensor hallucis brevis, Quadratus
    plantae, Lumbricals of foot.
  * Layer 3 (Superficial Calf w/ unified Achilles tendon, Shin, Lateral Leg & Plantar Foot,
    6 pairs): Unified 2-head Gastrocnemius (+ sculpted Calcaneal/Achilles tendon),
    Tibialis anterior, Fibularis longus, Abductor hallucis, Flexor digitorum brevis,
    Abductor digiti minimi of foot.
- Unified linear vertex colors (#d15c54 belly -> #f4ebe2 tendon/aponeurosis), fibrous UVs,
  layer-ordered BVH collision separation against Femur/Patella/Tibia/Fibula/26 Foot bones,
  top-4 normalized skinning weights, outer-wall-safe morph targets, zero-SK stripping, and
  4-byte-aligned `KHR_mesh_quantization` INT16 morph targets.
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
PACK_GLB = os.path.join(OUT_DIR, 'lower_leg_foot.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

ROOT_PIVOT_GLTF = [0.0, 0.960, -0.028]
BONE_PIVOTS_GLTF = {
    'Femur_L': ([0.0705, 0.864, -0.0073], 0.080),
    'Femur_R': ([-0.0705, 0.864, -0.0073], 0.080),
    'Tibia_L': ([0.072, 0.4335, -0.030], 0.080),
    'Tibia_R': ([-0.072, 0.4335, -0.030], 0.080),
    'Foot_L':  ([0.074, 0.080, -0.038], 0.080),
    'Foot_R':  ([-0.074, 0.080, -0.038], 0.080),
}

_FOOT_BASE_NAMES = [
    'talus', 'calcaneus', 'navicular', 'cuboid',
    'med_cuneiform', 'int_cuneiform', 'lat_cuneiform',
    'mt1', 'mt2', 'mt3', 'mt4', 'mt5',
    'pph1_foot', 'pph2_foot', 'pph3_foot', 'pph4_foot', 'pph5_foot',
    'mph2_foot', 'mph3_foot', 'mph4_foot', 'mph5_foot',
    'dph1_foot', 'dph2_foot', 'dph3_foot', 'dph4_foot', 'dph5_foot',
]
SKEL_LOWER_LEG_NODES = [
    f'{b}_{s}'
    for s in ('l', 'r')
    for b in (['femur', 'patella', 'tibia', 'fibula'] + _FOOT_BASE_NAMES)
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


LOWER_LEG_SPECS = [
    # ==========================================================
    # Layer 1: Deep Posterior, Deep Anterior & Deep Plantar Foot (11 pairs)
    # ==========================================================
    {
        'key': 'popliteus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0294', 'idRight': 'STR-MUS-0295',
        'sourcesL': ['STR-MUS-0294'], 'sourcesR': ['STR-MUS-0295'],
        'originM': [0.112, 0.455, -0.040], 'insertM': [0.062, 0.348, -0.036],
        'origTendonBand': 0.14, 'insTendonBand': 0.10,
        'chain': [('Tibia', 0.405), ('Femur', 0.448)],
        'clearMm': 0.75, 'taubin': 2,
        'bulk': {'male': 0.45, 'female': -0.15, 'lean': -0.15, 'muscular': 0.75, 'contract': 0.65},
    },
    {
        'key': 'tibialis_posterior', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0436', 'idRight': 'STR-MUS-0437',
        'sourcesL': ['STR-MUS-0436'], 'sourcesR': ['STR-MUS-0437'],
        'originM': [0.088, 0.375, -0.042], 'insertM': [0.056, 0.042, 0.015],
        'origTendonBand': 0.08, 'insTendonBand': 0.24,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 0.85, 'taubin': 2,
        'bulk': {'male': 0.75, 'female': -0.20, 'lean': -0.20, 'muscular': 1.25, 'contract': 1.05},
    },
    {
        'key': 'flexor_digitorum_longus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0114', 'idRight': 'STR-MUS-0115',
        'sourcesL': ['STR-MUS-0114'], 'sourcesR': ['STR-MUS-0115'],
        'originM': [0.065, 0.345, -0.048], 'insertM': [0.110, 0.012, 0.118],
        'origTendonBand': 0.08, 'insTendonBand': 0.32,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 0.85, 'taubin': 2,
        'bulk': {'male': 0.65, 'female': -0.15, 'lean': -0.15, 'muscular': 1.05, 'contract': 0.90},
    },
    {
        'key': 'flexor_hallucis_longus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0118', 'idRight': 'STR-MUS-0119',
        'sourcesL': ['STR-MUS-0118'], 'sourcesR': ['STR-MUS-0119'],
        'originM': [0.105, 0.320, -0.052], 'insertM': [0.070, 0.012, 0.112],
        'origTendonBand': 0.08, 'insTendonBand': 0.30,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 0.85, 'taubin': 2,
        'bulk': {'male': 0.70, 'female': -0.18, 'lean': -0.18, 'muscular': 1.15, 'contract': 0.95},
    },
    {
        'key': 'extensor_hallucis_longus', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0084', 'idRight': 'STR-MUS-0085',
        'sourcesL': ['STR-MUS-0084'], 'sourcesR': ['STR-MUS-0085'],
        'originM': [0.098, 0.295, -0.032], 'insertM': [0.072, 0.028, 0.098],
        'origTendonBand': 0.08, 'insTendonBand': 0.32,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 0.85, 'taubin': 2,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.90, 'contract': 0.80},
    },
    {
        # Unified 2-head Flexor hallucis brevis (Medial 0224/0225 + Lateral 0180/0181)
        'key': 'flexor_hallucis_brevis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0224', 'idRight': 'STR-MUS-0225',
        'sourcesL': ['STR-MUS-0224', 'STR-MUS-0180'], 'sourcesR': ['STR-MUS-0225', 'STR-MUS-0181'],
        'originM': [0.072, 0.044, 0.008], 'insertM': [0.070, 0.014, 0.085],
        'origTendonBand': 0.12, 'insTendonBand': 0.14,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.35, 'taubin': 1,
    },
    {
        # Unified 2-head Adductor hallucis (Oblique 0248/0249 + Transverse 0439/0440)
        'key': 'adductor_hallucis', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0248', 'idRight': 'STR-MUS-0249',
        'sourcesL': ['STR-MUS-0248', 'STR-MUS-0439'], 'sourcesR': ['STR-MUS-0249', 'STR-MUS-0440'],
        'originM': [0.100, 0.038, 0.008], 'insertM': [0.082, 0.018, 0.070],
        'origTendonBand': 0.10, 'insTendonBand': 0.14,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.35, 'taubin': 1,
    },
    {
        'key': 'flexor_digiti_minimi_brevis_foot', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0108', 'idRight': 'STR-MUS-0109',
        'sourcesL': ['STR-MUS-0108'], 'sourcesR': ['STR-MUS-0109'],
        'originM': [0.115, 0.025, -0.004], 'insertM': [0.132, 0.014, 0.065],
        'origTendonBand': 0.10, 'insTendonBand': 0.14,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.35, 'taubin': 1,
    },
    {
        'key': 'opponens_digiti_minimi_foot', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0005', 'idRight': 'STR-MUS-0006',
        'sourcesL': ['STR-MUS-0005'], 'sourcesR': ['STR-MUS-0006'],
        'originM': [0.112, 0.025, -0.004], 'insertM': [0.125, 0.020, 0.036],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.30, 'taubin': 1,
    },
    {
        'key': 'plantar_interossei_foot', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0288', 'idRight': 'STR-MUS-0289',
        'sourcesL': ['STR-MUS-0288'], 'sourcesR': ['STR-MUS-0289'],
        'originM': [0.110, 0.035, 0.014], 'insertM': [0.115, 0.022, 0.082],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.25, 'taubin': 1,
    },
    {
        'key': 'dorsal_interossei_foot', 'buildLayer': 1, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0064', 'idRight': 'STR-MUS-0065',
        'sourcesL': ['STR-MUS-0064'], 'sourcesR': ['STR-MUS-0065'],
        'originM': [0.098, 0.044, 0.020], 'insertM': [0.102, 0.024, 0.086],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.25, 'taubin': 1,
    },

    # ==========================================================
    # Layer 2: Soleus, Plantaris, Middle Leg & Mid-Layer Foot (9 pairs)
    # ==========================================================
    {
        'key': 'soleus', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0368', 'idRight': 'STR-MUS-0369',
        'sourcesL': ['STR-MUS-0368'], 'sourcesR': ['STR-MUS-0369'],
        'originM': [0.085, 0.405, -0.046], 'insertM': [0.0755, 0.040, -0.0835],
        'origTendonBand': 0.10, 'insTendonBand': 0.26,
        'addAchilles': 'soleus', 'colorMode': 'soleus_achilles',
        'chain': [('Foot', 0.064), ('Tibia', 0.104)],
        'clearMm': 1.05, 'deepClearMm': 0.50, 'taubin': 3,
        'bulk': {'male': 1.25, 'female': -0.25, 'lean': -0.25, 'muscular': 2.0, 'contract': 1.7},
    },
    {
        'key': 'plantaris', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0290', 'idRight': 'STR-MUS-0291',
        'sourcesL': ['STR-MUS-0290'], 'sourcesR': ['STR-MUS-0291'],
        'originM': [0.096, 0.505, -0.020], 'insertM': [0.062, 0.032, -0.082],
        'origTendonBand': 0.08, 'insTendonBand': 0.72,
        'chain': [('Foot', 0.066), ('Tibia', 0.104), ('Tibia', 0.415), ('Femur', 0.455)],
        'clearMm': 0.80, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.10, 'lean': -0.10, 'muscular': 0.55, 'contract': 0.50},
    },
    {
        'key': 'extensor_digitorum_longus', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0080', 'idRight': 'STR-MUS-0081',
        'sourcesL': ['STR-MUS-0080'], 'sourcesR': ['STR-MUS-0081'],
        'originM': [0.112, 0.415, -0.032], 'insertM': [0.091, 0.092, -0.015],
        'origTendonBand': 0.08, 'insTendonBand': 0.22,
        'chain': [('Foot', 0.080), ('Tibia', 0.115)],
        'clearMm': 1.05, 'deepClearMm': 0.45, 'taubin': 2,
        'bulk': {'male': 0.70, 'female': -0.20, 'lean': -0.20, 'muscular': 1.15, 'contract': 1.0},
    },
    {
        'key': 'fibularis_tertius', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0104', 'idRight': 'STR-MUS-0105',
        'sourcesL': ['STR-MUS-0104'], 'sourcesR': ['STR-MUS-0105'],
        'originM': [0.102, 0.152, -0.036], 'insertM': [0.112, 0.034, 0.010],
        'origTendonBand': 0.10, 'insTendonBand': 0.26,
        'chain': [('Foot', 0.068), ('Tibia', 0.102)],
        'clearMm': 0.80, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.10, 'lean': -0.10, 'muscular': 0.55, 'contract': 0.50},
    },
    {
        'key': 'fibularis_brevis', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0100', 'idRight': 'STR-MUS-0101',
        'sourcesL': ['STR-MUS-0100'], 'sourcesR': ['STR-MUS-0101'],
        'originM': [0.112, 0.292, -0.044], 'insertM': [0.115, 0.028, -0.012],
        'origTendonBand': 0.08, 'insTendonBand': 0.26,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 0.90, 'taubin': 2,
        'bulk': {'male': 0.55, 'female': -0.15, 'lean': -0.15, 'muscular': 0.90, 'contract': 0.80},
    },
    {
        'key': 'extensor_digitorum_brevis', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0078', 'idRight': 'STR-MUS-0079',
        'sourcesL': ['STR-MUS-0078'], 'sourcesR': ['STR-MUS-0079'],
        'originM': [0.106, 0.062, -0.026], 'insertM': [0.120, 0.020, 0.108],
        'origTendonBand': 0.10, 'insTendonBand': 0.28,
        'rigMode': 'foot', 'clearMm': 0.55, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.10, 'lean': -0.10, 'muscular': 0.55, 'contract': 0.45},
    },
    {
        'key': 'extensor_hallucis_brevis', 'buildLayer': 2, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0082', 'idRight': 'STR-MUS-0083',
        'sourcesL': ['STR-MUS-0082'], 'sourcesR': ['STR-MUS-0083'],
        'originM': [0.094, 0.065, -0.022], 'insertM': [0.072, 0.030, 0.088],
        'origTendonBand': 0.10, 'insTendonBand': 0.24,
        'rigMode': 'foot', 'clearMm': 0.55, 'taubin': 2,
        'bulk': {'male': 0.30, 'female': -0.10, 'lean': -0.10, 'muscular': 0.45, 'contract': 0.40},
    },
    {
        'key': 'quadratus_plantae', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0316', 'idRight': 'STR-MUS-0317',
        'sourcesL': ['STR-MUS-0316'], 'sourcesR': ['STR-MUS-0317'],
        'originM': [0.076, 0.028, -0.058], 'insertM': [0.096, 0.022, 0.012],
        'origTendonBand': 0.10, 'insTendonBand': 0.12,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.40, 'taubin': 1,
    },
    {
        'key': 'lumbricals_foot', 'buildLayer': 2, 'uiLayer': 'deep',
        'idLeft': 'STR-MUS-0220', 'idRight': 'STR-MUS-0221',
        'sourcesL': ['STR-MUS-0220'], 'sourcesR': ['STR-MUS-0221'],
        'originM': [0.082, 0.022, 0.002], 'insertM': [0.084, 0.016, 0.085],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'foot', 'noMorphs': True, 'clearMm': 0.30, 'taubin': 1,
    },

    # ==========================================================
    # Layer 3: Superficial Calf, Shin, Lateral Leg & Plantar Foot (6 pairs)
    # ==========================================================
    {
        # Unified 2-head Gastrocnemius (Medial 0226/0227 + Lateral 0182/0183) + Achilles tendon
        'key': 'gastrocnemius', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0226', 'idRight': 'STR-MUS-0227',
        'sourcesL': ['STR-MUS-0226', 'STR-MUS-0182'], 'sourcesR': ['STR-MUS-0227', 'STR-MUS-0183'],
        'originM': [0.084, 0.495, -0.034], 'insertM': [0.0755, 0.036, -0.0885],
        'origTendonBand': 0.10, 'insTendonBand': 0.35,
        'addAchilles': 'gastroc', 'colorMode': 'gastroc_achilles',
        'chain': [('Foot', 0.064), ('Tibia', 0.104), ('Tibia', 0.415), ('Femur', 0.455)],
        'clearMm': 1.25, 'deepClearMm': 0.65, 'taubin': 3,
        'bulk': {'male': 1.55, 'female': -0.35, 'lean': -0.35, 'muscular': 2.55, 'contract': 2.2},
    },
    {
        'key': 'tibialis_anterior', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0434', 'idRight': 'STR-MUS-0435',
        'sourcesL': ['STR-MUS-0434'], 'sourcesR': ['STR-MUS-0435'],
        'originM': [0.098, 0.405, -0.015], 'insertM': [0.062, 0.044, 0.025],
        'origTendonBand': 0.08, 'insTendonBand': 0.24,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 1.25, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 1.0, 'female': -0.25, 'lean': -0.25, 'muscular': 1.65, 'contract': 1.45},
    },
    {
        'key': 'fibularis_longus', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0102', 'idRight': 'STR-MUS-0103',
        'sourcesL': ['STR-MUS-0102'], 'sourcesR': ['STR-MUS-0103'],
        'originM': [0.122, 0.402, -0.042], 'insertM': [0.080, 0.032, 0.020],
        'origTendonBand': 0.08, 'insTendonBand': 0.28,
        'chain': [('Foot', 0.068), ('Tibia', 0.105)],
        'clearMm': 1.15, 'deepClearMm': 0.55, 'taubin': 3,
        'bulk': {'male': 0.85, 'female': -0.20, 'lean': -0.20, 'muscular': 1.40, 'contract': 1.25},
    },
    {
        'key': 'abductor_hallucis', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0011', 'idRight': 'STR-MUS-0012',
        'sourcesL': ['STR-MUS-0011'], 'sourcesR': ['STR-MUS-0012'],
        'originM': [0.062, 0.032, -0.056], 'insertM': [0.062, 0.018, 0.080],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'foot', 'clearMm': 0.55, 'deepClearMm': 0.40, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.10, 'lean': -0.10, 'muscular': 0.55, 'contract': 0.45},
    },
    {
        'key': 'flexor_digitorum_brevis', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0112', 'idRight': 'STR-MUS-0113',
        'sourcesL': ['STR-MUS-0112'], 'sourcesR': ['STR-MUS-0113'],
        'originM': [0.078, 0.024, -0.065], 'insertM': [0.102, 0.010, 0.114],
        'origTendonBand': 0.10, 'insTendonBand': 0.24,
        'rigMode': 'foot', 'clearMm': 0.55, 'deepClearMm': 0.40, 'taubin': 2,
        'bulk': {'male': 0.40, 'female': -0.10, 'lean': -0.10, 'muscular': 0.65, 'contract': 0.50},
    },
    {
        'key': 'abductor_digiti_minimi_foot', 'buildLayer': 3, 'uiLayer': 'superficial',
        'idLeft': 'STR-MUS-0007', 'idRight': 'STR-MUS-0008',
        'sourcesL': ['STR-MUS-0007'], 'sourcesR': ['STR-MUS-0008'],
        'originM': [0.088, 0.022, -0.065], 'insertM': [0.136, 0.012, 0.055],
        'origTendonBand': 0.10, 'insTendonBand': 0.16,
        'rigMode': 'foot', 'clearMm': 0.55, 'deepClearMm': 0.40, 'taubin': 2,
        'bulk': {'male': 0.35, 'female': -0.10, 'lean': -0.10, 'muscular': 0.55, 'contract': 0.45},
    },
]


# Anchored precisely to measured Z-Anatomy Gastrocnemius / Soleus distal tips & Calcaneus tuberosity
_ACHILLES_CTRL = {
    'gastroc': [
        (0.245, 0.0840, -0.0790, 0.0235, 0.0062),
        (0.220, 0.0835, -0.0785, 0.0215, 0.0064),
        (0.195, 0.0815, -0.0780, 0.0170, 0.0062),
        (0.165, 0.0790, -0.0775, 0.0125, 0.0058),
        (0.130, 0.0770, -0.0775, 0.0088, 0.0056),
        (0.095, 0.0762, -0.0795, 0.0074, 0.0055),
        (0.068, 0.0760, -0.0835, 0.0085, 0.0055),
        (0.050, 0.0758, -0.0865, 0.0096, 0.0052),
        (0.036, 0.0755, -0.0885, 0.0102, 0.0048),
    ],
    'soleus': [
        (0.162, 0.0760, -0.0705, 0.0135, 0.0046),
        (0.135, 0.0755, -0.0715, 0.0098, 0.0045),
        (0.100, 0.0755, -0.0735, 0.0070, 0.0044),
        (0.068, 0.0755, -0.0782, 0.0076, 0.0044),
        (0.040, 0.0755, -0.0832, 0.0082, 0.0040),
    ],
}


def append_achilles_tendon(bm, side, mode, radial_segs=20):
    """Synthesizes a smooth closed Calcaneal (Achilles) tendon loft into bmesh."""
    ctrl = _ACHILLES_CTRL[mode]
    sign = 1.0 if side == 'left' else -1.0

    # Catmull-like / linear denser sampling (subdivide each span into 2 segments) for smooth ankle flex
    rings = []
    for i in range(len(ctrl) - 1):
        p0, p1 = ctrl[i], ctrl[i + 1]
        rings.append(p0)
        rings.append(tuple(0.5 * (p0[k] + p1[k]) for k in range(5)))
    rings.append(ctrl[-1])

    ring_verts = []
    for y_m, x_m, z_m, rx, rz in rings:
        verts_r = []
        for si in range(radial_segs):
            ang = 2.0 * math.pi * si / radial_segs
            vx = sign * x_m + rx * math.cos(ang)
            vy = y_m
            vz = z_m + rz * math.sin(ang)
            verts_r.append(bm.verts.new(gltf_to_blender((vx, vy, vz))))
        ring_verts.append(verts_r)

    for ri in range(len(ring_verts) - 1):
        r0 = ring_verts[ri]
        r1 = ring_verts[ri + 1]
        for si in range(radial_segs):
            sn = (si + 1) % radial_segs
            bm.faces.new((r0[si], r0[sn], r1[sn], r1[si]))

    # Cap top and bottom cleanly
    bm.faces.new(tuple(reversed(ring_verts[0])))
    bm.faces.new(tuple(ring_verts[-1]))


def create_lower_leg_armature():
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


def eval_solid_bvh_from_objects(objs, voxel_size=0.0018, extra_xforms=None):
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
    rem = tmp.modifiers.new(name='VoxelLowerLegSkel', type='REMESH')
    rem.mode = 'VOXEL'
    rem.voxel_size = voxel_size
    bpy.ops.object.modifier_apply(modifier=rem.name)
    m = tmp.data
    bvh = BVHTree.FromPolygons([v.co for v in m.vertices], [list(p.vertices) for p in m.polygons], all_triangles=False)
    bpy.data.objects.remove(tmp, do_unlink=True)
    if m.users == 0:
        bpy.data.meshes.remove(m)
    return bvh


def eval_posed_knee_bvh(skel_by_name, side, flex_deg=130.0, voxel_size=0.0018):
    s_char = 'l' if side == 'left' else 'r'
    sign = 1.0 if side == 'left' else -1.0
    pivot_b = gltf_to_blender([sign * 0.072, 0.4335, -0.030])
    rot_m = Matrix.Translation(pivot_b) @ Matrix.Rotation(math.radians(flex_deg), 4, 'X') @ Matrix.Translation(-pivot_b)
    objs = []
    extra = {}
    for bname in (f'femur_{s_char}', f'patella_{s_char}'):
        if bname in skel_by_name:
            objs.append(skel_by_name[bname])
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


def build_mesh_from_sources(spec, raw_map, target_name, side):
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

    ach_mode = spec.get('addAchilles')
    if ach_mode:
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        append_achilles_tendon(bm, side, ach_mode, radial_segs=20)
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


def taubin_smooth_muscle(obj, spec, side, iterations=2):
    me = obj.data
    n = len(me.vertices)
    if n < 8 or iterations <= 0:
        return
    nbrs, _ = build_nbrs_polys(me)
    t_vals = compute_t_vals(obj, spec, side)
    if spec.get('noMorphs'):
        pin_w = [0.35] * n
    else:
        pin_w = [smoothstep(t, 0.02, 0.12) * (1.0 - smoothstep(t, 0.88, 0.98)) for t in t_vals]

    coords = [v.co.copy() for v in me.vertices]
    for _ in range(iterations):
        for factor in (0.38, -0.36):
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
    ins_band = spec.get('insTendonBand', 0.14)
    color_mode = spec.get('colorMode')
    apon_mask = [1.0] * n_verts

    for i in range(n_verts):
        _gx, gy, _gz = blender_to_gltf(verts[i].co)
        wave = 0.016 * math.sin(u_vals[i] * math.pi * 36.0)
        tf = clamp(t_vals[i] + wave, 0.0, 1.0)
        blend = 1.0
        if orig_band > 0.001 and tf < orig_band:
            blend = smoothstep(tf, 0.0, orig_band)
        elif ins_band > 0.001 and tf > 1.0 - ins_band:
            blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)

        if color_mode == 'gastroc_achilles':
            # Crisp chevron aponeurosis into Achilles tendon below Y=0.265 m
            gw = gy + 0.008 * math.sin(u_vals[i] * math.pi * 24.0)
            blend = min(blend, smoothstep(gw, 0.212, 0.268))
            if gy > 0.472:
                blend = min(blend, 1.0 - 0.65 * smoothstep(gy, 0.472, 0.502))
        elif color_mode == 'soleus_achilles':
            gw = gy + 0.006 * math.sin(u_vals[i] * math.pi * 24.0)
            blend = min(blend, smoothstep(gw, 0.145, 0.198))

        apon_mask[i] = blend
        col_attr.data[i].color = (
            C_TENDON[0] + (C_BELLY[0] - C_TENDON[0]) * blend,
            C_TENDON[1] + (C_BELLY[1] - C_TENDON[1]) * blend,
            C_TENDON[2] + (C_BELLY[2] - C_TENDON[2]) * blend,
            1.0,
        )

    me.update()
    return t_vals, apon_mask


def smooth_delta_field(deltas, nbrs, t_vals, t_lo=0.04, t_hi=0.96, passes=5, factor=0.50):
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


def resolve_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.03, t_hi=0.97, max_push=0.0038, blend=0.82):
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
        loc, norm, _idx, _d = bvh.find_nearest(p, 0.018)
        if loc is None:
            continue
        sd = (p - loc).dot(norm)
        if sd < clear_m:
            need = min(max_push, (clear_m - sd) * w_t * blend)
            if need > 1e-5:
                push_dir = norm if sd >= -0.0022 else ((loc - p).normalized() if (loc - p).dot(norm) > 0 else norm)
                deltas[i] = push_dir * need
    if any(d.length > 1e-6 for d in deltas):
        deltas = smooth_delta_field(deltas, nbrs, t_vals, t_lo=t_lo, t_hi=t_hi, passes=5, factor=0.50)
    return [verts[i] + deltas[i] for i in range(n)]


def chain_weights(val, chain, side_suffix):
    pts = [(bname + side_suffix if bname in ('Femur', 'Tibia', 'Foot') else bname, pos) for bname, pos in chain]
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
    _gx, gy, _gz = blender_to_gltf(co_blender)
    sfx = '_L' if side == 'left' else '_R'
    if spec.get('rigMode') == 'foot':
        return {f'Foot{sfx}': 1.0}
    raw = chain_weights(gy, spec['chain'], sfx)
    items = [(k, v) for k, v in raw.items() if v > 1e-4]
    if not items:
        return {f'Tibia{sfx}': 1.0}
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


def assign_weights(obj, spec, side, bone_names, nbrs=None):
    for bname in bone_names:
        if bname not in obj.vertex_groups:
            obj.vertex_groups.new(name=bname)
    vg_map = {vg.name: vg for vg in obj.vertex_groups}
    w_list = [compute_vertex_bone_weights(v.co, spec, side) for v in obj.data.vertices]
    if nbrs is not None and spec.get('rigMode') != 'foot':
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


def add_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, collider_bvh, side, knee_bvh=None, weight_list=None):
    if spec.get('noMorphs'):
        return
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)
    sign = 1.0 if side == 'left' else -1.0
    sfx = '_L' if side == 'left' else '_R'
    key = spec['key']

    bw = [
        (math.sin(math.pi * clamp(t, 0.0, 1.0)) ** 1.15) * (0.28 + 0.72 * apon_mask[i])
        for i, t in enumerate(t_vals)
    ]
    # Keep synthesized Achilles tendon taut and un-bloated
    if key == 'gastrocnemius':
        for i, p in enumerate(base):
            _, gy, _ = blender_to_gltf(p)
            bw[i] *= smoothstep(gy, 0.195, 0.270)
    elif key == 'soleus':
        for i, p in enumerate(base):
            _, gy, _ = blender_to_gltf(p)
            bw[i] *= smoothstep(gy, 0.140, 0.205)

    out_mask = [1.0] * len(base)
    if collider_bvh is not None:
        for i, p in enumerate(base):
            loc, cnorm, _idx, _d = collider_bvh.find_nearest(p, 0.035)
            if loc is not None:
                out_mask[i] = smoothstep(norms[i].dot(cnorm), 0.0, 0.45)

    bulk = spec.get('bulk', {})
    sk_defs = [
        ('SK_Contract', float(bulk.get('contract', 1.0))),
        ('SK_Female', float(bulk.get('female', -0.20))),
        ('SK_Male', float(bulk.get('male', 0.85))),
        ('SK_Lean', float(bulk.get('lean', -0.20))),
        ('SK_Muscular', float(bulk.get('muscular', 1.40))),
    ]
    male_shin_keys = (
        'tibialis_anterior', 'extensor_digitorum_longus', 'extensor_hallucis_longus',
        'fibularis_longus', 'fibularis_brevis', 'fibularis_tertius',
        'soleus', 'gastrocnemius',
        'tibialis_posterior', 'flexor_digitorum_longus', 'flexor_hallucis_longus',
    )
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
            # Male tibia/fibula boneRadiusScale=1.04 (~1.5-2.2mm radial/crest safety down to malleoli)
            if sk_name == 'SK_Male' and key in male_shin_keys:
                gx, gy, gz = blender_to_gltf(base[i])
                if 0.085 <= gy <= 0.42:
                    env = smoothstep(gy, 0.080, 0.125) * (1.0 - smoothstep(gy, 0.380, 0.425))
                    rad_b = Vector((gx - sign * 0.076, -(gz - (-0.035)), 0.0))
                    if rad_b.length > 1e-4:
                        rad_b.normalize()
                        d_vec += rad_b * (0.0022 * env)
                    crest_w = smoothstep(gz, -0.025, -0.002)
                    fib_w = smoothstep(abs(gx), 0.082, 0.105)
                    if crest_w > 1e-3 or fib_w > 1e-3:
                        extra_dir = Vector((sign * fib_w, -crest_w, 0.0))
                        if extra_dir.length > 1e-4:
                            extra_dir.normalize()
                            d_vec += extra_dir * (0.0010 * env * max(crest_w, fib_w))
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

    if knee_bvh is not None and weight_list is not None and key in ('gastrocnemius', 'plantaris', 'popliteus'):
        theta = math.radians(130.0)
        q_fem = Quaternion((1.0, 0.0, 0.0, 0.0))
        q_tib = Quaternion((math.cos(0.5 * theta), math.sin(0.5 * theta), 0.0, 0.0))
        p_knee_b = gltf_to_blender([sign * 0.072, 0.4335, -0.030])
        fem_name = f'Femur{sfx}'
        clear_m = 0.0022
        k_deltas = [Vector((0.0, 0.0, 0.0)) for _ in range(len(base))]
        for i, p_rest in enumerate(base):
            _, gy, _ = blender_to_gltf(p_rest)
            if gy < 0.34 or gy > 0.52:
                continue
            band_w = smoothstep(gy, 0.34, 0.37) * (1.0 - smoothstep(gy, 0.48, 0.52))
            w_f = weight_list[i].get(fem_name, 0.0)
            w_t = 1.0 - w_f
            q_blend = (q_fem * w_f + q_tib * w_t)
            if q_blend.magnitude > 1e-6:
                q_blend.normalize()
            else:
                q_blend = q_tib.copy()
            p_posed = p_knee_b + (q_blend @ (p_rest - p_knee_b))
            loc, cnorm, _idx, _d = knee_bvh.find_nearest(p_posed, 0.022)
            if loc is not None:
                sd = (p_posed - loc).dot(cnorm)
                if sd < clear_m:
                    need = min(0.018, (clear_m - sd) * band_w)
                    if need > 1e-5:
                        p_dir = cnorm if sd >= -0.004 else ((loc - p_posed).normalized() if (loc - p_posed).dot(cnorm) > 0 else cnorm)
                        k_deltas[i] = q_blend.inverted() @ (p_dir * need)
        if any(d.length > 1e-6 for d in k_deltas):
            k_deltas = smooth_delta_field(k_deltas, nbrs, t_vals, t_lo=-1.0, t_hi=2.0, passes=6, factor=0.52)
            sk_knee = obj.shape_key_add(name='SK_Knee120', from_mix=False)
            sk_knee.value = 0.0
            for vi in range(len(base)):
                sk_knee.data[vi].co = base[vi] + k_deltas[vi]


def create_material():
    mat = bpy.data.materials.new('LowerLegFootMuscleMat')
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

    # 1. Build flat 7-bone AnatoPose_Rig
    arm_obj = create_lower_leg_armature()
    deform_bones = list(BONE_PIVOTS_GLTF.keys())
    print(f'[LowerLegBuild] Created standalone {1 + len(deform_bones)}-bone AnatoPose_Rig.')

    # 2. Import Lower-Leg & Foot Skeletal Colliders
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}
    col_objs = [skel_by_name[n] for n in SKEL_LOWER_LEG_NODES if n in skel_by_name]
    print(f'[LowerLegBuild] Building skeletal BVH from {len(col_objs)} lower-leg & foot bones...')
    bvh_skel = eval_solid_bvh_from_objects(col_objs, voxel_size=0.0018)
    bvh_knee120 = {
        'left': eval_posed_knee_bvh(skel_by_name, 'left', flex_deg=130.0, voxel_size=0.0018),
        'right': eval_posed_knee_bvh(skel_by_name, 'right', flex_deg=130.0, voxel_size=0.0018),
    }

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import Raw Z-Anatomy Muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    built = []
    for spec in LOWER_LEG_SPECS:
        for side in ('left', 'right'):
            mid = spec['idLeft'] if side == 'left' else spec['idRight']
            obj = build_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_muscle(obj, spec, side, iterations=spec.get('taubin', 2))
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
        t_hi = 0.86 if spec.get('addAchilles') == 'soleus' else 0.97
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001, t_hi=t_hi)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l1 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l1, deep_clear, t_hi=t_hi, max_push=0.0032, blend=0.78)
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
        t_hi = 0.92 if spec.get('addAchilles') == 'gastroc' else 0.97
        if spec.get('clearMm', 0.0) > 0.0:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_skel, spec['clearMm'] * 0.001, t_hi=t_hi)
        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_l2 is not None:
            verts = resolve_against_bvh(verts, t_vals, nbrs, bvh_l2, deep_clear, t_hi=t_hi, max_push=0.0036, blend=0.78)
        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 5. Rig to Femur/Tibia/Foot, Bake Morphs, Strip Zero SKs
    mat = create_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, apon_mask, nbrs, polys in built:
        w_list = assign_weights(obj, spec, side, deform_bones, nbrs=nbrs)
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        add_shape_keys(obj, spec, t_vals, apon_mask, nbrs, polys, bvh_skel, side, knee_bvh=bvh_knee120.get(side), weight_list=w_list)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 6. Export Standalone Pack (`muscles/lower_leg_foot.glb`) & Quantize Morphs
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
    print(f'[LowerLegBuild] SUCCESS! Exported {len(built)} muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
