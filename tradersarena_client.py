"""کلاینت تریدرزآرنا (https://tradersarena.ir) برای جریان پول حقیقی و جدول گروه‌های صنعت.

تریدرزآرنا داده‌های صفحه‌اش را از مسیرهای JSON داخلی می‌دهد و همین مسیرها استفاده می‌شوند:
  /data/market          خلاصه بازار: شاخص‌ها، ارزش و حجم، سرانه، خرید و فروش حقیقی و حقوقی
  /data/industries-csv  جدول گروه‌های صنعت با ورود پول، قدرت خرید و میانگین‌های ۵ و ۲۰ روزه

سرور تریدرزآرنا درخواست‌های با اثر انگشت TLS پایتون را می‌بندد؛
بنابراین مثل brs_client با اثر انگشت مرورگر (curl_cffi) درخواست می‌فرستیم.
"""

import json
import subprocess
import threading
import time
from typing import Any, Dict, List, Optional

from qa_store import normalize_persian

try:
    from curl_cffi import requests as _http

    _IMPERSONATE: Optional[str] = "chrome"
except ImportError:  # pragma: no cover - مسیر جایگزین
    import requests as _http

    _IMPERSONATE = None

BASE_URL = "https://tradersarena.ir"
TIMEOUT = 15

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
    ),
    "Accept": "application/json, text/plain, */*",
    "Referer": f"{BASE_URL}/",
}

_session = _http.Session(impersonate=_IMPERSONATE) if _IMPERSONATE else _http.Session()
_cache_lock = threading.Lock()
_cache: Dict[str, Any] = {}


# --------------------------------------------------------------------------- #
# لایه ارتباط
# --------------------------------------------------------------------------- #
def _get_json(path: str, ttl: float = 20) -> Any:
    """درخواست GET به مسیر داده تریدرزآرنا با کش کوتاه؛ در خطا دیکشنری با کلید error."""
    now = time.time()
    with _cache_lock:
        hit = _cache.get(path)
        if hit and (now - hit[1]) < ttl:
            return hit[0]

    problem = ""
    data = None
    try:
        resp = _session.get(
            f"{BASE_URL}{path}",
            headers=HEADERS,
            timeout=TIMEOUT,
            **({"impersonate": _IMPERSONATE} if _IMPERSONATE else {}),
        )
    except Exception as exc:
        problem = f"ارتباط با تریدرزآرنا برقرار نشد: {exc}"
    else:
        if resp.status_code != 200:
            problem = f"تریدرزآرنا پاسخ HTTP {resp.status_code} داد"
        else:
            try:
                data = resp.json()
            except ValueError:
                problem = "پاسخ تریدرزآرنا JSON معتبر نبود"

    if data is None:
        # مسیر جایگزین: اگر کتابخانه نتوانست وصل شود، همان درخواست را با curl تکرار کن
        data = _curl_get_json(path)
        if data is not None:
            print(f"[TradersArena] داده از مسیر جایگزین curl خوانده شد: {path}")

    if data is None:
        print(f"[TradersArena] {problem or 'داده‌ای دریافت نشد'}")
        return {"error": problem or "داده‌ای از تریدرزآرنا دریافت نشد"}

    with _cache_lock:
        _cache[path] = (data, now)
    return data


def _curl_get_json(path: str) -> Any:
    """درخواست جایگزین با curl؛ وقتی کتابخانه درخواست نتواند از فیلتر TLS رد شود."""
    try:
        proc = subprocess.run(
            [
                "curl", "-sS", "--max-time", str(TIMEOUT),
                "-H", f"User-Agent: {HEADERS['User-Agent']}",
                "-H", "Accept: application/json",
                f"{BASE_URL}{path}",
            ],
            capture_output=True,
            timeout=TIMEOUT + 5,
        )
    except Exception:
        return None

    if proc.returncode != 0 or not proc.stdout:
        return None
    try:
        return json.loads(proc.stdout.decode("utf-8", "replace"))
    except ValueError:
        return None


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _at(seq: Any, index: int) -> Optional[float]:
    if isinstance(seq, list) and len(seq) > index:
        return _num(seq[index])
    return None


# ریال → میلیارد تومان / میلیون تومان، سهم → میلیون سهم
def _billion_toman(rial: Any) -> Optional[float]:
    value = _num(rial)
    return round(value / 1e10, 1) if value is not None else None


def _million_toman(rial: Any) -> Optional[float]:
    """ریال → میلیون تومان (یک میلیون تومان ده میلیون ریال است)."""
    value = _num(rial)
    return round(value / 1e7, 1) if value is not None else None


def _million_shares(shares: Any) -> Optional[float]:
    value = _num(shares)
    return round(value / 1e6, 1) if value is not None else None


def _billion_shares(shares: Any) -> Optional[float]:
    value = _num(shares)
    return round(value / 1e9, 2) if value is not None else None


# --------------------------------------------------------------------------- #
# ابزار ۱: جریان پول و وضعیت کلی بازار
# --------------------------------------------------------------------------- #
def market_flow() -> Dict[str, Any]:
    """جریان پول حقیقی و حقوقی، سرانه خرید و فروش، قدرت خرید و شاخص‌ها از تریدرزآرنا."""
    data = _get_json("/data/market")
    if not isinstance(data, dict):
        return {"error": "خلاصه بازار تریدرزآرنا در دسترس نیست."}
    if data.get("error"):
        return data

    market = data.get("m") or []
    weighted = data.get("iw") or []
    equal = data.get("ia") or []
    positive = data.get("pp") or []
    negative = data.get("pm") or []

    result: Dict[str, Any] = {
        "منبع": "tradersarena.ir",
        "تاریخ": data.get("j"),
        "وضعیت": "پیش‌گشایش" if data.get("preOpening") else "معاملات",
        "شاخص کل": _at(weighted, 0),
        "درصد تغییر شاخص کل": _at(weighted, 2),
        "شاخص هم‌وزن": _at(equal, 0),
        "درصد تغییر شاخص هم‌وزن": _at(equal, 2),
        "حجم معاملات (میلیارد سهم)": _billion_shares(_at(market, 0)),
        "ارزش معاملات (میلیارد تومان)": _billion_toman(_at(market, 1)),
        "سرانه خرید (میلیون تومان)": _million_toman(_at(market, 2)),
        "سرانه فروش (میلیون تومان)": _million_toman(_at(market, 3)),
        "قدرت خرید": _at(market, 4),
        "ورود پول حقیقی (میلیارد تومان)": _billion_toman(_at(market, 5)),
        "تعداد خریداران حقیقی": _at(market, 6),
        "خرید حقیقی (میلیارد تومان)": _billion_toman(_at(market, 7)),
        "درصد خرید حقیقی": _at(market, 8),
        "درصد فروش حقیقی": _at(market, 9),
        "فروش حقیقی (میلیارد تومان)": _billion_toman(_at(market, 10)),
        "تعداد فروشندگان حقیقی": _at(market, 11),
        "تعداد خریداران حقوقی": _at(market, 12),
        "خرید حقوقی (میلیارد تومان)": _billion_toman(_at(market, 13)),
        "درصد خرید حقوقی": _at(market, 14),
        "درصد فروش حقوقی": _at(market, 15),
        "فروش حقوقی (میلیارد تومان)": _billion_toman(_at(market, 16)),
        "تعداد فروشندگان حقوقی": _at(market, 17),
        "نمادهای مثبت": _at(positive, 0),
        "نمادهای منفی": _at(negative, 0),
    }

    return {k: v for k, v in result.items() if v is not None}


# --------------------------------------------------------------------------- #
# ابزار ۲: جدول گروه‌های صنعت
# --------------------------------------------------------------------------- #
# ترتیب ستون‌های /data/industries-csv برای هر ردیف: [کد, نام, ...]
# شماره ستون‌ها نسبت به اولین عدد ردیف است (دو ستون اول کد و نام گروه‌اند) و با
# دو اتحاد عددی خود تریدرزآرنا تأیید شده است:
#   برآیند سفارش = ارزش سفارش خرید − ارزش سفارش فروش
#   ورود پول = ارزش خرید حقیقی − ارزش فروش حقیقی
_INDUSTRY_FIELDS = [
    ("حجم معاملات (میلیون سهم)", 0, _million_shares),
    ("ارزش معاملات (میلیارد تومان)", 1, _billion_toman),
    ("خرید حقیقی (میلیارد تومان)", 2, _billion_toman),
    ("فروش حقیقی (میلیارد تومان)", 3, _billion_toman),
    ("ارزش سفارش خرید (میلیارد تومان)", 4, _billion_toman),
    ("ارزش سفارش فروش (میلیارد تومان)", 5, _billion_toman),
    ("برآیند سفارش (میلیارد تومان)", 6, _billion_toman),
    ("بازدهی گروه", 7, _num),
    ("سرانه خرید (میلیون تومان)", 8, _million_toman),
    ("سرانه فروش (میلیون تومان)", 9, _million_toman),
    ("قدرت خرید", 10, _num),
    ("درصد خرید حقیقی", 11, _num),
    ("درصد فروش حقیقی", 12, _num),
    ("ورود پول حقیقی (میلیارد تومان)", 13, _billion_toman),
    ("سهم از معاملات خرد (درصد)", 14, _num),
    ("ارزش معاملات ۵ روزه (میلیارد تومان)", 18, _billion_toman),
    ("ارزش معاملات ۲۰ روزه (میلیارد تومان)", 19, _billion_toman),
    ("ورود پول ۵ روزه (میلیارد تومان)", 26, _billion_toman),
    ("ورود پول ۲۰ روزه (میلیارد تومان)", 27, _billion_toman),
]

_SORT_KEYS = {
    "ورود پول": "ورود پول حقیقی (میلیارد تومان)",
    "ارزش معاملات": "ارزش معاملات (میلیارد تومان)",
    "بازدهی": "بازدهی گروه",
    "قدرت خرید": "قدرت خرید",
    "سرانه خرید": "سرانه خرید (میلیون تومان)",
    "خرید حقیقی": "خرید حقیقی (میلیارد تومان)",
    "سفارش": "برآیند سفارش (میلیارد تومان)",
}


def _industry_row(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, list) or len(raw) < 28:
        return None
    name = str(raw[1] or "").strip()
    if not name:
        return None
    values = raw[2:]
    row: Dict[str, Any] = {"نام گروه": name}
    for label, index, convert in _INDUSTRY_FIELDS:
        if index >= len(values):
            continue
        value = convert(values[index])
        if value is not None:
            row[label] = value
    return row


def industries(group: str = "", sort: str = "ورود پول", limit: int = 8) -> Dict[str, Any]:
    """جدول گروه‌های صنعت بورس از تریدرزآرنا (ورود پول، قدرت خرید، سرانه و بازدهی گروه)."""
    data = _get_json("/data/industries-csv", ttl=60)
    if isinstance(data, dict):
        return data
    if not isinstance(data, list) or not data:
        return {"error": "جدول گروه‌های صنعت تریدرزآرنا در دسترس نیست."}

    rows = [r for r in (_industry_row(item) for item in data) if r]
    if not rows:
        return {"error": "ردیفی در جدول گروه‌های صنعت تریدرزآرنا خوانده نشد."}

    try:
        limit = max(1, min(int(limit or 8), 20))
    except (TypeError, ValueError):
        limit = 8

    sort_map = {normalize_persian(k): v for k, v in _SORT_KEYS.items()}
    sort_key = sort_map.get(normalize_persian(sort or ""), _SORT_KEYS["ورود پول"])

    target = normalize_persian(group or "")
    if not target:
        # صندوق‌ها صنعت نیستند؛ وقتی کاربر گروه خاصی نمی‌گوید، رتبه‌بندی صنایع واقعی باشد
        rows = [r for r in rows if "صندوق" not in normalize_persian(r["نام گروه"])]
    if target:
        matched = [r for r in rows if target in normalize_persian(r["نام گروه"])]
        if not matched:
            return {
                "error": f"گروه صنعتی «{group}» در جدول تریدرزآرنا پیدا نشد.",
                "راهنما": "نام گروه را کلی‌تر بگو، مثل خودرو، بانک، فلزات، پتروشیمی، صندوق.",
                "نمونه گروه‌ها": [r["نام گروه"] for r in rows[:12]],
            }
        rows = matched

    rows.sort(key=lambda r: r.get(sort_key) or 0, reverse=True)

    return {
        "منبع": "tradersarena.ir",
        "مرتب‌سازی": sort_key,
        "تعداد گروه‌های یافت‌شده": len(rows),
        "گروه‌ها": rows[:limit],
    }
