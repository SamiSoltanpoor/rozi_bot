"""کلاینت BrsApi (https://brsapi.ir) برای داده‌های لحظه‌ای بورس تهران، فرابورس و کامودیتی.

مستندات: https://brsapi.ir
هاست صحیح: https://Api.BrsApi.ir
"""

import re
import threading
import time
from difflib import SequenceMatcher
from typing import Any, Dict, List, Optional

from config import BRS_API_KEY, BRS_BASE_URL
from fa_text import money_words, number_to_words, percent_words
from qa_store import normalize_persian

# BrsApi درخواست‌های با اثر انگشت TLS پایتون را مسدود می‌کند؛
# بنابراین اگر curl_cffi نصب باشد با اثر انگشت مرورگر درخواست می‌فرستیم.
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

TIMEOUT = 15
ALL_SYMBOLS_TTL = 120  # ثانیه

_session = _http.Session(impersonate=_IMPERSONATE) if _IMPERSONATE else _http.Session()
_cache_lock = threading.Lock()
_all_symbols_cache: Dict[str, Any] = {"data": None, "ts": 0.0}

# کلماتی که کاربر ممکن است همراه نام نماد بگوید و در جستجو مزاحم‌اند
_FILLER_WORDS = [
    "به من بگو", "بگو", "قیمت", "سهام", "سهم", "نماد", "شرکت", "بورس", "فرابورس",
    "امروز", "الان", "لحظه ای", "لحظهای", "چنده", "چند است", "چقدر", "چیه", "چیست",
    "کی", "رو", "را", "از", "در", "است", "هست", "چطوره", "وضعیت", "چطور",
]


# --------------------------------------------------------------------------- #
# لایه ارتباط با API
# --------------------------------------------------------------------------- #
def _get(endpoint: str, params: Optional[Dict[str, Any]] = None) -> Any:
    """درخواست GET به BrsApi؛ در صورت خطا دیکشنری با کلید error برمی‌گرداند."""
    url = f"{BRS_BASE_URL}/{endpoint}"
    query = {"key": BRS_API_KEY}
    if params:
        query.update(params)

    try:
        resp = _session.get(
            url,
            params=query,
            headers=HEADERS,
            timeout=TIMEOUT,
            **({"impersonate": _IMPERSONATE} if _IMPERSONATE else {}),
        )
    except Exception as exc:
        return {"error": f"ارتباط با BrsApi برقرار نشد: {exc}"}

    if resp.status_code == 403:
        return {
            "error": "BrsApi دسترسی به این بخش را مسدود کرده است",
            "reason": (resp.text or "")[:300],
        }
    if resp.status_code != 200:
        return {"error": f"BrsApi پاسخ HTTP {resp.status_code} داد"}

    try:
        return resp.json()
    except ValueError:
        return {"error": "پاسخ BrsApi JSON معتبر نبود"}


def _num(value: Any) -> Optional[float]:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _toman(rial: Any) -> Optional[int]:
    """تبدیل ریال به تومان (قیمت‌های tsetmc به ریال هستند)."""
    value = _num(rial)
    if value is None:
        return None
    return int(round(value / 10))


def _hezar_milyard(rial: Any) -> Optional[float]:
    """تبدیل ریال به «هزار میلیارد تومان» (همت) برای ارزش بازار."""
    value = _num(rial)
    if value is None:
        return None
    return round(value / 10 / 1e12, 1)


def _milyard_toman(rial: Any) -> Optional[float]:
    """تبدیل ریال به میلیارد تومان (برای ارزش معاملات)."""
    value = _num(rial)
    if value is None:
        return None
    return round(value / 10 / 1e9, 1)


def _clean_symbol_name(symbol_name: str) -> str:
    """حذف کلمه‌های اضافی از جمله گفتاری، مثل «قیمت سهم شستا چنده»."""
    text = normalize_persian(symbol_name or "")
    for word in _FILLER_WORDS:
        norm_word = normalize_persian(word)
        text = re.sub(rf"(?<!\w){re.escape(norm_word)}(?!\w)", " ", text)
    text = " ".join(text.split())
    # حذف کلمات تک‌حرفی باقی‌مانده
    parts = [p for p in text.split() if len(p) > 1]
    return " ".join(parts).strip() or text.strip()


def _all_symbols() -> List[Dict[str, Any]]:
    """تابلوی کل نمادها با کش دو دقیقه‌ای (حجم پاسخ حدود ۱.۵ مگابایت است)."""
    with _cache_lock:
        cached = _all_symbols_cache["data"]
        if cached and (time.time() - _all_symbols_cache["ts"]) < ALL_SYMBOLS_TTL:
            return cached

    data = _get("Tsetmc/AllSymbols.php", {"type": 1})
    if isinstance(data, list) and data:
        with _cache_lock:
            _all_symbols_cache["data"] = data
            _all_symbols_cache["ts"] = time.time()
        return data
    return []


def _find_symbol_row(symbol_name: str) -> Optional[Dict[str, Any]]:
    """یافتن اطلاعات کامل یک نماد: ابتدا جستجوی مستقیم، سپس جستجو در تابلوی کل."""
    target = _clean_symbol_name(symbol_name)
    if not target:
        return None

    for _ in range(2):
        direct = _get("Tsetmc/Symbol.php", {"l18": target})
        if isinstance(direct, dict) and direct.get("l18") and not direct.get("error"):
            return direct

    rows = _all_symbols()
    if not rows:
        return None

    norm_target = normalize_persian(target)

    # ۱) نام نماد دقیقاً برابر باشد
    for row in rows:
        if normalize_persian(str(row.get("l18", ""))) == norm_target:
            return row

    # ۲) نزدیک‌ترین نماد را با امتیازدهی پیدا کن (نه اولین موردی که نام شرکت شامل کلمه است؛
    #    وگرنه «ذوب» به‌جای ذوب آهن به «ذوب گران رنگین فلز» وصل می‌شود)
    best_row, best_score = None, 0.0
    for row in rows:
        l18 = normalize_persian(str(row.get("l18", "")))
        l30 = normalize_persian(str(row.get("l30", "")))
        if not l18:
            continue

        if l18.startswith(norm_target) or l18 in norm_target:
            score = 0.95
        else:
            score = SequenceMatcher(None, norm_target, l18).ratio()

        if norm_target == l30:
            score = max(score, 0.98)
        elif norm_target in l30.split():
            score = max(score, 0.85)
        else:
            score = max(score, SequenceMatcher(None, norm_target, l30).ratio() * 0.7)

        # در تساوی، نام شرکت کوتاه‌تر (شرکت اصلی) را ترجیح بده
        score -= min(len(l30), 60) / 2000

        if score > best_score:
            best_row, best_score = row, score

    return best_row if best_score >= 0.75 else None


def _queue_state(row: Dict[str, Any]) -> tuple:
    """تشخیص صف خرید یا صف فروش از دفتر سفارش (پنج سطر اول)."""
    qd1 = _num(row.get("qd1")) or 0
    qo1 = _num(row.get("qo1")) or 0
    pd1 = _num(row.get("pd1")) or 0
    po1 = _num(row.get("po1")) or 0
    tmax = _num(row.get("tmax")) or 0
    tmin = _num(row.get("tmin")) or 0
    change = _num(row.get("plp"))

    # صف خرید: هیچ فروشی روی تابلو نیست، خریدار روی سقف مجاز تجمع کرده و نماد مثبت است
    if (
        qd1 > 0 and pd1 > 0 and (po1 <= 0 or qo1 <= 0)
        and tmax > 0 and pd1 >= tmax
        and (change is None or change >= 0)
    ):
        return "صف خرید", qd1
    # صف فروش: هیچ خریدی نیست، فروشنده روی کف مجاز تجمع کرده و نماد منفی است
    if (
        qo1 > 0 and po1 > 0 and (pd1 <= 0 or qd1 <= 0)
        and tmin > 0 and po1 <= tmin
        and (change is None or change <= 0)
    ):
        return "صف فروش", qo1
    return "بدون صف", 0


def _is_plain_symbol(row: Dict[str, Any]) -> bool:
    """نمادهای اصلي را از حق‌تقدم‌ها و نمادهای ثانویه (مثل خودرو۲ یا وتجارت۳) جدا می‌کند."""
    name = str(row.get("l18", "")).strip()
    return bool(name) and not re.search(r"[0-9\u06F0-\u06F9]$", name)


def _quote_summary(row: Dict[str, Any]) -> Dict[str, Any]:
    """خلاصه خوانا و کوتاه از یک نماد برای مدل زبانی."""
    last = _toman(row.get("pl"))
    close = _toman(row.get("pc"))
    change_percent = _num(row.get("plp"))
    queue_state, queue_volume = _queue_state(row)
    summary: Dict[str, Any] = {
        "نماد": row.get("l18"),
        "نام شرکت": row.get("l30"),
        "بازار": row.get("m"),
        "گروه صنعت": row.get("cs"),
        "وضعیت بازار نماد": row.get("state"),
        "زمان داده": f"{row.get('date_update') or row.get('date', '')} {row.get('time', '')}".strip(),
        "واحد قیمت‌ها": "تومان",
        "آخرین قیمت": last,
        "آخرین قیمت به حروف": money_words(last),
        "قیمت پایانی": close,
        "قیمت پایانی به حروف": money_words(close),
        "قیمت دیروز": _toman(row.get("py")),
        "تغییر قیمت پایانی": _toman(row.get("pcc")),
        "درصد تغییر پایانی": _num(row.get("pcp")),
        "درصد تغییر آخرین قیمت": change_percent,
        "درصد تغییر به حروف": percent_words(change_percent),
        "صف": queue_state,
        "حجم صف (میلیون سهم)": round(queue_volume / 1_000_000, 1) if queue_volume else None,
        "حجم معاملات (میلیون سهم)": round((_num(row.get("tvol")) or 0) / 1_000_000, 1),
        "کمترین قیمت امروز": _toman(row.get("pmin")),
        "بیشترین قیمت امروز": _toman(row.get("pmax")),
        "کف و سقف مجاز": [_toman(row.get("tmin")), _toman(row.get("tmax"))],
        "حجم معاملات": _num(row.get("tvol")),
        "ارزش معاملات (هزار میلیارد تومان)": _hezar_milyard(row.get("tval")),
        "تعداد معاملات": _num(row.get("tno")),
        "ارزش بازار (هزار میلیارد تومان)": _hezar_milyard(row.get("mv")),
        "EPS (ریال)": _num(row.get("eps")),
        "P/E": _num(row.get("pe")),
        "P/S": _num(row.get("ps")),
        "تعداد سهام": _num(row.get("z")),
        "خرید حقیقی (حجم)": _num(row.get("Buy_I_Volume")),
        "خرید حقوقی (حجم)": _num(row.get("Buy_N_Volume")),
        "فروش حقیقی (حجم)": _num(row.get("Sell_I_Volume")),
        "فروش حقوقی (حجم)": _num(row.get("Sell_N_Volume")),
        "کمترین ۱ سال": _toman(row.get("pmin_1y")),
        "بیشترین ۱ سال": _toman(row.get("pmax_1y")),
        "میانگین حجم ۱ ماه": _num(row.get("tvol_avg_1m")),
    }

    # پنج سطر اول تقاضا و عرضه (به تومان)
    bids = [_toman(row.get(f"pd{i}")) for i in range(1, 6)]
    asks = [_toman(row.get(f"po{i}")) for i in range(1, 6)]
    if any(bids):
        summary["۵ قیمت خرید (تومان)"] = [b for b in bids if b]
    if any(asks):
        summary["۵ قیمت فروش (تومان)"] = [a for a in asks if a]

    return {k: v for k, v in summary.items() if v not in (None, [], "")}


# --------------------------------------------------------------------------- #
# ابزارهای عمومی که به مدل زبانی داده می‌شوند
# --------------------------------------------------------------------------- #
def get_stock_symbol_info(symbol_name: str) -> Dict[str, Any]:
    """اطلاعات لحظه‌ای یک نماد بورسی (قیمت، حجم، P/E، حقیقی-حقوقی، سقف و کف سالانه)."""
    row = _find_symbol_row(symbol_name)
    if not row:
        return {
            "error": f"نماد «{symbol_name}» در فهرست بورس و فرابورس پیدا نشد.",
            "راهنما": "نام نماد را دقیق‌تر بگو، مثلاً فولاد، خودرو، شستا یا فملی.",
        }
    return _quote_summary(row)


def get_bourse_index() -> Dict[str, Any]:
    """شاخص کل، شاخص هم‌وزن و آمار کلی بازار."""
    data = _get("Tsetmc/Index.php", {"type": 1})
    if not isinstance(data, dict) or data.get("error"):
        return data if isinstance(data, dict) else {"error": "دریافت شاخص ممکن نشد"}

    index = _num(data.get("index"))
    change = _num(data.get("index_change"))
    percent = round(change / (index - change) * 100, 2) if index and change is not None and (index - change) else None

    return {
        "شاخص کل": round(index, 2) if index is not None else None,
        "شاخص کل به حروف": number_to_words(int(index)) if index is not None else None,
        "تغییر شاخص کل": round(change, 2) if change is not None else None,
        "درصد تغییر شاخص کل": percent,
        "درصد تغییر شاخص کل به حروف": percent_words(percent),
        "شاخص هم‌وزن": _num(data.get("index_equalWeight")),
        "تغییر شاخص هم‌وزن": _num(data.get("index_equalWeight_change")),
        "وضعیت بازار": data.get("state"),
        "تاریخ": data.get("date"),
        "زمان": data.get("time"),
        "ارزش کل معاملات (هزار میلیارد تومان)": _hezar_milyard(data.get("tval")),
        "حجم کل معاملات": _num(data.get("tvol")),
        "تعداد معاملات": _num(data.get("tno")),
        "ارزش کل بازار (هزار میلیارد تومان)": _hezar_milyard(data.get("mv")),
    }


def get_market_overview() -> Dict[str, Any]:
    """تصویر کلی بازار: تعداد نمادهای مثبت و منفی، پرمعامله‌ترین‌ها و بیشترین رشد و افت."""
    rows = _all_symbols()
    if not rows:
        return {"error": "تابلوی بازار در دسترس نیست."}

    active = []
    for row in rows:
        last = _num(row.get("pl"))
        value = _num(row.get("tval")) or 0
        if not last or last <= 0:
            continue
        active.append(
            {
                "نماد": row.get("l18"),
                "قیمت (تومان)": _toman(last),
                "درصد تغییر": _num(row.get("plp")),
                "ارزش معاملات (میلیارد تومان)": _milyard_toman(value),
                "_ارزش": value,
            }
        )

    # نمادهای کم‌معامله و حق‌تقدم‌ها تغییرهای غیرواقعی دارند؛ برای صدر جدول فیلتر می‌شوند
    def _real(row: Dict[str, Any]) -> bool:
        change = row["درصد تغییر"] or 0
        return row["_ارزش"] >= 5_000_000_000 and abs(change) <= 25

    traded_active = [r for r in active if _real(r)]
    for row in active:
        row.pop("_ارزش", None)

    gainers = sorted([r for r in traded_active if (r["درصد تغییر"] or 0) > 0], key=lambda r: r["درصد تغییر"], reverse=True)
    losers = sorted([r for r in traded_active if (r["درصد تغییر"] or 0) < 0], key=lambda r: r["درصد تغییر"])
    traded = sorted(active, key=lambda r: r["ارزش معاملات (میلیارد تومان)"] or 0, reverse=True)

    return {
        "نمادهای مثبت": len(gainers),
        "نمادهای منفی": len(losers),
        "نمادهای بدون تغییر": len(active) - len(gainers) - len(losers),
        "بیشترین رشد": gainers[:5],
        "بیشترین افت": losers[:5],
        "پرمعامله‌ترین نمادها": traded[:5],
    }


def get_symbol_price_history(symbol_name: str, days: int = 30) -> Dict[str, Any]:
    """روند قیمت یک نماد در بازه اخیر: سقف و کف، میانگین، درصد تغییر و نوسان."""
    name = _clean_symbol_name(symbol_name)
    if not name:
        return {"error": "نام نماد مشخص نیست."}

    try:
        days = max(5, min(int(days or 30), 120))
    except (TypeError, ValueError):
        days = 30

    data = _get("Tsetmc/History.php", {"type": 0, "l18": name})
    if not isinstance(data, list) or not data:
        row = _find_symbol_row(symbol_name)
        if not row:
            return {"error": f"تاریخچه قیمت «{symbol_name}» در دسترس نیست."}
        return _quote_summary(row)

    window = data[:days]
    closes = [_toman(r.get("pc")) for r in window if _num(r.get("pc"))]
    highs = [_toman(r.get("pmax")) for r in window if _num(r.get("pmax"))]
    lows = [_toman(r.get("pmin")) for r in window if _num(r.get("pmin"))]
    values = [_num(r.get("tval")) for r in window if _num(r.get("tval"))]

    if not closes:
        return {"error": "قیمت پایانی برای این نماد ثبت نشده است."}

    first_close, last_close = closes[-1], closes[0]
    change_pct = round((last_close - first_close) / first_close * 100, 2) if first_close else None
    up_days = sum(1 for r in window if (_num(r.get("plp")) or 0) > 0)

    # شیب ساده روند: میانگین نصف اول در برابر نصف دوم
    mid = max(1, len(closes) // 2)
    recent_avg = sum(closes[:mid]) / mid
    older_avg = sum(closes[mid:]) / max(1, len(closes) - mid)
    if recent_avg > older_avg * 1.01:
        trend = "صعودی"
    elif recent_avg < older_avg * 0.99:
        trend = "نزولی"
    else:
        trend = "خنثی"

    return {
        "نماد": name,
        "بازه": f"{window[-1].get('date')} تا {window[0].get('date')}",
        "تعداد روز معاملاتی": len(window),
        "قیمت پایانی ابتدای بازه (تومان)": first_close,
        "قیمت پایانی آخرین روز (تومان)": last_close,
        "درصد تغییر در بازه": change_pct,
        "روند": trend,
        "بیشترین قیمت در بازه (تومان)": max(highs) if highs else None,
        "کمترین قیمت در بازه (تومان)": min(lows) if lows else None,
        "میانگین قیمت پایانی (تومان)": int(sum(closes) / len(closes)),
        "روزهای مثبت": up_days,
        "روزهای منفی": len(window) - up_days,
        "میانگین ارزش معاملات روزانه (میلیارد تومان)": _milyard_toman(sum(values) / len(values)) if values else None,
        "۵ روز اخیر": [
            {"تاریخ": r.get("date"), "قیمت پایانی (تومان)": _toman(r.get("pc")), "درصد تغییر": _num(r.get("plp"))}
            for r in window[:5]
        ],
    }


def _summarize_commodity(data: Dict[str, Any]) -> Dict[str, Any]:
    """خلاصه گروه‌های کامودیتی (طلا و فلزات جهانی، انرژی و ...)."""
    groups_title = {
        "metal_precious": "فلزات گرانبها",
        "metal": "فلزات اساسی",
        "metal_base": "فلزات اساسی",
        "energy": "انرژی",
        "agriculture": "کشاورزی",
    }
    result: Dict[str, Any] = {}
    for key, items in data.items():
        if not isinstance(items, list) or not items:
            continue
        title = groups_title.get(key, key)
        result[title] = [
            {
                "نام": item.get("name"),
                "قیمت": _num(item.get("price")),
                "واحد": item.get("unit"),
                "درصد تغییر": _num(item.get("change_percent")),
            }
            for item in items[:6]
        ]
    return result


def get_gold_currency_crypto() -> Dict[str, Any]:
    """قیمت دلار، طلا، سکه و ارز دیجیتال؛ در صورت محدودیت قانونی، قیمت‌های جهانی."""
    data = _get("Market/Gold_Currency.php")
    if isinstance(data, dict) and not data.get("error"):
        summary: Dict[str, Any] = {}
        for key, items in data.items():
            if not isinstance(items, list) or not items:
                continue
            summary[key] = [
                {
                    "نام": item.get("name"),
                    "قیمت": _num(item.get("price")),
                    "واحد": item.get("unit"),
                    "درصد تغییر": _num(item.get("change_percent")),
                }
                for item in items[:10]
            ]
        if summary:
            return summary

    commodity = _get("Market/Commodity.php")
    if isinstance(commodity, dict) and not commodity.get("error"):
        result = {
            "توضیح": (
                "قیمت داخلی دلار، طلا و سکه به دلیل محدودیت قانونی از BrsApi در دسترس نیست. "
                "قیمت‌های جهانی زیر موجود است."
            )
        }
        result.update(_summarize_commodity(commodity))
        return result

    return {
        "error": "دریافت قیمت طلا، ارز و رمزارز ممکن نشد.",
        "reason": (commodity.get("error") if isinstance(commodity, dict) else None),
    }


# --------------------------------------------------------------------------- #
# صف خرید و فروش و غربالگری نمادها
# ---------------------------------------------------------------------------
def _tradeable(row: Dict[str, Any], min_value: float = 1_000_000_000) -> bool:
    """نمادهای واقعاً معامله‌شده را جدا می‌کند (حق‌تقدم‌ها و نمادهای بی‌معامله حذف می‌شوند)."""
    price = _num(row.get("pl")) or 0
    value = _num(row.get("tval")) or 0
    return price > 0 and value >= min_value


def _screen_row(row: Dict[str, Any]) -> Dict[str, Any]:
    price = _toman(row.get("pl"))
    change = _num(row.get("plp"))
    queue_state, queue_volume = _queue_state(row)
    return {
        "نماد": row.get("l18"),
        "نام شرکت": row.get("l30"),
        "قیمت (تومان)": price,
        "قیمت به حروف": money_words(price),
        "درصد تغییر": change,
        "درصد تغییر به حروف": percent_words(change),
        "ارزش معاملات (هزار میلیارد تومان)": _hezar_milyard(row.get("tval")),
        "P/E": _num(row.get("pe")),
        "صف": queue_state,
        "حجم صف (میلیون سهم)": round(queue_volume / 1_000_000, 1) if queue_volume else None,
    }


def get_market_queues(limit: int = 8) -> Dict[str, Any]:
    """صف خرید و صف فروش کل بازار بر اساس دفتر سفارش لحظه‌ای."""
    rows = _all_symbols()
    if not rows:
        return {"error": "تابلوی بازار در دسترس نیست."}

    try:
        limit = max(1, min(int(limit or 8), 20))
    except (TypeError, ValueError):
        limit = 8

    buy_queue, sell_queue = [], []
    for row in rows:
        if not _tradeable(row) or not _is_plain_symbol(row):
            continue
        state, volume = _queue_state(row)
        if state == "صف خرید":
            buy_queue.append((volume, _screen_row(row)))
        elif state == "صف فروش":
            sell_queue.append((volume, _screen_row(row)))

    buy_queue.sort(key=lambda item: item[0], reverse=True)
    sell_queue.sort(key=lambda item: item[0], reverse=True)

    def _top(items):
        return [
            {
                "نماد": row["نماد"],
                "نام شرکت": row["نام شرکت"],
                "قیمت (تومان)": row["قیمت (تومان)"],
                "قیمت به حروف": row["قیمت به حروف"],
                "درصد تغییر به حروف": row["درصد تغییر به حروف"],
                "حجم صف (میلیون سهم)": round(volume / 1_000_000, 1),
            }
            for volume, row in items[:limit]
        ]

    return {
        "تعداد نمادهای صف خرید": len(buy_queue),
        "تعداد نمادهای صف فروش": len(sell_queue),
        "صف خرید": _top(buy_queue),
        "صف فروش": _top(sell_queue),
    }


_CRITERIA_ALIASES = {
    "بهترین": ["بهترین", "پیشنهاد", "بخرم", "مناسب", "بخیرم", "سودده"],
    "پرمعامله": ["پرمعامله", "ارزش معاملات", "نقدشوندگی", "حجم بالا", "بیشترین حجم"],
    "بیشترین رشد": ["رشد", "صعودی", "بالا رفته", "مثبت"],
    "بیشترین افت": ["افت", "نزولی", "پایین رفته", "منفی"],
    "کمترین P/E": ["p/e", "پی بر ای", "pe", "ارزنده", "ارزندگی"],
    "صف خرید": ["صف خرید", "صف خریده"],
    "خرید حقیقی": ["حقیقی", "خریدار قوی", "پول حقیقی"],
}


def screen_symbols(criteria: str = "پرمعامله", group: str = "", limit: int = 5) -> Dict[str, Any]:
    """غربالگری نمادهای بازار: پرمعامله‌ترین‌ها، بیشترین رشد یا افت، کمترین P/E، صف خرید و خرید حقیقی.

    group: بخشی از نام گروه صنعت برای محدود کردن نتایج (مثلاً خودرو، بانک، فلزات، پتروشیمی).
    """
    rows = _all_symbols()
    if not rows:
        return {"error": "تابلوی بازار در دسترس نیست."}

    try:
        limit = max(1, min(int(limit or 5), 15))
    except (TypeError, ValueError):
        limit = 5

    text = normalize_persian(criteria or "")
    chosen = ""
    for name, aliases in _CRITERIA_ALIASES.items():
        if any(alias in text for alias in aliases):
            chosen = name
            break
    if not chosen:
        chosen = "پرمعامله"

    pool = [
        row for row in rows
        if _tradeable(row, 20_000_000_000) and _is_plain_symbol(row)
    ]
    if group:
        group_norm = normalize_persian(group)
        filtered = [
            row for row in pool
            if group_norm in normalize_persian(str(row.get("cs", "")))
        ]
        if filtered:
            pool = filtered

    if chosen == "بهترین":
        def _quality_score(row: Dict[str, Any]) -> float:
            value = _num(row.get("tval")) or 0
            pe = _num(row.get("pe")) or 0
            change = _num(row.get("plp")) or 0
            buy = _num(row.get("Buy_I_Volume")) or 0
            sell = _num(row.get("Sell_I_Volume")) or 0
            ratio = buy / (buy + sell) if (buy + sell) > 0 else 0.5

            score = min(value / 1e10, 30)      # نقدشوندگی
            score += (ratio - 0.5) * 40         # فشار خرید حقیقی
            if 0 < pe <= 12:
                score += 8
            elif 0 < pe <= 20:
                score += 4
            score += max(-3.0, min(change, 3.0))
            if _queue_state(row)[0] == "صف خرید":
                score += 3
            return score

        # فقط شرکتهای سودده با معامله واقعی
        pool = [r for r in pool if 0 < (_num(r.get("pe")) or 0) <= 60]
        pool.sort(key=_quality_score, reverse=True)
    elif chosen == "بیشترین رشد":
        pool = [r for r in pool if (_num(r.get("plp")) or 0) > 0]
        pool.sort(key=lambda r: _num(r.get("plp")) or 0, reverse=True)
    elif chosen == "بیشترین افت":
        pool = [r for r in pool if (_num(r.get("plp")) or 0) < 0]
        pool.sort(key=lambda r: _num(r.get("plp")) or 0)
    elif chosen == "کمترین P/E":
        pool = [
            r for r in pool
            if 0 < (_num(r.get("pe")) or 0) < 200 and (_num(r.get("eps")) or 0) > 0
        ]
        pool.sort(key=lambda r: _num(r.get("pe")) or 999)
    elif chosen == "صف خرید":
        pool = [r for r in pool if _queue_state(r)[0] == "صف خرید"]
        pool.sort(key=lambda r: _queue_state(r)[1], reverse=True)
    elif chosen == "خرید حقیقی":
        def real_ratio(row: Dict[str, Any]) -> float:
            buy = _num(row.get("Buy_I_Volume")) or 0
            sell = _num(row.get("Sell_I_Volume")) or 0
            return buy / (buy + sell) if (buy + sell) > 0 else 0

        pool = [r for r in pool if real_ratio(r) > 0.5]
        pool.sort(key=real_ratio, reverse=True)
    else:
        pool.sort(key=lambda r: _num(r.get("tval")) or 0, reverse=True)

    return {
        "معیار": chosen,
        "گروه صنعت": group or "کل بازار",
        "نتایج": [_screen_row(row) for row in pool[:limit]],
        "توضیح": "این فهرست بر اساس داده لحظه‌ای بازار است، نه توصیه سرمایه‌گذاری.",
    }
