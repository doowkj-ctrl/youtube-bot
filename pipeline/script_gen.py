"""Генерация темы и сценария через OpenRouter (бесплатные модели)."""
import json
import os
import random
import re
import time

import requests

URL = "https://openrouter.ai/api/v1/chat/completions"
DEFAULT_MODELS = [
    "openrouter/free",
    "meta-llama/llama-3.3-70b-instruct:free",
    "qwen/qwen3-next-80b-a3b-instruct:free",
    "google/gemma-3-27b-it:free",
    "deepseek/deepseek-chat-v3.1:free",
]
BGS = ["school", "garages", "classroom", "city_day", "city_night", "dark_room", "corridor", "room", "night",
       "forest", "snow", "beach", "lab", "space", "desert"]
HAIRS = ["short", "spiky", "long", "ponytail", "bun", "bald"]
ACCS = ["none", "chain", "glasses", "scarf", "backpack", "cap"]
TYPES = ["person", "zombie", "shadow", "ghost", "blob", "robot"]
EMOS = ["neutral", "happy", "shock", "angry", "sad", "panic", "smug", "dizzy"]
ACTS = ["idle", "walk", "run", "panic", "jump", "point"]
PROPS = ["fire", "car", "table", "pizza", "rocket", "clock", "bulb", "phone", "cat", "coin", "book", "none"]
SFXS = ["pop", "bonk", "ding", "fail", "boom", "tss", "scare"]
MOODS = ["normal", "creepy", "scare"]
KINDS = ["story", "chart", "thesis", "stat"]
GENRES = ["funny", "whatif", "horror"]

SEEDS = {
    "funny": [
        "школьник придумал гениальный план, но всё пошло не так, а в финале выясняется, что он и был главным героем розыгрыша",
        "новенький в классе, над которым смеются, оказывается совсем не тем, кем казался (развязка смешная, а не жестокая)",
        "сосед сверху всю ночь что-то таскает; разгадка нелепая и тёплая",
        "двор, гаражи и спор «кто сильнее», который решает бабушка с авоськой",
        "розыгрыш на 1 апреля, который вышел из-под контроля и вернулся бумерангом",
        "дежурство в школе ночью, чат класса, ошибка в адресате сообщения",
        "поход в магазин за хлебом превращается в эпическую миссию",
        "первое свидание, где всё идёт не по плану, но финал неожиданно милый",
        "дача, дед и «секретное оружие» против колорадских жуков",
        "олимпиада, на которую все пришли не в тот день",
    ],
    "whatif": [
        "что если все люди на один день перестанут врать",
        "что если телефон школьника начнёт отвечать на уроке вместо него",
        "что если в городе пропадёт слово «завтра»",
        "что если коты на самом деле управляют миром, а мы им только открываем двери",
        "что если проснуться и обнаружить, что ты — NPC в чужой игре",
        "что если у каждого над головой появится таймер до пятницы",
        "что если в классе поселится маленький дракон",
        "что если интернет отключат на неделю во всём районе",
        "что если лифт в доме начнёт возить на несуществующий этаж",
        "что если вся школа проснётся на день в телах друг друга",
    ],
    "horror": [
        "ночной школьный коридор, шаги и тень за поворотом; в конце тень оказывается уборщицей, которая ищет свои тапки",
        "старый дом бабушки скрипит по ночам; разгадка: домовой, который просто хочет печенье",
        "в лифте каждый вечер выключается свет и кто-то дышит; оказывается, это сосед-тубист",
        "лагерь, страшилка у костра, которая оживает; а на самом деле это вожатый в простыне",
        "в подвале слышен голос; в финале это умная колонка, которую забыли выключить",
        "заброшенная больница, поход на спор; в конце охранник просто смотрел сериал",
        "зеркало в ванной показывает чужое отражение; отражение просто опаздывает на работу",
        "ночью в общежитии кто-то стучит в стену; в итоге это сосед тренирует чечётку",
        "лес, туман, странный шёпот; в конце шёпот — это турист, потерявший навигатор",
        "тёмный чердак с говорящей куклой; кукла оказывается пародистом",
    ],
}

GENRE_TEXT = {
    "funny": "Жизненная комедийная история (школа, двор, семья, друзья) с неожиданным перевёртышем в конце: зритель думает одно, а на самом деле другое. Обидчики получают смешное возмездие, без жестокости.",
    "whatif": "Формат «Что если…»: безумная гипотеза, события нарастают до абсурда, финал неожиданный и смешной.",
    "horror": "Хоррор для подростков: жуткая атмосфера (тёмные места, шорохи, тень, призрак), 1-2 пугающих момента (mood=scare), а финал — неожиданный смешной поворот (разгадка нелепая). Без крови, насилия и тяжёлых тем.",
}

def clean_text(s):
    s = re.sub(r"[\*\#_`~<>\[\]\{\}|\\]", "", str(s))
    s = re.sub(r"[\U0001F000-\U0001FFFF\u2600-\u27BF\uFE0F]", "", s)
    s = re.sub(r"\([^)]{0,40}\)", "", s)  # ремарки в скобках не озвучиваем
    s = s.replace("«", "").replace("»", "").replace("…", "...")
    return re.sub(r"\s+", " ", s).strip()


def parse_json(txt):
    txt = re.sub(r"```(?:json)?", "", txt or "")
    a, b = txt.find("{"), txt.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("нет JSON")
    raw = txt[a:b + 1]
    raw = re.sub(r",\s*([}\]])", r"\1", raw)
    return json.loads(raw)


def chat(messages, max_tokens=4000, temperature=0.9, tries=6):
    key = os.environ["OPENROUTER_API_KEY"]
    models = [m.strip() for m in os.environ.get("OPENROUTER_MODELS", "").split(",") if m.strip()] or DEFAULT_MODELS
    last = None
    for k in range(tries):
        model = models[k % len(models)]
        try:
            r = requests.post(URL, headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                                            "HTTP-Referer": "https://github.com", "X-Title": "auto-youtube-cartoons"},
                              json={"model": model, "messages": messages, "temperature": temperature,
                                    "max_tokens": max_tokens}, timeout=240)
            if r.status_code in (429, 502, 503, 408):
                raise RuntimeError(f"HTTP {r.status_code}")
            r.raise_for_status()
            msg = r.json()["choices"][0]["message"]
            content = msg.get("content") or ""
            if len(content) < 50:
                raise RuntimeError("пустой ответ модели")
            print(f"  LLM: {model} ({len(content)} символов)")
            return content
        except Exception as e:
            last = e
            print(f"  LLM {model} не сработала: {e}")
            time.sleep(8 + 6 * k)
    raise RuntimeError(f"OpenRouter недоступен: {last}")


def ask_json(messages, max_tokens, check, tries=4):
    for k in range(tries):
        txt = chat(messages, max_tokens)
        try:
            data = parse_json(txt)
            check(data)
            return data
        except Exception as e:
            print(f"  ответ не прошёл проверку: {e}")
    raise RuntimeError("не удалось получить корректный JSON от модели")



HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


def pick(v, allowed, default):
    v = str(v or "").strip().lower()
    return v if v in allowed else default


def hexc(v, default):
    v = str(v or "").strip()
    return v if HEX.match(v) else default


def norm_char(c, i):
    cid = re.sub(r"[^a-z0-9_]", "", str(c.get("id", "")).lower()) or f"c{i}"
    g = pick(c.get("gender"), ["m", "f"], "m")
    ty = pick(c.get("type"), TYPES, "person")
    return {"id": cid, "name": clean_text(c.get("name", cid))[:20], "gender": g, "type": ty,
            "hair": pick(c.get("hair"), HAIRS, "long" if g == "f" else "short"),
            "hair_color": hexc(c.get("hair_color"), "#3a2a1a"),
            "top": hexc(c.get("top"), "#6a7a9a"), "bottom": hexc(c.get("bottom"), "#3a3f55"),
            "acc": pick(c.get("acc"), ACCS, "none"), "skirt": g == "f" and bool(c.get("skirt", True)),
            "zip": bool(c.get("zip", False)), "skin": hexc(c.get("skin"), "#f6dfae")}


def norm_chars(lst):
    out = {}
    for i, c in enumerate((lst or [])[:7]):
        if isinstance(c, dict):
            nc = norm_char(c, i)
            out[nc["id"]] = nc
    if not out:
        out["c0"] = norm_char({}, 0)
    return out


def norm_lines(lines, chars):
    out = []
    for ln in lines or []:
        if isinstance(ln, str):
            ln = {"who": "narrator", "text": ln}
        who = str(ln.get("who", "narrator")).lower().strip()
        who = who if (who in chars or who == "narrator") else "narrator"
        txt = clean_text(ln.get("text", ""))
        if txt:
            out.append({"who": who, "text": txt})
    return out


def norm_scene(sc, i, chars):
    ids = list(chars)
    cast = []
    for a in (sc.get("cast") or [])[:4]:
        if isinstance(a, str):
            a = {"id": a}
        cid = str(a.get("id", "")).lower()
        if cid not in chars:
            continue
        cast.append({"id": cid, "emo": pick(a.get("emo"), EMOS, "neutral"), "act": pick(a.get("act"), ACTS, "idle")})
    if not cast:
        cast = [{"id": ids[i % len(ids)], "emo": "neutral", "act": "idle"}]
    out = {
        "title": clean_text(sc.get("title", ""))[:40],
        "kind": pick(sc.get("kind"), KINDS, "story"),
        "bg": pick(sc.get("bg"), BGS, BGS[i % 4]),
        "mood": pick(sc.get("mood"), MOODS, "normal"),
        "cast": cast,
        "prop": pick(sc.get("prop"), PROPS, "none"),
        "sticker": clean_text(sc.get("sticker", ""))[:28],
        "sfx": pick(sc.get("sfx"), SFXS, "pop"),
        "beat": clean_text(sc.get("beat", "")),
        "lines": norm_lines(sc.get("lines"), chars),
    }
    ch = sc.get("chart")
    if out["kind"] == "chart":
        try:
            labels = [clean_text(x)[:18] for x in ch["labels"]][:5]
            values = [float(x) for x in ch["values"]][:len(labels)]
            assert len(labels) >= 2 and len(values) == len(labels)
            out["chart"] = {"title": clean_text(ch.get("title", out["title"]))[:50], "labels": labels, "values": values,
                            "unit": str(ch.get("unit", ""))[:3]}
        except Exception:
            out["kind"] = "story"
    if out["kind"] == "thesis":
        pts = [clean_text(p)[:60] for p in (sc.get("points") or []) if str(p).strip()][:4]
        if len(pts) >= 2:
            out["points"] = pts
        else:
            out["kind"] = "story"
    if out["kind"] == "stat":
        st = sc.get("stat") or {}
        if st.get("value") not in (None, ""):
            out["stat"] = {"value": str(st["value"])[:8], "unit": str(st.get("unit", ""))[:6],
                           "label": clean_text(st.get("label", ""))[:80]}
        else:
            out["kind"] = "story"
    return out


def scene_words(sc):
    return sum(len(l["text"].split()) for l in sc["lines"])


def norm_meta(d, fallback_title):
    tags = [clean_text(t).replace(",", "")[:30] for t in (d.get("tags") or []) if str(t).strip()][:12]
    return {"title": clean_text(d.get("title") or fallback_title)[:95],
            "description": clean_text(d.get("description", ""))[:900],
            "tags": tags}


STYLE = f"""Ты — сценарист популярного YouTube-канала с анимированными историями (стиль «истории из жизни», мультяшные герои, диалоги).
Тон: живой разговорный русский, короткие реплики, шутки, самоирония, неожиданные повороты. Рассказчик (who="narrator") комментирует, герои говорят сами.
Правила: без мата, политики, оскорблений, насилия, крови, откровенного контента; реальных людей не упоминай; обидчиков наказывай смешно, а не жестоко.
Текст для озвучки: только буквы, цифры и обычные знаки препинания; без эмодзи, скобок, хэштегов, ремарок и markdown; числа пиши словами, как читают вслух.
Имена героев — русские, короткие. Внешность героев: id — латиницей в нижнем регистре; type ∈ {TYPES} (person — обычный человек; zombie/shadow/ghost/blob/robot — существа);
hair ∈ {HAIRS}; acc ∈ {ACCS}; цвета — hex вида #aabbcc (hair_color, top, bottom). У разных героев — разные цвета одежды."""

SCENE_FIELDS = f"""Поля сцены: "bg" ∈ {BGS}; "mood" ∈ {MOODS} (creepy — тёмная жуть, scare — резкий пугающий момент со вспышкой, не чаще 2 раз);
"cast": 1-3 героя из твоего списка, вида {{"id": "...", "emo": один из {EMOS}, "act": один из {ACTS}}}; "prop" ∈ {PROPS}; "sticker": плашка 1-4 слова ВЕРХНИМ РЕГИСТРОМ
на смешных/поворотных моментах (иначе пустая); "sfx" ∈ {SFXS} (для стикера: tss — шутка, fail — провал, scare — испуг, ding — открытие)."""


def avoid_block(history):
    last = [h["title"] for h in history[-40:]]
    return "Уже было (не повторяй сюжеты и названия): " + "; ".join(last) if last else "Раньше тем не было."


def ideas(genre):
    return "; ".join(random.sample(SEEDS[genre], 3))


def gen_short(history, genre="funny"):
    prompt = f"""{STYLE}

Жанр: {GENRE_TEXT[genre]}
Придумай НОВУЮ историю для вертикального ролика YouTube Shorts (35-45 секунд озвучки). Идеи для вдохновения (не копируй): {ideas(genre)}.
{avoid_block(history)}

Требования:
- 2-3 героя; 7 сцен; суммарно 95-115 слов озвучки, по 1-3 короткие реплики в сцене, большинство реплик — диалоги героев;
- первая реплика — крючок; последняя сцена — неожиданный смешной поворот и короткая реплика-шутка.
{SCENE_FIELDS}
Верни ТОЛЬКО JSON:
{{"title": "цепляющий заголовок до 70 символов", "description": "2 предложения", "tags": ["10 тегов"],
 "characters": [{{"id": "egor", "name": "Егор", "gender": "m", "type": "person", "hair": "short", "hair_color": "#3a2a1a", "top": "#8a8fa0", "bottom": "#3a3f55", "acc": "none"}}],
 "scenes": [{{"bg": "...", "mood": "...", "cast": [...], "prop": "...", "sticker": "...", "sfx": "...", "lines": [{{"who": "narrator", "text": "..."}}, {{"who": "egor", "text": "..."}}]}}]}}"""

    def check(d):
        assert 5 <= len(d["scenes"]) <= 9, "число сцен"
        assert d["characters"], "нет героев"
        chars = norm_chars(d["characters"])
        w = sum(scene_words(norm_scene(x, i, chars)) for i, x in enumerate(d["scenes"]))
        assert 70 <= w <= 150, f"слов {w}"

    d = ask_json([{"role": "user", "content": prompt}], 4500, check)
    chars = norm_chars(d["characters"])
    scenes = [norm_scene(x, i, chars) for i, x in enumerate(d["scenes"])]
    for x in scenes:
        x["kind"] = "story"
    return norm_meta(d, "Смешная история"), chars, scenes


def gen_long(history, genre="funny"):
    NS = 14
    extra = ("В 1-2 сценах можно использовать kind=\"stat\" (stat: value, unit, label) или kind=\"chart\" (chart: labels, values, unit) для смешной «статистики»; "
             "остальные — story." if genre == "whatif" else "Все сцены kind=\"story\".")
    prompt = f"""{STYLE}

Жанр: {GENRE_TEXT[genre]}
Придумай НОВУЮ историю для длинного видео (8-10 минут озвучки). Идеи для вдохновения (не копируй): {ideas(genre)}.
{avoid_block(history)}

Нужен план: 3-5 героев и ровно {NS} сцен-глав. Структура: интригующее начало, нарастание конфликта, 2-3 смешных поворота, неожиданная развязка в последних главах, короткая концовка.
{extra}
{SCENE_FIELDS}
В каждой сцене: "title" (2-4 слова), "beat" (2 предложения: что происходит, какая шутка/поворот), "kind".
Верни ТОЛЬКО JSON:
{{"title": "цепляющий заголовок до 80 символов", "description": "3 предложения", "tags": ["12 тегов"],
 "characters": [{{"id": "...", "name": "...", "gender": "m", "type": "person", "hair": "short", "hair_color": "#3a2a1a", "top": "#8a8fa0", "bottom": "#3a3f55", "acc": "none"}}],
 "scenes": [{{"title": "...", "beat": "...", "kind": "story", "bg": "...", "mood": "...", "cast": [...], "prop": "...", "sticker": "...", "sfx": "..."}}]}}"""

    def check(d):
        assert len(d["scenes"]) >= 10, "мало сцен"
        assert d["characters"], "нет героев"

    plan = ask_json([{"role": "user", "content": prompt}], 8000, check)
    chars = norm_chars(plan["characters"])
    scenes = [norm_scene(x, i, chars) for i, x in enumerate(plan["scenes"][:NS])]
    meta = norm_meta(plan, "Невероятная история")
    roster = "\n".join(f"- {c['id']} ({c['name']}, {'девушка' if c['gender'] == 'f' else 'парень'}, {c['type']})" for c in chars.values())
    outline = "\n".join(f"{i+1}. {x['title']} — {x['beat']}" for i, x in enumerate(scenes))
    batch = 4
    for a in range(0, len(scenes), batch):
        idx = list(range(a, min(a + batch, len(scenes))))
        prev = " ".join(l["text"] for l in scenes[a - 1]["lines"])[-250:] if a else "(начало видео)"
        p2 = f"""{STYLE}

Видео: «{meta['title']}». Герои:
{roster}
Полный план глав:
{outline}

Предыдущая глава закончилась так: {prev}

Напиши реплики для глав {', '.join(str(i+1) for i in idx)}. В КАЖДОЙ главе 90-110 слов суммарно (важно: видео должно идти 8-10 минут), 5-9 реплик:
рассказчик (who="narrator") связывает события, герои (who = id героя) говорят живо и смешно. Только герои из списка выше и только те, кто есть в сцене. Не здоровайся повторно, развивай сюжет.
Верни ТОЛЬКО JSON: {{"{idx[0]+1}": [{{"who": "narrator", "text": "..."}}, {{"who": "id", "text": "..."}}], ...}} — ключи это номера глав."""

        def chk(d):
            for i in idx:
                n = scene_words({"lines": norm_lines(d.get(str(i + 1)), chars)})
                assert n >= 60, f"глава {i+1}: {n} слов"

        d = ask_json([{"role": "user", "content": p2}], 5000, chk)
        for i in idx:
            scenes[i]["lines"] = norm_lines(d[str(i + 1)], chars)
    return meta, chars, scenes
