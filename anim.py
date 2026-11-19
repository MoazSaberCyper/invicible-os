"""The playful download scene: a sky that goes from night to day as the download advances, a little robot
carrying a package along a candy-striped progress bar, drifting clouds, twinkling stars, bubbles and confetti.

Pure drawing code (pycairo, no GTK): `draw_scene(cr, w, h, t, progress, ...)` paints one frame.
`t` is the animation clock in seconds, `progress` is 0..1.
"""
from __future__ import annotations

import math

import cairo

Color = tuple

NIGHT_TOP, DAWN_TOP, DAY_TOP = (0.07, 0.06, 0.22), (0.55, 0.25, 0.55), (0.30, 0.62, 0.95)
NIGHT_BOT, DAWN_BOT, DAY_BOT = (0.18, 0.12, 0.40), (0.97, 0.50, 0.45), (0.72, 0.89, 1.00)
SKY_TOP = [(0.0, NIGHT_TOP), (0.45, DAWN_TOP), (0.72, (0.98, 0.55, 0.42)), (1.0, DAY_TOP)]
SKY_BOTTOM = [(0.0, NIGHT_BOT), (0.45, DAWN_BOT), (0.72, (1.0, 0.80, 0.52)), (1.0, DAY_BOT)]
CONFETTI = [(1.0, 0.35, 0.55), (1.0, 0.80, 0.20), (0.35, 0.85, 0.55), (0.40, 0.65, 1.0), (0.80, 0.50, 1.0)]


def _lerp(a: float, b: float, t: float) -> float:
    return a + (b - a) * t


def _mix(c1: Color, c2: Color, t: float) -> Color:
    return tuple(_lerp(a, b, t) for a, b in zip(c1, c2))


def _ramp(stops, t: float) -> Color:
    t = max(0.0, min(1.0, t))
    for (p0, c0), (p1, c1) in zip(stops, stops[1:]):
        if t <= p1:
            return _mix(c0, c1, (t - p0) / (p1 - p0))
    return stops[-1][1]


def _rnd(i: int, salt: float = 0.0) -> float:
    """Deterministic pseudo-random number in 0..1 (same scene every frame, no state)."""
    v = math.sin(i * 12.9898 + salt * 78.233) * 43758.5453
    return v - math.floor(v)


def _ease(x: float) -> float:
    x = max(0.0, min(1.0, x))
    return x * x * (3 - 2 * x)


def rounded_rect(cr, x: float, y: float, w: float, h: float, r: float) -> None:
    r = max(0.0, min(r, w / 2, h / 2))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


def _sky(cr, w: float, h: float, p: float) -> None:
    grad = cairo.LinearGradient(0, 0, 0, h)
    grad.add_color_stop_rgb(0, *_ramp(SKY_TOP, p))
    grad.add_color_stop_rgb(1, *_ramp(SKY_BOTTOM, p))
    cr.set_source(grad)
    cr.paint()


def _stars(cr, w: float, h: float, t: float, p: float) -> None:
    fade = max(0.0, 1.0 - p * 1.6)                       # stars go out as the sun comes up
    if fade <= 0:
        return
    for i in range(46):
        x, y = _rnd(i, 1) * w, _rnd(i, 2) * h * 0.62
        twinkle = 0.55 + 0.45 * math.sin(t * (1.5 + _rnd(i, 3) * 2.5) + i)
        cr.set_source_rgba(1, 1, 0.9, fade * twinkle)
        cr.arc(x, y, 0.8 + _rnd(i, 4) * 1.3, 0, 2 * math.pi)
        cr.fill()


def _sun(cr, w: float, h: float, p: float) -> None:
    cx = w * 0.80
    cy = _lerp(h * 0.98, h * 0.26, _ease(p))
    glow = cairo.RadialGradient(cx, cy, 4, cx, cy, 70)
    warm = _mix((0.95, 0.95, 0.85), (1.0, 0.86, 0.30), _ease(p * 1.4))     # pale moon → warm sun
    glow.add_color_stop_rgba(0, *warm, 0.55)
    glow.add_color_stop_rgba(1, *warm, 0.0)
    cr.set_source(glow)
    cr.arc(cx, cy, 70, 0, 2 * math.pi)
    cr.fill()
    cr.set_source_rgb(*warm)
    cr.arc(cx, cy, 18, 0, 2 * math.pi)
    cr.fill()


def _cloud(cr, x: float, y: float, s: float, alpha: float) -> None:
    cr.set_source_rgba(1, 1, 1, alpha)
    for dx, dy, r in ((0, 0, 12), (14, -7, 15), (30, 0, 12), (15, 3, 13)):
        cr.arc(x + dx * s, y + dy * s, r * s, 0, 2 * math.pi)
        cr.fill()
    rounded_rect(cr, x - 8 * s, y, 48 * s, 12 * s, 6 * s)
    cr.fill()


def _clouds(cr, w: float, h: float, t: float, p: float) -> None:
    alpha = 0.18 + 0.55 * _ease(p)
    for i in range(4):
        speed = 6 + 4 * i
        span = w + 140
        x = (t * speed + i * span / 4 + _rnd(i, 7) * 80) % span - 70
        _cloud(cr, x, h * (0.16 + 0.12 * i) + 6 * math.sin(t * 0.4 + i), 0.8 + 0.25 * i, alpha)


def _hills(cr, w: float, h: float, t: float, p: float) -> None:
    for layer, (base, amp, freq, night, day) in enumerate((
            (h - 62, 14, 0.011, (0.10, 0.10, 0.28), (0.40, 0.72, 0.48)),
            (h - 44, 11, 0.017, (0.06, 0.07, 0.20), (0.24, 0.60, 0.38)))):
        cr.move_to(0, h)
        x = 0.0
        while x <= w + 8:
            cr.line_to(x, base + amp * math.sin(x * freq + layer * 2.0) + 4 * math.sin(x * freq * 2.7 + layer))
            x += 8
        cr.line_to(w + 8, h)
        cr.close_path()
        cr.set_source_rgb(*_mix(night, day, p))
        cr.fill()


def _bubbles(cr, w: float, h: float, t: float) -> None:
    for i in range(16):
        speed = 14 + 22 * _rnd(i, 11)
        y = h - ((t * speed + _rnd(i, 12) * (h + 30)) % (h + 30))
        x = _rnd(i, 13) * w + 8 * math.sin(t * 0.9 + i)
        cr.set_source_rgba(1, 1, 1, 0.10 + 0.14 * _rnd(i, 14))
        cr.arc(x, y, 2 + 4 * _rnd(i, 15), 0, 2 * math.pi)
        cr.fill()


def _confetti(cr, w: float, h: float, t: float) -> None:
    for i in range(34):
        speed = 40 + 50 * _rnd(i, 21)
        y = ((t * speed + _rnd(i, 22) * (h + 40)) % (h + 40)) - 20
        x = _rnd(i, 23) * w + 14 * math.sin(t * 2 + i)
        cr.save()
        cr.translate(x, y)
        cr.rotate(t * (2 + _rnd(i, 24) * 4) + i)
        cr.set_source_rgb(*CONFETTI[i % len(CONFETTI)])
        cr.rectangle(-3, -1.5, 6, 3)
        cr.fill()
        cr.restore()


def _track(cr, x0: float, x1: float, y: float, th: float, t: float, p: float) -> None:
    """Candy-striped progress bar."""
    rounded_rect(cr, x0, y, x1 - x0, th, th / 2)
    cr.set_source_rgba(0, 0, 0, 0.38)
    cr.fill_preserve()
    cr.set_source_rgba(1, 1, 1, 0.45)
    cr.set_line_width(1.5)
    cr.stroke()
    fill_w = p * (x1 - x0)
    if fill_w < 1:
        return
    fill_w = max(fill_w, th)
    cr.save()
    rounded_rect(cr, x0, y, fill_w, th, th / 2)
    cr.clip()
    grad = cairo.LinearGradient(x0, 0, x1, 0)
    grad.add_color_stop_rgb(0.0, 1.0, 0.38, 0.62)
    grad.add_color_stop_rgb(0.5, 1.0, 0.72, 0.25)
    grad.add_color_stop_rgb(1.0, 0.35, 0.88, 0.52)
    cr.set_source(grad)
    cr.paint()
    shift = (t * 26) % 28                                  # stripes slide forward
    cr.set_source_rgba(1, 1, 1, 0.24)
    k = x0 - 28 + shift
    while k < x0 + fill_w + 28:
        cr.move_to(k, y + th)
        cr.line_to(k + 14, y + th)
        cr.line_to(k + 14 + th, y)
        cr.line_to(k + th, y)
        cr.close_path()
        cr.fill()
        k += 28
    shine = cairo.LinearGradient(0, y, 0, y + th)          # glossy top edge
    shine.add_color_stop_rgba(0, 1, 1, 1, 0.45)
    shine.add_color_stop_rgba(0.5, 1, 1, 1, 0.0)
    cr.set_source(shine)
    cr.rectangle(x0, y, fill_w, th)
    cr.fill()
    cr.restore()


def _sparkles(cr, hx: float, foot: float, t: float, p: float) -> None:
    """A trail of little stars behind the robot."""
    for k in range(9):
        age = k / 9.0
        x = hx - 16 - k * 9 - 3 * math.sin(t * 5 + k)
        y = foot - 10 - 6 * math.sin(t * 4 + k * 1.7) - age * 4
        r = (1 - age) * 3.2
        cr.set_source_rgba(1, 0.95, 0.6, (1 - age) * 0.8)
        cr.move_to(x, y - r * 1.6)
        cr.line_to(x + r * 0.5, y - r * 0.5)
        cr.line_to(x + r * 1.6, y)
        cr.line_to(x + r * 0.5, y + r * 0.5)
        cr.line_to(x, y + r * 1.6)
        cr.line_to(x - r * 0.5, y + r * 0.5)
        cr.line_to(x - r * 1.6, y)
        cr.line_to(x - r * 0.5, y - r * 0.5)
        cr.close_path()
        cr.fill()


def _robot(cr, x: float, foot: float, t: float, done: bool, calm: bool) -> None:
    """The mascot: runs along the bar with a package on its back; jumps when everything is done."""
    run = 0.0 if calm else t * 10
    hop = 0.0 if calm else abs(math.sin(run)) * 4
    if done and not calm:
        hop = abs(math.sin(t * 5)) * 16                    # celebrating
    y = foot - hop
    swing = math.sin(run) * 7

    cr.set_line_cap(cairo.LINE_CAP_ROUND)
    cr.set_line_width(3.2)
    cr.set_source_rgb(0.16, 0.17, 0.35)
    for sgn in (-1, 1):                                    # legs
        cr.move_to(x + sgn * 4, y - 9)
        cr.line_to(x + sgn * 4 + swing * sgn, y)
        cr.stroke()

    cr.save()                                              # package on its back
    cr.translate(x - 15, y - 22)
    cr.rotate(math.sin(run) * 0.12)
    cr.set_source_rgb(0.80, 0.55, 0.28)
    rounded_rect(cr, -7, -7, 14, 14, 2)
    cr.fill()
    cr.set_source_rgb(1.0, 0.85, 0.55)
    cr.rectangle(-1.5, -7, 3, 14)
    cr.fill()
    cr.rectangle(-7, -1.5, 14, 3)
    cr.fill()
    cr.restore()

    rounded_rect(cr, x - 12, y - 33, 24, 24, 7)            # body
    cr.set_source_rgb(0.94, 0.96, 1.0)
    cr.fill_preserve()
    cr.set_source_rgb(0.16, 0.17, 0.35)
    cr.set_line_width(2)
    cr.stroke()

    rounded_rect(cr, x - 8.5, y - 29, 17, 11, 4)           # visor
    cr.set_source_rgb(0.12, 0.13, 0.30)
    cr.fill()
    blink = 0.15 if (t % 3.2) < 0.14 else 1.0              # blinks every ~3 seconds
    cr.set_source_rgb(0.35, 0.95, 1.0)
    for ex in (-3.6, 3.6):
        cr.save()
        cr.translate(x + ex + 1, y - 23.5)
        cr.scale(1, blink)
        cr.arc(0, 0, 2.2, 0, 2 * math.pi)
        cr.fill()
        cr.restore()

    cr.set_source_rgb(0.16, 0.17, 0.35)                    # antenna with a bobbing ball
    cr.set_line_width(2)
    cr.move_to(x, y - 33)
    sway = 0.0 if calm else math.sin(t * 7) * 2.5
    cr.line_to(x + sway, y - 40)
    cr.stroke()
    cr.set_source_rgb(1.0, 0.35, 0.45)
    cr.arc(x + sway, y - 41, 2.8, 0, 2 * math.pi)
    cr.fill()

    cr.set_source_rgb(0.16, 0.17, 0.35)                    # arms: pumping while running, up in the air when done
    cr.set_line_width(3)
    if done:
        for sgn in (-1, 1):
            cr.move_to(x + sgn * 12, y - 22)
            cr.line_to(x + sgn * 18, y - 32 - (0 if calm else math.sin(t * 8) * 3))
            cr.stroke()
    else:
        cr.move_to(x + 12, y - 22)
        cr.line_to(x + 18, y - 18 + swing * 0.5)
        cr.stroke()


def draw_scene(cr, w: float, h: float, t: float, progress: float, animate: bool = True) -> None:
    """Paint one frame.  `animate=False` draws the same picture without any motion (reduced-motion setting)."""
    p = max(0.0, min(1.0, progress))
    t = t if animate else 0.0
    done = p >= 0.999
    _sky(cr, w, h, p)
    _stars(cr, w, h, t, p)
    _sun(cr, w, h, p)
    _clouds(cr, w, h, t, p)
    _hills(cr, w, h, t, p)
    if animate:
        _bubbles(cr, w, h, t)

    margin, th = 28.0, 20.0
    x0, x1, y = margin, max(margin + 40, w - margin), h - 38.0
    _track(cr, x0, x1, y, th, t, p)
    head = min(x1 - 14, max(x0 + 16, x0 + p * (x1 - x0)))
    if animate and not done and p > 0.01:
        _sparkles(cr, head, y, t, p)
    _robot(cr, head, y + 1, t, done, not animate)
    if done and animate:
        _confetti(cr, w, h, t)
