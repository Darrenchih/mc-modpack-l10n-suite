# MC Modpack Localization Suite v4.3.0（Minecraft 全生态简繁双语汉化套件）

一套 **「翻译工具」与「独立翻译库」彻底解耦** 的 Minecraft 整合包简繁双语（`zh_cn` 简体中文 / `zh_tw` 繁體中文・台灣正體）汉化方案：
- **双语精准独立判定 + 防覆盖保护**：`zh_cn` 模式自动跳过已自带完整 `zh_cn.json` 的模组；`zh_tw` 模式独立核对每个模组的 `lang/zh_tw.json`（不把自带简中误判为已有繁中），并结合 **台湾 Minecraft 官方术语表（獄髓、終界龍、界伏盒、生態域、地獄、設定等）+ OpenCC `s2twp`** 精准补全。
- **云端术语表同步（`glossary-sync`）**：支持从 GitHub Raw URL 或团队共享路径一键拉取并校验合并专属术语表至 `library/glossaries/custom/`（SHA-256 增量防重复）。
- **动态变量正则模板匹配器（`--template-match`）**：自动从已验证译文中提炼含动态数值/百分比的骨架模板（如 `Deals 12 Fire Damage` → `Deals 35 Fire Damage`），安全迁移译文并同步支持模糊记忆检索。
- **GitHub Actions CI/CD 打包即汉化流水线（`ci-build`）**：内置 `.github/workflows/l10n-ci.yml` 与面向整合包作者的 `MODPACK_AUTHOR_CI_TEMPLATE.yml`，打 Tag 即自动校验纯度、生成简繁双语资源包与 QA 体检报告。
- **KubeJS / FancyMenu / Patchouli 深度扩展引擎（v4.0.0）**：消除模组 `lang/` 之外的汉化死角，支持扫描、AI 任务包导出、无损备份回写及 KubeJS 一键简转台湾正体。
- **本地静态 UI 溢出与跨模组术语体检器（`qa-lint`）**：打包前毫秒级检测 GUI 按钮/标题宽度溢出、残缺 `§` 格式码以及跨模组同词异译冲突。
- **社区热修补丁与云端订阅源（`.mcl10n-patch.zip` + `hotfix_feed.json`）**：支持一键导出/导入带双重 SHA-256 校验的社区补丁，并可通过 GitHub 订阅源一键检查并拉取增量更新。
- **Windows 免 Python 单文件便携打包脚本（`build_exe.bat`）**：支持用 PyInstaller 构建单文件 `MCL10N-Workbench.exe`，普通玩家免装 Python 双击即用。
- **Lapis Cartographer 工程级 Web 工作台（v4.3.0）**：内置「深青金石鎏金 / 制图白昼 / 玄武祖母绿」三套主题、SVG 覆盖率环形仪表盘、三段式流水线导引、`Ctrl+K` 全局模组命令面板、双栏 CAT 词条编辑器（含 **Minecraft `§`/`%s` 原生提示框实时预览**）及内联 QA / 扩展诊断抽屉。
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

**去重总支持规模**：**4,289 个已验证模组命名空间 + 5,135 份指南手册**（原生支持 MC `1.10.2–1.21.1+` 的 `.lang` 与 `.json` 双格式及简繁双语 `zh_cn` / `zh_tw`，**世界下载量前 20 大热门整合包全部 1,702 个去重模组、462,146 条词条实现 100.00% 全量简繁覆盖**）。

---

## 快速上手（Windows 图形化）

1. 下载本仓库（或解压 `mc-modpack-l10n-suite-v4.1.0.zip`）。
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

## 开源协议、致谢与免责声明
- **双协议分层说明**：详见根目录 [LICENSE](./LICENSE) 与 [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)。
  - 工具源码（`toolkit/`、`.github/`）采用 **MIT License** 开源。
  - `library/packs/tier2_cfpa_verified/` 及源自社区的指南书数据源自 [CFPAOrg/Minecraft-Mod-Language-Package](https://github.com/CFPAOrg/Minecraft-Mod-Language-Package)，遵循 **`CC BY-NC-SA 4.0`（署名-非商业性使用-相同方式共享）** 协议，**不可用于商业/广告变现分发**。
- 本仓库**不包含任何第三方模组 `.jar` 原文件或游戏二进制代码**，仅提供纯文本语言映射、术语参考及本地化辅助工具。
- **官方免责声明**：`NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.`
