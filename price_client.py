"""قیمت دلار، ارز، طلا، سکه و رمزارز.

- دلار، ارز، طلا، سکه، انس طلا و انس نقره: وب‌سرویس tgju (پکیج PyPI: tgju)،
  لحظه‌ای و به ریال؛ خروجی این ماژول به تومان است.
- رمزارز: CoinGecko به دلار، و تومان با نرخ دلار آزاد همان لحظه.
"""

import asyncio
import json
import re
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from qa_store import normalize_persian

try:  # پکیج رسمی tgju؛ آدرس اندپوینت و تابع قیمت از خودش گرفته می‌شود
    import tgju

    _TGJU_URL = tgju.DEFAULT_API_BASE_URL  # https://api.tgju.org/v1/widget/tmp?keys=
except Exception as _tgju_error:  # pragma: no cover - اگر روی دستگاه نصب نبود
    print(f"[Price] پکیج tgju نصب نیست: {_tgju_error}")
    tgju = None
    _TGJU_URL = "https://api.tgju.org/v1/widget/tmp?keys="

try:
    from curl_cffi import requests as _http

    _IMPERSONATE: Optional[str] = "chrome"
except ImportError:  # pragma: no cover - مسیر جایگزین
    import requests as _http

    _IMPERSONATE = None

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
}

SESSION = _http.Session(impersonate=_IMPERSONATE) if _IMPERSONATE else _http.Session()
TIMEOUT = 15
CACHE_TTL = 30     # ثانیه؛ قیمت‌های tgju
CRYPTO_TTL = 60    # ثانیه؛ CoinGecko
COINGECKO_URL = "https://api.coingecko.com/api/v3/simple/price"

CACHE: Dict[str, Tuple[float, Any]] = {}
CACHE_LOCK = threading.Lock()

_TOMAN = "تومان"
_USD = "دلار"


# --------------------------------------------------------------------------- #
# ابزارهای کمکی
# --------------------------------------------------------------------------- #
def _num(value: Any) -> Optional[float]:
    """عدد فارسی/انگلیسی با جداکنندهٔ هزار را به float تبدیل می‌کند."""
    if value is None:
        return None
    text = str(value).replace(",", "").replace("٬", "").strip()
    try:
        return float(text)
    except ValueError:
        return None


def _clock(stamp: Any) -> Optional[str]:
    """فقط ساعت به‌روزرسانی را از مهر زمانی جدا می‌کند (تاریخ میلادی گمراه‌کننده است)."""
    if not stamp:
        return None
    match = re.search(r"(\d{1,2}:\d{2})", str(stamp))
    return match.group(1) if match else None


def _fetch_widget(key: str) -> Optional[Dict[str, Any]]:
    """آخرین دادهٔ یک شاخص tgju از همان اندپوینتی که پکیج tgju استفاده می‌کند."""
    url = _TGJU_URL + key
    try:
        resp = SESSION.get(
            url,
            headers=HEADERS,
            timeout=TIMEOUT,
            **( {"impersonate": _IMPERSONATE} if _IMPERSONATE else {} ),
        )
        if resp.status_code == 200:
            items = (resp.json().get("response") or {}).get("indicators") or []
            for item in items:
                if item.get("name") == key:
                    return item
    except Exception as exc:
        print(f"[Price] درخواست tgju ناموفق بود: {exc}")

    # اگر کتابخانه از فیلتر رد نشد، همان آدرس با curl دوباره امتحان می‌شود
    try:
        proc = subprocess.run(
            ["curl", "-sS", "--max-time", str(TIMEOUT), "-A", HEADERS["User-Agent"], url],
            capture_output=True,
            timeout=TIMEOUT + 5,
        )
        if proc.returncode == 0 and proc.stdout:
            payload = json.loads(proc.stdout.decode("utf-8", "replace"))
            items = (payload.get("response") or {}).get("indicators") or []
            for item in items:
                if item.get("name") == key:
                    return item
    except Exception:
        pass
    return None


def _indicator(key: str) -> Optional[Dict[str, Any]]:
    """دادهٔ یک شاخص tgju با کش نیم‌دقیقه‌ای."""
    now = time.time()
    with CACHE_LOCK:
        hit = CACHE.get(key)
    if hit and (now - hit[0]) < CACHE_TTL:
        return hit[1]

    data = _fetch_widget(key)
    if data is None and tgju is not None:
        # مسیر دوم: خود تابع پکیج tgju
        try:
            price = asyncio.run(tgju.get_currency_price(key, {key: key}))
            data = {"name": key, "p": price, "dp": None, "updated_at": ""}
        except Exception as exc:
            print(f"[Price] tgju برای «{key}» جواب نداد: {exc}")

    if data is None:
        print(f"[Price] قیمت «{key}» خوانده نشد.")
        return None

    with CACHE_LOCK:
        CACHE[key] = (now, data)
    return data


def dollar_toman() -> Optional[int]:
    """نرخ دلار آزاد به تومان (برای تبدیل ارزش‌ها و رمزارز)."""
    row = _indicator("price_dollar_rl")
    value = _num(row.get("p")) if row else None
    if value is None:
        return None
    return int(round(value / 10))


def _fillers() -> List[str]:
    return [
        "به من بگو", "بگو", "قیمتش", "قیمت", "چنده", "چند است", "چقدر", "الان",
        "امروز", "لطفاً", "لطفا", "می‌تونی", "میشه", "برام", "برای من", "یه", "یک",
        "بازار", "کی", "چیه", "چیست", "است", "هست", "از", "در", "رو", "را", "به",
    ]


def _clean_query(text: str) -> str:
    """حذف کلمه‌های اضافی جمله‌های گفتاری، مثل «قیمت دلار چنده»."""
    norm = normalize_persian(text or "")
    for filler in _fillers():
        norm = re.sub(
            rf"(?<!\w){re.escape(normalize_persian(filler))}(?!\w)", " ", norm
        )
    return " ".join(norm.split())


# --------------------------------------------------------------------------- #
# دارایی‌ها
# --------------------------------------------------------------------------- #
_METAL_ASSETS = [
    {
        "label": "طلای ۱۸ عیار (هر گرم)",
        "key": "geram18",
        "kind": _TOMAN,
        "aliases": ["طلای ۱۸", "طلای 18", "طلا ۱۸", "طلا 18", "طلای هجده", "گرم طلا", "طلای گرم", "طلا"],
    },
    {
        "label": "طلای ۲۴ عیار (هر گرم)",
        "key": "geram24",
        "kind": _TOMAN,
        "aliases": ["طلای ۲۴", "طلای 24", "طلا ۲۴", "طلا 24", "طلای بیست و چهار"],
    },
    {"label": "مثقال طلا", "key": "mesghal", "kind": _TOMAN, "aliases": ["مثقال طلا", "مثقال", "مظنه"]},
    {"label": "سکه امامی", "key": "sekee", "kind": _TOMAN, "aliases": ["سکه امامی", "سکه", "امامی"]},
    {
        "label": "سکه بهار آزادی",
        "key": "sekeb",
        "kind": _TOMAN,
        "aliases": ["سکه بهار آزادی", "سکه بهار ازادی", "بهار آزادی", "بهار ازادی", "سکه بهار", "بهاری"],
    },
    {"label": "نیم سکه", "key": "nim", "kind": _TOMAN, "aliases": ["نیم سکه"]},
    {"label": "ربع سکه", "key": "rob", "kind": _TOMAN, "aliases": ["ربع سکه"]},
    {"label": "سکه گرمی", "key": "gerami", "kind": _TOMAN, "aliases": ["سکه گرمی", "گرمی"]},
    {"label": "انس طلا (دلار)", "key": "ons", "kind": _USD, "aliases": ["انس طلا", "انس جهانی", "اونس", "انس"]},
    {"label": "انس نقره (دلار)", "key": "silver", "kind": _USD, "aliases": ["انس نقره", "نقره"]},
]

_CURRENCY_ASSETS = [
    ("دلار آزاد", "price_dollar_rl", ["دلار آزاد", "دلار ازاد", "دلار تهران", "دلار آمریکا", "دلار امریکا", "دلار", "usd"]),
    ("دلار هرات", "price_dollar_harat", ["دلار هرات", "هرات"]),
    ("درهم امارات", "price_aed", ["درهم امارات", "درهم", "aed"]),
    ("یورو", "price_eur", ["یورو", "eur"]),
    ("پوند انگلیس", "price_gbp", ["پوند انگلیس", "پوند استرلینگ", "پوند", "gbp"]),
    ("لیر ترکیه", "price_try", ["لیر ترکیه", "لیر ترک", "لیر", "try"]),
    ("یوان چین", "price_cny", ["یوان چین", "یوان", "cny"]),
    ("ین ژاپن", "price_jpy", ["ین ژاپن", "ین", "jpy"]),
    ("دلار کانادا", "price_cad", ["دلار کانادا", "cad"]),
    ("دلار استرالیا", "price_aud", ["دلار استرالیا", "aud"]),
    ("دلار نیوزیلند", "price_nzd", ["دلار نیوزیلند", "nzd"]),
    ("دلار سنگاپور", "price_sgd", ["دلار سنگاپور", "sgd"]),
    ("دلار هنگ‌کنگ", "price_hkd", ["دلار هنگ کنگ", "hkd"]),
    ("فرانک سوئیس", "price_chf", ["فرانک سوئیس", "فرانک", "chf"]),
    ("روبل روسیه", "price_rub", ["روبل روسیه", "روبل", "rub"]),
    ("ریال عربستان", "price_sar", ["ریال عربستان", "ریال سعودی", "sar"]),
    ("ریال قطر", "price_qar", ["ریال قطر", "qar"]),
    ("دینار کویت", "price_kwd", ["دینار کویت", "kwd"]),
    ("دینار عراق", "price_iqd", ["دینار عراق", "iqd"]),
    ("ریال عمان", "price_omr", ["ریال عمان", "omr"]),
    ("دینار بحرین", "price_bhd", ["دینار بحرین", "bhd"]),
    ("روپیه هند", "price_inr", ["روپیه هند", "روپیه", "inr"]),
    ("روپیه پاکستان", "price_pkr", ["روپیه پاکستان", "pkr"]),
    ("وون کره", "price_krw", ["وون کره", "وون", "krw"]),
    ("رینگیت مالزی", "price_myr", ["رینگیت", "myr"]),
    ("بات تایلند", "price_thb", ["بات تایلند", "بات", "thb"]),
    ("دونگ ویتنام", "price_vnd", ["دونگ", "vnd"]),
    ("افغانی", "price_afn", ["افغانی", "افغان", "afn"]),
    ("کرون سوئد", "price_sek", ["کرون سوئد", "sek"]),
    ("کرون نروژ", "price_nok", ["کرون نروژ", "nok"]),
    ("کرون دانمارک", "price_dkk", ["کرون دانمارک", "dkk"]),
    ("زلوتی لهستان", "price_pln", ["زلوتی", "pln"]),
    ("کرونا چک", "price_czk", ["کرونا چک", "czk"]),
    ("فورینت مجارستان", "price_huf", ["فورینت", "huf"]),
    ("لئو رومانی", "price_ron", ["لئو", "ron"]),
    ("رئال برزیل", "price_brl", ["رئال برزیل", "برزیل", "brl"]),
    ("پزو مکزیک", "price_mxn", ["پزو مکزیک", "mxn"]),
    ("پزو آرژانتین", "price_ars", ["پزو آرژانتین", "ars"]),
    ("دلار تایوان", "price_twd", ["دلار تایوان", "twd"]),
    ("هریونیا اوکراین", "price_uah", ["هریونیا", "uah"]),
    ("منات آذربایجان", "price_azn", ["منات آذربایجان", "منات", "azn"]),
    ("لاری گرجستان", "price_gel", ["لاری گرجستان", "لاری", "gel"]),
    ("درام ارمنستان", "price_amd", ["درام ارمنستان", "درام", "amd"]),
    ("سامانی تاجیکستان", "price_tjs", ["سامانی", "tjs"]),
    ("سوم قرقیزستان", "price_kgs", ["سوم قرقیزستان", "kgs"]),
    ("تنگه قزاقستان", "price_kzt", ["تنگه", "kzt"]),
    ("سوم ازبکستان", "price_uzs", ["سوم ازبکستان", "uzs"]),
    ("رند آفریقای جنوبی", "price_zar", ["رند", "zar"]),
    ("نایرا نیجریه", "price_ngn", ["نایرا", "ngn"]),
    ("سدی غنا", "price_ghs", ["سدی", "ghs"]),
    ("پوند مصر", "price_egp", ["پوند مصر", "egp"]),
    ("دینار تونس", "price_tnd", ["دینار تونس", "tnd"]),
    ("دینار الجزایر", "price_dzd", ["دینار الجزایر", "dzd"]),
    ("درهم مراکش", "price_mad", ["درهم مراکش", "mad"]),
]

_CRYPTO_ASSETS = [
    ("بیت‌کوین", "bitcoin", ["بیت‌کوین", "بیت کوین", "بیتکوین", "btc"]),
    ("اتریوم", "ethereum", ["اتریوم", "ایتر", "eth"]),
    ("تتر", "tether", ["تتر", "usdt"]),
    ("بانک‌کوین (BNB)", "binancecoin", ["بانک کوین", "بی‌ان‌بی", "bnb"]),
    ("سولانا", "solana", ["سولانا", "sol"]),
    ("ریپل", "ripple", ["ریپل", "xrp"]),
    ("کاردانو", "cardano", ["کاردانو", "ada"]),
    ("دوج‌کوین", "dogecoin", ["دوج کوین", "دوج‌کوین", "دوج", "doge"]),
    ("ترون", "tron", ["ترون", "trx"]),
    ("شیبا اینو", "shiba-inu", ["شیبا", "shib"]),
    ("پولکادات", "polkadot", ["پولکادات", "dot"]),
    ("چین‌لینک", "chainlink", ["چین لینک", "چین‌لینک", "link"]),
    ("لایت‌کوین", "litecoin", ["لایت کوین", "لایت‌کوین", "ltc"]),
    ("تون‌کوین", "the-open-network", ["تون کوین", "تون", "ton"]),
    ("نات‌کوین", "notcoin", ["نات کوین", "نات", "not"]),
    ("پپه", "pepe", ["پپه"]),
    ("آوالانچ", "avalanche-2", ["آوالانچ", "اوالانچ", "avax"]),
]

_INDEX: List[Tuple[str, Dict[str, Any]]] = []


def _add(index: List[Tuple[str, Dict[str, Any]]], entry: Dict[str, Any], aliases: List[str]) -> None:
    for alias in aliases:
        norm = normalize_persian(alias)
        if norm:
            index.append((norm, entry))


for _asset in _METAL_ASSETS:
    _add(_INDEX, _asset, _asset["aliases"])

for _label, _key, _aliases in _CURRENCY_ASSETS:
    _add(_INDEX, {"label": _label, "key": _key, "kind": _TOMAN}, _aliases)

_CRYPTO_INDEX: List[Tuple[str, Dict[str, Any]]] = []
for _label, _coingecko_id, _aliases in _CRYPTO_ASSETS:
    _add(_CRYPTO_INDEX, {"label": _label, "key": _coingecko_id, "kind": "crypto"}, _aliases)

# نام‌های بلندتر اول بررسی می‌شوند (مثلاً «دلار کانادا» پیش از «دلار»)
_INDEX.sort(key=lambda item: len(item[0]), reverse=True)
_CRYPTO_INDEX.sort(key=lambda item: len(item[0]), reverse=True)


# --------------------------------------------------------------------------- #
# خواندن قیمت‌ها
# --------------------------------------------------------------------------- #
def _price_from_tgju(entry: Dict[str, Any]) -> Dict[str, Any]:
    row = _indicator(entry["key"])
    if not row:
        return {"error": f"قیمت «{entry['label']}» از tgju خوانده نشد."}

    value = _num(row.get("p"))
    if value is None:
        return {"error": f"قیمت «{entry['label']}» عددی نداشت."}

    change = _num(row.get("dp"))
    if entry["kind"] == _USD:
        result: Dict[str, Any] = {
            "دارایی": entry["label"],
            "قیمت (دلار)": round(value, 2),
            "درصد تغییر": change,
        }
    else:
        result = {
            "دارایی": entry["label"],
            "قیمت (تومان)": int(round(value / 10)),
            "درصد تغییر": change,
        }
    result["ساعت به‌روزرسانی"] = _clock(row.get("updated_at") or row.get("ts") or row.get("t"))
    result["منبع"] = "tgju.org"
    return result


def _coingecko_prices() -> Optional[Dict[str, Any]]:
    """قیمت همهٔ رمزارزهای پشتیبانی‌شده در یک درخواست (با کش یک‌دقیقه‌ای)."""
    now = time.time()
    with CACHE_LOCK:
        hit = CACHE.get("coingecko")
    if hit and (now - hit[0]) < CRYPTO_TTL:
        return hit[1]

    params = {
        "ids": ",".join(entry[1] for entry in _CRYPTO_ASSETS),
        "vs_currencies": "usd",
        "include_24hr_change": "true",
    }
    data = None
    try:
        resp = SESSION.get(
            COINGECKO_URL,
            params=params,
            headers=HEADERS,
            timeout=TIMEOUT,
            **( {"impersonate": _IMPERSONATE} if _IMPERSONATE else {} ),
        )
        if resp.status_code == 200:
            data = resp.json()
        else:
            print(f"[Price] CoinGecko پاسخ HTTP {resp.status_code} داد.")
    except Exception as exc:
        print(f"[Price] CoinGecko ناموفق بود: {exc}")

    if isinstance(data, dict) and data:
        with CACHE_LOCK:
            CACHE["coingecko"] = (now, data)
        return data
    return None


def _price_from_coingecko(entry: Dict[str, Any]) -> Dict[str, Any]:
    data = _coingecko_prices()
    if not data:
        return {"error": "قیمت رمزارزها از CoinGecko در دسترس نیست."}

    row = data.get(entry["key"])
    if not isinstance(row, dict):
        return {"error": f"قیمت «{entry['label']}» پیدا نشد."}

    usd = _num(row.get("usd"))
    if usd is None:
        return {"error": f"قیمت «{entry['label']}» عددی نداشت."}

    change = _num(row.get("usd_24h_change"))
    result: Dict[str, Any] = {
        "دارایی": entry["label"],
        "قیمت (دلار)": usd,
        "درصد تغییر ۲۴ ساعت": round(change, 2) if change is not None else None,
    }

    rate = dollar_toman()
    if rate:
        toman = usd * rate
        result["قیمت (تومان)"] = int(round(toman)) if toman >= 10 else float(f"{toman:.6g}")
        result["نرخ دلار برای تبدیل (تومان)"] = rate
    result["منبع"] = "CoinGecko"
    return result


def get_asset_price(asset: str) -> Dict[str, Any]:
    """قیمت لحظه‌ای دلار، هر ارز، طلا و سکه، انس طلا و نقره و رمزارز."""
    text = _clean_query(asset)
    if not text:
        return {
            "error": "نام دارایی مشخص نیست.",
            "نمونه": "دلار، یورو، درهم، پوند، لیر، طلای ۱۸، سکه امامی، نیم سکه، انس طلا، بیت‌کوین",
        }

    for alias, entry in _CRYPTO_INDEX:
        if alias in text:
            return _price_from_coingecko(entry)

    for alias, entry in _INDEX:
        if alias in text:
            return _price_from_tgju(entry)

    # اگر کد سه‌حرفی ارز (مثل CHF) گفته شده باشد
    code = re.search(r"(?<![a-z])([a-z]{3})(?![a-z])", text.lower())
    if code:
        key = f"price_{code.group(1)}"
        if _indicator(key):
            return _price_from_tgju({"label": code.group(1).upper(), "key": key, "kind": _TOMAN})

    return {
        "error": f"قیمت «{asset}» پیدا نشد.",
        "راهنما": "نام را واضح بگو یا کد ارز را بگو؛ مثل دلار، یورو، درهم، طلای ۱۸، سکه امامی، انس طلا، بیت‌کوین.",
    }
