"""Obrazki z kolorowymi znaczkami zgodności (zielony ptaszek / czerwony X / szary brak danych)."""
from __future__ import annotations

from PIL import Image, ImageDraw, ImageFont, ImageTk

GREEN = (22, 163, 74, 255)
RED = (220, 38, 38, 255)
GRAY = (148, 163, 184, 255)
TEXT = (51, 65, 85, 255)

_FONT_CANDIDATES = ["segoeui.ttf", "arial.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf"]


def _font(px: int):
    for name in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(name, px)
        except OSError:
            continue
    return ImageFont.load_default()


class BadgeRenderer:
    """Tworzy i zapamiętuje obrazki dla kombinacji wyników (max kilkaset wariantów)."""

    def __init__(self, fields: list[str], labels: dict[str, str], scale: float = 1.0, text_color=TEXT):
        self.text_color = text_color
        self.fields = fields
        self.labels = labels
        self.scale = max(scale, 1.0)
        self.font = _font(round(10 * self.scale))
        self.cache: dict[tuple, ImageTk.PhotoImage] = {}
        self.blank = None

    def _icon(self, draw: ImageDraw.ImageDraw, x: int, y: int, d: int, state: str) -> None:
        color = {"ok": GREEN, "diff": RED}.get(state, GRAY)
        draw.ellipse([x, y, x + d, y + d], fill=color)
        w = max(2, round(d / 7))
        if state == "ok":
            draw.line([(x + d * 0.25, y + d * 0.52), (x + d * 0.43, y + d * 0.70), (x + d * 0.76, y + d * 0.32)],
                      fill="white", width=w, joint="curve")
        elif state == "diff":
            m = d * 0.3
            draw.line([(x + m, y + m), (x + d - m, y + d - m)], fill="white", width=w)
            draw.line([(x + d - m, y + m), (x + m, y + d - m)], fill="white", width=w)
        else:
            draw.line([(x + d * 0.3, y + d / 2), (x + d * 0.7, y + d / 2)], fill="white", width=w)

    def width(self) -> int:
        return self._layout()[0]

    def _layout(self):
        s = self.scale
        d, gap, pad = round(12 * s), round(3 * s), round(7 * s)
        x = 0
        positions = []
        for f in self.fields:
            label = self.labels.get(f, f)
            tw = self.font.getlength(label)
            positions.append((f, label, x, x + tw + gap))
            x += tw + gap + d + pad
        return int(x), round(18 * s), d, positions

    def get(self, states: dict[str, str]) -> ImageTk.PhotoImage:
        key = tuple(states.get(f, "na") for f in self.fields)
        img = self.cache.get(key)
        if img is None:
            width, height, d, positions = self._layout()
            canvas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
            draw = ImageDraw.Draw(canvas)
            for (f, label, tx, ix), state in zip(positions, key):
                bbox = draw.textbbox((0, 0), label, font=self.font)
                draw.text((tx, (height - (bbox[3] - bbox[1])) / 2 - bbox[1]), label, font=self.font, fill=self.text_color)
                self._icon(draw, int(ix), (height - d) // 2, d, state)
            img = ImageTk.PhotoImage(canvas)
            self.cache[key] = img
        return img
