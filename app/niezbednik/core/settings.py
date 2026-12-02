"""Ustawienia programu zapisywane w profilu użytkownika (JSON)."""
from __future__ import annotations

import json
import os

DEFAULTS = {
    "output_dir": "",  # puste = folder "wyniki" obok pliku wejściowego
    "always_ask": True,  # zawsze pytaj, gdzie zapisać plik
    "hidden_columns": [],  # kolumny ukryte w tabeli wyników
    "dedup_filters": {},  # zapamiętane domyślne filtry deduplikacji
    "backup": True,  # zapisuj plik kopii (backup) razem z CSV
    "report_signature": "Pozdrawiam",  # podpis w raporcie dla sprzedawcy
    "last_seller_email": "",
    "safe_mode": True,  # tryb bezpieczny: program odcięty od internetu (domyślnie włączony)
    "theme": "light",  # motyw: light / dark
}


def settings_path() -> str:
    base = os.environ.get("APPDATA") or os.path.join(os.path.expanduser("~"), ".config")
    return os.path.join(base, "NiezbednikWdrozeniowca", "settings.json")


class Settings:
    def __init__(self, path: str | None = None):
        self.path = path or settings_path()
        self.data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, encoding="utf-8") as handle:
                stored = json.load(handle)
            if isinstance(stored, dict):
                self.data.update({k: v for k, v in stored.items() if k in DEFAULTS})
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, ensure_ascii=False, indent=2)
        except OSError:
            pass

    def get(self, key):
        return self.data.get(key, DEFAULTS.get(key))

    def set(self, key, value) -> None:
        self.data[key] = value
        self.save()

    def output_dir_for(self, input_path: str | None) -> str:
        """Folder zapisu: z ustawień, a gdy pusty - 'wyniki' obok pliku wejściowego."""
        configured = self.get("output_dir")
        if configured:
            return configured
        base = os.path.dirname(input_path) if input_path else os.path.expanduser("~")
        return os.path.join(base, "wyniki")
