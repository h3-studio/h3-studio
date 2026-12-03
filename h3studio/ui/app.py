"""H3 動画スタジオの画面本体。各機能は mixin_*.py に分けてある。"""
import datetime
import glob
import json
import os
import queue
import subprocess
import threading
import time
import tkinter as tk
import traceback
from tkinter import filedialog, messagebox, scrolledtext, ttk

from h3studio import APP_NAME, VERSION
from h3studio import runtime as R
from h3studio.comfy_server import local_open
from h3studio.notify import notify
from h3studio.ui.constants import *  # noqa: F401,F403
from h3studio.ui.mixin_folder import FolderMixin
from h3studio.ui.mixin_output import OutputMixin
from h3studio.ui.mixin_prompts import PromptMixin
from h3studio.ui.mixin_ratings import RatingMixin
from h3studio.ui.mixin_run import RunMixin
from h3studio.ui.prompt_boxes import PromptBoxes
from h3studio.util import first_number, fmt_mmss, frame_count, natural_key


class App(OutputMixin, FolderMixin, PromptMixin, RatingMixin, RunMixin):
    def __init__(self, root, server=None):
        self.server = server
        self.root = root
        root.title(f"{APP_NAME} {VERSION}")
        # 画面に収まる範囲で、全部の欄が潰れずに見える大きさで開く
        sh = root.winfo_screenheight()
        root.geometry(f"960x{max(720, min(1360, sh - 80))}+20+10")
        self.proc = None
        self.msgs = queue.Queue()
        self.last_line = ""
        self.thumb_images = []   # PhotoImage は参照を持っていないと消える
        self.thumb_token = 0     # フォルダを切り替えたとき古い読み込みを捨てる印
        self.cur_job_id = None   # 今 ComfyUI で作っている1本の番号
        self.stopfile = None     # 中止の合図に使うファイル
        self.stopafter = None    # 「この1本で停止」の合図に使うファイル
        self.stop_after_on = False
        self.windows = {}        # 別窓を二重に開かないための控え
        self.thumb_cells = {}    # ファイル名 → (枠, 画像, チェック) の部品
        self.active_name = None  # 今つくっている画像
        self.done_names = set()  # 動画が出来ている画像
        self.rating_counts = {}  # 画像名 → (○の数, ×の数)
        self.rating_labels = {}  # 画像名 → 評価を出すラベル
        self.use_vars = {}       # ファイル名 → 使う/使わない のチェック（フォルダ内の全画像）
        self.ordered_names = []  # 処理される順に並べた画像名
        self.anchor_name = None  # 最後にチェックを操作した画像（範囲指定の基準）
        self.skipped = set()     # skip.txt から読んだ、使わないファイル名（小文字）
        self.folder = tk.StringVar()
        self.mp = tk.StringVar(value="0.4 (標準)")
        self.seconds = tk.StringVar(value="5")
        self.steps = tk.StringVar(value="20 (標準)")
        self.silent = tk.BooleanVar(value=False)
        self.vary_seed = tk.BooleanVar(value=False)
        self.chain = tk.BooleanVar(value=False)      # 前の動画の最後の場面から次を作る
        self.auto_merge = tk.BooleanVar(value=True)  # つないだ動画を終わったら自動でまとめる
        self.run_chain = False                       # 今回の実行が「つなげて作る」だったか
        self.show_thumbs = tk.BooleanVar(value=True)  # 画像のサムネイルを表示するか
        self.default_root = tk.StringVar(value="")    # （旧）既定の保存先。読み込み時に出力先へ移す
        self.merge_dir = tk.StringVar(value="")       # まとめた動画の保存先（空なら 1本ずつの保存先\\まとめ）
        self.merge_note = tk.StringVar(value="")
        self.where_note = tk.StringVar(value="")
        self.translate = tk.BooleanVar(value=False)  # 作る前に日本語を英語に訳す（既定オフ）
        self.suffix = tk.StringVar(value="")         # 全部のプロンプトの末尾に足す文（共通）
        self.use_suffix = tk.BooleanVar(value=True)  # 末尾に足すか
        self.aborted = False                         # 今回の実行を「中止」で止めたか
        self.translating = False                     # 訳している最中（二重に始めない）
        self.count = tk.StringVar(value="1")        # 何組作るか（1組＝プロンプトを1つずつ全部）
        self.total = tk.StringVar(value="1")        # 画面に出す「1枚あたりの合計本数」
        self.outdir = tk.StringVar(value="")        # 空なら既定の場所
        self.datefolder = tk.BooleanVar(value=True)  # 日付ごとにフォルダを分ける
        self.inside = tk.BooleanVar(value=True)      # 画像フォルダの中に「動画」を作る
        self.outdir_note = tk.StringVar(value="")
        self.status = tk.StringVar(value="確認中…")
        self.overall_text = tk.StringVar(value="待機中")
        self.eta_text = tk.StringVar(value="")
        self.current_text = tk.StringVar(value="")
        self.reset_progress()
        self.saved_prompts = []      # 前回閉じたときの枠の中身
        self.load_settings()
        self.build_menu()
        self.build()
        self.update_outdir_note()
        self.restore_last_session()
        self.root.after(200, self.pump)
        self.root.after(300, self.check_server)
        self.root.after(1000, self.tick)
        # ウィンドウアプリはエラーの出力先が無く、失敗しても「無反応」に見えてしまう。
        # 画面に出して分かるようにする。
        self.root.report_callback_exception = self.on_tk_error
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.root.bind_all("<Control-v>", self.on_ctrl_v)
        self.root.bind_all("<Control-V>", self.on_ctrl_v)

    def make_window(self, key, title, size):
        """別窓を開く。すでに開いていれば前面に出すだけにする。

        そのまま Toplevel を作ると本体の裏に隠れてしまい、
        「ボタンを押しても何も起こらない」ように見えるため、
        本体の中央に出して必ず手前へ持ち上げる。
        """
        old = self.windows.get(key)
        if old is not None:
            try:
                if old.winfo_exists():
                    old.deiconify()
                    old.lift()
                    old.focus_force()
                    return None
            except Exception:
                pass
        w, h = size
        self.root.update_idletasks()
        x = self.root.winfo_rootx() + max(0, (self.root.winfo_width() - w) // 2)
        y = self.root.winfo_rooty() + 80
        win = tk.Toplevel(self.root)
        win.title(title)
        win.geometry(f"{w}x{h}+{max(0, x)}+{max(0, y)}")
        win.transient(self.root)
        win.lift()
        win.attributes("-topmost", True)
        win.after(400, lambda: win.winfo_exists() and win.attributes("-topmost", False))
        win.focus_force()
        self.windows[key] = win
        return win

    def on_tk_error(self, exc, val, tb):
        detail = "".join(traceback.format_exception(exc, val, tb))
        try:
            self.write("エラーが起きました: " + str(val))
            for line in detail.strip().splitlines()[-6:]:
                self.write("    " + line)
        except Exception:
            pass
        messagebox.showerror("エラー", f"{val}\n\n詳しい内容は下のログに出ています。")
        try:
            with open(os.path.join(R.LOGS, "studio.log"), "a", encoding="utf-8") as f:
                f.write(f"{datetime.datetime.now():%Y-%m-%d %H:%M:%S}\n")
                f.write("".join(traceback.format_exception(exc, val, tb)) + "\n")
        except Exception:
            pass

    def reset_progress(self):
        self.total_jobs = 0
        self.done_jobs = 0
        self.cur_index = 0
        self.cur_start = None
        self.durations = []
        self.models_warm = False      # このアプリで1本作り終えたか（モデルが読み込み済みか）
        self.run_start = None

    def update_sec_note(self):
        """選んだ秒数が実際に何秒になるかを横に出す（17フレーム単位に切り上がるため）。"""
        try:
            n = frame_count(self.seconds.get())
            self.sec_note.configure(text=f"→ 実際は {n / 24:.1f}秒")
        except Exception:
            self.sec_note.configure(text="")

    # ---------- 画面 ----------
    def build(self):
        pad = {"padx": 8, "pady": 4}

        top = ttk.Frame(self.root)
        top.pack(fill="x", **pad)
        ttk.Label(top, text="ComfyUI:").pack(side="left")
        self.status_label = ttk.Label(top, textvariable=self.status, foreground="gray")
        self.status_label.pack(side="left", padx=(4, 12))

        box = ttk.LabelFrame(self.root, text="1. 画像の入ったフォルダ")
        box.pack(fill="x", **pad)
        row = ttk.Frame(box)
        row.pack(fill="x", padx=8, pady=6)
        ttk.Entry(row, textvariable=self.folder).pack(side="left", fill="x", expand=True)
        ttk.Button(row, text="画像から選ぶ…", command=self.pick_by_image).pack(side="left",
                                                                                padx=4)
        ttk.Button(row, text="フォルダで選ぶ…", command=self.pick_folder).pack(side="left")
        ttk.Button(row, text="画像を貼り付ける", command=self.paste_images).pack(side="left",
                                                                                  padx=4)
        ttk.Checkbutton(row, text="サムネイル表示", variable=self.show_thumbs,
                        command=self.on_show_thumbs).pack(side="left", padx=(4, 0))

        row2 = ttk.Frame(box)
        row2.pack(fill="x", padx=8)
        self.count_label = ttk.Label(row2, text="フォルダを選ぶと中身を表示します",
                                     foreground="gray")
        self.count_label.pack(side="left")
        for txt, col in (("■生成中", BG_ACTIVE), ("■作成済み", BG_DONE),
                         ("■飛ばした/失敗", BG_FAILED)):
            tk.Label(row2, text=txt, fg=col, bg=self.root.cget("bg")).pack(side="left", padx=(8, 0))
        ttk.Button(row2, text="これ以前使う", width=12,
                   command=lambda: self.range_use("before")).pack(side="right")
        ttk.Button(row2, text="これ以降使う", width=12,
                   command=lambda: self.range_use("after")).pack(side="right", padx=4)
        ttk.Button(row2, text="すべて外す", width=10,
                   command=lambda: self.check_all(False)).pack(side="right", padx=(12, 4))
        ttk.Button(row2, text="すべて使う", width=10,
                   command=lambda: self.check_all(True)).pack(side="right")

        strip = ttk.Frame(box)
        self.thumb_strip = strip
        if self.show_thumbs.get():
            strip.pack(fill="x", padx=8, pady=(2, 8))
        self.thumb_canvas = tk.Canvas(strip, height=THUMB_AREA, highlightthickness=0,
                                      background="#fafafa")
        self.thumb_canvas.pack(side="top", fill="x")
        sb = ttk.Scrollbar(strip, orient="horizontal", command=self.thumb_canvas.xview)
        sb.pack(side="top", fill="x")
        self.thumb_canvas.configure(xscrollcommand=sb.set)
        self.thumb_frame = ttk.Frame(self.thumb_canvas)
        self.thumb_canvas.create_window((0, 0), window=self.thumb_frame, anchor="nw")
        self.thumb_frame.bind("<Configure>", lambda e: self.thumb_canvas.configure(
            scrollregion=self.thumb_canvas.bbox("all")))
        # ホイールで横スクロール
        self.thumb_canvas.bind("<MouseWheel>", lambda e: self.thumb_canvas.xview_scroll(
            -1 if e.delta > 0 else 1, "units"))

        box2 = ttk.LabelFrame(self.root, text="2. プロンプト（枠1つ＝プロンプト1つ。"
                                              "1枚の画像ごとに、上の枠から順に全部作ります）")
        box2.pack(fill="both", expand=True, **pad)
        r2 = ttk.Frame(box2)
        r2.pack(side="bottom", fill="x", padx=8, pady=(0, 6))
        rs = ttk.Frame(box2)            # 全部のプロンプトに共通の文（枠の下・ボタンの上）
        rs.pack(side="bottom", fill="x", padx=8, pady=(2, 4))
        ttk.Checkbutton(rs, text="全部のプロンプトの末尾に足す文（共通）", variable=self.use_suffix,
                        command=self.save_settings).pack(side="left")
        self.suffix_entry = ttk.Entry(rs, textvariable=self.suffix)
        self.suffix_entry.pack(side="left", fill="x", expand=True, padx=(6, 0))
        self.suffix_entry.bind("<FocusOut>", lambda e: self.save_settings())
        self.pbox = PromptBoxes(box2, self.update_plan)
        ttk.Button(r2, text="＋ 枠を追加", command=self.pbox.add_box).pack(side="left")
        self.pbox.undo_btn = ttk.Button(r2, text="元に戻す", state="disabled",
                                        command=self.undo_prompts)
        self.pbox.undo_btn.pack(side="left", padx=6)
        ttk.Label(r2, text="フォルダの prompts.txt に保存されます",
                  foreground="gray").pack(side="left")
        ttk.Button(r2, text="プロンプトをクリア", command=self.clear_prompts).pack(side="right")
        ttk.Button(r2, text="プロンプトを追加…", command=self.open_library).pack(
            side="right", padx=6)
        ttk.Button(r2, text="保存する", command=self.save_prompts_now).pack(side="right")

        box3 = ttk.LabelFrame(self.root, text="3. 設定")
        box3.pack(fill="x", **pad)
        g = ttk.Frame(box3)
        g.pack(fill="x", padx=8, pady=6)
        ttk.Label(g, text="大きさ").grid(row=0, column=0, sticky="w")
        ttk.Combobox(g, textvariable=self.mp, values=MP_CHOICES, width=16,
                     state="readonly").grid(row=0, column=1, padx=(4, 16))
        ttk.Label(g, text="秒数").grid(row=0, column=2, sticky="w")
        cb = ttk.Combobox(g, textvariable=self.seconds, values=SEC_CHOICES, width=6,
                          state="readonly")
        cb.grid(row=0, column=3, padx=(4, 2))
        self.sec_note = ttk.Label(g, text="", foreground="gray", width=12)
        self.sec_note.grid(row=0, column=4, sticky="w", padx=(0, 10))
        cb.bind("<<ComboboxSelected>>", lambda e: self.update_sec_note())
        self.update_sec_note()
        ttk.Label(g, text="品質(ステップ)").grid(row=0, column=5, sticky="w")
        ttk.Combobox(g, textvariable=self.steps, values=STEP_CHOICES, width=12,
                     state="readonly").grid(row=0, column=6, padx=(4, 16))
        ttk.Checkbutton(g, text="音声なしで保存", variable=self.silent).grid(
            row=1, column=1, sticky="w", pady=4)
        ttk.Checkbutton(g, text="プロンプトごとに別のseed", variable=self.vary_seed).grid(
            row=1, column=3, columnspan=2, sticky="w", pady=4)
        ttk.Checkbutton(g, text="つなげて作る（プロンプト2からは、前の動画の最後の場面を元に作る）",
                        variable=self.chain, command=self.on_chain).grid(
            row=2, column=1, columnspan=6, sticky="w")
        self.auto_merge_cb = ttk.Checkbutton(
            g, text="1枚の画像の分ができるたびに、つないだ動画を1本にまとめる（下の「まとめた動画」の保存先へ）",
            variable=self.auto_merge)
        self.auto_merge_cb.grid(row=3, column=1, columnspan=6, sticky="w", padx=(20, 0))
        ttk.Checkbutton(g, text="作る前に日本語を英語に訳す（インターネットの無料翻訳を使います）",
                        variable=self.translate, command=self.save_settings).grid(
            row=4, column=1, columnspan=6, sticky="w", pady=(4, 0))
        ttk.Label(g, text="英語で書くと、書いた通りの動画になりやすくなります",
                  foreground="gray").grid(row=5, column=1, columnspan=6, sticky="w",
                                             padx=(20, 0))
        self.on_chain()

        row5 = ttk.Frame(box3)
        row5.pack(fill="x", padx=8, pady=(0, 4))
        ttk.Label(row5, text="1枚の画像から").pack(side="left")
        # 選べるのはプロンプトの数の倍数だけ（プロンプト3つなら 3・6・9…）
        self.total_cb = ttk.Combobox(row5, textvariable=self.total, values=COUNT_CHOICES,
                                     width=4, state="readonly")
        self.total_cb.pack(side="left", padx=4)
        self.total_cb.bind("<<ComboboxSelected>>", lambda e: self.on_total())
        self.count_note = ttk.Label(row5, text="本作る", foreground="gray")
        self.count_note.pack(side="left")
        self.count.trace_add("write", lambda *a: self.update_plan())
        self.plan_note = ttk.Label(row5, text="", foreground="gray")
        self.plan_note.pack(side="right")

        row7 = ttk.Frame(box3)
        row7.pack(fill="x", padx=8, pady=(0, 2))
        ttk.Checkbutton(row7, text=f"選んだ画像フォルダの中に「{INSIDE_NAME}」フォルダを作って保存する",
                        variable=self.inside, command=self.on_inside).pack(side="left")
        ttk.Label(row7, text="（外すと、下の「まとめる前の動画」の保存先へ）",
                  foreground="gray").pack(side="left")

        dirs = ttk.Frame(box3)
        dirs.pack(fill="x", padx=8, pady=(0, 2))
        dirs.columnconfigure(1, weight=1)
        ttk.Label(dirs, text="まとめる前の動画（1本ずつ）").grid(row=0, column=0, sticky="w")
        ttk.Entry(dirs, textvariable=self.outdir_note, state="readonly").grid(
            row=0, column=1, sticky="ew", padx=6, pady=2)
        ttk.Button(dirs, text="選ぶ…", command=self.pick_outdir).grid(row=0, column=2)
        ttk.Label(dirs, text="まとめた動画（つないで1本）").grid(row=1, column=0, sticky="w")
        ttk.Entry(dirs, textvariable=self.merge_note, state="readonly").grid(
            row=1, column=1, sticky="ew", padx=6, pady=2)
        ttk.Button(dirs, text="選ぶ…", command=self.pick_merge_dir).grid(row=1, column=2)

        row4 = ttk.Frame(box3)
        row4.pack(fill="x", padx=8, pady=(0, 2))
        ttk.Checkbutton(row4, text="日付ごとにフォルダを分ける（どちらの保存先にも、その下に日付のフォルダを作る）",
                        variable=self.datefolder,
                        command=self.on_datefolder).pack(side="left")
        row8 = ttk.Frame(box3)
        row8.pack(fill="x", padx=8, pady=(0, 6))
        ttk.Label(row8, textvariable=self.where_note, foreground="#1f5fa8",
                  justify="left").pack(side="left")

        r3 = ttk.Frame(self.root)
        r3.pack(fill="x", **pad)
        self.run_btn = ttk.Button(r3, text="動画を作る", command=self.start_batch)
        self.run_btn.pack(side="left")
        self.stop_btn = ttk.Button(r3, text="中止", command=self.stop_batch, state="disabled")
        self.stop_btn.pack(side="left", padx=6)
        self.skip_btn = ttk.Button(r3, text="次の動画", command=self.skip_current,
                                   state="disabled")
        self.skip_btn.pack(side="left")
        # 今の1本は最後まで作って、そこで止まる（もう一度押すと取り消し）
        self.after_btn = ttk.Button(r3, text="この1本で停止", command=self.toggle_stop_after,
                                    state="disabled")
        self.after_btn.pack(side="left", padx=(6, 0))
        ttk.Button(r3, text="出来た動画を見る…", command=self.open_videos).pack(
            side="left", padx=6)
        ttk.Button(r3, text="評価の集計…", command=self.open_stats).pack(side="left")
        ttk.Button(r3, text="出力フォルダを開く", command=self.open_output).pack(side="left")
        ttk.Button(r3, text="動画を繋げる", command=self.join_videos).pack(side="right")
        ttk.Button(r3, text="つないだ動画をまとめる", command=self.join_chains).pack(
            side="right", padx=(6, 0))
        ttk.Button(r3, text="音を消す", command=self.strip_audio).pack(side="right", padx=6)

        # ---- 進み具合 ----
        prog = ttk.LabelFrame(self.root, text="進み具合")
        prog.pack(fill="x", **pad)
        inner = ttk.Frame(prog)
        inner.pack(fill="x", padx=8, pady=6)
        inner.columnconfigure(1, weight=1)

        ttk.Label(inner, text="全体").grid(row=0, column=0, sticky="w")
        self.bar_all = ttk.Progressbar(inner, mode="determinate", maximum=100)
        self.bar_all.grid(row=0, column=1, sticky="ew", padx=8)
        ttk.Label(inner, textvariable=self.overall_text, width=22).grid(row=0, column=2, sticky="w")

        ttk.Label(inner, text="今の1本").grid(row=1, column=0, sticky="w", pady=(6, 0))
        self.bar_one = ttk.Progressbar(inner, mode="determinate", maximum=100)
        self.bar_one.grid(row=1, column=1, sticky="ew", padx=8, pady=(6, 0))
        ttk.Label(inner, textvariable=self.current_text, width=22).grid(
            row=1, column=2, sticky="w", pady=(6, 0))

        self.eta_label = ttk.Label(prog, textvariable=self.eta_text, font=("", 10, "bold"))
        self.eta_label.pack(anchor="w", padx=8, pady=(0, 6))

        self.log = scrolledtext.ScrolledText(self.root, height=7, state="disabled",
                                             font=("Consolas", 9))
        self.log.pack(fill="x", **pad)

    def build_menu(self):
        bar = tk.Menu(self.root)
        m = tk.Menu(bar, tearoff=0)
        m.add_command(label="ログのフォルダを開く", command=lambda: os.startfile(R.LOGS))
        m.add_command(label="データのフォルダを開く", command=lambda: os.startfile(R.HOME.data))
        m.add_separator()
        m.add_command(label="バージョン情報", command=lambda: messagebox.showinfo(
            "バージョン情報",
            f"{APP_NAME} {VERSION}\n\n動画の生成には MiniMax H3（MiniMax H3 Community License）"
            f"と ComfyUI を使っています。\nホームフォルダ: {R.BASE}"))
        bar.add_cascade(label="ヘルプ", menu=m)
        self.root.configure(menu=bar)

    # ---------- 設定の保存 ----------
    def load_settings(self):
        try:
            d = json.load(open(R.SETTINGS, encoding="utf-8"))
        except Exception:
            return
        self.folder.set(d.get("folder", ""))
        self.saved_prompts = [x for x in d.get("prompts", []) if isinstance(x, str) and x.strip()]
        self.translate.set(d.get("translate", False))
        self.suffix.set(d.get("suffix", ""))
        self.use_suffix.set(d.get("use_suffix", True))
        self.mp.set(d.get("mp", self.mp.get()))
        self.seconds.set(d.get("seconds", self.seconds.get()))
        self.steps.set(d.get("steps", self.steps.get()))
        self.silent.set(d.get("silent", False))
        self.vary_seed.set(d.get("vary_seed", False))
        self.chain.set(d.get("chain", False))
        self.auto_merge.set(d.get("auto_merge", True))
        self.show_thumbs.set(d.get("show_thumbs", True))
        self.default_root.set(d.get("default_root", ""))
        self.merge_dir.set(d.get("merge_dir", ""))
        self.outdir.set(d.get("outdir", ""))
        self.datefolder.set(d.get("datefolder", True))
        self.inside.set(d.get("inside", True))
        # 以前の「既定の保存先」は分かりにくかったので、今の保存場所をそのまま「1本ずつの保存先」に移す
        if self.default_root.get():
            if not self.outdir.get() and not self.inside.get() and self.folder.get():
                self.outdir.set(os.path.join(self.default_root.get(),
                                             os.path.basename(self.folder.get().rstrip("\\/"))))
            self.default_root.set("")
        self.count.set(str(d.get("count", "1")))

    def save_settings(self):
        try:
            json.dump({"folder": self.folder.get(), "mp": self.mp.get(),
                       "seconds": self.seconds.get(), "steps": self.steps.get(),
                       "silent": self.silent.get(), "vary_seed": self.vary_seed.get(),
                       "chain": self.chain.get(),
                       "auto_merge": self.auto_merge.get(),
                       "show_thumbs": self.show_thumbs.get(),
                       "default_root": self.default_root.get(),
                       "merge_dir": self.merge_dir.get(),
                       "outdir": self.outdir.get(),
                       "datefolder": self.datefolder.get(),
                       "inside": self.inside.get(),
                       "count": self.count.get(),
                       "translate": self.translate.get(),
                       "suffix": self.suffix.get(),
                       "use_suffix": self.use_suffix.get(),
                       # 枠の中身もそのまま残す（次に開いたとき元に戻す）
                       "prompts": [x for x in self.pbox.raw() if x]
                       if getattr(self, "pbox", None) else self.saved_prompts},
                      open(R.SETTINGS, "w", encoding="utf-8"), ensure_ascii=False)
        except Exception:
            pass

    def restore_last_session(self):
        """起動したとき、前回のプロンプトの枠と、前回のフォルダの表示を戻す。"""
        if self.saved_prompts:
            self.pbox.set_list(self.saved_prompts)
            self.write(f"前回のプロンプト（{len(self.saved_prompts)}枠）を戻しました")
        if os.path.isdir(self.folder.get()):
            if self.saved_prompts:
                self.refresh_folder()      # 表示だけ作り直す（枠は戻した分のまま）
            else:
                self.load_prompts()        # 枠が空なので、そのフォルダの prompts.txt を読む

    # ---------- ログ ----------
    def write(self, text, replace_last=False):
        self.log.configure(state="normal")
        if replace_last:
            self.log.delete("end-2l linestart", "end-1c")
            self.log.insert("end", "\n" + text)
        else:
            self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def pump(self):
        while True:
            try:
                kind, text = self.msgs.get_nowait()
            except queue.Empty:
                break
            if kind == "line":
                if text.startswith("[JOB] "):     # 画面には出さず、番号だけ覚える
                    self.cur_job_id = text[6:].strip()
                    continue
                same = "生成中…" in text and "生成中…" in self.last_line
                self.write(text, replace_last=same)
                self.last_line = text
                self.parse_progress(text)
            elif kind == "call":        # 裏の処理から画面を触るための仕組み
                try:
                    text()
                except Exception:
                    pass
            elif kind == "video_dur":
                win, lb, files, path, i, sec = text
                try:
                    if win.winfo_exists() and i < lb.size() and i < len(files) \
                            and files[i] == path:
                        line = lb.get(i)
                        lb.delete(i)
                        lb.insert(i, line.replace(
                            "読み込み中…", f"{sec:5.1f}秒" if sec else "     ?"))
                except Exception:
                    pass
            elif kind == "thumb":
                token, idx, name, img = text
                if token == self.thumb_token:
                    self.add_thumb(idx, name, img)
            elif kind == "skip_done":
                if self.proc:
                    self.skip_btn.configure(state="normal")
            elif kind == "done":
                self.run_btn.configure(state="normal")
                self.stop_btn.configure(state="disabled")
                self.skip_btn.configure(state="disabled")
                self.after_btn.configure(state="disabled", text="この1本で停止")
                rc_proc = self.proc
                self.proc = None
                finished_all = bool(self.total_jobs) and self.done_jobs >= self.total_jobs
                msg = "終了しました"
                rc = getattr(rc_proc, "returncode", 0)
                if self.aborted:
                    msg = "中止しました"
                elif rc == 2:      # 全部の仕事は終えたが、失敗した動画がある
                    msg = "終わりました（失敗した動画があります。ログを見てください）"
                elif rc not in (0, None):
                    msg = "エラーで止まりました（ログを見てください）"
                if self.aborted or rc not in (0, None):
                    finished_all = False
                elif getattr(self, "stop_after_on", False) and not finished_all:
                    msg = f"予約どおり停止しました（{self.done_jobs}本 作成）"
                if finished_all:
                    msg = (f"すべて完了しました（{self.done_jobs}本 / "
                           f"{fmt_mmss(time.time() - self.run_start)}）"
                           if self.run_start else "すべて完了しました")
                # 次の実行に前回の状態を持ち越さないよう、ここで全部ご破算にする
                self.clear_run_state()
                if finished_all:
                    self.bar_all["value"] = 100
                self.eta_text.set(msg)
                notify(APP_NAME, msg)
                self.refresh_folder()    # 画像のチェックを今の中身で読み直す
                self.run_chain = False
                self.aborted = False
        self.root.after(200, self.pump)

    # ---------- 進み具合の計算 ----------
    def estimate_one(self):
        """1本あたりの所要秒。実測があればその平均、無ければ設定から見積もる。"""
        if self.durations:
            return sum(self.durations) / len(self.durations)
        mp = float(first_number(self.mp.get()))
        sec = float(self.seconds.get())
        st = float(first_number(self.steps.get()))
        est = BASE_SECONDS * (mp / 0.4) * (sec / 5.0) * (st / 20.0)
        if not self.models_warm:
            est += FIRST_LOAD_SECONDS
        return est

    def parse_progress(self, text):
        m = RE_TOTAL.search(text)
        if m:
            self.total_jobs = int(m.group(1))
            self.done_jobs = 0
            self.durations = []
            self.run_start = time.time()
            self.bar_all["value"] = 0
            self.update_labels()
            return
        m = RE_JOB.match(text) or RE_JOB_SIMPLE.match(text)
        if m:
            self.cur_index = int(m.group(1))
            self.total_jobs = int(m.group(2))
            self.cur_start = time.time()
            self.bar_one["value"] = 0
            if m.lastindex and m.lastindex >= 3:
                self.mark_active(m.group(3).strip())
            self.update_labels()
            return
        m = RE_DONE.search(text)
        if m:
            if self.models_warm:
                self.durations.append(float(m.group(1)) * 60)
            else:                     # 最初の1本はモデルの読み込み込みなので、平均に入れない
                self.models_warm = True
            self.done_jobs += 1
            self.cur_start = None
            self.bar_one["value"] = 100
            self.mark_finished(self.active_name)
            self.update_labels()
            return
        if RE_SKIP_DONE.search(text) or text.startswith("  失敗:"):
            self.cur_start = None
            self.mark_finished(self.active_name, made=False)

    def update_labels(self):
        if not self.total_jobs:
            return
        pct = self.done_jobs / self.total_jobs * 100
        self.bar_all["value"] = pct
        self.overall_text.set(f"{self.done_jobs} / {self.total_jobs} 本 ({pct:.0f}%)")

    def tick(self):
        if self.proc and self.total_jobs:
            est = self.estimate_one()
            elapsed = time.time() - self.cur_start if self.cur_start else 0
            if self.cur_start:
                self.bar_one["value"] = min(99, elapsed / est * 100)
                self.current_text.set(f"{fmt_mmss(elapsed)} / 約{fmt_mmss(est)}")
            remain_jobs = max(0, self.total_jobs - self.done_jobs)
            remain = est * remain_jobs - elapsed
            if getattr(self, "stop_after_on", False):
                left = max(0, est - elapsed) if self.cur_start else est
                finish = datetime.datetime.now() + datetime.timedelta(seconds=left)
                self.eta_text.set(f"この1本が終わったら停止します　／　停止予定 "
                                  f"{finish.strftime('%H:%M')} 頃（あと約{fmt_mmss(left)}）")
            elif remain_jobs:
                finish = datetime.datetime.now() + datetime.timedelta(seconds=max(0, remain))
                if self.durations:
                    kind = "実測"
                elif not self.models_warm:
                    kind = "目安・最初の1本はモデルの読み込みで数分〜20分ほど長くかかります"
                else:
                    kind = "目安"
                self.eta_text.set(f"残り 約{fmt_mmss(remain)}　／　終了予定 "
                                  f"{finish.strftime('%H:%M')} 頃　（{kind}）")
        self.root.after(1000, self.tick)

    # ---------- ComfyUI ----------
    def check_server(self):
        def probe():
            try:
                with local_open(R.SERVER + "/system_stats", 3) as r:
                    r.read()
                text, color = "使えます", "green"
            except Exception:
                if self.server is not None and self.server.exited():
                    text, color = "止まっています（アプリを開き直してください）", "red"
                else:
                    text, color = "起動中…（初回は1分ほどかかります）", "gray"
            self.msgs.put(("call", lambda: (self.status.set(text),
                                            self.status_label.configure(foreground=color))))
        threading.Thread(target=probe, daemon=True).start()
        self.root.after(5000, self.check_server)

    def on_close(self):
        if self.proc:
            if not messagebox.askyesno("確認", "生成中です。中止して終了しますか？"):
                return
            self.stop_batch()
        self.save_settings()
        self.root.destroy()
