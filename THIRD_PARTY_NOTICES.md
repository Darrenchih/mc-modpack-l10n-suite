# Third-Party Notices, Licensing & Trademark Disclaimers

## 1. Minecraft / Mojang Disclaimer
**NOT AN OFFICIAL MINECRAFT PRODUCT. NOT APPROVED BY OR ASSOCIATED WITH MOJANG OR MICROSOFT.**

Minecraft is a trademark of Mojang Synergies AB / Microsoft Corporation. This toolkit and repository are independent community utilities and do not distribute any Minecraft game binaries, client/server code, or proprietary game assets.

---

## 2. Clean-Room Distribution Policy & Mod Authors' Rights
- This repository **does NOT contain or redistribute any third-party mod `.jar` files, compiled code, or binary game assets**.
- Localization files consist solely of plain-text language mappings, glossary references, and tooling scripts.
- If you are a mod author or rights holder and believe any localization entry or guidebook file in `library/` infringes your license (such as an All Rights Reserved policy), please open an Issue on this repository with the affected namespace(s) for prompt removal.

---

## 3. Upstream Community Attribution

### CFPAOrg — Minecraft-Mod-Language-Package
- **Source**: https://github.com/CFPAOrg/Minecraft-Mod-Language-Package
- **License**: Creative Commons Attribution-NonCommercial-ShareAlike 4.0 International (`CC BY-NC-SA 4.0`) — https://creativecommons.org/licenses/by-nc-sa/4.0/
- **Scope in this repo**: `library/packs/tier2_cfpa_verified/` and CFPA-sourced Patchouli/mod guidebooks in `library/books/`.
- **Modifications made**: Automated validation filtering out broken format placeholders (`%s`, `%1$s`, `$(...)`), Traditional-Chinese leakage in `zh_cn` files, and standardized JSON indexing.
- **Commercial Restriction**: Per the `NC` clause, CFPA-derived data in `library/` must **NOT** be hosted or redistributed for commercial/ad-monetized purposes. Commercial web services using `toolkit/` (MIT) must exclude CFPA-derived data layers.

### D&D 5E Terminology Reference
- `library/glossaries/dnd5e_zh_cn_official.json` contains short bilingual term pairs compiled for consistency in RPG modpacks. Wizards of the Coast and Dungeons & Dragons are trademarks of Wizards of the Coast LLC; this glossary is an unofficial community reference and does not reproduce copyrighted rulebook prose.

### Optional Runtime Dependencies
- **OpenCC (`opencc-python-reimplemented`)**: Apache-2.0 License (optional runtime dependency for `s2twp` conversion; falls back cleanly to built-in lexicon converter when absent).
- **Web Fonts (`IBM Plex Sans`, `JetBrains Mono`)**: SIL Open Font License 1.1 (loaded optionally from Google Fonts in `workbench.html` with local system fallbacks).
