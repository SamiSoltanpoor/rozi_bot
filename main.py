import threading
import speech_recognition as sr
from config import WAKE_WORDS, SLEEP_WORDS
from qa_store import init_db, normalize_persian, find_custom_answer
from ai_engine import RoziAI, speak_natural
from bale_bot import start_bale_bot_thread
from face_ui import SharedState, EmoBotFace
from servo_link import hands


def contains_any(normalized_text: str, phrases: list) -> str:
    """بررسی وجود هر یک از عبارت‌ها در متن نرمال‌شده"""
    for phrase in phrases:
        norm_p = normalize_persian(phrase)
        if norm_p in normalized_text:
            return norm_p
    return ""


def voice_assistant_loop(state: SharedState, stop_event: threading.Event):
    recognizer = sr.Recognizer()
    recognizer.pause_threshold = 0.9
    ai = RoziAI()
    is_awake = False

    try:
        mic = sr.Microphone()
    except Exception as exc:
        print(f"[Mic Error] میکروفون پیدا نشد: {exc}")
        state.set("sleep", "Microphone Not Found!")
        return

    with mic as source:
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
                continue
            except sr.UnknownValueError:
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

    # اجرای حلقه میکروفون و هوش مصنوعی در پس‌زمینه
    voice_thread = threading.Thread(
        target=voice_assistant_loop, args=(state, stop_event), daemon=True
    )
    voice_thread.start()

    # اجرای چهره ربات در ترد اصلی (الزام Pygame)
    face = EmoBotFace(state, stop_event, assets_dir="emo-bot")
    try:
        face.run()
    finally:
        # با بسته شدن برنامه دست‌ها در حالت استراحت می‌مانند
        hands.close()


if __name__ == "__main__":
    main()
