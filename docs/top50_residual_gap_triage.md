# Minecraft Top-50 残余缺口分诊表（Batch 13 终检更新）

- **生成时间**：`2026-12-20T18:11:22`
- **基准池（Batch 12 终检后）**：`2,456` 含语命名空间 / `535,251` 可译 Key；当前含批量层 `zh_cn` **`85.78%`**（缺 **`76,091`**）、`zh_tw` **`84.96%`**（缺 **`80,527`**）。
- **抓取/分发卡点总计（非文本本身）**：Modrinth `220` + CF Top-333 `7` + CF Med-346 `5` + CF Low-2,126 `203` = **`435`** 个上游失效/404/作者禁分发模组。

## 1. 按缺口成因分类汇总

| 成因分类 | 涉及命名空间数 | `zh_cn` 缺口 Key | `zh_tw` 缺口 Key | 处理策略 |
| --- | ---: | ---: | ---: | --- |
| `roguelike` 超大单模组（22,903 键） | 1 | 341 | 341 | 先拆结构/模板与词表，再批翻 |
| 开源可再分发纯英文待译（MIT/LGPL/GPL/MPL 等） | 249 | 14,496 | 13,397 | 最高优先 LLM 双语精译（可安全回馈公开库） |
| ARR 仅本机纯英文待译（如 `conquest`/`tensura`/`axiom`） | 108 | 11,005 | 11,061 | 本机索引清缺口，严格 `.gitignore` 不公开散布 |
| CurseForge/定制授权纯英文待译（含 1.12.2 遗留模组） | 443 | 22,500 | 24,311 | 零额度别名抢救 + 分批 LLM 双语 |
| 仅 `zh_tw` 缺口（含上游畸形/未译英文被 QA 拦截或未缓存） | 349 | 0 | 3,534 | 零额度检查/修补，或随 `zh_cn` 补齐同步生成 |

## 2. Top-40 最大残余缺口模组排名

| 排名 | Namespace | 包频 | 授权 / 可再分发 | 总 Key | `zh_cn` 缺 | `zh_tw` 缺 | 成因分类 |
| ---: | --- | ---: | --- | ---: | ---: | ---: | --- |
| 1 | `tensura` | 1 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 4,115 | 3,707 | 3,695 | `arr_local_only_pure_en` |
| 2 | `figura` | 1 | `LicenseRef-PolyForm-Noncommercial-1.0.0` (YES) | 1,838 | 1,722 | 1,720 | `oss_redistributable_pure_en` |
| 3 | `primal` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 1,183 | 967 | 968 | `restricted_or_cf_pure_en` |
| 4 | `structurize` | 6 | `curseforge_local` (LOCAL-ONLY) | 1,150 | 211 | 914 | `restricted_or_cf_pure_en` |
| 5 | `axiom` | 4 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 1,203 | 826 | 818 | `arr_local_only_pure_en` |
| 6 | `the_deep_void` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 853 | 786 | 782 | `restricted_or_cf_pure_en` |
| 7 | `mysticism` | 1 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 797 | 762 | 754 | `arr_local_only_pure_en` |
| 8 | `mahoutsukai` | 4 | `curseforge_local` (LOCAL-ONLY) | 2,515 | 0 | 690 | `tw_only_qa_filtered_or_uncached_cn` |
| 9 | `cobblepedia` | 1 | `GPL-3.0-only` (YES) | 720 | 685 | 684 | `oss_redistributable_pure_en` |
| 10 | `witchery` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 1,484 | 640 | 636 | `restricted_or_cf_pure_en` |
| 11 | `mushroomquest` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 635 | 604 | 594 | `restricted_or_cf_pure_en` |
| 12 | `furniture` | 1 | `LicenseRef-custom` (YES) | 915 | 591 | 585 | `oss_redistributable_pure_en` |
| 13 | `punchy` | 2 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 722 | 583 | 578 | `arr_local_only_pure_en` |
| 14 | `wizardry` | 2 | `curseforge_resolved` (LOCAL-ONLY) | 706 | 582 | 570 | `restricted_or_cf_pure_en` |
| 15 | `sgjourney` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 1,213 | 566 | 576 | `restricted_or_cf_pure_en` |
| 16 | `arcaneapprentices` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 576 | 559 | 556 | `restricted_or_cf_pure_en` |
| 17 | `unusualend` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 597 | 44 | 531 | `restricted_or_cf_pure_en` |
| 18 | `apocalypsenow` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 592 | 530 | 529 | `restricted_or_cf_pure_en` |
| 19 | `starcatcher` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 1,253 | 516 | 514 | `restricted_or_cf_pure_en` |
| 20 | `midnight` | 2 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 510 | 499 | 498 | `arr_local_only_pure_en` |
| 21 | `soulsweapons` | 2 | `CC0-1.0` (YES) | 1,019 | 0 | 486 | `tw_only_qa_filtered_or_uncached_cn` |
| 22 | `conquest` | 1 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 18,252 | 486 | 486 | `arr_local_only_pure_en` |
| 23 | `wildlife` | 1 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 595 | 485 | 479 | `arr_local_only_pure_en` |
| 24 | `xreliquary` | 7 | `curseforge_resolved` (LOCAL-ONLY) | 761 | 483 | 483 | `restricted_or_cf_pure_en` |
| 25 | `gtceu` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 4,719 | 437 | 481 | `restricted_or_cf_pure_en` |
| 26 | `conquest_armory` | 1 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 477 | 469 | 469 | `arr_local_only_pure_en` |
| 27 | `amethyst_imbuement` | 1 | `MIT` (YES) | 1,248 | 465 | 453 | `oss_redistributable_pure_en` |
| 28 | `farm_and_charm` | 1 | `LicenseRef-Custom` (YES) | 681 | 445 | 367 | `oss_redistributable_pure_en` |
| 29 | `levinide` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 440 | 434 | 435 | `restricted_or_cf_pure_en` |
| 30 | `wildernature` | 1 | `LicenseRef-Custom` (YES) | 552 | 429 | 424 | `oss_redistributable_pure_en` |
| 31 | `bakery` | 3 | `LicenseRef-Custom` (YES) | 588 | 421 | 241 | `oss_redistributable_pure_en` |
| 32 | `atmospherics` | 1 | `LicenseRef-All-Rights-Reserved` (LOCAL-ONLY) | 468 | 413 | 399 | `arr_local_only_pure_en` |
| 33 | `repurposed_structures` | 7 | `LGPL-3.0-only` (YES) | 457 | 411 | 249 | `oss_redistributable_pure_en` |
| 34 | `meadow` | 2 | `LicenseRef-custom` (YES) | 656 | 398 | 136 | `oss_redistributable_pure_en` |
| 35 | `oneconfig` | 1 | `LicenseRef-LGPL-3.0-with-Additional-Terms-Applicable-to-OneConfig` (YES) | 489 | 394 | 388 | `oss_redistributable_pure_en` |
| 36 | `skilltree` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 582 | 381 | 386 | `restricted_or_cf_pure_en` |
| 37 | `alchemicalwizardryBooks` | 6 | `curseforge_resolved` (LOCAL-ONLY) | 398 | 376 | 376 | `restricted_or_cf_pure_en` |
| 38 | `erebus` | 2 | `curseforge_resolved` (LOCAL-ONLY) | 486 | 369 | 370 | `restricted_or_cf_pure_en` |
| 39 | `treasure2` | 1 | `curseforge_resolved` (LOCAL-ONLY) | 595 | 368 | 370 | `restricted_or_cf_pure_en` |
| 40 | `candlelight` | 1 | `LicenseRef-Custom` (YES) | 605 | 368 | 365 | `oss_redistributable_pure_en` |

## 3. 17 个 FTB 任务整合包残余与低复用分诊

| # | 整合包 | 格式 | 可译任务条数 | 当前 `zh_cn` 覆蓋% | 说明 / 低复用原因 |
| ---: | --- | --- | ---: | ---: | --- |
| #02 | `all-the-mods-10` | `lang_v21` | 9,927 | 89.21% | ATM10 实机已达 94.53%（9,396 / 9,940，缺 544 条） |
| #24 | `roguelike-adventures-and-dungeons-2` | `legacy_chapters` | 4,111 | 0.32% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #06 | `prominence-2-hasturian-era` | `legacy_chapters` | 3,759 | 0.24% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #10 | `all-the-mods-8` | `legacy_chapters` | 3,695 | 19.46% | 与 ATM10 高度共享任务文本 |
| #16 | `all-the-mods-6` | `legacy_chapters` | 1,832 | 8.08% | 与 ATM10 高度共享任务文本 |
| #09 | `deceasedcraft` | `legacy_chapters` | 1,636 | 0.00% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #21 | `ciscos-adventure-rpg-ultimate` | `legacy_chapters` | 1,324 | 0.23% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #05 | `all-the-mods-9` | `legacy_chapters` | 738 | 49.19% | 与 ATM10 高度共享任务文本 |
| #08 | `dawn-craft` | `legacy_chapters` | 705 | 0.57% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #28 | `medieval-mc-fabric-mmc1` | `legacy_chapters` | 630 | 0.63% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #11 | `cursed-walking-a-modern-zombie-apocalypse` | `legacy_chapters` | 591 | 0.17% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #26 | `crazy-craft-updated` | `legacy_chapters` | 512 | 1.76% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #17 | `cave-horror-project` | `legacy_chapters` | 430 | 0.00% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #04 | `better-mc-forge-bmc4` | `legacy_chapters` | 399 | 0.75% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #13 | `roguelike-adventures-and-dungeons` | `legacy_chapters` | 315 | 0.00% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #30 | `all-in-one-modded-one-block` | `legacy_chapters` | 308 | 1.30% | 独立原创剧情/RPG 叙事，跨包原文复用率 <2%，需分包 LLM 批翻 |
| #23 | `minecraft-eternal` | `no_translatable` | 0 | 100.00% | 与 ATM10 高度共享任务文本 |
