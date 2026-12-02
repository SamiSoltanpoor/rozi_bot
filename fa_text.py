"""تبدیل عدد به حروف فارسی برای پاسخ‌های صوتی.

مدل زبانی وقتی عدد خام زیاد می‌بیند گاهی مقیاس را اشتباه می‌خواند
(مثلاً ۶۵٫۸ تومان را «۶۵ هزار تومان» می‌گوید). با دادن رشته آمادهٔ فارسی
به مدل، عدد دقیقاً همان‌طور که باید خوانده می‌شود.
"""

from typing import Optional, Union

_ONES = [
    "", "یک", "دو", "سه", "چهار", "پنج", "شش", "هفت", "هشت", "نه",
    "ده", "یازده", "دوازده", "سیزده", "چهارده", "پانزده", "شانزده",
    "هفده", "هجده", "نوزده",
]
_TENS = ["", "", "بیست", "سی", "چهل", "پنجاه", "شصت", "هفتاد", "هشتاد", "نود"]
_HUNDREDS = ["", "صد", "دویست", "سیصد", "چهارصد", "پانصد", "ششصد", "هفتصد", "هشتصد", "نهصد"]
_SCALES = ["", "هزار", "میلیون", "میلیارد", "هزار میلیارد", "میلیون میلیارد"]


def _under_thousand(number: int) -> str:
    parts = []
    hundreds, rest = divmod(number, 100)
    if hundreds:
        parts.append(_HUNDREDS[hundreds])
    if rest < 20:
        if rest:
            parts.append(_ONES[rest])
    else:
        tens, ones = divmod(rest, 10)
        parts.append(_TENS[tens])
        if ones:
            parts.append(_ONES[ones])
    return " و ".join(parts)


def number_to_words(value: Union[int, float, str, None]) -> str:
    """مثلاً 9182181 → «نه میلیون و صد و هشتاد و دو هزار و صد و هشتاد و یک»."""
    if value is None or value == "":
        return ""

    try:
        number = float(value)
    except (TypeError, ValueError):
        return str(value)

    negative = number < 0
    number = abs(number)
    integer_part = int(round(number))

    if integer_part == 0:
        return "صفر"

    groups = []
    remaining = integer_part
    scale_index = 0
    while remaining > 0:
        remaining, chunk = divmod(remaining, 1000)
        if chunk:
            words = _under_thousand(chunk)
            scale = _SCALES[scale_index] if scale_index < len(_SCALES) else ""
            groups.append(f"{words} {scale}".strip())
        scale_index += 1

    result = " و ".join(reversed(groups))
    return f"منفی {result}" if negative else result


def money_words(toman: Optional[Union[int, float]]) -> str:
    """مثلاً 5910 → «پنج هزار و نهصد و ده تومان»."""
    if toman is None:
        return ""
    words = number_to_words(toman)
    return f"{words} تومان" if words else ""


def percent_words(percent: Optional[Union[int, float]]) -> str:
    """مثلاً 2.93 → «دو ممیز نود و سه درصد» و -1.5 → «یک ممیز پنج درصد کاهش»."""
    if percent is None:
        return ""
    try:
        value = float(percent)
    except (TypeError, ValueError):
        return str(percent)

    direction = "کاهش" if value < 0 else "رشد"
    value = abs(value)
    whole = int(value)
    fraction = int(round((value - whole) * 100))

    if fraction == 100:
        whole += 1
        fraction = 0

    if fraction == 0:
        words = number_to_words(whole)
    elif fraction == 50 and whole == 0:
        words = "نیم"
    elif fraction == 50:
        words = f"{number_to_words(whole)} و نیم"
    else:
        words = f"{number_to_words(whole)} ممیز {number_to_words(fraction)}"

    if whole == 0 and fraction == 0:
        return "بدون تغییر"
    return f"{words} درصد {direction}"


# --------------------------------------------------------------------------- #
# آماده‌سازی متن فارسی برای نمایش (pygame حروف را به هم نمی‌چسباند)
# --------------------------------------------------------------------------- #
# pygame/SDL_ttf شکل‌دهی عربی ندارد؛ پس حروف را خودمان به «فرم‌های نمایشی»
# (Presentation Forms-B) تبدیل می‌کنیم و ترتیب را برای نمایش راست‌به‌چپ برمی‌گردانیم.

# هر حرف: (تنها، پایانی، آغازی، میانی) — None یعنی آن فرم وجود ندارد
_PRESENTATION = {
    "\u0621": ("\uFE80", None, None, None),
    "\u0622": ("\uFE81", "\uFE82", None, None),
    "\u0623": ("\uFE83", "\uFE84", None, None),
    "\u0624": ("\uFE85", "\uFE86", None, None),
    "\u0625": ("\uFE87", "\uFE88", None, None),
    "\u0626": ("\uFE89", "\uFE8A", "\uFE8B", "\uFE8C"),
    "\u0627": ("\uFE8D", "\uFE8E", None, None),
    "\u0628": ("\uFE8F", "\uFE90", "\uFE91", "\uFE92"),
    "\u0629": ("\uFE93", "\uFE94", None, None),
    "\u062A": ("\uFE95", "\uFE96", "\uFE97", "\uFE98"),
    "\u062B": ("\uFE99", "\uFE9A", "\uFE9B", "\uFE9C"),
    "\u062C": ("\uFE9D", "\uFE9E", "\uFE9F", "\uFEA0"),
    "\u062D": ("\uFEA1", "\uFEA2", "\uFEA3", "\uFEA4"),
    "\u062E": ("\uFEA5", "\uFEA6", "\uFEA7", "\uFEA8"),
    "\u062F": ("\uFEA9", "\uFEAA", None, None),
    "\u0630": ("\uFEAB", "\uFEAC", None, None),
    "\u0631": ("\uFEAD", "\uFEAE", None, None),
    "\u0632": ("\uFEAF", "\uFEB0", None, None),
    "\u0633": ("\uFEB1", "\uFEB2", "\uFEB3", "\uFEB4"),
    "\u0634": ("\uFEB5", "\uFEB6", "\uFEB7", "\uFEB8"),
    "\u0635": ("\uFEB9", "\uFEBA", "\uFEBB", "\uFEBC"),
    "\u0636": ("\uFEBD", "\uFEBE", "\uFEBF", "\uFEC0"),
    "\u0637": ("\uFEC1", "\uFEC2", "\uFEC3", "\uFEC4"),
    "\u0638": ("\uFEC5", "\uFEC6", "\uFEC7", "\uFEC8"),
    "\u0639": ("\uFEC9", "\uFECA", "\uFECB", "\uFECC"),
    "\u063A": ("\uFECD", "\uFECE", "\uFECF", "\uFED0"),
    "\u0641": ("\uFED1", "\uFED2", "\uFED3", "\uFED4"),
    "\u0642": ("\uFED5", "\uFED6", "\uFED7", "\uFED8"),
    "\u0643": ("\uFED9", "\uFEDA", "\uFEDB", "\uFEDC"),
    "\u0644": ("\uFEDD", "\uFEDE", "\uFEDF", "\uFEE0"),
    "\u0645": ("\uFEE1", "\uFEE2", "\uFEE3", "\uFEE4"),
    "\u0646": ("\uFEE5", "\uFEE6", "\uFEE7", "\uFEE8"),
    "\u0647": ("\uFEE9", "\uFEEA", "\uFEEB", "\uFEEC"),
    "\u0648": ("\uFEED", "\uFEEE", None, None),
    "\u0649": ("\uFEEF", "\uFEF0", None, None),
    "\u064A": ("\uFEF1", "\uFEF2", "\uFEF3", "\uFEF4"),
    "\u067E": ("\uFB56", "\uFB57", "\uFB58", "\uFB59"),
    "\u0686": ("\uFB7A", "\uFB7B", "\uFB7C", "\uFB7D"),
    "\u0698": ("\uFB8A", "\uFB8B", None, None),
    "\u06A9": ("\uFB8E", "\uFB8F", "\uFB90", "\uFB91"),
    "\u06AF": ("\uFB92", "\uFB93", "\uFB94", "\uFB95"),
    "\u06CC": ("\uFBFC", "\uFBFD", "\uFBFE", "\uFBFF"),
}

# لام + الف به صورت یک حرف نمایش داده می‌شود
_LAM_ALEF = {
    "\u0627": ("\uFEFB", "\uFEFC"),
    "\u0622": ("\uFEF5", "\uFEF6"),
    "\u0623": ("\uFEF7", "\uFEF8"),
    "\u0625": ("\uFEF9", "\uFEFA"),
}
_LAM = "\u0644"
_ZWNJ = "\u200C"

_LTR_CHARS = set(
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789"
    ".:/\\()[]{}+-_%&*'\"=<>|^~@#$!?\""
)


def _joins_forward(char: str) -> bool:
    """حرف از سمت چپ به حرف بعدی می‌چسبد؟ (حروف دوطرفه)"""
    forms = _PRESENTATION.get(char)
    return bool(forms and forms[2])


def _accepts_join(char: str) -> bool:
    """حرف بعدی می‌تواند به حرف قبلی بچسبد؟"""
    if char in _PRESENTATION:
        return True
    return char == _LAM


def shape_persian(text: str) -> str:
    """حروف فارسی/عربی را به فرم‌های نمایشی متصل تبدیل می‌کند."""
    if not text:
        return ""

    out = []
    index, total = 0, len(text)
    while index < total:
        char = text[index]
        prev = text[index - 1] if index > 0 else ""
        nxt = text[index + 1] if index + 1 < total else ""

        if char == _LAM and nxt in _LAM_ALEF:
            isolated, final = _LAM_ALEF[nxt]
            out.append(final if _joins_forward(prev) else isolated)
            index += 2
            continue

        forms = _PRESENTATION.get(char)
        if forms is None:
            out.append(char)
            index += 1
            continue

        isolated, final, initial, medial = forms
        joined_before = _joins_forward(prev)
        joined_after = _accepts_join(nxt) or (nxt == _LAM and index + 2 < total and text[index + 2] in _LAM_ALEF)

        if joined_before:
            out.append((medial if joined_after else final) or final or isolated)
        else:
            out.append((initial if joined_after else None) or isolated)
        index += 1
    return "".join(out)


def _reorder_for_display(shaped: str) -> str:
    """چیدمان راست‌به‌چپ: ترتیب واژه‌ها برعکس می‌شود ولی لاتین و عدد سرجای خود می‌ماند."""
    runs = []  # (is_ltr, text)
    for char in shaped:
        if char.isspace():
            is_ltr = None
        elif char in _LTR_CHARS or char.isdigit():
            is_ltr = True
        else:
            is_ltr = False

        if runs and runs[-1][0] == is_ltr:
            runs[-1][1].append(char)
        else:
            runs.append([is_ltr, [char]])

    parts = []
    for is_ltr, chars in reversed(runs):
        block = "".join(chars)
        parts.append(block if is_ltr is not False else block[::-1])
    return "".join(parts)


def to_display(text: Optional[str]) -> str:
    """متن فارسی را آمادهٔ رندر با فونت‌های ساده می‌کند (متصل و راست‌به‌چپ)."""
    if not text:
        return ""
    return _reorder_for_display(shape_persian(str(text)))
