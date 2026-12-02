"""Zakładka Ustawienia."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import filedialog, ttk

from niezbednik.core.settings import settings_path
from niezbednik.ui import theme


class SettingsView(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="Content.TFrame", padding=(22, 18))
        self.settings = app.settings
        self.var_dir = tk.StringVar(value=self.settings.get("output_dir"))
        self.var_ask = tk.BooleanVar(value=self.settings.get("always_ask"))
        self.var_backup = tk.BooleanVar(value=self.settings.get("backup"))

        ttk.Label(self, text="Ustawienia", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self, text="Ustawienia zapisują się automatycznie.", style="Subtitle.TLabel").pack(anchor="w", pady=(0, 12))

        card = ttk.LabelFrame(self, text=" Zapisywanie wygenerowanych plików ", style="Card.TLabelframe", padding=14)
        card.pack(fill="x")
        ttk.Label(card, text="Domyślny folder zapisu:", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        entry = ttk.Entry(card, textvariable=self.var_dir, width=70)
        entry.grid(row=1, column=0, sticky="we", pady=(4, 0))
        entry.bind("<FocusOut>", lambda _e: self._save_dir())
        entry.bind("<Return>", lambda _e: self._save_dir())
        ttk.Button(card, text="Wybierz folder…", command=self._browse).grid(row=1, column=1, padx=(8, 0), pady=(4, 0))
        ttk.Button(card, text="Domyślny", command=self._reset).grid(row=1, column=2, padx=(6, 0), pady=(4, 0))
        ttk.Label(
            card, text="Puste pole = folder „wyniki” obok wczytanego pliku z ofertami.", style="Muted.TLabel",
        ).grid(row=2, column=0, columnspan=3, sticky="w", pady=(4, 10))
        ttk.Checkbutton(
            card, text="Zawsze pytaj, gdzie zapisać wygenerowany plik", variable=self.var_ask,
            style="Card.TCheckbutton", command=lambda: self.settings.set("always_ask", self.var_ask.get()),
        ).grid(row=3, column=0, columnspan=3, sticky="w")
        ttk.Label(
            card, text="Gdy wyłączone, plik zapisuje się od razu w domyślnym folderze z nazwą z datą i godziną.",
            style="Muted.TLabel",
        ).grid(row=4, column=0, columnspan=3, sticky="w", pady=(2, 0))
        ttk.Checkbutton(
            card, text="Razem z plikiem CSV zapisuj kopię (backup) z opisem zmian", variable=self.var_backup,
            style="Card.TCheckbutton", command=lambda: self.settings.set("backup", self.var_backup.get()),
        ).grid(row=5, column=0, columnspan=3, sticky="w", pady=(10, 0))
        ttk.Label(
            card, text="Plik *_backup.csv: która oferta trafiła na którą, z nazwami, SKU, EAN, cenami i statusami. "
                       "Ułatwia odwrócenie zmian.", style="Muted.TLabel",
        ).grid(row=6, column=0, columnspan=3, sticky="w", pady=(2, 0))
        card.columnconfigure(0, weight=1)

        card2 = ttk.LabelFrame(self, text=" Raport dla sprzedawcy ", style="Card.TLabelframe", padding=14)
        card2.pack(fill="x", pady=(12, 0))
        ttk.Label(card2, text="Podpis na końcu raportu:", style="Card.TLabel").pack(anchor="w")
        self.sig = tk.Text(card2, height=4, font=("Segoe UI", 10), relief="solid", borderwidth=1, padx=6, pady=4)
        theme.style_text(self.sig)
        theme.add_listener(lambda: theme.style_text(self.sig))
        self.sig.pack(fill="x", pady=(4, 0))
        self.sig.insert("1.0", self.settings.get("report_signature") or "")
        self.sig.bind("<FocusOut>", lambda _e: self.settings.set("report_signature", self.sig.get("1.0", "end").strip()))
        ttk.Label(card2, text="Przycisk „Wyślij sprzedawcy raport” otwiera szkic w domyślnym programie pocztowym "
                              "(ustawianym w Windows: Aplikacje domyślne → E-mail).", style="Muted.TLabel").pack(
            anchor="w", pady=(4, 0))

        ttk.Label(self, text=f"Plik ustawień: {settings_path()}", style="Status.TLabel").pack(anchor="w", pady=(10, 0))

    def _save_dir(self):
        self.settings.set("output_dir", self.var_dir.get().strip())

    def _browse(self):
        start = self.var_dir.get() or os.path.expanduser("~")
        path = filedialog.askdirectory(title="Wybierz domyślny folder zapisu", initialdir=start)
        if path:
            self.var_dir.set(os.path.normpath(path))
            self._save_dir()

    def _reset(self):
        self.var_dir.set("")
        self._save_dir()
