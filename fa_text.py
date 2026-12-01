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
