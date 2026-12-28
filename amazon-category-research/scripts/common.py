"""公共工具：站点配置、数字解析、JSON 读写、文本归一化。"""

import json
import re
import sys
import unicodedata
from pathlib import Path
from typing import Any, Optional

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# 各站点使用本国语言（lc-main），保证标题与评论是原文而非亚马逊机翻
MARKETPLACES = {
    "US": {"domain": "https://www.amazon.com", "cookie_domain": ".amazon.com", "locale": "en-US", "lang": "en_US",
           "currency": "USD", "symbol": "$", "postcode": "10001", "tz": "America/New_York",
           "accept": "en-US,en;q=0.9"},
    "UK": {"domain": "https://www.amazon.co.uk", "cookie_domain": ".amazon.co.uk", "locale": "en-GB", "lang": "en_GB",
           "currency": "GBP", "symbol": "£", "postcode": "SW1A 1AA", "tz": "Europe/London",
           "accept": "en-GB,en;q=0.9"},
    "DE": {"domain": "https://www.amazon.de", "cookie_domain": ".amazon.de", "locale": "de-DE", "lang": "de_DE",
           "currency": "EUR", "symbol": "€", "postcode": "10115", "tz": "Europe/Berlin",
           "accept": "de-DE,de;q=0.9,en;q=0.6"},
    "FR": {"domain": "https://www.amazon.fr", "cookie_domain": ".amazon.fr", "locale": "fr-FR", "lang": "fr_FR",
           "currency": "EUR", "symbol": "€", "postcode": "75001", "tz": "Europe/Paris",
           "accept": "fr-FR,fr;q=0.9,en;q=0.6"},
    "IT": {"domain": "https://www.amazon.it", "cookie_domain": ".amazon.it", "locale": "it-IT", "lang": "it_IT",
           "currency": "EUR", "symbol": "€", "postcode": "00118", "tz": "Europe/Rome",
           "accept": "it-IT,it;q=0.9,en;q=0.6"},
    "ES": {"domain": "https://www.amazon.es", "cookie_domain": ".amazon.es", "locale": "es-ES", "lang": "es_ES",
           "currency": "EUR", "symbol": "€", "postcode": "28001", "tz": "Europe/Madrid",
           "accept": "es-ES,es;q=0.9,en;q=0.6"},
    "JP": {"domain": "https://www.amazon.co.jp", "cookie_domain": ".amazon.co.jp", "locale": "ja-JP", "lang": "ja_JP",
           "currency": "JPY", "symbol": "¥", "postcode": "100-0001", "tz": "Asia/Tokyo",
           "accept": "ja-JP,ja;q=0.9,en;q=0.6"},
}


def load_json(path, default=None):
    p = Path(path)
    if not p.exists():
        if default is not None:
            return default
        raise FileNotFoundError(f"File not found: {p}")
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(path, data):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(p.suffix + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    tmp.replace(p)


def clean_space(text: str) -> str:
    if not text:
        return ""
    text = text.replace("\u200e", "").replace("\u200f", "").replace("\xa0", " ").replace("\u202f", " ")
    return re.sub(r"\s+", " ", text).strip()


def parse_price(text: str) -> float:
    """兼容 1.234,56 € / €1,234.56 / 1 234,56 € / ¥1,234 等格式"""
    if not text:
        return 0.0
    t = clean_space(text).replace(" ", "")
    m = re.search(r"\d[\d.,]*", t)
    if not m:
        return 0.0
    num = m.group(0).rstrip(".,")
    if "," in num and "." in num:
        # 以最后出现的分隔符作为小数点
        if num.rfind(",") > num.rfind("."):
            num = num.replace(".", "").replace(",", ".")
        else:
            num = num.replace(",", "")
    elif "," in num:
        parts = num.split(",")
        num = num.replace(",", ".") if len(parts[-1]) == 2 else num.replace(",", "")
    elif "." in num:
        parts = num.split(".")
        if len(parts[-1]) == 3 and len(parts) >= 2:
            num = num.replace(".", "")
    try:
        return float(num)
    except ValueError:
        return 0.0


def parse_rating(text: str) -> float:
    if not text:
        return 0.0
    m = re.search(r"([1-5][.,]\d)", text)
    if m:
        return float(m.group(1).replace(",", "."))
    m = re.search(r"\b([1-5])\b", text)
    return float(m.group(1)) if m else 0.0


def parse_count(text: str) -> int:
    """评论数等计数：支持 1.234 / 1,234 / 1 234 / 1,5 k / 2K"""
    if not text:
        return 0
    t = clean_space(text)
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([kKmM])\b", t)
    if m:
        val = float(m.group(1).replace(",", "."))
        return int(val * (1000 if m.group(2).lower() == "k" else 1_000_000))
    m = re.search(r"\d{1,3}(?:[ .,]\d{3})+|\d+", t)
    if m:
        return int(re.sub(r"[ .,]", "", m.group(0)))
    return 0


BOUGHT_PATTERNS = ["bought in past month", "letzten monat", "achet", "acquistat", "comprad", "購入", "past month"]


def parse_monthly_badge(text: str) -> int:
    """月销标签下限值，如 'Plus de 1 k achetés au cours du mois dernier' -> 1000；无法识别返回 0"""
    if not text:
        return 0
    t = clean_space(text).lower()
    if not any(k in t for k in BOUGHT_PATTERNS):
        return 0
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([km])?\s*\+?", t)
    if not m:
        return 0
    val = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit == "k":
        val *= 1000
    elif unit == "m":
        val *= 1_000_000
    return int(val)


def normalize_for_match(text: str) -> str:
    """引用校验用：统一大小写、引号、空白、去除重音差异以外的格式噪声（保留重音字母本身）"""
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", text)
    t = t.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("«", '"').replace("»", '"')
    t = t.replace("…", "...")
    t = re.sub(r"\s+", " ", t).strip().lower()
    return t


def asin_url(domain: str, asin: str) -> str:
    return f"{domain}/dp/{asin}"


def get_market(code: str) -> dict:
    code = (code or "US").upper()
    if code not in MARKETPLACES:
        raise SystemExit(f"Unsupported marketplace {code}; choose from {list(MARKETPLACES)}")
    return {"code": code, **MARKETPLACES[code]}
