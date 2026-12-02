"""Pasek w prawym górnym rogu: tryb bezpieczny (blokada internetu) i motyw jasny/ciemny."""
from __future__ import annotations

import tkinter as tk

from PIL import Image, ImageDraw, ImageTk

from niezbednik.core import network
from niezbednik.ui import theme

SAFE_GREEN = (22, 163, 74, 255)
OPEN_AMBER = (217, 119, 6, 255)
WHITE = (255, 255, 255, 255)


def _shield(size: int, safe: bool) -> Image.Image:
    s = size * 4  # rysujemy większy obraz i zmniejszamy - gładkie krawędzie
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    color = SAFE_GREEN if safe else OPEN_AMBER
    m = s * 0.08
    top, mid = m, s * 0.55
    d.polygon([(s / 2, top), (s - m, top + s * 0.14), (s - m, mid), (s / 2, s - m), (m, mid), (m, top + s * 0.14)],
              fill=color)
    w = max(2, int(s * 0.06))
    if safe:  # kłódka
        bx0, by0, bx1, by1 = s * 0.33, s * 0.42, s * 0.67, s * 0.70
        d.rounded_rectangle([bx0, by0, bx1, by1], radius=s * 0.04, fill=WHITE)
        d.arc([s * 0.38, s * 0.24, s * 0.62, s * 0.52], 180, 360, fill=WHITE, width=w)
        d.line([(s * 0.38, s * 0.38), (s * 0.38, s * 0.44)], fill=WHITE, width=w)
        d.line([(s * 0.62, s * 0.38), (s * 0.62, s * 0.44)], fill=WHITE, width=w)
    else:  # glob (internet dostępny)
        c0, c1 = (s * 0.30, s * 0.26), (s * 0.70, s * 0.66)
        d.ellipse([*c0, *c1], outline=WHITE, width=w)
        d.ellipse([s * 0.42, s * 0.26, s * 0.58, s * 0.66], outline=WHITE, width=max(1, w // 2))
        d.line([(s * 0.30, s * 0.46), (s * 0.70, s * 0.46)], fill=WHITE, width=max(1, w // 2))
    return img.resize((size, size), Image.LANCZOS)


def _theme_icon(size: int, dark_now: bool) -> Image.Image:
    s = size * 4
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    if dark_now:  # pokazujemy słońce = przełącz na jasny
        col = (250, 204, 21, 255)
        d.ellipse([s * 0.3, s * 0.3, s * 0.7, s * 0.7], fill=col)
        import math
        for i in range(8):
            a = i * math.pi / 4
            r0, r1 = s * 0.38, s * 0.48
            d.line([(s / 2 + r0 * math.cos(a), s / 2 + r0 * math.sin(a)),
                    (s / 2 + r1 * math.cos(a), s / 2 + r1 * math.sin(a))], fill=col, width=int(s * 0.06))
    else:  # księżyc = przełącz na ciemny
        col = (71, 85, 105, 255)
        d.ellipse([s * 0.18, s * 0.18, s * 0.82, s * 0.82], fill=col)
        d.ellipse([s * 0.38, s * 0.08, s * 0.98, s * 0.68], fill=(0, 0, 0, 0))
    return img.resize((size, size), Image.LANCZOS)


class Tooltip:
    """Dymek pokazywany po najechaniu kursorem."""

    def __init__(self, widget, text_func, width: int = 470):
        self.widget = widget
        self.text_func = text_func
        self.width = width
        self.tip = None
        self.job = None
        widget.bind("<Enter>", self._schedule, add="+")
        widget.bind("<Leave>", self.hide, add="+")
        widget.bind("<ButtonPress>", self.hide, add="+")

    def _schedule(self, _event=None):
        self._cancel()
        self.job = self.widget.after(350, self.show)

    def _cancel(self):
        if self.job:
            self.widget.after_cancel(self.job)
            self.job = None

    def show(self):
        self.hide()
        tip = tk.Toplevel(self.widget)
        tip.wm_overrideredirect(True)
        try:
            tip.attributes("-topmost", True)
        except tk.TclError:
            pass
        label = tk.Label(tip, text=self.text_func(), justify="left", bg=theme.color("TIP_BG"),
                         fg=theme.color("TIP_FG"), font=(theme.FAMILY, 9), wraplength=self.width,
                         padx=12, pady=10)
        label.pack()
        tip.update_idletasks()
        w = tip.winfo_reqwidth()
        x = self.widget.winfo_rootx() + self.widget.winfo_width() - w
        y = self.widget.winfo_rooty() + self.widget.winfo_height() + 6
        x = max(4, min(x, self.widget.winfo_screenwidth() - w - 4))
        tip.geometry(f"+{x}+{y}")
        self.tip = tip

    def hide(self, _event=None):
        self._cancel()
        if self.tip is not None:
            self.tip.destroy()
            self.tip = None


class TopBar(tk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, bg=theme.CONTENT_BG, cursor="hand2")
        self.app = app
        scale = max(1.0, float(self.tk.call("tk", "scaling")) / (96 / 72))
        self.size = int(22 * scale)
        self.images = {}

        self.reset_btn = tk.Label(self, text="⟲ Resetuj", bg=theme.CONTENT_BG, cursor="hand2",
                                  font=(theme.FAMILY, 9, "bold"))
        self.reset_btn.pack(side="left", padx=(0, 16))
        self.reset_btn.bind("<Button-1>", lambda _e: app.reset_view())
        Tooltip(self.reset_btn, lambda: "Resetuj: czyści wczytane pliki i wyniki tej funkcji, żeby zacząć od nowa "
                                        "na nowym pliku.", width=300)
        self.theme_btn = tk.Label(self, bg=theme.CONTENT_BG, cursor="hand2")
        self.theme_btn.pack(side="left", padx=(0, 14))
        self.theme_btn.bind("<Button-1>", lambda _e: app.toggle_theme())
        Tooltip(self.theme_btn, lambda: "Przełącz na motyw jasny" if theme.MODE == theme.DARK
                else "Przełącz na motyw ciemny", width=260)

        self.safe = tk.Frame(self, bg=theme.CONTENT_BG, cursor="hand2")
        self.safe.pack(side="left")
        self.safe_icon = tk.Label(self.safe, bg=theme.CONTENT_BG, cursor="hand2")
        self.safe_icon.pack(side="left")
        self.safe_text = tk.Label(self.safe, bg=theme.CONTENT_BG, font=(theme.FAMILY, 9, "bold"), cursor="hand2")
        self.safe_text.pack(side="left", padx=(6, 0))
        for w in (self.safe, self.safe_icon, self.safe_text):
            w.bind("<Button-1>", lambda _e: app.toggle_safe_mode())
        self.tooltips = [Tooltip(w, self._safe_tip) for w in (self.safe_icon, self.safe_text)]
        self.refresh()

    def _safe_tip(self) -> str:
        state = ("Stan: WŁĄCZONY. Program nie ma dostępu do internetu."
                 if network.is_offline() else "Stan: WYŁĄCZONY. Program może pobierać zdjęcia po kliknięciu „Porównaj”.")
        return state + "\n\n" + network.SAFE_MODE_INFO

    def set_reset_visible(self, visible: bool) -> None:
        if visible and not self.reset_btn.winfo_ismapped():
            self.reset_btn.pack(side="left", padx=(0, 16), before=self.theme_btn)
        elif not visible:
            self.reset_btn.pack_forget()

    def refresh(self):
        safe = network.is_offline()
        dark = theme.MODE == theme.DARK
        key = (safe, dark)
        if key not in self.images:
            self.images[key] = (ImageTk.PhotoImage(_shield(self.size, safe)),
                                ImageTk.PhotoImage(_theme_icon(self.size, dark)))
        shield, moon = self.images[key]
        bg = theme.CONTENT_BG
        self.configure(bg=bg)
        self.safe.configure(bg=bg)
        self.theme_btn.configure(image=moon, bg=bg)
        self.reset_btn.configure(bg=bg, fg=theme.color("ACCENT"))
        self.safe_icon.configure(image=shield, bg=bg)
        self.safe_text.configure(
            bg=bg, text="Tryb bezpieczny: włączony" if safe else "Tryb bezpieczny: wyłączony",
            fg=theme.color("GOOD") if safe else theme.color("WARNING"))
        for tip in self.tooltips:
            if tip.tip is not None:
                tip.show()
