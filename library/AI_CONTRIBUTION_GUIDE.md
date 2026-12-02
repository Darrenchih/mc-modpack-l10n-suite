# 独立翻译库接入与 AI 自主扩展指南 (`mc-l10n-library`)

本文件夹是**与翻译工具完全分离的纯数据翻译库**。你可以将它单独备份、同步到 GitHub、分享给朋友，或者直接让**你自己的 AI（ChatGPT / Claude / Gemini / Codex / 本地 Ollama）**根据你的需要往里面新增任意模组译文或自定义术语表。

---

## 目录结构（标准协议 v3.0）

```text
mc-l10n-library/
├── library.manifest.json              # 翻译库总清单（工具通过 `refresh-library` 自动维护）
├── AI_CONTRIBUTION_GUIDE.md           # 本规范（可直接发给你的 AI 阅读）
├── glossaries/
│   ├── dnd5e_zh_cn_official.json      # D&D 5E 精校术语表（以 英文||类别 作复合 key）
│   ├── minecraft_common_terms_zh_cn.json  # Minecraft 常用词与 13 组不可机翻分流规则
│   ├── sources/                       # 原始参考 TSV / MD 档案备份
│   └── custom/                        # ★ 放你或你的 AI 新增的自定义领域术语表 (.json)
├── packs/
│   ├── user_custom/                   # ★【最高优先级】放你或你的 AI 新增的模组译文 (<namespace>.json)
│   ├── tier1_curated/                 # 精校已验证模组库（核心 D&D + 高频热门与辅助模组）
│   └── tier2_cfpa_verified/           # CFPA 社区纯简中验证扩展库
└── books/                             # 已验证的 Patchouli / 模组指南书 (assets/...)
```

**加载覆盖优先级（高 → 低）**：`user_custom` > `tier1_curated` > `tier2_cfpa_verified`。
且工具默认严格保护模组自带的完整简中：**绝不覆盖模组原本已有且完整的 `zh_cn.json`**，只补充真正缺失的键。

---

## 如何让「你自己的 AI」向本库新增模组翻译

### 第 1 步：用翻译工具一键导出「AI 待译任务包」
在翻译工具 Web 工作台（或 CLI）对你的整合包/资料夹点击 **「🤖 为我的 AI 导出待译任务包」**：
```powershell
python -m mcl10n export-ai-task "你的整合包或mods资料夹" -o "./my_ai_task"
```
工具会自动过滤掉已汉化和库中已有的词条，并在 `./my_ai_task/` 生成：
- `PROMPT_FOR_YOUR_AI.md`（已自动匹配好当前模组涉及的官方术语表和 13 组多义词分流规则）
- `pending_en/<namespace>.json`（真正缺失的英文键）

### 第 2 步：直接把任务包交给你的 AI
把 `PROMPT_FOR_YOUR_AI.md` 和 `pending_en/<namespace>.json` 发给你的 AI（或让本地 Coding Agent 直接读取），要求它：
1. 严格输出 **UTF-8 纯简体中文 JSON**（平铺对象 `{"key": "简体中文译文"}`），**禁止繁体字**。
2. **100% 保留所有占位符与样式代码**（`%s`, `%d`, `%.1f`, `%1$s`, `%%`, `{...}`, `§x`, `&x`, `\n`）。
3. **严格遵守一词多义分流规则**（如 `armor` 装备=盔甲 / 数值=护甲；`smelting` 矿物=冶炼 / 食物=烹饪 / 通用=烧炼；`enchantment` MC=附魔 / D&D学派=惑控学派；`durability`=耐久）。
4. 将生成的 `<namespace>.json` 保存到本翻译库的 **`packs/user_custom/<namespace>.json`**。

### 第 3 步：在翻译工具中一键校验并激活
点击 Web 工作台的 **「✅ 校验并刷新翻译库」**，或执行：
```powershell
python -m mcl10n refresh-library
```
工具会自动校验所有 `packs/user_custom/*.json` 的 JSON 语法与繁简纯度，通过后自动写入 `library.manifest.json`，立即可在所有整合包中复用！

---

## 自定义术语表 JSON 格式（放进 `glossaries/custom/`）

```json
{
  "meta": {
    "name": "我的自定义模组术语表",
    "target_locale": "zh_cn"
  },
  "terms": [
    {
      "key": "MyTerm||类别",
      "en": "MyTerm",
      "zh_cn": "我的标准译名",
      "category": "类别",
      "avoid": ["错误机翻译法"],
      "no_literal_mtl": true,
      "note": "可选语境说明"
    }
  ]
}
```
