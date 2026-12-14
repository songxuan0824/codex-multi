#!/usr/bin/env python3
"""
codex-multi: Multi-Account Parallel Desktop Manager for OpenAI Codex / ChatGPT (macOS)
OpenAI Codex / ChatGPT 桌面客户端多账号同屏并行管理工具 (macOS)

Features / 核心特性:
1. Official 3-parameter isolation (CODEX_HOME + CODEX_ELECTRON_USER_DATA_PATH + --user-data-dir)
   preserving Apple code signature & auto-updates.
2. Live shared projects, conversation history (`sqlite_home` WAL + symlinks), AGENTS.md, skills & rules
   while keeping `auth.json` strictly isolated (or `--isolated-history` for full separation).
3. Stale Chromium SingletonLock auto-healing across Wi-Fi / hostname changes & power loss.
4. Lossless pre-merge of existing isolated sessions before enabling history sharing.
5. Retina color-badged `.app` launchers, zero-permission window focusing, auto-grid tiling (`tile`),
   Zsh/Bash completions (`completions`), and automatic Chinese/English (`zh` / `en`) localization.
"""

from __future__ import annotations

import argparse
import base64
import html
import json
import locale
import os
import plistlib
import re
import shlex
import shutil
import signal
import sqlite3
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

__version__ = "1.3.0"

HOME = Path.home()
PRIMARY_CODEX_HOME = HOME / ".codex"
PRIMARY_USER_DATA = HOME / "Library" / "Application Support" / "Codex"
PROFILES_ROOT = Path(os.environ.get("CODEX_MULTI_HOME", str(HOME / ".codex-profiles"))).expanduser()
REGISTRY_PATH = PROFILES_ROOT / "profiles.json"
APPS_DIR = Path(os.environ.get("CODEX_MULTI_APPS_DIR", str(HOME / "Applications" / "Codex Multi"))).expanduser()
SCRIPT_DIR = Path(__file__).resolve().parent

SKILL_SHARED_ITEMS = [
    "AGENTS.md",
    "skills",
    "rules",
]

HISTORY_SHARED_ITEMS = [
    "sessions",
    "archived_sessions",
    "session_index.jsonl",
    "history.jsonl",
    "attachments",
    "worktrees",
]

SHARED_GLOBAL_STATE_JSON_KEYS = [
    "local-projects",
    "codex-managed-remote-connections",
    "remote-connection-analytics-id-by-host-id",
    "app-server-project-id-by-legacy-project-id-by-host",
    "project-appearances",
    "pinned-thread-ids",
    "sidebar-project-thread-orders",
    "latex-project-main-files",
    "environment-catalog-cache-v1",
    "electron-thread-read-state-v1",
]

DEFAULT_COLOR_PALETTE = [
    "#2563EB",  # Royal Blue / 皇家蓝
    "#059669",  # Emerald / 翡翠绿
    "#D97706",  # Amber / 琥珀橙
    "#7C3AED",  # Violet / 紫罗兰
    "#E11D48",  # Rose / 玫瑰红
    "#0891B2",  # Cyan / 青碧色
    "#4F46E5",  # Indigo / 靛蓝色
    "#EA580C",  # Orange / 暖橘色
]

CANDIDATE_APP_PATHS = [
    Path("/Applications/ChatGPT.app"),
    Path("/Applications/Codex.app"),
    HOME / "Applications" / "ChatGPT.app",
    HOME / "Applications" / "Codex.app",
]


def detect_lang() -> str:
    override = os.environ.get("CODEX_MULTI_LANG", "").strip().lower()
    if override.startswith("en"):
        return "en"
    if override.startswith("zh"):
        return "zh"

    for env_key in ("LC_ALL", "LC_MESSAGES", "LANG"):
        val = os.environ.get(env_key, "").lower()
        if val.startswith("zh"):
            return "zh"
        if val.startswith("en"):
            return "en"

    # Check macOS AppleLanguages preference when LANG is C / UTF-8
    try:
        res = subprocess.run(
            ["/usr/bin/defaults", "read", "-g", "AppleLanguages"],
            capture_output=True,
            text=True,
            timeout=1.5,
            check=False,
        )
        if res.returncode == 0:
            first_match = re.search(r'"?([a-zA-Z-]+)"?', res.stdout.splitlines()[1] if len(res.stdout.splitlines()) > 1 else "")
            if first_match and first_match.group(1).lower().startswith("zh"):
                return "zh"
            if first_match:
                return "en"
    except Exception:
        pass

    loc = (locale.getlocale()[0] or "").lower()
    return "zh" if "zh" in loc else "en"


LANG = detect_lang()


def tr(zh: str, en: str) -> str:
    return zh if LANG == "zh" else en


def resolve_icon_swift_script() -> Path:
    candidates = [
        SCRIPT_DIR / "scripts" / "generate_icon.swift",
        SCRIPT_DIR / "generate_icon.swift",
    ]
    for c in candidates:
        if c.exists():
            return c
    return candidates[0]


def resolve_codex_app_path() -> Optional[Path]:
    env_override = os.environ.get("CODEX_MULTI_APP_PATH", "").strip()
    if env_override:
        p = Path(env_override).expanduser()
        if p.exists():
            return p
    for candidate in CANDIDATE_APP_PATHS:
        if candidate.exists():
            return candidate
    return None


def resolve_base_icns_path(app_path: Path) -> Optional[Path]:
    res_dir = app_path / "Contents" / "Resources"
    info_plist = app_path / "Contents" / "Info.plist"
    if info_plist.exists():
        try:
            info = plistlib.loads(info_plist.read_bytes())
            icon_file = info.get("CFBundleIconFile", "")
            if icon_file:
                if not icon_file.endswith(".icns"):
                    icon_file += ".icns"
                candidate = res_dir / icon_file
                if candidate.exists():
                    return candidate
        except Exception:
            pass
    for fallback in ["electron.icns", "AppIcon.icns", "icon.icns"]:
        p = res_dir / fallback
        if p.exists():
            return p
    icns_files = sorted(res_dir.glob("*.icns"))
    return icns_files[0] if icns_files else None


def slugify(name: str) -> str:
    ascii_part = re.sub(r"[^a-zA-Z0-9_-]+", "", name).lower().strip("-_")
    if ascii_part and len(ascii_part) == len(name) and re.match(r"^[a-z0-9]", ascii_part):
        return ascii_part[:32]
    digest = base64.b32encode(name.encode("utf-8")).decode("ascii").rstrip("=").lower()[:8]
    prefix = (ascii_part[:12] + "-") if (ascii_part and re.match(r"^[a-z0-9]", ascii_part)) else "p-"
    return f"{prefix}{digest}"


def validate_slug(slug: str) -> str:
    s = slug.strip().lower()
    if not re.match(r"^[a-z0-9][a-z0-9_-]{0,31}$", s):
        raise ValueError(
            tr(
                f"无效的目录标识 '{slug}'：仅允许小写字母、数字、下划线和连字符，且需以字母或数字开头。",
                f"Invalid profile slug '{slug}': must start with a-z/0-9 and contain only lowercase letters, digits, '_' or '-'.",
            )
        )
    return s


def sanitize_app_filename(title: str) -> str:
    cleaned = re.sub(r"[/\\:\0]+", "-", title).strip().strip(".")
    return cleaned or "Codex Profile"


def auto_badge(name: str) -> str:
    if len(name) <= 2:
        return name
    if len(name) <= 4 and name.isascii():
        return name
    m = re.match(r"^([\u4e00-\u9fff])[\u4e00-\u9fff]+(\d+)$", name)
    if m:
        return f"{m.group(1)}{m.group(2)}"
    m_en = re.match(r"^([A-Za-z])[A-Za-z_-]*(\d+)$", name)
    if m_en:
        return f"{m_en.group(1).upper()}{m_en.group(2)}"
    return name[:3] if name.isascii() else name[:2]


def make_default_primary_profile(name: Optional[str] = None) -> Dict[str, Any]:
    default_label = name or tr("主账号", "Primary")
    default_badge = auto_badge(default_label) if name else tr("主", "P1")
    return {
        "name": default_label,
        "slug": "primary",
        "mode": "primary",
        "badge": default_badge,
        "color": DEFAULT_COLOR_PALETTE[0],
        "share_history": True,
        "share_skills": True,
        "codex_home": str(PRIMARY_CODEX_HOME),
        "user_data": str(PRIMARY_USER_DATA),
    }


def load_registry() -> Dict[str, Any]:
    PROFILES_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(PROFILES_ROOT, 0o700)
    except OSError:
        pass
    if not REGISTRY_PATH.exists():
        data = {"version": 2, "profiles": [make_default_primary_profile()]}
        save_registry(data)
        return data
    return json.loads(REGISTRY_PATH.read_text(encoding="utf-8"))


def save_registry(data: Dict[str, Any]) -> None:
    PROFILES_ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    REGISTRY_PATH.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    try:
        os.chmod(REGISTRY_PATH, 0o600)
    except OSError:
        pass


def find_profile(profiles: List[Dict[str, Any]], query: str) -> Optional[Dict[str, Any]]:
    q = query.strip()
    for p in profiles:
        if p["name"] == q or p["slug"] == q:
            return p
    for p in profiles:
        if p["name"].lower() == q.lower() or p["slug"].lower() == q.lower():
            return p
    if q.isdigit():
        idx = int(q) - 1
        if 0 <= idx < len(profiles):
            return profiles[idx]
    return None


def get_profile_shared_items(profile: Dict[str, Any]) -> List[str]:
    items: List[str] = []
    if profile.get("share_skills", True):
        items.extend(SKILL_SHARED_ITEMS)
    if profile.get("share_history", True):
        items.extend(HISTORY_SHARED_ITEMS)
    return items


def adapt_config_toml_for_profile(
    raw_toml: str,
    target_home: Path,
    share_history: bool = True,
    primary_home: Optional[Path] = None,
) -> str:
    """
    Adapt primary config.toml for an isolated profile:
    1. Inject `sqlite_home = "<primary_home>"` when share_history=True so all instances
       concurrently share `state_5.sqlite` / `thread_history_1.sqlite` via SQLite WAL;
       strip primary `sqlite_home` when share_history=False.
    2. Rewrite hardcoded primary CODEX_HOME references in MCP env blocks so `auth.json` stays isolated.
    """
    primary_str = str(primary_home or PRIMARY_CODEX_HOME)
    target_str = str(target_home)
    lines = raw_toml.splitlines()
    out_lines: List[str] = []
    has_sqlite_home = any(re.match(r"^\s*sqlite_home\s*=", ln) for ln in lines)
    inserted_sqlite_home = False

    for line in lines:
        stripped = line.strip()
        if share_history and not has_sqlite_home and not inserted_sqlite_home and stripped.startswith("["):
            out_lines.append(f'sqlite_home = "{primary_str}"')
            out_lines.append("")
            inserted_sqlite_home = True

        if re.match(r"^\s*sqlite_home\s*=", line):
            if share_history:
                line = f'sqlite_home = "{primary_str}"'
            else:
                continue
        elif stripped.startswith("CODEX_HOME") and f'"{primary_str}"' in line:
            line = line.replace(f'"{primary_str}"', f'"{target_str}"')
        elif stripped.startswith("NODE_REPL_TRUSTED_CODE_PATHS") and "=" in line:
            m_val = re.search(r'"([^"]*)"', line)
            if m_val:
                parts = m_val.group(1).split(":")
                if primary_str in parts and target_str not in parts:
                    idx = parts.index(primary_str)
                    parts.insert(idx, target_str)
                    new_val = ":".join(parts)
                    line = line[: m_val.start(1)] + new_val + line[m_val.end(1) :]
        elif stripped.startswith("source") and f'"{primary_str}/.tmp/' in line:
            line = line.replace(f'"{primary_str}/.tmp/', f'"{target_str}/.tmp/')
        out_lines.append(line)

    if share_history and not has_sqlite_home and not inserted_sqlite_home:
        out_lines.insert(0, f'sqlite_home = "{primary_str}"')

    return "\n".join(out_lines) + "\n"


def extract_extra_project_blocks(existing_toml: str, primary_toml: str) -> str:
    pattern = re.compile(r'(^\[projects\."[^"]+"\][^\[]*)', re.MULTILINE)
    primary_headers = set(re.findall(r'^\[projects\."[^"]+"\]', primary_toml, re.MULTILINE))
    extras: List[str] = []
    for block in pattern.findall(existing_toml):
        header = block.splitlines()[0].strip()
        if header not in primary_headers:
            extras.append(block.strip())
    return ("\n\n" + "\n\n".join(extras) + "\n") if extras else ""


def merge_isolated_sessions_into_primary(codex_home: Path) -> Optional[str]:
    """
    Before replacing a non-symlink `sessions/` folder with a symlink to `~/.codex/sessions`,
    losslessly merge any standalone `.jsonl` rollout files and `state_5.sqlite` / `thread_history_1.sqlite`
    rows back into `~/.codex` so zero prior local conversations are hidden or lost.
    """
    iso_sessions = codex_home / "sessions"
    if not iso_sessions.exists() or iso_sessions.is_symlink() or not PRIMARY_CODEX_HOME.exists():
        return None

    copied_files = 0
    for src in iso_sessions.rglob("*.jsonl"):
        rel = src.relative_to(iso_sessions)
        dst = PRIMARY_CODEX_HOME / "sessions" / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        if not dst.exists():
            shutil.copy2(src, dst)
            copied_files += 1

    iso_idx = codex_home / "session_index.jsonl"
    pri_idx = PRIMARY_CODEX_HOME / "session_index.jsonl"
    if iso_idx.exists() and not iso_idx.is_symlink() and pri_idx.exists():
        try:
            existing = set(pri_idx.read_text(encoding="utf-8").splitlines())
            with pri_idx.open("a", encoding="utf-8") as f:
                for line in iso_idx.read_text(encoding="utf-8").splitlines():
                    if line.strip() and line not in existing:
                        f.write(line + "\n")
        except Exception:
            pass

    iso_state = codex_home / "state_5.sqlite"
    pri_state = PRIMARY_CODEX_HOME / "state_5.sqlite"
    merged_threads = 0
    if iso_state.exists() and not iso_state.is_symlink() and pri_state.exists():
        try:
            conn = sqlite3.connect(str(pri_state), timeout=15.0)
            conn.execute("ATTACH DATABASE ? AS iso_db", (str(iso_state),))
            cols = [r[1] for r in conn.execute("PRAGMA table_info(threads)").fetchall()]
            if cols:
                before_cnt = conn.execute("SELECT count(*) FROM main.threads").fetchone()[0]
                select_cols = [
                    "replace(rollout_path, ?, ?)" if c == "rollout_path" else c
                    for c in cols
                ]
                params: Tuple[Any, ...] = (
                    (str(codex_home), str(PRIMARY_CODEX_HOME)) if "rollout_path" in cols else ()
                )
                conn.execute(
                    f"INSERT OR IGNORE INTO main.threads ({','.join(cols)}) "
                    f"SELECT {','.join(select_cols)} FROM iso_db.threads",
                    params,
                )
                after_cnt = conn.execute("SELECT count(*) FROM main.threads").fetchone()[0]
                merged_threads = max(0, after_cnt - before_cnt)
            for tbl in ("thread_spawn_edges", "thread_sections", "thread_attachments", "session_model_ids"):
                try:
                    conn.execute(f"INSERT OR IGNORE INTO main.{tbl} SELECT * FROM iso_db.{tbl}")
                except Exception:
                    pass
            conn.commit()
            conn.execute("DETACH DATABASE iso_db")
            conn.close()
        except Exception:
            pass

    iso_th = codex_home / "thread_history_1.sqlite"
    pri_th = PRIMARY_CODEX_HOME / "thread_history_1.sqlite"
    if iso_th.exists() and not iso_th.is_symlink() and pri_th.exists():
        try:
            conn = sqlite3.connect(str(pri_th), timeout=15.0)
            conn.execute("ATTACH DATABASE ? AS iso_th", (str(iso_th),))
            for tbl in ("thread_turns", "thread_items", "thread_history_projection_state"):
                try:
                    conn.execute(f"INSERT OR IGNORE INTO main.{tbl} SELECT * FROM iso_th.{tbl}")
                except Exception:
                    pass
            conn.commit()
            conn.execute("DETACH DATABASE iso_th")
            conn.close()
        except Exception:
            pass

    if copied_files or merged_threads:
        return tr(
            f"已无损归并 {copied_files} 个会话文件",
            f"merged {copied_files} isolated session file(s)",
        )
    return None


def sync_desktop_ui_state(codex_home: Path, is_running: bool, force_catalog: bool = False) -> List[str]:
    notes: List[str] = []
    if is_running:
        return notes

    src_json = PRIMARY_CODEX_HOME / ".codex-global-state.json"
    dst_json = codex_home / ".codex-global-state.json"
    if src_json.exists():
        try:
            p_data = json.loads(src_json.read_text(encoding="utf-8"))
            if dst_json.exists():
                d_data = json.loads(dst_json.read_text(encoding="utf-8"))
                for k in SHARED_GLOBAL_STATE_JSON_KEYS:
                    if k in p_data:
                        d_data[k] = p_data[k]
            else:
                d_data = dict(p_data)
                # Slightly cascade initial window bounds so newly opened profiles don't overlap 100%
                bounds = d_data.get("electron-main-window-bounds")
                if isinstance(bounds, dict) and "x" in bounds and "y" in bounds:
                    offset = (abs(hash(str(codex_home))) % 5 + 1) * 28
                    d_data["electron-main-window-bounds"] = {
                        **bounds,
                        "x": int(bounds["x"]) + offset,
                        "y": int(bounds["y"]) + offset,
                    }
            dst_json.write_text(json.dumps(d_data, ensure_ascii=False), encoding="utf-8")
        except Exception:
            pass

    src_gs_db = PRIMARY_CODEX_HOME / ".codex-global-state.sqlite"
    dst_gs_db = codex_home / ".codex-global-state.sqlite"
    if src_gs_db.exists():
        try:
            saved_bounds = None
            if dst_gs_db.exists():
                old_c = sqlite3.connect(str(dst_gs_db), timeout=5.0)
                saved_bounds = old_c.execute(
                    "SELECT scope, key, value FROM settings WHERE key LIKE '%window-bounds%' LIMIT 5"
                ).fetchall()
                old_c.close()

            if not dst_gs_db.exists():
                src_c = sqlite3.connect(str(src_gs_db), timeout=10.0)
                dst_c = sqlite3.connect(str(dst_gs_db), timeout=10.0)
                src_c.backup(dst_c)
                dst_c.close()
                src_c.close()
                notes.append(tr("已初始化桌面侧边栏状态库", "initialized sidebar state DB"))
            else:
                dst_c = sqlite3.connect(str(dst_gs_db), timeout=10.0)
                dst_c.execute("ATTACH DATABASE ? AS p_gs", (str(src_gs_db),))
                dst_c.execute(
                    """
                    INSERT OR REPLACE INTO main.settings (scope, key, value)
                    SELECT scope, key, value FROM p_gs.settings
                    WHERE key NOT LIKE 'thread-tab-routes%'
                      AND key NOT LIKE '%window-bounds%'
                    """
                )
                if saved_bounds:
                    for sc, ky, vl in saved_bounds:
                        dst_c.execute(
                            "INSERT OR REPLACE INTO main.settings (scope, key, value) VALUES (?, ?, ?)",
                            (sc, ky, vl),
                        )
                dst_c.commit()
                dst_c.execute("DETACH DATABASE p_gs")
                dst_c.close()
                notes.append(tr("已同步侧边栏项目状态", "synced sidebar project state"))
        except Exception:
            pass

    src_catalog_db = PRIMARY_CODEX_HOME / "sqlite" / "codex.db"
    dst_sqlite_dir = codex_home / "sqlite"
    dst_catalog_db = dst_sqlite_dir / "codex.db"
    if src_catalog_db.exists() and (force_catalog or not dst_catalog_db.exists()):
        try:
            dst_sqlite_dir.mkdir(parents=True, exist_ok=True)
            for wal_ext in ("-wal", "-shm"):
                p = Path(str(dst_catalog_db) + wal_ext)
                if p.exists():
                    p.unlink()
            src_c = sqlite3.connect(str(src_catalog_db), timeout=10.0)
            dst_c = sqlite3.connect(str(dst_catalog_db), timeout=10.0)
            src_c.backup(dst_c)
            dst_c.execute("UPDATE automations SET status = 'PAUSED' WHERE status = 'ACTIVE'")
            dst_c.execute("DELETE FROM active_chat_turns")
            dst_c.commit()
            dst_c.close()
            src_c.close()
            notes.append(tr("已同步本地历史会话目录索引", "synced local session catalog"))
        except Exception:
            pass

    return notes


def clean_stale_singleton_locks(profile: Dict[str, Any]) -> bool:
    """
    Auto-heal dangling Chromium SingletonLock/Cookie/Socket symlinks left behind after
    a power loss or MacBook Wi-Fi DHCP hostname change (only called when NO live process is running).
    """
    if profile.get("mode") == "primary":
        return False
    user_data = Path(profile["user_data"])
    cleaned = False
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        p = user_data / name
        if p.is_symlink() or p.exists():
            try:
                p.unlink()
                cleaned = True
            except OSError:
                pass
    return cleaned


def ensure_profile_initialized(
    profile: Dict[str, Any],
    force_sync_config: bool = False,
    force_sync_catalog: bool = False,
) -> List[str]:
    notes: List[str] = []
    if profile.get("mode") == "primary":
        return [tr("主客户端目录（保持原样）", "primary directory (untouched)")]

    codex_home = Path(profile["codex_home"])
    user_data = Path(profile["user_data"])
    codex_home.mkdir(parents=True, exist_ok=True, mode=0o700)
    user_data.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(codex_home, 0o700)
        os.chmod(user_data, 0o700)
        auth_p = codex_home / "auth.json"
        if auth_p.exists():
            os.chmod(auth_p, 0o600)
    except OSError:
        pass

    # Codex requires `memories` root directory NOT to be a symlink
    mem_dir = codex_home / "memories"
    if mem_dir.is_symlink():
        mem_dir.unlink()
    mem_dir.mkdir(parents=True, exist_ok=True)

    running = get_running_pid(profile) is not None
    share_history = profile.get("share_history", True)
    shared_items = get_profile_shared_items(profile)

    if share_history and not running:
        merge_note = merge_isolated_sessions_into_primary(codex_home)
        if merge_note:
            notes.append(merge_note)

    linked_count = 0
    for item in shared_items:
        src = PRIMARY_CODEX_HOME / item
        dst = codex_home / item
        if not src.exists():
            continue
        if dst.is_symlink():
            if dst.resolve() == src.resolve():
                continue
            dst.unlink()
        elif dst.exists():
            backup_dir = codex_home.parent / "local_backups"
            backup_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
            backup = backup_dir / f"{item}.bak.{int(time.time())}"
            shutil.move(str(dst), str(backup))
        dst.symlink_to(src)
        linked_count += 1
    if linked_count:
        notes.append(tr(f"已建立 {linked_count} 项共享软链接", f"created {linked_count} shared symlink(s)"))

    src_cfg = PRIMARY_CODEX_HOME / "config.toml"
    dst_cfg = codex_home / "config.toml"
    need_cfg_update = force_sync_config or not dst_cfg.exists()
    if not need_cfg_update and share_history and dst_cfg.exists():
        if "sqlite_home" not in dst_cfg.read_text(encoding="utf-8"):
            need_cfg_update = True

    if src_cfg.exists() and need_cfg_update:
        primary_raw = src_cfg.read_text(encoding="utf-8")
        adapted = adapt_config_toml_for_profile(primary_raw, codex_home, share_history=share_history)
        if dst_cfg.exists():
            adapted += extract_extra_project_blocks(dst_cfg.read_text(encoding="utf-8"), primary_raw)
        dst_cfg.write_text(adapted, encoding="utf-8")
        os.chmod(dst_cfg, 0o600)
        notes.append(tr("已同步 config.toml", "synced config.toml"))

    if share_history:
        notes.extend(sync_desktop_ui_state(codex_home, is_running=running, force_catalog=force_sync_catalog))
    return notes


def is_codex_main_pid(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        res = subprocess.run(
            ["/bin/ps", "-p", str(pid), "-o", "comm="],
            capture_output=True,
            text=True,
            check=False,
        )
        comm = res.stdout.strip()
        return res.returncode == 0 and ("ChatGPT" in comm or "Codex" in comm)
    except Exception:
        return False


def get_running_pid(profile: Dict[str, Any]) -> Optional[int]:
    user_data = Path(profile["user_data"])
    lock_path = user_data / "SingletonLock"
    if lock_path.is_symlink():
        try:
            target = os.readlink(lock_path)
            _, _, pid_str = target.rpartition("-")
            if pid_str.isdigit():
                pid = int(pid_str)
                if is_codex_main_pid(pid):
                    return pid
        except OSError:
            pass

    try:
        res = subprocess.run(
            ["/bin/ps", "-axo", "pid=,ppid=,args="],
            capture_output=True,
            text=True,
            check=False,
        )
        needle = f"--user-data-dir={user_data}"
        for line in res.stdout.splitlines():
            if needle in line:
                parts = line.strip().split(None, 2)
                if len(parts) >= 2 and parts[1].isdigit():
                    ppid = int(parts[1])
                    if is_codex_main_pid(ppid):
                        return ppid
    except Exception:
        pass
    return None


def focus_pid(pid: int) -> bool:
    jxa = (
        'ObjC.import("AppKit");'
        f"const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier({int(pid)});"
        "if (app && !app.isNil()) { app.unhide(); app.activateWithOptions(3); }"
    )
    res = subprocess.run(
        ["/usr/bin/osascript", "-l", "JavaScript", "-e", jxa],
        capture_output=True,
        text=True,
        check=False,
    )
    return res.returncode == 0


def terminate_pid(pid: int) -> bool:
    jxa = (
        'ObjC.import("AppKit");'
        f"const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier({int(pid)});"
        "if (app && !app.isNil()) { app.terminate(); }"
    )
    subprocess.run(
        ["/usr/bin/osascript", "-l", "JavaScript", "-e", jxa],
        capture_output=True,
        text=True,
        check=False,
    )
    for _ in range(8):
        time.sleep(0.2)
        if not is_codex_main_pid(pid):
            return True
    try:
        os.kill(int(pid), signal.SIGTERM)
        for _ in range(10):
            time.sleep(0.2)
            if not is_codex_main_pid(pid):
                return True
    except ProcessLookupError:
        return True
    return not is_codex_main_pid(pid)


def mask_email(email: str, show_full: bool = False) -> str:
    if not email or show_full or "@" not in email:
        return email
    local, _, domain = email.partition("@")
    visible = local[:4] if len(local) > 4 else local[:2]
    return f"{visible}***@{domain}"


def get_auth_info(codex_home: Path, show_full_email: bool = False) -> Dict[str, Optional[str]]:
    auth_file = codex_home / "auth.json"
    not_logged = tr("未登录", "Signed out")
    if not auth_file.exists():
        return {"status": not_logged, "name": None, "email": None, "raw_email": None, "plan": None, "account_id": None}
    try:
        data = json.loads(auth_file.read_text(encoding="utf-8"))
        tokens = data.get("tokens") if isinstance(data.get("tokens"), dict) else data
        id_tok = tokens.get("id_token") if isinstance(tokens, dict) else None
        if id_tok and "." in id_tok:
            payload = id_tok.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            claims = json.loads(base64.urlsafe_b64decode(payload))
            raw_email = claims.get("email") or ""
            name = claims.get("name") or ""
            oai_auth = claims.get("https://api.openai.com/auth") or {}
            plan = oai_auth.get("chatgpt_plan_type")
            acc_id = oai_auth.get("chatgpt_account_id")
            return {
                "status": tr("已登录", "Signed in"),
                "name": name,
                "email": mask_email(raw_email, show_full=show_full_email),
                "raw_email": raw_email,
                "plan": plan,
                "account_id": acc_id,
            }
        if data.get("OPENAI_API_KEY"):
            return {"status": "API Key", "name": "API Key", "email": None, "raw_email": None, "plan": "api", "account_id": None}
        return {
            "status": tr("已存在凭据", "Credentials present"),
            "name": None,
            "email": None,
            "raw_email": None,
            "plan": None,
            "account_id": None,
        }
    except Exception:
        return {
            "status": tr("凭据异常", "Invalid auth.json"),
            "name": None,
            "email": None,
            "raw_email": None,
            "plan": None,
            "account_id": None,
        }


def launch_profile(profile: Dict[str, Any], focus_if_running: bool = True) -> Tuple[str, Optional[int]]:
    app_path = resolve_codex_app_path()
    if not app_path:
        raise FileNotFoundError(
            tr(
                "未找到 Codex / ChatGPT 桌面客户端（已检查 /Applications/ChatGPT.app 与 /Applications/Codex.app）。"
                "可通过环境变量 CODEX_MULTI_APP_PATH 指定路径。",
                "Codex / ChatGPT desktop app not found in /Applications. Set CODEX_MULTI_APP_PATH to override.",
            )
        )

    if os.environ.get("ANTIGRAVITY_SOURCE_METADATA") or "proxy_cert_" in os.environ.get("SSL_CERT_FILE", ""):
        print(
            tr(
                "⚠️  注意：检测到当前在 AI Agent 沙盒临时代理环境中调用启动，临时代理端口和证书会在命令结束后销毁，"
                "可能导致新拉起的窗口显示『重连』。\n"
                "👉 建议直接在访达/程序坞点击『Codex - 账号名.app』，或在系统自带终端中执行 `codex-multi open`！",
                "⚠️  Warning: Launching from inside an AI agent's temporary sandbox proxy; ephemeral proxy/CA certs "
                "will expire when this command exits and cause 'Reconnecting' errors.\n"
                "👉 Launch via Finder/Dock `.app` icons or your native macOS Terminal instead!",
            ),
            file=sys.stderr,
        )

    pid = get_running_pid(profile)
    if pid is not None:
        if focus_if_running:
            focus_pid(pid)
            return ("focused", pid)
        return ("already_running", pid)

    # Auto-heal stale Chromium SingletonLock if hostname changed or power died while closed
    clean_stale_singleton_locks(profile)
    ensure_profile_initialized(profile, force_sync_config=False, force_sync_catalog=False)

    if profile.get("mode") == "primary":
        subprocess.run(["/usr/bin/open", str(app_path)], check=True)
    else:
        codex_home = str(Path(profile["codex_home"]))
        user_data = str(Path(profile["user_data"]))
        subprocess.run(
            [
                "/usr/bin/open",
                "-n",
                "--env",
                f"CODEX_HOME={codex_home}",
                "--env",
                f"CODEX_ELECTRON_USER_DATA_PATH={user_data}",
                "--env",
                "CODEX_ELECTRON_DISABLE_QUIT_CONFIRMATION=1",
                str(app_path),
                "--args",
                f"--user-data-dir={user_data}",
            ],
            check=True,
        )

    for _ in range(15):
        time.sleep(0.2)
        new_pid = get_running_pid(profile)
        if new_pid is not None:
            return ("launched", new_pid)
    return ("launched", None)


def resolve_cli_entry_for_launcher() -> Path:
    installed_bin = HOME / ".local" / "bin" / "codex-multi"
    if installed_bin.exists():
        return installed_bin
    return Path(__file__).resolve()


def build_single_app_bundle(
    app_title: str,
    bundle_id: str,
    badge_text: str,
    hex_color: str,
    cli_args: List[str],
) -> Path:
    APPS_DIR.mkdir(parents=True, exist_ok=True)
    safe_filename = sanitize_app_filename(app_title)
    app_path = APPS_DIR / f"{safe_filename}.app"
    contents = app_path / "Contents"
    macos_dir = contents / "MacOS"
    res_dir = contents / "Resources"
    macos_dir.mkdir(parents=True, exist_ok=True)
    res_dir.mkdir(parents=True, exist_ok=True)

    escaped_title = html.escape(app_title)
    escaped_bundle_id = html.escape(bundle_id)

    info_plist = f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
    <key>CFBundleDisplayName</key>
    <string>{escaped_title}</string>
    <key>CFBundleName</key>
    <string>{escaped_title}</string>
    <key>CFBundleExecutable</key>
    <string>launcher</string>
    <key>CFBundleIconFile</key>
    <string>AppIcon</string>
    <key>CFBundleIdentifier</key>
    <string>{escaped_bundle_id}</string>
    <key>CFBundleInfoDictionaryVersion</key>
    <string>6.0</string>
    <key>CFBundlePackageType</key>
    <string>APPL</string>
    <key>CFBundleShortVersionString</key>
    <string>{__version__}</string>
    <key>CFBundleVersion</key>
    <string>4</string>
    <key>LSMinimumSystemVersion</key>
    <string>13.0</string>
    <key>LSUIElement</key>
    <true/>
    <key>NSHighResolutionCapable</key>
    <true/>
</dict>
</plist>
"""
    (contents / "Info.plist").write_text(info_plist, encoding="utf-8")

    cli_entry = resolve_cli_entry_for_launcher()
    log_path = PROFILES_ROOT / "launcher.log"
    quoted_cmd = " ".join([shlex.quote(str(cli_entry))] + [shlex.quote(a) for a in cli_args])
    quoted_log = shlex.quote(str(log_path))
    osa_title = app_title.replace("\\", "\\\\").replace('"', '\\"').replace("'", "")
    fail_msg = tr(
        "启动失败，请查看 ~/.codex-profiles/launcher.log",
        "Launch failed. Check ~/.codex-profiles/launcher.log",
    )

    launcher_sh = f"""#!/bin/zsh
export PATH="/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin:$HOME/.local/bin:$PATH"
/usr/bin/python3 {quoted_cmd} >> {quoted_log} 2>&1
if [ $? -ne 0 ]; then
  /usr/bin/osascript -e 'display notification "{fail_msg}" with title "{osa_title}"' >/dev/null 2>&1
fi
"""
    launcher_file = macos_dir / "launcher"
    launcher_file.write_text(launcher_sh, encoding="utf-8")
    os.chmod(launcher_file, 0o755)

    icns_out = res_dir / "AppIcon.icns"
    codex_app = resolve_codex_app_path()
    base_icns = resolve_base_icns_path(codex_app) if codex_app else None
    swift_script = resolve_icon_swift_script()

    if base_icns and base_icns.exists() and swift_script.exists() and shutil.which("swift"):
        res = subprocess.run(
            [
                "/usr/bin/swift",
                str(swift_script),
                str(base_icns),
                badge_text,
                hex_color,
                str(icns_out),
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        if res.returncode != 0 and base_icns.exists():
            shutil.copy2(base_icns, icns_out)
    elif base_icns and base_icns.exists():
        shutil.copy2(base_icns, icns_out)

    os.utime(app_path, None)
    lsreg = Path(
        "/System/Library/Frameworks/CoreServices.framework/Versions/A/Frameworks/"
        "LaunchServices.framework/Versions/A/Support/lsregister"
    )
    if lsreg.exists():
        subprocess.run([str(lsreg), "-f", str(app_path)], capture_output=True, check=False)

    return app_path


def rebuild_all_apps(profiles: List[Dict[str, Any]]) -> List[Path]:
    built: List[Path] = []
    expected_names = set()
    for p in profiles:
        name = p["name"]
        slug = p["slug"]
        badge = p.get("badge") or auto_badge(name)
        color = p.get("color") or "#2563EB"
        title = f"Codex - {name}"
        app_path = build_single_app_bundle(
            app_title=title,
            bundle_id=f"local.codex-multi.profile.{slug}",
            badge_text=badge,
            hex_color=color,
            cli_args=["open", name],
        )
        built.append(app_path)
        expected_names.add(app_path.name)

    open_all_title = tr("Codex - 一键全开", "Codex - Open All")
    open_all_badge = tr("全开", "ALL")
    all_app = build_single_app_bundle(
        app_title=open_all_title,
        bundle_id="local.codex-multi.open-all",
        badge_text=open_all_badge,
        hex_color="#0F172A",
        cli_args=["open", "--all"],
    )
    built.append(all_app)
    expected_names.add(all_app.name)

    if APPS_DIR.exists():
        for existing in APPS_DIR.glob("Codex - *.app"):
            if existing.name not in expected_names:
                info_p = existing / "Contents" / "Info.plist"
                if info_p.exists() and "local.codex-multi." in info_p.read_text(errors="ignore"):
                    shutil.rmtree(existing, ignore_errors=True)

    return built


def check_symlinks_ok(profile: Dict[str, Any]) -> str:
    if profile.get("mode") == "primary":
        return tr("主目录源", "Primary src")
    codex_home = Path(profile["codex_home"])
    shared_items = get_profile_shared_items(profile)
    existing_targets = [item for item in shared_items if (PRIMARY_CODEX_HOME / item).exists()]
    ok_items = [item for item in existing_targets if (codex_home / item).is_symlink()]
    if not profile.get("share_history", True):
        return tr(f"仅规则({len(ok_items)}/{len(existing_targets)})", f"Rules({len(ok_items)}/{len(existing_targets)})")
    cfg_path = codex_home / "config.toml"
    has_sql = cfg_path.exists() and "sqlite_home" in cfg_path.read_text(encoding="utf-8")
    tag = tr("历史已通", "Shared") if has_sql else tr("未设库", "NoDB")
    return f"{tag}({len(ok_items)}/{len(existing_targets)})"


def cmd_status(args: argparse.Namespace) -> int:
    reg = load_registry()
    profiles = reg["profiles"]
    header_title = tr(
        f"\nCodex 多账号桌面端状态（共 {len(profiles)} 个账号 | v{__version__}）",
        f"\nCodex Multi-Account Desktop Status ({len(profiles)} profile(s) | v{__version__})",
    )
    print(header_title)
    print("=" * 98)
    print(
        f"{'#':<3} "
        f"{tr('账号名称', 'Profile'):<10} "
        f"{tr('类型', 'Mode'):<8} "
        f"{tr('运行状态', 'State'):<18} "
        f"{tr('共享状态', 'Sharing'):<16} "
        f"{tr('当前登录凭据', 'Signed-in Identity')}"
    )
    print("-" * 98)

    seen_identities: Dict[str, List[str]] = {}
    signed_in_label = tr("已登录", "Signed in")

    for idx, p in enumerate(profiles, 1):
        pid = get_running_pid(p)
        run_str = tr(f"运行中 (PID {pid})", f"Running ({pid})") if pid else tr("未启动", "Stopped")
        mode_str = tr("主客户端", "Primary") if p.get("mode") == "primary" else tr("独立分身", "Isolated")
        share_str = check_symlinks_ok(p)
        auth = get_auth_info(Path(p["codex_home"]), show_full_email=args.full_email)

        if auth["status"] == signed_in_label:
            parts = []
            if auth["name"]:
                parts.append(auth["name"])
            if auth["email"]:
                parts.append(f"<{auth['email']}>")
            if auth["plan"]:
                parts.append(f"[{auth['plan']}]")
            auth_str = " ".join(parts) if parts else signed_in_label
            identity_key = f"{auth.get('raw_email') or ''}|{auth.get('account_id') or ''}"
            if identity_key.strip("|"):
                seen_identities.setdefault(identity_key, []).append(p["name"])
        else:
            auth_str = auth["status"]

        print(f"{idx:<3} {p['name']:<10} {mode_str:<8} {run_str:<18} {share_str:<16} {auth_str}")

    print("=" * 98)
    for _, names in seen_identities.items():
        if len(names) > 1:
            joined = ", ".join(names)
            print(
                tr(
                    f"⚠️  提示：{joined} 当前登录了同一个 OpenAI 账号身份，可在对应窗口退出并重登目标账号。",
                    f"⚠️  Notice: {joined} are signed into the same OpenAI account. Sign out in one window to switch.",
                )
            )
    print(tr(f"📁 启动器应用目录: {APPS_DIR}\n", f"📁 Launcher Apps Dir: {APPS_DIR}\n"))
    return 0


def cmd_init(args: argparse.Namespace) -> int:
    had_registry = REGISTRY_PATH.exists()
    reg = load_registry()
    profiles = reg["profiles"]

    if args.accounts:
        primary_name = args.accounts[0]
        for p in profiles:
            if p.get("mode") == "primary":
                if not had_registry or p["name"] in ("主账号", "Primary"):
                    p["name"] = primary_name
                    p["badge"] = auto_badge(primary_name)
                break

        start_idx = 1 if (not had_registry or profiles[0]["name"] == primary_name) else 0
        for extra_name in args.accounts[start_idx:]:
            if find_profile(profiles, extra_name):
                continue
            slug = validate_slug(slugify(extra_name))
            used_slugs = {p["slug"] for p in profiles}
            base_slug = slug
            n = 2
            while slug in used_slugs:
                slug = f"{base_slug}-{n}"
                n += 1
            profiles.append(
                {
                    "name": extra_name,
                    "slug": slug,
                    "mode": "isolated",
                    "badge": auto_badge(extra_name),
                    "color": DEFAULT_COLOR_PALETTE[len(profiles) % len(DEFAULT_COLOR_PALETTE)],
                    "share_history": not args.isolated_history,
                    "share_skills": True,
                    "codex_home": str(PROFILES_ROOT / slug / "home"),
                    "user_data": str(PROFILES_ROOT / slug / "user-data"),
                }
            )
        save_registry(reg)

    for p in profiles:
        notes = ensure_profile_initialized(
            p,
            force_sync_config=args.sync_config,
            force_sync_catalog=args.sync_config,
        )
        note_text = ("；" if LANG == "zh" else "; ").join(notes) if notes else tr("就绪", "ready")
        print(f"✓ [{p['name']}] -> {note_text}")
    if not args.no_apps:
        built = rebuild_all_apps(profiles)
        print(
            tr(
                f"✓ 已生成 {len(built)} 个桌面启动器图标于: {APPS_DIR}",
                f"✓ Built {len(built)} macOS launcher app(s) in: {APPS_DIR}",
            )
        )
    return 0


def cmd_open(args: argparse.Namespace) -> int:
    reg = load_registry()
    profiles = reg["profiles"]

    if args.all:
        launched_count = 0
        already_count = 0
        for p in profiles:
            action, pid = launch_profile(p, focus_if_running=False)
            if action == "already_running":
                already_count += 1
                print(
                    tr(
                        f"• [{p['name']}] 已在运行 (PID {pid})，保持原窗口",
                        f"• [{p['name']}] already running (PID {pid}), keeping existing window",
                    )
                )
            else:
                launched_count += 1
                pid_info = f" (PID {pid})" if pid else ""
                print(tr(f"🚀 [{p['name']}] 已拉起独立窗口{pid_info}", f"🚀 [{p['name']}] launched{pid_info}"))
                time.sleep(args.delay)
        print(
            tr(
                f"\n完成：新拉起 {launched_count} 个窗口，原有 {already_count} 个窗口保持运行。",
                f"\nDone: launched {launched_count} new window(s), {already_count} already running.",
            )
        )
        return 0

    if not args.target:
        print(
            tr(
                "请指定账号名称（如 `codex-multi open 2`）或使用 `--all` 一键全开。",
                "Specify a profile name/index (e.g. `codex-multi open 2`) or pass `--all`.",
            ),
            file=sys.stderr,
        )
        return 1

    target = find_profile(profiles, args.target)
    if not target:
        names = ", ".join(p["name"] for p in profiles)
        print(
            tr(f"未找到账号 '{args.target}'。可选账号：{names}", f"Profile '{args.target}' not found. Available: {names}"),
            file=sys.stderr,
        )
        return 1

    action, pid = launch_profile(target, focus_if_running=True)
    if action == "focused":
        print(
            tr(
                f"✨ [{target['name']}] 已在运行 (PID {pid})，已将其窗口切到最前。",
                f"✨ [{target['name']}] is running (PID {pid}); focused window.",
            )
        )
    else:
        pid_info = f" (PID {pid})" if pid else ""
        print(tr(f"🚀 [{target['name']}] 已启动独立窗口{pid_info}。", f"🚀 [{target['name']}] launched{pid_info}."))
    return 0


def cmd_quit(args: argparse.Namespace) -> int:
    reg = load_registry()
    profiles = reg["profiles"]
    targets = profiles if args.all else ([find_profile(profiles, args.target)] if args.target else [])
    if not targets or targets[0] is None:
        print(
            tr(
                "请指定要退出的账号名称，或使用 `--all`（默认保留主客户端，加 `--include-primary` 全部退出）。",
                "Specify a profile to quit, or `--all` (add `--include-primary` to also quit primary).",
            ),
            file=sys.stderr,
        )
        return 1

    for p in targets:
        if args.all and p.get("mode") == "primary" and not args.include_primary:
            print(
                tr(
                    f"• 跳过主客户端 [{p['name']}]（如需一并退出请加 --include-primary）",
                    f"• Skipping primary [{p['name']}] (pass --include-primary to include it)",
                )
            )
            continue
        pid = get_running_pid(p)
        if not pid:
            print(tr(f"• [{p['name']}] 当前未运行", f"• [{p['name']}] is not running"))
            continue
        ok = terminate_pid(pid)
        state = tr("已退出", "stopped") if ok else tr("已发送退出信号", "termination signal sent")
        print(f"⏹ [{p['name']}] (PID {pid}) {state}")
    return 0


def cmd_tile(args: argparse.Namespace) -> int:
    """Arrange all currently running Codex windows into a clean screen grid (2-col or 3-col)."""
    reg = load_registry()
    running: List[Tuple[str, int]] = []
    for p in reg["profiles"]:
        pid = get_running_pid(p)
        if pid:
            running.append((p["name"], pid))

    if not running:
        print(tr("当前没有正在运行的 Codex 窗口。", "No running Codex windows found."))
        return 0

    pids_js = json.dumps([pid for _, pid in running])
    jxa = f"""
    ObjC.import("AppKit");
    const vf = $.NSScreen.mainScreen.visibleFrame;
    const fullFrame = $.NSScreen.mainScreen.frame;
    const screenX = vf.origin.x;
    const screenY = fullFrame.size.height - (vf.origin.y + vf.size.height);
    const screenW = vf.size.width;
    const screenH = vf.size.height;

    const pids = {pids_js};
    const n = pids.length;
    const cols = n <= 1 ? 1 : (n <= 4 ? 2 : 3);
    const rows = Math.ceil(n / cols);
    const cellW = Math.floor(screenW / cols);
    const cellH = Math.floor(screenH / rows);

    const se = Application("System Events");
    let arranged = 0;
    for (let i = 0; i < n; i++) {{
        const col = i % cols;
        const row = Math.floor(i / cols);
        const x = Math.round(screenX + col * cellW);
        const y = Math.round(screenY + row * cellH);
        const procs = se.processes.whose({{unixId: pids[i]}})();
        if (procs.length > 0 && procs[0].windows.length > 0) {{
            const w = procs[0].windows[0];
            w.position = [x, y];
            w.size = [cellW, cellH];
            arranged++;
        }}
        const app = $.NSRunningApplication.runningApplicationWithProcessIdentifier(pids[i]);
        if (app && !app.isNil()) {{ app.unhide(); app.activateWithOptions(1); }}
    }}
    arranged.toString();
    """
    res = subprocess.run(
        ["/usr/bin/osascript", "-l", "JavaScript", "-e", jxa],
        capture_output=True,
        text=True,
        check=False,
    )
    if res.returncode != 0:
        print(
            tr(
                "⚠️  自动网格分屏需要授予终端『辅助功能 (Accessibility)』窗口控制权限：\n"
                "   前往 系统设置 -> 隐私与安全性 -> 辅助功能，勾选当前终端应用后重试。",
                "⚠️  Window tiling requires macOS Accessibility permission for your Terminal:\n"
                "   System Settings -> Privacy & Security -> Accessibility -> enable your Terminal app.",
            ),
            file=sys.stderr,
        )
        return 1
    names_str = ", ".join(name for name, _ in running)
    print(
        tr(
            f"✨ 已将 {len(running)} 个运行中的窗口自动网格平铺：{names_str}",
            f"✨ Tiled {len(running)} running window(s) into a clean grid: {names_str}",
        )
    )
    return 0


def cmd_sync_config(args: argparse.Namespace) -> int:
    reg = load_registry()
    for p in reg["profiles"]:
        if p.get("mode") == "primary":
            continue
        running = get_running_pid(p)
        notes = ensure_profile_initialized(p, force_sync_config=True, force_sync_catalog=True)
        extra = (
            tr("（注：该窗口正在运行，重启该窗口后侧边栏缓存完整生效）", " (restart this running window to reload sidebar cache)")
            if running
            else ""
        )
        sep = "；" if LANG == "zh" else "; "
        print(f"✓ [{p['name']}] {sep.join(notes) or tr('已同步', 'synced')}{extra}")
    return 0


def cmd_add(args: argparse.Namespace) -> int:
    reg = load_registry()
    profiles = reg["profiles"]
    if find_profile(profiles, args.name):
        print(tr(f"账号 '{args.name}' 已存在。", f"Profile '{args.name}' already exists."), file=sys.stderr)
        return 1

    raw_slug = args.slug or slugify(args.name)
    slug = validate_slug(raw_slug)
    used_slugs = {p["slug"] for p in profiles}
    base_slug = slug
    n = 2
    while slug in used_slugs:
        slug = validate_slug(f"{base_slug}-{n}")
        n += 1

    color = args.color or DEFAULT_COLOR_PALETTE[len(profiles) % len(DEFAULT_COLOR_PALETTE)]
    badge = args.badge or auto_badge(args.name)
    new_profile = {
        "name": args.name,
        "slug": slug,
        "mode": "isolated",
        "badge": badge,
        "color": color,
        "share_history": not args.isolated_history,
        "share_skills": not args.no_share_skills,
        "codex_home": str(PROFILES_ROOT / slug / "home"),
        "user_data": str(PROFILES_ROOT / slug / "user-data"),
    }
    profiles.append(new_profile)
    save_registry(reg)
    ensure_profile_initialized(new_profile, force_sync_config=True, force_sync_catalog=True)
    rebuild_all_apps(profiles)
    mode_desc = (
        tr("独立历史模式", "isolated history")
        if args.isolated_history
        else tr("共享全部本地项目与历史会话", "shared local projects & history")
    )
    print(
        tr(
            f"✓ 已新增账号 [{args.name}]（角标: {badge} | {mode_desc}），启动图标位于: {APPS_DIR}",
            f"✓ Added profile [{args.name}] (badge: {badge} | {mode_desc}), launcher in: {APPS_DIR}",
        )
    )
    return 0


def cmd_rename(args: argparse.Namespace) -> int:
    reg = load_registry()
    profiles = reg["profiles"]
    target = find_profile(profiles, args.old_name)
    if not target:
        print(tr(f"未找到账号 '{args.old_name}'。", f"Profile '{args.old_name}' not found."), file=sys.stderr)
        return 1
    existing_new = find_profile(profiles, args.new_name)
    if existing_new and existing_new is not target:
        print(tr(f"目标名称 '{args.new_name}' 已被占用。", f"Name '{args.new_name}' is already in use."), file=sys.stderr)
        return 1

    old_display = target["name"]
    target["name"] = args.new_name
    target["badge"] = args.badge or auto_badge(args.new_name)
    if args.color:
        target["color"] = args.color
    save_registry(reg)
    rebuild_all_apps(profiles)
    print(
        tr(
            f"✓ 已将 [{old_display}] 重命名为 [{args.new_name}]（角标: {target['badge']}），桌面启动器已同步更新。",
            f"✓ Renamed [{old_display}] -> [{args.new_name}] (badge: {target['badge']}), launchers updated.",
        )
    )
    return 0


def cmd_remove(args: argparse.Namespace) -> int:
    reg = load_registry()
    profiles = reg["profiles"]
    target = find_profile(profiles, args.name)
    if not target:
        print(tr(f"未找到账号 '{args.name}'。", f"Profile '{args.name}' not found."), file=sys.stderr)
        return 1
    if target.get("mode") == "primary":
        print(
            tr(
                "主客户端账号不可移除（如需修改显示名请使用 `codex-multi rename`）。",
                "Primary profile cannot be removed (use `codex-multi rename` to change its label).",
            ),
            file=sys.stderr,
        )
        return 1

    pid = get_running_pid(target)
    if pid:
        terminate_pid(pid)
        print(tr(f"⏹ 已先关闭正在运行的 [{target['name']}] (PID {pid})", f"⏹ Stopped running [{target['name']}] (PID {pid})"))

    profile_folder = Path(target["codex_home"]).parent
    reg["profiles"] = [p for p in profiles if p is not target]
    save_registry(reg)
    rebuild_all_apps(reg["profiles"])

    if args.purge and profile_folder.exists() and PROFILES_ROOT in profile_folder.parents:
        shutil.rmtree(profile_folder)
        print(
            tr(
                f"✓ 已移除账号 [{target['name']}] 并彻底清理其本地分身目录: {profile_folder}",
                f"✓ Removed [{target['name']}] and purged directory: {profile_folder}",
            )
        )
    else:
        print(
            tr(
                f"✓ 已移除账号 [{target['name']}] 的启动器与注册项。\n"
                f"  为防误删，其分身目录仍保留在: {profile_folder}（如需彻底删除可在移除时加 --purge）",
                f"✓ Removed launcher and registry entry for [{target['name']}].\n"
                f"  Data preserved at: {profile_folder} (pass --purge to delete permanently).",
            )
        )
    return 0


def cmd_rebuild_apps(args: argparse.Namespace) -> int:
    reg = load_registry()
    built = rebuild_all_apps(reg["profiles"])
    print(tr(f"✓ 已重新生成 {len(built)} 个启动器应用：{APPS_DIR}", f"✓ Rebuilt {len(built)} launcher app(s): {APPS_DIR}"))
    return 0


def cmd_completions(args: argparse.Namespace) -> int:
    shell = args.shell
    if shell == "zsh":
        script = r"""#compdef codex-multi
_codex_multi() {
  local -a subcmds profiles
  subcmds=(
    'status:Show running PIDs, history sharing & signed-in accounts'
    'open:Launch or focus a profile window (or --all)'
    'quit:Gracefully stop a profile window (or --all)'
    'tile:Auto-arrange running Codex windows into a screen grid'
    'init:Initialize profiles and build macOS launcher apps'
    'add:Add a new isolated account profile'
    'rename:Rename a profile and rebuild its launcher icon'
    'remove:Remove a profile launcher'
    'sync-config:Sync config.toml and sidebar state from primary'
    'rebuild-apps:Regenerate color-badged .app launchers'
    'doctor:Check macOS environment, stale locks & dependencies'
    'completions:Print shell completion script'
  )
  if (( CURRENT == 2 )); then
    _describe 'command' subcmds
    return
  fi
  case "${words[2]}" in
    open|quit|rename|remove)
      if [[ -f "${CODEX_MULTI_HOME:-$HOME/.codex-profiles}/profiles.json" ]]; then
        profiles=(${(f)"$(/usr/bin/python3 -c 'import json,os,pathlib; p=pathlib.Path(os.environ.get("CODEX_MULTI_HOME", os.path.expanduser("~/.codex-profiles")))/"profiles.json"; print("\n".join(x["name"] for x in json.loads(p.read_text())["profiles"]))' 2>/dev/null)"})
        _arguments '*:profile:('"$profiles"')' '--all[Apply to all profiles]'
      fi
      ;;
  esac
}
compdef _codex_multi codex-multi
"""
        print(script.strip())
        return 0

    script_bash = r"""_codex_multi_completions() {
  local cur prev cmds
  COMPREPLY=()
  cur="${COMP_WORDS[COMP_CWORD]}"
  prev="${COMP_WORDS[COMP_CWORD-1]}"
  cmds="status open quit tile init add rename remove sync-config rebuild-apps doctor completions"
  if [[ ${COMP_CWORD} -eq 1 ]]; then
    COMPREPLY=( $(compgen -W "${cmds}" -- "${cur}") )
    return 0
  fi
}
complete -F _codex_multi_completions codex-multi
"""
    print(script_bash.strip())
    return 0


def cmd_doctor(args: argparse.Namespace) -> int:
    print(tr(f"codex-multi 环境自检 (v{__version__})", f"codex-multi Environment Check (v{__version__})"))
    print("-" * 60)
    ok_all = True

    if sys.platform != "darwin":
        print(tr("✗ 操作系统: 当前仅支持 macOS", "✗ OS: Only macOS is supported"))
        ok_all = False
    else:
        print("✓ OS: macOS")

    app_path = resolve_codex_app_path()
    if app_path:
        icns = resolve_base_icns_path(app_path)
        icon_name = icns.name if icns else tr("未找到", "missing")
        print(tr(f"✓ Codex 客户端: {app_path} (图标源: {icon_name})", f"✓ Codex App: {app_path} (icon: {icon_name})"))
    else:
        print(
            tr(
                "✗ Codex 客户端: 未在 /Applications 找到 ChatGPT.app 或 Codex.app",
                "✗ Codex App: Neither ChatGPT.app nor Codex.app found in /Applications",
            )
        )
        ok_all = False

    for tool in ("swift", "iconutil", "osascript", "sqlite3"):
        path = shutil.which(tool)
        if path:
            print(f"✓ {tool:<12}: {path}")
        else:
            print(f"! {tool:<12}: {tr('未找到', 'missing')}")

    swift_script = resolve_icon_swift_script()
    print(f"{'✓' if swift_script.exists() else '!'} Icon Script : {swift_script}")
    print(f"{'✓' if PRIMARY_CODEX_HOME.exists() else '!'} Primary Home: {PRIMARY_CODEX_HOME}")

    # Auto-clean any stale locks for stopped isolated profiles
    if REGISTRY_PATH.exists():
        reg = load_registry()
        healed = 0
        for p in reg.get("profiles", []):
            if p.get("mode") != "primary" and get_running_pid(p) is None:
                if clean_stale_singleton_locks(p):
                    healed += 1
        if healed:
            print(
                tr(
                    f"✓ 锁自愈检查: 已自动清理 {healed} 个未运行分身的残留 SingletonLock",
                    f"✓ Lock Health : Auto-cleaned stale SingletonLock in {healed} stopped profile(s)",
                )
            )
        else:
            print(tr("✓ 锁健康度  : 所有分身无残留死锁", "✓ Lock Health : Clean (no stale locks)"))

    path_dirs = os.environ.get("PATH", "").split(os.pathsep)
    local_bin = str(HOME / ".local" / "bin")
    if local_bin in path_dirs:
        print(tr(f"✓ PATH 检查 : {local_bin} 已在 PATH 中", f"✓ PATH Check  : {local_bin} is on PATH"))
    else:
        print(
            tr(
                "! PATH 提示 : 建议将 `export PATH=\"$HOME/.local/bin:$PATH\"` 加入 ~/.zshrc",
                "! PATH Hint   : Add `export PATH=\"$HOME/.local/bin:$PATH\"` to ~/.zshrc",
            )
        )

    print("-" * 60)
    print(
        tr("自检通过！", "All checks passed!")
        if ok_all
        else tr("自检发现缺失项，请根据上方提示检查客户端安装状态。", "Some checks failed; see messages above.")
    )
    return 0 if ok_all else 1


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="codex-multi",
        description=tr(
            "OpenAI Codex / ChatGPT 桌面客户端多账号同屏并行管理工具 (macOS)",
            "Multi-account parallel desktop launcher & session sharing manager for OpenAI Codex / ChatGPT (macOS)",
        ),
    )
    parser.add_argument("-v", "--version", action="version", version=f"codex-multi {__version__}")
    sub = parser.add_subparsers(dest="cmd")

    p_status = sub.add_parser("status", help=tr("查看所有账号运行状态、历史共享健康度与登录身份", "Show running PIDs, sharing health, and signed-in accounts"))
    p_status.add_argument("--full-email", action="store_true", help=tr("显示完整邮箱地址（默认脱敏）", "Show unmasked email addresses"))

    p_init = sub.add_parser("init", help=tr("初始化分身目录与启动图标（支持直接传入多个账号名一键创建）", "Initialize profiles & build .app launchers (accepts multiple profile names)"))
    p_init.add_argument("accounts", nargs="*", help=tr("可选：依次传入『主账号名 分身1 分身2 ...』", "Optional: PrimaryName Profile2 Profile3 ..."))
    p_init.add_argument("--isolated-history", action="store_true", help=tr("新建分身使用独立历史模式", "Do not share primary projects/history"))
    p_init.add_argument("--sync-config", action="store_true", help=tr("强制重新同步配置与历史目录缓存", "Force re-sync config.toml and catalog cache"))
    p_init.add_argument("--no-apps", action="store_true", help=tr("跳过生成 .app 启动器", "Skip building macOS .app launchers"))

    p_open = sub.add_parser("open", help=tr("打开或聚焦指定账号窗口（或 --all 一键全开）", "Launch or focus a profile window (or --all)"))
    p_open.add_argument("target", nargs="?", help=tr("账号名称、英文标识或序号（如 2）", "Profile name, slug, or 1-based index"))
    p_open.add_argument("--all", action="store_true", help=tr("错峰一键打开全部尚未运行的账号窗口", "Launch all stopped profiles with staggered delay"))
    p_open.add_argument("--delay", type=float, default=1.4, help=tr("错峰间隔秒数（默认 1.4s）", "Stagger delay in seconds (default: 1.4)"))

    p_quit = sub.add_parser("quit", help=tr("平滑关闭指定账号窗口（不影响其他并行账号）", "Gracefully stop a profile window without affecting others"))
    p_quit.add_argument("target", nargs="?", help=tr("账号名称、英文标识或序号", "Profile name, slug, or index"))
    p_quit.add_argument("--all", action="store_true", help=tr("退出所有分身窗口", "Quit all isolated profile windows"))
    p_quit.add_argument("--include-primary", action="store_true", help=tr("配合 --all 时一并退出主客户端", "Also quit primary window when using --all"))

    sub.add_parser("tile", help=tr("将当前正在运行的所有 Codex 窗口自动按屏幕网格平铺分屏", "Tile all running Codex windows into a clean screen grid"))

    p_add = sub.add_parser("add", help=tr("扩容新增一个并行账号分身", "Add a new isolated account profile"))
    p_add.add_argument("name", help=tr("账号显示名称（支持中文/英文）", "Display name for the new profile"))
    p_add.add_argument("--slug", help=tr("自定义目录英文标识", "Custom ASCII folder slug"))
    p_add.add_argument("--badge", help=tr("图标右下角角标文字（建议 1~4 字）", "Custom icon badge text (1-4 chars)"))
    p_add.add_argument("--color", help=tr("角标十六进制颜色（如 #0891B2）", "Badge hex color (e.g. #0891B2)"))
    p_add.add_argument("--isolated-history", action="store_true", help=tr("不共享主账号的本地项目与历史记录", "Isolate local projects & conversation history"))
    p_add.add_argument("--no-share-skills", action="store_true", help=tr("不软链接共享主账号的 AGENTS.md / skills / rules", "Do not symlink primary AGENTS.md / skills / rules"))

    p_rename = sub.add_parser("rename", help=tr("重命名已有账号并同步更新桌面图标", "Rename a profile and rebuild its launcher app"))
    p_rename.add_argument("old_name", help=tr("原账号名称、标识或序号", "Current profile name, slug, or index"))
    p_rename.add_argument("new_name", help=tr("新账号显示名称", "New display name"))
    p_rename.add_argument("--badge", help=tr("自定义新角标文字", "Custom badge text"))
    p_rename.add_argument("--color", help=tr("自定义新角标颜色", "Custom badge hex color"))

    p_remove = sub.add_parser("remove", help=tr("移除指定分身账号启动器（默认保留本地数据防误删）", "Remove a profile launcher (preserves local data unless --purge)"))
    p_remove.add_argument("name", help=tr("要移除的分身账号名称、标识或序号", "Profile name, slug, or index"))
    p_remove.add_argument("--purge", action="store_true", help=tr("同时彻底删除该分身的本地目录与登录凭据", "Permanently delete the profile directory and credentials"))

    sub.add_parser("sync-config", help=tr("将主账号最新的 config.toml、侧边栏项目与会话索引同步到所有分身", "Sync config.toml, sidebar projects, and catalog index to all profiles"))
    sub.add_parser("rebuild-apps", help=tr("重新生成 ~/Applications/Codex Multi 下的全部彩色角标图标", "Rebuild all color-badged macOS .app launchers"))
    sub.add_parser("doctor", help=tr("检查 macOS 客户端环境、清理残留死锁并校验依赖", "Verify macOS setup, auto-clean stale locks, and check PATH"))

    p_comp = sub.add_parser("completions", help=tr("输出 Zsh / Bash 命令行自动补全脚本", "Output shell completion script for zsh or bash"))
    p_comp.add_argument("shell", nargs="?", choices=["zsh", "bash"], default="zsh", help="Target shell (default: zsh)")

    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    cmd = args.cmd or "status"
    dispatch = {
        "init": cmd_init,
        "open": cmd_open,
        "quit": cmd_quit,
        "tile": cmd_tile,
        "add": cmd_add,
        "rename": cmd_rename,
        "remove": cmd_remove,
        "sync-config": cmd_sync_config,
        "rebuild-apps": cmd_rebuild_apps,
        "doctor": cmd_doctor,
        "completions": cmd_completions,
    }
    if cmd == "status":
        if not hasattr(args, "full_email"):
            args.full_email = False
        return cmd_status(args)
    handler = dispatch.get(cmd)
    if handler:
        return handler(args)
    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
