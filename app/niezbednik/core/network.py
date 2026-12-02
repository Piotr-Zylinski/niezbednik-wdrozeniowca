"""Tryb bezpieczny: twarda blokada połączeń sieciowych w całym programie.

Blokada działa na poziomie gniazd sieciowych (socket), więc obejmuje każdy kod w programie,
a nie tylko wybrane funkcje. Gdy tryb jest włączony, każda próba połączenia kończy się błędem
OfflineError, zanim jakikolwiek bajt opuści komputer.
"""
from __future__ import annotations

import socket
import threading

_lock = threading.Lock()
_offline = False
_installed = False

OFFLINE_MESSAGE = "Tryb bezpieczny jest włączony: program nie łączy się z internetem."


class OfflineError(ConnectionError):
    """Próba połączenia sieciowego w trybie bezpiecznym."""

    def __init__(self, message: str = OFFLINE_MESSAGE):
        super().__init__(message)


def _guard(original):
    # Blokujemy także adresy lokalne (127.0.0.1): lokalny serwer pośredniczący (proxy) mógłby
    # przekazać ruch dalej do internetu.
    def wrapper(*args, **kwargs):
        if _offline:
            raise OfflineError()
        return original(*args, **kwargs)

    wrapper.__wrapped__ = original
    wrapper.__name__ = getattr(original, "__name__", "guarded")
    return wrapper


def _install() -> None:
    global _installed
    if _installed:
        return
    socket.socket.connect = _guard(socket.socket.connect)
    socket.socket.connect_ex = _guard(socket.socket.connect_ex)
    socket.socket.sendto = _guard(socket.socket.sendto)
    socket.create_connection = _guard(socket.create_connection)
    socket.getaddrinfo = _guard(socket.getaddrinfo)
    _installed = True


def set_offline(value: bool) -> None:
    """Włącza (True) lub wyłącza (False) tryb bezpieczny."""
    global _offline
    with _lock:
        _install()
        _offline = bool(value)


def is_offline() -> bool:
    return _offline


SAFE_MODE_INFO = (
    "TRYB BEZPIECZNY\n"
    "Odcina program od internetu. Gdy jest włączony, program nie nawiąże żadnego połączenia "
    "sieciowego. Blokada działa w całym programie, nie tylko w wybranych funkcjach.\n"
    "\n"
    "Co przestaje działać w trybie bezpiecznym?\n"
    "Funkcje, które potrzebują internetu, są wtedy wyłączone:\n"
    "• pobieranie zdjęć do porównania (przycisk i kolumna „Porównaj”, „Porównaj zdjęcia w grupie”).\n"
    "Kolumna „Zgodność” nadal porównuje zdjęcia po ich skrótach zapisanych w pliku, bez pobierania. "
    "Pozostałe funkcje działają normalnie.\n"
    "\n"
    "Kiedy program korzysta z internetu?\n"
    "Tylko w jednej sytuacji i tylko przy wyłączonym trybie bezpiecznym: po kliknięciu „Porównaj” "
    "program pobiera główne zdjęcia ofert z jednej grupy, z adresów zapisanych w kolumnie „Zdjęcia” "
    "Twojego pliku. Wysyła przy tym wyłącznie zwykłe zapytanie o obrazek (jak przeglądarka). "
    "Żadne dane z pliku nie są przesyłane. Wszystko inne (wczytywanie pliku, szukanie dubli, "
    "wyszukiwarka, CSV, raporty) działa bez internetu.\n"
    "\n"
    "Czy program coś wysyła?\n"
    "Nie. Program nie ma telemetrii, kont, serwera ani automatycznych aktualizacji. Plik z ofertami, "
    "wyniki, raporty i ustawienia zostają na tym komputerze.\n"
    "\n"
    "Jak działa „Otwórz szkic maila”?\n"
    "Program sam niczego nie wysyła. Przekazuje treść raportu do Twojego programu pocztowego "
    "(np. Outlook), który otwiera nowy, niewysłany szkic. Wiadomość wychodzi dopiero wtedy, gdy "
    "sam klikniesz „Wyślij” w programie pocztowym. Szkic działa także w trybie bezpiecznym.\n"
    "\n"
    "Kliknij ikonę, aby włączyć lub wyłączyć tryb bezpieczny."
)
