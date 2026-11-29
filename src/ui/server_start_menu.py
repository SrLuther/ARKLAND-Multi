"""Additional launch action without changing the normal Start button."""
from __future__ import annotations

import tkinter as tk
from collections.abc import Callable

import customtkinter as ctk


def hidden_start_menu(parent, callback: Callable[[], None], *, height: int = 32):
    menu = tk.Menu(parent, tearoff=False)
    menu.add_command(label="Iniciar com console oculto", command=callback)

    def show() -> None:
        try:
            menu.tk_popup(button.winfo_rootx(), button.winfo_rooty() + button.winfo_height())
        finally:
            menu.grab_release()

    button = ctk.CTkButton(parent, text="▾", width=26, height=height, command=show)
    button.pack(side="left", padx=(0, 6))
    return button
