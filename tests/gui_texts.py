"""画面に出ている文字を全部集める（言語を変えたときに日本語が残っていないかを見る）。"""
import re
import tkinter as tk
from tkinter import ttk

from h3studio.scripts.h3s_i18n import LANGUAGES

JP = re.compile(r"[぀-ヿ一-鿿]")
KANA = re.compile(r"[぀-ヿ]")
NATIVE_NAMES = {name for code, name in LANGUAGES}   # 言語メニューの自称名は各言語のまま


def menu_texts(menu):
    out = []
    end = menu.index("end")
    for i in range(0 if end is None else end + 1):
        try:
            label = menu.entrycget(i, "label")
        except tk.TclError:
            continue
        out.append(label)
        try:
            sub = menu.entrycget(i, "menu")
            if sub:
                out += menu_texts(menu.nametowidget(sub))
        except tk.TclError:
            pass
    return out


def widget_texts(w):
    out = []
    for opt in ("text", "label"):
        try:
            v = w.cget(opt)
        except tk.TclError:
            continue
        if v:
            out.append(str(v))
    try:
        var = str(w.cget("textvariable"))
        if var:
            out.append(str(w.getvar(var)))
    except tk.TclError:
        pass
    if isinstance(w, ttk.Combobox):
        out += [str(v) for v in w.cget("values")]
    if isinstance(w, ttk.Treeview):
        out += [w.heading(c, "text") for c in ("#0",) + tuple(w.cget("columns"))]
    if isinstance(w, (tk.Tk, tk.Toplevel)):
        out.append(w.title())
        try:
            menu = w.cget("menu")
            if menu:
                out += menu_texts(w.nametowidget(menu))
        except tk.TclError:
            pass
    for c in w.winfo_children():
        out += widget_texts(c)
    return out


def leftovers(root, code):
    pat = JP if code in ("en", "ko") else KANA
    return [t for t in widget_texts(root) if t not in NATIVE_NAMES and pat.search(t)]
