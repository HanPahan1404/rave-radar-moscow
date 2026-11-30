#!/usr/bin/env python3
"""
RAVE RADAR // MSK v2 — Автоматический сборщик московских рейвов.
Источники:
  1. Rupor.events (Москва)
  2. GoToParty (hardtechno, techno, hardcore, dnb — Москва)
  3. Публичные Telegram-каналы из channels.json (t.me/s/<channel>)

Работает без API-ключей. Автоматически отсеивает релизы/подкасты/немосковские
события, определяет клуб, метро, жанры, BPM и цену, убирает дубли и
сортирует афишу по дате.
"""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin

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
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "ru-RU,ru;q=0.9,en-US;q=0.8,en;q=0.7",
}

# Страницы сайтов-агрегаторов (Москва)
RUPOR_URLS = [
    "https://rupor.events/moscow",
    "https://rupor.events/",
]

GOTOPARTY_URLS: List[Tuple[str, Optional[str]]] = [
    ("https://gotoparty.ru/moskva/hardtechno", "Hard Techno"),
    ("https://gotoparty.ru/moskva/hardcore", "Hardcore"),
    ("https://gotoparty.ru/moskva/dnb", "Drum & Bass"),
    ("https://gotoparty.ru/moskva/techno", "Rave"),
    ("https://gotoparty.ru/moskva/rave", "Rave"),
]

# Расширенная база московских площадок и метро
MOSCOW_CLUBS: List[Tuple[str, str, List[str]]] = [
    ("ARMA", "Дубровка", [r"\barma\b", r"\bарм[аеуы]\b", r"mutabor", r"мутабор", r"шарикоподшипниковск"]),
    ("DEX", "Волгоградский проспект", [r"\bdex\b", r"\bдекс[ае]?\b", r"волгоградский проспект,?\s*32"]),
    ("RNDM", "Курская", [r"\brndm\b", r"наставническ"]),
    ("PRAVDA", "Нагатинская", [r"\bpravda\b", r"клуб[еа]?\s+правд[аеу]", r"варшавское шоссе,?\s*26"]),
    ("VK Stadium", "Сокол", [r"vk\s*stadium", r"\bstadium\b", r"стадиум", r"ленинградский проспект,?\s*80"]),
    ("Gazgolder", "Курская", [r"gazgolder", r"газгольдер", r"нижний сусальный"]),
    ("Поле / Field", "Белорусская", [r"клуб[еа]?\s+поле", r"\bfield\b", r"3-я улица ямского поля"]),
    ("fābula HQ", "Курская / Бауманская", [r"f[aā]bula", r"фабула"]),
    ("Castle Concert Hall", "Москва", [r"castle\s*concert\s*hall", r"castle\s*hall"]),
    ("BASE", "Ленинский проспект", [r"клуб[еа]?\s+base", r"\bbase\s+club\b", r"орджоникидзе,?\s*11"]),
    ("ДК Кристалл", "Площадь Ильича", [r"дк\s+кристалл", r"завод\s+кристалл", r"самокатн"]),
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
    ("Графит", "Шоссе Энтузиастов", [r"\bграфит\b", r"электродная,?\s*2"]),
    ("Munk / Мунк", "Курская", [r"\bmunk\b", r"\bмунк\b"]),
    ("Original", "Курская", [r"\boriginal\b", r"земляной вал,?\s*9а"]),
    ("Свобода", "Дмитровская", [r"свобода\s*концерт", r"клуб\s+свобода"]),
    ("Клуб Город", "Менделеевская", [r"клуб\s+город", r"лесная,?\s*30"]),
    ("Powerhouse", "Таганская", [r"powerhouse", r"пауэрхаус", r"гончарная,?\s*7"]),
    ("16 Тонн", "Улица 1905 года", [r"16\s*тонн"]),
    ("Артплей / Artplay", "Курская", [r"artplay", r"артплей"]),
    ("Винзавод", "Курская", [r"винзавод"]),
]

# Жанровые правила
GENRE_RULES: List[Tuple[str, List[str]]] = [
    ("Hard Techno", [r"hard\s*-?\s*techno", r"хард\s*-?\s*техно", r"hardtechno", r"нео\s*-?\s*рейв", r"neorave"]),
    ("Schranz", [r"schranz", r"шранц"]),
    ("Gabber", [r"gabber", r"габбер", r"габба"]),
    ("Uptempo", [r"uptempo", r"аптемпо", r"frenchcore", r"френчкор", r"terrorcore"]),
    ("Hardcore", [r"hardcore", r"хардкор", r"хардстайл", r"hardstyle", r"rawstyle"]),
    ("Drum & Bass", [
        r"drum\s*(?:&|and|n)\s*bass", r"\bdnb\b", r"\bднб\b", r"драм[\s-]*н[\s-]*бэйс",
        r"neurofunk", r"нейрофанк", r"jump\s*up", r"\bjungle\b", r"джангл"
    ]),
    ("Industrial", [r"industrial", r"индастриал", r"\bebm\b", r"dark\s*techno"]),
    ("Acid", [r"\bacid\b", r"эйсид", r"\b303\b"]),
    ("Rave", [r"\brave\b", r"рейв", r"рэйв", r"техно", r"techno", r"trance", r"транс", r"psytrance", r"electronic"]),
]

# Стоп-фразы: отсекаем новости про релизы, подкасты, мерч, попсу и фотоотчёты
NOISE_PATTERNS = [
    r"дайджест\s+релиз",
    r"дайджест\s+новост",
    r"новый\s+релиз",
    r"вышел\s+(?:трек|альбом|ep|сингл|микс|подкаст)",
    r"слушать\s+на\s+всех\s+площадках",
    r"уже\s+на\s+всех\s+площадках",
    r"новый\s+подкаст",
    r"фотоотч[её]т",
    r"видеоотч[её]т",
    r"aftermovie|афтермуви",
    r"дроп\s+мерча|новый\s+мерч|коллекция\s+мерча",
    r"итоги\s+года",
    r"music\s*loto|музыкальное\s+лото",
    r"квиз|quiz|стендап|stand\s*up",
]

# Признаки того, что пост в Telegram — именно анонс вечеринки, а не просто текст с датой
EVENT_CUES = [
    r"билет", r"tickets?", r"вход", r"лайнап", r"line[\s-]?up",
    r"танцпол", r"сцен[аыу]", r"fc\s*/\s*dc", r"двери", r"старт\s+в",
    r"вечеринк", r"фестивал", r"рейв", r"ночь\s+в", r"клуб", r"площадк",
    r"начало\s+в", r"\b2[0-3]:[0-5]\d\b", r"\b00:00\b",
]

MONTHS_RU = {
    "январ": 1, "янв": 1,
    "феврал": 2, "фев": 2,
    "март": 3, "мар": 3,
    "апрел": 4, "апр": 4,
    "ма": 5,
    "июн": 6,
    "июл": 7,
    "август": 8, "авг": 8,
    "сентябр": 9, "сен": 9,
    "октябр": 10, "окт": 10,
    "ноябр": 11, "ноя": 11,
    "декабр": 12, "дек": 12,
}

OTHER_CITIES = [
    "санкт-петербург", "петербург", "питер", "спб", "spb",
    "екатеринбург", "екб", "казань", "новосибирск", "нижний новгород",
    "ростов-на-дону", "краснодар", "сочи", "самара", "минск", "тбилиси",
    "ереван", "берлин", "калининград", "воронеж", "уфа", "пермь"
]

TICKET_DOMAINS = [
    "ticketscloud", "qtickets", "timepad", "afisha.yandex", "ra.co",
    "kassir", "radario", "mts.ru", "vk.com/app", "band.link", "tele-club",
    "monasterio", "system108", "arma", "rndm", "gotoparty", "rupor.events"
]


def load_channels() -> Tuple[List[str], List[str]]:
    if not CHANNELS_FILE.exists():
        return [], []
    data = json.loads(CHANNELS_FILE.read_text(encoding="utf-8"))
    channels = [c.strip().lstrip("@") for c in data.get("channels", []) if c.strip()]
    keywords = [k.lower().strip() for k in data.get("extra_keywords", []) if k.strip()]
    return channels, keywords


def is_noise_text(text_low: str) -> bool:
    for pat in NOISE_PATTERNS:
        if re.search(pat, text_low, re.IGNORECASE):
            return True
    return False


def has_event_cue(text_low: str, club_name: str) -> bool:
    if club_name != "Москва (площадка уточняется)":
        return True
    return any(re.search(pat, text_low, re.IGNORECASE) for pat in EVENT_CUES)


def is_other_city_only(text_low: str, club_name: str) -> bool:
    if club_name != "Москва (площадка уточняется)":
        return False
    if re.search(r"\bмоскв|\bмск\b|\bmoscow\b", text_low):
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


def extract_date(text: str, ref_dt: datetime) -> Optional[str]:
    text_low = text.lower()
    base_year = ref_dt.year

    # 0. ISO формат YYYY-MM-DD (часто встречается в JSON-LD и атрибутах)
    m_iso = re.search(r"(?<!\d)(202[5-9])-(\d{2})-(\d{2})(?!\d)", text)
    if m_iso:
        try:
            dt = datetime(int(m_iso.group(1)), int(m_iso.group(2)), int(m_iso.group(3)), tzinfo=MSK_TZ)
            return dt.strftime("%Y-%m-%d")
        except ValueError:
            pass

    # 1. Русские месяцы: "12 декабря", "4-5 января", "19 дек"
    m_ru = re.search(
        r"\b(\d{1,2})(?:\s*[-–—/]\s*\d{1,2})?\s+"
        r"(январ[яь]|янв\.?|феврал[яь]|фев\.?|март[а]?|мар\.?|апрел[яь]|апр\.?|"
        r"ма[яй]|июн[яь]|июл[яь]|август[а]?|авг\.?|сентябр[яь]|сен\.?|"
        r"октябр[яь]|окт\.?|ноябр[яь]|ноя\.?|декабр[яь]|дек\.?)\b",
        text_low
    )
    if m_ru:
        day = int(m_ru.group(1))
        mon_word = m_ru.group(2).rstrip(".")
        month = None
        for prefix, num in MONTHS_RU.items():
            if mon_word.startswith(prefix):
                month = num
                break
        if month and 1 <= day <= 31:
            year = base_year
            if ref_dt.month >= 10 and month <= 4:
                year += 1
            try:
                dt = datetime(year, month, day, tzinfo=MSK_TZ)
                return dt.strftime("%Y-%m-%d")
            except ValueError:
                pass

    # 2. Цифровой формат DD.MM.YYYY или DD.MM или DD/MM
    for m_num in re.finditer(r"\b(\d{1,2})[./](\d{1,2})(?:[./](20\d{2}|\d{2}))?\b", text):
        day = int(m_num.group(1))
        month = int(m_num.group(2))
        yr_str = m_num.group(3)
        if not (1 <= day <= 31 and 1 <= month <= 12):
            continue
        if yr_str:
            year = int(yr_str) if len(yr_str) == 4 else 2000 + int(yr_str)
        else:
            year = base_year
            if ref_dt.month >= 10 and month <= 4:
                year += 1
        try:
            dt = datetime(year, month, day, tzinfo=MSK_TZ)
            if abs((dt - ref_dt).days) <= 240:
                return dt.strftime("%Y-%m-%d")
        except ValueError:
            continue

    # 3. Относительные фразы
    if re.search(r"\bсегодня\s+ночью|\bуже\s+сегодня", text_low):
        return ref_dt.strftime("%Y-%m-%d")
    if re.search(r"\bзавтра\s+ночью|\bуже\s+завтра", text_low):
        return (ref_dt + timedelta(days=1)).strftime("%Y-%m-%d")
    if re.search(r"в\s+эту\s+пятницу|в\s+пятницу", text_low):
        days_ahead = (4 - ref_dt.weekday()) % 7
        return (ref_dt + timedelta(days=days_ahead)).strftime("%Y-%m-%d")
    if re.search(r"в\s+эту\s+субботу|в\s+субботу", text_low):
        days_ahead = (5 - ref_dt.weekday()) % 7
        return (ref_dt + timedelta(days=days_ahead)).strftime("%Y-%m-%d")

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

    # Поддержка цен с пробелом внутри: "1 500 ₽", "3 200 руб", "от 1800₽"
    m = re.search(
        r"(?:от\s*)?(\d{1,2}\s?\d{3}|\d{3,5})\s*(?:₽|руб\.?|р\b|rub)",
        text_low
    )
    if m:
        val = int(re.sub(r"\s+", "", m.group(1)))
        if 200 <= val <= 35000:
            formatted = f"{val:,}".replace(",", " ")
            return val, f"от {formatted} ₽"
    return None, "Уточнять"


def extract_bpm(text: str) -> str:
    m = re.search(r"\b(\d{3}(?:\s*[-–—]\s*\d{3})?)\s*bpm\b", text, re.IGNORECASE)
    if m:
        return f"{m.group(1).replace(' ', '')} BPM"
    return ""


def clean_title(raw: str, club: str) -> str:
    clean = re.sub(r"https?://\S+", "", raw).strip()
    clean = re.sub(r"\s+", " ", clean)
    clean = re.sub(r"^[^\wА-Яа-яA-Za-z0-9«\"']+", "", clean).strip()
    if len(clean) < 3:
        return f"RAVE NIGHT @ {club}"
    return clean[:82] + ("…" if len(clean) > 82 else "")


def extract_title_from_post(text: str, club: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    for ln in lines[:4]:
        cand = clean_title(ln, club)
        if len(cand) >= 5 and not cand.startswith("RAVE NIGHT @"):
            return cand
    return f"RAVE NIGHT @ {club}"


def extract_ticket_url(links: List[str]) -> str:
    for url in links:
        low = url.lower()
        if any(dom in low for dom in TICKET_DOMAINS):
            return url
    return ""


def build_event_obj(
    *,
    prefix: str,
    title: str,
    date_iso: str,
    time_str: str,
    club: str,
    metro: str,
    genres: List[str],
    price: Optional[int],
    price_text: str,
    bpm: str,
    description: str,
    source_channel: str,
    source_url: str,
    ticket_url: str,
) -> Dict:
    uid = hashlib.md5(f"{source_url}:{date_iso}:{title.lower()}".encode("utf-8")).hexdigest()[:12]
    return {
        "id": f"{prefix}-{uid}",
        "title": title,
        "date": date_iso,
        "time": time_str,
        "club": club,
        "metro": metro,
        "genres": genres[:4] if genres else ["Rave"],
        "price": price,
        "price_text": price_text,
        "bpm": bpm,
        "description": description,
        "source_channel": source_channel,
        "source_url": source_url,
        "ticket_url": ticket_url,
        "is_demo": False,
    }


# ---------------------------------------------------------
# Парсинг JSON-LD (универсальный способ для сайтов-агрегаторов)
# ---------------------------------------------------------
def extract_events_from_jsonld(
    soup: BeautifulSoup,
    base_url: str,
    source_label: str,
    default_genre: Optional[str],
    now_msk: datetime,
) -> List[Dict]:
    events: List[Dict] = []
    yesterday_str = (now_msk - timedelta(days=1)).strftime("%Y-%m-%d")

    def walk(obj):
        if isinstance(obj, list):
            for item in obj:
                walk(item)
        elif isinstance(obj, dict):
            typ = str(obj.get("@type", "")).lower()
            if "event" in typ and obj.get("name") and obj.get("startDate"):
                process_node(obj)
            for v in obj.values():
                if isinstance(v, (dict, list)):
                    walk(v)

    def process_node(node: Dict):
        name = str(node.get("name", "")).strip()
        start_raw = str(node.get("startDate", "")).strip()
        desc = str(node.get("description", "")).strip()
        ev_url = urljoin(base_url, str(node.get("url", "") or base_url))

        loc = node.get("location") or {}
        if isinstance(loc, list) and loc:
            loc = loc[0]
        loc_name = loc.get("name", "") if isinstance(loc, dict) else str(loc)
        loc_addr = ""
        if isinstance(loc, dict) and isinstance(loc.get("address"), dict):
            loc_addr = " ".join(
                str(loc["address"].get(k, ""))
                for k in ("addressLocality", "streetAddress")
                if loc["address"].get(k)
            )
        elif isinstance(loc, dict) and isinstance(loc.get("address"), str):
            loc_addr = loc["address"]

        combined = f"{name}\n{loc_name} {loc_addr}\n{desc}"
        low = combined.lower()

        if is_noise_text(low):
            return

        date_iso = extract_date(start_raw, now_msk) or extract_date(combined, now_msk)
        if not date_iso or date_iso < yesterday_str:
            return

        club, metro = detect_club(f"{loc_name} {loc_addr} {low}".lower())
        if club == "Москва (площадка уточняется)" and loc_name.strip():
            club = loc_name.strip()[:45]

        if is_other_city_only(low, club):
            return

        genres = detect_genres(low)
        if default_genre and default_genre not in genres:
            genres.insert(0, default_genre)
        if not genres:
            genres = ["Rave"]

        # Цена из offers
        price_num, price_text = None, "Уточнять"
        offers = node.get("offers")
        if isinstance(offers, list) and offers:
            offers = offers[0]
        if isinstance(offers, dict):
            raw_p = offers.get("price") or offers.get("lowPrice")
            if raw_p is not None:
                try:
                    val = int(float(str(raw_p).replace(" ", "")))
                    if val == 0:
                        price_num, price_text = 0, "Бесплатно"
                    elif 100 <= val <= 50000:
                        price_num = val
                        price_text = f"от {val:,}".replace(",", " ") + " ₽"
                except ValueError:
                    pass
        if price_num is None:
            price_num, price_text = extract_price(combined)

        time_str = extract_time(start_raw) if ":" in start_raw else extract_time(combined)
        bpm = extract_bpm(combined)
        clean_desc = re.sub(r"<[^>]+>", " ", desc)
        clean_desc = re.sub(r"\s+", " ", clean_desc).strip()
        if not clean_desc:
            clean_desc = f"{name} — {club}. Подробности и билеты по ссылке источника."
        elif len(clean_desc) > 500:
            clean_desc = clean_desc[:497].rstrip() + "…"

        events.append(build_event_obj(
            prefix="web",
            title=clean_title(name, club),
            date_iso=date_iso,
            time_str=time_str,
            club=club,
            metro=metro,
            genres=genres,
            price=price_num,
            price_text=price_text,
            bpm=bpm,
            description=clean_desc,
            source_channel=source_label,
            source_url=ev_url,
            ticket_url=ev_url,
        ))

    for script in soup.select('script[type="application/ld+json"]'):
        raw = script.string or script.get_text()
        if not raw or not raw.strip():
            continue
        try:
            parsed = json.loads(raw)
            walk(parsed)
        except Exception:
            continue

    return events


# ---------------------------------------------------------
# HTML-фоллбек для карточек агрегаторов (Rupor.events / GoToParty)
# ---------------------------------------------------------
def extract_events_from_cards(
    soup: BeautifulSoup,
    base_url: str,
    source_label: str,
    default_genre: Optional[str],
    now_msk: datetime,
    require_rave_genre: bool = False,
) -> List[Dict]:
    events: List[Dict] = []
    yesterday_str = (now_msk - timedelta(days=1)).strftime("%Y-%m-%d")
    seen_hrefs = set()

    # Ищем карточки событий или ссылки на страницы событий
    candidates = soup.select(
        "article, [class*='event-card'], [class*='event_card'], "
        "[class*='EventCard'], [class*='party-card'], [class*='card']"
    )
    if not candidates:
        candidates = soup.select("a[href*='/event'], a[href*='/party'], a[href*='/afisha']")

    for el in candidates:
        link_el = el if el.name == "a" else el.select_one("a[href]")
        href = link_el.get("href", "").strip() if link_el else ""
        full_url = urljoin(base_url, href) if href else base_url

        if full_url in seen_hrefs and href:
            continue

        raw_text = el.get_text("\n", strip=True)
        if len(raw_text) < 18 or len(raw_text) > 1200:
            continue

        text_low = raw_text.lower()
        if is_noise_text(text_low):
            continue

        date_iso = extract_date(raw_text, now_msk)
        if not date_iso or date_iso < yesterday_str:
            continue

        club, metro = detect_club(text_low)
        if is_other_city_only(text_low, club):
            continue

        genres = detect_genres(text_low)
        if require_rave_genre and not genres and club == "Москва (площадка уточняется)":
            continue
        if default_genre and default_genre not in genres:
            genres.insert(0, default_genre)
        if not genres:
            genres = ["Rave"]

        # Заголовок берем из h1-h4 или первой осмысленной строки
        h_el = el.select_one("h1, h2, h3, h4, [class*='title'], [class*='name']")
        if h_el and len(h_el.get_text(strip=True)) >= 3:
            title = clean_title(h_el.get_text(" ", strip=True), club)
        else:
            title = extract_title_from_post(raw_text, club)

        price_num, price_text = extract_price(raw_text)
        time_str = extract_time(raw_text)
        bpm = extract_bpm(raw_text)
        desc = re.sub(r"\n{2,}", "\n", raw_text).strip()
        if len(desc) > 450:
            desc = desc[:447].rstrip() + "…"

        if href:
            seen_hrefs.add(full_url)

        events.append(build_event_obj(
            prefix="web",
            title=title,
            date_iso=date_iso,
            time_str=time_str,
            club=club,
            metro=metro,
            genres=genres,
            price=price_num,
            price_text=price_text,
            bpm=bpm,
            description=desc,
            source_channel=source_label,
            source_url=full_url,
            ticket_url=full_url,
        ))

    return events


def scrape_web_source(
    url: str,
    source_label: str,
    now_msk: datetime,
    default_genre: Optional[str] = None,
    require_rave_genre: bool = False,
) -> List[Dict]:
    try:
        resp = requests.get(url, headers=HEADERS, timeout=18)
        if resp.status_code != 200:
            print(f"[WARN] {source_label} ({url}): HTTP {resp.status_code}")
            return []
    except Exception as exc:
        print(f"[WARN] {source_label} ({url}): ошибка сети ({exc})")
        return []

    soup = BeautifulSoup(resp.text, "html.parser")
    events = extract_events_from_jsonld(soup, url, source_label, default_genre, now_msk)
    if not events:
        events = extract_events_from_cards(
            soup, url, source_label, default_genre, now_msk, require_rave_genre=require_rave_genre
        )
    print(f"[OK] {source_label} ({url}): найдено событий — {len(events)}")
    return events


def scrape_rupor(now_msk: datetime) -> List[Dict]:
    for url in RUPOR_URLS:
        found = scrape_web_source(
            url, "rupor.events", now_msk, default_genre=None, require_rave_genre=True
        )
        if found:
            return found
    return []


def scrape_gotoparty(now_msk: datetime) -> List[Dict]:
    all_found: List[Dict] = []
    for url, genre in GOTOPARTY_URLS:
        all_found.extend(
            scrape_web_source(url, "gotoparty.ru", now_msk, default_genre=genre, require_rave_genre=False)
        )
    return all_found


# ---------------------------------------------------------
# Парсинг публичных Telegram-каналов (t.me/s/<channel>)
# ---------------------------------------------------------
def scrape_telegram_channel(channel: str, keywords: List[str], now_msk: datetime) -> List[Dict]:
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

        for br in text_el.find_all("br"):
            br.replace_with("\n")
        raw_text = text_el.get_text("\n", strip=True)
        if len(raw_text) < 35:
            continue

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

        if (now_msk - post_dt).days > 60:
            continue

        text_low = raw_text.lower()
        if is_noise_text(text_low):
            continue

        club, metro = detect_club(text_low)
        genres = detect_genres(text_low)
        has_kw = any(kw in text_low for kw in keywords)

        if not genres and not has_kw:
            continue
        if not has_event_cue(text_low, club):
            continue
        if is_other_city_only(text_low, club):
            continue

        event_date = extract_date(raw_text, post_dt)
        if not event_date or event_date < yesterday_str:
            continue

        if not genres:
            genres = ["Rave"]

        post_id = msg.get("data-post", "")
        source_url = f"https://t.me/{post_id}" if post_id else url
        links = [a["href"] for a in text_el.select("a[href]") if a["href"].startswith("http")]
        ticket_url = extract_ticket_url(links)

        price_num, price_text = extract_price(raw_text)
        title = extract_title_from_post(raw_text, club)
        event_time = extract_time(raw_text)
        bpm = extract_bpm(raw_text)

        desc = re.sub(r"\n{3,}", "\n\n", raw_text).strip()
        if len(desc) > 550:
            desc = desc[:547].rstrip() + "…"

        events.append(build_event_obj(
            prefix="tg",
            title=title,
            date_iso=event_date,
            time_str=event_time,
            club=club,
            metro=metro,
            genres=genres,
            price=price_num,
            price_text=price_text,
            bpm=bpm,
            description=desc,
            source_channel=f"@{channel}",
            source_url=source_url,
            ticket_url=ticket_url,
        ))

    print(f"[OK] @{channel}: найдено актуальных событий — {len(events)}")
    return events


def event_quality_score(ev: Dict) -> int:
    score = 0
    if ev.get("club") and ev["club"] != "Москва (площадка уточняется)":
        score += 3
    if ev.get("price") is not None:
        score += 2
    if ev.get("ticket_url"):
        score += 2
    if ev.get("bpm"):
        score += 1
    score += min(len(ev.get("genres", [])), 3)
    return score


def deduplicate_events(events: List[Dict]) -> List[Dict]:
    by_key: Dict[Tuple, Dict] = {}
    for ev in events:
        norm_title = re.sub(r"\W+", "", ev["title"].lower())[:22]
        club_key = ev["club"].lower()

        # Если один и тот же клуб/промо-канал в Телеге запостил 5 анонсов артистов на одну дату —
        # склеиваем по (дата, канал), оставляя самый информативный пост.
        if ev["source_channel"].startswith("@") and club_key == "москва (площадка уточняется)":
            dedup_key = ("tg_same_day", ev["date"], ev["source_channel"].lower())
        else:
            dedup_key = ("ev", ev["date"], club_key, norm_title)

        if dedup_key not in by_key:
            by_key[dedup_key] = ev
        else:
            prev = by_key[dedup_key]
            # Объединяем жанры из дублей и оставляем более полную карточку
            merged_genres = list(dict.fromkeys((prev.get("genres") or []) + (ev.get("genres") or [])))[:4]
            winner = ev if event_quality_score(ev) > event_quality_score(prev) else prev
            winner["genres"] = merged_genres
            by_key[dedup_key] = winner

    return list(by_key.values())


def load_existing_clean(now_msk: datetime) -> List[Dict]:
    if not EVENTS_FILE.exists():
        return []
    try:
        data = json.loads(EVENTS_FILE.read_text(encoding="utf-8"))
        yesterday_str = (now_msk - timedelta(days=1)).strftime("%Y-%m-%d")
        out = []
        for e in data.get("events", []):
            if e.get("date", "") < yesterday_str:
                continue
            low = f"{e.get('title', '')} {e.get('description', '')}".lower()
            if is_noise_text(low):
                continue
            out.append(e)
        return out
    except Exception:
        return []


def main():
    now_msk = datetime.now(MSK_TZ)
    channels, keywords = load_channels()
    print(f"=== RAVE RADAR // MSK v2 ({now_msk.strftime('%Y-%m-%d %H:%M MSK')}) ===")

    scraped: List[Dict] = []

    # 1. Сайты-агрегаторы
    scraped.extend(scrape_rupor(now_msk))
    scraped.extend(scrape_gotoparty(now_msk))

    # 2. Telegram-каналы
    print(f"Telegram-каналов в channels.json: {len(channels)}")
    for ch in channels:
        scraped.extend(scrape_telegram_channel(ch, keywords, now_msk))

    sources_total = len(channels) + 2  # + Rupor + GoToParty

    if scraped:
        merged = deduplicate_events(scraped)
        status = "live"
    else:
        existing = load_existing_clean(now_msk)
        merged = existing
        status = "cached_live" if any(not e.get("is_demo") for e in existing) else "starter_demo"

    merged.sort(key=lambda x: (x.get("date", "9999-12-31"), x.get("time", "23:59")))

    output = {
        "meta": {
            "updated_at": now_msk.isoformat(timespec="seconds"),
            "sources_checked": sources_total,
            "total_events": len(merged),
            "status": status,
        },
        "events": merged,
    }

    EVENTS_FILE.write_text(
        json.dumps(output, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    print(f"Готово! В events.json записано событий: {len(merged)} (статус: {status})")


if __name__ == "__main__":
    main()
