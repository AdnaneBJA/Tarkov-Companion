"""Images du « Guide » du wiki (escapefromtarkov.fandom.com) pour chaque quête.

Téléchargées une seule fois, à la première ouverture d'une quête, puis gardées dans
data/guides/ (fonctionne ensuite hors ligne). Aucune donnée personnelle n'est envoyée :
seulement le nom de la page du wiki.
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from setup_quests import DATA_DIR

GUIDES_DIR = os.path.join(DATA_DIR, "guides")
IMG_DIR = os.path.join(GUIDES_DIR, "img")
API = "https://escapefromtarkov.fandom.com/api.php"
UA = {"User-Agent": "TarkovCompanion/1.0 (quest guide viewer)"}
IMG_WIDTH = 1280   # largeur demandée au wiki (assez pour zoomer, ~150 Ko par image)
EXT = {"image/webp": ".webp", "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif"}


# --- Réseau ---------------------------------------------------------------------------
def _get_urllib(url: str, timeout: float) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), (r.headers.get("Content-Type") or "").split(";")[0].strip()


def _get_powershell(url: str, timeout: float) -> tuple[bytes, str]:
    """Repli Windows (proxy, antivirus, certificats de Windows), comme setup_quests."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        dst = os.path.join(d, "out")
        cmd = ("[Net.ServicePointManager]::SecurityProtocol='Tls12'; "
               f"$r = Invoke-WebRequest -UseBasicParsing -Uri '{url}' -OutFile '{dst}' -PassThru "
               f"-UserAgent '{UA['User-Agent']}'; Write-Output $r.Headers['Content-Type']")
        r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", cmd],
                           capture_output=True, text=True, timeout=timeout + 30,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0 or not os.path.exists(dst):
            raise OSError("PowerShell: " + (r.stderr or r.stdout or "failed").strip()[:300])
        with open(dst, "rb") as f:
            return f.read(), (r.stdout or "").strip().split(";")[0]


def http_get(url: str, timeout: float = 20) -> tuple[bytes, str]:
    errs = []
    getters = [_get_urllib, _get_urllib] + ([_get_powershell] if os.name == "nt" else [])
    for i, get in enumerate(getters):
        try:
            return get(url, timeout)
        except urllib.error.HTTPError as e:
            errs.append(f"HTTP {e.code}")
            if e.code == 404:
                break
        except Exception as e:  # noqa: BLE001
            errs.append(str(e)[:200])
        if i == 0:
            time.sleep(0.8)   # le wiki renvoie parfois un 503 passager
    raise OSError(" | ".join(errs))


# --- Lecture de la page -----------------------------------------------------------------
def page_from_url(wiki_url: str) -> str:
    return urllib.parse.unquote(wiki_url.rstrip("/").rsplit("/wiki/", 1)[-1])


def _attrs(tag: str) -> dict:
    return {k: _html.unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', tag)}


def guide_section(page_html: str) -> str:
    """Le HTML entre le titre « Guide » et le titre <h2> suivant."""
    m = re.search(r'<h2[^>]*>\s*<span class="mw-headline" id="Guide"', page_html)
    if not m:
        return ""
    start = page_html.find("</h2>", m.end())
    start = start + 5 if start > 0 else m.end()
    end = page_html.find("<h2", start)
    return page_html[start: end if end > 0 else len(page_html)]


def parse_guide(section: str) -> dict:
    """Section Guide -> {'blocks': [...], 'images': [{'url', 'caption'}]}, dans l'ordre du wiki.
    blocks : ["h", sous-titre] | ["p", paragraphe] | ["img", n° dans images]."""
    images, index = [], {}

    def img_token(m):
        a = _attrs(m.group(0))
        url = a.get("href", "")
        if not url.startswith("https://static.wikia.nocookie.net/") or url in index:
            return ""
        index[url] = len(images)
        images.append({"url": url, "caption": a.get("title", "")})
        return f"\n@@IMG{index[url]}@@\n"

    body = re.sub(r"<table.*?</table>", "", section, flags=re.S)          # tableau des objets de quête
    body = re.sub(r'<span class="mw-editsection">.*?\]</span>\s*</span>', "", body, flags=re.S)
    body = re.sub(r'<a\s[^>]*class="mw-file-description[^"]*"[^>]*>', img_token, body)
    body = re.sub(r'<div class="(gallerytext|thumbcaption)">.*?</div>|<figcaption>.*?</figcaption>', "",
                  body, flags=re.S)                                        # légendes : déjà dans « title »
    body = re.sub(r"<(h3|h4)[^>]*>", "\n@@H@@", body)
    body = re.sub(r"</(p|li|h3|h4|dd|dt|div|ul|ol|figure)>|<br\s*/?>", "\n", body)
    body = _html.unescape(re.sub(r"<[^>]+>", "", body))

    blocks, seen = [], set()
    for line in body.split("\n"):
        line = re.sub(r"\s+", " ", line).strip()
        heading = line.startswith("@@H@@")
        line = line.replace("@@H@@", "")
        for part in re.split(r"(@@IMG\d+@@)", line):
            part = re.sub(r"\s*\[\s*(edit)?\s*\]$", "", part.strip())
            if not part:
                continue
            m = re.fullmatch(r"@@IMG(\d+)@@", part)
            if m:
                blocks.append(["img", int(m.group(1))])
            elif part not in seen:
                seen.add(part)
                blocks.append(["h" if heading else "p", part])
    return {"blocks": blocks, "images": images}


def _scaled(url: str) -> str:
    return url.replace("/revision/latest", f"/revision/latest/scale-to-width-down/{IMG_WIDTH}", 1)


def _file_name(url: str, ctype: str) -> str:
    m = re.search(r"/images/\w/\w+/([^/?]+)", url)
    stem = os.path.splitext(urllib.parse.unquote(m.group(1) if m else str(abs(hash(url)))))[0]
    stem = re.sub(r"[^\w.-]+", "_", stem)[:120]
    return stem + EXT.get(ctype, ".img")


def _download_image(url: str) -> str:
    """Télécharge une image (version réduite, sinon l'originale) ; renvoie le nom du fichier."""
    try:
        data, ctype = _get_urllib(_scaled(url), 15)   # le wiki refuse parfois la version réduite (503)
    except Exception:  # noqa: BLE001
        data, ctype = http_get(url)
    name = _file_name(url, ctype)
    with open(os.path.join(IMG_DIR, name), "wb") as f:
        f.write(data)
    return name


# --- Cache ------------------------------------------------------------------------------
def guide_path(qid: str) -> str:
    return os.path.join(GUIDES_DIR, f"{qid}.json")


def load_guide(qid: str) -> dict | None:
    try:
        with open(guide_path(qid), encoding="utf-8") as f:
            g = json.load(f)
    except (OSError, ValueError):
        return None
    for im in g.get("images", []):
        im["path"] = os.path.join(IMG_DIR, im["file"]) if im.get("file") else ""
    return g


def fetch_guide(qid: str, wiki_url: str) -> dict:
    """Télécharge la section Guide + ses images, l'enregistre et la renvoie (lève OSError)."""
    page = page_from_url(wiki_url)
    q = urllib.parse.urlencode({"action": "parse", "page": page, "prop": "text", "format": "json",
                                "formatversion": 2, "redirects": 1})
    raw, _ = http_get(f"{API}?{q}")
    try:
        data = json.loads(raw)
        page_html = data["parse"]["text"]
    except (ValueError, KeyError, TypeError):
        raise OSError("unexpected answer from the wiki: " + raw[:150].decode("utf-8", "replace"))
    g = parse_guide(guide_section(page_html))
    os.makedirs(IMG_DIR, exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        results = list(ex.map(lambda im: _safe(_download_image, im["url"]), g["images"]))
    for im, (name, err) in zip(g["images"], results):
        im["file"] = name or ""
        if err:
            im["error"] = err
    if g["images"] and all(im.get("error") for im in g["images"]):
        raise OSError("could not download the images: " + g["images"][0]["error"])
    out = {"fetched": time.time(), "page": page, "wiki": wiki_url, **g}
    tmp = guide_path(qid) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, guide_path(qid))
    return load_guide(qid)


def _safe(fn, *a):
    try:
        return fn(*a), None
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:200]
