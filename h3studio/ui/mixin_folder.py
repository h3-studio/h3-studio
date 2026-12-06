"""画像フォルダ・貼り付け・使う画像のチェック・サムネイル。"""
import csv
import datetime
import glob
import os
import re
import shutil
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

try:
    from PIL import Image, ImageGrab, ImageTk
    HAS_PIL = True
except Exception:  # Pillow が無い環境では一覧だけ出す
    HAS_PIL = False

from h3studio import runtime as R
from h3studio.scripts import h3s_names as NM
from h3studio.scripts.h3s_i18n import _
from h3studio.ui.constants import *  # noqa: F401,F403
from h3studio.ui.fonts import ui_font
from h3studio.util import first_number, fmt_mmss, frame_count, natural_key


class FolderMixin:
    def pick_by_image(self):
        """Windows の「開く」ダイアログで画像を1枚選ぶと、そのフォルダを対象にする。

        フォルダ選択用のダイアログはフォルダしか出さずサムネイルが見えないため、
        中身を見ながら選べるこちらを既定にしている。
        （ダイアログ右上の表示切り替えで「特大アイコン」にすると大きく出る）
        """
        f = filedialog.askopenfilename(
            title=_("使いたいフォルダの画像を1枚選んでください（そのフォルダが対象になります）"),
            initialdir=self.folder.get() or os.path.expanduser("~"),
            filetypes=[(_("画像"), "*.png *.jpg *.jpeg *.webp *.bmp"), (_("すべて"), "*.*")])
        if f:
            self.set_folder(os.path.dirname(f))

    def pick_folder(self):
        d = filedialog.askdirectory(title=_("画像の入ったフォルダを選んでください"),
                                    initialdir=self.folder.get() or os.path.expanduser("~"))
        if d:
            self.set_folder(d)

    def set_folder(self, d):
        self.folder.set(os.path.normpath(d))
        self.load_prompts()

    # ---------- クリップボードからの貼り付け ----------
    def unique_path(self, folder, ext):
        """pasted_001.png のように通し番号を振る（昔の 貼り付け_ の番号と拡張子違いも数えて続ける）。"""
        used = set()
        heads = "|".join(re.escape(p) for p in NM.PASTE_PREFIXES)
        for f in os.listdir(folder):
            m = re.match(rf"(?:{heads})(\d+)\.", f)
            if m:
                used.add(int(m.group(1)))
        n = 1
        while n in used or os.path.exists(os.path.join(folder, f"{NM.PASTE_PREFIX}{n:03d}{ext}")):
            n += 1
        return os.path.join(folder, f"{NM.PASTE_PREFIX}{n:03d}{ext}")

    def paste_destination(self):
        """貼り付け先のフォルダを決める。"""
        cur = self.folder.get()
        if cur and os.path.isdir(cur):
            if os.path.normpath(cur).lower().startswith(os.path.normpath(R.PASTE_ROOT).lower()):
                return cur          # もともと貼り付け用のフォルダなら、そのまま足す
            ans = messagebox.askyesnocancel(
                _("貼り付け先"),
                _("今のフォルダに画像を追加しますか？\n\n{path}\n\n"
                  "「はい」　… 今のフォルダに追加する\n"
                  "「いいえ」… 新しいフォルダを作ってそこに入れる\n"
                  "「キャンセル」… やめる", path=cur))
            if ans is None:
                return None
            if ans:
                return cur
        d = os.path.join(R.PASTE_ROOT, datetime.datetime.now().strftime("%Y-%m-%d_%H%M%S"))
        os.makedirs(d, exist_ok=True)
        return d

    def paste_images(self):
        """クリップボードの画像（またはコピーした画像ファイル）を取り込む。"""
        if not HAS_PIL:
            messagebox.showwarning(_("確認"), _("貼り付けには Pillow が必要です。"))
            return
        if self.proc:
            messagebox.showinfo(_("実行中です"), _("生成中は画像を追加できません。\n"
                                                  "「中止」で止めてから貼り付けてください。"))
            return
        try:
            data = ImageGrab.grabclipboard()
        except Exception as e:
            messagebox.showerror(_("エラー"), _("クリップボードを読めませんでした:\n{e}", e=e))
            return
        if data is None:
            messagebox.showinfo(_("画像がありません"),
                                _("クリップボードに画像がありません。\n\n"
                                  "画像をコピー（Ctrl+C）してから押してください。\n"
                                  "エクスプローラーで画像ファイルを選んでコピーしたものや、\n"
                                  "画面の切り取り（Win+Shift+S）も貼り付けられます。"))
            return

        dest = self.paste_destination()
        if not dest:
            return

        saved = []
        try:
            if isinstance(data, list):          # 画像ファイルをコピーした場合
                for src in data:
                    if os.path.isfile(src) and src.lower().endswith(IMAGE_EXTS):
                        dst = self.unique_path(dest, os.path.splitext(src)[1].lower())
                        shutil.copy2(src, dst)
                        saved.append(os.path.basename(dst))
            else:                               # 画像そのものをコピーした場合
                dst = self.unique_path(dest, ".png")
                data.convert("RGB").save(dst)
                saved.append(os.path.basename(dst))
        except Exception as e:
            messagebox.showerror(_("エラー"), _("保存できませんでした:\n{e}", e=e))
            return

        if not saved:
            messagebox.showinfo(_("画像がありません"),
                                _("コピーされていたものに画像が含まれていませんでした。"))
            return

        self.set_folder(dest)
        self.write(_("{n} 枚を貼り付けました → {dest}", n=len(saved), dest=dest))
        for n in saved[:5]:
            self.write(f"    {n}")
        if len(saved) > 5:
            self.write("    " + _("ほか {n} 枚", n=len(saved) - 5))

    def on_ctrl_v(self, event):
        """文字入力欄にいるときは、ふつうの文字の貼り付けを邪魔しない。"""
        try:
            w = self.root.focus_get()
        except Exception:
            w = None
        if w is not None:
            if isinstance(w, (tk.Text, tk.Entry, ttk.Entry, ttk.Combobox)):
                return
            try:
                if w.winfo_class() in ("Text", "Entry", "TEntry", "TCombobox"):
                    return
            except Exception:
                pass
        self.paste_images()

    def list_images(self, d):
        return sorted([f for f in os.listdir(d)
                       if f.lower().endswith(IMAGE_EXTS)
                       and os.path.isfile(os.path.join(d, f))], key=natural_key)

    def skip_path(self):
        return os.path.join(self.folder.get(), "skip.txt")

    def read_skip(self):
        self.skipped = set()
        p = self.skip_path()
        if os.path.isfile(p):
            for line in open(p, encoding="utf-8-sig").read().splitlines():
                line = line.strip()
                if line and not line.startswith("#"):
                    self.skipped.add(line.lower())

    def write_skip(self):
        """チェックを外した画像を skip.txt に書き出す（処理側がこれを読む）。"""
        d = self.folder.get()
        if not os.path.isdir(d):
            return
        off = [n for n, v in self.use_vars.items() if not v.get()]
        try:
            if off:
                with open(self.skip_path(), "w", encoding="utf-8") as f:
                    f.write("# Images listed in this file are not made into videos\n")
                    f.write("\n".join(sorted(off, key=natural_key)) + "\n")
            elif os.path.isfile(self.skip_path()):
                os.remove(self.skip_path())
        except Exception as e:
            self.write(_("skip.txt を書けませんでした: {e}", e=e))
        self.update_count()

    def update_count(self):
        d = self.folder.get()
        if not os.path.isdir(d):
            return
        total = len(self.ordered_names)
        off = sum(1 for v in self.use_vars.values() if not v.get())
        note = _("画像 {total} 枚", total=total)
        if self.use_vars:
            note += " " + _("→ 使うのは {n} 枚", n=len(self.use_vars) - off)
            if off:
                note += _("（{off} 枚を除外）", off=off)
        if total > MAX_THUMBS:
            note += " " + _("※プレビューは先頭 {max} 枚", max=MAX_THUMBS)
        self.count_label.configure(text=note)
        self.update_plan()

    def on_check(self, name):
        """最後に操作した画像を覚えておく（「これ以降/以前」の基準になる）。"""
        self.anchor_name = name
        self.write_skip()

    def sets_count(self):
        try:
            return max(1, int(self.count.get() or 1))
        except ValueError:
            return 1

    def refresh_total_choices(self):
        """プロンプトの数に合わせて、選べる合計本数（倍数）と説明を作り直す。"""
        cb = getattr(self, "total_cb", None)
        if cb is None:
            return
        n_prompts = len(self.current_prompts()) or 1
        sets = self.sets_count()
        cb.configure(values=[str(n_prompts * int(k)) for k in COUNT_CHOICES])
        self.total.set(str(n_prompts * sets))
        if n_prompts > 1 and sets > 1:
            how = _("本作る（{n}本×{sets}組。組ごとにseedを変えるので、良いものを選べます）",
                    n=n_prompts, sets=sets)
        elif n_prompts > 1:
            how = _("本作る（{n}本×{sets}組）", n=n_prompts, sets=sets)
        elif sets > 1:
            how = _("本作る（seedを変えて作るので、良いものを選べます）")
        else:
            how = _("本作る")
        self.count_note.configure(text=how)

    def on_total(self):
        """合計本数を選んだら、プロンプトの数で割って「何組」にする。"""
        n_prompts = len(self.current_prompts()) or 1
        try:
            total = int(self.total.get())
        except ValueError:
            return
        self.count.set(str(max(1, total // n_prompts)))   # → update_plan が表示を直す

    def update_plan(self):
        """画像の枚数 × 1枚あたりの合計本数 を見せる。"""
        note = getattr(self, "plan_note", None)
        if note is None:
            return
        try:
            self.refresh_total_choices()
            imgs = sum(1 for v in self.use_vars.values() if v.get())
            per = (len(self.current_prompts()) or 1) * self.sets_count()
            note.configure(text=_("予定 {total}本（画像{imgs}枚 × {per}本）", total=imgs * per,
                                  imgs=imgs, per=per) if imgs else "")
        except Exception:
            pass

    def check_all(self, on):
        for v in self.use_vars.values():
            v.set(on)
        self.write_skip()

    def range_use(self, direction):
        """基準の画像から後ろだけ（または前だけ）を使う状態にする。

        基準は「最後にチェックを操作した画像」。
        まだ触っていなければ、チェックが付いているものの端を基準にする。
        """
        names = self.ordered_names
        if not names:
            return
        anchor = self.anchor_name if self.anchor_name in self.use_vars else None
        if anchor is None:
            checked = [n for n in names if self.use_vars[n].get()]
            if not checked:
                messagebox.showinfo(
                    _("基準がありません"),
                    _("基準にしたい画像のチェックを入れてから押してください。\n\n"
                      "「これ以降使う」… その画像から後ろだけを使う\n"
                      "「これ以前使う」… その画像から前だけを使う"))
                return
            anchor = checked[0] if direction == "after" else checked[-1]
        i = names.index(anchor)
        for k, n in enumerate(names):
            self.use_vars[n].set(k >= i if direction == "after" else k <= i)
        self.write_skip()
        used = sum(1 for v in self.use_vars.values() if v.get())
        if direction == "after":
            self.write(_("{no}番目「{name}」以降の {used} 枚を使います。",
                         no=i + 1, name=anchor, used=used))
        else:
            self.write(_("{no}番目「{name}」以前の {used} 枚を使います。",
                         no=i + 1, name=anchor, used=used))

    def load_thumbs(self):
        """選んだフォルダの画像を、処理される順番どおりに並べて表示する。"""
        for w in self.thumb_frame.winfo_children():
            w.destroy()
        self.thumb_images.clear()
        self.use_vars.clear()
        self.thumb_cells.clear()
        self.ordered_names = []
        self.anchor_name = None
        self.thumb_token += 1
        d = self.folder.get()
        if not os.path.isdir(d):
            return
        self.read_skip()
        self.mark_existing_outputs(d)
        self.rating_labels.clear()
        self.compute_rating_counts(d)
        # サムネイルは先頭だけでも、チェックの状態はフォルダ内の全画像ぶん持っておく
        # （81枚目以降も「これ以前使う」などで正しく外せるように）
        self.ordered_names = self.list_images(d)
        self.use_vars = {n: tk.BooleanVar(value=n.lower() not in self.skipped)
                         for n in self.ordered_names}
        if not self.show_thumbs.get():   # 表示しない設定なら、画像は読まない（速い・軽い）
            return
        names = self.list_images(d)
        if not names:
            ttk.Label(self.thumb_frame, text=_("このフォルダに画像はありません"),
                      foreground="gray").pack(padx=12, pady=50)
            return
        if not HAS_PIL:
            ttk.Label(self.thumb_frame, text=_("プレビューの表示には Pillow が必要です"),
                      foreground="gray").pack(padx=12, pady=50)
            return
        threading.Thread(target=self.thumb_worker,
                         args=(d, names[:MAX_THUMBS], self.thumb_token), daemon=True).start()

    def on_show_thumbs(self):
        """サムネイルの表示・非表示を切り替える。隠した分はプロンプト欄が広がる。"""
        if self.show_thumbs.get():
            self.thumb_strip.pack(fill="x", padx=8, pady=(2, 8))
            self.load_thumbs()
            self.write(_("サムネイルを表示します"))
        else:
            self.thumb_token += 1            # 読み込み途中なら止める
            for w in self.thumb_frame.winfo_children():
                w.destroy()
            self.thumb_images.clear()
            self.thumb_cells.clear()
            self.rating_labels.clear()
            self.thumb_strip.pack_forget()
            self.write(_("サムネイルを隠しました（画像のチェックは今のまま有効です）"))
        self.save_settings()

    def thumb_worker(self, folder, names, token):
        for i, n in enumerate(names, 1):
            if token != self.thumb_token:
                return
            try:
                im = Image.open(os.path.join(folder, n))
                im.draft("RGB", (THUMB * 2, THUMB * 2))   # 大きい写真を速く読む
                im = im.convert("RGB")
                im.thumbnail((THUMB, THUMB))
            except Exception:
                continue
            self.msgs.put(("thumb", (token, i, n, im)))

    def add_thumb(self, idx, name, pil_img):
        photo = ImageTk.PhotoImage(pil_img)
        self.thumb_images.append(photo)
        # 生成中・完了で枠の色を変えたいので、色を指定できる tk 部品で作る
        cell = tk.Frame(self.thumb_frame, bd=3, bg=BG_IDLE, relief="flat")
        cell.pack(side="left", padx=4, pady=4)
        pic = tk.Label(cell, image=photo, bd=0, cursor="hand2", bg=BG_IDLE)
        pic.pack()
        short = name if len(name) <= 17 else name[:15] + "…"
        var = self.use_vars.setdefault(name, tk.BooleanVar(
            value=name.lower() not in self.skipped))
        chk = tk.Checkbutton(cell, text=f"{idx}. {short}", variable=var, bg=BG_IDLE,
                             activebackground=BG_IDLE, anchor="w", padx=0, bd=0,
                             command=lambda n=name: self.on_check(n))
        chk.pack(fill="x")
        rl = tk.Label(cell, text="", bg=BG_IDLE, font=ui_font(9, bold=True), anchor="w")
        rl.pack(fill="x")
        self.rating_labels[name] = rl
        self.update_rating_label(name)
        self.thumb_cells[name] = (cell, pic, chk, rl)
        path = os.path.join(self.folder.get(), name)
        # 画像のクリックでもチェックを切り替えられるようにする
        pic.bind("<Button-1>", lambda e, v=var, n=name: (v.set(not v.get()), self.on_check(n)))
        pic.bind("<Double-Button-1>", lambda e, p=path: os.startfile(p))
        if name == self.active_name:
            self.paint_cell(name, BG_ACTIVE)
        elif name in self.done_names:
            self.paint_cell(name, BG_DONE)
        self.update_count()

    def mark_existing_outputs(self, folder):
        """もう動画が出来ている画像を覚えておく（うすい緑で表示する）。

        見るのは「今回の保存先」だけで、この画像フォルダから作った記録だけを数える。
        日付フォルダや画像フォルダが変われば、同じ画像も未作成（何度でも作れる）。
        """
        self.done_names = set()
        out = self.out_dir_for(folder)
        if not os.path.isdir(out):
            return
        names = {n.lower(): n for n in self.list_images(folder)}
        log = os.path.join(out, NM.LOG_NAME)
        if os.path.isfile(log):
            try:
                with open(log, encoding="utf-8-sig") as f:
                    rows = list(csv.reader(f))
            except (OSError, csv.Error, UnicodeDecodeError):
                rows = []
            here = os.path.normcase(os.path.normpath(folder))
            for r in rows:
                if len(r) < 9 or not NM.is_ok(r[6]) or r[1].lower() not in names:
                    continue
                if len(r) > 11 and r[11] and os.path.normcase(os.path.normpath(r[11])) != here:
                    continue          # 別の画像フォルダから作ったもの
                if any(os.path.isfile(o if os.path.isabs(o) else os.path.join(out, o))
                       or os.path.isfile(os.path.join(out, os.path.basename(o)))
                       for o in r[8].split(";") if o):
                    self.done_names.add(names[r[1].lower()])
            return
        for n in names.values():      # 記録が無ければ、ファイル名で当てる
            stem = re.sub(r'[\\/:*?"<>|]', "_", os.path.splitext(n)[0])
            if glob.glob(os.path.join(out, glob.escape(stem) + "_*.mp4")):
                self.done_names.add(n)

    def compute_rating_counts(self, folder):
        """このフォルダの画像ごとに、出来た動画の ○ と × を数える。"""
        self.rating_counts = {}
        self.video_counts = {}
        names = self.list_images(folder) if os.path.isdir(folder) else []
        if not names:
            return
        lower = {n.lower(): n for n in names}
        stems = sorted(((os.path.splitext(n)[0], n) for n in names),
                       key=lambda x: -len(x[0]))       # 長い名前から当てる
        dirs = {os.path.normcase(os.path.normpath(d)) for d in self.scan_dirs_for(folder)}

        # 画像ごとに、出来ている動画の本数（未評価の数を出すため）
        self.video_counts = {}
        for d in dirs:
            if not os.path.isdir(d):
                continue
            for f in os.listdir(d):
                if not f.lower().endswith(".mp4"):
                    continue
                fl = f.lower()
                for stem, n in stems:
                    if fl.startswith(stem.lower() + "_"):
                        self.video_counts[n] = self.video_counts.get(n, 0) + 1
                        break

        for key, e in self.load_ratings().items():
            if os.path.normcase(os.path.dirname(key)) not in dirs:
                continue
            img = lower.get((e.get("image") or "").lower())
            if not img:                                # 記録に画像名が無ければファイル名で当てる
                base = os.path.basename(key)
                for stem, n in stems:
                    if base.startswith(stem.lower() + "_"):
                        img = n
                        break
            if not img:
                continue
            g, b = self.rating_counts.get(img, (0, 0))
            if e.get("rating") == "good":
                g += 1
            elif e.get("rating") == "bad":
                b += 1
            self.rating_counts[img] = (g, b)

    def update_rating_label(self, name):
        rl = self.rating_labels.get(name)
        if rl is None:
            return
        g, b = self.rating_counts.get(name, (0, 0))
        n = getattr(self, "video_counts", {}).get(name, 0)
        rest = max(0, n - g - b)
        if not g and not b:
            rl.configure(text=_("未評価 {n}本", n=n) if n else "", fg="#9e9e9e")
            return
        color = "#2e7d32" if g > b else "#c62828" if b > g else "#616161"
        rl.configure(text=(_("○{g}  ×{b}  未{rest}", g=g, b=b, rest=rest) if rest
                           else _("○{g}  ×{b}", g=g, b=b)), fg=color)

    def refresh_thumb_ratings(self):
        """評価を付けたあと、メイン画面のサムネイルにすぐ反映する。"""
        try:
            self.compute_rating_counts(self.folder.get())
            for n in list(self.rating_labels):
                self.update_rating_label(n)
        except Exception:
            pass

    def paint_cell(self, name, color):
        got = self.thumb_cells.get(name)
        if not got:
            return
        for w in got:
            try:
                w.configure(bg=color)
                if isinstance(w, tk.Checkbutton):
                    w.configure(activebackground=color)
                if isinstance(w, tk.Frame):
                    w.configure(relief="solid" if color == BG_ACTIVE else "flat")
            except Exception:
                pass

    def mark_active(self, name):
        """今から作る1枚を目立たせ、見える位置までスクロールする。"""
        if self.active_name and self.active_name != name:
            self.paint_cell(self.active_name, BG_DONE
                            if self.active_name in self.done_names else BG_IDLE)
        self.active_name = name
        self.paint_cell(name, BG_ACTIVE)
        got = self.thumb_cells.get(name)
        if got:
            self.root.update_idletasks()
            cell = got[0]
            total = max(1, self.thumb_frame.winfo_width())
            self.thumb_canvas.xview_moveto(max(0.0, (cell.winfo_x() - 40) / total))

    def mark_finished(self, name, made=True):
        """made=True なら動画が出来た（緑）、False なら飛ばした・失敗（赤）。"""
        if not name:
            return
        if made:
            self.done_names.add(name)
        self.paint_cell(name, BG_DONE if made else BG_FAILED)
        if self.active_name == name:
            self.active_name = None

    def refresh_folder(self):
        """サムネイル・枚数・保存先の表示を今のフォルダで作り直す（プロンプトには触らない）。"""
        d = self.folder.get()
        if not os.path.isdir(d):
            return
        self.load_thumbs()
        self.update_count()
        self.update_outdir_note()
