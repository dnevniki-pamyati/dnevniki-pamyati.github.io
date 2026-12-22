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
CUTOFF = dt.datetime.fromisoformat("2026-12-22T20:38:00+05:00")
STATE = Path("telegram-state.json")
NS = {"a": "http://www.w3.org/2005/Atom", "yt": "http://www.youtube.com/xml/schemas/2015"}
IDEAS = [
("Маленькая история", "Вымышленная мини-история. Она годами хранила старый билет на автобус. Именно в тот дождливый вечер незнакомец уступил ей место, а спустя годы стал самым близким человеком.", "Бывает ли, что случайная встреча меняет всю жизнь?"),
("Вопрос читателям", "Иногда молчание ранит чувствительнее любых слов.", "Что для вас важнее после ссоры: услышать извинения или увидеть поступок?"),
("Размышление", "Прощение не обязательно означает возвращение. Иногда оно лишь позволяет спокойно закрыть дверь в прошлое.", "Что помогает вам отпускать обиды?"),
("Маленькая история", "Вымышленная мини-история. Дед каждый вечер ставил на стол две чашки. Внук долго не понимал почему, пока однажды не увидел фотографию бабушки рядом с чайником.", "Какие привычки хранят память о дорогих людях?"),
("Вопрос читателям", "Взрослые дети порой узнают о прошлом родителей то, чего совсем не ожидали.", "Стоит ли рассказывать детям все семейные тайны?"),
("Размышление", "Уважение нельзя заменить ни дорогими подарками, ни красивыми обещаниями.", "По каким поступкам вы узнаёте искреннюю заботу?"),
("Маленькая история", "Вымышленная мини-история. После переезда женщина обнаружила в старой книге письмо от школьной подруги, с которой не общалась двадцать лет. Она взяла телефон и набрала номер.", "Кого вы давно хотели найти?"),
("Вопрос читателям", "У каждого дома есть вещи, которые дороги совсем не из-за цены.", "Какую вещь из прошлого вы никогда не выбросите?"),
("Размышление", "Иногда самый смелый шаг — отказаться от привычки оправдывать чужое равнодушие.", "Как вы учились отстаивать собственные границы?"),
("Маленькая история", "Вымышленная мини-история. Мать случайно услышала, как дочь рассказывала внуку о доброте бабушки. Впервые за долгое время она поняла, что её усилия не прошли незамеченными.", "Какие добрые слова хочется услышать от близких?"),
("Вопрос читателям", "Одни считают, что семья должна знать всё. Другие берегут личное пространство.", "Можно ли любить близких и при этом иметь секреты?"),
("Размышление", "Мы часто откладываем важный разговор, ожидая идеального момента. Но самое ценное обычно звучит просто: «Я рядом».", "Кому сегодня хочется сказать эти слова?"),
("Маленькая история", "Вымышленная мини-история. Соседка оставляла на двери пожилого мужчины свежий хлеб. Он никогда не спрашивал её имени, но однажды принёс ей букет полевых цветов.", "Помните ли вы доброту незнакомых людей?"),
("Вопрос читателям", "После предательства доверие возвращается медленно, если возвращается вообще.", "Можно ли дать человеку второй шанс?"),
("Размышление", "Воспоминания меняются с возрастом. То, что раньше казалось обычным, становится самым дорогим.", "Какой простой день детства вы хотели бы пережить снова?"),
("Маленькая история", "Вымышленная мини-история. На вокзале мужчина встретил брата, с которым много лет не разговаривал. Они долго стояли рядом, не зная, с чего начать. А потом оба улыбнулись.", "Что мешает первым сделать шаг навстречу?"),
("Вопрос читателям", "Иногда близкие дают непрошеные советы, искренне считая, что помогают.", "Где проходит граница между заботой и вмешательством?"),
("Размышление", "Не все счастливые истории начинаются красиво. Иногда они начинаются с честного признания: пора всё менять.", "Как вы понимаете, что наступило время перемен?"),
("Маленькая история", "Вымышленная мини-история. Девочка нашла в маминой сумке маленький список желаний. Последняя строка гласила: «Вместе посмотреть закат». Вечером они вышли на прогулку.", "Какое маленькое желание близкого можно исполнить сегодня?"),
("Вопрос читателям", "Первое впечатление о человеке бывает ошибочным.", "Случалось ли вам менять мнение о ком-то спустя годы?"),
("Размышление", "Добро не всегда возвращается от того, кому его отдавали. Но от этого оно не становится менее важным.", "Что для вас означает бескорыстная помощь?"),
("Маленькая история", "Вымышленная мини-история. Женщина долго не решалась открыть коробку со старыми фотографиями. Наконец она подняла крышку и вместо печали почувствовала благодарность за прожитые годы.", "Какая фотография вызывает у вас улыбку?"),
("Вопрос читателям", "Человек может быть рядом каждый день и при этом оставаться чужим.", "Что делает людей по-настоящему близкими?"),
("Размышление", "Порой нельзя изменить прошлое, но можно выбрать, что унести из него в будущее.", "Какой урок вы вынесли из непростой жизненной ситуации?"),
("Маленькая история", "Вымышленная мини-история. Отец отремонтировал старые часы, хотя сын давно купил ему новые. «Эти слышала твоя мама», — объяснил он.", "Есть ли у вас семейные реликвии?"),
("Вопрос читателям", "Не все умеют говорить о чувствах, зато многие умеют показывать их делами.", "Что для вас убедительнее — слова или действия?"),
("Размышление", "Свобода начинается там, где перестаёшь жить чужими ожиданиями.", "Какое решение вы однажды приняли вопреки чужому мнению?"),
("Маленькая история", "Вымышленная мини-история. В кафе она увидела знакомый почерк на записке под сахарницей. Так случайно нашлась давняя приятельница, которую она считала потерянной.", "Верите ли вы в счастливые совпадения?"),
("Вопрос читателям", "После долгого молчания бывает трудно начать разговор.", "С каким словом вы бы обратились к человеку из прошлого?"),
("Размышление", "Зрелость — это не только умение принять правду, но и способность не унижать другого за его ошибки.", "Какое качество вы особенно цените в людях?"),
]
OPENERS = [
"", "Поговорим о том, что остаётся в памяти.", "Сегодня хочется поделиться одной мыслью.",
"Порой в простых вещах скрывается целая судьба.", "Минута тишины и размышлений.",
"Заглянем в книгу жизненных историй.", "Бывает, что один вопрос меняет взгляд на прошлое.",
"Среди повседневных дел найдём минуту для важного.", "Есть темы, которые никогда не теряют смысла.",
"Пусть этот пост станет поводом остановиться и подумать.", "Семейные истории редко бывают простыми.",
"У каждого из нас свой жизненный опыт.", "Сегодня без спешки — о человеческих отношениях.",
"Иногда полезно взглянуть на знакомые вещи иначе.", "Вспомним о том, что действительно дорого.",
"Небольшая пауза для души.", "Сколько судеб, столько и ответов.", "Одна мысль на этот час.",
"Возможно, эта тема кому-то особенно близка.", "Не всегда есть однозначный ответ.",
"Давайте подумаем вместе.", "Оставим суету за дверью.", "Иногда достаточно простого вопроса.",
"Жизнь учит нас неожиданными способами.", "В нашей памяти остаются не только слова.",
"В каждом возрасте мы понимаем отношения по-разному.", "День за днём рождаются новые воспоминания.",
"Важное не всегда бывает громким.", "Посмотрим на обычное с другой стороны.", "Для тех, кто любит истории со смыслом.",
"Нам всем знакомы трудные выборы.", "Давайте на мгновение вернёмся к главному."
]
CLOSERS = ["", "Поделитесь своим мнением, если хочется.", "А новые истории ждут вас на нашем YouTube: https://www.youtube.com/channel/" + YOUTUBE_ID]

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

def fetch_feed():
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

def load():
    if STATE.exists(): return json.loads(STATE.read_text(encoding="utf-8"))
    return {"announced": [], "fallback_index":0, "last_slot":None, "pending":None}

def persist(s, message):
    STATE.write_text(json.dumps(s,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    subprocess.run(["git","add",str(STATE)],check=True)
    subprocess.run(["git","commit","-m",message],check=True)
    subprocess.run(["git","push","origin","HEAD:main"],check=True)

def public_history():
    # Bot API не выдаёт историю канала, используем публичную страницу, если доступна.
    try:
        with urllib.request.urlopen("https://t.me/s/"+CHANNEL[1:],timeout=15) as r:
            return r.read().decode("utf-8",errors="replace")
    except Exception: return ""

def filler(index):
    # Every combination is used at most once; avoid repetitious immediate themes.
    if index>=len(IDEAS)*len(OPENERS)*len(CLOSERS):
        raise RuntimeError("Банк публикаций исчерпан. Добавьте новые идеи.")
    idea=IDEAS[index%len(IDEAS)]
    intro=OPENERS[(index//len(IDEAS))%len(OPENERS)]
    close=CLOSERS[(index//(len(IDEAS)*len(OPENERS)))%len(CLOSERS)]
    return "\n\n".join(x for x in [idea[0],intro,idea[1],idea[2],close] if x)

def reserve_and_send(s, chat_id, key, message, slot, fallback=False):
    # Reserve and persist before sending so retries cannot duplicate ambiguous delivery.
    if fallback: s["fallback_index"]+=1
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
    feed=fetch_feed()
    s=load()
    if s.get("pending"):
        raise RuntimeError("Предыдущая доставка не подтверждена; проверьте канал вручную и очистите поле pending в telegram-state.json. Автоматически повторно не отправляю.")
    slot=dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H")
    history=public_history()
    new=[(vid,title) for date,vid,title in feed if date>CUTOFF and vid not in s["announced"] and vid not in history]
    if new:
        for vid,title in new:
            msg="🎬 Новая история\n\n"+title+"\n\nЧто скрывается за этим поворотом судьбы? Смотрите историю до конца и поделитесь своим мнением.\n\nhttps://youtu.be/"+vid
            reserve_and_send(s,chat,vid,msg,slot)
    elif s.get("last_slot")!=slot:
        idx=s["fallback_index"]
        msg=filler(idx)
        reserve_and_send(s,chat,"post-"+str(idx),msg,slot,True)
    else:
        print("В этот час уже есть публикация.")

if __name__=="__main__":
    main()
