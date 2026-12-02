"""Okno z informacją o ofertach, które nie należą do żadnej grupy dubli (i dlaczego)."""
from __future__ import annotations

import tkinter as tk
from tkinter import ttk

from niezbednik.modules.deduplikacja.offer_text import describe_all
from niezbednik.ui import theme


class OfferInfoDialog(tk.Toplevel):
    def __init__(self, parent, diags: list, total: int | None = None):
        super().__init__(parent)
        self.title("Oferta poza grupami dubli" if len(diags) == 1 else "Oferty poza grupami dubli")
        self.configure(bg=theme.CONTENT_BG)
        self.transient(parent.winfo_toplevel())
        self.geometry("860x560")
        self.minsize(560, 360)

        frame = ttk.Frame(self, style="Card.TFrame", padding=14)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        text_frame = ttk.Frame(frame, style="Card.TFrame")
        text_frame.pack(fill="both", expand=True)
        self.text = tk.Text(text_frame, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1,
                            padx=10, pady=8)
        theme.style_text(self.text)
        scroll = ttk.Scrollbar(text_frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        content = describe_all(diags, total)
        self.text.insert("1.0", content)
        self.text.tag_configure("bad", foreground=theme.BAD, font=("Segoe UI", 10, "bold"))
        self.text.tag_configure("good", foreground=theme.GOOD, font=("Segoe UI", 10, "bold"))
        self._tag("WYNIK: oferta NIE", "bad")
        self._tag("WYNIK: oferta należy", "good")
        self.text.configure(state="disabled")

        buttons = ttk.Frame(frame, style="Card.TFrame")
        buttons.pack(fill="x", pady=(10, 0))
        ttk.Button(buttons, text="Zamknij", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Kopiuj treść", command=lambda: self._copy(content)).pack(side="right", padx=6)

    def _tag(self, prefix: str, tag: str):
        start = "1.0"
        while True:
            pos = self.text.search(prefix, start, stopindex="end")
            if not pos:
                break
            self.text.tag_add(tag, pos, f"{pos} lineend")
            start = f"{pos} lineend"

    def _copy(self, content: str):
        self.clipboard_clear()
        self.clipboard_append(content)
        self.update_idletasks()
