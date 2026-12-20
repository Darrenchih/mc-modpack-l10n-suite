"""Auto-discovery, one-click localization installation, and step-by-step guides for 14+ Minecraft mod launchers.

Covers:
  CurseForge App, Modrinth App, Prism Launcher, MultiMC, PCL2, HMCL, BakaXL, XMCL,
  ATLauncher, FTB App, GDLauncher, Technic Launcher, Official Minecraft Launcher,
  Lunar Client, Badlion Client, and Feather Client.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import sys
import threading
import time
from typing import Any, Callable

from .ftbquests import convert_ftb_cn_to_tw, scan_ftb_quests
from .packager import build_resource_pack, install_resource_pack_and_enable
from .registry import VerifiedModRegistry, normalize_locale
from .scanner import safe_load_json_bytes, scan_target_folder
from .scripts_ext import convert_kubejs_cn_to_tw, scan_modpack_extras

LAUNCHER_GUIDES: list[dict[str, Any]] = [
    {
        "id": "curseforge",
        "name": "CurseForge App",
        "group": "主流海外",
        "default_path": r"%USERPROFILE%\curseforge\minecraft\Instances\<整合包名>",
        "local_tip": "点上方「扫描本机启动器」会自动找到 CurseForge 里的所有整合包，直接点「一键汉化并启用」即可进游戏玩。",
        "web_steps": [
            "在 CurseForge 里右键整合包 → 点「Open Folder（打开文件夹）」。",
            "把里面的 mods 文件夹（有任务书可顺带 config/ftbquests）压缩成 .zip 上传到本页。",
            "下载生成的中文 .zip，放进刚才打开的 resourcepacks 文件夹，进游戏 → 选项 → 资源包启用即可。",
        ],
        "note": "如果你在 CurseForge 设置里改过安装盘（如 D 盘），工具会自动读取配置；找不到时也可直接把整合包文件夹路径贴进来。",
    },
    {
        "id": "modrinth",
        "name": "Modrinth App",
        "group": "主流海外",
        "default_path": r"%APPDATA%\ModrinthApp\profiles\<实例名>",
        "local_tip": "本机模式会自动扫描 ModrinthApp\\profiles，直接点「一键汉化并启用」，下次进游戏自动切换中文。",
        "web_steps": [
            "在 Modrinth App 打开整合包详情页 → 右上角菜单点「Open folder（打开文件夹）」。",
            "把 mods 文件夹打包成 .zip 上传到本页扫描并生成汉化包。",
            "下载的中文 .zip 放进该实例的 resourcepacks 文件夹，在游戏里启用（或在 Modrinth 的 Resource Packs 页点启用）。",
        ],
        "note": "Modrinth 原生支持在启动器页面直接管理资源包开关，放进 resourcepacks 后也能在启动器界面看到。",
    },
    {
        "id": "prism",
        "name": "Prism Launcher / MultiMC",
        "group": "多层嵌套",
        "default_path": r"%APPDATA%\PrismLauncher\instances\<实例名>\minecraft",
        "local_tip": "工具会自动钻进实例内层的 minecraft/ 子目录（避开装错外层的坑），直接一键汉化并写好 options.txt。",
        "web_steps": [
            "在 Prism / MultiMC 里选中实例 → 右侧点「打开 .minecraft / 文件夹（Folder）」。",
            "注意一定要进入里面的 minecraft（或 .minecraft）子目录，把 mods 打包成 .zip 上传。",
            "下载的中文 .zip 必须放进内层 minecraft/resourcepacks/ 里（不要放在外层 instance.cfg 旁边！）。",
        ],
        "note": "Prism 与 MultiMC 最容易踩的坑就是把资源包放进了外层目录导致不生效——本工具本地模式已自动识别并定位到内层目录。",
    },
    {
        "id": "pcl2",
        "name": "PCL2（Plain Craft Launcher 2）",
        "group": "国内主流",
        "default_path": r"<游戏目录>\.minecraft\versions\<版本名>（版本隔离）或 .minecraft",
        "local_tip": "自动识别 PCL2 版本隔离（versions\\<版本名>）与非隔离目录；若你把 PCL2 放在 D 盘便携目录，点「浏览」选对应版本文件夹后也能一键汉化。",
        "web_steps": [
            "在 PCL2 左下角点「版本设置」→「打开版本文件夹」（没开版本隔离则打开 .minecraft）。",
            "把里面的 mods 文件夹压缩成 .zip 上传到本页。",
            "把下载的中文 .zip 放进该版本文件夹下的 resourcepacks，进游戏开启资源包并把语言切到简体/繁體中文。",
        ],
        "note": "强烈建议在 PCL2 中开启「版本隔离」，避免不同整合包的汉化包和 Mod 互相串味。",
    },
    {
        "id": "hmcl",
        "name": "HMCL / BakaXL",
        "group": "国内主流",
        "default_path": r".minecraft\versions\<版本名>（及 hmcl.json 自定义目录）",
        "local_tip": "自动读取 HMCL 的版本隔离目录与自定义游戏目录，找到后直接一键汉化并启用。",
        "web_steps": [
            "在 HMCL 选中整合包版本 → 点「版本管理」→「浏览文件夹」→「游戏目录」。",
            "把里面的 mods 打包成 .zip 上传到本页扫描生成。",
            "把下载的中文 .zip 放进该目录的 resourcepacks，启动游戏启用资源包即可。",
        ],
        "note": "BakaXL 同样在实例管理页点「打开实例目录」，步骤与 HMCL 完全一致。",
    },
    {
        "id": "xmcl",
        "name": "XMCL（X Minecraft Launcher）",
        "group": "国内主流",
        "default_path": r"%APPDATA%\xmcl\instances\<实例名>",
        "local_tip": "XMCL 默认每个整合包都是独立实例文件夹，本机模式自动识别并支持一键汉化。",
        "web_steps": [
            "在 XMCL 左上角选好实例 → 点文件夹图标打开当前实例目录。",
            "压缩其中的 mods 文件夹上传至本页。",
            "将下载的中文 .zip 放进该实例的 resourcepacks 目录，或在 XMCL「资源包」页面直接拖入启用。",
        ],
        "note": "XMCL 资源包管理页支持直接把下载好的 .zip 拖进窗口，非常省事。",
    },
    {
        "id": "ftb",
        "name": "FTB App",
        "group": "主流海外",
        "default_path": r"%LOCALAPPDATA%\.ftba\instances\<实例UUID>",
        "local_tip": "FTB App 文件夹名字是一串乱码 UUID，本工具会自动读取 instance.json 显示真实整合包名字，直接点一键汉化。",
        "web_steps": [
            "在 FTB App 打开整合包 → 点「Settings（设置）」→「Open Folder（打开文件夹）」。",
            "把 mods 文件夹（及可选的 config/ftbquests）打包成 .zip 上传。",
            "将下载的中文 .zip 放入 resourcepacks 文件夹并在游戏内启用。",
        ],
        "note": "FTB 官方包通常带有大量 FTB Quests 任务书；如果联机开服，别忘了把任务书也同步到服务器。",
    },
    {
        "id": "atlauncher",
        "name": "ATLauncher / GDLauncher / Technic",
        "group": "主流海外",
        "default_path": r"%APPDATA%\ATLauncher\instances\<包名> | gdlauncher_carbon | .technic\modpacks",
        "local_tip": "三款启动器的默认目录都已纳入自动扫描，直接点「一键汉化并启用」即可。",
        "web_steps": [
            "在启动器里点对应整合包的「Open Folder（打开目录）」。",
            "将里面的 mods 文件夹打包为 .zip 上传本页。",
            "把生成的中文 .zip 放进该实例的 resourcepacks 目录并启用。",
        ],
        "note": "GDLauncher 若自定义过 Runtime Path，可在启动器 Settings → Runtime Path 查看位置。",
    },
    {
        "id": "official",
        "name": "官方启动器（Minecraft Launcher）",
        "group": "官方 / 客户端",
        "default_path": r"%APPDATA%\.minecraft（自动解析 launcher_profiles.json 自定义目录）",
        "local_tip": "会自动解析 launcher_profiles.json 里每个 Forge/Fabric 配置指定的独立游戏目录，直接一键汉化。",
        "web_steps": [
            "打开官方启动器 →「配置（Installations）」→ 鼠标移到你的模组配置上点右侧文件夹图标。",
            "把该目录里的 mods 文件夹打包成 .zip 上传。",
            "下载的中文 .zip 放进该目录的 resourcepacks，启动游戏在「资源包」里拖到右侧启用。",
        ],
        "note": "如果多个版本共用 .minecraft，建议为不同整合包在「配置」里单独指定「游戏目录」。",
    },
    {
        "id": "lunar",
        "name": "Lunar / Badlion / Feather Client",
        "group": "官方 / 客户端",
        "default_path": r"%USERPROFILE%\.lunarclient\offline\files | %APPDATA%\feather\profiles\<配置>\.minecraft",
        "local_tip": "这些 PVP 客户端加载的 Fabric/Forge 模组完全兼容标准中文资源包：一键放进 resourcepacks 即可汉化所有模组物品与界面。",
        "web_steps": [
            "在 Lunar / Badlion / Feather 启动器进入你的 Fabric/Forge 配置，点「打开模组目录（Mods Folder）」。",
            "把里面的 .jar 模组打包成 .zip 上传到本页，生成专属中文资源包。",
            "进游戏点「选项 → 资源包 → 打开资源包文件夹」，把下载的中文 .zip 丢进去并启用。",
        ],
        "note": "边界说明：游戏本体与所有外挂 Fabric/Forge 模组都能完美汉化；但 Lunar/Badlion 自己闭源的悬浮 HUD 菜单不走 MC 资源包，需在客户端自身设置里切换中文。",
    },
]


def _resolve_game_dir(candidate_dir: str) -> str:
    """Resolve Prism/MultiMC/Feather outer instance directories down to the actual game directory (`minecraft/` or `.minecraft/`)."""
    abs_dir = os.path.abspath(candidate_dir)
    if os.path.isdir(os.path.join(abs_dir, "mods")) or os.path.isfile(os.path.join(abs_dir, "options.txt")):
        return abs_dir
    for sub in ("minecraft", ".minecraft"):
        inner = os.path.join(abs_dir, sub)
        if os.path.isdir(inner) and (
            os.path.isdir(os.path.join(inner, "mods"))
            or os.path.isdir(os.path.join(inner, "resourcepacks"))
            or os.path.isfile(os.path.join(inner, "options.txt"))
        ):
            return inner
    return abs_dir


def _read_prism_name(instance_root: str) -> str:
    cfg = os.path.join(instance_root, "instance.cfg")
    if os.path.isfile(cfg):
        try:
            with open(cfg, "r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    if line.startswith("name="):
                        val = line.split("=", 1)[1].strip()
                        if val:
                            return val
        except OSError:
            pass
    return os.path.basename(instance_root)


def _read_json_name(json_path: str, fallback: str) -> str:
    if os.path.isfile(json_path):
        try:
            with open(json_path, "rb") as f:
                obj = safe_load_json_bytes(f.read())
            if isinstance(obj, dict):
                nm = str(obj.get("name") or obj.get("title") or "").strip()
                if nm:
                    return nm
        except OSError:
            pass
    return fallback


def _inspect_instance(launcher_id: str, launcher_name: str, display_name: str, game_dir: str) -> dict[str, Any] | None:
    if not os.path.isdir(game_dir):
        return None
    mods_dir = os.path.join(game_dir, "mods")
    jar_count = 0
    if os.path.isdir(mods_dir):
        try:
            jar_count = sum(1 for f in os.listdir(mods_dir) if f.lower().endswith(".jar"))
        except OSError:
            jar_count = 0
    has_ftb = os.path.isdir(os.path.join(game_dir, "config", "ftbquests", "quests"))
    has_kjs = os.path.isdir(os.path.join(game_dir, "kubejs"))
    has_options = os.path.isfile(os.path.join(game_dir, "options.txt"))

    # Require at least one mod jar, ftbquests, or kubejs so we don't spam empty vanilla folders
    if jar_count == 0 and not has_ftb and not has_kjs:
        return None

    rp_dir = os.path.join(game_dir, "resourcepacks")
    installed_packs: list[str] = []
    if os.path.isdir(rp_dir):
        try:
            installed_packs = [
                f for f in sorted(os.listdir(rp_dir))
                if "-verified-zh_" in f.lower() and f.lower().endswith(".zip")
            ]
        except OSError:
            pass

    return {
        "launcher_id": launcher_id,
        "launcher_name": launcher_name,
        "name": display_name or os.path.basename(game_dir),
        "game_dir": os.path.abspath(game_dir),
        "jar_count": jar_count,
        "has_ftbquests": has_ftb,
        "has_kubejs": has_kjs,
        "has_options": has_options,
        "already_installed_packs": installed_packs,
    }


def _scan_mc_dot_root(
    mc_root: str,
    launcher_id: str,
    launcher_name: str,
    out: list[dict[str, Any]],
    seen: set[str],
) -> None:
    """Scan a `.minecraft` directory handling BOTH version-isolated (`versions/<ver>/`) and root installs."""
    if not os.path.isdir(mc_root):
        return

    # 1. Version-isolated instances (PCL2 / HMCL / BakaXL)
    versions_dir = os.path.join(mc_root, "versions")
    if os.path.isdir(versions_dir):
        try:
            for ver in sorted(os.listdir(versions_dir)):
                vpath = os.path.join(versions_dir, ver)
                if not os.path.isdir(vpath):
                    continue
                real = os.path.realpath(vpath)
                if real in seen:
                    continue
                rec = _inspect_instance(launcher_id, f"{launcher_name} (版本隔离)", ver, vpath)
                if rec:
                    seen.add(real)
                    out.append(rec)
        except OSError:
            pass

    # 2. Root `.minecraft` (non-isolated)
    real_root = os.path.realpath(mc_root)
    if real_root not in seen:
        rec = _inspect_instance(launcher_id, launcher_name, os.path.basename(mc_root) or ".minecraft", mc_root)
        if rec:
            seen.add(real_root)
            out.append(rec)

    # 3. Official launcher_profiles.json custom gameDirs
    prof_fp = os.path.join(mc_root, "launcher_profiles.json")
    if os.path.isfile(prof_fp):
        try:
            with open(prof_fp, "rb") as f:
                pdata = safe_load_json_bytes(f.read())
            if isinstance(pdata, dict):
                for pid, pinfo in (pdata.get("profiles") or {}).items():
                    if not isinstance(pinfo, dict):
                        continue
                    gdir = str(pinfo.get("gameDir") or "").strip()
                    if not gdir or not os.path.isdir(gdir):
                        continue
                    real_g = os.path.realpath(gdir)
                    if real_g in seen:
                        continue
                    pname = str(pinfo.get("name") or pid).strip()
                    rec = _inspect_instance("official", "官方启动器", pname, gdir)
                    if rec:
                        seen.add(real_g)
                        out.append(rec)
        except OSError:
            pass


def detect_installed_launchers(extra_roots: dict[str, list[str]] | None = None) -> dict[str, Any]:
    """Auto-discover modpack instances across 14+ Minecraft launchers on the local machine."""
    home = os.path.expanduser("~")
    appdata = os.environ.get("APPDATA", "") or (
        os.path.join(home, "Library", "Application Support") if sys.platform == "darwin" else os.path.join(home, ".local", "share")
    )
    localappdata = os.environ.get("LOCALAPPDATA", "") or os.path.join(home, ".local", "share")
    extra = extra_roots or {}

    instances: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _add_direct_children(root_dirs: list[str], lid: str, lname: str, *, mode: str = "direct") -> None:
        for rdir in root_dirs:
            if not rdir or not os.path.isdir(rdir):
                continue
            try:
                children = sorted(os.listdir(rdir))
            except OSError:
                continue
            for child in children:
                cpath = os.path.join(rdir, child)
                if not os.path.isdir(cpath):
                    continue
                if mode == "prism":
                    gdir = _resolve_game_dir(cpath)
                    dname = _read_prism_name(cpath)
                elif mode == "ftb":
                    gdir = cpath
                    dname = _read_json_name(os.path.join(cpath, "instance.json"), child)
                elif mode == "xmcl":
                    gdir = cpath
                    dname = _read_json_name(os.path.join(cpath, "instance.json"), child)
                elif mode == "feather":
                    gdir = _resolve_game_dir(cpath)
                    dname = child
                else:
                    gdir = _resolve_game_dir(cpath)
                    dname = _read_json_name(os.path.join(gdir, "manifest.json"), child)
                real = os.path.realpath(gdir)
                if real in seen:
                    continue
                rec = _inspect_instance(lid, lname, dname, gdir)
                if rec:
                    seen.add(real)
                    instances.append(rec)

    # 1. CurseForge App (+ custom path from CurseForge config if present)
    cf_roots = [os.path.join(home, "curseforge", "minecraft", "Instances")] + extra.get("curseforge", [])
    for drive in ("D:", "E:", "F:"):
        cand = os.path.join(drive + os.sep, "curseforge", "minecraft", "Instances")
        if os.path.isdir(cand):
            cf_roots.append(cand)
    _add_direct_children(cf_roots, "curseforge", "CurseForge App")

    # 2. Modrinth App
    mr_roots = [
        os.path.join(appdata, "ModrinthApp", "profiles"),
        os.path.join(home, ".config", "ModrinthApp", "profiles"),
    ] + extra.get("modrinth", [])
    _add_direct_children(mr_roots, "modrinth", "Modrinth App")

    # 3. Prism Launcher & MultiMC (nested minecraft/ subfolder!)
    prism_roots = [
        os.path.join(appdata, "PrismLauncher", "instances"),
        os.path.join(home, ".local", "share", "PrismLauncher", "instances"),
    ] + extra.get("prism", [])
    _add_direct_children(prism_roots, "prism", "Prism Launcher", mode="prism")

    mmc_roots = [
        os.path.join(appdata, "MultiMC", "instances"),
        os.path.join(home, ".config", "multimc", "instances"),
    ] + extra.get("multimc", [])
    _add_direct_children(mmc_roots, "prism", "MultiMC", mode="prism")

    # 4. XMCL
    xmcl_roots = [
        os.path.join(appdata, "xmcl", "instances"),
        os.path.join(home, ".config", "xmcl", "instances"),
    ] + extra.get("xmcl", [])
    _add_direct_children(xmcl_roots, "xmcl", "XMCL", mode="xmcl")

    # 5. ATLauncher
    _add_direct_children([os.path.join(appdata, "ATLauncher", "instances")] + extra.get("atlauncher", []), "atlauncher", "ATLauncher")

    # 6. FTB App (UUID folders -> resolve name from instance.json)
    ftb_roots = [
        os.path.join(localappdata, ".ftba", "instances"),
        os.path.join(home, ".ftba", "instances"),
    ] + extra.get("ftb", [])
    _add_direct_children(ftb_roots, "ftb", "FTB App", mode="ftb")

    # 7. GDLauncher & Technic
    gd_roots = [
        os.path.join(appdata, "gdlauncher_carbon", "data", "instances"),
        os.path.join(appdata, "gdlauncher_next", "instances"),
    ] + extra.get("gdlauncher", [])
    _add_direct_children(gd_roots, "atlauncher", "GDLauncher")
    _add_direct_children([os.path.join(appdata, ".technic", "modpacks")] + extra.get("technic", []), "atlauncher", "Technic Launcher")

    # 8. PCL2 / HMCL / BakaXL / Official (.minecraft + hmcl.json custom gameDirs)
    mc_roots = [os.path.join(appdata, ".minecraft")] + extra.get("minecraft", [])
    if sys.platform == "darwin":
        mc_roots.append(os.path.join(home, "Library", "Application Support", "minecraft"))
    else:
        mc_roots.append(os.path.join(home, ".minecraft"))

    hmcl_cfg = os.path.join(appdata, ".hmcl", "hmcl.json")
    if os.path.isfile(hmcl_cfg):
        try:
            with open(hmcl_cfg, "rb") as f:
                hobj = safe_load_json_bytes(f.read())
            if isinstance(hobj, dict):
                for cfg_item in (hobj.get("configurations") or {}).values():
                    if isinstance(cfg_item, dict):
                        gd = str(cfg_item.get("gameDir") or "").strip()
                        if gd and os.path.isdir(gd):
                            mc_roots.append(gd)
        except OSError:
            pass

    for mr in mc_roots:
        _scan_mc_dot_root(mr, "pcl2", "PCL2 / HMCL / 官方", instances, seen)

    # 9. Lunar / Feather / Badlion Clients
    lunar_roots = [
        os.path.join(home, ".lunarclient", "offline", "files"),
        os.path.join(home, ".lunarclient", "profiles"),
    ] + extra.get("lunar", [])
    _add_direct_children(lunar_roots, "lunar", "Lunar Client")

    feather_roots = [
        os.path.join(appdata, "feather", "profiles"),
        os.path.join(home, ".feather", "profiles"),
    ] + extra.get("feather", [])
    _add_direct_children(feather_roots, "lunar", "Feather Client", mode="feather")

    instances.sort(key=lambda x: (-x["jar_count"], x["launcher_name"], x["name"].lower()))
    return {
        "count": len(instances),
        "instances": instances,
        "supported_launchers_count": 14,
    }


def _clone_instance_with_progress(
    game_dir: str,
    *,
    target_locale: str,
    progress_cb: Callable[[int, str, str], None] | None = None,
) -> tuple[str, str]:
    """Clone an entire modpack instance into a sibling `-ZH` directory without modifying the original.

    Returns (cloned_game_dir, cloned_display_name).
    """
    abs_game = os.path.abspath(game_dir)
    base_low = os.path.basename(abs_game).lower()
    is_nested_mc = base_low in ("minecraft", ".minecraft") and os.path.isfile(
        os.path.join(os.path.dirname(abs_game), "instance.cfg")
    )
    src_root = os.path.dirname(abs_game) if is_nested_mc else abs_game
    parent_dir = os.path.dirname(src_root)
    orig_folder = os.path.basename(src_root)
    tag = "ZH_TW" if target_locale == "zh_tw" else "ZH_CN"
    dst_root = os.path.join(parent_dir, f"{orig_folder}-{tag}")
    n = 2
    while os.path.exists(dst_root):
        dst_root = os.path.join(parent_dir, f"{orig_folder}-{tag}-{n}")
        n += 1

    # Skip heavy transient caches/logs/crash reports during clone for speed & disk hygiene
    skip_dirs = {"logs", "crash-reports", ".cache", "backups", "backup_before_zh_cn", "backup_before_zh_tw"}
    files_to_copy: list[tuple[str, str]] = []
    for root, dirs, files in os.walk(src_root):
        dirs[:] = [d for d in dirs if d.lower() not in skip_dirs]
        rel_root = os.path.relpath(root, src_root)
        for fn in files:
            src_fp = os.path.join(root, fn)
            dst_fp = os.path.join(dst_root, fn) if rel_root == "." else os.path.join(dst_root, rel_root, fn)
            files_to_copy.append((src_fp, dst_fp))

    total = max(1, len(files_to_copy))
    os.makedirs(dst_root, exist_ok=True)
    for idx, (src_fp, dst_fp) in enumerate(files_to_copy, 1):
        os.makedirs(os.path.dirname(dst_fp), exist_ok=True)
        shutil.copy2(src_fp, dst_fp)
        if progress_cb and (idx == 1 or idx % 25 == 0 or idx == total):
            pct = 10 + int((idx / total) * 35)
            progress_cb(pct, "复制整合包副本", f"正在复制副本（{idx}/{total} 个文件）→ {os.path.basename(dst_root)}")

    suffix_label = " [繁體漢化版]" if target_locale == "zh_tw" else " [中文汉化版]"
    # Update Prism/MultiMC instance.cfg display name so launcher distinguishes the clone cleanly
    cfg_fp = os.path.join(dst_root, "instance.cfg")
    display_name = os.path.basename(dst_root)
    if os.path.isfile(cfg_fp):
        try:
            with open(cfg_fp, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
            new_lines = []
            for ln in lines:
                if ln.startswith("name="):
                    orig_nm = ln.split("=", 1)[1].strip()
                    display_name = orig_nm + suffix_label
                    new_lines.append(f"name={display_name}\n")
                else:
                    new_lines.append(ln)
            with open(cfg_fp, "w", encoding="utf-8") as f:
                f.writelines(new_lines)
        except OSError:
            pass

    # Update FTB/XMCL instance.json display name if present
    inst_json = os.path.join(dst_root, "instance.json")
    if os.path.isfile(inst_json):
        try:
            with open(inst_json, "rb") as f:
                obj = safe_load_json_bytes(f.read())
            if isinstance(obj, dict) and isinstance(obj.get("name"), str):
                display_name = obj["name"].strip() + suffix_label
                obj["name"] = display_name
                with open(inst_json, "w", encoding="utf-8") as f:
                    json.dump(obj, f, ensure_ascii=False, indent=2)
        except OSError:
            pass

    cloned_game = os.path.join(dst_root, os.path.basename(abs_game)) if is_nested_mc else dst_root
    return cloned_game, display_name


def one_click_localize_instance(
    instance_dir: str,
    *,
    target_locale: str = "zh_cn",
    mode: str = "all_verified",
    install_mode: str = "inplace",
    launcher_name: str = "",
    library_dir: str | None = None,
    progress_cb: Callable[[int, str, str], None] | None = None,
) -> dict[str, Any]:
    """One-click end-to-end localization for a local launcher modpack (supports both `inplace` and `clone` modes)."""
    def _emit(pct: int, stage: str, detail: str) -> None:
        if progress_cb:
            progress_cb(pct, stage, detail)

    loc = normalize_locale(target_locale)
    inst_mode = "clone" if (install_mode or "inplace").strip().lower() == "clone" else "inplace"
    _emit(5, "定位启动器目录", "正在校验整合包结构与嵌套目录...")

    orig_game_dir = _resolve_game_dir(instance_dir)
    if not os.path.isdir(orig_game_dir):
        raise ValueError(f"找不到整合包游戏目录: {instance_dir}")

    cloned_from = ""
    cloned_name = ""
    if inst_mode == "clone":
        _emit(10, "复制整合包副本", "正在原样备份复制一份新整合包（原包零改动）...")
        game_dir, cloned_name = _clone_instance_with_progress(
            orig_game_dir,
            target_locale=loc,
            progress_cb=progress_cb,
        )
        cloned_from = orig_game_dir
    else:
        game_dir = orig_game_dir

    _emit(50, "扫描模组与嵌套插件", "正在扫描 mods、Jar-in-Jar 嵌套模组与外部加载包...")
    reg = VerifiedModRegistry(library_dir) if library_dir else VerifiedModRegistry()
    scan = scan_target_folder(game_dir, recursive=True)

    _emit(68, "匹配翻译库", f"发现 {scan.jar_count} 个模组 + {scan.nested_jar_count} 个嵌套子库，正在匹配精校与社区译文...")
    match = reg.match_instance_strict(scan, mode=mode, target_locale=loc, enable_template_match=True)

    raw_name = cloned_name or scan.modpack_name or os.path.basename(game_dir) or "Modpack"
    if raw_name.lower() in ("minecraft", ".minecraft"):
        raw_name = os.path.basename(os.path.dirname(game_dir)) or "Modpack"
    safe_name = re.sub(r"[^A-Za-z0-9._-]+", "_", raw_name).strip("_") or "Modpack"
    suffix = loc.upper()
    desc = (
        f"MCL10N 一鍵驗證繁體中文（台灣正體）漢化包 ({mode})"
        if loc == "zh_tw"
        else f"MCL10N 一键验证简体中文汉化包 ({mode})"
    )

    _emit(80, "打包中文资源包", f"正在打包 {match['supported_mods_count']} 个模组译文与 {match['total_applied_books']} 份手册...")
    rp_dir = os.path.join(game_dir, "resourcepacks")
    os.makedirs(rp_dir, exist_ok=True)
    out_zip = os.path.join(rp_dir, f"{safe_name}-Verified-{suffix}.zip")

    pack_info = build_resource_pack(
        out_zip,
        lang_files=match["matched_lang"],
        extra_assets=match["matched_books"],
        mc_version=scan.mc_version or "1.20.1",
        description=desc,
        target_locale=loc,
    )

    _emit(90, "写入启动器配置", "正在置顶启用资源包并切换游戏语言为中文...")
    install_info = install_resource_pack_and_enable(
        game_dir,
        out_zip,
        set_language_zh_cn=True,
        target_locale=loc,
    )

    ftb_cn2tw = None
    kubejs_cn2tw = None
    if loc == "zh_tw":
        _emit(95, "转换繁體任务书", "正在将已有简中 FTB 任务书与 KubeJS 转为台灣正體...")
        ftb_scan = scan_ftb_quests(game_dir, reg, target_locale="zh_tw")
        if ftb_scan.get("entries_total", 0) > 0 and ftb_scan.get("missing_entries", 0) > 0:
            try:
                ftb_cn2tw = convert_ftb_cn_to_tw(game_dir, reg, overwrite_existing_tw=False)
            except Exception:
                ftb_cn2tw = None
        ext_scan = scan_modpack_extras(game_dir, target_locale="zh_tw")
        if ext_scan.get("kubejs_lang", {}).get("has_zh_cn_files", 0) > 0:
            try:
                kubejs_cn2tw = convert_kubejs_cn_to_tw(game_dir, reg)
            except Exception:
                kubejs_cn2tw = None

    server_sync_hints: list[str] = []
    if scan.ftbquests_files or os.path.isdir(os.path.join(game_dir, "config", "ftbquests", "quests")):
        server_sync_hints.append("config/ftbquests/quests（联机服需同步到服务端）")
    if os.path.isdir(os.path.join(game_dir, "kubejs")):
        server_sync_hints.append("kubejs/（脚本硬编码文字联机服需同步）")
    if scan.datapack_hardcoded:
        server_sync_hints.append("datapacks / Paxi 数据包（含硬编码进度或任务）")

    launcher_label = launcher_name or "启动器"
    lang_label = "繁體中文（台灣正體）" if loc == "zh_tw" else "简体中文"
    mode_note = f"已复制新副本「{os.path.basename(game_dir)}」（原整合包零改动），" if inst_mode == "clone" else ""
    ready_msg = (
        f"{mode_note}已补全 {pack_info['namespaces']} 个模组（{pack_info['lang_keys']} 条词条、"
        f"{pack_info.get('extra_assets', 0)} 份手册），并自动启用「{os.path.basename(out_zip)}」"
        f"与{lang_label}。现在直接打开 {launcher_label} 启动即可游玩！"
    )

    _emit(100, "全部完成", ready_msg)
    return {
        "ready_to_play": True,
        "install_mode": inst_mode,
        "cloned_from": cloned_from,
        "message": ready_msg,
        "game_dir": game_dir,
        "target_locale": loc,
        "jar_count": scan.jar_count,
        "nested_jar_count": scan.nested_jar_count,
        "supported_mods_count": match["supported_mods_count"],
        "already_localized_mods_count": match["already_localized_mods_count"],
        "unsupported_mods_count": match["unsupported_mods_count"],
        "namespaces": pack_info["namespaces"],
        "lang_keys": pack_info["lang_keys"],
        "extra_assets": pack_info.get("extra_assets", 0),
        "output_zip": pack_info["output_zip"],
        "installed": install_info,
        "ftb_cn2tw": ftb_cn2tw,
        "kubejs_cn2tw": kubejs_cn2tw,
        "server_sync_hints": server_sync_hints,
    }


class OneClickJobManager:
    """In-memory background job tracker for live frontend progress bars during one-click install/clone."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, dict[str, Any]] = {}

    def start(
        self,
        instance_dir: str,
        *,
        target_locale: str = "zh_cn",
        mode: str = "all_verified",
        install_mode: str = "inplace",
        launcher_name: str = "",
        library_dir: str | None = None,
    ) -> str:
        jid = secrets.token_urlsafe(12)
        now = time.time()
        with self._lock:
            # Keep at most 40 recent jobs in memory
            if len(self._jobs) > 40:
                oldest = sorted(self._jobs.items(), key=lambda kv: kv[1]["started_at"])[:10]
                for k, _ in oldest:
                    self._jobs.pop(k, None)
            self._jobs[jid] = {
                "job_id": jid,
                "status": "running",
                "install_mode": "clone" if install_mode == "clone" else "inplace",
                "pct": 0,
                "stage": "正在启动任务",
                "detail": "初始化中...",
                "started_at": now,
                "elapsed_sec": 0.0,
                "result": None,
                "error": "",
            }

        def _on_progress(pct: int, stage: str, detail: str) -> None:
            with self._lock:
                j = self._jobs.get(jid)
                if j:
                    j["pct"] = max(0, min(100, int(pct)))
                    j["stage"] = stage
                    j["detail"] = detail
                    j["elapsed_sec"] = round(time.time() - j["started_at"], 2)

        def _worker() -> None:
            try:
                res = one_click_localize_instance(
                    instance_dir,
                    target_locale=target_locale,
                    mode=mode,
                    install_mode=install_mode,
                    launcher_name=launcher_name,
                    library_dir=library_dir,
                    progress_cb=_on_progress,
                )
                with self._lock:
                    j = self._jobs.get(jid)
                    if j:
                        j["status"] = "done"
                        j["pct"] = 100
                        j["elapsed_sec"] = round(time.time() - j["started_at"], 2)
                        j["result"] = res
            except Exception as exc:
                with self._lock:
                    j = self._jobs.get(jid)
                    if j:
                        j["status"] = "error"
                        j["error"] = str(exc)
                        j["elapsed_sec"] = round(time.time() - j["started_at"], 2)

        threading.Thread(target=_worker, name=f"mcl10n-oneclick-{jid[:6]}", daemon=True).start()
        return jid

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            j = self._jobs.get(job_id)
            if not j:
                return None
            out = dict(j)
            if out["status"] == "running":
                out["elapsed_sec"] = round(time.time() - out["started_at"], 2)
            return out


ONE_CLICK_JOBS = OneClickJobManager()
