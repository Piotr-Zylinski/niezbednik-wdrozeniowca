import pytest

from niezbednik.modules.porzadek import engine as p


def src(id, status="Aktywna", **kw):
    return p.SourceOffer(id=str(id), status_raw=status, **kw)


def shop(ext, source="rss:1", other=()):
    return p.ShopProduct(id="x" + ext, external_id=ext, other_ids=tuple(other), source=source)


def test_parse_source_rows_with_key_row():
    rows = [
        ["Instrukcja", None, None],
        ["status_oferty", "id_oferty", "cena_pl"],
        ["Status oferty", "ID oferty", "Cena PL"],
        ["Aktywna", "123", "13.50"],
        ["Zakończona", "456", "7"],
        [None, None, None],
        ["", "tekst z opisem!", ""],
    ]
    offers = p.parse_source_rows(rows, "a.xlsm")
    assert [o.id for o in offers] == ["123", "456"]
    assert offers[0].status == "active" and offers[1].status == "inactive"
    assert offers[0].price == "13.50" and offers[0].file == "a.xlsm"


def test_parse_source_rows_without_id_column():
    with pytest.raises(p.SourceFileError):
        p.parse_source_rows([["a", "b"], [1, 2]])


def test_rows_to_shop():
    rows = [["ID", "ID w sklepie", "Status", "Źródło pochodzenia", "ID aukcji 2"],
            ["1", "A", "Aktywny", "rss:5", "B"], ["", "", "", "", ""]]
    products = p.rows_to_shop(rows)
    assert len(products) == 1 and products[0].other_ids == ("B",) and products[0].source_type == "rss"
    with pytest.raises(p.SourceFileError):
        p.rows_to_shop([["ID", "Nazwa"], ["1", "x"]])


def test_merge_prefers_active():
    merged, repeated = p.merge_sources([[src(1, "Aktywna")], [src(1, "Zakończona"), src(2)]])
    assert repeated == 1 and merged["1"].status == "active" and len(merged) == 2


def test_simple_mode_all_unarchived():
    merged, _ = p.merge_sources([[src(1), src(2, "Zakończona")]])
    plan = p.build_plan(p.MODE_SIMPLE, merged)
    assert p.build_csv(plan) == "externalId;archived\n1;false\n2;false\n"


def test_standard_mode():
    merged, _ = p.merge_sources([[src("A", "Aktywna"), src("B", "Zakończona"), src("Z")]])
    products = [shop("A"), shop("B"), shop("C"), shop("D", source="integrator"), shop("E", other=["Z"])]
    plan = p.build_plan(p.MODE_STANDARD, merged, products)
    text = p.build_csv(plan)
    assert text.splitlines() == ["externalId;archived;status", "A;false;active", "B;false;inactive",
                                 "C;true;inactive", "E;false;active"]
    assert text.endswith("\n")
    assert [x.external_id for x in plan.protected] == ["D"]
    assert plan.matched == 3 and plan.to_archive == 1 and plan.source_only == []
    plan2 = p.build_plan(p.MODE_STANDARD, merged, products, protect_non_rss=False)
    assert "D;true;inactive" in p.build_csv(plan2)


def test_source_only_reported():
    merged, _ = p.merge_sources([[src("A"), src("Q")]])
    plan = p.build_plan(p.MODE_STANDARD, merged, [shop("A")])
    assert [o.id for o in plan.source_only] == ["Q"]
    assert "Q" not in p.build_csv(plan)


def test_advanced_extra_columns_only_for_matched():
    merged, _ = p.merge_sources([[src("A", price="13,5", stock="4", name='Nazwa; "x"')]])
    plan = p.build_plan(p.MODE_ADVANCED, merged, [shop("A"), shop("C")])
    lines = p.build_csv(plan, ["name", "price", "stock"]).splitlines()
    assert lines[0] == "externalId;archived;status;price;stock;name"
    assert lines[1] == 'A;false;active;13.50;4;"Nazwa; ""x"""'
    assert lines[2] == "C;true;inactive;;;"


def test_value_helpers():
    assert p.fmt_price("13") == "13.00" and p.fmt_price("abc") == "" and p.fmt_price("") == ""
    assert p.dispatch_days("natychmiast") == "0"
    assert p.dispatch_days("24 godziny") == "1" and p.dispatch_days("48 godzin") == "2"
    assert p.dispatch_days("3 dni") == "3" and p.dispatch_days("2 tygodnie") == "14"
    assert p.images_json("http://a/1.jpg|http://a/2.jpg") == (
        '[{"url": "http://a/1.jpg", "isVariantImage": false}, {"url": "http://a/2.jpg", "isVariantImage": false}]')
    assert p.ean_value("5901234123457") == "5901234123457" and p.ean_value("0b7c-uuid") == ""
    assert p.strip_id("Cennik główny (id: 123)") == "Cennik główny"
    assert p.extra_value("invoiceType", src(1, invoice="faktura VAT")) == "vatInvoice"


def test_split_and_names():
    assert p.split_count(0) == 1 and p.split_count(20000) == 1 and p.split_count(20001) == 2
    assert p.split_count(100000) == 5
    assert p.part_names("x", 1) == ["x.csv"]
    assert p.part_names("x", 3) == ["x_1z3.csv", "x_2z3.csv", "x_3z3.csv"]


def test_write_csv_parts(tmp_path):
    merged, _ = p.merge_sources([[src(i) for i in range(5)]])
    plan = p.build_plan(p.MODE_SIMPLE, merged)
    paths = [str(tmp_path / f"{i}.csv") for i in range(3)]
    assert p.write_csv_parts(paths, plan, limit=2) == [2, 2, 1]
    texts = [open(x, encoding="utf-8").read() for x in paths]
    assert texts[0] == "externalId;archived\n0;false\n1;false\n"
    assert texts[2] == "externalId;archived\n4;false\n"


def test_row_outcome():
    merged, _ = p.merge_sources([[src("A", "Aktywna", price="5", sku="")]])
    plan = p.build_plan(p.MODE_ADVANCED, merged, [shop("A"), shop("C")])
    match, only = plan.rows
    o = p.row_outcome(match, plan.mode, ["price", "sku"])
    assert o["archived"] == "ok" and o["status"] == "ok" and o["price"] == "ok"
    assert o["sku"] == "diff" and o["name"] == "na"
    o = p.row_outcome(only, plan.mode, ["price"])
    assert o["archived"] == "diff" and o["status"] == "diff" and o["price"] == "diff"
    simple = p.build_plan(p.MODE_SIMPLE, merged)
    assert p.row_outcome(simple.rows[0], simple.mode)["status"] == "na"


def test_changes_and_filters():
    merged, _ = p.merge_sources([[src("A", "Aktywna", price="10"), src("B", "Zakończona", price="7")]])
    a = shop("A"); a.status = "inactive"; a.values = {"price": "10.0"}
    b = shop("B"); b.status = "inactive"; b.archived = True; b.values = {"price": "8"}
    c = shop("C"); c.status = "active"
    d = shop("D"); d.status = "active"; d.archived = True
    plan = p.build_plan(p.MODE_ADVANCED, merged, [a, b, c, d])
    ch = p.compute_changes(plan, ["price"])
    assert ch.before_visible == 2 and ch.after_visible == 2
    assert ch.to_archive == 1 and ch.unarchive == 1 and ch.already_archived == 1
    assert ch.status_change == 3 and ch.to_active == 1 and ch.to_inactive == 2
    assert ch.after_active == 1 and ch.after_inactive == 1
    assert ch.fields == {"price": 1}  # A: 10.00 == 10.0, B: 7.00 != 8
    rows = {r.external_id: r for r in plan.rows}
    assert p.row_outcome(rows["A"], plan.mode, ["price"])["price"] == "na"
    assert p.row_outcome(rows["B"], plan.mode, ["price"])["price"] == "ok"
    sel = lambda *k: [x for x, r in rows.items() if p.row_passes(r, set(k))]
    assert sel("arch_yes") == ["C", "D"] and sel("arch_no") == ["A", "B"]
    assert sel("arch_no", "inactive") == ["B"] and sel("chg:price") == ["B"]
    assert sel("arch_yes", "arch_no") == ["A", "B", "C", "D"]


def test_shop_values_read():
    rows = [["ID", "ID w sklepie", "Cena", "Stan magazynowy", "Źródło pochodzenia"], ["1", "A", "12.5", "3", "rss:1"]]
    assert p.rows_to_shop(rows)[0].values == {"price": "12.5", "stock": "3"}

def test_product_code_column_by_key_prefix():
    rows = [["id_oferty", "id_produktu_(ean/upc/isbn/issn/inny_kod)"], ["ID oferty", "Kod produktu"], ["1", "5901234123457"]]
    offers = p.parse_source_rows(rows)
    assert offers[0].product_code == "5901234123457"
