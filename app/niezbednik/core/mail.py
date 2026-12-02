"""Otwieranie szkicu wiadomości w domyślnym programie pocztowym (mailto:)."""
from __future__ import annotations

import os
import re
import subprocess
import sys
import webbrowser
from urllib.parse import quote

EMAIL_RE = re.compile(r"^[^@\s;,]+@[^@\s;,]+\.[^@\s;,]+$")
# Windows przekazuje do programu pocztowego ok. 2000 znaków adresu mailto
MAX_MAILTO = 1900


class MailError(Exception):
    """Błąd z komunikatem dla użytkownika."""


def valid_emails(text: str) -> list[str]:
    """Zwraca listę adresów (rozdzielonych ; lub ,) albo zgłasza MailError."""
    parts = [p.strip() for p in re.split(r"[;,]", text or "") if p.strip()]
    if not parts:
        raise MailError("Wpisz adres e-mail sprzedawcy.")
    bad = [p for p in parts if not EMAIL_RE.match(p)]
    if bad:
        raise MailError("Nieprawidłowy adres e-mail: " + ", ".join(bad))
    return parts


def build_mailto(to: str, subject: str, body: str) -> tuple[str, bool]:
    """Zwraca (adres mailto, czy treść została skrócona)."""
    recipients = ",".join(valid_emails(to))
    body = body.replace("\r\n", "\n").replace("\n", "\r\n")

    def make(text):
        return f"mailto:{quote(recipients, safe='@,')}?subject={quote(subject)}&body={quote(text)}"

    url = make(body)
    if len(url) <= MAX_MAILTO:
        return url, False
    note = "\r\n\r\n[Treść skrócona - pełną treść wklej ze schowka (Ctrl+V)]"
    lo, hi = 0, len(body)
    while lo < hi:  # najdłuższy początek treści, który się mieści
        mid = (lo + hi + 1) // 2
        if len(make(body[:mid] + note)) <= MAX_MAILTO:
            lo = mid
        else:
            hi = mid - 1
    cut = body[:lo]
    if "\r\n" in cut:
        cut = cut[: cut.rfind("\r\n")]
    return make(cut + note), True


def open_draft(to: str, subject: str, body: str) -> bool:
    """Otwiera szkic w domyślnej poczcie. Zwraca True, gdy treść musiała zostać skrócona."""
    url, truncated = build_mailto(to, subject, body)
    try:
        if sys.platform == "win32":
            os.startfile(url)  # noqa: S606 - domyślny program pocztowy
        elif sys.platform == "darwin":
            subprocess.run(["open", url], check=True)
        elif not webbrowser.open(url):
            raise OSError("brak programu pocztowego")
    except OSError as exc:
        raise MailError(
            "Nie udało się otworzyć programu pocztowego. Ustaw domyślną aplikację poczty w Windows "
            f"(Ustawienia → Aplikacje → Aplikacje domyślne) albo użyj „Kopiuj treść”.\n\nSzczegóły: {exc}"
        ) from exc
    return truncated


def open_file(path: str) -> None:
    """Otwiera plik w domyślnym programie (np. Notatnik dla .txt)."""
    if sys.platform == "win32":
        os.startfile(path)  # noqa: S606
    elif sys.platform == "darwin":
        subprocess.run(["open", path], check=False)
    else:
        subprocess.run(["xdg-open", path], check=False)
