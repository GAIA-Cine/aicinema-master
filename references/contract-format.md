# 鏡頭合約 v4｜宣告資料、身分綁定與驗證邊界

## 目錄

- [用途與執行](#用途與執行)
- [基本欄位](#基本欄位)
- [時間預算](#時間預算)
- [生活行為](#生活行為)
- [空間拓撲](#空間拓撲)
- [可選的門口與物件身分](#可選的門口與物件身分)
- [證據完整度](#證據完整度)
- [綁定實際請求與重試基準](#綁定實際請求與重試基準)
- [授權紀錄與版本指紋](#授權紀錄與版本指紋)
- [相容性與限制](#相容性與限制)

## 用途與執行

合約是鏡頭計畫的可檢查資料，**不是供應商 API payload、生成許可或成片驗收證書**。英文鍵值供程式協作；描述、決策及錯誤訊息用繁體中文。從 `assets/templates/shot-contract.json` 複製開始。模板明確標示 `example_only:true`、`approval.status:review_only`，所有審查為 pending，沒有捏造的素材證據或授權。人物、狀態、相機、模型、片長與輸出規格均待填；null／空白不代表預設或零耗時。先依當前鏡頭填妥，再執行 plan；原封不動的空白模板應被拒絕。每份合約 count=1 是單次請求紀錄的邊界，不是多鏡專案的數量限制。

在技能根目錄執行：

```sh
python scripts/validate_shot.py --stage plan your-shot.json
python scripts/validate_shot.py --fingerprint your-shot.json
python scripts/validate_shot.py --stage submit your-shot.json --request outbound.json --baseline scene-baseline.json --receipt preflight-receipt.json
python -m unittest discover -s tests -p 'test_*.py'
```

`plan` 檢查結構與宣告內的矛盾，未完成紀錄多數以 NOTE 呈現。`submit` 另外核對精確請求、hard lock 覆蓋及目前素材／證據檔案；重試須保留既有場景基準。**PASS 仍不代表像素或成片正確**。腳本不解碼／辨識媒體、不連網、不生成、不付費、不送出工作；會讀取明列檔案的 bytes 來核對 SHA256。它也無法認證使用者、真實授權、報價、prompt 語義或視覺觀察。CLI 成功退出碼為 0，驗證不符為 1，檔案／JSON 無法讀取為 2。

何時使用完整合約、人工審查及報價／送出順序，統一依[執行與驗收](execution-and-qc.md)。此文件只定義資料與工具行為；不能為取得 PASS 增添無關素材、改變任務或補造證據。

`tests/fixtures/taxi-v12-contract.json`、`taxi-v13-contract.json`、`taxi-v14-contract.json` 僅保留歷史回歸測資。它們不是現行製作合約、已核定鏡頭或可直接提交的範例；不要沿用其中的情節、素材或測試紀錄。

## 基本欄位

| 欄位 | 寫法與檢查 |
| --- | --- |
| `contract_version` | 新合約用 4。v2／v3 僅供歷史 plan 回顧；正式資料檢查需遷移 v4。技能版本與合約版本分開。 |
| `shot_id`、`example_only` | 填唯一鏡頭標籤；範例保持 true。submit 拒絕範例及計畫內容中的 `REPLACE_ME`。 |
| `source` | `screenplay_revision`、`scene`、`shot_boundary` 記劇本版本、場次、鏡頭邊界。字串非空不等於來源真實。 |
| `duration_seconds` | 鏡頭提案長度。`blockout_duration_locked:true` 時，`blockout_duration_seconds` 必須等於已列影片時間主控的量測值及鏡頭長度。未量測不要寫成已鎖定。 |
| `camera` | `authority`、`blocking_authority`、`timing_authority` 分別唯一主控 camera、blocking、duration；填有效 alias 或 `director`。`locked`、`cuts`、`framing` 明示取景。固定單鏡頭不可含切鏡。 |
| `settings` | 記完整 model、mode、duration、resolution、aspect_ratio、bitrate_mode、generate_audio、count；每份合約只允許一個輸出。模型限制是程式內的規格快照，仍須另查實際工具 schema。2.5 一般完整生成明列 `draft:false`；2.0 不帶此欄。Happy Wan（`happy_wan`／`happy_wan_prime`，mode `generate`）不帶 `bitrate_mode` 與 `draft`，不支援 4k。 |
| `references` | 依實際附件順序列 alias、role、asset_id、confirmed、confirmation_evidence、controls、excludes；submit 另填與真正上傳版本一致的 local_path 及 sha256。同類型從 `@Image1`、`@Video1`、`@Audio1` 起編號，首尾圖計入 image。影片／聲音記已量測秒數。主控領域不可同時出現在 excludes；狀態與證據欄位必須忠實記錄已取得的資料。 |
| `required_entities`、`initial_state` | 列全重要實體與首格狀態；狀態鍵為 `entity.field`，恰一個點，值限有限 JSON 純量。無人物鏡頭也保留實際環境或物件實體。 |
| `invariants` | 初始及每個節拍末均不可改變的狀態。 |
| `beats` | 連續、無重疊或缺口的時間窗；`requires` 查節拍開始狀態，`sets` 是完成時狀態。同一節拍的多個 sets 同時更新，不能用稍後才成立的條件解鎖先前動作；重要先後關係拆成節拍。 |
| `timing` | 明列每項行動的耗時區間、依賴、獨占資源、實際規劃窗口與證據層級；與beats綁定，不能靠縮短窗口假造可行性。詳見下節。 |
| `guards` | 狀態 `key` 轉為 `to` 時，獨立檢查轉換前的 `from`（如有）、`requires` 及要求的 `occurrences`；不靠節拍作者自行省略前置條件。 |
| `state_rules` | 每個狀態快照的 if/then：`when` 成立，`must` 也須成立。只檢查明列關係。 |
| `required_final_state`、`bridge` | 列片尾必要條件；`bridge.incoming`／`outgoing` 記前後鏡頭的交接鍵值。無交接可留空並在審查說明；跨鏡真實資料仍須另比對。 |
| `hard_locks`、`risks` | 寫真正不可變要求；風險用 critical/noncritical 及 open/resolved/accepted_risk。重大風險未 resolved 時 submit 不通過；處置必須有來源紀錄，不能以自填字串冒充已解決。 |
| `prompt`、`destination` | 存實際完整 prompt 及非秘密的目標帳號／工作區／資料夾。submit 的 destination.account_id 要與 outbound envelope 的 account 完全一致；名稱標籤另存 account。程式查 alias 及精確請求內容，不理解整段文字是否符合劇本或因果。 |
| `review` | 各項 status 與 evidence 是審查的宣告紀錄；無法實際檢查時保持 pending。至少涵蓋 source、reference_identity、camera_and_blocking、action_feasibility、prompt_consistency、live_schema、cross_shot_continuity，以及 v3 起的 behavior_realism、v4 的 spatial_integrity。 |

未知模型及編輯、延伸、草稿／定稿工作不在此腳本的完整一般生成驗證範圍，不能從此版 PASS 推論供應商接受。

本合約的 canonical alias 格式只適用於實際支援它的 provider adapter。先保留原平台有效 token；只有已核實 adapter 確實要求／映射上述別名時才採用。若真實請求無法不失真地表達於此 schema，依執行模組作等效人工核對並保留未經 validator PASS 的狀態；不能驗一份改名替身，再送另一份原 token 請求。

## 時間預算

3.2加入timing，仍使用contract_version:4。歷史plan未含此欄仍可回顧；正式submit需補上。先按[需求審查與可行性](brief-and-feasibility.md)取得估計／觀測，再填數值，不以已分配窗口反過來當動作耗時證據。

| 欄位 | 意義與檢查 |
|---|---|
| timing.basis | 非空字串，交代本次時間依據、指定自然／風格化速度及尚有何種限制 |
| timing.actions | 必要動作與等待／片尾落定；每項id唯一。不可省略已要求事件來縮短路徑 |
| beat_id | 完整合約必填且存在；每個beat至少有一項timing action，行動窗口需落在其所屬beat內 |
| duration_range_seconds | [min,max]，單位秒。下界／上界可null表示未知；未知不作零秒完成。必須記真實估計範圍，不將窗口長度自動複製為已量測耗時 |
| after | 必須先完成的action IDs；可空但不能有不存在的ID或循環依賴 |
| exclusive_resources | 真正獨占資源名稱，如actor_a.left_hand或entry_a；可空。程式只檢查列出的資源，不從任意狀態字串推測手占用 |
| start、end | 擬排定窗口，不是動作已成功完成的證據。未排定可null；同一資源不可時間重疊，前置動作須已結束 |
| evidence | kind為observed／rehearsal／estimate；source寫來源／紀錄／明示估計，note寫實際依據與限制。名稱相同不代表經工具認證 |

在技能目錄執行：

    python scripts/check_timing.py your-shot.json
    python scripts/check_timing.py timing-only.json --duration 15 --stage submit

完整合約使用自身duration_seconds與beats；不得以CLI另覆寫片長。工具不寫檔、不連網、不生成，JSON報告含status、critical_path_seconds、scheduled_end_seconds、errors、unresolved及notes。完整合約的validate_shot自動調用同樣檢查。

依明列after及已排定同資源先後計算最長依賴路徑；不搜尋最佳排程。並行獨立事件不全數相加。等待、反應及末態停留要自己列入；省略的事件／資源無法由工具補回。

| status | 意義與處理 |
|---|---|
| overrun | 已知下界超出片長、分配窗口小於已列最低耗時，或排程超出鏡頭；兩階段都FAIL |
| uncertain | 關鍵資料未知、上界無法容納，或有排程／格式問題。查errors與unresolved；前者兩階段FAIL，後者plan為NOTE、submit為FAIL |
| fits_estimate | 保守範圍與已列資源排得下，但含估計；可完成資料檢查，不能稱已試演 |
| supported_on_record | 所記來源均為觀測／試演且範圍排得下；工具未認證來源或真實表演，也不保證生成結果 |

來源字串、估計值及資源是否完整仍需人工核對。作者若把原本2秒的動作改填0.01秒，程式不會理解它是關門還是瞬間燈亮；不能把這種填表當可行性證據。最終需要用實際鏡頭演法與輸出觀看驗證。

## 生活行為

v3 引入 `behavior`，v4 保留；全部內容納入計畫指紋。

- `entity_kinds` 完整對應 `required_entities`，類型為 actor、prop、vehicle、environment。每位 actor 均列於 `cast`，包含前／背景 `role`、`objective`、`attention`、`baseline`、`rationale`。安靜等待可以成立，不強迫每人一直做動作。
- `actions` 覆蓋全部有意義節拍及每位角色，含 `beat_id`、`entity`、`action`、`purpose`、`trigger`、`rationale`、`alternative`。目的為 practical、relational、emotional、cultural、narrative、observation、rest 或 environmental。無人鏡頭可記環境實體的活動。
- `reversal_keys` 補列應檢查反轉的狀態；prop 的 state、holder、location、worn 自動納入。連續 A→B→A 需對應 `reversal_reviews`，記 key、first_beat、return_beat、decision:justified、purpose、trigger、rationale、alternative、evidence。合理開關門、喝完放回可以成立；不是看到任何反轉就禁止。
- `introduced_props` 只列新增道具，記 entity、status（verified/approved_design/unverified）、basis、initial_access；unverified 在 submit 會成為未完成項。道具是否漏列、年代與可及性是否可信，仍須實際查證。
- `review.behavior_realism` 記逐句對照行為、人物、距離、年代與替代方案的結果。程式不能自動判斷生活感或表演自然度。

## 空間拓撲

`spatial` 是 v4 必要物件；沒有適用綁定時相關陣列可空，不要為空景硬加車輛或人物。

- `anchors`：唯一 id、kind、owner（已列實體或 world）、frame（entity_local/world）、source（alias 或 director）、evidence。原類型為 seat、control、surface、zone、threshold、rest；可選身分擴充新增 hinge、contact。座位／控制件採實體局部座標，control 另以 `control_for` 指向同 owner 的 seat。
- `occupancies`：actor、vehicle、seat_key、seat、control、vacant、when、evidence。非操作者的 control 可 null；操作者不可省略已列控制件。vacant 每項含 seat 與車輛 occupant_key，空位值為 JSON null。逐適用快照查座位、控制件、空位與重複占用。
- `supports`：entity、contact_keys、allowed_surfaces、when、evidence。接觸點鍵屬於同一實體，支撐面是已列 surface。逐適用快照檢查每個接觸點。實際應有幾個接觸點與幾何位置仍須人工核對。
- `vehicle_reviews`：每個 vehicle 記 entity、occupancy、support、evidence；occupancy/support 填 bound 或 not_applicable，須與已列綁定一致。真實不適用才填 not_applicable，不能用來隱藏重要接觸。
- `review.spatial_integrity`：記實際空間審查。空白條件 `when:{}` 代表全程；非空條件須至少在一個快照成立，避免從未啟用的規則形同虛設。

## 可選的門口與物件身分

當同一場景有容易混淆的門、艙口、抽屜、箱蓋或重複道具，加入 `spatial.object_identities`。不涉及此問題可省略或留空；此擴充不會從 prompt 猜門的數量。先找出關鍵操作物，再完整標記，不能靠省略身分紀錄逃避創作審查。

每項格式：

| 欄位 | 規則 |
| --- | --- |
| `entity`、`kind`、`critical` | entity 是唯一已列實體；kind 為 portal 或 object；critical 必須明確 true/false。關鍵身份缺資料時 plan 記 NOTE、submit 記 FAIL；已填欄位相互矛盾時兩階段都 FAIL。 |
| `owner`、`frame` | owner 是其所屬實體，例如同一輛車、櫃體或房間，不是操作它的人；portal 使用 owner 的 entity_local frame。獨立 object 可使用自身 entity 作為局部座標 owner；沒有局部操作錨點的靜態物件也可用 world owner/world frame。 |
| `local_side`、`row_or_portal` | local_side 為 left/right/front/rear/top/bottom/center/inside/outside；以 owner 的局部座標為準。row_or_portal 為可區分位置的非空 ID，例如 front、rear、upper、entry_a。同一 owner＋local_side＋row_or_portal 不可由兩個實體重複占用。畫面「近側／遠側」不能代替本體身分。 |
| `mechanism`、`hinge_anchor` | portal 明列 hinged/sliding/fixed/other。hinged 指向 hinge 錨點；非鉸鏈型明列 hinge_anchor:null；other 另填 mechanism_basis。一般 object 不必有鉸鏈。 |
| `required_initial_state`、`required_end_state` | 兩個非空狀態表只含此 entity 的鍵，覆蓋相同必要狀態。分別與首格及最後快照一致，end 也須納入頂層 required_final_state。所有已宣告會變動的物件狀態都須列入。 |
| `expected_events` | 每個事件記唯一 id、同一 entity、beat_id、同一實體的 state_key、from、to、operator、evidence。from/to 須是該節拍前後真正宣告的轉換；物件的任何宣告狀態轉換都不能漏掉事件綁定。靜止物件明列空陣列。 |
| `evidence` | 以以下結構記身分、初態、末態的證據來源。空陣列是尚未取得，不能用說明計畫的文字冒充觀測。 |

把 owner、local_side、row_or_portal，以及使用中的 hinge_anchor 同時寫入 `initial_state[entity]`；驗證器對每個節拍快照鎖定這些身分狀態。hinge/contact 錨點另需 `binds_entity` 指向操作物，並記相同 owner、local_side、row_or_portal 與 entity_local frame。兩扇同車門即使都叫「門」、使用同一 owner，也不能交換各自的 hinge/contact 綁定。

`operator` 記 entity、contact_key、contact_anchor。人類 actor 另記 hand:left/right，contact_key 必須是 `actor.left_hand` 或 `actor.right_hand`；非人類操作機構用 `effector` 指出狀態欄名，contact_key 為 entity 與 effector 的實際組合，例如 motor.shaft。contact_anchor 必須綁定同一操作物，且事件**開始前**的接觸狀態已指向它。先伸手、再操作需拆節拍；不能在同一 beat 的 sets 才接觸，同時假定前段動作已能施力。操作末可釋手，腳本不推測節拍內的接觸持續時間。

以下只是待填來源的計畫片段，不是已驗證動作或完整合約：

```json
{
  "entity": "portal_a",
  "kind": "portal",
  "critical": true,
  "owner": "cabinet",
  "frame": "entity_local",
  "local_side": "right",
  "row_or_portal": "upper",
  "mechanism": "hinged",
  "hinge_anchor": "hinge_a",
  "required_initial_state": {"portal_a.state": "ajar"},
  "required_end_state": {"portal_a.state": "closed"},
  "expected_events": [{
    "id": "CLOSE_A",
    "beat_id": "B02",
    "entity": "portal_a",
    "state_key": "portal_a.state",
    "from": "ajar",
    "to": "closed",
    "operator": {
      "entity": "actor_a",
      "hand": "left",
      "contact_key": "actor_a.left_hand",
      "contact_anchor": "contact_a"
    },
    "evidence": []
  }],
  "evidence": []
}
```

## 證據完整度

以下是精確身分／操作重現的證據規格，不能外推成首次探索每個新動作都需預先拍攝。身分與事件的每項 `evidence` 含 kind、source、locator、observation、covers：

- kind 為 still、frame、video、proxy_video、observed_rehearsal 或 plan。
- source 記可追溯的素材 alias、檔案／版本或觀測紀錄；locator 指出相關畫面、時間區段或紀錄位置；observation 寫實際觀察。這些欄位只接受宣告，腳本不讀檔、不抓 URL，也不認證觀察者。
- covers 從 identity、initial_state、end_state、motion、contact 選取。身分紀錄需覆蓋前三者；每個操作事件需覆蓋 motion 與事件中的 contact。
- still/frame 可以記靜態關係，**不能補足連續動作或操作期間接觸的時間證據欄位**；多張抽幀也不會自動成為連續驗證。plan 不算任何觀測覆蓋。影像 alias 若被標成 video/proxy_video/observed_rehearsal，資料類型相互矛盾，直接拒絕。
- 時間媒介的標籤只表示宣告「有這類觀測紀錄」，不表示鏡頭真做到了。先實際播放相關區段，檢查同一物件從起態、接觸、運動到末態；具備真實連續試演／代理才記其來源。只有 screenshot 時，保留 motion/contact 未完成狀態。

critical:true 的來源、定位或必要覆蓋尚未填完整，submit 會 FAIL；noncritical 的完整度缺口仍列 NOTE，矛盾資料照樣 FAIL。不能把真正關鍵的門改成 noncritical 來繞過審查。以任意文字填滿欄位仍可能通過結構檢查，這是宣告式驗證的明確邊界。

## 綁定實際請求與重試基準

這個關卡檢查**本輪準備是否有可追溯依據**，不預先宣稱未生成的影片正確。每個參考素材的 `local_path` 指向真正上傳／確認那一版檔案，`sha256` 記其 bytes 雜湊；不要拿不同壓製版本的 proxy 當相同檔案。建議使用絕對路徑，依現有資料填寫，不能為通過驗證捏造檔案。

`preflight` 格式：

```json
{
  "mode": "repair",
  "baseline_sha256": "REPLACE_ME_WITH_ACTUAL_BASELINE_FILE_SHA256",
  "coverage": [{
    "hard_lock": "REPLACE_ME_WITH_EXACT_HARD_LOCK_TEXT",
    "status": "unverified",
    "remediation": "本輪對這項要求真正改變的輸入條件；沒有改就如實填未處理",
    "evidence": [{
      "alias": "@Video1",
      "asset_id": "REPLACE_ME_WITH_CURRENT_INPUT_ID",
      "artifact_path": "/absolute/path/reviewed-frame.png",
      "artifact_sha256": "REPLACE_ME_WITH_ACTUAL_ARTIFACT_SHA256",
      "parent_media_sha256": "REPLACE_ME_WITH_CURRENT_MEDIA_SHA256",
      "locator": "實際時碼及畫面區域",
      "observation": "這些像素／幾何真正支持什麼，仍看不清什麼"
    }]
  }]
}
```

- `mode` 為 new 或 repair；重試不得改標 new 以繞過基準。
- `coverage` 與當前 `hard_locks` 一一對應，使用完全相同文字，不允許遺漏或重複。status 為 supported、partial、unverified 或 contradicted；只有準備證據足夠的 supported 可完成提交檢查。這不是模型輸出驗收結果。
- `evidence` 綁定當前 alias、asset ID、真正素材 hash 及實際審閱檔案 hash。artifact 可以是同一個媒體檔，或從該媒體取得的畫格；若 bytes 不同，明列 parent_media_sha256。locator／observation 必須具體，不能只填「已看過」。程式驗證關聯及檔案身分，不證明衍生檔真由該影片解碼，也不理解觀察內容真假。
- 前次 unresolved 的 hard lock 要有 remediation 及當前證據。程式不會理解「改車窗」是否足以修正「車在草地」；執行者必須實際拒絕這類無關修正，保留該項未完成。
- 音訊、解析度、帳號等 API 條件由精確 settings／request 核對；不把輸入畫面當作供應商必然輸出某規格的證明。此關卡無法誠實表達的任務要說明限制，不填假的影像證據。

精確 `outbound.json` envelope：

```json
{
  "account": "REPLACE_ME_WITH_DESTINATION_ACCOUNT_ID",
  "request": {
    "model": "seedance_2_5",
    "mode": "omni_reference",
    "duration": 12,
    "resolution": "1080p",
    "aspect_ratio": "16:9",
    "bitrate_mode": "high",
    "generate_audio": true,
    "draft": false,
    "count": 1,
    "use_unlim": false,
    "prompt": "REPLACE_ME_WITH_EXACT_PROMPT",
    "medias": [{"role": "video", "value": "REPLACE_ME_WITH_CURRENT_ASSET_ID"}]
  }
}
```

request 必須等於合約完整 settings 加上實際 prompt 及依 references 順序編譯的 role/value。帳號必須等於 destination.account_id；不把顯示名稱當帳號身分。所有實際參數都須記入 settings，例如 use_unlim、folder_id，不能在檢查後偷偷加參數。這是工具呼叫前的通用 envelope，Higgsfield 呼叫時將 account 對應 link_id、request 對應 params。

重試使用獨立 `scene-baseline.json`，格式模板見 `assets/templates/scene-baseline.json`：

```json
{
  "hard_locks": ["維持核准車位與所有輪胎在原道路範圍內"],
  "unresolved": ["維持核准車位與所有輪胎在原道路範圍內"],
  "required_support_contacts": [{
    "entity": "taxi",
    "contact_keys": ["taxi.front_left_tire", "taxi.front_right_tire", "taxi.rear_left_tire", "taxi.rear_right_tire"]
  }]
}
```

以上只是四輪車的欄位示例，不表示每種車都有四輪。基準取自已核准的鏡頭及上一輪 QC，保留完整 hard_locks 與所有未結案項目。required_support_contacts 列本鏡頭全程必須覆蓋的實體接觸鍵；提交時不能少一點、改為 not_applicable 或縮小 when 條件而使某快照沒被檢查。畫面外／遮蔽點仍須依可信幾何來源或標未確認，不能因程式要鍵值就捏造觀測。

將基準的實際檔案 SHA256 記入 preflight.baseline_sha256。基準不能為通過檢查而就地刪掉錯停車或錯構圖的項目；導演真的改要求時，保存舊版及變更依據，再建立新基準。程式只能核對交給它的基準，不能判斷它是否完整繼承了對話。

`--receipt` 保存本次合約、精確 request、基準及證據身分的摘要；只在通過時視為有效結構／來源檢查收據。prompt、素材、順序、account、settings、review、preflight 或證據 bytes 改變時須重跑。檢查失敗不以重新命名成試拍或刪掉記錄來放行。CLI 的收據仍不是生成許可、真人簽名、模型保真保證或視覺品質證書。

## 授權紀錄與版本指紋

`approval` 保存 status、quote_ref、quoted_credits、billing、approved_fingerprint、approval_evidence、job_id。它們是流程紀錄，不是程式能驗證的真人授權。需根據本次任務與對話中**已存在的授權範圍**如實填寫；不要因欄位暫未填入就宣稱使用者沒授權，也不要把填上 approved 當成取得同意。

`--fingerprint` 對鏡頭計畫、素材、設定、prompt、目標、behavior、spatial、timing、review、preflight 及報價資訊產生 SHA-256；保留陣列順序。耗時／排程、審查結論或證據紀錄改變都使指紋失效。它不批准、不簽署、不證明報價真偽。`submit` 比較所記指紋與當前資料，核對實際請求與證據bytes，並查必要紀錄、支付型態與job_id。

計畫改變使指紋失效時，重新整理紀錄並確認變更是否仍在既有授權內；**不能從雜湊不符直接推論必須再次詢問使用者**。只有實際跨越授權範圍、遇到未涵蓋費用／外部行為或其他必要確認，才向使用者提出具體問題。已有工作 ID、已送出或結果未知時，先核對工作狀態，不重送碰運氣。

## 相容性與限制

本次保留 `contract_version:4`：object_identities 是 v4 spatial 內的可選擴充，舊 v4 無此欄仍維持原行為；新增錨點也不改變原有類型。已納入指紋的 spatial 自動覆蓋新資料，不需以 v5 破壞既有測資。v2／v3 仍只可歷史回顧；若填了 object_identities 卻降成舊版本，明確拒絕，避免靜默略過。

3.1 的 preflight 為 v4 提交流程擴充；舊 plan 及歷史測資仍可讀，舊 submit 紀錄須補上精確 outbound 與真實證據。指紋涵蓋 review／preflight 後，需在既有授權範圍內重建紀錄，不代表重新詢問批准。

3.2的timing也是v4流程擴充；舊plan未附timing仍保留歷史結構檢查，舊submit需補真實時間計畫並更新指紋。不能把測試helper提供的合成排程當現場耗時，它僅維持歷史狀態測試的可執行性。

驗證器不能發現完全未列出的門、物件、人物、狀態或風險，不能判定所有文字是否說謊，也無法核對真正相機左右、遮擋、碰撞、門弧、力學或節拍內插值。首尾正確不代表運動路徑正確；鉸鏈 ID 一致不代表幾何可行；證據欄位完整不代表實際影像、生活行為或人類授權已通過。需把這些問題留在實際來源檢查、代理／試演與成片 review 中處理。

同樣地，檔案 hash 只證明使用了哪些 bytes，不能判定某張圖裡車是否停在路上；基準只能防止刪掉已列出的要求，無法恢復一開始就漏記的導演要求。CLI 無法攔截其他工具的直接生成呼叫，執行者仍須依本 skill 用同一份核對過的請求提交。
