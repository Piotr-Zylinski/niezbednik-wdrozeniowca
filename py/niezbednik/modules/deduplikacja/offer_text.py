"""Opis oferty i powodów, dla których nie należy do żadnej grupy dubli."""
from __future__ import annotations

from niezbednik.modules.deduplikacja import engine

MAX_SHOWN = 30
MAX_SIMILAR = 10


def _price(o) -> str:
    return "brak" if o.price is None else f"{o.price:.2f}"


def _short_line(o) -> str:
    parts = [f"ID {o.id}"]
    if o.external_id:
        parts.append(f"ID zewn. {o.external_id}")
    parts.append(o.name or "(bez nazwy)")
    if o.sku:
        parts.append(f"SKU {o.sku}")
    if o.ean:
        parts.append(f"EAN {o.ean}")
    parts.append(f"cena {_price(o)}")
    parts.append("aktywna" if o.active else "nieaktywna")
    if o.archived:
        parts.append("zarchiwizowana")
    return " · ".join(parts)


def describe(diag: engine.OfferDiagnosis) -> str:
    o = diag.offer
    lines = [
        f"Oferta ID {o.id}" + (f"   ·   ID zewnętrzne {o.external_id}" if o.external_id else ""),
        f"Nazwa: {o.name or '(brak)'}",
        f"SKU: {o.sku or '(brak)'}   ·   EAN: {o.ean or '(brak)'}   ·   Cena: {_price(o)}   ·   Sprzedane: {o.sold}",
        f"Status: {'aktywna' if o.active else 'nieaktywna'}   ·   Kupowalna: {'tak' if o.buyable else 'nie'}   ·   "
        f"Zarchiwizowana: {'tak' if o.archived else 'nie'}   ·   "
        f"Źródło: {engine.source_label(o.source_type) if o.source_type else 'brak'}",
        "",
    ]
    if diag.group is not None:
        lines.append(f"WYNIK: oferta należy do grupy nr {diag.group.number} (dopasowanie: {diag.group.matched_by}).")
    else:
        lines.append("WYNIK: oferta NIE należy do żadnej grupy dubli.")
        lines.append("Dlaczego:")
        lines += [f"  • {r}" for r in diag.reasons]
    if diag.hints:
        lines.append("Wskazówka:")
        lines += [f"  • {h}" for h in diag.hints]
    for label, others in diag.similar.items():
        title = {"SKU": "to samo SKU", "EAN": "ten sam EAN", "Nazwa": "tę samą nazwę"}.get(label, label)
        lines.append(f"Inne oferty, które mają {title} ({len(others)}):")
        lines += [f"  – {_short_line(x)}" for x in others[:MAX_SIMILAR]]
        if len(others) > MAX_SIMILAR:
            lines.append(f"  … oraz {len(others) - MAX_SIMILAR} kolejnych")
    if not diag.similar:
        lines.append("Żadna inna oferta w pliku nie ma tego samego SKU, EAN ani nazwy.")
    return "\n".join(lines)


def describe_all(diags: list, total: int | None = None) -> str:
    shown = diags[:MAX_SHOWN]
    head = []
    if total and total > len(diags):
        head.append(f"Znalezione oferty: {total}, w tym poza grupami: {len(diags)}. "
                    "Oferty z grup są podświetlone w tabeli.")
    if len(diags) > len(shown):
        head.append(f"Pokazano pierwsze {len(shown)} z {len(diags)} ofert. Zawęź wyszukiwanie, aby zobaczyć resztę.")
    sep = "\n\n" + "─" * 70 + "\n\n"
    body = sep.join(describe(d) for d in shown)
    return ("\n".join(head) + "\n\n" if head else "") + body + "\n"
