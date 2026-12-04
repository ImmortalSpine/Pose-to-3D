# Shark Tank NCUE（Group 8 — ATLAS）分工藍圖與簡報規劃

> **課程資訊**：NCUE *Technology and Adolescent English* — **15-min Shark Tank NCUE + 5-min Q&A**  
> **組別與順位**：Group 8｜報告日期：**12/11（第 3 順位，bonus）**  
> **組員名單**：`S1454018 劉晉維`｜`S1454028 林智偉 (Louis)`｜`S1462125 洪聖育`  
> **評分權重**：40% 團體簡報（Group PPT）＋ 50% 個人報告（Personal Report）＋ 10% 同儕回饋（5 pts × 2）

---

## 1. 專案與競賽總覽（ATLAS v36.0 Fact Sheet）

本文件依據課程題目（`Sharktank readme`）、老師五份簡報（`10/30`、`11/13`、`11/20`、`11/27`、`12/04`）、既有作業（顧客需求分析、競品矩陣、推廣策略 G8）、林智偉（Louis）既定講稿，以及目前專案最新版本 **ATLAS v36.0** 整合編寫。

### 產品升級對齊重點（v36.0 實作盤點）
早期作業與 Part 1 草稿多以「純 206 塊骨骼」為核心，甚至在舊版競品矩陣誤寫「模型不如競品精緻」。**ATLAS v36.0** 已完整實作三層醫學級互動解剖工作室，Part 2 與 Part 3 應據此展現完整實力：

| 技術與功能維度 | ATLAS v36.0 實際已實作規格 | 簡報可主打之投資／用戶亮點 |
| :--- | :--- | :--- |
| **三層解剖模型架構** | **206 塊醫學級 CT 骨骼**（BodyParts3D / Z-Anatomy）＋ **183 組動態 3D 肌肉**（涵蓋 `head`、`neck`、`chest_shoulder`、`torso_abdomen`、`back`、`arm_forearm`、`hand`、`hip_thigh`、`lower_leg_foot` 共 9 大部位）＋ **24 組結締組織／韌帶** | 從「純骨架」升級為「骨＋肌＋韌帶」三層結構，直接解決繪師畫穿衣角色時對肌理起伏與關節轉折的盲區 |
| **AI 姿態還原管線** | 純瀏覽器端 **MediaPipe Pose + 468 點 FaceMesh** 雙階段追蹤，上傳參考照片 **3 秒內**自動建立 3D 姿態 | **零上傳伺服器隱私保護**（100% 本地運算）、**低邊際伺服器成本**（投資人最愛的輕資產架構） |
| **藝用生物運動學約束** | 對稱扭轉對抗（Contrapposto）、肩肱節律（Scapulohumeral Rhythm）、前臂旋前／旋後（橈骨與尺骨真實交叉）、手勢選擇、防穿模保護 | 調整滑桿不會「折斷人體結構」，比一般人偶更符合真實解剖動態 |
| **分層剝離與解剖資訊卡** | **3 種一鍵圖層預設**（Full Body / Deep Layer / Skeleton）、單點骨骼／肌肉／結締組織**透明化（Fade）與隱藏（Hide）**、可展開中英文對照 **Anatomical Info Card**（78 組骨骼群組＋183 組肌肉＋24 組結締組織） | 邊臨摹邊學解剖構造與起止點，兼具「創作參考工具」＋「教育學習平台」雙重價值 |
| **繪師工作台客製化** | **3 種頭身比例預設**（`~7.0` / `~7.5` / `~8.0`）、**Auto / Female / Male** 體型切換、**Warm Studio（暖白）／Dark Charcoal（深灰）** 雙畫室背景、360° 視角與快捷視角鍵、2D 特徵線疊加 | 寫實插畫、漫畫、服裝／人物設計皆適用；純網頁 WebGL（Three.js）免安裝即開即用 |

---

## 2. 三人分工總表與 100% 課程檢查表對照

### 2.1 分工架構與時間配額（合計 15:00 ＋ 5:00 Q&A）

> **分工原則**：
> 1. **林智偉（Louis）負責 Part 1**：保留其在 `Sharktank readme` 已寫定之主題與敘事（**Part 2／Part 3 不重複分配**），僅建議補充 **30 秒 Logo 設計理念說明**以符合 12/04 老師簡報要求，並微調時間至約 4 分 15 秒。
> 2. **Part 2 與 Part 3 暫不綁定劉晉維／洪聖育人名**：兩段工作量與講述時間高度均衡（5m30s 與 5m15s），組內可直接依擅長領域（Demo 與市場分析 vs. 行銷與商業募資）認領或抽籤。

| 段落 | 負責組員 | 時間區間（配額） | 核心報告範圍 | 投影片頁數 |
| :--- | :--- | :---: | :--- | :---: |
| **Part 1** | **林智偉（Louis）**<br>*(已固定)* | **0:00 – 4:15**<br>（**4 分 15 秒**） | 開場破題、產品名稱 **ATLAS** 與 Logo 理念（**新增 30 秒說明＋彩／黑白版**）、初學者繪畫痛點、三大骨骼核心步驟、價值金句收尾與交棒 | Slides 1–5 |
| **Part 2** | **組員 A**<br>*(待認領)* | **4:15 – 9:45**<br>（**5 分 30 秒**） | **1.5 分鐘現場 Live Demo**（展示 v36.0 肌肉＋結締組織層，附備援影片）→ 目標客群與市場缺口 → **顧客需求故事化（Persona Story）** → **更新版競品矩陣（功能＋價格）** → **1 頁精煉 SWOT 總結** | Slides 6–11 |
| **Part 3** | **組員 B**<br>*(待認領)* | **9:45 – 15:00**<br>（**5 分 15 秒**） | **Slogan（主標＋備用）與 30 秒說明** → 升級版推廣策略核心 → **四大推廣管道與選擇理由** → **商業模式（Freemium + VIP）與教育影響力** → **首年營運預估與 Shark Tank 募資請求** → **Core CTA（`TK888`＋QR Code）與強勢結尾** | Slides 12–17 |
| **Q&A** | **全體三人** | **15:00 – 20:00**<br>（**5 分鐘**） | 依專責領域分工主答（技術／Demo、市場／競品、商業／行銷），互補協作 | — |

### 2.2 課程要求 100% 覆蓋檢查表（對照五份老師簡報與 Readme）

| 老師要求項目 | 來源依據 | 負責段落 | 簡報頁碼 | 處理與升級重點 |
| :--- | :--- | :---: | :---: | :--- |
| **Product Name** | 10/30, 11/13, 12/04 | Part 1 | Slide 1–2 | **ATLAS** (Anatomical Tracking Layered Analysis System) |
| **Logo（彩／黑白版 + 30 秒說明）** | 10/30, 12/04 p.15 | Part 1 | Slide 2 | 保留 C1 頸椎靈感，補上彩色／黑白雙版本與句型 `Our logo uses ___ to show ___` |
| **The Problem & The Solution** | 10/30 p.4, Readme | Part 1 | Slide 3–5 | 沿用 Louis 原稿：初學者看不到皮下骨骼結構 → ATLAS 三步驟解決 |
| **Key Visuals / Live Demo** | 10/30 p.4, 11/27 p.15 | Part 2 | Slide 6 | **90 秒實機 Live Demo**（展示肌肉＋結締組織層＋透明剝離＋資訊卡），附預錄備援影片 |
| **Customer Demographics & Market Gap** | 11/13 p.4–5 | Part 2 | Slide 7 | 鎖定 16–25 歲美術／設計生與自學繪師；結合數位繪圖趨勢點出市場空缺 |
| **Customer Needs Analysis → A Story** | 11/13 p.2–14, 12/04 | Part 2 | Slide 8 | 將舊作業四象限轉為具象故事（*Maya Lin*），覆蓋痛點／行為／渴望／阻礙 |
| **Competitor Matrix（Features + Prices）** | 11/20 p.4–10, 12/04 | Part 2 | Slide 9–10 | 升級 BioDigital / CSP / PicLumen vs. **ATLAS v36.0**；**補齊價格比較表**並修正舊版過時弱點 |
| **SWOT Analysis** | 11/13 p.2, 11/27 p.3 | Part 2 | Slide 11 | 1 頁 2×2 聚焦內外部策略收斂，不與競品表重複，自然過渡至 Part 3 |
| **Slogan（主標 + 備用 + 30 秒說明）** | 11/27 p.17, 12/04 p.15 | Part 3 | Slide 12 | 主標 `"Don't just imagine. Anchor your art."` + 備用 `"See Beneath. Draw Beyond."` |
| **Promotional Strategy（目標/訊息/UVP/CTA）** | 11/27 p.4–10 | Part 3 | Slide 13 | 升級 `Promotional strategy G8` 加入三層解剖定位，保留 `TK888` VIP 活動 |
| **Promotional Channels & Rationale** | 11/27 p.11–16 | Part 3 | Slide 14 | 補齊社群、海報 QR、短影音、活動工作坊 4 大管道具體作法與選擇理由 |
| **Impact（Who benefits & how）** | 10/30 p.4 | Part 3 | Slide 15 | 降低高價模特兒／軟體門檻，讓全球初學者免費／低成本習得正確解剖基礎 |
| **Business Projections & Shark Ask** | Readme（Topic） | Part 3 | Slide 15–16 | Freemium + VIP 訂閱制 + 1–3 年預估 + Shark Tank 投資條件與資金分配 |
| **Core Call-to-Action (CTA)** | 10/30 p.4, 11/27 p.9 | Part 3 | Slide 17 | 現場體驗 QR Code ＋ **`TK888`** 30 天 VIP 兌換碼 ＋ Slogan 回扣收尾 |

### 2.3 三人交棒銜接語（Transition Lines）

- **Part 1 → Part 2（林智偉交棒給組員 A）**：
  > *"Our skeleton model doesn't even have skin—and that is truly incredible! Now, let me hand it over to [Partner A's Name] to show you ATLAS live in action, including our newest muscle and connective tissue layers, and who we are building this for."*
- **Part 2 → Part 3（組員 A 交棒給組員 B）**：
  > *"Our SWOT shows a clear opportunity: beginners want accurate 3D anatomy without pro-level price tags or steep learning curves. Next, [Partner B's Name] will share how we brand, promote, and scale ATLAS into a sustainable business."*
- **Part 3 → Q&A（組員 B 收尾邀請提問）**：
  > *"Scan the QR code, enter 'TK888' for 30 days of free VIP, and remember: Don't just imagine. Anchor your art. Thank you, Sharks—we are now open for your questions!"*

---

## 3. 逐頁簡報藍圖與英文 Talking Points（Slides 1–17）

---

### Part 1：林智偉 / Louis（0:00 – 4:15，共 4 分 15 秒）
> **註**：Part 1 完整保留林智偉於 `Sharktank readme` 已寫定之講稿內容，此處僅作投影片對應編排，並於 **Slide 2** 補上符合 12/04 老師簡報規定的「30 秒 Logo 設計說明」建議句型。

#### Slide 1｜Title Cover（0:00 – 0:20，20 秒）
- **負責段落**：Part 1（林智偉）
- **視覺建議**：ATLAS 彩色 Logo（置中）＋副標 *Anatomical Tracking Layered Analysis System* ＋ 產品深色畫室截圖背景 ＋ Group 8 成員資訊。
- **英文 Talking Points**：
  - 沿用原稿開場：Greeting Sharks, introduce himself (Louis) and **ATLAS** (*Anatomical Tracking Layered Analysis System*).

#### Slide 2｜Brand Identity & Logo Story（0:20 – 1:05，45 秒）
- **負責段落**：Part 1（林智偉）
- **視覺建議**：並排展示 **彩色版 Logo** 與 **黑白單色版 Logo**（符合 12/04 簡報 p.9 & p.15 要求）＋ 旁附 C1 頸椎（Atlas）小圖示 ＋ 品牌 3 個關鍵字（*Precision, Clarity, Anatomy*）。
- **英文 Talking Points**：
  - 沿用原稿：Explain that *atlas* is the very first cervical vertebra supporting the head, inspiring the product name and logo.
  - **建議補充 30 秒 Logo 說明（套用 12/04 老師指定句型）**：
    - *"Our logo uses **layered geometric lines inspired by the C1 Atlas vertebra** to show **precision, layered clarity, and structural support for every artist**."*
    - *"We designed it in both full color and black-and-white so it stays recognizable at any size—from browser tabs to studio posters."*

#### Slide 3｜The Problem: Why Beginners Struggle（1:05 – 2:05，1 分鐘）
- **負責段落**：Part 1（林智偉）
- **視覺建議**：左側貼一張「動態透視姿勢照片（手伸向鏡頭或身體扭轉）」，右側對比「只抄外輪廓導致僵硬變形的草圖示意」。
- **英文 Talking Points**：
  - 沿用原稿：Beginners copy outer skin/clothing silhouettes without seeing the 3D skeletal structure underneath → drawings look flat, stiff, or out of proportion.
  - Dynamic poses (foreshortened arm reaching toward camera, twisting torso mid-air) make ribcage tilt, pelvis rotation, and forearm bone crossover invisible → artists end up guessing.

#### Slide 4｜The Solution: ATLAS in 3 Simple Steps（2:05 – 3:45，1 分 40 秒）
- **負責段落**：Part 1（林智偉）
- **視覺建議**：三張乾淨卡片橫排（Step 1 上傳→3秒生成 206 塊骨骼；Step 2 透明隱藏與資訊卡；Step 3 Roll/Pitch/Yaw 微調與橈尺骨交叉示意）。
- **英文 Talking Points**：
  - 沿用原稿三步驟：
    1. **Instant 2D-to-3D Reconstruction**: Upload any photo → AI detects pose → generates full **206-bone** 3D rig you can orbit 360°.
    2. **Interactive Layer & Transparency Control**: Click any bone to adjust transparency, hide overlapping limbs, or open an anatomical info card.
    3. **Biomechanical Pose Tuning**: Fine-tune roll, pitch, and yaw—seeing real-time radius-over-ulna forearm rotation—without breaking human anatomy.

#### Slide 5｜Speed, Cost & Value Punchline（3:45 – 4:15，30 秒）
- **負責段落**：Part 1（林智偉）
- **視覺建議**：極簡對比數字：`Hours of guesswork / Expensive studio model` vs. `< 3 Seconds in Your Browser`，下方放交棒視覺提示。
- **英文 Talking Points**：
  - 沿用原稿結尾：Hours of guesswork or hundreds of pounds in studio sessions → now **under 3 seconds in your browser**.
  - Punchline: *"The nude model doesn't have clothes, which is great, but our skeleton model doesn't even have skin—and that is truly incredible!"*
  - 接 **Part 1 → Part 2 交棒語**。

---

### Part 2：組員 A — 待認領（4:15 – 9:45，共 5 分 30 秒）

#### Slide 6｜Live Demo — Beyond the Skeleton (ATLAS v36.0)（4:15 – 5:45，1 分 30 秒）
- **負責段落**：Part 2（組員 A）
- **視覺建議**：本頁作為「Demo 轉場封面」（標題：*Live Demo: From 206 Bones to Complete 3-Layer Anatomy*），講者直接切換視窗操作網頁版 ATLAS（**另於下一頁隱藏頁準備 90 秒預錄 MP4 影片作為防斷網備援**）。
- **90 秒實機操作腳本（Live Demo Runbook）**：
  - **0:00 – 0:20｜一鍵解析姿態**：拖曳上傳一張預先選好的「高動態／有衣物遮擋」人物參考圖（例如側身扭轉或抬手投擲姿勢），展示瀏覽器端 3 秒內還原 3D 骨架與左側 2D 特徵線。
  - **0:20 – 0:45｜升級亮點：開啟肌肉與結締組織層**：將視圖 360° 旋轉，從 **Skeleton** 切換到 **Deep Layer** 與 **Full Body**，展示 ATLAS v36.0 最新加入的 **183 組動態肌肉** 與 **24 組結締組織／韌帶**。
  - **0:45 – 1:10｜點擊剝離與解剖資訊卡**：滑鼠點擊大臂三角肌或胸大肌，按下 **Fade / Hide** 透視底層骨骼，並開啟 **Anatomical Info Card** 展示即時教學說明。
  - **1:10 – 1:30｜畫室客製化調整**：切換 **Female / Male** 與 **~7.5 / ~8.0 頭身比例**，最後點擊右上角切換 **Dark Charcoal** 深色畫室模式展現高質感視覺。
- **英文 Talking Points**：
  - *"Louis just showed you our 206-bone core. Now let me show you ATLAS v36.0 live—right here in a standard browser with zero installation."*
  - *"I upload a dynamic photo... and in under three seconds, our AI builds the exact 3D pose."*
  - *"Even better: ATLAS goes beyond bones. With one click on Full Body, you unlock **183 dynamic 3D muscles** and **24 connective tissues** that bulge and stretch naturally with the pose."*
  - *"Need to see what's underneath? Click any muscle to fade or hide it, and open its anatomical info card to learn how it attaches to the bone."*
  - *"You can also switch body proportions—Auto, Female, or Male—and toggle our Dark Charcoal studio mode for comfortable long drawing sessions."*
- **防呆備援 SOP**：若現場投影或網路卡頓超過 5 秒，立刻按下一頁播放預錄的 90 秒 MP4 操作影片，口白完全照舊進行，絕不冷場。

#### Slide 7｜Target Market & Market Snapshot（5:45 – 6:45，1 分鐘）
- **負責段落**：Part 2（組員 A）
- **視覺建議**：11/13 簡報要求的「Visual Market Snapshot (1 slide)」：三張資訊卡分列 **Target Demographics**、**Market Trends**、**Market Gap**。
- **核心市場設定表**：

| 維度 | 具體內容（對齊 11/13 簡報） |
| :--- | :--- |
| **Target Demographics** | **Primary**：16–25 歲高中／大學美術與設計科系學生、漫畫／遊戲插畫初學者（高數位黏著度、預算有限）。<br>**Secondary**：接案自由插畫師、動態速寫自學者與美術補習班講師。 |
| **Market Trends** | 1. 全球數位繪圖、Webtoon 條漫與獨立遊戲角色創作人口持續成長。<br>2. Z 世代習慣「網頁即開即用、互動式視覺學習」勝過厚重紙本解剖書。<br>3. 隱私意識抬頭，創作者偏好本地運算工具。 |
| **Market Gap** | 現有工具極端分化：**專業醫學軟體**（如 BioDigital）精細但無法照照片自動擺姿勢；**繪圖人偶**（如 CSP）能擺姿勢卻只有簡化動漫體型、缺乏真實肌肉與骨骼解剖；**2D AI 偵測**只給平面線條。**缺少「照片一秒轉成可調三層寫實解剖模型」的免費門檻入口。** |

- **英文 Talking Points**：
  - *"Who needs ATLAS most? Our primary target market is art, design, and animation students—as well as self-taught digital illustrators aged 16 to 25."*
  - *"They grew up with tablets and digital brushes, and with booming webtoon and indie game industries, more beginners are learning character art online than ever before."*
  - *"Yet there is a huge market gap: medical apps are static, drawing apps use stylized mannequins without real muscles, and 2D pose tools stay flat. ATLAS bridges that exact gap."*

#### Slide 8｜Customer Needs Analysis: Meet Maya（6:45 – 7:45，1 分鐘）
- **負責段落**：Part 2（組員 A）
- **視覺建議**：左側放虛擬人物卡片（*Maya Lin, 20, Design Student & Self-Taught Illustrator*），右側以 2×2 四象限呈現舊作業《Understanding customer needs》升級版內容，用故事線串連。
- **顧客需求故事化表格（升級自組內作業）**：

| 象限（對齊 11/13 & 12/04） | Maya 的真實困境（升級版內容） |
| :--- | :--- |
| **Pain Points（痛點）** | 找好一張穿搭帥氣的動態參考照，卻因衣服與肌肉遮擋看不出骨盆旋轉與鎖骨斜度，畫出來的人體總是僵硬走形。 |
| **Observed Behaviors（觀察行為）** | 畫圖前先在 Pinterest、YouTube 與 3D 素材網翻找 40 分鐘「剛好同姿勢的裸體／素體模型」，最後找不到滿意的乾脆放棄或硬猜。 |
| **Desires & Motivations（渴望動機）** | 希望**直接上傳任何現成照片**，馬上看到底下準確的骨骼與肌肉走向，把時間花在真正練習畫畫、而不是找素材與盲猜。 |
| **Barriers & Challenges（阻礙挑戰）** | 實體人體素描課與專業 3D 軟體訂閱昂貴；醫學解剖圖譜太靜態且難與動態照片對應；沒有指導的初學者光靠肉眼難以透視衣物下的結構。 |

- **英文 Talking Points**：
  - *"To make this concrete, meet Maya—a 20-year-old design student and aspiring character artist."*
  - *"Her **observed behavior** is familiar to every young artist: before drawing a single line, she wastes 40 minutes scrolling through websites trying to find a 3D figure that matches her reference photo—often getting frustrated and quitting."*
  - *"Her **pain point** is simple: because muscles sit over bones and clothes cover both, she can't tell how the ribcage twists or how the shoulder connects."*
  - *"Her **barriers** are cost and complexity—hiring live models or subscribing to pro software is expensive, and static anatomy books don't match dynamic poses."*
  - *"What Maya **desires** is simple: upload any photo, peel back the layers, and build her drawing on real anatomy—not guesswork."*

#### Slide 9｜Competitor Matrix: Features & Positioning（7:45 – 8:35，50 秒）
- **負責段落**：Part 2（組員 A）
- **視覺建議**：結構清晰的多色比較表（高亮最後一列 **ATLAS v36.0**），用打勾／叉號＋簡短關鍵字呈現，避免字太小。
- **更新版競品矩陣（已修正舊作業過時弱點）**：

| Competitor | Features | Target Market | Strengths | Weaknesses | Opportunities |
| :--- | :--- | :--- | :--- | :--- | :--- |
| **BioDigital Human** | 靜態高精度醫學骨骼與肌肉圖譜，可逐層拆解器官與組織 | 醫學生、需要極高精度靜態參考的進階繪師 | 醫學權威度與器官完整度極高 | **無法匯入照片自動辨識姿勢**；無法即時依參考圖調整動作 | 與需要配合動態參考圖學習的初學者之間存在體驗斷層 |
| **CSP Pose Scanner** | 掃描照片在 Clip Studio Paint 畫布內生成動漫比例 3D 人偶 | 漫畫與插畫創作者（主要為日系動漫風） | 繪圖生態系完整、市佔率高、體型可調 | 僅單人偵測；**缺乏真實解剖骨骼與肌肉紋理**（僅表面人偶）；需付費軟體門檻 | 無法滿足寫實風格繪師與解剖學初學者的深度結構需求 |
| **PicLumen** | 網頁版照片關節偵測，生成 **2D** 骨架火柴人線與預設姿勢庫 | 需要快速 2D 姿勢參考的數位創作者 | 網頁操作快、前後對比清晰、內建姿勢庫 | **僅輸出平面 2D 線條**，無 360° 3D 旋轉與真實骨骼／肌肉解剖 | 適合初步抓動態，但無法解決透視與立體結構盲點 |
| **ATLAS (Ours, v36.0)** | 上傳照片 3 秒生成 **206 骨＋183 肌＋24 結締組織** 3D 模型，支援 360° 旋轉、圖層透明、資訊卡與生物力學微調 | **美術／設計學生與自學繪師**（需透視穿衣模特兒動態者） | **唯一結合「AI 照片轉 3D 姿勢」＋「完整三層醫學級解剖」＋「零安裝瀏覽器端隱私運算」** | **新品牌知名度尚待建立**；極端遮擋或多人重疊姿勢偶需手動滑桿微調 | 搶佔「免安裝、學生友善、寫實解剖入門」空白市場，延伸校園合作 |

- **英文 Talking Points**：
  - *"How does ATLAS compare against existing tools? We evaluated three major competitors."*
  - *"**BioDigital** offers amazing medical detail, yet it is static—it cannot detect poses from your reference photos."*
  - *"**Clip Studio Paint's Pose Scanner** detects poses into a drawing canvas, but it generates stylized anime mannequins with no real skeleton or muscle anatomy, and requires a paid license."*
  - *"**PicLumen** extracts poses fast in a browser, but only outputs flat 2D joint lines—you still can't rotate it 360 degrees."*
  - *"**ATLAS** is the only web-based solution combining instant photo-to-3D pose detection with all three layers—206 bones, 183 muscles, and 24 connective tissues—plus anatomical info cards. Our main weakness right now is low brand awareness as a new startup, which our promotion plan directly tackles."*

#### Slide 10｜Competitor Matrix: Pricing & Accessibility（8:35 – 9:10，35 秒）
- **負責段落**：Part 2（組員 A）
- **視覺建議**：依據 `11/20 Competitors.pdf` p.7–9 規範獨立呈現「價格與可近性比較表」，搭配圖示凸顯學生友善門檻。

| Competitor | Price Model（定價模式） | Cost & Accessibility Notes（使用者成本與門檻） |
| :--- | :--- | :--- |
| **BioDigital Human** | Freemium / 付費進階訂閱 | 進階解剖互動與完整組織模型需付費訂閱（專業／機構方案較高） |
| **CSP Pose Scanner** | 買斷授權或月費訂閱制 | 需購買或訂閱 Clip Studio Paint 主程式（桌面／平板綁定），無獨立免費網頁入口 |
| **PicLumen** | Freemium（點數／進階限制） | 基本免費但功能限於 2D 平面線條與預設生成，無 3D 解剖學習 |
| **ATLAS (Ours)** | **Freemium＋學生友善 VIP** | **核心 2D→3D 骨架、360° 視角與基礎圖層永久免費（零安裝開網頁即用）**；VIP 解鎖完整動態肌肉層、進階圖層管理與專案保存 |

- **英文 Talking Points**：
  - *"Pricing also decides whether students actually adopt a tool. BioDigital locks advanced controls behind subscriptions, Clip Studio Paint requires paying for a full drawing suite, and PicLumen only offers 2D outputs."*
  - *"ATLAS uses a student-friendly **Freemium** model: core 2D-to-3D skeletal reconstruction runs free in any browser with zero installation, while our affordable VIP tier unlocks full dynamic muscle layers and advanced studio presets."*

#### Slide 11｜Strategic Summary: SWOT Analysis（9:10 – 9:45，35 秒）
- **負責段落**：Part 2（組員 A）
- **視覺建議**：乾淨 2×2 卡片（不複製 Slide 9 長句，每格 2 個極短關鍵點），作為 Part 2 → Part 3 策略收斂橋樑。

| **Strengths（內部優勢）** | **Weaknesses（內部劣勢）** |
| :--- | :--- |
| • 三層醫學級解剖＋生物力學約束＋即時 2D→3D 唯一整合<br>• 100% 瀏覽器端運算（零安裝、高隱私、低伺服器負擔） | • 新創品牌初期聲量低<br>• 極端衣物遮擋或多人交互姿勢仍需手動微調滑桿 |
| **Opportunities（外部機會）** | **Threats（外部威脅）** |
| • 數位插畫／Webtoon／獨立遊戲自學人口爆發<br>• 美術院校與線上課程的 B2B 教具導入需求 | • 大型繪圖軟體（如 CSP）未來可能加入解剖圖層<br>• 生成式 AI 直接產圖對基礎素描練習意願的衝擊 |

- **英文 Talking Points**：
  - *"To summarize our market position in one SWOT snapshot: our biggest **strength** is combining instant 3D pose tracking with 3-layer medical anatomy directly in the browser—at near-zero server cost."*
  - *"Our **weakness** is early-stage awareness, and our **threat** is big incumbents adding similar features or generative AI tempting students to skip fundamentals."*
  - *"Yet our **opportunity** is massive: partnering with campuses and art communities to make ATLAS the go-to learning standard."*
  - 接 **Part 2 → Part 3 交棒語**。

---

### Part 3：組員 B — 待認領（9:45 – 15:00，共 5 分 15 秒）

#### Slide 12｜Brand Voice: Our Slogan（9:45 – 10:15，30 秒）
- **負責段落**：Part 3（組員 B）
- **視覺建議**：大字置中展示主標語 **"Don't just imagine. Anchor your art."**（符合 12/04 簡報 p.12：6 個字、祈使主動動詞、強烈對比），右下角小字附備用標語（*Backup Slogan: "See Beneath. Draw Beyond."*）。
- **英文 Talking Points（套用 12/04 老師指定句型 p.15）**：
  - *"To give our brand a voice that sticks with Sharks and young artists, our final slogan is: **'Don't just imagine. Anchor your art.'**"*
  - *"Following a backup option—**'See Beneath. Draw Beyond.'**—our main slogan tells customers that **great figure drawing shouldn't rely on guesswork; ATLAS gives every stroke a real anatomical foundation**."*

#### Slide 13｜Promotional Strategy Core（10:15 – 11:15，1 分鐘）
- **負責段落**：Part 3（組員 B）
- **視覺建議**：四宮格卡片呈現升級版 `Promotional strategy G8` 核心：Awareness Goal / Engagement Goal / Key Message / UVP。

| 行銷要素（對齊 11/27 p.4–10） | 升級版核心內容（整合骨骼＋肌肉分層優勢） |
| :--- | :--- |
| **Awareness Goal**<br>*(What we want people to KNOW)* | Art beginners can turn any reference photo into an interactive 3D skeletal & muscular model in under 3 seconds—instead of wasting 40 minutes searching for nude references. |
| **Engagement Goal**<br>*(What we want people to DO)* | Open the ATLAS web app, upload a dynamic pose photo, peel through the muscle and bone layers, and redeem **`TK888`** for a 30-day VIP trial. |
| **Key Message** | *"Great art doesn't have to start from a blank page. Build your drawings on solid anatomical references, not thin air."* |
| **UVP (Unique Value Proposition)** | **The only browser-based studio that instantly converts any photo into a customizable 3-layer anatomical rig (206 bones, 183 muscles, 24 connective tissues)**—replacing tedious 3D searches and flat 2D lines. |

- **英文 Talking Points**：
  - *"Our promotional strategy starts with two clear goals: for **awareness**, we want beginners to know they no longer need to spend 40 minutes hunting for nude 3D models. For **engagement**, we drive them straight into our browser demo with zero downloads."*
  - *"Our **UVP** is crystal clear: ATLAS is the only free-to-start web studio turning any photo into a 3-layer anatomical rig in under three seconds."*

#### Slide 14｜Promotional Channels & Rationale（11:15 – 12:30，1 分 15 秒）
- **負責段落**：Part 3（組員 B）
- **視覺建議**：依據 `11/27 promotion.pdf` p.11–16 四大推廣管道製作四欄卡片（Channel / Action Idea / Rationale），搭配社群貼文與校園海報 Mockup 縮圖。

| 推廣管道（11/27 規定） | 具體執行內容（Action Idea） | 選擇理由（Rationale） |
| :--- | :--- | :--- |
| **1. Social Media**<br>*(IG / TikTok / Threads)* | 發起 `#AnchorYourArt` 挑戰貼文：放「困難透視參考圖 → 3 秒生成 3D 骨架＋肌肉剝離 → 學生完稿」對比圖卡與限動投票 | 零廣告門檻、高度視覺化，直接觸及 16–25 歲滑 IG/TikTok 找靈感的數位原生代繪師 |
| **2. Flyers / Posters**<br>*(校園與美術場域)* | 在大學設計／美術系館、高中美術班、畫室與美術社公告欄張貼 A3 海報，印上「掃碼立刻拆解你的參考圖」QR Code 與 `TK888` 試用碼 | 實體場域停留時間長，精準攔截正在寫生或交作業的高意圖學生族群 |
| **3. Short Promo Videos**<br>*(30–60 秒短影音)* | 拍「Maya 找圖找到崩潰 vs. 用 ATLAS 3 秒還原肌肉骨骼」Before/After 劇情短片，嵌入社群與簡報頁 | 短影音能在前 3 秒抓住注意力，直觀呈現動態 3D 旋轉與剝離效果 |
| **4. Events & Live Demos**<br>*(校園工作坊＋現場體驗)* | 與大學插畫社合作「15 分鐘動態速寫解剖工作坊」，並於 **Shark Tank 現場提供 QR Code 即時試用** | 互動式工具靠「親手滑動、旋轉、剝離肌肉」最能瞬間建立信任與口碑分享 |

- **英文 Talking Points**：
  - *"To reach Maya and thousands like her efficiently, we focus on four high-ROI channels:"*
  - *"First, **Social Media**—Instagram Reels, TikTok, and Threads—using '#AnchorYourArt' before-and-after posts that match young artists' daily browsing habits at near-zero cost."*
  - *"Second, **Campus Flyers & Posters** with QR codes placed right inside university art departments, drawing clubs, and art supply stores where students struggle with assignments."*
  - *"Third, **30-to-60-second Promo Videos** showing the dramatic shift from guessing flat clothes to orbiting real 3D muscles and bones."*
  - *"Fourth, **Live Demos & Campus Workshops**—because once an artist rotates a model with their own fingers, they immediately get why ATLAS works."*

#### Slide 15｜Business Model & Social Impact（12:30 – 13:30，1 分鐘）
- **負責段落**：Part 3（組員 B）
- **視覺建議**：左側為「三層變現模式（Freemium / Student VIP / Campus B2B）」，右側為「Educational & Social Impact（誰受益、如何改變）」。
- **商業模式設計**：
  1. **Free Tier（免費獲客引擎）**：瀏覽器端 2D→3D 206 塊骨骼還原、基礎 360° 視角與部位開關（完全免費、免註冊即可體驗）。
  2. **ATLAS VIP（學生友善訂閱制）**：**US$2.99 / 月（學生價）** 或 **US$4.99 / 月（標準價）**（折合台幣約 NT$95–160/月），解鎖 **183 組動態肌肉與 24 組結締組織完整圖層**、多頭身比例切換、手勢預設、深色畫室與高解析無浮水印參考圖匯出。
  3. **B2B Education Licensing（校園／畫室授權）**：以每學期班級包套授權給高中美術班、大學設計系與線上繪畫課程平台（例如老師統一批改作業與課堂演示）。
- **英文 Talking Points**：
  - *"How do we turn this into a business? Through a three-tier model:"*
  - *"**Free** gets artists hooked: anyone can upload a photo and get the 206-bone rig in their browser."*
  - *"**Student-friendly VIP**—at just **$2.99 a month** for students, less than one bubble tea—unlocks all 183 dynamic muscles, 24 connective tissues, custom body ratios, and dark studio exports."*
  - *"Third, **B2B Education Licenses** for art schools and online illustration courses."*
  - *"And look at the **Impact**: instead of paying hundreds of dollars for figure-drawing sessions or pricey software, any student anywhere with a browser can learn true human anatomy safely and affordably."*

#### Slide 16｜Business Projections & The Shark Tank Ask（13:30 – 14:20，50 秒）
- **負責段落**：Part 3（組員 B）
- **視覺建議**：簡潔透明的 3 年成長預估表 ＋ 右側醒目「Shark Tank Ask 募資卡（含資金用途圓餅／條列）」。
- **模擬新創 3 年營運預估表（Mock Startup Projections，註：數字可依組內共識微調）**：

| 指標 | Year 1（校園啟動期） | Year 2（社群擴張期） | Year 3（平台規模化） |
| :--- | :---: | :---: | :---: |
| **免費月活躍用戶（MAU）** | 5,000 人 | 25,000 人 | 80,000 人 |
| **付費 VIP 轉換率（目標）** | 5%（250 人） | 7%（1,750 人） | 8%（6,400 人） |
| **B2B 合作校系／畫室** | 3 所試點 | 15 所 | 40 所 |
| **預估年營收（USD / NTD）** | ~US$10,500（約 NT$33 萬） | ~US$75,000（約 NT$240 萬） | ~US$270,000（約 NT$860 萬） |
| **營運成本優勢** | AI 與 WebGL 全於用戶瀏覽器端運行，**邊際運算成本趨近於零**，毛利率極高 | 同左（雲端僅需輕量帳號與貼圖快取） | 規模效應顯著 |

- **Shark Tank Ask（建議設定，組內可微調）**：
  - **尋求投資**：**NT$300,000（約 US$10,000）換取 10% 股權**（Seed Stage）。
  - **資金用途（Use of Funds）**：
    - **40%** 技術優化（行動端平板觸控體驗、多角色與進階手腳細節）
    - **35%** 校園與 KOL 行銷推廣（藝術插畫創作者合作與大專院校工作坊）
    - **25%** 雲端會員系統與 B2B 教育版開發
- **英文 Talking Points**：
  - *"Because ATLAS runs AI pose detection and 3D rendering locally inside the user's browser, our server cost per user is near zero—giving us high gross margins."*
  - *"In **Year 1**, targeting 5,000 monthly users across Taiwan campuses with just a 5% VIP conversion and 3 pilot schools generates roughly **$10,500** in revenue—scaling past **$270,000** by Year 3 as we expand globally."*
  - *"Today, Sharks, we are asking for **$10,000 USD (NT$300,000) for a 10% stake** in ATLAS: 40% to optimize mobile/iPad drawing workflows, 35% for art-community & campus marketing, and 25% for user accounts and school licensing."*

#### Slide 17｜Core Call-to-Action & Closing（14:20 – 15:00，40 秒）
- **負責段落**：Part 3（組員 B）
- **視覺建議**：大號可掃描 QR Code（連向你們部署的 ATLAS Web App）、醒目優惠碼卡片 **`TK888 — 30 Days Free VIP`**、品牌 Logo 與主標語 **"Don't just imagine. Anchor your art."**。
- **英文 Talking Points**：
  - *"Before we finish, here is our **Call to Action** for every Shark and artist in this room:"*
  - *"Scan the QR code on screen, visit our web app right now, and enter promo code **'TK888'** to unlock **30 days of ATLAS VIP for free**."*
  - *"Join us in making anatomy accessible to every aspiring artist. **Don't just imagine. Anchor your art.** Thank you—we are ready for your questions!"*

---

## 4. 5 分鐘 Q&A 攻防預擬題庫（Sharks 常見犀利問題）

> **策略**：由最熟悉該段落的組員優先接球主答（控制在 25–35 秒內），另一位組員可視情況補一句亮點，展現團隊默契。

| # | Sharks 可能問題（English） | 建議主答人 | 英文回答重點（Key Talking Points） |
| :-: | :--- | :---: | :--- |
| **1** | **Why wouldn't users just upload photos to ChatGPT or use AI image generators instead?** | **Part 1 / Part 2** | *"AI generators create finished pixels for you, not skill. Art students and illustrators still need to learn structure and draw in their own style—ATLAS teaches them **why** the body moves that way rather than replacing the artist."* |
| **2** | **What happens to user privacy when they upload reference photos?** | **Part 2** *(Demo)* | *"Great question! Unlike cloud AI tools, ATLAS runs MediaPipe pose detection **100% locally inside the user's browser**. Photos never leave their device or hit our servers—which protects privacy and keeps our server costs near zero."* |
| **3** | **What if the model in the photo wears baggy clothes or is partially occluded?** | **Part 1 / Part 2** | *"That's why we built **biomechanical pose tuning** and **2D landmark overlays**. Even if a sleeve hides an arm, AI estimates the base pose and the artist can fine-tune joint roll, pitch, and yaw in seconds—without breaking anatomical limits."* |
| **4** | **Why wouldn't Clip Studio Paint (CSP) just add muscles and crush you?** | **Part 2** *(Competitors)* | *"CSP is a heavy paid desktop/tablet suite built for comic production, so it keeps stylized anime mannequins for speed. ATLAS focuses on **zero-install browser accessibility** and **medical-grade 3-layer anatomy**—serving beginners and students long before they buy pro suites."* |
| **5** | **Is your anatomy medically accurate, or just approximate 3D shapes?** | **Part 1 / Part 2** | *"Our 206 bones and 183 muscles are derived from open-source **CT-scan anatomical datasets (BodyParts3D / Z-Anatomy)**, paired with real constraints like scapulohumeral rhythm and radius-ulna forearm crossover."* |
| **6** | **Why would students pay $2.99/month if the skeleton is free?** | **Part 3** *(Business)* | *"Beginners start free with the 206-bone rig to hook into the workflow. Once they advance to shading, volume, and character design, **183 dynamic muscles, 24 connective tissues, proportion presets, and clean exports** become essential—giving a natural upgrade path."* |
| **7** | **How did you arrive at your Year 1 numbers and $10,000 Ask?** | **Part 3** *(Business)* | *"We kept Year 1 conservative: reaching 5,000 MAU via university art departments and viral `#AnchorYourArt` reels, converting 5% to VIP plus 3 pilot school licenses. Since browser-side processing avoids heavy GPU server bills, $10,000 goes straight into growth and iPad/mobile polish."* |
| **8** | **Does it work on iPad / phones, since many digital artists draw on iPad?** | **Part 2 / Part 3** | *"Because ATLAS is built on standard WebGL in the browser, it already opens without installation across devices—and **40% of our Shark Tank Ask** is dedicated specifically to optimizing touch gestures and mobile/iPad responsiveness."* |
| **9** | **What is on your product roadmap after Shark Tank?** | **Part 1 / Part 3** | *"Next milestones are multi-person interaction poses, detailed hand/foot gesture presets, user pose-library cloud saving for VIPs, and a teacher dashboard for B2B art classrooms."* |

---

## 5. 12/4 – 12/10 考前倒數籌備檢核表

- [ ] **認領 Part 2 與 Part 3**：劉晉維與洪聖育從本文件決定各自負責 Part 2 或 Part 3，並將個人英文逐字稿（建議每人 500–650 字，符合 5 分鐘自然語速）填入共同簡報備忘稿。
- [ ] **林智偉確認 Slide 2 補強**：請 Louis 確認加上 30 秒 Logo 設計說明（彩色版＋黑白版），與原本 350 字講稿合計約 4 分 15 秒。
- [ ] **匯出 Logo 雙版本**：準備 ATLAS Logo **彩色版**與**黑白單色版** PNG/SVG（符合 12/04 簡報 p.9 規定）。
- [ ] **選定並測試 Live Demo 參考圖＋錄製備援影片**：找 1 張構圖張力強、有局部衣物遮擋且 100% 測試過不會誤判的模特兒照片；同時用螢幕錄影錄好一段 **90 秒完整 Demo MP4** 嵌在隱藏投影片以防斷網。
- [ ] **部署測試網址與生成 QR Code**：確認現場使用的 GitHub Pages（或本地伺服器）網址穩定可用，並產生測試可掃的 QR Code 放上 Slide 17。
- [ ] **全組計時彩排至少 2 次**：拿碼表測試 `Part 1 (4:15) + Part 2 (5:30) + Part 3 (5:15) = 15:00` 總時長，以及 5 分鐘 Q&A 搶答分工。
