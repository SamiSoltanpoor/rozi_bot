import os

# تنظیمات GapGPT (سازگار با SDK رسمی OpenAI)
GAPGPT_API_KEY = os.getenv("GAPGPT_API_KEY", "sk-FMi9I6nxc5kRE8s7S5hEg7hwUOg1HZ2w9omIhpsJTFUUEjTY")
GAPGPT_BASE_URL = "https://api.gapgpt.app/v1"  # در صورت تغییر دامنه در داشبورد GapGPT اینجا اصلاح شود
CHAT_MODEL = os.getenv("CHAT_MODEL", "gpt-4.1-mini")

# تنظیمات صدا (TTS)
# گزینه‌ها: "gemini" (طبیعی‌ترین صدا) یا "edge" (سریع‌تر و همیشه در دسترس)
TTS_ENGINE = os.getenv("TTS_ENGINE", "gemini")
TTS_MODEL = os.getenv("TTS_MODEL", "gemini-3.8-flash-tts")
# صداهای زنانهٔ Gemini TTS: Sulafat (گرم)، Kore (محکم)، Leda (جوان)، Aoede (سبک)،
# Zephyr (درخشان)، Achernar (نرم)، Callirrhoe، Autonoe، Despina، Erinome، Gacrux
TTS_VOICE = os.getenv("TTS_VOICE", "Sulafat")
TTS_FALLBACK_VOICE = os.getenv("TTS_FALLBACK_VOICE", "Kore")
TTS_INSTRUCTIONS = os.getenv(
    "TTS_INSTRUCTIONS",
    "با صدای زنانهٔ گرم و طبیعی، به فارسی روان و با لحن دوستانه و پرانرژی صحبت کن. "
    "همهٔ متن را فارسی و با تلفظ درستِ کلمه‌ها بخوان؛ کلمه‌ها را نصفه، قاطی یا با لهجهٔ عربی ادا نکن.",
)

# صدای پشتیبان Edge-TTS (همیشه به‌عنوان fallback استفاده می‌شود)
EDGE_VOICE = os.getenv("EDGE_VOICE", "fa-IR-DilaraNeural")  # یا fa-IR-FaridNeural (مرد)
EDGE_RATE = os.getenv("EDGE_RATE", "-6%")
EDGE_PITCH = os.getenv("EDGE_PITCH", "-4Hz")

# تنظیمات BrsApi (اطلاعات بورس، طلا، ارز و رمزارز)
BRS_API_KEY = os.getenv("BRS_API_KEY", "BpLesqV9SLGLqxUu4wuKZVy6yUcwDLhk")
BRS_BASE_URL = "https://Api.BrsApi.ir"

# تنظیمات آردوینو دست‌ها (rozi_servos.ino)
# "auto" یعنی پورت آردوینو خودکار پیدا شود؛ در صورت نیاز نام پورت را بگذارید، مثل "COM5"
SERVO_PORT = os.getenv("SERVO_PORT", "auto")
SERVO_BAUD = int(os.getenv("SERVO_BAUD", "9600"))

# تنظیمات ربات بله
BALE_TOKEN = os.getenv("BALE_TOKEN", "1621786181:SgXHzL_Tramcc1iqk7pBTZ7iL8IeBAXe_no")

# مسیر فایل دیتابیس دائمی سوالات سفارشی
DB_PATH = "rozi_custom_qa.db"

# میکروفون: "auto" یعنی انتخاب خودکار (میکروفون USB ترجیح داده می‌شود)
# در صورت نیاز شماره یا بخشی از نام دستگاه، مثل "2" یا "USB"
MIC_DEVICE = os.getenv("MIC_DEVICE", "auto")

# کلمات بیدارباش و خداحافظی
WAKE_WORDS = ["سلام رزی", "سلام روزی", "سلام"]
SLEEP_WORDS = ["خداحافظ", "خدا حافظ", "خدافظ", "فعلا", "بای"]
