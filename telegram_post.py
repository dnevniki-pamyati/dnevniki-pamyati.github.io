"""Publish one hourly post or announce fresh uploads to the configured channel.
No secret is ever written to disk or printed. Requires TELEGRAM_BOT_TOKEN.
"""
import base64
import datetime as dt
import hashlib
from html.parser import HTMLParser
import json
import os
import re
import subprocess
import time
import socket
import urllib.error
import uuid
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
FOOTER = "\n\nБольше интересных рассказов вы можете посмотреть на нашем YouTube-канале и на нашем сайте. Подписывайтесь, чтобы не пропустить новые истории!\n\n🎬 Наш YouTube: https://www.youtube.com/channel/" + YOUTUBE_ID + "\n🌐 Наш сайт: https://dnevniki-pamyati.github.io/"

GREETINGS = [
    "Здравствуйте, дорогие читатели! Добро пожаловать на наш канал «Дневники памяти».",
    "Приветствуем вас! Добро пожаловать на наш канал «Дневники памяти».",
    "Дорогие друзья, здравствуйте! Добро пожаловать на наш канал «Дневники памяти».",
    "Рады вас видеть! Добро пожаловать на наш канал «Дневники памяти»."
]

def welcome(key):
    return GREETINGS[int(hashlib.sha256(key.encode()).hexdigest()[:8], 16) % len(GREETINGS)]

class ApiError(Exception): pass
class RetryableSendError(ApiError): pass
class RecoveryNeedsReview(RuntimeError): pass

STORY_PART_DELAY_SECONDS = 180
STORY_IMMEDIATE_MESSAGES = 2
STORY_FILE_RE = r"\d{8}T\d{2}(?:-[A-Za-z0-9_-]{1,40})?\.(?:json|txt)"
REQUEST_ID_RE = r"(?:[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}|github-[0-9]+)"

def definitely_unsent(error):
    return ((isinstance(error, urllib.error.HTTPError) and error.code == 429)
            or (isinstance(error, urllib.error.URLError)
                and isinstance(error.reason, (socket.gaierror, ConnectionRefusedError))))

def telegram_request(req, timeout):
    # Retry only failures known to have occurred before Telegram accepted a send.
    # Never blindly retry an ambiguous timeout or server error.
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                try:
                    retry = int(json.load(e).get("parameters", {}).get("retry_after", 3))
                except Exception:
                    retry = 3
                if retry > 30:
                    raise
                time.sleep(max(1, retry))
                continue
            raise
        except urllib.error.URLError as e:
            if attempt < 2 and isinstance(e.reason, (socket.gaierror, ConnectionRefusedError)):
                time.sleep(2 ** (attempt + 1))
                continue
            raise


def api(method, fields):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token: raise ApiError("Не задан секрет TELEGRAM_BOT_TOKEN.")
    try:
        url = "https://api.telegram.org/bot" + token + "/" + method
        req = urllib.request.Request(url, data=json.dumps(fields, ensure_ascii=False).encode(), headers={"Content-Type":"application/json"})
        data = telegram_request(req, 30)
        if not data.get("ok"): raise ApiError(method + ": Telegram отклонил запрос.")
        return data["result"]
    except ApiError: raise
    except Exception as e:
        # Не печатать URL или исключение: они могут содержать токен.
        kind = RetryableSendError if definitely_unsent(e) else ApiError
        raise kind(method + ": запрос к Telegram не выполнен (" + type(e).__name__ + ").") from None

def api_photo(chat_id, photo, caption):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token: raise ApiError("Не задан секрет TELEGRAM_BOT_TOKEN.")
    if len(caption.encode("utf-16-le")) // 2 > 1024:
        raise ApiError("Подпись изображения превышает допустимую длину.")
    boundary = "TelegramStory" + uuid.uuid4().hex
    parts = []
    for key, value in {"chat_id": str(chat_id), "caption": caption}.items():
        parts.append(("--"+boundary+"\r\nContent-Disposition: form-data; name=\""+key+"\"\r\n\r\n"+value+"\r\n").encode("utf-8"))
    png = photo.startswith(b"\x89PNG\r\n\x1a\n")
    ext, mime = ("png", "image/png") if png else ("jpg", "image/jpeg")
    parts.append(("--"+boundary+"\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"story."+ext+"\"\r\nContent-Type: "+mime+"\r\n\r\n").encode())
    parts.extend([photo, ("\r\n--"+boundary+"--\r\n").encode()])
    try:
        url = "https://api.telegram.org/bot"+token+"/sendPhoto"
        req = urllib.request.Request(url, data=b"".join(parts),
                    headers={"Content-Type": "multipart/form-data; boundary="+boundary})
        result = telegram_request(req, 45)
        if not result.get("ok"): raise ApiError("Telegram отклонил изображение.")
        return result["result"]
    except ApiError: raise
    except Exception as e:
        kind = RetryableSendError if definitely_unsent(e) else ApiError
        raise kind("sendPhoto: запрос не выполнен ("+type(e).__name__+").") from None

def valid_photo(data):
    return 100 < len(data) <= 9_000_000 and (data.startswith(b"\xff\xd8\xff") or data.startswith(b"\x89PNG\r\n\x1a\n"))

def video_photo(vid):
    if not re.fullmatch(r"[A-Za-z0-9_-]{11}", vid): return None
    for quality in ("maxresdefault", "hqdefault"):
        try:
            with urllib.request.urlopen("https://i.ytimg.com/vi/"+vid+"/"+quality+".jpg", timeout=20) as r:
                data = r.read(9_000_001)
            if valid_photo(data): return data
        except Exception: continue
    print("Не удалось получить обложку YouTube:", vid)
    return None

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

def units(text):
    return len(text.encode("utf-16-le")) // 2

def split_story(body, title, intro="", limit=3350):
    # Preserve all text, prefer paragraph breaks, then sentence/word breaks.
    chunks = []
    rest = body.strip()
    while rest:
        if units(rest) <= limit:
            chunks.append(rest)
            break
        end = min(len(rest), limit)
        while units(rest[:end]) > limit:
            end -= 1
        cut = rest.rfind("\n\n", 0, end + 1)
        if cut < end // 2:
            cut = rest.rfind("\n", 0, end + 1)
        if cut < end // 2:
            cut = rest.rfind(" ", 0, end + 1)
        if cut < end // 2:
            cut = end
        chunks.append(rest[:cut].rstrip())
        rest = rest[cut:].lstrip()
    messages = []
    for i, chunk in enumerate(chunks, 1):
        label = title
        if len(chunks) > 1:
            label += f" — часть {i}/{len(chunks)}"
        if i == 1:
            label += "\n\nХудожественный рассказ"
            if intro:
                label = intro + "\n\n" + label
        message = label + "\n\n" + chunk
        if i == len(chunks):
            message += FOOTER
        if units(message) > 4096:
            # A long greeting/hook or heading may require a smaller body segment.
            if limit <= 2300:
                raise ValueError("story message too long")
            return split_story(body, title, intro, limit-350)
        messages.append(message)
    return messages

class VisibleText(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.pieces = []
    def handle_data(self, data):
        self.pieces.append(data)
    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.pieces.append(" ")
    def handle_endtag(self, tag):
        if tag in ("p", "div"):
            self.pieces.append(" ")

def normalize_message(value):
    return " ".join(value.replace("\u200b", "").split())

def visible_messages(history):
    """Extract message IDs and visible message text from Telegram's public channel."""
    starts = list(re.finditer(r'<div\b[^>]*\bdata-post=["\']'+re.escape(CHANNEL[1:])+r'/(\d+)["\'][^>]*>', history, re.I))
    found = {}
    for i, m in enumerate(starts):
        block = history[m.end():starts[i+1].start() if i+1 < len(starts) else len(history)]
        match = re.search(r'<div\b[^>]*\bclass=["\'][^"\']*\btgme_widget_message_text\b[^"\']*["\'][^>]*>(.*?)</div>', block, re.S | re.I)
        parser = VisibleText()
        if match:
            parser.feed(match.group(1))
        found[int(m.group(1))] = normalize_message("".join(parser.pieces))
    return found

def story_from_file(path):
    photo = None
    if path.suffix == ".json":
        entry = json.loads(path.read_text(encoding="utf-8"))
        title = entry["title"].strip()
        hook = entry["hook"].strip()
        body = entry["body"].strip()
        photo = base64.b64decode(entry["image_base64"], validate=True)
        if not valid_photo(photo): raise ValueError("image")
    else:
        title, _, body = path.read_text(encoding="utf-8").strip().partition("\n")
        body = body.strip()
        hook = "Иногда случайная встреча или забытая вещь открывает совершенно новую страницу жизни."
    if not title or len(title) > 180 or not hook or len(hook) > 400 or not 2200 <= len(body) + len(title) + len(hook) <= 12500:
        raise ValueError("length")
    intro = welcome(path.name) + "\n\n" + hook
    caption = intro + "\n\n📖 " + title + "\nХудожественный рассказ"
    return title, split_story(body, title, "" if photo else intro), photo, caption

def finish_publication(s, message_id):
    pending = s.get("pending") or {}
    key = pending.get("key", "")
    if re.fullmatch(STORY_FILE_RE, key) and pending.get("part_message_ids"):
        receipt = {"part_message_ids": list(pending["part_message_ids"]),
                   "photo_message_id": pending.get("photo_message_id"),
                   "finished_at": dt.datetime.now(dt.timezone.utc).isoformat()}
        request_id = pending.get("manual_request_id")
        if request_id:
            receipt["manual_request_id"] = request_id
            record_manual_result(s, request_id, key, "published")
        s.setdefault("story_receipts", {})[key] = receipt
    s["pending"] = None
    s["last_message_id"] = message_id
    persist(s, "Confirm Telegram publication")
    print("Публикация подтверждена Telegram:", message_id)

def send_story_remaining(s, chat_id, messages, photo, caption):
    try:
        _send_story_remaining(s, chat_id, messages, photo, caption)
    except RetryableSendError:
        # The request was rejected or the connection never opened. Persist this
        # fact so the next run can retry even with protected channel history.
        pending = s["pending"]
        pending["retry_proven_unsent"] = True
        pending.pop("in_flight", None)
        pending["safe_retry_count"] = pending.get("safe_retry_count", 0) + 1
        persist(s, "Record definitely undelivered Telegram request")
        raise

def story_checkpoint(s, message):
    pending = s["pending"]
    pending.pop("in_flight", None)
    pending.pop("retry_proven_unsent", None)
    pending.pop("safe_retry_count", None)
    pending["last_confirmed_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    persist(s, message)

def story_send_intent(s, kind, index=None):
    pending = s["pending"]
    pending["in_flight"] = {"kind": kind, "index": index,
                            "started_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    persist(s, "Record Telegram story send intent")

def wait_for_story_message(pending):
    confirmed = len(pending.get("part_message_ids", [])) + bool(pending.get("photo_message_id"))
    if confirmed < STORY_IMMEDIATE_MESSAGES:
        return
    try:
        last = dt.datetime.fromisoformat(pending["last_confirmed_at"])
        remaining = STORY_PART_DELAY_SECONDS - (dt.datetime.now(dt.timezone.utc) - last).total_seconds()
    except (KeyError, ValueError, TypeError):
        remaining = STORY_PART_DELAY_SECONDS
    remaining = min(STORY_PART_DELAY_SECONDS, max(0, remaining))
    if remaining:
        print(f"Пауза перед следующей частью: {remaining:.0f} с.", flush=True)
        time.sleep(remaining)

def _send_story_remaining(s, chat_id, messages, photo, caption):
    pending = s["pending"]
    ids = pending.setdefault("part_message_ids", [])
    reply_id = ids[-1] if ids else pending.get("photo_message_id")
    if photo and not pending.get("photo_message_id"):
        story_send_intent(s, "photo")
        reply_id = confirm_result(api_photo(chat_id, photo, caption), chat_id)
        pending["photo_message_id"] = reply_id
        story_checkpoint(s, "Confirm Telegram story illustration")
        print("Иллюстрация подтверждена Telegram:", reply_id, flush=True)
    for i in range(len(ids), len(messages)):
        wait_for_story_message(pending)
        fields = {"chat_id": chat_id, "text": messages[i], "link_preview_options": {"is_disabled": True}}
        if reply_id:
            fields["reply_parameters"] = {"message_id": reply_id}
        story_send_intent(s, "part", i)
        reply_id = confirm_result(api("sendMessage", fields), chat_id)
        ids.append(reply_id)
        story_checkpoint(s, f"Confirm Telegram story part {i+1}")
        print(f"Часть {i+1}/{len(messages)} подтверждена Telegram:", reply_id, flush=True)
    finish_publication(s, reply_id)

def recover_pending(s, chat_id, history):
    pending = s.get("pending")
    if not pending:
        return
    key = pending.get("key", "")
    if not re.fullmatch(r"\d{8}T\d{2}(?:-[\w-]+)?\.(?:json|txt)", key):
        # A single-message announcement was reserved before send. Never repeat a
        # possibly delivered announcement; leave a record and unblock stories.
        s.setdefault("unconfirmed_announcements", []).append(pending)
        s["pending"] = None
        persist(s, "Preserve uncertain announcement and unblock stories")
        return
    try:
        _, messages, photo, caption = story_from_file(STORIES / key)
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise RecoveryNeedsReview("Файл ожидающего рассказа недоступен или некорректен.") from exc
    expected = hashlib.sha256("\n\n".join(messages).encode()).hexdigest()
    if expected != pending.get("sha256"):
        raise RecoveryNeedsReview("Содержимое ожидающего рассказа изменилось; восстановление остановлено.")
    ids = pending.setdefault("part_message_ids", [])
    if len(ids) > len(messages): raise RecoveryNeedsReview("Некорректный список частей.")
    if len(ids) == len(messages):
        finish_publication(s, ids[-1])
        return
    if pending.get("retry_proven_unsent"):
        if pending.get("safe_retry_count", 0) >= 3:
            raise RecoveryNeedsReview("Три запуска подтвердили невозможность отправки; требуется проверка.")
        # Clear the proof before retrying: an interruption after sending must
        # never allow another blind retry.
        pending.pop("retry_proven_unsent")
        s["last_story_slot"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
        persist(s, "Reserve retry of definitely undelivered story message")
        send_story_remaining(s, chat_id, messages, photo, caption)
        return
    # New reservations have a durable checkpoint before every individual send.
    # Between confirmed messages no request is in progress, so a restart is safe
    # even when the channel history cannot be read. Ambiguous requests are
    # reconciled only by a positive match; absence in public history is not proof.
    if pending.get("checkpoint_version") == 2:
        flight = pending.get("in_flight")
        if flight:
            anchor = ids[-1] if ids else (pending.get("photo_message_id") or s.get("last_message_id") or 0)
            if flight.get("kind") == "photo" and photo and not pending.get("photo_message_id") and not ids:
                expected_text = normalize_message(caption)
            elif flight.get("kind") == "part" and flight.get("index") == len(ids):
                expected_text = normalize_message(messages[len(ids)])
            else:
                raise RecoveryNeedsReview("Непоследовательная отметка отправки.")
            matches = [mid for mid, value in visible_messages(history).items()
                       if mid > anchor and value == expected_text]
            if len(matches) != 1:
                raise RecoveryNeedsReview("Нельзя подтвердить результат последнего запроса Telegram; повтор исключён.")
            if flight["kind"] == "photo":
                pending["photo_message_id"] = matches[0]
            else:
                ids.append(matches[0])
            story_checkpoint(s, "Reconcile confirmed Telegram story message")
        if len(ids) == len(messages):
            finish_publication(s, ids[-1])
        else:
            print("Продолжаю рассказ с сохранённой отметки:", key, "подтверждено частей:", len(ids))
            send_story_remaining(s, chat_id, messages, photo, caption)
        return
    visible = visible_messages(history)
    anchor = ids[-1] if ids else pending.get("photo_message_id", s.get("last_message_id"))
    if anchor is None or anchor not in visible or (ids and visible.get(anchor) != normalize_message(messages[len(ids)-1])):
        # Owner inspected the channel on 23 Dec and supplied a screenshot of
        # the latest message ending at the exact end of part 1/4. Scoped to
        # this one reservation; never use this exception for a later failure.
        if (key == "20261222T19.json"
                and expected == "8c7b3a683da83add150c7552c3a0069e66dfcf8185cf5091907945b5ce4a18a8"
                and ids == [17] and pending.get("photo_message_id") == 16
                and not pending.get("owner_verified_resume_used")
                and not any(mid > 17 for mid in visible)):
            pending["owner_verified_resume_used"] = True
            s["last_story_slot"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
            persist(s, "Record one-time owner-confirmed recovery checkpoint")
            send_story_remaining(s, chat_id, messages, photo, caption)
            return
        raise RecoveryNeedsReview("Для восстановления нужно видеть последнюю подтверждённую публикацию в публичной ленте Telegram.")
    if ids and visible[anchor] != normalize_message(messages[len(ids)-1]):
        raise RecoveryNeedsReview("Публичная лента не подтвердила последнюю часть рассказа.")
    if photo and not pending.get("photo_message_id"):
        matches = [mid for mid, value in visible.items() if mid > anchor and value == normalize_message(caption)]
        if matches:
            pending["photo_message_id"] = min(matches)
            anchor = min(matches)
            persist(s, "Reconcile already visible story illustration")
    # Recover any already visible parts before sending the remaining ones.
    for part in messages[len(ids):]:
        matches = [mid for mid, value in visible.items() if mid > anchor and value == normalize_message(part)]
        if not matches:
            break
        anchor = min(matches)
        ids.append(anchor)
        persist(s, "Reconcile already visible Telegram story part")
    # A later matching part without the immediately preceding part is ambiguous.
    for part in messages[len(ids)+1:]:
        if any(mid > anchor and value == normalize_message(part) for mid, value in visible.items()):
            raise RecoveryNeedsReview("В ленте нарушена последовательность частей; автоматический повтор отменён.")
    if len(ids) < len(messages) and any(mid > anchor for mid in visible):
        raise RecoveryNeedsReview("После последней подтверждённой части обнаружены другие сообщения; порядок не гарантирован.")
    print("Восстанавливаю рассказ:", key, "подтверждено частей:", len(ids))
    s["last_story_slot"] = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
    send_story_remaining(s, chat_id, messages, photo, caption)

def next_story(s, history):
    used = set(s.get("published_stories", []))
    paths = sorted(list(STORIES.glob("*.json")) + list(STORIES.glob("*.txt")),
                   key=lambda p: (p.stem, p.suffix != ".json"))
    used_stems = {Path(name).stem for name in used}
    for path in paths:
        if path.name in used or path.stem in used_stems:
            continue
        try:
            title, messages, photo, caption = story_from_file(path)
        except (ValueError, KeyError, TypeError):
            print("Пропускаю некорректный файл:", path.name)
            continue
        if title in history:
            s.setdefault("published_stories", []).append(path.name)
            persist(s, "Record already visible Telegram story")
            continue
        return path.name, messages, photo, caption
    return None

def confirm_result(result, chat_id):
    if result.get("chat", {}).get("id") != chat_id or not result.get("message_id"):
        raise ApiError("Сообщение отправлено, но подтверждение получателя не совпало.")
    return result["message_id"]

def reserve_and_send(s, chat_id, key, message, slot, fallback=False, story=False, photo=None, caption=None, promo=False, planned_story_slot=None, manual_request_id=None):
    # Reserve before either message, stop on ambiguous delivery to avoid duplicates.
    if story:
        s.setdefault("published_stories", []).append(key)
        s["last_story_slot"] = slot
        if planned_story_slot:
            s["last_scheduled_story_slot"] = planned_story_slot
    elif promo:
        s.setdefault("promoted_videos", []).append(key)
        s["last_promo_at"] = dt.datetime.now(dt.timezone.utc).isoformat()
    elif fallback: s["fallback_index"]+=1
    else: s["announced"].append(key)
    s["last_slot"]=slot
    payload = "\n\n".join(message) if story else message
    s["pending"]={"key":key,"sha256":hashlib.sha256(payload.encode()).hexdigest()}
    if story:
        s["pending"].update({"checkpoint_version": 2, "reserved_at": dt.datetime.now(dt.timezone.utc).isoformat(), "part_message_ids": [], "total_parts": len(message), "has_photo": bool(photo)})
        if manual_request_id:
            s["pending"]["manual_request_id"] = manual_request_id
            record_manual_result(s, manual_request_id, key, "sending")
    persist(s,"Reserve Telegram publication")
    if story:
        send_story_remaining(s, chat_id, message, photo, caption)
        return
    elif photo:
        message_id = confirm_result(api_photo(chat_id, photo, message), chat_id)
    else:
        message_id = confirm_result(api("sendMessage", {"chat_id":chat_id,"text":message,"link_preview_options":{"is_disabled":False}}), chat_id)
    finish_publication(s, message_id)

def maybe_promote(s, chat, feed, slot, history, now, interval_hours=4):
    """One archive recommendation per configured interval, after complete story delivery."""
    last = s.get("last_promo_at")
    if last and now - dt.datetime.fromisoformat(last) < dt.timedelta(hours=interval_hours):
        return
    used = set(s.get("promoted_videos", []))
    candidates = [(date, vid, title) for date, vid, title in feed
                  if date <= now - dt.timedelta(days=2)
                  and re.fullmatch(r"[A-Za-z0-9_-]{11}", vid)
                  and vid not in used and vid not in history]
    if not candidates:
        return
    _, vid, title = min(candidates)
    photo = video_photo(vid)
    if not photo:
        print("Архивный выпуск будет рекомендован позже: обложка временно недоступна.")
        return
    msg = (welcome(vid) + "\n\n📚 Из архива «Дневников памяти»\n\n" + title
           + "\n\nЕсли вы пропустили этот выпуск, самое время открыть его для себя. "
             "Досмотрите до конца и поделитесь своим мнением.\n\n🎬 Смотреть полностью: https://youtu.be/"
           + vid + FOOTER)
    if units(msg) > 1024:
        print("Подпись архивного выпуска слишком длинная.")
        return
    reserve_and_send(s, chat, vid, msg, slot, photo=photo, promo=True)

def defer_pending_story(s, reason):
    pending = s["pending"]
    key = pending["key"]
    record = {"pending": pending.copy(), "reason": str(reason),
              "deferred_at": dt.datetime.now(dt.timezone.utc).isoformat()}
    s.setdefault("deferred_stories", {})[key] = record
    if pending.get("manual_request_id"):
        record_manual_result(s, pending["manual_request_id"], key, "deferred", str(reason))
    # Keep the reservation in published_stories so next_story never reposts it.
    s["pending"] = None
    persist(s, "Isolate uncertain Telegram story without blocking queue")
    print("::warning::Требуется проверка рассказа " + key + ": " + str(reason))

# The dashboard can only change bounded, non-secret publishing preferences.
# Firestore rules permit the publisher to read only the public settings document.
PUBLISHING_CONFIG_URL = (
    "https://firestore.googleapis.com/v1/projects/dnevniki-pamyati-comments"
    "/databases/(default)/documents/siteConfig/publishing"
    "?key=AIzaSyB0o3Wsdg9rVDXuGZ_WCvZ6szFc_jvlVIA"
)
PUBLISHING_DEFAULTS = {
    "enabled": True, "stories": True, "videos": True, "promos": True,
    "storyHours": 1, "promoHours": 4, "storyMode": "interval", "storyTimes": "08:00,19:30",
}
STORY_INTERVALS = {1, 2, 3, 4, 6, 8, 12, 24}
PROMO_INTERVALS = {2, 4, 6, 8, 12, 24, 48}

def decode_publishing_config(payload):
    fields = payload["fields"]
    parsed = {}
    for key in ("enabled", "stories", "videos", "promos"):
        value = fields[key]["booleanValue"]
        if type(value) is not bool:
            raise ValueError("Invalid publishing toggle")
        parsed[key] = value
    for key, allowed in (("storyHours", STORY_INTERVALS), ("promoHours", PROMO_INTERVALS)):
        raw = fields[key]["integerValue"]
        if isinstance(raw, bool) or not re.fullmatch(r"[0-9]+", str(raw)):
            raise ValueError("Invalid publishing interval")
        value = int(raw)
        if value not in allowed:
            raise ValueError("Unsupported publishing interval")
        parsed[key] = value
    mode = fields.get("storyMode", {"stringValue": "interval"})["stringValue"]
    times = fields.get("storyTimes", {"stringValue": PUBLISHING_DEFAULTS["storyTimes"]})["stringValue"]
    if mode not in {"interval", "times"} or not isinstance(times, str) or len(times) > 143:
        raise ValueError("Invalid story schedule")
    parts = times.split(",") if times else []
    if any(not re.fullmatch(r"(?:[01][0-9]|2[0-3]):(?:00|15|30|45)", part) for part in parts):
        raise ValueError("Invalid time of day")
    if len(parts) > 24 or len({part[:2] for part in parts}) != len(parts):
        raise ValueError("Only one planned story per hour")
    if mode == "times" and not parts:
        raise ValueError("Time schedule is empty")
    parsed["storyMode"] = mode
    parsed["storyTimes"] = ",".join(sorted(parts))
    return parsed

def load_publishing_config(s):
    try:
        req = urllib.request.Request(PUBLISHING_CONFIG_URL,
            headers={"Accept": "application/json", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=12) as response:
            options = decode_publishing_config(json.loads(response.read(32768)))
    except Exception as exc:
        # Report only the error category/status; never print credentials or response data.
        detail = f"HTTP {exc.code}" if isinstance(exc, urllib.error.HTTPError) else type(exc).__name__
        print("::notice::Чтение настроек публикаций: " + detail)
        if s.get("publishing_config_initialized"):
            # Once the owner has configured controls, a failed read must not
            # silently resume paused sending.
            print("::warning::Настройки публикаций недоступны; новые отправки приостановлены.")
            return {**PUBLISHING_DEFAULTS, "enabled": False}
        print("Настройки кабинета ещё не подключены; сохраняю прежнее расписание.")
        return PUBLISHING_DEFAULTS.copy()
    if not s.get("publishing_config_initialized"):
        s["publishing_config_initialized"] = True
        persist(s, "Activate author publishing preferences")
    print("Настройки кабинета получены: " + json.dumps(options, ensure_ascii=False))
    return options

def story_interval_due(last_slot, slot, hours):
    if not last_slot:
        return True
    try:
        previous = dt.datetime.strptime(last_slot, "%Y-%m-%dT%H")
        current = dt.datetime.strptime(slot, "%Y-%m-%dT%H")
        return current - previous >= dt.timedelta(hours=hours)
    except (ValueError, TypeError):
        # Preserve the existing same-hour protection on malformed legacy data.
        return last_slot != slot

# The project uses Kazakhstan civil time (UTC+5).
LOCAL_TZ = dt.timezone(dt.timedelta(hours=5))
EXTRA_SCHEDULE = "*/5 * * * *"

def planned_story_due(s, now, options):
    local_now = now.astimezone(LOCAL_TZ)
    slots = []
    for day in (local_now.date() - dt.timedelta(days=1), local_now.date()):
        for raw in options.get("storyTimes", "").split(","):
            if not raw:
                continue
            hour, minute = map(int, raw.split(":"))
            candidate = dt.datetime.combine(day, dt.time(hour, minute), tzinfo=LOCAL_TZ)
            if candidate <= local_now:
                slots.append(candidate)
    if not slots:
        return None
    latest = max(slots)
    if local_now - latest >= dt.timedelta(minutes=60):
        return None
    planned = latest.astimezone(dt.timezone.utc)
    key = planned.strftime("%Y-%m-%dT%H:%M")
    if s.get("last_scheduled_story_slot") and s["last_scheduled_story_slot"] >= key:
        return None
    # Do not publish a second text story in one hour, including after mode changes.
    last_hour = s.get("last_story_slot") or ""
    if last_hour >= planned.strftime("%Y-%m-%dT%H"):
        return None
    return key

def record_manual_result(s, request_id, key, status, reason=None):
    record = {"key":key,"status":status,"at":dt.datetime.now(dt.timezone.utc).isoformat()}
    if reason:
        record["reason"] = reason
    records = s.setdefault("manual_requests", {})
    records[request_id] = record
    # Bound the dispatch audit; story reservations and publication receipts
    # are kept permanently, so an old file cannot be sent twice.
    if len(records) > 150:
        keep = sorted(records, key=lambda k: records[k].get("at",""), reverse=True)[:150]
        s["manual_requests"] = {k:records[k] for k in keep}

def manual_story(s, key, request_id):
    """An explicitly selected owner publication, serialized by the same workflow."""
    if not re.fullmatch(STORY_FILE_RE,key) or not re.fullmatch(REQUEST_ID_RE,request_id):
        raise ValueError("Недопустимый файл или идентификатор ручной публикации.")
    prior = s.get("manual_requests", {}).get(request_id)
    if prior and prior.get("status") != "sending":
        print("Ручная команда уже обработана:", prior.get("status"))
        return
    if prior and prior.get("key") != key:
        raise ValueError("Идентификатор команды уже использован для другого файла.")
    # Recover exactly the same way as an automatic run, never start a second
    # story while a previous request has unresolved delivery.
    chat = check_target()
    history = public_history()
    if s.get("pending"):
        try:
            recover_pending(s, chat, history)
        except RecoveryNeedsReview as exc:
            defer_pending_story(s, exc)
        history = public_history()
    prior = s.get("manual_requests", {}).get(request_id)
    if prior:
        print("Ручная команда уже зарезервирована:", prior.get("status"))
        return
    def reject(reason, status="rejected"):
        record_manual_result(s,request_id,key,status,reason)
        persist(s,"Record manual Telegram request without sending")
        print("Ручная публикация не отправлена:",reason)
    stem = Path(key).stem
    if any(Path(n).stem == stem for n in s.get("deferred_stories", {})):
        reject("Рассказ изолирован: необходимо проверить неподтверждённую отправку.","deferred")
        return
    if any(Path(n).stem == stem for n in s.get("published_stories", [])):
        reject("Рассказ уже учтён в журнале; повтор исключён.","already_recorded")
        return
    path = STORIES / key
    try:
        title,messages,photo,caption = story_from_file(path)
    except (OSError,ValueError,KeyError,TypeError):
        reject("Выбранный файл недоступен или некорректен.")
        return
    if title in history:
        s.setdefault("published_stories", []).append(key)
        reject("Рассказ уже виден в канале; повтор исключён.","already_recorded")
        return
    # A manual send is independent of the automatic pause and interval.
    # Count this story as the latest story so automatic scheduling does not
    # immediately send another in the same hour. Settings are not modified.
    slot = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
    print("Ручная публикация выбранного рассказа:",key,flush=True)
    reserve_and_send(s,chat,key,messages,slot,story=True,photo=photo,caption=caption,manual_request_id=request_id)

def main():
    s=load()
    manual_file = os.environ.get("MANUAL_STORY_FILE", "").strip()
    if manual_file:
        request_id = (os.environ.get("MANUAL_REQUEST_ID","").strip()
                      or "github-"+os.environ.get("GITHUB_RUN_ID",""))
        manual_story(s,manual_file,request_id)
        return
    options=load_publishing_config(s)
    extra_check = os.environ.get("PUBLISH_TRIGGER_SCHEDULE") == EXTRA_SCHEDULE
    now = dt.datetime.now(dt.timezone.utc)
    if extra_check and not s.get("pending"):
        due = (bool(planned_story_due(s, now, options)) if options["storyMode"] == "times"
               else story_interval_due(s.get("last_story_slot"), now.strftime("%Y-%m-%dT%H"), options["storyHours"]))
        if not (options["enabled"] and (options["videos"] or (options["stories"] and due))):
            print("Дополнительная проверка расписания: сейчас рассказ не запланирован.")
            return
    if not options["enabled"] and not s.get("pending"):
        print("Новые публикации приостановлены в кабинете автора.")
        return
    chat=check_target()
    history=public_history()
    if s.get("pending"):
        try:
            recover_pending(s, chat, history)
        except RecoveryNeedsReview as exc:
            defer_pending_story(s, exc)
        history=public_history()
    if not options["enabled"]:
        print("Начатая отправка обработана; новые публикации приостановлены.")
        return
    if not extra_check:
        update_first_story_footer(s, chat)
    feed=[]
    if options["videos"] or (not extra_check and options["promos"]):
        try:
            feed=fetch_feed()
        except Exception:
            print("::warning::Не удалось проверить новые видео; повтор при следующем запуске.")
    now=dt.datetime.now(dt.timezone.utc)
    slot=now.strftime("%Y-%m-%dT%H")
    new=[(vid,title) for date,vid,title in feed if date>CUTOFF and vid not in s["announced"] and vid not in history]
    if options["videos"] and new:
        for vid,title in new:
            teaser = ("Всего пять дней после свадьбы — и надежды на счастливую семейную жизнь рушатся. "
                      "Но самое неожиданное героиня узнаёт о собственной матери. Какая правда скрывалась за её молчанием?"
                      if vid == "2tY1CveoHJ0" else
                      "У каждой судьбы есть момент, после которого всё меняется. Узнайте, чем закончится эта история.")
            msg=welcome(vid)+"\n\n"+teaser+"\n\n🎬 Новая история на нашем YouTube\n"+title+"\n\nСмотреть полностью: https://youtu.be/"+vid+FOOTER
            photo = video_photo(vid)
            if len(msg.encode("utf-16-le")) // 2 > 1024:
                photo = None
            reserve_and_send(s,chat,vid,msg,slot,photo=photo)
    now=dt.datetime.now(dt.timezone.utc)
    slot=now.strftime("%Y-%m-%dT%H")
    planned = planned_story_due(s, now, options) if options["storyMode"] == "times" else None
    due = bool(planned) if options["storyMode"] == "times" else story_interval_due(s.get("last_story_slot"), slot, options["storyHours"])
    if options["stories"] and due:
        story = next_story(s, history)
        if story:
            key, message, photo, caption = story
            reserve_and_send(s,chat,key,message,slot,story=True,photo=photo,caption=caption,planned_story_slot=planned)
        else:
            print("В очереди пока нет новых больших рассказов.")
    elif not options["stories"]:
        print("Отправка новых текстовых рассказов отключена в кабинете автора.")
    else:
        print("Интервал до следующего большого рассказа ещё не истёк.")
    if not extra_check and options["promos"]:
        maybe_promote(s, chat, feed, slot, history, dt.datetime.now(dt.timezone.utc), options["promoHours"])

if __name__=="__main__":
    main()
