"""Télécharge UNE FOIS les cartes et les calibrations, puis les convertit en PNG
locaux. Après ça, l'overlay fonctionne 100 % hors ligne.

Sources (communautaires, open source) :
  - maps.json (calibrations)  : github.com/the-hideout/tarkov-dev  (licence MIT)
  - cartes SVG               : github.com/the-hideout/tarkov-dev-svg-maps
                               (CC BY-NC-SA 4.0 : usage perso non commercial,
                               attribution, et interdit dans un logiciel de triche)
  - tuiles PNG (Labs, Labyrinth, Icebreaker, étages de Reserve...) : assets.tarkov.dev

Usage :  python setup_maps.py            (toutes les maps)
         python setup_maps.py customs woods   (seulement certaines)
"""
from __future__ import annotations

import io
import json
import math
import os
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor

# Dossier de l'appli (à côté du .exe une fois compilé)
HERE = os.path.dirname(sys.executable) if getattr(sys, "frozen", False) else os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from core import Projection  # noqa: E402

CACHE = os.environ.get("TM_CACHE", os.path.join(HERE, "maps_cache"))
MAPS_JSON_URL = os.environ.get(
    "TM_MAPS_JSON", "https://raw.githubusercontent.com/the-hideout/tarkov-dev/main/src/data/maps.json")
SVG_GIT = "https://raw.githubusercontent.com/the-hideout/tarkov-dev-svg-maps/main/"
TILE_HOST_OVERRIDE = os.environ.get("TM_TILE_HOST")  # pour les tests
UA = {"User-Agent": "tarkov-mapper-local/1.0"}
TARGET_PX = 3072  # taille du plus grand côté des images produites
SVG_NS = "http://www.w3.org/2000/svg"


def fetch(url: str, timeout: float = 30) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers=UA)
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except (urllib.error.URLError, OSError):
        return None


# --------------------------------------------------------------------- SVG
def load_svg_tree(data: bytes) -> ET.ElementTree:
    for _, (prefix, uri) in ET.iterparse(io.BytesIO(data), events=["start-ns"]):
        ET.register_namespace(prefix, uri)
    return ET.ElementTree(ET.fromstring(data))


def svg_with_groups(data: bytes, keep: set[str]) -> bytes:
    """Copie du SVG où seuls les groupes de premier niveau 'keep' sont visibles."""
    tree = load_svg_tree(data)
    root = tree.getroot()
    for child in list(root):
        if child.tag != f"{{{SVG_NS}}}g" or not child.get("id"):
            continue
        gid = child.get("id")
        kw = child.get("data-keep-with-group")
        if gid in keep or (kw and kw in keep):
            continue
        child.set("display", "none")
        child.set("style", (child.get("style", "") + ";display:none").lstrip(";"))
    return ET.tostring(root, encoding="utf-8")


def render_svg(data: bytes, out_path: str) -> tuple[int, int]:
    from PySide6.QtCore import QByteArray, QRectF
    from PySide6.QtGui import QImage, QPainter, QColor
    from PySide6.QtSvg import QSvgRenderer

    r = QSvgRenderer(QByteArray(data))
    if not r.isValid():
        raise RuntimeError("SVG invalide")
    vb = r.viewBoxF()
    scale = TARGET_PX / max(vb.width(), vb.height())
    w, h = max(1, round(vb.width() * scale)), max(1, round(vb.height() * scale))
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    r.render(p, QRectF(0, 0, w, h))
    p.end()
    img.save(out_path)
    return w, h


# ------------------------------------------------------------------- tuiles
def stitch_tiles(url_tpl: str, box, tile_size: int, min_z: int, max_z: int, out_path: str):
    """Assemble les tuiles Leaflet couvrant 'box' et recadre exactement dessus."""
    from PySide6.QtGui import QImage, QPainter, QColor

    if TILE_HOST_OVERRIDE:
        url_tpl = url_tpl.replace("https://assets.tarkov.dev", TILE_HOST_OVERRIDE)
    x0, y0, x1, y1 = box
    span = max(x1 - x0, y1 - y0)
    z = int(math.ceil(math.log2(max(1e-6, 2048 / span))))
    z = max(min_z, min(max_z, z))
    k = 2 ** z
    px0, py0, px1, py1 = x0 * k, y0 * k, x1 * k, y1 * k
    tx0, ty0 = int(math.floor(px0 / tile_size)), int(math.floor(py0 / tile_size))
    tx1, ty1 = int(math.floor((px1 - 1e-9) / tile_size)), int(math.floor((py1 - 1e-9) / tile_size))
    jobs = [(tx, ty) for tx in range(tx0, tx1 + 1) for ty in range(ty0, ty1 + 1)]

    def get(job):
        tx, ty = job
        if tx < 0 or ty < 0:
            return job, None
        return job, fetch(url_tpl.replace("{z}", str(z)).replace("{x}", str(tx)).replace("{y}", str(ty)))

    w, h = max(1, round(px1 - px0)), max(1, round(py1 - py0))
    img = QImage(w, h, QImage.Format_ARGB32)
    img.fill(QColor(0, 0, 0, 0))
    p = QPainter(img)
    got = 0
    with ThreadPoolExecutor(max_workers=8) as ex:
        for (tx, ty), data in ex.map(get, jobs):
            if not data:
                continue
            t = QImage()
            if t.loadFromData(data):
                got += 1
                p.drawImage(round(tx * tile_size - px0), round(ty * tile_size - py0), t)
    p.end()
    if got == 0:
        raise RuntimeError("aucune tuile téléchargée")
    img.save(out_path)
    return w, h, got, len(jobs)


# ------------------------------------------------------------------- main
def build(only: list[str]):
    from PySide6.QtGui import QGuiApplication

    _app = QGuiApplication.instance() or QGuiApplication(sys.argv[:1])
    os.makedirs(CACHE, exist_ok=True)
    print("Téléchargement des calibrations (maps.json)...")
    raw = fetch(MAPS_JSON_URL)
    if not raw:
        sys.exit("Impossible de télécharger maps.json. Vérifie ta connexion.")
    with open(os.path.join(CACHE, "maps_source.json"), "wb") as fh:
        fh.write(raw)
    groups = json.loads(raw)

    index_path = os.path.join(CACHE, "maps_index.json")
    index = {}
    if os.path.exists(index_path):
        with open(index_path, encoding="utf-8") as fh:
            index = {m["key"]: m for m in json.load(fh).get("maps", [])}

    for g in groups:
        for m in g.get("maps", []):
            if m.get("projection") != "interactive":
                continue
            key = m["key"]
            if only and key not in only:
                continue
            print(f"\n== {key} ==")
            try:
                entry = build_map(m)
                if entry:
                    entry["name"] = g.get("normalizedName", key)
                    index[key] = entry
            except Exception as e:  # une map en échec ne bloque pas les autres
                print(f"  ÉCHEC {key}: {e}")

    with open(index_path, "w", encoding="utf-8") as fh:
        json.dump({"maps": list(index.values())}, fh, indent=1)
    print(f"\nTerminé : {len(index)} maps prêtes dans {CACHE}")


def build_map(m: dict) -> dict | None:
    key = m["key"]
    d = os.path.join(CACHE, key)
    os.makedirs(d, exist_ok=True)
    proj = Projection(tuple(m.get("transform") or (1, 0, 1, 0)), m.get("coordinateRotation") or 0)
    bounds = m["bounds"]
    tile_size = m.get("tileSize") or 256
    min_z, max_z = m.get("minZoom", 0), m.get("maxZoom", 6)
    entry = {
        "key": key, "transform": list(proj.transform), "rotation": proj.rotation,
        "bounds": bounds, "author": m.get("author", ""), "authorLink": m.get("authorLink", ""),
        "layers": [],
    }

    svg = None
    if m.get("svgPath"):
        name = m["svgPath"].rsplit("/", 1)[-1]
        svg = fetch(m["svgPath"]) or fetch(SVG_GIT + name)
        if not svg:
            print("  SVG introuvable, essai des tuiles")
    if svg:
        sbox = proj.box(m.get("svgBounds") or bounds)
        base_svg = svg_with_groups(svg, {m.get("svgLayer") or ""})
        w, h = render_svg(base_svg, os.path.join(d, "base.png"))
        entry["base"] = {"file": f"{key}/base.png", "box": list(sbox)}
        print(f"  base SVG {w}x{h}")
    elif m.get("tilePath"):
        box = proj.box(bounds)
        w, h, got, tot = stitch_tiles(m["tilePath"], box, tile_size, min_z, max_z, os.path.join(d, "base.png"))
        entry["base"] = {"file": f"{key}/base.png", "box": list(box)}
        print(f"  base tuiles {w}x{h} ({got}/{tot} tuiles)")
    else:
        print("  aucune image disponible, ignorée")
        return None

    for i, layer in enumerate(m.get("layers", []) or []):
        if not layer.get("extents"):
            continue
        fn = f"layer{i}.png"
        out = os.path.join(d, fn)
        try:
            if svg and layer.get("svgLayer"):
                render_svg(svg_with_groups(svg, {layer["svgLayer"]}), out)
                box = proj.box(m.get("svgBounds") or bounds)
            elif layer.get("tilePath"):
                box = proj.box(bounds)
                stitch_tiles(layer["tilePath"], box, tile_size, min_z, max_z, out)
            else:
                continue
        except Exception as e:
            print(f"  étage '{layer.get('name')}' ignoré: {e}")
            continue
        entry["layers"].append({"name": layer.get("name", fn), "file": f"{key}/{fn}",
                                "box": list(box), "extents": layer["extents"]})
        print(f"  étage {layer.get('name')}")
    return entry


if __name__ == "__main__":
    build(sys.argv[1:])
