"""初回の準備画面: 場所を選ぶ → PC を調べる → ダウンロードと設置 → 試しに1本。"""
import os
import queue
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, scrolledtext, ttk

from h3studio import APP_NAME, installer
from h3studio.downloads import DownloadError, DownloadStopped
from h3studio.installer import InstallError
from h3studio.paths import Home, lang_path, remember_home, suggest_home
from h3studio.scripts import h3s_i18n as I
from h3studio.scripts import h3s_names as NM
from h3studio.scripts.h3s_i18n import N_, _
from h3studio.ui.fonts import apply_fonts, ui_font
from h3studio.util import fmt_mmss


class SetupWindow:
    CLOSE_WAIT = 30.0            # ×で閉じるとき、作業が止まるのを待つ長さ（秒）

    def __init__(self, root, home_dir=None, check_fn=installer.check_pc,
                 install_fn=installer.run_install, trial_fn=installer.trial_with_server):
        self.root = root
        self.check_fn, self.install_fn, self.trial_fn = check_fn, install_fn, trial_fn
        self.result = None
        self.running = False
        self.finished = False
        self.stop_event = threading.Event()
        self.q = queue.Queue()
        self.dir_var = tk.StringVar(value=home_dir or suggest_home())
        self.state_text = tk.StringVar(value="")
        self.state_msg = None       # 状態の欄の文言（言語を変えて作り直すときに訳し直す）
        self.step_text = tk.StringVar(value="")
        self.detail_text = tk.StringVar(value="")
        self.t0 = None
        self.base_done = None       # 今回の開始時点で、すでに取れていた量
        self.thread = None
        self.closing = False
        self.close_deadline = 0.0
        self.log_lines = []
        self.place_hint = None
        self.upgrade = bool(home_dir) and os.path.isdir(home_dir) and installer.is_upgrade(Home(home_dir))
        if self.upgrade:
            self.home = Home(home_dir)
        root.geometry("760x620+40+20")
        self.build()
        self.root.after(100, self.poll)

    # ---------- 画面 ----------
    def build(self):
        self.root.title(_("{app} — はじめの準備", app=_(APP_NAME)))
        pad = {"padx": 12, "pady": 6}
        top = ttk.Frame(self.root)
        top.pack(fill="x", padx=12, pady=(8, 0))
        ttk.Label(top, text=_("言語 / Language")).pack(side="left")
        names = [name for code, name in I.LANGUAGES]
        self.lang_cb = ttk.Combobox(top, values=names, state="readonly", width=12)
        self.lang_cb.set(dict(I.LANGUAGES)[I.current_language()])
        self.lang_cb.pack(side="left", padx=6)
        self.lang_cb.bind("<<ComboboxSelected>>", lambda e: self.change_language(
            I.LANGUAGES[self.lang_cb.current()][0]))
        self.lang_cb.bind("<MouseWheel>", lambda e: "break")     # ホイールで言語が変わらないように
        if self.running:
            self.lang_cb.configure(state="disabled")
        if self.upgrade:
            ttk.Label(self.root, text=_("{app} を新しくします", app=_(APP_NAME)),
                      font=ui_font(13, bold=True)).pack(anchor="w", **pad)
            ttk.Label(self.root, justify="left", wraplength=720, text=_(
                "v1.2 では高速モードが使えるようになりました。そのために ComfyUI を新しくし、部品を足します。\n"
                "ダウンロードは約 {gb:.1f}GB、ディスクの空きは約 {need}GB 要ります。"
                "今のモデル（約40GB）はそのまま使います。",
                gb=installer.download_gb(self.home), need=installer.need_disk_gb(self.home))).pack(
                anchor="w", padx=12)
        else:
            ttk.Label(self.root, text=_("{app} を使う準備をします", app=_(APP_NAME)),
                      font=ui_font(13, bold=True)).pack(
                anchor="w", **pad)
            ttk.Label(self.root, justify="left", text=(
                _("動画を作るための ComfyUI と MiniMax H3 のモデル（合わせて約50GB）を、"
                  "下のフォルダにダウンロードして置きます。\n"
                  "回線によっては数時間かかります。途中で止めても、次は続きから取ります。"))).pack(
                anchor="w", padx=12)

            row = ttk.Frame(self.root)
            row.pack(fill="x", **pad)
            ttk.Label(row, text=_("置き場所")).pack(side="left")
            ttk.Entry(row, textvariable=self.dir_var).pack(side="left", fill="x", expand=True, padx=6)
            ttk.Button(row, text=_("選ぶ…"), command=self.pick_dir).pack(side="left")
            ttk.Button(row, text=_("PCを調べる"), command=self.do_check).pack(side="left", padx=(6, 0))
            self.place_hint = ttk.Label(self.root, foreground="gray", justify="left", text=(
                _("外付けのハードディスクより、PC の中の SSD に置くと、動画づくりが速くなります"
                  "（モデルの読み込みが速いため）。")))
            self.place_hint.pack(anchor="w", padx=12)

        self.tree = ttk.Treeview(self.root, columns=("value", "ok"), height=3)
        self.tree.heading("#0", text=_("項目"))
        self.tree.heading("value", text=_("このPC"))
        self.tree.heading("ok", text=_("判定"))
        self.tree.column("#0", width=160)
        self.tree.column("value", width=420)
        self.tree.column("ok", width=80, anchor="center")
        self.tree.tag_configure("bad", foreground="#c62828")
        if not self.upgrade:
            self.tree.pack(fill="x", padx=12)
        self.advice = ttk.Label(self.root, text="", foreground="#c62828", justify="left",
                                wraplength=720)
        if not self.upgrade:
            self.advice.pack(anchor="w", padx=12, pady=(4, 0))

        prog = ttk.LabelFrame(self.root, text=_("進み具合"))
        prog.pack(fill="x", **pad)
        ttk.Label(prog, textvariable=self.step_text, font=ui_font(10, bold=True)).pack(anchor="w", padx=8)
        self.bar_all = ttk.Progressbar(prog, maximum=100)
        self.bar_all.pack(fill="x", padx=8, pady=(4, 2))
        self.bar_one = ttk.Progressbar(prog, maximum=100)
        self.bar_one.pack(fill="x", padx=8, pady=(0, 2))
        ttk.Label(prog, textvariable=self.detail_text, foreground="gray").pack(anchor="w", padx=8)
        ttk.Label(prog, textvariable=self.state_text, foreground="#1f5fa8", justify="left",
                  wraplength=700).pack(anchor="w", padx=8, pady=(2, 6))

        btns = ttk.Frame(self.root)
        btns.pack(fill="x", **pad)
        self.start_btn = ttk.Button(btns, text=_("準備を始める"), state="disabled",
                                    command=self.do_start)
        self.start_btn.pack(side="left")
        self.stop_btn = ttk.Button(btns, text=_("止める"), state="disabled", command=self.do_stop)
        self.stop_btn.pack(side="left", padx=6)
        self.finish_btn = ttk.Button(btns, text=_("使い始める"), state="disabled", command=self.finish)
        self.finish_btn.pack(side="right")

        self.log = scrolledtext.ScrolledText(self.root, height=8, state="disabled",
                                             font=("Consolas", 9))
        self.log.pack(fill="both", expand=True, **pad)

        # 言語を変えて作り直したときも、今までの状態に戻す
        home = getattr(self, "home", None)
        have_checks = getattr(self, "checks", None) is not None
        if self.upgrade:
            self.start_btn.configure(text=_("始める"))
        else:
            self.start_btn.configure(text=_("続きから始める") if home else _("準備を始める"))
        if self.running:
            self.start_btn.configure(state="disabled")
            self.stop_btn.configure(state="normal")
        elif (have_checks or home) and not self.finished:
            self.start_btn.configure(state="normal")
        if self.finished:
            self.finish_btn.configure(state="normal")
        if self.state_msg:
            self.set_state(self.state_msg[0], **self.state_msg[1])
        if have_checks:
            self.show_checks()
        if self.log_lines:
            self.log.configure(state="normal")
            self.log.insert("end", "\n".join(self.log_lines) + "\n")
            self.log.see("end")
            self.log.configure(state="disabled")

    def change_language(self, code):
        """準備画面の言語を変えて、その場で作り直す（まだ何も始まっていないとき）。"""
        if self.running or code == I.current_language():
            return
        I.write_language_file(lang_path(), code)
        I.set_language(code)
        apply_fonts(self.root)
        for w in self.root.winfo_children():
            w.destroy()
        self.build()

    def set_state(self, text, **kw):
        """状態の欄に出す。文言（日本語のキー）を覚えておき、言語を変えたときに訳し直す。"""
        self.state_msg = (text, kw)
        self.state_text.set(_(text, **kw))

    def write(self, text):
        self.log_lines.append(text)
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")
        home = getattr(self, "home", None)
        if home:                     # 問い合わせのときに見られるよう、ファイルにも残す
            try:
                with open(os.path.join(home.logs, "setup.log"), "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            except OSError:
                pass

    def pick_dir(self):
        d = filedialog.askdirectory(parent=self.root, title=_("置き場所の親フォルダを選ぶ"))
        if d:
            self.dir_var.set(os.path.join(os.path.normpath(d), NM.HOME_DIR_SUGGEST))

    # ---------- 調べる ----------
    def do_check(self):
        self.checks = self.check_fn(self.dir_var.get())
        self.show_checks()
        self.start_btn.configure(state="normal")

    def show_checks(self):
        self.tree.delete(*self.tree.get_children())
        for c in self.checks:
            self.tree.insert("", "end", text=c.show_name(), tags=() if c.ok else ("bad",),
                             values=(c.show_value(), "OK" if c.ok else _("不足（動かない可能性が高い）")))
        self.advice.configure(text="\n".join(
            _("・{name}: 動かない可能性が高いです。{advice}", name=c.show_name(),
              advice=c.show_advice())
            for c in self.checks if not c.ok))

    # ---------- 準備 ----------
    def do_start(self):
        if self.running:
            return
        bad = [c for c in getattr(self, "checks", []) if not c.ok]
        if bad and not messagebox.askyesno(
                _("確認"),
                _("このPCでは動かない可能性が高いです。\n\n{items}\n\nそれでも準備を始めますか？",
                  items="\n".join(_("・{name}: {advice}", name=c.show_name(), advice=c.show_advice())
                                  for c in bad)),
                parent=self.root):
            return
        home = self.home if self.upgrade else Home(self.dir_var.get())
        if getattr(self, "home", None) is None and not messagebox.askyesno(
                _("置き場所の確認"),
                _("ここに約50GBを置きます。\n\n{root}\n\n"
                  "外付けのハードディスクより、PC の中の SSD に置くと動画づくりが速くなります。\n"
                  "別の場所にするときは「いいえ」を押して、置き場所を選び直してください。\n\n"
                  "この場所で準備を始めますか？", root=home.root), parent=self.root):
            return
        try:
            home.ensure_dirs()
        except OSError as e:
            messagebox.showerror(_("エラー"), _("フォルダを作れませんでした:\n{root}\n\n{e}",
                                              root=home.root, e=e), parent=self.root)
            return
        remember_home(home.root)
        self.home = home
        self.running = True
        self.stop_event.clear()
        self.t0 = time.time()
        self.base_done = None
        self.start_btn.configure(state="disabled", text=_("続きから始める"))
        self.lang_cb.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.set_state(N_("準備しています…"))
        self.thread = threading.Thread(target=self.work, args=(home,), daemon=True)
        self.thread.start()

    def emit(self, *event):
        self.q.put(event)

    def work(self, home):
        try:
            self.install_fn(home, self.emit, self.stop_event.is_set)
            installer.deploy_scripts(home)
            self.trial_fn(home, self.emit, self.stop_event.is_set)
            self.emit("finished")
        except DownloadStopped:
            self.emit("stopped")
        except (DownloadError, InstallError) as e:
            self.emit("error", str(e))
        except Exception as e:     # 想定外も画面に出す（無反応に見せない）
            self.emit("error", _("思わぬエラーが起きました: {e}", e=e))

    def do_stop(self):
        self.stop_event.set()
        self.stop_btn.configure(state="disabled")
        self.set_state(N_("止めています…"))

    def poll(self):
        try:
            while True:
                self.handle(self.q.get_nowait())
        except queue.Empty:
            pass
        try:
            self.root.after(100, self.poll)
        except tk.TclError:
            pass

    def handle(self, ev):
        kind = ev[0]
        if kind == "step":
            self.step_text.set(ev[1])
            self.bar_one["value"] = 0
            self.write(ev[1])
        elif kind == "progress":
            all_done, all_total, one_done, one_total = ev[1:]
            if all_total:
                self.bar_all["value"] = all_done * 100 / all_total
                if self.base_done is None:
                    self.base_done = all_done
                spent = time.time() - self.t0
                new = all_done - self.base_done      # 今回新しく取れた分だけで速さを出す
                if new > 0 and spent > 5:
                    left = spent * (all_total - all_done) / new
                    self.detail_text.set(_("{done:.1f} / {total:.1f}GB　残り 約{left}",
                                           done=all_done / 1024 ** 3, total=all_total / 1024 ** 3,
                                           left=fmt_mmss(left)))
            if one_total:
                self.bar_one["value"] = one_done * 100 / one_total
        elif kind == "verify":
            self.bar_one["value"] = ev[1] * 100 / max(1, ev[2])
            self.detail_text.set(_("ファイルが壊れていないか確かめています…"))
        elif kind == "status":
            self.state_text.set(ev[1])          # 経過の表示だけ。ログ欄には足さない
        elif kind == "line":
            self.write(ev[1])
        elif kind in ("finished", "stopped", "error"):
            self.running = False
            self.stop_btn.configure(state="disabled")
            self.lang_cb.configure(state="readonly")
            if kind == "finished":
                self.finished = True
                self.bar_all["value"] = 100
                self.set_state(N_("準備ができました。「使い始める」を押してください。"))
                self.finish_btn.configure(state="normal")
            elif kind == "stopped":
                self.set_state(N_("止めました。「続きから始める」で再開できます。"))
                self.start_btn.configure(state="normal")
            else:
                log_path = os.path.join(self.home.logs, "setup.log")
                self.set_state(N_("{err}\n「続きから始める」でもう一度試せます。\n詳しくは {log} を見てください。"),
                               err=ev[1], log=log_path)     # err は発生時に訳した文（そのまま出し直す）
                self.write(_("エラー: {err}", err=ev[1]))
                self.start_btn.configure(state="normal")

    def request_close(self):
        """×ボタン。準備中なら、作業が止まる（ComfyUIも片付く）のを待ってから閉じる。"""
        if self.closing:
            return
        if self.running:
            if not messagebox.askyesno(
                    _("確認"), _("準備の途中です。止めて閉じますか？（次は続きから始められます）"),
                    parent=self.root):
                return
            self.closing = True
            self.stop_event.set()
            for b in (self.start_btn, self.stop_btn, self.finish_btn):
                b.configure(state="disabled")
            self.set_state(N_("止めています…（止まったら閉じます）"))
            self.close_deadline = time.time() + self.CLOSE_WAIT
            self.wait_close()
        else:
            self.stop_event.set()
            self.root.destroy()

    def wait_close(self):
        """作業が止まるのを待って閉じる。CLOSE_WAIT 秒たっても止まらなければ、そのまま閉じる
        （作業のスレッドは道連れで終わり、ComfyUI はジョブオブジェクトで一緒に終わる）。"""
        if (self.thread is not None and self.thread.is_alive()
                and time.time() < self.close_deadline):
            self.root.after(100, self.wait_close)
        else:
            self.root.destroy()

    def finish(self):
        self.result = self.home
        self.root.destroy()


def run_setup(home_dir=None):
    root = tk.Tk()
    apply_fonts(root)
    try:
        ttk.Style().theme_use("vista")
    except tk.TclError:
        pass
    w = SetupWindow(root, home_dir)

    root.protocol("WM_DELETE_WINDOW", w.request_close)
    root.mainloop()
    return w.result
