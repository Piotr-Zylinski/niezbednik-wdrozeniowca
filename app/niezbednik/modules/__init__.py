"""Rejestr funkcji widocznych w menu po lewej.

Nowa funkcja = nowy pakiet w niezbednik/modules/ z klasą widoku (ttk.Frame)
oraz wpis w MODULES poniżej. Zasady dla każdej funkcji: przycisk „Resetuj” (dostaje go automatycznie
z paska w prawym górnym rogu, resettable=True) oraz kopiowanie ID do schowka po kliknięciu.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Callable


@dataclass
class ModuleInfo:
    key: str
    title: str
    icon: str
    factory: Callable | None  # None = funkcja w przygotowaniu
    description: str = ""
    bottom: bool = False  # przycisk na dole menu (np. Ustawienia)
    resettable: bool = True  # przycisk „Resetuj” w prawym górnym rogu (każda funkcja pracująca na plikach)


def _dedup_factory(parent, app):
    from niezbednik.modules.deduplikacja.view import DeduplicationView

    return DeduplicationView(parent, app)


def _order_factory(parent, app):
    from niezbednik.modules.porzadek.view import OrderView

    return OrderView(parent, app)


def _settings_factory(parent, app):
    from niezbednik.modules.ustawienia import SettingsView

    return SettingsView(parent, app)


MODULES: list[ModuleInfo] = [
    ModuleInfo("deduplikacja", "Deduplikacja", "⧉", _dedup_factory, "Wyszukiwanie zdublowanych ofert"),
    ModuleInfo("porzadek", "Porządek z ofertami", "☰", _order_factory, "Archiwizacja i status ofert"),
    ModuleInfo("weryfikacja", "Weryfikacja błędnych ofert", "⚠", None, "W przygotowaniu"),
    ModuleInfo("matchowanie", "Matchowanie", "⇄", None, "W przygotowaniu"),
    ModuleInfo("ustawienia", "Ustawienia", "⚙", _settings_factory, "Ustawienia programu", bottom=True,
               resettable=False),
]
