/**
 * AnatoPose 3D - Curated & Consolidated Z-Anatomy Connective Tissue Catalog (CC BY-SA 4.0)
 *
 * 將鄰近且附著於相同關節樞紐鏈的關節囊與韌帶整合為單一解剖群組（支援 `meshBases` 幾何合併），
 * 並移除極微小（1~2 cm、12 三角面）或完全包埋於關節腔/脊髓管內的次要碎片，
 * 使總數由 175 塊精簡為 44 塊主要關節囊與韌帶群組，大幅提升檢視清晰度與運行效能。
 */

export const CONNECTIVE_TEMPLATES = [
    // ========================
    // 1. Clavicle, Shoulder & Scapula (8 -> 4 bilateral)
    // ========================
    {
        key: 'sc_complex',
        meshBases: [
            'Articular capsule of sternoclavicular joint',
            'Anterior sternoclavicular ligament',
            'Posterior sternoclavicular ligament',
            'Interclavicular ligament'
        ],
        name: 'Sternoclavicular joint capsule & ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['ribcage', 'clavicle'],
        axisDirM: [0.94, 0.06, -0.33]
    },
    {
        key: 'ac_complex',
        meshBases: [
            'Articular capsule of acromioclavicular joint',
            'Acromioclavicular ligament',
            'Trapezoid ligament',
            'Conoid ligament'
        ],
        name: 'Acromioclavicular & coracoclavicular ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['clavicle', 'scapula']
    },
    {
        key: 'coracoacromial_lig',
        meshBases: ['Coraco-acromial ligament'],
        name: 'Coracoacromial ligament',
        category: 'Ligament',
        bilateral: true,
        chain: ['scapula']
    },
    {
        key: 'shoulder_complex',
        meshBases: [
            'Articular capsule of glenohumeral joint',
            'Coracohumeral ligament',
            'Superior glenohumeral ligament',
            'Middle glenohumeral ligament',
            'Inferior glenohumeral ligament'
        ],
        name: 'Shoulder joint capsule & ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['scapula', 'humerus'],
        axisDirM: [0.85, -0.50, -0.15]
    },

    // ========================
    // 2. Elbow, Forearm & Wrist (15 -> 4 bilateral)
    // ========================
    {
        key: 'elbow_complex',
        meshBases: [
            'Articular capsule of elbow joint',
            'Ulnar collateral ligament',
            'Radial collateral ligament'
        ],
        name: 'Elbow joint capsule & collateral ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['humerus', 'ulna']
    },
    {
        key: 'annular_lig',
        meshBases: ['Annular ligament of radius'],
        name: 'Annular ligament of radius',
        category: 'Ligament',
        bilateral: true,
        chain: ['ulna']
    },
    {
        key: 'inteross_forearm',
        meshBases: ['Interosseous membrane of forearm'],
        name: 'Interosseous membrane of forearm',
        category: 'Membrane',
        bilateral: true,
        chain: ['ulna', 'radius'],
        weightMode: 'forearm_bridge'
    },
    {
        key: 'wrist_complex',
        meshBases: [
            'Articular capsule of radiocarpal joint',
            'Dorsal radiocarpal ligament',
            'Radial collateral ligament of wrist joint'
        ],
        name: 'Wrist joint capsule & ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['radius', 'hand']
    },

    // ========================
    // 3. Pelvis & Hip (15 -> 4 bilateral + 1 midline)
    // ========================
    {
        key: 'si_complex',
        meshBases: [
            'Anterior sacro-iliac ligament',
            'Posterior sacro-iliac ligament',
            'Iliolumbar ligament'
        ],
        name: 'Sacroiliac & iliolumbar ligaments',
        category: 'Ligament',
        bilateral: true,
        chain: ['pelvis']
    },
    {
        key: 'pelvic_floor_ligs',
        meshBases: [
            'Sacrotuberous ligament',
            'Sacrospinous ligament'
        ],
        name: 'Sacrotuberous & sacrospinous ligaments',
        category: 'Ligament',
        bilateral: true,
        chain: ['pelvis']
    },
    {
        key: 'obturator_mem',
        meshBases: ['Obturator membrane'],
        name: 'Obturator membrane',
        category: 'Membrane',
        bilateral: true,
        chain: ['pelvis']
    },
    {
        key: 'pubic_symphysis_ligs',
        meshBases: [
            'Superior pubic ligament',
            'Inferior pubic ligament'
        ],
        name: 'Pubic symphysis ligaments',
        category: 'Ligament',
        bilateral: false,
        chain: ['pelvis']
    },
    {
        key: 'hip_complex',
        meshBases: [
            'Articular capsule of hip joint',
            'Descending part of iliofemoral ligament',
            'Transverse part of iliofemoral ligament',
            'Pubofemoral ligament',
            'Ischiofemoral ligament'
        ],
        name: 'Hip joint capsule & ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['pelvis', 'femur'],
        axisDirM: [0.45, -0.88, -0.10]
    },

    // ========================
    // 4. Knee, Lower Leg, Ankle & Foot (26 -> 6 bilateral)
    // ========================
    {
        key: 'knee_complex',
        meshBases: [
            'Articular capsule of knee joint',
            'Superficial part of tibial collateral ligament',
            'Fibular collateral ligament',
            'Oblique popliteal ligament',
            'Arcuate popliteal ligament',
            'Meniscopatellar ligament'
        ],
        name: 'Knee joint capsule & collateral ligaments',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['femur', 'tibia']
    },
    {
        key: 'knee_cruciate',
        meshBases: [
            'Anterior cruciate ligament',
            'Posterior cruciate ligament'
        ],
        name: 'Cruciate ligaments (ACL & PCL)',
        category: 'Ligament',
        bilateral: true,
        chain: ['femur', 'tibia']
    },
    {
        key: 'knee_menisci',
        meshBases: [
            'Lateral meniscus',
            'Medial meniscus'
        ],
        name: 'Knee menisci',
        category: 'Meniscus / Cartilage',
        isCartilage: true,
        bilateral: true,
        chain: ['tibia']
    },
    {
        key: 'lower_leg_complex',
        meshBases: [
            'Articular capsule of superior tibiofibular joint',
            'Anterior ligament of fibular head',
            'Posterior ligament of fibular head',
            'Interosseous membrane of leg',
            'Anterior tibiofibular ligament',
            'Posterior tibiofibular ligament'
        ],
        name: 'Tibiofibular ligaments & interosseous membrane',
        category: 'Membrane & Ligaments',
        bilateral: true,
        chain: ['tibia']
    },
    {
        key: 'ankle_complex',
        meshBases: [
            'Anterior talofibular ligament',
            'Posterior talofibular ligament',
            'Calcaneofibular ligament',
            'Tibiocalcaneal ligament',
            'Tibionavicular ligament',
            'Posterior tibiotalar ligament'
        ],
        name: 'Ankle collateral ligaments',
        category: 'Ligament',
        bilateral: true,
        chain: ['tibia', 'foot']
    },
    {
        key: 'long_plantar_lig',
        meshBases: ['Long plantar ligament'],
        name: 'Long plantar ligament',
        category: 'Ligament',
        bilateral: true,
        chain: ['foot']
    },

    // ========================
    // 5. Thorax, Jaw (TMJ) & Spine (2 bilateral + 3 midline)
    // ========================
    {
        key: 'intercostal_membranes',
        meshBases: [
            'External intercostal membrane',
            'Internal intercostal membrane'
        ],
        name: 'Intercostal membranes',
        category: 'Membrane',
        bilateral: true,
        chain: ['ribcage']
    },
    {
        key: 'tmj_complex',
        meshBases: [
            'Articular capsule of temporomandibular joint',
            'Lateral temporomandibular ligament'
        ],
        name: 'Temporomandibular joint capsule & ligament',
        category: 'Joint Capsule & Ligaments',
        bilateral: true,
        chain: ['skull']
    },
    {
        key: 'nuchal_supraspinous',
        meshBases: [
            'Nuchal ligament',
            'Supraspinous ligament'
        ],
        name: 'Nuchal & supraspinous ligaments',
        category: 'Ligament',
        bilateral: false,
        chain: ['spine']
    },
    {
        key: 'ant_long_lig',
        meshBases: ['Anterior longitudinal ligament'],
        name: 'Anterior longitudinal ligament',
        category: 'Ligament',
        bilateral: false,
        chain: ['spine']
    },
    {
        key: 'ligamenta_flava',
        meshBases: ['Ligamenta flava'],
        name: 'Ligamenta flava',
        category: 'Ligament',
        bilateral: false,
        chain: ['spine']
    }
];
