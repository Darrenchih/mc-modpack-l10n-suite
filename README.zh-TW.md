<div align="center">

[简体中文](./README.md) | **繁體中文（台灣正體）**

</div>

# MC Modpack Localization Suite v4.3.0（Minecraft 全生態簡繁雙語漢化套件）

一套 **「翻譯工具」與「獨立翻譯庫」徹底解耦** 的 Minecraft 整合包簡繁雙語（`zh_cn` 簡體中文 / `zh_tw` 繁體中文・台灣正體）本地化工程方案：

- **Lapis Cartographer 工程級 Web 工作台（v4.3.0）**：內建「深青金石鎏金 / 製圖白晝 / 玄武祖母綠」三套主題、SVG 覆蓋率環形儀表板、三段式流水線導引、`Ctrl+K` 全域模組命令面板、雙欄 CAT 詞條編輯器（含 **Minecraft `§`/`%s` 原生提示框即時預覽**）及內聯 QA / 擴充診斷抽屜。
- **雙語精準獨立判定 + 防覆蓋保護**：`zh_cn` 模式自動跳過已內建完整 `zh_cn.json` 的模組；`zh_tw` 模式獨立核對每個模組的 `lang/zh_tw.json`（絕不將內建簡中誤判為已有繁中），並結合 **台灣 Minecraft 官方術語表（獄髓、終界龍、界伏盒、生態域、地獄、設定等）+ OpenCC `s2twp`** 精準補全。
- **內建視覺化詞條編輯器（零 AI 精校）**：支援中英並排編輯、IP/動漫專名一鍵預覽與批次取代、單條還原預設，增量寫入 `packs/user_custom/` 或 `packs/user_custom_zh_tw/`，絕不汙染底庫。
- **通用 FTB Quests 任務書漢化引擎（1.16–1.21+）**：自動相容 `lang_v21` 與舊版內聯 SNBT，支援遊戲內真實物品名對齊（JEI 一致性）、跨整合包句庫記憶復用，以及一鍵將現有 `lang/zh_cn/` 轉換為台灣正體 `lang/zh_tw/`。
- **KubeJS / FancyMenu / Patchouli 深度擴充引擎**：消除模組 `lang/` 之外的漢化死角，支援掃描、AI 任務包匯出、無損備份回寫及 KubeJS 一鍵簡轉台灣正體。
- **本機靜態 UI 溢出與跨模組術語體檢器（`qa-lint`）**：封裝前毫秒級偵測 GUI 按鈕/標題寬度溢出、殘缺 `§` 格式碼以及跨模組同詞異譯衝突。
- **動態變數正則範本比對器（`--template-match`）**：自動從已驗證譯文中提煉含動態數值/百分比的骨架範本（如 `Deals 12 Fire Damage` → `Deals 35 Fire Damage`），安全遷移譯文並同步支援模糊記憶檢索。
- **雲端術語表同步與熱修補丁訂閱（`glossary-sync` / `.mcl10n-patch.zip`）**：支援 SHA-256 校驗的社群補丁匯出匯入、GitHub 訂閱源檢查更新以及遠端術語表增量合併。
- **GitHub Actions CI/CD 與免 Python 可攜封裝**：內建 `.github/workflows/l10n-ci.yml`、面向整合包作者的 `MODPACK_AUTHOR_CI_TEMPLATE.yml` 及 Windows 單一執行檔封裝腳本 `build_exe.bat`。
- **AI 友善自主擴充協議**：一鍵匯出待譯任務包，讓使用者自己的 AI 依照精校術語表與 13 組不可機翻分流規則自由擴充獨立翻譯庫。

---

## 工作台實機預覽（v4.3.0）

| 定向資料夾漢化駕駛艙（深青金石鎏金主題 + 環形儀表板） | 視覺化詞條編輯器（MC 原生顏色碼與 `%s` 即時預覽） |
| :---: | :---: |
| ![工作台首頁駕駛艙](./docs/screenshots/workbench-cockpit.png) | ![視覺化詞條編輯器與 MC Tooltip 即時預覽](./docs/screenshots/workbench-cat-editor.png) |

---

## 倉庫結構

```text
mc-modpack-l10n-suite/
├── LICENSE                         # 雙協議分層聲明（原始碼 MIT / 社群衍生資料 CC BY-NC-SA 4.0）
├── THIRD_PARTY_NOTICES.md          # 第三方署名、淨室聲明與 Mojang 免責條款
├── README.md / README.zh-TW.md     # 簡體中文 / 繁體中文（台灣正體）雙語說明文件
├── toolkit/                        # 獨立翻譯工具引擎（CLI + 本機 Web 工作台 + 21 項單元測試）
│   ├── run_toolkit.bat             # Windows 雙擊直接啟動視覺化 Web 工作台
│   ├── build_exe.bat               # Windows 單一可攜執行檔封裝腳本
│   ├── toolkit.config.json         # 外部翻譯庫掛載設定（預設指向 ../library，支援熱切換）
│   └── mcl10n/                     # 核心引擎原始碼（含 zh_tw、FTB、KubeJS、QA、CAT 編輯器）
└── library/                        # 獨立純資料翻譯庫（可單獨複製、備份或交由個人 AI 擴充）
    ├── library.manifest.json       # 版本化索引清單
    ├── AI_CONTRIBUTION_GUIDE.md    # 供使用者個人 AI 閱讀的標準擴充協議
    ├── glossaries/                 # D&D 5E 精校術語表 + Minecraft 常用字詞表 (13 組分流) + 台灣正體官方詞庫覆寫表
    ├── packs/
    │   ├── user_custom/            # ★ 最高優先順序：使用者或個人 AI 新增簡中譯文 (<namespace>.json)
    │   ├── user_custom_zh_tw/      # ★ 最高優先順序：使用者或個人 AI 新增繁中（台灣正體）譯文 (<namespace>.json)
    │   ├── tier1_curated/          # Tier 1 精校已驗證白名單（1,023 個模組 / 90,948 條詞條）
    │   └── tier2_cfpa_verified/    # Tier 2 全版本 CFPA 社群已驗證擴充庫（3,669 個模組 / 703,892 條詞條）
    └── books/                      # 已驗證的 Patchouli / 模組指南書（5,135 份）
```

**去重總支援規模**：**4,289 個已驗證模組命名空間 + 5,135 份指南手冊**（原生支援 MC `1.10.2–1.21.1+` 的 `.lang` 與 `.json` 雙格式及簡繁雙語 `zh_cn` / `zh_tw`，**世界下載量前 20 大熱門整合包全部 1,702 個去重模組、462,146 條詞條達成 100.00% 全量簡繁覆蓋**）。

---

## 快速上手（Windows 圖形化）

1. 下載（Clone）本倉庫（或從 Releases / Actions 下載最新壓縮檔）。
2. 雙擊 `toolkit/run_toolkit.bat`，瀏覽器將自動開啟本機工作台 `http://127.0.0.1:8765/`。
3. 在頂欄依需求切換 **介面語言**（简体 / 繁體）、**輸出目標**（`zh_cn` / `zh_tw`）與 **工坊主題**（深青金石鎏金 / 製圖白晝 / 玄武祖母綠）。
4. 選定任意目標資料夾（完整整合包或獨立的 `mods/` 資料夾）→ 點擊 **「掃描分析」** → 點擊 **「產生資源包 (.zip)」** 或 **「打包並安裝啟用」**。
5. 需要精校專有名詞或動漫術語時，按 `Ctrl+K` 搜尋任意模組命名空間直達 **「視覺化詞條編輯器」**，即可零 AI 即時編輯、預覽 Minecraft 遊戲內顏色碼與佔位符，或執行批次取代。

---

## 命令列快速參考

```powershell
cd toolkit

# 簡體中文 / 台灣正體定向漢化
python -m mcl10n apply-verified "你的整合包資料夾" --mode all_verified --locale zh_cn -o ./Verified-ZH_CN.zip
python -m mcl10n apply-verified "你的整合包資料夾" --mode all_verified --locale zh_tw -o ./Verified-ZH_TW.zip

# 通用 FTB Quests 任務書掃描與一鍵簡中轉台灣正體
python -m mcl10n ftb-scan "你的整合包資料夾" --locale zh_tw
python -m mcl10n ftb-cn2tw "你的整合包資料夾"

# 靜態 UI 溢出與跨模組術語體檢
python -m mcl10n qa-lint "你的整合包資料夾" --mode all_verified --locale zh_tw

# 匯出未收錄模組供個人 AI 翻譯 & 校驗重新整理
python -m mcl10n export-ai-task "你的整合包資料夾" --locale zh_tw -o ./my_ai_task
python -m mcl10n refresh-library
```

---

## 版本演進歷史

完整提交紀錄均保留於 `main` 分支，主要里程碑如下：

| 版本 | 核心里程碑 |
| :--- | :--- |
| **v4.3.0** | Lapis Cartographer 製圖工坊視覺重塑（三主題切換、SVG 覆蓋率環形儀表板、MC 原生 Tooltip 顏色碼與佔位符即時預覽、`Ctrl+K` 全域命令面板）、雙協議合規與跨平台 CI 加固 |
| **v4.2.0** | 前端設計系統重構、目錄篩選膠囊與內聯 QA/擴充診斷面板 |
| **v4.1.0** | 雲端術語表同步（`glossary-sync`）、動態變數正則範本比對器與 GitHub Actions CI/CD 流水線 |
| **v4.0.0** | KubeJS / FancyMenu / Patchouli 深度擴充引擎、本機靜態 UI 溢出與術語體檢器、雲端熱修訂閱源與 Windows 可攜 EXE 封裝腳本 |
| **v3.7.0** | 世界前 20 整合包詞條級 100.00% 全量簡繁覆蓋（462,146 條）與 SHA-256 社群熱修補丁機制 |
| **v3.6.0** | 世界前 20 整合包 100% 模組命名空間覆蓋（4,289 模組）+ 相容 MC 1.10.2–1.12.2 `.lang` 格式 |
| **v3.5.0** | 工程級桌面風格 Web 工作台初版架構 |
| **v3.4.0** | 繁體中文・台灣正體（`zh_tw`）深度本地化引擎 + 網頁雙語介面切換 |
| **v3.3.0** | 內建視覺化詞條編輯器與批次尋找取代（安全增量寫入 `user_custom`） |
| **v3.2.0** | 通用 FTB Quests 1.16–1.21+ 任務書漢化引擎（JEI 物品名對齊與跨包句庫記憶） |
| **v3.1.0** | Tier 1 覆蓋擴展至 ATM10 100% 模組覆蓋 |
| **v3.0.0** | 首個解耦架構版本：獨立翻譯工具引擎 + 可由個人 AI 自由擴充的純資料翻譯庫 |

---

## 開源協議、致謝與免責聲明

- **雙協議分層說明**：詳見根目錄 [LICENSE](./LICENSE) 與 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
  - 工具原始碼（`toolkit/`、`.github/`）採用 **MIT License** 開源。
  - `library/packs/tier2_cfpa_verified/` 及源自社群的指南書資料源自 [CFPAOrg/Minecraft-Mod-Language-Package](https://github.com/CFPAOrg/Minecraft-Mod-Language-Package)，遵循 **`CC BY-NC-SA 4.0`（姓名標示-非商業性-相同方式分享）** 協議，**不可用於商業／廣告變現分發**。
- 本倉庫**不包含任何第三方模組 `.jar` 原檔或遊戲二進位程式碼**，僅提供純文字語言對照、術語參考及本地化輔助工具。
- **官方免責聲明**：`NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.`
