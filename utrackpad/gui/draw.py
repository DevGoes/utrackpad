"""Utilitários de desenho com Gsk (renderização nativa do GTK 4, sem cairo)."""

import math

import gi

gi.require_version("Gtk", "4.0")
gi.require_version("Gsk", "4.0")
gi.require_version("Graphene", "1.0")
from gi.repository import Gdk, Graphene, Gsk, Pango  # noqa: E402

# Paleta do utrackpad: grafite neutro com um único destaque azul
ACCENT_DEEP = (0.055, 0.498, 0.749)  # #0e7fbf
ACCENT = (0.102, 0.659, 0.933)       # #1aa8ee
ACCENT_HI = (0.424, 0.792, 0.969)    # #6ccaf7
GREEN = (0.204, 0.827, 0.600)    # #34d399
AMBER = (0.984, 0.749, 0.141)    # #fbbf24
RED = (0.973, 0.443, 0.443)      # #f87171
TEXT = (0.945, 0.949, 0.957)
MUTED = (0.604, 0.612, 0.639)


def rgba(c, a=1.0):
    col = Gdk.RGBA()
    col.red, col.green, col.blue = c[0], c[1], c[2]
    col.alpha = a
    return col


def mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def rect(x, y, w, h):
    return Graphene.Rect().init(x, y, w, h)


def point(x, y):
    return Graphene.Point().init(x, y)


def rrect(x, y, w, h, radius):
    rr = Gsk.RoundedRect()
    rr.init_from_rect(rect(x, y, w, h), radius)
    return rr


def stops(*pairs):
    out = []
    for offset, color in pairs:
        s = Gsk.ColorStop()
        s.offset = offset
        s.color = color
        out.append(s)
    return out


# A API de caminhos (Gsk.PathBuilder / append_stroke) só existe a partir do GTK 4.14
# (Ubuntu 24.04). Em GTK mais antigo, as linhas viram segmentos retangulares com
# pontas arredondadas, desenhados com primitivas que existem desde o GTK 4.0.
HAS_PATHS = hasattr(Gsk, "PathBuilder") and hasattr(Gsk, "Stroke")


def stroke(width, round_cap=True):
    st = Gsk.Stroke.new(width)
    if round_cap:
        st.set_line_cap(Gsk.LineCap.ROUND)
        st.set_line_join(Gsk.LineJoin.ROUND)
    return st


def circle(snap, x, y, r, color):
    snap.push_rounded_clip(rrect(x - r, y - r, 2 * r, 2 * r, r))
    snap.append_color(color, rect(x - r, y - r, 2 * r, 2 * r))
    snap.pop()


def glow_dot(snap, x, y, r, c1=ACCENT_DEEP, c2=ACCENT, alpha=1.0, glow=True):
    """Ponto luminoso com gradiente e halo."""
    dot = rrect(x - r, y - r, 2 * r, 2 * r, r)
    if glow:
        g = r * 3.0
        snap.append_radial_gradient(rect(x - g, y - g, 2 * g, 2 * g), point(x, y), g, g, 0.0, 1.0,
                                    stops((0.0, rgba(c2, 0.55 * alpha)), (0.35, rgba(c2, 0.22 * alpha)),
                                          (1.0, rgba(c2, 0.0))))
    snap.push_rounded_clip(dot)
    snap.append_linear_gradient(rect(x - r, y - r, 2 * r, 2 * r), point(x - r, y - r), point(x + r, y + r),
                                stops((0.0, rgba(c1, alpha)), (1.0, rgba(c2, alpha))))
    snap.pop()
    snap.append_border(dot, [1.5] * 4, [rgba((1, 1, 1), 0.75 * alpha)] * 4)


def _segment(snap, x1, y1, x2, y2, color, width):
    length = math.hypot(x2 - x1, y2 - y1)
    if length < 0.01:
        return
    snap.save()
    snap.translate(point(x1, y1))
    snap.rotate(math.degrees(math.atan2(y2 - y1, x2 - x1)))
    h = width / 2.0
    snap.push_rounded_clip(rrect(-h, -h, length + width, width, h))
    snap.append_color(color, rect(-h, -h, length + width, width))
    snap.pop()
    snap.restore()


def _polyline(snap, pts, color, width):
    """Desenha a linha numa camada com opacidade para as juntas não escurecerem."""
    alpha = color.alpha
    solid = Gdk.RGBA()
    solid.red, solid.green, solid.blue, solid.alpha = color.red, color.green, color.blue, 1.0
    snap.push_opacity(alpha)
    for (ax, ay), (bx, by) in zip(pts, pts[1:]):
        _segment(snap, ax, ay, bx, by, solid, width)
    snap.pop()


def arrow(snap, x1, y1, x2, y2, color, width=2.2, head=7.0):
    dx, dy = x2 - x1, y2 - y1
    length = math.hypot(dx, dy) or 1.0
    ux, uy = dx / length, dy / length
    px, py = -uy, ux
    h1 = (x2 - ux * head + px * head * 0.7, y2 - uy * head + py * head * 0.7)
    h2 = (x2 - ux * head - px * head * 0.7, y2 - uy * head - py * head * 0.7)
    if not HAS_PATHS:
        alpha = color.alpha
        solid = Gdk.RGBA()
        solid.red, solid.green, solid.blue, solid.alpha = color.red, color.green, color.blue, 1.0
        snap.push_opacity(alpha)
        _segment(snap, x1, y1, x2, y2, solid, width)
        _segment(snap, h1[0], h1[1], x2, y2, solid, width)
        _segment(snap, x2, y2, h2[0], h2[1], solid, width)
        snap.pop()
        return
    b = Gsk.PathBuilder.new()
    b.move_to(x1, y1)
    b.line_to(x2, y2)
    b.move_to(*h1)
    b.line_to(x2, y2)
    b.line_to(*h2)
    snap.append_stroke(b.to_path(), stroke(width), color)


def arc(snap, cx, cy, r, start_deg, sweep_deg, color, width):
    """Arco no sentido horário a partir de start_deg (0° = direita, 90° = baixo)."""
    if not HAS_PATHS:
        if abs(sweep_deg) >= 359.9:
            # Anel: disco externo recortado, menos o miolo, via borda arredondada.
            ro = r + width / 2.0
            ring = rrect(cx - ro, cy - ro, 2 * ro, 2 * ro, ro)
            snap.append_border(ring, [width] * 4, [color] * 4)
            return
        n = max(8, int(abs(sweep_deg) / 6))
        pts = []
        for i in range(n + 1):
            a = math.radians(start_deg + sweep_deg * i / n)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
        _polyline(snap, pts, color, width)
        return
    if abs(sweep_deg) >= 359.9:
        b = Gsk.PathBuilder.new()
        b.add_circle(point(cx, cy), r)
        snap.append_stroke(b.to_path(), stroke(width), color)
        return
    a0 = math.radians(start_deg)
    a1 = math.radians(start_deg + sweep_deg)
    b = Gsk.PathBuilder.new()
    b.move_to(cx + r * math.cos(a0), cy + r * math.sin(a0))
    b.svg_arc_to(r, r, 0, abs(sweep_deg) > 180, sweep_deg > 0, cx + r * math.cos(a1), cy + r * math.sin(a1))
    snap.append_stroke(b.to_path(), stroke(width), color)


def text(widget, snap, txt, cx, cy, size, color, weight="", family="Noto Sans", align="center"):
    layout = widget.create_pango_layout(txt)
    layout.set_font_description(Pango.FontDescription.from_string(f"{family} {weight} {size}"))
    tw, th = layout.get_pixel_size()
    x = cx - tw / 2 if align == "center" else cx
    snap.save()
    snap.translate(point(x, cy - th / 2))
    snap.append_layout(layout, color)
    snap.restore()
    return tw, th


def ease(t):
    return 0.5 - 0.5 * math.cos(math.pi * max(0.0, min(1.0, t)))
