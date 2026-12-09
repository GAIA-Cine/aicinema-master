# Happy Wan 與 Higgsfield 適配

## 即時查詢優先

Happy Wan 是阿里巴巴 2026-12-07 前後推出的影片模型（一次最長 45 秒、原生聲音、最多 70 個參考）。Higgsfield 有三個介面，規則不完全相同：本 skill 使用的工具 wrapper／CLI、open.higgsfield.ai 的 Open API、以及阿里雲原生 API。以下為 2026-12-09 的快照，不是永久限制；每次工作仍查當前 schema 與報價，並註明依據的是哪個介面。

| 項目 | Higgsfield CLI（`model get`／`generate cost` 實測） | 阿里雲原生 API（對照用） |
|---|---|---|
| 模型ID | happy_wan、happy_wan_prime | happywan、happywan-prime、happywan-prime-us |
| 模式 | mode：generate（預設）、video_edit、video_extend | reference_task_type：auto、reference、edit、extend |
| generate 內分流 | 無素材＝文生；start_image／end_image＝Frames；image／video／audio_references＝References | first_frame／last_frame；reference_image／video／audio |
| 片長 | 2–45整數秒，預設5；拒絕 -1、1、46（generate 實測；video_edit 的 -1 由 Codex 審查以帶影片試算確認被拒） | 2–45或-1智慧時長（預設-1）；edit必須-1 |
| 解析度 | 480p／720p／1080p，預設720p；無4k | 同三檔，預設1080P |
| 畫幅 | auto、21:9、16:9、4:3、1:1、3:4、9:16 | adaptive＋同六種；edit／extend必須adaptive |
| 聲音 | generate_audio，預設開 | audio 開關同價 |
| fps | 無欄位 | 文件寫輸出24fps |
| prompt | Open API 頁：1–25,000字元 | 超過自動截斷 |
| seed／negative_prompt | 無；CLI 回報 unknown params | 無 |

Open API 的 Edit 頁寫 duration「只收 -1」，CLI 卻拒絕 -1；兩介面不同，照實際使用的介面填。

**素材限制**：Higgsfield（部落格＋schema）只確認數量與合計：圖≤50、影片≤10、聲音≤10，影片與聲音各自合計≤45秒，總數≤70。每個檔案的規格只見於阿里雲：影片與聲音每段2–45秒；圖每邊240–8000px、長寬比≤8:1、≤30MB；影片≤200MB、24–60fps；聲音 wav／mp3、≤15MB。Higgsfield 未公開檔案規格，預設照阿里雲準備。

**Higgsfield 規則（schema 內建）**：首尾格不可與任何參考素材並用；video_edit 須恰一支影片且無首尾格；video_extend 須有來源影片，且不收首尾格、圖、聲。Higgsfield 部落格說 Edit／Extend 都可加圖與聲，與 extend schema 衝突，以 schema 為準。

**Prime**：阿里雲稱為「fast version」，能力相同、較快；官方未宣稱畫質較好。2026-12-09 報價：5秒720p 標準10 credits、Prime 15；1080p 標準20。部落格 12-07 寫 17.5／23.75，已過期。Prime 只在使用者選擇或趕時間時用，不因「最好」自行升級。

## 普通生成

- 依需要選 Frames 或 References，兩者擇一；混用會被拒，不能靠刪一張圖默默改路線。
- 片長填整數，不送 -1。阿里雲的智慧時長在 Higgsfield 不可用；需要按聲音定長時，先量參考音長再填。
- 畫幅明確填寫，auto 交由模型決定，可能與已定構圖不同。
- 45 秒只是 API 上限。長片仍依[需求與時間](brief-and-feasibility.md)排節拍；排不下就拆鏡，不擠進單次生成。

**合約與送出**：`validate_shot.py` 只驗 happy_wan／happy_wan_prime 的 generate，settings 只收 model、mode、duration、resolution、aspect_ratio、generate_audio、count。驗證器輸出的請求是工具 wrapper 格式（medias 角色＋count），與 Seedance 相同。改用 CLI 送出時需轉換：start_image→`--start-image`、end_image→`--end-image`、image→`--image-references`、video→`--video-references`、audio→`--audio-references`，順序不變，並去掉 count（CLI 不收）。PASS 不涵蓋這步轉換；送出前用同一組參數跑 `higgsfield generate cost`，確認被接受且報價相符。edit、extend 依下文人工核對。

## Prompt 寫法：與 Seedance 的差異

骨架仍用[編譯](prompt-compiler.md)的五段。Happy Wan 長片另依下列格式：

1. **概要**：一句定題材、片長、核心事件與結果。
2. **素材綁定**：逐一寫每個素材取什麼、不取什麼（例：「只取人物外貌與服裝，不保留四宮格排版、分隔線與灰底」）。已能從素材看出的外貌不再重寫。Higgsfield 以 @ 標記（`@Image1`／`@Video1`／`@Audio1`），阿里雲原生 API 範例則寫 `Image 1`／`Video 1`；兩者都按各類型的送出順序編號，與實際陣列一致。
3. **整體設定**：固定空間參照（門、窗、桌等實體位置，加人物初始位置與朝向），人物（年齡、外觀、聲線、語言、口音），光（先定光源方向與冷暖），聲音基調，排除項。
4. **分段**：每段寫時間範圍、景別與運鏡（起點 → 怎麼動 → 停在哪）、事件與表演、聲音。Higgsfield 部落格建議最後一段剛好結束於所選片長（例：30秒片止於 30 秒）：提早結束，動作會被拉長；超出則動作融在一起或物體變形。

以下是第三方整理（feis、EachLabs，稱出自阿里雲釘釘官方指南，本包未能核實），屬可選經驗法則，不是模型規格：

- **時間碼**：一般用整數秒；只有硬切、交接或台詞卡點才用 0.1 秒。單段常見 4–6 秒，長短交替；段數由事件決定。
- **聲音標記**：feis／EachLabs 用台詞「」、音效{ }、非語言聲音「<輕笑>」、畫面文字 " "；Runware、fal 與阿里雲範例則用一般引號 `說："…"`。不保證模型會把 { } 解讀為音效。同一份 prompt 只用一套，並看成片確認。不要沿用 Seedance 2.5 以 {} 標台詞的寫法，兩邊慣例相反。
- **台詞定義**：說話人＋情緒強度＋意圖＋語速＋音量，再接台詞原文；內心獨白註明「嘴唇不動、不做嘴形同步」。
- **台詞密度**：中文約≤10字／秒，文戲約4–6字／秒；英文約≤5詞／秒。超過就刪台詞或拉長該段，不加快語速硬塞。
- **質感**：避免「8K、超寫實、照片級、毛孔清晰」，改寫具體光源、漫射光與霧面膚質。

通用原則：

- **排除項**：沒有 negative_prompt 欄位，排除寫在相關句旁或結尾（無字幕、無浮水印、無背景音樂）。不要開頭寫「不切鏡」，後面又安排切鏡。
- **跨鏡空間**：正反打少用「畫面左右」，改用固定實體與朝向，見[參考與空間](references-and-spatial.md)。

## 編輯與延伸

- **video_edit**：一支來源影片，可另附圖與聲音作替換來源。Open API 與部落格說輸出長度跟隨來源（阿里雲另註可能短約 0.2 秒）、畫幅跟隨來源；CLI 仍要求填 2–45 整數，實際長度以成片為準。prompt 開頭寫「編輯 @Video1：」，每項修改一句，用時間（「0–5秒」）、鏡號（「第3鏡」）或事件（「男人站起來時」）指定目標，最後寫保留句：「其餘人物、動作、攝影與聲音不變」。
- **video_extend**：Higgsfield 只記載向後接續；duration 是新增段長，來源秒數也計費。prompt 寫「從 @Video1 最後一格接續，同一連續鏡頭不切」，只描述新內容與聲音如何延續。向前或雙向延伸只見於阿里雲原生 API，Higgsfield 未驗證。是否只回傳新段、需否自行接合，以實際結果為準。
- 複刻參考音樂時片長等於音訊長度，是第三方建議，未經驗證；Higgsfield 片長只收整數，小數音長無法完全對齊。

## 參考、路由與費用

參考權限、衝突與首尾格相容性同 [Seedance 適配](seedance-higgsfield.md)〈參考媒體〉段；多參考上限只是容量，少量清楚的素材優先。報價、授權、提交、狀態恢復與驗收依[執行與驗收](execution-and-qc.md)；每次以 `higgsfield generate cost` 的實際報價為準。參考影片會增加費用，因為輸入秒數也計價。

快照見 assets/model-snapshot-happywan-2026-12-09.json（只存 `model get` 回應）。來源與未查證項目見 [sources.md](sources.md)。
