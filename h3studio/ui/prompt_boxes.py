"""プロンプトの枠（枠1つ＝プロンプト1つ）。"""
import tkinter as tk
from tkinter import ttk

from h3studio.scripts.h3s_i18n import _
from h3studio.ui.fonts import ui_font
from h3studio.util import PROMPT_NUMBERING


class PromptBoxes:
    """プロンプトを1つずつの枠で入力する欄。

    枠1つ＝プロンプト1つ。枠の中で改行しても、保存するときは空白でつないで1行にする
    （prompts.txt は今までどおり1行1プロンプトなので、生成処理側は変えなくてよい）。
    """

    def __init__(self, parent, on_change):
        self.on_change = on_change
        self.rows = []              # [(行の枠, 番号ラベル, 入力欄)]
        self.snapshot = None        # 「元に戻す」用（クリア・削除・置き換えの直前の中身）
        self.undo_btn = None
        outer = ttk.Frame(parent)
        outer.pack(fill="both", expand=True, padx=8, pady=6)
        self.canvas = tk.Canvas(outer, highlightthickness=0, height=150)
        sb = ttk.Scrollbar(outer, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.inner = ttk.Frame(self.canvas)
        self.win_id = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
            self.win_id, width=e.width))
        for w in (self.canvas, self.inner):
            w.bind("<MouseWheel>", self.wheel)
        self.add_box(focus=False)

    # ----- スクロール -----
    def wheel(self, e):
        self.canvas.yview_scroll(-1 if e.delta > 0 else 1, "units")
        return "break"

    def text_wheel(self, e, t):
        """枠の中身が収まっていれば、欄全体をスクロールする。"""
        if t.yview() == (0.0, 1.0):
            return self.wheel(e)
        return None

    def see_end(self):
        self.canvas.update_idletasks()
        self.canvas.yview_moveto(1.0)

    # ----- 枠の追加・削除・並べ替え -----
    def add_box(self, text="", focus=True):
        row = ttk.Frame(self.inner)
        num = ttk.Label(row, width=3, anchor="e")
        num.pack(side="left", anchor="n", padx=(0, 4), pady=3)
        btns = ttk.Frame(row)
        btns.pack(side="right", anchor="n", padx=(4, 0))
        mid = ttk.Frame(row)
        mid.pack(side="left", fill="x", expand=True)
        t = tk.Text(mid, height=4, wrap="word", undo=True, autoseparators=True, maxundo=-1,
                    font=ui_font(10))
        t.pack(fill="x")
        ttk.Button(btns, text="↑", width=3,
                   command=lambda: self.move(row, -1)).grid(row=0, column=0)
        ttk.Button(btns, text="↓", width=3,
                   command=lambda: self.move(row, 1)).grid(row=0, column=1)
        ttk.Button(btns, text=_("✕ 削除"), width=-7,
                   command=lambda: self.remove(row)).grid(row=1, column=0, columnspan=2,
                                                          sticky="ew")
        if text:
            t.insert("1.0", text)
            t.edit_reset()
        t.bind("<KeyRelease>", lambda e: (self.fit(t), self.on_change()))
        t.bind("<Configure>", lambda e: self.fit(t))     # 幅が決まったら高さを合わせる
        t.bind("<MouseWheel>", lambda e: self.text_wheel(e, t))
        t.bind("<Tab>", lambda e: self.focus_next(t, 1))
        t.bind("<Shift-Tab>", lambda e: self.focus_next(t, -1))
        for w in (row, num, btns, mid):
            w.bind("<MouseWheel>", self.wheel)
        self.rows.append((row, num, t))
        self.repack()
        if focus:
            self.see_end()
            t.focus_set()
        return t

    @staticmethod
    def fit(t):
        """枠の高さを中身の行数に合わせる（3〜10行）。長いプロンプトも全部見えるように。"""
        try:
            n = t.count("1.0", "end", "displaylines")
            n = n[0] if isinstance(n, tuple) else int(n or 0)
        except Exception:
            return
        h = max(3, min(10, n))
        if int(t.cget("height")) != h:
            t.configure(height=h)

    def repack(self):
        for i, (row, num, t) in enumerate(self.rows):
            row.pack_forget()
            num.configure(text=str(i + 1))
        for row, num, t in self.rows:
            row.pack(fill="x", pady=2)
        self.on_change()

    def index_of(self, row):
        for i, r in enumerate(self.rows):
            if r[0] is row:
                return i
        return -1

    def move(self, row, d):
        i = self.index_of(row)
        j = i + d
        if i < 0 or not 0 <= j < len(self.rows):
            return
        self.rows[i], self.rows[j] = self.rows[j], self.rows[i]
        self.repack()

    def remove(self, row):
        i = self.index_of(row)
        if i < 0:
            return
        if self.rows[i][2].get("1.0", "end").strip():
            self.take_snapshot()
        if len(self.rows) == 1:          # 最後の1つは消さずに空にする
            self.rows[0][2].delete("1.0", "end")
            self.on_change()
            return
        gone = self.rows.pop(i)
        gone[0].destroy()
        self.repack()

    def focus_next(self, t, d):
        ts = [r[2] for r in self.rows]
        i = ts.index(t) + d
        if 0 <= i < len(ts):
            ts[i].focus_set()
        return "break"

    # ----- 中身の出し入れ -----
    @staticmethod
    def one_line(text):
        return " ".join(x.strip() for x in text.splitlines() if x.strip())

    def raw(self):
        return [r[2].get("1.0", "end").strip() for r in self.rows]

    def get_list(self):
        """空の枠と # で始まる枠を除いた、プロンプトのリスト（1つ1行）。"""
        out = []
        for x in self.raw():
            x = self.one_line(x)
            if x and not x.startswith("#"):
                out.append(x)
        return out

    def is_empty(self):
        return not any(self.raw())

    def set_list(self, texts):
        for row, num, t in self.rows:
            row.destroy()
        self.rows = []
        for x in texts:
            self.add_box(x, focus=False)
        if not self.rows:
            self.add_box(focus=False)
        self.canvas.yview_moveto(0)

    def append(self, texts):
        """枠を足して入れる。最後の枠が空ならそこから使う。"""
        texts = [x for x in texts if x.strip()]
        if not texts:
            return
        last = self.rows[-1][2] if self.rows else None
        if last is not None and not last.get("1.0", "end").strip():
            last.insert("1.0", texts[0])
            texts = texts[1:]
        for x in texts:
            self.add_box(x, focus=False)
        self.on_change()
        self.see_end()

    def load_text(self, text):
        """prompts.txt の中身（1行1プロンプト）を枠に並べる。番号は枠の番号と重なるので外す。"""
        items = []
        for line in text.splitlines():
            line = PROMPT_NUMBERING.sub("", line.strip())
            if line:
                items.append(line)
        self.set_list(items)

    # ----- 元に戻す -----
    def take_snapshot(self):
        self.snapshot = self.raw()
        if self.undo_btn is not None:
            self.undo_btn.configure(state="normal")

    def restore(self):
        if self.snapshot is None:
            return False
        snap, self.snapshot = self.snapshot, None
        self.set_list([x for x in snap if x])
        if self.undo_btn is not None:
            self.undo_btn.configure(state="disabled")
        return True
