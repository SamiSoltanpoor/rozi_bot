"""آماده‌سازی متن فارسی برای موتور گفتار (TTS).

موتورهای صدا اعداد و نمادها را گاهی انگلیسی یا حرف‌به‌حرف می‌خوانند و بعضی
کلمه‌های لاتین را هم غلط تلفظ می‌کنند. این ماژول متن را پیش از ارسال به TTS
به شکل «همان چیزی که باید شنیده شود» تبدیل می‌کند؛ متن نمایش‌داده‌شده و
تاریخچهٔ گفتگو دست نمی‌خورد.
"""

import re

_ONES = ["", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه"]
_TEENS = [
    "ده", "یازده", "دوازده", "سیزده", "چهارده",
    "پانزده", "شانزده", "هفده", "هجده", "نوزده",
]
_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = [
    "", "صد", "دویست", "سیصد", "چهارصد", "پانصد",
    "ششصد", "هفتصد", "هشتصد", "نهصد",
]
_SCALES = ["", " هزار", " میلیون", " میلیارد", " هزار میلیارد"]

# کلمه‌هایی که تلفظشان برای موتور صدا مبهم است و باید صریح نوشته شوند
PRONOUNCE = {
    "رزی": "رُزی",  # نام ربات Rozi است، نه «روزی»
    "حسینا": "حِسینا",  # نام شرکت «حسینا» با کسره خوانده می‌شود، نه «حُسینا»
}

# اصطلاح‌های لاتین بازار سرمایه با تلفظ فارسی
_TERMS = {
    "p/e": "پی به ای",
    "p/e ratio": "نسبت پی به ای",
    "pe": "پی به ای",
    "eps": "ای پی اس",
    "etf": "ای تی اف",
    "ipo": "آی پی او",
    "roi": "نرخ بازده",
    "btc": "بیت کوین",
    "usdt": "تتر",
    "eth": "اتریوم",
    "nav": "خالص ارزش دارایی",
    "ohlc": "او اچ ال سی",
    "rsi": "آر اس آی",
    "macd": "مکدی",
}

_LETTERS = {
    "a": "اِی", "b": "بی", "c": "سی", "d": "دی", "e": "ای", "f": "اِف",
    "g": "جی", "h": "اِچ", "i": "آی", "j": "جی", "k": "کِی", "l": "اِل",
    "m": "اِم", "n": "اِن", "o": "او", "p": "پی", "q": "کیو", "r": "آر",
    "s": "اِس", "t": "تی", "u": "یو", "v": "وی", "w": "دابلیو", "x": "اِکس",
    "y": "وای", "z": "زد",
}

_NUM_RE = re.compile(r"\d+(?:\.\d+)?")
_THOUSANDS_RE = re.compile(r"(?<=\d)[,٬](?=\d{3}(?!\d))")
_LATIN_RE = re.compile(r"[A-Za-z][A-Za-z/&-]*[A-Za-z]|[A-Za-z]")


def _three_to_words(number: int) -> str:
    parts = []
    hundreds, rest = divmod(number, 100)
    if hundreds:
        parts.append(_HUNDREDS[hundreds])
    if rest:
        if rest < 10:
            parts.append(_ONES[rest])
        elif rest < 20:
            parts.append(_TEENS[rest - 10])
        else:
            tens, ones = divmod(rest, 10)
            parts.append(_TENS[tens])
            if ones:
                parts.append(_ONES[ones])
    return " و ".join(part for part in parts if part)


def number_to_words(number: int) -> str:
    """عدد صحیح را به شکل خوانا و طبیعی فارسی برمی‌گرداند."""
    if number == 0:
        return "صفر"
    if number < 0:
        return "منفی " + number_to_words(-number)

    groups = []
    index = 0
    while number > 0:
        number, chunk = divmod(number, 1000)
        if chunk:
            word = _three_to_words(chunk)
            if _SCALES[index]:
                word += _SCALES[index]
            groups.append(word)
        index += 1

    words = " و ".join(reversed(groups))
    # «یک هزار» در فارسی این‌طور گفته نمی‌شود: «هزار»
    if words.startswith("یک هزار"):
        words = words[len("یک "):]
    return words


def _number_words(raw: str) -> str:
    if "." in raw:
        whole, fraction = raw.split(".", 1)
        fraction = fraction.rstrip("0")
        spoken = number_to_words(int(whole or "0"))
        if not fraction:
            return spoken
        if fraction.startswith("0"):
            # مثل ۰٫۰۵ → «صفر پنج»، نه «پنج»
            digits = " ".join(_ONES[int(d)] if d != "0" else "صفر" for d in fraction)
        else:
            digits = number_to_words(int(fraction))
        return f"{spoken} ممیز {digits}"
    return number_to_words(int(raw))


def _latin_to_fa(match: "re.Match[str]") -> str:
    token = match.group(0)
    key = token.lower()
    if key in _TERMS:
        return _TERMS[key]
    if token.isupper() and 2 <= len(token) <= 6:
        # مثل USD یا شاخص‌های لاتین: حرف‌به‌حرف با نام فارسی
        return " ".join(_LETTERS.get(ch.lower(), ch) for ch in token if ch.isalpha())
    return token


def prepare_for_tts(text: str) -> str:
    """متن را برای خواندن با صدا آماده می‌کند: عدد، درصد، نماد و کلمهٔ لاتین."""
    if not text:
        return ""

    # ۱. یکدست‌سازی حروف عربی/فارسی و حذف نیم‌فاصله (TTS آن را مکث می‌خواند)
    text = text.translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789"))
    text = text.replace("ي", "ی").replace("ك", "ک").replace("ۀ", "ه")
    text = text.replace("\u200c", "").replace("\u0640", "")
    text = text.replace("\u200e", "").replace("\u200f", "")
    text = text.replace("٫", ".").replace("،", "،")

    # ۲. کلمه‌های تلفظ‌حساس
    for word, spoken in PRONOUNCE.items():
        text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", spoken, text)

    # ۳. اصطلاح‌های لاتین
    text = _LATIN_RE.sub(_latin_to_fa, text)

    # ۴. درصد، ساعت و علامت‌ها
    text = re.sub(r"(?<=\d)\s*:\s*(?=\d)", " و ", text)
    text = re.sub(r"\s*[%٪]\s*", " درصد ", text)
    text = re.sub(r"(?<![\w\d])\+\s*(?=\d)", "مثبت ", text)
    text = re.sub(r"(?<![\w\d])-\s*(?=\d)", "منفی ", text)

    # ۵. اعداد (با جداکنندهٔ هزارگان)
    text = _THOUSANDS_RE.sub("", text)
    text = _NUM_RE.sub(lambda m: _number_words(m.group(0)), text)

    # ۶. پاک‌سازی نشانه‌هایی که خوانده نمی‌شوند
    text = text.replace("«", "").replace("»", "").replace("…", "،")
    text = re.sub(r"\s*[()\[\]]\s*", "، ", text)
    text = re.sub(r"[\"'`]", "", text)
    text = re.sub(r"\s*[:;]\s*", "، ", text)
    text = re.sub(r"(^|\s)[-–—•]+\s*", r"\1", text)
    text = re.sub(r"(،\s*)+", "، ", text)
    text = re.sub(r"\s+([،.!?؟])", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip(" ،")
