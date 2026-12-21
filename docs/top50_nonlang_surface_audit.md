# Minecraft Top-50 整合包非语言文件（Non-Lang）全文本盲区探针报告

- **扫描时间**：`2026-12-21T18:19:06`
- **探针范围**：全部 `50 / 50` 个锁定整合包压缩包中央目录（HTTP Range 零整包下载探针，`ERR=0`）
- **全库手册补充核查**：`library/books/` 共 `5,135` 份文件（`4,232` Patchouli `.json` + `607` GuideME `.md` + `261` `.txt` + `18` `.lang` + `8` `.json5`），实时 `zh_tw` 动态转换校验通过 `4,232/4,232` JSON、`894/894` 文本手册，`0` 处 Patchouli 宏损坏。

## 1. 全 50 包非 `lang` 文本面汇总

| 文本类型 | 文件总数 | 涉及包数 | 代表整合包（Top-5） | 当前状态 |
| --- | ---: | ---: | --- | --- |
| FTB 任务书 (`.snbt`/`.json`) | 7,636 | 17 | `minecraft-eternal` (3126), `roguelike-adventures-and-dungeons` (2721), `all-the-mods-10` (1021), `all-the-mods-9` (145), `roguelike-adventures-and-dungeons-2` (129) | 17 包已全扫；ATM10 实机 94.53%，其余 RPG 包待分包精译 |
| Paxi / OpenLoader / Global Packs 外挂包 | 4,459 | 12 | `dawn-craft` (1723), `roguelike-adventures-and-dungeons-2` (1105), `aged` (1049), `ciscos-adventure-rpg-ultimate` (249), `medieval-mc-fabric-mmc1` (132) | 扫描器已支持自动探测；包内定制覆写待逐包抽提 |
| KubeJS 脚本与自定义语言 | 2,537 | 13 | `all-the-mods-10` (761), `all-the-mods-9` (512), `deceasedcraft` (341), `all-the-mods-8` (279), `all-the-mods-6` (279) | ATM10 KubeJS 检出缺 1,768 条，其余 12 包待抽提 |
| 整合包内置覆写语言 (`overrides/**/lang/`) | 1,137 | 27 | `all-the-mods-10` (488), `deceasedcraft` (181), `cursed-walking-a-modern-zombie-apocalypse` (72), `cave-horror-project` (66), `roguelike-adventures-and-dungeons-2` (54) | 含 DeceasedCraft NPC 键值与多包自定义词条，待全量合并 |
| 非 FTB 任务系统 (Heracles / BetterQuesting / HQM) | 563 | 5 | `landscapes-reimagined-genesis` (544), `ftb-infinity-evolved` (10), `rlcraft` (4), `stoneblock` (3), `roguelike-adventures-and-dungeons` (2) | 首次探明（Landscapes 544 档、RLCraft/RAD/StoneBlock/FTB Infinity） |
| FancyMenu 自定义主界面布局 | 325 | 22 | `prominence-2-hasturian-era` (31), `cave-horror-project` (30), `better-mc-forge-bmc4` (28), `cursed-walking-a-modern-zombie-apocalypse` (28), `medieval-mc-fabric-mmc1` (28) | 扫描与回写引擎已就绪，待逐包精校界面文案 |
| 职业选择 / 起源 / 技能树 (`dcclasses` / `puffish_skills`) | 254 | 5 | `dawn-craft` (100), `prominence-2-hasturian-era` (71), `ciscos-adventure-rpg-ultimate` (42), `deceasedcraft` (36), `aged` (5) | 首次探明（DawnCraft 100 档、Prominence II 71 档、Cisco's 42 档） |
| NPC / 村民剧情对话 (`dochi_rpg_maker` 等) | 229 | 5 | `deceasedcraft` (221), `rso` (4), `rlcraft` (2), `prominence-2-hasturian-era` (1), `ciscos-adventure-rpg-ultimate` (1) | 首次探明（DeceasedCraft 193–221 档对话 JSON） |
| 整合包覆写 Patchouli 手册 | 172 | 3 | `vault-hunters-1-18-2` (62), `zombie-invade-100-days` (61), `landscapes-reimagined-genesis` (49) | VH3 / Zombie Invade / Landscapes 3 包共 172 档 |
| 整合包直接打包的 Jar (`overrides/mods/*.jar`) | 164 | 23 | `fresh-smooth` (26), `slimes-adventure` (20), `cursed-walking-a-modern-zombie-apocalypse` (18), `ftb-presents-stoneblock-2` (18), `zombie-invade-100-days` (16) | 23 包共 164 个内嵌 Jar，待补齐独立扫描 |
| 数据包自定义进度 (`advancements/*.json`) | 88 | 7 | `dawn-craft` (33), `deceasedcraft` (23), `roguelike-adventures-and-dungeons-2` (18), `crazy-craft-updated` (5), `all-the-mods-8` (4) | DawnCraft 33 档、DeceasedCraft 23 档、RAD2 18 档 |
| 其他指南文档 (`ftbguides` 等) | 1 | 1 | `roguelike-adventures-and-dungeons` (1) | RAD 1 档 |
