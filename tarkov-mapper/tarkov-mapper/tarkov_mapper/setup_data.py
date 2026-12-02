"""Télécharge UNE FOIS les extractions et les transits depuis l'API publique et open
source de tarkov.dev, et les enregistre dans maps_cache/markers.json.

Aucune donnée n'est envoyée : ce sont de simples requêtes de lecture.
Pendant le jeu, l'application lit seulement le fichier local.

Usage :  python setup_data.py
"""
from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

# Dossier de l'appli (à côté du .exe une fois compilé)
HERE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
CACHE = os.environ.get("TM_CACHE", os.path.join(HERE, "maps_cache"))
API = os.environ.get("TM_API", "https://api.tarkov.dev/graphql")
UA = {"User-Agent": "tarkov-mapper-local/1.0", "Content-Type": "application/json"}

POS = "position { x y z }"

# Une requête par catégorie : si un champ change dans l'API, seule cette
# catégorie échoue. (D'autres catégories existent dans l'API : spawns,
# conteneurs, quêtes... faciles à ajouter plus tard.)
MAP_QUERIES = {
    "extracts": f"extracts {{ name faction {POS} }}",
    "transits": f"transits {{ description {POS} }}",
}

# Variantes de maps de l'API -> clé de carte locale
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
        return None, data["errors"][0].get("message", "erreur")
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
            sub = {"pmc": "PMC", "scav": "Scav", "shared": "Partagée"}.get(f, f or "?")
            add(out, mapname, "extracts", r.get("name"), r.get("position"), sub)
        elif cat == "transits":
            add(out, mapname, "transits", r.get("description"), r.get("position"))


def main():
    os.makedirs(CACHE, exist_ok=True)
    out: dict[str, list] = {}
    print("Téléchargement des points d'intérêt depuis api.tarkov.dev...")
    for cat, fields in MAP_QUERIES.items():
        data, err = gql(f"{{ maps {{ normalizedName {fields} }} }}")
        if err:
            print(f"  {cat}: ignoré ({err})")
            continue
        n0 = sum(len(v) for v in out.values())
        for m in data.get("maps") or []:
            field = fields.split()[0]
            convert(cat, m["normalizedName"], m.get(field), out)
        print(f"  {cat}: {sum(len(v) for v in out.values()) - n0} points")

    # dédoublonnage (variantes de maps qui partagent les mêmes points)
    for k, lst in out.items():
        seen, uniq = set(), []
        for m in lst:
            sig = (m["c"], m["n"], tuple(m["p"]))
            if sig not in seen:
                seen.add(sig)
                uniq.append(m)
        out[k] = uniq

    if not out:
        print("Aucune donnée reçue. Les points d'intérêt ne seront pas affichés (la carte fonctionne quand même).")
        return
    with open(os.path.join(CACHE, "markers.json"), "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False)
    print(f"Terminé : {sum(len(v) for v in out.values())} points pour {len(out)} maps.")


if __name__ == "__main__":
    main()
