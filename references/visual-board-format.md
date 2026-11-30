# 離線技術說明圖格式

## 目錄

- [直接執行](#直接執行)
- [JSON結構](#json-結構)
- [參考圖與裁切](#放入參考圖與明確裁切)
- [座標空間](#三種座標空間)
- [標註類型](#標註類型)
- [交付前檢查](#交付前檢查)

`scripts/render_spatial_board.py` 用 Pillow 讀取本機 JSON，產生 PNG 與同名 `.provenance.json`。它不連網、不呼叫 ImageGen／付費生成服務、不上傳檔案。適合座位與車門、人物走位、鉸鏈與自由邊、輪胎支撐、手部接觸等空間關係；不是寫實分鏡生成器，也不驗證物理、尺度或動作是否可行。

## 直接執行

在技能根目錄執行：

```bash
python scripts/render_spatial_board.py assets/examples/taxi-spatial-board.json \
  --output /tmp/aicinema-board/taxi.png

python scripts/render_spatial_board.py assets/examples/room-contact-board.json \
  --output /tmp/aicinema-board/room.png

python -m unittest discover -s tests -p 'test_visual_board.py' -v
```

Python 3.10+ 與 Pillow 即可。不會自動安裝依賴。程式優先尋找已知位置的 Noto Sans CJK TC；macOS／Windows 亦有 PingFang／微軟正黑體候選路徑。找不到時會停止，請用 `--font /本機/中文字型.ttc` 指定。TTC 可用 `--font-index 3` 指定字面；未指定時優先選 TC。明確指定其他字型時，操作者須確認該字型含有繁體中文字形。

輸出已存在時預設停止；確認替換後加 `--overwrite`。這個選項仍不可覆寫輸入 JSON、參考圖、字型或符號連結。PNG 與 sidecar 都是本機檔案；要交付或持久保存時，沿用目前任務的檔案交付流程。

## JSON 結構

```json
{
  "version": 1,
  "width": 1600,
  "title": "門扇與人物走位",
  "subtitle": "先確定攝影機、鉸鏈、自由邊與動作順序。",
  "panels": [
    {
      "title": "A｜構想平面",
      "height": 480,
      "caption": "箭頭表示構想路徑；尺寸與遮擋仍須依素材確認。",
      "background": "#f8f9f5",
      "annotations": [
        {"type":"line", "points":[[0.2,0.7],[0.5,0.7]], "color":"#cc6c18", "width":6},
        {"type":"circle", "center":[0.5,0.7], "radius":0.02, "fill":"#cc6c18"},
        {"type":"arrow", "points":[[0.6,0.4],[0.51,0.68]], "color":"#cc6c18"},
        {"type":"text", "at":[0.6,0.3], "text":"鉸鏈", "size":26, "color":"#bd5b0c"}
      ]
    }
  ]
}
```

面板垂直排列。`width` 是整張圖寬（640–3200 px）；`height` 是各面板內繪圖區的高度（180–1800 px），不含標題與說明。整圖的左右留白、標題與框線自動排版。單張最多 12 個面板、3,200 萬像素。字級、線寬、箭頭大小與圓角均為輸出像素，不隨正規化座標縮放；大幅改變圖寬後應重新檢查文字。

沒有 `reference` 的面板固定標為「構想示意｜非原始影格」。有 `reference` 的面板固定標為「參考圖＋說明標註」，避免把提案示意當成原始素材。影像真偽不由此工具判定；檔案雜湊只識別使用了哪個本機檔案。

## 放入參考圖與明確裁切

在面板加入：

```json
"reference": {
  "path": "frames/frame-0120.png",
  "label": "使用者提供的原始影格，時間碼 00:00:04.000",
  "crop": [200, 100, 1000, 700]
}
```

`path` 必須相對於 `--asset-root`；未指定 root 時以 JSON 所在資料夾為準。不接受絕對來源路徑，解析 `..` 與符號連結後也不得越出 root。可用 `--asset-root /素材資料夾` 明確擴大可讀範圍。不存在的檔案、URL 或無法讀取的圖片會停止，不會轉往網路尋找替代圖。

先依 EXIF 方向校正，再套用 `crop = [left, top, right, bottom]`。裁切座標是校正後原圖的**整數像素**、半開範圍 `[left,right) × [top,bottom)`；寬高須大於零且不可越界。未給 crop 時使用整張圖。裁切範圍以單一等比仿射變換放入面板，保留長寬比，剩餘區域以面板底色留白。影像與標註共用同一個縮放倍率與位移；不會將長寬分別縮放。sidecar 記錄裁切、顯示矩形、仿射係數與光柵畫布大小。雙立方取樣仍會讓邊界落在相鄰像素，不應據此推定測量精度。

`reference.label` 是操作者宣告的來源說明，保留在 sidecar；若影格時間碼、來源性質需要讓讀者直接看到，亦寫在 `caption`。不要將示意、AI 生成圖或未知來源圖片標成已驗證的原始影格。

## 三種座標空間

每項標註可設定 `space`；預設為 `normalized`。原點在左上，x 向右、y 向下。

| `space` | 座標單位與範圍 | 適用位置 |
|---|---|---|
| `normalized` | 0–1；相對於**可見裁切圖**，不含等比縮放後的留白；無參考圖時相對於繪圖區 | 概念草圖，或以裁切後畫面估計位置 |
| `source` | EXIF 方向校正後原圖的像素；須落在目前 crop 內 | 已知原圖像素位置的鉸鏈、接觸點、門框 |
| `panel` | 0–1；相對於整個面板繪圖區，含留白 | 在參考圖旁的留白放文字或圖例 |

`source` 點的映射式：

```text
scale = min(panel_width / crop_width, panel_height / crop_height)
panel_x = display_left + (source_x - crop_left) * scale
panel_y = display_top  + (source_y - crop_top)  * scale
```

例如原圖 1200×800、裁切 `[200,100,1000,700]`，放進 800×300 面板時，`scale=0.5`、左右各留 200 px。原圖點 `(600,400)` 會映射至面板 `(400,150)`；此時 `normalized=[0,0]` 是 `(200,0)`，`panel=[0,0]` 才是 `(0,0)`。

程式拒絕 crop 外的 `source` 點、超出 0–1 的正規化座標、NaN／Infinity。不可用猜測的座標替代不可見證據。要說明裁切之外的物件，擴大 crop，或增加另一個清楚標為示意的面板。

## 標註類型

| `type` | 必要欄位 | 可選欄位 |
|---|---|---|
| `line` | `points: [[x,y], ...]`，至少兩點 | `color`、`width`、`dash: [實線px,空白px]` |
| `arrow` | `points`，至少兩點，末點為箭頭 | 同 line，另有 `head`（箭頭長度 px） |
| `polygon` | `points`，至少三點；自動封閉 | `color`（外框）、`fill`、`width` |
| `rect` | `box: [left,top,right,bottom]` | `color`、`fill`、`width`、`corner`（圓角 px） |
| `circle` | `center: [x,y]`、`radius` | `color`、`fill`、`width` |
| `text` | `at: [x,y]`、`text` | `size`、`color`、`align`、`valign`、`background`、`padding`、`allow_overlap` |

圓的 `radius`：`source` 使用原圖像素；其他空間使用對應區域**短邊**的 0–1 比例，所以圓不會因面板長寬比而變成橢圓。`line` 的多點折線可表示人物路徑，也可用多點近似門扇掃掠弧。只有 `arrow` 最後一段有箭頭。

`text.align` 為 `left`／`center`／`right`，預設 left；`valign` 為 `top`／`middle`／`bottom`，預設 top。`at` 是整段文字包圍盒的對齊位置。可用 `\n` 換行；標註文字不會自動換行或移位。標題與 caption 會自動換行。文字最後繪製，避免後續線段蓋住字。

文字包圍盒包含 `background` 的 padding。超出面板會停止，文字互相重疊也會停止。預設不允許重疊；`allow_overlap: true` 只用於刻意疊字，不能修復裁切。工具不判斷標註是否遮住重要影像、文字是否與線段相撞，也不會替人選擇合適的標籤位置。線條與多邊形在面板邊界處截斷；關鍵輪廓請留白。

## 交付前檢查

先執行 renderer，再實際開啟輸出 PNG。檢查縮圖與原尺寸的中文可讀性、近遠側與左右是否一致、箭頭是否指向正確端點、鉸鏈與自由邊是否混淆、門扇與人體是否穿透、接觸點與支撐點是否清楚。標註、顏色與示意攝影機圖示不是成片應出現的元素。

同一張說明圖可混合參考圖面板與構想示意面板，但 caption 應逐一交代觀察與提案。示意圖不能替代逐格檢查、量測或物理驗證；畫出四輪／腳底接觸，並不證明原片確有接地。

Sidecar 保留規格、字型、renderer、原始參考檔與輸出 PNG 的 SHA-256，並記錄 Pillow 版本、EXIF 方向、裁切、縮放、標籤邊界與明確旗標：`schematic_not_measured=true`、`physical_verification=false`、`proof_of_scene=false`、`generative_model_used=false`、`network_used=false`。來源真偽另記 `source_authenticity_verified=false`。相同輸入、字型、renderer 與 Pillow 版本會產生相同 PNG；跨字型或跨版本不保證像素完全相同。
