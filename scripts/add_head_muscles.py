"""
AnatoPose / ATLAS - Standalone Head, Scalp, Facial Expression & Mastication Muscle Pack Builder (v25.0)

Builds a standalone regional GLB pack `muscles/head.glb` containing a minimal 2-bone `AnatoPose_Rig`
(`Root` + `Skull` at `P.headPivot = [0, 1.548, -0.020]`) and 48 BioDigital-aligned Head SkinnedMeshes
(23 bilateral pairs + unified midline `Orbicularis oris` + tailored `Epicranial aponeurosis` scalp dome)
from `z-anatomy-muscles.glb` and `skeleton.glb`, with `export_morph_normal=False`, zero-delta SK stripping,
and 4-byte-aligned `KHR_mesh_quantization` normalized INT16 morph target positions.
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
HEAD_PACK_GLB = os.path.join(OUT_DIR, 'head.glb')
RAW_MUSCLE_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles.glb')
SKEL_GLB = os.path.join(ROOT_DIR, 'skeleton.glb')

ROOT_PIVOT_GLTF = [0.0, 0.960, 0.0]
SKULL_PIVOT_GLTF = [0.0, 1.548, -0.020]

SKULL_VAULT_NODES = [
    'frontal', 'occipital', 'sphenoid', 'parietal_l', 'parietal_r', 'temporal_l', 'temporal_r',
]

SKULL_ALL_NODES = SKULL_VAULT_NODES + [
    'ethmoid', 'vomer', 'mandible', 'nasal_l', 'nasal_r',
    'maxilla_l', 'maxilla_r', 'lacrimal_l', 'lacrimal_r',
    'zygomatic_l', 'zygomatic_r', 'palatine_l', 'palatine_r',
    'inf_concha_l', 'inf_concha_r',
]

def srgb_to_linear(c):
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


C_BELLY = (srgb_to_linear(0.820), srgb_to_linear(0.361), srgb_to_linear(0.329), 1.0)
C_TENDON = (srgb_to_linear(0.957), srgb_to_linear(0.922), srgb_to_linear(0.886), 1.0)

# Curated BioDigital-aligned Head Muscle Build Specs
# Coordinates are in glTF Y-up meters (right/midline/left X, Y=up, Z=anterior).
HEAD_SPECS = [
    # --- Layer 1: Deep Cranial, Mastication & Facial ---
    {
        'key': 'temporalis', 'layer': 1, 'idLeft': 'STR-MUS-0420', 'idRight': 'STR-MUS-0421',
        'sourcesL': ['STR-MUS-0420'], 'sourcesR': ['STR-MUS-0421'],
        'originM': [0.056, 1.638, 0.008], 'insertM': [0.044, 1.552, 0.036],
        'isFan': True, 'fanNormalM': [1.0, 0.0, 0.0],
        'origTendonBand': 0.14, 'insTendonBand': 0.24,
        'collider': 'vault', 'clearMm': 0.7, 'taubin': 3,
        'bulk': {'male': 0.8, 'female': -0.2, 'lean': -0.2, 'muscular': 1.2, 'contract': 1.0},
    },
    {
        'key': 'lateral_pterygoid_sup', 'layer': 1, 'idLeft': 'STR-MUS-0406', 'idRight': 'STR-MUS-0407',
        'sourcesL': ['STR-MUS-0406'], 'sourcesR': ['STR-MUS-0407'],
        'originM': [0.024, 1.578, 0.030], 'insertM': [0.042, 1.575, 0.012],
        'origTendonBand': 0.08, 'insTendonBand': 0.10,
        'collider': 'none', 'clearMm': 0.0, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.4},
    },
    {
        'key': 'lateral_pterygoid_inf', 'layer': 1, 'idLeft': 'STR-MUS-0156', 'idRight': 'STR-MUS-0157',
        'sourcesL': ['STR-MUS-0156'], 'sourcesR': ['STR-MUS-0157'],
        'originM': [0.026, 1.560, 0.029], 'insertM': [0.042, 1.572, 0.010],
        'origTendonBand': 0.08, 'insTendonBand': 0.10,
        'collider': 'none', 'clearMm': 0.0, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.4},
    },
    {
        'key': 'medial_pterygoid', 'layer': 1, 'idLeft': 'STR-MUS-0230', 'idRight': 'STR-MUS-0231',
        'sourcesL': ['STR-MUS-0230'], 'sourcesR': ['STR-MUS-0231'],
        'originM': [0.020, 1.568, 0.038], 'insertM': [0.036, 1.529, 0.014],
        'origTendonBand': 0.10, 'insTendonBand': 0.10,
        'collider': 'none', 'clearMm': 0.0, 'taubin': 2,
        'bulk': {'male': 0.4, 'female': -0.1, 'lean': -0.1, 'muscular': 0.6, 'contract': 0.7},
    },
    {
        'key': 'buccinator', 'layer': 1, 'idLeft': 'STR-MUS-0037', 'idRight': 'STR-MUS-0038',
        'sourcesL': ['STR-MUS-0037'], 'sourcesR': ['STR-MUS-0038'],
        'originM': [0.035, 1.535, 0.044], 'insertM': [0.022, 1.531, 0.070],
        'origTendonBand': 0.08, 'insTendonBand': 0.05,
        'collider': 'teeth', 'clearMm': 1.0, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': -0.1, 'lean': -0.1, 'muscular': 0.4, 'contract': 0.5},
    },
    {
        'key': 'corrugator_supercilii', 'layer': 1, 'idLeft': 'STR-MUS-0047', 'idRight': 'STR-MUS-0048',
        'sourcesL': ['STR-MUS-0047'], 'sourcesR': ['STR-MUS-0048'],
        'originM': [0.009, 1.605, 0.083], 'insertM': [0.031, 1.618, 0.078],
        'origTendonBand': 0.08, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.8, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.4},
    },
    {
        'key': 'depressor_septi_nasi', 'layer': 1, 'idLeft': 'STR-MUS-0059', 'idRight': 'STR-MUS-0060',
        'sourcesL': ['STR-MUS-0059'], 'sourcesR': ['STR-MUS-0060'],
        'originM': [0.007, 1.544, 0.084], 'insertM': [0.004, 1.557, 0.088],
        'origTendonBand': 0.06, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.8, 'taubin': 2,
        'bulk': {'male': 0.1, 'female': 0.0, 'lean': 0.0, 'muscular': 0.2, 'contract': 0.2},
    },
    {
        'key': 'levator_anguli_oris', 'layer': 1, 'idLeft': 'STR-MUS-0190', 'idRight': 'STR-MUS-0191',
        'sourcesL': ['STR-MUS-0190'], 'sourcesR': ['STR-MUS-0191'],
        'originM': [0.016, 1.560, 0.081], 'insertM': [0.025, 1.543, 0.070],
        'origTendonBand': 0.07, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.4},
    },
    {
        'key': 'depressor_labii_inferioris', 'layer': 1, 'idLeft': 'STR-MUS-0057', 'idRight': 'STR-MUS-0058',
        'sourcesL': ['STR-MUS-0057'], 'sourcesR': ['STR-MUS-0058'],
        'originM': [0.022, 1.503, 0.066], 'insertM': [0.006, 1.526, 0.084],
        'origTendonBand': 0.07, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.3},
    },
    {
        'key': 'mentalis', 'layer': 1, 'idLeft': 'STR-MUS-0234', 'idRight': 'STR-MUS-0235',
        'sourcesL': ['STR-MUS-0234'], 'sourcesR': ['STR-MUS-0235'],
        'originM': [0.007, 1.511, 0.079], 'insertM': [0.004, 1.499, 0.078],
        'origTendonBand': 0.06, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'taubin': 2,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.3},
    },

    # --- Layer 2: Superficial Facial, Scalp & Masseter ---
    {
        'key': 'masseter', 'layer': 2, 'idLeft': 'STR-MUS-0402', 'idRight': 'STR-MUS-0403',
        'sourcesL': ['STR-MUS-0402', 'STR-MUS-0053'], 'sourcesR': ['STR-MUS-0403', 'STR-MUS-0054'],
        'uvMode': 'sheet', 'sheetAxisM': [0.0, 0.25, 0.97],
        'originM': [0.056, 1.572, 0.036], 'insertM': [0.047, 1.516, 0.028],
        'origTendonBand': 0.14, 'insTendonBand': 0.12,
        'collider': 'full', 'clearMm': 0.9, 'tLo': 0.14, 'tHi': 0.86, 'taubin': 4,
        'bulk': {'male': 1.0, 'female': -0.3, 'lean': -0.3, 'muscular': 1.5, 'contract': 1.4},
    },
    {
        'key': 'frontalis', 'layer': 2, 'idLeft': 'STR-MUS-0122', 'idRight': 'STR-MUS-0123',
        'sourcesL': ['STR-MUS-0122'], 'sourcesR': ['STR-MUS-0123'],
        'originM': [0.025, 1.612, 0.084], 'insertM': [0.032, 1.666, 0.052],
        'isFan': True, 'fanNormalM': [0.0, 0.45, 0.89],
        'origTendonBand': 0.02, 'insTendonBand': 0.22,
        'collider': 'full', 'clearMm': 0.8, 'deepClearMm': 0.5, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.4},
    },
    {
        'key': 'occipitalis', 'layer': 2, 'idLeft': 'STR-MUS-0262', 'idRight': 'STR-MUS-0263',
        'sourcesL': ['STR-MUS-0262'], 'sourcesR': ['STR-MUS-0263'],
        'originM': [0.035, 1.589, -0.095], 'insertM': [0.038, 1.616, -0.065],
        'origTendonBand': 0.08, 'insTendonBand': 0.24,
        'collider': 'full', 'clearMm': 0.8, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.3},
    },
    {
        'key': 'temporoparietalis', 'layer': 2, 'idLeft': 'STR-MUS-0422', 'idRight': 'STR-MUS-0423',
        'sourcesL': ['STR-MUS-0422'], 'sourcesR': ['STR-MUS-0423'],
        'originM': [0.072, 1.584, -0.008], 'insertM': [0.054, 1.668, -0.008],
        'isFan': True, 'fanNormalM': [1.0, 0.0, 0.0],
        'origTendonBand': 0.16, 'insTendonBand': 0.48,
        'collider': 'full', 'clearMm': 0.8, 'deepClearMm': 0.6, 'taubin': 3,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.2},
    },
    {
        'key': 'orbicularis_oculi', 'layer': 2, 'idLeft': 'STR-MUS-0272', 'idRight': 'STR-MUS-0273',
        'sourcesL': ['STR-MUS-0272', 'STR-MUS-0280'], 'sourcesR': ['STR-MUS-0273', 'STR-MUS-0281'],
        'uvMode': 'sphincter', 'centerM': [0.030, 1.592, 0.074], 'axisM': [0.0, 0.0, 1.0],
        'origTendonBand': 0.03, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.8, 'deepClearMm': 0.4, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'procerus', 'layer': 2, 'idLeft': 'STR-MUS-0300', 'idRight': 'STR-MUS-0301',
        'sourcesL': ['STR-MUS-0300'], 'sourcesR': ['STR-MUS-0301'],
        'originM': [0.004, 1.596, 0.088], 'insertM': [0.009, 1.627, 0.084],
        'origTendonBand': 0.06, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.8, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'nasalis', 'layer': 2, 'idLeft': 'STR-MUS-0246', 'idRight': 'STR-MUS-0247',
        'sourcesL': ['STR-MUS-0246'], 'sourcesR': ['STR-MUS-0247'],
        'originM': [0.011, 1.566, 0.083], 'insertM': [0.003, 1.596, 0.095],
        'origTendonBand': 0.06, 'insTendonBand': 0.06,
        'collider': 'full', 'clearMm': 0.8, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'levator_labii_alaeque_nasi', 'layer': 2, 'idLeft': 'STR-MUS-0194', 'idRight': 'STR-MUS-0195',
        'sourcesL': ['STR-MUS-0194'], 'sourcesR': ['STR-MUS-0195'],
        'originM': [0.011, 1.586, 0.079], 'insertM': [0.014, 1.560, 0.082],
        'origTendonBand': 0.06, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'deepClearMm': 0.5, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'levator_labii_superioris', 'layer': 2, 'idLeft': 'STR-MUS-0192', 'idRight': 'STR-MUS-0193',
        'sourcesL': ['STR-MUS-0192'], 'sourcesR': ['STR-MUS-0193'],
        'originM': [0.025, 1.574, 0.074], 'insertM': [0.019, 1.550, 0.081],
        'origTendonBand': 0.07, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'deepClearMm': 0.5, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'zygomaticus_minor', 'layer': 2, 'idLeft': 'STR-MUS-0463', 'idRight': 'STR-MUS-0464',
        'sourcesL': ['STR-MUS-0463'], 'sourcesR': ['STR-MUS-0464'],
        'originM': [0.046, 1.573, 0.064], 'insertM': [0.018, 1.549, 0.082],
        'origTendonBand': 0.08, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'deepClearMm': 0.5, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'zygomaticus_major', 'layer': 2, 'idLeft': 'STR-MUS-0461', 'idRight': 'STR-MUS-0462',
        'sourcesL': ['STR-MUS-0461'], 'sourcesR': ['STR-MUS-0462'],
        'originM': [0.052, 1.574, 0.054], 'insertM': [0.029, 1.531, 0.072],
        'origTendonBand': 0.08, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 0.9, 'deepClearMm': 0.6, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.35, 'contract': 0.4},
    },
    {
        'key': 'risorius', 'layer': 2, 'idLeft': 'STR-MUS-0336', 'idRight': 'STR-MUS-0337',
        'sourcesL': ['STR-MUS-0336'], 'sourcesR': ['STR-MUS-0337'],
        'originM': [0.046, 1.536, 0.046], 'insertM': [0.031, 1.529, 0.069],
        'origTendonBand': 0.08, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 1.0, 'deepClearMm': 0.6, 'taubin': 2,
        'bulk': {'male': 0.15, 'female': 0.0, 'lean': 0.0, 'muscular': 0.25, 'contract': 0.3},
    },
    {
        'key': 'depressor_anguli_oris', 'layer': 2, 'idLeft': 'STR-MUS-0055', 'idRight': 'STR-MUS-0056',
        'sourcesL': ['STR-MUS-0055'], 'sourcesR': ['STR-MUS-0056'],
        'originM': [0.026, 1.501, 0.058], 'insertM': [0.026, 1.533, 0.070],
        'origTendonBand': 0.07, 'insTendonBand': 0.04,
        'collider': 'full', 'clearMm': 1.0, 'deepClearMm': 0.6, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.35, 'contract': 0.4},
    },

    # --- Midline Unified Structures (Layer 2 & Layer 3) ---
    {
        'key': 'orbicularis_oris', 'layer': 2, 'id': 'STR-MUS-0270', 'side': 'midline',
        'sourcesM': ['STR-MUS-0270', 'STR-MUS-0271'],
        'uvMode': 'sphincter', 'centerM': [0.0, 1.532, 0.086], 'axisM': [0.0, 0.0, 1.0],
        'origTendonBand': 0.02, 'insTendonBand': 0.02,
        'collider': 'full', 'clearMm': 1.1, 'deepClearMm': 0.5, 'taubin': 3,
        'bulk': {'male': 0.2, 'female': 0.0, 'lean': 0.0, 'muscular': 0.3, 'contract': 0.4},
    },
    {
        'key': 'epicranial_aponeurosis', 'layer': 3, 'id': 'STR-MUS-9001', 'side': 'midline',
        'synthetic': 'galea',
        'uvMode': 'aponeurosis', 'centerM': [0.0, 1.665, -0.008], 'axisM': [0.0, 1.0, 0.0],
        'origTendonBand': 0.0, 'insTendonBand': 0.0,
        'collider': 'vault', 'clearMm': 1.1, 'deepClearMm': 0.5, 'taubin': 4,
        'bulk': {'male': 0.1, 'female': 0.0, 'lean': 0.0, 'muscular': 0.15, 'contract': 0.0},
    },
]


def gltf_to_blender(v):
    return Vector((v[0], -v[2], v[1]))


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


def smoothstep(x, edge0, edge1):
    if abs(edge1 - edge0) < 1e-8:
        return 1.0 if x >= edge1 else 0.0
    t = clamp((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def eval_solid_bvh_from_objects(objs, voxel_size=0.0016):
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
    rem = tmp.modifiers.new(name='VoxelSkull', type='REMESH')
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


def build_head_mesh_from_sources(spec, raw_map, target_name, side):
    dups = []
    if side == 'midline':
        for sid in spec['sourcesM']:
            dups.append(build_clean_submesh_bake(raw_map[sid], weld_dist=0.00018))
    else:
        sids = spec['sourcesL'] if side == 'left' else spec['sourcesR']
        for sid in sids:
            dups.append(build_clean_submesh_bake(raw_map[sid], weld_dist=0.00018))

    bpy.ops.object.select_all(action='DESELECT')
    for d in dups:
        d.select_set(True)
    bpy.context.view_layer.objects.active = dups[0]
    if len(dups) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = target_name

    # If midline orbicularis_oris, stitch ONLY near x=0 midline seam!
    if side == 'midline' and spec['key'] == 'orbicularis_oris':
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        seam_verts = [v for v in bm.verts if abs(v.co.x) < 0.0028]
        if seam_verts:
            bmesh.ops.remove_doubles(bm, verts=seam_verts, dist=0.0005)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.shade_smooth()
    return obj


def build_epicranial_aponeurosis(vault_bvh, frontalis_l, occipitalis_l, temporoparietalis_l):
    """
    Build a smooth, anatomically contoured Galea Aponeurotica (Epicranial aponeurosis) dome
    sitting cleanly 1.2mm outside the cranial vault and meeting Frontalis, Occipitalis, and Temporoparietalis.
    """
    me = bpy.data.meshes.new('STR-MUS-9001')
    obj = bpy.data.objects.new('STR-MUS-9001', me)
    bpy.context.collection.objects.link(obj)

    n_rings = 20
    n_seg = 64
    bm = bmesh.new()
    loc_c, norm_c, _ixc, _dc = vault_bvh.ray_cast(Vector((0.0, 0.008, 1.76)), Vector((0.0, 0.0, -1.0)), 0.15)
    ctr_pos = (loc_c + norm_c * 0.0013) if loc_c is not None else Vector((0.0, 0.008, 1.695))
    ctr_v = bm.verts.new(ctr_pos)

    # Smooth anatomical contour in (x, y) Blender coords (x=lateral, y=+posterior / -anterior)
    ring_verts = []
    for ri in range(1, n_rings + 1):
        rf = ri / n_rings
        row = []
        for si in range(n_seg):
            ang = (2.0 * math.pi * si) / n_seg
            ca = math.cos(ang)  # +1 right-handed? X lateral
            sa = math.sin(ang)  # -1 anterior (-Y), +1 posterior (+Y)

            # Elliptical dome width (~5.7cm half-width), tapering subtly at brow & occiput
            rx = 0.059 * (1.0 - 0.14 * max(0.0, -sa))
            # Anterior edge dips cleanly at midline between Frontalis bellies (~y=-0.056 center, -0.048 mid-brow)
            center_dip = 0.012 * math.exp(-((ca * 2.4) ** 2)) if sa < 0.0 else 0.0
            ry_ant = 0.064 + center_dip
            ry_pos = 0.076 - 0.010 * (ca * ca)

            x = ca * rx * rf
            if sa < 0.0:
                y = 0.008 + sa * ry_ant * rf
            else:
                y = 0.008 + sa * ry_pos * rf

            # Initial high spherical point before projecting onto cranial vault
            rad2 = (x / 0.095) ** 2 + ((y - 0.012) / 0.115) ** 2
            z = 1.605 + 0.115 * math.sqrt(max(0.02, 1.0 - min(0.95, rad2)))
            p_probe = Vector((x, y, z))

            # Project radially inward toward vault center (0, 0.012, 1.585) onto skull vault BVH
            vc = Vector((0.0, 0.012, 1.585))
            rdir = (p_probe - vc).normalized()
            ray_start = vc + rdir * 0.16
            loc, norm, _idx, _dist = vault_bvh.ray_cast(ray_start, -rdir, 0.15)
            if loc is None:
                loc, norm, _idx, _dist = vault_bvh.find_nearest(p_probe, 0.08)
            if loc is not None:
                # Feather height slightly down at outer border so margins hug skull/tendons cleanly
                out_off = 0.0008 + 0.0005 * (1.0 - smoothstep(rf, 0.78, 1.0))
                p_surf = loc + norm * out_off
            else:
                p_surf = p_probe
            row.append(bm.verts.new(p_surf))
        ring_verts.append(row)

    # Center fan
    r0 = ring_verts[0]
    for si in range(n_seg):
        bm.faces.new((ctr_v, r0[si], r0[(si + 1) % n_seg]))
    for ri in range(1, n_rings):
        ra = ring_verts[ri - 1]
        rb = ring_verts[ri]
        for si in range(n_seg):
            sn = (si + 1) % n_seg
            bm.faces.new((ra[si], rb[si], rb[sn], ra[sn]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(me)
    bm.free()
    me.update()

    # Solidify into thin 0.85mm watertight fibrous aponeurotic sheet
    sol = obj.modifiers.new(name='SolidGalea', type='SOLIDIFY')
    sol.thickness = 0.00085
    sol.offset = 1.0
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=sol.name)

    # Slight boundary feather bevel + smooth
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


def taubin_smooth_head(obj, spec, side, iterations=3):
    me = obj.data
    n = len(me.vertices)
    if n < 8 or iterations <= 0:
        return
    nbrs, _ = build_nbrs_polys(me)
    t_vals = compute_t_vals(obj, spec, side)
    pin_w = [smoothstep(t, 0.03, 0.15) * (1.0 - smoothstep(t, 0.85, 0.97)) for t in t_vals]
    # Sphincters / aponeurosis smooth uniformly with gentler factor
    if spec.get('uvMode') in ('sphincter', 'aponeurosis'):
        pin_w = [0.65] * n

    coords = [v.co.copy() for v in me.vertices]
    for _ in range(iterations):
        for factor in (0.45, -0.42):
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


def compute_t_vals(obj, spec, side):
    verts = obj.data.vertices
    n_verts = len(verts)
    if n_verts == 0:
        return []
    sign = 0.0 if side == 'midline' else (1.0 if side == 'left' else -1.0)
    uv_mode = spec.get('uvMode', 'linear')
    if uv_mode == 'sphincter':
        ctr = gltf_to_blender([sign * spec['centerM'][0], spec['centerM'][1], spec['centerM'][2]])
        dists = [(v.co - ctr).length for v in verts]
        d_min, d_max = min(dists), max(dists)
        span = max(0.005, d_max - d_min)
        return [clamp((dists[i] - d_min) / span, 0.0, 1.0) for i in range(n_verts)]
    if uv_mode == 'aponeurosis':
        ctr = gltf_to_blender(spec['centerM'])
        dists = [math.hypot(v.co.x - ctr.x, v.co.y - ctr.y) for v in verts]
        d_max = max(0.01, max(dists))
        return [clamp(d / d_max, 0.0, 1.0) for d in dists]

    p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
    p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
    v_axis = p_ins - p_orig
    v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()
    proj = [(v.co - p_orig).dot(v_axis) for v in verts]
    p_min, p_max = min(proj), max(proj)
    span = max(0.008, p_max - p_min)
    return [clamp((proj[i] - p_min) / span, 0.0, 1.0) for i in range(n_verts)]


def compute_head_uv_and_colors(obj, spec, side):
    me = obj.data
    verts = me.vertices
    n_verts = len(verts)
    t_vals = compute_t_vals(obj, spec, side)
    sign = 0.0 if side == 'midline' else (1.0 if side == 'left' else -1.0)
    uv_mode = spec.get('uvMode', 'linear')

    u_vals = [0.0] * n_verts
    if uv_mode == 'sphincter':
        ctr = gltf_to_blender([sign * spec['centerM'][0], spec['centerM'][1], spec['centerM'][2]])
        axis = gltf_to_blender(spec['axisM']).normalized()
        ref = Vector((1, 0, 0)) if abs(axis.x) < 0.8 else Vector((0, 0, 1))
        pa = axis.cross(ref).normalized()
        pb = axis.cross(pa).normalized()
        for i, v in enumerate(verts):
            r = v.co - ctr
            ang = math.atan2(r.dot(pb), r.dot(pa)) / (2.0 * math.pi) + 0.5
            # Swap U/V semantics so shader striation lines run concentrically around eye/mouth!
            u_vals[i] = t_vals[i] * 0.65
            t_vals[i] = ang
    elif uv_mode == 'aponeurosis':
        ctr = gltf_to_blender(spec['centerM'])
        for i, v in enumerate(verts):
            r = v.co - ctr
            u_vals[i] = 0.5 + math.atan2(r.x, r.y) / (2.0 * math.pi) * 0.45
    elif uv_mode == 'sheet':
        sa = gltf_to_blender(spec['sheetAxisM']).normalized()
        s_vals = [v.co.dot(sa) for v in verts]
        s_min, s_max = min(s_vals), max(s_vals)
        s_span = max(0.005, s_max - s_min)
        u_vals = [clamp((sv - s_min) / s_span, 0.0, 1.0) * 0.90 for sv in s_vals]
    elif spec.get('isFan'):
        p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
        p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
        v_axis = (p_ins - p_orig).normalized()
        fn = gltf_to_blender([sign * spec['fanNormalM'][0], spec['fanNormalM'][1], spec['fanNormalM'][2]]).normalized()
        fan_spread = fn.cross(v_axis)
        if fan_spread.length < 1e-4:
            fan_spread = Vector((0, 1, 0))
        else:
            fan_spread.normalize()
        apex = p_ins + v_axis * max(0.015, (p_ins - p_orig).length * 0.45)
        th_arr = [math.atan2((v.co - apex).dot(fan_spread), max(0.01, -(v.co - apex).dot(v_axis))) for v in verts]
        th_min, th_max = min(th_arr), max(th_arr)
        th_span = max(0.08, th_max - th_min)
        u_vals = [clamp((th - th_min) / th_span, 0.0, 1.0) * 0.85 for th in th_arr]
    else:
        p_orig = gltf_to_blender([sign * spec['originM'][0], spec['originM'][1], spec['originM'][2]])
        p_ins = gltf_to_blender([sign * spec['insertM'][0], spec['insertM'][1], spec['insertM'][2]])
        v_axis = p_ins - p_orig
        v_axis = Vector((0, 0, -1)) if v_axis.length < 1e-4 else v_axis.normalized()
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
        lids = list(poly.loop_indices)
        if uv_mode == 'sphincter' and lids:
            vs = [t_vals[me.loops[lid].vertex_index] for lid in lids]
            wrap = (max(vs) - min(vs)) > 0.5
            for lid in lids:
                vi = me.loops[lid].vertex_index
                vv = t_vals[vi] + (1.0 if (wrap and t_vals[vi] < 0.5) else 0.0)
                uv_layer.data[lid].uv = (u_vals[vi], vv)
        else:
            for lid in lids:
                vi = me.loops[lid].vertex_index
                uv_layer.data[lid].uv = (u_vals[vi], t_vals[vi])

    # Name the color attribute 'Color' (`CORNER` or `POINT` -> glTF `COLOR_0`) matching existing meshes
    while len(me.color_attributes) > 0:
        me.color_attributes.remove(me.color_attributes[0])
    col_attr = me.color_attributes.new(name='Color', type='FLOAT_COLOR', domain='POINT')
    orig_band = spec.get('origTendonBand', 0.08)
    ins_band = spec.get('insTendonBand', 0.08)

    for i in range(n_verts):
        if uv_mode == 'aponeurosis':
            # Fibrous ivory galea dome with subtle warm transition right at edge borders
            edge_tint = 0.14 * smoothstep(t_vals[i], 0.85, 1.0)
            blend = edge_tint
        elif uv_mode == 'sphincter':
            # Rich concentric red sphincter with slight pale rim at outer edge
            r_norm = clamp(u_vals[i] / 0.65, 0.0, 1.0)
            blend = 1.0 - 0.35 * smoothstep(r_norm, 0.84, 1.0)
        else:
            tf = clamp(t_vals[i] + 0.018 * math.sin(u_vals[i] * math.pi * 40.0), 0.0, 1.0)
            blend = 1.0
            if orig_band > 0.001 and tf < orig_band:
                blend = smoothstep(tf, 0.0, orig_band)
            elif ins_band > 0.001 and tf > 1.0 - ins_band:
                blend = 1.0 - smoothstep(tf, 1.0 - ins_band, 1.0)

        col_attr.data[i].color = (
            C_TENDON[0] + (C_BELLY[0] - C_TENDON[0]) * blend,
            C_TENDON[1] + (C_BELLY[1] - C_TENDON[1]) * blend,
            C_TENDON[2] + (C_BELLY[2] - C_TENDON[2]) * blend,
            1.0,
        )

    me.update()
    return t_vals


def smooth_delta_field(deltas, nbrs, t_vals, t_lo=0.04, t_hi=0.96, passes=6, factor=0.55):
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


def resolve_head_against_bvh(verts, t_vals, nbrs, bvh, clear_m, t_lo=0.05, t_hi=0.95, max_push=0.0045, blend=0.88):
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


def add_head_shape_keys(obj, spec, t_vals, nbrs, polys, collider_bvh):
    """Add SK_Contract, SK_Female, SK_Male, SK_Lean, SK_Muscular using strictly outer-facing offsets."""
    me = obj.data
    if me.shape_keys is None:
        obj.shape_key_add(name='Basis', from_mix=False)
    base = [v.co.copy() for v in me.vertices]
    norms = compute_normals(base, polys)
    uv_mode = spec.get('uvMode', 'linear')
    if uv_mode == 'sphincter':
        bw = [0.65] * len(base)
    elif uv_mode == 'aponeurosis':
        bw = [0.25] * len(base)
    else:
        bw = [math.sin(math.pi * clamp(t, 0.0, 1.0)) ** 1.3 for t in t_vals]

    # Outer-wall mask: never push internal backfaces into the skull
    out_mask = [1.0] * len(base)
    if collider_bvh is not None:
        for i, p in enumerate(base):
            loc, cnorm, _idx, _d = collider_bvh.find_nearest(p, 0.04)
            if loc is not None:
                out_mask[i] = smoothstep(norms[i].dot(cnorm), 0.0, 0.45)

    bulk = spec.get('bulk', {})
    sk_defs = [
        ('SK_Contract', float(bulk.get('contract', 0.3))),
        ('SK_Female', float(bulk.get('female', 0.0))),
        ('SK_Male', float(bulk.get('male', 0.3))),
        ('SK_Lean', float(bulk.get('lean', 0.0))),
        ('SK_Muscular', float(bulk.get('muscular', 0.4))),
    ]
    for sk_name, delta_mm in sk_defs:
        sk = obj.shape_key_add(name=sk_name, from_mix=False)
        sk.value = 0.0
        if abs(delta_mm) < 1e-4:
            for vi in range(len(base)):
                sk.data[vi].co = base[vi]
            continue
        # Negative slimming is suppressed near inner surface
        deltas = [norms[i] * (delta_mm * 0.001 * bw[i] * (out_mask[i] if delta_mm < 0 else (0.35 + 0.65 * out_mask[i]))) for i in range(len(base))]
        for _ in range(3):
            nxt = list(deltas)
            for i in range(len(base)):
                if nbrs[i]:
                    avg = sum((deltas[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                    nxt[i] = deltas[i].lerp(avg, 0.45)
            deltas = nxt
        for vi in range(len(base)):
            sk.data[vi].co = base[vi] + deltas[vi]


def create_head_armature():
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

    eb_skull = arm_data.edit_bones.new('Skull')
    eb_skull.head = gltf_to_blender(SKULL_PIVOT_GLTF)
    eb_skull.tail = eb_skull.head + Vector((0.0, 0.0, 0.172))
    eb_skull.roll = 0.0
    eb_skull.parent = eb_root
    eb_skull.use_deform = True

    bpy.ops.object.mode_set(mode='OBJECT')
    return arm_obj


def create_head_material():
    mat = bpy.data.materials.new('HeadMuscleMat')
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

    # 1. Build clean standalone 2-bone Head Armature (Root + Skull)
    arm_obj = create_head_armature()
    print('[HeadBuild] Created standalone 2-bone AnatoPose_Rig (Root + Skull).')

    # 2. Import Skull & Teeth colliders from skeleton.glb
    bpy.ops.import_scene.gltf(filepath=SKEL_GLB)
    skel_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    skel_by_name = {o.name: o for o in skel_objs}

    vault_objs = [skel_by_name[n] for n in SKULL_VAULT_NODES if n in skel_by_name]
    teeth_objs = [o for o in skel_objs if o.name.startswith('tooth_')]
    full_objs = [skel_by_name[n] for n in SKULL_ALL_NODES if n in skel_by_name] + teeth_objs

    bvh_vault = eval_solid_bvh_from_objects(vault_objs, voxel_size=0.0018)
    bvh_teeth = eval_solid_bvh_from_objects(teeth_objs + [skel_by_name['maxilla_l'], skel_by_name['maxilla_r'], skel_by_name['mandible']], voxel_size=0.0014)
    bvh_full = eval_solid_bvh_from_objects(full_objs, voxel_size=0.0015)

    for o in skel_objs:
        me_o = o.data
        bpy.data.objects.remove(o, do_unlink=True)
        if me_o.users == 0:
            bpy.data.meshes.remove(me_o)

    # 3. Import raw Z-Anatomy head muscles
    bpy.ops.import_scene.gltf(filepath=RAW_MUSCLE_GLB)
    raw_objs = [o for o in list(bpy.data.objects) if o.type == 'MESH']
    raw_map = {}
    for o in raw_objs:
        orig_name = o.name
        o.name = f'__raw_{orig_name}'
        raw_map[orig_name] = o

    # Build Head meshes
    built = []  # list of (obj, spec, side, t_vals, nbrs, polys)
    by_key_side = {}
    for spec in HEAD_SPECS:
        if spec.get('synthetic') == 'galea':
            continue
        sides = ['midline'] if spec.get('side') == 'midline' else ['left', 'right']
        for side in sides:
            mid = spec['id'] if side == 'midline' else (spec['idLeft'] if side == 'left' else spec['idRight'])
            obj = build_head_mesh_from_sources(spec, raw_map, mid, side)
            taubin_smooth_head(obj, spec, side, iterations=spec.get('taubin', 3))
            t_vals = compute_head_uv_and_colors(obj, spec, side)
            nbrs, polys = build_nbrs_polys(obj.data)
            built.append((obj, spec, side, t_vals, nbrs, polys))
            by_key_side[(spec['key'], side)] = obj

    # Remove unused raw meshes
    built_set = {item[0] for item in built}
    for o in raw_objs:
        if o not in built_set:
            me_o = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me_o.users == 0:
                bpy.data.meshes.remove(me_o)

    # 4. Build tailored Epicranial aponeurosis dome
    galea_spec = next(s for s in HEAD_SPECS if s.get('synthetic') == 'galea')
    galea_obj = build_epicranial_aponeurosis(
        bvh_vault,
        by_key_side[('frontalis', 'left')],
        by_key_side[('occipitalis', 'left')],
        by_key_side[('temporoparietalis', 'left')],
    )
    t_galea = compute_head_uv_and_colors(galea_obj, galea_spec, 'midline')
    nbr_galea, poly_galea = build_nbrs_polys(galea_obj.data)
    built.append((galea_obj, galea_spec, 'midline', t_galea, nbr_galea, poly_galea))

    # 5. Layer-ordered BVH Skull + Teeth + Deep Muscle separation
    collider_lookup = {'vault': bvh_vault, 'teeth': bvh_teeth, 'full': bvh_full, 'none': None}
    layer1_verts, layer1_polys, l1_off = [], [], 0

    # Layer 1 first
    for idx, (obj, spec, side, t_vals, nbrs, polys) in enumerate(built):
        if spec['layer'] != 1:
            continue
        col_bvh = collider_lookup[spec.get('collider', 'none')]
        verts = [v.co.copy() for v in obj.data.vertices]
        if col_bvh is not None:
            verts = resolve_head_against_bvh(
                verts, t_vals, nbrs, col_bvh, spec.get('clearMm', 0.8) * 0.001,
                t_lo=spec.get('tLo', 0.05), t_hi=spec.get('tHi', 0.95),
            )
            for vi, v in enumerate(obj.data.vertices):
                v.co = verts[vi]
            obj.data.update()
        layer1_verts.extend(verts)
        for p in polys:
            layer1_polys.append([vi + l1_off for vi in p])
        l1_off += len(verts)

    bvh_layer1 = BVHTree.FromPolygons(layer1_verts, layer1_polys, all_triangles=False) if layer1_polys else None

    # Layer 2 & Layer 3 resolve outside Skull/Teeth + Layer 1
    for obj, spec, side, t_vals, nbrs, polys in built:
        if spec['layer'] < 2:
            continue
        col_bvh = collider_lookup[spec.get('collider', 'full')]
        verts = [v.co.copy() for v in obj.data.vertices]
        is_special = spec.get('uvMode') in ('sphincter', 'aponeurosis')
        t_lo = 0.0 if is_special else spec.get('tLo', 0.05)
        t_hi = 1.0 if is_special else spec.get('tHi', 0.95)
        if col_bvh is not None:
            if is_special:
                # Special push preserving circular / dome perimeter without clamping ends
                deltas = [Vector((0, 0, 0)) for _ in range(len(verts))]
                clear_m = spec.get('clearMm', 0.9) * 0.001
                for i, p in enumerate(verts):
                    loc, norm, _ix, _d = col_bvh.find_nearest(p, 0.015)
                    if loc is not None:
                        sd = (p - loc).dot(norm)
                        if sd < clear_m:
                            need = min(0.004, (clear_m - sd) * 0.88)
                            push_dir = norm if sd >= -0.002 else ((loc - p).normalized() if (loc - p).dot(norm) > 0 else norm)
                            deltas[i] = push_dir * need
                if any(d.length > 1e-6 for d in deltas):
                    for _ in range(4):
                        nxt = list(deltas)
                        for i in range(len(deltas)):
                            if nbrs[i]:
                                avg = sum((deltas[j] for j in nbrs[i]), Vector()) / len(nbrs[i])
                                nxt[i] = deltas[i].lerp(avg, 0.45)
                        deltas = nxt
                    verts = [verts[i] + deltas[i] for i in range(len(verts))]
            else:
                verts = resolve_head_against_bvh(verts, t_vals, nbrs, col_bvh, spec.get('clearMm', 0.8) * 0.001, t_lo=t_lo, t_hi=t_hi)

        deep_clear = spec.get('deepClearMm', 0.0) * 0.001
        if deep_clear > 0.0 and bvh_layer1 is not None and not is_special:
            verts = resolve_head_against_bvh(verts, t_vals, nbrs, bvh_layer1, deep_clear, t_lo=max(t_lo, 0.08), t_hi=min(t_hi, 0.92), max_push=0.003, blend=0.80)

        for vi, v in enumerate(obj.data.vertices):
            v.co = verts[vi]
        obj.data.update()

    # 6. Rig to Skull Bone, Bake Morph Targets, Strip Zero SKs, Assign Material
    head_mat = create_head_material()
    stripped_sk = 0
    for obj, spec, side, t_vals, nbrs, polys in built:
        vg = obj.vertex_groups.new(name='Skull')
        vg.add(list(range(len(obj.data.vertices))), 1.0, 'REPLACE')
        obj.parent = arm_obj
        am = obj.modifiers.new(name='Armature', type='ARMATURE')
        am.object = arm_obj
        am.use_deform_preserve_volume = False

        col_bvh = collider_lookup[spec.get('collider', 'full')]
        add_head_shape_keys(obj, spec, t_vals, nbrs, polys, col_bvh)
        stripped_sk += strip_zero_shape_keys(obj)

        obj.data.materials.clear()
        obj.data.materials.append(head_mat)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()

    # 7. Export Standalone Regional Head Pack (`muscles/head.glb`)
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for obj, *_ in built:
        obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=HEAD_PACK_GLB,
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
    raw_mb = os.path.getsize(HEAD_PACK_GLB) / (1024 * 1024)
    q_cnt = quantize_glb_morph_positions(HEAD_PACK_GLB)
    opt_mb = os.path.getsize(HEAD_PACK_GLB) / (1024 * 1024)
    print(f'[HeadBuild] SUCCESS! Exported {len(built)} standalone head muscles (strippedZeroSK={stripped_sk}, quantizedMorphs={q_cnt}) -> {HEAD_PACK_GLB} (noNorm={raw_mb:.2f} MB -> int16={opt_mb:.2f} MB)')


if __name__ == '__main__':
    main()
