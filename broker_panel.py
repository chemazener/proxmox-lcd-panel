#!/usr/bin/env python3
"""
LCD 3.5" (USB, 320x480 vertical): «Estadísticas en vivo» del vram-broker.

Copia en la pantallita las tarjetas de la sección «Estadísticas en vivo» del
panel del vram-broker (CT 101, :8099): VRAM usada / libre / reservada (depósito
de líquido), uso de GPU y CPU (ecualizador), temperatura (llama), potencia
(rayo), servicios y procesos (anillo de puntos), RAM (líquido), uptime del
broker (pulso) y la cola de la GPU.

Datos: GET $BROKER_STATE_URL (el /api/state del dashboard, los mismos que pinta la web).
Previsualizar sin pantalla:  python broker_panel.py --preview salida.png [state.json]

Live "Live stats" cards of a GPU broker dashboard on a 3.5" USB LCD (Turing Smart
Screen Rev A). See README.md for the expected JSON and the environment variables.
"""
import json
import math
import os
import random
import sys
import threading
import time
import urllib.request
from datetime import datetime

from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

W, H = 320, 480
S = 2                                   # supersampling: se pinta a 2x y se reduce
STATE_URL = os.environ.get("BROKER_STATE_URL", "http://127.0.0.1:8099/api/state")
IDLE_FILE = os.environ.get("MONITOR_STATE_FILE", "/run/monitor-idle.state")
FONT_DIR = os.environ.get("FONT_DIR", "/usr/share/fonts/truetype/dejavu")

# Colores del dashboard (tema oscuro de GitHub)
BG = (13, 17, 23)
CARD = (17, 22, 29)
CARD_LINE = (40, 46, 54)
TANK_BG = (9, 12, 16)
TANK_LINE = (48, 54, 61)
FG = (230, 237, 243)
MUT = (139, 148, 158)
OFF = (38, 44, 52)
HEX = {"ok": (63, 185, 80), "warn": (210, 153, 34), "bad": (248, 81, 73),
       "acc": (47, 129, 247)}


def font(name, size):
    return ImageFont.truetype(os.path.join(FONT_DIR, name), int(size * S))


F_HEAD = font("DejaVuSans-Bold.ttf", 10.5)
F_CLOCK = font("DejaVuSansMono-Bold.ttf", 12)
F_NUM = font("DejaVuSans-Bold.ttf", 16)
F_NUM_S = font("DejaVuSans-Bold.ttf", 13)
F_UNIT = font("DejaVuSans.ttf", 8)
F_LBL = font("DejaVuSans-Bold.ttf", 7.6)
F_SUB = font("DejaVuSans.ttf", 7.6)


# ---------------------------------------------------------------- utilidades
def s(v):
    return int(round(v * S))


def mix(a, b, k):
    """Mezcla el color a sobre b con opacidad k."""
    return tuple(int(a[i] * k + b[i] * (1 - k)) for i in range(3))


def lighter(c, k):
    return mix((255, 255, 255), c, k)


def darker(c, k):
    return mix((0, 0, 0), c, k)


def tone_by(v, warn, bad):
    if v is None:
        return HEX["acc"]
    return HEX["bad"] if v >= bad else HEX["warn"] if v >= warn else HEX["ok"]


def temp_col(t):
    if t is None:
        return HEX["acc"]
    if t >= 83:
        return (248, 81, 73)
    if t >= 70:
        return (255, 90, 54)
    if t >= 58:
        return (255, 138, 61)
    if t >= 45:
        return (240, 168, 80)
    return (74, 163, 255)


def ago(sec):
    if not sec or sec < 0:
        return "—"
    if sec < 90:
        return f"{round(sec)}s"
    if sec < 5400:
        return f"{round(sec / 60)}m"
    return f"{round(sec / 3600)}h"


def clamp(x):
    return max(0.0, min(100.0, x or 0.0))


def text_c(d, x, y, txt, f, fill):
    """Texto centrado en x (coordenadas ya escaladas)."""
    w = d.textlength(txt, font=f)
    d.text((x - w / 2, y), txt, font=f, fill=fill)


def fit_font(d, txt, base_size, name, maxw):
    size = base_size
    while size > 5:
        f = font(name, size)
        if d.textlength(txt, font=f) <= maxw:
            return f
        size -= 0.4
    return font(name, 5)


def num_unit(d, cx, cy, num, unit, big=True):
    """Número grande + unidad debajo, centrados en (cx, cy) (1x)."""
    f = F_NUM if big and len(num) <= 4 else F_NUM_S
    text_c(d, s(cx), s(cy - 11), num, f, FG)
    if unit:
        text_c(d, s(cx), s(cy + 6), unit, F_UNIT, (200, 208, 216))


# ---------------------------------------------------------------- visuales
def viz_liquid(d, glow, cx, cy, pct, col, num, unit, t):
    w, h, r = 62, 58, 10
    x0, y0, x1, y1 = cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2
    d.rounded_rectangle([s(x0), s(y0), s(x1), s(y1)], radius=s(r), fill=TANK_BG,
                        outline=TANK_LINE, width=s(1.2))
    pct = clamp(pct)
    if pct > 0.5:
        # máscara del depósito para recortar el líquido
        mask = Image.new("L", (s(w), s(h)), 0)
        ImageDraw.Draw(mask).rounded_rectangle([s(1), s(1), s(w - 1), s(h - 1)],
                                               radius=s(r - 1), fill=255)
        liq = Image.new("RGB", (s(w), s(h)), TANK_BG)
        ld = ImageDraw.Draw(liq)
        level = h - (h - 2) * pct / 100.0
        top_c, bot_c = lighter(col, 0.12), darker(col, 0.45)
        # degradado vertical + superficie con ola
        for yy in range(s(h)):
            k = yy / s(h)
            ld.line([(0, yy), (s(w), yy)], fill=mix(bot_c, top_c, k))
        wave = []
        amp = 1.6 if 2 < pct < 98 else 0
        for xx in range(0, s(w) + 1, 2):
            yv = level + amp * math.sin(xx / S / 7.0 + t * 2.4)
            wave.append((xx, s(yv)))
        ld.polygon([(0, 0)] + wave + [(s(w), 0)], fill=TANK_BG)
        ld.line(wave, fill=lighter(col, 0.35), width=s(1.6))
        d._image.paste(liq, (s(x0), s(y0)), mask)
        d.line([s(x0 + 8), s(max(level + 4, 6) + y0), s(x0 + 8), s(y1 - 7)],
               fill=mix((255, 255, 255), darker(col, 0.2), 0.12), width=s(2))
    num_unit(d, cx, cy - 2, num, unit)


def viz_eq(d, glow, cx, cy, load, col, num, unit, t, seed):
    a = max(0.06, min(1.0, (load or 0) / 100.0))
    spd = 1.0 + a * 4.0
    bw, gap, maxh = 7, 4, 30
    n = 5
    x = cx - (n * bw + (n - 1) * gap) / 2
    base = cy + 28
    for i in range(n):
        ph = seed + i * 1.37
        k = 0.5 + 0.5 * math.sin(t * spd + ph) * math.sin(t * spd * 0.53 + ph * 2.1)
        hh = max(3.0, maxh * a * (0.35 + 0.65 * abs(k)))
        box = [s(x), s(base - hh), s(x + bw), s(base)]
        d.rounded_rectangle(box, radius=s(2), fill=darker(col, 0.15))
        d.rounded_rectangle([s(x), s(base - hh), s(x + bw), s(base - hh + 3)],
                            radius=s(1.5), fill=lighter(col, 0.25))
        x += bw + gap
    num_unit(d, cx, cy - 10, num, unit)


def viz_flame(d, glow, cx, cy, temp, num, unit, t):
    tt = 0.0 if temp is None else max(0.0, min(1.0, (temp - 25) / 60.0))
    sc = (0.45 + 0.8 * tt) * (1 + 0.06 * math.sin(t * (3 + 6 * tt)) + random.uniform(-0.03, 0.03))
    col = temp_col(temp)
    bx, by = cx, cy + 29              # base de la llama

    def drop(scale, c, dx=0.0):
        hgt, wid = 21 * scale, 8 * scale
        pts = []
        for i in range(0, 41):
            a = math.pi * i / 40          # 0..pi
            # contorno de lágrima: punta arriba, panza abajo
            yy = -hgt * (1 - math.cos(a)) / 2
            rr = wid * math.sin(a) * (0.35 + 0.65 * (1 - (1 - math.cos(a)) / 2) ** 0.5)
            pts.append((rr, yy))
        poly = [(s(bx + dx + p[0]), s(by + p[1])) for p in pts]
        poly += [(s(bx + dx - p[0]), s(by + p[1])) for p in reversed(pts)]
        return poly, c

    sway = math.sin(t * 5.3) * 0.8
    for poly, c in (drop(sc, col, sway), drop(sc * 0.66, lighter(col, 0.35), sway * 0.6),
                    drop(sc * 0.36, (255, 236, 170), sway * 0.3)):
        d.polygon(poly, fill=c)
        glow.polygon(poly, fill=c)
    num_unit(d, cx, cy - 15, num, unit)


def viz_bolt(d, glow, cx, cy, pct, col, num, unit, t):
    a = max(0.05, min(1.0, (pct or 0) / 100.0))
    period = 2.3 - a * 1.7
    pulse = 0.5 + 0.5 * math.sin(2 * math.pi * t / period)
    box = 34
    d.rounded_rectangle([s(cx - box), s(cy - box + 4), s(cx + box), s(cy + box - 4)],
                        radius=s(8), fill=mix(col, CARD, 0.07 + 0.05 * pulse))
    # path del SVG: M13 2 L4 14 h6 l-2 8 11-13 h-7 z  (viewBox 24)
    pts = [(13, 2), (4, 14), (10, 14), (8, 22), (19, 9), (12, 9)]
    k = 2.5
    poly = [(s(cx + (px - 12) * k), s(cy + (py - 12) * k)) for px, py in pts]
    c = mix(col, CARD, 0.55 + 0.45 * pulse)
    d.polygon(poly, fill=c)
    glow.polygon(poly, fill=mix(col, (0, 0, 0), 0.4 + 0.5 * pulse))
    num_unit(d, cx, cy - 2, num, unit)


def viz_dots(d, glow, cx, cy, on, total, col, num, t):
    total = max(1, min(total, 12))
    rad = 25
    for k in range(total):
        ang = math.radians(k * 360 / total - 90 + 90)   # empieza a la derecha, como la web
        x, y = cx + rad * math.cos(ang), cy + rad * math.sin(ang)
        rr = 3.6
        if k < on:
            tw = 0.75 + 0.25 * math.sin(t * 3 + k)
            c = mix(col, CARD, tw)
            d.ellipse([s(x - rr), s(y - rr), s(x + rr), s(y + rr)], fill=c)
            glow.ellipse([s(x - rr - 1), s(y - rr - 1), s(x + rr + 1), s(y + rr + 1)], fill=c)
        else:
            d.ellipse([s(x - rr), s(y - rr), s(x + rr), s(y + rr)], fill=OFF)
    num_unit(d, cx, cy + 3, num, "")


def viz_pulse(d, glow, cx, cy, ok, num, t):
    col = HEX["ok"] if ok else HEX["bad"]
    ph = (t / 2.0) % 1.0
    r_out = 15 + 12 * ph
    d.ellipse([s(cx - r_out), s(cy - r_out), s(cx + r_out), s(cy + r_out)],
              outline=mix(col, CARD, 0.55 * (1 - ph)), width=s(2))
    ph2 = (ph + 0.5) % 1.0
    r2 = 15 + 12 * ph2
    d.ellipse([s(cx - r2), s(cy - r2), s(cx + r2), s(cy + r2)],
              outline=mix(col, CARD, 0.4 * (1 - ph2)), width=s(1.5))
    d.ellipse([s(cx - 16), s(cy - 16), s(cx + 16), s(cy + 16)],
              fill=mix(col, CARD, 0.12), outline=darker(col, 0.25), width=s(3))
    glow.ellipse([s(cx - 16), s(cy - 16), s(cx + 16), s(cy + 16)], outline=col, width=s(3))
    num_unit(d, cx, cy + 3, num, "", big=True)


# ---------------------------------------------------------------- render
def tiles_from_state(st):
    """Convierte /api/state en la lista de tarjetas (mismo cálculo que la web)."""
    if not st:
        return None
    g = st.get("gpu") or {}
    total = g.get("total") or 1
    used = g.get("used")
    upct = used / total * 100 if used is not None else 0
    power, plim = g.get("power"), g.get("power_limit")
    ppct = power / plim * 100 if power is not None and plim else 0
    svc = st.get("services") or []
    act = sum(1 for v in svc if v.get("loaded") or v.get("busy") or v.get("tokens"))
    pr = [p for p in (st.get("procs") or []) if p.get("pid") is not None]
    resv = sum(v.get("reserved_mb") or 0 for v in svc)
    sy = st.get("sys") or {}
    cpu = sy.get("cpu_pct") or 0
    rpct = (sy["mem_used_mb"] / sy["mem_total_mb"] * 100) if sy.get("mem_used_mb") and sy.get("mem_total_mb") else 0
    q = st.get("queue") or []
    ok = bool(st.get("broker_ok"))
    sub_cpu = (f"{sy['ncpu']} núcleos" if sy.get("ncpu") else "") + \
              (f" · carga {sy['load1']:.1f}" if sy.get("load1") is not None else "")
    return [
        ("liq", "VRAM usada", f"{round(upct)}% de {total} MiB",
         dict(pct=upct, col=tone_by(upct, 70, 90), num=f"{used or 0}", unit="MiB")),
        ("liq", "VRAM libre", "disponibles",
         dict(pct=(g.get("free") or 0) / total * 100, col=HEX["acc"], num=f"{g.get('free') or 0}", unit="MiB")),
        ("eq", "Uso GPU", "cómputo",
         dict(load=g.get("util") or 0, col=tone_by(g.get("util"), 60, 90), num=f"{g.get('util') or 0}", unit="%", seed=0.3)),
        ("flame", "Temperatura", "GPU", dict(temp=g.get("temp"), num=f"{g.get('temp') or 0}", unit="°C")),
        ("bolt", "Potencia", f"de {plim} W" if plim else "—",
         dict(pct=ppct, col=tone_by(ppct, 80, 95), num=f"{round(power or 0)}", unit="W")),
        ("dots", "Servicios activos", f"de {len(svc)} en cola",
         dict(on=act, total=len(svc) or 1, col=HEX["ok"], num=f"{act}")),
        ("dots", "Procesos GPU", "en la 3080",
         dict(on=len(pr), total=max(len(pr), 6), col=HEX["acc"], num=f"{len(pr)}")),
        ("liq", "VRAM reservada", "por el broker",
         dict(pct=resv / total * 100, col=HEX["acc"], num=f"{resv}", unit="MiB")),
        ("eq", "CPU", sub_cpu.strip(" ·") or "—",
         dict(load=cpu, col=tone_by(cpu, 60, 85), num=f"{round(cpu)}", unit="%", seed=1.9)),
        ("liq", "RAM",
         f"{round(sy['mem_used_mb'] / 1024)} / {round(sy['mem_total_mb'] / 1024)} GiB" if sy.get("mem_total_mb") else "—",
         dict(pct=rpct, col=tone_by(rpct, 70, 88), num=f"{round(rpct)}", unit="%")),
        ("pulse", "Uptime broker", "broker OK" if ok else "broker KO",
         dict(ok=ok, num=ago(st.get("uptime_s")))),
        ("dots", "Cola GPU", "esperando turno" if q else "vacía",
         dict(on=len(q), total=max(len(q), 6), col=HEX["warn"], num=f"{len(q)}")),
    ]


def render(st, t, online=True):
    img = Image.new("RGB", (s(W), s(H)), BG)
    glow_img = Image.new("RGB", (s(W), s(H)), (0, 0, 0))
    d = ImageDraw.Draw(img)
    g = ImageDraw.Draw(glow_img)

    # cabecera
    dot = HEX["ok"] if online and st and st.get("broker_ok") else HEX["bad"]
    blink = 0.55 + 0.45 * math.sin(t * 3)
    d.ellipse([s(9), s(11), s(17), s(19)], fill=mix(dot, BG, blink))
    g.ellipse([s(9), s(11), s(17), s(19)], fill=dot)
    d.text((s(23), s(8)), "ESTADÍSTICAS EN VIVO", font=F_HEAD, fill=(201, 209, 217))
    clock = datetime.now().strftime("%H:%M:%S")
    d.text((s(W - 8) - d.textlength(clock, font=F_CLOCK), s(8)), clock, font=F_CLOCK, fill=MUT)
    d.line([0, s(29), s(W), s(29)], fill=CARD_LINE, width=s(1))

    tiles = tiles_from_state(st)
    margin, gap, top = 5, 5, 34
    cols, rows = 3, 4
    tw = (W - 2 * margin - (cols - 1) * gap) / cols
    th = (H - top - margin - (rows - 1) * gap) / rows
    for i in range(cols * rows):
        c, r = i % cols, i // cols
        x0 = margin + c * (tw + gap)
        y0 = top + r * (th + gap)
        d.rounded_rectangle([s(x0), s(y0), s(x0 + tw), s(y0 + th)], radius=s(7),
                            fill=CARD, outline=CARD_LINE, width=s(1))
        cx, cy = x0 + tw / 2, y0 + 37
        if not tiles:
            if i == 4:
                text_c(d, s(cx), s(cy - 4), "sin conexión", F_SUB, HEX["bad"])
                text_c(d, s(cx), s(cy + 8), "con el broker", F_SUB, MUT)
            continue
        kind, label, sub, p = tiles[i]
        if kind == "liq":
            viz_liquid(d, g, cx, cy, p["pct"], p["col"], p["num"], p["unit"], t + i)
        elif kind == "eq":
            viz_eq(d, g, cx, cy, p["load"], p["col"], p["num"], p["unit"], t, p["seed"])
        elif kind == "flame":
            viz_flame(d, g, cx, cy, p["temp"], p["num"], p["unit"], t)
        elif kind == "bolt":
            viz_bolt(d, g, cx, cy, p["pct"], p["col"], p["num"], p["unit"], t)
        elif kind == "dots":
            viz_dots(d, g, cx, cy, p["on"], p["total"], p["col"], p["num"], t)
        elif kind == "pulse":
            viz_pulse(d, g, cx, cy, p["ok"], p["num"], t)
        lbl = label.upper()
        fl = fit_font(d, lbl, 7.6, "DejaVuSans-Bold.ttf", s(tw - 8))
        text_c(d, s(cx), s(y0 + th - 27), lbl, fl, (175, 184, 193))
        fs = fit_font(d, sub, 7.6, "DejaVuSans.ttf", s(tw - 8))
        text_c(d, s(cx), s(y0 + th - 15), sub, fs, MUT)

    # resplandor suave (como el glow CSS de la web)
    glow_img = glow_img.filter(ImageFilter.GaussianBlur(s(4)))
    img = ImageChops.screen(img, ImageChops.multiply(glow_img, Image.new("RGB", glow_img.size, (110, 110, 110))))
    return img.resize((W, H), Image.LANCZOS)


# ---------------------------------------------------------------- datos
def fetch_state():
    try:
        with urllib.request.urlopen(STATE_URL, timeout=8) as r:
            return json.load(r)
    except Exception as e:
        print(f"[broker-panel] sin datos: {e!r}", file=sys.stderr, flush=True)
        return None


class Poller(threading.Thread):
    """Lee /api/state en segundo plano para que la animación no se pare."""

    def __init__(self, every):
        super().__init__(daemon=True)
        self.every, self.state, self.last_ok = every, None, 0.0

    def run(self):
        while True:
            t = time.time()
            st = fetch_state()
            if st is not None:
                self.state, self.last_ok = st, time.time()
            time.sleep(max(0.2, self.every - (time.time() - t)))

    def online(self):
        return time.time() - self.last_ok < float(os.environ.get("BROKER_STALE_S", "20"))


def main():
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    from library.lcd.lcd_comm_rev_a import LcdCommRevA, Orientation  # noqa

    com = os.environ.get("LCD_PORT", "/dev/ttyACM0")
    lcd = LcdCommRevA(com_port=com, display_width=W, display_height=H)
    lcd.Reset()
    lcd.InitializeComm()
    lcd.Clear()
    lcd.SetOrientation(Orientation.PORTRAIT)
    lcd.SetBrightness(int(os.environ.get("LCD_BRIGHTNESS", "80")))

    period = float(os.environ.get("LCD_PERIOD_S", "1.0"))
    data_every = float(os.environ.get("BROKER_POLL_S", "2.0"))
    poller = Poller(data_every)
    poller.start()
    screen_on = True     # sigue el idle del host publicado por monitor-idle.service
    t0 = time.time()
    while True:
        tick = time.time()
        try:
            idle = False
            try:
                with open(IDLE_FILE) as f:
                    idle = f.read().strip() == "1"
            except Exception:
                pass
            if idle and screen_on:
                lcd.ScreenOff()
                screen_on = False
            elif not idle and not screen_on:
                lcd.ScreenOn()
                screen_on = True
            if screen_on:
                online = poller.online()
                lcd.DisplayPILImage(render(poller.state if online else None, tick - t0, online))
        except KeyboardInterrupt:
            break
        except Exception as e:
            print(f"[broker-panel] error: {e!r}", file=sys.stderr, flush=True)
        time.sleep(max(0.05, period - (time.time() - tick)))


if __name__ == "__main__":
    if len(sys.argv) >= 3 and sys.argv[1] == "--preview":
        src = sys.argv[3] if len(sys.argv) > 3 else None
        st = json.load(open(src)) if src else fetch_state()
        render(st, float(os.environ.get("T", "1.3"))).save(sys.argv[2])
        print("ok", sys.argv[2])
    else:
        main()
