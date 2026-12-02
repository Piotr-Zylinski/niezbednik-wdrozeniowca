"""Okno „Wyślij sprzedawcy raport”: podgląd raportu, kopiowanie treści, szkic maila."""
from __future__ import annotations

import tkinter as tk
from tkinter import messagebox, ttk

from niezbednik.core import mail
from niezbednik.modules.deduplikacja import report
from niezbednik.ui import theme

DEFAULT_SUBJECT = "Deduplikacja ofert - podsumowanie"
APPROVAL_SUBJECT = "Deduplikacja ofert - prośba o akceptację"


class ReportDialog(tk.Toplevel):
    def __init__(self, parent, snapshot: report.ExportSnapshot, settings):
        super().__init__(parent)
        self.snapshot = snapshot
        self.settings = settings
        self.title("Propozycja deduplikacji do akceptacji sprzedawcy" if snapshot.approval
                   else "Raport z deduplikacji dla sprzedawcy")
        self.configure(bg=theme.CONTENT_BG)
        self.transient(parent.winfo_toplevel())
        self.geometry("820x660")
        self.minsize(640, 480)

        self.var_to = tk.StringVar(value=settings.get("last_seller_email") or "")
        self.var_subject = tk.StringVar(value=APPROVAL_SUBJECT if snapshot.approval else DEFAULT_SUBJECT)
        self.var_kind = tk.StringVar(value="default")

        frame = ttk.Frame(self, style="Card.TFrame", padding=16)
        frame.pack(fill="both", expand=True, padx=12, pady=12)
        frame.columnconfigure(1, weight=1)

        ttk.Label(frame, text="E-mail sprzedawcy:", style="Card.TLabel").grid(row=0, column=0, sticky="w")
        entry = ttk.Entry(frame, textvariable=self.var_to)
        entry.grid(row=0, column=1, sticky="we", padx=(8, 0))
        entry.focus_set()
        ttk.Label(frame, text="Temat:", style="Card.TLabel").grid(row=1, column=0, sticky="w", pady=(6, 0))
        ttk.Entry(frame, textvariable=self.var_subject).grid(row=1, column=1, sticky="we", padx=(8, 0), pady=(6, 0))

        kind = ttk.Frame(frame, style="Card.TFrame")
        kind.grid(row=2, column=0, columnspan=2, sticky="w", pady=(10, 4))
        ttk.Label(kind, text="Raport:", style="Card.TLabel").pack(side="left")
        ttk.Radiobutton(kind, text="domyślny (podsumowanie i 10 przykładów)", value="default",
                        variable=self.var_kind, style="Card.TRadiobutton").pack(side="left", padx=(8, 0))
        ttk.Radiobutton(kind, text="pełny (cała lista w pliku tekstowym)", value="full",
                        variable=self.var_kind, style="Card.TRadiobutton").pack(side="left", padx=(12, 0))

        if snapshot.approval:
            ttk.Label(frame, text="Propozycja przed deduplikacją: sprzedawca odpowiada mailem, czy akceptuje zmiany. "
                                  "Plik CSV nie jest jeszcze generowany.", style="Warn.TLabel").grid(
                row=8, column=0, columnspan=2, sticky="w", pady=(8, 0))
        ttk.Label(frame, text=f"Podsumowanie: {report._num(snapshot.scope)} ofert w grupach → zostaje "
                              f"{report._num(snapshot.targets)} (mniej o {report._num(snapshot.removed)}); cały plik: "
                              f"{report._num(snapshot.total_offers)} → {report._num(snapshot.remaining)}.",
                  style="Muted.TLabel").grid(
            row=3, column=0, columnspan=2, sticky="w")
        ttk.Label(frame, text="Podgląd treści (możesz ją edytować przed skopiowaniem lub otwarciem szkicu):",
                  style="Card.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 2))
        text_frame = ttk.Frame(frame, style="Card.TFrame")
        text_frame.grid(row=5, column=0, columnspan=2, sticky="nsew")
        frame.rowconfigure(5, weight=1)
        self.text = tk.Text(text_frame, wrap="word", font=("Segoe UI", 10), relief="solid", borderwidth=1,
                            padx=8, pady=6, undo=True)
        theme.style_text(self.text)
        scroll = ttk.Scrollbar(text_frame, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=scroll.set)
        self.text.pack(side="left", fill="both", expand=True)
        scroll.pack(side="right", fill="y")
        self.text.insert("1.0", report.default_report(snapshot, settings.get("report_signature") or ""))

        self.var_full_info = tk.StringVar(value="")
        ttk.Label(frame, textvariable=self.var_full_info, style="Muted.TLabel", wraplength=760).grid(
            row=6, column=0, columnspan=2, sticky="w", pady=(6, 0))
        self.var_kind.trace_add("write", lambda *_: self._kind_changed())

        buttons = ttk.Frame(frame, style="Card.TFrame")
        buttons.grid(row=7, column=0, columnspan=2, sticky="we", pady=(12, 0))
        ttk.Button(buttons, text="Zamknij", command=self.destroy).pack(side="right")
        ttk.Button(buttons, text="Otwórz szkic maila", style="Accent.TButton", command=self.open_draft).pack(
            side="right", padx=6)
        ttk.Button(buttons, text="Kopiuj treść", command=self.copy_text).pack(side="right")
        self.btn_full = ttk.Button(buttons, text="Otwórz pełny raport", command=self.open_full)
        self.btn_full.pack(side="left")
        self.full_path: str | None = None

    def _body(self) -> str:
        return self.text.get("1.0", "end").rstrip() + "\n"

    def _kind_changed(self):
        if self.var_kind.get() == "full":
            self.var_full_info.set(
                "Pełna lista zostanie zapisana do pliku tekstowego obok pliku CSV i otwarta w Notatniku. "
                "Dołącz ją do wiadomości lub wklej jej treść samodzielnie."
            )
        else:
            self.var_full_info.set("")

    def _ensure_full(self) -> str | None:
        try:
            self.full_path = report.save_full_report(self.snapshot, self.settings.get("report_signature") or "")
            return self.full_path
        except OSError as exc:
            messagebox.showerror("Raport", f"Nie udało się zapisać pełnego raportu:\n{exc}", parent=self)
            return None

    def open_full(self):
        path = self._ensure_full()
        if path:
            try:
                mail.open_file(path)
            except OSError as exc:
                messagebox.showerror("Raport", f"Nie udało się otworzyć pliku:\n{exc}", parent=self)

    def copy_text(self):
        self.clipboard_clear()
        self.clipboard_append(self._body())
        self.update_idletasks()
        messagebox.showinfo("Raport", "Treść raportu skopiowano do schowka. Wklej ją do zadania lub maila (Ctrl+V).",
                            parent=self)

    def open_draft(self):
        body = self._body()
        try:
            mail.valid_emails(self.var_to.get())
        except mail.MailError as exc:
            messagebox.showwarning("Raport", str(exc), parent=self)
            return
        full_note = ""
        if self.var_kind.get() == "full":
            path = self._ensure_full()
            if not path:
                return
            self.open_full()
            full_note = f"\n\nPełny raport zapisano w pliku:\n{path}\nDołącz go do wiadomości."
        self.clipboard_clear()
        self.clipboard_append(body)
        self.update_idletasks()
        try:
            truncated = mail.open_draft(self.var_to.get(), self.var_subject.get(), body)
        except mail.MailError as exc:
            messagebox.showerror("Raport", f"{exc}\n\nTreść raportu jest w schowku.", parent=self)
            return
        self.settings.set("last_seller_email", self.var_to.get().strip())
        msg = "Otworzono szkic wiadomości w programie pocztowym. Sprawdź treść i wyślij."
        if truncated:
            msg += ("\n\nTreść była za długa dla szkicu i została skrócona. Pełna treść jest w schowku: "
                    "zaznacz treść szkicu i wklej ją (Ctrl+V).")
        else:
            msg += "\n\nTreść jest też w schowku."
        messagebox.showinfo("Raport", msg + full_note, parent=self)
