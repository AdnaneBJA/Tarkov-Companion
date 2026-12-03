"""Downloads extracts and transits ONCE from tarkov.dev's public, open-source API
and saves them to maps_cache/markers.json.

Nothing about you is sent: these are plain read requests.
While you play, the app only reads the local file.

Usage:  python setup_data.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

# App folder (next to the .exe once built)
HERE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("TM_CACHE", os.path.join(HERE, "maps_cache"))
API = os.environ.get("TM_API", "https://api.tarkov.dev/graphql")
UA = {"User-Agent": "tarkov-mapper-local/1.0", "Content-Type": "application/json"}

POS = "position { x y z }"

# One request per category: if a field changes in the API, only that category
# fails. (The API has other categories too: spawns, containers, quests...
# easy to add later.)
MAP_QUERIES = {
    "extracts": f"extracts {{ name faction {POS} }}",
    "transits": f"transits {{ description {POS} }}",
}

# API map variants -> local map key
ALIASES = {"night-factory": "factory", "ground-zero-21": "ground-zero", "ground-zero-tutorial": "ground-zero"}


def gql(query: str):
    body = json.dumps({"query": query}).encode()
    req = urllib.request.Request(API, data=body, headers=UA, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            data = json.loads(r.read())
    except (urllib.error.URLError, OSError, ValueError) as e:
        return None, str(e)
    if data.get("errors") and not data.get("data"):
        return None, data["errors"][0].get("message", "error")
    return data.get("data"), None


def P(p):
    return [round(p["x"], 2), round(p["y"], 2), round(p["z"], 2)]


def add(out, mapname, cat, name, pos, sub="", info=""):
    if not pos:
        return
    key = ALIASES.get(mapname, mapname)
    out.setdefault(key, []).append({"c": cat, "s": sub, "n": name or "", "i": info, "p": P(pos)})


def convert(cat, mapname, rows, out):
    for r in rows or []:
        if cat == "extracts":
            f = (r.get("faction") or "").lower()
            sub = {"pmc": "PMC", "scav": "Scav", "shared": "Shared"}.get(f, f or "?")
            add(out, mapname, "extracts", r.get("name"), r.get("position"), sub)
        elif cat == "transits":
            add(out, mapname, "transits", r.get("description"), r.get("position"))


def main():
    os.makedirs(CACHE, exist_ok=True)
    out: dict[str, list] = {}
    print("Downloading points of interest from api.tarkov.dev...")
    for cat, fields in MAP_QUERIES.items():
        data, err = gql(f"{{ maps {{ normalizedName {fields} }} }}")
        if err:
            print(f"  {cat}: skipped ({err})")
            continue
        n0 = sum(len(v) for v in out.values())
        for m in data.get("maps") or []:
            field = fields.split()[0]
            convert(cat, m["normalizedName"], m.get(field), out)
        print(f"  {cat}: {sum(len(v) for v in out.values()) - n0} points")

    # remove duplicates (map variants share the same points)
    for k, lst in out.items():
        seen, uniq = set(), []
        for m in lst:
            sig = (m["c"], m["n"], tuple(m["p"]))
            if sig not in seen:
                seen.add(sig)
                uniq.append(m)
        out[k] = uniq

    if not out:
        print("No data received. Points of interest won't be shown (the map still works).")
        return
    with open(os.path.join(CACHE, "markers.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print(f"Done: {sum(len(v) for v in out.values())} points for {len(out)} maps.")


if __name__ == "__main__":
    main()
