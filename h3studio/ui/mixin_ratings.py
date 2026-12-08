"""出来た動画の一覧・○×の評価・評価の集計。"""
import datetime
import json
import os
import subprocess
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from h3studio import runtime as R
from h3studio.scripts.h3s_i18n import _
from h3studio.scripts import h3s_modes as MODES
from h3studio.scripts import h3s_names as NM
from h3studio.ui.constants import *  # noqa: F401,F403
from h3studio.ui.fonts import ui_font
from h3studio.util import first_number, fmt_mmss, frame_count, natural_key


class RatingMixin:
    # ---------- 動画の評価（○／×） ----------
    def load_ratings(self):
        try:
            d = json.load(open(R.RATINGS, encoding="utf-8"))
            return d if isinstance(d, dict) else {}
        except Exception:
            return {}

    def save_ratings(self, data):
        try:
            json.dump(data, open(R.RATINGS, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
            return True
        except Exception as e:
            messagebox.showerror(_("エラー"), _("評価を保存できませんでした:\n{e}", e=e))
            return False

    @staticmethod
    def rating_key(path):
        return os.path.normcase(os.path.normpath(path))

    def video_meta(self, path):
        """動画がどのプロンプト・seed・設定で作られたかを、同じフォルダの記録から拾う。"""
        folder = os.path.dirname(path)
        name = os.path.basename(path).lower()
        meta = {"image": "", "prompt": "", "seed": "", "idx": ""}
        logp = os.path.join(folder, NM.LOG_NAME)
        if os.path.isfile(logp):
            try:
                import csv
                for row in csv.reader(open(logp, encoding="utf-8-sig")):
                    if len(row) >= 9 and os.path.basename(row[8]).lower() == name:
                        meta = {"image": row[1], "prompt": row[3], "seed": row[4],
                                "idx": row[2]}
            except Exception:
                pass
        sp = os.path.join(folder, "run_settings.json")
        if os.path.isfile(sp):
            try:
                st = json.load(open(sp, encoding="utf-8"))
                meta.update({"mp": st.get("mp"), "seconds": st.get("seconds"),
                             "steps": st.get("steps"), "mode": st.get("mode")})
            except Exception:
                pass
        return meta

    def set_rating(self, path, value):
        """value: 'good' / 'bad' / None（消す）"""
        data = self.load_ratings()
        key = self.rating_key(path)
        if value is None:
            data.pop(key, None)
        else:
            entry = data.get(key, {})
            if not entry.get("prompt"):
                entry.update(self.video_meta(path))
            entry["rating"] = value
            entry["when"] = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
            entry["name"] = os.path.basename(path)
            data[key] = entry
        self.save_ratings(data)

    def prompt_stats(self):
        """プロンプトごとの ○ と × の数。"""
        out = {}
        for e in self.load_ratings().values():
            p = e.get("prompt") or ""
            if not p:
                continue
            g, b = out.get(p, (0, 0))
            if e.get("rating") == "good":
                g += 1
            elif e.get("rating") == "bad":
                b += 1
            out[p] = (g, b)
        return out

    def open_videos(self, folder=None):
        """出来上がった動画を一覧して、再生・評価する。"""
        out = folder or self.out_dir_for(self.folder.get())
        if not os.path.isdir(out):
            base = self.base_out_dir(self.folder.get())
            root = self.out_root()
            out = base if os.path.isdir(base) else (root if os.path.isdir(root) else None)
        if not out:
            messagebox.showinfo(_("動画がありません"), _("まだ動画が1本も作られていません。"))
            return

        win = self.make_window("videos", _("出来た動画"), (940, 600))
        if win is None:
            return
        win.minsize(760, 440)

        head = ttk.Frame(win)
        head.pack(fill="x", padx=8, pady=(8, 0))
        where = tk.StringVar(value=out)
        ttk.Label(head, textvariable=where, foreground="gray").pack(side="left")

        left = ttk.Frame(win)
        left.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        info = ttk.Label(left, text="", foreground="gray")
        info.pack(anchor="w")
        lb = tk.Listbox(left, height=20, activestyle="dotbox", selectmode="extended",
                        font=("Consolas", 9))
        lb.pack(fill="both", expand=True, pady=4)
        hint = ttk.Label(left, text=_("ダブルクリックで再生　／　キー: O=○  X=×  0=評価を消す"
                                      "（評価すると次の動画へ進みます）"), foreground="gray")
        hint.pack(anchor="w")

        files = []
        durs = {}
        ratings = self.load_ratings()

        def mark(p):
            r = ratings.get(self.rating_key(p), {}).get("rating")
            return "○" if r == "good" else "×" if r == "bad" else "　"

        def row_text(i):
            p = files[i]
            n = os.path.basename(p)
            mb = os.path.getsize(p) / 1024 / 1024 if os.path.exists(p) else 0
            when = datetime.datetime.fromtimestamp(os.path.getmtime(p)) if os.path.exists(p) \
                else datetime.datetime.now()
            d = durs.get(p)
            dtxt = _("{sec:5.1f}秒", sec=d) if d else "  …  "
            return f"{mark(p)} {n[:42]:44} {mb:6.1f}MB  {when:%m/%d %H:%M}  {dtxt}"

        def redraw_row(i, keep=True):
            sel = lb.curselection()
            lb.delete(i)
            lb.insert(i, row_text(i))
            if keep:
                for s_ in sel:
                    lb.selection_set(s_)

        def update_info():
            g = sum(1 for p in files if mark(p) == "○")
            b = sum(1 for p in files if mark(p) == "×")
            info.configure(text=_("{n} 本　○ {g}　× {b}　未評価 {rest}本",
                                  n=len(files), g=g, b=b, rest=len(files) - g - b))

        def load(dirpath):
            where.set(dirpath)
            files.clear()
            names = sorted([f for f in os.listdir(dirpath) if f.lower().endswith(".mp4")],
                           key=natural_key)
            lb.delete(0, "end")
            for n in names:
                files.append(os.path.join(dirpath, n))
                lb.insert("end", row_text(len(files) - 1))
            update_info()
            threading.Thread(target=fill_durations, args=(list(files),), daemon=True).start()

        def fill_durations(paths):
            for p in paths:
                if not win.winfo_exists():
                    return
                try:
                    r = subprocess.run(
                        [R.FFPROBE, "-v", "error", "-show_entries", "format=duration",
                         "-of", "csv=p=0", p],
                        capture_output=True, text=True, timeout=20, **NO_WINDOW)
                    sec = float(r.stdout.strip() or 0)
                except Exception:
                    sec = 0

                def apply(p=p, sec=sec):
                    if not win.winfo_exists() or p not in files:
                        return
                    durs[p] = sec
                    redraw_row(files.index(p))
                self.msgs.put(("call", apply))

        def play(_e=None):
            sel = lb.curselection()
            if not sel:
                return
            for i in sel[:5]:
                try:
                    os.startfile(files[i])
                except Exception as e:
                    messagebox.showerror(_("エラー"), _("再生できませんでした:\n{e}", e=e),
                                         parent=win)
                    return

        def rate(value):
            sel = lb.curselection()
            if not sel:
                messagebox.showinfo(_("確認"), _("評価したい動画を選んでください。"), parent=win)
                return
            for i in sel:
                self.set_rating(files[i], value)
            ratings.clear()
            ratings.update(self.load_ratings())
            self.refresh_thumb_ratings()
            for i in sel:
                redraw_row(i, keep=False)
            update_info()
            # 次の動画へ進める（1本ずつ見ていくとき手早いように）
            nxt = sel[-1] + 1
            lb.selection_clear(0, "end")
            if nxt < lb.size():
                lb.selection_set(nxt)
                lb.activate(nxt)
                lb.see(nxt)
            else:
                lb.selection_set(sel[-1])

        def on_key(e):
            k = (e.keysym or "").lower()
            if k == "o":
                rate("good")
            elif k == "x":
                rate("bad")
            elif k in ("0", "kp_0"):
                rate(None)

        def open_in_explorer():
            os.startfile(where.get())

        def choose_folder():
            d = filedialog.askdirectory(title=_("動画の入ったフォルダ"), initialdir=where.get(),
                                        parent=win)
            if d:
                load(os.path.normpath(d))

        def delete_selected():
            sel = lb.curselection()
            if not sel:
                return
            targets = [files[i] for i in sel]
            names = "\n".join("  " + os.path.basename(t) for t in targets[:8])
            if len(targets) > 8:
                names += "\n  " + _("ほか…")
            if not messagebox.askyesno(
                    _("確認"),
                    _("選んだ {n} 本の動画ファイルを削除しますか？\n元に戻せません。\n\n{names}",
                      n=len(targets), names=names), parent=win):
                return
            removed = 0
            for t in targets:
                try:
                    os.remove(t)
                    removed += 1
                except Exception as e:
                    messagebox.showerror(_("エラー"), _("削除できませんでした:\n{e}", e=e),
                                         parent=win)
                    break
            self.write(_("動画を {n} 本削除しました", n=removed))
            load(where.get())
            self.refresh_folder()

        lb.bind("<Double-Button-1>", play)
        lb.bind("<Key>", on_key)

        btns = ttk.Frame(win)
        btns.pack(side="right", fill="y", padx=8, pady=8)
        ttk.Button(btns, text=_("再生"), command=play).pack(fill="x", pady=3)
        ttk.Label(btns, text=_("評価"), foreground="gray").pack(anchor="w", pady=(14, 0))
        ttk.Button(btns, text=_("○ 良い (O)"), command=lambda: rate("good")).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("× 悪い (X)"), command=lambda: rate("bad")).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("評価を消す (0)"), command=lambda: rate(None)).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("評価の集計…"), command=self.open_stats).pack(fill="x", pady=(14, 3))
        ttk.Button(btns, text=_("フォルダを開く"), command=open_in_explorer).pack(fill="x",
                                                                             pady=(14, 3))
        ttk.Button(btns, text=_("別のフォルダ…"), command=choose_folder).pack(fill="x", pady=3)
        ttk.Button(btns, text=_("削除"), command=delete_selected).pack(fill="x", pady=(14, 3))
        ttk.Button(btns, text=_("閉じる"), command=win.destroy).pack(fill="x", pady=(14, 3))

        load(out)
        if files:
            lb.selection_set(0)
        lb.focus_set()

    def open_stats(self):
        """○／× の評価を、プロンプト・設定・画像ごとに集計して見せる。"""
        data = self.load_ratings()
        if not data:
            messagebox.showinfo(_("評価の集計"), _("まだ評価がありません。\n"
                                               "「出来た動画を見る…」で ○ や × を付けてください。"))
            return
        win = self.make_window("stats", _("評価の集計"), (900, 560))
        if win is None:
            return
        win.minsize(700, 400)

        g_all = sum(1 for e in data.values() if e.get("rating") == "good")
        b_all = sum(1 for e in data.values() if e.get("rating") == "bad")
        ttk.Label(win, text=_("評価した動画 {n} 本　○ {g}　× {b}", n=len(data), g=g_all, b=b_all),
                  font=ui_font(10, bold=True)).pack(anchor="w", padx=10, pady=(8, 2))
        ttk.Label(win, text=_("○率の高い順。件数が少ないものは参考程度に。"
                              "プロンプトの行をダブルクリックすると入力欄に追加します。"),
                  foreground="gray").pack(anchor="w", padx=10)

        nb = ttk.Notebook(win)
        nb.pack(fill="both", expand=True, padx=8, pady=8)

        def tally(keyfunc):
            out = {}
            for e in data.values():
                k = keyfunc(e)
                if k is None or k == "":
                    continue
                g, b = out.get(k, (0, 0))
                if e.get("rating") == "good":
                    g += 1
                elif e.get("rating") == "bad":
                    b += 1
                out[k] = (g, b)
            rows = []
            for k, (g, b) in out.items():
                n = g + b
                rows.append((k, g, b, n, (g / n * 100) if n else 0))
            rows.sort(key=lambda r: (-r[4], -r[3]))
            return rows

        def make_tab(title, first_col, rows, on_double=None, width=520):
            frame = ttk.Frame(nb)
            nb.add(frame, text=title)
            cols = ("k", "g", "b", "n", "rate")
            tv = ttk.Treeview(frame, columns=cols, show="headings", height=16)
            tv.heading("k", text=first_col)
            tv.heading("g", text="○")
            tv.heading("b", text="×")
            tv.heading("n", text=_("本数"))
            tv.heading("rate", text=_("○率"))
            tv.column("k", width=width, anchor="w")
            for c in ("g", "b"):
                tv.column(c, width=50, minwidth=50, anchor="e")
            tv.column("n", width=100, minwidth=90, anchor="e")
            tv.column("rate", width=110, minwidth=90, anchor="e")
            sb = ttk.Scrollbar(frame, orient="vertical", command=tv.yview)
            tv.configure(yscrollcommand=sb.set)
            tv.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            for k, g, b, n, rate in rows:
                shown = str(k).replace("\n", " ")
                tv.insert("", "end", values=(shown, g, b, n, f"{rate:.0f}%"))
            if on_double:
                tv.bind("<Double-Button-1>", lambda e: on_double(tv))
                tv.bind("<Return>", lambda e: on_double(tv))
            return tv

        prompt_rows = tally(lambda e: e.get("prompt"))

        def add_prompt(tv):
            sel = tv.selection()
            if not sel:
                return
            text = tv.item(sel[0], "values")[0]
            self.pbox.append([text])
            self.write(_("集計からプロンプトを枠に追加しました"))

        make_tab(_("プロンプト別"), _("プロンプト"), prompt_rows, on_double=add_prompt)

        def setting_key(e):
            if e.get("mp") is None:
                return None
            if e.get("mode") in MODES.MODE_LABELS:
                return _("{mp}MP / {seconds}秒 / {mode}", mp=e.get("mp"), seconds=e.get("seconds"),
                         mode=_(MODES.MODE_LABELS[e["mode"]]))
            return _("{mp}MP / {seconds}秒 / {steps}ステップ",
                     mp=e.get("mp"), seconds=e.get("seconds"), steps=e.get("steps"))
        make_tab(_("設定別"), _("設定"), tally(setting_key), width=300)
        make_tab(_("画像別"), _("元の画像"), tally(lambda e: e.get("image")), width=400)

        row = ttk.Frame(win)
        row.pack(fill="x", padx=8, pady=(0, 8))
        ttk.Label(row, text=_("保存先: {path}", path=R.RATINGS), foreground="gray").pack(side="left")
        ttk.Button(row, text=_("閉じる"), command=win.destroy).pack(side="right")
