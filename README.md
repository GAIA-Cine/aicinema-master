# AICinema Master｜Seedance／Happy Wan 電影工作台

繁體中文（臺灣）AI 電影製作 skill：以導演判斷整合編劇、表演、電影語言、blocking／previz、參考圖解，以及 Seedance 2.0／2.5、Happy Wan 的 prompt、送出與驗收。

A Traditional Chinese (Taiwan) agent skill for AI filmmaking: screenwriting, performance, film language, blocking/previz, reference diagrams, and Seedance 2.0/2.5 and Happy Wan prompting, submission and QC, guided by directorial judgment.

## 內容｜Contents

- `SKILL.md` — 入口與工作方式｜entry point and workflow
- `references/` — 按需讀取的模組｜modules loaded on demand
- `assets/templates/` — 工作單、prompt 骨架、合約模板｜workpad, prompt and contract templates
- `scripts/` — 時長檢查、請求驗證、圖解排版、影片檢查｜timing, request validation, board rendering, video inspection
- `tests/` — 回歸測試｜regression tests

## 安裝｜Install

把整個資料夾放進你的 agent 的 skills 目錄（例如 `~/.claude/skills/aicinema-master`）。

Copy this folder into your agent's skills directory (for example `~/.claude/skills/aicinema-master`).

## 測試｜Tests

需要 Python 3、Pillow 與 ffprobe。Requires Python 3, Pillow and ffprobe.

```sh
python3 -m unittest discover -s tests
```

Windows：請設 `PYTHONUTF8=1`；symlink 相關的 2 項測試需要開發人員模式或系統管理員權限。
On Windows, set `PYTHONUTF8=1`; the 2 symlink tests need Developer Mode or admin rights.

## 授權｜License

Apache-2.0，見 [LICENSE](LICENSE)。
