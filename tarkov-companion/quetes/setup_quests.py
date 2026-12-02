"""Télécharge la liste des quêtes depuis l'API publique et open source de
tarkov.dev (en français et en anglais, PvP et PvE) et l'enregistre dans
data/quests.json.

Ce sont de simples requêtes de lecture : rien sur toi n'est envoyé.
Ensuite, l'application lit seulement ce fichier local.

Usage :  python setup_quests.py
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
DATA_DIR = os.environ.get("TQ_DATA", os.path.join(HERE, "data"))
QUESTS_FILE = os.path.join(DATA_DIR, "quests.json")
API = os.environ.get("TQ_API", "https://api.tarkov.dev/graphql")
HEADERS = {"User-Agent": "tarkov-quetes-local/1.0", "Content-Type": "application/json"}

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from quests_core import merge_api_tasks  # noqa: E402

FULL = """id name wikiLink minPlayerLevel kappaRequired lightkeeperRequired factionName
  trader { normalizedName name } map { name }
  taskRequirements { task { id } status }
  objectives { id description optional maps { name } }"""
# Version réduite si l'API a renommé un champ facultatif
FULL_MIN = """id name wikiLink minPlayerLevel kappaRequired
  trader { normalizedName name } map { name }
  taskRequirements { task { id } status }
  objectives { id description maps { name } }"""
LIGHT = "id name trader { name } map { name } objectives { id description maps { name } }"
MODES = {"regular": "PvP", "pve": "PvE"}


LAST_ERRORS: list[str] = []


def _post_urllib(body: bytes) -> bytes:
    req = urllib.request.Request(API, data=body, headers=HEADERS, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=90) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            detail = e.read()[:300].decode("utf-8", "replace")
        except Exception:  # noqa: BLE001
            detail = ""
        raise OSError(f"HTTP {e.code} {e.reason} {detail}".strip()) from e


def _post_powershell(body: bytes) -> bytes:
    """Repli Windows : passe par PowerShell (proxy, antivirus et certificats de Windows)."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        src, dst = os.path.join(d, "q.json"), os.path.join(d, "r.json")
        with open(src, "wb") as f:
            f.write(body)
        cmd = ("[Net.ServicePointManager]::SecurityProtocol='Tls12'; "
               f"Invoke-WebRequest -UseBasicParsing -Uri '{API}' -Method Post "
               f"-ContentType 'application/json' -InFile '{src}' -OutFile '{dst}'")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                           capture_output=True, text=True, timeout=120,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not os.path.exists(dst):
            raise OSError("PowerShell : " + (r.stderr or r.stdout or "failed").strip()[:300])
        with open(dst, "rb") as f:
            return f.read()


def gql(query: str):
    body = json.dumps({"query": query}).encode()
    raw, errs = None, []
    posters = [("python", _post_urllib)] + ([("powershell", _post_powershell)] if os.name == "nt" else [])
    for name, post in posters:
        try:
            raw = post(body)
            break
        except Exception as e:  # noqa: BLE001
            errs.append(f"{name} : {e}")
    if raw is None:
        return None, " | ".join(errs)
    try:
        data = json.loads(raw)
    except ValueError:
        return None, "unreadable response: " + raw[:200].decode("utf-8", "replace")
    if data.get("errors") and not (data.get("data") or {}).get("tasks"):
        return None, "API: " + "; ".join(e.get("message", "error") for e in data["errors"][:3])
    return data.get("data"), None


def fetch_tasks(lang: str, mode: str, fields: str):
    data, err = gql(f"{{ tasks(lang: {lang}, gameMode: {mode}) {{ {fields} }} }}")
    if data is None and mode == "regular":  # vieille API sans gameMode
        data, err = gql(f"{{ tasks(lang: {lang}) {{ {fields} }} }}")
    return (data or {}).get("tasks"), err


# --- Plan B : fichiers JSON statiques de tarkov.dev ---------------------------
# Si l'API GraphQL est en panne, tarkov.dev publie les mêmes données sur
# json.tarkov.dev (ids + clés de traduction). On les convertit au même format
# que la réponse de l'API pour que merge_api_tasks() ne voie aucune différence.
JSON_API = os.environ.get("TQ_JSON_API", "https://json.tarkov.dev")


def _get_json(path: str):
    req = urllib.request.Request(f"{JSON_API}/{path}", headers={"User-Agent": HEADERS["User-Agent"]})
    with urllib.request.urlopen(req, timeout=90) as r:
        return json.loads(r.read())


def _as_list(x):
    return list(x.values()) if isinstance(x, dict) else list(x or [])


def fetch_tasks_static(mode: str, lang: str, raw=None):
    """Retourne (tâches au format API, données brutes) ou (None, erreur)."""
    try:
        if raw is None:
            raw = {
                "tasks": _as_list(_get_json(f"{mode}/tasks")["data"]["tasks"]),
                "traders": {t["id"]: t for t in _as_list(_get_json(f"{mode}/traders")["data"])},
                "maps": {m["id"]: m for m in _as_list(_get_json(f"{mode}/maps")["data"]["maps"])},
            }
        tr = {}
        for kind in ("tasks", "traders", "maps"):
            tr.update(_get_json(f"{mode}/{kind}_{lang}").get("data") or {})
    except Exception as e:  # noqa: BLE001
        return None, f"json.tarkov.dev : {e}"
    t_ = lambda k: tr.get(k, k) if isinstance(k, str) else k  # noqa: E731

    def trader(tid):
        t = raw["traders"].get(tid) or {}
        return {"normalizedName": t.get("normalizedName") or "", "name": t_(t.get("name") or tid or "")}

    def map_(mid):
        m = raw["maps"].get(mid)
        return {"name": t_(m.get("name"))} if m else None

    out = []
    for t in raw["tasks"]:
        out.append({
            "id": t["id"], "name": t_(t.get("name")), "wikiLink": t.get("wikiLink"),
            "minPlayerLevel": t.get("minPlayerLevel"), "kappaRequired": t.get("kappaRequired"),
            "lightkeeperRequired": t.get("lightkeeperRequired"), "factionName": t.get("factionName"),
            "trader": trader(t.get("trader")), "map": map_(t.get("map")),
            "taskRequirements": [{"task": {"id": r["task"]}, "status": r.get("status")}
                                 for r in t.get("taskRequirements") or [] if r and r.get("task")],
            "objectives": [{"id": o.get("id"), "description": t_(o.get("description")),
                            "optional": o.get("optional"),
                            "maps": [x for x in (map_(mid) for mid in o.get("maps") or []) if x]}
                           for o in t.get("objectives") or [] if o],
        })
    return out, raw


def download(log=print) -> bool:
    out = {"fetched": int(time.time()), "source": "tarkov.dev", "modes": {}}
    LAST_ERRORS.clear()
    for mode, label in MODES.items():
        log(f"{label} quests (English)...")
        en, err = fetch_tasks("en", mode, FULL)
        if not en:
            en, err = fetch_tasks("en", mode, FULL_MIN)
        if not en:
            log(f"  API unavailable ({err}), trying json.tarkov.dev...")
            en, raw = fetch_tasks_static(mode, "en")
            if not en:
                log(f"  failed: {err} | {raw}")
                LAST_ERRORS.append(f"{label} : {err} | {raw}")
                continue
            log(f"{label} quests (French, json.tarkov.dev)...")
            fr, err = fetch_tasks_static(mode, "fr", raw)
            if not fr:
                log(f"  French names unavailable ({err}), keeping English")
            out["modes"][mode] = merge_api_tasks(en, fr)
            log(f"  {len(out['modes'][mode])} quests")
            continue
        log(f"{label} quests (French)...")
        fr, err = fetch_tasks("fr", mode, LIGHT)
        if not fr:
            log(f"  French names unavailable ({err}), keeping English")
        out["modes"][mode] = merge_api_tasks(en, fr)
        log(f"  {len(out['modes'][mode])} quests")
    if not out["modes"]:
        log("Could not download the quests. Check your internet connection and try again.")
        return False
    os.makedirs(DATA_DIR, exist_ok=True)
    tmp = QUESTS_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, separators=(",", ":"))
    os.replace(tmp, QUESTS_FILE)
    log(f"Saved: {QUESTS_FILE}")
    return True


if __name__ == "__main__":
    sys.exit(0 if download() else 1)
