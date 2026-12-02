"""Kolory i style interfejsu: motyw jasny i ciemny (przełączany w locie)."""
from tkinter import ttk
import tkinter.font as tkfont

LIGHT = "light"
DARK = "dark"

PALETTES = {
    LIGHT: {
        "SIDEBAR_BG": "#1e293b", "SIDEBAR_FG": "#cbd5e1", "SIDEBAR_ACTIVE": "#334155", "SIDEBAR_MUTED": "#64748b",
        "SIDEBAR_ACCENT": "#38bdf8",
        "CONTENT_BG": "#f1f5f9", "CARD_BG": "#ffffff", "TEXT": "#0f172a", "MUTED": "#64748b",
        "ACCENT": "#2563eb", "WARNING": "#c2410c", "GROUP_BG": "#e2e8f0", "TARGET_FG": "#15803d",
        "FOUND_BG": "#fef08a", "FOUND_FG": "#0f172a", "FIELD_BG": "#ffffff", "BORDER": "#cbd5e1",
        "BUTTON_BG": "#e2e8f0", "BUTTON_ACTIVE": "#cbd5e1", "SELECT_BG": "#2563eb", "SELECT_FG": "#ffffff",
        "BAD": "#b91c1c", "GOOD": "#15803d", "PHOTO_BG": "#f8fafc", "BADGE_TEXT": (51, 65, 85, 255),
        "TIP_BG": "#0f172a", "TIP_FG": "#f8fafc",
    },
    DARK: {
        "SIDEBAR_BG": "#0b1220", "SIDEBAR_FG": "#cbd5e1", "SIDEBAR_ACTIVE": "#1e293b", "SIDEBAR_MUTED": "#64748b",
        "SIDEBAR_ACCENT": "#38bdf8",
        "CONTENT_BG": "#0f172a", "CARD_BG": "#1e293b", "TEXT": "#e2e8f0", "MUTED": "#94a3b8",
        "ACCENT": "#60a5fa", "WARNING": "#fb923c", "GROUP_BG": "#334155", "TARGET_FG": "#4ade80",
        "FOUND_BG": "#854d0e", "FOUND_FG": "#fef9c3", "FIELD_BG": "#0f172a", "BORDER": "#475569",
        "BUTTON_BG": "#334155", "BUTTON_ACTIVE": "#475569", "SELECT_BG": "#2563eb", "SELECT_FG": "#ffffff",
        "BAD": "#f87171", "GOOD": "#4ade80", "PHOTO_BG": "#0f172a", "BADGE_TEXT": (226, 232, 240, 255),
        "TIP_BG": "#f8fafc", "TIP_FG": "#0f172a",
    },
}

MODE = LIGHT
FAMILY = "Segoe UI"
_listeners = []

# Wartości bieżącego motywu dostępne jako stałe modułu (theme.CARD_BG itd.)
SIDEBAR_BG = SIDEBAR_FG = SIDEBAR_ACTIVE = SIDEBAR_MUTED = SIDEBAR_ACCENT = ""
CONTENT_BG = CARD_BG = TEXT = MUTED = ACCENT = WARNING = GROUP_BG = TARGET_FG = ""
FOUND_BG = FOUND_FG = FIELD_BG = BORDER = BUTTON_BG = BUTTON_ACTIVE = SELECT_BG = SELECT_FG = ""
BAD = GOOD = PHOTO_BG = TIP_BG = TIP_FG = ""
BADGE_TEXT = (0, 0, 0, 255)
globals().update(PALETTES[LIGHT])


def color(name: str):
    return PALETTES[MODE][name]


def add_listener(callback) -> None:
    """Funkcja wywoływana po zmianie motywu (np. odświeżenie kolorów zwykłych widżetów tk)."""
    _listeners.append(callback)


def remove_listener(callback) -> None:
    if callback in _listeners:
        _listeners.remove(callback)


def set_mode(root, mode: str) -> None:
    apply(root, mode)
    for callback in list(_listeners):
        try:
            callback()
        except Exception:
            pass


def apply(root, mode: str = None) -> None:
    global MODE, FAMILY
    if mode in PALETTES:
        MODE = mode
    p = PALETTES[MODE]
    globals().update(p)

    default = tkfont.nametofont("TkDefaultFont")
    FAMILY = "Segoe UI" if "Segoe UI" in tkfont.families(root) else default.actual("family")
    family = FAMILY
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont"):
        tkfont.nametofont(name).configure(family=family, size=10)

    style = ttk.Style(root)
    names = style.theme_names()
    if MODE == LIGHT and "vista" in names:
        style.theme_use("vista")  # natywny wygląd Windows
    elif "clam" in names:
        style.theme_use("clam")  # pełna kontrola kolorów (motyw ciemny)

    bg, card, text, muted, field = p["CONTENT_BG"], p["CARD_BG"], p["TEXT"], p["MUTED"], p["FIELD_BG"]
    style.configure(".", background=card, foreground=text, fieldbackground=field,
                    bordercolor=p["BORDER"], lightcolor=card, darkcolor=card, troughcolor=bg,
                    selectbackground=p["SELECT_BG"], selectforeground=p["SELECT_FG"], insertcolor=text)
    style.configure("Content.TFrame", background=bg)
    style.configure("Card.TFrame", background=card)
    style.configure("TFrame", background=card)
    style.configure("Card.TLabelframe", background=card, bordercolor=p["BORDER"])
    style.configure("Card.TLabelframe.Label", background=card, foreground=text, font=(family, 10, "bold"))
    style.configure("TLabel", background=card, foreground=text)
    style.configure("Card.TLabel", background=card, foreground=text)
    style.configure("Muted.TLabel", background=card, foreground=muted)
    style.configure("Warn.TLabel", background=card, foreground=p["WARNING"], font=(family, 9, "bold"))
    style.configure("Testing.TLabel", background=card, foreground=p["WARNING"], font=(family, 8))
    style.configure("Title.TLabel", background=bg, foreground=text, font=(family, 16, "bold"))
    style.configure("Subtitle.TLabel", background=bg, foreground=muted)
    style.configure("Status.TLabel", background=bg, foreground=muted)
    style.configure("Head.TLabel", background=card, foreground=text, font=(family, 9, "bold"))
    style.configure("Effect.TLabel", background=card, foreground=p["ACCENT"], font=(family, 10, "bold"))
    for name in ("TCheckbutton", "Card.TCheckbutton", "TRadiobutton", "Card.TRadiobutton"):
        style.configure(name, background=card, foreground=text, indicatorbackground=field,
                        indicatorforeground=text)
        style.map(name, background=[("active", card)], foreground=[("disabled", muted)])
    style.configure("Warn.TRadiobutton", background=card, foreground=p["WARNING"], indicatorbackground=field)
    style.map("Warn.TRadiobutton", background=[("active", card)])
    style.configure("Accent.TButton", font=(family, 10, "bold"))
    style.configure("Treeview", rowheight=24, background=field, fieldbackground=field, foreground=text)
    style.map("Treeview", background=[("selected", p["SELECT_BG"])], foreground=[("selected", p["SELECT_FG"])])
    style.configure("Treeview.Heading", font=(family, 9, "bold"))

    if MODE == DARK:
        btn = p["BUTTON_BG"]
        for name in ("TButton", "Accent.TButton", "TMenubutton"):
            style.configure(name, background=btn, foreground=text, bordercolor=p["BORDER"], focuscolor=btn)
            style.map(name, background=[("disabled", card), ("pressed", p["BUTTON_ACTIVE"]),
                                        ("active", p["BUTTON_ACTIVE"])],
                      foreground=[("disabled", muted)])
        style.configure("Accent.TButton", background="#1d4ed8", foreground="#ffffff")
        style.map("Accent.TButton", background=[("disabled", card), ("active", "#2563eb"), ("pressed", "#1e40af")],
                  foreground=[("disabled", muted)])
        style.configure("Treeview.Heading", background=btn, foreground=text, bordercolor=p["BORDER"])
        style.map("Treeview.Heading", background=[("active", p["BUTTON_ACTIVE"])])
        for name in ("TEntry", "TCombobox"):
            style.configure(name, fieldbackground=field, foreground=text, background=btn, arrowcolor=text,
                            bordercolor=p["BORDER"], insertcolor=text)
            style.map(name, fieldbackground=[("readonly", field), ("disabled", card)],
                      foreground=[("disabled", muted)], selectbackground=[("readonly", field)],
                      selectforeground=[("readonly", text)])
        for name in ("TScrollbar", "Horizontal.TScrollbar", "Vertical.TScrollbar"):
            style.configure(name, background=btn, troughcolor=bg, arrowcolor=text, bordercolor=bg,
                            lightcolor=btn, darkcolor=btn)
            style.map(name, background=[("active", p["BUTTON_ACTIVE"])])
        style.configure("TProgressbar", background=p["ACCENT"], troughcolor=bg)
        style.configure("TLabelframe", background=card, bordercolor=p["BORDER"])
        style.configure("TLabelframe.Label", background=card, foreground=text)

    # zwykłe widżety tk (pola tekstowe, menu, listy) tworzone po zmianie motywu
    root.option_add("*Text.background", field)
    root.option_add("*Text.foreground", text)
    root.option_add("*Text.insertBackground", text)
    root.option_add("*Text.selectBackground", p["SELECT_BG"])
    root.option_add("*Menu.background", card)
    root.option_add("*Menu.foreground", text)
    root.option_add("*Menu.activeBackground", p["SELECT_BG"])
    root.option_add("*Menu.activeForeground", p["SELECT_FG"])
    root.option_add("*TCombobox*Listbox.background", field)
    root.option_add("*TCombobox*Listbox.foreground", text)
    try:
        root.configure(bg=bg)
    except Exception:
        pass


def style_text(widget) -> None:
    """Kolory pola tekstowego tk.Text w bieżącym motywie."""
    p = PALETTES[MODE]
    widget.configure(bg=p["FIELD_BG"], fg=p["TEXT"], insertbackground=p["TEXT"],
                     selectbackground=p["SELECT_BG"], selectforeground=p["SELECT_FG"])
