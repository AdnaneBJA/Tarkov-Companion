"""Logique pure (sans Qt) : lecture des noms de screenshots, projection des
coordonnées du jeu vers la carte, détection de la map et de l'étage.

Toutes les fonctions ici sont testables sans interface graphique.
"""
from __future__ import annotations

import math
import os
import re
import time
from dataclasses import dataclass, field
from typing import Iterable, Optional

# ---------------------------------------------------------------------------
# 1. Nom de fichier des screenshots
# ---------------------------------------------------------------------------
# Tarkov nomme ses screenshots ainsi (exemple) :
#   2024-01-02[13-37]_-118.46, 1.03, 132.39_0.00, -0.47, 0.00, 0.88_19.81 (0).png
#   date[heure]_x, y, z_qx, qy, qz, qw_... (n).png
# x/z = position horizontale, y = hauteur, (qx,qy,qz,qw) = quaternion Unity.
_NUM = r"(-?\d+(?:\.\d+)?)"
_POS_RE = re.compile(
    _NUM + r",\s*" + _NUM + r",\s*" + _NUM
    + r"_\s*" + _NUM + r",\s*" + _NUM + r",\s*" + _NUM + r",\s*" + _NUM
)
_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}\[\d{2}-\d{2}\]")


@dataclass
class Position:
    x: float
    y: float  # hauteur
    z: float
    qx: float = 0.0
    qy: float = 0.0
    qz: float = 0.0
    qw: float = 1.0
    filename: str = ""

    def forward_xz(self) -> tuple[float, float]:
        """Direction du regard projetée au sol (vecteur avant Unity = q * (0,0,1))."""
        qx, qy, qz, qw = self.qx, self.qy, self.qz, self.qw
        fx = 2.0 * (qx * qz + qw * qy)
        fz = 1.0 - 2.0 * (qx * qx + qy * qy)
        n = math.hypot(fx, fz)
        if n < 1e-6:
            return (0.0, 1.0)
        return (fx / n, fz / n)


def parse_screenshot_name(filename: str) -> Optional[Position]:
    """Retourne la Position contenue dans le nom d'un screenshot Tarkov, ou None."""
    name = os.path.basename(filename)
    if not name.lower().endswith((".png", ".jpg", ".jpeg", ".bmp")):
        return None
    if not _DATE_RE.match(name):
        return None
    m = _POS_RE.search(name)
    if not m:
        return None
    v = [float(g) for g in m.groups()]
    return Position(v[0], v[1], v[2], v[3], v[4], v[5], v[6], filename=name)


# ---------------------------------------------------------------------------
# 2. Projection (même convention que les données ouvertes de tarkov.dev,
#    fichier maps.json sous licence MIT : transform + coordinateRotation)
# ---------------------------------------------------------------------------
@dataclass
class Projection:
    transform: tuple[float, float, float, float] = (1.0, 0.0, 1.0, 0.0)
    rotation: float = 0.0  # degrés

    def project(self, x: float, z: float) -> tuple[float, float]:
        """Coordonnées du jeu (x, z) -> coordonnées 'carte' (px au zoom 0, y vers le bas)."""
        a = math.radians(self.rotation or 0.0)
        c, s = math.cos(a), math.sin(a)
        rx = x * c - z * s
        ry = x * s + z * c
        sx, mx, sy, my = self.transform
        return (sx * rx + mx, -sy * ry + my)

    def unproject(self, X: float, Y: float) -> tuple[float, float]:
        """Inverse de project : coordonnées carte -> (x, z) du jeu."""
        sx, mx, sy, my = self.transform
        rx = (X - mx) / sx
        ry = -(Y - my) / sy
        a = math.radians(-(self.rotation or 0.0))
        c, s = math.cos(a), math.sin(a)
        return (rx * c - ry * s, rx * s + ry * c)

    def box(self, bounds) -> tuple[float, float, float, float]:
        """Rectangle (x0, y0, x1, y1) couvert par des bornes du jeu [[x,z],[x,z]]."""
        (ax, az), (bx, bz) = bounds[0][:2], bounds[1][:2]
        pts = [self.project(px, pz) for px in (ax, bx) for pz in (az, bz)]
        xs = [p[0] for p in pts]
        ys = [p[1] for p in pts]
        return (min(xs), min(ys), max(xs), max(ys))

    def heading_deg(self, pos: Position) -> float:
        """Angle à l'écran (0 = haut, sens horaire) de la direction du regard."""
        fx, fz = pos.forward_xz()
        x0, y0 = self.project(pos.x, pos.z)
        x1, y1 = self.project(pos.x + fx, pos.z + fz)
        return math.degrees(math.atan2(x1 - x0, -(y1 - y0))) % 360.0


# ---------------------------------------------------------------------------
# 3. Détection de la map
# ---------------------------------------------------------------------------
# Identifiants internes de Tarkov (vus dans application.log : "Location: bigmap")
# vers les clés de maps.json.
NAMEID_TO_KEY = {
    "bigmap": "customs",
    "factory4_day": "factory",
    "factory4_night": "factory",
    "interchange": "interchange",
    "laboratory": "the-lab",
    "lighthouse": "lighthouse",
    "rezervbase": "reserve",
    "shoreline": "shoreline",
    "sandbox": "ground-zero",
    "sandbox_high": "ground-zero",
    "tarkovstreets": "streets-of-tarkov",
    "woods": "woods",
    "labyrinth": "the-labyrinth",
    "terminal": "terminal",
    "icebreaker": "icebreaker",
}

_LOCATION_RE = re.compile(r"Location:\s*([A-Za-z0-9_]+)")
_SCENE_RE = re.compile(r"scene preset path:\s*maps/([A-Za-z0-9_]+)\.bundle", re.I)


def map_key_from_name_id(name_id: str, known_keys: Iterable[str] = ()) -> Optional[str]:
    nid = name_id.strip().lower()
    if nid in NAMEID_TO_KEY:
        return NAMEID_TO_KEY[nid]
    known = list(known_keys)
    for k in known:  # correspondance approximative pour les nouvelles maps
        if nid.replace("_", "") in k.replace("-", "") or k.replace("-", "") in nid.replace("_", ""):
            return k
    return None


def map_from_log_text(text: str, known_keys: Iterable[str] = ()) -> Optional[str]:
    """Dernière map chargée trouvée dans un extrait de application.log."""
    found = None
    known = list(known_keys)
    for line in text.splitlines():
        if "NetworkGameCreate" in line or "Location:" in line:
            m = _LOCATION_RE.search(line)
            if m:
                k = map_key_from_name_id(m.group(1), known)
                if k:
                    found = k
    return found


def find_logs_dirs(extra: Iterable[str] = ()) -> list[str]:
    """Emplacements possibles du dossier Logs de Tarkov (Windows)."""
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
    cands += [r"C:\Battlestate Games\EFT\Logs", r"C:\Battlestate Games\Escape from Tarkov\Logs"]
    seen, out = set(), []
    for c in cands:
        if c not in seen and os.path.isdir(c):
            seen.add(c)
            out.append(c)
    return out


def latest_log_folder(logs_dirs: Iterable[str]) -> Optional[str]:
    """Dossier log_* le plus récent (une session de jeu = un dossier)."""
    best, best_t = None, -1.0
    for d in logs_dirs:
        try:
            for sub in os.scandir(d):
                if sub.is_dir() and sub.name.startswith("log_"):
                    t = sub.stat().st_mtime
                    for f in os.scandir(sub.path):
                        t = max(t, f.stat().st_mtime)
                    if t > best_t:
                        best, best_t = sub.path, t
        except OSError:
            continue
    return best


def latest_application_log(logs_dirs: Iterable[str]) -> Optional[str]:
    folder = latest_log_folder(logs_dirs)
    if not folder:
        return None
    for f in sorted(os.scandir(folder), key=lambda e: e.stat().st_mtime, reverse=True):
        if "application" in f.name and f.name.endswith(".log"):
            return f.path
    return None


_TS_RE = re.compile(r"^(\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2})")
_SHORTID_RE = re.compile(r"shortId:\s*([A-Z0-9]{6})")
GAME_STOPPING = "EFT.NetworkGame`1:GameStopping()"


class RaidState:
    """État du raid déduit des logs du jeu."""
    IDLE, LOADING, MATCHING, STARTING, ACTIVE, ENDED = (
        "aucun", "chargement de la map", "recherche de partie", "démarrage", "en cours", "terminé")

    def __init__(self):
        self.state = self.IDLE
        self.map: Optional[str] = None
        self.raid_id: Optional[str] = None
        self.started_at: Optional[float] = None  # epoch
        self.ended_at: Optional[float] = None
        self.raid_counter = 0  # +1 à chaque nouveau raid (sert à remettre la trace à zéro)

    def elapsed(self, now: Optional[float] = None) -> Optional[float]:
        if self.started_at is None:
            return None
        end = self.ended_at if self.state == self.ENDED and self.ended_at else (now or time.time())
        return max(0.0, end - self.started_at)

    def end(self, ts: Optional[float] = None):
        if self.state in (self.ACTIVE, self.STARTING, self.MATCHING, self.LOADING):
            self.state = self.ENDED
            self.ended_at = ts or time.time()

    def feed(self, line: str, known_keys: Iterable[str] = ()):
        m = _TS_RE.match(line)
        ts = None
        if m:
            try:
                ts = time.mktime(time.strptime(m.group(1), "%Y-%m-%d %H:%M:%S"))
            except (ValueError, OverflowError):
                ts = None
        if "scene preset path:" in line:
            self.state = self.LOADING
        elif "|LocationLoaded" in line:
            self.state = self.MATCHING
        elif "NetworkGameCreate" in line and "Location:" in line:
            lm = _LOCATION_RE.search(line)
            k = map_key_from_name_id(lm.group(1), known_keys) if lm else None
            if k:
                self.map = k
            sm = _SHORTID_RE.search(line)
            rid = sm.group(1) if sm else None
            if rid is None or rid != self.raid_id:
                self.raid_counter += 1
                self.started_at = None
                self.ended_at = None
            self.raid_id = rid
            self.state = self.STARTING
        elif "|GameStarting" in line:
            self.state = self.STARTING
        elif "|GameStarted" in line:
            if self.state != self.ACTIVE:
                self.started_at = ts or time.time()
                self.ended_at = None
            self.state = self.ACTIVE
        elif "matching aborted" in line or "matching cancelled" in line:
            self.state = self.IDLE
        elif "UserMatchOver" in line or GAME_STOPPING in line:
            self.end(ts)


class LogWatcher:
    """Suit les logs du jeu (application, notifications, output) du dernier
    dossier log_* : map chargée et état du raid."""

    KINDS = ("application", "notifications", "output")

    def __init__(self, logs_dirs: list[str], known_keys: Iterable[str]):
        self.logs_dirs = logs_dirs
        self.known = list(known_keys)
        self.folder: Optional[str] = None
        self.offsets: dict[str, int] = {}
        self.raid = RaidState()
        self.current: Optional[str] = None

    def poll(self) -> Optional[str]:
        folder = latest_log_folder(self.logs_dirs)
        if not folder:
            return self.current
        if folder != self.folder:
            self.folder, self.offsets = folder, {}
        try:
            files = [f for f in os.scandir(folder)
                     if f.name.endswith(".log") and any(k in f.name for k in self.KINDS)]
        except OSError:
            return self.current
        for f in sorted(files, key=lambda e: e.name):
            try:
                size = f.stat().st_size
                off = self.offsets.get(f.path, 0)
                if size < off:
                    off = 0
                if size == off:
                    continue
                with open(f.path, "r", encoding="utf-8", errors="replace") as fh:
                    fh.seek(off)
                    chunk = fh.read()
                    self.offsets[f.path] = fh.tell()
            except OSError:
                continue
            for line in chunk.splitlines():
                self.raid.feed(line, self.known)
        if self.raid.map:
            self.current = self.raid.map
        return self.current


# ---------------------------------------------------------------------------
# 4. Données des maps (issues de maps_index.json, produit par setup_maps.py)
# ---------------------------------------------------------------------------
def _in_rect(x: float, z: float, rect) -> bool:
    (ax, az), (bx, bz) = rect[0][:2], rect[1][:2]
    return min(ax, bx) <= x <= max(ax, bx) and min(az, bz) <= z <= max(az, bz)


@dataclass
class MapInfo:
    key: str
    name: str
    projection: Projection
    bounds: list
    base: dict  # {"file":..., "box":[x0,y0,x1,y1]}
    layers: list = field(default_factory=list)  # [{"name","file","box","extents"}]
    author: str = ""

    @staticmethod
    def from_json(d: dict) -> "MapInfo":
        return MapInfo(
            key=d["key"],
            name=d.get("name", d["key"]),
            projection=Projection(tuple(d["transform"]), d.get("rotation") or 0),
            bounds=d["bounds"],
            base=d["base"],
            layers=d.get("layers", []),
            author=d.get("author", ""),
        )

    def contains(self, x: float, z: float, margin: float = 0.0) -> bool:
        (ax, az), (bx, bz) = self.bounds[0][:2], self.bounds[1][:2]
        return (min(ax, bx) - margin <= x <= max(ax, bx) + margin
                and min(az, bz) - margin <= z <= max(az, bz) + margin)

    def layer_for(self, pos: Position) -> Optional[dict]:
        """Étage à afficher selon la hauteur (même logique d'« extents » que tarkov.dev)."""
        for layer in self.layers:
            for ext in layer.get("extents", []) or []:
                lo, hi = ext["height"]
                if not (lo <= pos.y <= hi):
                    continue
                rects = ext.get("bounds")
                if not rects or any(_in_rect(pos.x, pos.z, r) for r in rects):
                    return layer
        return None


def guess_map_by_bounds(maps: Iterable[MapInfo], pos: Position,
                        current: Optional[str] = None) -> Optional[str]:
    """Repli : la seule map dont les bornes contiennent la position (ou la map courante)."""
    hits = [m.key for m in maps if m.contains(pos.x, pos.z)]
    if current and current in hits:
        return current
    if len(hits) == 1:
        return hits[0]
    return None
