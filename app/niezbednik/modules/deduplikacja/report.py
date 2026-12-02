"""Raport dla sprzedawcy po deduplikacji: wersja domyślna (do maila) i pełna (plik tekstowy)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import datetime

SAMPLE_SIZE = 10


@dataclass
class ExportSnapshot:
    """Stan w chwili wygenerowania pliku CSV - raport opisuje dokładnie to, co trafiło do pliku."""
    pairs: list  # [(old Offer, new Offer)]
    total_offers: int
    csv_path: str
    backup_path: str
    input_name: str
    ratings: bool
    sold_counters: bool
    redirect: bool
    created: datetime = field(default_factory=datetime.now)
    approval: bool = False  # True = propozycja do akceptacji (przed deduplikacją)
    match_keys: list = field(default_factory=list)  # pola z „Dopasuj po” (sku/ean/name)
    match_mode: str = "all"

    @property
    def removed(self) -> int:
        return len(self.pairs)

    @property
    def remaining(self) -> int:
        return self.total_offers - self.removed

    @property
    def targets(self) -> int:
        return len({new.id for _old, new in self.pairs})

    @property
    def scope(self) -> int:
        """Oferty objęte deduplikacją: zdublowane + docelowe."""
        return self.removed + self.targets


def _num(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _moved(s: ExportSnapshot) -> str:
    parts = []
    if s.ratings:
        parts.append("oceny i recenzje")
    if s.sold_counters:
        parts.append("liczniki sprzedanych sztuk")
    if s.redirect:
        parts.append("przekierowanie ze zdublowanych ofert")
    if not parts:
        return ""
    return "Na oferty docelowe przeniesiono: " + ", ".join(parts) + "."


def seller_request(s: ExportSnapshot) -> str:
    """Prośba do sprzedawcy o wskazanie dubli, które nie trafiły do deduplikacji."""
    from niezbednik.modules.deduplikacja.engine import same_phrase

    same = same_phrase(s.match_keys, s.match_mode) or "o tych samych danych"
    scope = "nie zostały ujęte w tej propozycji deduplikacji" if s.approval else "nie podlegały deduplikacji"
    return (f"Jeżeli znaleźli Państwo jeszcze inne duble, prosimy o wskazanie ofert {same}, które {scope}. "
            "Niepołączoną ofertę prosimy wskazać, podając jej ID lub ID zewnętrzne widoczne na liście produktów.")


def _line(i: int, old, new) -> str:
    sku = f", SKU {old.sku}" if old.sku else ""
    return f"{i}. {old.name} (ID {old.id}{sku}) → oferta docelowa ID {new.id}"


def approval_report(s: ExportSnapshot, signature: str = "", sample: int = SAMPLE_SIZE) -> str:
    """Propozycja deduplikacji do akceptacji przez sprzedawcę (przed wykonaniem zmian)."""
    lines = [
        "Dzień dobry,",
        "",
        "przygotowaliśmy propozycję deduplikacji Państwa ofert i przed jej wykonaniem prosimy o akceptację.",
        f"Propozycja obejmuje {_num(s.scope)} ofert w {_num(s.targets)} grupach duplikatów. "
        f"Proponujemy połączyć {_num(s.removed)} zdublowanych ofert z {_num(s.targets)} ofertami docelowymi, "
        f"więc z {_num(s.scope)} ofert objętych propozycją zostanie {_num(s.targets)}.",
        f"Łączna liczba Państwa ofert zmniejszy się z {_num(s.total_offers)} do {_num(s.remaining)}.",
    ]
    moved = _moved(s)
    if moved:
        lines.append(moved.replace("Na oferty docelowe przeniesiono:", "Na oferty docelowe zostaną przeniesione:"))
    shown = s.pairs[:sample]
    if shown:
        lines += ["", f"Poniżej {len(shown)} przykładowych ofert objętych propozycją:" if len(s.pairs) > len(shown)
                  else "Lista ofert objętych propozycją:"]
        lines += [_line(i, old, new) for i, (old, new) in enumerate(shown, start=1)]
        if len(s.pairs) > len(shown):
            lines.append(f"… oraz {_num(len(s.pairs) - len(shown))} kolejnych ofert.")
    lines += [
        "",
        "Prosimy o odpowiedź na tę wiadomość z informacją, czy wyrażają Państwo zgodę na przeprowadzenie "
        "deduplikacji w tym zakresie. Jeśli którejś z ofert nie należy łączyć, prosimy o wskazanie jej ID.",
        "Do czasu otrzymania zgody nie wprowadzimy żadnych zmian.",
        "",
        seller_request(s),
        "",
        signature.strip() or "Pozdrawiam",
    ]
    return "\n".join(lines) + "\n"


def default_report(s: ExportSnapshot, signature: str = "", sample: int = SAMPLE_SIZE) -> str:
    if s.approval:
        return approval_report(s, signature, sample)
    lines = [
        "Dzień dobry,",
        "",
        "kontaktuję się w sprawie przeprowadzonej deduplikacji ofert.",
        f"Deduplikacja objęła {_num(s.scope)} ofert w {_num(s.targets)} grupach duplikatów. "
        f"Zdeduplikowano {_num(s.removed)} zdublowanych ofert, łącząc je z {_num(s.targets)} ofertami docelowymi, "
        f"więc z {_num(s.scope)} ofert objętych deduplikacją zostało {_num(s.targets)}.",
        f"Łączna liczba ofert zmniejszyła się z {_num(s.total_offers)} do {_num(s.remaining)}.",
    ]
    moved = _moved(s)
    if moved:
        lines.append(moved)
    shown = s.pairs[:sample]
    if shown:
        lines += ["", f"Poniżej {len(shown)} przykładowych ofert, które zdeduplikowano:" if len(s.pairs) > len(shown)
                  else "Lista zdeduplikowanych ofert:"]
        lines += [_line(i, old, new) for i, (old, new) in enumerate(shown, start=1)]
        if len(s.pairs) > len(shown):
            lines.append(f"… oraz {_num(len(s.pairs) - len(shown))} kolejnych ofert.")
    lines += ["", seller_request(s), "", "W razie pytań pozostaję do dyspozycji.", "", signature.strip() or "Pozdrawiam"]
    return "\n".join(lines) + "\n"


def full_report(s: ExportSnapshot, signature: str = "") -> str:
    lines = [
        "PROPOZYCJA DEDUPLIKACJI OFERT - DO AKCEPTACJI" if s.approval else "RAPORT Z DEDUPLIKACJI OFERT",
        f"Data: {s.created:%Y-%m-%d %H:%M}",
        f"Plik wejściowy: {s.input_name}",
    ]
    if not s.approval:
        lines.append(f"Plik deduplikacji: {os.path.basename(s.csv_path)}")
    lines += [
        "",
        f"Oferty objęte {'propozycją' if s.approval else 'deduplikacją'} (w grupach): {_num(s.scope)}",
        f"{'Oferty do połączenia' if s.approval else 'Zdeduplikowane oferty'}: {_num(s.removed)}",
        f"Oferty docelowe (zostają): {_num(s.targets)}",
        f"Wszystkie oferty przed deduplikacją: {_num(s.total_offers)}",
        f"Wszystkie oferty po deduplikacji: {_num(s.remaining)}",
    ]
    moved = _moved(s)
    if moved:
        lines.append(moved.replace("przeniesiono:", "zostaną przeniesione:") if s.approval else moved)
    title = "PEŁNA LISTA OFERT OBJĘTYCH PROPOZYCJĄ" if s.approval else "PEŁNA LISTA ZDEDUPLIKOWANYCH OFERT"
    lines += ["", title, "-" * 60]
    for i, (old, new) in enumerate(s.pairs, start=1):
        lines.append(f"{i}. ID {old.id} → ID {new.id}")
        lines.append(f"   oferta zdublowana: {old.name}" + (f" | SKU {old.sku}" if old.sku else "") +
                     (f" | EAN {old.ean}" if old.ean else ""))
        lines.append(f"   oferta docelowa:   {new.name}" + (f" | SKU {new.sku}" if new.sku else ""))
    if s.approval:
        lines += ["", "Prosimy o odpowiedź mailową z akceptacją lub listą ID ofert, których nie należy łączyć."]
    lines += ["", seller_request(s)]
    lines += ["", signature.strip()] if signature.strip() else []
    return "\n".join(lines) + "\n"


def save_full_report(s: ExportSnapshot, signature: str = "") -> str:
    root, _ext = os.path.splitext(s.csv_path)
    path = root + ("_propozycja_pelna.txt" if s.approval else "_raport_pelny.txt")
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="\r\n") as handle:
        handle.write(full_report(s, signature))
    return path
