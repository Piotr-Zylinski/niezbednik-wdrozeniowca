"""Zakładka Deduplikacja."""
from __future__ import annotations

import os
import queue
import threading
import time
import tkinter as tk
from datetime import datetime
from tkinter import filedialog, messagebox, ttk

from niezbednik.core.io_offers import OffersFileError, load_offers
from niezbednik.modules.deduplikacja import engine
from niezbednik.ui import theme

CHECK_ON = "☑"
CHECK_OFF = "☐"
CHECK_PART = "◩"

PRICE_OPTIONS = [
    ("Bez filtra ceny", None),
    ("do 5%", 0.05),
    ("do 10%", 0.10),
    ("do 15% (ostrożnie!)", 0.15),
]
GROUP_LIMITS = [("bez limitu", None), ("2 (tylko pary)", 2), ("3", 3), ("4", 4)]

# (klucz, nagłówek, szerokość, wyrównanie, czy można ukryć)
COLUMNS = [
    ("name", "Nazwa", 270, "w", False),
    ("role", "Rola", 120, "w", True),
    ("id", "ID", 92, "w", False),
    ("sku", "SKU", 85, "w", True),
    ("ean", "EAN", 108, "w", True),
    ("price", "Cena", 62, "e", True),
    ("sold", "Sprzed.", 58, "e", True),
    ("buyable", "Kupow.", 58, "center", True),
    ("status", "Status", 78, "center", True),
    ("source", "Źródło", 82, "w", True),
    ("photo", "Zdjęcia", 82, "center", True),
    ("check", "Wybierz", 62, "center", False),
]
COLUMN_TITLES = {c[0]: c[1] for c in COLUMNS}
RESULT_FILTERS = [("Zdjęcie", "Zdjęcia"), ("Nazwa", "Nazwa"), ("RSS", "RSS")]
BADGE_LABELS = {"SKU": "SKU", "EAN": "EAN", "Nazwa": "Nazwa", "Cena": "Cena", "Zdjęcie": "Foto", "RSS": "RSS"}


def _fmt_price(value):
    return "" if value is None else f"{value:.2f}"


def _num(n: int) -> str:
    return f"{n:,}".replace(",", " ")


class DeduplicationView(ttk.Frame):
    def __init__(self, parent, app):
        super().__init__(parent, style="Content.TFrame", padding=(22, 16))
        self.app = app
        self.settings = app.settings
        self.offers = []
        self.groups: list[engine.DuplicateGroup] = []
        self.result: engine.SearchResult | None = None
        self.file_path: str | None = None
        self.item_group: dict[str, engine.DuplicateGroup] = {}
        self.item_offer: dict[str, str] = {}
        self.group_item: dict[int, str] = {}
        self.jobs: queue.Queue = queue.Queue()
        self.badges = None
        self._toast_job = None
        self.last_export = None

        self.var_sku = tk.BooleanVar(value=True)
        self.var_ean = tk.BooleanVar(value=False)
        self.var_name = tk.BooleanVar(value=False)
        self.var_mode = tk.StringVar(value=engine.MODE_ALL)
        self.var_price = tk.IntVar(value=0)
        self.var_skip_archived = tk.BooleanVar(value=True)
        self.var_skip_inactive = tk.BooleanVar(value=False)
        self.var_limit = tk.StringVar(value=GROUP_LIMITS[0][0])
        self.source_vars: dict[str, tk.BooleanVar] = {}
        self.var_ratings = tk.BooleanVar(value=True)
        self.var_sold = tk.BooleanVar(value=True)
        self.var_redirect = tk.BooleanVar(value=True)
        self.var_status = tk.StringVar(value="Wgraj plik z ofertami, aby rozpocząć.")
        self.var_file = tk.StringVar(value="Nie wybrano pliku")
        self.var_summary = tk.StringVar(value="")
        self.var_effect = tk.StringVar(value="")
        self.var_sources_btn = tk.StringVar()
        self.column_vars: dict[str, tk.BooleanVar] = {}
        self.result_filter_vars: dict[tuple, tk.BooleanVar] = {}
        self.all_groups: list[engine.DuplicateGroup] = []
        self.base_groups: list[engine.DuplicateGroup] = []  # po filtrze wyników (do eksportu)
        self.index: engine.OfferIndex | None = None
        self.search_active = False
        self.found_items: set[str] = set()
        self.var_find = tk.StringVar(value="")
        self.var_find_field = tk.StringVar(value=engine.FIND_FIELDS[0][1])

        for label, _vals in engine.SOURCE_OPTIONS:
            self.source_vars[label] = tk.BooleanVar(value=label in engine.DEFAULT_TARGET_SOURCES)
        self._apply_saved_filters()

        self._build()
        self._update_sources_button()
        self.after(100, self._poll_jobs)

    # ------------------------------------------------------------- filtry domyślne
    def _filter_state(self) -> dict:
        return {
            "sku": self.var_sku.get(), "ean": self.var_ean.get(), "name": self.var_name.get(),
            "mode": self.var_mode.get(), "price": self.var_price.get(),
            "skip_archived": self.var_skip_archived.get(), "skip_inactive": self.var_skip_inactive.get(),
            "limit": self.var_limit.get(),
            "sources": [k for k, v in self.source_vars.items() if v.get()],
            "ratings": self.var_ratings.get(), "soldCounters": self.var_sold.get(), "redirect": self.var_redirect.get(),
        }

    def _apply_saved_filters(self):
        saved = self.settings.get("dedup_filters") or {}
        simple = {
            "sku": self.var_sku, "ean": self.var_ean, "name": self.var_name, "mode": self.var_mode,
            "price": self.var_price, "skip_archived": self.var_skip_archived,
            "skip_inactive": self.var_skip_inactive, "limit": self.var_limit,
            "ratings": self.var_ratings, "soldCounters": self.var_sold, "redirect": self.var_redirect,
        }
        for key, var in simple.items():
            if key in saved:
                try:
                    var.set(saved[key])
                except (tk.TclError, ValueError):
                    pass
        if isinstance(saved.get("sources"), list):
            for label in saved["sources"]:
                self.source_vars.setdefault(label, tk.BooleanVar())
            for label, var in self.source_vars.items():
                var.set(label in saved["sources"])

    def save_defaults(self):
        self.settings.set("dedup_filters", self._filter_state())
        self.toast("Zapisano bieżące filtry jako domyślne")

    # ------------------------------------------------------------------ układ
    def _build(self):
        head = ttk.Frame(self, style="Content.TFrame")
        head.pack(fill="x")
        ttk.Label(head, text="Deduplikacja ofert", style="Title.TLabel").pack(side="left")
        ttk.Label(
            head, text="   Znajdź zdublowane oferty i wygeneruj plik przeniesienia historii (CSV).",
            style="Subtitle.TLabel",
        ).pack(side="left", pady=(6, 0))

        top = ttk.Frame(self, style="Content.TFrame")
        top.pack(fill="x", pady=(10, 0))
        left = ttk.Frame(top, style="Content.TFrame")
        left.pack(side="left", fill="y", padx=(0, 8))

        # 1. Plik
        file_card = ttk.LabelFrame(left, text=" 1. Plik wejściowy ", style="Card.TLabelframe", padding=(10, 6))
        file_card.pack(fill="x")
        self.btn_file = ttk.Button(file_card, text="Wybierz plik…", command=self.choose_file)
        self.btn_file.pack(anchor="w")
        ttk.Label(file_card, textvariable=self.var_file, style="Muted.TLabel", wraplength=200).pack(anchor="w", pady=(4, 0))

        # 3. Szukaj (pod plikiem, żeby filtry miały całą szerokość)
        act = ttk.LabelFrame(left, text=" 3. Szukaj ", style="Card.TLabelframe", padding=(10, 6))
        act.pack(fill="both", expand=True, pady=(6, 0))
        self.btn_search = ttk.Button(act, text="Wyszukaj duble", style="Accent.TButton",
                                     command=self.search, state="disabled")
        self.btn_search.pack(fill="x", ipady=5)
        self.progress = ttk.Progressbar(act, mode="determinate", value=0)
        self.progress.pack(fill="x", pady=(8, 0))

        # 2. Filtry
        filt = ttk.LabelFrame(top, text=" 2. Filtry ", style="Card.TLabelframe", padding=10)
        filt.pack(side="left", fill="both", expand=True)

        def column(title):
            frame = ttk.Frame(filt, style="Card.TFrame")
            frame.pack(side="left", fill="y", padx=(0, 22))
            ttk.Label(frame, text=title, style="Head.TLabel").pack(anchor="w")
            return frame

        c1 = column("Dopasuj po:")
        for text, var in (("SKU", self.var_sku), ("EAN", self.var_ean), ("Nazwa", self.var_name)):
            ttk.Checkbutton(c1, text=text, variable=var, style="Card.TCheckbutton").pack(anchor="w")

        c2 = column("Gdy zaznaczono kilka pól:")
        ttk.Radiobutton(c2, text="wszystkie muszą się zgadzać", value=engine.MODE_ALL,
                        variable=self.var_mode, style="Card.TRadiobutton").pack(anchor="w")
        ttk.Radiobutton(c2, text="wystarczy jedno z nich", value=engine.MODE_ANY,
                        variable=self.var_mode, style="Card.TRadiobutton").pack(anchor="w")
        ttk.Label(c2, text="Maks. ofert w grupie:", style="Head.TLabel").pack(anchor="w", pady=(8, 0))
        ttk.Combobox(c2, textvariable=self.var_limit, values=[g[0] for g in GROUP_LIMITS],
                     state="readonly", width=16).pack(anchor="w", pady=(2, 0))

        c3 = column("Różnica ceny:")
        for i, (text, _v) in enumerate(PRICE_OPTIONS):
            style = "Warn.TRadiobutton" if i == 3 else "Card.TRadiobutton"
            ttk.Radiobutton(c3, text=text, value=i, variable=self.var_price, style=style).pack(anchor="w")

        c4 = column("Pomiń:")
        ttk.Checkbutton(c4, text="oferty zarchiwizowane", variable=self.var_skip_archived,
                        style="Card.TCheckbutton").pack(anchor="w")
        ttk.Checkbutton(c4, text="oferty nieaktywne", variable=self.var_skip_inactive,
                        style="Card.TCheckbutton").pack(anchor="w")
        ttk.Label(c4, text="Źródło oferty docelowej:", style="Head.TLabel").pack(anchor="w", pady=(8, 0))
        self.btn_sources = ttk.Menubutton(c4, textvariable=self.var_sources_btn, width=22)
        self.menu_sources = tk.Menu(self.btn_sources, tearoff=0)
        self.btn_sources["menu"] = self.menu_sources
        self.btn_sources.pack(anchor="w", pady=(2, 0))
        self._rebuild_sources_menu()
        ttk.Button(c4, text="Zapamiętaj filtry jako domyślne", command=self.save_defaults).pack(anchor="w", fill="x", pady=(8, 0))

        # 4. Wyniki
        res = ttk.LabelFrame(self, text=" 4. Sugerowane do deduplikacji ", style="Card.TLabelframe", padding=10)
        res.pack(fill="both", expand=True, pady=(10, 0))

        bar = ttk.Frame(res, style="Card.TFrame")
        bar.pack(fill="x", pady=(0, 6))
        ttk.Label(bar, textvariable=self.var_summary, style="Card.TLabel").pack(side="left")
        ttk.Label(bar, text="znaczki: zielony = zgodne · czerwony = różnica · szary = brak danych",
                  style="Muted.TLabel").pack(side="right")
        bar2 = ttk.Frame(res, style="Card.TFrame")
        bar2.pack(fill="x", pady=(0, 6))
        rf = ttk.Frame(res, style="Card.TFrame")
        rf.pack(fill="x", pady=(0, 6))
        ttk.Label(rf, text="Pokaż tylko grupy, w których:", style="Head.TLabel").grid(
            row=0, column=0, rowspan=2, sticky="nw", pady=(2, 0))
        line1 = ttk.Frame(rf, style="Card.TFrame")
        line1.grid(row=0, column=1, sticky="w")
        line2 = ttk.Frame(rf, style="Card.TFrame")
        line2.grid(row=1, column=1, sticky="w", pady=(2, 0))
        ttk.Button(rf, text="Wyczyść", command=self._reset_result_filter).grid(
            row=0, column=2, rowspan=2, sticky="e", padx=(10, 0))
        rf.columnconfigure(1, weight=1)
        for field, label in RESULT_FILTERS:
            ttk.Label(line1, text=f"{label}:", style="Card.TLabel").pack(side="left", padx=(12, 0))
            for state, text in ((engine.OK, "zgodne"), (engine.DIFF, "niezgodne")):
                var = tk.BooleanVar(value=False)
                self.result_filter_vars[(field, state)] = var
                ttk.Checkbutton(line1, text=text, variable=var, style="Card.TCheckbutton",
                                command=self._apply_result_filter).pack(side="left", padx=(2, 0))
        ttk.Label(line2, text="Cena:", style="Card.TLabel").pack(side="left", padx=(12, 0))
        from niezbednik.ui.topbar import Tooltip

        for state, text, tip in (
            (engine.PRICE_IDENTICAL, "identyczne (co do grosza)",
             "Tylko grupy, w których wszystkie oferty mają identyczną cenę (co do grosza)."),
            (engine.PRICE_WITHIN, "zgodne z filtrem (różne, ale w tolerancji „Różnicy ceny”)",
             "Tylko grupy, w których ceny nie są identyczne, ale mieszczą się w ustawionej „Różnicy ceny” "
             "(np. różnica 3% przy filtrze do 5%). Przy wyszukiwaniu bez filtra ceny: grupy z różnymi cenami."),
        ):
            var = tk.BooleanVar(value=False)
            self.result_filter_vars[("Cena", state)] = var
            box = ttk.Checkbutton(line2, text=text, variable=var, style="Card.TCheckbutton",
                                  command=self._apply_result_filter)
            box.pack(side="left", padx=(2, 8))
            Tooltip(box, lambda t=tip: t, width=340)
        sf = ttk.Frame(res, style="Card.TFrame")
        sf.pack(fill="x", pady=(0, 6))
        ttk.Label(sf, text="Znajdź ofertę:", style="Head.TLabel").pack(side="left")
        self.find_entry = ttk.Entry(sf, textvariable=self.var_find, width=34, state="disabled")
        self.find_entry.pack(side="left", padx=(8, 0))
        self.find_entry.bind("<Return>", lambda _e: self.find_offer())
        ttk.Label(sf, text="w polu:", style="Card.TLabel").pack(side="left", padx=(8, 0))
        ttk.Combobox(sf, textvariable=self.var_find_field, values=[f[1] for f in engine.FIND_FIELDS],
                     state="readonly", width=15).pack(side="left", padx=(4, 0))
        self.btn_find = ttk.Button(sf, text="Szukaj", command=self.find_offer, state="disabled")
        self.btn_find.pack(side="left", padx=(8, 0))
        self.btn_find_clear = ttk.Button(sf, text="Pokaż wszystkie grupy", command=self.clear_find, state="disabled")
        self.btn_find_clear.pack(side="left", padx=(6, 0))
        ttk.Label(sf, text="ID, ID zewnętrzne, SKU, EAN lub nazwa; kilka ID oddziel spacją lub przecinkiem",
                  style="Muted.TLabel").pack(side="left", padx=(10, 0))
        cols_btn = ttk.Menubutton(bar2, text="Kolumny ▾")
        cols_menu = tk.Menu(cols_btn, tearoff=0)
        cols_btn["menu"] = cols_menu
        hidden = set(self.settings.get("hidden_columns") or [])
        self.var_badges = tk.BooleanVar(value="#0" not in hidden)
        cols_menu.add_checkbutton(label="Zgodność (znaczki)", variable=self.var_badges, command=self._apply_columns)
        cols_menu.add_separator()
        for key, title, _w, _a, hideable in COLUMNS:
            if hideable:
                var = tk.BooleanVar(value=key not in hidden)
                self.column_vars[key] = var
                cols_menu.add_checkbutton(label=title, variable=var, command=self._apply_columns)
        cols_btn.pack(side="left")
        ttk.Button(bar2, text="Ustaw jako docelową", command=self.make_selected_target).pack(side="left", padx=6)
        ttk.Button(bar2, text="Rozwiń / zwiń", command=self.toggle_expand).pack(side="left")
        ttk.Button(bar2, text="Odznacz wszystkie", command=lambda: self.select_all(False)).pack(side="right")
        ttk.Button(bar2, text="Zaznacz wszystkie", command=lambda: self.select_all(True)).pack(side="right", padx=6)

        tree_frame = ttk.Frame(res, style="Card.TFrame")
        tree_frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(tree_frame, columns=[c[0] for c in COLUMNS], show="tree headings", selectmode="browse")
        self.tree.heading("#0", text="Zgodność", anchor="w")
        for key, title, width, anchor, _h in COLUMNS:
            self.tree.heading(key, text=title)
            self.tree.column(key, width=width, minwidth=40, anchor=anchor, stretch=key == "name")
        vsb = ttk.Scrollbar(tree_frame, orient="vertical", command=self.tree.yview)
        hsb = ttk.Scrollbar(tree_frame, orient="horizontal", command=self.tree.xview)
        self.tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        self.tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        tree_frame.rowconfigure(0, weight=1)
        tree_frame.columnconfigure(0, weight=1)
        self.tree.bind("<Configure>", lambda _e: self._fit_columns())
        self._style_tree_tags()
        self.tree.bind("<Button-1>", self._on_click)
        self.tree.bind("<space>", self._on_space)
        self.tree.bind("<Double-1>", self._on_double)
        self.tree.bind("<Button-3>", self._on_right_click)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Ustaw jako ofertę docelową", command=self.make_selected_target)
        self.menu.add_command(label="Kopiuj ID", command=self._copy_selected_id)
        self.menu.add_command(label="Porównaj zdjęcia w grupie", command=self._compare_selected)
        self._init_badges()
        self._apply_columns(save=False)



        # Eksport
        exp = ttk.Frame(res, style="Card.TFrame")
        exp.pack(side="bottom", fill="x", pady=(8, 0), before=tree_frame)
        opts = ttk.Frame(exp, style="Card.TFrame")
        opts.pack(side="left")
        ttk.Label(opts, text="Przenieś:", style="Card.TLabel").pack(side="left")
        ttk.Checkbutton(opts, text="oceny (ratings)", variable=self.var_ratings,
                        style="Card.TCheckbutton").pack(side="left", padx=(8, 0))
        ttk.Checkbutton(opts, text="sprzedane (soldCounters)", variable=self.var_sold,
                        style="Card.TCheckbutton").pack(side="left", padx=(12, 0))
        ttk.Checkbutton(opts, text="przekierowanie (redirect)", variable=self.var_redirect,
                        style="Card.TCheckbutton").pack(side="left", padx=(12, 0))
        actions = ttk.Frame(exp, style="Card.TFrame")
        actions.pack(side="right")
        self.btn_approval = ttk.Button(actions, text="Raport do akceptacji", command=self.open_approval,
                                       state="disabled")
        self.btn_approval.pack(side="left", fill="y", padx=(0, 6))
        actions = ttk.Frame(actions, style="Card.TFrame")
        actions.pack(side="left")
        self.btn_export = ttk.Button(actions, text="Generuj plik CSV", style="Accent.TButton",
                                     command=self.export, state="disabled")
        self.btn_export.pack(fill="x", ipady=3)
        self.btn_report = ttk.Button(actions, text="Wyślij sprzedawcy raport", command=self.open_report,
                                     state="disabled")
        self.btn_report.pack(fill="x", pady=(4, 0))
        ttk.Label(exp, textvariable=self.var_effect, style="Effect.TLabel", justify="right").pack(side="right", padx=(0, 12))

        ttk.Label(self, textvariable=self.var_status, style="Status.TLabel").pack(side="bottom", anchor="w", pady=(6, 0), before=res)

        self.toast_label = tk.Label(self, text="", bg=theme.TIP_BG, fg=theme.TIP_FG, font=("Segoe UI", 10), padx=14, pady=8)
        theme.add_listener(self._theme_changed)

    def _style_tree_tags(self):
        self.tree.tag_configure("group", background=theme.GROUP_BG, foreground=theme.TEXT,
                                font=("Segoe UI", 9, "bold"))
        self.tree.tag_configure("target", foreground=theme.TARGET_FG)
        self.tree.tag_configure("found", background=theme.FOUND_BG, foreground=theme.FOUND_FG)

    def _theme_changed(self):
        self._style_tree_tags()
        self.toast_label.configure(bg=theme.TIP_BG, fg=theme.TIP_FG)
        if self.badges:
            self.badges.text_color = theme.BADGE_TEXT
            self.badges.cache.clear()
            for group in self.groups:
                self._refresh_group(group)

    def on_safe_mode(self, offline: bool):
        self.toast("Tryb bezpieczny włączony: program odcięty od internetu" if offline
                   else "Tryb bezpieczny wyłączony: pobieranie zdjęć do porównania jest dostępne")

    # ------------------------------------------------------------- źródła
    def _rebuild_sources_menu(self):
        self.menu_sources.delete(0, "end")
        for label, var in self.source_vars.items():
            self.menu_sources.add_checkbutton(label=label, variable=var, command=self._update_sources_button)
        self.menu_sources.add_separator()
        self.menu_sources.add_command(label="Zaznacz wszystkie", command=lambda: self._set_sources(True))
        self.menu_sources.add_command(label="Tylko rss", command=lambda: self._set_sources(False, only="rss"))

    def _set_sources(self, value, only=None):
        for label, var in self.source_vars.items():
            var.set(value or label == only)
        self._update_sources_button()

    def _update_sources_button(self):
        chosen = [k for k, v in self.source_vars.items() if v.get()]
        if not chosen:
            text = "(nic nie wybrano)"
        elif len(chosen) == len(self.source_vars):
            text = "wszystkie źródła"
        elif len(chosen) <= 2:
            text = ", ".join(chosen)
        else:
            text = f"{chosen[0]} + {len(chosen) - 1} inne"
        self.var_sources_btn.set(text + "  ▾")

    def _add_sources_from_file(self):
        known = {v for _l, vals in engine.SOURCE_OPTIONS for v in vals}
        added = False
        for offer in self.offers:
            t = offer.source_type
            if t not in known and t not in self.source_vars:
                self.source_vars[t] = tk.BooleanVar(value=False)
                added = True
        if added:
            self._rebuild_sources_menu()

    # ------------------------------------------------------------- kolumny
    def _init_badges(self):
        try:
            from niezbednik.ui.badges import BadgeRenderer

            scale = float(self.tk.call("tk", "scaling")) / (96 / 72)
            self.badges = BadgeRenderer(engine.CHECK_FIELDS, BADGE_LABELS, scale, theme.BADGE_TEXT)
            row_h = max(24, self.badges._layout()[1] + 8)
            ttk.Style(self).configure("Treeview", rowheight=row_h)
        except Exception:
            self.badges = None

    def _visible_columns(self):
        return [c[0] for c in COLUMNS if not c[4] or self.column_vars[c[0]].get()]

    def _apply_columns(self, save=True):
        self.tree["displaycolumns"] = self._visible_columns()
        if save:
            hidden = [k for k, v in self.column_vars.items() if not v.get()]
            if not self.var_badges.get():
                hidden.append("#0")
            self.settings.set("hidden_columns", hidden)
        self._fit_columns()

    def _fit_columns(self):
        """Dopasowuje szerokości kolumn do okna, żeby kolumna wyboru była zawsze widoczna."""
        avail = self.tree.winfo_width()
        if avail < 50:
            return
        if not self.var_badges.get():
            badge_w = 28
        else:
            badge_w = (self.badges.width() + 48) if self.badges else 230
        self.tree.column("#0", width=badge_w, stretch=False)
        visible = self._visible_columns()
        base = {c[0]: c[2] for c in COLUMNS if c[0] in visible}
        total = sum(base.values())
        scale = max(avail - badge_w - 4, 300) / total
        for key, width in base.items():
            self.tree.column(key, width=int(width * scale))

    def _column_at(self, x) -> str:
        col = self.tree.identify_column(x)
        if col == "#0":
            return "#0"
        index = int(col[1:]) - 1
        display = self.tree["displaycolumns"]
        if display in ("#all", ("#all",)):
            display = [c[0] for c in COLUMNS]
        return display[index] if 0 <= index < len(display) else ""

    # ------------------------------------------------------------ zadania w tle
    def _run_background(self, func, on_done):
        self.progress.configure(mode="indeterminate")
        self.progress.start(12)
        self.btn_search.configure(state="disabled")
        self.btn_file.configure(state="disabled")

        def worker():
            started = time.perf_counter()
            try:
                result, error = func(), None
            except Exception as exc:  # przekazujemy do wątku GUI
                result, error = None, exc
            self.jobs.put((on_done, result, error, time.perf_counter() - started))

        threading.Thread(target=worker, daemon=True).start()

    def _poll_jobs(self):
        try:
            while True:
                on_done, result, error, elapsed = self.jobs.get_nowait()
                self.progress.stop()
                self.progress.configure(mode="determinate", value=0)
                self.btn_file.configure(state="normal")
                self.btn_search.configure(state="normal" if self.offers else "disabled")
                on_done(result, error, elapsed)
        except queue.Empty:
            pass
        if self.winfo_exists():
            self.after(100, self._poll_jobs)

    # ------------------------------------------------------------------ plik
    def choose_file(self):
        path = filedialog.askopenfilename(
            title="Wybierz plik z ofertami",
            filetypes=[("Pliki z ofertami", "*.xlsx *.csv"), ("Excel", "*.xlsx"), ("CSV", "*.csv"), ("Wszystkie", "*.*")],
        )
        if path:
            self.load_file(path)

    def load_file(self, path: str):
        self.file_path = path
        self.var_file.set(os.path.basename(path))
        self.var_status.set("Wczytywanie pliku…")
        def job():
            offers = load_offers(path)
            return offers, engine.OfferIndex(offers)

        self._run_background(job, self._loaded)

    def _loaded(self, loaded, error, elapsed):
        if error:
            self.offers = []
            self.index = None
            self._set_find_state(False)
            self.btn_search.configure(state="disabled")
            msg = str(error) if isinstance(error, OffersFileError) else f"Nie udało się wczytać pliku:\n{error}"
            self.var_status.set("Błąd wczytywania pliku.")
            messagebox.showerror("Błąd pliku", msg)
            return
        offers, self.index = loaded
        self.offers = offers
        self.result = None
        self._set_find_state(True)
        self._add_sources_from_file()
        self.btn_search.configure(state="normal")
        name = os.path.basename(self.file_path)
        if len(name) > 28:
            name = name[:26] + "…"
        self.var_file.set(f"{name}\n{_num(len(offers))} ofert")
        archived = sum(1 for o in offers if o.archived)
        inactive = sum(1 for o in offers if not o.active)
        self.var_status.set(
            f"Wczytano {_num(len(offers))} ofert w {elapsed:.1f} s (zarchiwizowane: {_num(archived)}, "
            f"nieaktywne: {_num(inactive)}). Ustaw filtry i kliknij „Wyszukaj duble”."
        )
        self._clear_results()

    # --------------------------------------------------------------- wyszukiwanie
    def search(self):
        keys = [k for k, v in ((engine.KEY_SKU, self.var_sku), (engine.KEY_EAN, self.var_ean),
                               (engine.KEY_NAME, self.var_name)) if v.get()]
        if not keys:
            messagebox.showwarning("Filtry", "Zaznacz co najmniej jedno pole: SKU, EAN lub Nazwa.")
            return
        sources = {k for k, v in self.source_vars.items() if v.get()}
        if not sources:
            messagebox.showwarning("Filtry", "Wybierz co najmniej jedno dopuszczalne źródło pochodzenia oferty docelowej.")
            return
        tolerance = PRICE_OPTIONS[self.var_price.get()][1]
        if tolerance == 0.15 and not messagebox.askokcancel(
            "Ostrożnie",
            "Tolerancja 15% może połączyć różne produkty (np. inne warianty lub rozmiary).\n"
            "Przejrzyj wyniki uważnie przed eksportem. Kontynuować?",
        ):
            return
        limit = dict(GROUP_LIMITS).get(self.var_limit.get())
        opts = engine.SearchOptions(
            keys=keys, mode=self.var_mode.get(), price_tolerance=tolerance,
            skip_archived=self.var_skip_archived.get(), skip_inactive=self.var_skip_inactive.get(),
            max_group_size=limit, target_sources=sources,
        )
        offers = self.offers
        self.var_status.set("Szukam dubli…")
        self._run_background(lambda: engine.search(offers, opts), self._found)

    def _found(self, result, error, elapsed):
        if error:
            messagebox.showerror("Błąd", str(error))
            self.var_status.set("Błąd wyszukiwania.")
            return
        self.result = result
        self.all_groups = result.groups
        self.last_export = None
        self.btn_report.configure(state="disabled")
        self._apply_result_filter()
        big = sum(1 for g in self.all_groups if len(g.offers) > 2)
        notes = []
        if result.considered != result.total_offers:
            notes.append(f"{_num(result.total_offers - result.considered)} ofert wg filtrów")
        if result.skipped_no_target:
            notes.append(f"{result.skipped_no_target} grup bez oferty z dopuszczalnym źródłem")
        if result.skipped_too_big:
            notes.append(f"{result.skipped_too_big} grup powyżej limitu")
        extra = f" Pominięto: {'; '.join(notes)}." if notes else ""
        self.var_status.set(
            f"Znaleziono {_num(len(self.all_groups))} grup dubli ({big} z więcej niż 2 kopiami). "
            f"Czas: {elapsed:.1f} s.{extra}"
        )
        if not self.all_groups:
            messagebox.showinfo("Wynik", "Nie znaleziono dubli dla wybranych filtrów.")

    # ------------------------------------------------------------------ drzewo
    def _clear_results(self):
        self.groups = []
        self.all_groups = []
        self.base_groups = []
        self.search_active = False
        self.found_items = set()
        self.btn_find_clear.configure(state="disabled")
        self.tree.delete(*self.tree.get_children())
        self.item_group.clear()
        self.item_offer.clear()
        self.group_item.clear()
        self.var_summary.set("")
        self.var_effect.set("")
        self.btn_export.configure(state="disabled")
        self.btn_report.configure(state="disabled")
        self.btn_approval.configure(state="disabled")
        self.last_export = None

    def _reset_result_filter(self):
        for var in self.result_filter_vars.values():
            var.set(False)
        self._apply_result_filter()

    def _group_visible(self, group, compliance) -> bool:
        want = {st for st in (engine.PRICE_IDENTICAL, engine.PRICE_WITHIN)
                if self.result_filter_vars[("Cena", st)].get()}
        if want:
            tol = self.result.options.price_tolerance if self.result and self.result.options else None
            if engine.group_price_state(group, tol) not in want:
                return False
        for field, _label in RESULT_FILTERS:
            want_ok = self.result_filter_vars[(field, engine.OK)].get()
            want_diff = self.result_filter_vars[(field, engine.DIFF)].get()
            if want_ok == want_diff:  # oba lub żaden = bez filtra
                continue
            if compliance[field] != (engine.OK if want_ok else engine.DIFF):
                return False
        return True

    def _apply_result_filter(self):
        self.base_groups = [g for g in self.all_groups if self._group_visible(g, engine.group_compliance(g))]
        self.groups = self.base_groups
        self.search_active = False
        self.found_items = set()
        self.btn_find_clear.configure(state="disabled")
        self._fill_tree()
        state = "normal" if self.base_groups else "disabled"
        self.btn_export.configure(state=state)
        self.btn_approval.configure(state=state)

    def _fill_tree(self):
        groups = self.groups
        self.tree.delete(*self.tree.get_children())
        self.item_group.clear()
        self.item_offer.clear()
        self.group_item.clear()
        for group in groups:
            gid = self.tree.insert("", "end", text="", open=False, tags=("group",))
            self.item_group[gid] = group
            self.group_item[group.number] = gid
            for offer in group.offers:
                oid = self.tree.insert(gid, "end", text="")
                self.item_group[oid] = group
                self.item_offer[oid] = offer.id
                if offer.id in self.found_ids:
                    self.found_items.add(oid)
            self._refresh_group(group)
        self._update_summary()

    @property
    def found_ids(self) -> set:
        return getattr(self, "_found_ids", set()) if self.search_active else set()

    def _offer_values(self, group, offer):
        is_target = offer.id == group.target_id
        return (
            offer.name,
            "★ docelowa" if is_target else "przenieś",
            offer.id, offer.sku, offer.ean, _fmt_price(offer.price), offer.sold,
            "tak" if offer.buyable else "nie", "aktywna" if offer.active else "nieaktywna",
            engine.source_label(offer.source_type) if offer.source_type else "brak",
            "",
            "" if is_target else (CHECK_ON if offer.id in group.selected else CHECK_OFF),
        )

    def _badge(self, states):
        return self.badges.get(states) if self.badges else ""

    def _badge_text(self, states):
        marks = {engine.OK: "✔", engine.DIFF: "✘", engine.NA: "–"}
        return "  ".join(f"{BADGE_LABELS[f]} {marks[states[f]]}" for f in engine.CHECK_FIELDS)

    def _refresh_group(self, group):
        gid = self.group_item.get(group.number)
        if gid is None:
            return
        target = group.target
        for child in self.tree.get_children(gid):
            offer = next(o for o in group.offers if o.id == self.item_offer[child])
            is_target = offer.id == group.target_id
            if is_target:
                states = {f: engine.OK for f in engine.CHECK_FIELDS}
                states["RSS"] = engine.OK if offer.is_rss else engine.DIFF
            else:
                states = engine.compare_to_target(offer, target)
            tags = ("target",) if is_target else ()
            if child in self.found_items:
                tags += ("found",)
            self._set_item(child, states, self._offer_values(group, offer), tags)
        n_sel, n_all = len(group.selected), len(group.others)
        mark = CHECK_ON if n_sel == n_all else (CHECK_OFF if n_sel == 0 else CHECK_PART)
        values = (target.name, f"{len(group.offers)} oferty · {group.matched_by}", "", "", "", "", "", "", "", "",
                  "Porównaj", mark)
        self._set_item(gid, engine.group_compliance(group), values, ("group",))

    def _set_item(self, item, states, values, tags):
        if self.badges:
            self.tree.item(item, image=self._badge(states), text="", values=values, tags=tags)
        else:
            self.tree.item(item, text=self._badge_text(states), values=values, tags=tags)

    def _update_summary(self):
        base = self.base_groups
        selected = sum(len(g.selected) for g in base)
        movable = sum(len(g.others) for g in base)
        covered = sum(len(g.offers) for g in base)
        shown = f"{_num(len(base))}" + (
            f" (z {_num(len(self.all_groups))})" if len(base) != len(self.all_groups) else "")
        self.var_summary.set(
            f"Grup: {shown}   ·   obejmują {_num(covered)} ofert   ·   "
            f"zaznaczono {_num(selected)} z {_num(movable)} ofert do przeniesienia"
        )
        total = self.result.total_offers if self.result else len(self.offers)
        if not base:
            self.var_effect.set("")
            return
        if selected:
            prefix, n = "", selected
            scope = sum(len(g.selected) + (1 if g.selected else 0) for g in base)
        else:  # nic nie zaznaczono - pokaż efekt po zaznaczeniu wszystkich
            prefix, n, scope = "Po zaznaczeniu wszystkich: ", movable, covered
        self.var_effect.set(
            f"{prefix}z {_num(scope)} ofert w grupach zostanie {_num(scope - n)}\n"
            f"cały plik: {_num(total)} → {_num(total - n)} ofert (mniej o {_num(n)})"
        )

    def _toggle_item(self, item):
        group = self.item_group.get(item)
        if group is None:
            return
        offer_id = self.item_offer.get(item)
        if offer_id is None:  # wiersz grupy
            if len(group.selected) == len(group.others):
                group.selected.clear()
            else:
                group.selected = {o.id for o in group.others}
        elif offer_id != group.target_id:
            group.selected ^= {offer_id}
        self._refresh_group(group)
        self._update_summary()

    def _on_click(self, event):
        if self.tree.identify_region(event.x, event.y) != "cell":
            return
        item = self.tree.identify_row(event.y)
        if not item:
            return
        column = self._column_at(event.x)
        if column == "check":
            self._toggle_item(item)
            return "break"
        if column == "id" and item in self.item_offer:
            self.copy_to_clipboard(self.item_offer[item])
        if column == "photo" and item in self.item_group:
            self.open_compare(self.item_group[item])
            return "break"

    def _on_space(self, _event):
        item = self.tree.focus()
        if item:
            self._toggle_item(item)
        return "break"

    def _on_double(self, event):
        item = self.tree.identify_row(event.y)
        if item in self.item_offer and self._column_at(event.x) not in ("check", "id", "photo"):
            self.tree.selection_set(item)
            self.make_selected_target()
            return "break"

    def _on_right_click(self, event):
        item = self.tree.identify_row(event.y)
        if item:
            self.tree.selection_set(item)
            self.tree.focus(item)
            self.menu.tk_popup(event.x_root, event.y_root)

    # ------------------------------------------------------------- akcje wierszy
    def copy_to_clipboard(self, value: str):
        self.clipboard_clear()
        self.clipboard_append(value)
        self.update_idletasks()
        self.toast(f"Skopiowano do schowka: {value}")

    def toast(self, text: str):
        self.toast_label.configure(text=text)
        self.toast_label.place(relx=0.5, rely=1.0, y=-110, anchor="s")
        self.toast_label.lift()
        if self._toast_job:
            self.after_cancel(self._toast_job)
        self._toast_job = self.after(1800, self.toast_label.place_forget)

    def _copy_selected_id(self):
        selection = self.tree.selection()
        if selection and selection[0] in self.item_offer:
            self.copy_to_clipboard(self.item_offer[selection[0]])
        elif selection and selection[0] in self.item_group:
            self.copy_to_clipboard(self.item_group[selection[0]].target_id)

    def _compare_selected(self):
        selection = self.tree.selection()
        if selection and selection[0] in self.item_group:
            self.open_compare(self.item_group[selection[0]])

    def open_compare(self, group):
        from niezbednik.core import network
        from niezbednik.modules.deduplikacja.images import ImageCompareWindow

        if network.is_offline():
            messagebox.showinfo(
                "Tryb bezpieczny",
                "Tryb bezpieczny jest włączony, więc program nie pobiera zdjęć z internetu.\n\n"
                "Aby porównać zdjęcia, wyłącz tryb bezpieczny ikoną tarczy w prawym górnym rogu. "
                "Kolumna „Zgodność” nadal porównuje zdjęcia po skrótach zapisanych w pliku, bez pobierania.")
            return

        ImageCompareWindow(self, group)

    def make_selected_target(self):
        selection = self.tree.selection()
        if not selection or selection[0] not in self.item_offer:
            messagebox.showinfo("Oferta docelowa", "Zaznacz w tabeli ofertę (nie wiersz grupy), która ma zostać docelową.")
            return
        item = selection[0]
        group = self.item_group[item]
        group.set_target(self.item_offer[item])
        self._refresh_group(group)
        self._update_summary()

    def select_all(self, value: bool):
        for group in self.groups:
            group.selected = {o.id for o in group.others} if value else set()
            self._refresh_group(group)
        self._update_summary()

    def toggle_expand(self):
        roots = self.tree.get_children()
        if not roots:
            return
        expand = not self.tree.item(roots[0], "open")
        for gid in roots:
            self.tree.item(gid, open=expand)

    # ------------------------------------------------------------------ eksport
    def export(self):
        pairs = [p for g in self.base_groups for p in g.pairs()]
        if not pairs:
            messagebox.showwarning("Eksport", "Nie zaznaczono żadnej pozycji. Zaznacz duble checkboxem lub kliknij „Zaznacz wszystkie”.")
            return
        out_dir = self.settings.output_dir_for(self.file_path)
        try:
            os.makedirs(out_dir, exist_ok=True)
        except OSError:
            out_dir = os.path.expanduser("~")
        now = datetime.now()
        default_name = f"deduplikacja_{now:%Y-%m-%d_%H%M%S}.csv"
        if self.settings.get("always_ask"):
            path = filedialog.asksaveasfilename(
                title="Zapisz plik deduplikacji", defaultextension=".csv", initialdir=out_dir,
                initialfile=default_name, filetypes=[("CSV", "*.csv")],
            )
            if not path:
                return
        else:
            path = os.path.join(out_dir, default_name)

        ratings, sold, redirect = self.var_ratings.get(), self.var_sold.get(), self.var_redirect.get()
        try:
            count = engine.write_csv(path, pairs, ratings, sold, redirect)
            backup_path = ""
            if self.settings.get("backup"):
                root, _ext = os.path.splitext(path)
                backup_path = root + "_backup.csv"
                rows = engine.build_backup_rows(
                    self.base_groups, ratings, sold, redirect, os.path.basename(path),
                    os.path.basename(self.file_path or ""), f"{now:%Y-%m-%d %H:%M:%S}",
                )
                engine.write_backup(backup_path, rows)
        except OSError as exc:
            messagebox.showerror("Eksport", f"Nie udało się zapisać pliku:\n{exc}")
            return
        self.var_status.set(f"Zapisano {count} wierszy do pliku {path}")
        info = f"Zapisano {count} par ofert do pliku:\n{path}"
        if backup_path:
            info += f"\n\nKopia (backup) z opisem zmian:\n{backup_path}"
        from niezbednik.modules.deduplikacja.report import ExportSnapshot

        self.last_export = ExportSnapshot(
            pairs=[(o, g.target) for g in self.base_groups for o in g.others if o.id in g.selected],
            total_offers=self.result.total_offers if self.result else len(self.offers),
            csv_path=path, backup_path=backup_path, input_name=os.path.basename(self.file_path or ""),
            ratings=ratings, sold_counters=sold, redirect=redirect, created=now,
            match_keys=self._match_keys(), match_mode=self._match_mode(),
        )
        self.btn_report.configure(state="normal")
        messagebox.showinfo("Eksport", info)

    def open_approval(self):
        """Propozycja deduplikacji do akceptacji sprzedawcy - przed wygenerowaniem pliku CSV."""
        pairs = [(o, g.target) for g in self.base_groups for o in g.others if o.id in g.selected]
        if not pairs:
            messagebox.showwarning("Raport do akceptacji",
                                   "Zaznacz duble, które chcesz zaproponować sprzedawcy (lub kliknij „Zaznacz wszystkie”).")
            return
        from niezbednik.modules.deduplikacja.report import ExportSnapshot
        from niezbednik.modules.deduplikacja.report_dialog import ReportDialog

        now = datetime.now()
        out_dir = self.settings.output_dir_for(self.file_path)
        snapshot = ExportSnapshot(
            pairs=pairs, total_offers=self.result.total_offers if self.result else len(self.offers),
            csv_path=os.path.join(out_dir, f"propozycja_deduplikacji_{now:%Y-%m-%d_%H%M%S}.csv"), backup_path="",
            input_name=os.path.basename(self.file_path or ""), ratings=self.var_ratings.get(),
            sold_counters=self.var_sold.get(), redirect=self.var_redirect.get(), created=now, approval=True,
            match_keys=self._match_keys(), match_mode=self._match_mode(),
        )
        ReportDialog(self, snapshot, self.settings)

    def open_report(self):
        if not self.last_export:
            messagebox.showinfo("Raport", "Najpierw wygeneruj plik CSV.")
            return
        from niezbednik.modules.deduplikacja.report_dialog import ReportDialog

        ReportDialog(self, self.last_export, self.settings)

    # ------------------------------------------------------------ wyszukiwarka
    def _match_keys(self) -> list:
        if self.result and self.result.options:
            return list(self.result.options.keys)
        return [k for k, v in ((engine.KEY_SKU, self.var_sku), (engine.KEY_EAN, self.var_ean),
                               (engine.KEY_NAME, self.var_name)) if v.get()]

    def _match_mode(self) -> str:
        if self.result and self.result.options:
            return self.result.options.mode
        return self.var_mode.get()

    def _set_find_state(self, enabled: bool):
        state = "normal" if enabled else "disabled"
        self.find_entry.configure(state=state)
        self.btn_find.configure(state=state)

    def find_offer(self):
        if not self.index:
            return
        query = self.var_find.get().strip()
        if not query:
            self.find_entry.focus_set()
            return
        field = dict((label, key) for key, label in engine.FIND_FIELDS).get(self.var_find_field.get(), engine.FIND_AUTO)
        matches = self.index.find(query, field)
        if not matches:
            messagebox.showinfo("Znajdź ofertę", f"Nie znaleziono oferty dla: {query}\n"
                                "Sprawdź numer albo wybierz inne pole wyszukiwania.")
            return
        diags = [engine.diagnose(o, self.index, self.result, self.base_groups) for o in matches]
        in_groups = []
        for d in diags:
            if d.group is not None and d.group not in in_groups:
                in_groups.append(d.group)
        outside = [d for d in diags if d.group is None]

        if in_groups:
            self.search_active = True
            self._found_ids = {d.offer.id for d in diags if d.group is not None}
            self.found_items = set()
            self.groups = in_groups
            self._fill_tree()
            first = None
            for gid in self.tree.get_children():
                self.tree.item(gid, open=True)
            for item in self.found_items:
                first = first or item
            if first:
                self.tree.selection_set(first)
                self.tree.see(first)
            self.btn_find_clear.configure(state="normal")
        hidden = sum(1 for d in diags if d.hidden_by_filter)
        parts = [f"Znaleziono ofert: {_num(len(matches))}"]
        if in_groups:
            n_in = sum(1 for d in diags if d.group is not None)
            parts.append(f"w grupach: {_num(n_in)} (grup: {_num(len(in_groups))}, podświetlone na żółto)")
        if outside:
            parts.append(f"poza grupami: {_num(len(outside))}")
        if hidden:
            parts.append(f"{hidden} z nich w grupach ukrytych filtrem wyników")
        self.var_status.set(" · ".join(parts) + ".")
        if outside:
            from niezbednik.modules.deduplikacja.offer_info import OfferInfoDialog

            OfferInfoDialog(self, outside, total=len(matches))

    def clear_find(self):
        self.var_find.set("")
        self._apply_result_filter()
        self.var_status.set("Pokazano wszystkie grupy.")
