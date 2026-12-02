"""Shared Tk theme for the desktop windows."""

import tkinter as tk
from tkinter import ttk
from tkinter.font import nametofont


_WINDOW = "#10151d"
_PANEL = "#1a2230"
CANVAS = "#080c12"
_TEXT = "#edf1f7"
MUTED = "#a8b6c9"
_ACCENT = "#8be2bd"
_BORDER = "#36455b"


def apply_theme(root: tk.Tk):
    style = ttk.Style(root)
    style.theme_use("clam")
    family = nametofont("TkDefaultFont", root=root).actual("family")
    style.configure("TFrame", background=_WINDOW)
    style.configure("Panel.TFrame", background=_PANEL)
    style.configure("TLabel", background=_WINDOW, foreground=_TEXT, font=(family, 10))
    style.configure("Heading.TLabel", font=(family, 20, "bold"))
    style.configure("Panel.TLabel", background=_PANEL, foreground=_TEXT)
    style.configure("Detail.TLabel", background=_PANEL, foreground=MUTED)
    style.configure("Muted.TLabel", foreground=MUTED)
    style.configure("TButton", background="#29364a", foreground=_TEXT, padding=(12, 7),
                    bordercolor=_BORDER, lightcolor=_BORDER, darkcolor=_BORDER,
                    focuscolor=_ACCENT)
    style.map("TButton", background=[("active", "#374964"), ("disabled", _PANEL)],
              foreground=[("disabled", MUTED)])
    style.configure("Primary.TButton", background=_ACCENT, foreground=CANVAS)
    style.map("Primary.TButton", background=[("active", "#a4f5d1"), ("disabled", _PANEL)],
              foreground=[("disabled", MUTED)])
    for name in ("TCombobox", "TSpinbox"):
        style.configure(name, fieldbackground=CANVAS, background="#29364a", foreground=_TEXT,
                        bordercolor=_BORDER, lightcolor=_BORDER, darkcolor=_BORDER,
                        arrowcolor=_TEXT, insertcolor=_TEXT, padding=4)
        style.map(name, fieldbackground=[("readonly", CANVAS)],
                  foreground=[("readonly", _TEXT)])
    style.configure("Panel.TCheckbutton", background=_PANEL, foreground=_TEXT,
                    indicatorbackground=CANVAS, indicatorforeground=_TEXT)
    style.map("Panel.TCheckbutton", background=[("active", _PANEL)],
              indicatorbackground=[("selected", _ACCENT)])
    style.configure("TSeparator", background=_BORDER)
    style.configure("Horizontal.TScale", troughcolor=CANVAS, background="#425770",
                    bordercolor=_BORDER, lightcolor=_BORDER, darkcolor=_BORDER, gripcount=0)
    style.configure("Horizontal.TProgressbar", troughcolor=CANVAS, background=_ACCENT)
    root.option_add("*TCombobox*Listbox.background", _PANEL)
    root.option_add("*TCombobox*Listbox.foreground", _TEXT)
