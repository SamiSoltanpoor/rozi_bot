"""انتخاب میکروفون از داخل خود برنامه.

ترد صدا فهرست دستگاه‌های ورودی را اینجا می‌گذارد و منتظر می‌ماند؛ صفحهٔ چهره
(ترد اصلی pygame) همان فهرست را نشان می‌دهد و انتخاب کاربر را ثبت می‌کند.
"""

import threading
from typing import List, Optional, Tuple


class MicChoice:
    """نگه‌دارندهٔ فهرست میکروفون‌ها و انتخاب کاربر (امن برای چند ترد)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._devices: List[Tuple[int, str]] = []
        self._selected = 0
        self._done = threading.Event()
        self._cancelled = False

    # ------------------------------------------------------------------ #
    # از سمت ترد صدا
    # ------------------------------------------------------------------ #
    def set_devices(self, devices: List[Tuple[int, str]], preselect: Optional[int] = None) -> None:
        with self._lock:
            self._devices = list(devices)
            if preselect is not None:
                for position, (index, _) in enumerate(self._devices):
                    if index == preselect:
                        self._selected = position
                        break

    def wait(self, timeout: Optional[float] = None) -> bool:
        return self._done.wait(timeout)

    def result(self) -> Optional[int]:
        with self._lock:
            if self._cancelled or not self._devices:
                return None
            position = max(0, min(self._selected, len(self._devices) - 1))
            return self._devices[position][0]

    def result_name(self) -> str:
        with self._lock:
            if not self._devices:
                return ""
            position = max(0, min(self._selected, len(self._devices) - 1))
            return self._devices[position][1]

    def cancel(self) -> None:
        with self._lock:
            self._cancelled = True
        self._done.set()

    # ------------------------------------------------------------------ #
    # از سمت رابط کاربری
    # ------------------------------------------------------------------ #
    @property
    def devices(self) -> List[Tuple[int, str]]:
        with self._lock:
            return list(self._devices)

    @property
    def selected(self) -> int:
        with self._lock:
            return self._selected

    @property
    def visible(self) -> bool:
        return not self._done.is_set()

    def move(self, delta: int) -> None:
        with self._lock:
            if not self._devices:
                return
            self._selected = (self._selected + delta) % len(self._devices)

    def select(self, position: int) -> None:
        with self._lock:
            if 0 <= position < len(self._devices):
                self._selected = position

    def confirm(self, position: Optional[int] = None) -> None:
        if position is not None:
            self.select(position)
        with self._lock:
            if not self._devices:
                return
        self._done.set()
