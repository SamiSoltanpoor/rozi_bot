import math
import os
import random
import threading
import time

import pygame
from PIL import Image, ImageSequence

from fa_text import to_display


class SharedState:
    """اشتراک‌گذاری امن وضعیت چهره بین تردها"""

    def __init__(self):
        self._lock = threading.Lock()
        self.emotion = "sleep"   # sleep | idle | listening | thinking | speaking | happy
        self.status_text = ""

    def set(self, emotion: str, status_text: str = ""):
        with self._lock:
            self.emotion = emotion
            self.status_text = status_text

    def get(self):
        with self._lock:
            return self.emotion, self.status_text


def _lerp(a, b, t):
    return a + (b - a) * t


def _lerp_color(c1, c2, t):
    return (
        int(_lerp(c1[0], c2[0], t)),
        int(_lerp(c1[1], c2[1], t)),
        int(_lerp(c1[2], c2[2], t)),
    )


def _ease_out(t):
    return 1 - (1 - t) * (1 - t)


# فونت‌هایی که فرم‌های نمایشی فارسی/عربی دارند (ویندوز و رزبری‌پای)
_FONT_CANDIDATES = {
    False: (
        "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/tahoma.ttf",
        "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Regular.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabicUI-Regular.ttf",
        "/usr/share/fonts/truetype/vazirmatn/Vazirmatn-Regular.ttf",
    ),
    True: (
        "C:/Windows/Fonts/segoeuib.ttf",
        "C:/Windows/Fonts/tahomabd.ttf",
        "C:/Windows/Fonts/arialbd.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabic-Bold.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansArabicUI-Bold.ttf",
        "/usr/share/fonts/truetype/vazirmatn/Vazirmatn-Bold.ttf",
    ),
}
_RESOLVED_FONTS = {}


def _resolve_font(bold: bool) -> str:
    """مسیر یک فونت با پشتیبانی فارسی را پیدا می‌کند (خروجی خالی = فونت پیش‌فرض)."""
    key = bool(bold)
    if key in _RESOLVED_FONTS:
        return _RESOLVED_FONTS[key]
    path = ""
    for candidate in _FONT_CANDIDATES[key]:
        if os.path.isfile(candidate):
            path = candidate
            break
    if not path:
        path = (
            pygame.font.match_font(
                "tahoma,segoeui,dejavusans,notosansarabic,liberationsans", bold=key
            )
            or ""
        )
    _RESOLVED_FONTS[key] = path
    return path


class EmoBotFace:
    WIDTH, HEIGHT = 880, 520  # فقط مرجع نسبت‌ها؛ چیدمان با اندازهٔ واقعی صفحه تنظیم می‌شود
    MAX_PIXELS = 2560 * 1440  # سقف رزولوشن رندر داخلی برای صفحه‌های بزرگ‌تر

    PALETTE = {
        "sleep": (58, 118, 158),
        "idle": (0, 216, 255),
        "listening": (54, 255, 186),
        "thinking": (168, 136, 255),
        "speaking": (0, 232, 246),
        "happy": (255, 206, 84),
    }
    ACCENT = {
        "sleep": (26, 62, 88),
        "idle": (0, 96, 128),
        "listening": (18, 110, 84),
        "thinking": (78, 58, 132),
        "speaking": (0, 104, 118),
        "happy": (128, 92, 22),
    }

    def __init__(self, shared_state: SharedState, stop_event: threading.Event,
                 assets_dir: str = "emo-bot", fullscreen: bool = True,
                 mic_picker=None):
        self.state = shared_state
        self.stop_event = stop_event
        self.picker = mic_picker
        self._fonts = {}
        self._text_cache = {}
        self._overlay = None
        self._cursor_visible = None
        self._picker_scroll = 0
        self._clock_text = ""
        # پرسش تأیید خروج (دو بار کلیک روی صفحه یا Enter)
        self._exit_prompt = False
        self._exit_selected = 1  # ۰ = بله، ۱ = خیر
        self._last_click_pos = None
        self._last_click_time = 0.0

        # ذرات پس‌زمینه (مختصات نسبی تا با تغییر رزولوشن هم درست باشند)
        rng = random.Random(2024)
        self._particles = [
            (
                rng.uniform(0.03, 0.97),
                rng.uniform(0.08, 0.94),
                rng.uniform(0.8, 2.4),
                rng.uniform(0.35, 1.15),
                rng.uniform(0, math.tau),
            )
            for _ in range(34)
        ]
        self.width, self.height = self.WIDTH, self.HEIGHT
        self.fullscreen = fullscreen
        self._window_size = None  # اندازهٔ پنجره در حالت غیر فول‌اسکرین
        self.scale = 1.0
        self.screen = None
        self._canvas = None
        self._layer = None
        self._target = (self.width, self.height)
        self._offset = (0, 0)
        self.gif_frames = self._load_emobot_gifs(assets_dir)

        self._color = list(self.PALETTE["sleep"])

        # پارامترهای انیمیشن
        self._blink = 0.0            # ۰ باز، ۱ بسته
        self._blink_timer = random.uniform(1.5, 4.0)
        self._eye_h = [1.0, 1.0]     # ارتفاع نرم هر چشم
        self._gaze = [0.0, 0.0]
        self._target_gaze = [0.0, 0.0]
        self._gaze_timer = 2.0
        self._breath = 0.0
        self._pulse = 0.0
        self._happy_bounce = 0.0
        self._thinking_spin = 0.0
        self._frame_index = 0

        self._bg = None
        self._vignette = None
        self._glow_mask = None
        self._shade_cache = {}
        self._glow_scaled = {}
        self._glow_tinted = {}

    def _eye_shade(self, width, height, radius):
        """سایه‌زنی شیشه‌ای چشم (مستقل از رنگ) با کش تا رندر سبک بماند."""
        key = (width, height, radius)
        cached = self._shade_cache.get(key)
        if cached is not None:
            return cached

        shape_mask = pygame.Surface((width, height), pygame.SRCALPHA)
        pygame.draw.rect(shape_mask, (255, 255, 255, 255), shape_mask.get_rect(), border_radius=radius)

        shade = pygame.Surface((width, height), pygame.SRCALPHA)
        top_rgba = (255, 255, 255, 46)
        bottom_rgba = (0, 26, 44, 62)
        for y in range(height):
            t = (y / max(1, height - 1)) ** 1.25
            line_color = tuple(int(_lerp(top_rgba[i], bottom_rgba[i], t)) for i in range(4))
            pygame.draw.line(shade, line_color, (0, y), (width, y))
        rim = pygame.Surface((max(3, width - int(width * 0.10)), max(3, int(height * 0.07))), pygame.SRCALPHA)
        pygame.draw.ellipse(rim, (255, 255, 255, 32), rim.get_rect())
        shade.blit(rim, (int(width * 0.05), int(height * 0.05)))

        # ماسک کردن در پایان تا هیچ بخشی بیرون از شکل چشم نماند
        shade.blit(shape_mask, (0, 0), special_flags=pygame.BLEND_RGBA_MULT)

        self._shade_cache[key] = shade
        return shade

    def _stroke_arc(self, layer, center, rx, ry, start, end, width, color, steps=44):
        """کمان با ضخامت یکنواخت و سرهای گرد (جهت دقیقاً قابل کنترل است)."""
        radius = max(2, int(width // 2))
        for i in range(steps + 1):
            angle = start + (end - start) * i / steps
            x = center[0] + rx * math.cos(angle)
            y = center[1] - ry * math.sin(angle)
            pygame.draw.circle(layer, color, (int(x), int(y)), radius)

    # ------------------------------------------------------------------ #
    # بارگذاری دارایی‌های اختیاری
    # ------------------------------------------------------------------ #
    def _load_emobot_gifs(self, assets_dir: str):
        loaded = {}
        mapping = {
            "sleep": ["sleep.gif", "sleepy.gif"],
            "idle": ["neutral.gif", "normal.gif", "idle.gif"],
            "happy": ["happy.gif", "joy.gif"],
            "listening": ["curious.gif", "listening.gif", "surprised.gif"],
            "thinking": ["thinking.gif", "blink.gif"],
            "speaking": ["talking.gif", "happy.gif"],
        }
        if not os.path.isdir(assets_dir):
            return loaded

        found_files = {}
        for root, _, files in os.walk(assets_dir):
            for f in files:
                if f.lower().endswith(".gif"):
                    found_files[f.lower()] = os.path.join(root, f)

        for emotion, candidates in mapping.items():
            for fname in candidates:
                if fname in found_files:
                    try:
                        img = Image.open(found_files[fname])
                        frames = []
                        for frame in ImageSequence.Iterator(img):
                            rgba = frame.convert("RGBA").resize((self.width, self.height))
                            frames.append(pygame.image.fromstring(rgba.tobytes(), rgba.size, "RGBA"))
                        if frames:
                            loaded[emotion] = frames
                            break
                    except Exception:
                        pass
        return loaded

    # ------------------------------------------------------------------ #
    # ساخت لایه‌های ثابت
    # ------------------------------------------------------------------ #
    def _build_background(self, layer_w, layer_h):
        bg = pygame.Surface((layer_w, layer_h))
        top, bottom = (13, 21, 38), (4, 6, 12)

        for y in range(layer_h):
            t = y / max(1, layer_h - 1)
            pygame.draw.line(bg, _lerp_color(top, bottom, t ** 0.85), (0, y), (layer_w, y))

        # هاله ملایم از بالای صفحه
        halo = pygame.Surface((layer_w, layer_h), pygame.SRCALPHA)
        for i in range(26, 0, -1):
            alpha = int(2.4 * (26 - i) / 26)
            radius = int(layer_w * 0.42 * i / 26)
            pygame.draw.circle(halo, (40, 90, 150, alpha), (layer_w // 2, int(layer_h * 0.18)), radius)
        bg.blit(halo, (0, 0))

        # وینیت گوشه‌ها
        self._vignette = pygame.Surface((layer_w, layer_h), pygame.SRCALPHA)
        steps = 34
        for i in range(steps):
            alpha = int(6 + 3.2 * i)
            inset = int((layer_w * 0.06) * (i / steps))
            rect = pygame.Rect(
                inset, inset, layer_w - inset * 2, layer_h - inset * 2
            )
            pygame.draw.rect(
                self._vignette,
                (0, 0, 0, max(0, alpha - 6)),
                rect.inflate(i * 26, i * 16),
                border_radius=40,
                width=max(2, int(layer_w * 0.02)),
            )
        bg.blit(self._vignette, (0, 0))

        self._bg = bg

        # ماسک هاله سفید برای درخشش رنگی
        size = int(layer_w * 0.55)
        mask = pygame.Surface((size, size), pygame.SRCALPHA)
        steps = 64
        for i in range(steps, 0, -1):
            # هرچه دایره کوچک‌تر، شفافیت بیشتر؛ از بیرون به داخل تا مرکز نرم شود
            alpha = int(70 * (1 - (i - 1) / steps) ** 2.2)
            radius = int(size * 0.5 * i / steps)
            pygame.draw.circle(mask, (255, 255, 255, alpha), (size // 2, size // 2), radius)
        self._glow_mask = mask

    def _blit_glow(self, layer, cx, cy, scale, color, strength=1.0):
        """هالهٔ نوری نرم؛ نسخه‌های آماده در کش نگه داشته می‌شوند تا رندر سریع بماند."""
        mask = self._glow_mask
        strength = max(0.0, min(strength, 1.0))
        scale = round(scale * 20) / 20  # گام‌های ریز برای بازاستفاده از کش
        w = max(1, int(mask.get_width() * scale))
        h = max(1, int(mask.get_height() * scale))

        base_key = (w, h)
        base = self._glow_scaled.get(base_key)
        if base is None:
            if len(self._glow_scaled) > 24:
                self._glow_scaled.clear()
                self._glow_tinted.clear()
            base = pygame.transform.smoothscale(mask, (w, h))
            self._glow_scaled[base_key] = base

        tint = tuple(min(255, int(c * strength) // 8 * 8) for c in color)
        alpha = int(255 * strength) // 12 * 12
        tint_key = (base_key, tint, alpha)
        glow = self._glow_tinted.get(tint_key)
        if glow is None:
            if len(self._glow_tinted) > 160:
                self._glow_tinted.clear()
            glow = base.copy()
            glow.fill((*tint, 255), special_flags=pygame.BLEND_RGBA_MULT)
            glow.fill((255, 255, 255, alpha), special_flags=pygame.BLEND_RGBA_MULT)
            self._glow_tinted[tint_key] = glow

        layer.blit(glow, (cx - w // 2, cy - h // 2))

    # ------------------------------------------------------------------ #
    # حلقه اصلی
    # ------------------------------------------------------------------ #
    def _init_display(self):
        """پنجره را با اندازهٔ واقعی صفحه می‌سازد تا در هر نمایشگری تمام‌صفحه پر شود."""
        if self.fullscreen:
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            pygame.mouse.set_visible(self.picker is not None and self.picker.visible)
        else:
            size = self._window_size or (self.width, self.height)
            self.screen = pygame.display.set_mode(size, pygame.RESIZABLE)
            self._window_size = self.screen.get_size()
            pygame.mouse.set_visible(True)

        screen_w, screen_h = self.screen.get_size()
        screen_w, screen_h = max(320, screen_w), max(240, screen_h)

        # فقط برای نمایشگرهای بزرگ‌تر از سقف، ابعاد رندر را کاهش می‌دهیم
        budget = (self.MAX_PIXELS / float(screen_w * screen_h)) ** 0.5
        shrink = min(1.0, budget)
        layer_w = max(320, int(screen_w * shrink))
        layer_h = max(240, int(screen_h * shrink))

        # واحد اندازه‌ها نسبت به صفحه: روی هر نسبت تصویری چهره متناسب می‌ماند.
        # در صفحه‌های عمودی/باریک اجازه می‌دهیم کمی بزرگ‌تر شود تا فضا خالی نماند.
        height_fit = layer_h / self.height
        width_fit = layer_w / self.width
        self.scale = max(0.7, min(height_fit, width_fit * 1.8))
        self._layer = pygame.Surface((layer_w, layer_h))
        self._overlay = pygame.Surface((layer_w, layer_h), pygame.SRCALPHA)
        self._cursor_visible = None

        self._target = (screen_w, screen_h)
        self._offset = (0, 0)
        if (layer_w, layer_h) == (screen_w, screen_h):
            self._canvas = None  # بدون واسطه؛ تصویر مستقیم و شارپ روی صفحه
        else:
            self._canvas = pygame.Surface((screen_w, screen_h))

        self._build_background(layer_w, layer_h)
        self._glow_scaled.clear()
        self._glow_tinted.clear()
        self._shade_cache.clear()
        self._text_cache.clear()

    def run(self):
        pygame.init()
        if not pygame.mixer.get_init():
            pygame.mixer.init()

        pygame.display.set_caption("Rozi")
        self._init_display()
        clock = pygame.time.Clock()

        while not self.stop_event.is_set():
            dt = min(clock.tick(60) / 1000.0, 0.05)

            events = pygame.event.get()
            picker_visible = self.picker is not None and self.picker.visible
            self._sync_cursor(picker_visible or self._exit_prompt)

            for event in events:
                if event.type == pygame.QUIT:
                    self.stop_event.set()
                elif event.type == pygame.VIDEORESIZE and not self.fullscreen:
                    self._window_size = (max(320, event.w), max(240, event.h))
                    self._init_display()
                elif event.type == pygame.KEYDOWN:
                    if self._exit_prompt:
                        self._handle_exit_key(event)
                    elif event.key == pygame.K_ESCAPE:
                        self.stop_event.set()
                    elif event.key == pygame.K_F11:
                        self.fullscreen = not self.fullscreen
                        self._init_display()
                    elif (
                        event.key in (pygame.K_RETURN, pygame.K_KP_ENTER)
                        and not picker_visible
                    ):
                        # Enter روی صفحهٔ ربات: پرسش خروج
                        self._open_exit_prompt()
                elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                    if self._exit_prompt:
                        self._handle_exit_click(event.pos)
                    elif not picker_visible:
                        self._register_click(event.pos)
            if picker_visible:
                self._handle_picker_events(events)

            emotion, _ = self.state.get()
            self._animate(emotion, dt)

            target = self.PALETTE.get(emotion, self.PALETTE["idle"])
            self._color = [_lerp(self._color[i], target[i], min(1.0, dt * 5.0)) for i in range(3)]
            color = tuple(int(c) for c in self._color)

            layer = self._layer
            layer.blit(self._bg, (0, 0))

            if emotion in self.gif_frames:
                frames = self.gif_frames[emotion]
                frame = frames[(self._frame_index // 4) % len(frames)]
                layer.blit(pygame.transform.smoothscale(frame, layer.get_size()), (0, 0))
            else:
                self._draw_scene(layer, emotion, color)

            if picker_visible:
                self._draw_picker(layer)
            else:
                self._draw_hud(layer, emotion, color)

            if self._exit_prompt:
                self._draw_exit_prompt(layer, color)

            if self._canvas is None:
                # اندازهٔ لایه دقیقاً اندازهٔ صفحه است: بدون نوار سیاه و بدون افت کیفیت
                self.screen.blit(layer, (0, 0))
            else:
                pygame.transform.smoothscale(layer, self._target, self._canvas)
                self.screen.blit(self._canvas, self._offset)
            pygame.display.flip()
            self._frame_index += 1

        pygame.quit()

    # ------------------------------------------------------------------ #
    # انیمیشن‌ها
    # ------------------------------------------------------------------ #
    def _animate(self, emotion, dt):
        self._breath += dt * 1.6
        self._pulse += dt * 2.2
        self._thinking_spin += dt * 2.6
        self._happy_bounce += dt * 3.0

        # پلک زدن در حالت‌های بیدار
        blinking_allowed = emotion not in ("sleep", "happy")
        if blinking_allowed:
            self._blink_timer -= dt
            if self._blink_timer <= 0:
                self._blink = min(1.0, self._blink + dt * 9.0)
                if self._blink >= 1.0:
                    self._blink_timer = random.uniform(2.4, 6.0)
                    self._blink = 0.0
        else:
            self._blink = 0.0

        # حرکت آرام نگاه
        self._gaze_timer -= dt
        if self._gaze_timer <= 0:
            if emotion == "thinking":
                self._target_gaze = [random.choice([-26, 26]), -20]
            elif emotion in ("idle", "sleep"):
                self._target_gaze = [random.uniform(-20, 20), random.uniform(-9, 12)]
            else:
                self._target_gaze = [0.0, 0.0]
            self._gaze_timer = random.uniform(1.6, 3.4)

        follow = min(1.0, dt * 3.2)
        self._gaze[0] = _lerp(self._gaze[0], self._target_gaze[0], follow)
        self._gaze[1] = _lerp(self._gaze[1], self._target_gaze[1], follow)

        # ارتفاع نرم چشم‌ها
        for i in range(2):
            goal = 1.0 - self._blink if blinking_allowed else 1.0
            self._eye_h[i] = _lerp(self._eye_h[i], goal, min(1.0, dt * 16.0))

    # ------------------------------------------------------------------ #
    # ترسیم صحنه
    # ------------------------------------------------------------------ #
    def _draw_scene(self, layer, emotion, color):
        s = self.scale
        w, h = layer.get_size()
        cx, cy = w // 2, int(h * 0.44)
        spacing = int(168 * s)
        eye_w, eye_h = int(138 * s), int(152 * s)
        gx, gy = self._gaze[0] * s, self._gaze[1] * s

        breathing = math.sin(self._breath) * 3.0 * s
        pulse = (math.sin(self._pulse) + 1) * 0.5

        self._draw_particles(layer, color, s)

        glow_strength = 0.5 + 0.5 * pulse
        if emotion == "sleep":
            glow_strength *= 0.4

        # نقاط فکر کردن
        if emotion == "thinking":
            base_y = cy + int(150 * s)
            for i in range(3):
                phase = self._pulse * 2.6 + i * 0.5
                px = cx + (i - 1) * int(34 * s)
                py = base_y + math.sin(phase) * 7 * s
                dot_r = int((6 + 2.0 * math.sin(phase)) * s)
                halo_r = int(dot_r * 2.2)
                halo = pygame.Surface((halo_r * 2, halo_r * 2), pygame.SRCALPHA)
                for step in range(6, 0, -1):
                    pygame.draw.circle(
                        halo, (*color, int(10 + 4 * (6 - step))),
                        (halo_r, halo_r), int(halo_r * step / 6)
                    )
                layer.blit(halo, (int(px) - halo_r, int(py) - halo_r))
                pygame.draw.circle(layer, color, (int(px), int(py)), max(2, dot_r))


        left = (int(cx - spacing + gx), int(cy + gy + breathing))
        right = (int(cx + spacing + gx), int(cy + gy + breathing))

        if emotion == "sleep":
            self._draw_sleep_eyes(layer, left, right, eye_w, color)
        elif emotion == "happy":
            self._draw_happy_eyes(layer, left, right, eye_w, color)
        else:
            self._draw_eyes(layer, left, right, eye_w, eye_h, color, emotion, pulse)

        if emotion == "speaking":
            self._draw_mouth(layer, cx, cy + int(125 * s) + int(breathing), color)
        elif emotion == "happy":
            # لبخند: کمان رو به پایین (∪)
            self._stroke_arc(
                layer,
                (cx, cy + int(104 * s) + int(math.sin(self._happy_bounce) * 3 * s)),
                52 * s, 26 * s,
                1.18 * math.pi, 1.82 * math.pi,
                max(5, int(8 * s)), color, steps=110
            )

    def _draw_eyes(self, layer, left, right, eye_w, eye_h, color, emotion, pulse):
        s = self.scale
        radius = int(eye_w * 0.46)

        for index, (ex, ey) in enumerate((left, right)):
            openness = self._eye_h[index]
            if emotion == "listening":
                openness *= 1.0 + 0.05 * math.sin(self._pulse * 2.0)

            height = max(int(eye_h * 0.08), int(eye_h * openness))
            if emotion == "thinking":
                height = int(height * (1.0 - 0.12 * (0.5 + 0.5 * math.sin(self._pulse))))
            # گرد کردن ارتفاع برای بازاستفاده از کش تصویرهای چشم
            height = max(6, (height // 4) * 4)

            rect = pygame.Rect(ex - eye_w // 2, ey - height // 2, eye_w, height)

            # هاله پشت چشم
            self._blit_glow(layer, ex, ey, 0.52, color, 0.62)

            # بدنه چشم با سایه‌زنی نرم درون همان شکل گرد
            body_w, body_hgt = rect.width, max(2, rect.height)

            body = pygame.Surface((body_w, body_hgt), pygame.SRCALPHA)
            pygame.draw.rect(body, (*color, 255), body.get_rect(), border_radius=radius)
            body.blit(self._eye_shade(body_w, body_hgt, radius), (0, 0))
            layer.blit(body, rect.topleft)

            # درخشش کوچک داخل چشم
            if height > int(eye_h * 0.45):
                shine_r = max(2, int(eye_w * 0.085))
                pygame.draw.circle(
                    layer, (240, 255, 255),
                    (ex - int(eye_w * 0.17), ey - height // 3), shine_r
                )

    def _draw_sleep_eyes(self, layer, left, right, eye_w, color):
        s = self.scale
        for ex, ey in (left, right):
            self._blit_glow(layer, ex, ey, 0.32, color, 0.35)
            rect = pygame.Rect(ex - eye_w // 2, ey - int(6 * s), eye_w, max(3, int(13 * s)))
            pygame.draw.rect(layer, color, rect, border_radius=int(8 * s))

    def _draw_happy_eyes(self, layer, left, right, eye_w, color):
        s = self.scale
        bump = math.sin(self._happy_bounce) * 4 * s
        for ex, ey in (left, right):
            self._blit_glow(layer, ex, ey, 0.34, color, 0.16)
            # چشم خندان: کمان رو به بالا (∩)
            self._stroke_arc(
                layer, (ex, ey + bump),
                eye_w * 0.40, eye_w * 0.26,
                0.18 * math.pi, 0.82 * math.pi,
                max(6, int(11 * s)), color, steps=150
            )

    def _draw_mouth(self, layer, cx, cy, color):
        s = self.scale
        bars = 9
        gap = int(19 * s)
        total = bars * gap
        start = cx - total // 2

        for i in range(bars):
            phase = self._pulse * 3.4 + i * 0.62
            amp = abs(math.sin(phase))
            bh = int((9 + amp * 34) * s)
            width = max(3, int(9 * s))
            rect = pygame.Rect(start + i * gap, cy - bh // 2, width, bh)
            fade = 1.0 - abs(i - bars // 2) / (bars * 0.85)
            shade = _lerp_color(color, (255, 255, 255), 0.25 * fade)
            pygame.draw.rect(layer, shade, rect, border_radius=width // 2)

    # ------------------------------------------------------------------ #
    # متن فارسی
    # ------------------------------------------------------------------ #
    def _font(self, size, bold=False):
        key = (int(size), bool(bold))
        font = self._fonts.get(key)
        if font is None:
            path = _resolve_font(bold)
            try:
                font = pygame.font.Font(path or None, int(size))
            except Exception:
                font = pygame.font.Font(None, int(size))
            self._fonts[key] = font
        return font

    def _text_surface(self, text, size, color, bold=False, rtl=True):
        """رندر متن با کش؛ متن فارسی قبل از رندر متصل و راست‌به‌چپ می‌شود."""
        content = to_display(text) if rtl else str(text or "")
        key = (content, int(size), bool(bold), tuple(color))
        surface = self._text_cache.get(key)
        if surface is None:
            surface = self._font(size, bold).render(content, True, tuple(color))
            if len(self._text_cache) > 500:
                self._text_cache.clear()
            self._text_cache[key] = surface
        return surface

    def _blit_text(self, layer, text, size, color, topleft=None, center=None,
                   bold=False, rtl=True):
        surface = self._text_surface(text, size, color, bold=bold, rtl=rtl)
        rect = surface.get_rect()
        if center is not None:
            rect.center = center
        else:
            rect.topleft = topleft or (0, 0)
        layer.blit(surface, rect)
        return rect

    def _fit_text(self, text, size, max_width, bold=False, rtl=True):
        """متن بلند (مثل نام دستگاه) را با «…» کوتاه می‌کند تا در ردیف جا شود."""
        text = str(text or "")
        font = self._font(size, bold)
        measure = (lambda value: font.size(to_display(value) if rtl else value)[0])
        if measure(text) <= max_width:
            return text
        trimmed = text
        while trimmed and measure(trimmed + "…") > max_width:
            trimmed = trimmed[:-1]
        return (trimmed + "…") if trimmed else ""

    # ------------------------------------------------------------------ #
    # پس‌زمینهٔ متحرک
    # ------------------------------------------------------------------ #
    def _draw_particles(self, layer, color, s):
        w, h = layer.get_size()
        for nx, ny, radius, speed, phase in self._particles:
            drift = math.sin(self._breath * 0.35 * speed + phase)
            px = nx * w + drift * 12 * s
            py = ny * h + math.cos(self._breath * 0.22 * speed + phase) * 16 * s
            if not (0 <= px <= w and 0 <= py <= h):
                continue
            shade = _lerp_color((10, 16, 28), color, 0.16 + 0.12 * (0.5 + 0.5 * drift))
            pygame.draw.circle(layer, shade, (int(px), int(py)), max(1, int(radius * s)))

    # ------------------------------------------------------------------ #
    # HUD
    # ------------------------------------------------------------------ #
    _STATUS_FA = {
        "sleep": ("در حالت خواب", "برای بیدار شدن بگویید «سلام رزی»"),
        "idle": ("آماده", "سؤال‌تان را بپرسید"),
        "listening": ("در حال گوش دادن", "حرف بزنید؛ رزی می‌شنود"),
        "thinking": ("در حال فکر کردن", "لطفاً کمی صبر کنید"),
        "speaking": ("در حال صحبت", "رزی پاسخ می‌دهد"),
        "happy": ("سلام!", "خوش آمدید"),
    }

    def _draw_hud(self, layer, emotion, color):
        s = self.scale
        w, h = layer.get_size()
        accent = tuple(max(0, min(255, int(c))) for c in color)
        frame = _lerp_color((7, 11, 20), accent, 0.40)
        muted = _lerp_color((11, 17, 27), accent, 0.60)

        # کادر گوشه‌ها
        inset, segment, thickness = int(26 * s), int(44 * s), max(2, int(2 * s))
        for x_dir, y_dir, px, py in (
            (1, 1, inset, inset),
            (-1, 1, w - inset, inset),
            (1, -1, inset, h - inset),
            (-1, -1, w - inset, h - inset),
        ):
            pygame.draw.line(layer, frame, (px, py), (px + x_dir * segment, py), thickness)
            pygame.draw.line(layer, frame, (px, py), (px, py + y_dir * segment), thickness)

        # برند برنامه
        brand = self._text_surface("ROZI", int(23 * s), accent, bold=True, rtl=False)
        layer.blit(brand, (int(46 * s), int(44 * s)))
        pygame.draw.circle(
            layer,
            accent,
            (int(46 * s) + brand.get_width() + int(11 * s), int(44 * s) + int(10 * s)),
            max(2, int(4 * s)),
        )
        self._blit_text(
            layer,
            "دستیار مالی هوشمند",
            int(13 * s),
            muted,
            topleft=(int(46 * s), int(44 * s) + brand.get_height() + int(3 * s)),
        )

        # ساعت
        now_text = time.strftime("%H:%M")
        self._clock_text = now_text
        clock = self._text_surface(now_text, int(20 * s), muted, rtl=False)
        layer.blit(clock, clock.get_rect(topright=(w - int(46 * s), int(46 * s))))

        # نوار وضعیت
        label, hint = self._STATUS_FA.get(emotion, self._STATUS_FA["idle"])
        pill_w = int(min(w * 0.76, 640 * s))
        pill_h = int(76 * s)
        pill = pygame.Rect(0, 0, pill_w, pill_h)
        pill.center = (w // 2, h - int(62 * s))

        panel = pygame.Surface(pill.size, pygame.SRCALPHA)
        pygame.draw.rect(panel, (6, 12, 22, 198), panel.get_rect(), border_radius=pill_h // 2)
        pygame.draw.rect(
            panel, (*accent, 110), panel.get_rect(),
            width=max(1, int(2 * s)), border_radius=pill_h // 2,
        )
        layer.blit(panel, pill.topleft)

        # چراغ وضعیت با هالهٔ تپنده
        beat = 0.5 + 0.5 * math.sin(self._pulse * 2.4)
        dot = (pill.left + int(30 * s), pill.centery - int(8 * s))
        pygame.draw.circle(layer, _lerp_color(accent, (255, 255, 255), 0.7 * beat),
                           dot, max(3, int(6 * s)))
        pygame.draw.circle(layer, _lerp_color((6, 12, 22), accent, 0.45),
                           dot, max(5, int(11 * s)), max(1, int(1 * s)))

        self._blit_text(
            layer, label, int(20 * s), (236, 246, 255),
            center=(pill.centerx, pill.top + int(25 * s)), bold=True,
        )
        if hint:
            self._blit_text(
                layer,
                self._fit_text(hint, int(13 * s), pill_w - int(120 * s)),
                int(13 * s), muted, center=(pill.centerx, pill.top + int(50 * s)),
            )

    # ------------------------------------------------------------------ #
    # انتخاب میکروفون از روی صفحه
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    # پرسش تأیید خروج
    # ------------------------------------------------------------------ #
    def _open_exit_prompt(self):
        """پرسش «آیا می‌خواهید خارج شوید؟» را باز می‌کند."""
        self._exit_prompt = True
        self._exit_selected = 1  # پیش‌فرض روی «خیر» تا خروج ناخواسته نشود
        self._last_click_pos = None
        self._last_click_time = 0.0

    def _close_exit_prompt(self):
        self._exit_prompt = False
        self._last_click_pos = None
        self._last_click_time = 0.0

    def _register_click(self, pos):
        """دو کلیک پشت‌سرهم و نزدیک به هم روی صفحه، پرسش خروج را باز می‌کند."""
        now = time.monotonic()
        last = self._last_click_pos
        if (
            last is not None
            and now - self._last_click_time <= 0.6
            and abs(pos[0] - last[0]) <= 40
            and abs(pos[1] - last[1]) <= 40
        ):
            self._open_exit_prompt()
        else:
            self._last_click_pos = pos
            self._last_click_time = now

    def _handle_exit_key(self, event):
        """کلیدها وقتی پرسش خروج باز است: Enter = انتخاب، Esc = خیر."""
        if event.key in (pygame.K_RETURN, pygame.K_KP_ENTER):
            if self._exit_selected == 0:
                self.stop_event.set()
            else:
                self._close_exit_prompt()
        elif event.key in (pygame.K_ESCAPE, pygame.K_n, pygame.K_BACKSPACE):
            self._close_exit_prompt()
        elif event.key == pygame.K_y:
            self.stop_event.set()
        elif event.key == pygame.K_RIGHT:
            self._exit_selected = 0
        elif event.key == pygame.K_LEFT:
            self._exit_selected = 1

    def _handle_exit_click(self, pos):
        """کلیک روی «بله» برنامه را می‌بندد، «خیر» پرسش را می‌بندد."""
        x, y = self._layer_pos(pos)
        _, yes, no = self._exit_layout()
        if yes.collidepoint(x, y):
            self.stop_event.set()
        elif no.collidepoint(x, y):
            self._close_exit_prompt()

    def _exit_layout(self):
        """هندسهٔ پنل و دو دکمه؛ هم برای رسم و هم برای تشخیص کلیک."""
        s = self.scale
        w, h = self._layer.get_size()
        panel_w = int(min(w * 0.52, 560 * s))
        panel_h = int(250 * s)
        panel = pygame.Rect(0, 0, panel_w, panel_h)
        panel.center = (w // 2, h // 2)

        side = int(30 * s)
        gap = int(20 * s)
        btn_h = int(56 * s)
        btn_w = (panel_w - side * 2 - gap) // 2
        top = panel.bottom - int(38 * s) - btn_h
        # چیدمان راست‌به‌چپ: «بله» سمت راست، «خیر» سمت چپ
        yes = pygame.Rect(panel.right - side - btn_w, top, btn_w, btn_h)
        no = pygame.Rect(panel.left + side, top, btn_w, btn_h)
        return panel, yes, no

    def _draw_exit_prompt(self, layer, color):
        s = self.scale
        accent = tuple(max(0, min(255, int(c))) for c in color)
        panel, yes, no = self._exit_layout()

        try:
            mouse = self._layer_pos(pygame.mouse.get_pos())
        except Exception:
            mouse = (-1, -1)
        if yes.collidepoint(mouse):
            self._exit_selected = 0
        elif no.collidepoint(mouse):
            self._exit_selected = 1

        backdrop = self._overlay
        backdrop.fill((0, 0, 0, 0))
        backdrop.fill((2, 5, 11, 205))
        layer.blit(backdrop, (0, 0))

        panel_surface = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(panel_surface, (9, 16, 29, 248), panel_surface.get_rect(),
                         border_radius=int(22 * s))
        pygame.draw.rect(
            panel_surface,
            (*accent, 170),
            pygame.Rect(int(20 * s), int(2 * s), panel.width - int(40 * s),
                        max(2, int(3 * s))),
            border_radius=2,
        )
        pygame.draw.rect(panel_surface, (*accent, 80), panel_surface.get_rect(),
                         width=max(1, int(2 * s)), border_radius=int(22 * s))
        layer.blit(panel_surface, panel.topleft)

        self._blit_text(layer, "آیا می‌خواهید خارج شوید؟", int(22 * s), (238, 249, 255),
                        center=(panel.centerx, panel.top + int(52 * s)), bold=True)
        self._blit_text(layer, "برای خروج، بله را انتخاب کنید", int(12 * s),
                        (120, 148, 172),
                        center=(panel.centerx, panel.top + int(88 * s)))

        for index, rect, label in ((0, yes, "بله"), (1, no, "خیر")):
            selected = index == self._exit_selected
            button = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(button, (*accent, 210 if selected else 26),
                             button.get_rect(), border_radius=int(14 * s))
            pygame.draw.rect(button, (*accent, 190 if selected else 60),
                             button.get_rect(), width=max(1, int(2 * s)),
                             border_radius=int(14 * s))
            layer.blit(button, rect.topleft)
            self._blit_text(
                layer, label, int(18 * s),
                (4, 12, 20) if selected else (228, 242, 252),
                center=rect.center, bold=True,
            )

    def _sync_cursor(self, visible):
        if self._cursor_visible != visible:
            try:
                pygame.mouse.set_visible(visible)
            except Exception:
                pass
            self._cursor_visible = visible

    def _picker_layout(self):
        """هندسهٔ پنل و ردیف‌ها؛ هم برای رسم و هم برای تشخیص کلیک استفاده می‌شود."""
        s = self.scale
        w, h = self._layer.get_size()
        devices = self.picker.devices if self.picker is not None else []
        total = len(devices)
        visible_rows = max(1, min(total if total else 1, 6))
        row_h = int(52 * s)
        head, foot = int(92 * s), int(50 * s)
        panel_w = int(min(w * 0.52, 540 * s))
        panel = pygame.Rect(0, 0, panel_w, head + visible_rows * row_h + foot)
        panel.center = (w // 2, h // 2)

        if total > visible_rows and self.picker is not None:
            selected = self.picker.selected
            if selected < self._picker_scroll:
                self._picker_scroll = selected
            elif selected >= self._picker_scroll + visible_rows:
                self._picker_scroll = selected - visible_rows + 1
        else:
            self._picker_scroll = 0

        rows = []
        for slot in range(visible_rows):
            position = self._picker_scroll + slot
            if position >= total:
                break
            rect = pygame.Rect(
                panel.left + int(16 * s),
                panel.top + head + slot * row_h,
                panel_w - int(32 * s),
                row_h - int(8 * s),
            )
            rows.append((position, rect))
        return panel, rows

    def _layer_pos(self, pos):
        target_w, target_h = self._target
        layer_w, layer_h = self._layer.get_size()
        return (
            (pos[0] - self._offset[0]) * layer_w / max(1, target_w),
            (pos[1] - self._offset[1]) * layer_h / max(1, target_h),
        )

    def _picker_row_at(self, pos):
        if self.picker is None:
            return None
        _, rows = self._picker_layout()
        x, y = self._layer_pos(pos)
        for position, rect in rows:
            if rect.collidepoint(x, y):
                return position
        return None

    def _handle_picker_events(self, events):
        picker = self.picker
        if picker is None or not picker.visible:
            return
        devices = picker.devices
        for event in events:
            if event.type == pygame.KEYDOWN:
                if event.key in (pygame.K_UP, pygame.K_w):
                    picker.move(-1)
                elif event.key in (pygame.K_DOWN, pygame.K_s):
                    picker.move(1)
                elif event.key in (pygame.K_RETURN, pygame.K_KP_ENTER, pygame.K_SPACE):
                    picker.confirm()
                elif pygame.K_1 <= event.key <= pygame.K_9:
                    position = event.key - pygame.K_1
                    if position < len(devices):
                        picker.confirm(position)
            elif event.type == pygame.MOUSEMOTION:
                position = self._picker_row_at(event.pos)
                if position is not None:
                    picker.select(position)
            elif event.type == pygame.MOUSEBUTTONDOWN and event.button == 1:
                position = self._picker_row_at(event.pos)
                if position is not None:
                    picker.confirm(position)
            elif event.type == pygame.MOUSEWHEEL:
                picker.move(-event.y)

    def _draw_picker(self, layer):
        s = self.scale
        w, h = layer.get_size()
        accent = (0, 226, 255)
        devices = self.picker.devices if self.picker is not None else []
        selected = self.picker.selected if self.picker is not None else 0
        panel, rows = self._picker_layout()

        # تیره کردن چهره و نور ملایم پشت پنل
        backdrop = self._overlay
        backdrop.fill((0, 0, 0, 0))
        backdrop.fill((2, 5, 11, 214))
        for step in range(7, 0, -1):
            pygame.draw.circle(backdrop, (*accent, 5), (w // 2, h // 2), int(w * 0.30) * step // 7)
        layer.blit(backdrop, (0, 0))

        panel_surface = pygame.Surface(panel.size, pygame.SRCALPHA)
        pygame.draw.rect(panel_surface, (9, 16, 29, 246), panel_surface.get_rect(),
                         border_radius=int(20 * s))
        pygame.draw.rect(
            panel_surface,
            (*accent, 160),
            pygame.Rect(int(18 * s), int(2 * s), panel.width - int(36 * s), max(2, int(3 * s))),
            border_radius=2,
        )
        pygame.draw.rect(panel_surface, (*accent, 70), panel_surface.get_rect(),
                         width=max(1, int(2 * s)), border_radius=int(20 * s))
        layer.blit(panel_surface, panel.topleft)

        self._blit_text(layer, "انتخاب میکروفون", int(21 * s), (238, 249, 255),
                        center=(panel.centerx, panel.top + int(32 * s)), bold=True)
        self._blit_text(layer, "دستگاهی که با آن صحبت می‌کنید را انتخاب کنید",
                        int(11 * s), (118, 146, 170),
                        center=(panel.centerx, panel.top + int(58 * s)))

        if not devices:
            self._blit_text(layer, "در حال شناسایی میکروفون‌ها…", int(14 * s),
                            (150, 180, 200), center=(panel.centerx, panel.centery))

        for position, rect in rows:
            is_selected = position == selected
            row_surface = pygame.Surface(rect.size, pygame.SRCALPHA)
            pygame.draw.rect(row_surface, (*accent, 44 if is_selected else 14),
                             row_surface.get_rect(), border_radius=int(12 * s))
            pygame.draw.rect(row_surface, (*accent, 150 if is_selected else 38),
                             row_surface.get_rect(), width=max(1, int(2 * s)),
                             border_radius=int(12 * s))
            layer.blit(row_surface, rect.topleft)

            badge = (rect.left + int(25 * s), rect.centery)
            pygame.draw.circle(layer, accent if is_selected else (23, 39, 57),
                               badge, max(3, int(13 * s)))
            number = self._text_surface(
                str(devices[position][0]), int(12 * s),
                (4, 12, 20) if is_selected else (146, 176, 196), bold=True, rtl=False,
            )
            layer.blit(number, number.get_rect(center=badge))

            name = self._fit_text(
                devices[position][1] or f"دستگاه {devices[position][0]}",
                int(14 * s), rect.width - int(70 * s), rtl=False,
            )
            self._blit_text(
                layer, name, int(14 * s),
                (228, 242, 252) if is_selected else (146, 170, 190),
                topleft=(rect.left + int(46 * s), rect.centery - int(9 * s)), rtl=False,
            )

            if is_selected:
                tip = rect.right - int(20 * s)
                pygame.draw.polygon(layer, accent, [
                    (tip, rect.centery - int(6 * s)),
                    (tip, rect.centery + int(6 * s)),
                    (tip + int(8 * s), rect.centery),
                ])

        self._blit_text(
            layer, "انتخاب با بالا و پایین   •   تأیید با Enter   •   یا کلیک روی نام",
            int(11 * s), (104, 130, 156),
            center=(panel.centerx, panel.bottom - int(24 * s)),
        )
