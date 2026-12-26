"""
Generador del portal editorial público «Maestro del Pixel».
Sincroniza automáticamente las recomendaciones del Steam Curator (45041832) y las reseñas
completas de Steam Community (minguez31), enriquece metadatos/etiquetas vía Steam Store API
y construye HTML estático SEO, JSON-LD (Review), RSS 2.0 y sitemap.xml sin datos privados.
"""

from __future__ import annotations

import concurrent.futures
import datetime
import html
import json
import os
import re
import unicodedata
import urllib.parse
import urllib.request
from email.utils import format_datetime
from pathlib import Path
from typing import Any

CURATOR_SLUG = "45041832-Maestro-del-Pixel-Pixel-Master"
CURATOR_URL = f"https://store.steampowered.com/curator/{CURATOR_SLUG}/"
USER_PROFILE_URL = "https://steamcommunity.com/id/minguez31/"
SITE_BASE = os.environ.get("SITE_BASE_URL", "https://minguez31.github.io/maestrodelpixel").rstrip("/")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
JUEGO_DIR = ROOT_DIR / "juego"
GENERO_DIR = ROOT_DIR / "genero"
CACHE_PATH = DATA_DIR / "games_cache.json"
INDEXNOW_KEY = "a94e7c12d83b4f019e5c6b2d1a8f3e47"
# Reseñas antiguas con juego/texto desparejado en Steam (excluidas de escaparates editoriales hasta su revisión)
MISMATCHED_REVIEW_APPIDS = {"2919870", "2810170", "3012810"}


def clean_html(raw: str) -> str:
    txt = re.sub(r"<br\s*/?>", "\n", raw or "", flags=re.IGNORECASE)
    txt = re.sub(r"<[^>]+>", " ", txt)
    txt = html.unescape(txt)
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in txt.splitlines()]
    return "\n".join(lines).strip()


def esc(s: Any) -> str:
    return html.escape(html.unescape(str(s or "")), quote=True)


def http_get(url: str, timeout: int = 12) -> str:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": UA,
            "Accept-Language": "es-ES,es;q=0.9,en;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode("utf-8", errors="replace")


def fetch_curator_followers() -> int:
    try:
        page = http_get(f"{CURATOR_URL}about/", timeout=10)
        m = re.search(r'class="num_followers"[^>]*>\s*([\d.,]+)', page)
        if m:
            return int(re.sub(r"[^\d]", "", m.group(1)) or "0")
    except Exception:
        pass
    return 103


def fetch_all_curator_items() -> tuple[int, list[dict]]:
    items: list[dict] = []
    seen_ids: set[str] = set()
    total_reported = 0
    for start in range(0, 1200, 50):
        url = (
            f"{CURATOR_URL}ajaxgetfilteredrecommendations/render/"
            f"?query=&start={start}&count=50"
        )
        data = json.loads(http_get(url, timeout=14))
        if data.get("total_count"):
            total_reported = int(data["total_count"])
        raw_html = data.get("results_html") or ""
        if not raw_html.strip():
            break

        cards = raw_html.split('class="recommendation"')[1:]
        if not cards:
            break

        for card in cards:
            m_id = re.search(r'data-ds-appid="(\d+)"', card)
            if not m_id:
                continue
            aid = m_id.group(1)
            if aid in seen_ids:
                continue
            seen_ids.add(aid)

            m_tags = re.search(r'data-ds-tagids="\[([^\]]*)\]"', card)
            tag_ids = [int(x) for x in m_tags.group(1).split(",") if x.strip().isdigit()] if m_tags else []

            m_img = re.search(r'<img[^>]+src="([^"]+)"[^>]*alt="([^"]*)"', card)
            if not m_img:
                m_img = re.search(r'alt="([^"]*)"[^>]*src="([^"]+)"', card)
                img_url = m_img.group(2) if m_img else ""
                title = html.unescape(m_img.group(1)).strip() if m_img else f"AppID {aid}"
            else:
                img_url = m_img.group(1)
                title = html.unescape(m_img.group(2)).strip()

            m_type = re.search(r'<div class="recommendation_type_ctn">(.*?)</div>', card, re.DOTALL)
            type_raw = clean_html(m_type.group(1)) if m_type else "Recomendado"
            if "No recomendado" in type_raw:
                verdict = "No recomendado"
            elif "Informativo" in type_raw:
                verdict = "Informativo"
            else:
                verdict = "Recomendado"

            m_date = re.search(r'class="curator_review_date"[^>]*>(.*?)</span>', card, re.DOTALL)
            date_lbl = clean_html(m_date.group(1)) if m_date else ""

            m_desc = re.search(r'class="recommendation_desc"[^>]*>(.*?)</div>', card, re.DOTALL)
            desc = re.sub(r"\s+", " ", clean_html(m_desc.group(1))) if m_desc else ""

            received_free = "curator_received free" in card
            has_full_link = "recommendation_readmore" in card

            items.append(
                {
                    "appid": aid,
                    "order_idx": len(items),
                    "title": title or f"AppID {aid}",
                    "verdict": verdict,
                    "date_label": date_lbl,
                    "curator_desc": desc,
                    "img_small": img_url,
                    "received_free": received_free,
                    "has_full_link": has_full_link,
                    "tag_ids": tag_ids,
                }
            )

        if len(cards) < 40 or (total_reported and start + 50 >= total_reported):
            break

    return total_reported or len(items), items


def _parse_hours(s: str) -> float:
    raw = (s or "").strip()
    if not raw:
        return 0.0
    if "," in raw and "." in raw:
        if raw.rfind(",") > raw.rfind("."):
            raw = raw.replace(".", "").replace(",", ".")
        else:
            raw = raw.replace(",", "")
    elif "," in raw:
        raw = raw.replace(",", ".")
    elif raw.count(".") > 1:
        parts = raw.rsplit(".", 1)
        raw = parts[0].replace(".", "") + "." + parts[1]
    return float(raw)


def _parse_recommended_page(raw_html: str) -> list[dict]:
    out: list[dict] = []
    boxes = re.split(r'<div[^>]*class="review_box">', raw_html)[1:]
    for box in boxes:
        m_id = re.search(r"recommended/(\d+)", box)
        if not m_id:
            continue
        aid = m_id.group(1)

        hdr_m = re.search(r'<div class="header">(.*?)</div>', box, re.DOTALL)
        hdr = re.sub(r"\s+", " ", clean_html(hdr_m.group(1))) if hdr_m else ""
        hm = re.search(r"(\d+)\s+(?:personas?|persona|people)[^.\d\n]*?(?:útil|helpful)", hdr, re.I)
        fm = re.search(r"(\d+)\s+(?:personas?|persona|people)[^.\d\n]*?(?:divertid|funny)", hdr, re.I)
        helpful = int(hm.group(1)) if hm else 0
        funny = int(fm.group(1)) if fm else 0
        awards = len(re.findall(r'class="review_award\b', box))

        hrs_m = re.search(r"([\d.,]+)\s*h(?:rs)?\s*(?:registradas|on record)", box, re.I)
        hours = _parse_hours(hrs_m.group(1)) if hrs_m else 0.0

        ver_m = re.search(r'<div class="title">\s*<a[^>]*>(.*?)</a>', box, re.DOTALL)
        verdict = clean_html(ver_m.group(1)) if ver_m else "Recomendado"

        post_m = re.search(r'<div class="postedDate"[^>]*>(.*?)</div>', box, re.DOTALL)
        posted = re.sub(r"\s+", " ", clean_html(post_m.group(1))) if post_m else ""
        posted = re.sub(r"^(?:Publicada el|Posted:?)\s*", "", posted, flags=re.I).strip()

        cnt_m = re.search(r'<div class="content[^"]*">(.*?)<div class="postedDate"', box, re.DOTALL)
        if not cnt_m:
            cnt_m = re.search(r'<div class="content[^"]*">(.*?)</div>', box, re.DOTALL)
        body_raw = cnt_m.group(1) if cnt_m else ""
        body_clean = clean_html(body_raw)

        free_flag = "forma gratuita" in box.lower() or "received this product for free" in box.lower()
        out.append(
            {
                "appid": aid,
                "hours": hours,
                "helpful": helpful,
                "funny": funny,
                "awards": awards,
                "verdict": verdict,
                "posted_label": posted,
                "body_text": body_clean,
                "received_free": free_flag,
            }
        )
    return out


def fetch_all_user_reviews() -> dict[str, dict]:
    first = http_get(f"{USER_PROFILE_URL}recommended/?p=1", timeout=12)
    pages = [int(x) for x in re.findall(r"\?p=(\d+)", first)]
    max_p = min(max(pages) if pages else 1, 60)

    by_app: dict[str, dict] = {}
    for entry in _parse_recommended_page(first):
        by_app[entry["appid"]] = entry

    if max_p > 1:
        def _grab(pno: int) -> list[dict]:
            return _parse_recommended_page(http_get(f"{USER_PROFILE_URL}recommended/?p={pno}", timeout=12))

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            for res in ex.map(_grab, range(2, max_p + 1)):
                for entry in res:
                    by_app.setdefault(entry["appid"], entry)
    return by_app


def fetch_spanish_tag_map() -> dict[int, str]:
    try:
        raw = http_get("https://store.steampowered.com/tagdata/populartags/spanish", timeout=10)
        return {int(x["tagid"]): str(x["name"]) for x in json.loads(raw) if x.get("tagid") and x.get("name")}
    except Exception:
        return {}


def load_games_cache() -> dict[str, dict]:
    if CACHE_PATH.exists():
        try:
            raw = json.loads(CACHE_PATH.read_text(encoding="utf-8"))
            for v in raw.values():
                if isinstance(v, dict):
                    if v.get("name"):
                        v["name"] = html.unescape(str(v["name"]))
                    for k in ("developers", "publishers", "tags"):
                        if isinstance(v.get(k), list):
                            v[k] = [html.unescape(str(x)) for x in v[k]]
            return raw
        except Exception:
            pass
    return {}


def save_games_cache(cache: dict[str, dict]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")


def enrich_games_metadata(appids: list[str], cache: dict[str, dict], tag_map: dict[int, str]) -> None:
    missing = [aid for aid in appids if aid.isdigit() and aid not in cache]
    for i in range(0, len(missing), 100):
        chunk = missing[i : i + 100]
        inp = json.dumps(
            {
                "ids": [{"appid": int(x)} for x in chunk],
                "context": {"language": "spanish", "country_code": "ES", "steam_realm": 1},
                "data_request": {"include_basic_info": True, "include_assets": True, "include_release": True, "include_tag_count": 6},
            }
        )
        url = "https://api.steampowered.com/IStoreBrowseService/GetItems/v1/?input_json=" + urllib.parse.quote(inp)
        try:
            resp = json.loads(http_get(url, timeout=12)).get("response", {})
            for it in resp.get("store_items", []):
                aid = str(it.get("appid", ""))
                if not aid:
                    continue
                binfo = it.get("basic_info") or {}
                devs = [html.unescape(d.get("name")) for d in (binfo.get("developers") or []) if d.get("name")]
                pubs = [html.unescape(p.get("name")) for p in (binfo.get("publishers") or []) if p.get("name")]
                assets = it.get("assets") or {}
                fmt_url = assets.get("asset_url_format", "")
                hdr_rel = assets.get("header", "")
                if fmt_url and hdr_rel:
                    header_img = "https://shared.fastly.steamstatic.com/store_item_assets/" + fmt_url.replace("${FILENAME}", hdr_rel)
                else:
                    header_img = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/header.jpg"
                rel = it.get("release") or {}
                ts = int(rel.get("steam_release_date") or 0)
                rel_str = ""
                if ts > 0:
                    rel_str = datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).strftime("%d/%m/%Y")
                tag_names = [tag_map[tid] for tid in (it.get("tagids") or []) if tid in tag_map and tag_map[tid] != "Indie"][:5]
                cache[aid] = {
                    "name": html.unescape(it.get("name") or f"AppID {aid}"),
                    "developers": devs,
                    "publishers": pubs,
                    "header_img": header_img,
                    "release_str": rel_str,
                    "release_ts": ts,
                    "coming_soon": bool(rel.get("is_coming_soon", False)),
                    "tags": tag_names,
                }
        except Exception:
            pass


def _split_into_paragraphs(text: str, max_chars: int = 340) -> list[str]:
    """Divide texto continuo en párrafos respirables sin romper frases."""
    raw_blocks = [re.sub(r"\s+", " ", b).strip() for b in re.split(r"\n+", (text or "").strip()) if b.strip()]
    out: list[str] = []
    for block in raw_blocks:
        if len(block) <= max_chars:
            out.append(block)
            continue
        sentences = re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¡¿\"«])", block)
        if len(sentences) <= 1:
            out.append(block)
            continue
        buf: list[str] = []
        buf_len = 0
        for s in sentences:
            if buf and (buf_len + len(s) > max_chars or len(buf) >= 3):
                out.append(" ".join(buf))
                buf = [s]
                buf_len = len(s)
            else:
                buf.append(s)
                buf_len += len(s) + 1
        if buf:
            out.append(" ".join(buf))
    return out


def parse_review_sections(body_text: str) -> dict[str, Any]:
    """Divide cualquier época de reseña en secciones homogéneas y limpias."""
    txt = (body_text or "").strip()
    # Retirar despedidas, postdatas promocionales y URLs finales repetitivas
    for tail_pat in (
        r"\n*¡?Gracias por leer!.*$",
        r"\n*(?:PS|P\.D\.|PD)\s*:?\s*(?:Primero que nada|Muchas gracias).*$",
        r"\n*Si te ha gustado mi opini[oó]n,?\s*no olvides visitar.*$",
        r"\n*https?://store\.steampowered\.com/curator/\S+.*$",
    ):
        txt = re.sub(tail_pat, "", txt, flags=re.DOTALL | re.IGNORECASE).strip()

    headers = [
        ("experience", r"La Experiencia\s*:"),
        ("best", r"Lo mejor\s*:"),
        ("consider", r"Puntos a tener en cuenta\s*:"),
        ("conclusion", r"Conclusi[oó]n\s*:"),
        ("rating", r"Valoraci[oó]n\s*:"),
    ]
    found: list[tuple[int, int, str]] = []
    for key, pat in headers:
        m = re.search(pat, txt, flags=re.IGNORECASE)
        if m:
            found.append((m.start(), m.end(), key))
    found.sort(key=lambda x: x[0])

    sections: dict[str, Any] = {
        "intro": "",
        "experience": "",
        "best": [],
        "consider": [],
        "conclusion": "",
        "ratings": [],
        "avg_stars": None,
        "language_note": "",
        "raw_paragraphs": [],
    }

    if not found:
        paras = _split_into_paragraphs(txt)
        sections["intro"] = paras[0] if paras else txt
        sections["raw_paragraphs"] = paras[1:] if len(paras) > 1 else []
        return sections

    lead_txt = txt[: found[0][0]].strip()
    sections["intro"] = lead_txt
    for idx, (_, end_pos, key) in enumerate(found):
        next_start = found[idx + 1][0] if idx + 1 < len(found) else len(txt)
        chunk = txt[end_pos:next_start].strip()
        if key in ("experience", "conclusion"):
            sections[key] = chunk
        elif key in ("best", "consider"):
            lines = [re.sub(r"^[•*\-–—]\s*", "", l).strip() for l in chunk.splitlines() if l.strip()]
            sections[key] = lines
        elif key == "rating":
            ratings = []
            star_vals: list[int] = []
            for l in chunk.splitlines():
                line = l.strip()
                if not line:
                    continue
                if re.match(r"^(?:aspecto\s+puntuaci[oó]n|aspecto|puntuaci[oó]n|saludos|maestro del pixel)$", line, re.I):
                    continue
                lang_m = re.match(r"^(?:🗣️\s*)?Idioma\s*:\s*(.+)$", line, re.I)
                if lang_m:
                    if not sections["language_note"]:
                        sections["language_note"] = lang_m.group(1).strip()
                    continue
                sm = re.search(r"([★☆]{3,5})", line)
                if sm:
                    stars_str = sm.group(1)
                    filled = stars_str.count("★")
                    star_vals.append(filled)
                    before = line[: sm.start()].rstrip(" :|-")
                    after = line[sm.end() :].strip()
                    note_m = re.match(r"^\((.*)\)$", after)
                    note = note_m.group(1) if note_m else after
                    ratings.append({"label": before, "stars": filled, "stars_str": stars_str, "note": note})
            sections["ratings"] = ratings
            if star_vals:
                sections["avg_stars"] = round(sum(star_vals) / len(star_vals), 1)

    # Si no tenía cabecera "La Experiencia:" pero el bloque inicial es largo (reseñas intermedias),
    # dividirlo en introducción + párrafos de Análisis para que mantenga el mismo diseño uniforme
    if not sections["experience"] and not sections["raw_paragraphs"] and lead_txt:
        lead_paras = _split_into_paragraphs(lead_txt)
        if len(lead_paras) > 1:
            sections["intro"] = lead_paras[0]
            sections["raw_paragraphs"] = lead_paras[1:]

    return sections


def _parse_es_date_to_iso(lbl: str) -> str:
    s = (lbl or "").strip().lower()
    months = {
        "enero": 1, "ene": 1, "febrero": 2, "feb": 2, "marzo": 3, "mar": 3,
        "abril": 4, "abr": 4, "mayo": 5, "may": 5, "junio": 6, "jun": 6,
        "julio": 7, "jul": 7, "agosto": 8, "ago": 8, "septiembre": 9, "sep": 9,
        "octubre": 10, "oct": 10, "noviembre": 11, "nov": 11, "diciembre": 12, "dic": 12,
    }
    m = re.search(r"(\d{1,2})\s+(?:de\s+)?([a-záéíóú]+)(?:\s+(?:de\s+)?(\d{4}))?", s)
    now_y = datetime.datetime.now(datetime.timezone.utc).year
    if m and m.group(2) in months:
        d = int(m.group(1))
        mo = months[m.group(2)]
        y = int(m.group(3)) if m.group(3) else now_y
        try:
            return datetime.date(y, mo, d).isoformat()
        except Exception:
            pass
    return datetime.date.today().isoformat()


def get_google_verification() -> str:
    env_tok = os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip()
    if env_tok:
        return env_tok
    vf = ROOT_DIR / "google_verification.txt"
    if vf.exists():
        return vf.read_text(encoding="utf-8").strip()
    return ""


def render_security_meta() -> str:
    csp = (
        "default-src 'self'; "
        "script-src 'self'; "
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com; "
        "font-src 'self' https://fonts.gstatic.com; "
        "img-src 'self' https://shared.fastly.steamstatic.com https://avatars.fastly.steamstatic.com data:; "
        "connect-src 'self' https://formsubmit.co; "
        "base-uri 'self'; "
        "form-action 'self' https://formsubmit.co; "
        "object-src 'none'; "
        "upgrade-insecure-requests;"
    )
    return (
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">\n'
        f'<meta name="referrer" content="strict-origin-when-cross-origin">'
    )


def render_favicon_links(prefix: str = "") -> str:
    gsc = get_google_verification()
    gsc_meta = f'\n<meta name="google-site-verification" content="{esc(gsc)}">' if (gsc and prefix == "") else ""
    return (
        f'{render_security_meta()}\n'
        f'<link rel="icon" type="image/x-icon" href="{prefix}assets/favicon.ico">\n'
        f'<link rel="icon" type="image/png" sizes="32x32" href="{prefix}assets/favicon-32x32.png">\n'
        f'<link rel="apple-touch-icon" sizes="180x180" href="{prefix}assets/apple-touch-icon.png">\n'
        f'<link rel="manifest" href="{prefix}site.webmanifest">\n'
        f'<meta name="theme-color" content="#080b11">{gsc_meta}'
    )


def render_nav(active: str = "home", prefix: str = "") -> str:
    return f"""
<header class="site-header">
  <div class="container nav-inner">
    <a class="brand" href="{prefix}index.html">
      <img src="{prefix}assets/logo-nav.png" width="36" height="36" alt="Maestro del Pixel">
      <span>
        <span class="brand-title">Maestro del Pixel</span>
        <span class="brand-sub">Análisis Indie &amp; PC en Español</span>
      </span>
    </a>
    <nav class="nav-links">
      <a class="nav-link {'active' if active == 'home' else ''}" href="{prefix}index.html">Inicio</a>
      <a class="nav-link {'active' if active == 'imprescindibles' else ''}" href="{prefix}imprescindibles.html">Imprescindibles</a>
      <a class="nav-link" href="{prefix}index.html#catalogo">Análisis</a>
      <a class="nav-link" href="{prefix}index.html#top-comunidad">Top Comunidad</a>
      <a class="nav-link {'active' if active == 'estudios' else ''}" href="{prefix}estudios.html">Para Estudios</a>
      <a class="btn btn-primary btn-sm" href="{CURATOR_URL}" target="_blank" rel="noopener">Steam Curator &#8599;</a>
    </nav>
  </div>
</header>
"""


def render_footer(prefix: str = "") -> str:
    year = datetime.datetime.now(datetime.timezone.utc).year
    return f"""
<footer class="site-footer">
  <div class="container footer-flex">
    <div>
      <strong style="color:#fff;">Maestro del Pixel</strong> · Revista digital independiente de análisis en Steam ({year}).<br>
      Contacto editorial y envío de copias: <a href="mailto:maestrodelpixel@gmail.com">maestrodelpixel@gmail.com</a>
    </div>
    <div style="display:flex;gap:14px;flex-wrap:wrap;">
      <a href="{prefix}index.html">Portada</a>
      <a href="{prefix}estudios.html">Para Desarrolladores</a>
      <a href="{prefix}rss.xml">Feed RSS</a>
      <a href="{CURATOR_URL}" target="_blank" rel="noopener">Steam Curator</a>
      <a id="backToTopLink" href="#">&#8593; Subir</a>
    </div>
  </div>
</footer>
"""


def slugify_genre(name: str) -> str:
    norm = unicodedata.normalize("NFKD", str(name or "")).encode("ascii", "ignore").decode("ascii")
    slug = re.sub(r"[^a-z0-9]+", "-", norm.lower()).strip("-")
    return slug or "indie"


def build_genre_collections(games: list[dict], min_count: int = 6) -> list[dict]:
    """Agrupa títulos por género editorial para páginas SEO estáticas /genero/{slug}.html."""
    buckets: dict[str, dict] = {}
    for g in games:
        for t in g.get("tags") or []:
            slug = slugify_genre(t)
            if not slug:
                continue
            b = buckets.setdefault(slug, {"name": t, "slug": slug, "games": []})
            b["games"].append(g)
    cols = []
    for b in buckets.values():
        if len(b["games"]) >= min_count:
            b["games"].sort(key=_editorial_rank, reverse=True)
            cols.append(b)
    cols.sort(key=lambda c: (-len(c["games"]), c["name"]))
    return cols


def render_card_html(g: dict, prefix: str = "") -> str:
    aid = g["appid"]
    verdict = g.get("verdict") or "Recomendado"
    v_cls = "verdict-norec" if "No " in verdict else ("verdict-info" if "Inform" in verdict else "verdict-rec")
    avg_stars = g["sections"].get("avg_stars")
    score_badge = f'<span class="card-score">★ {avg_stars:.1f}</span>' if avg_stars else ""
    dev_str = (g.get("developers") or ["Estudio Indie"])[0]
    tags_html = "".join(f'<span class="tag-pill">{esc(t)}</span>' for t in (g.get("tags") or [])[:3])
    mini_stat = (
        f"👍 {g['helpful']} útiles"
        if g.get("helpful", 0) > 0
        else (f"🗓️ {esc(g['release_year'])}" if g.get("release_year") else ("Análisis completo" if g.get("has_full_review") else "Ficha Steam"))
    )
    fallback = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/header.jpg"
    cta = "Leer análisis &rarr;" if g.get("has_full_review") else "Ver ficha &rarr;"
    return (
        f'<article class="card">'
        f'<div class="card-media"><a href="{prefix}juego/{aid}.html"><img src="{esc(g["header_img"])}" data-fallback="{esc(fallback)}" alt="{esc(g["title"])}" loading="lazy"></a>'
        f'<span class="card-verdict {v_cls}">{esc(verdict)}</span>{score_badge}</div>'
        f'<div class="card-body">'
        f'<h3 class="card-title"><a href="{prefix}juego/{aid}.html">{esc(g["title"])}</a></h3>'
        f'<div class="card-sub"><span>🏢 {esc(dev_str)}</span></div>'
        f'<p class="card-desc">{esc((g["sections"].get("intro") or g.get("curator_desc") or "")[:175])}</p>'
        f'<div class="tags-row">{tags_html}</div>'
        f'<div class="card-foot"><span class="stat-mini">{mini_stat}</span><a href="{prefix}juego/{aid}.html">{cta}</a></div>'
        f'</div></article>'
    )


def _is_editorial_pick(game: dict) -> bool:
    if str(game.get("appid") or "") in MISMATCHED_REVIEW_APPIDS:
        return False
    if not game.get("has_full_review"):
        return False
    if "No " in (game.get("verdict") or ""):
        return False
    stars = game.get("sections", {}).get("avg_stars")
    return stars is None or float(stars) >= 3.8


def _editorial_rank(game: dict) -> float:
    stars = float(game.get("sections", {}).get("avg_stars") or 3.6)
    score = 0.0
    if game.get("has_full_review"):
        score += 100.0
    verdict = game.get("verdict") or ""
    if "No " in verdict:
        score -= 90.0
    elif "Recomendado" in verdict:
        score += 40.0
    score += stars * 14.0
    if stars >= 4.0:
        score += 18.0
    score += int(game.get("helpful") or 0) * 6.0 + int(game.get("awards") or 0) * 10.0
    score -= float(game.get("order_idx") or 0) * 0.06
    return round(score, 2)


def find_related_games(game: dict, all_games: list[dict], limit: int = 3) -> list[dict]:
    aid = game["appid"]
    g_tags = set(game.get("tags") or [])
    scored: list[tuple[int, float, dict]] = []
    for cand in all_games:
        if cand["appid"] == aid or str(cand["appid"]) in MISMATCHED_REVIEW_APPIDS or not cand.get("has_full_review") or "No " in (cand.get("verdict") or ""):
            continue
        overlap = len(g_tags & set(cand.get("tags") or []))
        if overlap == 0 and g_tags:
            continue
        scored.append((overlap, _editorial_rank(cand), cand))
    scored.sort(key=lambda x: (-x[0], -x[1]))
    out = [x[2] for x in scored[:limit]]
    if len(out) < limit:
        seen = {aid} | {x["appid"] for x in out}
        for cand in sorted(all_games, key=_editorial_rank, reverse=True):
            if cand["appid"] not in seen and cand.get("has_full_review") and "No " not in (cand.get("verdict") or ""):
                out.append(cand)
                seen.add(cand["appid"])
                if len(out) >= limit:
                    break
    return out


def render_article_page(
    game: dict,
    prev_g: dict | None,
    next_g: dict | None,
    related: list[dict] | None = None,
    genre_slugs: dict[str, str] | None = None,
) -> str:
    aid = game["appid"]
    title = game["title"]
    sec = game["sections"]
    devs = ", ".join(game.get("developers") or []) or "Estudio independiente"
    g_map = genre_slugs or {}
    tag_links = []
    for t in game.get("tags", [])[:6]:
        if t in g_map:
            tag_links.append(f'<a class="tag-pill" href="../genero/{esc(g_map[t])}.html">{esc(t)}</a>')
        else:
            tag_links.append(f'<a class="tag-pill" href="../index.html?tag={urllib.parse.quote(t)}#catalogo">{esc(t)}</a>')
    tags_html = "".join(tag_links)
    verdict = game.get("verdict", "Recomendado")
    verdict_cls = "verdict-rec" if "Recomendado" in verdict else ("verdict-norec" if "No " in verdict else "verdict-info")

    score_html = ""
    if sec.get("avg_stars"):
        score_html = f"""
        <div class="score-box">
          <span class="score-big">{sec['avg_stars']:.1f}/5</span>
          <span style="font-size:12px;color:#fde68a;font-weight:600;">Valoración media<br>Maestro del Pixel</span>
        </div>"""

    # Cuerpo estructurado y homogéneo para todas las épocas de reseñas
    body_blocks = []
    if sec.get("intro"):
        intro_paras = "".join(
            f'<p style="font-size:16px;color:#f8fafc;">{esc(p)}</p>'
            for p in _split_into_paragraphs(sec["intro"])
        )
        body_blocks.append(f'<section class="article-section">{intro_paras}</section>')
    if sec.get("experience"):
        exp_paras = "".join(f"<p>{esc(p)}</p>" for p in _split_into_paragraphs(sec["experience"]))
        body_blocks.append(f'<section class="article-section"><h2>🎮 La Experiencia</h2>{exp_paras}</section>')
    if sec.get("raw_paragraphs"):
        paras_html = "".join(f"<p>{esc(p)}</p>" for p in sec["raw_paragraphs"])
        body_blocks.append(f'<section class="article-section"><h2>🎮 Análisis en detalle</h2>{paras_html}</section>')

    if sec.get("best") or sec.get("consider"):
        best_li = "".join(f"<li>{esc(x)}</li>" for x in sec.get("best", []))
        cons_li = "".join(f"<li>{esc(x)}</li>" for x in sec.get("consider", []))
        body_blocks.append(
            f'<div class="pros-cons-grid">'
            f'<section class="box-pros"><h2>✅ Lo mejor</h2><ul class="bullet-list">{best_li or "<li>Propuesta cuidada dentro de su género.</li>"}</ul></section>'
            f'<section class="box-cons"><h2>🧭 Puntos a tener en cuenta</h2><ul class="bullet-list">{cons_li or "<li>Experiencia enfocada en su propuesta principal.</li>"}</ul></section>'
            f"</div>"
        )

    if sec.get("conclusion"):
        conc_paras = "".join(f"<p>{esc(p)}</p>" for p in _split_into_paragraphs(sec["conclusion"]))
        body_blocks.append(f'<section class="article-section"><h2>🏁 Conclusión</h2>{conc_paras}</section>')

    if sec.get("ratings"):
        bars = []
        for rt in sec["ratings"]:
            pct = max(0, min(100, rt["stars"] * 20))
            bars.append(
                f'<div class="rating-row">'
                f'<div class="rating-top"><span class="rating-lbl">{esc(rt["label"])}</span>'
                f'<span class="rating-stars">{esc(rt["stars_str"])}</span></div>'
                + (f'<div class="rating-track"><div class="rating-fill" style="width:{pct}%;"></div></div>' if rt.get("stars_str") else "")
                + (f'<div class="rating-note">{esc(rt["note"])}</div>' if rt["note"] else "")
                + "</div>"
            )
        body_blocks.append(f'<section class="article-section"><h2>📊 Desglose de Valoración</h2><div class="rating-bars">{"".join(bars)}</div></section>')

    if not body_blocks and game.get("curator_desc"):
        body_blocks.append(f'<section class="article-section"><h2>🎯 Impresión en Steam Curator</h2><p>{esc(game["curator_desc"])}</p></section>')

    disclosure_html = ""
    if game.get("received_free"):
        disclosure_html = '<span class="meta-pill" style="border-color:rgba(56,189,248,0.4);color:#7dd3fc;">🎁 Copia facilitada por el estudio para análisis</span>'

    release_year = str(game.get("release_year") or "").strip()
    release_pill = f'<span class="meta-pill">🗓️ Lanzamiento {esc(release_year)}</span>' if release_year.isdigit() else ""
    helpful_pill = f'<span class="meta-pill">👍 {game["helpful"]} útiles</span>' if game.get("helpful", 0) > 0 else ""
    lang_pill = f'<span class="meta-pill">🗣️ {esc(sec["language_note"])}</span>' if sec.get("language_note") else ""

    prev_link = f'<a class="btn btn-ghost btn-sm" href="{prev_g["appid"]}.html">&larr; {esc(prev_g["title"][:32])}</a>' if prev_g else "<span></span>"
    next_link = f'<a class="btn btn-ghost btn-sm" href="{next_g["appid"]}.html">{esc(next_g["title"][:32])} &rarr;</a>' if next_g else "<span></span>"

    ld_obj: dict[str, Any] = {
        "@context": "https://schema.org",
        "@type": "Review",
        "name": f"Análisis de {title}",
        "author": {"@type": "Person", "name": "Samuel Mínguez"},
        "publisher": {"@type": "Organization", "name": "Maestro del Pixel"},
        "reviewBody": (sec.get("intro") or game.get("curator_desc") or "")[:450],
        "itemReviewed": {"@type": "VideoGame", "name": title, "applicationCategory": "Game", "operatingSystem": "PC"},
    }
    if sec.get("avg_stars"):
        ld_obj["reviewRating"] = {"@type": "Rating", "ratingValue": str(sec["avg_stars"]), "bestRating": "5", "worstRating": "1"}
    canonical = f"{SITE_BASE}/juego/{aid}.html"
    bc_ld = {
        "@context": "https://schema.org",
        "@type": "BreadcrumbList",
        "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": "Portada", "item": f"{SITE_BASE}/"},
            {"@type": "ListItem", "position": 2, "name": "Análisis", "item": f"{SITE_BASE}/#catalogo"},
            {"@type": "ListItem", "position": 3, "name": title, "item": canonical},
        ],
    }
    json_ld = json.dumps([ld_obj, bc_ld], ensure_ascii=False)
    og_desc = esc((sec.get("intro") or game.get("curator_desc") or f"Análisis en español de {title}")[:160])

    related_html = ""
    if related:
        rel_cards = []
        for rg in related[:3]:
            r_stars = rg["sections"].get("avg_stars")
            r_badge = f'<span class="card-score">★ {r_stars:.1f}</span>' if r_stars else ""
            r_dev = (rg.get("developers") or ["Estudio Indie"])[0]
            r_fb = f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{rg['appid']}/header.jpg"
            rel_cards.append(
                f'<div class="card">'
                f'<div class="card-media"><a href="{rg["appid"]}.html"><img src="{esc(rg["header_img"])}" data-fallback="{esc(r_fb)}" alt="{esc(rg["title"])}" loading="lazy"></a>{r_badge}</div>'
                f'<div class="card-body"><h3 class="card-title"><a href="{rg["appid"]}.html">{esc(rg["title"])}</a></h3>'
                f'<div class="card-sub"><span>🏢 {esc(r_dev)}</span></div>'
                f'<div class="card-foot"><span class="stat-mini">{esc(rg.get("tags", ["Indie"])[0] if rg.get("tags") else "Indie")}</span><a href="{rg["appid"]}.html">Leer análisis &rarr;</a></div>'
                f'</div></div>'
            )
        related_html = f'<section class="related-wrap"><h2 class="related-title">🎮 Otros análisis recomendados similares</h2><div class="related-grid">{"".join(rel_cards)}</div></section>'

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{esc(title)} — Análisis y Reseña · Maestro del Pixel</title>
<meta name="description" content="{og_desc}">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{canonical}">
<meta property="og:site_name" content="Maestro del Pixel">
<meta property="og:type" content="article">
<meta property="og:title" content="{esc(title)} — Análisis en Maestro del Pixel">
<meta property="og:description" content="{og_desc}">
<meta property="og:image" content="{esc(game['header_img'])}">
<meta property="og:url" content="{canonical}">
<meta name="twitter:card" content="summary_large_image">
{render_favicon_links(prefix="../")}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../assets/style.css">
<script type="application/ld+json">{json_ld}</script>
</head>
<body>
{render_nav(active="home", prefix="../")}
<main class="container article-shell">
  <div class="breadcrumb">
    <a href="../index.html">Portada</a> <span>/</span>
    <a href="../index.html#catalogo">Análisis</a> <span>/</span>
    <span>{esc(title)}</span>
  </div>

  <article>
    <div class="article-hero">
      <div class="article-hero-grid">
        <div class="article-cover">
          <img src="{esc(game['header_img'])}" data-fallback="https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/header.jpg" alt="{esc(title)}">
        </div>
        <div class="article-head-info">
          <div>
            <div class="meta-pills" style="margin-bottom:10px;">
              <span class="meta-pill {verdict_cls}">{esc(verdict)}</span>
              {release_pill}
              {helpful_pill}
              {lang_pill}
            </div>
            <h1>{esc(title)}</h1>
            <p style="font-size:13px;color:var(--muted);margin-top:6px;">Estudio: <strong style="color:#e2e8f0;">{esc(devs)}</strong></p>
          </div>
          {score_html}
          <div class="tags-row">{tags_html}</div>
          <div style="display:flex;gap:8px;flex-wrap:wrap;align-items:center;">
            <a class="btn btn-primary btn-sm" href="https://store.steampowered.com/app/{aid}/" target="_blank" rel="noopener">Ver en Steam &#8599;</a>
            <a class="btn btn-ghost btn-sm" href="https://steamcommunity.com/id/minguez31/recommended/{aid}/" target="_blank" rel="noopener">Reseña original en Steam &#8599;</a>
            <button type="button" class="btn btn-ghost btn-sm" id="copyReviewUrlBtn" data-url="{canonical}">🔗 Copiar enlace</button>
          </div>
          {f'<div style="margin-top:2px;">{disclosure_html}</div>' if disclosure_html else ''}
        </div>
      </div>
    </div>

    {''.join(body_blocks)}
  </article>

  {related_html}

  <div style="display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-top:26px;padding-top:18px;border-top:1px solid var(--border);">
    {prev_link}
    <a class="btn btn-amber btn-sm" href="../estudios.html">¿Eres desarrollador? Envía tu juego</a>
    {next_link}
  </div>
</main>
{render_footer(prefix="../")}
<script src="../assets/site.js" defer></script>
</body>
</html>"""


def render_estudios_page(stats: dict) -> str:
    estudios_ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "ContactPage",
            "name": "Para Desarrolladores y Publishers — Maestro del Pixel",
            "url": f"{SITE_BASE}/estudios.html",
            "description": "Envía tu videojuego independiente para análisis en español vía formulario web directo, email editorial o Steam Curator Connect.",
            "publisher": {"@type": "Organization", "name": "Maestro del Pixel", "email": "maestrodelpixel@gmail.com"},
        },
        ensure_ascii=False,
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Para Desarrolladores y Publishers — Maestro del Pixel</title>
<meta name="description" content="Envía tu juego independiente para análisis en español en Maestro del Pixel por formulario directo, email o Steam Curator Connect (ID 45041832).">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{SITE_BASE}/estudios.html">
<meta property="og:site_name" content="Maestro del Pixel">
<meta property="og:type" content="website">
<meta property="og:title" content="Envía tu juego — Maestro del Pixel (Para Estudios y Publishers)">
<meta property="og:description" content="Solicita cobertura en español con análisis detallados, opinión honesta y publicación permanente vía web o Steam Curator Connect.">
<meta property="og:image" content="{SITE_BASE}/assets/logo.png">
<meta property="og:url" content="{SITE_BASE}/estudios.html">
<meta name="twitter:card" content="summary_large_image">
{render_favicon_links(prefix="")}
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/style.css">
<script type="application/ld+json">{estudios_ld}</script>
</head>
<body>
{render_nav(active="estudios", prefix="")}
<main class="container" style="padding-top:34px;padding-bottom:40px;">
  <div class="hero-main" style="margin-bottom:26px;">
    <span class="hero-kicker">COLABORACIÓN CON ESTUDIOS Y PUBLISHERS</span>
    <h1>Lleva tu juego a la comunidad <span>hispanohablante de Steam</span></h1>
    <p class="lead">
      En <strong>Maestro del Pixel</strong> publicamos análisis honestos, detallados y en español de España de videojuegos independientes para PC/Steam.
      Sumamos <strong>{stats['total_curator']}+ juegos analizados en Curator</strong>, <strong>{stats['total_full']}+ reseñas completas</strong> y más de <strong>116.000 visualizaciones influenciadas</strong> en Steam.
    </p>
    <div style="display:flex;gap:10px;flex-wrap:wrap;">
      <a class="btn btn-amber" href="#enviar-copia">Enviar copia o clave ahora</a>
      <a class="btn btn-ghost" href="{CURATOR_URL}" target="_blank" rel="noopener">Abrir Steam Curator (45041832) &#8599;</a>
    </div>
  </div>

  <div class="info-grid">
    <div class="info-card">
      <h3>1. Vía recomendada: Steam Curator Connect</h3>
      <p style="margin-bottom:8px;">Es la vía oficial y más segura dentro de Steamworks (sin claves alfanuméricas que puedan filtrarse):</p>
      <ul class="bullet-list">
        <li>Entra en tu panel de Steamworks &rarr; <strong>Curator Connect</strong>.</li>
        <li>Busca <strong>Maestro del Pixel</strong> (Curator ID <code>45041832</code>).</li>
        <li>Envía la copia directamente a nuestra página para entrar en cola de análisis.</li>
      </ul>
    </div>
    <div class="info-card">
      <h3>2. Código editorial y transparencia</h3>
      <ul class="bullet-list">
        <li>Analizamos cada título en profundidad en PC antes de publicar nuestro veredicto editorial.</li>
        <li>Indicamos siempre con total transparencia cuando una copia procede del estudio.</li>
        <li>Si un título está en Acceso Anticipado o «Próximamente», adaptamos la crítica de forma constructiva.</li>
      </ul>
    </div>
    <div class="info-card">
      <h3>3. Alcance real verificado</h3>
      <ul class="bullet-list">
        <li><strong>{stats['total_curator']}+</strong> recomendaciones activas en Steam Curator.</li>
        <li><strong>{stats['followers']}+</strong> seguidores directos y <strong>116K+</strong> impresiones en tienda.</li>
        <li><strong>{stats['total_helpful']}+</strong> votos de utilidad y premios de la comunidad en Steam.</li>
      </ul>
    </div>
  </div>

  <div id="enviar-copia" class="contact-layout">
    <section class="article-section" style="margin-bottom:0;">
      <h2>✉️ Enviar juego / clave online</h2>
      <p style="font-size:13.5px;color:var(--muted);margin-bottom:16px;">
        Rellena el formulario y envíanos directamente tu clave de Steam, enlace a PressKit o solicitud de contacto sin salir de esta página.
      </p>
      <form id="devSubmissionForm">
        <input type="text" name="_honey" tabindex="-1" autocomplete="off" style="display:none;">
        <input type="hidden" name="_template" value="table">
        <div class="form-grid">
          <div class="form-field">
            <label for="devGame">Nombre del juego *</label>
            <input id="devGame" name="juego" type="text" maxlength="120" required placeholder="Ej. Los Cuentos de Frox">
          </div>
          <div class="form-field">
            <label for="devEmail">Tu correo de contacto *</label>
            <input id="devEmail" name="_replyto" type="email" maxlength="140" required placeholder="press@tuestudio.com">
          </div>
          <div class="form-field">
            <label for="devStudio">Estudio / Publisher *</label>
            <input id="devStudio" name="estudio" type="text" maxlength="120" required placeholder="Nombre de tu estudio o agencia">
          </div>
          <div class="form-field">
            <label for="devAppId">Enlace o AppID en Steam</label>
            <input id="devAppId" name="steam_url" type="text" maxlength="220" placeholder="https://store.steampowered.com/app/...">
          </div>
        </div>
        <div class="form-field" style="margin-bottom:12px;">
          <label for="devMode">Modalidad de envío</label>
          <select id="devMode" name="modalidad">
            <option value="Steam Key incluida en el mensaje">Incluyo Steam Key aquí abajo</option>
            <option value="Steam Curator Connect (ID 45041832)">Ya enviado / Enviaré por Steam Curator Connect (ID 45041832)</option>
            <option value="Solicitar clave / contacto previo">Prefiero respuesta primero antes de mandar clave</option>
          </select>
        </div>
        <div class="form-field" style="margin-bottom:14px;">
          <label for="devMsg">Steam Key, PressKit y detalles *</label>
          <textarea id="devMsg" name="mensaje" rows="4" maxlength="3000" required placeholder="Pega aquí tu clave (opcional), fecha de lanzamiento, disponibilidad en español, presskit o notas..."></textarea>
        </div>
        <div style="display:flex;gap:10px;flex-wrap:wrap;align-items:center;">
          <button id="submitBtn" type="submit" class="btn btn-primary">✉️ Enviar propuesta ahora</button>
          <span style="font-size:12px;color:var(--muted);">Respuesta habitual por email y publicación en portada + Steam Curator.</span>
        </div>
        <div id="formAlert" class="form-alert" role="status" aria-live="polite"></div>
      </form>
    </section>

    <aside class="direct-contact-card">
      <div>
        <span class="hero-kicker" style="margin-bottom:8px;">CORREO EDITORIAL DIRECTO</span>
        <h3>¿Prefieres escribir desde tu correo?</h3>
        <p style="font-size:13.5px;color:#cbd5e1;margin-top:6px;">
          Si prefieres usar Gmail, Outlook o adjuntar un dossier PDF / notas de prensa, puedes escribirnos directamente a nuestra dirección editorial:
        </p>
      </div>
      <div class="copy-email-box">
        <code id="editorialEmail">maestrodelpixel@gmail.com</code>
        <button type="button" id="copyEmailBtn" data-email="maestrodelpixel@gmail.com" class="btn btn-amber btn-sm">📋 Copiar correo</button>
      </div>
      <div style="font-size:13px;color:#cbd5e1;display:flex;flex-direction:column;gap:8px;border-top:1px solid rgba(255,255,255,0.08);padding-top:12px;">
        <div><strong style="color:#fff;">Recomendación rápida al escribir:</strong></div>
        <div>• Incluye el nombre exacto del juego y enlace a Steam.</div>
        <div>• Indica si tiene textos o voces en español.</div>
        <div>• Puedes mandar <strong>Steam Key</strong> o enviarlo vía <strong>Curator Connect (ID 45041832)</strong>.</div>
      </div>
      <a class="btn btn-ghost btn-sm" href="{CURATOR_URL}" target="_blank" rel="noopener">Ir a Maestro del Pixel en Steam &#8599;</a>
    </aside>
  </div>
</main>
{render_footer(prefix="")}
<script src="assets/site.js" defer></script>
</body>
</html>"""


def render_genre_page(col: dict, all_cols: list[dict]) -> str:
    gname = col["name"]
    slug = col["slug"]
    games_list = col["games"]
    canonical = f"{SITE_BASE}/genero/{slug}.html"
    cards_html = "".join(render_card_html(g, prefix="../") for g in games_list)
    siblings = "".join(
        f'<a class="chip {"active" if c["slug"] == slug else ""}" href="{esc(c["slug"])}.html">{esc(c["name"])} ({len(c["games"])})</a>'
        for c in all_cols[:18]
    )
    ld_data = json.dumps(
        [
            {
                "@context": "https://schema.org",
                "@type": "CollectionPage",
                "name": f"Análisis de juegos indie de {gname} en español",
                "url": canonical,
                "description": f"{len(games_list)} análisis y recomendaciones de videojuegos de {gname} para PC y Steam en Maestro del Pixel.",
                "inLanguage": "es-ES",
            },
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Portada", "item": f"{SITE_BASE}/"},
                    {"@type": "ListItem", "position": 2, "name": gname, "item": canonical},
                ],
            },
        ],
        ensure_ascii=False,
    )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Juegos indie de {esc(gname)} en español — Análisis · Maestro del Pixel</title>
<meta name="description" content="Explora {len(games_list)} análisis y reseñas en español de videojuegos indie de {esc(gname)} en Steam en Maestro del Pixel.">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{canonical}">
<meta property="og:site_name" content="Maestro del Pixel">
<meta property="og:type" content="website">
<meta property="og:title" content="Juegos de {esc(gname)} en español — Maestro del Pixel">
<meta property="og:description" content="{len(games_list)} títulos de {esc(gname)} analizados con criterio independiente y cero notas compradas.">
<meta property="og:image" content="{SITE_BASE}/assets/logo.png">
<meta property="og:url" content="{canonical}">
<meta name="twitter:card" content="summary_large_image">
{render_favicon_links(prefix="../")}
<script type="application/ld+json">{ld_data}</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../assets/style.css">
</head>
<body>
{render_nav(active="home", prefix="../")}
<main class="container" style="padding-top:28px;padding-bottom:44px;">
  <div class="breadcrumb">
    <a href="../index.html">Portada</a> <span>/</span>
    <span>Género</span> <span>/</span>
    <span>{esc(gname)}</span>
  </div>
  <div class="hero-main" style="margin-bottom:22px;">
    <span class="hero-kicker">COLECCIÓN EDITORIAL · {len(games_list)} TÍTULOS</span>
    <h1>Juegos indie de <span>{esc(gname)}</span> en español</h1>
    <p class="lead">
      Selección ordenada de nuestros análisis y recomendaciones de {esc(gname)} en PC y Steam, priorizando los títulos mejor valorados por la comunidad y nuestro equipo.
    </p>
    <div style="display:flex;gap:10px;flex-wrap:wrap;">
      <a class="btn btn-primary btn-sm" href="../index.html#catalogo">&#8592; Ver catálogo completo</a>
      <a class="btn btn-amber btn-sm" href="../estudios.html">Enviar juego de {esc(gname)}</a>
    </div>
  </div>

  <div class="controls-bar" style="margin-bottom:22px;">
    <div style="font-size:12.5px;color:var(--muted);font-weight:600;">Explorar otras categorías SEO:</div>
    <div class="chips-row">{siblings}</div>
  </div>

  <div class="reviews-grid">{cards_html}</div>
</main>
{render_footer(prefix="../")}
<script src="../assets/site.js" defer></script>
</body>
</html>"""


def render_index_page(games: list[dict], stats: dict, genre_cols: list[dict] | None = None) -> str:
    editorial_picks = sorted([g for g in games if _is_editorial_pick(g)], key=_editorial_rank, reverse=True)
    featured = editorial_picks[0] if editorial_picks else (next((g for g in games if g["has_full_review"]), games[0] if games else None))
    feat_html = ""
    if featured:
        f_sec = featured["sections"]
        f_score = f"⭐ {f_sec['avg_stars']:.1f}/5" if f_sec.get("avg_stars") else esc(featured["verdict"])
        f_excerpt = esc((f_sec.get("intro") or featured.get("curator_desc") or "")[:200])
        f_tags = " · ".join(featured.get("tags", [])[:2])
        feat_html = f"""
      <div class="spotlight">
        <div class="spotlight-img-wrap">
          <img src="{esc(featured['header_img'])}" data-fallback="https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{featured['appid']}/header.jpg" alt="{esc(featured['title'])}">
          <span class="spotlight-badge">🔥 Análisis destacado · {f_score}</span>
        </div>
        <div class="spotlight-body">
          <h2 class="spotlight-title"><a href="juego/{featured['appid']}.html">{esc(featured['title'])}</a></h2>
          <div class="spotlight-meta">
            <span>🏢 {esc(', '.join(featured.get('developers') or []) or 'Estudio Indie')}</span>
            {f'<span>🎮 {esc(f_tags)}</span>' if f_tags else ''}
          </div>
          <p class="spotlight-excerpt">{f_excerpt}</p>
          <div style="margin-top:auto;display:flex;gap:8px;flex-wrap:wrap;">
            <a class="btn btn-primary btn-sm" href="juego/{featured['appid']}.html">Leer análisis completo</a>
            <a class="btn btn-ghost btn-sm" href="https://store.steampowered.com/app/{featured['appid']}/" target="_blank" rel="noopener">Ficha Steam &#8599;</a>
          </div>
        </div>
      </div>"""

    # Top etiquetas dinámicas reales para chips de filtro (solo desde picks curados para mantener coherencia visual)
    tag_source = editorial_picks or games
    tag_counts: dict[str, int] = {}
    for g in tag_source:
        for t in g.get("tags", []):
            tag_counts[t] = tag_counts.get(t, 0) + 1
    top_tags = [k for k, _ in sorted(tag_counts.items(), key=lambda x: (-x[1], x[0]))[:10]]
    tag_chips = "".join(f'<button type="button" class="chip" data-tag="{esc(t)}">{esc(t)}</button>' for t in top_tags)

    # Top comunidad cards (los 4 con más votos útiles / premios y reseña cuidada)
    top_comm = sorted(
        [g for g in games if (g.get("helpful", 0) + g.get("awards", 0) > 0) and "No " not in (g.get("verdict") or "") and str(g.get("appid") or "") not in MISMATCHED_REVIEW_APPIDS],
        key=lambda g: (g.get("helpful", 0) * 2 + g.get("awards", 0) * 3 + g.get("funny", 0) + (5 if g.get("has_full_review") else 0)),
        reverse=True,
    )[:4]
    top_comm_cards = ""
    for tc in top_comm:
        tc_stars = tc["sections"].get("avg_stars")
        tc_dev = (tc.get("developers") or ["Estudio Indie"])[0]
        tc_badge = f'<span class="card-score">★ {tc_stars:.1f}</span>' if tc_stars else ""
        top_comm_cards += f"""
        <div class="card">
          <div class="card-media">
            <a href="juego/{tc['appid']}.html"><img src="{esc(tc['header_img'])}" data-fallback="https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{tc['appid']}/header.jpg" alt="{esc(tc['title'])}" loading="lazy"></a>
            <span class="card-verdict verdict-rec">👍 {tc['helpful']} útiles{f" · 🏆 {tc['awards']}" if tc.get('awards') else ""}</span>
            {tc_badge}
          </div>
          <div class="card-body">
            <h3 class="card-title"><a href="juego/{tc['appid']}.html">{esc(tc['title'])}</a></h3>
            <div class="card-sub"><span>🏢 {esc(tc_dev)}</span></div>
            <p class="card-desc">{esc((tc['sections'].get('intro') or tc.get('curator_desc') or '')[:140])}</p>
            <div class="card-foot">
              <span class="stat-mini">{esc(tc.get('tags', ['Indie'])[0] if tc.get('tags') else 'Indie')}</span>
              <a href="juego/{tc['appid']}.html">Leer reseña &rarr;</a>
            </div>
          </div>
        </div>"""

    ed_count = len(editorial_picks)
    ssr_source = editorial_picks[:12] if editorial_picks else games[:12]
    ssr_cards_html = "".join(render_card_html(g, prefix="") for g in ssr_source)
    genre_links_html = ""
    if genre_cols:
        g_chips = "".join(
            f'<a class="chip" href="genero/{esc(c["slug"])}.html">{esc(c["name"])} ({len(c["games"])})</a>'
            for c in genre_cols[:14]
        )
        genre_links_html = (
            '<section id="colecciones" class="container" style="margin-bottom:26px;">'
            '<div style="display:flex;justify-content:space-between;align-items:end;margin-bottom:10px;flex-wrap:wrap;gap:8px;">'
            '<div><h2 style="font-family:\'Space Grotesk\',sans-serif;font-size:20px;color:#fff;">🏷️ Colecciones por género</h2>'
            '<p style="font-size:13px;color:var(--muted);">Páginas temáticas ordenadas con nuestros mejores análisis de cada categoría.</p></div></div>'
            f'<div class="chips-row">{g_chips}</div></section>'
        )

    site_ld = json.dumps(
        {
            "@context": "https://schema.org",
            "@type": "WebSite",
            "name": "Maestro del Pixel",
            "url": f"{SITE_BASE}/",
            "inLanguage": "es-ES",
            "description": "Revista independiente de análisis y reseñas de videojuegos indie en español.",
            "publisher": {"@type": "Organization", "name": "Maestro del Pixel", "url": f"{SITE_BASE}/", "logo": f"{SITE_BASE}/assets/logo.png"},
            "potentialAction": {
                "@type": "SearchAction",
                "target": f"{SITE_BASE}/?q={{search_term_string}}",
                "query-input": "required name=search_term_string",
            },
        },
        ensure_ascii=False,
    )

    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Maestro del Pixel — Análisis y Reseñas de Videojuegos Indie en Español</title>
<meta name="description" content="Revista independiente de análisis y reseñas de videojuegos en PC y Steam en español. {stats['total_curator']}+ títulos analizados con enfoque honesto y cercano.">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{SITE_BASE}/">
<link rel="alternate" type="application/rss+xml" title="Maestro del Pixel RSS" href="{SITE_BASE}/rss.xml">
<meta property="og:site_name" content="Maestro del Pixel">
<meta property="og:type" content="website">
<meta property="og:title" content="Maestro del Pixel — Análisis y Reseñas Indie en Español">
<meta property="og:description" content="{stats['total_curator']}+ videojuegos analizados en Steam Curator y {stats['total_full']}+ reseñas completas con impresiones reales y cero notas compradas.">
<meta property="og:image" content="{SITE_BASE}/assets/logo.png">
<meta property="og:url" content="{SITE_BASE}/">
<meta name="twitter:card" content="summary_large_image">
{render_favicon_links(prefix="")}
<script type="application/ld+json">{site_ld}</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/style.css">
</head>
<body>
{render_nav(active="home", prefix="")}

<section class="hero">
  <div class="container hero-grid">
    <div class="hero-main">
      <div>
        <span class="hero-kicker">REVISTA INDEPENDIENTE · STEAM CURATOR #45041832</span>
        <h1>Análisis reales de <span>videojuegos indie</span> en español</h1>
        <p class="lead">
          Descubrimos joyas ocultas, simuladores peculiares, rol táctico y aventuras independientes en Steam con análisis profundos, opinión honesta y cero notas compradas.
        </p>
        <div class="hero-actions">
          <a class="btn btn-primary" href="#catalogo">Explorar {stats['total_curator']} análisis</a>
          <a class="btn btn-amber" href="estudios.html">Soy desarrollador: enviar juego</a>
          <a class="btn btn-ghost" href="{CURATOR_URL}" target="_blank" rel="noopener">Seguir en Steam &#8599;</a>
        </div>
      </div>
      <div class="kpi-strip">
        <div class="kpi-item">
          <div class="kpi-num">{stats['total_curator']}+</div>
          <div class="kpi-lbl">Juegos analizados</div>
        </div>
        <div class="kpi-item">
          <div class="kpi-num">{stats['total_full']}</div>
          <div class="kpi-lbl">Reseñas completas</div>
        </div>
        <div class="kpi-item">
          <div class="kpi-num">{stats['total_helpful']}+</div>
          <div class="kpi-lbl">Votos útiles Steam</div>
        </div>
        <div class="kpi-item">
          <div class="kpi-num">116K+</div>
          <div class="kpi-lbl">Impresiones Curator</div>
        </div>
      </div>
    </div>
    {feat_html}
  </div>
</section>

<section id="top-comunidad" class="container" style="margin-top:8px;margin-bottom:34px;">
  <div style="display:flex;justify-content:space-between;align-items:end;margin-bottom:14px;flex-wrap:wrap;gap:8px;">
    <div>
      <h2 style="font-family:'Space Grotesk',sans-serif;font-size:22px;color:#fff;">🏆 Más valorados por la comunidad</h2>
      <p style="font-size:13px;color:var(--muted);">Reseñas con mayor número de votos de utilidad y premios reales en Steam.</p>
    </div>
  </div>
  <div class="reviews-grid">{top_comm_cards}</div>
</section>

{genre_links_html}

<section id="catalogo" class="container">
  <h2 style="font-family:'Space Grotesk',sans-serif;font-size:24px;color:#fff;margin-bottom:6px;">📚 Análisis y reseñas seleccionadas</h2>
  <p style="font-size:13.5px;color:var(--muted);margin-bottom:12px;">Mostramos por defecto nuestra selección editorial mejor valorada; también puedes explorar el archivo histórico completo.</p>

  <div class="controls-bar">
    <div class="controls-top">
      <input id="qInput" class="search-input" type="search" placeholder="Buscar por juego, estudio o etiqueta (ej. RPG, Rol, Roguelike)...">
      <select id="sortSelect" class="select-input">
        <option value="editorial">✨ Selección editorial</option>
        <option value="rating">⭐ Mejor puntuados (★)</option>
        <option value="helpful">👍 Más útiles en comunidad</option>
        <option value="recent">🆕 Más recientes en catálogo</option>
      </select>
    </div>
    <div class="chips-row" id="modeChips">
      <button type="button" class="chip amber active" data-mode="editorial">⭐ Selección Editorial ({ed_count})</button>
      <button type="button" class="chip amber" data-mode="full">📝 Análisis completos ({stats['total_full']})</button>
      <button type="button" class="chip amber" data-mode="top">🏆 Top Comunidad</button>
      <button type="button" class="chip amber" data-mode="all">📚 Archivo completo ({len(games)})</button>
    </div>
    <div class="chips-row" id="tagChips">
      <button type="button" class="chip active" data-tag="">Todos los géneros</button>
      {tag_chips}
    </div>
  </div>

  <div class="results-info">
    <div style="display:flex;align-items:center;gap:10px;flex-wrap:wrap;">
      <span id="resultsCount">Cargando catálogo...</span>
      <button id="clearFiltersBtn" type="button" class="btn btn-ghost btn-sm" style="display:none;">✕ Limpiar filtros</button>
    </div>
    <span style="font-size:12px;">Actualizado: {stats['updated_str']}</span>
  </div>

  <div id="grid" class="reviews-grid">{ssr_cards_html}</div>
  <div class="load-more-wrap">
    <button id="loadMoreBtn" type="button" class="btn btn-ghost" style="display:none;">Cargar más análisis</button>
  </div>
</section>

{render_footer(prefix="")}

<script src="assets/site.js" defer></script>
</body>
</html>"""


def build_rss(games: list[dict]) -> str:
    now_rfc = format_datetime(datetime.datetime.now(datetime.timezone.utc))
    items_xml = []
    for g in games[:50]:
        link = f"{SITE_BASE}/juego/{g['appid']}.html"
        desc = esc((g["sections"].get("intro") or g.get("curator_desc") or g["title"])[:300])
        items_xml.append(
            f"""  <item>
    <title>{esc(g['title'])} — Análisis en Maestro del Pixel</title>
    <link>{link}</link>
    <guid isPermaLink="true">{link}</guid>
    <description>{desc}</description>
  </item>"""
        )
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<?xml-stylesheet type="text/xsl" href="rss.xsl"?>
<rss version="2.0" xmlns:atom="http://www.w3.org/2005/Atom">
<channel>
  <title>Maestro del Pixel — Análisis Indie en Español</title>
  <link>{SITE_BASE}/</link>
  <atom:link href="{SITE_BASE}/rss.xml" rel="self" type="application/rss+xml" />
  <description>Reseñas y análisis honestos de videojuegos independientes para PC y Steam.</description>
  <language>es-es</language>
  <lastBuildDate>{now_rfc}</lastBuildDate>
{chr(10).join(items_xml)}
</channel>
</rss>
"""


def build_rss_xsl() -> str:
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<xsl:stylesheet version="1.0" xmlns:xsl="http://www.w3.org/1999/XSL/Transform">
  <xsl:output method="html" encoding="UTF-8" indent="yes"/>
  <xsl:template match="/">
    <html lang="es">
      <head>
        <meta charset="UTF-8"/>
        <meta name="viewport" content="width=device-width, initial-scale=1.0"/>
        <title><xsl:value-of select="/rss/channel/title"/> — Canal RSS</title>
        <link rel="icon" type="image/x-icon" href="assets/favicon.ico"/>
        <link rel="icon" type="image/png" sizes="32x32" href="assets/favicon-32x32.png"/>
        <link rel="stylesheet" href="assets/style.css"/>
      </head>
      <body>
        <main class="container" style="padding:36px 20px 56px;max-width:860px;">
          <div class="hero-main" style="margin-bottom:24px;">
            <span class="hero-kicker">FEED RSS 2.0 · ACTUALIZACIÓN AUTOMÁTICA</span>
            <h1 style="font-size:30px;">Canal editorial <span>Maestro del Pixel</span></h1>
            <p class="lead" style="margin-bottom:14px;">
              Esta dirección está pensada para lectores RSS (Feedly, Inoreader, NetNewsWire) o agregadores, pero aquí puedes explorar los últimos 50 análisis publicados sin ver código XML.
            </p>
            <div style="display:flex;gap:10px;flex-wrap:wrap;">
              <a class="btn btn-primary btn-sm" href="index.html">&#8592; Volver a la portada</a>
              <a class="btn btn-amber btn-sm" href="estudios.html">Enviar un juego (Estudios)</a>
            </div>
          </div>
          <div style="display:flex;flex-direction:column;gap:12px;">
            <xsl:for-each select="/rss/channel/item">
              <article class="article-section" style="margin-bottom:0;padding:16px 20px;">
                <h2 style="font-size:17px;margin-bottom:6px;">
                  <a>
                    <xsl:attribute name="href"><xsl:value-of select="link"/></xsl:attribute>
                    <xsl:value-of select="title"/>
                  </a>
                </h2>
                <p style="font-size:13.5px;color:#cbd5e1;margin-bottom:0;"><xsl:value-of select="description"/></p>
              </article>
            </xsl:for-each>
          </div>
        </main>
      </body>
    </html>
  </xsl:template>
</xsl:stylesheet>
"""


def build_manifest() -> str:
    return json.dumps(
        {
            "name": "Maestro del Pixel — Análisis Indie",
            "short_name": "Maestro del Pixel",
            "description": "Revista independiente de análisis y reseñas de videojuegos indie en español.",
            "start_url": "./index.html",
            "display": "standalone",
            "background_color": "#080b11",
            "theme_color": "#080b11",
            "lang": "es-ES",
            "icons": [
                {"src": "assets/icon-192.png", "sizes": "192x192", "type": "image/png"},
                {"src": "assets/apple-touch-icon.png", "sizes": "180x180", "type": "image/png"},
            ],
        },
        ensure_ascii=False,
        indent=2,
    )


def build_sitemap(games: list[dict], genre_cols: list[dict] | None = None) -> str:
    today = datetime.date.today().isoformat()
    urls = [
        f"  <url><loc>{SITE_BASE}/</loc><lastmod>{today}</lastmod><priority>1.0</priority></url>",
        f"  <url><loc>{SITE_BASE}/imprescindibles.html</loc><lastmod>{today}</lastmod><priority>0.9</priority></url>",
        f"  <url><loc>{SITE_BASE}/estudios.html</loc><lastmod>{today}</lastmod><priority>0.8</priority></url>",
    ]
    for c in (genre_cols or []):
        urls.append(f"  <url><loc>{SITE_BASE}/genero/{c['slug']}.html</loc><lastmod>{today}</lastmod><priority>0.85</priority></url>")
    for g in games:
        urls.append(f"  <url><loc>{SITE_BASE}/juego/{g['appid']}.html</loc><priority>0.7</priority></url>")
    return '<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "\n".join(urls) + "\n</urlset>\n"


def render_imprescindibles_page(games: list[dict], stats: dict) -> str:
    gems = sorted(
        [
            g
            for g in games
            if _is_editorial_pick(g)
            and (
                float(g.get("sections", {}).get("avg_stars") or 0) >= 4.4
                or (float(g.get("sections", {}).get("avg_stars") or 0) >= 4.2 and int(g.get("helpful") or 0) >= 1)
            )
        ],
        key=lambda g: (
            -float(g.get("sections", {}).get("avg_stars") or 0),
            -int(g.get("helpful") or 0),
            -_editorial_rank(g),
        ),
    )
    cards_html = "".join(render_card_html(g, prefix="") for g in gems)
    canonical = f"{SITE_BASE}/imprescindibles.html"
    ld_data = json.dumps(
        [
            {
                "@context": "https://schema.org",
                "@type": "CollectionPage",
                "name": "Imprescindibles de Maestro del Pixel (4.4★+)",
                "url": canonical,
                "description": f"Los {len(gems)} videojuegos independientes mejor puntuados y recomendados por Maestro del Pixel.",
                "inLanguage": "es-ES",
            },
            {
                "@context": "https://schema.org",
                "@type": "BreadcrumbList",
                "itemListElement": [
                    {"@type": "ListItem", "position": 1, "name": "Portada", "item": f"{SITE_BASE}/"},
                    {"@type": "ListItem", "position": 2, "name": "Imprescindibles", "item": canonical},
                ],
            },
        ],
        ensure_ascii=False,
    )
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Imprescindibles (4.4★+) — Los Mejores Indies en Español · Maestro del Pixel</title>
<meta name="description" content="Selección con los {len(gems)} videojuegos independientes mejor valorados (4.4★+) y más útiles según Maestro del Pixel.">
<meta name="robots" content="index,follow">
<link rel="canonical" href="{canonical}">
<meta property="og:site_name" content="Maestro del Pixel">
<meta property="og:type" content="website">
<meta property="og:title" content="Imprescindibles — Maestro del Pixel">
<meta property="og:description" content="Los {len(gems)} análisis indie mejor valorados de nuestra revista editorial.">
<meta property="og:image" content="{SITE_BASE}/assets/logo.png">
<meta property="og:url" content="{canonical}">
<meta name="twitter:card" content="summary_large_image">
{render_favicon_links(prefix="")}
<script type="application/ld+json">{ld_data}</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=JetBrains+Mono:wght@500;700&family=Plus+Jakarta+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@600;700&display=swap" rel="stylesheet">
<link rel="stylesheet" href="assets/style.css">
</head>
<body>
{render_nav(active="imprescindibles", prefix="")}
<main class="container" style="padding-top:28px;padding-bottom:44px;">
  <div class="breadcrumb">
    <a href="index.html">Portada</a> <span>/</span>
    <span>Imprescindibles</span>
  </div>
  <div class="hero-main" style="margin-bottom:24px;">
    <span class="hero-kicker">ELITE EDITORIAL · {len(gems)} JOYAS RECOMENDADAS</span>
    <h1>Imprescindibles de <span>Maestro del Pixel</span></h1>
    <p class="lead">
      Selección con los análisis completos mejor puntuados de nuestro catálogo (4.4★ o más y favoritos de la comunidad), ordenados por nota editorial e impacto real en Steam.
    </p>
    <div style="display:flex;gap:10px;flex-wrap:wrap;">
      <a class="btn btn-primary btn-sm" href="index.html#catalogo">Explorar catálogo ({stats['total_curator']})</a>
      <a class="btn btn-amber btn-sm" href="estudios.html">Para Estudios y Publishers</a>
    </div>
  </div>
  <div class="reviews-grid">{cards_html}</div>
</main>
{render_footer(prefix="")}
<script src="assets/site.js" defer></script>
</body>
</html>"""


def render_404_page() -> str:
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Página no encontrada — Maestro del Pixel</title>
<meta name="robots" content="noindex,follow">
{render_security_meta()}
<link rel="icon" type="image/x-icon" href="{SITE_BASE}/assets/favicon.ico">
<link rel="icon" type="image/png" sizes="32x32" href="{SITE_BASE}/assets/favicon-32x32.png">
<link rel="stylesheet" href="{SITE_BASE}/assets/style.css">
</head>
<body data-page="404" data-home="{SITE_BASE}/">
<main class="container" style="min-height:80vh;display:flex;align-items:center;justify-content:center;padding:40px 20px;">
  <div class="hero-main" style="max-width:620px;text-align:center;">
    <span class="hero-kicker" style="margin-inline:auto;">ERROR 404 · MAESTRO DEL PIXEL</span>
    <h1 style="font-size:32px;">No hemos encontrado esa página</h1>
    <p class="lead" style="margin-inline:auto;">
      Es posible que el enlace tuviera un espacio al final o haya cambiado. Puedes volver directamente al catálogo editorial o al portal para estudios.
    </p>
    <div style="display:flex;gap:10px;justify-content:center;flex-wrap:wrap;">
      <a class="btn btn-primary" href="{SITE_BASE}/">Ir a la portada</a>
      <a class="btn btn-amber" href="{SITE_BASE}/estudios.html">Para Estudios</a>
    </div>
  </div>
</main>
<script src="{SITE_BASE}/assets/site.js" defer></script>
</body>
</html>"""


def generate_site() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    JUEGO_DIR.mkdir(parents=True, exist_ok=True)

    followers = fetch_curator_followers()
    total_reported, curator_items = fetch_all_curator_items()
    user_reviews = fetch_all_user_reviews()
    tag_map = fetch_spanish_tag_map()
    cache = load_games_cache()

    all_ids = [c["appid"] for c in curator_items]
    for aid in user_reviews:
        if aid not in all_ids:
            all_ids.append(aid)

    enrich_games_metadata(all_ids, cache, tag_map)
    save_games_cache(cache)

    games: list[dict] = []
    seen_appids: set[str] = set()

    # Primero todo el catálogo oficial de Maestro del Pixel en su orden cronológico
    for idx, c in enumerate(curator_items):
        aid = c["appid"]
        seen_appids.add(aid)
        ur = user_reviews.get(aid, {})
        meta = cache.get(aid, {})
        tags = meta.get("tags") or [tag_map[t] for t in c.get("tag_ids", []) if t in tag_map and tag_map[t] != "Indie"][:5]
        body_text = ur.get("body_text", "")
        sections = parse_review_sections(body_text) if body_text else parse_review_sections("")
        rel_str = str(meta.get("release_str") or "")
        rel_year = rel_str[-4:] if len(rel_str) >= 4 and rel_str[-4:].isdigit() else ""

        game_item = {
            "appid": aid,
            "order_idx": idx,
            "title": meta.get("name") or c["title"],
            "developers": meta.get("developers") or [],
            "publishers": meta.get("publishers") or [],
            "header_img": meta.get("header_img") or c.get("img_small") or f"https://shared.fastly.steamstatic.com/store_item_assets/steam/apps/{aid}/header.jpg",
            "verdict": ur.get("verdict") or c["verdict"],
            "release_year": rel_year,
            "curator_desc": c.get("curator_desc") or "",
            "has_full_review": bool(body_text),
            "sections": sections,
            "helpful": int(ur.get("helpful") or 0),
            "funny": int(ur.get("funny") or 0),
            "awards": int(ur.get("awards") or 0),
            "received_free": bool(c.get("received_free") or ur.get("received_free")),
            "tags": tags,
        }
        game_item["ed_pick"] = _is_editorial_pick(game_item)
        game_item["ed_rank"] = _editorial_rank(game_item)
        games.append(game_item)

    full_count = sum(1 for g in games if g["has_full_review"])
    helpful_total = sum(g["helpful"] for g in games)
    stats = {
        "followers": followers,
        "total_curator": max(total_reported, len(games)),
        "total_full": full_count,
        "total_helpful": helpful_total,
        "updated_str": datetime.datetime.now(datetime.timezone.utc).strftime("%d/%m/%Y %H:%M UTC"),
    }

    # Guardar índice JSON compacto para index.html (sin horas jugadas ni fechas de reseña)
    json_items = [
        {
            "appid": g["appid"],
            "order_idx": g["order_idx"],
            "title": g["title"],
            "devs": g["developers"],
            "header_img": g["header_img"],
            "verdict": g["verdict"],
            "release_year": g["release_year"],
            "has_full": g["has_full_review"],
            "ed_pick": g["ed_pick"],
            "ed_rank": g["ed_rank"],
            "avg_stars": g["sections"].get("avg_stars"),
            "excerpt": (g["sections"].get("intro") or g["curator_desc"])[:175],
            "helpful": g["helpful"],
            "funny": g["funny"],
            "awards": g["awards"],
            "tags": g["tags"],
        }
        for g in games
    ]
    (DATA_DIR / "reviews.json").write_text(json.dumps({"stats": stats, "items": json_items}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    # Colecciones SEO estáticas por género
    GENERO_DIR.mkdir(parents=True, exist_ok=True)
    genre_cols = build_genre_collections(games, min_count=6)
    genre_slugs = {c["name"]: c["slug"] for c in genre_cols}
    for col in genre_cols:
        (GENERO_DIR / f"{col['slug']}.html").write_text(render_genre_page(col, genre_cols), encoding="utf-8")

    # Generar artículos individuales juego/{appid}.html
    for idx, g in enumerate(games):
        prev_g = games[idx - 1] if idx > 0 else None
        next_g = games[idx + 1] if idx + 1 < len(games) else None
        related = find_related_games(g, games, limit=3)
        (JUEGO_DIR / f"{g['appid']}.html").write_text(render_article_page(g, prev_g, next_g, related, genre_slugs), encoding="utf-8")

    (ROOT_DIR / "index.html").write_text(render_index_page(games, stats, genre_cols), encoding="utf-8")
    (ROOT_DIR / "imprescindibles.html").write_text(render_imprescindibles_page(games, stats), encoding="utf-8")
    (ROOT_DIR / "estudios.html").write_text(render_estudios_page(stats), encoding="utf-8")
    (ROOT_DIR / "404.html").write_text(render_404_page(), encoding="utf-8")
    (ROOT_DIR / "rss.xml").write_text(build_rss(games), encoding="utf-8")
    (ROOT_DIR / "rss.xsl").write_text(build_rss_xsl(), encoding="utf-8")
    (ROOT_DIR / "site.webmanifest").write_text(build_manifest(), encoding="utf-8")
    (ROOT_DIR / "sitemap.xml").write_text(build_sitemap(games, genre_cols), encoding="utf-8")
    (ROOT_DIR / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {SITE_BASE}/sitemap.xml\n", encoding="utf-8")
    (ROOT_DIR / ".nojekyll").write_text("", encoding="utf-8")
    (ROOT_DIR / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY, encoding="utf-8")
    wk_dir = ROOT_DIR / ".well-known"
    wk_dir.mkdir(parents=True, exist_ok=True)
    (wk_dir / "security.txt").write_text(
        f"Contact: mailto:maestrodelpixel@gmail.com\n"
        f"Preferred-Languages: es, en\n"
        f"Canonical: {SITE_BASE}/.well-known/security.txt\n"
        f"Expires: 2027-12-31T23:59:59Z\n",
        encoding="utf-8",
    )

    return stats


if __name__ == "__main__":
    res = generate_site()
    print(f"WEB GENERADA OK: {res}")
