"""Silnik deduplikacji ofert: dopasowanie, filtr ceny, wybór oferty docelowej, eksport CSV."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from niezbednik.core.io_offers import Offer

KEY_SKU = "sku"
KEY_EAN = "ean"
KEY_NAME = "name"
KEY_LABELS = {KEY_SKU: "SKU", KEY_EAN: "EAN", KEY_NAME: "Nazwa"}

MODE_ALL = "all"  # wszystkie zaznaczone pola muszą się zgadzać
MODE_ANY = "any"  # wystarczy zgodność jednego z zaznaczonych pól

# Źródła pochodzenia: (etykieta, wartości w pliku). "" = bez wartości.
SOURCE_OPTIONS = [
    ("Bez wartości", ("",)),
    ("rss", ("rss",)),
    ("ręcznie", ("ręcznie", "recznie", "manual")),
]
# Pozostałe źródła (np. różne integratory) program dopisuje do listy automatycznie,
# na podstawie wartości z wczytanego pliku.
DEFAULT_TARGET_SOURCES = {"rss"}


def source_label(source_type: str) -> str:
    for label, values in SOURCE_OPTIONS:
        if source_type in values:
            return label
    return source_type


CSV_HEADER = ["oldProductId", "newProductId", "ratings", "soldCounters", "redirect"]

_SPACES = re.compile(r"\s+")


def normalize(key: str, value: str) -> str:
    value = (value or "").strip()
    if not value:
        return ""
    if key == KEY_EAN:
        digits = re.sub(r"\D", "", value)
        digits = digits.lstrip("0")
        return digits
    if key == KEY_SKU:
        return _SPACES.sub("", value).lower()
    return _SPACES.sub(" ", value).lower()


def target_sort_key(offer: Offer):
    """Kolejność wyboru oferty docelowej (najmniejszy klucz wygrywa).

    1. źródło pochodzenia RSS, 2. więcej sprzedanych, 3. kupowalna, 4. aktywna,
    5. przy remisie najniższe ID (najstarsza oferta).
    """
    try:
        numeric_id = int(offer.id)
    except ValueError:
        numeric_id = float("inf")
    return (
        0 if offer.is_rss else 1,
        -offer.sold,
        0 if offer.buyable else 1,
        0 if offer.active else 1,
        numeric_id,
        offer.id,
    )


def choose_target(offers: list[Offer]) -> Offer:
    return min(offers, key=target_sort_key)


def price_diff(a: float | None, b: float | None) -> float | None:
    """Względna różnica cen liczona od wyższej ceny (0.05 = 5%)."""
    if a is None or b is None:
        return None
    high = max(a, b)
    if high <= 0:
        return 0.0 if a == b else None
    return abs(a - b) / high


@dataclass
class DuplicateGroup:
    number: int
    offers: list[Offer]
    target_id: str
    matched_by: str
    selected: set[str] = field(default_factory=set)  # zaznaczone ID ofert "old"

    @property
    def target(self) -> Offer:
        return next(o for o in self.offers if o.id == self.target_id)

    @property
    def others(self) -> list[Offer]:
        return [o for o in self.offers if o.id != self.target_id]

    def set_target(self, offer_id: str) -> None:
        if offer_id not in {o.id for o in self.offers}:
            raise ValueError(offer_id)
        was_all = bool(self.others) and self.selected == {o.id for o in self.others}
        self.target_id = offer_id
        if was_all:
            self.selected = {o.id for o in self.others}
        else:
            self.selected.discard(offer_id)
        # oferta docelowa zawsze na górze grupy
        self.offers.sort(key=lambda o: o.id != self.target_id)

    def pairs(self) -> list[tuple[str, str]]:
        return [(o.id, self.target_id) for o in self.others if o.id in self.selected]


class _UnionFind:
    def __init__(self, n: int):
        self.parent = list(range(n))

    def find(self, x: int) -> int:
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def _candidate_groups(offers: list[Offer], keys: list[str], mode: str) -> list[list[int]]:
    if mode == MODE_ALL:
        buckets: dict[tuple, list[int]] = {}
        for i, offer in enumerate(offers):
            parts = tuple(normalize(k, getattr(offer, k)) for k in keys)
            if any(not p for p in parts):
                continue  # puste pole nigdy nie jest dopasowaniem
            buckets.setdefault(parts, []).append(i)
        return [idx for idx in buckets.values() if len(idx) > 1]

    uf = _UnionFind(len(offers))
    for key in keys:
        first: dict[str, int] = {}
        for i, offer in enumerate(offers):
            value = normalize(key, getattr(offer, key))
            if not value:
                continue
            if value in first:
                uf.union(first[value], i)
            else:
                first[value] = i
    comps: dict[int, list[int]] = {}
    for i in range(len(offers)):
        comps.setdefault(uf.find(i), []).append(i)
    return [idx for idx in comps.values() if len(idx) > 1]


def _matched_by(members: list[Offer], keys: list[str]) -> str:
    """Pola, po których co najmniej dwie oferty z grupy są zgodne."""
    labels = []
    for key in keys:
        values = [normalize(key, getattr(o, key)) for o in members]
        values = [v for v in values if v]
        if len(values) != len(set(values)):
            labels.append(KEY_LABELS[key])
    return ", ".join(labels)


def _split_by_price(members: list[Offer], tolerance: float, can_be_target=lambda o: True) -> list[tuple[Offer, list[Offer]]]:
    """Dzieli grupę tak, by każda oferta różniła się ceną od docelowej o najwyżej tolerancję."""
    result = []
    remaining = list(members)
    while len(remaining) > 1:
        candidates = [o for o in remaining if can_be_target(o)]
        if not candidates:
            break
        target = choose_target(candidates)
        close = [
            o for o in remaining
            if o is not target and (d := price_diff(o.price, target.price)) is not None and d <= tolerance + 1e-9
        ]
        if close:
            result.append((target, [target] + close))
            taken = {id(o) for o in close} | {id(target)}
            remaining = [o for o in remaining if id(o) not in taken]
        else:
            remaining = [o for o in remaining if o is not target]
    return result


STATUS_TOO_BIG = "too_big"
STATUS_NO_TARGET = "no_target"
STATUS_PRICE = "price"


@dataclass
class SearchOptions:
    keys: list[str]
    mode: str = MODE_ALL
    price_tolerance: float | None = None
    skip_archived: bool = True
    skip_inactive: bool = False
    max_group_size: int | None = None  # None = bez limitu
    target_sources: set[str] | None = None  # etykiety z SOURCE_OPTIONS; None = dowolne


@dataclass
class SearchResult:
    groups: list[DuplicateGroup]
    total_offers: int  # wszystkie oferty w pliku
    considered: int  # oferty po filtrach wstępnych
    skipped_no_target: int = 0  # grupy bez oferty o dopuszczalnym źródle
    skipped_too_big: int = 0  # grupy powyżej limitu
    options: SearchOptions | None = None
    # oferty z grup kandydujących, które ostatecznie nie trafiły do wyników: ID -> (powód, liczba ofert w grupie)
    offer_status: dict = field(default_factory=dict)


def _allowed_source_values(labels: set[str] | None) -> set[str] | None:
    if labels is None:
        return None
    values: set[str] = set()
    for label, vals in SOURCE_OPTIONS:
        if label in labels:
            values.update(vals)
    values.update(l.lower() for l in labels if l not in {x[0] for x in SOURCE_OPTIONS})
    return values


def find_duplicates(
    offers: list[Offer],
    keys: list[str],
    mode: str = MODE_ALL,
    price_tolerance: float | None = None,
) -> list[DuplicateGroup]:
    """Uproszczone wywołanie: bez filtrów wstępnych, dowolne źródło oferty docelowej."""
    opts = SearchOptions(keys=keys, mode=mode, price_tolerance=price_tolerance, skip_archived=False)
    return search(offers, opts).groups


def search(offers: list[Offer], opts: SearchOptions) -> SearchResult:
    keys = [k for k in (KEY_SKU, KEY_EAN, KEY_NAME) if k in opts.keys]
    if not keys:
        raise ValueError("Zaznacz co najmniej jedno pole: SKU, EAN lub Nazwa.")
    if opts.target_sources is not None and not opts.target_sources:
        raise ValueError("Zaznacz co najmniej jedno dopuszczalne źródło pochodzenia oferty docelowej.")

    pool = [
        o for o in offers
        if not (opts.skip_archived and o.archived) and not (opts.skip_inactive and not o.active)
    ]
    allowed = _allowed_source_values(opts.target_sources)

    def can_be_target(o: Offer) -> bool:
        return allowed is None or o.source_type in allowed

    result = SearchResult(groups=[], total_offers=len(offers), considered=len(pool), options=opts)
    for idx in _candidate_groups(pool, keys, opts.mode):
        members = [pool[i] for i in idx]
        if opts.max_group_size and len(members) > opts.max_group_size:
            result.skipped_too_big += 1
            for o in members:
                result.offer_status[o.id] = (STATUS_TOO_BIG, len(members))
            continue
        if not any(can_be_target(o) for o in members):
            result.skipped_no_target += 1
            for o in members:
                result.offer_status[o.id] = (STATUS_NO_TARGET, len(members))
            continue
        if opts.price_tolerance is None:
            parts = [(choose_target([o for o in members if can_be_target(o)]), members)]
        else:
            parts = _split_by_price(members, opts.price_tolerance, can_be_target)
            placed = {o.id for _t, part in parts for o in part}
            for o in members:
                if o.id not in placed:
                    result.offer_status[o.id] = (STATUS_PRICE, len(members))
        for target, part in parts:
            ordered = [target] + sorted((o for o in part if o is not target), key=target_sort_key)
            result.groups.append(
                DuplicateGroup(number=0, offers=ordered, target_id=target.id, matched_by=_matched_by(ordered, keys))
            )

    result.groups.sort(key=lambda g: (-len(g.offers), g.target.name.lower(), g.target_id))
    for n, group in enumerate(result.groups, start=1):
        group.number = n
    return result


# ------------------------------------------------------------------ zgodność
OK, DIFF, NA = "ok", "diff", "na"
CHECK_FIELDS = ["SKU", "EAN", "Nazwa", "Cena", "Zdjęcie", "RSS"]


def compare_to_target(offer: Offer, target: Offer) -> dict[str, str]:
    """Porównanie oferty z ofertą docelową: OK / DIFF / NA (brak danych)."""
    def cmp(key):
        a, b = normalize(key, getattr(offer, key)), normalize(key, getattr(target, key))
        if not a or not b:
            return NA
        return OK if a == b else DIFF

    if offer.price is None or target.price is None:
        price = NA
    else:
        price = OK if abs(offer.price - target.price) < 0.005 else DIFF
    ha, hb = offer.main_image()["hash"], target.main_image()["hash"]
    image = NA if not ha or not hb else (OK if ha == hb else DIFF)
    return {
        "SKU": cmp(KEY_SKU), "EAN": cmp(KEY_EAN), "Nazwa": cmp(KEY_NAME),
        "Cena": price, "Zdjęcie": image, "RSS": OK if offer.is_rss else DIFF,
    }


def group_compliance(group: DuplicateGroup) -> dict[str, str]:
    """Zgodność całej grupy: DIFF jeśli którakolwiek oferta się różni, NA gdy brak danych wszędzie."""
    target = group.target
    rows = [compare_to_target(o, target) for o in group.offers if o.id != group.target_id]
    out = {}
    for f in CHECK_FIELDS:
        vals = [r[f] for r in rows]
        if f == "RSS":
            vals.append(OK if target.is_rss else DIFF)
        out[f] = DIFF if DIFF in vals else (OK if OK in vals else NA)
    return out


PRICE_IDENTICAL = "identical"  # wszystkie ceny w grupie identyczne co do grosza
PRICE_WITHIN = "within"  # ceny różne, ale w tolerancji filtra ceny względem oferty docelowej
PRICE_OUTSIDE = "outside"  # różnica większa niż tolerancja (np. po ręcznej zmianie oferty docelowej)


def group_price_state(group: DuplicateGroup, tolerance: float | None) -> str:
    """Stan cen w grupie względem oferty docelowej; NA gdy którejś oferty brakuje ceny."""
    target = group.target
    prices = [o.price for o in group.offers]
    if any(p is None for p in prices):
        return NA
    if all(round(p * 100) == round(target.price * 100) for p in prices):
        return PRICE_IDENTICAL
    if tolerance is None:
        return PRICE_WITHIN  # bez filtra ceny każda różnica mieści się w ustawieniach
    worst = max(price_diff(o.price, target.price) for o in group.offers)
    return PRICE_WITHIN if worst <= tolerance + 1e-9 else PRICE_OUTSIDE


def _bool(value: bool) -> str:
    return "true" if value else "false"


def build_csv(pairs: list[tuple[str, str]], ratings: bool = True, sold_counters: bool = True, redirect: bool = True) -> str:
    lines = [";".join(CSV_HEADER)]
    seen_old = set()
    for old_id, new_id in pairs:
        if old_id == new_id or old_id in seen_old:
            continue
        seen_old.add(old_id)
        lines.append(";".join([old_id, new_id, _bool(ratings), _bool(sold_counters), _bool(redirect)]))
    return "\n".join(lines) + "\n"


def write_csv(path: str, pairs, ratings=True, sold_counters=True, redirect=True) -> int:
    content = build_csv(pairs, ratings, sold_counters, redirect)
    with open(path, "w", encoding="utf-8", newline="") as handle:
        handle.write(content)
    return content.count("\n") - 1


BACKUP_HEADER = [
    "oldProductId", "newProductId", "grupa", "dopasowanie",
    "old_nazwa", "new_nazwa", "old_sku", "new_sku", "old_ean", "new_ean",
    "old_cena", "new_cena", "old_sprzedane", "new_sprzedane",
    "old_status", "new_status", "old_kupowalny", "new_kupowalny",
    "old_zrodlo", "new_zrodlo", "ratings", "soldCounters", "redirect", "plik_csv", "plik_wejsciowy", "data",
]


def build_backup_rows(groups: list[DuplicateGroup], ratings: bool, sold_counters: bool, redirect: bool,
                      csv_name: str, input_name: str, timestamp: str) -> list[list[str]]:
    def price(o):
        return "" if o.price is None else f"{o.price:.2f}".replace(".", ",")

    rows = []
    for g in groups:
        new = g.target
        for old in g.others:
            if old.id not in g.selected:
                continue
            rows.append([
                old.id, new.id, str(g.number), g.matched_by,
                old.name, new.name, old.sku, new.sku, old.ean, new.ean,
                price(old), price(new), str(old.sold), str(new.sold),
                "aktywna" if old.active else "nieaktywna", "aktywna" if new.active else "nieaktywna",
                "tak" if old.buyable else "nie", "tak" if new.buyable else "nie",
                old.source, new.source, _bool(ratings), _bool(sold_counters), _bool(redirect),
                csv_name, input_name, timestamp,
            ])
    return rows


def write_backup(path: str, rows: list[list[str]]) -> int:
    """Kopia (backup) w CSV ze średnikiem, UTF-8 z BOM - otwiera się poprawnie w Excelu."""
    import csv

    with open(path, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle, delimiter=";", lineterminator="\n")
        writer.writerow(BACKUP_HEADER)
        writer.writerows(rows)
    return len(rows)


# ------------------------------------------------------------ wyszukiwarka ofert
FIND_AUTO = "auto"
FIND_ID = "id"
FIND_EXT = "ext"
FIND_FIELDS = [
    (FIND_AUTO, "Wszystkie pola"),
    (FIND_ID, "ID"),
    (FIND_EXT, "ID zewnętrzne"),
    (KEY_SKU, "SKU"),
    (KEY_EAN, "EAN"),
    (KEY_NAME, "Nazwa"),
]
_ID_SPLIT = re.compile(r"[\s,;]+")
# odmiana do zdań: "o tym samym SKU", "o tej samej nazwie"
_SAME = {KEY_SKU: "tym samym SKU", KEY_EAN: "tym samym EAN", KEY_NAME: "tej samej nazwie"}
_SAME_GEN = {KEY_SKU: "tego samego SKU", KEY_EAN: "tego samego EAN", KEY_NAME: "tej samej nazwy"}
_SAME_ACC = {KEY_SKU: "to samo SKU", KEY_EAN: "ten sam EAN", KEY_NAME: "tę samą nazwę"}


class OfferIndex:
    """Indeks ofert do szybkiego wyszukiwania po ID, ID zewnętrznym, SKU, EAN i nazwie."""

    def __init__(self, offers: list[Offer]):
        self.offers = offers
        self.by_id: dict[str, Offer] = {}
        self.by_ext: dict[str, list[Offer]] = {}
        self.by_key: dict[str, dict[str, list[Offer]]] = {KEY_SKU: {}, KEY_EAN: {}, KEY_NAME: {}}
        for offer in offers:
            self.by_id.setdefault(offer.id, offer)
            for ext in offer.external_ids or ((offer.external_id,) if offer.external_id else ()):
                self.by_ext.setdefault(ext, []).append(offer)
            for key, bucket in self.by_key.items():
                value = normalize(key, getattr(offer, key))
                if value:
                    bucket.setdefault(value, []).append(offer)

    def same_value(self, offer: Offer, key: str) -> list[Offer]:
        """Inne oferty z tą samą (znormalizowaną) wartością pola."""
        value = normalize(key, getattr(offer, key))
        if not value:
            return []
        return [o for o in self.by_key[key].get(value, []) if o is not offer]

    def find(self, query: str, field: str = FIND_AUTO, limit: int = 200) -> list[Offer]:
        query = (query or "").strip()
        if not query:
            return []
        found: list[Offer] = []
        seen: set[int] = set()

        def add(items):
            for o in items:
                if id(o) not in seen:
                    seen.add(id(o))
                    found.append(o)

        tokens = [t for t in _ID_SPLIT.split(query) if t]
        if field in (FIND_AUTO, FIND_ID):
            add(self.by_id[t] for t in tokens if t in self.by_id)
        if field in (FIND_AUTO, FIND_EXT):
            for t in tokens:
                add(self.by_ext.get(t, []))
        if field in (FIND_AUTO, KEY_SKU):
            for t in ([query] + tokens if len(tokens) > 1 else [query]):
                add(self.by_key[KEY_SKU].get(normalize(KEY_SKU, t), []))
        if field in (FIND_AUTO, KEY_EAN):
            for t in tokens:
                value = normalize(KEY_EAN, t)
                if value:
                    add(self.by_key[KEY_EAN].get(value, []))
        if field == KEY_NAME or (field == FIND_AUTO and not found):
            needle = normalize(KEY_NAME, query)
            if field == FIND_AUTO and len(needle) < 3:
                return found[:limit]
            add(self.by_key[KEY_NAME].get(needle, []))  # dokładna nazwa najpierw
            for o in self.offers:
                if len(found) >= limit:
                    break
                if needle in normalize(KEY_NAME, o.name):
                    add([o])
        return found[:limit]


def same_phrase(keys: list[str], mode: str = MODE_ALL) -> str:
    """Np. 'o tym samym SKU', 'o tym samym SKU lub tej samej nazwie'."""
    parts = [_SAME[k] for k in (KEY_SKU, KEY_EAN, KEY_NAME) if k in keys]
    if not parts:
        return ""
    joiner = " lub " if mode == MODE_ANY else " i "
    return "o " + joiner.join(parts)


@dataclass
class OfferDiagnosis:
    offer: Offer
    group: DuplicateGroup | None = None
    hidden_by_filter: bool = False  # grupa istnieje, ale ukrył ją filtr wyników
    reasons: list[str] = field(default_factory=list)
    hints: list[str] = field(default_factory=list)
    similar: dict = field(default_factory=dict)  # etykieta pola -> inne oferty z tą samą wartością


def _short(o: Offer) -> str:
    return f"ID {o.id}"


def _excluded(o: Offer, opts: SearchOptions) -> str:
    if opts.skip_archived and o.archived:
        return "zarchiwizowana"
    if opts.skip_inactive and not o.active:
        return "nieaktywna"
    return ""


def diagnose(offer: Offer, index: OfferIndex, result: SearchResult | None,
             visible_groups: list[DuplicateGroup] | None = None) -> OfferDiagnosis:
    """Czy oferta jest w grupie dubli, a jeśli nie - dlaczego."""
    diag = OfferDiagnosis(offer=offer)
    for key in (KEY_SKU, KEY_EAN, KEY_NAME):
        others = index.same_value(offer, key)
        if others:
            diag.similar[KEY_LABELS[key]] = others
    if result is None or result.options is None:
        diag.reasons.append("Nie uruchomiono jeszcze wyszukiwania dubli. Kliknij „Wyszukaj duble”, "
                            "aby sprawdzić, czy oferta trafia do którejś grupy.")
        return diag

    for group in result.groups:
        if any(o.id == offer.id for o in group.offers):
            diag.group = group
            if visible_groups is not None and group not in visible_groups:
                diag.hidden_by_filter = True
            return diag

    opts = result.options
    keys = [k for k in (KEY_SKU, KEY_EAN, KEY_NAME) if k in opts.keys]
    own = _excluded(offer, opts)
    if own == "zarchiwizowana":
        diag.reasons.append("Oferta jest zarchiwizowana, a włączony jest filtr „Pomiń oferty zarchiwizowane”.")
    elif own == "nieaktywna":
        diag.reasons.append("Oferta jest nieaktywna, a włączony jest filtr „Pomiń oferty nieaktywne”.")

    status = result.offer_status.get(offer.id)
    if not own and status:
        kind, size = status
        if kind == STATUS_TOO_BIG:
            diag.reasons.append(f"Oferta należy do grupy {size} ofert, a to więcej niż limit „Maks. ofert w grupie”.")
        elif kind == STATUS_NO_TARGET:
            diag.reasons.append(f"Oferta pasuje do grupy {size} ofert, ale żadna z nich nie ma dopuszczalnego "
                                "źródła pochodzenia oferty docelowej (filtr „Źródło oferty docelowej”).")
        elif kind == STATUS_PRICE:
            diag.reasons.append("Oferta pasuje do grupy, ale jej cena różni się od oferty docelowej bardziej niż "
                                "wybrana „Różnica ceny” (albo oferta nie ma ceny).")

    if not own and not status:
        any_partner = False
        for key in keys:
            label = KEY_LABELS[key]
            if not normalize(key, getattr(offer, key)):
                diag.reasons.append(f"Oferta nie ma uzupełnionego pola {label}, więc nie mogła zostać "
                                    f"dopasowana po polu {label}.")
                continue
            others = index.same_value(offer, key)
            if not others:
                diag.reasons.append(f"Żadna inna oferta w pliku nie ma {_SAME_GEN[key]}.")
                continue
            active = [o for o in others if not _excluded(o, opts)]
            if not active:
                why = ", ".join(f"{_short(o)} ({_excluded(o, opts)})" for o in others[:5])
                diag.reasons.append(f"Oferty o {_SAME[key]} zostały pominięte przez filtry wstępne: {why}.")
                continue
            any_partner = True
        if any_partner and opts.mode == MODE_ALL and len(keys) > 1:
            diag.reasons.append("Wybrano „wszystkie muszą się zgadzać”: inne oferty zgadzają się tylko "
                                "w części zaznaczonych pól.")
        if not diag.reasons:
            diag.reasons.append("Oferta nie spełnia warunków żadnej grupy przy bieżących filtrach.")

    for key in (KEY_SKU, KEY_EAN, KEY_NAME):
        label = KEY_LABELS[key]
        if key not in keys and label in diag.similar:
            n = len(diag.similar[label])
            diag.hints.append(f"Inne oferty, które mają {_SAME_ACC[key]}: {n}. "
                              f"Zaznacz „{label}” w „Dopasuj po”, żeby je znaleźć.")
    return diag
