# Minecraft 独立简体中文翻译库 (`mc-l10n-library`)

本目录是与翻译工具 (`mc-modpack-l10n-toolkit`) **完全物理分离的纯数据翻译库**，可单独备份、Git 管理、分享给他人，或直接交由**你自己的 AI** 按需扩展。

## 目录结构与优先级

| 目录 | 优先级 | 用途 |
| --- | --- | --- |
| `packs/user_custom/` | **第 1（最高）** | 供你或你的 AI 新增任意新模组 `<namespace>.json`，不会污染主库 |
| `packs/tier1_curated/` | **第 2** | 精校已验证模组库（涵盖 Otherworld D&D 5E 全量模组、Modrinth 高频热门模组、1.21.1 主表 24 个零汉化模组与高频设定辅助模组） |
| `packs/tier2_cfpa_verified/` | **第 3** | CFPA 社区纯简中验证扩展库 |
| `glossaries/` | 自动联合加载 | `dnd5e_zh_cn_official.json`（233 条精校版）+ `minecraft_common_terms_zh_cn.json`（194 行 + 13 组不可机翻分流规则）+ `custom/` 用户自定义词表 |
| `books/` | 自动按白名单加载 | 已验证的 Patchouli / 模组指南书 |

## 让你的 AI 扩展本翻译库
请直接把本目录下的 [AI_CONTRIBUTION_GUIDE.md](./AI_CONTRIBUTION_GUIDE.md)（以及工具导出的 `PROMPT_FOR_YOUR_AI.md` 与 `pending_en/`）发给你的 AI，产出文件放入 `packs/user_custom/<namespace>.json`，随后在翻译工具中点击 **「✅ 校验并刷新我的 AI 扩展库」** 或运行 `python -m mcl10n refresh-library` 即可激活。
