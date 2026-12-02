"""Lekki odczyt plików .xlsx/.xlsm w przeglądarce (tylko biblioteka standardowa Pythona).

Udostępnia ten sam interfejs, którego używa program (CalamineWorkbook), więc silnik
deduplikacji i porządku działa bez zmian. Plik jest czytany wyłącznie w pamięci przeglądarki.
"""
from __future__ import annotations

import posixpath
import re
import zipfile
from xml.etree.ElementTree import iterparse

_NS_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_NS_REL = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
_NS_PKG = "{http://schemas.openxmlformats.org/package/2006/relationships}"
_COL = re.compile(r"[A-Z]+")


def _col_index(ref: str) -> int:
    letters = _COL.match(ref).group(0)
    n = 0
    for ch in letters:
        n = n * 26 + (ord(ch) - 64)
    return n - 1


class _Sheet:
    def __init__(self, book: "CalamineWorkbook", path: str):
        self._book = book
        self._path = path

    def to_python(self, skip_empty_area: bool = False) -> list[list]:
        return self._book._read_sheet(self._path)


class CalamineWorkbook:
    def __init__(self, zf: zipfile.ZipFile):
        self._zf = zf
        self._strings: list[str] | None = None
        names = set(zf.namelist())
        rels = {}
        if "xl/_rels/workbook.xml.rels" in names:
            for _ev, el in iterparse(zf.open("xl/_rels/workbook.xml.rels")):
                if el.tag == _NS_PKG + "Relationship":
                    target = el.get("Target", "")
                    if target.startswith("/"):
                        target = target[1:]
                    else:
                        target = posixpath.normpath(posixpath.join("xl", target))
                    rels[el.get("Id")] = target
        self.sheet_names: list[str] = []
        self._paths: list[str] = []
        for _ev, el in iterparse(zf.open("xl/workbook.xml")):
            if el.tag == _NS_MAIN + "sheet":
                rid = el.get(_NS_REL + "id")
                path = rels.get(rid) or f"xl/worksheets/sheet{len(self._paths) + 1}.xml"
                if path in names:
                    self.sheet_names.append(el.get("name", ""))
                    self._paths.append(path)

    @classmethod
    def from_path(cls, path: str) -> "CalamineWorkbook":
        try:
            zf = zipfile.ZipFile(path)
        except zipfile.BadZipFile as exc:
            raise ValueError("To nie jest plik .xlsx (stary format .xls nie jest obsługiwany - "
                             "zapisz plik w Excelu jako .xlsx).") from exc
        return cls(zf)

    def get_sheet_by_index(self, index: int) -> _Sheet:
        return _Sheet(self, self._paths[index])

    def get_sheet_by_name(self, name: str) -> _Sheet:
        return _Sheet(self, self._paths[self.sheet_names.index(name)])

    def _shared(self) -> list[str]:
        if self._strings is None:
            out: list[str] = []
            if "xl/sharedStrings.xml" in self._zf.namelist():
                si, t = _NS_MAIN + "si", _NS_MAIN + "t"
                rph = _NS_MAIN + "rPh"
                for _ev, el in iterparse(self._zf.open("xl/sharedStrings.xml")):
                    if el.tag == si:
                        parts = []
                        for node in el.iter():
                            if node.tag == t:
                                parts.append(node.text or "")
                        # pomijamy fonetyczne podpowiedzi (rPh)
                        for ph in el.findall(rph):
                            for node in ph.iter(t):
                                if node.text and node.text in parts:
                                    parts.remove(node.text)
                        out.append("".join(parts))
                        el.clear()
            self._strings = out
        return self._strings

    def _read_sheet(self, path: str) -> list[list]:
        strings = self._shared()
        rows: list[list] = []
        row_tag, c_tag, v_tag = _NS_MAIN + "row", _NS_MAIN + "c", _NS_MAIN + "v"
        is_tag, t_tag = _NS_MAIN + "is", _NS_MAIN + "t"
        for _ev, el in iterparse(self._zf.open(path)):
            if el.tag != row_tag:
                continue
            r = el.get("r")
            row_no = int(r) - 1 if r else len(rows)
            while len(rows) < row_no:
                rows.append([])
            values: list = []
            for c in el.iter(c_tag):
                ref = c.get("r")
                col = _col_index(ref) if ref else len(values)
                kind = c.get("t", "n")
                value = None
                if kind == "inlineStr":
                    node = c.find(is_tag)
                    value = "".join(x.text or "" for x in node.iter(t_tag)) if node is not None else ""
                else:
                    v = c.find(v_tag)
                    text = v.text if v is not None else None
                    if text is not None:
                        if kind == "s":
                            value = strings[int(text)]
                        elif kind == "b":
                            value = text == "1"
                        elif kind in ("str", "e"):
                            value = text
                        else:
                            try:
                                value = float(text)
                            except ValueError:
                                value = text
                if col >= len(values):
                    values.extend([None] * (col - len(values) + 1))
                values[col] = value
            rows.append(values)
            el.clear()
        width = max((len(r) for r in rows), default=0)
        for r in rows:
            if len(r) < width:
                r.extend([None] * (width - len(r)))
        return rows
