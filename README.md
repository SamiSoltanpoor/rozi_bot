# دستیار صوتی مالی و بورسی رزی (Rozi AI)

## نصب پیش‌نیازها
در ترمینال داخل پوشه `rozi_bot` دستور زیر را اجرا کنید:

```bash
pip install -r requirements.txt
```

> اگر در ویندوز هنگام نصب `pyaudio` خطا داشتید، از دستور `pip install pipwin && pipwin install pyaudio` استفاده کنید.

## استفاده از فایل‌های GIF مخزن emo-bot (اختیاری)
در صورت تمایل به استفاده از انیمیشن‌های GIF مخزن گیت‌هاب، آن را داخل پوشه `rozi_bot` کلون کنید:

```bash
git clone https://github.com/Aravind-Krishnan-S/emo-bot.git
```

در غیر این صورت برنامه به صورت خودکار چهره انیمیشنی برداری شبیه Emo-Bot را نمایش می‌دهد.

## اجرا روی رزبری‌پای (Raspberry Pi)
```bash
sudo apt install -y flac portaudio19-dev python3-pyaudio
pip install -r requirements.txt
python3 main.py
```
- روی رزبری (aarch64) ارسال صدا به Google به ابزار `flac` نیاز دارد؛ بدون آن شنیدن حرف شما با خطا متوقف می‌شود.
- در شروع اجرا فهرست دستگاه‌های ورودی صدا چاپ می‌شود و هر کدام چند لحظه تست می‌شود تا آن که واقعاً صدا می‌دهد انتخاب شود. در حین کار هم سطح صدای هر جمله (`[Voice] سطح صدا: ...`) چاپ می‌شود. اگر میکروفون اشتباه انتخاب شد، شماره یا بخشی از نامش را در `MIC_DEVICE` بگذارید:
  ```bash
  MIC_DEVICE=2 python3 main.py
  MIC_DEVICE=USB python3 main.py
  ```
- تست سریع میکروفون: `python3 -m speech_recognition` و برای دیدن کارت صدا: `arecord -l`

## اجرای برنامه
```bash
python main.py
```

## دستورات ربات بله (در زمان اجرای برنامه)
- `/start` — نمایش راهنما
- `/add` — اضافه کردن سوال و جواب سفارشی (ذخیره دائمی در `rozi_custom_qa.db`)
- `/list` — مشاهده سوالات ذخیره‌شده
- `/delete شماره` — حذف یک سوال
- `/cancel` — لغو عملیات جاری
