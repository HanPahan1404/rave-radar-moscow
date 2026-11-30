#!/usr/bin/env python3
"""
RAVE RADAR // MSK — Автоматический сборщик анонсов из публичных Telegram-каналов.
Работает без API-ключей: читает веб-версию t.me/s/<channel>,
вытаскивает даты, клубы, жанры, BPM, цены и ссылки на билеты.
"""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests
from bs4 import BeautifulSoup

MSK_TZ = timezone(timedelta(hours=3))
BASE_DIR = Path(__file__).resolve().parent
CHANNELS_FILE = BASE_DIR / "channels.json"
EVENTS_FILE = BASE_DIR / "events.json"

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/128.0.0.0 Safari/537.36"
    ),
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}

# Маппинг московских площадок и ближайшего метро
MOSCOW_CLUBS: List[Tuple[str, str, List[str]]] = [
    ("ARMA", "Дубровка", [r"\barma\b", r"\bарм[аеуы]\b", r"mutabor", r"мутабор", r"шарикоподшипниковск"]),
    ("DEX", "Волгоградский проспект", [r"\bdex\b", r"\bдекс[ае]?\b", r"волгоградский проспект,?\s*32"]),
    ("RNDM", "Курская", [r"\brndm\b", r"наставническ"]),
    ("PRAVDA", "Нагатинская", [r"\bpravda\b", r"клуб[еа]?\s+правд[аеу]", r"варшавское шоссе,?\s*26"]),
    ("VK Stadium", "Сокол", [r"vk\s*stadium", r"stadium", r"стадиум", r"ленинградский проспект,?\s*80"]),
    ("Gazgolder", "Курская", [r"gazgolder", r"газгольдер", r"нижний сусальный"]),
    ("Поле / Field", "Белорусская", [r"клуб[еа]?\s+поле", r"\bfield\b", r"3-я улица ямского поля"]),
    ("BASE", "Орджоникидзе / Ленинский пр-т", [r"клуб[еа]?\s+base", r"\bbase\s+club\b", r"орджоникидзе,?\s*11"]),
    ("ДК Кристалл", "Площадь Ильича", [r"дк\s+кристалл", r"кристалл", r"самокатн"]),
    ("Суперметалл", "Бауманская", [r"суперметалл", r"supermetall"]),
    ("Урбан", "Дмитровская", [r"\burban\b", r"клуб[еа]?\s+урбан", r"большая новодмитровская"]),
    ("1930 Moscow", "Павелецкая", [r"1930\s*moscow", r"партийный переулок"]),
    ("МТС Live Холл", "Шоссе Энтузиастов", [r"мтс\s*live", r"mts\s*live"]),
    ("Blanc", "Китай-город", [r"\bblanc\b", r"хохловск"]),
    ("Yauza", "Китай-город", [r"\byauza\b", r"яуза"]),
    ("Ласточка", "Спортивная", [r"ласточк[аеу]", r"лужники"]),
    ("Смена", "Курская", [r"смена\s*2\.0", r"рябовской"]),
    ("Профсоюз", "Менделеевская", [r"профсоюз", r"новослободская,?\s*16"]),
    ("Агломерат", "Курская", [r"agglomerat", r"агломерат", r"костомаровск"]),
    ("Arbat Hall", "Арбатская", [r"arbat\s*hall", r"арбат\s*холл"]),
    ("Дизайн Завод / Флакон", "Дмитровская", [r"дизайн\s*завод", r"флакон"]),
]

# Жанровые правила
GENRE_RULES: List[Tuple[str, List[str]]] = [
    ("Hard Techno", [r"hard\s*-?\s*techno", r"хард\s*-?\s*техно", r"hardtechno", r"нео\s*-?\s*рейв", r"neorave"]),
    ("Schranz", [r"schranz", r"шранц"]),
    ("Gabber", [r"gabber", r"габбер", r"габба"]),
    ("Uptempo", [r"uptempo", r"аптемпо", r"frenchcore", r"френчкор", r"terrorcore"]),
    ("Hardcore", [r"hardcore", r"хардкор", r"хардстайл", r"hardstyle", r"rawstyle"]),
    ("Drum & Bass", [r"drum\s*(?:&|and|n)\s*bass", r"\bdnb\b", r"днб", r"драм[\s-]*н[\s-]*бэйс", r"neurofunk", r"нейрофанк", r"jump\s*up"]),
    ("Industrial", [r"industrial", r"индастриал", r"\bebm\b", r"dark\s*techno"]),
    ("Acid", [r"\bacid\b", r"эйсид", r"303"]),
    ("Rave", [r"\brave\b", r"рейв", r"рэйв", r"техно", r"techno", r"trance", r"транс", r"psytrance"]),
]

MONTHS_RU = {
    "январ": 1, "феврал": 2, "март": 3, "апрел": 4,
    "ма": 5, "июн": 6, "июл": 7, "август": 8,
    "сентябр": 9, "октябр": 10, "ноябр": 11, "декабр": 12,
}

OTHER_CITIES = [
    "санкт-петербург", "петербург", "питер", "спб", "spb",
    "екатеринбург", "екб", "казань", "новосибирск", "нижний новгород",
    "ростов-на-дону", "краснодар", "сочи", "самара", "минск", "тбилиси", "ереван", "берлин"
]

TICKET_DOMAINS = [
    "ticketscloud", "qtickets", "timepad", "afisha.yandex", "ra.co",
    "kassir", "radario", "mts.ru", "vk.com/app", "band.link", "tele-club",
    "monasterio", "system108", "arma", "rndm"
]


def load_channels() -> Tuple[List[str], List[str]]:
    if not CHANNELS_FILE.exists():
        return [], []
    data = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    channels = [c.strip().lstrip("@") for c in data.get("channels", []) if c.strip()]
    keywords = [k.lower().strip() for k in data.get("extra_keywords", []) if k.strip()]
    return channels, keywords


def is_other_city_only(text_low: str, club_name: str) -> bool:
    if club_name != "Москва (площадка уточняется)":
        return False
    mentions_moscow = bool(re.search(r"\bмоскв|\bмск\b|\bmoscow\b", text_low))
    if mentions_moscow:
        return False
    for city in OTHER_CITIES:
        if re.search(rf"\b{re.escape(city)}", text_low):
            return True
    return False


def detect_club(text_low: str) -> Tuple[str, str]:
    for club, metro, patterns in MOSCOW_CLUBS:
        for pat in patterns:
            if re.search(pat, text_low, re.IGNORECASE):
                return club, metro
    return "Москва (площадка уточняется)", "Москва"


def detect_genres(text_low: str) -> List[str]:
    found = []
    for genre, patterns in GENRE_RULES:
        for pat in patterns:
            if re.search(pat, text_low, re.IGNORECASE):
                found.append(genre)
                break
    return found


def extract_date(text: str, post_dt: datetime, now_msk: datetime) -> Optional[str]:
    text_low = text.lower()
    base_year = post_dt.year

    # 1. Формат "12 декабря", "4-5 января", "19 дек"
    m_ru = re.search(
        r"\b(\d{1,2})(?:\s*[-–—/]\s*\d{1,2})?\s+"
        r"(январ[яь]|феврал[яь]|март[а]?|апрел[яь]|ма[яй]|июн[яь]|июл[яь]|"
        r"август[а]?|сентябр[яь]|октябр[яь]|ноябр[яь]|декабр[яь])\b",
        text_low
    )
    if m_ru:
        day = int(m_ru.group(1))
        mon_word = m_ru.group(2)
        month = None
        for prefix, num in MONTHS_RU.items():
            if mon_word.startswith(prefix):
                month = num
                break
        if month and 1 <= day <= 31:
            year = base_year
            # Если пост в ноябре/декабре, а событие в январе/феврале/марте -> следующий год
            if post_dt.month >= 10 and month <= 4:
                year += 1
            try:
                dt = datetime(year, month, day, tzinfo=MSK_TZ)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                pass

    # 2. Формат DD.MM.YYYY или DD.MM или DD/MM
    for m_num in re.finditer(r"\b(\d{1,2})[./](\d{1,2})(?:[./](20\d{2}|\d{2}))?\b", text):
        day = int(m_num.group(1))
        month = int(m_num.group(2))
        yr_str = m_num.group(3)
        if not (1 <= day <= 31 and 1 <= month <= 12):
            continue
        # Отсекаем похожие на время 23.00 или версии 2.0
        if day > 31 or month > 12:
            continue
        if yr_str:
            year = int(yr_str) if len(yr_str) == 4 else 2000 + int(yr_str)
        else:
            year = base_year
            if post_dt.month >= 10 and month <= 4:
                year += 1
        try:
            dt = datetime(year, month, day, tzinfo=MSK_TZ)
            # Не берем слишком далекие или сильно прошлые случайные числа
            if abs((dt - post_dt).days) <= 240:
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # 3. Относительные фразы ("в эту пятницу", "в субботу", "сегодня ночью")
    if re.search(r"\bсегодня\s+ночью|\bуже\s+сегодня", text_low):
        return post_dt.strftime("%Y-%m-%d")
    if re.search(r"\bзавтра\s+ночью|\bуже\s+завтра", text_low):
        return (post_dt + timedelta(days=1)).strftime("%Y-%m-%d")
    if re.search(r"в\s+эту\s+пятницу|в\s+пятницу", text_low):
        days_ahead = (4 - post_dt.weekday()) % 7
        return (post_dt + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    if re.search(r"в\s+эту\s+субботу|в\s+субботу", text_low):
        days_ahead = (5 - post_dt.weekday()) % 7
        return (post_dt + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

    return None


def extract_time(text: str) -> str:
    m = re.search(r"\b([01]?\d|2[0-3]):([0-5]\d)\b", text)
    if m:
        return f"{int(m.group(1)):02d}:{m.group(2)}"
    return "23:00"


def extract_price(text: str) -> Tuple[Optional[int], str]:
    text_low = text.lower()
    if re.search(r"\b(?:вход\s+свободный|бесплатн|free\s+entry|fc/dc\s+free)\b", text_low):
        return 0, "Бесплатно"

    m = re.search(
        r"(?:от\s*)?(\d{3,5})\s*(?:₽|руб\.?|р\b|rub)",
        text_low
    )
    if m:
        val = int(m.group(1))
        if 200 <= val <= 30000:
            formatted = f"{val:,}".replace(",", " ")
            return val, f"от {formatted} ₽"
    return None, "Уточнять"


def extract_bpm(text: str) -> str:
    m = re.search(r"\b(\d{3}(?:\s*[-–—]\s*\d{3})?)\s*bpm\b", text, re.IGNORECASE)
    if m:
        return f"{m.group(1).replace(' ', '')} BPM"
    return ""


def extract_title(text: str, club: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in lines[:4]:
        clean = re.sub(r"https?://\S+", "", ln).strip()
        clean = re.sub(r"^[^\wА-Яа-яA-Za-z0-9«\"']+", "", clean).strip()
        if len(clean) >= 5:
            return clean[:78] + ("…" if len(clean) > 78 else "")
    return f"RAVE NIGHT @ {club}"


def extract_ticket_url(links: List[str]) -> str:
    for url in links:
        low = url.lower()
        if any(dom in low for dom in TICKET_DOMAINS):
            return url
    return ""


def scrape_channel(channel: str, keywords: List[str], now_msk: datetime) -> List[Dict]:
    url = f"https://t.me/s/{channel}"
    events: List[Dict] = []

    try:
        resp = requests.get(url, headers=HEADERS, timeout=15)
        if resp.status_code != 200:
            print(f"[WARN] @{channel}: HTTP {resp.status_code}")
            return events
    except Exception as exc:
        print(f"[WARN] @{channel}: ошибка сети ({exc})")
        return events

    soup = BeautifulSoup(resp.text, "html.parser")
    messages = soup.select(".tgme_widget_message")
    yesterday_str = (now_msk - timedelta(days=1)).strftime("%Y-%m-%d")

    for msg in messages:
        text_el = msg.select_one(".tgme_widget_message_text")
        if not text_el:
            continue

        # Сохраняем переносы строк
        for br in text_el.find_all("br"):
            br.replace_with("\n")
        raw_text = text_el.get_text("\n", strip=True)
        if len(raw_text) < 35:
            continue

        # Дата публикации поста
        time_el = msg.select_one("time[datetime]")
        if time_el and time_el.get("datetime"):
            try:
                post_dt = datetime.fromisoformat(
                    time_el["datetime"].replace("Z", "+00:00")
                ).astimezone(MSK_TZ)
            except ValueError:
                post_dt = now_msk
        else:
            post_dt = now_msk

        # Игнорируем слишком старые посты (старше 60 дней)
        if (now_msk - post_dt).days > 60:
            continue

        text_low = raw_text.lower()
        club, metro = detect_club(text_low)
        genres = detect_genres(text_low)

        # Проверяем релевантность: либо есть жанр/ключевое слово, либо известный клуб + слово об ивенте
        has_kw = any(kw in text_low for kw in keywords)
        if not genres and not has_kw:
            continue

        if is_other_city_only(text_low, club):
            continue

        event_date = extract_date(raw_text, post_dt, now_msk)
        if not event_date or event_date < yesterday_str:
            continue

        if not genres:
            genres = ["Rave"]

        post_id = msg.get("data-post", "")
        source_url = f"https://t.me/{post_id}" if post_id else url
        links = [a["href"] for a in text_el.select("a[href]") if a["href"].startswith("http")]
        ticket_url = extract_ticket_url(links)

        price_num, price_text = extract_price(raw_text)
        title = extract_title(raw_text, club)
        event_time = extract_time(raw_text)
        bpm = extract_bpm(raw_text)

        # Чистое описание
        desc = re.sub(r"\n{3,}", "\n\n", raw_text).strip()
        if len(desc) > 550:
            desc = desc[:547].rstrip() + "…"

        uid = hashlib.md5(f"{source_url}:{event_date}".encode("utf-8")).hexdigest()[:12]

        events.append({
            "id": f"tg-{uid}",
            "title": title,
            "date": event_date,
            "time": event_time,
            "club": club,
            "metro": metro,
            "genres": genres[:4],
            "price": price_num,
            "price_text": price_text,
            "bpm": bpm,
            "description": desc,
            "source_channel": f"@{channel}",
            "source_url": source_url,
            "ticket_url": ticket_url,
            "is_demo": False,
        })

    print(f"[OK] @{channel}: найдено актуальных событий — {len(events)}")
    return events


def deduplicate_events(events: List[Dict]) -> List[Dict]:
    seen = {}
    for ev in events:
        key_title = re.sub(r"\W+", "", ev["title"].lower())[:24]
        dedup_key = (ev["date"], ev["club"].lower(), key_title)
        if dedup_key not in seen:
            seen[dedup_key] = ev
        else:
            # Предпочитаем вариант с ценой или ссылкой на билеты
            prev = seen[dedup_key]
            if (ev.get("ticket_url") and not prev.get("ticket_url")) or (
                ev.get("price") is not None and prev.get("price") is None
            ):
                seen[dedup_key] = ev
    return list(seen.values())


def load_existing_upcoming(now_msk: datetime) -> List[Dict]:
    if not EVENTS_FILE.exists():
        return []
    try:
        data = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
        yesterday_str = (now_msk - timedelta(days=1)).strftime("%Y-%m-%d")
        return [e for e in data.get("events", []) if e.get("date", "") >= yesterday_str]
    except Exception:
        return []


def main():
    now_msk = datetime.now(MSK_TZ)
    channels, keywords = load_channels()
    print(f"=== RAVE RADAR // MSK Scraper ({now_msk.strftime('%Y-%m-%d %H:%M MSK')}) ===")
    print(f"Источников в channels.json: {len(channels)}")

    scraped: List[Dict] = []
    for ch in channels:
        scraped.extend(scrape_channel(ch, keywords, now_msk))

    existing = load_existing_upcoming(now_msk)
    existing_real = [e for e in existing if not e.get("is_demo")]

    if scraped:
        # Объединяем свежие с уже найденными реальными (убираем демо-карточки)
        merged = deduplicate_events(scraped + existing_real)
        status = "live"
    elif existing_real:
        merged = existing_real
        status = "cached_live"
    else:
        # Если каналы еще не дали событий — сохраняем стартовые демо-карточки, чтобы сайт не был пустым
        merged = existing
        status = "starter_demo"

    # Сортируем по дате и времени
    merged.sort(key=lambda x: (x.get("date", "9999-12-31"), x.get("time", "23:59")))

    output = {
        "meta": {
            "updated_at": now_msk.isoformat(timespec="seconds"),
            "sources_checked": len(channels),
            "total_events": len(merged),
            "status": status,
        },
        "events": merged,
    }

    EVENTS_FILE.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Готово! Записано событий в events.json: {len(merged)} (статус: {status})")


if __name__ == "__main__":
    main()
