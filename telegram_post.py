"""Publish one hourly post or announce fresh uploads to the configured channel.
No secret is ever written to disk or printed. Requires TELEGRAM_BOT_TOKEN.
"""
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

CHANNEL = "@dnevniki_pamyati_stories"
YOUTUBE_ID = "UCqu_KIcRv6eACRm7KANhc5Q"
CUTOFF = dt.datetime.fromisoformat("2026-12-22T00:00:00+05:00")
STATE = Path("telegram-state.json")
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
STORIES = Path("telegram_stories")
FOOTER = "\n\nБольше интересных рассказов вы можете посмотреть на нашем YouTube-канале и на нашем сайте. Подписывайтесь, чтобы не пропустить новые истории!\n\n🎬 Наш YouTube: https://www.youtube.com/channel/" + YOUTUBE_ID + "\n🌐 Наш сайт: https://dnevniki-pamyati.2bd.net/"

class ApiError(Exception): pass

def api(method, fields):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token: raise ApiError("Не задан секрет TELEGRAM_BOT_TOKEN.")
    try:
        url = "https://api.telegram.org/bot" + token + "/" + method
        req = urllib.request.Request(url, data=json.dumps(fields, ensure_ascii=False).encode(), headers={"Content-Type":"application/json"})
        with urllib.request.urlopen(req, timeout=30) as r:
            data = json.load(r)
        if not data.get("ok"): raise ApiError(method + ": Telegram отклонил запрос.")
        return data["result"]
    except ApiError: raise
    except Exception as e:
        # Не печатать URL или исключение: они могут содержать токен.
        raise ApiError(method + ": запрос к Telegram не выполнен (" + type(e).__name__ + ").") from None

def check_target():
    me = api("getMe", {})
    chat = api("getChat", {"chat_id": CHANNEL})
    if chat.get("type") != "channel" or chat.get("username", "").casefold() != CHANNEL[1:].casefold() or "Дневники памяти" not in chat.get("title", ""):
        raise ApiError("Канал не совпадает с заданным. Публикация остановлена.")
    member = api("getChatMember", {"chat_id": chat["id"], "user_id": me["id"]})
    if member.get("status") != "administrator" or not member.get("can_post_messages"):
        raise ApiError("Дайте боту право публиковать сообщения в канале.")
    return chat["id"]

def fetch_rss():
    url = "https://www.youtube.com/feeds/videos.xml?channel_id="+YOUTUBE_ID
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"Mozilla/5.0"}),timeout=25) as r:
        root = ET.fromstring(r.read())
    if root.findtext("yt:channelId",namespaces=NS) not in (YOUTUBE_ID, YOUTUBE_ID[2:]):
        raise RuntimeError("Лента YouTube не совпадает с указанным каналом.")
    result = []
    for e in root.findall("a:entry",NS):
        vid=e.findtext("yt:videoId",namespaces=NS)
        title=e.findtext("a:title",namespaces=NS)
        published=e.findtext("a:published",namespaces=NS)
        if e.findtext("yt:channelId",namespaces=NS) == YOUTUBE_ID and vid and re.fullmatch(r"[A-Za-z0-9_-]{11}",vid) and title and published:
            result.append((dt.datetime.fromisoformat(published.replace("Z","+00:00")),vid,title))
    if not result: raise RuntimeError("Лента YouTube пуста; публикация отменена.")
    return sorted(result)

def fetch_feed():
    if os.environ.get("YOUTUBE_API_KEY", "").strip():
        try:
            from update_catalog import full_archive
            videos, _ = full_archive()
            result = [(dt.datetime.fromisoformat(v["published"].replace("Z","+00:00")), v["id"], v["title"])
                      for v in videos]
            print("Проверен полный публичный каталог YouTube.")
            return sorted(result)
        except Exception:
            print("YouTube API недоступен; проверяю RSS.")
    return fetch_rss()

def load():
    if STATE.exists(): return json.loads(STATE.read_text(encoding="utf-8"))
    return {"announced": [], "fallback_index":0, "last_slot":None, "pending":None}

def persist(s, message):
    STATE.write_text(json.dumps(s,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    subprocess.run(["git","add",str(STATE)],check=True)
    subprocess.run(["git","commit","-m",message],check=True)
    subprocess.run(["git","pull","--rebase","origin","main"],check=True)
    subprocess.run(["git","push","origin","HEAD:main"],check=True)

def public_history():
    # Bot API не выдаёт историю канала, используем публичную страницу, если доступна.
    try:
        with urllib.request.urlopen("https://t.me/s/"+CHANNEL[1:],timeout=15) as r:
            return r.read().decode("utf-8",errors="replace")
    except Exception: return ""

def format_story(body):
    title, _, rest = body.strip().partition("\n")
    return title + "\n\nХудожественный рассказ\n\n" + rest.strip() + FOOTER

def update_first_story_footer(s, chat_id):
    # Known bot-authored story, confirmed as message 4 in the prior run.
    name = "20261222T16-seed.txt"
    if s.get("seed_footer_updated") or name not in s.get("published_stories", []):
        return
    path = STORIES / name
    if not path.exists():
        return
    message = format_story(path.read_text(encoding="utf-8"))
    try:
        result = api("editMessageText", {"chat_id": chat_id, "message_id": 4, "text": message,
                                       "link_preview_options": {"is_disabled": False}})
        if result.get("chat", {}).get("id") != chat_id or result.get("message_id") != 4:
            raise ApiError("Редактирование не подтверждено.")
    except ApiError:
        print("Не удалось подтвердить обновление ранее опубликованного рассказа.")
        return
    s["seed_footer_updated"] = True
    persist(s, "Confirm footer update on original Telegram story")
    print("Обновлён текст опубликованного рассказа: 4")

def next_story(s, history):
    used = set(s.get("published_stories", []))
    for path in sorted(STORIES.glob("*.txt")):
        if path.name in used:
            continue
        body = path.read_text(encoding="utf-8").strip()
        title = body.splitlines()[0] if body else ""
        if not title or len(body) < 2200 or len(body) > 3650:
            print("Пропускаю файл с недопустимой длиной:", path.name)
            continue
        if title in history:
            s.setdefault("published_stories", []).append(path.name)
            persist(s, "Record already visible Telegram story")
            continue
        message = format_story(body)
        if len(message.encode("utf-16-le")) // 2 > 4096:
            print("Пропускаю слишком длинный текст:", path.name)
            continue
        return path.name, message
    return None

def reserve_and_send(s, chat_id, key, message, slot, fallback=False, story=False):
    # Reserve and persist before sending so retries cannot duplicate ambiguous delivery.
    if story:
        s.setdefault("published_stories", []).append(key)
        s["last_story_slot"] = slot
    elif fallback: s["fallback_index"]+=1
    else: s["announced"].append(key)
    s["last_slot"]=slot
    s["pending"]={"key":key,"sha256":hashlib.sha256(message.encode()).hexdigest()}
    persist(s,"Reserve Telegram publication")
    result=api("sendMessage",{"chat_id":chat_id,"text":message,"link_preview_options":{"is_disabled":False}})
    if result.get("chat",{}).get("id") != chat_id or not result.get("message_id"):
        raise ApiError("Сообщение отправлено, но подтверждение получателя не совпало.")
    s["pending"]=None
    s["last_message_id"]=result["message_id"]
    persist(s,"Confirm Telegram publication")
    print("Публикация подтверждена Telegram:",result["message_id"])

def main():
    chat=check_target()
    try:
        feed=fetch_feed()
    except Exception:
        print("Не удалось проверить новые видео; продолжаю публикацию рассказа.")
        feed=[]
    s=load()
    if s.get("pending"):
        raise RuntimeError("Предыдущая доставка не подтверждена; проверьте канал вручную и очистите поле pending в telegram-state.json. Автоматически повторно не отправляю.")
    update_first_story_footer(s, chat)
    slot=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
    history=public_history()
    new=[(vid,title) for date,vid,title in feed if date>CUTOFF and vid not in s["announced"] and vid not in history]
    if new:
        for vid,title in new:
            teaser = ("Всего пять дней после свадьбы — и надежды на счастливую семейную жизнь рушатся. "
                      "Но самое неожиданное героиня узнаёт о собственной матери. Какая правда скрывалась за её молчанием?"
                      if vid == "2tY1CveoHJ0" else
                      "У каждой судьбы есть момент, после которого всё меняется. Узнайте, чем закончится эта история.")
            msg="🎬 Новая история на нашем YouTube\n\n"+title+"\n\n"+teaser+"\n\nСмотреть полностью: https://youtu.be/"+vid+FOOTER
            reserve_and_send(s,chat,vid,msg,slot)
    if s.get("last_story_slot") != slot:
        story = next_story(s, history)
        if story:
            key, message = story
            reserve_and_send(s,chat,key,message,slot,story=True)
        else:
            print("В очереди пока нет новых больших рассказов.")
    else:
        print("В этот час большой рассказ уже опубликован.")

if __name__=="__main__":
    main()
