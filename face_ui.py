import math
import os
import random
import threading
import time

import pygame
from PIL import Image, ImageSequence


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


class EmoBotFace:
    WIDTH, HEIGHT = 880, 520
    MAX_SCALE = 2.0  # حداکثر کیفیت رندر داخلی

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
                 assets_dir: str = "emo-bot", fullscreen: bool = True):
        self.state = shared_state
        self.stop_event = stop_event
        self.width, self.height = self.WIDTH, self.HEIGHT
        self.fullscreen = fullscreen
        self.scale = self.MAX_SCALE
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
        """ساخت پنجره؛ در حالت فول‌اسکرین، تصویر با حفظ نسبت در کل صفحه پخش می‌شود."""
        if self.fullscreen:
            self.screen = pygame.display.set_mode((0, 0), pygame.FULLSCREEN)
            pygame.mouse.set_visible(False)
        else:
            self.screen = pygame.display.set_mode((self.width, self.height))
            pygame.mouse.set_visible(True)

        screen_w, screen_h = self.screen.get_size()
        fit = min(screen_w / self.width, screen_h / self.height)
        self._target = (max(1, int(self.width * fit)), max(1, int(self.height * fit)))
        self._offset = (
            (screen_w - self._target[0]) // 2,
            (screen_h - self._target[1]) // 2,
        )
        self._canvas = pygame.Surface(self._target)

        # رندر داخلی با حداکثر کیفیت معقول، سپس مقیاس دقیق به اندازه صفحه
        self.scale = max(1.0, min(fit, self.MAX_SCALE))
        self._layer = pygame.Surface(
            (int(self.width * self.scale), int(self.height * self.scale))
        )
        self._build_background(*self._layer.get_size())
        self._glow_scaled.clear()
        self._glow_tinted.clear()
        self._shade_cache.clear()

    def run(self):
        pygame.init()
        if not pygame.mixer.get_init():
            pygame.mixer.init()

        pygame.display.set_caption("Rozi")
        self._init_display()
        clock = pygame.time.Clock()

        while not self.stop_event.is_set():
            dt = min(clock.tick(60) / 1000.0, 0.05)

            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    self.stop_event.set()
                elif event.type == pygame.KEYDOWN:
                    if event.key == pygame.K_ESCAPE:
                        self.stop_event.set()
                    elif event.key == pygame.K_F11:
                        self.fullscreen = not self.fullscreen
                        self._init_display()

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

            self.screen.fill((4, 6, 12))  # هم‌رنگ لبهٔ پس‌زمینه تا نوارها دیده نشوند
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
        w, h = self.width * s, self.height * s
        cx, cy = w // 2, int(h * 0.44)
        spacing = int(168 * s)
        eye_w, eye_h = int(138 * s), int(152 * s)
        gx, gy = self._gaze[0] * s, self._gaze[1] * s

        breathing = math.sin(self._breath) * 3.0 * s
        pulse = (math.sin(self._pulse) + 1) * 0.5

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
