"""保存先まわり（1本ずつ・まとめた動画の保存先、実行状態の片付け）。"""
import datetime
import os
import re
from tkinter import filedialog, messagebox

from h3studio import runtime as R
from h3studio.ui.constants import *  # noqa: F401,F403
from h3studio.util import fmt_mmss, frame_count, natural_key


class OutputMixin:
    def out_root(self):
        """既定の保存先。設定で選んでいなければホームフォルダの「出力」。"""
        return self.default_root.get() or R.OUT_ROOT

    def join_start_dir(self):
        """「動画を繋げる」で最初に開く場所。今のフォルダの保存先があればそこ。"""
        folder = self.folder.get()
        if folder:
            for d in (self.out_dir_for(folder), self.base_out_dir(folder)):
                if os.path.isdir(d):
                    return os.path.normpath(d)
        return self.out_root()

    def base_out_dir(self, folder):
        """日付フォルダを付ける前の、保存先の親。"""
        if self.inside.get() and folder:
            return os.path.join(folder, INSIDE_NAME)
        if self.outdir.get():
            return self.outdir.get()
        return os.path.join(self.out_root(), os.path.basename(folder.rstrip("\\/")))

    def out_dir_for(self, folder):
        """実際に保存する場所。日付ごとに分ける設定なら 20260926 を足す。"""
        base = self.base_out_dir(folder)
        if self.datefolder.get():
            return os.path.join(base, datetime.datetime.now().strftime("%Y%m%d"))
        return base

    def date_name(self):
        return datetime.datetime.now().strftime("%Y%m%d")

    def merge_base_dir(self, folder):
        """まとめた動画の保存先（日付フォルダを付ける前）。"""
        return self.merge_dir.get() or os.path.join(self.base_out_dir(folder), "まとめ")

    def merge_dest_for(self, folder):
        """まとめた動画を実際に入れる場所。日付ごとに分ける設定なら 20261024 を足す。"""
        base = self.merge_base_dir(folder)
        return os.path.join(base, self.date_name()) if self.datefolder.get() else base

    def scan_dirs_for(self, folder):
        """出来ている動画を探す場所（親＋その下の日付フォルダ）。"""
        base = self.base_out_dir(folder)
        dirs = [os.path.normpath(self.out_dir_for(folder)), os.path.normpath(base)]
        if os.path.isdir(base):
            for n in sorted(os.listdir(base)):
                p = os.path.join(base, n)
                if os.path.isdir(p) and re.fullmatch(r"\d{8}", n):
                    dirs.append(os.path.normpath(p))
        return list(dict.fromkeys(dirs))

    def update_outdir_note(self):
        """2つの保存先と、今回実際に入る場所（日付フォルダ込み）を表示する。"""
        folder = self.folder.get().rstrip("\\/")
        if self.inside.get():
            base = os.path.join(folder or "<画像フォルダ>", INSIDE_NAME)
            head = "画像フォルダの中: "
        elif self.outdir.get():
            base = self.outdir.get()
            head = ""
        else:
            name = os.path.basename(folder) or "<フォルダ名>"
            base = os.path.join(R.OUT_ROOT, name)
            head = "未設定（ホームフォルダの中）: "
        self.outdir_note.set(head + base)
        if self.merge_dir.get():
            mbase, mhead = self.merge_dir.get(), ""
        else:
            mbase, mhead = os.path.join(base, "まとめ"), "未設定（1本ずつの保存先の中）: "
        self.merge_note.set(mhead + mbase)
        day = self.date_name()
        if self.datefolder.get():
            self.where_note.set(f"今回の保存先 → 1本ずつ: {os.path.join(base, day)}\n"
                                f"　　　　　　　 まとめ　: {os.path.join(mbase, day)}")
        else:
            self.where_note.set(f"今回の保存先 → 1本ずつ: {base}\n"
                                f"　　　　　　　 まとめ　: {mbase}")

    def on_datefolder(self):
        self.update_outdir_note()
        self.save_settings()
        self.refresh_folder()
        self.write("日付ごとのフォルダ: "
                   + ("使う" if self.datefolder.get() else "使わない")
                   + f"  →  保存先 {self.out_dir_for(self.folder.get())}")

    def on_inside(self):
        self.update_outdir_note()
        self.save_settings()
        self.refresh_folder()       # 「作成済み」の色付けを保存先に合わせて読み直す
        self.write("保存先: " + self.out_dir_for(self.folder.get()))

    def pick_outdir(self):
        d = filedialog.askdirectory(title="動画の保存先を選んでください",
                                    initialdir=self.outdir.get() or self.out_root())
        if not d:
            return
        self.outdir.set(os.path.normpath(d))
        self.inside.set(False)        # 自分で選んだら、そちらを優先する
        self.update_outdir_note()
        self.save_settings()
        self.write(f"出力先を変更しました: {self.outdir.get()}")
        self.refresh_folder()      # 「作成済み」の色付けをやり直す

    def pick_merge_dir(self):
        """まとめた動画（つないだ4本を1本にしたもの）の保存先を選ぶ。"""
        d = filedialog.askdirectory(title="まとめた動画の保存先を選んでください",
                                    initialdir=self.merge_base_dir(self.folder.get()))
        if not d:
            return
        self.merge_dir.set(os.path.normpath(d))
        self.update_outdir_note()
        self.save_settings()
        self.write(f"まとめた動画の保存先: {self.merge_dest_for(self.folder.get())}")

    def reset_outdir(self):
        self.outdir.set("")
        self.inside.set(False)
        self.update_outdir_note()
        self.save_settings()
        self.write("1本ずつの保存先を未設定（ホームフォルダの中）に戻しました")
        self.refresh_folder()

    def clear_run_state(self):
        """1回の実行に関する情報をすべて捨てる（中止・完了のあと）。"""
        self.reset_progress()
        self.cur_job_id = None
        self.last_line = ""
        if self.active_name:   # 中止したときのオレンジを、作りかけ扱い（赤）に戻す
            self.paint_cell(self.active_name,
                            BG_DONE if self.active_name in self.done_names else BG_FAILED)
            self.active_name = None
        if self.stopfile:
            try:
                os.remove(self.stopfile)
            except Exception:
                pass
            self.stopfile = None
        if getattr(self, "stopafter", None):
            try:
                os.remove(self.stopafter)
            except Exception:
                pass
            self.stopafter = None
        self.stop_after_on = False
        self.bar_all["value"] = 0
        self.bar_one["value"] = 0
        self.overall_text.set("待機中")
        self.current_text.set("")

    # ---------- 画面 ----------
    def open_output(self):
        """今の設定どおりの保存先をエクスプローラーで開く。"""
        path = self.out_dir_for(self.folder.get())
        if not os.path.isdir(path):
            try:
                os.makedirs(path, exist_ok=True)
            except Exception:
                path = self.out_root() if os.path.isdir(self.out_root()) else R.BASE
        try:
            os.startfile(path)
            self.write(f"フォルダを開きました: {path}")
        except Exception as e:
            messagebox.showerror("エラー", f"フォルダを開けませんでした:\n{path}\n\n{e}")

    # ---------- 一括生成 ----------
