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

BASE = "https://dnevniki-pamyati.github.io"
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
CLOCK_CSS = """
.site-clock{display:inline-flex;flex-direction:column;align-items:center;justify-content:center;flex:0 0 auto;width:145px;white-space:nowrap;gap:1px;line-height:1.15;text-align:center;color:var(--gold,#e6bd77);padding:5px 12px;border-left:1px solid var(--line,#39332b);border-right:1px solid var(--line,#39332b)}
.site-clock[hidden]{display:none!important}
.site-clock time{font:700 19px/1.2 Arial,sans-serif;font-variant-numeric:tabular-nums;letter-spacing:.5px}
.site-clock small{font:11px/1.2 Arial,sans-serif;color:var(--muted,#b4afa5)}
@media(max-width:1050px){.header-inner{gap:12px}.header-inner .nav{gap:12px}.site-clock{padding:4px 8px}.site-clock time{font-size:17px}}
@media(max-width:900px){.header-inner{flex-wrap:wrap;padding-top:8px;padding-bottom:10px}.header-inner .nav{width:100%;justify-content:space-between;flex-wrap:wrap}.header-inner .site-clock,.head-inner .site-clock{margin-left:auto}html{scroll-padding-top:145px}}
@media(max-width:580px){.header-inner .brand{font-size:clamp(15px,4.2vw,20px);gap:5px}.header-inner .brandmark{width:clamp(44px,13vw,68px);height:46px}.site-clock{padding:4px 5px;width:94px}.site-clock time{font-size:15px;letter-spacing:0}.site-clock small{font-size:10px;white-space:normal;max-width:84px;min-height:24px;display:grid;place-items:center}.header-inner .nav{gap:7px}html{scroll-padding-top:168px}}
"""
CLOCK_HTML = '<div class="site-clock" hidden title="Мировое время — города меняются каждые 8 секунд"><time id="site-clock-time"></time><small id="site-clock-city">Казахстан</small></div>'
CLOCK_JS = """<script>
(function(){
  const clock=document.querySelector('.site-clock');
  const value=document.getElementById('site-clock-time');
  const city=document.getElementById('site-clock-city');
  if(!clock||!value||!city)return;
  const zones=[
    ['Казахстан',null],
    ['Россия · Москва','Europe/Moscow'],
    ['Беларусь · Минск','Europe/Minsk'],
    ['Узбекистан · Ташкент','Asia/Tashkent'],
    ['Кыргызстан · Бишкек','Asia/Bishkek'],
    ['Украина · Киев','Europe/Kyiv'],
    ['Германия · Берлин','Europe/Berlin'],
    ['Великобритания · Лондон','Europe/London'],
    ['США · Нью-Йорк','America/New_York'],
    ['Турция · Стамбул','Europe/Istanbul']
  ];
  const formatters=zones.map(([label,zone])=>{
    if(!zone)return {label,format:now=>new Date(now.getTime()+5*3600000).toISOString().slice(11,19)};
    try{
      const formatter=new Intl.DateTimeFormat('ru-RU',{timeZone:zone,hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'});
      return {label,format:now=>formatter.format(now)};
    }catch{return null}
  }).filter(Boolean);
  const start=Date.now();
  function update(){
    const now=new Date();
    const item=formatters[Math.floor(Math.max(0,now.getTime()-start)/8000)%formatters.length];
    value.textContent=item.format(now);
    value.dateTime=now.toISOString();
    city.textContent=item.label;
  }
  update();
  clock.hidden=false;
  setInterval(update,1000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)update()});
})();
</script>"""

SOCIAL_CSS = """
.social-links{display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px;vertical-align:middle}
.social-links .social-link{display:inline-flex;align-items:center;justify-content:center;gap:7px;min-width:38px;min-height:38px;padding:5px;border:1px solid var(--line,#39332b);border-radius:9px;background:#ffffff05;color:var(--muted,#b4afa5);text-decoration:none;white-space:nowrap;transition:background .18s,border-color .18s,color .18s}
.social-links .social-link:hover{border-color:var(--gold,#e4b96c);background:#e4b96c12;color:var(--gold,#e4b96c)}
.social-links .social-link:focus-visible{outline:2px solid var(--gold,#e4b96c);outline-offset:3px}
.social-links svg{display:block;width:23px;height:23px;flex:none}
.social-links.social-labeled .social-link{padding:6px 10px;font-size:13px}
@media(max-width:580px){.social-links{gap:5px}.social-links .social-link{min-width:34px;min-height:34px;padding:4px}.social-links svg{width:22px;height:22px}.social-links.social-labeled .social-link{padding:5px 8px}}
"""
SOCIAL_ICONS = {
    "YouTube": '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="1" y="4" width="22" height="16" rx="5" fill="#ff3030"/><path d="m10 8 6 4-6 4z" fill="#fff"/></svg>',
    "Telegram": '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><circle cx="12" cy="12" r="11" fill="#28a9e8"/><path d="m5.1 11.5 12.8-5c.6-.2.9.2.8.8l-2.2 10.1c-.1.6-.6.7-1.1.4l-4.3-3.2-2.1 2c-.3.2-.5.2-.5-.3l.4-3.7 7-4.5c.3-.2 0-.4-.3-.2l-8.7 5.5-2.5-.8c-.7-.2-.7-.8.7-1.3z" fill="#fff"/></svg>',
    "Дзен": '<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false"><rect x="1" y="1" width="22" height="22" rx="6" fill="#ecebe7"/><path d="M12 3.5c0 5.4 3.1 8.5 8.5 8.5-5.4 0-8.5 3.1-8.5 8.5C12 15.1 8.9 12 3.5 12 8.9 12 12 8.9 12 3.5Z" fill="#171716"/></svg>',
}
def social_links(labeled=False):
    links = []
    for name, url in (("YouTube", YT), ("Telegram", TG), ("Дзен", DZEN)):
        label = '<span>'+name+'</span>' if labeled else ''
        links.append(f'<a class="social-link" href="{url}" target="_blank" rel="noopener noreferrer" aria-label="{name} — Дневники памяти" title="{name}">{SOCIAL_ICONS[name]}{label}</a>')
    classes = "social-links social-labeled" if labeled else "social-links"
    return f'<span class="{classes}" role="group" aria-label="Наши социальные сети">{"".join(links)}</span>'
SOCIAL_HEADER = social_links()
SOCIAL_FOOTER = social_links(True)

CSS = """
:root{color-scheme:dark;--bg:#141311;--panel:#1e1c19;--ink:#f6eee1;--muted:#a99f91;--gold:#e4b96c;--line:#39332b;--serif:Georgia,"Times New Roman",serif;--reading-size:19px;background:var(--bg);color:var(--ink);font-family:system-ui,-apple-system,"Segoe UI",sans-serif}
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;line-height:1.7}a{color:var(--gold);text-decoration:none}a:hover{color:#ffdc97}button,input,select{font:inherit;color:inherit}button,a,input,select{-webkit-tap-highlight-color:transparent}button:focus-visible,a:focus-visible,input:focus-visible,select:focus-visible{outline:2px solid var(--gold);outline-offset:4px}button{cursor:pointer}button:disabled{opacity:.45;cursor:default}
header{position:sticky;top:0;z-index:10;background:#141311f5;backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}.head-inner,.footer-inner{max-width:1210px;margin:auto;padding:16px 28px;display:flex;align-items:center;justify-content:space-between;gap:20px;flex-wrap:wrap}.brand{font-family:var(--serif);font-size:23px;font-weight:700;color:var(--ink);white-space:nowrap}.brand em{font-style:normal;color:var(--gold)}nav{display:flex;align-items:center;flex-wrap:wrap;gap:22px}nav a{font-size:14px;color:var(--muted)}nav a.active{color:var(--gold);font-weight:700}
main{max-width:1210px;margin:auto;padding:40px 28px 80px}.archive-head{max-width:820px;margin:0 0 32px}.archive-head h1,h1{font-family:var(--serif);font-weight:500;line-height:1.16;letter-spacing:-.035em;font-size:clamp(34px,5.4vw,62px);margin:0 0 14px}.archive-head p{color:var(--muted);max-width:650px;font-size:17px;margin:0}
.hero-story{display:grid;grid-template-columns:1.2fr 1fr;align-items:stretch;border:1px solid var(--line);border-radius:20px;overflow:hidden;margin-bottom:36px;background:var(--panel)}.hero-story .story-image{aspect-ratio:auto;min-height:340px;height:100%}.hero-story .hero-info{padding:36px;display:flex;flex-direction:column;justify-content:center}.hero-info h2{font-family:var(--serif);font-size:clamp(25px,3.5vw,40px);line-height:1.2;margin:12px 0}.hero-info p{color:#d0c7b9;margin:0 0 20px}.hero-info .button{margin-top:20px}.eyebrow{font-size:12px;letter-spacing:.08em;text-transform:uppercase;color:var(--gold);font-weight:650}.button{display:inline-flex;align-items:center;justify-content:center;gap:8px;background:var(--gold);color:#20180d;padding:11px 18px;border:1px solid transparent;border-radius:9px;font-weight:650;font-size:14px;width:max-content}.button:hover{background:#f3ce8a;color:#20180d}.button.outline{background:transparent;border-color:var(--line);color:var(--ink)}
.toolbar{display:grid;grid-template-columns:1fr auto;gap:12px;margin:0 0 16px}.search{display:flex;align-items:center;border:1px solid var(--line);background:var(--panel);border-radius:10px;padding:0 15px;gap:10px}.search svg{width:20px;height:20px;color:var(--muted)}.search input{background:transparent;border:none;outline:none!important;padding:14px 0;width:100%;min-width:0}.search:focus-within{border-color:var(--gold)}select{background:var(--panel);border:1px solid var(--line);padding:0 14px;border-radius:10px;min-height:48px}.count{color:var(--muted);font-size:13px;margin:0 0 20px}
.list{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:22px}.card{display:flex;flex-direction:column;border:1px solid var(--line);border-radius:14px;background:var(--panel);overflow:hidden;transition:transform .2s,border-color .2s}.card:hover{transform:translateY(-3px);border-color:#766043}.story-image{display:block;aspect-ratio:16/9;background:#27241f;overflow:hidden}.story-image img{width:100%;height:100%;object-fit:cover;display:block}.story-image.no-image{display:grid;place-items:center;background:linear-gradient(140deg,#33291c,#1d1a17)}.no-image svg{width:65px;height:65px;color:#b78f50;opacity:.75}.card-body{padding:20px;display:flex;flex-direction:column;flex:1;align-items:flex-start}.meta{font-size:13px;color:var(--muted);display:flex;gap:10px;flex-wrap:wrap;align-items:center}.card h2{font:600 24px/1.25 var(--serif);margin:10px 0}.card h2 a,.hero-info h2 a{color:var(--ink)}.card h2 a:hover,.hero-info h2 a:hover{color:var(--gold)}.card p{font-size:14px;line-height:1.65;color:#c6bdaf;margin:0 0 16px;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical;overflow:hidden}.card .read-more{margin-top:auto;font-size:14px;font-weight:650}.empty{padding:28px;text-align:center;color:var(--muted);border:1px solid var(--line);border-radius:12px}.more-wrap{text-align:center;margin:30px 0}
.reader{max-width:800px;margin:auto}.crumb{display:flex;gap:10px;align-items:center;font-size:13px;color:var(--muted);margin-bottom:28px}.reader h1{font-size:clamp(34px,5.1vw,55px);margin:16px 0 24px}.reader article{padding:0 0 30px}.reader article p{font-family:var(--serif);font-size:var(--reading-size);line-height:1.86;margin:1.12em 0;color:#e8e0d2}.reader article p em{font:400 14px/1.6 system-ui;color:var(--muted)}figure{margin:27px 0 30px}figure img{display:block;width:100%;height:auto;border-radius:16px}.reader article>p:first-of-type{margin:10px 0}.reader-tools{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:12px;margin:0 0 24px;padding:10px 0;border-bottom:1px solid var(--line)}.font-tools{display:flex;gap:8px;align-items:center}.reader-tools button{border:1px solid var(--line);background:var(--panel);border-radius:8px;padding:7px 14px;color:var(--ink);font-weight:600}.reader-tools button:hover{border-color:var(--gold)}.read-progress{position:fixed;top:0;left:0;width:0;height:3px;background:var(--gold);z-index:11}.related{border-top:1px solid var(--line);padding-top:28px}.related h2{font:500 29px var(--serif)}.related .list{grid-template-columns:repeat(2,minmax(0,1fr))}.related .card h2{font-size:22px}.footer-inner{color:var(--muted);font-size:13px}footer{border-top:1px solid var(--line)}[hidden]{display:none!important}
@media(max-width:880px){.list{grid-template-columns:repeat(2,minmax(0,1fr))}.hero-story{grid-template-columns:1fr}.hero-story .story-image{aspect-ratio:16/9;min-height:0}.hero-story .hero-info{padding:24px}}
@media(max-width:590px){main{padding:26px 16px 56px}.head-inner,.footer-inner{padding:15px 16px;gap:10px}.brand{font-size:20px}nav{gap:14px}nav a{font-size:13px}.archive-head{margin-bottom:24px}.list,.related .list{grid-template-columns:1fr;gap:16px}.toolbar{grid-template-columns:1fr}.hero-story{margin-bottom:25px}.hero-info h2{font-size:28px}.card h2{font-size:23px}.reader article p{font-size:var(--reading-size);line-height:1.7}.reader h1{font-size:34px}.reader-tools{margin-bottom:16px}}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}.card{transition:none}.card:hover{transform:none}}
"""
WINTER = r"""
<script id="winter-holiday-script">
(()=>{
  // One-time New Year season, Kazakhstan UTC+5: 23 Dec 2026 through 9 Jan 2027.
  const start=Date.parse('2026-12-23T00:00:00+05:00');
  const end=Date.parse('2027-01-10T00:00:00+05:00');
  if(Date.now()<start || Date.now()>=end)return;
  const root=document.documentElement;
  root.classList.add('winter-holiday');
  const style=document.createElement('style');
  style.id='winter-holiday-style';
  style.textContent=`
    .winter-holiday header{border-bottom-color:#b18a4877;box-shadow:0 2px 19px #b88a3825}
    .winter-holiday header::after{content:"";position:absolute;left:0;right:0;bottom:-5px;height:10px;pointer-events:none;background:radial-gradient(circle at 10px 4px,#ffe9ab 0 2px,#d99d474d 3px,transparent 7px),radial-gradient(circle at 34px 6px,#c9e6dc 0 2px,#5cab9b45 3px,transparent 7px),radial-gradient(circle at 58px 4px,#efb3a3 0 2px,#a5574c44 3px,transparent 7px);background-size:72px 10px;background-repeat:repeat-x;z-index:1}
    .winter-holiday .hero{background:radial-gradient(ellipse at 10% 0%,#23443d55,transparent 48%),radial-gradient(ellipse at 91% 3%,#91652c35,transparent 48%)}
    .winter-holiday .winter-greeting{display:flex;align-items:center;gap:9px;width:fit-content;max-width:100%;margin:0 0 14px;padding:7px 13px;border:1px solid #c4a16660;border-radius:30px;background:#e6bd7710;color:#f6dca4;font:600 13px/1.4 system-ui,sans-serif;letter-spacing:.025em}
    .winter-holiday .winter-greeting::before{content:"✦";color:#ffe6a7;font-size:16px}
    .winter-holiday .winter-flakes{position:fixed;inset:0;pointer-events:none;z-index:8;overflow:hidden;contain:strict}
    .winter-holiday .winter-flake{position:absolute;top:-12vh;left:var(--x);width:var(--size);height:var(--size);border-radius:50%;background:#fff9ec;box-shadow:0 0 5px #e1e8ff55;opacity:var(--opacity);animation:winter-drift var(--duration) var(--delay) linear infinite;will-change:transform}
    @keyframes winter-drift{from{transform:translate3d(0,-5vh,0)}to{transform:translate3d(var(--drift),120vh,0)}}
    @media(max-width:600px){.winter-holiday .winter-flake:nth-child(n+13){display:none}}
    @media(prefers-reduced-motion:reduce){.winter-holiday .winter-flakes{display:none}}
  `;
  document.head.append(style);
  const intro=document.querySelector('.hero-copy, .archive-head');
  let greeting=null,flakes=null;
  if(intro){
    greeting=document.createElement('div');
    greeting.className='winter-greeting';
    greeting.textContent='С наступающим Новым годом!';
    if(Date.now()>=Date.parse('2027-01-01T00:00:00+05:00'))greeting.textContent='С Новым 2027 годом!';
    intro.prepend(greeting);
    flakes=document.createElement('div');
    flakes.className='winter-flakes';
    flakes.setAttribute('aria-hidden','true');
    for(let i=0;i<24;i++){
      const flake=document.createElement('span');
      flake.className='winter-flake';
      const duration=13+(i*7%13);
      const vars={'--x':((i*37+7)%100)+'%','--size':(2+i%3)+'px','--opacity':(0.23+(i%5)*0.08).toFixed(2),'--duration':duration+'s','--delay':(-((i*11)%duration))+'s','--drift':((i%2?1:-1)*(16+i%5*9))+'px'};
      for(const [key,value] of Object.entries(vars))flake.style.setProperty(key,value);
      flakes.append(flake);
    }
    document.body.append(flakes);
  }
  let timer;
  function update(){
    clearTimeout(timer);
    const now=Date.now();
    if(now>=end){
      root.classList.remove('winter-holiday');
      style.remove();if(greeting)greeting.remove();if(flakes)flakes.remove();
      document.removeEventListener('visibilitychange',update);
      return;
    }
    const newYear=Date.parse('2027-01-01T00:00:00+05:00');
    if(greeting&&now>=newYear)greeting.textContent='С Новым 2027 годом!';
    timer=setTimeout(update,Math.min(end-now,now<newYear?newYear-now:end-now,2147483647));
  }
  document.addEventListener('visibilitychange',update);
  update();
})();
</script>
"""

def add(node, tag, val, **attrs):
    result = ET.SubElement(node, tag, attrs)
    result.text = val
    return result

def article_markup(text):
    return "".join("<p>" + esc(p).replace("\n", "<br>") + "</p>" for p in re.split(r"\n\s*\n",text.strip()) if p.strip())

def structured_data(kind, title, description, canonical, cover=""):
    data = {
        "@context": "https://schema.org",
        "@type": kind,
        "name": title,
        "description": description[:250],
        "url": canonical,
        "inLanguage": "ru",
    }
    if kind == "CreativeWork":
        data["genre"] = "Художественный рассказ"
        data["isPartOf"] = {"@type": "WebSite", "name": TITLE, "url": BASE+"/"}
        if cover:
            data["image"] = cover
    # Do not let text in story titles or descriptions close the script element.
    payload = json.dumps(data, ensure_ascii=False).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return '<script type="application/ld+json">'+payload+'</script>'

def social_metadata(title, description, canonical, cover="", story=False):
    tags = {
        "og:type": "article" if story else "website",
        "og:site_name": TITLE,
        "og:url": canonical,
        "og:description": description[:250],
    }
    if cover:
        tags["og:image"] = cover
        tags["og:image:alt"] = "Иллюстрация к рассказу «"+title+"»"
    return "".join(f'<meta property="{key}" content="{esc(value, quote=True)}">' for key,value in tags.items()) + (
        '<meta name="twitter:card" content="summary_large_image">' if cover else '<meta name="twitter:card" content="summary">'
    )

def layout(title, description, inner, canonical, cover="", story=False):
    return (
        '<!doctype html><html lang="ru"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width, initial-scale=1"><meta name="theme-color" content="#141311">'
        '<link rel="icon" type="image/png" sizes="64x64" href="/favicon.png">'
        f'<title>{esc(title)} — {TITLE}</title><meta name="description" content="{esc(description[:250], quote=True)}">'
        f'<link rel="canonical" href="{esc(canonical, quote=True)}"><meta property="og:title" content="{esc(title, quote=True)}">'
        + social_metadata(title, description, canonical, cover, story)
        + structured_data("CreativeWork" if story else "CollectionPage", title, description, canonical, cover)
        + f'<link rel="alternate" type="application/rss+xml" title="{TITLE}" href="{BASE}/dzen.xml"><style>{CSS}{SOCIAL_CSS}{CLOCK_CSS}</style></head>'
        f'<body><header><div class="head-inner"><a class="brand" href="/">Дневники <em>памяти</em></a>{CLOCK_HTML}<nav aria-label="Основная навигация"><a href="/">Видео</a><a class="active" href="/read/" aria-current="page">Истории</a>{SOCIAL_HEADER}</nav></div></header><main>{inner}</main>'
        f'<footer><div class="footer-inner"><span>© Дневники памяти<br><small>Все права защищены автором.</small></span><nav aria-label="Социальные сети и ссылки">{SOCIAL_FOOTER}</nav></div></footer>{WINTER}{CLOCK_JS}</body></html>'
    )

BOOK = '<svg viewBox="0 0 64 64" fill="none" stroke="currentColor" stroke-width="2" stroke-linejoin="round" aria-hidden="true"><path d="M32 18c-8-7-18-8-26-4v34c9-4 18-3 26 4 8-7 17-8 26-4V14c-8-4-18-3-26 4zm0 0v34M12 22c5-1 10 0 14 3m12 0c4-3 9-4 14-3M12 31c5-1 10 0 14 3m12 0c4-3 9-4 14-3"/></svg>'

def date_label(date):
    return date.astimezone(dt.timezone(dt.timedelta(hours=5))).strftime("%d.%m.%Y")

def reading_time(text):
    return max(1, (len(text.split())+189)//190)

def cover_for(row):
    slug,date,title,description,story,image,ext,mime = row
    return BASE+"/read/covers/"+slug+"."+ext if image else ""

def thumbnail(row, eager=False):
    slug,date,title,description,story,image,ext,mime = row
    cover = cover_for(row)
    if cover:
        return f'<a class="story-image" href="{slug}.html" aria-label="{esc(title, quote=True)}"><img loading="{"eager" if eager else "lazy"}" decoding="async" src="{cover}" alt=""></a>'
    return f'<a class="story-image no-image" href="{slug}.html" aria-label="{esc(title, quote=True)}">{BOOK}</a>'

def meta_for(row):
    _,date,_,_,story,*_ = row
    return f'<div class="meta"><time datetime="{date.isoformat()}">{date_label(date)}</time><span aria-hidden="true">·</span><span>{reading_time(story)} мин чтения</span></div>'

def card_for(row):
    slug,date,title,description,story,*_ = row
    return f'<article class="card" data-date="{date.isoformat()}">{thumbnail(row)}<div class="card-body">{meta_for(row)}<h2><a href="{slug}.html">{esc(title)}</a></h2><p>{esc(description[:250])}</p><a class="read-more" href="{slug}.html" aria-label="Читать: {esc(title, quote=True)}">Читать рассказ →</a></div></article>'

def hero_for(row):
    slug,date,title,description,*_ = row
    return f'<section class="hero-story">{thumbnail(row,True)}<div class="hero-info"><span class="eyebrow">Свежая история</span><h2><a href="{slug}.html">{esc(title)}</a></h2><p>{esc(description[:300])}</p>{meta_for(row)}<a class="button" href="{slug}.html">Читать рассказ →</a></div></section>'

ARCHIVE_JS = """
<script>
(()=>{const list=document.querySelector('.list'),cards=[...list.querySelectorAll('.card')],search=document.querySelector('#story-search'),sort=document.querySelector('#story-sort'),more=document.querySelector('#show-more'),count=document.querySelector('#story-count'),empty=document.querySelector('#story-empty'),hero=document.querySelector('.hero-story');let limit=12;function render(){const q=search.value.trim().toLocaleLowerCase('ru-RU');const ordered=sort.value==='old'?[...cards].reverse():cards;const matches=ordered.filter(c=>c.querySelector('.card-body').textContent.toLocaleLowerCase('ru-RU').includes(q));const visible=new Set(matches.slice(0,limit));for(const c of ordered){list.append(c);c.hidden=!visible.has(c)}count.textContent='Найдено рассказов: '+matches.length;empty.hidden=matches.length!==0;more.hidden=matches.length<=limit;if(hero)hero.hidden=!!q||sort.value==='old'}search.addEventListener('input',()=>{limit=12;render()});sort.addEventListener('change',()=>{limit=12;render()});more.addEventListener('click',()=>{limit+=12;render()});render()})();
</script>
"""
READER_JS = """
<script>
(()=>{let size=19;const root=document.documentElement,up=document.querySelector('#font-up'),down=document.querySelector('#font-down'),share=document.querySelector('#share'),progress=document.querySelector('.read-progress');function resize(delta){size=Math.max(16,Math.min(28,size+delta));root.style.setProperty('--reading-size',size+'px');down.disabled=size<=16;up.disabled=size>=28}up.onclick=()=>resize(1);down.onclick=()=>resize(-1);share.onclick=async()=>{try{if(navigator.share){await navigator.share({title:document.title,url:location.href});return}await navigator.clipboard.writeText(location.href);share.textContent='Ссылка скопирована'}catch(e){if(e.name!=='AbortError')share.textContent='Скопируйте адрес страницы'}};function scroll(){const article=document.querySelector('.reader article'),end=article.offsetTop+article.offsetHeight-window.innerHeight;const v=end>0?Math.min(100,Math.max(0,100*window.scrollY/end)):100;progress.style.width=v+'%'}addEventListener('scroll',scroll,{passive:true});addEventListener('resize',scroll);scroll()})();
</script>
"""

COMMENTS_HTML = r"""
<style>
.comments-panel{margin:12px 0 46px;padding:26px;background:var(--panel);border:1px solid var(--line);border-radius:16px}
.comments-panel h2{font:600 clamp(25px,4vw,34px)/1.2 var(--serif);margin:0 0 8px;color:var(--ink)}
.comments-panel .comments-intro,.comments-panel .comments-note{font:14px/1.55 system-ui,sans-serif;color:var(--muted);margin:0 0 18px}
.comments-form{display:grid;gap:12px;margin:18px 0 24px}
.comments-form label{font-size:14px;font-weight:600;display:grid;gap:6px}
.comments-form input,.comments-form textarea{background:var(--bg);border:1px solid var(--line);border-radius:9px;padding:12px;color:var(--ink);width:100%;font:16px/1.5 system-ui,sans-serif}
.comments-form input{max-width:360px}.comments-form textarea{min-height:130px;resize:vertical}
.comments-form :focus-visible{outline:2px solid var(--gold);outline-offset:2px}
.comments-panel button{font:600 14px/1.4 system-ui,sans-serif}
.comments-send{border:1px solid var(--gold);background:var(--gold);color:#20180d;border-radius:9px;padding:12px 18px;width:fit-content}
.comments-action{background:transparent;border:0;color:var(--gold);padding:8px 0;text-align:left}
.comments-actions{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap;border-top:1px solid var(--line);padding-top:12px}
.comments-status{font-size:14px;color:var(--muted);overflow-wrap:anywhere}
.comments-result{min-height:22px;font:14px/1.5 system-ui,sans-serif;color:var(--gold);margin:0}
.comments-list{display:grid;gap:14px;margin-top:15px}
.comments-entry{border:1px solid var(--line);border-radius:12px;background:var(--bg);padding:15px;min-width:0}
.comments-entry.is-reply{margin-left:clamp(8px,4vw,28px);border-left:2px solid var(--gold)}
.comments-byline{display:flex;gap:8px 14px;align-items:baseline;flex-wrap:wrap;overflow-wrap:anywhere}
.comments-byline strong{color:var(--ink);font-size:15px}.comments-byline time{font-size:12px;color:var(--muted)}
.comments-message{white-space:pre-wrap;overflow-wrap:anywhere;margin:8px 0;color:var(--ink);font:16px/1.6 system-ui,sans-serif}
.comments-parent{font-size:12px;color:var(--muted);margin:5px 0 0;overflow-wrap:anywhere}
.comments-replying{display:flex;justify-content:space-between;gap:12px;align-items:center;background:var(--bg);border-left:2px solid var(--gold);border-radius:5px;padding:7px 12px;font-size:13px;overflow-wrap:anywhere}
.comments-trap{position:absolute;left:-10000px;width:1px;height:1px;overflow:hidden}
@media(max-width:590px){.comments-panel{padding:18px 14px}.comments-send{width:100%}.comments-entry{padding:12px}}
</style>
<section class="comments-panel" id="comments" aria-labelledby="comments-title" data-story="__STORY_ID__">
<h2 id="comments-title">Обсудим историю?</h2>
<p class="comments-intro">Поделитесь впечатлениями. Регистрация не требуется.</p>
<form class="comments-form" id="comments-form">
<label>Ваше имя или псевдоним<input id="comments-name" required maxlength="40" autocomplete="nickname" placeholder="Как к вам обращаться?"></label>
<div class="comments-replying" id="comments-replying" hidden><span id="comments-reply-name"></span><button class="comments-action" id="comments-cancel" type="button">Отменить</button></div>
<label>Комментарий<textarea id="comments-text" required maxlength="2000" placeholder="Что вы думаете об этой истории?"></textarea></label>
<div class="comments-trap" aria-hidden="true"><label>Оставьте пустым<input id="comments-honeypot" tabindex="-1" autocomplete="off"></label></div>
<p class="comments-note">Комментарий появится после проверки автором. Не указывайте личные данные. <a href="https://vasilevvictor96-crypto.github.io/privacy.html">Конфиденциальность</a></p>
<button class="comments-send" id="comments-send" type="submit" disabled>Отправить комментарий</button>
<p id="comments-result" class="comments-result" role="status" aria-live="polite"></p>
</form>
<div class="comments-actions"><h3 style="margin:0;font:600 20px/1.3 var(--serif)">Комментарии читателей</h3><button type="button" class="comments-action" id="comments-refresh">Обновить</button></div>
<p class="comments-status" id="comments-status" role="status" aria-live="polite">Комментарии загрузятся при открытии раздела.</p>
<div class="comments-list" id="comments-list"></div>
<button type="button" class="comments-action" id="comments-more" hidden>Показать ещё комментарии</button>
<noscript><p>Для отправки комментариев необходимо включить JavaScript.</p></noscript>
</section>
<script type="module" id="story-comments-script">
const root=document.getElementById('comments');
const by=id=>document.getElementById(id);
const storyId=root.dataset.story;
const form=by('comments-form'),send=by('comments-send'),status=by('comments-status'),result=by('comments-result'),list=by('comments-list'),more=by('comments-more'),refresh=by('comments-refresh'),nameInput=by('comments-name'),textInput=by('comments-text'),replying=by('comments-replying');
const config={apiKey:"AIzaSyB0o3Wsdg9rVDXuGZ_WCvZ6szFc_jvlVIA",authDomain:"dnevniki-pamyati-comments.firebaseapp.com",projectId:"dnevniki-pamyati-comments",appId:"1:738010472475:web:05c79a5006052808ca58be",messagingSenderId:"738010472475"};
const sdk="https://www.gstatic.com/firebasejs/13.5.1/";
let api,auth,db,initPromise,busy=false,loading=false,cursor=null,parentId='',lastSent=0,ready=false;
const entries=new Map(),pageSize=40;
const fmt=new Intl.DateTimeFormat('ru-RU',{dateStyle:'medium',timeStyle:'short'});
function elem(tag,cls,value){const node=document.createElement(tag);if(cls)node.className=cls;if(value!==undefined)node.textContent=value;return node}
function setReply(id,name){parentId=id;replying.hidden=!id;by('comments-reply-name').textContent=id?'Ответ для '+name:'';if(id)textInput.focus()}
by('comments-cancel').addEventListener('click',()=>setReply('',''));
function render(){
  const rows=[...entries.values()].sort((a,b)=>(b.createdAt?.toMillis?.()||0)-(a.createdAt?.toMillis?.()||0));
  list.replaceChildren();
  for(const row of rows){
    const node=elem('div','comments-entry'+(row.parentId?' is-reply':''));
    const head=elem('div','comments-byline');
    head.append(elem('strong','',String(row.name||'Читатель')));
    if(row.createdAt?.toDate){const date=row.createdAt.toDate();const time=elem('time','',fmt.format(date));time.dateTime=date.toISOString();head.append(time)}
    node.append(head);
    if(row.parentId){const p=entries.get(row.parentId);node.append(elem('p','comments-parent',p?'В ответ на комментарий '+p.name:'Ответ на комментарий'))}
    node.append(elem('p','comments-message',String(row.text||'')));
    const reply=elem('button','comments-action','Ответить');reply.type='button';reply.addEventListener('click',()=>setReply(row.id,row.name||'Читатель'));node.append(reply);list.append(node);
  }
  status.textContent=rows.length?'':'Пока нет комментариев. Станьте первым!';
}
async function init(){
  if(initPromise)return initPromise;
  initPromise=(async()=>{
    const [appSdk,authSdk,fsSdk]=await Promise.all([import(sdk+'firebase-app.js'),import(sdk+'firebase-auth.js'),import(sdk+'firebase-firestore.js')]);
    const app=appSdk.initializeApp(config);
    api={...authSdk,...fsSdk};auth=api.getAuth(app);db=api.getFirestore(app);
  })().catch(e=>{initPromise=null;throw e});
  return initPromise;
}
async function load(reset=true){
  if(loading)return;
  loading=true;refresh.disabled=true;more.disabled=true;
  status.textContent='Загружаем комментарии…';
  try{
    await init();
    const filters=[api.where('storyId','==',storyId),api.where('approved','==',true),api.limit(pageSize)];
    if(!reset&&cursor)filters.push(api.startAfter(cursor));
    const snapshot=await api.getDocsFromServer(api.query(api.collection(db,'comments'),...filters));
    if(reset)entries.clear();
    for(const doc of snapshot.docs)entries.set(doc.id,{...doc.data(),id:doc.id});
    cursor=snapshot.docs.at(-1)||null;
    more.hidden=snapshot.size<pageSize;
    ready=true;send.disabled=busy;render();
  }catch(e){
    status.textContent='Не удалось загрузить комментарии. Нажмите «Обновить», чтобы попробовать ещё раз.';
    console.warn('Comments load:',e.code||e.message);
    if(!ready)send.disabled=true;
  }finally{loading=false;refresh.disabled=false;more.disabled=false}
}
refresh.addEventListener('click',()=>load());more.addEventListener('click',()=>load(false));
form.addEventListener('submit',async e=>{
  e.preventDefault();
  if(busy||!ready)return;
  const name=nameInput.value.trim(),message=textInput.value.trim();
  if(!name||!message||name.length>40||message.length>2000){result.textContent='Заполните имя и комментарий.';return}
  if(by('comments-honeypot').value){result.textContent='Не удалось отправить сообщение.';return}
  if(Date.now()-lastSent<60000){result.textContent='Подождите минуту перед следующим комментарием.';return}
  if(!navigator.onLine){result.textContent='Нет соединения с интернетом.';return}
  busy=true;send.disabled=true;result.textContent='Отправляем…';
  try{
    await init();await auth.authStateReady();
    const user=auth.currentUser||(await api.signInAnonymously(auth)).user;
    const comment=api.doc(api.collection(db,'comments'));
    const rate=api.doc(db,'commentRate',user.uid);
    const batch=api.writeBatch(db);
    batch.set(comment,{uid:user.uid,storyId,name,text:message,createdAt:api.serverTimestamp(),approved:false,parentId});
    batch.set(rate,{at:api.serverTimestamp(),commentId:comment.id});
    await batch.commit();
    lastSent=Date.now();textInput.value='';setReply('','');
    result.textContent='Спасибо! Комментарий отправлен на модерацию и появится после одобрения.';
  }catch(e){
    result.textContent=e.code==='permission-denied'?'Отправка не разрешена. Если вы недавно писали комментарий, подождите минуту и попробуйте снова.':'Не удалось отправить. Проверьте интернет и попробуйте ещё раз.';
    console.warn('Comments submit:',e.code||e.message);
  }finally{busy=false;send.disabled=!ready}
});
if('IntersectionObserver' in window){
  const observer=new IntersectionObserver(items=>{if(items.some(item=>item.isIntersecting)){observer.disconnect();load()}},{rootMargin:'400px'});
  observer.observe(root);
}else load();
</script>
"""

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
    # Reuse the exact homepage favicon for the story archive and every article.
    homepage = (OUT / 'index.html').read_text(encoding='utf-8')
    icon = re.search(r'<link rel="icon"[^>]*href="data:image/png;base64,([^"]+)"', homepage)
    if icon:
        (OUT / 'favicon.png').write_bytes(base64.b64decode(icon.group(1), validate=True))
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
    for position,row in enumerate(sorted_rows):
        slug,date,title,description,story,image,ext,mime = row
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
        tools = '<div class="reader-tools"><div class="font-tools"><span class="meta">Размер текста</span><button id="font-down" type="button" aria-label="Уменьшить текст">А−</button><button id="font-up" type="button" aria-label="Увеличить текст">А+</button></div><button id="share" type="button">Поделиться</button></div>'
        nearby = [r for r in sorted_rows if r[0] != slug]
        related_rows = nearby[position:position+2] or nearby[:2]
        related = '<section class="related"><h2>Ещё истории</h2><div class="list">'+''.join(card_for(r) for r in related_rows)+'</div></section>' if related_rows else ''
        web_formatted = '<p><em>Художественный рассказ</em></p>' + figure + '<div id="story-text">' + article_markup(story) + '</div>' + signature
        body = f'<div class="read-progress" aria-hidden="true"></div><div class="reader"><nav class="crumb"><a href="/read/">← Все истории</a></nav><article>{meta_for(row)}<h1>{esc(title)}</h1>{tools}{web_formatted}</article>'+COMMENTS_HTML.replace('__STORY_ID__', esc(slug, quote=True))+related+'</div>'+READER_JS
        (read/(slug+".html")).write_text(layout(title,description,body,url,cover,story=True),encoding="utf-8")
        cards.append(card_for(row))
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
    archive = ('<section class="archive-head"><h1>Истории, которые остаются с нами</h1><p>Рассказы о жизни, любви и судьбах людей. Выберите историю для чтения.</p></section>'
        + hero_for(sorted_rows[0])
        + '<div class="toolbar"><label class="search"><svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="10" cy="10" r="6.5"/><path d="m15 15 5 5"/></svg><input id="story-search" type="search" placeholder="Поиск по названию и сюжету" aria-label="Поиск рассказов"></label><select id="story-sort" aria-label="Сортировка"><option value="new">Сначала новые</option><option value="old">Сначала старые</option></select></div>'
        + f'<p class="count" id="story-count" aria-live="polite" hidden>Рассказов: {len(cards)}</p><div class="list">'+"".join(cards)+'</div><div id="story-empty" class="empty" hidden>Ничего не найдено. Попробуйте другой запрос.</div><div class="more-wrap"><button id="show-more" class="button outline" type="button" hidden>Показать ещё</button></div>'+ARCHIVE_JS)
    (read/"index.html").write_text(layout("Жизненные истории — читать рассказы","Оригинальные художественные рассказы о семье, любви, родителях, детях и судьбах людей. Читайте бесплатно: выбирайте новую историю или найдите рассказ в архиве.",archive,BASE+"/read/"),encoding="utf-8")

    # List only public canonical reading pages that were actually generated.
    sitemap_ns = "http://www.sitemaps.org/schemas/sitemap/0.9"
    sitemap = ET.Element("urlset", {"xmlns": sitemap_ns})
    for url in [BASE+"/", BASE+"/read/"] + [BASE+"/read/"+r[0]+".html" for r in sorted_rows]:
        add(ET.SubElement(sitemap, "url"), "loc", url)
    ET.indent(sitemap, space="  ")
    ET.ElementTree(sitemap).write(OUT/"sitemap.xml", encoding="utf-8", xml_declaration=True)
    (OUT/"robots.txt").write_text("User-agent: *\nAllow: /\nSitemap: "+BASE+"/sitemap.xml\n", encoding="utf-8")
    ET.indent(rss,space="  ")
    ET.ElementTree(rss).write(OUT/"dzen.xml",encoding="utf-8",xml_declaration=True)
    index = OUT/"index.html"
    content = index.read_text(encoding="utf-8")
    # Search crawlers need a stable, crawlable favicon URL, not an inline data URI.
    if icon:
        content = re.sub(r'(<link rel="icon"[^>]*href=")data:image/png;base64,[^"]+(")', r'\g<1>/favicon.png\2', content, count=1)
    home_title = "Дневники памяти — жизненные истории, читать и смотреть"
    home_description = "Бесплатные оригинальные художественные рассказы о жизни, семье, любви и человеческих судьбах. Читайте новые истории и смотрите видео «Дневники памяти»."
    content = re.sub(r"<title>.*?</title>", f"<title>{esc(home_title)}</title>", content, count=1)
    content = re.sub(r'<meta name="description" content="[^"]*">', f'<meta name="description" content="{esc(home_description, quote=True)}">', content, count=1)
    content = re.sub(r'<meta property="og:title" content="[^"]*">', f'<meta property="og:title" content="{esc(home_title, quote=True)}">', content, count=1)
    content = re.sub(r'<meta property="og:description" content="[^"]*">', "", content, count=1)
    content = content.replace("</head>", f'<link rel="canonical" href="{BASE}/">'+social_metadata(home_title, home_description, BASE+"/")+structured_data("WebSite", TITLE, home_description, BASE+"/")+"</head>", 1)
    latest_links = "".join(f'<li><a href="/read/{r[0]}.html">{esc(r[2])}</a></li>' for r in sorted_rows[:3])
    latest_section = '<section class="container latest-reading"><h2>Новые рассказы для чтения</h2><ul>'+latest_links+'</ul><a class="btn btn-outline" href="/read/">Все рассказы →</a></section>'
    content = content.replace('<section class="container catalog" id="stories">', latest_section+'<section class="container catalog" id="stories">', 1)
    content = content.replace("</head>",f'<link rel="alternate" type="application/rss+xml" title="{TITLE}" href="{BASE}/dzen.xml"></head>',1)
    content = content.replace('<a href="#stories">Все истории</a>','<a href="#stories">Видео</a><a href="/read/">Истории</a>',1)
    content = content.replace('<div class="actions"><a class="btn btn-gold"','<div class="actions"><a class="btn btn-outline" href="/read/">Читать рассказы</a><a class="btn btn-gold"',1)
    content = content.replace("</style>", SOCIAL_CSS + CLOCK_CSS + ".latest-reading{padding-top:24px;padding-bottom:24px}.latest-reading h2{font:700 28px/1.2 Georgia,serif;margin:0 0 12px}.latest-reading ul{padding-left:20px;margin:0 0 16px}.latest-reading li{margin:8px 0}.latest-reading li a{color:var(--gold);text-decoration:underline;text-underline-offset:3px}" + "</style>", 1)
    content = content.replace('<nav class="nav" aria-label="Основная навигация">', CLOCK_HTML + '\n<nav class="nav" aria-label="Основная навигация">', 1)
    content = content.replace(f'<a href="{TG}" target="_blank" rel="noopener">Telegram</a>', SOCIAL_HEADER, 1)
    content = content.replace(f'<a href="{YT}" target="_blank" rel="noopener">YouTube ↗</a><a href="{TG}" target="_blank" rel="noopener">Telegram ↗</a>', SOCIAL_FOOTER, 1)
    content = content.replace('</span> Дневники памяти</span><div class="footer-links">', '</span> Дневники памяти<br><small>Все права защищены автором.</small></span><div class="footer-links">', 1)
    content = content.replace("</body>", WINTER + CLOCK_JS + "</body>", 1)
    index.write_text(content,encoding="utf-8")
    print(f"Built {len(cards)} story pages and {feed_count} RSS items")

if __name__ == "__main__":
    main()
