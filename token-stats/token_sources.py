#!/usr/bin/env python3
"""多工具 Token 用量采集 — 统一扫描 Claude Code / Codex / WorkBuddy / DuMate 的本地会话记录

每个来源各自的存储格式差异很大，这里统一归一化为一条条 record：
    {
        "ts": datetime (本地时区),
        "date": date,
        "hour": int,
        "model": str,       # 已加上来源前缀，如 "Codex · gpt-5.5"
        "project": str,
        "is_subagent": bool,
        "session_id": str,
        "source": str,      # "Claude Code" / "Codex" / "WorkBuddy" / "DuMate"
        "input": int,
        "cache_write": int,
        "cache_read": int,
        "output": int,
    }
"""

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

LOCAL_TZ = datetime.now(timezone.utc).astimezone().tzinfo

SOURCE_CLAUDE = "Claude Code"
SOURCE_CODEX = "Codex"
SOURCE_WORKBUDDY = "WorkBuddy"
SOURCE_DUMATE = "DuMate"

ALL_SOURCES = [SOURCE_CLAUDE, SOURCE_CODEX, SOURCE_WORKBUDDY, SOURCE_DUMATE]


def _parse_iso_ts(ts_str):
    try:
        return datetime.fromisoformat(ts_str.replace("Z", "+00:00")).astimezone(LOCAL_TZ)
    except (ValueError, TypeError, AttributeError):
        return None


def _parse_epoch_ms(ms):
    try:
        return datetime.fromtimestamp(ms / 1000, tz=timezone.utc).astimezone(LOCAL_TZ)
    except (ValueError, TypeError, OSError):
        return None


def _home_noise_words():
    parts = Path.home().parts
    noise = {"Users", "home", "Library", "Mobile", "Documents", "com", "apple", "CloudDocs"}
    noise.update(p for p in parts if p != "/")
    return noise


_HOME_NOISE = _home_noise_words()


def _make_record(ts, model, project, session_id, source, input_t=0, cache_write=0, cache_read=0, output=0, is_subagent=False):
    return {
        "ts": ts,
        "date": ts.date(),
        "hour": ts.hour,
        "model": model,
        "project": project,
        "is_subagent": is_subagent,
        "session_id": session_id,
        "source": source,
        "input": max(0, input_t),
        "cache_write": max(0, cache_write),
        "cache_read": max(0, cache_read),
        "output": max(0, output),
    }


# ── Claude Code ───────────────────────────────────────────

def _extract_claude_project_name(path: Path) -> str:
    parts = path.parts
    try:
        idx = parts.index("projects")
        proj = parts[idx + 1]
        if proj == "-":
            return "(global)"
        segments = proj.split("-")
        meaningful = [s for s in segments if s and s not in _HOME_NOISE]
        return "-".join(meaningful[-3:]) if meaningful else proj
    except (ValueError, IndexError):
        return str(path.parent.name)


def scan_claude_code(since_dt=None, until_dt=None):
    base = Path.home() / ".claude" / "projects"
    if not base.exists():
        return []
    records = []
    for filepath in base.rglob("*.jsonl"):
        project = _extract_claude_project_name(filepath)
        is_sub = "subagents" in filepath.parts
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("type") != "assistant":
                        continue
                    msg = obj.get("message", {})
                    usage = msg.get("usage")
                    if not usage:
                        continue
                    ts = _parse_iso_ts(obj.get("timestamp"))
                    if not ts:
                        continue
                    if since_dt and ts.date() < since_dt:
                        continue
                    if until_dt and ts.date() > until_dt:
                        continue
                    session_id = obj.get("sessionId", filepath.stem)
                    records.append(_make_record(
                        ts=ts,
                        model=msg.get("model", "unknown"),
                        project=project,
                        session_id=session_id,
                        source=SOURCE_CLAUDE,
                        input_t=usage.get("input_tokens", 0),
                        cache_write=usage.get("cache_creation_input_tokens", 0),
                        cache_read=usage.get("cache_read_input_tokens", 0),
                        output=usage.get("output_tokens", 0),
                        is_subagent=is_sub,
                    ))
        except (OSError, UnicodeDecodeError):
            continue
    return records


# ── Codex CLI ─────────────────────────────────────────────

def scan_codex(since_dt=None, until_dt=None):
    base = Path.home() / ".codex"
    dirs = [base / "sessions", base / "archived_sessions"]
    records = []
    for d in dirs:
        if not d.exists():
            continue
        for filepath in d.rglob("*.jsonl"):
            current_model = "unknown"
            session_id = filepath.stem
            cwd = ""
            try:
                with open(filepath, "r", encoding="utf-8") as f:
                    for line in f:
                        line = line.strip()
                        if not line:
                            continue
                        try:
                            obj = json.loads(line)
                        except json.JSONDecodeError:
                            continue
                        t = obj.get("type")
                        if t == "session_meta":
                            session_id = obj.get("payload", {}).get("id", session_id)
                            cwd = obj.get("payload", {}).get("cwd", cwd)
                        elif t == "turn_context":
                            payload = obj.get("payload", {})
                            current_model = payload.get("model", current_model)
                            cwd = payload.get("cwd", cwd)
                        elif t == "event_msg":
                            payload = obj.get("payload", {})
                            if payload.get("type") != "token_count":
                                continue
                            info = payload.get("info")
                            if not info:
                                continue
                            last = info.get("last_token_usage")
                            if not last:
                                continue
                            ts = _parse_iso_ts(obj.get("timestamp"))
                            if not ts:
                                continue
                            if since_dt and ts.date() < since_dt:
                                continue
                            if until_dt and ts.date() > until_dt:
                                continue
                            cached = last.get("cached_input_tokens", 0)
                            input_total = last.get("input_tokens", 0)
                            records.append(_make_record(
                                ts=ts,
                                model=f"{SOURCE_CODEX} · {current_model}",
                                project=Path(cwd).name if cwd else SOURCE_CODEX,
                                session_id=session_id,
                                source=SOURCE_CODEX,
                                input_t=input_total - cached,
                                cache_write=0,
                                cache_read=cached,
                                output=last.get("output_tokens", 0),
                            ))
            except (OSError, UnicodeDecodeError):
                continue
    return records


# ── WorkBuddy ─────────────────────────────────────────────

def scan_workbuddy(since_dt=None, until_dt=None):
    base = Path.home() / ".workbuddy" / "projects"
    if not base.exists():
        return []
    records = []
    for filepath in base.rglob("*.jsonl"):
        project = filepath.parent.name
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        obj = json.loads(line)
                    except json.JSONDecodeError:
                        continue
                    if obj.get("type") not in ("message", "function_call"):
                        continue
                    if obj.get("type") == "message" and obj.get("role") != "assistant":
                        continue
                    pd = obj.get("providerData", {})
                    raw = pd.get("rawUsage")
                    if not raw:
                        continue
                    ts = _parse_epoch_ms(obj.get("timestamp"))
                    if not ts:
                        continue
                    if since_dt and ts.date() < since_dt:
                        continue
                    if until_dt and ts.date() > until_dt:
                        continue
                    prompt_tokens = raw.get("prompt_tokens", 0)
                    cache_write = raw.get("cache_creation_input_tokens", 0)
                    cache_read = raw.get("cache_read_input_tokens", 0) or raw.get("prompt_cache_hit_tokens", 0)
                    completion_tokens = raw.get("completion_tokens", 0)
                    input_t = prompt_tokens - cache_write - cache_read
                    model_name = pd.get("requestModelName") or pd.get("model") or "unknown"
                    session_id = obj.get("sessionId", filepath.stem)
                    records.append(_make_record(
                        ts=ts,
                        model=f"{SOURCE_WORKBUDDY} · {model_name}",
                        project=project,
                        session_id=session_id,
                        source=SOURCE_WORKBUDDY,
                        input_t=input_t,
                        cache_write=cache_write,
                        cache_read=cache_read,
                        output=completion_tokens,
                    ))
        except (OSError, UnicodeDecodeError):
            continue
    return records


# ── DuMate (opencode) ─────────────────────────────────────

def _find_dumate_dbs():
    base = Path.home() / "AppData" / "Roaming" / "qianfan-desktop-app" / "qianfan_desk_xdg"
    if not base.exists():
        return []
    return list(base.glob("*/data/opencode/opencode.db"))


def scan_dumate(since_dt=None, until_dt=None):
    import sqlite3

    records = []
    for db_path in _find_dumate_dbs():
        try:
            con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
            cur = con.cursor()
            cur.execute("SELECT session_id, time_created, data FROM message")
            for session_id, time_created, data_str in cur.fetchall():
                try:
                    data = json.loads(data_str)
                except (json.JSONDecodeError, TypeError):
                    continue
                if data.get("role") != "assistant":
                    continue
                tokens = data.get("tokens")
                if not tokens:
                    continue
                ts = _parse_epoch_ms(time_created)
                if not ts:
                    continue
                if since_dt and ts.date() < since_dt:
                    continue
                if until_dt and ts.date() > until_dt:
                    continue
                model_id = data.get("modelID", "unknown")
                cache = tokens.get("cache", {})
                records.append(_make_record(
                    ts=ts,
                    model=f"{SOURCE_DUMATE} · {model_id}",
                    project=data.get("providerID", SOURCE_DUMATE),
                    session_id=session_id,
                    source=SOURCE_DUMATE,
                    input_t=tokens.get("input", 0),
                    cache_write=cache.get("write", 0),
                    cache_read=cache.get("read", 0),
                    output=tokens.get("output", 0),
                ))
            con.close()
        except sqlite3.Error:
            continue
    return records


# ── 汇总入口 ───────────────────────────────────────────────

_SCANNERS = {
    SOURCE_CLAUDE: scan_claude_code,
    SOURCE_CODEX: scan_codex,
    SOURCE_WORKBUDDY: scan_workbuddy,
    SOURCE_DUMATE: scan_dumate,
}


def collect_all_records(since_dt=None, until_dt=None, sources=None):
    """扫描所有（或指定）来源，返回 (records, total_sessions)"""
    wanted = sources or ALL_SOURCES
    records = []
    sessions_seen = set()
    for name in wanted:
        scanner = _SCANNERS.get(name)
        if not scanner:
            continue
        try:
            recs = scanner(since_dt, until_dt)
        except Exception as e:
            print(f"({name} 扫描出错: {e})", file=sys.stderr)
            continue
        records.extend(recs)
        for r in recs:
            sessions_seen.add((r["source"], r["session_id"]))
    records.sort(key=lambda r: r["ts"])
    return records, len(sessions_seen)
