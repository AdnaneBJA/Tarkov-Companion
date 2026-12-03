"""Engine for "Shared Quests" (no external dependencies).

- Reads Tarkov's local logs (read-only): every quest started (10),
  failed (11) or completed (12) is recorded there with its ID.
- Combines these events with manual corrections and the open data
  from tarkov.dev to give the status of each quest.
- Encodes / decodes a "progress code" to share between friends
  (no server: you copy-paste it, on Discord for example).
"""
from __future__ import annotations

import base64
import json
import os
import re
import time
import zlib
from dataclasses import dataclass, field
from datetime import datetime
from typing import Iterable, Optional

# --- Statuses -----------------------------------------------------------------
DONE, ACTIVE, AVAILABLE, LOCKED, FAILED = "done", "active", "available", "locked", "failed"
STATUS_LABEL = {DONE: "Completed", ACTIVE: "Active", AVAILABLE: "Available",
                LOCKED: "Locked", FAILED: "Failed"}
EVENT_STATUS = {10: ACTIVE, 11: FAILED, 12: DONE}

TRADER_ORDER = ["prapor", "therapist", "fence", "skier", "peacekeeper", "mechanic",
                "ragman", "jaeger", "ref", "lightkeeper", "btr-driver"]

_ID_RE = re.compile(r"^[0-9a-f]{24}$")


# --- Quest data (tarkov.dev) -------------------------------------------
@dataclass
class Task:
    id: str
    name: dict
    trader: str
    trader_name: dict
    map: Optional[dict]
    min_level: int = 0
    kappa: bool = False
    lightkeeper: bool = False
    faction: str = "Any"
    reqs: list = field(default_factory=list)       # [(id, {"complete","active","failed"})]
    objectives: list = field(default_factory=list)  # [{"desc":{fr,en}, "optional":bool, "maps":[{fr,en}]}]
    wiki: str = ""

    def label(self, lang: str = "en") -> str:
        return self.name.get(lang) or self.name.get("en") or self.id

    def trader_label(self, lang: str = "en") -> str:
        return self.trader_name.get(lang) or self.trader_name.get("en") or self.trader

    def maps_label(self, lang: str = "en") -> str:
        """Main map, otherwise the objectives' maps ("Anywhere" if none)."""
        if self.map:
            return self.map.get(lang) or self.map.get("en") or ""
        names: list[str] = []
        for o in self.objectives:
            for m in o.get("maps") or []:
                n = m.get(lang) or m.get("en")
                if n and n not in names:
                    names.append(n)
        return ", ".join(names) if names else "Anywhere"


def _i18n(en: Optional[str], fr: Optional[str]) -> dict:
    return {"en": en or fr or "", "fr": fr or en or ""}


def merge_api_tasks(tasks_en: list, tasks_fr: Optional[list]) -> list[dict]:
    """Merges the English and (optional) French API responses into a compact format."""
    fr_by_id = {t["id"]: t for t in (tasks_fr or []) if t and t.get("id")}
    out = []
    for t in tasks_en or []:
        if not t or not t.get("id"):
            continue
        f = fr_by_id.get(t["id"], {})
        tr, trf = t.get("trader") or {}, f.get("trader") or {}
        mp, mpf = t.get("map"), f.get("map") or {}
        fobj = {o.get("id"): o for o in (f.get("objectives") or []) if o}
        objs = []
        for o in t.get("objectives") or []:
            if not o:
                continue
            fo = fobj.get(o.get("id"), {})
            fmaps = fo.get("maps") or []
            maps = []
            for i, m in enumerate(o.get("maps") or []):
                fm = fmaps[i] if i < len(fmaps) and fmaps[i] else {}
                maps.append(_i18n(m.get("name"), fm.get("name")))
            objs.append({"desc": _i18n(o.get("description"), fo.get("description")),
                         "optional": bool(o.get("optional")), "maps": maps})
        out.append({
            "id": t["id"],
            "name": _i18n(t.get("name"), f.get("name")),
            "trader": tr.get("normalizedName") or (tr.get("name") or "").lower(),
            "trader_name": _i18n(tr.get("name"), trf.get("name")),
            "map": _i18n(mp.get("name"), mpf.get("name")) if mp else None,
            "min_level": t.get("minPlayerLevel") or 0,
            "kappa": bool(t.get("kappaRequired")),
            "lightkeeper": bool(t.get("lightkeeperRequired")),
            "faction": t.get("factionName") or "Any",
            "reqs": [[r["task"]["id"], r.get("status") or ["complete"]]
                     for r in (t.get("taskRequirements") or []) if r and r.get("task")],
            "objectives": objs,
            "wiki": t.get("wikiLink") or "",
        })
    return out


# tarkov.dev lists some variants of a map as separate maps: for quests they are the same place
MAP_ALIASES = {
    "Night Factory": "Factory",            # Factory played at night
    "Ground Zero 21+": "Ground Zero",      # Ground Zero for level 21 and above
    "Ground Zero Tutorial": "Ground Zero",
}


def _same_map(m: Optional[dict]) -> Optional[dict]:
    if not m or m.get("en") not in MAP_ALIASES:
        return m
    name = MAP_ALIASES[m["en"]]
    return {"en": name, "fr": name}


def _merge_map_variants(objectives: list) -> list:
    out = []
    for o in objectives:
        maps, seen = [], set()
        for m in o.get("maps") or []:
            m = _same_map(m)
            if m and m.get("en") not in seen:
                seen.add(m.get("en"))
                maps.append(m)
        out.append({**o, "maps": maps})
    return out


def load_tasks(compact: list[dict]) -> dict[str, Task]:
    tasks = {}
    for d in compact:
        tasks[d["id"]] = Task(
            id=d["id"], name=d["name"], trader=d["trader"], trader_name=d["trader_name"],
            map=_same_map(d.get("map")), min_level=d.get("min_level", 0), kappa=d.get("kappa", False),
            lightkeeper=d.get("lightkeeper", False), faction=d.get("faction", "Any"),
            reqs=[(r[0], set(r[1])) for r in d.get("reqs", [])],
            objectives=_merge_map_variants(d.get("objectives", [])), wiki=d.get("wiki", ""))
    return tasks


def trader_sort_key(trader: str) -> tuple:
    return (TRADER_ORDER.index(trader) if trader in TRADER_ORDER else 99, trader)


# --- Log reading -------------------------------------------------------
_LOG_ENTRY_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2})(?:\.\d+)?(?: [+-]\d{2}:\d{2})?\|"
    r"(?P<message>.*)$\s*(?P<json>^\{[\s\S]+?^\})?", re.M)
_SESSION_MODE_RE = re.compile(
    r"^(?P<date>\d{4}-\d{2}-\d{2}) (?P<time>\d{2}:\d{2}:\d{2}).*?Session mode: (?P<mode>[^\s|]+)", re.M)


@dataclass
class QuestEvent:
    quest_id: str
    status: str      # ACTIVE / FAILED / DONE
    ts: float        # epoch seconds
    mode: str = ""   # "regular", "seasonal", "pve" or "" (unknown)


def _ts(date: str, tm: str) -> float:
    try:
        return datetime.strptime(f"{date} {tm}", "%Y-%m-%d %H:%M:%S").timestamp()
    except ValueError:
        return 0.0


def normalize_mode(raw: str) -> str:
    r = (raw or "").lower()
    if "pve" in r:
        return "pve"
    if "season" in r:          # seasonal PvP (Tarkov 1.1+): progress separate from regular PvP
        return "seasonal"
    if r in ("regular", "pvp"):
        return "regular"
    return ""


def parse_notifications(text: str) -> list[QuestEvent]:
    """Extracts the quest events from a *notifications*.log file."""
    events = []
    for m in _LOG_ENTRY_RE.finditer(text):
        js = m.group("json")
        if not js or "ChatMessageReceived" not in m.group("message"):
            continue
        try:
            obj = json.loads(js)
        except ValueError:
            continue
        msg = obj.get("message") if isinstance(obj.get("message"), dict) else obj
        st = EVENT_STATUS.get(msg.get("type"))
        tid = str(msg.get("templateId") or "").split(" ")[0]
        if not st or not _ID_RE.match(tid):
            continue
        ts = _ts(m.group("date"), m.group("time"))
        events.append(QuestEvent(tid, st, ts))
    return events


def parse_session_modes(text: str) -> list[tuple[float, str]]:
    """(timestamp, mode) for each "Session mode: X" in an application.log."""
    return [(_ts(m.group("date"), m.group("time")), normalize_mode(m.group("mode")))
            for m in _SESSION_MODE_RE.finditer(text)]


def _read(path: str) -> str:
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


class LogScanner:
    """Walks all the log_* folders (read-only) and keeps a per-file cache."""

    def __init__(self):
        self._cache: dict[str, tuple[float, int, list]] = {}
        self.files_read = 0
        self.oldest: Optional[float] = None

    def _cached(self, path: str, parser):
        try:
            st = os.stat(path)
        except OSError:
            return []
        key = (st.st_mtime, st.st_size)
        c = self._cache.get(path)
        if c and c[:2] == key:
            return c[2]
        res = parser(_read(path))
        self._cache[path] = (key[0], key[1], res)
        return res

    def scan(self, logs_dirs: Iterable[str]) -> list[QuestEvent]:
        events: list[QuestEvent] = []
        self.files_read = 0
        self.oldest = None
        for d in logs_dirs:
            try:
                folders = [e.path for e in os.scandir(d) if e.is_dir() and e.name.startswith("log_")]
            except OSError:
                continue
            for folder in folders:
                try:
                    files = [e for e in os.scandir(folder) if e.is_file() and e.name.endswith(".log")]
                except OSError:
                    continue
                modes: list[tuple[float, str]] = []
                fev: list[QuestEvent] = []
                for f in files:
                    if "application" in f.name:
                        modes += self._cached(f.path, parse_session_modes)
                    elif "notifications" in f.name:
                        self.files_read += 1
                        fev += self._cached(f.path, parse_notifications)
                modes.sort()
                for e in fev:
                    mode = ""
                    for ts, md in modes:
                        if ts <= e.ts + 1:
                            mode = md
                        else:
                            break
                    events.append(QuestEvent(e.quest_id, e.status, e.ts, mode))
                    if self.oldest is None or e.ts < self.oldest:
                        self.oldest = e.ts
        events.sort(key=lambda e: e.ts)
        return events


def latest_from_events(events: Iterable[QuestEvent], mode: str = "regular",
                       since: float = 0.0) -> dict[str, tuple[str, float]]:
    """Last known status of each quest (filtered by game mode and wipe date)."""
    out: dict[str, tuple[str, float]] = {}
    for e in events:
        if e.ts < since or (e.mode and mode and e.mode != mode):
            continue
        prev = out.get(e.quest_id)
        if prev is None or e.ts >= prev[1]:
            out[e.quest_id] = (e.status, e.ts)
    return out


# --- Status computation -------------------------------------------------------
MANUAL_DONE, MANUAL_ACTIVE, MANUAL_TODO = "done", "active", "todo"


def compute_statuses(tasks: dict[str, Task], log_status: dict[str, tuple[str, float]],
                     manual: dict[str, str], level: int = 99, faction: str = "") -> dict[str, str]:
    """Status of each quest for one player.

    1. Base = last event from the logs, replaced by the manual correction if there is one.
    2. A started/completed/failed quest implies its "completed" prerequisites
       are done (and its "failed" prerequisites failed), recursively.
       A manual "to do" correction blocks this inference.
    3. The rest is "available" if prerequisites, level and faction
       allow it, otherwise "locked".
    """
    status: dict[str, str] = {}
    for qid, (st, _ts) in log_status.items():
        if qid in tasks:
            status[qid] = st
    for qid, m in manual.items():
        if qid not in tasks:
            continue
        if m == MANUAL_DONE:
            status[qid] = DONE
        elif m == MANUAL_ACTIVE:
            status[qid] = ACTIVE
        elif m == MANUAL_TODO:
            status.pop(qid, None)

    stack = list(status.keys())
    seen = set()
    while stack:
        qid = stack.pop()
        if qid in seen:
            continue
        seen.add(qid)
        for rid, rst in tasks[qid].reqs:
            if rid not in tasks or manual.get(rid) == MANUAL_TODO:
                continue
            cur = status.get(rid)
            if "complete" in rst and "failed" not in rst:
                if cur != DONE:
                    status[rid] = DONE
                    stack.append(rid)
            elif rst == {"failed"}:
                if cur is None:
                    status[rid] = FAILED
                    stack.append(rid)
            elif cur is None and "complete" in rst:
                # "completed OR failed": we don't know which, assume completed
                status[rid] = DONE
                stack.append(rid)
            elif cur is None and "active" in rst:
                status[rid] = ACTIVE
                stack.append(rid)

    fac = (faction or "").upper()
    for qid, t in tasks.items():
        if qid in status:
            continue
        ok = t.min_level <= level and (t.faction in ("Any", "", None) or not fac or t.faction.upper() == fac)
        if ok:
            for rid, rst in t.reqs:
                if rid not in tasks:
                    continue
                s = status.get(rid)
                if not (("complete" in rst and s == DONE) or ("active" in rst and s in (ACTIVE, DONE))
                        or ("failed" in rst and s == FAILED)):
                    ok = False
                    break
        status[qid] = AVAILABLE if ok else LOCKED
    return status


# --- Shared progress code ----------------------------------------------
# Format: "TQ2." + base64url(zlib(JSON header + "\n" + binary keys)).
# Each quest is reduced to 7 bytes (timestamp + counter of its BSG ID),
# which keeps the code short enough for a Discord message.
CODE_PREFIX = "TQ2."
KEY_BYTES = 7


def quest_key(qid: str) -> str:
    return qid[:8] + qid[-6:]


@dataclass
class Shared:
    name: str
    level: int
    faction: str
    mode: str
    active: list          # quest keys (14 hex characters)
    available: list
    done_count: int = 0
    created: float = 0.0

    def __post_init__(self):
        self._a, self._v = set(self.active), set(self.available)

    def status_of(self, qid: str) -> str:
        k = quest_key(qid)
        if k in self._a:
            return ACTIVE
        if k in self._v:
            return AVAILABLE
        return ""


def encode_code(name: str, level: int, faction: str, mode: str,
                statuses: dict[str, str]) -> str:
    """Compact code (letters and digits): name, level, active and available quests."""
    active = sorted(quest_key(q) for q, s in statuses.items() if s == ACTIVE)
    avail = sorted(quest_key(q) for q, s in statuses.items() if s == AVAILABLE)
    head = {"n": name[:32], "l": int(level), "f": faction, "m": mode, "t": int(time.time()),
            "d": sum(1 for s in statuses.values() if s == DONE), "na": len(active)}
    raw = json.dumps(head, separators=(",", ":"), ensure_ascii=False).encode() + b"\n"
    raw += bytes.fromhex("".join(active + avail))
    return CODE_PREFIX + base64.urlsafe_b64encode(zlib.compress(raw, 9)).decode().rstrip("=")


def decode_code(code: str) -> Shared:
    code = re.sub(r"\s+", "", code or "")
    i = code.find(CODE_PREFIX)
    if i < 0:
        raise ValueError("This is not a progress code (it must start with TQ2.)")
    b = re.match(r"[A-Za-z0-9_\-]*", code[i + len(CODE_PREFIX):]).group(0)
    try:
        raw = zlib.decompress(base64.urlsafe_b64decode(b + "=" * (-len(b) % 4)))
        head_b, _, body = raw.partition(b"\n")
        p = json.loads(head_b.decode())
    except Exception as e:  # noqa: BLE001
        raise ValueError("Incomplete or damaged code: copy it again in full.") from e
    keys = [body[k:k + KEY_BYTES].hex() for k in range(0, len(body) - KEY_BYTES + 1, KEY_BYTES)]
    na = int(p.get("na", 0))
    return Shared(name=p.get("n") or "Friend", level=p.get("l", 0), faction=p.get("f", ""),
                  mode=p.get("m", "regular"), active=keys[:na], available=keys[na:],
                  done_count=p.get("d", 0), created=p.get("t", 0))


def common_quests(tasks: dict[str, Task], players: list[Shared], include_available: bool = True,
                  kappa_only: bool = False) -> list[tuple[Task, list[str]]]:
    """Quests that ALL players have (active, or available if requested).

    Sorted: first those active for everyone, then by trader and level.
    """
    out = []
    for qid, t in tasks.items():
        if kappa_only and not t.kappa:
            continue
        sts = [p.status_of(qid) for p in players]
        if not all(sts) or (not include_available and any(s != ACTIVE for s in sts)):
            continue
        out.append((t, sts))
    out.sort(key=lambda x: (-sum(s == ACTIVE for s in x[1]), trader_sort_key(x[0].trader),
                            x[0].min_level, x[0].label()))
    return out


# --- Windows locations (copy of tarkov-mapper/core.py) -----------------------
def find_logs_dirs(extra: Iterable[str] = ()) -> list[str]:
    """Possible locations of Tarkov's Logs folder (Windows)."""
    cands = [p for p in extra if p]
    try:
        import winreg  # type: ignore

        for hive, sub in [
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall\EscapeFromTarkov"),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall\EscapeFromTarkov"),
        ]:
            try:
                with winreg.OpenKey(hive, sub) as k:
                    loc, _ = winreg.QueryValueEx(k, "InstallLocation")
                    if loc:
                        cands += [os.path.join(loc, "Logs"), os.path.join(loc, "build", "Logs")]
            except OSError:
                pass
    except ImportError:
        pass
    cands += [r"C:\Battlestate Games\EFT\Logs", r"C:\Battlestate Games\Escape from Tarkov\Logs",
              r"C:\Battlestate Games\EFT\build\Logs"]
    seen, out = set(), []
    for c in cands:
        if c not in seen and os.path.isdir(c):
            seen.add(c)
            out.append(c)
    return out
