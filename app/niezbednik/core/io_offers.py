"""Wczytywanie pliku z ofertami (.xlsx lub .csv)."""
from __future__ import annotations

import csv
import json
import os
from dataclasses import dataclass, field

# Nazwy kolumn w pliku z ofertami
COL_ID = "ID"
COL_EXT_ID = "ID w sklepie"  # ID zewnętrzne widoczne na liście produktów
EXT_ID_PREFIXES = ("ID aukcji",)  # dodatkowe kolumny z zewnętrznym ID
COL_NAME = "Nazwa"
COL_SKU = "SKU"
COL_EAN = "EAN"
COL_PRICE = "Cena"
COL_SOLD = "Łączna liczba sprzedanych"
COL_BUYABLE = "Kupowalny"
COL_STATUS = "Status"
COL_SOURCE = "Źródło pochodzenia"
COL_STOCK = "Stan magazynowy"
COL_ARCHIVED = "Zarchiwizowany"
COL_IMAGES = "Zdjęcia"

REQUIRED = [COL_ID, COL_NAME]


class OffersFileError(Exception):
    """Błąd pliku wejściowego, z komunikatem dla użytkownika."""


@dataclass
class Offer:
    id: str
    name: str = ""
    external_id: str = ""
    external_ids: tuple = ()  # wszystkie zewnętrzne ID oferty (do wyszukiwania)
    sku: str = ""
    ean: str = ""
    price: float | None = None
    sold: int = 0
    buyable: bool = False
    active: bool = False
    source: str = ""
    stock: int = 0
    archived: bool = False
    images_raw: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def source_type(self) -> str:
        """Rodzaj źródła pochodzenia, np. 'rss' dla 'rss:123'; '' gdy brak."""
        return self.source.split(":", 1)[0].strip().lower()

    @property
    def is_rss(self) -> bool:
        return self.source_type == "rss"

    def main_image(self) -> dict:
        """Pierwsze (główne) zdjęcie z kolumny Zdjęcia: {'url', 'fallback', 'hash'}. Parsowane dopiero na żądanie."""
        cached = self.extra.get("_img")
        if cached is not None:
            return cached
        info = {"url": "", "fallback": "", "hash": ""}
        raw = self.images_raw.strip()
        if raw:
            try:
                data = json.loads(raw)
                first = data[0] if isinstance(data, list) and data else {}
                if isinstance(first, dict):
                    base = first.get("baseUrl") or ""
                    if base and not base.lower().endswith((".jpg", ".jpeg", ".png", ".webp")):
                        # serwer zdjęć wymaga sufiksu rozmiaru: .s2.webp ~270 px, .l.jpg ~730 px
                        info["url"] = base + ".s2.webp"
                        info["fallback"] = base + ".l.jpg"
                    else:
                        info["url"] = base or first.get("url") or first.get("sourceUrl") or ""
                        info["fallback"] = first.get("sourceUrl") or ""
                    info["hash"] = first.get("imageHash") or first.get("contentHash") or ""
                elif isinstance(first, str):
                    info["url"] = first
            except (ValueError, TypeError):
                if raw.startswith("http"):
                    info["url"] = raw.split()[0].strip(",;")
        self.extra["_img"] = info
        return info


def cell_to_str(value) -> str:
    """Zamienia wartość komórki na tekst; liczby całkowite bez '.0'."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "tak" if value else "nie"
    if isinstance(value, float):
        if value.is_integer():
            return str(int(value))
        return repr(value)
    return str(value).strip()


def parse_float(value) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    text = str(value).strip().replace(" ", "").replace(" ", "").replace(",", ".")
    if not text:
        return None
    try:
        return float(text)
    except ValueError:
        return None


def parse_int(value) -> int:
    number = parse_float(value)
    return int(number) if number is not None else 0


def parse_yes(value) -> bool:
    return cell_to_str(value).lower() in {"tak", "true", "1", "yes", "t"}


def _read_xlsx(path: str) -> list[list]:
    try:
        from python_calamine import CalamineWorkbook  # szybki odczyt

        workbook = CalamineWorkbook.from_path(path)
        return workbook.get_sheet_by_index(0).to_python(skip_empty_area=False)
    except ImportError:
        pass
    import openpyxl

    workbook = openpyxl.load_workbook(path, read_only=True, data_only=True)
    try:
        return [list(row) for row in workbook.worksheets[0].iter_rows(values_only=True)]
    finally:
        workbook.close()


def _read_csv(path: str) -> list[list]:
    with open(path, "rb") as handle:
        raw = handle.read()
    for encoding in ("utf-8-sig", "cp1250"):
        try:
            text = raw.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    else:
        raise OffersFileError("Nie udało się odczytać kodowania pliku CSV.")
    sample = text[:20000]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=";,\t")
        delimiter = dialect.delimiter
    except csv.Error:
        delimiter = ";"
    return list(csv.reader(text.splitlines(), delimiter=delimiter))


def read_rows(path: str) -> list[list]:
    ext = os.path.splitext(path)[1].lower()
    if ext in (".xlsx", ".xlsm", ".xls"):
        return _read_xlsx(path)
    if ext in (".csv", ".txt"):
        return _read_csv(path)
    raise OffersFileError(f"Nieobsługiwany format pliku: {ext}. Wybierz plik .xlsx lub .csv.")


def rows_to_offers(rows: list[list]) -> list[Offer]:
    if not rows:
        raise OffersFileError("Plik jest pusty.")
    header = [cell_to_str(c) for c in rows[0]]
    index = {name: i for i, name in enumerate(header) if name}
    missing = [c for c in REQUIRED if c not in index]
    if missing:
        raise OffersFileError(
            "W pliku brakuje kolumn: " + ", ".join(missing) + ". Sprawdź, czy to właściwy plik z ofertami."
        )

    def get(row, col):
        i = index.get(col)
        if i is None or i >= len(row):
            return None
        return row[i]

    extra_ext_cols = [i for name, i in index.items() if name.startswith(EXT_ID_PREFIXES)]

    offers: list[Offer] = []
    for row in rows[1:]:
        offer_id = cell_to_str(get(row, COL_ID))
        if not offer_id:
            continue
        ext_id = cell_to_str(get(row, COL_EXT_ID))
        ext_ids = [ext_id] if ext_id else []
        for i in extra_ext_cols:
            value = cell_to_str(row[i]) if i < len(row) else ""
            if value and value not in ext_ids:
                ext_ids.append(value)
        offers.append(
            Offer(
                id=offer_id,
                external_id=ext_id or (ext_ids[0] if ext_ids else ""),
                external_ids=tuple(ext_ids),
                name=cell_to_str(get(row, COL_NAME)),
                sku=cell_to_str(get(row, COL_SKU)),
                ean=cell_to_str(get(row, COL_EAN)),
                price=parse_float(get(row, COL_PRICE)),
                sold=parse_int(get(row, COL_SOLD)),
                buyable=parse_yes(get(row, COL_BUYABLE)),
                active=cell_to_str(get(row, COL_STATUS)).lower() == "active",
                source=cell_to_str(get(row, COL_SOURCE)),
                stock=parse_int(get(row, COL_STOCK)),
                archived=parse_yes(get(row, COL_ARCHIVED)),
                images_raw=cell_to_str(get(row, COL_IMAGES)),
            )
        )
    return offers


def load_offers(path: str) -> list[Offer]:
    if not os.path.isfile(path):
        raise OffersFileError(f"Nie znaleziono pliku: {path}")
    return rows_to_offers(read_rows(path))
