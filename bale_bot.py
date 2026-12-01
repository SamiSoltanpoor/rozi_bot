import asyncio
from balethon import Client
from config import BALE_TOKEN
from qa_store import add_qa, list_qa, delete_qa

# نگهداری وضعیت مکالمه هر کاربر برای ثبت مرحله‌ای سوال و جواب
user_states = {}


def start_bale_bot_thread():
    """اجرای ربات بله در ترد جداگانه با Event Loop اختصاصی"""
    loop = asyncio.new_event_loop()
    asyncio.set_event_loop(loop)

    bot = Client(BALE_TOKEN)

    @bot.on_message()
    async def handle_messages(message):
        if not message.text:
            return

        chat_id = message.chat.id
        text = message.text.strip()

        # لغو عملیات جاری
        if text == "/cancel":
            user_states.pop(chat_id, None)
            await message.reply("عملیات لغو شد. برای شروع دوباره /start را بفرستید.")
            return

        # دستور شروع
        if text == "/start":
            user_states.pop(chat_id, None)
            welcome = (
                "سلام! به پنل مدیریت سوالات ربات «رزی» خوش آمدید.\n\n"
                "دستورات قابل استفاده:\n"
                "➕ /add — اضافه کردن سوال و جواب جدید\n"
                "📋 /list — مشاهده سوالات ذخیره‌شده\n"
                "🗑 /delete شماره — حذف یک سوال (مثال: /delete 1)\n"
                "❌ /cancel — لغو عملیات فعلی"
            )
            await message.reply(welcome)
            return

        # شروع فرآیند اضافه کردن سوال
        if text == "/add":
            user_states[chat_id] = {"step": "waiting_question"}
            await message.reply("سوالی که می‌خواهید اضافه کنید چیست؟ (برای لغو /cancel را بفرستید)")
            return

        # مشاهده لیست سوالات ذخیره‌شده
        if text == "/list":
            items = list_qa()
            if not items:
                await message.reply("هنوز هیچ سوال سفارشی ثبت نشده است. با /add اولین مورد را اضافه کنید.")
                return
            lines = ["📋 سوالات ذخیره‌شده:\n"]
            for q_id, q_text, a_text in items:
                lines.append(f"🔹 کد {q_id}:\nسوال: {q_text}\nجواب: {a_text}\n")
            await message.reply("\n".join(lines))
            return

        # حذف سوال بر اساس کد
        if text.startswith("/delete"):
            parts = text.split()
            if len(parts) == 2 and parts[1].isdigit():
                ok = delete_qa(int(parts[1]))
                msg = "سوال با موفقیت حذف شد." if ok else "سوالی با این شماره پیدا نشد."
            else:
                msg = "فرمت صحیح: /delete شماره (مثلاً /delete 2)"
            await message.reply(msg)
            return

        # مدیریت مراحل دریافت سوال و جواب
        state = user_states.get(chat_id)
        if state:
            if state["step"] == "waiting_question":
                state["question"] = text
                state["step"] = "waiting_answer"
                await message.reply("عالی! حالا جواب این سوال را بنویسید:")
                return

            if state["step"] == "waiting_answer":
                question = state["question"]
                answer = text
                qa_id = add_qa(question, answer)
                user_states.pop(chat_id, None)
                await message.reply(
                    f"✅ سوال و جواب با کد {qa_id} برای همیشه ذخیره شد!\n\n"
                    f"سوال: {question}\n"
                    f"جواب: {answer}\n\n"
                    "از این پس اگر از رزی این سوال را بپرسید، دقیقاً همین پاسخ را می‌دهد."
                )
                return

        await message.reply("دستور نامعتبر است. برای مشاهده راهنما /start را بفرستید.")

    print("[Bale Bot] ربات بله با موفقیت متصل شد.")
    try:
        bot.run()
    except Exception as exc:
        print(f"[Bale Bot Error] {exc}")
