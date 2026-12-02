"""Most między stroną (JavaScript) a silnikiem programu (Python w przeglądarce).

Wszystkie dane żyją wyłącznie w pamięci tej karty przeglądarki. Nic nie jest wysyłane.
Funkcje przyjmują i zwracają JSON (tekst).
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
from datetime import datetime

from niezbednik.core.io_offers import OffersFileError, load_offers
from niezbednik.modules.deduplikacja import engine as dd
from niezbednik.modules.deduplikacja import report as rp
from niezbednik.modules.deduplikacja.offer_text import describe_all
from niezbednik.modules.porzadek import engine as pe

UPLOAD_DIR = "/tmp/pliki"
os.makedirs(UPLOAD_DIR, exist_ok=True)


def _num(n: int) -> str:
    return f"{n:,}".replace(",", " ")


def _fmt_price(value):
    return "" if value is None else f"{value:.2f}"


def _err(exc: Exception) -> str:
    return json.dumps({"error": str(exc)})


# =================================================================== Deduplikacja
class _Dedup:
    def __init__(self):
        self.reset()

    def reset(self):
        self.offers = []
        self.index = None
        self.result = None
        self.groups: dict[int, dd.DuplicateGroup] = {}
        self.file_name = ""
        self.snapshot = None


D = _Dedup()
PRICE_OPTIONS = [None, 0.05, 0.10, 0.15]
GROUP_LIMITS = {"none": None, "2": 2, "3": 3, "4": 4}


def dedup_reset() -> str:
    D.reset()
    return "{}"


def dedup_load(path: str, name: str) -> str:
    try:
        offers = load_offers(path)
    except OffersFileError as exc:
        return _err(exc)
    except Exception as exc:  # noqa: BLE001 - komunikat dla użytkownika
        return _err(Exception(f"Nie udało się wczytać pliku: {exc}"))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    D.reset()
    D.offers = offers
    D.index = dd.OfferIndex(offers)
    D.file_name = name
    known = {v for _l, vals in dd.SOURCE_OPTIONS for v in vals}
    extra_sources = sorted({o.source_type for o in offers if o.source_type not in known})
    return json.dumps({
        "count": len(offers),
        "archived": sum(1 for o in offers if o.archived),
        "inactive": sum(1 for o in offers if not o.active),
        "sources": [label for label, _v in dd.SOURCE_OPTIONS] + extra_sources,
    })


def _offer_json(group: dd.DuplicateGroup, offer) -> dict:
    is_target = offer.id == group.target_id
    if is_target:
        states = {f: dd.OK for f in dd.CHECK_FIELDS}
        states["RSS"] = dd.OK if offer.is_rss else dd.DIFF
    else:
        states = dd.compare_to_target(offer, group.target)
    return {
        "id": offer.id, "name": offer.name, "sku": offer.sku, "ean": offer.ean,
        "price": _fmt_price(offer.price), "sold": offer.sold,
        "buyable": offer.buyable, "active": offer.active,
        "source": dd.source_label(offer.source_type) if offer.source_type else "brak",
        "states": states,
        "img": [u for u in (offer.main_image()["url"], offer.main_image()["fallback"]) if u.startswith("https://")],
    }


def _group_json(group: dd.DuplicateGroup) -> dict:
    tol = D.result.options.price_tolerance if D.result and D.result.options else None
    return {
        "n": group.number, "target": group.target_id, "matched": group.matched_by,
        "compliance": dd.group_compliance(group),
        "price": dd.group_price_state(group, tol),
        "offers": [_offer_json(group, o) for o in group.offers],
    }


def dedup_search(opts_json: str) -> str:
    o = json.loads(opts_json)
    try:
        opts = dd.SearchOptions(
            keys=o["keys"], mode=o["mode"], price_tolerance=PRICE_OPTIONS[int(o["price"])],
            skip_archived=bool(o["skip_archived"]), skip_inactive=bool(o["skip_inactive"]),
            max_group_size=GROUP_LIMITS.get(str(o.get("limit")), None), target_sources=set(o["sources"]),
        )
        result = dd.search(D.offers, opts)
    except ValueError as exc:
        return _err(exc)
    D.result = result
    D.groups = {g.number: g for g in result.groups}
    D.snapshot = None
    big = sum(1 for g in result.groups if len(g.offers) > 2)
    notes = []
    if result.considered != result.total_offers:
        notes.append(f"{_num(result.total_offers - result.considered)} ofert wg filtrów")
    if result.skipped_no_target:
        notes.append(f"{result.skipped_no_target} grup bez oferty z dopuszczalnym źródłem")
    if result.skipped_too_big:
        notes.append(f"{result.skipped_too_big} grup powyżej limitu")
    extra = f" Pominięto: {'; '.join(notes)}." if notes else ""
    return json.dumps({
        "groups": [_group_json(g) for g in result.groups],
        "total": result.total_offers,
        "status": f"Znaleziono {_num(len(result.groups))} grup dubli ({big} z więcej niż 2 kopiami).",
        "extra": extra,
    })


def dedup_set_target(number: int, offer_id: str) -> str:
    group = D.groups[int(number)]
    group.set_target(offer_id)
    D.snapshot = None
    return json.dumps(_group_json(group))


def _apply_selection(selection: dict, visible: list) -> list:
    groups = []
    for n in visible:
        g = D.groups.get(int(n))
        if g is None:
            continue
        chosen = set(selection.get(str(n), []))
        g.selected = {o.id for o in g.others if o.id in chosen}
        groups.append(g)
    return groups


def _snapshot(groups, ratings, sold, redirect, csv_name, approval, now):
    keys = list(D.result.options.keys) if D.result and D.result.options else []
    mode = D.result.options.mode if D.result and D.result.options else dd.MODE_ALL
    return rp.ExportSnapshot(
        pairs=[(o, g.target) for g in groups for o in g.others if o.id in g.selected],
        total_offers=D.result.total_offers if D.result else len(D.offers),
        csv_path=csv_name, backup_path="", input_name=D.file_name,
        ratings=ratings, sold_counters=sold, redirect=redirect, created=now,
        approval=approval, match_keys=keys, match_mode=mode,
    )


def dedup_export(payload_json: str) -> str:
    p = json.loads(payload_json)
    groups = _apply_selection(p["selection"], p["visible"])
    pairs = [pair for g in groups for pair in g.pairs()]
    if not pairs:
        return _err(Exception("Nie zaznaczono żadnej pozycji. Zaznacz duble checkboxem lub kliknij „Zaznacz wszystkie”."))
    ratings, sold, redirect = bool(p["ratings"]), bool(p["sold"]), bool(p["redirect"])
    now = datetime.now()
    name = f"deduplikacja_{now:%Y-%m-%d_%H%M%S}.csv"
    content = dd.build_csv(pairs, ratings, sold, redirect)
    files = [{"name": name, "content": content, "bom": False}]
    if p.get("backup"):
        rows = dd.build_backup_rows(groups, ratings, sold, redirect, name, D.file_name, f"{now:%Y-%m-%d %H:%M:%S}")
        buf = io.StringIO()
        writer = csv.writer(buf, delimiter=";", lineterminator="\n")
        writer.writerow(dd.BACKUP_HEADER)
        writer.writerows(rows)
        files.append({"name": name[:-4] + "_backup.csv", "content": buf.getvalue(), "bom": True})
    D.snapshot = _snapshot(groups, ratings, sold, redirect, name, False, now)
    return json.dumps({"files": files, "count": content.count("\n") - 1})


def dedup_report(payload_json: str) -> str:
    """Raport: approval=True - propozycja do akceptacji (przed CSV), inaczej raport po ostatnim eksporcie."""
    p = json.loads(payload_json)
    signature = p.get("signature", "")
    if p.get("approval"):
        groups = _apply_selection(p["selection"], p["visible"])
        now = datetime.now()
        snap = _snapshot(groups, bool(p["ratings"]), bool(p["sold"]), bool(p["redirect"]),
                         f"propozycja_deduplikacji_{now:%Y-%m-%d_%H%M%S}.csv", True, now)
        if not snap.pairs:
            return _err(Exception("Zaznacz duble, które chcesz zaproponować sprzedawcy (lub kliknij „Zaznacz wszystkie”)."))
    else:
        snap = D.snapshot
        if snap is None:
            return _err(Exception("Najpierw wygeneruj plik CSV."))
    root = snap.csv_path[:-4]
    return json.dumps({
        "default": rp.default_report(snap, signature),
        "full": rp.full_report(snap, signature),
        "full_name": root + ("_propozycja_pelna.txt" if snap.approval else "_raport_pelny.txt"),
        "approval": snap.approval,
        "summary": f"Podsumowanie: {_num(snap.scope)} ofert w grupach → zostaje {_num(snap.targets)} "
                   f"(mniej o {_num(snap.removed)}); cały plik: {_num(snap.total_offers)} → {_num(snap.remaining)}.",
    })


def dedup_find(payload_json: str) -> str:
    p = json.loads(payload_json)
    if D.index is None:
        return json.dumps({"matches": 0})
    matches = D.index.find(p["query"], p["field"])
    if not matches:
        return json.dumps({"matches": 0})
    visible = [D.groups[int(n)] for n in p.get("visible", []) if int(n) in D.groups]
    diags = [dd.diagnose(o, D.index, D.result, visible if D.result else None) for o in matches]
    in_groups = []
    for d in diags:
        if d.group is not None and d.group.number not in in_groups:
            in_groups.append(d.group.number)
    outside = [d for d in diags if d.group is None]
    hidden = sum(1 for d in diags if d.hidden_by_filter)
    parts = [f"Znaleziono ofert: {_num(len(matches))}"]
    if in_groups:
        n_in = sum(1 for d in diags if d.group is not None)
        parts.append(f"w grupach: {_num(n_in)} (grup: {_num(len(in_groups))}, podświetlone na żółto)")
    if outside:
        parts.append(f"poza grupami: {_num(len(outside))}")
    if hidden:
        parts.append(f"{hidden} z nich w grupach ukrytych filtrem wyników")
    return json.dumps({
        "matches": len(matches),
        "groups": in_groups,
        "found": [d.offer.id for d in diags if d.group is not None],
        "status": " · ".join(parts) + ".",
        "outside": describe_all(outside, total=len(matches)) if outside else "",
        "outside_count": len(outside),
    })


# =================================================================== Porządek z ofertami
class _Order:
    def __init__(self):
        self.reset()

    def reset(self):
        self.sources: dict[str, list] = {}
        self.shop = None
        self.shop_name = ""
        self.plan = None
        self.mode = pe.MODE_STANDARD
        self.extra: list[str] = []


O = _Order()
KIND_TEXT = {"match": "w plikach A i E", "shop_only": "tylko w pliku E: archiwizacja", "source": "z pliku A"}
MODE_FILE = {pe.MODE_SIMPLE: "uproszczony", pe.MODE_STANDARD: "standardowy", pe.MODE_ADVANCED: "zaawansowany"}
PREVIEW_LIMIT = 500


def order_reset() -> str:
    O.reset()
    return "{}"


def order_add_source(path: str, name: str) -> str:
    try:
        offers = pe.load_source(path)
    except pe.SourceFileError as exc:
        return _err(exc)
    except Exception as exc:  # noqa: BLE001
        return _err(Exception(f"{type(exc).__name__}: {exc}"))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    if not offers:
        return _err(Exception("Plik nie zawiera żadnych ofert."))
    for o in offers:
        o.file = name
    O.sources[name] = offers
    return json.dumps({"count": len(offers)})


def order_remove_source(name: str) -> str:
    O.sources.pop(name, None)
    return "{}"


def order_load_shop(path: str, name: str) -> str:
    try:
        products = pe.load_shop(path)
    except pe.SourceFileError as exc:
        return _err(exc)
    except Exception as exc:  # noqa: BLE001
        return _err(Exception(f"{type(exc).__name__}: {exc}"))
    finally:
        try:
            os.remove(path)
        except OSError:
            pass
    O.shop, O.shop_name = products, name
    return json.dumps({"count": len(products)})


def _files_line(plan) -> str:
    parts = pe.split_count(len(plan.rows), pe.MAX_ROWS)
    line = f"Plik CSV: {_num(len(plan.rows))} wierszy"
    if parts > 1:
        line += f" (zostanie podzielony na {parts} pliki po maks. {_num(pe.MAX_ROWS)} wierszy)"
    return line


def _summary(plan, extra) -> str:
    if plan.mode == pe.MODE_SIMPLE:
        return (f"Po zarchiwizowaniu wszystkich ofert w sklepie i wgraniu pliku z archiwum wróci "
                f"{_num(len(plan.rows))} ofert z pliku od sprzedawcy (plik A). Pozostałe oferty zostaną w archiwum.")
    ch = pe.compute_changes(plan, extra)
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
    changed = [f"{pe.OUTCOME_LABELS[k]} {_num(c)}" for k, c in ch.fields.items() if c]
    if changed:
        lines.append("• Zmiana pól (liczba ofert): " + ", ".join(changed) + ".")
    if len(lines) == 1:
        lines.append("• Wgranie pliku nie zmieni niczego w sklepie.")
    if plan.source_only:
        lines.append(f"Dodatkowo po końcowym wgraniu pliku od sprzedawcy (plik A) dojdzie jeszcze "
                     f"{_num(len(plan.source_only))} nowych ofert, których teraz nie ma w sklepie.")
    return "\n".join(lines)


def _note(plan) -> str:
    parts = [_files_line(plan)]
    if plan.repeated:
        parts.append(f"powtórzone ID w plikach A: {_num(plan.repeated)} (liczone raz)")
    if plan.source_only:
        parts.append(f"nowe oferty z pliku A nie trafiają do CSV: {_num(len(plan.source_only))}")
    if plan.protected:
        parts.append(f"pominięte produkty spoza RSS: {_num(len(plan.protected))}")
    return "   •   ".join(parts)


def _short(text: str, limit: int = 70) -> str:
    text = text.replace("\n", " ")
    return text if len(text) <= limit else text[: limit - 1] + "…"


def order_compute(payload_json: str) -> str:
    """Przelicza plan i zwraca podsumowanie oraz podgląd (maks. 500 wierszy po filtrach)."""
    p = json.loads(payload_json)
    mode = p["mode"]
    O.mode = mode
    O.extra = [k for k in pe.EXTRA_KEYS if k in p.get("extra", [])] if mode == pe.MODE_ADVANCED else []
    out = {"plan": False, "summary": "", "note": "", "rows": 0, "source_only": 0}
    O.plan = None
    if not O.sources:
        out["summary"] = "Dodaj plik od sprzedawcy (plik A)."
        return json.dumps(out)
    if mode != pe.MODE_SIMPLE and O.shop is None:
        out["summary"] = "Dodaj plik ze sklepu (plik E)."
        return json.dumps(out)
    merged, repeated = pe.merge_sources(list(O.sources.values()))
    plan = pe.build_plan(mode, merged, O.shop if mode != pe.MODE_SIMPLE else None, bool(p.get("protect", True)))
    plan.repeated = repeated
    O.plan = plan
    out.update(plan=True, summary=_summary(plan, O.extra), note=_note(plan), rows=len(plan.rows),
               source_only=len(plan.source_only))
    out.update(_preview(p))
    return json.dumps(out)


def _preview(p) -> dict:
    plan, extra = O.plan, O.extra
    cols, rows = pe.plan_table(plan, extra)
    needle = re.sub(r"\s+", "", p.get("find", ""))
    selected = set(p.get("filters", []))
    pairs = list(zip(plan.rows, rows))
    if selected:
        pairs = [(r, v) for r, v in pairs if pe.row_passes(r, selected)]
    info = ""
    if needle:
        pairs = [(r, v) for r, v in pairs if needle in r.external_id]
        info = f"Znaleziono: {_num(len(pairs))}" if pairs else "Nie znaleziono w pliku CSV."
        if not pairs:
            if selected:
                info = "Nie znaleziono (sprawdź też zaznaczone filtry)."
            if any(needle in o.id for o in plan.source_only):
                info = "Ta oferta jest tylko w pliku A (nie ma jej w sklepie), więc nie trafia do CSV."
            elif any(needle in x.external_id for x in plan.protected):
                info = "To produkt spoza RSS, pominięty (opcja „Nie zmieniaj produktów spoza RSS”)."
    elif selected:
        info = f"Po filtrach: {_num(len(pairs))}"
    preview = []
    for plan_row, values in pairs[:PREVIEW_LIMIT]:
        name = (plan_row.source.name if plan_row.source else "") or (plan_row.shop.name if plan_row.shop else "")
        preview.append({
            "outcome": pe.row_outcome(plan_row, plan.mode, extra),
            "values": [_short(v) for v in values],
            "kind": KIND_TEXT.get(plan_row.kind, ""),
            "name": _short(name),
        })
    return {"cols": cols, "preview": preview, "total": len(pairs), "find_info": info,
            "outcome_fields": pe.outcome_fields(plan.mode)}


def order_preview(payload_json: str) -> str:
    if O.plan is None:
        return json.dumps({"plan": False})
    out = {"plan": True}
    out.update(_preview(json.loads(payload_json)))
    return json.dumps(out)


def order_default_names() -> str:
    plan = O.plan
    total = len(plan.rows)
    parts = pe.split_count(total, pe.MAX_ROWS)
    counts = [min(pe.MAX_ROWS, total - i * pe.MAX_ROWS) for i in range(parts)]
    base = f"porzadek_{MODE_FILE[plan.mode]}_{datetime.now():%Y-%m-%d_%H%M%S}"
    return json.dumps({"names": pe.part_names(base, parts), "counts": counts})


def order_generate(names_json: str) -> str:
    names = json.loads(names_json)
    plan = O.plan
    if plan is None or not plan.rows:
        return _err(Exception("Brak danych do zapisania. Wczytaj potrzebne pliki."))
    files = []
    for i, name in enumerate(names):
        start = i * pe.MAX_ROWS
        stop = min(start + pe.MAX_ROWS, len(plan.rows))
        files.append({"name": name, "content": pe.build_csv(plan, O.extra, start, stop), "bom": False,
                      "rows": stop - start})
    return json.dumps({"files": files, "total": len(plan.rows), "source_only": len(plan.source_only)})


def order_source_only() -> str:
    plan = O.plan
    if plan is None or not plan.source_only:
        return _err(Exception("Brak nowych ofert do zapisania."))
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\n")
    writer.writerow(["ID oferty", "Nazwa", "SKU", "Status", "Cena", "Plik"])
    for o in plan.source_only:
        writer.writerow([o.id, o.name, o.sku, o.status_raw, o.price, o.file])
    name = f"oferty_spoza_sklepu_{datetime.now():%Y-%m-%d_%H%M%S}.csv"
    return json.dumps({"files": [{"name": name, "content": buf.getvalue(), "bom": True}],
                       "count": len(plan.source_only)})
