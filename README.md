> **Language Note / Uwaga językowa:** This document contains the same documentation in two languages: **English** (below) and **Polish** (further down). / Ten dokument zawiera tę samą dokumentację w dwóch językach: **angielskim** (poniżej) oraz **polskim** (niżej).

---

# [ENGLISH VERSION] Niezbędnik wdrożeniowca

A Windows desktop tool (Python, Tkinter) that helps prepare bulk-change files for an online shop from offer exports. It works only on files the user loads from disk and only writes files to disk. The source code is open, so anyone can check exactly what the program does and that it does not send any data.

## What the program does
The menu on the left contains the functions:

| Function | Status | What it does |
|---|---|---|
| Deduplikacja (Deduplication) | ready | Finds duplicate offers in an offer export (by SKU, EAN and/or name, optional price tolerance), picks the target offer, exports a CSV `oldProductId;newProductId;ratings;soldCounters;redirect` plus a `*_backup.csv`, and prepares text reports for the seller. |
| Porządek z ofertami (Offer clean-up) | ready | Compares the seller's offer file with the shop's product export and generates a CSV (`externalId;archived;status;…`) that archives or updates products, with a preview, filters and a summary of the changes. |
| Weryfikacja błędnych ofert, Matchowanie | coming soon | Placeholders only. |
| Ustawienia (Settings) | ready | Output folder, backups, e-mail signature, theme. |

## Data safety and transparency
- **No telemetry, no uploads.** The program never sends any data anywhere. There is no update check, analytics or logging to a server.
- **Safe mode (on by default)** — the shield icon in the top-right corner. It blocks all network connections for the entire program at socket level (`app/niezbednik/core/network.py`), including local addresses.
- **The only network feature** is the optional "Porównaj" (Compare) button in Deduplication, which downloads the main product images of the compared offers from the image URLs in the loaded file (`app/niezbednik/modules/deduplikacja/images.py`). It works only after the user turns safe mode off.
- **E-mail reports** are never sent by the program. "Otwórz szkic maila" only opens a draft (`mailto:`) in the user's default mail client; the user decides whether to send it.
- **Settings** are stored locally in `%APPDATA%\NiezbednikWdrozeniowca\settings.json`. Output files go to the folder chosen by the user.
- **No admin rights, no installation** — the portable version is a folder with `NiezbednikWdrozeniowca.exe` and `_internal\` (Python runtime and libraries packed by PyInstaller).
- Third-party libraries: `python-calamine` (reading .xlsx), `openpyxl`, `Pillow` (images and icons) — see `requirements.txt`.

## Download and verification (release 1.0.0)
The portable build is attached to the [1.0.0 release](../../releases/latest).

| File | SHA-256 |
|---|---|
| `NiezbednikWdrozeniowca_1.0.0_przenosna.zip` | `1785e7e2108132db84a6b1ed34953861fa85069a27b086abc128cde969971d73` |
| `NiezbednikWdrozeniowca.exe` (inside the ZIP) | `7c3bf55a12c1fc9d4356c2ac7ba2954b2595f72bc39ccd41daa6d6e1ac719378` |

Check in PowerShell: `Get-FileHash .\NiezbednikWdrozeniowca_1.0.0_przenosna.zip -Algorithm SHA256`

How to run: extract the whole ZIP ("Extract all..."), run `NiezbednikWdrozeniowca.exe`. The executable is not code-signed, so Windows SmartScreen may show "Windows protected your PC" — click "More info" → "Run anyway".

## How to build from source
1. Install Python 3.11 or newer (python.org, tick "Add python.exe to PATH").
2. Run `build\build_bin.bat`. It creates a `.venv`, installs the dependencies and PyInstaller, runs the automated tests (`pytest`) and builds the program.
3. Result: `bin\NiezbednikWdrozeniowca\NiezbednikWdrozeniowca.exe`.

Other scripts: `build\run_tests.bat` (tests only), `build\run_from_source.bat` (run without building), `build\build_installer.bat` (optional Inno Setup installer). PyInstaller builds are not byte-for-byte reproducible, so a self-built exe will have a different checksum than the release one.

## Repository layout
```
app\main.py                    program entry point
app\niezbednik\core\           file reading, settings, network guard (safe mode), mail drafts
app\niezbednik\modules\        menu functions, one package each
app\niezbednik\ui\             main window, top bar, theme
tests\                         automated tests (pytest)
build\                         build scripts, Inno Setup script, icon
```

## Changelog
- **1.0.0** — first public release (Deduplication, Offer clean-up, Settings, safe mode, light/dark theme).

## License
MIT — see `LICENSE`.

---

# [POLISH VERSION / WERSJA POLSKA] Niezbędnik wdrożeniowca

Program na Windows (Python, Tkinter), który pomaga przygotować pliki zmian masowych dla sklepu internetowego na podstawie eksportów ofert. Działa wyłącznie na plikach wczytanych z dysku i zapisuje wyłącznie pliki na dysk. Kod źródłowy jest otwarty, więc każdy może sprawdzić, co dokładnie robi program i że nie wysyła żadnych danych.

## Co robi program
Menu po lewej stronie zawiera funkcje:

| Funkcja | Stan | Co robi |
|---|---|---|
| Deduplikacja | gotowa | Wyszukuje zdublowane oferty w eksporcie ofert (po SKU, EAN i/lub nazwie, opcjonalna tolerancja ceny), wybiera ofertę docelową, eksportuje CSV `oldProductId;newProductId;ratings;soldCounters;redirect` oraz `*_backup.csv` i przygotowuje raporty tekstowe dla sprzedawcy. |
| Porządek z ofertami | gotowa | Porównuje plik ofert sprzedawcy z eksportem produktów sklepu i tworzy CSV (`externalId;archived;status;…`) archiwizujący lub aktualizujący produkty, z podglądem, filtrami i podsumowaniem zmian. |
| Weryfikacja błędnych ofert, Matchowanie | wkrótce | Na razie tylko pozycje w menu. |
| Ustawienia | gotowa | Folder zapisu, kopie zapasowe, podpis maila, motyw. |

## Bezpieczeństwo danych i przejrzystość
- **Brak telemetrii i wysyłania danych.** Program nigdzie nie wysyła żadnych danych. Nie sprawdza aktualizacji, nie zbiera statystyk, nie loguje niczego na serwer.
- **Tryb bezpieczny (domyślnie włączony)** — ikona tarczy w prawym górnym rogu. Blokuje wszystkie połączenia sieciowe całego programu na poziomie gniazd sieciowych (`app/niezbednik/core/network.py`), także adresy lokalne.
- **Jedyna funkcja sieciowa** to opcjonalny przycisk „Porównaj” w Deduplikacji, który pobiera główne zdjęcia porównywanych ofert z adresów zapisanych we wczytanym pliku (`app/niezbednik/modules/deduplikacja/images.py`). Działa tylko po wyłączeniu trybu bezpiecznego przez użytkownika.
- **Raporty mailowe** nigdy nie są wysyłane przez program. „Otwórz szkic maila” otwiera jedynie szkic (`mailto:`) w domyślnym programie pocztowym; o wysłaniu decyduje użytkownik.
- **Ustawienia** zapisują się lokalnie w `%APPDATA%\NiezbednikWdrozeniowca\settings.json`. Pliki wynikowe trafiają do folderu wybranego przez użytkownika.
- **Bez uprawnień administratora i bez instalacji** — wersja przenośna to folder z `NiezbednikWdrozeniowca.exe` i `_internal\` (środowisko Pythona i biblioteki spakowane przez PyInstaller).
- Biblioteki zewnętrzne: `python-calamine` (odczyt .xlsx), `openpyxl`, `Pillow` (obrazy i ikony) — zob. `requirements.txt`.

## Pobranie i weryfikacja (wydanie 1.0.0)
Wersja przenośna jest załączona do [wydania 1.0.0](../../releases/latest).

| Plik | SHA-256 |
|---|---|
| `NiezbednikWdrozeniowca_1.0.0_przenosna.zip` | `1785e7e2108132db84a6b1ed34953861fa85069a27b086abc128cde969971d73` |
| `NiezbednikWdrozeniowca.exe` (w ZIP-ie) | `7c3bf55a12c1fc9d4356c2ac7ba2954b2595f72bc39ccd41daa6d6e1ac719378` |

Sprawdzenie w PowerShell: `Get-FileHash .\NiezbednikWdrozeniowca_1.0.0_przenosna.zip -Algorithm SHA256`

Uruchomienie: rozpakuj cały ZIP („Wyodrębnij wszystkie...”) i uruchom `NiezbednikWdrozeniowca.exe`. Plik nie ma podpisu cyfrowego, więc Windows SmartScreen może pokazać „System Windows ochronił komputer” — kliknij „Więcej informacji” → „Uruchom mimo to”.

## Jak zbudować program z kodu
1. Zainstaluj Python 3.11 lub nowszy (python.org, zaznacz „Add python.exe to PATH”).
2. Uruchom `build\build_bin.bat`. Skrypt tworzy środowisko `.venv`, instaluje zależności i PyInstaller, uruchamia testy automatyczne (`pytest`) i buduje program.
3. Wynik: `bin\NiezbednikWdrozeniowca\NiezbednikWdrozeniowca.exe`.

Inne skrypty: `build\run_tests.bat` (same testy), `build\run_from_source.bat` (start bez budowania), `build\build_installer.bat` (opcjonalny instalator Inno Setup). Budowy PyInstallera nie są identyczne bajt w bajt, więc samodzielnie zbudowany plik .exe będzie miał inną sumę kontrolną niż plik z wydania.

## Struktura repozytorium
```
app\main.py                    start programu
app\niezbednik\core\           wczytywanie plików, ustawienia, blokada sieci (tryb bezpieczny), szkice maili
app\niezbednik\modules\        funkcje z menu, każda w osobnym pakiecie
app\niezbednik\ui\             okno główne, górny pasek, motyw
tests\                         testy automatyczne (pytest)
build\                         skrypty budowania, skrypt Inno Setup, ikona
```

## Historia zmian
- **1.0.0** — pierwsze wydanie publiczne (Deduplikacja, Porządek z ofertami, Ustawienia, tryb bezpieczny, motyw jasny/ciemny). 

## Licencja
MIT — zob. plik `LICENSE`.
