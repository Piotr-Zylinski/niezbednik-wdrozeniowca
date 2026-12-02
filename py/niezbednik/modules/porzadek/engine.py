"""Porządek z ofertami: dopasowanie ofert źródłowych do produktów sklepu i plik CSV aktualizacji.

Plik źródłowy: eksport ofert z platformy sprzedażowej (arkusz z kolumną „ID oferty”).
Plik pomocniczy: eksport produktów sklepu (kolumny „ID w sklepie”, „Status”, „Źródło pochodzenia”...).
Plik wyjściowy: CSV ze średnikiem, pierwsza kolumna externalId, nagłówek, zakończony nową linią.
"""
from __future__ import annotations

import csv
import io
import json
import math
import os
import re
from dataclasses import dataclass, field

MODE_SIMPLE = "simple"
MODE_STANDARD = "standard"
MODE_ADVANCED = "advanced"

SHEET_NAMES = ("Szablon",)  # arkusz z ofertami w pliku źródłowym; inaczej szukamy „ID oferty”

# klucz techniczny kolumny (wiersz kluczy) -> pole oferty źródłowej
SOURCE_KEYS = {
    "status_oferty": "status_raw",
    "sygnatura/sku_sprzedającego": "sku",
    "liczba_sztuk": "stock",
    "cena_pl": "price",
    "tytuł_oferty": "name",
    "zdjęcia": "images",
    "opis_oferty": "description",
    "cennik_dostawy": "delivery",
    "czas_wysyłki": "dispatch",
    "opcje_faktury": "invoice",
}
# kolumna z kodem produktu: id_produktu_(ean/upc/isbn/issn/…)
PRODUCT_CODE_KEY_PREFIX = "id_produktu_(ean"
# nagłówki czytelne (gdy brak wiersza kluczy)
SOURCE_HEADERS = {
    "ID oferty": "id",
    "Status oferty": "status_raw",
    "Sygnatura/SKU Sprzedającego": "sku",
    "Liczba sztuk": "stock",
    "Cena PL": "price",
    "Cena": "price",
    "Tytuł oferty": "name",
    "Zdjęcia": "images",
    "Opis oferty": "description",
    "Cennik dostawy": "delivery",
    "Czas wysyłki": "dispatch",
    "Opcje faktury": "invoice",
}

ACTIVE_STATUSES = {"aktywna", "active", "aktywny"}

# Kolumny dodatkowe w trybie zaawansowanym: (kolumna CSV, etykieta, domyślnie zaznaczona, podpowiedź)
EXTRA_COLUMNS = [
    ("price", "Cena", True, "Cena z pliku od sprzedawcy (plik A), zawsze z kropką (np. 13.50), żeby nie została odczytana jako grosze."),
    ("stock", "Ilość (stan)", True, "Liczba sztuk z pliku od sprzedawcy (plik A)."),
    ("name", "Nazwa", False, "Tytuł oferty z pliku od sprzedawcy (plik A)."),
    ("sku", "SKU", False, "Sygnatura / SKU sprzedającego z pliku od sprzedawcy (plik A)."),
    ("ean", "EAN", False, "Tylko gdy w pliku od sprzedawcy (plik A) jest prawdziwy kod EAN (8-14 cyfr). Inne identyfikatory produktu "
                          "są pomijane."),
    ("dispatchTime", "Czas wysyłki", False, "Zamieniony na pełną liczbę dni (natychmiast = 0, 24 godziny = 1, 3 dni = 3)."),
    ("images", "Zdjęcia", False, "Adresy zdjęć zamienione na format JSON: [{\"url\": \"…\", \"isVariantImage\": false}]."),
    ("description", "Opis", False, "Opis skopiowany 1:1 z pliku od sprzedawcy (plik A, JSON). Sprawdź przed importem, czy format "
                                   "opisu jest akceptowany przez sklep."),
    ("invoiceType", "Rodzaj faktury", False, "faktura VAT = vatInvoice, faktura VAT-marża = vatInvoiceWithMarginScheme, "
                                            "faktura bez VAT = invoiceWithoutVat."),
    ("deliveryPriceList", "Cennik dostawy", False, "Nazwa cennika z pliku od sprzedawcy (plik A, bez „(id: …)”). Gdy sklep nie ma cennika "
                                                  "o tej nazwie, użyje cennika domyślnego."),
]
EXTRA_KEYS = [c[0] for c in EXTRA_COLUMNS]
# kolumny, których format w sklepie nie jest jeszcze potwierdzony
TESTING_KEYS = {"dispatchTime", "images", "description", "invoiceType", "deliveryPriceList"}
MAX_ROWS = 20000  # maksymalna liczba ofert w jednym pliku wyjściowym

# znaczki w kolumnie „Status po wgraniu pliku i operacji”
OUTCOME_FIELDS = ["archived", "status"] + EXTRA_KEYS
OUTCOME_LABELS = {"archived": "Archiw.", "status": "Status", "price": "Cena", "stock": "Ilość", "name": "Nazwa",
                  "sku": "SKU", "ean": "EAN", "dispatchTime": "Czas wys.", "images": "Zdjęcia", "description": "Opis",
                  "invoiceType": "Faktura", "deliveryPriceList": "Cennik"}

INVOICE_MAP = {
    "faktura vat": "vatInvoice",
    "faktura vat-marża": "vatInvoiceWithMarginScheme",
    "faktura vat marża": "vatInvoiceWithMarginScheme",
    "faktura bez vat": "invoiceWithoutVat",
}


# kolumna CSV -> kolumna w pliku ze sklepu (plik E); służy do sprawdzenia, czy wartość się zmieni
SHOP_VALUE_COLUMNS = {
    "price": "Cena", "stock": "Stan magazynowy", "name": "Nazwa", "sku": "SKU", "ean": "EAN",
    "invoiceType": "Rodzaj faktury", "deliveryPriceList": "Cennik dostaw",
}


class SourceFileError(Exception):
    """Błąd pliku wejściowego, z komunikatem dla użytkownika."""


@dataclass
class SourceOffer:
    id: str
    status_raw: str = ""
    sku: str = ""
    product_code: str = ""
    stock: str = ""
    price: str = ""
    name: str = ""
    images: str = ""
    description: str = ""
    delivery: str = ""
    dispatch: str = ""
    invoice: str = ""
    file: str = ""

    @property
    def status(self) -> str:
        return "active" if self.status_raw.strip().lower() in ACTIVE_STATUSES else "inactive"


@dataclass
class ShopProduct:
    id: str
    external_id: str
    other_ids: tuple = ()
    name: str = ""
    status: str = ""
    archived: bool = False
    source: str = ""
    values: dict = field(default_factory=dict)  # obecne wartości pól w sklepie (do porównania)

    @property
    def source_type(self) -> str:
        return self.source.split(":", 1)[0].strip().lower()


# ------------------------------------------------------------------ odczyt
def _cell(value) -> str:
    if value is None:
        return ""
    if isinstance(value, float):
        return str(int(value)) if value.is_integer() else repr(value)
    return str(value).strip()


def _read_book(path: str) -> list[tuple[str, list[list]]]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".csv", ".txt"):
        from niezbednik.core.io_offers import read_rows

        return [(os.path.basename(path), read_rows(path))]
    try:
        from python_calamine import CalamineWorkbook

        book = CalamineWorkbook.from_path(path)
        names = list(book.sheet_names)
        order = [n for n in names if n.strip() in SHEET_NAMES] + [n for n in names if n.strip() not in SHEET_NAMES]
        return [(n, book.get_sheet_by_name(n).to_python(skip_empty_area=False)) for n in order]
    except ImportError:
        import openpyxl

        wb = openpyxl.load_workbook(path, read_only=True, data_only=True)
        try:
            names = wb.sheetnames
            order = [n for n in names if n.strip() in SHEET_NAMES] + [n for n in names if n.strip() not in SHEET_NAMES]
            return [(n, [list(r) for r in wb[n].iter_rows(values_only=True)]) for n in order]
        finally:
            wb.close()


def parse_source_rows(rows: list[list], file_name: str = "") -> list[SourceOffer]:
    """Oferty z arkusza: wiersz nagłówków z „ID oferty”, opcjonalnie wiersz kluczy technicznych nad nim."""
    head_i = None
    for i, row in enumerate(rows[:15]):
        if any(_cell(c) == "ID oferty" for c in row):
            head_i = i
            break
    if head_i is None:
        raise SourceFileError("Nie znaleziono kolumny „ID oferty”.")
    heads = [_cell(c) for c in rows[head_i]]
    keys = [_cell(c) for c in rows[head_i - 1]] if head_i > 0 else []
    index: dict[str, int] = {}
    for i, h in enumerate(heads):
        name = SOURCE_HEADERS.get(h)
        if name and name not in index:
            index[name] = i
    for i, k in enumerate(keys):  # klucze techniczne są dokładniejsze niż nagłówki
        name = SOURCE_KEYS.get(k)
        if not name and k.startswith(PRODUCT_CODE_KEY_PREFIX):
            name = "product_code"
        if name:
            index[name] = i
    id_col = heads.index("ID oferty")

    offers = []
    for row in rows[head_i + 1:]:
        offer_id = _cell(row[id_col]) if id_col < len(row) else ""
        if not offer_id or not re.fullmatch(r"[\w-]+", offer_id):
            continue
        values = {k: (_cell(row[i]) if i < len(row) else "") for k, i in index.items() if k != "id"}
        offers.append(SourceOffer(id=offer_id, file=file_name, **values))
    return offers


def load_source(path: str) -> list[SourceOffer]:
    if not os.path.isfile(path):
        raise SourceFileError(f"Nie znaleziono pliku: {path}")
    name = os.path.basename(path)
    last_error = None
    for _sheet, rows in _read_book(path):
        try:
            return parse_source_rows(rows, name)
        except SourceFileError as exc:
            last_error = exc
    raise SourceFileError(f"{name}: to nie wygląda na plik od sprzedawcy (plik A) ({last_error}).")


def rows_to_shop(rows: list[list]) -> list[ShopProduct]:
    if not rows:
        raise SourceFileError("Plik ze sklepu (plik E) jest pusty.")
    header = [_cell(c) for c in rows[0]]
    index = {n: i for i, n in enumerate(header) if n}
    if "ID w sklepie" not in index:
        raise SourceFileError("W pliku ze sklepu (plik E) brakuje kolumny „ID w sklepie” (ID zewnętrzne).")
    extra = [i for n, i in index.items() if n.startswith("ID aukcji")]

    def get(row, col):
        i = index.get(col)
        return _cell(row[i]) if i is not None and i < len(row) else ""

    products = []
    for row in rows[1:]:
        ext = get(row, "ID w sklepie")
        pid = get(row, "ID")
        if not ext and not pid:
            continue
        others = tuple(v for v in (_cell(row[i]) if i < len(row) else "" for i in extra) if v and v != ext)
        products.append(ShopProduct(
            id=pid, external_id=ext, other_ids=others, name=get(row, "Nazwa"),
            status=get(row, "Status").lower(), archived=get(row, "Zarchiwizowany").lower() in ("tak", "true", "1"),
            source=get(row, "Źródło pochodzenia"),
            values={key: get(row, col) for key, col in SHOP_VALUE_COLUMNS.items() if col in index},
        ))
    return products


def load_shop(path: str) -> list[ShopProduct]:
    if not os.path.isfile(path):
        raise SourceFileError(f"Nie znaleziono pliku: {path}")
    from niezbednik.core.io_offers import read_rows

    return rows_to_shop(read_rows(path))


# ------------------------------------------------------------------ łączenie
def merge_sources(groups: list[list[SourceOffer]]) -> tuple[dict[str, SourceOffer], int]:
    """Łączy oferty z kilku plików. Przy powtórzeniu ID wygrywa oferta aktywna, potem ostatni plik."""
    merged: dict[str, SourceOffer] = {}
    repeated = 0
    for offers in groups:
        for offer in offers:
            old = merged.get(offer.id)
            if old is not None:
                repeated += 1
                if old.status == "active" and offer.status != "active":
                    continue
            merged[offer.id] = offer
    return merged, repeated


@dataclass
class PlanRow:
    external_id: str
    archived: bool
    status: str = ""  # "" = bez zmiany (tryb uproszczony)
    source: SourceOffer | None = None
    shop: ShopProduct | None = None
    kind: str = ""  # match / shop_only / source


@dataclass
class Plan:
    mode: str
    rows: list[PlanRow]
    source_count: int = 0
    repeated: int = 0
    shop_count: int = 0
    matched: int = 0
    to_archive: int = 0
    source_only: list[SourceOffer] = field(default_factory=list)
    protected: list[ShopProduct] = field(default_factory=list)  # produkty spoza RSS pominięte
    non_rss_in_shop: int = 0
    status_counts: dict = field(default_factory=dict)


def build_plan(mode: str, sources: dict[str, SourceOffer], shop: list[ShopProduct] | None = None,
               protect_non_rss: bool = True) -> Plan:
    if mode == MODE_SIMPLE:
        rows = [PlanRow(external_id=o.id, archived=False, source=o, kind="source") for o in sources.values()]
        return Plan(mode=mode, rows=rows, source_count=len(sources))
    if shop is None:
        raise SourceFileError("Wybierz plik ze sklepu (plik E).")

    plan = Plan(mode=mode, rows=[], source_count=len(sources), shop_count=len(shop))
    plan.non_rss_in_shop = sum(1 for p in shop if p.source_type != "rss")
    used: set[str] = set()
    for product in shop:
        offer = None
        for key in (product.external_id,) + product.other_ids:
            if key and key in sources:
                offer = sources[key]
                break
        if offer is not None:
            used.add(offer.id)
            plan.rows.append(PlanRow(external_id=product.external_id, archived=False, status=offer.status,
                                     source=offer, shop=product, kind="match"))
            plan.matched += 1
            plan.status_counts[offer.status] = plan.status_counts.get(offer.status, 0) + 1
        elif protect_non_rss and product.source_type != "rss":
            plan.protected.append(product)
        elif product.external_id:
            plan.rows.append(PlanRow(external_id=product.external_id, archived=True, status="inactive",
                                     shop=product, kind="shop_only"))
            plan.to_archive += 1
    plan.source_only = [o for o in sources.values() if o.id not in used]
    return plan


# ------------------------------------------------------------------ wartości kolumn
def fmt_price(text: str) -> str:
    """Cena zawsze z kropką i 2 miejscami (liczba bez kropki oznaczałaby grosze)."""
    t = (text or "").strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not t:
        return ""
    try:
        return f"{float(t):.2f}"
    except ValueError:
        return ""


def fmt_int(text: str) -> str:
    t = (text or "").strip().replace(",", ".")
    if not t:
        return ""
    try:
        return str(int(float(t)))
    except ValueError:
        return ""


def dispatch_days(text: str) -> str:
    t = (text or "").strip().lower()
    if not t:
        return ""
    if t.startswith("natychmiast"):
        return "0"
    m = re.search(r"(\d+(?:[.,]\d+)?)\s*(godz|h|dni|dzień|dzien|tydz|tyg|mies)", t)
    if not m:
        return ""
    n = float(m.group(1).replace(",", "."))
    unit = m.group(2)
    if unit in ("godz", "h"):
        days = math.ceil(n / 24)
    elif unit.startswith("ty"):
        days = n * 7
    elif unit.startswith("mies"):
        days = n * 30
    else:
        days = n
    return str(int(math.ceil(days)))


def images_json(text: str) -> str:
    urls = [u.strip() for u in re.split(r"[|\s]+", text or "") if u.strip().startswith("http")]
    if not urls:
        return ""
    return json.dumps([{"url": u, "isVariantImage": False} for u in urls], ensure_ascii=False)


def ean_value(text: str) -> str:
    t = (text or "").strip()
    return t if re.fullmatch(r"\d{8,14}", t) else ""


def strip_id(text: str) -> str:
    return re.sub(r"\s*\(id:[^)]*\)\s*$", "", (text or "").strip())


def extra_value(column: str, offer: SourceOffer | None) -> str:
    if offer is None:
        return ""
    if column == "price":
        return fmt_price(offer.price)
    if column == "stock":
        return fmt_int(offer.stock)
    if column == "name":
        return offer.name
    if column == "sku":
        return offer.sku
    if column == "ean":
        return ean_value(offer.product_code)
    if column == "dispatchTime":
        return dispatch_days(offer.dispatch)
    if column == "images":
        return images_json(offer.images)
    if column == "description":
        return offer.description
    if column == "invoiceType":
        return INVOICE_MAP.get(offer.invoice.strip().lower(), "")
    if column == "deliveryPriceList":
        return strip_id(offer.delivery)
    return ""


# ------------------------------------------------------------------ CSV
def csv_columns(mode: str, extra: list[str] | None = None) -> list[str]:
    if mode == MODE_SIMPLE:
        return ["externalId", "archived"]
    cols = ["externalId", "archived", "status"]
    if mode == MODE_ADVANCED:
        cols += [c for c in EXTRA_KEYS if c in (extra or [])]
    return cols


def plan_table(plan: Plan, extra: list[str] | None = None) -> tuple[list[str], list[list[str]]]:
    cols = csv_columns(plan.mode, extra)
    out = []
    for row in plan.rows:
        values = []
        for c in cols:
            if c == "externalId":
                values.append(row.external_id)
            elif c == "archived":
                values.append("true" if row.archived else "false")
            elif c == "status":
                values.append(row.status)
            else:  # kolumny dodatkowe tylko dla ofert z pliku z ofertami
                values.append(extra_value(c, row.source) if row.kind == "match" else "")
        out.append(values)
    return cols, out


def _same(key: str, new: str, old: str) -> bool:
    if key == "price":
        return fmt_price(old) == new
    if key == "stock":
        return fmt_int(old) == new
    return old.strip() == new.strip()


def field_change(key: str, row: PlanRow) -> str:
    """change = pole dostanie nową wartość, missing = brak wartości w pliku A, same = taka sama jak w sklepie."""
    value = extra_value(key, row.source) if row.kind == "match" else ""
    if not value:
        return "missing"
    if row.shop is not None and key in row.shop.values and _same(key, value, row.shop.values[key]):
        return "same"
    return "change"


def outcome_fields(mode: str) -> list[str]:
    """Znaczki widoczne w danym trybie (tryb zaawansowany: wszystkie kolumny, niewybrane na szaro)."""
    if mode == MODE_SIMPLE:
        return ["archived"]
    if mode == MODE_STANDARD:
        return ["archived", "status"]
    return list(OUTCOME_FIELDS)


def row_outcome(row: PlanRow, mode: str, extra: list[str] | None = None) -> dict[str, str]:
    """Stan pól po wgraniu pliku: ok (zielony ptaszek), diff (czerwony X), na (szara kreska).

    Archiwizacja: ok = oferta poza archiwum, diff = oferta w archiwum.
    Status: ok = active, diff = inactive.
    Pozostałe: ok = pole zostanie zmienione, diff = brak wartości w pliku A,
    na = kolumna niewybrana albo wartość taka sama jak w sklepie.
    """
    extra = extra or []
    out = {"archived": "diff" if row.archived else "ok"}
    out["status"] = "na" if mode == MODE_SIMPLE or not row.status else ("ok" if row.status == "active" else "diff")
    for key in EXTRA_KEYS:
        if mode != MODE_ADVANCED or key not in extra:
            out[key] = "na"
        else:
            out[key] = {"change": "ok", "missing": "diff", "same": "na"}[field_change(key, row)]
    return out


# filtry podglądu (jak „Pokaż tylko grupy, w których” w Deduplikacji):
# w obrębie jednej grupy wystarczy jeden zaznaczony warunek, między grupami muszą być spełnione wszystkie
FILTER_GROUPS = {
    "arch": ("arch_yes", "arch_no"),
    "status": ("active", "inactive"),
}


def row_passes(row: PlanRow, selected: set[str]) -> bool:
    for keys in FILTER_GROUPS.values():
        chosen = [k for k in keys if k in selected]
        if not chosen:
            continue
        ok = False
        for k in chosen:
            if k == "arch_yes" and row.archived:
                ok = True
            elif k == "arch_no" and not row.archived:
                ok = True
            elif k in ("active", "inactive") and row.status == k:
                ok = True
        if not ok:
            return False
    for k in selected:
        if k.startswith("chg:") and field_change(k[4:], row) != "change":
            return False
    return True


@dataclass
class Changes:
    """Skutki wgrania pliku: tylko to, co faktycznie się zmieni."""
    before_visible: int = 0  # produkty poza archiwum przed operacją
    after_visible: int = 0
    to_archive: int = 0  # nowo archiwizowane
    already_archived: int = 0  # w pliku jako archived=true, ale już w archiwum
    unarchive: int = 0  # wrócą z archiwum
    status_change: int = 0
    to_active: int = 0
    to_inactive: int = 0
    after_active: int = 0
    after_inactive: int = 0
    fields: dict = field(default_factory=dict)  # kolumna -> liczba ofert ze zmianą


def compute_changes(plan: Plan, extra: list[str] | None = None) -> Changes:
    ch = Changes()
    if plan.mode == MODE_SIMPLE:
        return ch
    extra = [k for k in (extra or []) if plan.mode == MODE_ADVANCED]
    rows = {id(r.shop): r for r in plan.rows if r.shop is not None}
    products = [r.shop for r in plan.rows if r.shop is not None] + list(plan.protected)
    for product in products:
        row = rows.get(id(product))
        archived_after = product.archived if row is None else row.archived
        status_after = product.status if row is None else row.status
        if not product.archived:
            ch.before_visible += 1
        if row is not None:
            if row.archived and not product.archived:
                ch.to_archive += 1
            elif row.archived:
                ch.already_archived += 1
            elif product.archived:
                ch.unarchive += 1
            if row.status and row.status != product.status:
                ch.status_change += 1
                if row.status == "active":
                    ch.to_active += 1
                else:
                    ch.to_inactive += 1
        if not archived_after:
            ch.after_visible += 1
            if status_after == "active":
                ch.after_active += 1
            else:
                ch.after_inactive += 1
    for key in extra:
        ch.fields[key] = sum(1 for r in plan.rows if r.kind == "match" and field_change(key, r) == "change")
    return ch


def split_count(rows: int, limit: int = MAX_ROWS) -> int:
    return max(1, math.ceil(rows / limit))


def part_names(base: str, parts: int) -> list[str]:
    """Nazwy plików: base.csv albo base_1z3.csv, base_2z3.csv..."""
    if parts == 1:
        return [f"{base}.csv"]
    return [f"{base}_{i}z{parts}.csv" for i in range(1, parts + 1)]


def build_csv(plan: Plan, extra: list[str] | None = None, start: int = 0, stop: int | None = None) -> str:
    cols, rows = plan_table(plan, extra)
    rows = rows[start:stop]
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(cols)
    writer.writerows(rows)
    return buf.getvalue()


def write_csv(path: str, plan: Plan, extra: list[str] | None = None) -> int:
    content = build_csv(plan, extra)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)
    return len(plan.rows)


def write_csv_parts(paths: list[str], plan: Plan, extra: list[str] | None = None,
                    limit: int = MAX_ROWS) -> list[int]:
    """Zapisuje plan w kilku plikach (każdy z nagłówkiem, maks. `limit` wierszy). Zwraca liczby wierszy."""
    counts = []
    for i, path in enumerate(paths):
        start = i * limit
        stop = min(start + limit, len(plan.rows))
        with open(path, "w", encoding="utf-8", newline="") as handle:
            handle.write(build_csv(plan, extra, start, stop))
        counts.append(stop - start)
    return counts


def write_source_only(path: str, offers: list[SourceOffer]) -> int:
    """Lista ofert z pliku z ofertami, których nie ma w sklepie (UTF-8 z BOM - do Excela)."""
    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";", lineterminator="\n")
        writer.writerow(["ID oferty", "Nazwa", "SKU", "Status", "Cena", "Plik"])
        for o in offers:
            writer.writerow([o.id, o.name, o.sku, o.status_raw, o.price, o.file])
    return len(offers)
