# MC Modpack Localization Suite v3.6.0（Minecraft 分离式简繁双语汉化套件）

一套 **「翻译工具」与「独立翻译库」彻底解耦** 的 Minecraft 整合包简繁双语（`zh_cn` 简体中文 / `zh_tw` 繁體中文・台灣正體）汉化方案：
- **双语精准独立判定 + 防覆盖保护**：`zh_cn` 模式自动跳过已自带完整 `zh_cn.json` 的模组；`zh_tw` 模式独立核对每个模组的 `lang/zh_tw.json`（不把自带简中误判为已有繁中），并结合 **台湾 Minecraft 官方术语表（獄髓、終界龍、界伏盒、生態域、地獄、設定等）+ OpenCC `s2twp`** 精准补全。
- **工程级桌面风格 Web 工作台（v3.5.0）**：参考 Linear / Modrinth App / Crowdin 设计的左侧常驻导航栏 + 顶栏分段开关（`简体/繁體`、`zh_cn/zh_tw`、明暗双主题）+ 内置双栏 CAT 词条编辑器（左栏实时检索全部 2,352 模组、右栏中英并排编辑与 `Ctrl+S` 快捷保存、可折叠批量替换与底部活动日志）。
- **内置可视化词条编辑器（零 AI 精校）**：支持中英并排编辑、IP/动漫专名一键预览与批量替换、单条恢复默认，增量写入 `packs/user_custom/` 或 `packs/user_custom_zh_tw/`，绝不污染底库。
- **通用 FTB Quests 任务书汉化引擎（1.16–1.21+）**：自动兼容 `lang_v21` 与旧版内联 SNBT，支持游戏内真实物品名对齐（JEI 一致性）、跨整合包句库记忆复用，以及一键将现有 `lang/zh_cn/` 转为台湾正体 `lang/zh_tw/`。
- **AI 友好自主扩展协议**：一键导出待译任务包，让用户自己的 AI 按照精校术语表与 13 组不可机翻分流规则自由扩充独立翻译库。

---

## 仓库结构

```text
mc-modpack-l10n-suite/
├── toolkit/                  # 独立翻译工具引擎（CLI + 本地浏览器 Web 工作台 + 13 项单元测试）
│   ├── run_toolkit.bat       # Windows 双击直接启动可视化 Web 工作台
│   ├── toolkit.config.json   # 外部翻译库挂载配置（默认指向 ../library，可热切换任意目录）
│   └── mcl10n/               # 核心引擎源码（含 zh_tw 台湾正体引擎、通用 FTB 引擎、可视化编辑器）
└── library/                  # 独立纯数据翻译库（可单独复制/分享/交由个人 AI 扩充）
    ├── library.manifest.json # 版本化索引清单
    ├── AI_CONTRIBUTION_GUIDE.md  # 给使用者个人 AI 阅读的标准扩展协议
    ├── glossaries/           # D&D 5E 精校术语表 + Minecraft 常用字词表 (13组分流) + 台湾正体官方词库覆写表（含宝可梦/科技/RPG）
    ├── packs/
    │   ├── user_custom/      # ★ 最高优先级：用户或个人 AI 新增简中译文 (<namespace>.json)
    │   ├── user_custom_zh_tw/# ★ 最高优先级：用户或个人 AI 新增繁中（台灣正體）译文 (<namespace>.json)
    │   ├── tier1_curated/    # Tier 1 精校已验证白名单（833 个模组 / 79,820 条词条）
    │   └── tier2_cfpa_verified/  # Tier 2 全版本 CFPA 社区已验证扩展库（3,669 个模组 / 703,892 条词条）
    └── books/                # 已验证的 Patchouli / 模组指南书（5,135 份）
```

**去重总支持规模**：**4,289 个已验证模组命名空间 + 5,135 份指南手册**（原生支持 MC `1.10.2–1.21.1+` 的 `.lang` 与 `.json` 双格式及简繁双语 `zh_cn` / `zh_tw`，**100% 覆盖世界下载量前 20 大热门整合包全部 1,702 个去重模组**，包括 RLCraft、ATM10/9/8/6、Pixelmon、Better MC BMC4、Fabulously Optimized、Prominence II、Zombie Invade 100 Days、SkyFactory 4/3、Cobblemon、COBBLEVERSE、DawnCraft、DeceasedCraft、Cave Horror Project、RAD、SevTech: Ages、Vault Hunters 等）。

---

## 快速上手（Windows 图形化）

1. 下载本仓库（或解压 `mc-modpack-l10n-suite-v3.6.0.zip`）。
2. 双击 `toolkit/run_toolkit.bat`，浏览器自动打开本地工作台 `http://127.0.0.1:8765/`。
3. 在顶栏按需切换 **「🌐 界面语言」**（简体中文 / 繁體中文）与 **「🎯 汉化输出」**（`zh_cn` / `zh_tw`）。
4. 选定任意目标文件夹（完整整合包或单独的 `mods/` 文件夹）→ **「扫描此资料夹」** → **「生成汉化包 (.zip)」** 或 **「打包并安装启用」**。
5. 需要定制动漫/IP 专名时，切到 **「3. ✏️ 可视化词条编辑器」** 即可零 AI 实时修改或一键批量替换。

## 命令行快速参考

```powershell
cd toolkit
# 简体中文 / 台湾正体定向汉化
python -m mcl10n apply-verified "你的整合包目录" --mode all_verified --locale zh_cn -o ./Verified-ZH_CN.zip
python -m mcl10n apply-verified "你的整合包目录" --mode all_verified --locale zh_tw -o ./Verified-ZH_TW.zip

# 通用 FTB Quests 任务书扫描与一键简中转台湾正体
python -m mcl10n ftb-scan "你的整合包目录" --locale zh_tw
python -m mcl10n ftb-cn2tw "你的整合包目录"

# 导出未收录模组给个人 AI 翻译 & 刷新激活
python -m mcl10n export-ai-task "你的整合包目录" --locale zh_tw -o ./my_ai_task
python -m mcl10n refresh-library
```

## 开源与致谢
- 社区底包部分源自 [CFPAOrg/Minecraft-Mod-Language-Package](https://github.com/CFPAOrg/Minecraft-Mod-Language-Package) 并经严格繁简与格式占位符校验过滤。
- 本仓库**不包含任何第三方模组 `.jar` 原文件**，仅提供纯文本语言与术语配置数据及本地化辅助工具。
