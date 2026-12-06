"""言語に合った Windows のフォントを、Tk の標準フォントに付ける。"""
import tkinter as tk
import tkinter.font as tkfont

from h3studio.scripts.h3s_i18n import FONT_FAMILIES, current_language

NAMED = ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkCaptionFont",
         "TkSmallCaptionFont", "TkIconFont", "TkTooltipFont")


_cache = {}


def family(root=None):
    """今の言語のフォント名。この PC に無ければ ""（Tk の既定のまま）。言語ごとに覚える。"""
    code = current_language()
    if code in _cache:
        return _cache[code]
    fam = FONT_FAMILIES.get(code, "")
    try:
        fam = fam if fam and fam in tkfont.families(root) else ""
    except (tk.TclError, RuntimeError):
        return ""                                          # 調べられなかったときは覚えない
    _cache[code] = fam
    return fam


def apply_fonts(root):
    fam = family(root)
    if fam:
        for name in NAMED:
            try:
                tkfont.nametofont(name, root=root).configure(family=fam)
            except tk.TclError:
                pass
    return fam


def ui_font(size, bold=False):
    fam = family()
    return (fam, size, "bold") if bold else (fam, size)
