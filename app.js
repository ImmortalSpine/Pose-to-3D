/**
 * AnatoPose 3D - Main Application Controller (Upper Limb & Shoulder Girdle Edition)
 */

import * as THREE from 'three';
import { OrbitControls } from 'three/addons/controls/OrbitControls.js';
import { AnatomicalTorso } from './anatomy.js?v=37.0';
import { TorsoPoseEstimator } from './poseDetector.js?v=9.3';
import { getAnatomyInfo, preloadAnatomyInfo } from './anatomyInfoLoader.js?v=1.0';

class App {
    constructor() {
        window.__anatopose = this;
        this.canvas = document.getElementById('canvas3d');
        this.viewportArea = document.getElementById('viewportArea');
        this.referenceImage = document.getElementById('referenceImage');
        this.emptyPlaceholder = document.getElementById('emptyPlaceholder');
        this.landmarkCanvas = document.getElementById('landmarkOverlayCanvas');
        this.btnToggle2D = document.getElementById('btnToggle2DLandmarks');
        this.statusText = document.getElementById('statusText');
        this.statusPill = document.getElementById('statusPill');
        this.atlasOverlay = document.getElementById('atlasLoadingOverlay');
        this.atlasStatusLabel = document.getElementById('atlasStatusLabel');
        this._atlasLoaderToken = 0;
        this._atlasShowTime = 0;
        this.canvasTheme = 'warm';
        this._toastTimer = null;
        this._toastUndoHandler = null;

        this.show2DLandmarks = true;
        this.lastLandmarks2D = null;
        this.originalImageElement = null;

        // 性別形態控制 ('auto' | 'female' | 'male')
        this.genderMode = 'auto';
        this.currentGender = 'female';

        // 單一部位檢視狀態 (點擊骨骼、肌肉或結締組織開啟檢視浮窗含 Hide / Fade)
        this.hiddenPartsHistory = [];
        this.selectedPart = null;
        this.partFadeOpen = false;
        this.infoDrawerOpen = false;
        this._infoRequestSeq = 0;

        // 人體面向狀態 ('front' | 'back' | 'over_shoulder')
        this.currentStance = 'front';

        // 當前姿態狀態 (含骨盆、脊椎、胸廓、左右肱骨、前臂雙骨與下肢骨骼)
        this.currentPose = {
            pelvisRoll: 0,
            pelvisPitch: 0,
            pelvisYaw: 0,
            thoracicPitch: 0,
            thoracicYaw: 0,
            thoracicRoll: 0,
            lumbarPitch: 0,
            lumbarRoll: 0,
            lumbarYaw: 0,
            cervicalPitch: 0,
            cervicalYaw: 0,
            // 藝用解剖頭部姿態與頭身比例 (Head Pose & Proportions)
            headPitch: 0,
            headYaw: 0,
            headRoll: 0,
            headToBodyRatio: 7.1,
            skullScale: 1.15,
            leftArmPitch: 0,
            leftArmRoll: 0.12,
            leftArmYaw: 0,
            leftElbowFlex: 0.15,
            leftForearmTwist: 1.48, // 生理休息位半旋前 (85°)，掌心對準大腿
            leftHandGesture: 'auto',
            leftHandAngles: null,
            rightArmPitch: 0,
            rightArmRoll: -0.12,
            rightArmYaw: 0,
            rightElbowFlex: 0.15,
            rightForearmTwist: 1.48, // 生理休息位半旋前 (85°)，掌心對準大腿
            rightHandGesture: 'auto',
            rightHandAngles: null,
            // 下肢骨骼系統姿態
            leftHipPitch: 0,
            leftHipRoll: 0.08,
            leftHipYaw: 0,
            leftKneeFlex: 0.08,
            leftAnklePitch: -0.04,
            leftAnkleYaw: 0.12,
            leftAnkleRoll: 0,
            rightHipPitch: 0,
            rightHipRoll: -0.08,
            rightHipYaw: 0,
            rightKneeFlex: 0.08,
            rightAnklePitch: -0.04,
            rightAnkleYaw: -0.12,
            rightAnkleRoll: 0
        };
        this.aiPoseBackup = { ...this.currentPose };
        this._poseRafId = null;
        this._initialLoadToken = this._showAtlasLoader('Loading 3D anatomical models...');

        try {
            this._initThree();
        } catch (err) {
            console.error('[ATLAS] Failed to initialize WebGL:', err);
            if (this.atlasStatusLabel) {
                this.atlasStatusLabel.textContent = 'WebGL unavailable — please restart browser or enable hardware acceleration';
            }
            return;
        }

        this._initAnatomy();
        this._initPoseEstimator();
        this._initUI();

        window.addEventListener('resize', () => this._onResize());
        
        const resizeObserver = new ResizeObserver(() => this._onResize());
        resizeObserver.observe(this.viewportArea);

        this._animate();
    }

    _initThree() {
        this.scene = new THREE.Scene();

        const width = Math.max(this.viewportArea.clientWidth, 300);
        const height = Math.max(this.viewportArea.clientHeight, 300);
        const aspect = width / height;
        this.camera = new THREE.PerspectiveCamera(38, aspect, 0.1, 1000);

        const targetY = 2.0;
        const initialDist = this._calculateIdealCameraDistance();
        this.camera.position.set(0, targetY, initialDist);

        this.renderer = new THREE.WebGLRenderer({
            canvas: this.canvas,
            antialias: true,
            alpha: true
        });
        this.renderer.setSize(width, height);
        this.renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
        this.renderer.shadowMap.enabled = true;
        this.renderer.shadowMap.type = THREE.PCFSoftShadowMap;

        this.controls = new OrbitControls(this.camera, this.renderer.domElement);
        this.controls.enableDamping = true;
        this.controls.dampingFactor = 0.05;
        this.controls.target.set(0, targetY, 0); // 居中聚焦在全人體骨骼中心 (腰椎與骨盆上方)
        this.controls.maxDistance = 350;         // 允許大幅度縮小以綜覽全景與地面
        this.controls.minDistance = 3;           // 允許大幅度放大以觀察手掌、頭骨與脊椎骨節特寫
        this.controls.enableZoom = true;
        this.controls.zoomSpeed = 1.0;

        this.ambientLight = new THREE.AmbientLight(0xffffff, 0.62);
        this.scene.add(this.ambientLight);

        // 主光
        this.keyLight = new THREE.DirectionalLight(0xfff5ea, 1.38);
        this.keyLight.position.set(16, 25, 22);
        this.keyLight.castShadow = true;
        this.keyLight.shadow.mapSize.width = 2048;
        this.keyLight.shadow.mapSize.height = 2048;
        this.keyLight.shadow.camera.left = -36;
        this.keyLight.shadow.camera.right = 36;
        this.keyLight.shadow.camera.top = 36;
        this.keyLight.shadow.camera.bottom = -36;
        this.keyLight.shadow.camera.near = 1;
        this.keyLight.shadow.camera.far = 120;
        this.keyLight.shadow.bias = -0.0005;
        this.scene.add(this.keyLight);

        // 輪廓光 (背光強調肩胛岡與棘突)
        this.rimLight = new THREE.DirectionalLight(0x88a2c8, 0.90);
        this.rimLight.position.set(-16, 18, -16);
        this.scene.add(this.rimLight);

        // 輔光
        this.fillLight = new THREE.DirectionalLight(0xffffff, 0.28);
        this.fillLight.position.set(0, -10, 15);
        this.scene.add(this.fillLight);

        // 1. 地面陰影接收面 (位置設定於腳掌接地基準面 Y = -25.5)
        const groundGeo = new THREE.PlaneGeometry(160, 160);
        this.groundMat = new THREE.ShadowMaterial({ opacity: 0.11 });
        this.groundMesh = new THREE.Mesh(groundGeo, this.groundMat);
        this.groundMesh.rotation.x = -Math.PI / 2;
        this.groundMesh.position.y = -25.5;
        this.groundMesh.receiveShadow = true;
        this.scene.add(this.groundMesh);

        // 2. 藝用美學地面空間網格 (Floor Spatial Grid)
        this.floorGrid = null;
        this._rebuildFloorGrid(false);
    }

    _rebuildFloorGrid(isDark) {
        const wasVisible = this.floorGrid
            ? this.floorGrid.visible
            : (document.getElementById('toggleFloorGrid')?.checked ?? true);
        if (this.floorGrid) {
            this.scene.remove(this.floorGrid);
            this.floorGrid.geometry?.dispose();
            if (Array.isArray(this.floorGrid.material)) {
                this.floorGrid.material.forEach((m) => m.dispose());
            } else {
                this.floorGrid.material?.dispose();
            }
            this.floorGrid = null;
        }
        const cCenter = isDark ? 0x5a6880 : 0xbab2a6;
        const cGrid = isDark ? 0x252a35 : 0xdcd6cc;
        this.floorGrid = new THREE.GridHelper(80, 40, cCenter, cGrid);
        this.floorGrid.position.y = -25.5;
        this.floorGrid.material.opacity = isDark ? 0.40 : 0.55;
        this.floorGrid.material.transparent = true;
        this.floorGrid.visible = wasVisible;
        this.scene.add(this.floorGrid);
    }

    _setCanvasTheme(mode) {
        const isDark = mode === 'dark';
        this.canvasTheme = isDark ? 'dark' : 'warm';
        const viewportPanel = document.getElementById('viewportPanel');
        const btnTheme = document.getElementById('btnToggleCanvasTheme');
        const iconMoon = document.getElementById('iconThemeMoon');
        const iconSun = document.getElementById('iconThemeSun');

        viewportPanel?.classList.toggle('canvas-dark', isDark);
        btnTheme?.setAttribute('aria-pressed', String(isDark));
        if (iconMoon) iconMoon.style.display = isDark ? 'none' : 'block';
        if (iconSun) iconSun.style.display = isDark ? 'block' : 'none';
        if (btnTheme) {
            btnTheme.title = isDark
                ? 'Switch to Warm Studio backdrop'
                : 'Switch to Dark Charcoal backdrop';
        }

        if (this.ambientLight) this.ambientLight.intensity = isDark ? 0.70 : 0.62;
        if (this.keyLight) this.keyLight.intensity = isDark ? 1.30 : 1.38;
        if (this.rimLight) {
            this.rimLight.color.setHex(isDark ? 0x90b0e0 : 0x88a2c8);
            this.rimLight.intensity = isDark ? 0.85 : 0.90;
        }
        if (this.fillLight) this.fillLight.intensity = isDark ? 0.35 : 0.28;
        if (this.groundMat) this.groundMat.opacity = isDark ? 0.30 : 0.11;

        this._rebuildFloorGrid(isDark);
    }

    _initAnatomy() {
        const ready = { skeleton: false, muscles: false, connective: false };
        let finalized = false;
        const finishInitialLoad = () => {
            if (finalized) return;
            finalized = true;
            clearTimeout(fallbackTimer);
            this._finishAtlasLoader(this._initialLoadToken);
            preloadAnatomyInfo();
        };
        const checkAllReady = () => {
            if (ready.skeleton && ready.muscles && ready.connective) {
                finishInitialLoad();
            } else if (ready.skeleton) {
                this._setAtlasLoaderStatus(this._initialLoadToken, 'Loading muscle & connective layers...');
            }
        };
        const fallbackTimer = setTimeout(finishInitialLoad, 15000);

        this.anatomicalTorso = new AnatomicalTorso(() => {
            ready.skeleton = true;
            this._fitCameraToSkeleton('front');
            checkAllReady();
        });
        this.anatomicalTorso.readyPromise?.catch(() => {
            ready.skeleton = true;
            checkAllReady();
        });

        const ms = this.anatomicalTorso.muscleSystem;
        if (ms) {
            ms.onLoaded(() => {
                ready.muscles = true;
                this._updateMuscleCounterUI();
                checkAllReady();
            });
            ms.readyPromise?.catch(() => {
                ready.muscles = true;
                checkAllReady();
            });
        } else {
            ready.muscles = true;
        }

        const cs = this.anatomicalTorso.connectiveSystem;
        if (cs) {
            cs.onLoaded(() => {
                ready.connective = true;
                this._updateConnectiveCounterUI();
                checkAllReady();
            });
            cs.readyPromise?.catch(() => {
                ready.connective = true;
                checkAllReady();
            });
        } else {
            ready.connective = true;
        }

        checkAllReady();
        this.scene.add(this.anatomicalTorso.rootGroup);
        this._initBonePicker();
    }

    /**
     * 初始化 3D 部位滑鼠點擊射線檢測 (骨骼 / 肌肉 / 結締組織統一浮動檢視卡片)
     */
    _initBonePicker() {
        this.raycaster = new THREE.Raycaster();
        this.pointerNDC = new THREE.Vector2();
        this.partCard = document.getElementById('partInspectorCard');
        this.partCardTitle = document.getElementById('partCardTitle');
        this.partCardMeta = document.getElementById('partCardMeta');
        this.btnPartInfo = document.getElementById('btnPartInfo');
        this.btnPartCardClose = document.getElementById('btnPartCardClose');
        this.btnPartHide = document.getElementById('btnPartHide');
        this.btnPartFade = document.getElementById('btnPartFade');
        this.partFadeRow = document.getElementById('partFadeRow');
        this.sliderPartOpacity = document.getElementById('sliderPartOpacity');
        this.valPartOpacity = document.getElementById('valPartOpacity');
        this.btnPartOpacityReset = document.getElementById('btnPartOpacityReset');
        this.infoDrawer = document.getElementById('anatomyInfoDrawer');
        this.btnCloseInfoDrawer = document.getElementById('btnCloseInfoDrawer');
        this.infoDrawerTitle = document.getElementById('infoDrawerTitle');
        this.infoDrawerLatin = document.getElementById('infoDrawerLatin');
        this.infoDrawerBadges = document.getElementById('infoDrawerBadges');
        this.infoDrawerBody = document.getElementById('infoDrawerBody');
        this.infoDrawerWikiLink = document.getElementById('infoDrawerWikiLink');
        this.selectedBoneAnchorLocal = null;
        this.selectedBoneMesh = null;
        this.partCardUserPos = null;

        if (this.infoDrawer) {
            for (const evt of ['pointerdown', 'click', 'wheel', 'touchstart', 'touchmove']) {
                this.infoDrawer.addEventListener(evt, (e) => e.stopPropagation(), { passive: true });
            }
        }

        this.btnPartInfo?.addEventListener('click', () => {
            if (!this.selectedPart) return;
            if (this.infoDrawerOpen) {
                this._closeInfoDrawer();
            } else {
                this._openInfoDrawer(this.selectedPart);
            }
        });

        this.btnCloseInfoDrawer?.addEventListener('click', () => {
            this._closeInfoDrawer();
        });

        if (this.partCard) {
            for (const evt of ['pointerdown', 'click', 'wheel']) {
                this.partCard.addEventListener(evt, (e) => e.stopPropagation());
            }

            const dragHandle = this.partCard.querySelector('.part-card-header');
            dragHandle?.addEventListener('pointerdown', (e) => {
                if (e.button !== 0 || e.target.closest('button, input')) return;
                e.preventDefault();
                const startX = e.clientX;
                const startY = e.clientY;
                const initLeft = parseFloat(this.partCard.style.left) || this.partCard.offsetLeft || 0;
                const initTop = parseFloat(this.partCard.style.top) || this.partCard.offsetTop || 0;
                this.partCard.classList.add('dragging');

                const onUp = () => {
                    this.partCard.classList.remove('dragging');
                    window.removeEventListener('pointermove', onMove, true);
                    window.removeEventListener('pointerup', onUp, true);
                    window.removeEventListener('pointercancel', onUp, true);
                    window.removeEventListener('mouseup', onUp, true);
                };

                const onMove = (ev) => {
                    if (ev.buttons === 0) {
                        onUp();
                        return;
                    }
                    const width = this.viewportArea.clientWidth;
                    const height = this.viewportArea.clientHeight;
                    const cardW = this.partCard.offsetWidth || 225;
                    const cardH = this.partCard.offsetHeight || 88;
                    const nextLeft = Math.max(8, Math.min(width - cardW - 8, initLeft + (ev.clientX - startX)));
                    const nextTop = Math.max(8, Math.min(height - cardH - 8, initTop + (ev.clientY - startY)));
                    this.partCardUserPos = { left: nextLeft, top: nextTop };
                    this.partCard.style.left = `${nextLeft}px`;
                    this.partCard.style.top = `${nextTop}px`;
                };

                window.addEventListener('pointermove', onMove, true);
                window.addEventListener('pointerup', onUp, true);
                window.addEventListener('pointercancel', onUp, true);
                window.addEventListener('mouseup', onUp, true);
            });
        }

        this.btnPartCardClose?.addEventListener('click', () => {
            this._clearPartSelection();
        });

        this.btnPartHide?.addEventListener('click', () => {
            if (this.selectedPart) {
                this._hidePart(this.selectedPart);
            }
        });

        this.btnPartFade?.addEventListener('click', () => {
            this.partFadeOpen = !this.partFadeOpen;
            this._syncPartFadeRowUI();
            this._updateBoneTooltipPosition();
        });

        this.sliderPartOpacity?.addEventListener('input', (e) => {
            if (!this.selectedPart) return;
            const pct = parseInt(e.target.value, 10);
            if (this.valPartOpacity) this.valPartOpacity.textContent = `${pct}%`;
            this._syncRangeVisual(e.target);
            this._setPartOpacity(this.selectedPart, pct / 100);
        });

        this.btnPartOpacityReset?.addEventListener('click', () => {
            if (!this.selectedPart) return;
            this._setPartOpacity(this.selectedPart, 1.0);
            if (this.sliderPartOpacity) {
                this.sliderPartOpacity.value = '100';
                this._syncRangeVisual(this.sliderPartOpacity);
            }
            if (this.valPartOpacity) this.valPartOpacity.textContent = '100%';
        });

        let downX = 0;
        let downY = 0;

        this.canvas.addEventListener('pointerdown', (e) => {
            if (e.button !== 0) return;
            downX = e.clientX;
            downY = e.clientY;
        });

        this.canvas.addEventListener('pointerup', (e) => {
            if (e.button !== 0) return;
            // 區分單純點擊與拖曳旋轉視角 (移動小於 5px 視為點擊)
            const moveDist = Math.hypot(e.clientX - downX, e.clientY - downY);
            if (moveDist > 5) return;

            const rect = this.canvas.getBoundingClientRect();
            if (rect.width === 0 || rect.height === 0) return;

            this.pointerNDC.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
            this.pointerNDC.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;

            this.anatomicalTorso.muscleSystem?.ensureRaycastBounds();
            this.anatomicalTorso.connectiveSystem?.ensureRaycastBounds();
            this.raycaster.setFromCamera(this.pointerNDC, this.camera);
            const hits = this.raycaster.intersectObject(this.anatomicalTorso.rootGroup, true);

            let pickedHit = null;
            for (const hit of hits) {
                if (!hit.object || !hit.object.isMesh) continue;
                if (hit.object.userData.isCavityHole) continue;
                let vis = true;
                let curr = hit.object;
                while (curr) {
                    if (curr.visible === false) {
                        vis = false;
                        break;
                    }
                    curr = curr.parent;
                }
                const ud = hit.object.userData;
                if (vis && (ud.muscleId || ud.connectiveId || ud.boneName)) {
                    pickedHit = hit;
                    break;
                }
            }

            if (!pickedHit) {
                this._clearPartSelection();
                return;
            }

            const part = this._describeHitPart(pickedHit.object);
            if (!part) {
                this._clearPartSelection();
                return;
            }

            this._selectPart(part, pickedHit.object, pickedHit.point);
        });
    }

    _describeHitPart(mesh) {
        const ud = mesh?.userData || {};
        if (ud.muscleId) {
            const layerLabel = ud.muscleLayer === 'deep' ? 'Deep' : 'Superficial';
            return {
                kind: 'muscle',
                id: ud.muscleId,
                key: ud.muscleKey || null,
                side: ud.muscleSide || null,
                region: ud.muscleRegion || null,
                layer: ud.muscleLayer || null,
                name: ud.muscleName || ud.muscleId,
                meta: `Muscle · ${layerLabel}`
            };
        }
        if (ud.connectiveId) {
            return {
                kind: 'connective',
                id: ud.connectiveId,
                key: ud.connectiveKey || null,
                side: ud.connectiveSide || null,
                meshBases: Array.isArray(ud.connectiveMeshBases) ? ud.connectiveMeshBases : [],
                name: ud.connectiveName || ud.connectiveId,
                meta: ud.connectiveCategory || 'Connective Tissue'
            };
        }
        if (ud.boneName) {
            return {
                kind: 'bone',
                id: ud.boneName,
                key: ud.boneKey || null,
                name: ud.boneName,
                meta: 'Bone'
            };
        }
        return null;
    }

    _selectPart(part, hitMesh, hitPoint) {
        const ms = this.anatomicalTorso.muscleSystem;
        const cs = this.anatomicalTorso.connectiveSystem;

        this.anatomicalTorso.selectBoneByName(part.kind === 'bone' ? part.id : null);
        ms?.selectMuscleById(part.kind === 'muscle' ? part.id : null);
        cs?.selectById(part.kind === 'connective' ? part.id : null);

        this.selectedPart = part;
        this.selectedBoneMesh = hitMesh;
        this.selectedBoneAnchorLocal = hitMesh.worldToLocal(hitPoint.clone());
        this.partFadeOpen = false;
        this.partCardUserPos = null;

        if (this.partCardTitle) this.partCardTitle.textContent = String(part.name || '').replace(/\s*\((Left|Right)\)\s*$/i, '');
        if (this.partCardMeta) this.partCardMeta.textContent = part.meta;

        const pct = Math.round(this._getPartOpacity(part) * 100);
        if (this.sliderPartOpacity) {
            this.sliderPartOpacity.value = String(pct);
            this._syncRangeVisual(this.sliderPartOpacity);
        }
        if (this.valPartOpacity) this.valPartOpacity.textContent = `${pct}%`;

        this._syncPartFadeRowUI();
        this._syncPartInfoBtnUI();
        if (this.infoDrawerOpen) {
            this._loadAndRenderPartInfo(part);
        }
        if (this.partCard) {
            this.partCard.style.display = 'block';
            this._updateBoneTooltipPosition();
        }
    }

    _clearPartSelection() {
        this.anatomicalTorso?.selectBoneByName(null);
        this.anatomicalTorso?.muscleSystem?.selectMuscleById(null);
        this.anatomicalTorso?.connectiveSystem?.selectById(null);
        this.selectedPart = null;
        this.selectedBoneMesh = null;
        this.selectedBoneAnchorLocal = null;
        this.partFadeOpen = false;
        this.partCardUserPos = null;
        this._syncPartFadeRowUI();
        this._closeInfoDrawer();
        if (this.partCard) {
            this.partCard.style.display = 'none';
        }
    }

    _syncPartInfoBtnUI() {
        if (!this.btnPartInfo) return;
        this.btnPartInfo.classList.toggle('active', this.infoDrawerOpen);
        this.btnPartInfo.setAttribute('aria-expanded', this.infoDrawerOpen ? 'true' : 'false');
    }

    _openInfoDrawer(part) {
        if (!part || !this.infoDrawer) return;
        this.infoDrawerOpen = true;
        this.infoDrawer.classList.add('is-open');
        this.infoDrawer.setAttribute('aria-hidden', 'false');
        this._syncPartInfoBtnUI();
        this._loadAndRenderPartInfo(part);
        this._updateBoneTooltipPosition();
    }

    _closeInfoDrawer() {
        this._infoRequestSeq += 1;
        this.infoDrawerOpen = false;
        if (this.infoDrawer) {
            this.infoDrawer.classList.remove('is-open');
            this.infoDrawer.setAttribute('aria-hidden', 'true');
        }
        this._syncPartInfoBtnUI();
        this._updateBoneTooltipPosition();
    }

    async _loadAndRenderPartInfo(part) {
        if (!part || !this.infoDrawerBody) return;
        const seq = ++this._infoRequestSeq;

        const cleanTitle = String(part.name || '').replace(/\s*\((Left|Right)\)\s*$/i, '') || 'Anatomical Structure';
        if (this.infoDrawerTitle) this.infoDrawerTitle.textContent = cleanTitle;
        if (this.infoDrawerLatin) this.infoDrawerLatin.textContent = '';
        if (this.infoDrawerBadges) this.infoDrawerBadges.replaceChildren();
        if (this.infoDrawerWikiLink) this.infoDrawerWikiLink.style.display = 'none';

        const loadingEl = document.createElement('div');
        loadingEl.className = 'info-drawer-state';
        loadingEl.textContent = 'Loading anatomical reference...';
        this.infoDrawerBody.replaceChildren(loadingEl);

        try {
            const info = await getAnatomyInfo(part);
            if (seq !== this._infoRequestSeq || !this.infoDrawerOpen) return;
            if (!info) {
                const emptyEl = document.createElement('div');
                emptyEl.className = 'info-drawer-state';
                emptyEl.textContent = 'No anatomical details available for this structure.';
                this.infoDrawerBody.replaceChildren(emptyEl);
                return;
            }

            if (this.infoDrawerTitle) this.infoDrawerTitle.textContent = info.displayName;
            if (this.infoDrawerLatin) this.infoDrawerLatin.textContent = info.entry?.latin || '';

            if (this.infoDrawerBadges) {
                const badges = [];
                const kindBadge = document.createElement('span');
                kindBadge.className = 'info-kind-badge';
                const dot = document.createElement('span');
                dot.className = `info-kind-dot is-${info.kind}`;
                const kindText = document.createElement('span');
                if (info.kind === 'muscle') {
                    kindText.textContent = info.meta || 'Muscle';
                } else if (info.kind === 'connective') {
                    kindText.textContent = info.entry?.classification || info.meta || 'Connective Tissue';
                } else {
                    kindText.textContent = info.entry?.boneType || info.meta || 'Bone';
                }
                kindBadge.append(dot, kindText);
                badges.push(kindBadge);

                if (info.side) {
                    const sideBadge = document.createElement('span');
                    sideBadge.className = 'info-side-badge';
                    sideBadge.textContent = `${info.side} Side`;
                    badges.push(sideBadge);
                }
                this.infoDrawerBadges.replaceChildren(...badges);
            }

            const entry = info.entry;
            if (!entry) {
                const missingEl = document.createElement('div');
                missingEl.className = 'info-drawer-state';
                missingEl.textContent = 'Detailed reference entry was not found for this structure.';
                this.infoDrawerBody.replaceChildren(missingEl);
                return;
            }

            const fragment = document.createDocumentFragment();

            if (entry.region) {
                const regionSec = document.createElement('div');
                regionSec.className = 'info-section';
                const regionLbl = document.createElement('div');
                regionLbl.className = 'info-section-label';
                regionLbl.textContent = 'Anatomical Region';
                const regionVal = document.createElement('div');
                regionVal.className = 'info-summary';
                regionVal.textContent = entry.region;
                regionSec.append(regionLbl, regionVal);
                fragment.appendChild(regionSec);
            }

            if (entry.summary) {
                const sumSec = document.createElement('div');
                sumSec.className = 'info-section';
                const sumLbl = document.createElement('div');
                sumLbl.className = 'info-section-label';
                sumLbl.textContent = 'Overview';
                const sumVal = document.createElement('p');
                sumVal.className = 'info-summary';
                sumVal.textContent = entry.summary;
                sumSec.append(sumLbl, sumVal);
                fragment.appendChild(sumSec);
            }

            let facts = [];
            if (info.kind === 'muscle') {
                facts = [
                    ['Origin', entry.origin],
                    ['Insertion', entry.insertion],
                    ['Action', entry.action],
                    ['Innervation', entry.innervation],
                    ['Blood Supply', entry.bloodSupply]
                ];
            } else if (info.kind === 'connective') {
                facts = [
                    ['Attachments', entry.attachments],
                    ['Joints Stabilized', entry.stabilizes],
                    ['Biomechanical Function', entry.function],
                    ['Innervation', entry.innervation],
                    ['Blood Supply', entry.bloodSupply]
                ];
            } else {
                facts = [
                    ['Articulations', entry.articulations],
                    ['Key Landmarks', entry.landmarks],
                    ['Muscle & Ligament Attachments', entry.attachments],
                    ['Function', entry.function],
                    ['Blood Supply', entry.bloodSupply]
                ];
            }

            const validFacts = facts.filter(([, val]) => Boolean(val));
            if (validFacts.length > 0) {
                const factsSec = document.createElement('div');
                factsSec.className = 'info-section';
                const factsLbl = document.createElement('div');
                factsLbl.className = 'info-section-label';
                factsLbl.textContent = 'Anatomical Specifications';
                const factList = document.createElement('div');
                factList.className = 'info-fact-list';
                for (const [label, val] of validFacts) {
                    const item = document.createElement('div');
                    item.className = 'info-fact-item';
                    const k = document.createElement('div');
                    k.className = 'info-fact-key';
                    k.textContent = label;
                    const v = document.createElement('div');
                    v.className = 'info-fact-val';
                    v.textContent = val;
                    item.append(k, v);
                    factList.appendChild(item);
                }
                factsSec.append(factsLbl, factList);
                fragment.appendChild(factsSec);
            }

            if (info.includedStructures.length > 0) {
                const incSec = document.createElement('div');
                incSec.className = 'info-section';
                const incLbl = document.createElement('div');
                incLbl.className = 'info-section-label';
                incLbl.textContent = `Included Structures (${info.includedStructures.length})`;
                const chipList = document.createElement('div');
                chipList.className = 'info-chip-list';
                for (const structName of info.includedStructures) {
                    const chip = document.createElement('span');
                    chip.className = 'info-chip';
                    chip.textContent = structName;
                    chipList.appendChild(chip);
                }
                incSec.append(incLbl, chipList);
                fragment.appendChild(incSec);
            }

            if (entry.clinical) {
                const clinBox = document.createElement('div');
                clinBox.className = 'info-clinical-box';
                const clinTitle = document.createElement('div');
                clinTitle.className = 'info-clinical-title';
                clinTitle.textContent = 'Clinical Relevance';
                const clinText = document.createElement('div');
                clinText.className = 'info-clinical-text';
                clinText.textContent = entry.clinical;
                clinBox.append(clinTitle, clinText);
                fragment.appendChild(clinBox);
            }

            this.infoDrawerBody.replaceChildren(fragment);
            this.infoDrawerBody.scrollTop = 0;

            if (this.infoDrawerWikiLink && info.wikiUrl) {
                this.infoDrawerWikiLink.href = info.wikiUrl;
                this.infoDrawerWikiLink.style.display = 'inline-flex';
            }
        } catch (err) {
            if (seq !== this._infoRequestSeq || !this.infoDrawerOpen) return;
            const errEl = document.createElement('div');
            errEl.className = 'info-drawer-state';
            errEl.textContent = 'Unable to load anatomical reference data. Please check local server connection.';
            this.infoDrawerBody.replaceChildren(errEl);
        }
    }

    _syncPartFadeRowUI() {
        if (this.partFadeRow) {
            this.partFadeRow.style.display = this.partFadeOpen ? 'block' : 'none';
        }
        this.btnPartFade?.classList.toggle('active', this.partFadeOpen);
    }

    _setPartOpacity(part, opacity) {
        if (!part) return;
        if (part.kind === 'muscle') {
            this.anatomicalTorso.muscleSystem?.setMuscleOpacity(part.id, opacity);
        } else if (part.kind === 'connective') {
            this.anatomicalTorso.connectiveSystem?.setPartOpacity(part.id, opacity);
        } else if (part.kind === 'bone') {
            this.anatomicalTorso.setBoneOpacity(part.id, opacity);
        }
    }

    _getPartOpacity(part) {
        if (!part) return 1.0;
        if (part.kind === 'muscle') {
            return this.anatomicalTorso.muscleSystem?.getMuscleOpacity(part.id) ?? 1.0;
        }
        if (part.kind === 'connective') {
            return this.anatomicalTorso.connectiveSystem?.getPartOpacity(part.id) ?? 0.92;
        }
        return this.anatomicalTorso.getBoneOpacity(part.id);
    }

    _hidePart(part) {
        if (!part) return;
        let hiddenOk = false;
        if (part.kind === 'muscle') {
            const ms = this.anatomicalTorso.muscleSystem;
            if (ms?.peelMuscle(part.id)) {
                hiddenOk = true;
                this._updateMuscleCounterUI();
            }
        } else if (part.kind === 'connective') {
            const cs = this.anatomicalTorso.connectiveSystem;
            if (cs?.hideById(part.id)) {
                hiddenOk = true;
                this._updateConnectiveCounterUI();
            }
        } else if (part.kind === 'bone') {
            if (this.anatomicalTorso.setBoneHidden(part.id, true)) {
                hiddenOk = true;
            }
        }
        if (hiddenOk) {
            this.hiddenPartsHistory.push({ kind: part.kind, id: part.id, name: part.name });
            const cleanName = String(part.name || '').replace(/\s*\((Left|Right)\)\s*$/i, '');
            this._showToast(`Hidden · ${cleanName}`, () => this._undoLastHiddenPart());
        }
        if (this.selectedPart && this.selectedPart.kind === part.kind && this.selectedPart.id === part.id) {
            this._clearPartSelection();
        }
    }

    _undoLastHiddenPart() {
        const ms = this.anatomicalTorso.muscleSystem;
        const cs = this.anatomicalTorso.connectiveSystem;
        while (this.hiddenPartsHistory.length > 0) {
            const item = this.hiddenPartsHistory.pop();
            if (item.kind === 'muscle') {
                const entry = ms?.muscleById?.get(item.id);
                if (entry && entry.peeled) {
                    ms.showMuscle(item.id);
                    this._updateMuscleCounterUI();
                    return item.name;
                }
            } else if (item.kind === 'connective') {
                const entry = cs?.partById?.get(item.id);
                if (entry && entry.hidden) {
                    cs.showById(item.id);
                    this._updateConnectiveCounterUI();
                    return item.name;
                }
            } else if (item.kind === 'bone') {
                if (this.anatomicalTorso.hiddenBones?.has(item.id)) {
                    this.anatomicalTorso.setBoneHidden(item.id, false);
                    return item.name;
                }
            }
        }
        const fallback = ms?.undoPeel();
        this._updateMuscleCounterUI();
        return fallback;
    }

    _updateBoneTooltipPosition() {
        if (!this.partCard || this.partCard.style.display === 'none') return;
        if (!this.selectedBoneMesh || !this.selectedBoneAnchorLocal) return;

        // 若選中的是骨骼網格但節點已被重建，自動重新綁定最新網格節點
        if (!this.selectedBoneMesh.parent && this.anatomicalTorso.selectedBoneName) {
            this.anatomicalTorso.rootGroup.traverse(child => {
                if (child.isMesh && child.userData.boneName === this.anatomicalTorso.selectedBoneName) {
                    this.selectedBoneMesh = child;
                    this.selectedBoneAnchorLocal = new THREE.Vector3(0, 0, 0);
                }
            });
        }

        // 若該部位被右側開關或 Hide 隱藏，自動隱藏浮窗
        let curr = this.selectedBoneMesh;
        while (curr) {
            if (curr.visible === false) {
                this.partCard.style.display = 'none';
                return;
            }
            curr = curr.parent;
        }

        const width = this.viewportArea.clientWidth;
        const height = this.viewportArea.clientHeight;
        const cardW = this.partCard.offsetWidth || 225;
        const cardH = this.partCard.offsetHeight || 88;

        if (this.partCardUserPos) {
            const clampedX = Math.max(8, Math.min(width - cardW - 8, this.partCardUserPos.left));
            const clampedY = Math.max(8, Math.min(height - cardH - 8, this.partCardUserPos.top));
            this.partCard.style.left = `${clampedX}px`;
            this.partCard.style.top = `${clampedY}px`;
            return;
        }

        const worldPt = this.selectedBoneAnchorLocal.clone();
        this.selectedBoneMesh.localToWorld(worldPt);
        worldPt.project(this.camera);

        const screenX = (worldPt.x * 0.5 + 0.5) * width;
        const screenY = (-worldPt.y * 0.5 + 0.5) * height;

        const minLeft = (this.infoDrawerOpen && width > 640) ? 380 : 12;
        const preferRight = (screenX + 18 + cardW <= width - 12);
        const rawLeft = preferRight ? (screenX + 18) : (screenX - cardW - 18);
        const rawTop = screenY - cardH * 0.45;

        const clampedX = Math.max(minLeft, Math.min(width - cardW - 12, rawLeft));
        const clampedY = Math.max(12, Math.min(height - cardH - 12, rawTop));

        this.partCard.style.left = `${clampedX}px`;
        this.partCard.style.top = `${clampedY}px`;
    }

    _initPoseEstimator() {
        this.poseEstimator = new TorsoPoseEstimator();
    }

    _initUI() {
        const fileInput = document.getElementById('fileInput');
        fileInput.addEventListener('change', (e) => {
            if (e.target.files && e.target.files[0]) {
                this._handleImageFile(e.target.files[0]);
                e.target.value = '';
            }
        });

        const dropZone = document.getElementById('dropZone');
        dropZone?.addEventListener('click', () => fileInput.click());
        dropZone?.addEventListener('dragover', (e) => {
            e.preventDefault();
            dropZone.classList.add('is-dragover');
        });
        dropZone?.addEventListener('dragleave', () => {
            dropZone.classList.remove('is-dragover');
        });
        dropZone?.addEventListener('drop', (e) => {
            e.preventDefault();
            dropZone.classList.remove('is-dragover');
            if (e.dataTransfer.files && e.dataTransfer.files[0]) {
                this._handleImageFile(e.dataTransfer.files[0]);
            }
        });

        // Allow dropping a reference image directly onto the 3D studio viewport
        const dropOverlay = document.getElementById('viewportDropOverlay');
        this.viewportArea?.addEventListener('dragover', (e) => {
            if (e.dataTransfer?.types?.includes('Files')) {
                e.preventDefault();
                dropOverlay?.classList.add('is-visible');
            }
        });
        this.viewportArea?.addEventListener('dragleave', (e) => {
            if (!e.relatedTarget || !this.viewportArea.contains(e.relatedTarget)) {
                dropOverlay?.classList.remove('is-visible');
            }
        });
        this.viewportArea?.addEventListener('drop', (e) => {
            dropOverlay?.classList.remove('is-visible');
            const f = e.dataTransfer?.files?.[0];
            if (f && f.type.startsWith('image/')) {
                e.preventDefault();
                this._handleImageFile(f);
            }
        });

        // Collapsible Reference Image panel toggle
        document.getElementById('btnToggleRefPanel')?.addEventListener('click', () => {
            const mc = document.querySelector('.main-container');
            const isCollapsed = mc?.classList.contains('ref-collapsed');
            if (mc?.classList.contains('focus-model-mode')) {
                mc.classList.remove('focus-model-mode');
            }
            this._setReferencePanelOpen(Boolean(isCollapsed));
        });
        document.getElementById('btnCloseRefPanel')?.addEventListener('click', () => {
            this._setReferencePanelOpen(false);
        });

        // Canvas Warm Studio / Dark Charcoal backdrop toggle
        document.getElementById('btnToggleCanvasTheme')?.addEventListener('click', () => {
            this._setCanvasTheme(this.canvasTheme === 'warm' ? 'dark' : 'warm');
        });

        // 3-Tab Right Studio Sidebar Controller
        document.querySelectorAll('.sidebar-tab-btn').forEach((btn) => {
            btn.addEventListener('click', () => {
                const tabId = btn.getAttribute('data-tab');
                if (tabId) this._setActiveSidebarTab(tabId);
            });
        });

        // Quick Layer Presets & Toast Undo
        document.getElementById('btnToastUndo')?.addEventListener('click', () => {
            if (typeof this._toastUndoHandler === 'function') {
                const fn = this._toastUndoHandler;
                this._toastUndoHandler = null;
                fn();
            }
        });

        // Anatomical structure visibility, single-part undo/restore & layer opacity controls
        const ms = this.anatomicalTorso.muscleSystem;
        const cs = this.anatomicalTorso.connectiveSystem;

        const sliderSkeletonOpacity = document.getElementById('sliderSkeletonOpacity');
        const valSkeletonOpacity = document.getElementById('valSkeletonOpacity');
        const sliderMuscleOpacity = document.getElementById('sliderMuscleOpacity');
        const valMuscleOpacity = document.getElementById('valMuscleOpacity');
        const sliderConnectiveOpacity = document.getElementById('sliderConnectiveOpacity');
        const valConnectiveOpacity = document.getElementById('valConnectiveOpacity');
        const sliderMuscleBulk = document.getElementById('sliderMuscleBulk');
        const valMuscleBulk = document.getElementById('valMuscleBulk');

        const setLayerOpacities = (skelPct, musPct, connPct) => {
            if (sliderSkeletonOpacity) sliderSkeletonOpacity.value = String(skelPct);
            if (valSkeletonOpacity) valSkeletonOpacity.textContent = `${skelPct}%`;
            this.anatomicalTorso.setSkeletonOpacity(skelPct / 100);

            if (sliderMuscleOpacity) sliderMuscleOpacity.value = String(musPct);
            if (valMuscleOpacity) valMuscleOpacity.textContent = `${musPct}%`;
            ms?.setOpacity(musPct / 100);

            if (sliderConnectiveOpacity) sliderConnectiveOpacity.value = String(connPct);
            if (valConnectiveOpacity) valConnectiveOpacity.textContent = `${connPct}%`;
            cs?.setOpacity(connPct / 100);

            this._syncAllRanges();
        };

        document.getElementById('btnPresetFull')?.addEventListener('click', () => {
            this.hiddenPartsHistory = [];
            ms?.restoreAll();
            cs?.restoreAll();
            this.anatomicalTorso.restoreAllBones();
            setLayerOpacities(100, 100, 100);
            this._clearPartSelection();
            this._updateMuscleCounterUI();
            this._updateConnectiveCounterUI();
            this._setActivePresetBtn('btnPresetFull');
            this._showToast('Showing full anatomical layers');
        });

        document.getElementById('btnPresetDeep')?.addEventListener('click', () => {
            this.hiddenPartsHistory = [];
            ms?.restoreAll();
            cs?.restoreAll();
            this.anatomicalTorso.restoreAllBones();
            setLayerOpacities(100, 100, 100);
            ms?.peelSuperficial();
            this._clearPartSelection();
            this._updateMuscleCounterUI();
            this._updateConnectiveCounterUI();
            this._setActivePresetBtn('btnPresetDeep');
            this._showToast('Superficial muscles hidden · Deep layer');
        });

        document.getElementById('btnPresetSkeleton')?.addEventListener('click', () => {
            ms?.restoreAll();
            setLayerOpacities(100, 0, 100);
            this._clearPartSelection();
            this._updateMuscleCounterUI();
            this._updateConnectiveCounterUI();
            this._setActivePresetBtn('btnPresetSkeleton');
            this._showToast('Skeleton & connective view');
        });

        document.getElementById('btnPartUndo')?.addEventListener('click', () => {
            const restored = this._undoLastHiddenPart();
            if (restored) {
                const cleanName = String(restored).replace(/\s*\((Left|Right)\)\s*$/i, '');
                this._showToast(`Restored · ${cleanName}`);
            } else {
                this._showToast('No hidden structures to restore');
            }
        });
        document.getElementById('btnRestoreAllParts')?.addEventListener('click', () => {
            this.hiddenPartsHistory = [];
            setLayerOpacities(100, 100, 100);
            ms?.restoreAll();
            cs?.restoreAll();
            this.anatomicalTorso.restoreAllBones();
            this._clearPartSelection();
            this._updateMuscleCounterUI();
            this._updateConnectiveCounterUI();
            this._setActivePresetBtn('btnPresetFull');
            this._showToast('All anatomical structures restored');
        });

        sliderSkeletonOpacity?.addEventListener('input', (e) => {
            const pct = parseInt(e.target.value, 10);
            if (valSkeletonOpacity) valSkeletonOpacity.textContent = `${pct}%`;
            this._syncRangeVisual(e.target);
            this.anatomicalTorso.setSkeletonOpacity(pct / 100);
            if (pct === 0 && this.selectedPart?.kind === 'bone') {
                this._clearPartSelection();
            }
        });
        sliderMuscleOpacity?.addEventListener('input', (e) => {
            const pct = parseInt(e.target.value, 10);
            if (valMuscleOpacity) valMuscleOpacity.textContent = `${pct}%`;
            this._syncRangeVisual(e.target);
            ms?.setOpacity(pct / 100);
            if (pct === 0 && this.selectedPart?.kind === 'muscle') {
                this._clearPartSelection();
            }
        });
        sliderConnectiveOpacity?.addEventListener('input', (e) => {
            const pct = parseInt(e.target.value, 10);
            if (valConnectiveOpacity) valConnectiveOpacity.textContent = `${pct}%`;
            this._syncRangeVisual(e.target);
            cs?.setOpacity(pct / 100);
            if (pct === 0 && this.selectedPart?.kind === 'connective') {
                this._clearPartSelection();
            }
        });
        sliderMuscleBulk?.addEventListener('input', (e) => {
            const v = parseInt(e.target.value, 10);
            if (valMuscleBulk) {
                if (v === 0) valMuscleBulk.textContent = 'Standard (0%)';
                else if (v < 0) valMuscleBulk.textContent = `Lean (${v}%)`;
                else valMuscleBulk.textContent = `Muscular (+${v}%)`;
            }
            this._syncRangeVisual(e.target);
            ms?.setMuscleBulk(v / 100);
        });
        this._updateMuscleCounterUI();
        this._updateConnectiveCounterUI();

        // 地面自動吸附開關
        document.getElementById('toggleGroundSnap')?.addEventListener('change', (e) => {
            const enabled = e.target.checked;
            this.anatomicalTorso.autoGroundSnap = enabled;
            if (enabled) {
                this.anatomicalTorso.snapToGround(-25.5);
            } else {
                this.anatomicalTorso.rootGroup.position.y = 0;
                this.anatomicalTorso.rootGroup.updateMatrixWorld(true);
            }
            this._fitCameraToSkeleton();
        });

        // 地面空間參考網格開關
        document.getElementById('toggleFloorGrid')?.addEventListener('change', (e) => {
            const enabled = e.target.checked;
            if (this.floorGrid) this.floorGrid.visible = enabled;
            if (this.groundMesh) this.groundMesh.visible = enabled;
        });

        // 2D skeleton landmarks toggle
        this.btnToggle2D.addEventListener('click', () => {
            this.show2DLandmarks = !this.show2DLandmarks;
            this.landmarkCanvas.style.display = this.show2DLandmarks ? 'block' : 'none';
            this.btnToggle2D.textContent = this.show2DLandmarks ? 'Hide Landmarks' : 'Show Landmarks';
            if (this.show2DLandmarks) this._draw2DLandmarks();
        });

        // 人體面向模式按鈕群 (正面 / 純背身 / 背身回眸)
        document.getElementById('btnStanceFront')?.addEventListener('click', () => this.setStanceMode('front'));
        document.getElementById('btnStanceBack')?.addEventListener('click', () => this.setStanceMode('back'));
        document.getElementById('btnStanceOverShoulder')?.addEventListener('click', () => this.setStanceMode('over_shoulder'));

        // 姿態微調滑桿
        this._bindSlider('sliderHeadYaw', 'valHeadYaw', 'headYaw');
        this._bindSlider('sliderHeadPitch', 'valHeadPitch', 'headPitch');
        this._bindSlider('sliderHeadRoll', 'valHeadRoll', 'headRoll');
        this._bindSlider('sliderPelvisRoll', 'valPelvisRoll', 'pelvisRoll');
        this._bindSlider('sliderThoracicYaw', 'valThoracicYaw', 'thoracicYaw');
        this._bindSlider('sliderThoracicPitch', 'valThoracicPitch', 'thoracicPitch');
        this._bindSlider('sliderThoracicRoll', 'valThoracicRoll', 'thoracicRoll');
        this._bindSlider('sliderLumbarRoll', 'valLumbarRoll', 'lumbarRoll');
        this._bindSlider('sliderLumbarPitch', 'valLumbarPitch', 'lumbarPitch');
        this._bindSlider('sliderNeckPitch', 'valNeckPitch', 'cervicalPitch');
        this._bindSlider('sliderRightArmRoll', 'valRightArmRoll', 'rightArmRoll');
        this._bindSlider('sliderRightArmPitch', 'valRightArmPitch', 'rightArmPitch');
        this._bindSlider('sliderRightArmYaw', 'valRightArmYaw', 'rightArmYaw');
        this._bindSlider('sliderRightElbowFlex', 'valRightElbowFlex', 'rightElbowFlex');
        this._bindSlider('sliderRightForearmTwist', 'valRightForearmTwist', 'rightForearmTwist');
        this._bindSlider('sliderLeftArmRoll', 'valLeftArmRoll', 'leftArmRoll');
        this._bindSlider('sliderLeftArmPitch', 'valLeftArmPitch', 'leftArmPitch');
        this._bindSlider('sliderLeftArmYaw', 'valLeftArmYaw', 'leftArmYaw');
        this._bindSlider('sliderLeftElbowFlex', 'valLeftElbowFlex', 'leftElbowFlex');
        this._bindSlider('sliderLeftForearmTwist', 'valLeftForearmTwist', 'leftForearmTwist');

        // 下肢骨骼滑桿
        this._bindSlider('sliderRightHipPitch', 'valRightHipPitch', 'rightHipPitch');
        this._bindSlider('sliderRightHipRoll', 'valRightHipRoll', 'rightHipRoll');
        this._bindSlider('sliderRightKneeFlex', 'valRightKneeFlex', 'rightKneeFlex');
        this._bindSlider('sliderRightAnklePitch', 'valRightAnklePitch', 'rightAnklePitch');
        this._bindSlider('sliderRightAnkleYaw', 'valRightAnkleYaw', 'rightAnkleYaw');
        this._bindSlider('sliderRightAnkleRoll', 'valRightAnkleRoll', 'rightAnkleRoll');

        this._bindSlider('sliderLeftHipPitch', 'valLeftHipPitch', 'leftHipPitch');
        this._bindSlider('sliderLeftHipRoll', 'valLeftHipRoll', 'leftHipRoll');
        this._bindSlider('sliderLeftKneeFlex', 'valLeftKneeFlex', 'leftKneeFlex');
        this._bindSlider('sliderLeftAnklePitch', 'valLeftAnklePitch', 'leftAnklePitch');
        this._bindSlider('sliderLeftAnkleYaw', 'valLeftAnkleYaw', 'leftAnkleYaw');
        this._bindSlider('sliderLeftAnkleRoll', 'valLeftAnkleRoll', 'leftAnkleRoll');

        // 手部手勢選擇器
        const selRightGest = document.getElementById('selectRightHandGesture');
        if (selRightGest) {
            selRightGest.addEventListener('change', (e) => {
                const val = e.target.value;
                this.currentPose.rightHandGesture = val;
                if (val === 'auto') {
                    if (this.currentPose.rightHandAngles) {
                        this.anatomicalTorso.setFingerAngles('right', this.currentPose.rightHandAngles);
                    } else {
                        this.anatomicalTorso.setHandGesture('right', 'relaxed');
                    }
                } else {
                    this.anatomicalTorso.setHandGesture('right', val);
                }
            });
        }

        const selLeftGest = document.getElementById('selectLeftHandGesture');
        if (selLeftGest) {
            selLeftGest.addEventListener('change', (e) => {
                const val = e.target.value;
                this.currentPose.leftHandGesture = val;
                if (val === 'auto') {
                    if (this.currentPose.leftHandAngles) {
                        this.anatomicalTorso.setFingerAngles('left', this.currentPose.leftHandAngles);
                    } else {
                        this.anatomicalTorso.setHandGesture('left', 'relaxed');
                    }
                } else {
                    this.anatomicalTorso.setHandGesture('left', val);
                }
            });
        }

        // 重置為 AI 姿態
        document.getElementById('btnResetPose')?.addEventListener('click', () => {
            this._applyPose(this.aiPoseBackup);
            this._updateSlidersUI();
            this._showToast('Pose reset to resting baseline');
        });

        // 性別骨骼形態切換
        document.getElementById('btnGenderAuto')?.addEventListener('click', () => {
            this.genderMode = 'auto';
            if (this.currentPose && this.currentPose.suggestedGender) {
                this._setGender(this.currentPose.suggestedGender, false);
            } else {
                this._updateGenderUI();
            }
        });
        document.getElementById('btnGenderFemale')?.addEventListener('click', () => {
            this.genderMode = 'female';
            this._setGender('female', true);
        });
        document.getElementById('btnGenderMale')?.addEventListener('click', () => {
            this.genderMode = 'male';
            this._setGender('male', true);
        });

        // 人體體型與頭身比控制 (支援亞洲寫實 7.0、模特 7.5、古典 8.0)
        const sliderRatio = document.getElementById('sliderHeadRatio');
        if (sliderRatio) {
            sliderRatio.addEventListener('input', (e) => {
                const ratio = parseFloat(e.target.value);
                this._syncRangeVisual(e.target);
                this._setHeadRatio(ratio);
            });
        }

        document.getElementById('btnRatioAsian')?.addEventListener('click', () => this._setHeadRatio(7.0));
        document.getElementById('btnRatioModel')?.addEventListener('click', () => this._setHeadRatio(7.5));
        document.getElementById('btnRatioClassic')?.addEventListener('click', () => this._setHeadRatio(8.0));

        // 快速視角切換
        document.getElementById('btnFrontView')?.addEventListener('click', () => this._setCameraView('front'));
        document.getElementById('btnSideView')?.addEventListener('click', () => this._setCameraView('side'));
        document.getElementById('btnBackView')?.addEventListener('click', () => this._setCameraView('back'));
        document.getElementById('btnTopView')?.addEventListener('click', () => this._setCameraView('top'));
        document.getElementById('btnResetCamera')?.addEventListener('click', () => this._fitCameraToSkeleton('front'));

        // Canvas floating zoom controls
        document.getElementById('btnFloatZoomIn')?.addEventListener('click', () => this._zoomCamera(0.80));
        document.getElementById('btnFloatZoomOut')?.addEventListener('click', () => this._zoomCamera(1.25));

        // Expand / Focus 3D Model workspace toggle
        const mainContainer = document.querySelector('.main-container');
        const btnExpandViewport = document.getElementById('btnExpandViewport');
        const iconExpandMax = document.getElementById('iconExpandMax');
        const iconExpandMin = document.getElementById('iconExpandMin');
        const setViewportFocusMode = (enabled) => {
            if (!mainContainer || !btnExpandViewport) return;
            const active = Boolean(enabled);
            mainContainer.classList.toggle('focus-model-mode', active);
            btnExpandViewport.classList.toggle('active', active);
            btnExpandViewport.setAttribute('aria-pressed', String(active));
            if (iconExpandMax) iconExpandMax.style.display = active ? 'none' : 'block';
            if (iconExpandMin) iconExpandMin.style.display = active ? 'block' : 'none';
            btnExpandViewport.title = active
                ? 'Restore side panels (Shortcut Esc)'
                : 'Expand 3D workspace';
            this._onResize();
            setTimeout(() => this._onResize(), 270);
        };
        btnExpandViewport?.addEventListener('click', () => {
            const isExpanded = mainContainer?.classList.contains('focus-model-mode');
            setViewportFocusMode(!isExpanded);
        });

        this._updateGenderUI();
        this._updateStanceUI();
        this._syncAllRanges();

        // 鍵盤快速鍵支援 (+/- 放大縮小，F/0 全身置中，Esc 還原雙側面板)
        window.addEventListener('keydown', (e) => {
            if (e.target.tagName === 'INPUT' || e.target.tagName === 'TEXTAREA' || e.target.tagName === 'SELECT') return;
            if (e.key === '+' || e.key === '=') {
                this._zoomCamera(0.82);
            } else if (e.key === '-' || e.key === '_') {
                this._zoomCamera(1.22);
            } else if (e.key === 'f' || e.key === 'F' || e.key === '0') {
                this._fitCameraToSkeleton('front');
            } else if (e.key === 'Escape') {
                if (this.infoDrawerOpen) {
                    this._closeInfoDrawer();
                } else if (mainContainer?.classList.contains('focus-model-mode')) {
                    setViewportFocusMode(false);
                }
            }
        });
    }

    _syncRangeVisual(input) {
        if (!input) return;
        const min = parseFloat(input.min || '0');
        const max = parseFloat(input.max || '100');
        const val = parseFloat(input.value || '0');
        const span = Math.max(1e-6, max - min);
        const pct = THREE.MathUtils.clamp(((val - min) / span) * 100, 0, 100);
        input.style.setProperty('--range-pct', `${pct.toFixed(1)}%`);
    }

    _syncAllRanges() {
        document.querySelectorAll('input.range-slider').forEach((el) => this._syncRangeVisual(el));
    }

    _setReferencePanelOpen(open) {
        const mc = document.querySelector('.main-container');
        const btn = document.getElementById('btnToggleRefPanel');
        if (!mc) return;
        const shouldOpen = Boolean(open);
        mc.classList.toggle('ref-collapsed', !shouldOpen);
        btn?.classList.toggle('is-open', shouldOpen);
        btn?.setAttribute('aria-pressed', String(shouldOpen));
        this._onResize();
        setTimeout(() => this._onResize(), 270);
    }

    _setActiveSidebarTab(tabId) {
        const tabs = ['anatomy', 'pose', 'studio'];
        const idx = Math.max(0, tabs.indexOf(tabId));
        const indicator = document.getElementById('sidebarTabsIndicator');
        if (indicator) {
            indicator.style.transform = `translateX(${idx * 100}%)`;
        }
        document.querySelectorAll('.sidebar-tab-btn').forEach((btn) => {
            const isAct = btn.getAttribute('data-tab') === tabId;
            btn.classList.toggle('active', isAct);
            btn.setAttribute('aria-selected', String(isAct));
        });
        const paneMap = {
            anatomy: 'tabPaneAnatomy',
            pose: 'tabPanePose',
            studio: 'tabPaneStudio'
        };
        Object.entries(paneMap).forEach(([k, id]) => {
            const pane = document.getElementById(id);
            pane?.classList.toggle('is-active', k === tabId);
        });
    }

    _setActivePresetBtn(btnId) {
        ['btnPresetFull', 'btnPresetDeep', 'btnPresetSkeleton'].forEach((id) => {
            document.getElementById(id)?.classList.toggle('active', id === btnId);
        });
    }

    _showToast(message, undoAction = null) {
        const toast = document.getElementById('atlasToast');
        const textEl = document.getElementById('atlasToastText');
        const undoBtn = document.getElementById('btnToastUndo');
        if (!toast || !textEl) return;

        if (this._toastTimer) {
            clearTimeout(this._toastTimer);
            this._toastTimer = null;
        }
        textEl.textContent = message;
        this._toastUndoHandler = typeof undoAction === 'function' ? undoAction : null;
        if (undoBtn) {
            undoBtn.style.display = this._toastUndoHandler ? 'inline-flex' : 'none';
        }
        toast.classList.add('is-visible');
        this._toastTimer = setTimeout(() => {
            toast.classList.remove('is-visible');
            this._toastUndoHandler = null;
        }, 3600);
    }

    _schedulePoseUpdate() {
        if (this._poseRafId !== null) return;
        this._poseRafId = requestAnimationFrame(() => {
            this._poseRafId = null;
            this.anatomicalTorso.setTorsoPose(this.currentPose);
        });
    }

    _bindSlider(sliderId, labelId, propName) {
        const slider = document.getElementById(sliderId);
        const label = document.getElementById(labelId);
        if (!slider || !label) return;
        slider.addEventListener('input', (e) => {
            const deg = parseFloat(e.target.value);
            label.textContent = `${deg}°`;
            this._syncRangeVisual(e.target);
            this.currentPose[propName] = deg * (Math.PI / 180);
            this._schedulePoseUpdate();
        });
    }

    _updateSlidersUI() {
        const radToDeg = (rad) => Math.round((rad || 0) * (180 / Math.PI));
        
        const setSlider = (id, valId, val) => {
            const el = document.getElementById(id);
            const valEl = document.getElementById(valId);
            if (el && valEl) {
                const deg = radToDeg(val);
                el.value = deg;
                valEl.textContent = `${deg}°`;
            }
        };

        setSlider('sliderHeadYaw', 'valHeadYaw', this.currentPose.headYaw);
        setSlider('sliderHeadPitch', 'valHeadPitch', this.currentPose.headPitch);
        setSlider('sliderHeadRoll', 'valHeadRoll', this.currentPose.headRoll);
        setSlider('sliderPelvisRoll', 'valPelvisRoll', this.currentPose.pelvisRoll);
        setSlider('sliderThoracicYaw', 'valThoracicYaw', this.currentPose.thoracicYaw);
        setSlider('sliderThoracicPitch', 'valThoracicPitch', this.currentPose.thoracicPitch);
        setSlider('sliderThoracicRoll', 'valThoracicRoll', this.currentPose.thoracicRoll);
        setSlider('sliderLumbarRoll', 'valLumbarRoll', this.currentPose.lumbarRoll);
        setSlider('sliderLumbarPitch', 'valLumbarPitch', this.currentPose.lumbarPitch);
        setSlider('sliderNeckPitch', 'valNeckPitch', this.currentPose.cervicalPitch);
        setSlider('sliderRightArmRoll', 'valRightArmRoll', this.currentPose.rightArmRoll);
        setSlider('sliderRightArmPitch', 'valRightArmPitch', this.currentPose.rightArmPitch);
        setSlider('sliderRightArmYaw', 'valRightArmYaw', this.currentPose.rightArmYaw);
        setSlider('sliderRightElbowFlex', 'valRightElbowFlex', this.currentPose.rightElbowFlex);
        setSlider('sliderRightForearmTwist', 'valRightForearmTwist', this.currentPose.rightForearmTwist);
        setSlider('sliderLeftArmRoll', 'valLeftArmRoll', this.currentPose.leftArmRoll);
        setSlider('sliderLeftArmPitch', 'valLeftArmPitch', this.currentPose.leftArmPitch);
        setSlider('sliderLeftArmYaw', 'valLeftArmYaw', this.currentPose.leftArmYaw);
        setSlider('sliderLeftElbowFlex', 'valLeftElbowFlex', this.currentPose.leftElbowFlex);
        setSlider('sliderLeftForearmTwist', 'valLeftForearmTwist', this.currentPose.leftForearmTwist);

        setSlider('sliderRightHipPitch', 'valRightHipPitch', this.currentPose.rightHipPitch);
        setSlider('sliderRightHipRoll', 'valRightHipRoll', this.currentPose.rightHipRoll);
        setSlider('sliderRightKneeFlex', 'valRightKneeFlex', this.currentPose.rightKneeFlex);
        setSlider('sliderRightAnklePitch', 'valRightAnklePitch', this.currentPose.rightAnklePitch);
        setSlider('sliderRightAnkleYaw', 'valRightAnkleYaw', this.currentPose.rightAnkleYaw);
        setSlider('sliderRightAnkleRoll', 'valRightAnkleRoll', this.currentPose.rightAnkleRoll);

        setSlider('sliderLeftHipPitch', 'valLeftHipPitch', this.currentPose.leftHipPitch);
        setSlider('sliderLeftHipRoll', 'valLeftHipRoll', this.currentPose.leftHipRoll);
        setSlider('sliderLeftKneeFlex', 'valLeftKneeFlex', this.currentPose.leftKneeFlex);
        setSlider('sliderLeftAnklePitch', 'valLeftAnklePitch', this.currentPose.leftAnklePitch);
        setSlider('sliderLeftAnkleYaw', 'valLeftAnkleYaw', this.currentPose.leftAnkleYaw);
        setSlider('sliderLeftAnkleRoll', 'valLeftAnkleRoll', this.currentPose.leftAnkleRoll);

        const selRG = document.getElementById('selectRightHandGesture');
        if (selRG) {
            if (this.currentPose.rightHandGesture) {
                selRG.value = this.currentPose.rightHandGesture;
            } else if (this.currentPose.rightHandAngles) {
                selRG.value = 'auto';
            }
        }

        const selLG = document.getElementById('selectLeftHandGesture');
        if (selLG) {
            if (this.currentPose.leftHandGesture) {
                selLG.value = this.currentPose.leftHandGesture;
            } else if (this.currentPose.leftHandAngles) {
                selLG.value = 'auto';
            }
        }

        const sliderRatio = document.getElementById('sliderHeadRatio');
        const valRatio = document.getElementById('valHeadRatio');
        if (sliderRatio && valRatio && this.currentPose.headToBodyRatio) {
            sliderRatio.value = this.currentPose.headToBodyRatio;
            valRatio.textContent = this._getRatioDesc(this.currentPose.headToBodyRatio);
        }
        this._syncAllRanges();
    }

    _updateMuscleCounterUI() {
        const badge = document.getElementById('valMuscleCounter');
        const ms = this.anatomicalTorso?.muscleSystem;
        if (!badge || !ms) return;
        const stats = ms.getStats();
        badge.textContent = stats.total > 0 ? `${stats.remaining} / ${stats.total}` : 'Loading...';
    }

    _updateConnectiveCounterUI() {
        const badge = document.getElementById('valConnectiveCounter');
        const cs = this.anatomicalTorso?.connectiveSystem;
        if (!badge || !cs) return;
        const stats = cs.getStats();
        badge.textContent = stats.total > 0 ? `${stats.visibleCount} / ${stats.total}` : 'Loading...';
    }

    _getRatioDesc(ratio) {
        let desc = 'Standard Realistic';
        if (ratio < 6.9) desc = 'Compact / Everyday';
        else if (ratio <= 7.2) desc = 'Standard Realistic';
        else if (ratio <= 7.7) desc = 'Slender / Fashion Model';
        else desc = 'Classical Ideal';
        return `${ratio.toFixed(1)} Heads (${desc})`;
    }

    _setGender(gender, isManual = false) {
        this.currentGender = gender;
        this.anatomicalTorso.setGender(gender);
        if (this.currentPose) {
            this.anatomicalTorso.setTorsoPose(this.currentPose);
        }
        this._updateGenderUI();
    }

    _updateGenderUI() {
        const btnAuto = document.getElementById('btnGenderAuto');
        const btnFemale = document.getElementById('btnGenderFemale');
        const btnMale = document.getElementById('btnGenderMale');
        const badge = document.getElementById('valGenderBadge');

        btnAuto?.classList.toggle('active', this.genderMode === 'auto');
        btnFemale?.classList.toggle('active', this.genderMode === 'female');
        btnMale?.classList.toggle('active', this.genderMode === 'male');

        if (badge) {
            const ratioDesc = (this.currentPose && this.currentPose.shoulderToHipRatio)
                ? ` (${this.currentPose.shoulderToHipRatio})`
                : '';
            badge.style.color = '';
            if (this.genderMode === 'auto') {
                badge.textContent = (this.currentGender === 'female' ? 'Female (Auto)' : 'Male (Auto)') + ratioDesc;
            } else if (this.genderMode === 'female') {
                badge.textContent = 'Female · Slender';
            } else {
                badge.textContent = 'Male · Broad';
            }
        }
    }

    setStanceMode(mode) {
        this.currentStance = mode;
        this._updateStanceUI();

        // 1. 若有原圖 MediaPipe 特徵點，透過 poseEstimator.reprocessWithStance 重新解算完整逆運動學
        try {
            const newPose = this.poseEstimator.reprocessWithStance(mode);
            if (newPose) {
                this._applyPose(newPose);
                this.aiPoseBackup = { ...newPose };
                this.currentPose = { ...newPose };
                this._updateSlidersUI();
                return;
            }
        } catch (err) {
            console.error("[AnatoPose] reprocessWithStance error:", err);
        }

        // 2. 備援手動翻轉 (無影像特徵時直接翻轉當前 3D 骨架模型)
        if (mode === 'back' || mode === 'over_shoulder') {
            this.currentPose.isBackStance = true;
            this.currentPose.isOverShoulderLook = (mode === 'over_shoulder');
            this.currentPose.pelvisYaw = Math.PI;
            this.currentPose.thoracicYaw = Math.PI;
            if (mode === 'over_shoulder') {
                const faceX = this.lastLandmarks2D?.nose?.x ?? 0.6;
                const midSX = this.lastLandmarks2D?.midShoulder?.x ?? 0.5;
                const turnSign = (faceX > midSX) ? -1.0 : 1.0;
                this.currentPose.headYaw = Math.PI + turnSign * 1.25;
                this.currentPose.cervicalYaw = turnSign * 0.81;
                this.currentPose.cervicalPitch = 0.02;
                this.currentPose.headPitch = 0.01;
                this.currentPose.headRoll = 0.0;
            } else {
                this.currentPose.headYaw = Math.PI;
                this.currentPose.cervicalYaw = 0.0;
                this.currentPose.cervicalPitch = 0.0;
                this.currentPose.headPitch = 0.0;
                this.currentPose.headRoll = 0.0;
            }
        } else {
            this.currentPose.isBackStance = false;
            this.currentPose.isOverShoulderLook = false;
            this.currentPose.pelvisYaw = 0;
            this.currentPose.thoracicYaw = 0;
            this.currentPose.headYaw = 0;
        }
        this._applyPose(this.currentPose);
        this._updateSlidersUI();
    }

    _updateStanceUI() {
        const btnFront = document.getElementById('btnStanceFront');
        const btnBack = document.getElementById('btnStanceBack');
        const btnOver = document.getElementById('btnStanceOverShoulder');
        const badge = document.getElementById('valStanceBadge');

        btnFront?.classList.toggle('active', this.currentStance === 'front');
        btnBack?.classList.toggle('active', this.currentStance === 'back');
        btnOver?.classList.toggle('active', this.currentStance === 'over_shoulder');

        if (badge) {
            badge.style.color = '';
            if (this.currentStance === 'back') {
                badge.textContent = 'Back (180°)';
            } else if (this.currentStance === 'over_shoulder') {
                badge.textContent = 'Over-Shoulder';
            } else {
                badge.textContent = 'Front';
            }
        }
    }

    _setHeadRatio(ratio) {
        this.currentPose.headToBodyRatio = ratio;
        this.currentPose.skullScale = (48.0 / ratio) / 5.90;
        this.anatomicalTorso.setHeadRatio(ratio);

        const slider = document.getElementById('sliderHeadRatio');
        const valEl = document.getElementById('valHeadRatio');
        if (slider) {
            slider.value = ratio;
            this._syncRangeVisual(slider);
        }
        if (valEl) valEl.textContent = this._getRatioDesc(ratio);

        this._fitCameraToSkeleton();
    }

    _getTargetY() {
        if (this.anatomicalTorso && this.anatomicalTorso.rootGroup) {
            this.anatomicalTorso.rootGroup.updateMatrixWorld(true);
            let bbox = this.anatomicalTorso.computeSkeletonBounds();
            if (bbox.isEmpty()) {
                bbox = new THREE.Box3().setFromObject(this.anatomicalTorso.rootGroup);
            }
            if (!bbox.isEmpty()) {
                return (bbox.max.y + bbox.min.y) * 0.5;
            }
        }
        return 2.0;
    }

    /**
     * 計算全人體骨骼在當前畫布長寬比下的理想相機觀測距離 (保證頭頂與雙腳永遠完整可見)
     */
    _calculateIdealCameraDistance() {
        let skeletonHeight = 52.0;
        let skeletonWidth = 28.0;

        if (this.anatomicalTorso && this.anatomicalTorso.rootGroup) {
            this.anatomicalTorso.rootGroup.updateMatrixWorld(true);
            let bbox = this.anatomicalTorso.computeSkeletonBounds();
            if (bbox.isEmpty()) {
                bbox = new THREE.Box3().setFromObject(this.anatomicalTorso.rootGroup);
            }
            if (!bbox.isEmpty()) {
                skeletonHeight = Math.max(16, bbox.max.y - bbox.min.y);
                skeletonWidth = Math.max(16, bbox.max.x - bbox.min.x);
            }
        }

        const aspect = Math.max(0.1, this.camera ? this.camera.aspect : 1.0);
        const fov = this.camera ? this.camera.fov : 38;
        const fovRad = (fov * Math.PI) / 180;
        const tanHalfFov = Math.tan(fovRad * 0.5);

        // 包含適度邊界留白 (Margin ~25%)，保證頭頂與雙腳絕不被視窗邊緣裁切
        const padding = 1.25;
        const distY = (skeletonHeight * padding * 0.5) / tanHalfFov;
        const distX = (skeletonWidth * padding * 0.5) / (tanHalfFov * aspect);
        return Math.max(distY, distX, 50);
    }

    /**
     * 讓相機自動適應並置中全人體骨骼（從頭頂到腳底完整呈現）
     */
    _fitCameraToSkeleton(view = 'front') {
        const dist = this._calculateIdealCameraDistance();
        const targetY = this._getTargetY();

        if (view) {
            this._setCameraView(view);
        } else {
            const offset = this.camera.position.clone().sub(this.controls.target);
            if (offset.lengthSq() < 1e-4) {
                this.camera.position.set(0, targetY, dist);
            } else {
                offset.setLength(dist);
                this.camera.position.copy(new THREE.Vector3(0, targetY, 0)).add(offset);
            }
            this.controls.target.set(0, targetY, 0);
            this.controls.update();
        }
    }

    /**
     * 縮放相機視野 (factor < 1 為放大靠近，factor > 1 為縮小拉遠)
     */
    _zoomCamera(factor) {
        const offset = this.camera.position.clone().sub(this.controls.target);
        const currentDist = offset.length();
        const newDist = THREE.MathUtils.clamp(
            currentDist * factor,
            this.controls.minDistance,
            this.controls.maxDistance
        );
        offset.setLength(newDist);
        this.camera.position.copy(this.controls.target).add(offset);
        this.controls.update();
    }

    _setCameraView(view) {
        document.querySelectorAll('.gizmo-btn').forEach(b => b.classList.remove('active'));

        const dist = this._calculateIdealCameraDistance();
        const targetY = this._getTargetY();
        switch (view) {
            case 'front':
                this.camera.position.set(0, targetY, dist);
                document.getElementById('btnFrontView')?.classList.add('active');
                break;
            case 'side':
                this.camera.position.set(dist, targetY, 0);
                document.getElementById('btnSideView')?.classList.add('active');
                break;
            case 'back':
                this.camera.position.set(0, targetY, -dist);
                document.getElementById('btnBackView')?.classList.add('active');
                break;
            case 'top':
                this.camera.position.set(0, dist + targetY, 0.01);
                document.getElementById('btnTopView')?.classList.add('active');
                break;
        }
        this.controls.target.set(0, targetY, 0);
        this.controls.update();
    }

    _sleep(ms) {
        return new Promise((resolve) => setTimeout(resolve, ms));
    }

    _showAtlasLoader(statusText = 'Extracting anatomical landmarks...') {
        const token = ++this._atlasLoaderToken;
        if (!this.atlasOverlay) return token;

        this.atlasOverlay.classList.remove('is-collapsing', 'is-locked');
        this.atlasOverlay.querySelectorAll('.atlas-initial').forEach((el) => {
            el.style.transition = '';
            el.style.transform = '';
        });
        if (this.atlasStatusLabel) {
            this.atlasStatusLabel.textContent = statusText;
        }
        void this.atlasOverlay.offsetWidth;
        this.atlasOverlay.classList.add('is-visible');
        this.atlasOverlay.setAttribute('aria-hidden', 'false');
        this._atlasShowTime = performance.now();
        return token;
    }

    _setAtlasLoaderStatus(token, statusText) {
        if (!this.atlasOverlay || token !== this._atlasLoaderToken) return;
        if (this.atlasStatusLabel) {
            this.atlasStatusLabel.textContent = statusText;
        }
    }

    _hideAtlasLoaderImmediate(token) {
        if (!this.atlasOverlay || token !== this._atlasLoaderToken) return;
        this.atlasOverlay.classList.remove('is-visible', 'is-collapsing', 'is-locked');
        this.atlasOverlay.setAttribute('aria-hidden', 'true');
        this.atlasOverlay.querySelectorAll('.atlas-initial').forEach((el) => {
            el.style.transition = '';
            el.style.transform = '';
        });
    }

    async _finishAtlasLoader(token) {
        if (!this.atlasOverlay || token !== this._atlasLoaderToken) return;

        const minHold = Math.max(0, 480 - (performance.now() - this._atlasShowTime));
        if (minHold > 0) {
            await this._sleep(minHold);
        }
        if (token !== this._atlasLoaderToken) return;

        const initials = Array.from(this.atlasOverlay.querySelectorAll('.atlas-initial'));
        if (initials.length === 5) {
            const rects = initials.map((el) => el.getBoundingClientRect());
            const scale = 1.44;
            const gap = Math.max(10, rects[0].height * 0.24);
            const scaledW = rects.map((r) => r.width * scale);
            const totalW = scaledW.reduce((acc, w) => acc + w, 0) + gap * (initials.length - 1);
            const targetCenterX = window.innerWidth / 2;
            const targetCenterY = window.innerHeight / 2;
            let curX = targetCenterX - totalW / 2;

            const deltas = rects.map((r, i) => {
                const tx = curX + scaledW[i] / 2;
                const dx = tx - (r.left + r.width / 2);
                const dy = targetCenterY - (r.top + r.height / 2);
                curX += scaledW[i] + gap;
                return { dx, dy };
            });

            this.atlasOverlay.classList.add('is-collapsing');
            await this._sleep(110);
            if (token !== this._atlasLoaderToken) return;

            initials.forEach((el, i) => {
                const { dx, dy } = deltas[i];
                el.style.transition = 'transform 520ms cubic-bezier(0.22, 1, 0.36, 1)';
                el.style.transform = `translate3d(${dx.toFixed(2)}px, ${dy.toFixed(2)}px, 0) scale(${scale})`;
            });

            await this._sleep(420);
            if (token !== this._atlasLoaderToken) return;
            this.atlasOverlay.classList.add('is-locked');

            await this._sleep(460);
            if (token !== this._atlasLoaderToken) return;
        }

        this.atlasOverlay.classList.remove('is-visible');
        await this._sleep(320);
        if (token !== this._atlasLoaderToken) return;

        this.atlasOverlay.classList.remove('is-collapsing', 'is-locked');
        this.atlasOverlay.setAttribute('aria-hidden', 'true');
        initials.forEach((el) => {
            el.style.transition = '';
            el.style.transform = '';
        });
    }

    async _handleImageFile(file) {
        const loaderToken = this._showAtlasLoader('Extracting anatomical landmarks...');
        const reader = new FileReader();
        reader.onerror = () => {
            this._hideAtlasLoaderImmediate(loaderToken);
        };
        reader.onload = async (e) => {
            const img = new Image();
            img.onerror = () => {
                this._hideAtlasLoaderImmediate(loaderToken);
            };
            img.onload = async () => {
                this.originalImageElement = img;

                this.emptyPlaceholder.style.display = 'none';
                this.referenceImage.src = img.src;
                this.referenceImage.style.display = 'block';
                document.getElementById('btnToggleRefPanel')?.classList.add('has-image');
                this._setReferencePanelOpen(true);

                // Yield two frames so the warm-white ATLAS overlay & CSS sweep paint cleanly before MediaPipe WASM runs
                await new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
                await this._sleep(30);

                let hasLandmarks = false;
                try {
                    const pose = await this.poseEstimator.estimateFromImage(img);
                    if (pose) {
                        this._setAtlasLoaderStatus(loaderToken, 'Aligning skeletal & muscle layers...');
                        // Reset gender detection mode to auto for new image uploads
                        this.genderMode = 'auto';
                        if (pose.suggestedGender) {
                            this._setGender(pose.suggestedGender, false);
                        }
                        this._applyPose(pose);
                        this.aiPoseBackup = { ...pose };
                        this._updateSlidersUI();
                        this._updateGenderUI();
                        this.lastLandmarks2D = pose.landmarks2D;

                        if (pose.isBackStance) {
                            this.currentStance = pose.isOverShoulderLook ? 'over_shoulder' : 'back';
                        } else {
                            this.currentStance = 'front';
                        }
                        this._updateStanceUI();

                        // Frame the full skeleton after pose estimation completes
                        this._fitCameraToSkeleton('front');

                        if (pose.landmarks2D) {
                            this.btnToggle2D.textContent = this.show2DLandmarks ? 'Hide Landmarks' : 'Show Landmarks';
                            this.btnToggle2D.style.display = 'inline-block';
                            this.landmarkCanvas.style.display = 'block';
                            this._draw2DLandmarks();
                            hasLandmarks = true;
                        }
                    } else {
                        this._resetToNeutralPose();
                    }
                } catch (err) {
                    console.error('[ATLAS] Pose estimation error:', err);
                    this._resetToNeutralPose();
                } finally {
                    await this._finishAtlasLoader(loaderToken);
                }
                if (hasLandmarks) {
                    this._draw2DLandmarks();
                }
            };
            img.src = e.target.result;
        };
        reader.readAsDataURL(file);
    }

    _resetToNeutralPose() {
        const defaultPose = {
            pelvisRoll: 0,
            pelvisPitch: 0,
            pelvisYaw: 0,
            thoracicPitch: 0,
            thoracicYaw: 0,
            thoracicRoll: 0,
            lumbarPitch: 0,
            lumbarRoll: 0,
            lumbarYaw: 0,
            cervicalPitch: 0,
            cervicalYaw: 0,
            headPitch: 0,
            headYaw: 0,
            headRoll: 0,
            headToBodyRatio: 7.1,
            skullScale: 1.15,
            leftArmPitch: 0,
            leftArmRoll: 0.12,
            leftArmYaw: 0,
            leftElbowFlex: 0.15,
            leftForearmTwist: 1.48,
            leftHandGesture: 'auto',
            leftHandAngles: null,
            rightArmPitch: 0,
            rightArmRoll: -0.12,
            rightArmYaw: 0,
            rightElbowFlex: 0.15,
            rightForearmTwist: 1.48,
            rightHandGesture: 'auto',
            rightHandAngles: null,
            leftHipPitch: 0,
            leftHipRoll: 0.08,
            leftHipYaw: 0,
            leftKneeFlex: 0.08,
            leftAnklePitch: -0.04,
            leftAnkleYaw: 0.12,
            leftAnkleRoll: 0,
            rightHipPitch: 0,
            rightHipRoll: -0.08,
            rightHipYaw: 0,
            rightKneeFlex: 0.08,
            rightAnklePitch: -0.04,
            rightAnkleYaw: -0.12,
            rightAnkleRoll: 0
        };

        this._applyPose(defaultPose);
        this.aiPoseBackup = { ...defaultPose };
        this._updateSlidersUI();
        this.lastLandmarks2D = null;
        this.currentStance = 'front';
        this._updateStanceUI();

        if (this.landmarkCanvas) {
            const ctx = this.landmarkCanvas.getContext('2d');
            ctx.clearRect(0, 0, this.landmarkCanvas.width, this.landmarkCanvas.height);
        }
        if (this.btnToggle2D) {
            this.btnToggle2D.style.display = 'none';
        }
        this._fitCameraToSkeleton('front');
    }

    _draw2DLandmarks() {
        if (!this.lastLandmarks2D || !this.originalImageElement) return;

        const img = this.referenceImage;
        const rect = img.getBoundingClientRect();
        if (rect.width === 0 || rect.height === 0) return;

        this.landmarkCanvas.width = rect.width;
        this.landmarkCanvas.height = rect.height;
        this.landmarkCanvas.style.width = `${rect.width}px`;
        this.landmarkCanvas.style.height = `${rect.height}px`;

        const ctx = this.landmarkCanvas.getContext('2d');
        ctx.clearRect(0, 0, rect.width, rect.height);

        const lm = this.lastLandmarks2D;
        const toScreen = (pt) => ({
            x: pt.x * rect.width,
            y: pt.y * rect.height
        });

        const pLS = toScreen(lm.leftShoulder);
        const pRS = toScreen(lm.rightShoulder);
        const pLH = toScreen(lm.leftHip);
        const pRH = toScreen(lm.rightHip);
        const pMS = toScreen(lm.midShoulder);
        const pMH = toScreen(lm.midHip);

        // 0. 頭部五官特徵線 (Eyes & Nose - 藝用 2D 面部幾何與左右面積比)
        if (lm.leftEye && lm.rightEye) {
            const pLE = toScreen(lm.leftEye);
            const pRE = toScreen(lm.rightEye);
            ctx.strokeStyle = '#f72585';
            ctx.lineWidth = 2.5;
            ctx.beginPath();
            ctx.moveTo(pRE.x, pRE.y);
            ctx.lineTo(pLE.x, pLE.y);
            if (lm.nose) {
                const pN = toScreen(lm.nose);
                ctx.lineTo(pN.x, pN.y);
                ctx.lineTo(pRE.x, pRE.y);
                this._drawPoint(ctx, pN, '#f72585', 5);
            }
            ctx.stroke();

            // 雙眼寬度與耳側跨度
            if (lm.leftEyeInner && lm.leftEyeOuter) {
                const pLI = toScreen(lm.leftEyeInner);
                const pLO = toScreen(lm.leftEyeOuter);
                ctx.strokeStyle = '#4cc9f0';
                ctx.lineWidth = 2;
                ctx.beginPath();
                ctx.moveTo(pLI.x, pLI.y);
                ctx.lineTo(pLO.x, pLO.y);
                ctx.stroke();
            }
            if (lm.rightEyeInner && lm.rightEyeOuter) {
                const pRI = toScreen(lm.rightEyeInner);
                const pRO = toScreen(lm.rightEyeOuter);
                ctx.strokeStyle = '#4cc9f0';
                ctx.lineWidth = 2;
                ctx.beginPath();
                ctx.moveTo(pRI.x, pRI.y);
                ctx.lineTo(pRO.x, pRO.y);
                ctx.stroke();
            }

            this._drawPoint(ctx, pLE, '#4cc9f0', 3.5);
            this._drawPoint(ctx, pRE, '#4cc9f0', 3.5);
        }

        // 1. 雙肩軸線 (Shoulder Axis)
        ctx.strokeStyle = '#e07a5f';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(pLS.x, pLS.y);
        ctx.lineTo(pRS.x, pRS.y);
        ctx.stroke();

        // 2. 雙臂連線 (Shoulder -> Elbow -> Wrist)
        if (lm.rightElbow) {
            const pRE = toScreen(lm.rightElbow);
            ctx.strokeStyle = '#4cc9f0';
            ctx.lineWidth = 3;
            ctx.beginPath();
            ctx.moveTo(pRS.x, pRS.y);
            ctx.lineTo(pRE.x, pRE.y);
            if (lm.rightWrist) {
                const pRW = toScreen(lm.rightWrist);
                ctx.lineTo(pRW.x, pRW.y);
            }
            ctx.stroke();
            this._drawPoint(ctx, pRE, '#4cc9f0', 5);
        }

        if (lm.leftElbow) {
            const pLE = toScreen(lm.leftElbow);
            ctx.strokeStyle = '#4cc9f0';
            ctx.lineWidth = 3;
            ctx.beginPath();
            ctx.moveTo(pLS.x, pLS.y);
            ctx.lineTo(pLE.x, pLE.y);
            if (lm.leftWrist) {
                const pLW = toScreen(lm.leftWrist);
                ctx.lineTo(pLW.x, pLW.y);
            }
            ctx.stroke();
            this._drawPoint(ctx, pLE, '#4cc9f0', 5);
        }

        // 3. 骨盆連線與恥骨倒三角 (Pelvic Basin & Pubic Symphysis)
        ctx.strokeStyle = '#81b29a';
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(pLH.x, pLH.y);
        ctx.lineTo(pRH.x, pRH.y);
        const pPubic = {
            x: (pLH.x + pRH.x) * 0.5,
            y: (pLH.y + pRH.y) * 0.5 + Math.abs(pLH.x - pRH.x) * 0.35
        };
        ctx.lineTo(pPubic.x, pPubic.y);
        ctx.lineTo(pLH.x, pLH.y);
        ctx.stroke();
        this._drawPoint(ctx, pPubic, '#81b29a', 5);

        // 4. 脊椎動勢線
        ctx.strokeStyle = '#f4a261';
        ctx.lineWidth = 4;
        ctx.setLineDash([5, 5]);
        ctx.beginPath();
        ctx.moveTo(pMS.x, pMS.y);
        ctx.lineTo(pMH.x, pMH.y);
        ctx.stroke();
        ctx.setLineDash([]);

        // 5. 節點標記
        this._drawPoint(ctx, pLS, '#e07a5f');
        this._drawPoint(ctx, pRS, '#e07a5f');
        this._drawPoint(ctx, pLH, '#81b29a');
        this._drawPoint(ctx, pRH, '#81b29a');
        this._drawPoint(ctx, pMS, '#f4a261', 6);
        this._drawPoint(ctx, pMH, '#f4a261', 6);

        // 6. MediaPipe Hands 21 節點手骨骨架繪製
        const drawHandSkeleton = (handLandmarks) => {
            if (!handLandmarks || handLandmarks.length < 21) return;
            const connections = [
                [0, 1], [1, 2], [2, 3], [3, 4],       // Thumb
                [0, 5], [5, 6], [6, 7], [7, 8],       // Index
                [5, 9], [9, 10], [10, 11], [11, 12],  // Middle
                [9, 13], [13, 14], [14, 15], [15, 16],// Ring
                [13, 17], [17, 18], [18, 19], [19, 20], // Pinky
                [0, 17], [5, 17]                      // Palm base & arch
            ];

            ctx.strokeStyle = '#06d6a0';
            ctx.lineWidth = 2;
            connections.forEach(([i, j]) => {
                const ptA = toScreen(handLandmarks[i]);
                const ptB = toScreen(handLandmarks[j]);
                ctx.beginPath();
                ctx.moveTo(ptA.x, ptA.y);
                ctx.lineTo(ptB.x, ptB.y);
                ctx.stroke();
            });

            handLandmarks.forEach(pt => {
                this._drawPoint(ctx, toScreen(pt), '#ffd166', 3.5);
            });
        };

        if (lm.leftHand2D) drawHandSkeleton(lm.leftHand2D);
        if (lm.rightHand2D) drawHandSkeleton(lm.rightHand2D);

        // 7. 雙腿與足部連線 (Hip -> Knee -> Ankle -> Heel -> Toe)
        const drawLeg = (pHip, pKnee, pAnkle, pHeel, pToe) => {
            if (!pKnee) return;
            ctx.strokeStyle = '#9d4edd';
            ctx.lineWidth = 3;
            ctx.beginPath();
            ctx.moveTo(pHip.x, pHip.y);
            ctx.lineTo(pKnee.x, pKnee.y);
            if (pAnkle) {
                ctx.lineTo(pAnkle.x, pAnkle.y);
                if (pHeel && pToe) {
                    ctx.lineTo(pHeel.x, pHeel.y);
                    ctx.lineTo(pToe.x, pToe.y);
                    ctx.lineTo(pAnkle.x, pAnkle.y);
                } else if (pToe) {
                    ctx.lineTo(pToe.x, pToe.y);
                }
            }
            ctx.stroke();

            this._drawPoint(ctx, pKnee, '#c77dff', 5);
            if (pAnkle) this._drawPoint(ctx, pAnkle, '#e0aaff', 4.5);
            if (pHeel) this._drawPoint(ctx, pHeel, '#ff9e00', 3.5);
            if (pToe) this._drawPoint(ctx, pToe, '#ffd166', 3.5);
        };

        if (lm.leftKnee) {
            drawLeg(
                pLH,
                toScreen(lm.leftKnee),
                lm.leftAnkle ? toScreen(lm.leftAnkle) : null,
                lm.leftHeel ? toScreen(lm.leftHeel) : null,
                lm.leftFootIndex ? toScreen(lm.leftFootIndex) : null
            );
        }
        if (lm.rightKnee) {
            drawLeg(
                pRH,
                toScreen(lm.rightKnee),
                lm.rightAnkle ? toScreen(lm.rightAnkle) : null,
                lm.rightHeel ? toScreen(lm.rightHeel) : null,
                lm.rightFootIndex ? toScreen(lm.rightFootIndex) : null
            );
        }
    }

    _drawPoint(ctx, pt, color, radius = 5) {
        ctx.fillStyle = color;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, radius, 0, Math.PI * 2);
        ctx.fill();
    }

    _applyPose(pose) {
        Object.assign(this.currentPose, pose);
        this.anatomicalTorso.setTorsoPose(this.currentPose);
    }

    _onResize() {
        const width = this.viewportArea.clientWidth;
        const height = this.viewportArea.clientHeight;
        if (width === 0 || height === 0) return;

        this.camera.aspect = width / height;
        this.camera.updateProjectionMatrix();
        this.renderer.setSize(width, height);

        if (this.show2DLandmarks && this.lastLandmarks2D) {
            this._draw2DLandmarks();
        }
    }

    _animate() {
        requestAnimationFrame(() => this._animate());
        this.controls.update();
        this._updateBoneTooltipPosition();
        this.renderer.render(this.scene, this.camera);
    }
}

window.addEventListener('DOMContentLoaded', () => {
    new App();
});
