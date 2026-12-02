# Minecraft 分离式汉化工具 v3.0 (`mc-modpack-l10n-toolkit`)

采用 **「翻译引擎」与「独立翻译库」完全解耦** 的零依赖架构（纯 Python 3.10+ 标准库）：
- **翻译工具（本目录 `mc-modpack-l10n-toolkit/`）**：纯扫描、校验、定向打包、AI 任务导出与 Web 工作台引擎。
- **独立翻译库（默认挂载 `../mc-l10n-library/`）**：纯数据仓库（术语表 + 分层模组译文 + 手册 + `AI_CONTRIBUTION_GUIDE.md`），可单独分享、Git 版本控制，或随时让**使用者自己的 AI** 自由往 `packs/user_custom/` 和 `glossaries/custom/` 新增任意新模组！

---

## 核心特性

1. **翻译库与工具彻底分离（多库可热切换）**
   - 通过 `toolkit.config.json`、环境变量 `MCL10N_LIBRARY_DIR`、CLI 参数 `--library <路径>` 或 Web 工作台顶部 **「📂 浏览切换翻译库」** 挂载任意外部翻译库。
   - 三级覆盖优先级（高 → 低）：**`user_custom`（用户/个人 AI 扩展） > `tier1_curated`（精校白名单） > `tier2_cfpa_verified`（CFPA 社区纯简中验证库）**。
2. **让用户自己的 AI 无门槛扩充翻译库**
   - 点击 Web 工作台 **「🤖 为我的 AI 导出未收录模组待译任务包」**（或运行 `python -m mcl10n export-ai-task`），自动生成包含 `PROMPT_FOR_YOUR_AI.md`（预载 D&D 5E 精校表 + Minecraft 常用字词表 + 13 组不可机翻分流规则）与 `pending_en/*.json` 的任务包。
   - 用户的任意 AI（ChatGPT / Claude / Gemini / Ollama）译完存入 `mc-l10n-library/packs/user_custom/<namespace>.json`，点击 **「✅ 校验并刷新我的 AI 扩展库」**（或 `python -m mcl10n refresh-library`），自动校验 JSON 与纯简中后即时生效！
   - 详见独立翻译库内的 [AI_CONTRIBUTION_GUIDE.md](../mc-l10n-library/AI_CONTRIBUTION_GUIDE.md)。
3. **定向资料夹 + 严格白名单 + 跳过已汉化保护**
   - 支持选定任意文件夹（完整整合包或仅放了几个 `.jar` 的子目录），只汉化该资料夹内**真正缺失简中且在白名单内**的模组；凡 `.jar` 已自带完整 `zh_cn.json` 的模组自动跳过绝不覆盖。

---

## 快速开始

### 方式一：双击启动图形化 Web 工作台（推荐）
双击 [run_toolkit.bat](./run_toolkit.bat)（或运行 `python -m mcl10n serve --port 8765`）：
1. 顶部确认或切换外部独立翻译库目录（默认 `..\mc-l10n-library`）。
2. 点击 **「📁 浏览选择资料夹」** 选定要汉化的整合包或 `mods/` 目录 → 点击 **「扫描此资料夹」**。
3. 点击 **「在选定资料夹内生成汉化包 (.zip)」** 或 **「打包并安装启用」**。
4. 若有未收录的新模组，点击 **「🤖 为我的 AI 导出未收录模组待译任务包」**，交由你自己的 AI 翻译入 `packs/user_custom/` 后点 **「✅ 校验并刷新我的 AI 扩展库」**。

### 方式二：命令行 CLI

```powershell
# 切换挂载的外部独立翻译库
python -m mcl10n use-library "D:\MyLibraries\mc-l10n-library"

# 定向资料夹 + 严格白名单模式（自动跳过已自带完整汉化的模组）
python -m mcl10n apply-verified "任意目标资料夹路径" --mode tier1_only -o ./dist/Verified-ZH_CN.zip

# 扩展白名单模式（同时启用用户 AI 库 + Tier 1 精校 + Tier 2 社区库）
python -m mcl10n apply-verified "你的整合包路径" --mode all_verified -o ./dist/AllVerified-ZH_CN.zip --install

# 为你的个人 AI 导出标准化待译任务包（自动附带双精校术语表与 13 组分流规则）
python -m mcl10n export-ai-task "任意目标资料夹路径" -o ./my_ai_task

# 校验并激活你的 AI 放入 packs/user_custom/ 的译文
python -m mcl10n refresh-library

# 查看当前挂载外部翻译库统计与检索支持的模组
python -m mcl10n registry --search rctmod
```
