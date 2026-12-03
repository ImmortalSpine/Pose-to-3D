"""
AnatoPose / ATLAS - Regional Muscle Pack Splitter & Morph Optimizer (v25.0)

Splits the monolithic `z-anatomy-muscles-rigged.glb` into independent regional GLB packs
inside `muscles/`:
  - `muscles/chest_shoulder.glb` (18 meshes: chest + shoulder/rotator cuff)
  - `muscles/arm_forearm.glb`    (48 meshes: upper arm + forearm)
  - `muscles/head.glb`           (48 meshes: scalp, galea, facial expression, mastication)

Optimizations (zero mesh topology or visual loss):
  1. Prunes each pack's Armature & vertex groups to ONLY the bones used by that region.
  2. Strips effectively-zero Shape Keys (`max_delta < 0.05 mm`).
  3. Disables redundant float32 morph normals (`export_morph_normal=False`).
  4. Quantizes morph target POSITION deltas to spec-compliant 4-byte-aligned normalized
     `INT16` (`KHR_mesh_quantization`, `<hhh2x`, `byteStride: 8`, 0.0305 mm resolution).
"""

import os
import re
import json
import struct
import bpy

ROOT_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), '..'))
SRC_GLB = os.path.join(ROOT_DIR, 'z-anatomy-muscles-rigged.glb')
CONFIG_JS = os.path.join(ROOT_DIR, 'medicalMuscleConfig.js')
OUT_DIR = os.path.join(ROOT_DIR, 'muscles')

PACK_SPECS = [
    {
        'id': 'chest_shoulder',
        'filename': 'chest_shoulder.glb',
        'regions': {'chest', 'shoulder'},
        'bones': [
            'Root', 'Ribcage',
            'Clavicle_L', 'Clavicle_R',
            'Scapula_L', 'Scapula_R',
            'Humerus_L', 'Humerus_R',
        ],
    },
    {
        'id': 'arm_forearm',
        'filename': 'arm_forearm.glb',
        'regions': {'arm', 'forearm'},
        'bones': [
            'Root',
            'Scapula_L', 'Scapula_R',
            'Humerus_L', 'Humerus_R',
            'Ulna_L', 'Ulna_R',
            'Radius_L', 'Radius_R',
            'Hand_L', 'Hand_R',
        ],
    },
    {
        'id': 'head',
        'filename': 'head.glb',
        'regions': {'head'},
        'bones': ['Root', 'Skull'],
    },
]


def parse_id_to_region(js_path):
    with open(js_path, 'r', encoding='utf-8') as f:
        src = f.read()
    m = re.search(r'export const PHASE1_MUSCLE_TEMPLATES\s*=\s*(\[.*?\]);', src, re.DOTALL)
    if not m:
        raise RuntimeError('Failed to find PHASE1_MUSCLE_TEMPLATES')
    body = re.sub(r'//.*$', '', m.group(1), flags=re.MULTILINE)
    body = re.sub(r'([\{,\s])([a-zA-Z_][a-zA-Z0-9_]*)\s*:', r'\1"\2":', body)
    body = body.replace("'", '"')
    body = re.sub(r',\s*([\]\}])', r'\1', body)
    templates = json.loads(body)
    id_to_reg = {}
    for t in templates:
        reg = t['region']
        for k in ('id', 'idLeft', 'idRight'):
            if k in t and t[k]:
                id_to_reg[t[k]] = reg
    return id_to_reg


def strip_zero_shape_keys(obj, eps_m=0.00005):
    sk = obj.data.shape_keys
    if not sk or 'Basis' not in sk.key_blocks:
        return 0
    basis = [v.co.copy() for v in sk.key_blocks['Basis'].data]
    to_remove = []
    for kb in sk.key_blocks:
        if kb.name == 'Basis':
            continue
        max_d = 0.0
        for i, d in enumerate(kb.data):
            dist = (d.co - basis[i]).length
            if dist > max_d:
                max_d = dist
        if max_d < eps_m:
            to_remove.append(kb.name)
    for name in to_remove:
        idx = sk.key_blocks.find(name)
        if idx >= 0:
            obj.active_shape_key_index = idx
            bpy.ops.object.select_all(action='DESELECT')
            obj.select_set(True)
            bpy.context.view_layer.objects.active = obj
            bpy.ops.object.shape_key_remove(all=False)
    return len(to_remove)


def quantize_glb_morph_positions(glb_path):
    """
    Post-process a GLB file to quantize morph target POSITION deltas from FLOAT32 (12 bytes/vert)
    to 4-byte-aligned normalized INT16 (`KHR_mesh_quantization`, `<hhh2x`, `byteStride: 8`,
    0.0305 mm resolution across [-1.0, +1.0] m).
    """
    with open(glb_path, 'rb') as f:
        magic, version, total_len = struct.unpack('<III', f.read(12))
        if magic != 0x46546C67:
            raise RuntimeError(f'Not a valid GLB file: {glb_path}')
        json_len, json_type = struct.unpack('<II', f.read(8))
        gltf = json.loads(f.read(json_len).decode('utf-8'))
        bin_len, bin_type = struct.unpack('<II', f.read(8))
        bin_data = f.read(bin_len)

    accessors = gltf.get('accessors', [])
    buffer_views = gltf.get('bufferViews', [])

    # Collect accessor indices used strictly as morph target POSITION
    morph_pos_accs = set()
    for mesh in gltf.get('meshes', []):
        for prim in mesh.get('primitives', []):
            for tgt in prim.get('targets', []):
                if 'POSITION' in tgt:
                    morph_pos_accs.add(tgt['POSITION'])

    # Map bufferView -> list of accessor indices referencing it
    bv_to_accs = {}
    for ai, acc in enumerate(accessors):
        if 'bufferView' in acc:
            bv_to_accs.setdefault(acc['bufferView'], []).append(ai)

    # Also check Draco or image references so we never touch non-morph bufferViews
    protected_bvs = set()
    for mesh in gltf.get('meshes', []):
        for prim in mesh.get('primitives', []):
            draco = prim.get('extensions', {}).get('KHR_draco_mesh_compression')
            if draco and 'bufferView' in draco:
                protected_bvs.add(draco['bufferView'])
    for img in gltf.get('images', []):
        if 'bufferView' in img:
            protected_bvs.add(img['bufferView'])

    quantized_bvs = {}
    quantized_count = 0

    for bvi, bv in enumerate(buffer_views):
        if bvi in protected_bvs:
            continue
        accs = bv_to_accs.get(bvi, [])
        if len(accs) != 1:
            continue
        ai = accs[0]
        if ai not in morph_pos_accs:
            continue
        acc = accessors[ai]
        if acc.get('componentType') != 5126 or acc.get('type') != 'VEC3' or 'sparse' in acc:
            continue

        count = acc['count']
        bv_off = bv.get('byteOffset', 0)
        acc_off = acc.get('byteOffset', 0)
        stride = bv.get('byteStride', 12)
        if stride < 12:
            stride = 12

        # Read all float32 triples and verify range fits cleanly within [-0.99, +0.99] m
        vals = []
        max_abs = 0.0
        for i in range(count):
            pos = bv_off + acc_off + i * stride
            x, y, z = struct.unpack_from('<fff', bin_data, pos)
            a = max(abs(x), abs(y), abs(z))
            if a > max_abs:
                max_abs = a
            vals.append((x, y, z))

        if max_abs > 0.99:
            continue

        # Encode as normalized INT16 with 2-byte padding for WebGL2/glTF 4-byte alignment (byteStride = 8)
        out = bytearray(count * 8)
        min_q = [32767, 32767, 32767]
        max_q = [-32767, -32767, -32767]
        for i, (x, y, z) in enumerate(vals):
            qx = max(-32767, min(32767, int(round(x * 32767.0))))
            qy = max(-32767, min(32767, int(round(y * 32767.0))))
            qz = max(-32767, min(32767, int(round(z * 32767.0))))
            if qx < min_q[0]: min_q[0] = qx
            if qy < min_q[1]: min_q[1] = qy
            if qz < min_q[2]: min_q[2] = qz
            if qx > max_q[0]: max_q[0] = qx
            if qy > max_q[1]: max_q[1] = qy
            if qz > max_q[2]: max_q[2] = qz
            struct.pack_into('<hhh2x', out, i * 8, qx, qy, qz)

        quantized_bvs[bvi] = bytes(out)
        acc['componentType'] = 5122  # SHORT
        acc['normalized'] = True
        acc['byteOffset'] = 0
        acc['min'] = min_q
        acc['max'] = max_q
        bv['byteStride'] = 8
        quantized_count += 1

    if quantized_count == 0:
        return 0

    # Rebuild compact BIN chunk with 4-byte alignment per bufferView
    new_bin = bytearray()
    for bvi, bv in enumerate(buffer_views):
        while len(new_bin) % 4 != 0:
            new_bin.append(0)
        new_off = len(new_bin)
        if bvi in quantized_bvs:
            chunk = quantized_bvs[bvi]
        else:
            old_off = bv.get('byteOffset', 0)
            old_len = bv['byteLength']
            chunk = bin_data[old_off:old_off + old_len]
        new_bin.extend(chunk)
        bv['byteOffset'] = new_off
        bv['byteLength'] = len(chunk)

    while len(new_bin) % 4 != 0:
        new_bin.append(0)

    gltf['buffers'][0]['byteLength'] = len(new_bin)
    ext_used = gltf.setdefault('extensionsUsed', [])
    if 'KHR_mesh_quantization' not in ext_used:
        ext_used.append('KHR_mesh_quantization')
    ext_req = gltf.setdefault('extensionsRequired', [])
    if 'KHR_mesh_quantization' not in ext_req:
        ext_req.append('KHR_mesh_quantization')

    json_bytes = json.dumps(gltf, separators=(',', ':')).encode('utf-8')
    while len(json_bytes) % 4 != 0:
        json_bytes += b' '

    total_out = 12 + 8 + len(json_bytes) + 8 + len(new_bin)
    with open(glb_path, 'wb') as f:
        f.write(struct.pack('<III', 0x46546C67, 2, total_out))
        f.write(struct.pack('<II', len(json_bytes), 0x4E4F534A))
        f.write(json_bytes)
        f.write(struct.pack('<II', len(new_bin), 0x004E4942))
        f.write(new_bin)

    return quantized_count


def build_regional_pack(spec, id_to_region):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=SRC_GLB)

    arm_obj = bpy.data.objects.get('AnatoPose_Rig')
    if arm_obj is None:
        raise RuntimeError('AnatoPose_Rig missing in source GLB')

    keep_bones = set(spec['bones'])
    pack_meshes = []
    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            continue
        base_id = o.name.split('_')[0].split('.')[0]
        reg = id_to_region.get(base_id)
        if o.parent == arm_obj and reg in spec['regions']:
            # Ensure clean canonical node name `STR-MUS-XXXX`
            o.name = base_id
            pack_meshes.append(o)
        else:
            me = o.data
            bpy.data.objects.remove(o, do_unlink=True)
            if me and me.users == 0:
                bpy.data.meshes.remove(me)

    # Prune Armature bones to ONLY the bones needed by this pack
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj
    bpy.ops.object.mode_set(mode='EDIT')
    for eb in list(arm_obj.data.edit_bones):
        if eb.name not in keep_bones:
            arm_obj.data.edit_bones.remove(eb)
    bpy.ops.object.mode_set(mode='OBJECT')

    # Clean unused vertex groups & zero-delta shape keys on each pack mesh
    stripped_sk = 0
    for m in pack_meshes:
        for vg in list(m.vertex_groups):
            if vg.name not in keep_bones:
                m.vertex_groups.remove(vg)
        stripped_sk += strip_zero_shape_keys(m, eps_m=0.00005)
        for mod in m.modifiers:
            if mod.type == 'ARMATURE':
                mod.use_deform_preserve_volume = False

    out_path = os.path.join(OUT_DIR, spec['filename'])
    bpy.ops.object.select_all(action='DESELECT')
    arm_obj.select_set(True)
    for m in pack_meshes:
        m.select_set(True)
    bpy.context.view_layer.objects.active = arm_obj

    bpy.ops.export_scene.gltf(
        filepath=out_path,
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

    raw_bytes = os.path.getsize(out_path)
    q_cnt = quantize_glb_morph_positions(out_path)
    final_bytes = os.path.getsize(out_path)
    print(
        f"[SplitPack] {spec['id']:16s}: {len(pack_meshes):2d} meshes, {len(arm_obj.data.bones):2d} bones, "
        f"strippedZeroSK={stripped_sk:2d}, quantizedMorphs={q_cnt:3d} | "
        f"noNorm={raw_bytes/1048576:.2f} MB -> int16={final_bytes/1048576:.2f} MB"
    )
    return len(pack_meshes), final_bytes


def main():
    os.makedirs(OUT_DIR, exist_ok=True)
    id_to_region = parse_id_to_region(CONFIG_JS)
    orig_bytes = os.path.getsize(SRC_GLB)
    print(f'[SplitPack] Source monolithic GLB: {orig_bytes/1048576:.2f} MB ({len(id_to_region)} configured IDs)')

    total_meshes = 0
    total_bytes = 0
    for spec in PACK_SPECS:
        mc, sz = build_regional_pack(spec, id_to_region)
        total_meshes += mc
        total_bytes += sz

    pct = (1.0 - total_bytes / orig_bytes) * 100.0
    print(
        f'[SplitPack] DONE! {total_meshes} muscles across {len(PACK_SPECS)} packs: '
        f'{orig_bytes/1048576:.2f} MB -> {total_bytes/1048576:.2f} MB (-{pct:.1f}%)'
    )


if __name__ == '__main__':
    main()
