"""Główne okno: menu funkcji po lewej, zawartość wybranej funkcji po prawej."""
from __future__ import annotations

import os
import tkinter as tk
from tkinter import messagebox, ttk

from niezbednik import APP_NAME, __version__
from niezbednik.core.settings import Settings
from niezbednik.modules import MODULES, ModuleInfo
from niezbednik.core import network
from niezbednik.ui import theme
from niezbednik.ui.topbar import TopBar


class Sidebar(tk.Frame):
    def __init__(self, parent, on_select):
        super().__init__(parent, bg=theme.SIDEBAR_BG, width=262)
        self.pack_propagate(False)
        self.static: list = []  # (widget, rola) do przekolorowania po zmianie motywu
        self.on_select = on_select
        self.buttons: dict[str, tk.Label] = {}
        self.active_key: str | None = None

        title = tk.Label(
            self, text="Niezbędnik\nwdrożeniowca", bg=theme.SIDEBAR_BG, fg="white",
            font=("Segoe UI", 14, "bold"), justify="left", anchor="w",
        )
        title.pack(fill="x", padx=18, pady=(20, 22))
        head = tk.Label(
            self, text="FUNKCJE", bg=theme.SIDEBAR_BG, fg=theme.SIDEBAR_MUTED,
            font=("Segoe UI", 8, "bold"), anchor="w",
        )
        head.pack(fill="x", padx=18, pady=(0, 6))
        self.static += [(title, "title"), (head, "muted")]

        for module in MODULES:
            if not module.bottom:
                self._add_button(module)

        version = tk.Label(
            self, text=f"wersja {__version__}", bg=theme.SIDEBAR_BG, fg=theme.SIDEBAR_MUTED,
            font=("Segoe UI", 8), anchor="w",
        )
        version.pack(side="bottom", fill="x", padx=18, pady=(4, 12))
        self.static.append((version, "muted"))
        for module in MODULES:
            if module.bottom:
                self._add_button(module, side="bottom")
        line = tk.Frame(self, bg=theme.SIDEBAR_ACTIVE, height=1)
        line.pack(side="bottom", fill="x", padx=16, pady=(0, 6))
        self.static.append((line, "line"))

    def _add_button(self, module: ModuleInfo, side: str = "top") -> None:
        enabled = module.factory is not None
        text = f"  {module.icon}   {module.title}"
        if not enabled:
            text += "\n          (dostępne wkrótce)"
        label = tk.Label(
            self, text=text, anchor="w", bg=theme.SIDEBAR_BG,
            fg=theme.SIDEBAR_FG if enabled else theme.SIDEBAR_MUTED,
            font=("Segoe UI", 10), padx=12, pady=10, justify="left", cursor="hand2" if enabled else "arrow",
        )
        label.pack(side=side, fill="x", padx=8, pady=1)
        self.buttons[module.key] = label
        if enabled:
            label.bind("<Button-1>", lambda _e, k=module.key: self.on_select(k))
            label.bind("<Enter>", lambda _e, k=module.key: self._hover(k, True))
            label.bind("<Leave>", lambda _e, k=module.key: self._hover(k, False))

    def _hover(self, key: str, inside: bool) -> None:
        if key != self.active_key:
            self.buttons[key].configure(bg=theme.SIDEBAR_ACTIVE if inside else theme.SIDEBAR_BG)

    def recolor(self) -> None:
        self.configure(bg=theme.SIDEBAR_BG)
        for widget, role in self.static:
            if role == "line":
                widget.configure(bg=theme.SIDEBAR_ACTIVE)
            else:
                widget.configure(bg=theme.SIDEBAR_BG, fg="white" if role == "title" else theme.SIDEBAR_MUTED)
        for k, button in self.buttons.items():
            enabled = MODULES_BY_KEY[k].factory is not None
            button.configure(bg=theme.SIDEBAR_BG, fg=theme.SIDEBAR_FG if enabled else theme.SIDEBAR_MUTED)
        if self.active_key:
            self.set_active(self.active_key)

    def set_active(self, key: str) -> None:
        self.active_key = key
        for k, button in self.buttons.items():
            if k == key:
                button.configure(bg=theme.SIDEBAR_ACTIVE, fg="white")
            elif MODULES_BY_KEY[k].factory is not None:
                button.configure(bg=theme.SIDEBAR_BG, fg=theme.SIDEBAR_FG)


MODULES_BY_KEY = {m.key: m for m in MODULES}


class MainWindow:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title(APP_NAME)
        root.geometry("1360x820")
        root.minsize(1100, 640)
        try:
            root.state("zoomed")  # Windows: start na pełnym ekranie
        except tk.TclError:
            pass
        self.settings = Settings()
        network.set_offline(bool(self.settings.get("safe_mode")))
        theme.apply(root, self.settings.get("theme"))
        icon = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "icon.ico")
        try:
            root.iconbitmap(icon)
        except tk.TclError:
            pass

        self.sidebar = Sidebar(root, self.show)
        self.sidebar.pack(side="left", fill="y")
        self.content = ttk.Frame(root, style="Content.TFrame")
        self.content.pack(side="left", fill="both", expand=True)

        self.views: dict[str, tk.Widget] = {}
        self.current: str | None = None
        self.topbar = TopBar(self.content, self)
        first = next(m.key for m in MODULES if m.factory is not None)
        self.show(first)
        theme.add_listener(self._theme_changed)

    # ------------------------------------------------------- tryb bezpieczny i motyw
    def toggle_safe_mode(self) -> None:
        value = not network.is_offline()
        network.set_offline(value)
        self.settings.set("safe_mode", value)
        self.topbar.refresh()
        for view in self.views.values():
            if hasattr(view, "on_safe_mode"):
                view.on_safe_mode(value)

    def toggle_theme(self) -> None:
        mode = theme.LIGHT if theme.MODE == theme.DARK else theme.DARK
        self.settings.set("theme", mode)
        theme.set_mode(self.root, mode)

    def _theme_changed(self) -> None:
        self.sidebar.recolor()
        self.topbar.refresh()

    def reset_view(self, key: str | None = None) -> None:
        """Czyści funkcję (wczytane pliki, wyniki), żeby była gotowa do kolejnej operacji."""
        key = key or self.current
        if not key or key not in self.views or not MODULES_BY_KEY[key].resettable:
            return
        title = MODULES_BY_KEY[key].title
        if not messagebox.askyesno(
                "Resetuj", f"Wyczyścić funkcję „{title}”?\n\nWczytane pliki, wyniki i zaznaczenia zostaną usunięte "
                           "z programu (zapisane pliki CSV i raporty zostają na dysku). Zapamiętane ustawienia "
                           "filtrów pozostaną bez zmian."):
            return
        view = self.views.pop(key)
        for name in ("_theme_changed",):
            callback = getattr(view, name, None)
            if callback is not None:
                theme.remove_listener(callback)
        view.destroy()
        if self.current == key:
            self.current = None
        self.show(key)

    def show(self, key: str) -> None:
        module = MODULES_BY_KEY[key]
        if module.factory is None:
            return
        if self.current and self.current in self.views:
            self.views[self.current].pack_forget()
        if key not in self.views:
            self.views[key] = module.factory(self.content, self)
        self.views[key].pack(fill="both", expand=True)
        self.topbar.place(relx=1.0, x=-22, y=14, anchor="ne")
        self.topbar.lift()
        self.current = key
        self.sidebar.set_active(key)
        self.topbar.set_reset_visible(module.resettable)


def run() -> None:
    try:  # ostre czcionki na ekranach z skalowaniem (Windows)
        import ctypes

        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass
    root = tk.Tk()
    MainWindow(root)
    root.mainloop()
