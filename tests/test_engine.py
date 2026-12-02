import csv
import io

import pytest

from niezbednik.core.io_offers import Offer, rows_to_offers, OffersFileError, cell_to_str
from niezbednik.modules.deduplikacja import engine as e


def off(id, name="Produkt", sku="", ean="", price=10.0, sold=0, buyable=True, active=True, source="rss:1"):
    return Offer(id=str(id), name=name, sku=sku, ean=ean, price=price, sold=sold,
                 buyable=buyable, active=active, source=source)


def ids(group):
    return [o.id for o in group.offers]


# ---------------------------------------------------------- wybór docelowej
def test_rss_beats_everything():
    a = off(1, source="inne", sold=100, buyable=True, active=True)
    b = off(2, source="rss:7", sold=0, buyable=False, active=False)
    assert e.choose_target([a, b]).id == "2"


def test_sold_then_buyable_then_active_then_lowest_id():
    assert e.choose_target([off(1, sold=1), off(2, sold=5)]).id == "2"
    assert e.choose_target([off(1, buyable=False), off(2, buyable=True)]).id == "2"
    assert e.choose_target([off(1, active=False), off(2, active=True)]).id == "2"
    assert e.choose_target([off(9), off(3), off(5)]).id == "3"
    # liczba sprzedanych ważniejsza niż kupowalność
    assert e.choose_target([off(1, sold=2, buyable=False), off(2, sold=1, buyable=True)]).id == "1"


# ---------------------------------------------------------- dopasowanie
def test_sku_groups_and_more_than_two_copies():
    offers = [off(1, sku="ABC1"), off(2, sku="abc1 "), off(3, sku="ABC1"), off(4, sku="X"), off(5, sku="")]
    groups = e.find_duplicates(offers, ["sku"])
    assert len(groups) == 1
    assert sorted(ids(groups[0])) == ["1", "2", "3"]
    assert groups[0].target_id == "1"
    assert groups[0].matched_by == "SKU"


def test_empty_values_never_match():
    offers = [off(1, ean=""), off(2, ean=""), off(3, ean=None or "")]
    assert e.find_duplicates(offers, ["ean"]) == []


def test_ean_normalization_leading_zeros():
    offers = [off(1, ean="05901234123457"), off(2, ean="5901234123457")]
    assert len(e.find_duplicates(offers, ["ean"])) == 1


def test_name_normalization():
    offers = [off(1, name="Teczka  A4 Czarna"), off(2, name="teczka a4 czarna ")]
    assert len(e.find_duplicates(offers, ["name"])) == 1


def test_mode_all_requires_every_field():
    offers = [off(1, sku="A", name="X"), off(2, sku="A", name="Y"), off(3, sku="B", name="X")]
    assert e.find_duplicates(offers, ["sku", "name"], e.MODE_ALL) == []


def test_mode_any_chains_fields():
    offers = [off(1, sku="A", name="X"), off(2, sku="A", name="Y"), off(3, sku="B", name="X"), off(4, sku="C", name="Z")]
    groups = e.find_duplicates(offers, ["sku", "name"], e.MODE_ANY)
    assert len(groups) == 1 and sorted(ids(groups[0])) == ["1", "2", "3"]
    assert groups[0].matched_by == "SKU, Nazwa"


def test_no_keys_raises():
    with pytest.raises(ValueError):
        e.find_duplicates([off(1)], [])


# ---------------------------------------------------------- filtr ceny
@pytest.mark.parametrize("tol,expected", [(0.05, 0), (0.10, 1), (0.15, 1)])
def test_price_tolerance(tol, expected):
    offers = [off(1, sku="A", price=100), off(2, sku="A", price=92)]  # różnica 8%
    assert len(e.find_duplicates(offers, ["sku"], price_tolerance=tol)) == expected


def test_price_exact_boundary_included():
    offers = [off(1, sku="A", price=100), off(2, sku="A", price=95)]
    assert len(e.find_duplicates(offers, ["sku"], price_tolerance=0.05)) == 1


def test_price_splits_group_into_subgroups():
    offers = [off(1, sku="A", price=100), off(2, sku="A", price=102),
              off(3, sku="A", price=200), off(4, sku="A", price=205)]
    groups = e.find_duplicates(offers, ["sku"], price_tolerance=0.05)
    assert sorted(sorted(ids(g)) for g in groups) == [["1", "2"], ["3", "4"]]


def test_missing_price_excluded_when_filter_on():
    offers = [off(1, sku="A", price=100), off(2, sku="A", price=None)]
    assert e.find_duplicates(offers, ["sku"], price_tolerance=0.1) == []
    assert len(e.find_duplicates(offers, ["sku"])) == 1


# ---------------------------------------------------------- grupy i eksport
def test_group_selection_and_change_target():
    offers = [off(1, sku="A"), off(2, sku="A"), off(3, sku="A")]
    g = e.find_duplicates(offers, ["sku"])[0]
    assert g.pairs() == []
    g.selected = {"2", "3"}
    assert sorted(g.pairs()) == [("2", "1"), ("3", "1")]
    g.set_target("3")
    assert g.offers[0].id == "3"
    assert sorted(g.pairs()) == [("1", "3"), ("2", "3")]
    g.selected = {"2"}
    g.set_target("2")
    assert g.pairs() == []


def test_csv_format_exact():
    text = e.build_csv([("12312", "124312"), ("123", "512")], ratings=True, sold_counters=False, redirect=True)
    assert text == ("oldProductId;newProductId;ratings;soldCounters;redirect\n"
                    "12312;124312;true;false;true\n"
                    "123;512;true;false;true\n")
    assert text.endswith("\n")


def test_csv_skips_self_and_duplicate_old(tmp_path):
    path = tmp_path / "out.csv"
    n = e.write_csv(str(path), [("1", "1"), ("2", "1"), ("2", "3")])
    assert n == 1
    raw = path.read_bytes()
    assert raw == b"oldProductId;newProductId;ratings;soldCounters;redirect\n2;1;true;true;true\n"


def test_every_old_id_appears_once_and_is_never_a_target():
    offers = [off(i, sku=f"S{i % 7}", name=f"N{i % 5}", price=100 + i % 3) for i in range(200)]
    for mode in (e.MODE_ALL, e.MODE_ANY):
        groups = e.find_duplicates(offers, ["sku", "name"], mode, 0.05)
        for g in groups:
            g.selected = {o.id for o in g.others}
        pairs = [p for g in groups for p in g.pairs()]
        olds = [p[0] for p in pairs]
        news = {p[1] for p in pairs}
        assert len(olds) == len(set(olds))
        assert not set(olds) & news


# ---------------------------------------------------------- wczytywanie
def test_rows_to_offers_parses_export_columns():
    header = ["ID", "Nazwa", "SKU", "EAN", "Cena", "Łączna liczba sprzedanych", "Kupowalny", "Status", "Źródło pochodzenia"]
    rows = [header, [100000001.0, "Teczka", "SKU-TEST-1", "5901234123457", "69,50", "3", "tak", "active", "rss:1"],
            ["", "pusta", "", "", "", "", "", "", ""]]
    offers = rows_to_offers(rows)
    assert len(offers) == 1
    o = offers[0]
    assert (o.id, o.price, o.sold, o.buyable, o.active, o.is_rss) == ("100000001", 69.5, 3, True, True, True)


def test_rows_to_offers_missing_columns():
    with pytest.raises(OffersFileError):
        rows_to_offers([["Foo", "Bar"], [1, 2]])


def test_cell_to_str():
    assert cell_to_str(5901234123457.0) == "5901234123457"
    assert cell_to_str(None) == ""


# ---------------------------------------------------------- v1.1: filtry i backup
def opts(**kw):
    base = dict(keys=["sku"])
    base.update(kw)
    return e.SearchOptions(**base)


def test_skip_archived_and_inactive():
    offers = [off(1, sku="A"), off(2, sku="A"), off(3, sku="A", active=False)]
    offers[1].archived = True
    r = e.search(offers, opts(skip_archived=True))
    assert sorted(ids(r.groups[0])) == ["1", "3"] and r.considered == 2 and r.total_offers == 3
    r = e.search(offers, opts(skip_archived=True, skip_inactive=True))
    assert r.groups == []
    r = e.search(offers, opts(skip_archived=False))
    assert len(r.groups[0].offers) == 3


def test_max_group_size():
    offers = [off(i, sku="A") for i in range(5)] + [off(10, sku="B"), off(11, sku="B")]
    r = e.search(offers, opts(max_group_size=2))
    assert len(r.groups) == 1 and sorted(ids(r.groups[0])) == ["10", "11"] and r.skipped_too_big == 1
    r = e.search(offers, opts(max_group_size=None))
    assert len(r.groups) == 2


def test_target_sources_restrict_target():
    offers = [off(1, sku="A", source="integrator:1", sold=50), off(2, sku="A", source="rss:9")]
    r = e.search(offers, opts(target_sources={"rss"}))
    assert r.groups[0].target_id == "2"
    r = e.search(offers, opts(target_sources={"integrator"}))
    assert r.groups[0].target_id == "1"
    offers2 = [off(3, sku="B", source="integrator:1"), off(4, sku="B", source="")]
    r = e.search(offers2, opts(target_sources={"rss"}))
    assert r.groups == [] and r.skipped_no_target == 1
    r = e.search(offers2, opts(target_sources={"Bez wartości"}))
    assert r.groups[0].target_id == "4"


def test_target_sources_empty_raises():
    with pytest.raises(ValueError):
        e.search([off(1)], opts(target_sources=set()))


def test_compare_to_target():
    t = off(1, sku="A", ean="590", name="X", price=10, source="rss:1")
    o = off(2, sku="A", ean="", name="Y", price=11, source="integrator:1")
    t.images_raw = '[{"baseUrl":"https://x/1","imageHash":"h1"}]'
    o.images_raw = '[{"baseUrl":"https://x/2","imageHash":"h1"}]'
    c = e.compare_to_target(o, t)
    assert c == {"SKU": e.OK, "EAN": e.NA, "Nazwa": e.DIFF, "Cena": e.DIFF, "Zdjęcie": e.OK, "RSS": e.DIFF}
    assert t.main_image()["url"] == "https://x/1.s2.webp"
    assert t.main_image()["fallback"] == "https://x/1.l.jpg"


def test_backup_rows(tmp_path):
    offers = [off(1, sku="A", name="Stara"), off(2, sku="A", name="Nowa", sold=3)]
    g = e.find_duplicates(offers, ["sku"])[0]
    g.selected = {"1"}
    rows = e.build_backup_rows([g], True, False, True, "d.csv", "in.xlsx", "2026-11-28 22:00:00")
    assert rows[0][:2] == ["1", "2"] and rows[0][4] == "Stara" and rows[0][5] == "Nowa"
    path = tmp_path / "b.csv"
    assert e.write_backup(str(path), rows) == 1
    text = path.read_text(encoding="utf-8-sig")
    assert text.startswith("oldProductId;newProductId;grupa")


def test_settings_roundtrip(tmp_path):
    from niezbednik.core.settings import Settings
    s = Settings(str(tmp_path / "s.json"))
    assert s.get("always_ask") is True
    s.set("dedup_filters", {"sku": False, "sources": ["rss", "integrator"]})
    s2 = Settings(str(tmp_path / "s.json"))
    assert s2.get("dedup_filters")["sources"] == ["rss", "integrator"]
    assert s2.output_dir_for("/a/b/plik.xlsx").replace("\\", "/") == "/a/b/wyniki"


# ---------------------------------------------------------- raport i szkic maila
def _snapshot(n=15):
    from niezbednik.modules.deduplikacja.report import ExportSnapshot
    pairs = [(off(100 + i, name=f"Produkt {i}", sku=f"S{i}"), off(1, name="Docelowa")) for i in range(n)]
    return ExportSnapshot(pairs=pairs, total_offers=1000, csv_path="/tmp/x/d.csv", backup_path="",
                          input_name="in.xlsx", ratings=True, sold_counters=False, redirect=True)


def test_default_report_has_counts_and_10_samples():
    from niezbednik.modules.deduplikacja.report import default_report
    text = default_report(_snapshot(), "Jan")
    assert "objęła 16 ofert w 1 grupach" in text and "z 1 000 do 985" in text
    assert "10." in text and "11." not in text and "kolejnych ofert" in text
    assert text.rstrip().endswith("Jan")
    assert "soldCounters" not in text and "liczniki sprzedanych" not in text


def test_full_report_lists_all(tmp_path):
    from niezbednik.modules.deduplikacja import report
    s = _snapshot(25)
    s.csv_path = str(tmp_path / "d.csv")
    path = report.save_full_report(s)
    text = open(path, encoding="utf-8-sig").read()
    assert path.endswith("_raport_pelny.txt") and "25. ID 124 → ID 1" in text


def test_mailto_and_validation():
    from niezbednik.core import mail
    with pytest.raises(mail.MailError):
        mail.valid_emails("zly-adres")
    assert mail.valid_emails("a@b.pl; c@d.com") == ["a@b.pl", "c@d.com"]
    url, cut = mail.build_mailto("a@b.pl", "Temat ą", "Krótka treść")
    assert url.startswith("mailto:a@b.pl?subject=") and not cut
    url, cut = mail.build_mailto("a@b.pl", "T", "długa linia ąę\n" * 300)
    assert cut and len(url) <= mail.MAX_MAILTO


def test_approval_report():
    from niezbednik.modules.deduplikacja.report import default_report, full_report
    s = _snapshot(3)
    s.approval = True
    text = default_report(s, "Jan")
    assert "prosimy o akceptację" in text and "zgodę" in text and "zostaną przeniesione" in text
    assert "Lista ofert objętych propozycją" in text
    assert full_report(s).startswith("PROPOZYCJA DEDUPLIKACJI OFERT - DO AKCEPTACJI")


# ---------------------------------------------------------- prośba do sprzedawcy w raportach
def test_seller_request_in_all_reports():
    from niezbednik.modules.deduplikacja.report import default_report, full_report
    s = _snapshot(3)
    s.match_keys = ["sku"]
    for approval in (False, True):
        s.approval = approval
        for text in (default_report(s, "Jan"), full_report(s, "Jan")):
            assert "prosimy o wskazanie ofert o tym samym SKU" in text
            assert "podając jej ID lub ID zewnętrzne widoczne na liście produktów" in text
    s.approval = False
    assert "nie podlegały deduplikacji" in default_report(s)
    s.approval = True
    assert "nie zostały ujęte w tej propozycji" in default_report(s)
    # prośba przed podpisem
    assert default_report(s, "Jan").rstrip().endswith("Jan")


def test_same_phrase():
    assert e.same_phrase(["sku"]) == "o tym samym SKU"
    assert e.same_phrase(["name", "sku"], e.MODE_ALL) == "o tym samym SKU i tej samej nazwie"
    assert e.same_phrase(["sku", "ean"], e.MODE_ANY) == "o tym samym SKU lub tym samym EAN"


# ---------------------------------------------------------- wyszukiwarka i diagnoza
def _offers_for_find():
    a = off(1, name="Kubek czerwony", sku="K-1")
    a.external_id, a.external_ids = "9001", ("9001",)
    b = off(2, name="Kubek czerwony", sku="K-1")
    c = off(3, name="Kubek czerwony", sku="")  # brak SKU - jak u sprzedawcy
    d = off(4, name="Talerz", sku="T-1", ean="0590123")
    d.archived = True
    f = off(5, name="Talerz biały", sku="T-1")
    return [a, b, c, d, f]


def test_find_by_id_ext_sku_ean_name():
    offers = _offers_for_find()
    idx = e.OfferIndex(offers)
    assert [o.id for o in idx.find("3")] == ["3"]
    assert [o.id for o in idx.find("9001")] == ["1"]
    assert [o.id for o in idx.find("9001", e.FIND_EXT)] == ["1"]
    assert idx.find("9001", e.FIND_ID) == []
    assert [o.id for o in idx.find("1, 2;5")] == ["1", "2", "5"]
    assert sorted(o.id for o in idx.find("k-1", e.KEY_SKU)) == ["1", "2"]
    assert [o.id for o in idx.find("590123", e.KEY_EAN)] == ["4"]
    assert [o.id for o in idx.find("talerz")] == ["4", "5"]
    assert idx.find("nie ma takiej") == []


def test_diagnose_group_and_missing_sku():
    offers = _offers_for_find()
    idx = e.OfferIndex(offers)
    res = e.search(offers, e.SearchOptions(keys=["sku"]))
    d1 = e.diagnose(offers[0], idx, res)
    assert d1.group is not None and {"1", "2"} == {o.id for o in d1.group.offers}
    d3 = e.diagnose(offers[2], idx, res)
    assert d3.group is None
    assert any("nie ma uzupełnionego pola SKU" in r for r in d3.reasons)
    assert any("tę samą nazwę" in h and "Nazwa" in h for h in d3.hints)
    assert {o.id for o in d3.similar["Nazwa"]} == {"1", "2"}


def test_diagnose_filters_and_no_partner():
    offers = _offers_for_find()
    idx = e.OfferIndex(offers)
    res = e.search(offers, e.SearchOptions(keys=["sku"], skip_archived=True))
    d4 = e.diagnose(offers[3], idx, res)
    assert any("zarchiwizowana" in r for r in d4.reasons)
    d5 = e.diagnose(offers[4], idx, res)
    assert any("pominięte przez filtry wstępne" in r and "ID 4" in r for r in d5.reasons)
    res_ean = e.search(offers, e.SearchOptions(keys=["ean"], skip_archived=False))
    d4b = e.diagnose(offers[3], idx, res_ean)
    assert any("Żadna inna oferta w pliku nie ma tego samego EAN" in r for r in d4b.reasons)


def test_diagnose_skipped_groups():
    offers = [off(1, sku="A", source="integrator:1"), off(2, sku="A", source="integrator:2"),
              off(3, sku="B", price=10), off(4, sku="B", price=50), off(5, sku="B", price=10.2)]
    idx = e.OfferIndex(offers)
    res = e.search(offers, e.SearchOptions(keys=["sku"], target_sources={"rss"}, price_tolerance=0.05))
    assert any("źródła pochodzenia" in r for r in e.diagnose(offers[0], idx, res).reasons)
    assert any("Różnica ceny" in r for r in e.diagnose(offers[3], idx, res).reasons)
    assert e.diagnose(offers[2], idx, res).group is not None
    res2 = e.search(offers, e.SearchOptions(keys=["sku"], max_group_size=2))
    assert any("Maks. ofert w grupie" in r for r in e.diagnose(offers[2], idx, res2).reasons)


def test_diagnose_before_search():
    offers = _offers_for_find()
    d = e.diagnose(offers[0], e.OfferIndex(offers), None)
    assert d.group is None and "Wyszukaj duble" in d.reasons[0]


def test_external_id_parsed():
    rows = [["ID", "ID w sklepie", "Nazwa", "ID aukcji (x)"], [1.0, "777", "A", "888"], [2.0, "", "B", ""]]
    offers = rows_to_offers(rows)
    assert offers[0].external_id == "777" and offers[0].external_ids == ("777", "888")
    assert offers[1].external_id == "" and offers[1].external_ids == ()


def test_offer_info_text():
    from niezbednik.modules.deduplikacja.offer_text import describe_all
    offers = _offers_for_find()
    idx = e.OfferIndex(offers)
    res = e.search(offers, e.SearchOptions(keys=["sku"]))
    text = describe_all([e.diagnose(offers[2], idx, res)])
    assert "NIE należy do żadnej grupy" in text and "ID 3" in text and "ID zewn. 9001" in text


# ---------------------------------------------------------- tryb bezpieczny
def test_safe_mode_blocks_all_connections():
    import socket
    import urllib.request
    from niezbednik.core import network
    network.set_offline(True)
    try:
        with pytest.raises(OSError):
            urllib.request.urlopen("http://93.184.215.14/", timeout=3)
        with pytest.raises(network.OfflineError):
            socket.create_connection(("1.1.1.1", 80), timeout=3)
        with pytest.raises(network.OfflineError):
            socket.getaddrinfo("example.com", 443)
        s = socket.socket()
        try:
            with pytest.raises(network.OfflineError):
                s.connect(("127.0.0.1", 8080))  # lokalne proxy też zablokowane
        finally:
            s.close()
    finally:
        network.set_offline(False)
    assert not network.is_offline()


def test_safe_mode_info_text():
    from niezbednik.core import network
    info = network.SAFE_MODE_INFO
    for phrase in ("Porównaj", "nie są przesyłane", "Czy program coś wysyła", "szkic", "Wyślij",
                   "Co przestaje działać", "pobieranie zdjęć do porównania"):
        assert phrase in info


def test_fetch_thumbnail_refuses_offline():
    pytest.importorskip("tkinter")
    from niezbednik.core import network
    from niezbednik.modules.deduplikacja.images import fetch_thumbnail
    network.set_offline(True)
    try:
        with pytest.raises(network.OfflineError):
            fetch_thumbnail(["http://example.com/a.jpg"])
    finally:
        network.set_offline(False)


def test_settings_defaults_safe_mode_and_theme(tmp_path):
    from niezbednik.core.settings import Settings
    s = Settings(str(tmp_path / "s.json"))
    assert s.get("safe_mode") is True and s.get("theme") == "light"


# ---------------------------------------------------------- filtr wyników: cena
def test_group_price_state():
    g = e.find_duplicates([off(1, sku="A", price=10.0), off(2, sku="A", price=10.001)], ["sku"])[0]
    assert e.group_price_state(g, 0.05) == e.PRICE_IDENTICAL
    g = e.find_duplicates([off(1, sku="A", price=100.0), off(2, sku="A", price=97.0)], ["sku"])[0]
    assert e.group_price_state(g, 0.05) == e.PRICE_WITHIN
    assert e.group_price_state(g, 0.02) == e.PRICE_OUTSIDE
    assert e.group_price_state(g, None) == e.PRICE_WITHIN
    g = e.find_duplicates([off(1, sku="A", price=None), off(2, sku="A", price=9.0)], ["sku"])[0]
    assert e.group_price_state(g, 0.05) == e.NA
