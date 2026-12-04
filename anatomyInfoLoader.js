/**
 * AnatoPose 3D (ATLAS) - Anatomical Reference Loader & Key Resolver
 *
 * Lazy-loads and caches pure-English medical reference JSON files for
 * muscles (183 templates), connective tissues (24 templates), and bones/cartilage/discs/teeth (278 meshes).
 */

const INFO_URLS = {
    muscle: './anatomyInfo/muscles.json?v=1.0',
    connective: './anatomyInfo/connective.json?v=1.0',
    bone: './anatomyInfo/bones.json?v=1.0'
};

const datasetCache = {
    muscle: null,
    connective: null,
    bone: null
};

const inFlightRequests = {
    muscle: null,
    connective: null,
    bone: null
};

const DIRECT_BONE_KEYS = new Set([
    'frontal', 'occipital', 'sphenoid', 'ethmoid', 'vomer', 'mandible', 'hyoid',
    'parietal', 'temporal', 'nasal', 'maxilla', 'lacrimal', 'zygomatic', 'palatine', 'inf_concha',
    'malleus', 'incus', 'stapes',
    'c1', 'c2', 'c7', 'l5', 'sacrum', 'coccyx', 'sternum', 'hip', 'interpubic_disc',
    'clavicle', 'scapula', 'humerus', 'radius', 'ulna',
    'scaphoid', 'lunate', 'triquetrum', 'pisiform', 'trapezium', 'trapezoid', 'capitate', 'hamate',
    'femur', 'patella', 'tibia', 'fibula',
    'talus', 'calcaneus', 'navicular', 'cuboid', 'med_cuneiform', 'int_cuneiform', 'lat_cuneiform'
]);

/**
 * Normalizes a skeleton mesh node key (e.g. `femur_l`, `rib4_r`, `disc_l4_l5`, `tooth_upper_canine_l`)
 * into the canonical key stored in `anatomyInfo/bones.json`.
 */
export function resolveBoneInfoKey(boneKey, boneName = '') {
    let raw = String(boneKey || '').trim().toLowerCase();
    if (!raw && boneName) {
        raw = String(boneName)
            .trim()
            .toLowerCase()
            .replace(/^(upper|lower)\s+/i, '')
            .replace(/^(left|right)\s+/i, '');
    }
    if (!raw) return null;

    const base = raw.replace(/_(l|r)$/, '');

    if (DIRECT_BONE_KEYS.has(base)) return base;

    if (/^c[3-6]$/.test(base)) return 'cervical_vertebra_typical';
    if (/^t([1-9]|1[0-2])$/.test(base)) return 'thoracic_vertebra';
    if (/^l[1-4]$/.test(base)) return 'lumbar_vertebra';

    if (base === 'rib1') return 'rib_first';
    if (base === 'rib2') return 'rib_second';
    if (/^rib[3-7]$/.test(base)) return 'rib_true';
    if (/^rib(8|9|10)$/.test(base)) return 'rib_false';
    if (/^rib(11|12)$/.test(base)) return 'rib_floating';

    if (/^cc[1-7]$/.test(base)) return 'costal_cartilage_true';
    if (/^cc(8|9|10)$/.test(base)) return 'costal_cartilage_false';

    if (/^disc_c/.test(base)) return 'intervertebral_disc_cervical';
    if (/^disc_t/.test(base)) return 'intervertebral_disc_thoracic';
    if (/^disc_l/.test(base)) return 'intervertebral_disc_lumbar';

    if (base === 'mc1') return 'metacarpal_first';
    if (/^mc[2-5]$/.test(base)) return 'metacarpal';
    if (/^pph[1-5]_hand$/.test(base)) return 'phalanx_hand_proximal';
    if (/^mph[2-5]_hand$/.test(base)) return 'phalanx_hand_middle';
    if (/^dph[1-5]_hand$/.test(base)) return 'phalanx_hand_distal';

    if (base === 'mt1') return 'metatarsal_first';
    if (/^mt[2-5]$/.test(base)) return 'metatarsal';
    if (/^pph[1-5]_foot$/.test(base)) return 'phalanx_foot_proximal';
    if (/^mph[2-5]_foot$/.test(base)) return 'phalanx_foot_middle';
    if (/^dph[1-5]_foot$/.test(base)) return 'phalanx_foot_distal';

    if (/^tooth_.*_incisor$/.test(base)) return 'tooth_incisor';
    if (/^tooth_.*_canine$/.test(base)) return 'tooth_canine';
    if (/^tooth_.*_premolar$/.test(base)) return 'tooth_premolar';
    if (/^tooth_.*_molar/.test(base)) return 'tooth_molar';

    return base;
}

/**
 * Extracts a clean 'Left' / 'Right' side label from a selected part descriptor, or null if midline.
 */
export function extractSideLabel(part) {
    if (!part) return null;
    const rawSide = String(part.side || '').trim().toLowerCase();
    if (rawSide === 'left' || rawSide === 'l') return 'Left';
    if (rawSide === 'right' || rawSide === 'r') return 'Right';

    const key = String(part.key || '').trim().toLowerCase();
    if (key.endsWith('_l')) return 'Left';
    if (key.endsWith('_r')) return 'Right';

    const name = String(part.name || '');
    if (/\bLeft\b/i.test(name)) return 'Left';
    if (/\bRight\b/i.test(name)) return 'Right';

    return null;
}

async function loadDataset(kind) {
    if (!INFO_URLS[kind]) {
        throw new Error(`Unknown anatomy info dataset kind: ${kind}`);
    }
    if (datasetCache[kind]) return datasetCache[kind];
    if (inFlightRequests[kind]) return inFlightRequests[kind];

    inFlightRequests[kind] = fetch(INFO_URLS[kind], { cache: 'default' })
        .then((res) => {
            if (!res.ok) {
                throw new Error(`Failed to load ${INFO_URLS[kind]} (${res.status})`);
            }
            return res.json();
        })
        .then((json) => {
            datasetCache[kind] = json;
            return json;
        })
        .finally(() => {
            inFlightRequests[kind] = null;
        });

    return inFlightRequests[kind];
}

/**
 * Resolves full medical reference data for the given selected part object.
 */
export async function getAnatomyInfo(part) {
    if (!part || !part.kind) return null;
    const kind = part.kind;
    const dataset = await loadDataset(kind);

    const lookupKey = kind === 'bone'
        ? resolveBoneInfoKey(part.key, part.name)
        : String(part.key || '').trim();

    const entry = (lookupKey && dataset[lookupKey]) ? dataset[lookupKey] : null;
    const displayName = String(part.name || part.id || 'Anatomical Structure')
        .replace(/\s*\((Left|Right)\)\s*$/i, '')
        .trim();
    const side = extractSideLabel(part);
    const includedStructures = (kind === 'connective' && Array.isArray(part.meshBases))
        ? part.meshBases.filter(Boolean)
        : [];
    const wikiUrl = entry?.wiki
        ? `https://en.wikipedia.org/wiki/${encodeURIComponent(entry.wiki).replace(/%2F/g, '/')}`
        : null;

    return {
        kind,
        lookupKey,
        displayName,
        side,
        meta: part.meta || '',
        entry,
        includedStructures,
        wikiUrl
    };
}

/**
 * Preloads all three reference datasets during browser idle time so opening Info feels instant.
 */
export function preloadAnatomyInfo() {
    const run = () => {
        for (const kind of ['bone', 'connective', 'muscle']) {
            loadDataset(kind).catch(() => {
                // Ignore background preload errors; on-demand fetch will surface if still unreachable
            });
        }
    };

    if (typeof window !== 'undefined' && typeof window.requestIdleCallback === 'function') {
        window.requestIdleCallback(run, { timeout: 2500 });
    } else {
        setTimeout(run, 400);
    }
}
