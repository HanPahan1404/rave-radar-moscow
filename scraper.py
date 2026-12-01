#!/usr/bin/env python3
"""
RAVE RADAR // MSK v2.3 — Автоматический сборщик московских рейвов.
Источники:
  1. Rupor.events (Москва: /msk)
  2. GoToParty (Москва: вечеринки + hardtechno, hardcore, dnb, techno)
  3. Публичные Telegram-каналы из channels.json (t.me/s/<channel>)
"""

import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from urllib.parse import urljoin, urlparse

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

SESSION = requests.Session()
SESSION.headers.update(HEADERS)

RUPOR_URLS = [
    "https://rupor.events/msk",
    "https://rupor.events/",
]

GOTOPARTY_URLS: List[Tuple[str, Optional[str]]] = [
    ("https://gotoparty.ru/events/moscow?ct=c1", None),
    ("https://gotoparty.ru/events/?m=hardtechno&c=14688", "Hard Techno"),
    ("https://gotoparty.ru/events/?m=hardcore&c=14688", "Hardcore"),
    ("https://gotoparty.ru/events/?m=hardcoretechno&c=14688", "Hardcore"),
    ("https://gotoparty.ru/events/?m=dnb&c=14688", "Drum & Bass"),
    ("https://gotoparty.ru/events/?m=techno&c=14688", "Rave"),
]

AGGREGATOR_CHANNELS = {
    "@techno_kalendar",
    "@udelalsya",
    "@tusovkimoskvaturbina",
    "@mskevents_ru",
    "@dnb_nation",
    "@dnb2day",
    "@napervom",
    "@swalka20",
}

CHANNEL_DEFAULT_CLUB: Dict[str, Tuple[str, str]] = {
    "club_dex": ("DEX", "Волгоградский проспект"),
    "rndmciub": ("RNDM", "Курская"),
    "neuroticlub": ("Невротик", "Китай-город"),
    "pravda_club": ("PRAVDA", "Нагатинская"),
    "pravdaclub": ("PRAVDA", "Нагатинская"),
    "dk_kristall": ("ДК Кристалл", "Площадь Ильича"),
    "vk_stadium": ("VK Stadium", "Сокол"),
    "gazgolderclub": ("Gazgolder", "Курская"),
}

CHANNEL_DEFAULT_GENRE: Dict[str, str] = {
    "dnb_nation": "Drum & Bass",
    "dnb2day": "Drum & Bass",
    "neuropunk": "Drum & Bass",
    "piratestation": "Drum & Bass",
    "timeofnight": "Drum & Bass",
    "bassland": "Drum & Bass",
    "monasteriomoscow": "Hard Techno",
    "privatepersons": "Industrial",
}

MOSCOW_CLUBS: List[Tuple[str, str, List[str]]] = [
    ("ARMA", "Дубровка", [r"\barma\b", r"\bарм[аеуы]\b", r"mutabor", r"мутабор", r"шарикоподшипниковск"]),
    ("DEX", "Волгоградский проспект", [r"\bdex\b", r"\bдекс[ае]?\b", r"волгоградский проспект,?\s*32"]),
    ("RNDM", "Курская", [r"\brndm\b", r"\bрндм\b", r"наставническ"]),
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
    ("Невротик",
