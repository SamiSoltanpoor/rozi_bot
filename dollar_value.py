"""ارزش دلاری شرکت‌ها و کل بازار بورس.

ارزش بازار (تومان) بر نرخ دلار آزاد تقسیم می‌شود؛ هم برای یک نماد و هم برای کل بازار.
واحد ارزش بازار در BrsApi «هزار میلیارد تومان» (همت) است.
"""

from typing import Any, Dict

import brs_client
import price_client
from qa_store import normalize_persian

# یک همت = هزار میلیارد تومان = ۱۰۱۲ تومان
_HAMT = 1e12


def _convert(cap_hamt: Any, rate: Any, title: str, extra: Dict[str, Any]) -> Dict[str, Any]:
    """تبدیل ارزش بازار (همت) به دلار با نرخ دلار آزاد."""
    try:
        cap = float(cap_hamt)
    except (TypeError, ValueError):
        return {"error": f"ارزش بازار {title} در دسترس نیست."}
    if not rate:
        return {"error": "نرخ دلار آزاد در دسترس نیست."}

    dollars = cap * _HAMT / rate
    result: Dict[str, Any] = dict(extra)
    result.update(
        {
            "ارزش بازار (هزار میلیارد تومان)": round(cap, 1),
            "قیمت دلار آزاد (تومان)": rate,
            "ارزش دلاری (میلیارد دلار)": round(dollars / 1e9, 2),
            "ارزش دلاری (میلیون دلار)": round(dollars / 1e6, 1),
            "توضیح": "ارزش بازار به تومان تقسیم بر نرخ دلار آزاد شده است.",
        }
    )
    return result


def company_dollar_value(symbol: str) -> Dict[str, Any]:
    """ارزش دلاری یک شرکت: ارزش بازار نماد × نرخ دلار آزاد."""
    info = brs_client.get_stock_symbol_info(symbol)
    if not isinstance(info, dict) or info.get("error"):
        return info if isinstance(info, dict) else {"error": f"نماد «{symbol}» پیدا نشد."}

    rate = price_client.dollar_toman()
    return _convert(
        info.get("ارزش بازار (هزار میلیارد تومان)"),
        rate,
        f"نماد {info.get('نماد')}",
        {"نماد": info.get("نماد"), "نام شرکت": info.get("نام شرکت")},
    )


def market_dollar_value() -> Dict[str, Any]:
    """ارزش دلاری کل بازار بورس: ارزش کل بازار × نرخ دلار آزاد."""
    index = brs_client.get_bourse_index()
    if not isinstance(index, dict) or index.get("error"):
        return {"error": "ارزش کل بازار در دسترس نیست."}

    rate = price_client.dollar_toman()
    return _convert(
        index.get("ارزش کل بازار (هزار میلیارد تومان)"),
        rate,
        "کل بازار",
        {"بازار": "بورس تهران و فرابورس"},
    )


def dollar_value(what: str) -> Dict[str, Any]:
    """ارزش دلاری «کل بازار» یا ارزش دلاری شرکت با نام نماد آن."""
    text = normalize_persian(what or "")
    if any(word in text for word in ("بورس", "کل بازار", "بازار", "همه بازار")):
        return market_dollar_value()
    return company_dollar_value(what)
