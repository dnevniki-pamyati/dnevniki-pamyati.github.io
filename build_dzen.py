"""Build public story pages and a Dzen-compatible RSS feed from original stories.
Never export Telegram state, tokens or raw JSON files to the website.
"""
import base64
import datetime as dt
import email.utils
import html
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

BASE = "https://dnevniki-pamyati.2bd.net"
DZEN = "https://dzen.ru/id/693928dbfd167b4d53a855ba"
YT = "https://www.youtube.com/channel/UCqu_KIcRv6eACRm7KANhc5Q"
TG = "https://t.me/dnevniki_pamyati_stories"
TITLE = "Дневники памяти"
OUT = Path("_site")
SOURCE = Path("telegram_stories")
CONTENT = "http://purl.org/rss/1.0/modules/content/"
MEDIA = "http://search.yahoo.com/mrss/"
ATOM = "http://www.w3.org/2005/Atom"
ET.register_namespace("content", CONTENT)
ET.register_namespace("media", MEDIA)
ET.register_namespace("atom", ATOM)
esc = html.escape
CSS = """
:root{color-scheme:dark;background:#151412;color:#f3eadb;font-family:system-ui,sans-serif}
*{box-sizing:border-box}body{margin:0;line-height:1.75}a{color:#e8bc70;text-decoration:none}a:hover{text-decoration:underline}
header,footer{padding:18px max(20px,calc((100vw - 880px)/2));border-bottom:1px solid #3d3528}
header a{font-weight:700}main{max-width:880px;margin:0 auto;padding:28px 20px 60px}
h1,h2{font-family:Georgia,serif;line-height:1.22}h1{font-size:clamp(30px,5vw,52px);margin:12px 0 24px}
h2{margin-top:32px}article p{font-size:19px;margin:1em 0;color:#e8e2d9}
img{width:100%;height:auto;border-radius:12px;display:block}figure{margin:0 0 22px}
.meta{font-size:14px;color:#aaa195}nav{display:flex;flex-wrap:wrap;gap:18px}
.list{display:grid;gap:18px}.card{border-bottom:1px solid #3d3528;padding:12px 0 24px;display:grid;grid-template-columns:160px 1fr;gap:20px}
.card img{aspect-ratio:16/9;object-fit:cover}.card h2{margin:0;font-size:23px}.card p{margin:8px 0;color:#d0c6b5}
@media(max-width:600px){.card{grid-template-columns:1fr}.card img{max-width:100%}}
"""
def add(node, tag, val, **attrs):
    result = ET.SubElement(node, tag, attrs)
    result.text = val
    return result

def article_markup(text):
    return "".join("<p>" + esc(p).replace("\n", "<br>") + "</p>" for p in re.split(r"\n\s*\n",text.strip()) if p.strip())

def layout(title, description, inner, canonical, cover=""):
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<title>{esc(title)} — {TITLE}</title><meta name="description" content="{esc(description[:250], quote=True)}">'
        f'<link rel="canonical" href="{esc(canonical, quote=True)}"><meta property="og:title" content="{esc(title, quote=True)}">'
        + (f'<meta property="og:image" content="{esc(cover, quote=True)}">' if cover else '')
        + f'<link rel="alternate" type="application/rss+xml" title="{TITLE}" href="{BASE}/dzen.xml"><style>{CSS}</style></head>'
        f'<body><header><nav><a href="/">Дневники памяти</a><a href="/read/">Читать рассказы</a>'
        f'<a href="{DZEN}">Дзен</a></nav></header><main>{inner}</main>'
        f'<footer><nav><a href="{YT}">Наш YouTube</a><a href="{TG}">Telegram</a><a href="{DZEN}">Дзен</a></nav></footer></body></html>'
    )

def parse(path):
    match = re.fullmatch(r"(\d{8}T\d{2})(?:-[A-Za-z0-9_-]+)?", path.stem)
    if not match:
        return None
    date = dt.datetime.strptime(match.group(1), "%Y%m%dT%H").replace(tzinfo=dt.timezone.utc)
    if path.suffix == ".json":
        obj = json.loads(path.read_text(encoding="utf-8"))
        title, hook, body = (obj.get(key, "").strip() for key in ("title", "hook", "body"))
        raw = obj.get("image_base64")
    else:
        title, _, body = path.read_text(encoding="utf-8").strip().partition("\n")
        title, body = title.strip(), body.strip()
        hook = ""
        raw = None
    if not title or len(title)>200 or len(body)<300:
        return None
    # If the hook already opens the story, avoid duplicating it.
    text = ((hook + "\n\n") if hook and not body.startswith(hook) else "") + body
    image = b""
    ext, mime = "", ""
    if raw and isinstance(raw, str):
        try:
            image = base64.b64decode(raw, validate=True)
            if len(image) > 9_000_000:
                image = b""
            if image.startswith(b"\xff\xd8\xff"):
                ext, mime = "jpg", "image/jpeg"
            elif image.startswith(b"\x89PNG\r\n\x1a\n"):
                ext, mime = "png", "image/png"
            else:
                image = b""
        except (ValueError, TypeError):
            image = b""
    return path.stem, date, title, hook or body[:200], text, image, ext, mime

def main():
    read = OUT / "read"
    covers = read / "covers"
    covers.mkdir(parents=True, exist_ok=True)
    entries = {}
    for path in sorted(SOURCE.glob("*"), key=lambda p: (p.stem, p.suffix != ".json")):
        if path.suffix not in (".json", ".txt") or path.stem in entries:
            continue
        try:
            row = parse(path)
            if row:
                entries[path.stem] = row
        except (OSError, ValueError, TypeError, AttributeError):
            print("Skipping unreadable story:", path.name)
    sorted_rows = sorted(entries.values(), key=lambda r: (r[1],r[0]), reverse=True)
    rss = ET.Element("rss", {"version":"2.0"})
    channel = ET.SubElement(rss, "channel")
    add(channel,"title",TITLE)
    add(channel,"link",BASE+"/read/")
    add(channel,"description","Оригинальные художественные рассказы о жизни, семье, любви и человеческих судьбах.")
    add(channel,"language","ru")
    add(channel,"lastBuildDate",email.utils.format_datetime(dt.datetime.now(dt.timezone.utc)))
    ET.SubElement(channel, "{"+ATOM+"}link", {"href":BASE+"/dzen.xml","rel":"self","type":"application/rss+xml"})
    cards = []
    feed_count = 0
    seen_titles = set()
    for slug,date,title,description,story,image,ext,mime in sorted_rows:
        url = BASE+"/read/"+slug+".html"
        cover = ""
        figure = ""
        if image:
            name = slug+"."+ext
            (covers/name).write_bytes(image)
            cover = BASE+"/read/covers/"+name
            figure = f'<figure><img src="{cover}" alt="Иллюстрация к рассказу"></figure>'
        # Full text on the page and in the corresponding RSS entry.
        signature = f'<p>Больше историй: <a href="{YT}">YouTube</a> · <a href="{TG}">Telegram</a> · <a href="{BASE}/">Наш сайт</a>.</p>'
        formatted = '<p><em>Художественный рассказ</em></p>' + figure + article_markup(story) + signature
        body = f'<article><h1>{esc(title)}</h1><p class="meta"><time datetime="{date.isoformat()}">{date.astimezone(dt.timezone(dt.timedelta(hours=5))).strftime("%d.%m.%Y %H:%M")}</time></p>{formatted}</article>'
        (read/(slug+".html")).write_text(layout(title,description,body,url,cover),encoding="utf-8")
        thumb = f'<a href="{slug}.html"><img loading="lazy" src="{cover}" alt=""></a>' if cover else ""
        cards.append(f'<div class="card">{thumb}<div><h2><a href="{slug}.html">{esc(title)}</a></h2><p>{esc(description[:250])}</p></div></div>')
        if feed_count >= 100 or title in seen_titles:
            continue
        item = ET.SubElement(channel,"item")
        add(item,"title",title)
        add(item,"link",url)
        add(item,"guid",url,isPermaLink="true")
        add(item,"pubDate",email.utils.format_datetime(date))
        add(item,"description",description[:300])
        add(item,"category","Художественные рассказы")
        add(item,"{"+CONTENT+"}encoded",formatted)
        if cover:
            ET.SubElement(item,"enclosure",{"url":cover,"type":mime,"length":str(len(image))})
            ET.SubElement(item,"{"+MEDIA+"}content",{"url":cover,"type":mime,"medium":"image","fileSize":str(len(image))})
            ET.SubElement(item,"{"+MEDIA+"}thumbnail",{"url":cover})
        if len(ET.tostring(rss,encoding="utf-8")) > 8_000_000:
            channel.remove(item)
            continue
        feed_count += 1
        seen_titles.add(title)
    if not sorted_rows:
        raise RuntimeError("No valid public stories found")
    archive = '<h1>Читать истории</h1><p>Оригинальные художественные рассказы.</p><div class="list">'+"".join(cards)+"</div>"
    (read/"index.html").write_text(layout("Читать истории","Архив оригинальных рассказов",archive,BASE+"/read/"),encoding="utf-8")
    ET.indent(rss,space="  ")
    ET.ElementTree(rss).write(OUT/"dzen.xml",encoding="utf-8",xml_declaration=True)
    index = OUT/"index.html"
    content = index.read_text(encoding="utf-8")
    content = content.replace("</head>",f'<link rel="alternate" type="application/rss+xml" title="{TITLE}" href="{BASE}/dzen.xml"></head>',1)
    content = content.replace('<a href="#stories">Все истории</a>','<a href="#stories">Все истории</a><a href="/read/">Читать</a>',1)
    content = content.replace('<div class="actions"><a class="btn btn-gold"','<div class="actions"><a class="btn btn-outline" href="/read/">Читать рассказы</a><a class="btn btn-gold"',1)
    content = content.replace('<div class="footer-links">',f'<div class="footer-links"><a href="{DZEN}" target="_blank" rel="noopener">Дзен ↗</a>',1)
    index.write_text(content,encoding="utf-8")
    print(f"Built {len(cards)} story pages and {feed_count} RSS items")

if __name__ == "__main__":
    main()
