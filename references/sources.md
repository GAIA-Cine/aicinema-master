# 來源與證據邊界

流程版本3.4.0，2026-12-09。這是 AICinema 的製作方法，不代表供應商官方技能或品質認證。

## 來源及採用範圍

| 來源 | 用途與邊界 |
|---|---|
| 既有 AICinema v2.2–3.2、導演修訂、blockout 與實際失敗紀錄 | 提煉時間、生活行為、素材衝突、實體身分、場景基準與驗收方法；計程車案例留於歷史測資，不作新專案預設 |
| 現有 seedance-clean | 可見行為、參考分工、獨立 prompt 及連戲；不沿用固定英文或所有數值必須量化的習慣 |
| [Anerneq 公開專案](https://higgsfield.ai/@higgsfield.studio/projects/anerneq) | 既有版本已讀 ANERNEQ_SKILL_v6_EN.md；轉用角色策略、物理因果、預演及首末態，不繼承故事、民族／醫療主張、21:9、極夜或特定攝影美學 |
| [Higgsfield Seedance 指南](https://higgsfield.ai/enterprise-help-center/platform/seedance-prompt-guides)與[Prompting](https://higgsfield.ai/enterprise-help-center/platform/prompting) | 參考分工、節奏窗口、粗／精 blockout 及具體影像描述；示範不是穩定成功率 |
| Higgsfield `model get`／`generate cost`，2026-12-09 | assets/model-snapshot-happywan-2026-12-09.json 只存兩個模型的 `model get` 回應。片長2–45、拒絕-1、seed／negative_prompt／count 為 unknown params、5秒720p報價10 credits（Prime 15）來自同日另跑的免費試算，未存檔 |
| [阿里雲 Model Studio HappyWan](https://www.alibabacloud.com/help/en/model-studio/happywan)及[API 參考](https://www.alibabacloud.com/help/en/model-studio/happywan-video-generation-api-reference)，2026-12-08版 | 原生 API 模式、-1 智慧時長、向前／向後／雙向延伸、每段素材格式／尺寸／秒數、24fps、Prime＝fast version；範例以 `Image 1`／`Video 1` 指稱素材、台詞用一般引號。官方未提供 prompt 寫法 |
| [Higgsfield Happy Wan 部落格](https://higgsfield.ai/blog/happy-wan-on-higgsfield)及 open.higgsfield API 頁（[reference](https://open.higgsfield.ai/models/alibaba/happy-wan/reference-to-video/api-reference)、[edit](https://open.higgsfield.ai/models/alibaba/happy-wan/video-edit/api-reference)、[extend](https://open.higgsfield.ai/models/alibaba/happy-wan/video-extend/api-reference)），2026-12-07 | 四種模式、prompt 1–25,000字元、最後一段止於所選片長的 Tip、以 @ 標素材、Edit 的 duration 只收 -1（與 CLI 不同）、Extend 只記載向後接續。其 credit 價格已過期；Edit／Extend 可加圖聲的說法與 extend schema 衝突，以 schema 為準 |
| [feis-happywan-prompt](https://github.com/liangfeiiiii/feis-happywan-prompt)（MIT）、[EachLabs](https://www.eachlabs.ai/blog/happywan-prompting-guide)、[Runware](https://runware.ai/docs/models/alibaba-happywan/guides/prompting)、[fal](https://fal.ai/learn/devs/happywan)，2026-12-09對照 | 二手整理。「」／{ }／<> 聲音語法、台詞每秒字數、0.1秒時間碼、4–6秒段長、8K 禁用、編輯三種定位法均稱出自阿里雲釘釘官方指南；該指南本次無法讀取，未逐條核實。各家語法不一（Runware、fal 用一般引號）。使用者回報 feis 單獨使用效果較好，故 Happy Wan prompt 正文改交由 feis skill（gaia-cinema 以 submodule 固定在 be86db5）；adapter 只記 Higgsfield 差異 |
| Higgsfield models_get，2026-11-28快照 | 儲存於 assets/model-snapshot-2026-11-28.json；每次執行仍查當前工具，不能把不同供應商能力互換 |
| [liyue Seedance 2.5 的導演模組](https://github.com/liyue-aigc/seedance-2-5-video-director/blob/main/references/realistic-direction-patterns.md) | 2026-11-30對照：控制深度隨任務調整、表演與鏡頭有因果。採方法判斷，不照抄文字或固定時長分級 |
| [sjinn Seedance 2.5](https://github.com/sjinn-ai/seedance2.5-skills/blob/master/seedance-25/SKILL.md)及[修復模組](https://github.com/sjinn-ai/seedance2.5-skills/blob/master/seedance-25/references/quality-and-repair.md) | 2026-11-30對照：按任務讀模組、保留實際連戲狀態、先選處理方式。未確認全包授權，不複製原文；不假定每個平台暴露 seed，也不把單一因果假說縮成只能改一個字 |
| [OSide 來源分級](https://github.com/OSideMedia/higgsfield-ai-prompt-skill/blob/main/skills/shared/provenance.md) | 2026-11-30對照平台事實、示範、經驗與自家量測的區別。[其聲明](https://github.com/OSideMedia/higgsfield-ai-prompt-skill/blob/main/THIRD_PARTY_NOTICES.md)已撤下部分2.5方法；不視為完整現成套件、不恢復撤下內容 |

Anerneq 原來源檔的既有 SHA-256 紀錄：`bf4a7d0cd14dd5bf1a1f0e74b58c52b0e6cfe4939f45174c4938bdf41a835e13`。本次未檢閱原始 GAIA Screenwriting 包；編劇／Fountain／事實帳冊保留自既有 AICinema 整理，不聲稱已逐字合併原包。

## 使用證據

- 平台可設定值：以當前相應供應商 schema／官方文件為準，保留日期。
- 導演方法：作有理由的選擇，可因作品而改；不當模型定律。
- 案例結果：寫明來源、模型／模式、條件及實際檢查範圍；相關性不自動證明原因。
- 自家測試：保留輸入、輸出及判準；他人量測不改標自家實測。

## 能力邊界

程式測試驗已宣告的狀態、時間、檔案及請求，不能發現所有漏記要求、理解演法或認證人類批准。圖解非量測，幀圖非完整動態，metadata 非內容驗收；細節見執行模組。

本版的來源審查與跨場景文字試用，不是多技能同條件的成片 benchmark，未證明高於其他技能的出片成功率。價格、帳號可用性、原生解析度及實際碼率須另查。任何「ultimate」、高碼率或模型版本名稱均不保證表演與空間正確。
