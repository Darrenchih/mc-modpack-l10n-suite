# MC Modpack Localization Suite v3.0（Minecraft 分离式简体中文汉化套件）

一套 **「翻译工具」与「独立翻译库」彻底解耦** 的零第三方依赖（纯 Python 3.10+ 标准库）Minecraft 整合包简体中文汉化方案：
- **严格白名单 + 跳过已自带完整汉化保护**：绝不向游戏塞入粗糙机翻，绝不覆盖模组原本已有且完整的 `zh_cn.json`。
- **AI 友好自主扩展协议**：任何用户都可以一键导出待译任务包，让自己的 AI（ChatGPT / Claude / Gemini / Ollama）按照精校术语表与 13 组不可机翻分流规则，往 `library/packs/user_custom/` 自由扩充新模组译文。

---

## 仓库结构

```text
mc-modpack-l10n-suite/
├── toolkit/                  # 独立翻译工具引擎（CLI + 本地浏览器 Web 工作台 + 单元测试）
│   ├── run_toolkit.bat       # Windows 双击直接启动可视化 Web 工作台
│   ├── toolkit.config.json   # 外部翻译库挂载配置（默认指向 ../library，可热切换任意目录）
│   └── mcl10n/               # 核心引擎源码（零第三方依赖）
└── library/                  # 独立纯数据翻译库（可单独复制/分享/交由个人 AI 扩充）
    ├── library.manifest.json # 版本化索引清单
    ├── AI_CONTRIBUTION_GUIDE.md  # 给使用者个人 AI 阅读的标准扩展协议
    ├── glossaries/           # D&D 5E 精校术语表（233条）+ Minecraft 常用字词表（194行 + 13组分流规则）+ custom/
    ├── packs/
    │   ├── user_custom/      # ★ 最高优先级：用户或个人 AI 新增模组译文 (<namespace>.json)
    │   ├── tier1_curated/    # Tier 1 精校已验证白名单（460 个模组 / 42,804 条纯简中词条）
    │   └── tier2_cfpa_verified/  # Tier 2 CFPA 社区纯简中验证扩展库（2,084 个模组 / 373,641 条词条）
    └── books/                # 已验证的 Patchouli / 模组指南书（1,849 份）
```

**去重总支持规模**：**2,352 个已验证模组命名空间 + 1,849 份指南手册**（含 Otherworld D&D 5E 全套、Modrinth 热门常驻模组如 Distant Horizons / JEI / Xaero / Collective / Open Parties & Claims，1.21.1 主表全部 24 个零汉化模组与高频设定辅助模组，以及 **All the Mods 10 (ATM10 v8.6 / 494 Mods)** 全部 397 个模组命名空间 100% 覆盖）。

---

## 快速上手（Windows 图形化）

1. 下载本仓库（或从 **Releases** 下载 `mc-modpack-l10n-suite-v3.1.0.zip` 并解压）。
2. 双击 `toolkit/run_toolkit.bat`，浏览器自动打开本地工作台 `http://127.0.0.1:8765/`。
3. 点击 **「📁 浏览选择资料夹」** 选定任意目标文件夹（完整整合包根目录，或只放了几个 `.jar` 的独立文件夹）→ **「扫描此资料夹」** → **「生成汉化包 (.zip)」** 或 **「打包并安装启用」**。
4. 若遇到库中尚未收录的新模组：点击 **「🤖 为我的 AI 导出未收录模组待译任务包」**，交给你自己的 AI 翻译后存入 `library/packs/user_custom/`，点 **「✅ 校验并刷新我的 AI 扩展库」** 即可激活复用！

## 命令行快速参考

```powershell
cd toolkit
python -m mcl10n apply-verified "你的整合包或mods资料夹" --mode tier1_only -o ./Verified-ZH_CN.zip
python -m mcl10n apply-verified "你的整合包目录" --mode all_verified --install
python -m mcl10n export-ai-task "你的整合包或mods资料夹" -o ./my_ai_task
python -m mcl10n refresh-library
python -m mcl10n registry --search distanthorizons
```

## 开源与致谢
- 社区底包部分源自 [CFPAOrg/Minecraft-Mod-Language-Package](https://github.com/CFPAOrg/Minecraft-Mod-Language-Package) 并经纯简中与格式占位符校验过滤。
- 本仓库**不包含任何第三方模组 `.jar` 原文件**，仅提供纯文本语言与术语配置数据及本地化辅助工具。
