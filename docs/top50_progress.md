# Minecraft Top-50 热门整合包双语精校汉化进度（Batch 12 终检 Checkpoint）

- **最后更新**：`2026-12-19T19:45:18`（榜单抓取日期：`2026-12-19`）
- **最新已完成并验证批次**：`Batch 12 (Final 50-Pack Verification, N=300 Sample Audit & ARR Compliance Audit)`
- **逐包覆盖率证明详表**：见 `docs/top50_pack_coverage_proof.md`（50 / 50 整合包全部逐包核算）

## 1. 全宇宙汇总指标（严格区分「精校+自带」与「独立批量层」，`zh_cn`/`zh_tw` 分算）

| 审计维度 | 仅精校 + 上游自带（不含批量层） | 含独立批量层（`tier2_bulk_*`，0 错误） | 备注 |
| --- | --- | --- | --- |
| **全 Top-50 去重总池**（`2,456` ns / `535,251` Key）— **`zh_cn`** | `448,259 / 535,251` (`83.75%`) | **`459,160 / 535,251` (`85.78%`)** | 覆盖 100% Modrinth (1,670) + 100% CF (2,805) |
| **全 Top-50 去重总池**（`2,456` ns / `535,251` Key）— **`zh_tw`** | `125,280 / 535,251` (`23.41%`) | **`454,724 / 535,251` (`84.96%`)** | 独立台湾 MC 术语在地化管线（非简繁直转） |
| Modrinth 全量 (1,670 模组)（`1304` ns / `359,485` Key）— `zh_cn` | `325,472 / 359,485` (`90.54%`) | **`331,224 / 359,485` (`92.14%`)** | 缺 `28,261` |
| Modrinth 全量 (1,670 模组)（`1304` ns / `359,485` Key）— `zh_tw` | `101,101 / 359,485` (`28.12%`) | **`329,645 / 359,485` (`91.7%`)** | 缺 `29,840` |
| CurseForge Top-333 (≥5 包)（`240` ns / `52,233` Key）— `zh_cn` | `46,777 / 52,233` (`89.55%`) | **`48,420 / 52,233` (`92.7%`)** | 缺 `3,813` |
| CurseForge Top-333 (≥5 包)（`240` ns / `52,233` Key）— `zh_tw` | `12,813 / 52,233` (`24.53%`) | **`47,176 / 52,233` (`90.32%`)** | 缺 `5,057` |
| CurseForge Med-346 (3–4 包)（`237` ns / `57,586` Key）— `zh_cn` | `30,905 / 57,586` (`53.67%`) | **`32,547 / 57,586` (`56.52%`)** | 缺 `25,039` |
| CurseForge Med-346 (3–4 包)（`237` ns / `57,586` Key）— `zh_tw` | `7,205 / 57,586` (`12.51%`) | **`33,163 / 57,586` (`57.59%`)** | 缺 `24,423` |
| CurseForge Low-2,126 (1–2 包)（`1349` ns / `191,844` Key）— `zh_cn` | `157,903 / 191,844` (`82.31%`) | **`164,972 / 191,844` (`85.99%`)** | 缺 `26,872` |
| CurseForge Low-2,126 (1–2 包)（`1349` ns / `191,844` Key）— `zh_tw` | `18,651 / 191,844` (`9.72%`) | **`166,442 / 191,844` (`86.76%`)** | 缺 `25,402` |
| **FTB Quests 跨包记忆库（17/17 任务包已扫）** | `tm_zh_cn`: **`8,329`** 条；`tm_zh_tw`: **`8,333`** 条 | ATM10 实机双语覆盖 **`91.76%`** (`tm_reusable=367`) | ATM9 跨包复用 `49.19%`、ATM8 `19.46%` |
| **四层翻译库全盘 QA（全 0 错）** | `tier1_curated`: `1072` / `91,928`；`tier1_curated_zh_tw`: `100` / `2,050` | `tier2_bulk_zh_cn`: `631` / `15,623`；`tier2_bulk_zh_tw`: `2140` / `346,922` | `tier2_cfpa_verified`: `3,669` / `703,887`；`books`: `4,232` |

## 2. 合规与 Git 推送边界核对

- 逐模组授权核对完成：共标注 **`2539`** 个 `redistributable: false`（ARR / 非商用 / 未知受限）文件，严格保留为本机索引并写入 `.gitignore`，**绝不提交或推送至 GitHub 公开仓库**。
- 可安全再分发文件数：**`1404`** 个（MIT / LGPL / GPL / MPL / Apache / BSD / CurseForge 允许分发）。

## 3. 已完成批次台账（Batch 1–12）

| 批次 | 状态 | 说明 |
| --- | --- | --- |
| **Batch 1** | `VERIFIED_PASS` | Clean-room original bilingual curation (MIT); preserve_existing=True (zero overwrite of existing curated/CFPA keys). Note: jade upstream is CC-BY-NC-SA-4.0 (loc |
| **Batch 2** | `VERIFIED_PASS` | Clean-room original bilingual curation (MIT); preserve_existing=True. Covers sodium, sodium-extra, notenoughanimations, midnightlib, animatica, cubes-without-bo |
| **Batch 3** | `VERIFIED_PASS` | MIT / Clean-room Curated Original (Upstream: neruina MIT, armorstatues MPL-2.0, distanthorizons LGPL-3.0, deeperdarker AGPL-3.0, resourcify LGPL-3.0, fzzy_confi |
| **Batch 4** | `VERIFIED_PASS` | Full 1,670/1,670 Modrinth HTTP Range audit + 24 high-frequency open-source mods bilingual curation (MIT/LGPL/GPL; patchouli upstream CC-BY-NC-SA-3.0). preserve_ |
| **Batch 5** | `VERIFIED_PASS` | Unlocked #11 Cursed Walking (50/50 packs) + resolved 333/333 CF top mods via GET /v1/cf/mods/{id} + bilingual curation for storagedrawers, itemfilters, geckolib |
| **Batch 6** | `VERIFIED_PASS` | Top-50 pack overrides audit (50/50 packs) + ATM10 KubeJS (atm + modern_industrialization custom machines, 11+11) + independent bilingual FTB Quests TM (library/ |
| **Batch 7** | `VERIFIED_PASS` | Dual bulk pipeline (zh_cn domain-scoped TM + zh_tw 6-stage en_us-anchored Taiwan MC lexicon & OpenCC s2twp); strictly isolated from tier1_curated / tier1_curate |
| **Batch 8A** | `VERIFIED_PASS` | Zero-quota builtin zh_cn remote jar caching (2 ns / 1823 builtin keys, 47 ok / 0 blockers) + enriched TM + 6-stage Taiwan zh_tw bulk pipeline; strictly isolated |
| **Batch 8B** | `VERIFIED_PASS` | Clean-room bilingual curation for 32 high-freq/OSS mods (17 >=5-pack + extrautils2 + harvestcraft + alchemicalwizardry + 12 open-source 2-4 pack mods: wakes, st |
| **Batch 9** | `VERIFIED_PASS` | CurseForge medium-freq 3-4 pack mods (346 targets, meta_ok=346, jar_ok=341, no_lang=103, blockers=5, 237 ns / 57586 keys) + builtin zh_cn caching + dual bulk pi |
| **Batch 10** | `VERIFIED_PASS` | Scanned 17/17 FTB quest packs via HTTP Range (mediafilez.forgecdn.net) + local ATM10; grew bilingual FtbTranslationMemory to 8329 zh_cn / 8333 zh_tw (+148 curat |
| **Batch 11** | `VERIFIED_PASS` | CurseForge low-freq 1-2 pack mods (2126 targets -> 2,805/2,805 CF projects audited! meta_ok=2031, jar_ok=1923, no_lang=535, blockers=203, 1349 ns / 191844 keys) |
| **Batch 12** | `VERIFIED_PASS` | Final 50-pack per-pack coverage proof (100% Modrinth 1,670 + 100% CurseForge 2,805 audited; 2456 unique namespaces / 535251 translatable keys), fresh N=300 rand |
