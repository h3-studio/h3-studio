"""プロンプト（prompts.txt の読み書き・保管庫）。"""
import datetime
import json
import os
import tkinter as tk
from tkinter import messagebox, scrolledtext, ttk

from h3studio import runtime as R
from h3studio.scripts.h3s_i18n import _
from h3studio.translate import cached_english
from h3studio.ui.constants import *  # noqa: F401,F403
from h3studio.ui.prompt_boxes import PromptBoxes
from h3studio.util import first_number, fmt_mmss, frame_count, natural_key


class PromptMixin:
    def load_prompts(self):
        """フォルダを選んだとき。表示を作り直し、プロンプトの枠が空のときだけ prompts.txt を読む。

        以前は毎回 prompts.txt で上書きしていたので、プロンプトを入れ直してから
        フォルダを選ぶと前のプロンプトに戻ってしまっていた。今は入力中の枠を優先する。
        """
        d = self.folder.get()
        if not os.path.isdir(d):
            return
        self.refresh_folder()
        p = os.path.join(d, "prompts.txt")
        if self.pbox.is_empty():
            if os.path.isfile(p):
                self.pbox.load_text(open(p, encoding="utf-8-sig").read())
                self.write(_("prompts.txt を読み込みました（{path}）", path=p))
        elif os.path.isfile(p):
            self.write(_("今入っているプロンプトをそのまま使います（このフォルダの prompts.txt は読み込みません。"
                         "読み込みたいときは「プロンプトをクリア」してからフォルダを選び直してください）"))

    def item_stats(self, pstats, text):
        """保管庫の項目の○×。翻訳して作った分（覚えてある英語の側）も合算する。無ければ None。"""
        found = [pstats[t] for t in dict.fromkeys(
            [text, cached_english(text, os.path.join(R.HOME.data, "ja_cache.json"))])
            if t and t in pstats]
        if not found:
            return None
        return (sum(x[0] for x in found), sum(x[1] for x in found))

    def save_prompts(self, lines=None):
        """prompts.txt に書く。lines を渡すとそれを書く（翻訳後の英語など）。None なら枠の中身。"""
        text = "\n".join(self.pbox.get_list() if lines is None else lines)
        if not text:
            return False
        with open(os.path.join(self.folder.get(), "prompts.txt"), "w", encoding="utf-8") as f:
            f.write(text + "\n")
        return True

    # ---------- プロンプトの保管庫（1つずつ保存する） ----------
    def current_prompts(self):
        """枠の中身を、1つ1行のプロンプトのリストにして返す。"""
        return self.pbox.get_list()

    @staticmethod
    def dedupe(items):
        merged = {}
        order = []
        for it in items:
            t = it.get("text", "")
            if not t:
                continue
            if t in merged:
                merged[t]["count"] = merged[t].get("count", 1) + it.get("count", 1)
            else:
                merged[t] = dict(it)
                order.append(t)
        return [merged[t] for t in order]

    def load_library(self):
        """保存したプロンプトを1件ずつ読み込む。"""
        try:
            d = json.load(open(R.LIBRARY, encoding="utf-8"))
            if isinstance(d, list):
                return [x for x in d if isinstance(x, dict) and x.get("text")]
        except Exception:
            pass
        return []

    def save_library(self, items):
        try:
            json.dump(items[:MAX_LIBRARY], open(R.LIBRARY, "w", encoding="utf-8"),
                      ensure_ascii=False, indent=1)
            return True
        except Exception as e:
            messagebox.showerror(_("エラー"), _("保存できませんでした:\n{e}", e=e))
            return False

    def add_to_library(self, texts):
        """プロンプトを1つずつ保存する。同じ文は増やさず、日時と使った回数を更新する。"""
        if not texts:
            return 0
        items = self.load_library()
        by_text = {it["text"]: it for it in items}
        now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        added = 0
        fresh = []
        for t in dict.fromkeys(texts):     # 同じ文が複数の枠にあっても1回だけ
            it = by_text.get(t)
            if it:
                it["saved"] = now
                it["count"] = it.get("count", 1) + 1
                if it in items:
                    items.remove(it)
            else:
                it = {"text": t, "saved": now, "count": 1}
                added += 1
            fresh.append(it)
        self.save_library(fresh + items)
        return added

    def clear_prompts(self):
        """枠をすべて消す。「元に戻す」で戻せる。"""
        if self.pbox.is_empty() and len(self.pbox.rows) <= 1:
            return
        self.pbox.take_snapshot()
        self.pbox.set_list([])
        self.write(_("プロンプトを空にしました（「元に戻す」で戻せます）"))

    def undo_prompts(self):
        if self.pbox.restore():
            self.write(_("プロンプトを元に戻しました"))

    def save_prompts_now(self):
        texts = self.current_prompts()
        if not texts:
            messagebox.showwarning(_("確認"), _("プロンプトを1行以上入力してください。"))
            return
        added = self.add_to_library(texts)
        self.write(_("プロンプト {n} 件を保存しました（うち新規 {added} 件）", n=len(texts), added=added))

    def open_library(self):
        """保存したプロンプトを探して、選んで、入力欄に足す。"""
        items = self.load_library()
        if not items:
            messagebox.showinfo(_("保存したプロンプト"),
                                _("まだ保存したプロンプトがありません。\n\n"
                                  "「保存する」を押すか、動画を作ると1行ずつ自動で貯まります。"))
            return

        win = self.make_window("library", _("プロンプトを追加"), (900, 620))
        if win is not None:
            win.minsize(*(760, 480))
        if win is None:
            return

        left = ttk.Frame(win)
        left.pack(side="left", fill="both", expand=True, padx=8, pady=8)

        # 検索と並べ替え
        bar = ttk.Frame(left)
        bar.pack(fill="x")
        ttk.Label(bar, text=_("検索")).pack(side="left")
        q = tk.StringVar()
        ent = ttk.Entry(bar, textvariable=q)
        ent.pack(side="left", fill="x", expand=True, padx=(4, 8))
        ttk.Button(bar, text=_("消す"),
                   command=lambda: q.set("")).pack(side="left", padx=(0, 12))
        ttk.Label(bar, text=_("並べ替え")).pack(side="left")
        order = tk.StringVar(value=sort_labels()[0])

        ttk.Combobox(bar, textvariable=order, values=sort_labels(), width=combo_width(sort_labels()),
                     state="readonly").pack(side="left", padx=4)

        info = ttk.Label(left, text="", foreground="gray")
        info.pack(anchor="w", pady=(4, 0))
        lb = tk.Listbox(left, height=15, activestyle="dotbox", selectmode="extended")
        lb.pack(fill="both", expand=True, pady=4)
        ttk.Label(left, text=_("選んだプロンプトの全文")).pack(anchor="w")
        prev = scrolledtext.ScrolledText(left, height=5, wrap="word", state="disabled")
        prev.pack(fill="both", expand=True, pady=4)

        view = []          # 今画面に出ている項目（items の中身への参照）
        pstats = self.prompt_stats()   # プロンプトごとの ○× の数

        def refresh(*_args):
            view.clear()
            words = [w for w in q.get().lower().split() if w]
            for it in items:
                t = it["text"].lower()
                if all(w in t for w in words):
                    view.append(it)
            o = sort_key_of(order.get())
            if o == "old":
                view.sort(key=lambda x: x.get("saved", ""))
            elif o == "used":
                view.sort(key=lambda x: (-x.get("count", 1), x.get("saved", "")))
            elif o == "rate":
                def score(x):
                    g, b = self.item_stats(pstats, x["text"]) or (0, 0)
                    n = g + b
                    return (-(g / n) if n else 1, -n)
                view.sort(key=score)
            elif o == "text":
                view.sort(key=lambda x: x["text"])
            else:                                   # 新しい順（保存した順のまま）
                view.sort(key=lambda x: x.get("saved", ""), reverse=True)
            lb.delete(0, "end")
            width = 64
            for it in view:
                t = it["text"].replace("\n", " ")
                head = t if len(t) <= width else t[:width - 2] + "…"
                used = _("{n}回", n=it.get("count", 1)) if it.get("count", 1) > 1 else ""
                gb = self.item_stats(pstats, it["text"])
                score = f"○{gb[0]}×{gb[1]}" if gb else ""
                lb.insert("end", f"{it.get('saved', ''):16} {used:6} {score:6} {head}")
            info.configure(text=_("{n} 件を表示（全 {total} 件）　Ctrlキーを押しながらで複数選べます",
                                  n=len(view), total=len(items)))
            show()

        q.trace_add("write", refresh)
        order.trace_add("write", refresh)

        def show(_e=None):
            sel = lb.curselection()
            prev.configure(state="normal")
            prev.delete("1.0", "end")
            if sel:
                prev.insert("1.0", "\n\n".join(view[i]["text"] for i in sel))
            prev.configure(state="disabled")

        lb.bind("<<ListboxSelect>>", show)

        def picked():
            sel = lb.curselection()
            if not sel:
                messagebox.showwarning(_("確認"), _("一覧から選んでください。"), parent=win)
                return []
            return [view[i]["text"] for i in sel]

        def append_selected(close=True):
            texts = picked()
            if not texts:
                return
            self.pbox.append(texts)
            self.write(_("プロンプトを {n} 件、枠に追加しました", n=len(texts)))
            if close:
                win.destroy()

        def replace_selected():
            texts = picked()
            if not texts:
                return
            if not self.pbox.is_empty():
                self.pbox.take_snapshot()
            self.pbox.set_list(texts)
            self.write(_("プロンプトを {n} 件に置き換えました（「元に戻す」で戻せます）", n=len(texts)))
            win.destroy()

        def select_text(text):
            """指定した文のところへ一覧を合わせる。"""
            for i, e in enumerate(view):
                if e["text"] == text:
                    lb.selection_clear(0, "end")
                    lb.selection_set(i)
                    lb.see(i)
                    show()
                    return

        def add_new():
            text = self.ask_text(win, _("新しいプロンプト"), "")
            if not text:
                return
            if any(x["text"] == text for x in items):
                messagebox.showinfo(_("すでにあります"),
                                    _("同じプロンプトが保管庫にあります。"), parent=win)
            else:
                items.insert(0, {"text": text,
                                 "saved": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
                                 "count": 1})
                self.save_library(items)
                info.configure(text=_("新しいプロンプトを保存しました"))
                self.write(_("保管庫に新しいプロンプトを追加しました"))
            q.set("")                    # 検索で隠れないように条件を外す
            refresh()
            select_text(text)

        def edit_selected():
            sel = lb.curselection()
            if len(sel) != 1:
                messagebox.showwarning(_("確認"), _("編集したいものを1件だけ選んでください。"),
                                       parent=win)
                return
            target = view[sel[0]]
            new_text = self.ask_text(win, _("プロンプトの編集"), target["text"])
            if new_text is None or new_text == target["text"]:
                return
            if not new_text:
                messagebox.showwarning(_("確認"), _("空にはできません。"), parent=win)
                return
            same = next((x for x in items if x["text"] == new_text and x is not target), None)
            if same:                                # 書き換えた結果、別の項目と同じになった
                same["count"] = same.get("count", 1) + target.get("count", 1)
                items.remove(target)
            else:
                target["text"] = new_text
            self.save_library(items)
            refresh()
            info.configure(text=_("書き換えて保存しました"))
            self.write(_("保管庫のプロンプトを書き換えました"))

        def delete_selected():
            sel = lb.curselection()
            if not sel:
                return
            if not messagebox.askyesno(_("確認"),
                                       _("選んだ {n} 件を保管庫から削除しますか？", n=len(sel)),
                                       parent=win):
                return
            for it in [view[i] for i in sel]:
                items.remove(it)
            self.save_library(items)
            refresh()

        lb.bind("<Double-Button-1>", lambda e: append_selected(close=False))

        btns = ttk.Frame(win)
        btns.pack(side="right", fill="y", padx=8, pady=8)
        ttk.Button(btns, text=_("下に追加する"), command=append_selected).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("追加して続ける"), command=lambda: append_selected(False)).pack(
            fill="x", pady=3)
        ttk.Button(btns, text=_("これに置き換える"), command=replace_selected).pack(fill="x",
                                                                                  pady=3)
        ttk.Button(btns, text=_("新しく作る…"), command=add_new).pack(fill="x", pady=(18, 3))
        ttk.Button(btns, text=_("編集…"), command=edit_selected).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("削除"), command=delete_selected).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("閉じる"), command=win.destroy).pack(fill="x", pady=(18, 3))

        refresh()
        if view:
            lb.selection_set(0)
            show()
        ent.focus_set()

    def ask_text(self, parent, title, initial):
        """複数行を書き換える小さな入力窓。OKなら文字列、やめたら None を返す。"""
        win = tk.Toplevel(parent)
        win.title(title)
        # 親の中央に出して必ず手前へ。裏に隠れると、他を受け付けない設定のせいで
        # アプリごと固まったように見えてしまう
        parent.update_idletasks()
        x = parent.winfo_rootx() + max(0, (parent.winfo_width() - 640) // 2)
        y = parent.winfo_rooty() + 80
        win.geometry(f"640x320+{max(0, x)}+{max(0, y)}")
        win.transient(parent)
        win.lift()
        win.attributes("-topmost", True)
        win.after(400, lambda: win.winfo_exists() and win.attributes("-topmost", False))
        win.focus_force()
        win.grab_set()
        win.bind("<Escape>", lambda e: win.destroy())       # 逃げ道
        win.protocol("WM_DELETE_WINDOW", win.destroy)
        win.minsize(480, 260)
        result = {"value": None}

        def ok(_e=None):
            result["value"] = box.get("1.0", "end").strip()
            win.destroy()

        # ボタン行を先に下端へ置く。あとから置くと、入力欄に押し出されて
        # 窓の外にはみ出し「保存できない」状態になる
        row = ttk.Frame(win)
        row.pack(side="bottom", fill="x", padx=8, pady=8)
        ttk.Button(row, text=_("やめる（Esc）"), command=win.destroy).pack(side="right")
        ttk.Button(row, text=_("保存する"), command=ok).pack(side="right", padx=6)
        ttk.Label(row, text=_("Ctrl+Enter でも保存できます"),
                  foreground="gray").pack(side="left")

        box = scrolledtext.ScrolledText(win, wrap="word", height=8)
        box.pack(fill="both", expand=True, padx=8, pady=(8, 0))
        box.insert("1.0", initial)
        box.focus_set()
        win.bind("<Control-Return>", ok)
        parent.wait_window(win)
        return result["value"]
