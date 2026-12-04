/**
 * AnatoPose 3D - Hybrid Rigged Muscle Engine (v13.0: Blender 5.3 SkinnedMesh + Corrective Shape Keys)
 *
 * 採用「Blender 5.3 混合路線 (Hybrid Pipeline)」預先建置的 `z-anatomy-muscles-rigged.glb`：
 * 1. 問題區域混合重拓撲與分層包覆：
 *    - 三角肌 3 束經體素重拓撲＋平滑與向外 Shrinkwrap 包覆，消除極端抬臂折皺與肩縫破洞；
 *    - 深層旋轉袖 (`Supraspinatus`, `Infraspinatus`, `Subscapularis`, `Teres minor`) 收整於三角肌內層並外貼骨骼；
 *    - 前臂長伸屈肌遠端肌腱平滑收斂於腕掌骨表面，避免手指捲曲時肌腱懸空飛散。
 * 2. 原生 WebGL GPU `THREE.SkinnedMesh` 同步驅動：
 *    - 即時對齊 `Ribcage`, `Clavicle`, `Scapula`, `Humerus`, `Ulna`, `Radius`, `Hand` 骨骼矩陣。
 * 3. Blender 雙四元數 (Preserve Volume) + Posed Shrinkwrap + 肌肉收縮隆起烘焙成 glTF Shape Keys：
 *    - `SK_Abduct90`, `SK_Abduct140`, `SK_FlexInRot`, `SK_Elbow120`, `SK_Pronate`, `SK_Female`, `SK_Male`
 *    - 即時依肩/肘/前臂關節角度與男女體態平滑驅動 `morphTargetInfluences`。
 */

import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';
import { DRACOLoader } from 'three/addons/loaders/DRACOLoader.js';
import { GLB_SCALE, GLB_PIVOTS_M } from './medicalSkeletonLoader.js?v=9.0';
import { MUSCLE_PACK_MANIFEST, PHASE1_MUSCLE_TEMPLATES } from './medicalMuscleConfig.js?v=36.0';

function clamp(v, lo, hi) {
    return Math.max(lo, Math.min(hi, v));
}

const HUM_SHAFT_AXIS = new THREE.Vector3(0, 1, 0);
const DELTOID_TWIST_FACTOR = 0.10;
const _qTwistConj = new THREE.Quaternion();
const _vArmMorph = new THREE.Vector3();

/**
 * Factorizes relative quaternion q into q = outSwing * outTwist around unit axis.
 * Keeps 100% of limb aiming/swing while allowing axial corkscrew twist to be damped.
 */
function decomposeSwingTwist(q, axis, outSwing, outTwist) {
    const dot = q.x * axis.x + q.y * axis.y + q.z * axis.z;
    outTwist.set(axis.x * dot, axis.y * dot, axis.z * dot, q.w);
    if (outTwist.lengthSq() < 1e-10) {
        outTwist.identity();
    } else {
        outTwist.normalize();
        if (outTwist.w < 0) outTwist.set(-outTwist.x, -outTwist.y, -outTwist.z, -outTwist.w);
    }
    _qTwistConj.copy(outTwist).conjugate();
    outSwing.copy(q).multiply(_qTwistConj).normalize();
    if (outSwing.w < 0) outSwing.set(-outSwing.x, -outSwing.y, -outSwing.z, -outSwing.w);
}

function cloneBoneHierarchy(srcBone, boneMap) {
    const clone = new THREE.Bone();
    clone.name = srcBone.name;
    clone.position.copy(srcBone.position);
    clone.quaternion.copy(srcBone.quaternion);
    clone.scale.copy(srcBone.scale);
    boneMap.set(srcBone, clone);
    for (const child of srcBone.children) {
        if (child.isBone) {
            clone.add(cloneBoneHierarchy(child, boneMap));
        }
    }
    return clone;
}

function createProceduralMuscleTextures() {
    const W = 1024;
    const H = 512;
    const bundleCount = 16;
    const fineFiberCount = 96;

    const albedoCanvas = document.createElement('canvas');
    albedoCanvas.width = W;
    albedoCanvas.height = H;
    const aCtx = albedoCanvas.getContext('2d');

    const bumpCanvas = document.createElement('canvas');
    bumpCanvas.width = W;
    bumpCanvas.height = H;
    const bCtx = bumpCanvas.getContext('2d');

    const roughCanvas = document.createElement('canvas');
    roughCanvas.width = W;
    roughCanvas.height = H;
    const rCtx = roughCanvas.getContext('2d');

    const aImg = aCtx.createImageData(W, H);
    const bImg = bCtx.createImageData(W, H);
    const rImg = rCtx.createImageData(W, H);

    const hash = (x, y) => {
        const s = Math.sin(x * 127.1 + y * 311.7) * 43758.5453;
        return s - Math.floor(s);
    };

    for (let y = 0; y < H; y++) {
        const v = y / H;
        const waveV = Math.sin(v * Math.PI * 2.0) * 0.5 + Math.cos(v * Math.PI * 6.0) * 0.5;

        for (let x = 0; x < W; x++) {
            const u = x / W;
            const warpU = u + 0.0022 * waveV;

            const bundlePhase = warpU * bundleCount * Math.PI;
            const bundleArch = Math.pow(Math.abs(Math.sin(bundlePhase)), 0.65);

            const finePhase = warpU * fineFiberCount * Math.PI;
            const fineFiber = Math.pow(Math.abs(Math.sin(finePhase)), 0.55);

            const streakNoise = hash(Math.floor(warpU * 384), Math.floor(v * 20));
            const fasciaSheen = Math.pow(bundleArch, 2.0) * (0.03 + 0.04 * streakNoise);

            const lum = clamp(0.74 + 0.12 * bundleArch + 0.11 * fineFiber + 0.03 * streakNoise + fasciaSheen, 0.68, 1.0);
            const rVal = Math.round(clamp(lum * 255, 0, 255));
            const gVal = Math.round(clamp((lum * 0.94 - (1.0 - fineFiber) * 0.03) * 255, 0, 255));
            const bVal = Math.round(clamp((lum * 0.93 - (1.0 - fineFiber) * 0.025) * 255, 0, 255));

            const bumpH = clamp(0.28 + 0.34 * bundleArch + 0.32 * fineFiber + 0.06 * streakNoise, 0, 1);
            const bByte = Math.round(bumpH * 255);

            const rough = clamp(0.84 - 0.18 * bundleArch - 0.10 * fineFiber, 0.54, 0.88);
            const rByte = Math.round(rough * 255);

            const p = (y * W + x) * 4;
            aImg.data[p] = rVal; aImg.data[p + 1] = gVal; aImg.data[p + 2] = bVal; aImg.data[p + 3] = 255;
            bImg.data[p] = bByte; bImg.data[p + 1] = bByte; bImg.data[p + 2] = bByte; bImg.data[p + 3] = 255;
            rImg.data[p] = rByte; rImg.data[p + 1] = rByte; rImg.data[p + 2] = rByte; rImg.data[p + 3] = 255;
        }
    }

    aCtx.putImageData(aImg, 0, 0);
    bCtx.putImageData(bImg, 0, 0);
    rCtx.putImageData(rImg, 0, 0);

    const albedoMap = new THREE.CanvasTexture(albedoCanvas);
    albedoMap.colorSpace = THREE.SRGBColorSpace;
    albedoMap.wrapS = THREE.RepeatWrapping;
    albedoMap.wrapT = THREE.RepeatWrapping;
    albedoMap.anisotropy = 4;

    const bumpMap = new THREE.CanvasTexture(bumpCanvas);
    bumpMap.wrapS = THREE.RepeatWrapping;
    bumpMap.wrapT = THREE.RepeatWrapping;
    bumpMap.anisotropy = 4;

    const roughnessMap = new THREE.CanvasTexture(roughCanvas);
    roughnessMap.wrapS = THREE.RepeatWrapping;
    roughnessMap.wrapT = THREE.RepeatWrapping;
    roughnessMap.anisotropy = 4;

    return { albedoMap, bumpMap, roughnessMap };
}

export class AnatomicalMuscleSystem {
    constructor(anatomicalTorso) {
        this.torso = anatomicalTorso;
        this.muscleGroup = new THREE.Group();
        this.muscleGroup.name = 'AnatomicalMuscles_Group';

        this.rigRoot = new THREE.Group();
        this.rigRoot.name = 'HybridMuscles_MetersRoot';
        const P = GLB_PIVOTS_M;
        this.rigRoot.scale.setScalar(GLB_SCALE);
        this.rigRoot.position.set(
            -P.pelvisOrigin[0] * GLB_SCALE,
            -P.pelvisOrigin[1] * GLB_SCALE,
            -P.pelvisOrigin[2] * GLB_SCALE
        );
        this.muscleGroup.add(this.rigRoot);

        this.visible = true;
        this.opacity = 1.0;
        this.muscleBulk = 0.0;
        this.selectedMuscleId = null;
        this.isLoaded = false;

        this.muscles = [];
        this.muscleById = new Map();
        this.peeledHistory = [];
        this.rigPacks = [];
        this.rigBones = [];
        this._rigBoneByName = new Map();
        this._restGhQuat = {
            left: new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, 0.12, 'YXZ')),
            right: new THREE.Quaternion().setFromEuler(new THREE.Euler(0, 0, -0.12, 'YXZ'))
        };
        this._dqsScratch = {
            mTmp: new THREE.Matrix4(),
            pos: new THREE.Vector3(),
            scl: new THREE.Vector3(),
            qScap: new THREE.Quaternion(),
            qGhExp: new THREE.Quaternion(),
            qGhAct: new THREE.Quaternion(),
            qRel: new THREE.Quaternion(),
            qSwing: new THREE.Quaternion(),
            qTwist: new THREE.Quaternion(),
            qTwistDamped: new THREE.Quaternion()
        };
        this._boundsDirty = false;
        this._updTmp = {
            mTmp: new THREE.Matrix4(),
            pos: new THREE.Vector3(),
            quat: new THREE.Quaternion(),
            scl: new THREE.Vector3(),
            parentInv: new THREE.Matrix4(),
            rigRootInv: new THREE.Matrix4()
        };
        this._sdfTmp = {
            vTmp: new THREE.Vector3(),
            a: new THREE.Vector3(),
            b: new THREE.Vector3()
        };

        this.textures = createProceduralMuscleTextures();

        this._sdfUniforms = {
            uColA: { value: Array.from({ length: 20 }, () => new THREE.Vector4(0, 0, 0, 0.01)) },
            uColB: { value: Array.from({ length: 20 }, () => new THREE.Vector4(0, 0, 0, 0.01)) },
            uColMaskClamp: { value: 1.0 }
        };

        this.baseMaterial = new THREE.MeshStandardMaterial({
            color: 0xffffff,
            map: this.textures.albedoMap,
            bumpMap: this.textures.bumpMap,
            bumpScale: 0.022,
            roughnessMap: this.textures.roughnessMap,
            roughness: 0.90,
            metalness: 0.02,
            vertexColors: true,
            transparent: false,
            depthWrite: true,
            opacity: this.opacity,
            side: THREE.DoubleSide
        });
        this._installSdfCollisionShader(this.baseMaterial);

        this.selectedMaterial = new THREE.MeshStandardMaterial({
            color: 0xffffff,
            map: this.textures.albedoMap,
            bumpMap: this.textures.bumpMap,
            bumpScale: 0.028,
            roughnessMap: this.textures.roughnessMap,
            roughness: 0.80,
            metalness: 0.05,
            emissive: 0xff8c42,
            emissiveIntensity: 0.38,
            vertexColors: true,
            transparent: false,
            depthWrite: true,
            opacity: this.opacity,
            side: THREE.DoubleSide
        });
        this._installSdfCollisionShader(this.selectedMaterial);

        this._onReadyCallbacks = [];
        this.readyPromise = this._loadRegionalMusclePacks(MUSCLE_PACK_MANIFEST);
    }

    _installSdfCollisionShader(mat) {
        const uniformsRef = this._sdfUniforms;
        mat.customProgramCacheKey = () => 'anatopose_muscle_dqs_v18';
        mat.onBeforeCompile = (shader) => {
            shader.uniforms.uColA = uniformsRef.uColA;
            shader.uniforms.uColB = uniformsRef.uColB;
            shader.uniforms.uColMaskClamp = uniformsRef.uColMaskClamp;

            shader.vertexShader = shader.vertexShader
                .replace(
                    '#include <common>',
                    `#include <common>
                    attribute vec4 aColMask;
                    uniform vec4 uColA[20];
                    uniform vec4 uColB[20];
                    uniform float uColMaskClamp;

                    vec4 mat3ToQuat(mat3 m) {
                        float t = m[0][0] + m[1][1] + m[2][2];
                        vec4 q;
                        if (t > 0.0) {
                            float s = 2.0 * sqrt(max(1e-6, t + 1.0));
                            q.w = 0.25 * s;
                            q.x = (m[1][2] - m[2][1]) / s;
                            q.y = (m[2][0] - m[0][2]) / s;
                            q.z = (m[0][1] - m[1][0]) / s;
                        } else if (m[0][0] > m[1][1] && m[0][0] > m[2][2]) {
                            float s = 2.0 * sqrt(max(1e-6, 1.0 + m[0][0] - m[1][1] - m[2][2]));
                            q.w = (m[1][2] - m[2][1]) / s;
                            q.x = 0.25 * s;
                            q.y = (m[1][0] + m[0][1]) / s;
                            q.z = (m[2][0] + m[0][2]) / s;
                        } else if (m[1][1] > m[2][2]) {
                            float s = 2.0 * sqrt(max(1e-6, 1.0 + m[1][1] - m[0][0] - m[2][2]));
                            q.w = (m[2][0] - m[0][2]) / s;
                            q.x = (m[1][0] + m[0][1]) / s;
                            q.y = 0.25 * s;
                            q.z = (m[2][1] + m[1][2]) / s;
                        } else {
                            float s = 2.0 * sqrt(max(1e-6, 1.0 + m[2][2] - m[0][0] - m[1][1]));
                            q.w = (m[0][1] - m[1][0]) / s;
                            q.x = (m[2][0] + m[0][2]) / s;
                            q.y = (m[2][1] + m[1][2]) / s;
                            q.z = 0.25 * s;
                        }
                        return normalize(q);
                    }

                    void matToDQS(mat4 m, out vec4 qr, out vec4 qd, out vec3 s) {
                        vec3 c0 = m[0].xyz;
                        vec3 c1 = m[1].xyz;
                        vec3 c2 = m[2].xyz;
                        s = max(vec3(length(c0), length(c1), length(c2)), vec3(1e-5));
                        mat3 rot = mat3(c0 / s.x, c1 / s.y, c2 / s.z);
                        qr = mat3ToQuat(rot);
                        vec3 tr = m[3].xyz;
                        qd = vec4(
                            0.5 * ( tr.x * qr.w + tr.y * qr.z - tr.z * qr.y),
                            0.5 * (-tr.x * qr.z + tr.y * qr.w + tr.z * qr.x),
                            0.5 * ( tr.x * qr.y - tr.y * qr.x + tr.z * qr.w),
                            0.5 * (-tr.x * qr.x - tr.y * qr.y - tr.z * qr.z)
                        );
                    }

                    vec3 dqsRotateVec(vec4 q, vec3 v) {
                        return v + 2.0 * cross(q.xyz, cross(q.xyz, v) + q.w * v);
                    }

                    vec3 dqsTransformPoint(vec4 qr, vec4 qd, vec3 p) {
                        vec3 rp = p + 2.0 * cross(qr.xyz, cross(qr.xyz, p) + qr.w * p);
                        vec3 tr = 2.0 * (qr.w * qd.xyz - qd.w * qr.xyz + cross(qr.xyz, qd.xyz));
                        return rp + tr;
                    }

                    vec3 pushOutCapsuleSDF(vec3 p, vec3 a, vec3 b, float r, float w) {
                        if (w <= 0.001 || r <= 0.0001) return p;
                        vec3 ab = b - a;
                        float denom = max(dot(ab, ab), 1e-6);
                        float h = clamp(dot(p - a, ab) / denom, 0.0, 1.0);
                        vec3 closest = a + ab * h;
                        vec3 diff = p - closest;
                        float d = length(diff);
                        if (d < r && d > 1e-6) {
                            return p + (diff / d) * ((r - d) * w);
                        }
                        return p;
                    }`
                )
                .replace(
                    '#include <skinbase_vertex>',
                    `#include <skinbase_vertex>
                    #ifdef USE_SKINNING
                    vec4 dqReal = vec4(0.0);
                    vec4 dqDual = vec4(0.0);
                    vec3 dqScale = vec3(1.0);
                    {
                        mat4 m0 = bindMatrixInverse * boneMatX * bindMatrix;
                        mat4 m1 = bindMatrixInverse * boneMatY * bindMatrix;
                        mat4 m2 = bindMatrixInverse * boneMatZ * bindMatrix;
                        mat4 m3 = bindMatrixInverse * boneMatW * bindMatrix;
                        vec4 qr0, qd0, qr1, qd1, qr2, qd2, qr3, qd3;
                        vec3 s0, s1, s2, s3;
                        matToDQS(m0, qr0, qd0, s0);
                        matToDQS(m1, qr1, qd1, s1);
                        matToDQS(m2, qr2, qd2, s2);
                        matToDQS(m3, qr3, qd3, s3);

                        vec4 refQ = qr0;
                        float maxW = skinWeight.x;
                        if (skinWeight.y > maxW) { refQ = qr1; maxW = skinWeight.y; }
                        if (skinWeight.z > maxW) { refQ = qr2; maxW = skinWeight.z; }
                        if (skinWeight.w > maxW) { refQ = qr3; maxW = skinWeight.w; }

                        if (dot(refQ, qr0) < 0.0) { qr0 = -qr0; qd0 = -qd0; }
                        if (dot(refQ, qr1) < 0.0) { qr1 = -qr1; qd1 = -qd1; }
                        if (dot(refQ, qr2) < 0.0) { qr2 = -qr2; qd2 = -qd2; }
                        if (dot(refQ, qr3) < 0.0) { qr3 = -qr3; qd3 = -qd3; }

                        dqReal = qr0 * skinWeight.x + qr1 * skinWeight.y + qr2 * skinWeight.z + qr3 * skinWeight.w;
                        dqDual = qd0 * skinWeight.x + qd1 * skinWeight.y + qd2 * skinWeight.z + qd3 * skinWeight.w;
                        dqScale = s0 * skinWeight.x + s1 * skinWeight.y + s2 * skinWeight.z + s3 * skinWeight.w;

                        float wSum = skinWeight.x + skinWeight.y + skinWeight.z + skinWeight.w;
                        if (wSum < 1e-4) {
                            dqReal = vec4(0.0, 0.0, 0.0, 1.0);
                            dqDual = vec4(0.0);
                            dqScale = vec3(1.0);
                        } else {
                            float invLen = 1.0 / max(length(dqReal), 1e-6);
                            dqReal *= invLen;
                            dqDual *= invLen;
                        }
                    }
                    #endif`
                )
                .replace(
                    '#include <skinnormal_vertex>',
                    `#ifdef USE_SKINNING
                        objectNormal = dqsRotateVec(dqReal, objectNormal / max(dqScale, vec3(1e-4)));
                        #ifdef USE_TANGENT
                            objectTangent = dqsRotateVec(dqReal, objectTangent * dqScale);
                        #endif
                    #endif`
                )
                .replace(
                    '#include <skinning_vertex>',
                    `#ifdef USE_SKINNING
                        transformed = dqsTransformPoint(dqReal, dqDual, transformed * dqScale);
                    #endif
                    {
                        float wCap = aColMask.x * uColMaskClamp;
                        float wShaft = aColMask.y * uColMaskClamp;
                        float wRib = aColMask.z * uColMaskClamp;
                        if (aColMask.w < 1.5) {
                            int baseIdx = (aColMask.w > 0.5) ? 10 : 0;
                            // 0: Glenohumeral Capsule + Humeral Head
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 0].xyz, uColB[baseIdx + 0].xyz, uColA[baseIdx + 0].w, wCap);
                            // 1: Coracoid + Coraco-acromial + AC Joint Ligaments
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 1].xyz, uColB[baseIdx + 1].xyz, uColA[baseIdx + 1].w, wCap);
                            // 2: Lateral Clavicle Shaft (softly gated at origin anchor)
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 2].xyz, uColB[baseIdx + 2].xyz, uColA[baseIdx + 2].w, wCap * 0.65);
                            // 3: Humerus Shaft
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 3].xyz, uColB[baseIdx + 3].xyz, uColA[baseIdx + 3].w, wShaft);
                            // 4: Forearm Ulna+Radius Core
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 4].xyz, uColB[baseIdx + 4].xyz, uColA[baseIdx + 4].w, wShaft);
                            // 5: Ribcage Thoracic Wall Dome
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 5].xyz, uColB[baseIdx + 5].xyz, uColA[baseIdx + 5].w, wRib);
                        } else {
                            int baseIdx = (aColMask.w > 2.5) ? 10 : 0;
                            // 6: Distal Femoral Condyle & Trochlear / Patellar Pulley
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 6].xyz, uColB[baseIdx + 6].xyz, uColA[baseIdx + 6].w, wCap);
                            // 7: Femur Shaft
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 7].xyz, uColB[baseIdx + 7].xyz, uColA[baseIdx + 7].w, wShaft);
                            // 8: Tibia Anterior Crest & Shaft
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 8].xyz, uColB[baseIdx + 8].xyz, uColA[baseIdx + 8].w, wShaft);
                            // 9: Fibula Shaft & Lateral Malleolus
                            transformed = pushOutCapsuleSDF(transformed, uColA[baseIdx + 9].xyz, uColB[baseIdx + 9].xyz, uColA[baseIdx + 9].w, wRib);
                        }
                    }`
                );
        };
    }

    onLoaded(cb) {
        if (this.isLoaded) {
            cb(this);
        } else if (typeof cb === 'function') {
            this._onReadyCallbacks.push(cb);
        }
    }

    _getTorsoSourceInfo(boneName) {
        const sgL = this.torso.shoulderGirdle.left;
        const sgR = this.torso.shoulderGirdle.right;
        switch (boneName) {
            case 'Pelvis':     return { node: this.torso.bonyPelvisGroup, allowScale: true };
            case 'L5':         return { node: this.torso.lumbarVertebrae?.[0], allowScale: false };
            case 'L4':         return { node: this.torso.lumbarVertebrae?.[1], allowScale: false };
            case 'L3':         return { node: this.torso.lumbarVertebrae?.[2], allowScale: false };
            case 'L2':         return { node: this.torso.lumbarVertebrae?.[3], allowScale: false };
            case 'L1':         return { node: this.torso.lumbarVertebrae?.[4], allowScale: false };
            case 'Ribcage':    return { node: this.torso.ribcageGroup, allowScale: true };
            case 'Thorax':     return { node: this.torso.thoracicSpineGroup, allowScale: false };
            case 'C7':         return { node: this.torso.cervicalVertebrae?.[0], allowScale: false };
            case 'C6':         return { node: this.torso.cervicalVertebrae?.[1], allowScale: false };
            case 'C5':         return { node: this.torso.cervicalVertebrae?.[2], allowScale: false };
            case 'C4':         return { node: this.torso.cervicalVertebrae?.[3], allowScale: false };
            case 'C3':         return { node: this.torso.cervicalVertebrae?.[4], allowScale: false };
            case 'C2':         return { node: this.torso.cervicalVertebrae?.[5], allowScale: false };
            case 'C1':         return { node: this.torso.cervicalVertebrae?.[6], allowScale: false };
            case 'Clavicle_L': return { node: sgL?.clavicleScaleGroup, allowScale: true };
            case 'Clavicle_R': return { node: sgR?.clavicleScaleGroup, allowScale: true };
            case 'Scapula_L':  return { node: sgL?.scapulaMesh, allowScale: false };
            case 'Scapula_R':  return { node: sgR?.scapulaMesh, allowScale: false };
            case 'Humerus_L':  return { node: sgL?.humerusAlign, allowScale: false };
            case 'Humerus_R':  return { node: sgR?.humerusAlign, allowScale: false };
            case 'Ulna_L':         return { node: sgL?.forearmAlign, allowScale: false };
            case 'Ulna_R':         return { node: sgR?.forearmAlign, allowScale: false };
            case 'ForearmRoll1_L': return { node: sgL?.forearmRoll1Align, allowScale: false };
            case 'ForearmRoll1_R': return { node: sgR?.forearmRoll1Align, allowScale: false };
            case 'ForearmRoll2_L': return { node: sgL?.forearmRoll2Align, allowScale: false };
            case 'ForearmRoll2_R': return { node: sgR?.forearmRoll2Align, allowScale: false };
            case 'Radius_L':       return { node: sgL?.radiusAlign, allowScale: false };
            case 'Radius_R':       return { node: sgR?.radiusAlign, allowScale: false };
            case 'Hand_L':     return { node: sgL?.handAlign, allowScale: true };
            case 'Hand_R':     return { node: sgR?.handAlign, allowScale: true };
            case 'Thumb_MCP_L':  return { node: sgL?.handJoints?.Thumb?.mcpJoint, allowScale: true };
            case 'Thumb_MCP_R':  return { node: sgR?.handJoints?.Thumb?.mcpJoint, allowScale: true };
            case 'Index_MCP_L':  return { node: sgL?.handJoints?.Index?.mcpJoint, allowScale: true };
            case 'Index_MCP_R':  return { node: sgR?.handJoints?.Index?.mcpJoint, allowScale: true };
            case 'Middle_MCP_L': return { node: sgL?.handJoints?.Middle?.mcpJoint, allowScale: true };
            case 'Middle_MCP_R': return { node: sgR?.handJoints?.Middle?.mcpJoint, allowScale: true };
            case 'Ring_MCP_L':   return { node: sgL?.handJoints?.Ring?.mcpJoint, allowScale: true };
            case 'Ring_MCP_R':   return { node: sgR?.handJoints?.Ring?.mcpJoint, allowScale: true };
            case 'Little_MCP_L': return { node: sgL?.handJoints?.Little?.mcpJoint, allowScale: true };
            case 'Little_MCP_R': return { node: sgR?.handJoints?.Little?.mcpJoint, allowScale: true };
            case 'Femur_L':    return { node: this.torso.lowerLimbs?.left?.femurAlign, allowScale: false };
            case 'Femur_R':    return { node: this.torso.lowerLimbs?.right?.femurAlign, allowScale: false };
            case 'Tibia_L':    return { node: this.torso.lowerLimbs?.left?.tibiaAlign, allowScale: false };
            case 'Tibia_R':    return { node: this.torso.lowerLimbs?.right?.tibiaAlign, allowScale: false };
            case 'Foot_L':     return { node: this.torso.lowerLimbs?.left?.footGroup, allowScale: true };
            case 'Foot_R':     return { node: this.torso.lowerLimbs?.right?.footGroup, allowScale: true };
            case 'Skull':      return { node: this.torso.skullGroup, allowScale: true };
            default:           return null;
        }
    }

    async _loadRegionalMusclePacks(packManifest) {
        try {
            const dracoLoader = new DRACOLoader();
            dracoLoader.setDecoderPath('https://cdn.jsdelivr.net/npm/three@0.160.0/examples/jsm/libs/draco/gltf/');

            const loader = new GLTFLoader();
            loader.setDRACOLoader(dracoLoader);

            // Build lookup from STR-MUS-xxxx -> template + side
            const idLookup = new Map();
            for (const tmpl of PHASE1_MUSCLE_TEMPLATES) {
                if (tmpl.id) {
                    idLookup.set(tmpl.id, { tmpl, side: tmpl.side || 'midline' });
                } else {
                    if (tmpl.idLeft) idLookup.set(tmpl.idLeft, { tmpl, side: 'left' });
                    if (tmpl.idRight) idLookup.set(tmpl.idRight, { tmpl, side: 'right' });
                }
            }

            const shoulderTwistDecoupleKeys = new Set([
                'deltoid',
                'pectoralis_major',
                'latissimus_dorsi',
                'teres_major', 'coracobrachialis',
                'supraspinatus', 'infraspinatus', 'subscapularis', 'teres_minor'
            ]);

            const loadedPacks = await Promise.all(
                packManifest.map(async (packDef) => {
                    const gltf = await loader.loadAsync(packDef.url);
                    return { packDef, gltf };
                })
            );

            for (const { packDef, gltf } of loadedPacks) {
                this._mountMusclePack(packDef, gltf, idLookup, shoulderTwistDecoupleKeys);
            }

            this.isLoaded = true;
            this.update();

            console.log(`[ATLAS] Regional Muscle Packs loaded (${this.muscles.length} SkinnedMeshes across ${this.rigPacks.length} packs).`);
            for (const cb of this._onReadyCallbacks) {
                try { cb(this); } catch (_) {}
            }
            this._onReadyCallbacks = [];
        } catch (err) {
            console.error('[ATLAS] Failed to load regional muscle packs:', err);
        }
    }

    _mountMusclePack(packDef, gltf, idLookup, shoulderTwistDecoupleKeys) {
        const sceneRoot = gltf.scene;
        sceneRoot.name = `MusclePack_${packDef.id}`;
        this.rigRoot.add(sceneRoot);
        this.rigRoot.updateMatrixWorld(true);

        const pack = {
            id: packDef.id,
            url: packDef.url,
            sceneRoot,
            rigRootBone: null,
            deltoidRootBone: null,
            rigBones: [],
            rigBoneByName: new Map()
        };

        let needsShoulderProxy = false;
        sceneRoot.traverse((obj) => {
            if (obj.isBone) {
                if (obj.name === 'Root') {
                    pack.rigRootBone = obj;
                }
                const srcInfo = this._getTorsoSourceInfo(obj.name);
                if (srcInfo) {
                    const rb = {
                        bone: obj,
                        deltoidBone: null,
                        name: obj.name,
                        srcNode: srcInfo.node,
                        allowScale: srcInfo.allowScale,
                        restQuat: obj.quaternion.clone()
                    };
                    pack.rigBones.push(rb);
                    pack.rigBoneByName.set(obj.name, rb);
                    this.rigBones.push(rb);
                    if (!this._rigBoneByName.has(obj.name)) {
                        this._rigBoneByName.set(obj.name, rb);
                    }
                }
            } else if (obj.isMesh) {
                const info = idLookup.get(obj.name);
                if (info && shoulderTwistDecoupleKeys.has(info.tmpl.key)) {
                    needsShoulderProxy = true;
                }
            }
        });

        const origBoneToClone = new Map();
        const hasHumerusBones = pack.rigBoneByName.has('Humerus_L') || pack.rigBoneByName.has('Humerus_R');
        if (needsShoulderProxy && hasHumerusBones && pack.rigRootBone && pack.rigRootBone.parent) {
            pack.deltoidRootBone = cloneBoneHierarchy(pack.rigRootBone, origBoneToClone);
            pack.deltoidRootBone.name = `Root_DeltoidProxy_${packDef.id}`;
            pack.rigRootBone.parent.add(pack.deltoidRootBone);
            for (const rb of pack.rigBones) {
                rb.deltoidBone = origBoneToClone.get(rb.bone) || null;
            }
        }

        // Configure loaded SkinnedMeshes in this regional pack
        sceneRoot.traverse((obj) => {
            if (!obj.isMesh) return;
            const info = idLookup.get(obj.name);
            if (!info) {
                obj.visible = false;
                return;
            }
            const { tmpl, side } = info;
            const fullId = tmpl.id ? tmpl.key : `${tmpl.key}_${side}`;
            const fullName = tmpl.name;

            // Bind single-joint shoulder/thorax-to-humerus muscles to this pack's Swing-Twist decoupled proxy skeleton
            if (shoulderTwistDecoupleKeys.has(tmpl.key) && obj.isSkinnedMesh && obj.skeleton && origBoneToClone.size > 0) {
                const origSkel = obj.skeleton;
                const dBones = origSkel.bones.map((b) => origBoneToClone.get(b) || b);
                const dInverses = origSkel.boneInverses.map((m) => m.clone());
                obj.bind(new THREE.Skeleton(dBones, dInverses), obj.bindMatrix.clone());
            }

            // Use COLOR_1 (our Blender-authored tendon-to-belly gradient) when COLOR_0 is default white
            const colorAttr = obj.geometry.attributes.color_1 || obj.geometry.attributes.color1;
            if (colorAttr) {
                obj.geometry.setAttribute('color', colorAttr);
            } else {
                const uvAttr = obj.geometry.attributes.uv;
                const cAttr = obj.geometry.attributes.color;
                const isAllWhite = cAttr && cAttr.array && cAttr.array[0] >= 254 && cAttr.array[1] >= 254 && cAttr.array[2] >= 254;
                if (uvAttr && (!cAttr || isAllWhite)) {
                    const n = uvAttr.count;
                    const cols = new Float32Array(n * 3);
                    const cBelly = new THREE.Color(0xd15c54);
                    const cTendon = new THREE.Color(0xf4ebe2);
                    const colTmp = new THREE.Color();
                    const origBand = tmpl.origTendonBand ?? 0.13;
                    const insBand = tmpl.insTendonBand ?? 0.14;
                    for (let i = 0; i < n; i++) {
                        const uVal = uvAttr.getX(i);
                        const tVal = uvAttr.getY(i);
                        const tf = clamp(tVal + 0.026 * Math.sin(uVal * Math.PI * 48.0), 0.0, 1.0);
                        let blend = 1.0;
                        if (tf < origBand) blend = THREE.MathUtils.smoothstep(tf, 0.0, origBand);
                        else if (tf > 1.0 - insBand) blend = 1.0 - THREE.MathUtils.smoothstep(tf, 1.0 - insBand, 1.0);
                        colTmp.copy(cTendon).lerp(cBelly, blend);
                        cols[i * 3] = colTmp.r;
                        cols[i * 3 + 1] = colTmp.g;
                        cols[i * 3 + 2] = colTmp.b;
                    }
                    obj.geometry.setAttribute('color', new THREE.BufferAttribute(cols, 3));
                }
            }

            const posAttr = obj.geometry.attributes.position;
            if (posAttr) {
                const nv = posAttr.count;
                const maskArr = new Float32Array(nv * 4);
                const isLower = (tmpl.region === 'hip' || tmpl.region === 'thigh' || tmpl.region === 'lower_leg' || tmpl.region === 'foot');
                const sideFlag = isLower ? ((side === 'right') ? 3.0 : 2.0) : ((side === 'right') ? 1.0 : 0.0);
                const sm = THREE.MathUtils.smoothstep;
                const key = tmpl.key;
                for (let i = 0; i < nv; i++) {
                    const px = posAttr.getX(i);
                    const py = posAttr.getY(i);
                    const ax = Math.abs(px);
                    let wCap = 0.0;
                    let wShaft = 0.0;
                    let wRib = 0.0;

                    if (key === 'deltoid') {
                        wCap = 0.80 * sm(py, 1.305, 1.345) * (1.0 - sm(py, 1.408, 1.430));
                        wShaft = 0.55 * (1.0 - sm(py, 1.320, 1.355)) * sm(py, 1.255, 1.285);
                    } else if (key === 'pectoralis_major') {
                        wCap = 0.72 * sm(ax, 0.112, 0.148) * sm(py, 1.305, 1.345);
                        wRib = 0.70 * sm(ax, 0.042, 0.075) * (1.0 - sm(ax, 0.135, 0.162)) * sm(py, 1.18, 1.23) * (1.0 - sm(py, 1.365, 1.395));
                    } else if (key === 'latissimus_dorsi') {
                        wRib = 0.85 * sm(ax, 0.070, 0.110) * sm(py, 1.07, 1.13) * (1.0 - sm(py, 1.32, 1.36));
                        wCap = 0.50 * sm(ax, 0.138, 0.168) * sm(py, 1.285, 1.325);
                    } else if (key === 'teres_major') {
                        wRib = 0.75 * (1.0 - sm(ax, 0.138, 0.165));
                        wCap = 0.55 * sm(ax, 0.138, 0.165);
                    } else if (key === 'supraspinatus' || key === 'infraspinatus' || key === 'subscapularis' || key === 'teres_minor') {
                        wCap = 0.65 * sm(ax, 0.135, 0.168) * sm(py, 1.325, 1.360);
                    } else if (tmpl.region === 'arm') {
                        wShaft = 0.68 * sm(py, 1.055, 1.085) * (1.0 - sm(py, 1.335, 1.375));
                    } else if (tmpl.region === 'forearm') {
                        wShaft = 0.72 * sm(py, 0.862, 0.892) * (1.0 - sm(py, 1.085, 1.125));
                    } else if (key === 'rectus_femoris' || key === 'vastus_lateralis' || key === 'vastus_medialis' || key === 'vastus_intermedius') {
                        wCap = 0.85 * sm(py, 0.375, 0.405) * (1.0 - sm(py, 0.475, 0.515));
                        wShaft = 0.60 * sm(py, 0.460, 0.500) * (1.0 - sm(py, 0.78, 0.83));
                    } else if (key === 'biceps_femoris' || key === 'semitendinosus' || key === 'semimembranosus' || key === 'sartorius' || key === 'gracilis' || key === 'adductor_magnus' || key === 'adductor_longus') {
                        wShaft = 0.62 * sm(py, 0.440, 0.480) * (1.0 - sm(py, 0.78, 0.83));
                    } else if (tmpl.region === 'lower_leg') {
                        wShaft = 0.75 * sm(py, 0.088, 0.125) * (1.0 - sm(py, 0.385, 0.425));
                        wRib = 0.78 * sm(py, 0.085, 0.120) * (1.0 - sm(py, 0.380, 0.420));
                    }

                    maskArr[i * 4] = wCap;
                    maskArr[i * 4 + 1] = wShaft;
                    maskArr[i * 4 + 2] = wRib;
                    maskArr[i * 4 + 3] = sideFlag;
                }
                obj.geometry.setAttribute('aColMask', new THREE.BufferAttribute(maskArr, 4));
            }

            obj.material = this.baseMaterial;
            obj.castShadow = true;
            obj.receiveShadow = true;
            obj.frustumCulled = false;

            obj.userData.muscleId = fullId;
            obj.userData.muscleKey = tmpl.key;
            obj.userData.muscleSide = side;
            obj.userData.muscleName = fullName;
            obj.userData.muscleLayer = tmpl.layer;
            obj.userData.muscleRegion = tmpl.region;

            const entry = {
                id: fullId,
                name: fullName,
                tmpl,
                side,
                packId: packDef.id,
                mesh: obj,
                geom: obj.geometry,
                dict: obj.morphTargetDictionary || {},
                peeled: false,
                customOpacity: null,
                customMat: null
            };

            this.muscles.push(entry);
            this.muscleById.set(fullId, entry);
        });

        this.rigPacks.push(pack);
    }

    _computeSideMorphWeights(side) {
        const sg = this.torso.shoulderGirdle[side];
        const wLean = Math.max(0.0, -(this.muscleBulk || 0));
        const wMuscular = Math.max(0.0, this.muscleBulk || 0);
        if (!sg || !sg.humerusJoint || !sg.elbowJoint) {
            return {
                wRestClean: 1.0, wAb90: 0, wAb140: 0, wFlexInRot: 0, wElbow120: 0, wPron90: 0, wPron160: 0,
                wArmRest: 1.0, wArmPron90: 0, wArmPron160: 0, wArmFlex: 0, wKnee120: 0,
                contractByKey: {},
                wLean, wMuscular, wFemale: 0, wMale: 0
            };
        }
        const sign = (side === 'left') ? 1 : -1;
        const internalYawDeg = (-sign * sg.humerusJoint.rotation.y) * (180 / Math.PI);
        const elbowDeg = (-sg.elbowJoint.rotation.x) * (180 / Math.PI);
        const pronDeg = (sg.currentTwist ?? 1.48) * (180 / Math.PI);

        // Compute true 3D humeral elevation and horizontal direction (immune to Euler YXZ gimbal coupling)
        _vArmMorph.set(0, -1, 0).applyQuaternion(sg.humerusJoint.quaternion);
        const elevDeg = Math.acos(THREE.MathUtils.clamp(-_vArmMorph.y, -1, 1)) * (180 / Math.PI);
        const horizLen = Math.hypot(_vArmMorph.x, _vArmMorph.z);
        const fwdFrac = THREE.MathUtils.clamp(_vArmMorph.z / Math.max(0.15, horizLen), 0, 1);
        const backFrac = THREE.MathUtils.clamp(-_vArmMorph.z / Math.max(0.15, horizLen), 0, 1);
        const horizDamp = 1.0 - THREE.MathUtils.smoothstep(elevDeg, 85, 130);
        const abdDrive = elevDeg * (1.0 - horizDamp * (0.55 * fwdFrac + 0.38 * backFrac));

        // Smooth piecewise abduction blend across 15 -> 90 -> 135 deg
        const up90 = THREE.MathUtils.smoothstep(abdDrive, 15, 90);
        const up140 = THREE.MathUtils.smoothstep(abdDrive, 90, 135);
        const wAb90 = up90 * (1.0 - up140);
        const wAb140 = up140;

        // Forward flexion + internal rotation blend (only when humerus moves forward in +Z)
        const fwdWeight = THREE.MathUtils.smoothstep(fwdFrac, 0.30, 0.75);
        const flexDrive = (elevDeg + 0.35 * Math.max(0, internalYawDeg)) * fwdWeight;
        const wFlexInRot = THREE.MathUtils.smoothstep(flexDrive, 14, 56) * (1.0 - wAb140 * 0.85) * (1.0 - wAb90 * 0.45);

        const wElbow120 = THREE.MathUtils.smoothstep(elbowDeg, 15, 120);

        const p90 = THREE.MathUtils.smoothstep(pronDeg, 10, 90);
        const p160 = THREE.MathUtils.smoothstep(pronDeg, 90, 160);
        const wPron90 = p90 * (1.0 - p160);
        const wPron160 = p160;

        // Orthogonal additive arm/forearm corrective deltas relative to SK_RestClean = 1.0
        const wArmRest = 1.0;
        const wArmFlex = wElbow120;
        const wArmPron90 = wPron90;
        const wArmPron160 = wPron160;

        const maxPose = Math.max(wAb90, wAb140, wFlexInRot, wElbow120 * 0.85, wPron90 * 0.85, wPron160 * 0.85);
        const wRestClean = Math.max(0.0, 1.0 - maxPose);

        const gender = this.torso.currentGender;
        const wFemale = (gender === 'female') ? 1.0 : 0.0;
        const wMale = (gender === 'male') ? 1.0 : 0.0;

        // Dynamic contraction / extension morph weights for unified common-tendon muscles & neck posture
        const addAdduction = clamp((-sign * sg.humerusJoint.rotation.z) * (180 / Math.PI) / 40, 0, 1);
        const wPronAct = THREE.MathUtils.smoothstep(pronDeg, 15, 130);
        const wFlexAct = THREE.MathUtils.smoothstep(elbowDeg, 20, 115);

        const cVerts = this.torso.cervicalVertebrae || [];
        const cVert0 = cVerts[0];
        const hJoint = this.torso.headJoint;
        const radToDeg = 180 / Math.PI;
        const totalPitchDeg = ((cVert0 ? cVert0.rotation.x * cVerts.length : 0) + (hJoint ? hJoint.rotation.x : 0)) * radToDeg;
        const totalYawDeg   = ((cVert0 ? cVert0.rotation.y * cVerts.length : 0) + (hJoint ? hJoint.rotation.y : 0)) * radToDeg;
        const totalRollDeg  = ((cVert0 ? cVert0.rotation.z * cVerts.length : 0) + (hJoint ? hJoint.rotation.z : 0)) * radToDeg;

        const wContraYaw = THREE.MathUtils.smoothstep(-sign * totalYawDeg, 10, 55);
        const wIpsiYaw   = THREE.MathUtils.smoothstep(sign * totalYawDeg, 10, 55);
        const wNeckFlex  = THREE.MathUtils.smoothstep(totalPitchDeg, 6, 30);
        const wNeckExt   = THREE.MathUtils.smoothstep(-totalPitchDeg, 6, 30);
        const wIpsiLat   = THREE.MathUtils.smoothstep(-sign * totalRollDeg, 6, 26);
        const wScapElev  = Math.min(1.0, Math.max(wAb90 * 0.75, wAb140));

        const lVerts = this.torso.lumbarVertebrae || [];
        const lVert0 = lVerts[0];
        const tUnit = this.torso.thoracicCageUnit;
        const trunkPitchDeg = ((lVert0 ? lVert0.rotation.x * lVerts.length : 0) + (tUnit ? tUnit.rotation.x : 0)) * radToDeg;
        const trunkYawDeg   = ((lVert0 ? lVert0.rotation.y * lVerts.length : 0) + (tUnit ? tUnit.rotation.y : 0)) * radToDeg;
        const trunkRollDeg  = ((lVert0 ? lVert0.rotation.z * lVerts.length : 0) + (tUnit ? tUnit.rotation.z : 0)) * radToDeg;

        const wTrunkFlex   = THREE.MathUtils.smoothstep(trunkPitchDeg, 5, 25);
        const wTrunkExt    = THREE.MathUtils.smoothstep(-trunkPitchDeg, 5, 25);
        const wTrunkContra = THREE.MathUtils.smoothstep(-sign * trunkYawDeg, 6, 32);
        const wTrunkIpsi   = THREE.MathUtils.smoothstep(sign * trunkYawDeg, 6, 32);
        const wTrunkLat    = THREE.MathUtils.smoothstep(-sign * trunkRollDeg, 5, 24);
        const wTrunkCore   = Math.min(1.0, Math.max(wTrunkFlex, wTrunkExt, wTrunkContra, wTrunkIpsi, wTrunkLat));

        const ll = this.torso.lowerLimbs?.[side];
        let hipFlexDeg = 0;
        let hipAbdDeg = 0;
        let hipYawDeg = 0;
        let kneeFlexDeg = 0;
        if (ll && ll.hipJoint && ll.kneeJoint) {
            _vArmMorph.set(0, -1, 0).applyQuaternion(ll.hipJoint.quaternion);
            hipFlexDeg = Math.asin(THREE.MathUtils.clamp(_vArmMorph.z, -1, 1)) * radToDeg;
            hipAbdDeg  = (sign * _vArmMorph.x) * 90;
            hipYawDeg  = ll.hipJoint.rotation.y * radToDeg;
            kneeFlexDeg = ll.kneeJoint.rotation.x * radToDeg;
        }
        const wHipFlex   = THREE.MathUtils.smoothstep(hipFlexDeg, 10, 65);
        const wHipExt    = THREE.MathUtils.smoothstep(-hipFlexDeg, 5, 28);
        const wHipAbd    = THREE.MathUtils.smoothstep(hipAbdDeg, 8, 45);
        const wHipAdd    = THREE.MathUtils.smoothstep(-hipAbdDeg, 4, 24);
        const wHipExtRot = THREE.MathUtils.smoothstep(sign * hipYawDeg, 6, 38);
        const wHipRot    = Math.min(1.0, Math.max(wHipExtRot, wHipAbd * 0.45, wHipExt * 0.35));
        const wKneeExt   = (1.0 - THREE.MathUtils.smoothstep(kneeFlexDeg, 10, 75)) * 0.45 + wHipFlex * 0.55;
        const wKneeFlex  = THREE.MathUtils.smoothstep(kneeFlexDeg, 15, 110);
        const wKnee120   = THREE.MathUtils.smoothstep(kneeFlexDeg, 22, 145);
        const wHeadTone  = Math.min(0.45, Math.max(wNeckExt * 0.35, wNeckFlex * 0.25, wContraYaw * 0.25));

        const anklePitchDeg = ll?.ankleJoint ? ll.ankleJoint.rotation.x * radToDeg : 0;
        const ankleEvDeg    = ll?.ankleJoint ? sign * ll.ankleJoint.rotation.z * radToDeg : 0;
        const wPlantar = THREE.MathUtils.smoothstep(anklePitchDeg, 5, 45);
        const wDorsi   = THREE.MathUtils.smoothstep(-anklePitchDeg, 5, 32);
        const wEver    = THREE.MathUtils.smoothstep(ankleEvDeg, 5, 28);
        const wInv     = THREE.MathUtils.smoothstep(-ankleEvDeg, 5, 28);

        const hj = sg?.handJoints;
        const fMcpFlex = hj ? (-(hj.Index?.mcpJoint?.rotation?.x || 0) - (hj.Middle?.mcpJoint?.rotation?.x || 0) - (hj.Ring?.mcpJoint?.rotation?.x || 0) - (hj.Little?.mcpJoint?.rotation?.x || 0)) * 0.25 : 0;
        const thumbFlex = hj?.Thumb?.mcpJoint ? (-(hj.Thumb.mcpJoint.rotation.x || 0) / 0.65) : 0;
        const wHandGrip = THREE.MathUtils.smoothstep(fMcpFlex, 0.15, 1.15);
        const wThumbGrip = THREE.MathUtils.smoothstep(thumbFlex, 0.15, 0.85);

        const contractByKey = {
            biceps_brachii: THREE.MathUtils.smoothstep(elbowDeg, 15, 115),
            triceps_brachii: 1.0 - THREE.MathUtils.smoothstep(elbowDeg, 12, 85),
            brachialis: wFlexAct * 0.85,
            brachioradialis: wFlexAct * 0.75,
            anconeus: (1.0 - THREE.MathUtils.smoothstep(elbowDeg, 12, 85)) * 0.65,
            coracobrachialis: Math.min(1.0, Math.max(wFlexInRot * 0.75, addAdduction * 0.65)),
            deltoid: Math.min(1.0, Math.max(wAb90 * 0.85, wAb140, wFlexInRot * 0.80)),
            pectoralis_major: Math.min(1.0, Math.max(wFlexInRot * 0.85, addAdduction)),
            pronator_teres: wPronAct,
            pronator_quadratus: wPronAct * 0.80,
            supinator: (1.0 - wPronAct) * 0.70,
            flexor_carpi_radialis: wFlexAct * 0.60,
            palmaris_longus: wFlexAct * 0.50,
            flexor_carpi_ulnaris: wFlexAct * 0.65,
            flexor_digitorum_superficialis: wFlexAct * 0.70,
            flexor_digitorum_profundus: wFlexAct * 0.65,
            flexor_pollicis_longus: wFlexAct * 0.60,
            extensor_carpi_radialis_longus: (1.0 - wPronAct) * 0.55,
            extensor_carpi_radialis_brevis: (1.0 - wPronAct) * 0.55,
            extensor_digitorum: (1.0 - wFlexAct) * 0.55,
            extensor_carpi_ulnaris: (1.0 - wPronAct) * 0.55,
            extensor_digiti_minimi: (1.0 - wFlexAct) * 0.50,
            abductor_pollicis_longus: (1.0 - wPronAct) * 0.55,
            extensor_pollicis_brevis: (1.0 - wPronAct) * 0.50,
            extensor_pollicis_longus: (1.0 - wPronAct) * 0.55,
            extensor_indicis: (1.0 - wFlexAct) * 0.50,
            sternocleidomastoid: Math.min(1.0, Math.max(wContraYaw, wNeckFlex * 0.65, wIpsiLat * 0.50)),
            splenius_capitis:    Math.min(1.0, Math.max(wIpsiYaw * 0.90, wNeckExt * 0.80, wIpsiLat * 0.45)),
            splenius_cervicis:   Math.min(1.0, Math.max(wIpsiYaw * 0.85, wNeckExt * 0.75)),
            levator_scapulae:    Math.min(1.0, Math.max(wIpsiLat * 0.75, wScapElev * 0.75)),
            scalenus_anterior:   Math.min(1.0, Math.max(wIpsiLat * 0.85, wNeckFlex * 0.55)),
            scalenus_medius:     Math.min(1.0, Math.max(wIpsiLat * 0.85, wNeckFlex * 0.45)),
            scalenus_posterior:  Math.min(1.0, Math.max(wIpsiLat * 0.80, wNeckFlex * 0.35)),
            platysma:            wNeckExt * 0.75,
            longus_colli:        wNeckFlex * 0.80,
            longus_capitis:      wNeckFlex * 0.80,
            rectus_capitis_anterior: wNeckFlex * 0.65,
            rectus_capitis_lateralis: wIpsiLat * 0.75,
            rectus_capitis_posterior_major: Math.min(1.0, Math.max(wNeckExt * 0.80, wIpsiYaw * 0.60)),
            rectus_capitis_posterior_minor: wNeckExt * 0.75,
            obliquus_capitis_superior: Math.min(1.0, Math.max(wNeckExt * 0.75, wIpsiLat * 0.50)),
            obliquus_capitis_inferior: Math.min(1.0, Math.max(wIpsiYaw * 0.85, wNeckExt * 0.50)),
            longissimus_capitis: Math.min(1.0, Math.max(wIpsiYaw * 0.75, wNeckExt * 0.75, wIpsiLat * 0.55)),
            longissimus_cervicis: Math.min(1.0, Math.max(wNeckExt * 0.75, wIpsiLat * 0.65)),
            iliocostalis_cervicis: Math.min(1.0, Math.max(wNeckExt * 0.70, wIpsiLat * 0.70)),
            spinalis_capitis:    wNeckExt * 0.75,
            spinalis_cervicis:   wNeckExt * 0.75,
            semispinalis_cervicis: Math.min(1.0, Math.max(wNeckExt * 0.75, wContraYaw * 0.60)),
            multifidus_cervicis: Math.min(1.0, Math.max(wNeckExt * 0.70, wContraYaw * 0.55)),
            interspinales_cervicis: wNeckExt * 0.70,
            digastric:           Math.min(1.0, Math.max(wNeckFlex * 0.45, wNeckExt * 0.35)),
            geniohyoid:          Math.min(1.0, Math.max(wNeckFlex * 0.40, wNeckExt * 0.30)),
            mylohyoid:           Math.min(1.0, Math.max(wNeckFlex * 0.35, wHeadTone)),
            stylohyoid:          Math.min(1.0, Math.max(wNeckExt * 0.35, wHeadTone)),
            omohyoid:            Math.min(1.0, Math.max(wIpsiLat * 0.55, wScapElev * 0.50)),
            sternohyoid:         Math.min(1.0, Math.max(wNeckFlex * 0.50, wNeckExt * 0.40)),
            sternothyroid:       Math.min(1.0, Math.max(wNeckFlex * 0.45, wNeckExt * 0.35)),
            thyrohyoid:          Math.min(1.0, Math.max(wNeckFlex * 0.40, wHeadTone)),
            buccinator:          wHeadTone * 0.60,
            corrugator_supercilii: wHeadTone * 0.65,
            depressor_anguli_oris: wHeadTone * 0.55,
            depressor_labii_inferioris: wHeadTone * 0.55,
            depressor_septi_nasi: wHeadTone * 0.50,
            frontalis:           wHeadTone * 0.70,
            lateral_pterygoid_inf: wHeadTone * 0.55,
            lateral_pterygoid_sup: wHeadTone * 0.55,
            levator_anguli_oris: wHeadTone * 0.55,
            levator_labii_alaeque_nasi: wHeadTone * 0.55,
            levator_labii_superioris: wHeadTone * 0.55,
            masseter:            wHeadTone * 0.80,
            medial_pterygoid:    wHeadTone * 0.65,
            mentalis:            wHeadTone * 0.55,
            nasalis:             wHeadTone * 0.50,
            occipitalis:         wHeadTone * 0.65,
            orbicularis_oculi:   wHeadTone * 0.60,
            orbicularis_oris:    wHeadTone * 0.60,
            procerus:            wHeadTone * 0.55,
            risorius:            wHeadTone * 0.50,
            temporalis:          wHeadTone * 0.75,
            temporoparietalis:   wHeadTone * 0.50,
            zygomaticus_major:   wHeadTone * 0.60,
            zygomaticus_minor:   wHeadTone * 0.55,
            rectus_abdominis:           wTrunkFlex,
            pyramidalis:                wTrunkFlex * 0.70,
            external_abdominal_oblique: Math.min(1.0, Math.max(wTrunkContra, wTrunkLat * 0.80, wTrunkFlex * 0.65)),
            internal_abdominal_oblique: Math.min(1.0, Math.max(wTrunkIpsi, wTrunkLat * 0.80, wTrunkFlex * 0.60)),
            transversus_abdominis:      wTrunkCore * 0.85,
            serratus_anterior:          Math.min(1.0, Math.max(wAb90 * 0.65, wAb140, wFlexInRot * 0.85)),
            quadratus_lumborum:         Math.min(1.0, Math.max(wTrunkLat * 0.90, wTrunkExt * 0.75)),
            trapezius:                  Math.min(1.0, Math.max(wAb90 * 0.70, wAb140, wNeckExt * 0.65, wIpsiLat * 0.55)),
            latissimus_dorsi:           Math.min(1.0, Math.max(addAdduction, wTrunkExt * 0.75, wTrunkLat * 0.65)),
            rhomboid_major:             Math.min(1.0, Math.max(wAb90 * 0.55, wAb140 * 0.85)),
            rhomboid_minor:             Math.min(1.0, Math.max(wAb90 * 0.55, wAb140 * 0.85)),
            iliocostalis_lumborum:      Math.min(1.0, Math.max(wTrunkExt * 0.85, wTrunkLat * 0.60)),
            iliocostalis_thoracis:      Math.min(1.0, Math.max(wTrunkExt * 0.85, wTrunkLat * 0.60)),
            longissimus_thoracis:       Math.min(1.0, Math.max(wTrunkExt * 0.85, wTrunkLat * 0.60)),
            spinalis_thoracis:          Math.min(1.0, Math.max(wTrunkExt * 0.85, wTrunkLat * 0.60)),
            multifidus_lumborum:        Math.min(1.0, Math.max(wTrunkExt * 0.85, wTrunkLat * 0.60)),
            multifidus_thoracis:        Math.min(1.0, Math.max(wTrunkExt * 0.80, wTrunkContra * 0.55)),
            semispinalis_thoracis:      Math.min(1.0, Math.max(wTrunkExt * 0.80, wTrunkContra * 0.50)),
            serratus_posterior_inferior: Math.min(1.0, Math.max(wTrunkExt * 0.65, wTrunkLat * 0.55)),
            serratus_posterior_superior: Math.min(1.0, Math.max(wTrunkExt * 0.55, wScapElev * 0.50)),
            rectus_femoris:             Math.min(1.0, Math.max(wHipFlex * 0.85, wKneeExt * 0.80)),
            vastus_lateralis:           wKneeExt,
            vastus_medialis:            wKneeExt,
            vastus_intermedius:         wKneeExt,
            psoas_major:                Math.min(1.0, Math.max(wHipFlex, wTrunkFlex * 0.50)),
            iliacus:                    wHipFlex,
            sartorius:                  Math.min(1.0, Math.max(wHipFlex * 0.85, wHipAbd * 0.50, wKneeFlex * 0.55)),
            tensor_fasciae_latae:       Math.min(1.0, Math.max(wHipAbd * 0.80, wHipFlex * 0.60)),
            gluteus_maximus:            Math.min(1.0, Math.max(wHipExt * 0.90, wHipAbd * 0.45)),
            gluteus_medius:             wHipAbd,
            gluteus_minimus:            wHipAbd,
            adductor_longus:            Math.min(1.0, Math.max(wHipAdd, wHipFlex * 0.40)),
            adductor_brevis:            wHipAdd,
            adductor_magnus:            Math.min(1.0, Math.max(wHipAdd, wHipExt * 0.45)),
            gracilis:                   Math.min(1.0, Math.max(wHipAdd * 0.85, wKneeFlex * 0.45)),
            pectineus:                  Math.min(1.0, Math.max(wHipAdd * 0.70, wHipFlex * 0.60)),
            biceps_femoris:             Math.min(1.0, Math.max(wKneeFlex, wHipExt * 0.75)),
            semitendinosus:             Math.min(1.0, Math.max(wKneeFlex, wHipExt * 0.75)),
            semimembranosus:            Math.min(1.0, Math.max(wKneeFlex, wHipExt * 0.75)),
            piriformis:                 wHipRot,
            obturator_internus:         wHipRot * 0.90,
            obturator_externus:         wHipRot * 0.85,
            superior_gemellus:          wHipRot * 0.85,
            inferior_gemellus:          wHipRot * 0.85,
            quadratus_femoris:          Math.min(1.0, Math.max(wHipExtRot, wHipAdd * 0.45)),
            gastrocnemius:              Math.min(1.0, Math.max(wPlantar, wKneeFlex * 0.55)),
            soleus:                     wPlantar,
            plantaris:                  Math.min(1.0, Math.max(wPlantar * 0.80, wKneeFlex * 0.45)),
            popliteus:                  wKneeFlex * 0.85,
            tibialis_posterior:         Math.min(1.0, Math.max(wPlantar * 0.70, wInv * 0.90)),
            flexor_digitorum_longus:    Math.min(1.0, Math.max(wPlantar * 0.75, wInv * 0.55)),
            flexor_hallucis_longus:     Math.min(1.0, Math.max(wPlantar * 0.80, wInv * 0.50)),
            tibialis_anterior:          Math.min(1.0, Math.max(wDorsi, wInv * 0.75)),
            extensor_digitorum_longus:  Math.min(1.0, Math.max(wDorsi * 0.90, wEver * 0.55)),
            extensor_hallucis_longus:   Math.min(1.0, Math.max(wDorsi * 0.85, wInv * 0.40)),
            fibularis_tertius:          Math.min(1.0, Math.max(wDorsi * 0.75, wEver * 0.85)),
            fibularis_longus:           Math.min(1.0, Math.max(wEver, wPlantar * 0.65)),
            fibularis_brevis:           Math.min(1.0, Math.max(wEver, wPlantar * 0.55)),
            extensor_digitorum_brevis:  wDorsi * 0.65,
            extensor_hallucis_brevis:   wDorsi * 0.65,
            abductor_hallucis:          Math.min(1.0, Math.max(wPlantar * 0.55, wInv * 0.55)),
            flexor_digitorum_brevis:    wPlantar * 0.65,
            abductor_digiti_minimi_foot: Math.min(1.0, Math.max(wPlantar * 0.55, wEver * 0.50)),
            abductor_pollicis_brevis:   Math.max(wThumbGrip, wHandGrip * 0.55),
            flexor_pollicis_brevis:     Math.max(wThumbGrip, wHandGrip * 0.60),
            adductor_pollicis:          Math.max(wThumbGrip * 0.90, wHandGrip * 0.65),
            abductor_digiti_minimi_hand: wHandGrip * 0.80,
            flexor_digiti_minimi_brevis_hand: wHandGrip * 0.85,
            lumbricals_hand:            wHandGrip * 0.90,
            dorsal_interossei_hand:     wHandGrip * 0.70
        };

        return {
            wRestClean, wAb90, wAb140, wFlexInRot, wElbow120, wPron90, wPron160,
            wArmRest, wArmPron90, wArmPron160, wArmFlex, wKnee120,
            contractByKey,
            wLean, wMuscular, wFemale, wMale
        };
    }

    /**
     * Decouples Swing (arm elevation/flexion) from axial Twist (armYaw) on the
     * Deltoid proxy Humerus bones so large internal/external shoulder rotations do
     * not wind the deltoid heads like a twisted candy wrapper.
     */
    _updateDeltoidSwingTwistBones(pack, parentInv) {
        if (!pack || !pack.deltoidRootBone) return;
        const sc = this._dqsScratch;
        for (const side of ['left', 'right']) {
            const boneName = (side === 'left') ? 'Humerus_L' : 'Humerus_R';
            const rb = pack.rigBoneByName.get(boneName);
            const sg = this.torso.shoulderGirdle[side];
            if (!rb || !rb.deltoidBone || !sg || !sg.scapulaMesh || !sg.humerusJoint || !sg.humerusAlign) {
                continue;
            }
            sc.mTmp.multiplyMatrices(parentInv, sg.scapulaMesh.matrixWorld);
            sc.mTmp.decompose(sc.pos, sc.qScap, sc.scl);
            sc.qGhExp.copy(sc.qScap).multiply(this._restGhQuat[side]);

            sc.mTmp.multiplyMatrices(parentInv, sg.humerusJoint.matrixWorld);
            sc.mTmp.decompose(sc.pos, sc.qGhAct, sc.scl);

            sc.qRel.copy(sc.qGhExp).invert().multiply(sc.qGhAct).normalize();
            if (sc.qRel.w < 0) sc.qRel.set(-sc.qRel.x, -sc.qRel.y, -sc.qRel.z, -sc.qRel.w);

            decomposeSwingTwist(sc.qRel, HUM_SHAFT_AXIS, sc.qSwing, sc.qTwist);
            sc.qTwistDamped.identity().slerp(sc.qTwist, DELTOID_TWIST_FACTOR);

            rb.deltoidBone.quaternion
                .copy(sc.qGhExp)
                .multiply(sc.qSwing)
                .multiply(sc.qTwistDamped)
                .multiply(sg.humerusAlign.quaternion)
                .multiply(rb.restQuat);
        }
    }

    update(skipRootMatrixUpdate = false) {
        if (!this.visible || !this.isLoaded) return;
        if (!skipRootMatrixUpdate) {
            this.torso.rootGroup.updateMatrixWorld(true);
        }
        this.rigRoot.updateMatrixWorld(true);

        const { mTmp, pos, quat, scl, parentInv, rigRootInv } = this._updTmp;

        // 1. Synchronize every regional pack's pruned Blender Armature directly with ATLAS visual bones
        for (const pack of this.rigPacks) {
            if (pack.rigRootBone) {
                pack.rigRootBone.updateMatrixWorld(true);
                parentInv.copy(pack.rigRootBone.matrixWorld).invert();
            } else {
                parentInv.copy(this.rigRoot.matrixWorld).invert();
            }

            for (const rb of pack.rigBones) {
                const srcNode = rb.srcNode;
                if (!srcNode) continue;
                mTmp.multiplyMatrices(parentInv, srcNode.matrixWorld);
                mTmp.decompose(pos, quat, scl);

                rb.bone.position.copy(pos);
                rb.bone.quaternion.copy(quat).multiply(rb.restQuat);
                if (rb.allowScale) {
                    // Compensate for GLB_SCALE (28.0) already inside rigRoot/parentInv
                    rb.bone.scale.copy(scl).multiplyScalar(GLB_SCALE);
                } else {
                    rb.bone.scale.set(1, 1, 1);
                }

                if (rb.deltoidBone) {
                    rb.deltoidBone.position.copy(rb.bone.position);
                    rb.deltoidBone.quaternion.copy(rb.bone.quaternion);
                    rb.deltoidBone.scale.copy(rb.bone.scale);
                }
            }

            if (pack.deltoidRootBone) {
                this._updateDeltoidSwingTwistBones(pack, parentInv);
            }
        }
        this.rigRoot.updateMatrixWorld(true);

        // 1b. Update Real-Time GPU Bone & Joint-Capsule Collision Volumes in `rigRoot` meter space
        rigRootInv.copy(this.rigRoot.matrixWorld).invert();
        this._updateLiveSdfColliders(rigRootInv);

        // 2. Compute smooth Corrective Shape Key morphTargetInfluences per side
        const morphBySide = {
            left: this._computeSideMorphWeights('left'),
            right: this._computeSideMorphWeights('right')
        };
        morphBySide.midline = morphBySide.left;

        for (const m of this.muscles) {
            if (m.peeled || !m.mesh.visible) continue;
            const mw = morphBySide[m.side];
            const dict = m.dict;
            const inf = m.mesh.morphTargetInfluences;
            if (inf && dict) {
                const isArmLimb = (m.tmpl && (m.tmpl.region === 'arm' || m.tmpl.region === 'forearm'));
                if (isArmLimb) {
                    if (dict.SK_RestClean !== undefined)  inf[dict.SK_RestClean]  = mw.wArmRest;
                    if (dict.SK_Elbow120 !== undefined)   inf[dict.SK_Elbow120]   = mw.wArmFlex;
                    if (dict.SK_Pronate90 !== undefined)  inf[dict.SK_Pronate90]  = mw.wArmPron90;
                    if (dict.SK_Pronate160 !== undefined) inf[dict.SK_Pronate160] = mw.wArmPron160;
                } else {
                    if (dict.SK_RestClean !== undefined)  inf[dict.SK_RestClean]  = mw.wRestClean;
                    if (dict.SK_Abduct90 !== undefined)   inf[dict.SK_Abduct90]   = mw.wAb90;
                    if (dict.SK_Abduct140 !== undefined)  inf[dict.SK_Abduct140]  = mw.wAb140;
                    if (dict.SK_FlexInRot !== undefined)  inf[dict.SK_FlexInRot]  = mw.wFlexInRot;
                    if (dict.SK_Elbow120 !== undefined)   inf[dict.SK_Elbow120]   = mw.wElbow120;
                    if (dict.SK_Pronate90 !== undefined)  inf[dict.SK_Pronate90]  = mw.wPron90;
                    if (dict.SK_Pronate160 !== undefined) inf[dict.SK_Pronate160] = mw.wPron160;
                    if (dict.SK_Knee120 !== undefined)    inf[dict.SK_Knee120]    = mw.wKnee120;
                }
                if (dict.SK_Contract !== undefined) {
                    const key = m.tmpl?.key;
                    inf[dict.SK_Contract] = (key && mw.contractByKey && mw.contractByKey[key]) ? mw.contractByKey[key] : 0.0;
                }
                if (dict.SK_Lean !== undefined)      inf[dict.SK_Lean]      = mw.wLean;
                if (dict.SK_Muscular !== undefined)  inf[dict.SK_Muscular]  = mw.wMuscular;
                if (dict.SK_Female !== undefined)    inf[dict.SK_Female]    = mw.wFemale;
                if (dict.SK_Male !== undefined)      inf[dict.SK_Male]      = mw.wMale;
            }
        }
        this._boundsDirty = true;
    }

    ensureRaycastBounds() {
        if (!this._boundsDirty || !this.visible || !this.isLoaded) return;
        for (const m of this.muscles) {
            if (m.peeled || !m.mesh.visible) continue;
            if (typeof m.mesh.computeBoundingBox === 'function') {
                m.mesh.computeBoundingBox();
                m.mesh.computeBoundingSphere();
            }
        }
        this._boundsDirty = false;
    }

    setVisible(visible) {
        this.visible = Boolean(visible);
        this.muscleGroup.visible = this.visible;
        if (this.visible) {
            this.update();
        }
    }

    _syncMuscleMaterial(entry) {
        const isSel = (this.selectedMuscleId && entry.id === this.selectedMuscleId);
        const hasCustom = (entry.customOpacity !== null && entry.customOpacity !== undefined);
        if (!hasCustom) {
            entry.mesh.material = isSel ? this.selectedMaterial : this.baseMaterial;
            return;
        }
        if (!entry.customMat) {
            entry.customMat = this.baseMaterial.clone();
            this._installSdfCollisionShader(entry.customMat);
        }
        if (isSel) {
            entry.customMat.color.copy(this.selectedMaterial.color);
            entry.customMat.emissive.copy(this.selectedMaterial.emissive);
            entry.customMat.emissiveIntensity = this.selectedMaterial.emissiveIntensity;
        } else {
            entry.customMat.color.copy(this.baseMaterial.color);
            entry.customMat.emissive.copy(this.baseMaterial.emissive);
            entry.customMat.emissiveIntensity = this.baseMaterial.emissiveIntensity;
        }
        const op = clamp(entry.customOpacity, 0.10, 1.0);
        const isOpaque = op >= 0.99;
        entry.customMat.opacity = op;
        entry.customMat.transparent = !isOpaque;
        entry.customMat.depthWrite = isOpaque;
        entry.customMat.needsUpdate = true;
        entry.mesh.material = entry.customMat;
    }

    setOpacity(opacity) {
        this.opacity = clamp(opacity, 0.0, 1.0);
        if (this.opacity <= 0.005) {
            this.setVisible(false);
            return;
        }
        if (!this.visible) {
            this.setVisible(true);
        }
        const isOpaque = this.opacity >= 0.99;
        for (const mat of [this.baseMaterial, this.selectedMaterial]) {
            const prevTrans = mat.transparent;
            mat.opacity = this.opacity;
            mat.transparent = !isOpaque;
            mat.depthWrite = isOpaque;
            if (prevTrans !== mat.transparent) {
                mat.needsUpdate = true;
            }
        }
    }

    _updateLiveSdfColliders(rigInv) {
        const P = GLB_PIVOTS_M;
        const S = GLB_SCALE;
        const uA = this._sdfUniforms.uColA.value;
        const uB = this._sdfUniforms.uColB.value;
        const { vTmp, a, b } = this._sdfTmp;
        const isFem = this.torso.currentGender === 'female';
        const rBone = isFem ? 0.90 : 1.0;

        const mapPt = (node, restM, pivM, outVec3) => {
            if (!node) {
                outVec3.set(restM[0], restM[1], restM[2]);
                return;
            }
            vTmp.set(
                (restM[0] - pivM[0]) * S,
                (restM[1] - pivM[1]) * S,
                (restM[2] - pivM[2]) * S
            );
            node.localToWorld(vTmp).applyMatrix4(rigInv);
            outVec3.copy(vTmp);
        };

        const mapAlignedLocal = (node, lxM, lyM, lzM, outVec3) => {
            if (!node) {
                outVec3.set(lxM, lyM, lzM);
                return;
            }
            vTmp.set(lxM * S, lyM * S, lzM * S);
            node.localToWorld(vTmp).applyMatrix4(rigInv);
            outVec3.copy(vTmp);
        };

        for (let si = 0; si < 2; si++) {
            const side = si === 0 ? 'left' : 'right';
            const sign = si === 0 ? 1 : -1;
            const sg = this.torso.shoulderGirdle[side];
            const ll = this.torso.lowerLimbs?.[side];
            const bi = si * 10;
            const pClav = [sign * P.claviclePivotX, P.claviclePivotY, P.claviclePivotZ];
            const pSh   = [sign * P.shoulderPivotX, P.shoulderPivotY, P.shoulderPivotZ];
            const pThor = P.thoraxOrigin;

            // 0: Glenohumeral Joint Capsule + Humeral Head (centered in aligned Humerus head space)
            mapAlignedLocal(sg?.humerusAlign, 0.0, 0.002, -0.003, a);
            mapAlignedLocal(sg?.humerusAlign, 0.0, -0.011, -0.003, b);
            uA[bi + 0].set(a.x, a.y, a.z, 0.0232 * (isFem ? 0.95 : 1.0));
            uB[bi + 0].set(b.x, b.y, b.z, 0.0232);

            // 1: Coracoid + Coraco-acromial & AC Ligament Bridge (unaligned Scapula local space)
            mapPt(sg?.scapulaMesh, [sign * 0.136, 1.398, -0.004], pSh, a);
            mapPt(sg?.scapulaMesh, [sign * 0.153, 1.413, -0.032], pSh, b);
            uA[bi + 1].set(a.x, a.y, a.z, 0.0130);
            uB[bi + 1].set(b.x, b.y, b.z, 0.0130);

            // 2: Lateral Clavicle Shaft (unaligned Clavicle local space)
            mapPt(sg?.clavicleScaleGroup, [sign * 0.095, 1.395, 0.006], pClav, a);
            mapPt(sg?.clavicleScaleGroup, [sign * 0.152, 1.404, -0.018], pClav, b);
            uA[bi + 2].set(a.x, a.y, a.z, 0.0100);
            uB[bi + 2].set(b.x, b.y, b.z, 0.0100);

            // 3: Humerus Shaft (aligned -Y down humerus centerline)
            mapAlignedLocal(sg?.humerusAlign, 0.0, -0.050, 0.0, a);
            mapAlignedLocal(sg?.humerusAlign, 0.0, -0.275, 0.0, b);
            uA[bi + 3].set(a.x, a.y, a.z, 0.0112 * rBone);
            uB[bi + 3].set(b.x, b.y, b.z, 0.0112 * rBone);

            // 4: Forearm Ulna+Radius + Olecranon Core (aligned forearm olecranon -> hand)
            mapAlignedLocal(sg?.forearmAlign, -sign * 0.008, 0.010, -0.008, a);
            mapAlignedLocal(sg?.handAlign, 0.0, 0.022, 0.0, b);
            uA[bi + 4].set(a.x, a.y, a.z, 0.0116 * rBone);
            uB[bi + 4].set(b.x, b.y, b.z, 0.0116 * rBone);

            // 5: Ribcage Thoracic Wall Dome (unaligned Ribcage local space)
            mapPt(this.torso.ribcageGroup, [sign * 0.074, 1.315, -0.008], pThor, a);
            mapPt(this.torso.ribcageGroup, [sign * 0.084, 1.155, -0.004], pThor, b);
            uA[bi + 5].set(a.x, a.y, a.z, 0.052 * (isFem ? 0.90 : 1.0));
            uB[bi + 5].set(b.x, b.y, b.z, 0.052);

            // 6: Distal Femoral Condyle & Trochlear / Patellar Pulley (gentle anti-penetration floor in deep flexion)
            const kneeDeg = ll?.kneeJoint ? ll.kneeJoint.rotation.x * (180 / Math.PI) : 0;
            const wKnee = THREE.MathUtils.smoothstep(kneeDeg, 25, 145);
            mapAlignedLocal(ll?.femurAlign, sign * -0.022, -0.426, 0.004, a);
            mapAlignedLocal(ll?.femurAlign, sign * 0.022, -0.426, 0.004, b);
            const rTroch = 0.0225 * (isFem ? 0.93 : 1.02) * (0.80 + 0.20 * wKnee);
            uA[bi + 6].set(a.x, a.y, a.z, rTroch);
            uB[bi + 6].set(b.x, b.y, b.z, rTroch);

            // 7: Femur Shaft
            mapAlignedLocal(ll?.femurAlign, 0.0, -0.065, 0.0, a);
            mapAlignedLocal(ll?.femurAlign, 0.0, -0.395, 0.0, b);
            const rFemShaft = 0.0155 * (isFem ? 0.92 : 1.04);
            uA[bi + 7].set(a.x, a.y, a.z, rFemShaft);
            uB[bi + 7].set(b.x, b.y, b.z, rFemShaft);

            // 8: Tibia Anterior Crest & Shaft
            mapAlignedLocal(ll?.tibiaAlign, -sign * 0.004, -0.032, 0.006, a);
            mapAlignedLocal(ll?.tibiaAlign, -sign * 0.004, -0.338, 0.002, b);
            const rTib = 0.0138 * (isFem ? 0.92 : 1.05);
            uA[bi + 8].set(a.x, a.y, a.z, rTib);
            uB[bi + 8].set(b.x, b.y, b.z, rTib);

            // 9: Fibula Shaft & Lateral Malleolus
            mapAlignedLocal(ll?.tibiaAlign, sign * 0.018, -0.045, -0.011, a);
            mapAlignedLocal(ll?.tibiaAlign, sign * 0.019, -0.348, -0.009, b);
            const rFib = 0.0095 * (isFem ? 0.92 : 1.06);
            uA[bi + 9].set(a.x, a.y, a.z, rFib);
            uB[bi + 9].set(b.x, b.y, b.z, rFib);
        }
    }

    setMuscleBulk(bulk) {
        this.muscleBulk = clamp(Number(bulk) || 0, -1.0, 1.0);
        this.update();
    }

    getMuscleBulk() {
        return this.muscleBulk;
    }

    setMuscleOpacity(muscleId, opacity) {
        const entry = this.muscleById.get(muscleId);
        if (!entry) return;
        const clamped = clamp(opacity, 0.10, 1.0);
        entry.customOpacity = (clamped >= 0.99 && this.opacity >= 0.99) ? null : clamped;
        entry.mesh.userData.partOpacity = clamped;
        this._syncMuscleMaterial(entry);
    }

    getMuscleOpacity(muscleId) {
        const entry = this.muscleById.get(muscleId);
        if (!entry) return this.opacity;
        return (entry.customOpacity !== null && entry.customOpacity !== undefined)
            ? entry.customOpacity
            : this.opacity;
    }

    showMuscle(muscleId) {
        const entry = this.muscleById.get(muscleId);
        if (!entry) return;
        entry.peeled = false;
        entry.mesh.visible = true;
        this.update();
    }

    selectMuscleById(muscleId = null) {
        this.selectedMuscleId = muscleId;
        for (const m of this.muscles) {
            this._syncMuscleMaterial(m);
        }
    }

    peelMuscle(muscleId) {
        const entry = this.muscleById.get(muscleId);
        if (!entry || entry.peeled) return null;
        entry.peeled = true;
        entry.mesh.visible = false;
        this.peeledHistory.push(muscleId);
        if (this.selectedMuscleId === muscleId) {
            this.selectMuscleById(null);
        }
        return entry.name;
    }

    undoPeel() {
        while (this.peeledHistory.length > 0) {
            const id = this.peeledHistory.pop();
            const entry = this.muscleById.get(id);
            if (entry && entry.peeled) {
                entry.peeled = false;
                entry.mesh.visible = true;
                this.update();
                return entry.name;
            }
        }
        return null;
    }

    restoreAll() {
        this.peeledHistory = [];
        for (const m of this.muscles) {
            m.peeled = false;
            m.mesh.visible = true;
            m.customOpacity = null;
            m.mesh.userData.partOpacity = undefined;
            this._syncMuscleMaterial(m);
        }
        this.selectMuscleById(null);
        this.update();
    }

    peelSuperficial() {
        for (const m of this.muscles) {
            if (m.tmpl.layer === 'superficial' && !m.peeled) {
                m.peeled = true;
                m.mesh.visible = false;
                this.peeledHistory.push(m.id);
            }
        }
        this.selectMuscleById(null);
    }

    getStats() {
        const total = this.muscles.length;
        const peeled = this.muscles.filter(m => m.peeled).length;
        return { total, peeled, remaining: total - peeled };
    }
}
