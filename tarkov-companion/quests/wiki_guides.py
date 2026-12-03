"""Pictures from the wiki's "Guide" section (escapefromtarkov.fandom.com) for each quest.

Downloaded only once, the first time a quest is opened, then kept in
data/guides/ (works offline afterwards). No personal data is sent:
only the name of the wiki page.
"""
from __future__ import annotations

import html as _html
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

from setup_quests import DATA_DIR

GUIDES_DIR = os.path.join(DATA_DIR, "guides")
IMG_DIR = os.path.join(GUIDES_DIR, "img")
API = "https://escapefromtarkov.fandom.com/api.php"
UA = {"User-Agent": "TarkovCompanion/1.0 (quest guide viewer)"}
IMG_WIDTH = 1280   # width requested from the wiki (enough to zoom, ~150 KB per image)
EXT = {"image/webp": ".webp", "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif"}


# --- Network -------------------------------------------------------------------------
def _get_urllib(url: str, timeout: float) -> tuple[bytes, str]:
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read(), (r.headers.get("Content-Type") or "").split(";")[0].strip()


def _get_powershell(url: str, timeout: float) -> tuple[bytes, str]:
    """Windows fallback (Windows proxy, antivirus, certificates), like setup_quests."""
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
            time.sleep(0.8)   # the wiki sometimes returns a transient 503
    raise OSError(" | ".join(errs))


# --- Page parsing -----------------------------------------------------------------
def page_from_url(wiki_url: str) -> str:
    return urllib.parse.unquote(wiki_url.rstrip("/").rsplit("/wiki/", 1)[-1])


def _attrs(tag: str) -> dict:
    return {k: _html.unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', tag)}


def _sections(page_html: str, name: str) -> str:
    """The HTML between each <h2> heading called `name` and the next <h2> heading.
    A page can have the same heading twice (ids Guide and Guide_2): all are kept."""
    parts = []
    for m in re.finditer(rf'<h2[^>]*>\s*<span class="mw-headline" id="{name}(?:_\d+)?"', page_html):
        start = page_html.find("</h2>", m.end())
        start = start + 5 if start > 0 else m.end()
        end = page_html.find("<h2", start)
        parts.append(page_html[start: end if end > 0 else len(page_html)])
    return "\n".join(parts)


def guide_section(page_html: str) -> str:
    """The "Guide" section(s). On some pages the first "Guide" heading only holds the
    quest items table and the pictures are under a second one.
    If the "Requirements" section has pictures (how to unlock the quest, e.g. Stick to It),
    it comes first under its own subheading."""
    guide = _sections(page_html, "Guide")
    req = _sections(page_html, "Requirements")
    if "mw-file-description" not in req:
        return guide
    return "<h3>How to unlock this quest</h3>" + req + ("<h3>Guide</h3>" + guide if guide.strip() else "")


def parse_guide(section: str) -> dict:
    """Guide section -> {'blocks': [...], 'images': [{'url', 'caption', 'ratio'}]}, in wiki order.
    blocks: ["h", subheading] | ["p", paragraph] | ["img", index in images].
    ratio = height / width (to reserve the image's space before it is downloaded)."""
    images, index = [], {}

    def img_token(m):
        a, img = _attrs(m.group(1)), _attrs(m.group(2) or "")
        url = a.get("href", "")
        if not url.startswith("https://static.wikia.nocookie.net/") or url in index:
            return ""
        index[url] = len(images)
        try:
            ratio = round(int(img["height"]) / int(img["width"]), 4)
        except (KeyError, ValueError, ZeroDivisionError):
            ratio = 0.5625
        images.append({"url": url, "caption": a.get("title", ""), "ratio": ratio})
        return f"\n@@IMG{index[url]}@@\n"

    body = re.sub(r"<table.*?</table>", "", section, flags=re.S)          # quest items table
    body = re.sub(r'<span class="mw-editsection">.*?\]</span>\s*</span>', "", body, flags=re.S)
    body = re.sub(r'(<a\s[^>]*class="mw-file-description[^"]*"[^>]*>)(\s*<img[^>]*>)?', img_token, body)
    body = re.sub(r'<div class="(gallerytext|thumbcaption)">.*?</div>|<figcaption>.*?</figcaption>', "",
                  body, flags=re.S)                                        # captions: already in "title"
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


def _existing(url: str) -> str:
    """File name if this image is already downloaded (shared between quests, or ↻)."""
    for ext in set(EXT.values()):
        name = _file_name(url, next(k for k, v in EXT.items() if v == ext))
        if os.path.exists(os.path.join(IMG_DIR, name)):
            return name
    return ""


def _download_image(url: str) -> str:
    """Downloads an image (scaled-down version, otherwise the original); returns the file name."""
    name = _existing(url)
    if name:
        return name
    try:
        # The wiki sometimes refuses the scaled-down version (503) or takes long to generate it:
        # after 6 s, take the original (almost always instant).
        data, ctype = _get_urllib(_scaled(url), 6)
    except Exception:  # noqa: BLE001
        data, ctype = http_get(url)
    name = _file_name(url, ctype)
    part = os.path.join(IMG_DIR, f"{name}.{threading.get_ident()}.part")
    with open(part, "wb") as f:
        f.write(data)
    os.replace(part, os.path.join(IMG_DIR, name))   # never a half-written image
    return name


# --- Cache ------------------------------------------------------------------------------
FORMAT = 2   # 2: reads every "Guide" section (older empty guides may have missed pictures)


def guide_path(qid: str) -> str:
    return os.path.join(GUIDES_DIR, f"{qid}.json")


def drop_stale_guides():
    """Deletes empty guides saved by older versions, once, so they are downloaded again."""
    mark = os.path.join(GUIDES_DIR, f".format{FORMAT}")
    if not os.path.isdir(GUIDES_DIR) or os.path.exists(mark):
        return
    for name in os.listdir(GUIDES_DIR):
        if not name.endswith(".json"):
            continue
        p = os.path.join(GUIDES_DIR, name)
        try:
            with open(p, encoding="utf-8") as f:
                g = json.load(f)
            if g.get("format", 1) < FORMAT and not g.get("blocks") and not g.get("images"):
                os.remove(p)
        except (OSError, ValueError, AttributeError):
            pass
    try:
        open(mark, "w").close()
    except OSError:
        pass


def is_cached(qid: str) -> bool:
    return os.path.exists(guide_path(qid))


def load_guide(qid: str) -> dict | None:
    try:
        with open(guide_path(qid), encoding="utf-8") as f:
            g = json.load(f)
    except (OSError, ValueError):
        return None
    for im in g.get("images", []):
        im["path"] = os.path.join(IMG_DIR, im["file"]) if im.get("file") else ""
    return g


def fetch_page(wiki_url: str) -> dict:
    """Reads the Guide section from the wiki (text + image list, nothing saved)."""
    page = page_from_url(wiki_url)
    q = urllib.parse.urlencode({"action": "parse", "page": page, "prop": "text", "format": "json",
                                "formatversion": 2, "redirects": 1})
    raw, _ = http_get(f"{API}?{q}")
    try:
        page_html = json.loads(raw)["parse"]["text"]
    except (ValueError, KeyError, TypeError):
        raise OSError("unexpected answer from the wiki: " + raw[:150].decode("utf-8", "replace"))
    return {"page": page, "wiki": wiki_url, **parse_guide(guide_section(page_html))}


def fetch_guide(qid: str, wiki_url: str, on_page=None, on_image=None) -> dict:
    """Downloads the Guide section + its images, saves it and returns it (raises OSError).
    on_page(guide): as soon as the text is read; on_image(n, path): for each image that arrives.
    (Called from download threads.)"""
    g = fetch_page(wiki_url)
    if on_page:
        on_page(json.loads(json.dumps(g)))   # copy
    os.makedirs(IMG_DIR, exist_ok=True)
    with ThreadPoolExecutor(4) as ex:
        futs = {ex.submit(_safe, _download_image, im["url"]): i for i, im in enumerate(g["images"])}
        for fut in as_completed(futs):
            i = futs[fut]
            name, err = fut.result()
            g["images"][i]["file"] = name or ""
            if err:
                g["images"][i]["error"] = err
            elif on_image:
                on_image(i, os.path.join(IMG_DIR, name))
    if g["images"] and all(im.get("error") for im in g["images"]):
        raise OSError("could not download the images: " + g["images"][0]["error"])
    out = {"fetched": time.time(), "format": FORMAT, **g}
    tmp = f"{guide_path(qid)}.{threading.get_ident()}.tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    os.replace(tmp, guide_path(qid))
    return load_guide(qid)


def _safe(fn, *a):
    try:
        return fn(*a), None
    except Exception as e:  # noqa: BLE001
        return None, str(e)[:200]
