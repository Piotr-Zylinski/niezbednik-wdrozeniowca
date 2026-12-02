"""Okno porównania zdjęć głównych ofert z grupy. Zdjęcia pobierane dopiero na żądanie."""
from __future__ import annotations

import io
import queue
import threading
import tkinter as tk
import urllib.request
from tkinter import ttk

from niezbednik.ui import theme

THUMB = 240
_CACHE: dict[str, object] = {}  # url -> PIL.Image (miniatura)
_LOCK = threading.Lock()


def fetch_thumbnail(urls: list[str]):
    """Pobiera pierwsze działające zdjęcie z listy adresów i zwraca miniaturę (PIL.Image)."""
    from PIL import Image

    from niezbednik.core import network

    if network.is_offline():
        raise network.OfflineError()
    last_error = None
    for url in urls:
        if not url:
            continue
        with _LOCK:
            if url in _CACHE:
                return _CACHE[url]
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"})
            with urllib.request.urlopen(req, timeout=12) as resp:
                data = resp.read(15 * 1024 * 1024)
            image = Image.open(io.BytesIO(data))
            image.load()
            if image.mode not in ("RGB", "RGBA"):
                image = image.convert("RGBA")
            image.thumbnail((THUMB, THUMB))
            with _LOCK:
                _CACHE[url] = image
            return image
        except Exception as exc:  # brak sieci, 404, nieobsługiwany format
            last_error = exc
    raise RuntimeError(str(last_error) if last_error else "brak adresu zdjęcia")


class ImageCompareWindow(tk.Toplevel):
    def __init__(self, parent, group):
        super().__init__(parent)
        self.title(f"Porównanie zdjęć: {group.target.name[:80]}")
        self.configure(bg=theme.CONTENT_BG)
        self.transient(parent.winfo_toplevel())
        self.results: queue.Queue = queue.Queue()
        self.photos = []  # referencje, żeby Tk nie usunął obrazków
        self.slots: dict[str, tk.Label] = {}

        ttk.Label(self, text="Zdjęcia główne ofert z grupy", style="Title.TLabel").pack(anchor="w", padx=16, pady=(12, 0))
        ttk.Label(self, text="Zielona ramka = oferta docelowa.", style="Subtitle.TLabel").pack(anchor="w", padx=16)

        grid = tk.Frame(self, bg=theme.CONTENT_BG)
        grid.pack(fill="both", expand=True, padx=12, pady=12)
        per_row = 4
        for i, offer in enumerate(group.offers):
            is_target = offer.id == group.target_id
            card = tk.Frame(grid, bg=theme.CARD_BG, highlightthickness=3,
                            highlightbackground=theme.TARGET_FG if is_target else theme.BORDER)
            card.grid(row=i // per_row, column=i % per_row, padx=6, pady=6, sticky="n")
            slot = tk.Label(card, text="Ładowanie…", width=THUMB // 8, height=THUMB // 18,
                            bg=theme.PHOTO_BG, fg=theme.MUTED)
            slot.pack(padx=6, pady=6)
            self.slots[offer.id] = slot
            role = "★ docelowa" if is_target else "do przeniesienia"
            tk.Label(card, text=f"{role}   ID {offer.id}", bg=theme.CARD_BG,
                     fg=theme.TARGET_FG if is_target else theme.TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=8)
            tk.Label(card, text=offer.name, bg=theme.CARD_BG, fg=theme.TEXT, wraplength=THUMB,
                     justify="left", font=("Segoe UI", 9)).pack(anchor="w", padx=8)
            price = "" if offer.price is None else f"{offer.price:.2f} zł"
            tk.Label(card, text=f"SKU {offer.sku or '–'}   ·   {price}", bg=theme.CARD_BG, fg=theme.MUTED,
                     font=("Segoe UI", 8)).pack(anchor="w", padx=8, pady=(0, 8))

            info = offer.main_image()
            urls = [info["url"], info["fallback"]]
            threading.Thread(target=self._load, args=(offer.id, urls), daemon=True).start()

        self.after(100, self._poll)

    def _load(self, offer_id, urls):
        try:
            self.results.put((offer_id, fetch_thumbnail(urls), None))
        except Exception as exc:
            self.results.put((offer_id, None, exc))

    def _poll(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                offer_id, image, error = self.results.get_nowait()
                slot = self.slots[offer_id]
                if image is None:
                    slot.configure(text=f"Brak zdjęcia\n({str(error)[:60]})", fg=theme.BAD)
                else:
                    from PIL import ImageTk

                    photo = ImageTk.PhotoImage(image)
                    self.photos.append(photo)
                    slot.configure(image=photo, text="", width=THUMB, height=THUMB)
        except queue.Empty:
            pass
        self.after(150, self._poll)
