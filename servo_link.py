"""پل ارتباطی برنامهٔ «رزی» با آردوینو دست‌ها (rozi_servos.ino).

پروتکل آردوینو ساده است: کاراکتر 'T' یعنی حالت صحبت (دست‌ها بالا و متحرک) و
کاراکتر 'B' یعنی حالت استراحت (دست‌ها پایین با تنفس آرام). این ماژول یک ترد
پس‌زمینه دارد که پورت را باز نگه می‌دارد، در صورت قطع شدن دوباره وصل می‌شود و
اگر آردوینو وصل نباشد، برنامه بدون حرکت دست ادامه پیدا می‌کند.
"""

import queue
import threading
import time

from config import SERVO_BAUD, SERVO_PORT

try:  # pyserial اختیاری است؛ بدون آن فقط دست‌ها حرکت نمی‌کنند
    import serial
    from serial.tools import list_ports
except ImportError:  # pragma: no cover
    serial = None
    list_ports = None

# نشانه‌های نام پورت‌های رایج آردوینو (CH340، CP2102، FTDI و بردهای رسمی)
_PORT_HINTS = (
    "arduino",
    "ch340",
    "ch341",
    "cp210",
    "usb-serial",
    "usb serial",
    "usb2.0-ser",
    "wch",
    "ftdi",
    "silicon labs",
)
_STARTUP_DELAY = 1.8  # با باز شدن پورت، آردوینو ری‌ست می‌شود؛ فرصت بوت بدهیم
_RECONNECT_DELAY = 3.0


class HandServos:
    """ارتباط با آردوینو دست‌ها؛ همهٔ متدها از هر تردی قابل صدا زدن هستند."""

    def __init__(self, port: str = "", baud: int = SERVO_BAUD):
        self.port = (port or SERVO_PORT or "auto").strip()
        self.baud = int(baud)
        self._talking = False
        self._closed = False
        self._conn = None
        self._lock = threading.Lock()
        self._commands: "queue.Queue[bool]" = queue.Queue()
        self._thread = None

        if serial is None:
            print("[Servo] کتابخانهٔ pyserial نصب نیست؛ دست‌ها حرکت نمی‌کنند.")
            return

        self._thread = threading.Thread(
            target=self._worker, name="HandServos", daemon=True
        )
        self._thread.start()

    # ------------------------------------------------------------------ #
    # API عمومی
    # ------------------------------------------------------------------ #
    def set_talking(self, talking: bool) -> None:
        """حالت دست‌ها را عوض می‌کند: True صحبت، False استراحت."""
        with self._lock:
            if self._talking == talking:
                return
            self._talking = talking
        if not self._closed:
            self._commands.put(talking)

    def start_talking(self) -> None:
        self.set_talking(True)

    def stop_talking(self) -> None:
        self.set_talking(False)

    def close(self) -> None:
        """پایان کار: دست‌ها به حالت استراحت برگردند و پورت بسته شود."""
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._talking = False

        if self._thread is None:
            return
        self._commands.put_nowait(False)
        self._thread.join(timeout=3.0)
        if self._thread.is_alive():
            self._close_conn()

    # ------------------------------------------------------------------ #
    # ترد پس‌زمینه
    # ------------------------------------------------------------------ #
    def _worker(self) -> None:
        warned = False
        while not self._closed:
            if self._conn is None:
                self._conn = self._connect()
                if self._conn is None:
                    if not warned:
                        print(
                            "[Servo] آردوینو دست‌ها پیدا نشد (یا چند پورت سریال موجود "
                            "است). برنامه بدون حرکت دست ادامه می‌دهد؛ در صورت نیاز نام "
                            "پورت را در متغیر SERVO_PORT بگذارید، مثل COM5."
                        )
                        warned = True
                    self._wait(_RECONNECT_DELAY)
                    continue
                warned = False
                self._drain_commands()
                # بعد از اتصال، وضعیت فعلی را یک‌بار به آردوینو بگو
                self._write("T" if self._state() else "B")

            try:
                talking = self._commands.get(timeout=0.5)
            except queue.Empty:
                continue
            self._write("T" if talking else "B")

        # خروج تمیز: استراحت
        self._write("B", quiet=True)
        self._close_conn()

    def _state(self) -> bool:
        with self._lock:
            return self._talking

    def _drain_commands(self) -> None:
        """دستورهای قدیمی صف را دور می‌ریزیم؛ وضعیت فعلی مهم است."""
        while True:
            try:
                self._commands.get_nowait()
            except queue.Empty:
                return

    def _wait(self, seconds: float) -> None:
        """خواب کوتاه و قابل قطع (تا بستن برنامه معطل نماند)."""
        end = time.monotonic() + seconds
        while not self._closed and time.monotonic() < end:
            time.sleep(0.05)

    # ------------------------------------------------------------------ #
    # سریال
    # ------------------------------------------------------------------ #
    def _candidates(self) -> list:
        if self.port and self.port.lower() not in ("auto", "detect"):
            return [self.port]
        if list_ports is None:
            return []

        # پورت‌های بلوتوث (هدفون، ماوس و ...) هرگز آردوینو نیستند
        ports = [
            info
            for info in list_ports.comports()
            if "bluetooth" not in f"{info.description or ''} {info.hwid or ''}".lower()
        ]
        if not ports:
            return []

        hinted = []
        for info in ports:
            label = f"{info.description or ''} {info.hwid or ''} {info.device or ''}".lower()
            if any(hint in label for hint in _PORT_HINTS):
                hinted.append(info.device)
        if hinted:
            return hinted
        if len(ports) == 1:
            return [ports[0].device]
        return []  # چند پورت ناشناس؛ حدس زدن خطرناک است

    def _connect(self):
        for candidate in self._candidates():
            try:
                conn = serial.Serial(candidate, self.baud, timeout=1, write_timeout=1)
            except Exception:
                continue
            self._wait(_STARTUP_DELAY)
            if self._closed:
                try:
                    conn.close()
                except Exception:
                    pass
                return None
            print(f"[Servo] دست‌ها به {candidate} وصل شد (baud={self.baud}).")
            return conn
        return None

    def _write(self, text: str, quiet: bool = False) -> None:
        if self._conn is None:
            return
        try:
            self._conn.write(text.encode("ascii"))
            self._conn.flush()
        except Exception as exc:
            if not quiet:
                print(f"[Servo] خطا در ارسال فرمان به دست‌ها: {exc}")
            self._close_conn()

    def _close_conn(self) -> None:
        conn, self._conn = self._conn, None
        if conn is None:
            return
        try:
            conn.close()
        except Exception:
            pass


# نمونهٔ مشترک کل برنامه
hands = HandServos()


def start_talking() -> None:
    hands.start_talking()


def stop_talking() -> None:
    hands.stop_talking()


def close() -> None:
    hands.close()
