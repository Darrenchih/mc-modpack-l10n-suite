# packs/user_custom_zh_tw/ — 使用者自訂 / 個人 AI 繁體中文（台灣正體 zh_tw）最高優先級擴充目錄

將任意 `<namespace>.json`（純台灣正體繁體中文，UTF-8 平鋪 JSON）放入本目錄後：
1. 在網頁工作台點擊「校驗並重新整理我的 AI 擴充庫」，或執行 `python -m mcl10n refresh-library`；
2. 當目標語言選為 `繁體中文・台灣正體 (zh_tw)` 時，本目錄中的詞條擁有最高優先級，會直接覆寫自動轉換結果且絕不污染底層 Tier 1 / Tier 2 原庫。
