import array
import platform
import shutil
import threading
import speech_recognition as sr
from config import WAKE_WORDS, SLEEP_WORDS, MIC_DEVICE
from qa_store import init_db, normalize_persian, find_custom_answer
from ai_engine import RoziAI, speak_natural
from bale_bot import start_bale_bot_thread
from face_ui import SharedState, EmoBotFace
from mic_picker import MicChoice
from servo_link import hands


def contains_any(normalized_text: str, phrases: list) -> str:
    """بررسی وجود هر یک از عبارت‌ها در متن نرمال‌شده"""
    for phrase in phrases:
        norm_p = normalize_persian(phrase)
        if norm_p in normalized_text:
            return norm_p
    return ""


# نام دستگاه‌هایی که معمولاً میکروفون واقعی‌اند (نه خروجی صدا)
_MIC_HINTS = ("usb", "microphone", "mic (", "mic,", "webcam", "headset", "capture")
# شمارهٔ دستگاه‌های ورودی موجود؛ برای پیشنهاد جایگزین در پیام‌های خطا
_MIC_OPTIONS = []


def _input_devices() -> list:
    """دستگاه‌هایی که واقعاً ورودی صدا دارند.

    روی رزبری‌پای دستگاه پیش‌فرض اغلب فقط پخش است (هدفون/HDMI) و ضبط از آن
    سکوت می‌دهد؛ پس فهرست دستگاه‌های ورودی را مستقیم از PyAudio می‌گیریم.
    """
    try:
        import pyaudio
    except ImportError:
        return []

    audio = pyaudio.PyAudio()
    try:
        devices = []
        for index in range(audio.get_device_count()):
            info = audio.get_device_info_by_index(index)
            if int(info.get("maxInputChannels", 0) or 0) > 0:
                devices.append((index, str(info.get("name", ""))))
        return devices
    except Exception:
        return []
    finally:
        audio.terminate()


def _peak_level(data: bytes) -> int:
    """بیشترین دامنهٔ نمونه‌های ۱۶ بیتی (بدون audioop که در پایتون ۳.۱۳ حذف شده)."""
    if len(data) < 2:
        return 0
    if len(data) % 2:
        data = data[:-1]
    samples = array.array("h", data)
    try:
        return max(max(samples), -min(samples))
    except ValueError:
        return 0


# بعضی کارت‌های USB فقط نرخ‌های خاص را قبول می‌کنند (۱۶ کیلوهرتز را رد می‌کنند)
_PROBE_RATES = (44100, 48000, 16000)


def _probe_peak(device_index: int, seconds: float = 0.6) -> int:
    """سطح صدای یک دستگاه ورودی را می‌سنجد؛ ‎-1 یعنی دستگاه باز نشد."""
    try:
        import pyaudio
    except ImportError:
        return -1

    chunk = 1024
    audio = pyaudio.PyAudio()
    try:
        for rate in _PROBE_RATES:
            stream = None
            try:
                stream = audio.open(
                    format=pyaudio.paInt16,
                    channels=1,
                    rate=rate,
                    input=True,
                    input_device_index=device_index,
                    frames_per_buffer=chunk,
                )
                peak = 0
                for _ in range(max(1, int(rate * seconds / chunk))):
                    peak = max(
                        peak, _peak_level(stream.read(chunk, exception_on_overflow=False))
                    )
                return peak
            except Exception:
                continue
            finally:
                if stream is not None:
                    try:
                        stream.stop_stream()
                        stream.close()
                    except Exception:
                        pass
        return -1
    finally:
        audio.terminate()


def _mic_env_set() -> bool:
    """آیا کاربر دستگاه را دستی با MIC_DEVICE تعیین کرده است؟"""
    return (MIC_DEVICE or "").strip().lower() not in ("", "auto", "default")


def _preselect_index(devices) -> int:
    """میکروفون پیشنهادی برای شروع انتخاب (MIC_DEVICE یا دستگاه پیش‌فرض سیستم)."""
    known = {index for index, _ in devices}
    want = (MIC_DEVICE or "auto").strip()
    if want.lower() not in ("", "auto", "default"):
        if want.isdigit() and int(want) in known:
            return int(want)
        match = next((i for i, name in devices if want.lower() in name.lower()), None)
        if match is not None:
            return match
    try:
        import pyaudio

        audio = pyaudio.PyAudio()
        try:
            default_index = int(audio.get_default_input_device_info()["index"])
        finally:
            audio.terminate()
        if default_index in known:
            return default_index
    except Exception:
        pass
    return devices[0][0] if devices else 0


def _microphone_from_picker(picker, stop_event, state):
    """فهرست میکروفون‌ها را روی صفحه نشان می‌دهد و منتظر انتخاب کاربر می‌ماند."""
    global _MIC_OPTIONS
    devices = _input_devices()
    _MIC_OPTIONS = [index for index, _ in devices]
    if not devices:
        print("[Voice] هیچ دستگاه ورودی صدایی پیدا نشد؛ انتخاب خودکار انجام می‌شود.")
        picker.cancel()
        return None

    picker.set_devices(devices, _preselect_index(devices))
    print("[Voice] فهرست میکروفون‌ها روی صفحه آمد؛ با بالا/پایین و Enter (یا کلیک) انتخاب کنید.")
    state.set("idle", "Choose microphone")

    while not stop_event.is_set() and not picker.wait(0.25):
        pass

    if stop_event.is_set():
        picker.cancel()
        return None

    index = picker.result()
    if index is None:
        return None
    print(f"[Voice] میکروفون انتخاب شد: [{index}] {picker.result_name()}")
    return sr.Microphone(device_index=index)


def _pick_microphone():
    """انتخاب میکروفون: مقدار MIC_DEVICE (شماره یا بخشی از نام) یا انتخاب خودکار."""
    global _MIC_OPTIONS
    devices = _input_devices()
    _MIC_OPTIONS = [index for index, _ in devices]
    if devices:
        print("[Voice] دستگاه‌های ورودی صدا:")
        for index, name in devices:
            print(f"  [{index}] {name}")

    want = (MIC_DEVICE or "auto").strip()
    if want.lower() not in ("", "auto", "default"):
        index = None
        if want.isdigit():
            index = int(want)
        else:
            index = next(
                (i for i, name in devices if want.lower() in name.lower()), None
            )
            if index is None:
                try:
                    names = sr.Microphone.list_microphone_names()
                except Exception:
                    names = []
                index = next(
                    (i for i, name in enumerate(names) if want.lower() in name.lower()),
                    None,
                )
        if index is None:
            print(f"[Voice] میکروفونی با نام «{want}» پیدا نشد؛ خودکار انتخاب می‌شود.")
        else:
            return sr.Microphone(device_index=index)

    # خودکار: هر دستگاه ورودی را می‌سنجیم و آن که واقعاً صدا می‌دهد را برمی‌داریم.
    # اگر چند دستگاه باشند باید هنگام سنجش حرف بزنید؛ وگرنه نویز بلندگو با صدای
    # میکروفون قابل تفکیک نیست (هر دو سکوت/نویز می‌دهند).
    hinted = [i for i, name in devices if any(h in name.lower() for h in _MIC_HINTS)]
    for_probe = hinted or [index for index, _ in devices]
    if for_probe:
        if len(for_probe) > 1:
            print("[Voice] سنجش میکروفون‌ها — همین حالا یک جملهٔ بلند بگویید...")
            window = 1.5
        else:
            print("[Voice] در حال سنجش میکروفون...")
            window = 0.6

        best_index, best_peak = None, -1
        for index in for_probe:
            peak = _probe_peak(index, seconds=window)
            if peak < 0:
                print(f"  [{index}] باز نشد")
                continue
            print(f"  [{index}] سطح صدا: {peak}")
            if peak > best_peak:
                best_index, best_peak = index, peak
        if best_index is not None:
            print(f"[Voice] بلندترین سیگنال از دستگاه {best_index} بود.")
            return sr.Microphone(device_index=best_index)

    known = {index for index, _ in devices}
    try:
        import pyaudio

        audio = pyaudio.PyAudio()
        try:
            default_index = int(audio.get_default_input_device_info()["index"])
        finally:
            audio.terminate()
    except Exception:
        default_index = None

    if default_index in known:
        return sr.Microphone(device_index=default_index)
    if devices:
        return sr.Microphone(device_index=devices[0][0])
    return sr.Microphone()


def _warn_if_flac_missing() -> None:
    """روی رزبری (aarch64) ارسال صدا به Google بدون ابزار flac ممکن نیست."""
    machine = platform.machine().lower()
    if machine.startswith(("aarch64", "arm")) and shutil.which("flac") is None:
        print(
            "[Voice] هشدار: ابزار flac نصب نیست و بدون آن Google STT جواب نمی‌دهد. "
            "نصب با: sudo apt install flac"
        )


def voice_assistant_loop(state: SharedState, stop_event: threading.Event,
                         picker: MicChoice = None):
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 0.9
    ai = RoziAI()
    is_awake = False
    silent_rounds = 0
    unrecognized_rounds = 0

    _warn_if_flac_missing()
    try:
        if picker is not None and not _mic_env_set():
            # انتخاب میکروفون از داخل خود برنامه (صفحهٔ چهره)
            mic = _microphone_from_picker(picker, stop_event, state)
        else:
            if picker is not None:
                picker.cancel()  # دستگاه دستی در MIC_DEVICE تعیین شده است
            mic = _pick_microphone()
    except Exception as exc:
        if picker is not None:
            picker.cancel()
        print(f"[Mic Error] میکروفون پیدا نشد: {exc}")
        state.set("sleep", "Microphone Not Found!")
        return

    if mic is None:
        return

    with mic as source:
        print(f"[Voice] ضبط از دستگاه شمارهٔ {mic.device_index} شروع شد.")
        print("[Voice] در حال کالیبراسیون نویز محیط...")
        recognizer.adjust_for_ambient_noise(source, duration=1.0)
        print("[Voice] آماده است. برای شروع بگویید «سلام» یا «سلام رزی».")

        while not stop_event.is_set():
            try:
                if is_awake:
                    state.set("listening", "Listening... (Active)")
                else:
                    state.set("sleep", "Sleeping - Say 'Salam' or 'Salam Rozi'")

                audio = recognizer.listen(source, timeout=5, phrase_time_limit=10)
                silent_rounds = 0
                unrecognized_rounds = 0
                peak = _peak_level(audio.get_raw_data())
                print(f"[Voice] سطح صدا: {peak}")
                if peak < 100:
                    others = [i for i in _MIC_OPTIONS if i != mic.device_index]
                    tip = ""
                    if others:
                        tip = (
                            f" دستگاه‌های دیگر: {others}؛ مثلاً "
                            f"MIC_DEVICE={others[0]} python3 main.py"
                        )
                    print(
                        "[Voice] میکروفون تقریباً سکوت می‌دهد؛ یا دستگاه اشتباه انتخاب شده "
                        f"یا میکروفون قطع/بی‌صدا است.{tip}"
                    )
                text = recognizer.recognize_google(audio, language="fa-IR")
                norm_text = normalize_persian(text)
                print(f"[User]: {text}")

                # ۱. وضعیت خواب: فقط منتظر «سلام» یا «سلام رزی» بماند
                if not is_awake:
                    matched_wake = contains_any(norm_text, WAKE_WORDS)
                    if matched_wake:
                        is_awake = True
                        state.set("happy", "Awake! Hello!")

                        # بررسی اینکه آیا کاربر بعد از سلام، همان لحظه سوالی هم پرسیده یا نه
                        remaining = norm_text.replace(matched_wake, "", 1).strip()
                        if len(remaining) < 3:
                            reply = "سلام! من رزی هستم، دستیار مالی و بورسی شما. چه سوالی دارید؟"
                            print(f"[Rozi]: {reply}")
                            state.set("speaking", "Speaking...")
                            speak_natural(reply)
                            state.set("idle", "Ready")
                            continue
                        else:
                            # اگر سوال همراه سلام بود، همان را پردازش کن
                            text = remaining
                    else:
                        continue

                # ۲. وضعیت بیدار: بررسی دستور خداحافظی
                if contains_any(norm_text, SLEEP_WORDS):
                    is_awake = False
                    reply = "خداحافظ! هر وقت نیاز به کمک داشتی دوباره بگو سلام رزی."
                    print(f"[Rozi]: {reply}")
                    state.set("speaking", "Goodbye...")
                    speak_natural(reply)
                    state.set("sleep", "Sleeping - Say 'Salam Rozi'")
                    continue

                # ۳. پردازش سوال (ابتدا چک کردن سوالات سفارشی بله، سپس GapGPT + BrsApi)
                state.set("thinking", "Thinking...")
                custom_answer = find_custom_answer(text)

                if custom_answer:
                    reply = custom_answer
                    print(f"[Rozi - Custom QA]: {reply}")
                else:
                    reply = ai.ask(text)
                    print(f"[Rozi - AI]: {reply}")

                state.set("speaking", "Speaking...")
                speak_natural(reply)
                state.set("idle", "Ready")

            except sr.WaitTimeoutError:
                silent_rounds += 1
                if silent_rounds == 6:
                    print(
                        "[Voice] حدود ۳۰ ثانیه هیچ صدایی از میکروفون نرسید. اگر حرف زدید و "
                        "این پیام تکرار می‌شود، میکروفون درست انتخاب نشده یا قطع است؛ "
                        "شماره یا بخشی از نام دستگاه را در MIC_DEVICE بگذارید."
                    )
                continue
            except sr.UnknownValueError:
                unrecognized_rounds += 1
                print("[Voice] صدا رسید ولی گفتار تشخیص داده نشد (واضح‌تر و نزدیک‌تر بگویید).")
                if unrecognized_rounds == 3:
                    others = [i for i in _MIC_OPTIONS if i != mic.device_index]
                    if others:
                        print(
                            "[Voice] اگر چند بار پشت سر هم همین اتفاق افتاد، احتمالاً این دستگاه"
                            f" صدای درستی نمی‌دهد؛ با MIC_DEVICE={others[0]} python3 main.py تست کنید."
                        )
                continue
            except sr.RequestError as req_err:
                print(f"[STT Error] خطا در ارتباط با سرویس تشخیص گفتار: {req_err}")
            except Exception as exc:
                print(f"[Voice Loop Error] {exc}")


def main():
    # آماده‌سازی دیتابیس دائمی سوالات بله
    init_db()

    state = SharedState()
    stop_event = threading.Event()

    # اجرای ربات بله در پس‌زمینه
    bale_thread = threading.Thread(target=start_bale_bot_thread, daemon=True)
    bale_thread.start()

    # فهرست میکروفون‌ها در همان صفحهٔ رزی نمایش داده می‌شود
    picker = MicChoice()

    # اجرای حلقه میکروفون و هوش مصنوعی در پس‌زمینه
    voice_thread = threading.Thread(
        target=voice_assistant_loop, args=(state, stop_event, picker), daemon=True
    )
    voice_thread.start()

    # اجرای چهره ربات در ترد اصلی (الزام Pygame)
    face = EmoBotFace(state, stop_event, assets_dir="emo-bot", mic_picker=picker)
    try:
        face.run()
    finally:
        # با بسته شدن برنامه دست‌ها در حالت استراحت می‌مانند
        hands.close()


if __name__ == "__main__":
    main()
