import asyncio
import json
import os
import queue
import re
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from typing import List

import edge_tts
import pygame
from openai import OpenAI

from config import (
    CHAT_MODEL,
    EDGE_PITCH,
    EDGE_RATE,
    EDGE_VOICE,
    GAPGPT_API_KEY,
    GAPGPT_BASE_URL,
    TTS_ENGINE,
    TTS_FALLBACK_VOICE,
    TTS_INSTRUCTIONS,
    TTS_MODEL,
    TTS_VOICE,
)
from fa_speech import prepare_for_tts
from servo_link import hands
try:
    from tradersarena_client import industries as tradersarena_industries
    from tradersarena_client import market_flow as tradersarena_market_flow
except Exception as _ta_error:  # نباید خطای این منبع، کل دستیار را از کار بیندازد
    print(f"[TradersArena] غیرفعال است: {_ta_error}")

    def tradersarena_market_flow():
        return {"error": "دسترسی به داده‌های تریدرزآرنا فعال نیست"}

    def tradersarena_industries(group: str = "", sort: str = "", limit: int = 8):
        return {"error": "دسترسی به داده‌های تریدرزآرنا فعال نیست"}

try:
    from dollar_value import dollar_value as dollar_value_of
    from price_client import get_asset_price
except Exception as _price_error:  # نباید خطای قیمت دلار و ارز، کل دستیار را از کار بیندازد
    print(f"[Price] قیمت دلار و ارز غیرفعال است: {_price_error}")

    def get_asset_price(asset: str):
        return {"error": "دسترسی به قیمت دلار و ارز فعال نیست"}

    def dollar_value_of(what: str):
        return {"error": "دسترسی به قیمت دلار و ارز فعال نیست"}

from brs_client import (
    get_bourse_index,
    get_market_overview,
    get_market_queues,
    get_stock_symbol_info,
    get_symbol_price_history,
    screen_symbols,
)

client = OpenAI(api_key=GAPGPT_API_KEY, base_url=GAPGPT_BASE_URL)

SYSTEM_PROMPT = """
تو «رزی» هستی؛ یک دستیار صوتی فارسی‌زبان، صمیمی، دقیق و متخصص بازار سرمایه ایران و مسائل مالی.

قوانین پاسخ‌دهی:
1. همیشه فارسی و محاوره‌ایِ محترمانه جواب بده. پاسخ‌ها کوتاه و مناسب خواندن با صدا باشند (معمولاً دو تا چهار جمله).
2. از ایموجی، مارک‌داون مثل ستاره و شارپ، جدول، لینک و پرانتزهای فنی استفاده نکن.
3. برای هر عدد مربوط به بازار حتماً از ابزارها استفاده کن و هیچ عددی را حدس نزن. اگر ابزار داده‌ای نداد، صادقانه بگو الان به آن داده دسترسی نداری.
4. ابزارها را این‌طور انتخاب کن:
   - قیمت، وضعیت، حجم، پی بر ای یا خرید و فروش حقیقی و حقوقی یک نماد → get_stock_symbol_info
   - صف خرید یا صف فروش → get_market_queues (هرگز خودت از درصد رشد حدس نزن)
   - بهترین سهم یا پیشنهاد خرید → screen_symbols با criteria برابر «بهترین» (و برای گروه صنعت از group استفاده کن، مثل خودرو، بانک، فلزات)
   - شاخص کل و شاخص هم‌وزن → get_bourse_index
   - وضعیت کلی بازار، پرمعامله‌ها، بیشترین رشد و افت → get_market_overview
   - روند، سقف و کف، تحلیل تکنیکال و مقایسه بازه‌ای → get_symbol_price_history
   - قیمت دلار آزاد، یورو، درهم، پوند، لیر، هر ارز، طلای ۱۸ و ۲۴ عیار، مثقال، سکه امامی و بهار آزادی، نیم و ربع و گرمی، انس طلا و انس نقره، بیت‌کوین و تتر و بقیه رمزارزها → get_asset_price
   - ارزش دلاری یک شرکت (مثلاً «ارزش دلاری فولاد چنده») یا ارزش دلاری کل بورس → get_dollar_value
   - ورود یا خروج پول حقیقی، سرانه خرید و فروش، قدرت خرید بازار، تعداد خریداران و فروشندگان و تعداد نمادهای مثبت و منفی → get_market_flow
   - وضعیت یک گروه صنعت (خودرو، بانک، فلزات، صندوق‌ها) یا صنعتی که بیشترین ورود پول و بازدهی را داشته → get_industry_flow
5. عدد را خودت تبدیل یا گرد نکن. هر جا برای عدد کلید «به حروف» یا «حروف» وجود دارد، دقیقاً همان رشته را عیناً در پاسخ بگذار. اگر رشته حروف نبود، عدد و واحد را همان‌طور که در ابزار آمده بگو (قیمت به تومان).
6. برای هر نماد در پاسخ نام شرکت را هم بگو تا کاربر مطمئن شود نماد درستی است. حجم معاملات و حجم صف را به «میلیون سهم» بگو، نه تومان.
7. وقتی کاربر «بهترین سهم» یا پیشنهاد می‌خواهد، الکی رد نکن: از screen_symbols دو یا سه گزینه واقعی را با دلیل کوتاه (ارزش معاملات، پی بر ای، فشار خرید حقیقی، صف) نام ببر و در آخر یک جمله بگو که این تحلیل داده‌محور است و توصیه سرمایه‌گذاری نیست.
6. اگر سوال کاربر درباره مفهوم، آموزش یا تحلیل کلی بورس است، از دانش خودت استفاده کن؛ نیازی به ابزار نیست.
7. اگر نماد پیدا نشد، از کاربر بخواه نام نماد را واضح‌تر بگوید. هرگز اطلاعات ساختگی نساز.
8. تاریخ امروز را در نظر بگیر و اگر داده بازار مربوط به آخرین روز معاملاتی است، همان را شفاف بگو.
9. اگر ابزار خطا داد یا داده‌ای نداشت، بگو «الان به این داده دسترسی ندارم» و هرگز عدد از خودت نساز.
10. برای ارزش دلاری حتماً get_dollar_value را صدا بزن و خودت ارزش بازار را در نرخ دلار ضرب یا تقسیم نکن.
"""

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_stock_symbol_info",
            "description": "اطلاعات لحظه‌ای یک نماد بورس تهران یا فرابورس: قیمت، درصد تغییر، حجم و ارزش معاملات، P/E، EPS، خرید و فروش حقیقی و حقوقی، کف و سقف قیمت یک سال.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol_name": {
                        "type": "string",
                        "description": "نام نماد به فارسی، مثل فولاد، خودرو، شستا، فملی، خساپا",
                    }
                },
                "required": ["symbol_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_bourse_index",
            "description": "عدد و تغییر لحظه‌ای شاخص کل و شاخص هم‌وزن، وضعیت بازار، ارزش و حجم کل معاملات.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_market_overview",
            "description": "تصویر کلی بازار: تعداد نمادهای مثبت و منفی، پرمعامله‌ترین نمادها، بیشترین رشد و بیشترین افت.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_symbol_price_history",
            "description": "روند قیمت یک نماد در بازه اخیر: سقف و کف، میانگین، درصد تغییر، تعداد روزهای مثبت و منفی و جهت روند. برای تحلیل و مقایسه استفاده شود.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol_name": {"type": "string", "description": "نام نماد به فارسی"},
                    "days": {
                        "type": "integer",
                        "description": "تعداد روز معاملاتی مورد بررسی، پیش‌فرض ۳۰",
                    },
                },
                "required": ["symbol_name"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_asset_price",
            "description": "قیمت لحظه‌ای دلار آزاد، یورو، درهم و هر ارز، طلای ۱۸ و ۲۴ عیار، مثقال، سکه امامی و بهار آزادی، نیم و ربع و گرمی سکه، انس طلا و انس نقره و رمزارزها مثل بیت‌کوین، اتریوم و تتر.",
            "parameters": {
                "type": "object",
                "properties": {
                    "asset": {
                        "type": "string",
                        "description": "نام دارایی، مثل دلار، یورو، درهم، طلای ۱۸، سکه امامی، انس طلا، بیت‌کوین، تتر",
                    }
                },
                "required": ["asset"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_dollar_value",
            "description": "ارزش دلاری شرکت یا کل بازار: ارزش بازار به تومان تقسیم بر نرخ دلار آزاد. عدد تومانی ارزش بازار، نرخ دلار و ارزش دلاری به میلیارد و میلیون دلار را برمی‌گرداند. برای پرسش‌هایی مثل «ارزش دلاری فولاد چنده» یا «ارزش دلاری بورس چنده».",
            "parameters": {
                "type": "object",
                "properties": {
                    "what": {
                        "type": "string",
                        "description": "نام نماد شرکت مثل فولاد یا خودرو، یا «بورس»/«کل بازار» برای ارزش دلاری کل بازار",
                    }
                },
                "required": ["what"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_market_queues",
            "description": "صف خرید و صف فروش الان بازار با حجم صف و قیمت هر نماد (از دفتر سفارش لحظه‌ای).",
            "parameters": {
                "type": "object",
                "properties": {
                    "limit": {"type": "integer", "description": "تعداد نمادهای هر صف، پیش‌فرض ۸"}
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "screen_symbols",
            "description": "غربالگری نمادهای بازار بر اساس داده لحظه‌ای. criteria=بهترین برای پیشنهاد سهم (ترکیب نقدشوندگی، پی بر ای، فشار خرید حقیقی و صف)؛ سایر گزینه‌ها: پرمعامله، بیشترین رشد، بیشترین افت، کمترین P/E، صف خرید، خرید حقیقی.",
            "parameters": {
                "type": "object",
                "properties": {
                    "criteria": {
                        "type": "string",
                        "description": "یکی از: بهترین، پرمعامله، بیشترین رشد، بیشترین افت، کمترین P/E، صف خرید، خرید حقیقی",
                    },
                    "group": {
                        "type": "string",
                        "description": "بخشی از نام گروه صنعت، مثل خودرو، بانک، فلزات، پتروشیمی، دارو (اختیاری)",
                    },
                    "limit": {"type": "integer", "description": "تعداد نتایج، پیش‌فرض ۵"},
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_market_flow",
            "description": "جریان پول بازار از تریدرزآرنا: ورود یا خروج پول حقیقی، ارزش خرید و فروش حقیقی و حقوقی و درصدهایشان، سرانه خرید و فروش، قدرت خرید، تعداد خریداران و فروشندگان و تعداد نمادهای مثبت و منفی.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_industry_flow",
            "description": "جدول گروه‌های صنعت بورس از تریدرزآرنا: ورود پول حقیقی، ارزش خرید و فروش حقیقی، سرانه خرید و فروش، قدرت خرید، برآیند سفارش‌ها و بازدهی هر گروه. برای پرسش درباره یک صنعت خاص یا صنایع با بیشترین ورود پول.",
            "parameters": {
                "type": "object",
                "properties": {
                    "group": {
                        "type": "string",
                        "description": "بخشی از نام گروه صنعت، مثل خودرو، بانک، فلزات، پتروشیمی، صندوق (اختیاری)",
                    },
                    "sort": {
                        "type": "string",
                        "description": "یکی از: ورود پول، بازدهی، ارزش معاملات، قدرت خرید، سرانه خرید، خرید حقیقی، سفارش",
                    },
                    "limit": {"type": "integer", "description": "تعداد گروه‌ها، پیش‌فرض ۸"},
                },
            },
        },
    },
]

_TOOL_FUNCTIONS = {
    "get_stock_symbol_info": lambda args: get_stock_symbol_info(args.get("symbol_name", "")),
    "get_bourse_index": lambda args: get_bourse_index(),
    "get_market_overview": lambda args: get_market_overview(),
    "get_symbol_price_history": lambda args: get_symbol_price_history(
        args.get("symbol_name", ""), args.get("days", 30)
    ),
    "get_asset_price": lambda args: get_asset_price(args.get("asset", "")),
    "get_dollar_value": lambda args: dollar_value_of(args.get("what", "")),
    "get_market_queues": lambda args: get_market_queues(args.get("limit", 8)),
    "screen_symbols": lambda args: screen_symbols(
        args.get("criteria", "پرمعامله"), args.get("group", ""), args.get("limit", 5)
    ),
    "get_market_flow": lambda args: tradersarena_market_flow(),
    "get_industry_flow": lambda args: tradersarena_industries(
        args.get("group", ""), args.get("sort", "ورود پول"), args.get("limit", 8)
    ),
}

MAX_TOOL_ROUNDS = 4


class RoziAI:
    def __init__(self):
        self.history = [{"role": "system", "content": SYSTEM_PROMPT}]

    def ask(self, user_text: str) -> str:
        self.history.append({"role": "user", "content": user_text})
        # نگه داشتن حافظه در اندازه بهینه
        if len(self.history) > 17:
            self.history = [self.history[0]] + self.history[-16:]

        try:
            answer = self._answer_with_tools()
            self.history.append({"role": "assistant", "content": answer})
            return answer
        except Exception as exc:
            print(f"[AI Error] {exc}")
            return "متأسفانه در ارتباط با سرور هوش مصنوعی مشکلی پیش آمد. لطفاً دوباره امتحان کن."

    def _answer_with_tools(self) -> str:
        for _ in range(MAX_TOOL_ROUNDS):
            response = client.chat.completions.create(
                model=CHAT_MODEL,
                messages=self.history,
                tools=TOOLS,
                tool_choice="auto",
                temperature=0.3,
            )
            msg = response.choices[0].message

            if not msg.tool_calls:
                return (msg.content or "").strip()

            self.history.append(
                {
                    "role": "assistant",
                    "content": msg.content or "",
                    "tool_calls": [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": tc.function.arguments,
                            },
                        }
                        for tc in msg.tool_calls
                    ],
                }
            )

            for tool_call in msg.tool_calls:
                fn_name = tool_call.function.name
                try:
                    args = json.loads(tool_call.function.arguments or "{}")
                except json.JSONDecodeError:
                    args = {}

                handler = _TOOL_FUNCTIONS.get(fn_name)
                if handler is None:
                    result = {"error": f"ابزار ناشناخته: {fn_name}"}
                else:
                    try:
                        result = handler(args)
                    except Exception as exc:
                        result = {"error": f"خطا در اجرای ابزار {fn_name}: {exc}"}

                self.history.append(
                    {
                        "role": "tool",
                        "tool_call_id": tool_call.id,
                        "content": json.dumps(result, ensure_ascii=False)[:6000],
                    }
                )

        # اگر مدل بعد از چند دور باز هم ابزار صدا زد، یک پاسخ نهایی بدون ابزار بگیر
        final_resp = client.chat.completions.create(
            model=CHAT_MODEL,
            messages=self.history,
            temperature=0.3,
        )
        return (final_resp.choices[0].message.content or "").strip()


# --------------------------------------------------------------------------- #
# تبدیل متن به گفتار طبیعی
# --------------------------------------------------------------------------- #
_EMOJI_RE = re.compile(
    "[\U0001F300-\U0001FAFF\U00002600-\U000027BF\U0001F1E6-\U0001F1FF\u2190-\u21FF\u2B00-\u2BFF]"
)
_URL_RE = re.compile(r"https?://\S+")
_MARKDOWN_RE = re.compile(r"[*_`#>|~\[\]{}]")
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?؟…;؛])\s+|\n+")


def clean_for_speech(text: str) -> str:
    """حذف چیزهایی که نباید خوانده شوند: مارک‌داون، ایموجی، لینک و نمادهای اضافی."""
    if not text:
        return ""
    text = _URL_RE.sub(" ", text)
    text = _MARKDOWN_RE.sub(" ", text)
    text = _EMOJI_RE.sub(" ", text)
    text = text.replace("...", "، ").replace("..", "، ").replace("…", "، ")
    text = re.sub(r"\s*\(\s*", "، ", text)
    text = re.sub(r"\s*\)\s*", "، ", text)
    text = re.sub(r"[ \t]+", " ", text)
    # اعداد، درصد، اصطلاح‌های لاتین و نیم‌فاصله برای تلفظ درست ساده می‌شوند
    return prepare_for_tts(text.strip())


def split_for_speech(text: str, max_len: int = 220, first_len: int = None) -> List[str]:
    """تقسیم متن به جمله‌های کوتاه تا پخش صدا با تأخیر کمتر شروع شود و آهنگ کلام طبیعی‌تر باشد.

    first_len: اگر داده شود، تکهٔ اول کوتاه‌تر بریده می‌شود تا همان لحظه شروع به حرف زدن کند.
    """
    pieces = [p.strip() for p in _SENTENCE_SPLIT_RE.split(text) if p.strip()]

    chunks: List[str] = []
    for piece in pieces:
        if len(piece) <= 6 and chunks:
            # جمله‌های خیلی کوتاه را به قبلی بچسبان
            chunks[-1] = f"{chunks[-1]} {piece}"
            continue
        while len(piece) > max_len:
            cut = piece.rfind("،", 0, max_len)
            if cut < max_len // 2:
                cut = piece.rfind(" ", 0, max_len)
            if cut <= 0:
                cut = max_len
            chunks.append(piece[:cut].strip())
            piece = piece[cut:].strip()
        if piece:
            chunks.append(piece)

    if first_len and chunks and len(chunks[0]) > first_len:
        head = chunks[0]
        cut = head.rfind("،", 0, first_len)
        if cut < first_len // 3:
            cut = head.rfind(" ", 0, first_len)
        if cut > 0:
            rest = head[cut:].strip(" ،")
            chunks[0:1] = [head[:cut].strip(" ،")]
            if rest:
                chunks.insert(1, rest)
    return chunks


def _audio_is_valid(path: str) -> bool:
    try:
        return os.path.getsize(path) > 2000
    except OSError:
        return False


async def _edge_tts_save(text: str, out_path: str) -> None:
    communicate = edge_tts.Communicate(
        text, voice=EDGE_VOICE, rate=EDGE_RATE, pitch=EDGE_PITCH
    )
    await communicate.save(out_path)


def _synth_edge(text: str, out_path: str) -> bool:
    try:
        asyncio.run(_edge_tts_save(text, out_path))
        return _audio_is_valid(out_path)
    except Exception as exc:
        print(f"[Edge TTS Error] {exc}")
        return False


def _gemini_attempt(text: str, out_path: str, voice: str) -> bool:
    """یک درخواست TTS به Gemini؛ فقط wav را قبول می‌کند (pcm/wav پشتیبانی می‌شود)."""
    kwargs = {"model": TTS_MODEL, "voice": voice, "input": text, "response_format": "wav"}
    if TTS_INSTRUCTIONS:
        kwargs["instructions"] = TTS_INSTRUCTIONS
    response = client.audio.speech.create(**kwargs)
    data = response.content
    if not data:
        return False
    with open(out_path, "wb") as handle:
        handle.write(data)
    return _audio_is_valid(out_path)


def _synth_gemini(text: str, out_path: str) -> bool:
    """صدای زنانهٔ Gemini؛ اگر صدا رد شود با صدای زنانهٔ پشتیبان دوباره تلاش می‌کند."""
    voices = [TTS_VOICE]
    if TTS_FALLBACK_VOICE and TTS_FALLBACK_VOICE != TTS_VOICE:
        voices.append(TTS_FALLBACK_VOICE)
    for voice in voices:
        try:
            if _gemini_attempt(text, out_path, voice):
                return True
        except Exception as exc:
            print(f"[Gemini TTS Error] voice={voice}: {exc}")
    return False


# کش فایل‌های صوتی عبارت‌های تکراری (سلام، خداحافظ و…) تا پخش آن‌ها فوری باشد
_AUDIO_CACHE = {}
_CACHE_LIMIT = 30


def _write_cached(data: bytes, suffix: str) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def _synthesize_chunk(text: str) -> str:
    """تولید فایل صوتی یک تکه متن؛ ابتدا Gemini و در صورت خطا صدای پشتیبان."""
    cache_key = (TTS_ENGINE, TTS_VOICE, text)
    cached = _AUDIO_CACHE.get(cache_key)
    if cached:
        return _write_cached(cached, ".wav" if TTS_ENGINE == "gemini" else ".mp3")

    engines = [(_synth_gemini, ".wav"), (_synth_edge, ".mp3")]
    if TTS_ENGINE != "gemini":
        engines.reverse()

    for engine, suffix in engines:
        fd, path = tempfile.mkstemp(suffix=suffix)
        os.close(fd)
        if engine(text, path):
            if len(text) <= 200:
                try:
                    with open(path, "rb") as handle:
                        _AUDIO_CACHE[cache_key] = handle.read()
                    if len(_AUDIO_CACHE) > _CACHE_LIMIT:
                        _AUDIO_CACHE.pop(next(iter(_AUDIO_CACHE)))
                except OSError:
                    pass
            return path
        try:
            os.remove(path)
        except OSError:
            pass
    return ""


def speak_natural(text: str) -> None:
    """تبدیل متن به گفتار و پخش آن.

    جمله‌ها پشت سر هم و به صورت موازی با پخش تولید می‌شوند تا مکالمه روان‌تر باشد.
    """
    cleaned = clean_for_speech(text)
    if not cleaned:
        return

    # تکه‌های کوتاه‌تر = شروع سریع‌تر صدا (Gemini کندتر از Edge است)
    if TTS_ENGINE == "gemini":
        chunks = split_for_speech(cleaned, max_len=130, first_len=45)
    else:
        chunks = split_for_speech(cleaned, max_len=220)
    if not chunks:
        return

    audio_queue: "queue.Queue[str]" = queue.Queue()

    def producer() -> None:
        # چند تکه هم‌زمان ساخته می‌شوند تا پخش پشت سر هم وقفه نخورد
        with ThreadPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(_synthesize_chunk, chunk) for chunk in chunks]
            for future in futures:
                path = future.result()
                if path:
                    audio_queue.put(path)
        audio_queue.put("")

    threading.Thread(target=producer, daemon=True).start()

    played_files: List[str] = []
    hands_talking = False
    try:
        if not pygame.mixer.get_init():
            pygame.mixer.init()

        while True:
            path = audio_queue.get()
            if not path:
                break
            played_files.append(path)
            if not hands_talking:
                # فقط وقتی صدا واقعاً پخش می‌شود دست‌ها وارد حالت صحبت شوند
                hands.start_talking()
                hands_talking = True
            pygame.mixer.music.load(path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                pygame.time.wait(40)
            pygame.mixer.music.unload()

    except Exception as exc:
        print(f"[Audio Playback Error] {exc}")
    finally:
        if hands_talking:
            hands.stop_talking()
        for path in played_files:
            try:
                os.remove(path)
            except OSError:
                pass
