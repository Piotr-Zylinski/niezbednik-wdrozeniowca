"""Zakładka Porządek z ofertami."""
from __future__ import annotations

import os
import queue
import re
import threading
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from niezbednik.modules.porzadek import engine
from niezbednik.ui import theme
from niezbednik.ui.topbar import Tooltip

MODES = [
    (engine.MODE_SIMPLE, "Uproszczony"),
    (engine.MODE_STANDARD, "Standardowy"),
    (engine.MODE_ADVANCED, "Zaawansowany"),
]
MODE_NAMES = dict(MODES)
MODE_FILE = {engine.MODE_SIMPLE: "uproszczony", engine.MODE_STANDARD: "standardowy",
             engine.MODE_ADVANCED: "zaawansowany"}

STEPS = {
    engine.MODE_SIMPLE: (
        "Potrzebny tylko plik od sprzedawcy (plik A). Program tworzy CSV: externalId;archived, gdzie każda oferta "
        "z pliku A ma archived = false.\n"
        "Dalej, poza programem: 1) zarchiwizuj wszystkie oferty w sklepie, 2) wgraj plik CSV przez import CSV "
        "i uruchom utworzoną akcję, 3) opcjonalnie dezaktywuj oferty, odmroź je i wgraj plik źródłowy."
    ),
    engine.MODE_STANDARD: (
        "Potrzebny plik od sprzedawcy (plik A) i plik ze sklepu (plik E). Program łączy „ID oferty” z pliku A "
        "z „ID w sklepie” z pliku E i tworzy CSV: externalId;archived;status.\n"
        "• Produkty nieznajdujące się w pliku od sprzedawcy (plik A) będą miały ustawione: archived = true, "
        "status = inactive.\n"
        "• Produkty, które są w pliku od sprzedawcy (plik A) i w sklepie (plik E), będą miały ustawione: "
        "archived = false, status ustawiony zgodnie z plikiem od sprzedawcy (plik A).\n"
        "Dalej, poza programem: 1) wgraj plik CSV przez import CSV i uruchom akcję (ręczne archiwizowanie nie jest "
        "potrzebne), 2) na koniec odmroź oferty i wgraj plik źródłowy."
    ),
    engine.MODE_ADVANCED: (
        "Jak tryb standardowy, a dodatkowo wybrane kolumny (cena, ilość, nazwa…) z pliku sprzedawcy (plik A). "
        "Dane do dodatkowych kolumn pochodzą wyłącznie z pliku od sprzedawcy (plik A), nigdy z pliku ze sklepu "
        "(plik E). Produkty archiwizowane mają te kolumny puste (puste pole = bez zmiany).\n"
        "Dalej, poza programem: 1) wgraj plik CSV przez import CSV i uruchom akcję, 2) na koniec odmroź oferty "
        "i wgraj plik źródłowy."
    ),
}

WARNING_TIP = (
    "UWAGA\n"
    "Nie używaj tej funkcji, jeśli sprzedawca dodaje produkty samodzielnie (ręcznie) lub przez innego "
    "integratora niż RSS. Takich produktów nie ma w pliku od sprzedawcy (plik A), więc zostałyby zarchiwizowane "
    "(tryb standardowy i zaawansowany) albo pozostałyby zarchiwizowane po ręcznym archiwizowaniu wszystkich "
    "ofert (tryb uproszczony)."
)
PROTECT_TIP = (
    "Produkty, których źródło pochodzenia w pliku ze sklepu (plik E) jest inne niż RSS (np. dodane ręcznie albo "
    "przez innego integratora), nie trafią do pliku CSV, więc nie zostaną zarchiwizowane ani zmienione."
)
TESTING_TIP = (
    "W trakcie testów: format tego pola w sklepie nie jest jeszcze potwierdzony. Dane z pliku A mogą nie zostać "
    "przyjęte przy imporcie albo nie zmienić tego pola. Sprawdź wynik na kilku ofertach, zanim użyjesz tej "
    "kolumny dla całego sklepu."
)
NAME_TIP = (
    "Automatyczna: porzadek_<tryb>_<data>.csv (przy kilku plikach z dopiskiem _1z3, _2z3…).\n"
    "Własna: po kliknięciu „Generuj plik CSV” wpiszesz nazwę dla każdego pliku."
)
OUTCOME_TIP = (
    "Status po wgraniu pliku i operacji\n"
    "Archiw.: ✓ nie zostanie zarchiwizowana, ✗ zostanie zarchiwizowana.\n"
    "Status: ✓ active, ✗ inactive.\n"
    "Pozostałe pola: ✓ pole zostanie zmienione (wartość z pliku A inna niż w sklepie), ✗ brak wartości w pliku A "
    "(pole bez zmian), szara kreska: kolumna niewybrana albo wartość taka sama jak w sklepie.\n"
    "Kliknij ID zewnętrzne (externalId), aby skopiować je do schowka."
)
PREVIEW_LIMIT = 500
KIND_TEXT = {
    "match": "w plikach A i E",
    "shop_only": "tylko w pliku E: archiwizacja",
    "source": "z pliku A",
}
BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|]')


def _num(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _short(text: str, limit: int = 70) -> str:
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


class NamesDialog(tk.Toplevel):
    """Okno z polami na własne nazwy plików wyjściowych."""

    def __init__(self, parent, defaults: list[str], counts: list[int]):
        super().__init__(parent)
        self.title("Własna nazwa pliku" if len(defaults) == 1 else "Własne nazwy plików")
        self.configure(bg=theme.CONTENT_BG)
        self.transient(parent.winfo_toplevel())
        self.resizable(True, False)
        self.result: list[str] | None = None
        frame = ttk.Frame(self, style="Card.TFrame", padding=16)
        frame.pack(fill="both", expand=True, padx=10, pady=10)
        info = "Wpisz nazwę pliku." if len(defaults) == 1 else (
            f"Wynik zostanie podzielony na {len(defaults)} pliki (maks. {_num(engine.MAX_ROWS)} ofert w pliku). "
            "Wpisz nazwę dla każdego z nich.")
        ttk.Label(frame, text=info, style="Card.TLabel", wraplength=520, justify="left").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 10))
        self.vars = []
        for i, (name, count) in enumerate(zip(defaults, counts), start=1):
            var = tk.StringVar(value=name[:-4] if name.lower().endswith(".csv") else name)
            self.vars.append(var)
            label = f"Plik {i} ({_num(count)} wierszy):" if len(defaults) > 1 else f"Plik ({_num(count)} wierszy):"
            ttk.Label(frame, text=label, style="Card.TLabel").grid(row=i, column=0, sticky="w", pady=3)
            entry = ttk.Entry(frame, textvariable=var, width=52)
            entry.grid(row=i, column=1, sticky="ew", padx=8, pady=3)
            ttk.Label(frame, text=".csv", style="Muted.TLabel").grid(row=i, column=2, sticky="w")
            if i == 1:
                entry.focus_set()
                entry.select_range(0, "end")
        frame.columnconfigure(1, weight=1)
        buttons = ttk.Frame(frame, style="Card.TFrame")
        buttons.grid(row=len(defaults) + 1, column=0, columnspan=3, sticky="e", pady=(12, 0))
        ttk.Button(buttons, text="Anuluj", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Zapisz", style="Accent.TButton", command=self._ok).pack(side="right", padx=6)
        self.bind("<Return>", lambda _e: self._ok())
        self.bind("<Escape>", lambda _e: self.destroy())
        self.update_idletasks()
        top = parent.winfo_toplevel()
        x = top.winfo_rootx() + max(0, (top.winfo_width() - self.winfo_reqwidth()) // 2)
        y = top.winfo_rooty() + max(0, (top.winfo_height() - self.winfo_reqheight()) // 3)
        self.geometry(f"+{x}+{y}")
        self.grab_set()

    def _ok(self):
        names = []
        for i, var in enumerate(self.vars, start=1):
            name = var.get().strip()
            if name.lower().endswith(".csv"):
                name = name[:-4].strip()
            if not name:
                messagebox.showwarning("Nazwa pliku", f"Wpisz nazwę pliku {i}.", parent=self)
                return
            if BAD_NAME_CHARS.search(name):
                messagebox.showwarning("Nazwa pliku", f"Nazwa pliku {i} zawiera niedozwolony znak "
                                                      '(\\ / : * ? " < > |).', parent=self)
                return
            names.append(name + ".csv")
        if len({n.lower() for n in names}) != len(names):
            messagebox.showwarning("Nazwa pliku", "Każdy plik musi mieć inną nazwę.", parent=self)
            return
        self.result = names
        self.destroy()


class OrderView(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="Content.TFrame")
        self.app = app
        self.settings = app.settings
        self.jobs: queue.Queue = queue.Queue()
        self.sources: dict[str, list[engine.SourceOffer]] = {}  # ścieżka -> oferty (w kolejności dodania)
        self.shop_path: str | None = None
        self.shop: list[engine.ShopProduct] | None = None
        self.plan: engine.Plan | None = None
        self.busy = 0
        self.badges = None
        self._filter_job = None

        self.var_mode = tk.StringVar(value=engine.MODE_STANDARD)
        self.var_protect = tk.BooleanVar(value=True)
        self.var_shop = tk.StringVar(value="Nie wybrano pliku")
        self.var_status = tk.StringVar(value="Dodaj plik od sprzedawcy (plik A), aby rozpocząć.")
        self.var_summary = tk.StringVar(value="")
        self.var_note = tk.StringVar(value="")
        self.filter_vars: dict[str, tk.BooleanVar] = {}
        self.filter_checks: dict[str, ttk.Checkbutton] = {}
        self.var_steps = tk.StringVar(value="")
        self.var_name_mode = tk.StringVar(value="auto")
        self.var_find = tk.StringVar(value="")
        self.var_find_info = tk.StringVar(value="")
        self.extra_vars = {key: tk.BooleanVar(value=default) for key, _l, default, _t in engine.EXTRA_COLUMNS}

        self._build()
        self._init_badges()
        theme.add_listener(self._theme_changed)
        self._mode_changed()
        self.after(100, self._poll_jobs)

    # ------------------------------------------------------------------ układ
    def _build_scroll(self):
        """Cała zakładka w przewijanym obszarze: gdy okno jest za niskie, pojawia się pasek przewijania,
        a podgląd nigdy nie jest zgnieciony do zera."""
        self.canvas = tk.Canvas(self, highlightthickness=0, borderwidth=0, bg=theme.CONTENT_BG)
        self.vscroll = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self._on_scroll_set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.body = ttk.Frame(self.canvas, style="Content.TFrame", padding=(22, 16))
        self._body_win = self.canvas.create_window(0, 0, window=self.body, anchor="nw")
        self.canvas.bind("<Configure>", lambda _e: self._fit_body())
        self.body.bind("<Configure>", lambda _e: self._fit_body())
        self.bind_all("<MouseWheel>", self._on_wheel, add="+")

    def _on_scroll_set(self, first, last):
        self.vscroll.set(first, last)
        if float(first) <= 0.0 and float(last) >= 1.0:
            self.vscroll.pack_forget()
        elif not self.vscroll.winfo_ismapped():
            self.vscroll.pack(side="right", fill="y", before=self.canvas)

    def _schedule_fit(self):
        """Po każdej zmianie treści (zawijany tekst, karta kolumn) dopasowuje wysokość przewijanego obszaru."""
        if getattr(self, "_fit_job", None) is None and hasattr(self, "canvas"):
            self._fit_job = self.after(30, self._fit_body)

    def _fit_body(self):
        self._fit_job = None
        if not self.winfo_exists():
            return
        width = self.canvas.winfo_width()
        height = max(self.canvas.winfo_height(), self.body.winfo_reqheight())
        self.canvas.itemconfigure(self._body_win, width=width, height=height)
        self.canvas.configure(scrollregion=(0, 0, width, height))

    def _on_wheel(self, event):
        if not self.winfo_exists() or not self.winfo_ismapped():
            return
        widget = event.widget
        if not isinstance(widget, tk.Misc) or str(widget).find(str(self)) != 0:
            return
        if isinstance(widget, ttk.Treeview) or str(widget).startswith(str(self.preview)):
            return  # podgląd przewija się sam
        if self.body.winfo_reqheight() > self.canvas.winfo_height():
            self.canvas.yview_scroll(int(-event.delta / 120) or (-1 if event.delta > 0 else 1), "units")

    def _build(self):
        self._build_scroll()
        ttk.Label(self.body, text="Porządek z ofertami", style="Title.TLabel").pack(anchor="w")
        ttk.Label(self.body, text="Plik CSV, który porządkuje oferty w sklepie na podstawie pliku od sprzedawcy "
                             "(archiwizacja, status i wybrane pola).", style="Subtitle.TLabel").pack(anchor="w", pady=(2, 12))

        top = ttk.Frame(self.body, style="Content.TFrame")
        top.pack(fill="x")
        top.columnconfigure(0, weight=1, uniform="top")
        top.columnconfigure(1, weight=1, uniform="top")

        # --- tryb
        mode = ttk.LabelFrame(top, text="Tryb", style="Card.TLabelframe", padding=12)
        mode.grid(row=0, column=0, sticky="nsew", padx=(0, 8))
        row = ttk.Frame(mode, style="Card.TFrame")
        row.pack(fill="x")
        for key, label in MODES:
            ttk.Radiobutton(row, text=label, value=key, variable=self.var_mode, style="Card.TRadiobutton",
                            command=self._mode_changed).pack(side="left", padx=(0, 16))
        warn = ttk.Label(row, text="⚠ Kiedy nie używać?", style="Warn.TLabel", cursor="hand2")
        warn.pack(side="right")
        Tooltip(warn, lambda: WARNING_TIP, width=420)
        self.steps_label = ttk.Label(mode, textvariable=self.var_steps, style="Muted.TLabel", justify="left",
                                     wraplength=560)
        self.steps_label.pack(fill="x", pady=(10, 0))
        mode.bind("<Configure>", lambda e: self.steps_label.configure(wraplength=max(300, e.width - 30)))

        # --- pliki: A (od sprzedawcy) i E (ze sklepu)
        files = ttk.LabelFrame(top, text="Pliki", style="Card.TLabelframe", padding=12)
        files.grid(row=0, column=1, sticky="nsew", padx=(8, 0))

        ttk.Label(files, text="Plik od sprzedawcy (plik A)", style="Head.TLabel").pack(anchor="w")
        ttk.Label(files, text="Eksport ofert sprzedawcy z platformy sprzedażowej. Można dodać kilka plików.",
                  style="Muted.TLabel").pack(anchor="w")
        head = ttk.Frame(files, style="Card.TFrame")
        head.pack(fill="x", pady=(6, 0))
        self.btn_add = ttk.Button(head, text="Dodaj plik od sprzedawcy (plik A)…", command=self.choose_sources)
        self.btn_add.pack(side="left")
        self.btn_remove = ttk.Button(head, text="Usuń zaznaczony", command=self.remove_source)
        self.btn_remove.pack(side="left", padx=6)
        self.btn_clear = ttk.Button(head, text="Wyczyść listę", command=self.clear_sources)
        self.btn_clear.pack(side="left")
        self.src_tree = ttk.Treeview(files, columns=("file", "count"), show="headings", height=2,
                                     selectmode="browse")
        self.src_tree.heading("file", text="Plik A", anchor="w")
        self.src_tree.heading("count", text="Ofert", anchor="e")
        self.src_tree.column("file", width=380, anchor="w")
        self.src_tree.column("count", width=80, anchor="e", stretch=False)
        self.src_tree.pack(fill="x", pady=(6, 0))

        ttk.Separator(files).pack(fill="x", pady=10)
        self.lbl_shop_head = ttk.Label(files, text="Plik ze sklepu (plik E)", style="Head.TLabel")
        self.lbl_shop_head.pack(anchor="w")
        self.lbl_shop_info = ttk.Label(files, text="Eksport produktów sklepu. Potrzebny w trybie standardowym "
                                                   "i zaawansowanym.", style="Muted.TLabel")
        self.lbl_shop_info.pack(anchor="w")
        shop = ttk.Frame(files, style="Card.TFrame")
        shop.pack(fill="x", pady=(6, 0))
        self.btn_shop = ttk.Button(shop, text="Dodaj plik ze sklepu (plik E)…", command=self.choose_shop)
        self.btn_shop.pack(side="left")
        self.lbl_shop = ttk.Label(shop, textvariable=self.var_shop, style="Muted.TLabel")
        self.lbl_shop.pack(side="left", padx=(10, 0))
        self.chk_protect = ttk.Checkbutton(files, text="Nie zmieniaj produktów spoza RSS (zalecane)",
                                           variable=self.var_protect, style="Card.TCheckbutton",
                                           command=self._recompute)
        self.chk_protect.pack(anchor="w", pady=(8, 0))
        Tooltip(self.chk_protect, lambda: PROTECT_TIP, width=420)

        # --- kolumny dodatkowe (tryb zaawansowany)
        self.extra_card = ttk.LabelFrame(self.body, text="Dodatkowe kolumny (z pliku sprzedawcy, plik A)",
                                         style="Card.TLabelframe", padding=12)
        grid = ttk.Frame(self.extra_card, style="Card.TFrame")
        grid.pack(fill="x")
        for i, (key, label, _default, tip) in enumerate(engine.EXTRA_COLUMNS):
            cell = ttk.Frame(grid, style="Card.TFrame")
            cell.grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 18), pady=2)
            chk = ttk.Checkbutton(cell, text=f"{label} ({key})", variable=self.extra_vars[key],
                                  style="Card.TCheckbutton", command=self._extra_changed)
            chk.pack(side="left")
            Tooltip(chk, lambda t=tip: t, width=380)
            if key in engine.TESTING_KEYS:
                lbl = ttk.Label(cell, text="(w trakcie testów)", style="Testing.TLabel")
                lbl.pack(side="left", padx=(2, 0))
                Tooltip(lbl, lambda: TESTING_TIP, width=380)
        ttk.Label(self.extra_card, text="Pole puste w pliku od sprzedawcy (plik A) = bez zmiany w sklepie. "
                                        "Ceny zawsze z kropką (np. 13.50).", style="Muted.TLabel").pack(anchor="w", pady=(6, 0))

        # --- podgląd
        self.prev = ttk.LabelFrame(self.body, text="Podgląd pliku CSV", style="Card.TLabelframe", padding=8)
        self._build_filters()
        find = ttk.Frame(self.prev, style="Card.TFrame")
        find.grid(row=1, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(find, text="Szukaj po ID zewnętrznym (externalId):", style="Card.TLabel").pack(side="left")
        self.find_entry = ttk.Entry(find, textvariable=self.var_find, width=28)
        self.find_entry.pack(side="left", padx=8)
        self.find_entry.bind("<KeyRelease>", lambda _e: self._schedule_filter())
        self.find_entry.bind("<Return>", lambda _e: self._refresh_preview())
        ttk.Button(find, text="Wyczyść", command=self._clear_find).pack(side="left")
        ttk.Label(find, textvariable=self.var_find_info, style="Muted.TLabel").pack(side="left", padx=10)
        legend = ttk.Label(find, text="ⓘ Co oznaczają znaczki?", style="Muted.TLabel", cursor="hand2")
        legend.pack(side="right")
        Tooltip(legend, lambda: OUTCOME_TIP, width=460)

        self.preview = ttk.Treeview(self.prev, show="tree headings", height=10)
        ys = ttk.Scrollbar(self.prev, orient="vertical", command=self.preview.yview)
        xs = ttk.Scrollbar(self.prev, orient="horizontal", command=self.preview.xview)
        self.preview.configure(yscrollcommand=ys.set, xscrollcommand=xs.set)
        self.preview.grid(row=2, column=0, sticky="nsew")
        ys.grid(row=2, column=1, sticky="ns")
        xs.grid(row=3, column=0, sticky="ew")
        self.prev.rowconfigure(2, weight=1)
        self.preview.bind("<ButtonRelease-1>", self._on_preview_click)
        self.preview.bind("<Motion>", self._on_preview_motion)
        self.prev.columnconfigure(0, weight=1)

        # --- podsumowanie i przyciski (na dole)
        self.action = ttk.Frame(self.body, style="Card.TFrame", padding=12)
        self.btn_generate = ttk.Button(self.action, text="Generuj plik CSV", style="Accent.TButton",
                                       command=self.generate)
        self.btn_generate.pack(side="right")
        self.btn_source_only = ttk.Button(self.action, text="Zapisz listę nowych ofert",
                                          command=self.save_source_only)
        self.btn_source_only.pack(side="right", padx=8)
        names = ttk.Frame(self.action, style="Card.TFrame")
        names.pack(side="right", padx=(0, 16))
        lbl_names = ttk.Label(names, text="Nazwa pliku:", style="Card.TLabel")
        lbl_names.pack(anchor="w")
        Tooltip(lbl_names, lambda: NAME_TIP, width=380)
        ttk.Radiobutton(names, text="automatyczna", value="auto", variable=self.var_name_mode,
                        style="Card.TRadiobutton").pack(anchor="w")
        ttk.Radiobutton(names, text="własna nazwa pliku", value="custom", variable=self.var_name_mode,
                        style="Card.TRadiobutton").pack(anchor="w")
        info = ttk.Frame(self.action, style="Card.TFrame")
        info.pack(side="left", fill="x", expand=True)
        summary = ttk.Label(info, textvariable=self.var_summary, style="Effect.TLabel", justify="left")
        summary.pack(anchor="w", fill="x")
        note = ttk.Label(info, textvariable=self.var_note, style="Muted.TLabel", justify="left")
        note.pack(anchor="w", fill="x", pady=(4, 0))
        info.bind("<Configure>", lambda e: ([w.configure(wraplength=max(200, e.width - 10)) for w in (summary, note)],
                                            self._schedule_fit()))

        bottom = ttk.Frame(self.body, style="Content.TFrame")
        self.progress = ttk.Progressbar(bottom, length=160, mode="determinate")
        self.progress.pack(side="right")
        ttk.Label(bottom, textvariable=self.var_status, style="Status.TLabel").pack(side="left")
        # pasek stanu i podsumowanie zawsze na dole, podgląd zajmuje resztę miejsca
        bottom.pack(side="bottom", fill="x", pady=(8, 0))
        self.action.pack(side="bottom", fill="x", pady=(12, 0))
        self.prev.pack(fill="both", expand=True, pady=(12, 0))

    def _init_badges(self):
        try:
            from niezbednik.ui.badges import BadgeRenderer

            scale = float(self.tk.call("tk", "scaling")) / (96 / 72)
            self.badge_set = {mode: BadgeRenderer(engine.outcome_fields(mode), engine.OUTCOME_LABELS, scale,
                                                  theme.BADGE_TEXT) for mode, _l in MODES}
            self.badges = self.badge_set[engine.MODE_STANDARD]
            row_h = max(24, self.badges._layout()[1] + 8)
            ttk.Style(self).configure("Treeview", rowheight=row_h)
        except Exception:
            self.badges = None

    def _theme_changed(self):
        if not self.winfo_exists():
            theme.remove_listener(self._theme_changed)
            return
        self.canvas.configure(bg=theme.CONTENT_BG)
        for renderer in getattr(self, "badge_set", {}).values():
            renderer.text_color = theme.BADGE_TEXT
            renderer.cache.clear()
        self._refresh_preview()

    # ------------------------------------------------------------------ tryb
    def _mode_changed(self):
        mode = self.var_mode.get()
        self.var_steps.set(STEPS[mode])
        needs_shop = mode != engine.MODE_SIMPLE
        state = "normal" if needs_shop else "disabled"
        self.btn_shop.configure(state=state)
        self.chk_protect.configure(state=state)
        self.lbl_shop_head.configure(style="Head.TLabel" if needs_shop else "Muted.TLabel")
        if mode == engine.MODE_ADVANCED:
            self.extra_card.pack(fill="x", pady=(12, 0), before=self.prev)
        else:
            self.extra_card.pack_forget()
        if getattr(self, "badge_set", None):
            self.badges = self.badge_set[mode]
        self._update_filters()
        self._recompute()
        self._schedule_fit()

    def _extra(self) -> list[str]:
        if self.var_mode.get() != engine.MODE_ADVANCED:
            return []
        return [k for k in engine.EXTRA_KEYS if self.extra_vars[k].get()]

    # ------------------------------------------------------------ zadania w tle
    def _run_background(self, func, on_done):
        self.busy += 1
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self._set_buttons()

        def worker():
            try:
                result, error = func(), None
            except Exception as exc:  # przekazujemy do wątku GUI
                result, error = None, exc
            self.jobs.put((on_done, result, error))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_jobs(self):
        try:
            while True:
                on_done, result, error = self.jobs.get_nowait()
                self.busy -= 1
                if not self.busy:
                    self.progress.stop()
                    self.progress.configure(mode="determinate", value=0)
                on_done(result, error)
                self._set_buttons()
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll_jobs)

    def _set_buttons(self):
        idle = "normal" if not self.busy else "disabled"
        self.btn_add.configure(state=idle)
        self.btn_remove.configure(state=idle if self.sources else "disabled")
        self.btn_clear.configure(state=idle if self.sources else "disabled")
        ready = not self.busy and self.plan is not None and bool(self.plan.rows)
        self.btn_generate.configure(state="normal" if ready else "disabled")
        has_only = not self.busy and self.plan is not None and bool(self.plan.source_only)
        self.btn_source_only.configure(state="normal" if has_only else "disabled")

    # ------------------------------------------------------------------ pliki
    def choose_sources(self):
        paths = filedialog.askopenfilenames(
            title="Wybierz plik od sprzedawcy (plik A)",
            filetypes=[("Pliki z ofertami", "*.xlsm *.xlsx *.csv"), ("Wszystkie", "*.*")],
        )
        for path in paths:
            self.add_source(path)

    def add_source(self, path: str):
        if path in self.sources:
            self.var_status.set(f"Plik {os.path.basename(path)} jest już na liście.")
            return
        self.var_status.set(f"Wczytywanie pliku {os.path.basename(path)}…")
        self._run_background(lambda: engine.load_source(path), lambda r, e: self._source_loaded(path, r, e))

    def _source_loaded(self, path, offers, error):
        if error:
            msg = str(error) if isinstance(error, engine.SourceFileError) else f"{type(error).__name__}: {error}"
            self.var_status.set("Nie udało się wczytać pliku od sprzedawcy (plik A).")
            messagebox.showerror("Plik od sprzedawcy (plik A)", f"{os.path.basename(path)}\n\n{msg}")
            return
        if not offers:
            messagebox.showwarning("Plik od sprzedawcy (plik A)",
                                   f"{os.path.basename(path)}\n\nPlik nie zawiera żadnych ofert.")
            return
        self.sources[path] = offers
        self.var_status.set(f"Wczytano {_num(len(offers))} ofert z pliku {os.path.basename(path)}.")
        self._refresh_sources()
        self._recompute()

    def _refresh_sources(self):
        self.src_tree.delete(*self.src_tree.get_children())
        for path, offers in self.sources.items():
            self.src_tree.insert("", "end", iid=path, values=(os.path.basename(path), _num(len(offers))))

    def remove_source(self):
        sel = self.src_tree.selection()
        if not sel:
            messagebox.showinfo("Plik od sprzedawcy (plik A)", "Zaznacz plik na liście, który chcesz usunąć.")
            return
        self.sources.pop(sel[0], None)
        self._refresh_sources()
        self._recompute()

    def clear_sources(self):
        self.sources.clear()
        self._refresh_sources()
        self._recompute()

    def choose_shop(self):
        path = filedialog.askopenfilename(
            title="Wybierz plik ze sklepu (plik E)",
            filetypes=[("Pliki produktów", "*.xlsx *.csv"), ("Wszystkie", "*.*")],
        )
        if path:
            self.load_shop(path)

    def load_shop(self, path: str):
        self.var_status.set(f"Wczytywanie pliku {os.path.basename(path)}…")
        self._run_background(lambda: engine.load_shop(path), lambda r, e: self._shop_loaded(path, r, e))

    def _shop_loaded(self, path, products, error):
        if error:
            msg = str(error) if isinstance(error, engine.SourceFileError) else f"{type(error).__name__}: {error}"
            self.var_status.set("Nie udało się wczytać pliku ze sklepu (plik E).")
            messagebox.showerror("Plik ze sklepu (plik E)", f"{os.path.basename(path)}\n\n{msg}")
            return
        self.shop_path, self.shop = path, products
        self.var_shop.set(f"{os.path.basename(path)} ({_num(len(products))} produktów)")
        self.var_status.set(f"Wczytano {_num(len(products))} produktów z pliku ze sklepu (plik E).")
        self._recompute()

    # ------------------------------------------------------------------ plan
    def _recompute(self):
        mode = self.var_mode.get()
        self.plan = None
        self.var_note.set("")
        if not self.sources:
            self.var_summary.set("Dodaj plik od sprzedawcy (plik A).")
        elif mode != engine.MODE_SIMPLE and self.shop is None:
            self.var_summary.set("Dodaj plik ze sklepu (plik E).")
        else:
            merged, repeated = engine.merge_sources(list(self.sources.values()))
            plan = engine.build_plan(mode, merged, self.shop if mode != engine.MODE_SIMPLE else None,
                                     self.var_protect.get())
            plan.repeated = repeated
            self.plan = plan
            self.var_summary.set(self._summary(plan))
            self.var_note.set(self._note(plan))
        self._refresh_preview()
        self._set_buttons()

    def _files_line(self, plan: engine.Plan) -> str:
        parts = engine.split_count(len(plan.rows), engine.MAX_ROWS)
        line = f"Plik CSV: {_num(len(plan.rows))} wierszy"
        if parts > 1:
            line += f" (zostanie podzielony na {parts} pliki po maks. {_num(engine.MAX_ROWS)} wierszy)"
        return line

    def _summary(self, plan: engine.Plan) -> str:
        """Tylko zmiany, które wywoła wgranie wygenerowanego pliku."""
        if plan.mode == engine.MODE_SIMPLE:
            return (f"Po zarchiwizowaniu wszystkich ofert w sklepie i wgraniu pliku z archiwum wróci "
                    f"{_num(len(plan.rows))} ofert z pliku od sprzedawcy (plik A). Pozostałe oferty zostaną w archiwum.")
        ch = engine.compute_changes(plan, self._extra())
        lines = ["Po wgraniu pliku i uruchomieniu akcji:"]
        if ch.to_archive:
            lines.append(f"• {_num(ch.to_archive)} ofert zostanie zarchiwizowanych.")
        if ch.unarchive:
            lines.append(f"• {_num(ch.unarchive)} ofert wróci z archiwum.")
        if ch.to_archive or ch.unarchive:
            lines.append(f"• Poza archiwum zostanie {_num(ch.after_visible)} ofert z dotychczasowych "
                         f"{_num(ch.before_visible)}.")
        if ch.status_change:
            parts = []
            if ch.to_active:
                parts.append(f"na aktywne: {_num(ch.to_active)}")
            if ch.to_inactive:
                parts.append(f"na nieaktywne: {_num(ch.to_inactive)}")
            lines.append(f"• Zmiana statusu dla {_num(ch.status_change)} ofert ({', '.join(parts)}).")
            lines.append(f"• Po operacji w sklepie poza archiwum: {_num(ch.after_active)} ofert aktywnych "
                         f"i {_num(ch.after_inactive)} nieaktywnych.")
        changed = [f"{engine.OUTCOME_LABELS[k]} {_num(c)}" for k, c in ch.fields.items() if c]
        if changed:
            lines.append("• Zmiana pól (liczba ofert): " + ", ".join(changed) + ".")
        if len(lines) == 1:
            lines.append("• Wgranie pliku nie zmieni niczego w sklepie.")
        if plan.source_only:
            lines.append(f"Dodatkowo po końcowym wgraniu pliku od sprzedawcy (plik A) dojdzie jeszcze "
                         f"{_num(len(plan.source_only))} nowych ofert, których teraz nie ma w sklepie.")
        return "\n".join(lines)

    def _note(self, plan: engine.Plan) -> str:
        parts = [self._files_line(plan)]
        if plan.repeated:
            parts.append(f"powtórzone ID w plikach A: {_num(plan.repeated)} (liczone raz)")
        if plan.source_only:
            parts.append(f"nowe oferty z pliku A nie trafiają do CSV: {_num(len(plan.source_only))}")
        if plan.protected:
            parts.append(f"pominięte produkty spoza RSS: {_num(len(plan.protected))}")
        return "   •   ".join(parts)

    def _extra_changed(self):
        self._update_filters()
        if self.plan is not None:
            self.var_summary.set(self._summary(self.plan))
        self._refresh_preview()

    # ------------------------------------------------------------------ filtry
    def _build_filters(self):
        box = ttk.Frame(self.prev, style="Card.TFrame")
        box.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 6))
        ttk.Label(box, text="Pokaż tylko oferty, w których:", style="Head.TLabel").grid(
            row=0, column=0, rowspan=2, sticky="nw", padx=(0, 12), pady=(2, 0))
        line1 = ttk.Frame(box, style="Card.TFrame")
        line1.grid(row=0, column=1, sticky="w")
        self.filter_line2 = ttk.Frame(box, style="Card.TFrame")
        self.filter_line2.grid(row=1, column=1, sticky="w", pady=(2, 0))
        ttk.Button(box, text="Wyczyść filtry", command=self._clear_filters).grid(row=0, column=2, rowspan=2,
                                                                                 sticky="ne", padx=(12, 0))
        box.columnconfigure(1, weight=1)

        def add(parent, key, text):
            var = tk.BooleanVar(value=False)
            chk = ttk.Checkbutton(parent, text=text, variable=var, style="Card.TCheckbutton",
                                  command=self._refresh_preview)
            chk.pack(side="left", padx=(0, 6))
            self.filter_vars[key] = var
            self.filter_checks[key] = chk

        ttk.Label(line1, text="Archiwizacja:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        add(line1, "arch_yes", "zostanie zarchiwizowana")
        add(line1, "arch_no", "nie zostanie zarchiwizowana")
        self.status_filter_label = ttk.Label(line1, text="   Status po operacji:", style="Card.TLabel")
        self.status_filter_label.pack(side="left", padx=(0, 4))
        add(line1, "active", "aktywne")
        add(line1, "inactive", "nieaktywne")
        ttk.Label(self.filter_line2, text="Zmiana pola:", style="Card.TLabel").pack(side="left", padx=(0, 4))
        for key in engine.EXTRA_KEYS:
            add(self.filter_line2, f"chg:{key}", engine.OUTCOME_LABELS[key])

    def _update_filters(self):
        """Filtry tylko dla operacji wykonywanych w danym trybie; kolumny niewybrane - wyłączone."""
        if not self.filter_checks:
            return
        mode = self.var_mode.get()
        has_status = mode != engine.MODE_SIMPLE
        for key in ("active", "inactive"):
            self.filter_checks[key].configure(state="normal" if has_status else "disabled")
            if not has_status:
                self.filter_vars[key].set(False)
        if mode == engine.MODE_ADVANCED:
            self.filter_line2.grid()
        else:
            self.filter_line2.grid_remove()
        extra = self._extra()
        for key in engine.EXTRA_KEYS:
            enabled = key in extra
            self.filter_checks[f"chg:{key}"].configure(state="normal" if enabled else "disabled")
            if not enabled:
                self.filter_vars[f"chg:{key}"].set(False)

    def _clear_filters(self):
        for var in self.filter_vars.values():
            var.set(False)
        self._refresh_preview()

    def _selected_filters(self) -> set[str]:
        return {k for k, v in self.filter_vars.items() if v.get()}

    # ------------------------------------------------------------------ kopiowanie ID
    def _cell_column(self, event) -> str:
        col = self.preview.identify_column(event.x)
        if col == "#0":
            return "#0"
        cols = self.preview["columns"]
        index = int(col[1:]) - 1
        return cols[index] if 0 <= index < len(cols) else ""

    def _on_preview_click(self, event):
        if self.preview.identify_region(event.x, event.y) != "cell":
            return
        item = self.preview.identify_row(event.y)
        if not item or self._cell_column(event) != "externalId":
            return
        value = str(self.preview.set(item, "externalId"))
        self.clipboard_clear()
        self.clipboard_append(value)
        self.update_idletasks()
        self.var_status.set(f"Skopiowano do schowka ID zewnętrzne: {value}")

    def _on_preview_motion(self, event):
        over = (self.preview.identify_region(event.x, event.y) == "cell"
                and self._cell_column(event) == "externalId")
        self.preview.configure(cursor="hand2" if over else "")

    # ------------------------------------------------------------------ podgląd
    def _schedule_filter(self):
        if self._filter_job:
            self.after_cancel(self._filter_job)
        self._filter_job = self.after(300, self._refresh_preview)

    def _clear_find(self):
        self.var_find.set("")
        self._refresh_preview()

    def _refresh_preview(self):
        self._filter_job = None
        self._schedule_fit()
        tree = self.preview
        tree.delete(*tree.get_children())
        if self.plan is None:
            tree.configure(columns=())
            tree.heading("#0", text="")
            self.var_find_info.set("")
            self.prev.configure(text="Podgląd pliku CSV")
            return
        extra = self._extra()
        cols, rows = engine.plan_table(self.plan, extra)
        all_cols = list(cols) + ["_kind", "_name"]
        tree.configure(columns=all_cols)
        widths = {"externalId": 140, "archived": 75, "status": 75, "price": 80, "stock": 70, "name": 240, "sku": 120,
                  "ean": 120, "dispatchTime": 100, "images": 240, "description": 240, "invoiceType": 130,
                  "deliveryPriceList": 180, "_kind": 210, "_name": 300}
        titles = {"_kind": "Skąd", "_name": "Nazwa (podgląd)"}
        badge_w = (self.badges.width() + 30) if self.badges else 0
        tree.heading("#0", text="Status po wgraniu pliku i operacji", anchor="w")
        tree.column("#0", width=max(badge_w, 260), stretch=False)
        for c in all_cols:
            tree.heading(c, text=titles.get(c, c), anchor="w")
            tree.column(c, width=widths.get(c, 120), anchor="w", stretch=c == "_name")

        needle = re.sub(r"\s+", "", self.var_find.get())
        selected = self._selected_filters()
        pairs = list(zip(self.plan.rows, rows))
        if selected:
            pairs = [(r, v) for r, v in pairs if engine.row_passes(r, selected)]
        if needle:
            pairs = [(r, v) for r, v in pairs if needle in r.external_id]
            total = len(pairs)
            self.var_find_info.set(f"Znaleziono: {_num(total)}" if total else "Nie znaleziono w pliku CSV.")
        else:
            total = len(pairs)
            self.var_find_info.set(f"Po filtrach: {_num(total)}" if selected else "")
        shown = min(total, PREVIEW_LIMIT)
        self.prev.configure(text=f"Podgląd pliku CSV ({_num(shown)} z {_num(total)} wierszy)" if total > shown
                            else f"Podgląd pliku CSV ({_num(total)} wierszy)")
        for plan_row, values in pairs[:PREVIEW_LIMIT]:
            name = (plan_row.source.name if plan_row.source else "") or (plan_row.shop.name if plan_row.shop else "")
            kwargs = {}
            if self.badges:
                kwargs["image"] = self.badges.get(engine.row_outcome(plan_row, self.plan.mode, extra))
            tree.insert("", "end", text="", values=[_short(v) for v in values] +
                        [KIND_TEXT.get(plan_row.kind, ""), _short(name)], **kwargs)
        if needle and not total:
            if selected:
                self.var_find_info.set("Nie znaleziono (sprawdź też zaznaczone filtry).")
            self._explain_missing(needle)

    def _explain_missing(self, needle: str):
        """Gdy ID nie ma w pliku CSV, mówimy dlaczego (np. oferta tylko w pliku A albo produkt spoza RSS)."""
        if self.plan is None:
            return
        if any(needle in o.id for o in self.plan.source_only):
            self.var_find_info.set("Ta oferta jest tylko w pliku A (nie ma jej w sklepie), więc nie trafia do CSV.")
        elif any(needle in p.external_id for p in self.plan.protected):
            self.var_find_info.set("To produkt spoza RSS, pominięty (opcja „Nie zmieniaj produktów spoza RSS”).")

    # ------------------------------------------------------------------ zapis
    def _out_dir(self) -> str:
        first = next(iter(self.sources), None)
        out_dir = self.settings.output_dir_for(first)
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError:
            out_dir = os.path.expanduser("~")
        return out_dir

    def generate(self):
        if self.plan is None or not self.plan.rows:
            messagebox.showwarning("Generuj plik CSV", "Brak danych do zapisania. Wczytaj potrzebne pliki.")
            return
        extra = self._extra()
        if self.var_mode.get() == engine.MODE_ADVANCED and not extra:
            if not messagebox.askyesno("Generuj plik CSV", "Nie wybrano żadnej dodatkowej kolumny. Plik będzie taki "
                                                           "sam jak w trybie standardowym. Kontynuować?"):
                return
        total = len(self.plan.rows)
        parts = engine.split_count(total, engine.MAX_ROWS)
        counts = [min(engine.MAX_ROWS, total - i * engine.MAX_ROWS) for i in range(parts)]
        base = f"porzadek_{MODE_FILE[self.plan.mode]}_{datetime.now():%Y-%m-%d_%H%M%S}"
        names = engine.part_names(base, parts)
        out_dir = self._out_dir()

        if self.var_name_mode.get() == "custom":
            dialog = NamesDialog(self, names, counts)
            self.wait_window(dialog)
            if not dialog.result:
                return
            names = dialog.result
        if self.settings.get("always_ask"):
            folder = filedialog.askdirectory(title="Wybierz folder zapisu", initialdir=out_dir)
            if not folder:
                return
            out_dir = folder
        paths = [os.path.join(out_dir, n) for n in names]
        existing = [p for p in paths if os.path.exists(p)]
        if existing and not messagebox.askyesno(
                "Generuj plik CSV", "Te pliki już istnieją i zostaną zastąpione:\n" +
                "\n".join(os.path.basename(p) for p in existing) + "\n\nKontynuować?"):
            return
        try:
            written = engine.write_csv_parts(paths, self.plan, extra, engine.MAX_ROWS)
        except OSError as exc:
            messagebox.showerror("Generuj plik CSV", f"Nie udało się zapisać pliku:\n{exc}")
            return
        mode_name = MODE_NAMES[self.plan.mode].lower()
        if len(paths) == 1:
            self.var_status.set(f"Zapisano {_num(written[0])} wierszy do pliku {paths[0]}")
            info = f"Zapisano {_num(written[0])} wierszy (tryb {mode_name}) do pliku:\n{paths[0]}"
        else:
            self.var_status.set(f"Zapisano {_num(sum(written))} wierszy w {len(paths)} plikach w folderze {out_dir}")
            listing = "\n".join(f"{i}. {os.path.basename(p)} ({_num(c)} wierszy)"
                                for i, (p, c) in enumerate(zip(paths, written), start=1))
            info = (f"Wynik ma {_num(sum(written))} wierszy (tryb {mode_name}), więc został podzielony na "
                    f"{len(paths)} pliki po maks. {_num(engine.MAX_ROWS)} wierszy. Folder:\n{out_dir}\n\n{listing}\n\n"
                    "Wgraj wszystkie pliki po kolei przez import CSV, a dopiero potem po kolei uruchom akcje "
                    "z tych plików (w tej samej kolejności).")
        if self.plan.source_only:
            info += (f"\n\n{_num(len(self.plan.source_only))} nowych ofert z pliku A (jeszcze ich nie ma w sklepie) "
                     "nie trafiło do pliku CSV. Dojdą po końcowym wgraniu pliku od sprzedawcy (plik A). Ich listę "
                     "zapiszesz przyciskiem „Zapisz listę nowych ofert”.")
        messagebox.showinfo("Generuj plik CSV", info)

    def save_source_only(self):
        if self.plan is None or not self.plan.source_only:
            return
        name = f"oferty_spoza_sklepu_{datetime.now():%Y-%m-%d_%H%M%S}.csv"
        out_dir = self._out_dir()
        if self.settings.get("always_ask"):
            path = filedialog.asksaveasfilename(title="Zapisz listę ofert", defaultextension=".csv",
                                                initialdir=out_dir, initialfile=name, filetypes=[("CSV", "*.csv")])
            if not path:
                return
        else:
            path = os.path.join(out_dir, name)
        try:
            count = engine.write_source_only(path, self.plan.source_only)
        except OSError as exc:
            messagebox.showerror("Zapisz listę", f"Nie udało się zapisać pliku:\n{exc}")
            return
        self.var_status.set(f"Zapisano listę {_num(count)} ofert do pliku {path}")
        messagebox.showinfo("Zapisz listę", f"Zapisano {_num(count)} ofert do pliku:\n{path}")
