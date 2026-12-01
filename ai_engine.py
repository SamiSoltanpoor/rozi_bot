import asyncio
import json
import os
import queue
import re
import tempfile
import threading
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
    TTS_INSTRUCTIONS,
    TTS_MODEL,
    TTS_VOICE,
)
from servo_link import hands
from brs_client import (
    get_bourse_index,
    get_gold_currency_crypto,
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
   - دلار، طلا، سکه، رمزارز و کالاهای جهانی → get_gold_currency_crypto
5. عدد را خودت تبدیل یا گرد نکن. هر جا برای عدد کلید «به حروف» یا «حروف» وجود دارد، دقیقاً همان رشته را عیناً در پاسخ بگذار. اگر رشته حروف نبود، عدد و واحد را همان‌طور که در ابزار آمده بگو (قیمت به تومان).
6. برای هر نماد در پاسخ نام شرکت را هم بگو تا کاربر مطمئن شود نماد درستی است. حجم معاملات و حجم صف را به «میلیون سهم» بگو، نه تومان.
7. وقتی کاربر «بهترین سهم» یا پیشنهاد می‌خواهد، الکی رد نکن: از screen_symbols دو یا سه گزینه واقعی را با دلیل کوتاه (ارزش معاملات، پی بر ای، فشار خرید حقیقی، صف) نام ببر و در آخر یک جمله بگو که این تحلیل داده‌محور است و توصیه سرمایه‌گذاری نیست.
6. اگر سوال کاربر درباره مفهوم، آموزش یا تحلیل کلی بورس است، از دانش خودت استفاده کن؛ نیازی به ابزار نیست.
7. اگر نماد پیدا نشد، از کاربر بخواه نام نماد را واضح‌تر بگوید. هرگز اطلاعات ساختگی نساز.
8. تاریخ امروز را در نظر بگیر و اگر داده بازار مربوط به آخرین روز معاملاتی است، همان را شفاف بگو.
9. اگر ابزار خطا داد یا داده‌ای نداشت، بگو «الان به این داده دسترسی ندارم» و هرگز عدد از خودت نساز.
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
            "name": "get_gold_currency_crypto",
            "description": "قیمت طلا، سکه، دلار، ارز و رمزارز؛ در صورت محدودیت، قیمت‌های جهانی فلزات و انرژی.",
            "parameters": {"type": "object", "properties": {}},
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
]

_TOOL_FUNCTIONS = {
    "get_stock_symbol_info": lambda args: get_stock_symbol_info(args.get("symbol_name", "")),
    "get_bourse_index": lambda args: get_bourse_index(),
    "get_market_overview": lambda args: get_market_overview(),
    "get_symbol_price_history": lambda args: get_symbol_price_history(
        args.get("symbol_name", ""), args.get("days", 30)
    ),
    "get_gold_currency_crypto": lambda args: get_gold_currency_crypto(),
    "get_market_queues": lambda args: get_market_queues(args.get("limit", 8)),
    "screen_symbols": lambda args: screen_symbols(
        args.get("criteria", "پرمعامله"), args.get("group", ""), args.get("limit", 5)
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
    text = text.replace("...", "، ").replace("..", "، ")
    text = re.sub(r"\s*\(\s*", "، ", text)
    text = re.sub(r"\s*\)\s*", "، ", text)
    text = re.sub(r"[ \t]+", " ", text)
    return text.strip()


def split_for_speech(text: str, max_len: int = 220) -> List[str]:
    """تقسیم متن به جمله‌های کوتاه تا پخش صدا با تأخیر کمتر شروع شود و آهنگ کلام طبیعی‌تر باشد."""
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


def _synth_gemini(text: str, out_path: str) -> bool:
    try:
        kwargs = {"model": TTS_MODEL, "voice": TTS_VOICE, "input": text}
        if TTS_INSTRUCTIONS:
            try:
                with client.audio.speech.with_streaming_response.create(
                    instructions=TTS_INSTRUCTIONS, **kwargs
                ) as response:
                    response.stream_to_file(out_path)
            except TypeError:
                # نسخه‌های قدیمی SDK پارامتر instructions را نمی‌شناسند
                with client.audio.speech.with_streaming_response.create(**kwargs) as response:
                    response.stream_to_file(out_path)
        else:
            with client.audio.speech.with_streaming_response.create(**kwargs) as response:
                response.stream_to_file(out_path)
        return _audio_is_valid(out_path)
    except Exception as exc:
        print(f"[Gemini TTS Fallback] استفاده از صدای پشتیبان: {exc}")
        return False


def _synthesize_chunk(text: str) -> str:
    """تولید فایل صوتی یک تکه متن؛ ابتدا صدای طبیعی و در صورت خطا صدای پشتیبان."""
    suffix = ".wav" if TTS_ENGINE == "gemini" else ".mp3"
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)

    engines = [_synth_gemini, _synth_edge] if TTS_ENGINE == "gemini" else [_synth_edge, _synth_gemini]
    for engine in engines:
        if engine(text, path):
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

    chunks = split_for_speech(cleaned)
    if not chunks:
        return

    audio_queue: "queue.Queue[str]" = queue.Queue()

    def producer() -> None:
        for chunk in chunks:
            path = _synthesize_chunk(chunk)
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
