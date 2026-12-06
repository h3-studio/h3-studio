"""生成の開始・中止・飛ばす・この1本で停止と、動画を繋げる・まとめる・音を消す道具。"""
import glob
import json
import os
import subprocess
import tempfile
import threading
import time
import urllib.request
from tkinter import filedialog, messagebox

from h3studio import runtime as R
from h3studio.comfy_server import local_open
from h3studio.scripts.h3s_i18n import _, current_language
from h3studio.translate import needs_translation, one_line, to_english
from h3studio.ui.constants import *  # noqa: F401,F403
from h3studio.util import first_number, fmt_mmss, frame_count, natural_key


def _get_json(url):
    with local_open(url, 10) as r:
        return json.load(r)


def _post(req):
    with local_open(req, 10) as r:
        r.read()


class RunMixin:
    # ---------- 一括生成 ----------
    def start_batch(self):
        if self.proc:
            messagebox.showinfo(_("実行中です"),
                                _("前回の処理がまだ動いています。\n"
                                  "「中止」を押して、止まってから始めてください。"))
            return
        if not os.path.isdir(self.folder.get()):
            messagebox.showwarning(_("確認"), _("画像の入ったフォルダを選んでください。"))
            return
        if not self.server_ready:
            messagebox.showwarning(_("確認"), _("ComfyUI の準備ができるまでお待ちください"
                                                "（上の状態が「使えます」になってから）。"))
            return
        if self.translating:
            return                                 # 訳している最中の二重押し
        prompts = self.current_prompts()
        if not prompts:
            messagebox.showwarning(_("確認"), _("プロンプトを1行以上入力してください。"))
            return
        self.write_skip()
        if self.use_vars and not any(v.get() for v in self.use_vars.values()):
            messagebox.showwarning(_("確認"), _("すべての画像のチェックが外れています。\n"
                                                "動画にしたい画像にチェックを入れてください。"))
            return
        self.save_settings()
        suffix = self.current_suffix()
        if self.translate.get() and any(needs_translation(p) for p in prompts + [suffix]):
            self.translate_then_start(prompts, suffix)
        else:
            self.begin_batch(None)

    def current_suffix(self):
        """全部のプロンプトの末尾に足す文（チェックが外れていれば空）。"""
        return one_line(self.suffix.get()) if self.use_suffix.get() else ""

    def translate_then_start(self, prompts, suffix=""):
        """別スレッドで英語に訳してから始める（画面を固めない）。1つでも訳せなければ始めない。"""
        self.translating = True
        self.run_btn.configure(state="disabled")
        self.write(_("プロンプトを英語に訳しています…"))
        cache = os.path.join(R.HOME.data, "ja_cache.json")

        def work():
            try:
                # prompts.txt は1行に1つなので、訳に改行が入っても1行にする
                lang = current_language()
                out = [one_line(to_english(p, cache_path=cache, fallback_source=lang)) for p in prompts]
                tail = (one_line(to_english(suffix, cache_path=cache, fallback_source=lang))
                        if suffix else "")
                err = None
            except Exception as e:
                out, tail, err = None, "", e
            self.msgs.put(("call", lambda: self.after_translate(prompts, out, err, suffix, tail)))
        threading.Thread(target=work, daemon=True).start()

    def after_translate(self, prompts, english, err, suffix="", suffix_en=""):
        self.translating = False
        self.run_btn.configure(state="normal")
        if err is not None or not english:
            self.write(_("翻訳できませんでした: {err}", err=err))
            messagebox.showwarning(_("翻訳できませんでした"),
                                   _("翻訳できませんでした。インターネットの接続を確かめるか、"
                                     "チェックを外して英語で書いてください。"))
            return
        for ja, en in zip(prompts, english):
            if ja != en:
                self.write(_("訳: {src} → {en}", src=ja[:40], en=en))
        if suffix and suffix != suffix_en:
            self.write(_("訳（末尾に足す文）: {src} → {en}", src=suffix[:40], en=suffix_en))
        self.begin_batch(english, suffix_en)

    def begin_batch(self, lines, suffix=None):
        """確認が済んだあとの、実際に生成を始める部分。lines は prompts.txt に書く行（None なら枠の中身）。
        suffix は全部のプロンプトの末尾に足す文（None なら画面の欄の中身）。"""
        if suffix is None:
            suffix = self.current_suffix()
        self.save_prompts(lines)
        self.aborted = False
        self.add_to_library(self.current_prompts())  # 使ったプロンプトは1件ずつ自動保存

        # 中止の合図に使うファイル。実行のたびに別名にして、前回の合図が残っていても影響しないようにする
        self.stopfile = os.path.join(tempfile.gettempdir(),
                                     f"h3_stop_{os.getpid()}_{int(time.time())}.txt")
        for old in glob.glob(os.path.join(tempfile.gettempdir(), "h3_stop_*.txt")):
            try:
                os.remove(old)
            except Exception:
                pass

        # 「この1本で停止」の合図ファイル（押したときだけ作る）
        self.stopafter = self.stopfile.replace("h3_stop_", "h3_after_")
        for old in glob.glob(os.path.join(tempfile.gettempdir(), "h3_after_*.txt")):
            try:
                os.remove(old)
            except Exception:
                pass
        self.stop_after_on = False

        cmd = [R.PY, "-u", "-s", R.BATCH, self.folder.get(),
               "--mp", first_number(self.mp.get()),
               "--seconds", self.seconds.get(),
               "--steps", first_number(self.steps.get()),
               "--stopfile", self.stopfile,
               "--stopafter", self.stopafter]
        if self.silent.get():
            cmd.append("--silent")
        if self.vary_seed.get():
            cmd.append("--vary-seed")
        self.run_chain = bool(self.chain.get())
        if self.chain.get():
            cmd.append("--chain")
            if self.auto_merge.get():       # 1組できるたびにまとめる
                cmd += ["--merge-chains", "--merge-dest", self.merge_dest_for(self.folder.get())]
        if suffix:
            cmd += ["--suffix", suffix]
        if self.count.get() not in ("", "1"):
            cmd += ["--count", self.count.get()]
        cmd += ["--outdir", self.out_dir_for(self.folder.get()),
                "--basedir", self.base_out_dir(self.folder.get())]
        n = frame_count(self.seconds.get())
        n_prompts = len(self.current_prompts()) or 1
        total = n_prompts * self.sets_count()
        out_dir = self.out_dir_for(self.folder.get())
        if self.silent.get():
            self.write(_("設定: {mp}MP / {seconds}秒（実際 {real:.1f}秒 = {n}フレーム） / "
                         "{steps}ステップ / 音声なし / 1枚あたり {total}本（{prompts}本×{sets}組） / "
                         "保存先 {dest}",
                         mp=first_number(self.mp.get()), seconds=self.seconds.get(),
                         real=n / 24, n=n, steps=first_number(self.steps.get()),
                         total=total, prompts=n_prompts, sets=self.sets_count(), dest=out_dir))
        else:
            self.write(_("設定: {mp}MP / {seconds}秒（実際 {real:.1f}秒 = {n}フレーム） / "
                         "{steps}ステップ / 音声あり / 1枚あたり {total}本（{prompts}本×{sets}組） / "
                         "保存先 {dest}",
                         mp=first_number(self.mp.get()), seconds=self.seconds.get(),
                         real=n / 24, n=n, steps=first_number(self.steps.get()),
                         total=total, prompts=n_prompts, sets=self.sets_count(), dest=out_dir))
        if suffix:
            self.write(_("末尾に足す文: {suffix}", suffix=suffix))

        env = R.child_env()
        self.proc = subprocess.Popen(
            cmd, cwd=R.BASE, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL, text=True, encoding="utf-8", errors="replace",
            bufsize=1, creationflags=subprocess.CREATE_NEW_PROCESS_GROUP
                        | subprocess.CREATE_NO_WINDOW)
        self.reset_progress()
        self.bar_all["value"] = 0
        self.bar_one["value"] = 0
        self.overall_text.set(_("準備中…"))
        self.current_text.set("")
        self.eta_text.set(_("見積もり中…"))
        self.cur_job_id = None
        self.run_btn.configure(state="disabled")
        self.stop_btn.configure(state="normal")
        self.skip_btn.configure(state="normal")
        self.after_btn.configure(state="normal", text=_("この1本で停止"))
        self.write("=" * 60)
        threading.Thread(target=self.reader, daemon=True).start()

    def reader(self):
        for line in self.proc.stdout:
            self.msgs.put(("line", line.rstrip("\r\n")))
        self.proc.wait()
        self.msgs.put(("line", "=" * 60))
        self.msgs.put(("done", ""))

    def stop_batch(self):
        """残りの予定もすべてやめる。

        ウィンドウアプリにはコンソールが無く Ctrl+Break を送れないので、
        (1) 合図ファイルを置いて行儀よく止める
        (2) ComfyUI で生成中の1本も中断する
        (3) それでも残っていたらプロセスごと強制終了する
        の3段構えにしている。
        """
        if not self.proc:
            return
        self.aborted = True
        self.write(_("中止します…（生成中の1本も止めます）"))
        self.eta_text.set(_("中止しています…"))
        self.stop_btn.configure(state="disabled")
        self.skip_btn.configure(state="disabled")
        self.after_btn.configure(state="disabled")

        try:                                   # (1) 合図ファイル
            open(self.stopfile, "w", encoding="utf-8").write("stop")
        except Exception as e:
            self.write(_("合図ファイルを作れませんでした: {e}", e=e))

        job = self.cur_job_id

        def work():                            # (2) ComfyUI 側の中断
            try:
                q = _get_json(R.SERVER + "/queue")
                if job and job in [x[1] for x in q.get("queue_running", [])]:
                    req = urllib.request.Request(R.SERVER + "/interrupt", data=b"{}",
                                                 headers={"Content-Type": "application/json"})
                    _post(req)
            except Exception:
                pass
        threading.Thread(target=work, daemon=True).start()

        self.root.after(8000, self.force_kill)  # (3) 念のための強制終了

    def force_kill(self):
        """8秒経っても止まらなければ、プロセスごと終わらせる。"""
        p = self.proc
        if not p or p.poll() is not None:
            return
        self.write(_("応答がないので強制終了します。"))
        try:
            subprocess.run(["taskkill", "/PID", str(p.pid), "/T", "/F"],
                           capture_output=True, **NO_WINDOW)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass

    def toggle_stop_after(self):
        """今の1本は最後まで作り、次の1本に入る前に止める。もう一度押すと取り消し。"""
        if not self.proc or not getattr(self, "stopafter", None):
            return
        if not self.stop_after_on:
            try:
                open(self.stopafter, "w", encoding="utf-8").write("stop after")
            except Exception as e:
                self.write(_("合図ファイルを作れませんでした: {e}", e=e))
                return
            self.stop_after_on = True
            self.after_btn.configure(text=_("停止を取り消す"))
            self.write(_("この1本が終わったら停止します（取り消すときは「停止を取り消す」）"))
        else:
            try:
                os.remove(self.stopafter)
            except Exception:
                pass
            self.stop_after_on = False
            self.after_btn.configure(text=_("この1本で停止"))
            self.write(_("停止の予約を取り消しました。最後まで続けます"))

    def skip_current(self):
        """今作っている1本だけをやめて、次の動画へ進む。"""
        if not self.proc:
            return
        if not self.cur_job_id:
            self.write(_("まだ生成が始まっていません。"))
            return
        self.skip_btn.configure(state="disabled")

        def work():
            try:
                q = _get_json(R.SERVER + "/queue")
                running = [x[1] for x in q.get("queue_running", [])]
                if self.cur_job_id not in running:
                    self.msgs.put(("line", _("今の1本はもう終わっているので、そのまま進みます。")))
                else:
                    req = urllib.request.Request(
                        R.SERVER + "/interrupt", data=b"{}",
                        headers={"Content-Type": "application/json"})
                    _post(req)
                    self.msgs.put(("line", _("この1本を飛ばして、次の動画に進みます。")))
            except Exception as e:
                self.msgs.put(("line", _("飛ばせませんでした: {e}", e=e)))
            finally:
                self.msgs.put(("skip_done", ""))
        threading.Thread(target=work, daemon=True).start()

    # ---------- おまけの道具 ----------
    def join_videos(self):
        d = filedialog.askdirectory(title=_("繋げたい動画の入ったフォルダ"), initialdir=self.join_start_dir())
        if not d:
            return
        self.write(_("動画を繋げています: {path}", path=d))

        def work():
            r = subprocess.run([R.PY, "-u", "-s", R.JOIN, os.path.normpath(d)], cwd=R.BASE,
                               env=R.child_env(),
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", **NO_WINDOW)
            for ln in (r.stdout + r.stderr).splitlines():
                self.msgs.put(("line", ln))
        threading.Thread(target=work, daemon=True).start()

    def on_chain(self):
        """「つなげて作る」が外れているときは、自動でまとめるチェックも使えなくする。"""
        cb = getattr(self, "auto_merge_cb", None)
        if cb is not None:
            cb.configure(state="normal" if self.chain.get() else "disabled")

    def join_chains(self, auto=False):
        """「つなげて作る」で出来た動画を、画像ごとに1本にまとめる（保存先の「まとめ」フォルダに出す）。

        auto=True は生成が終わったときの自動実行。確認の窓もフォルダも開かず、ログに出すだけ。
        """
        folder = self.folder.get()
        if not folder:
            if not auto:
                messagebox.showwarning(_("確認"), _("先に画像のフォルダを選んでください。"))
            return
        base = os.path.normpath(self.base_out_dir(folder))
        if not os.path.isdir(base):
            if not auto:
                messagebox.showinfo(_("つないだ動画をまとめる"),
                                    _("保存先にまだ動画がありません。\n\n{path}", path=base))
            return
        if auto:
            self.write(_("【自動】つないだ動画を画像ごとにまとめています: {path}", path=base))
        else:
            self.write(_("つないだ動画を画像ごとにまとめています: {path}", path=base))

        def work():
            r = subprocess.run([R.PY, "-u", "-s", R.JOIN, "--chains", base,
                                "--dest", self.merge_dest_for(folder)], cwd=R.BASE,
                               env=R.child_env(),
                               capture_output=True, text=True, encoding="utf-8",
                               errors="replace", **NO_WINDOW)
            dest = None
            for ln in (r.stdout + r.stderr).splitlines():
                if ln.startswith("[CHAIN_DIR] "):
                    dest = ln[len("[CHAIN_DIR] "):].strip()
                    continue
                self.msgs.put(("line", ln))
            if r.returncode == 0 and dest and os.path.isdir(dest) and not auto:
                try:
                    os.startfile(dest)       # 出来たフォルダを開く（自動のときは開かない）
                except Exception:
                    pass
        threading.Thread(target=work, daemon=True).start()

    def strip_audio(self):
        files = filedialog.askopenfilenames(title=_("音を消したい動画を選んでください"),
                                            initialdir=self.out_root(),
                                            filetypes=[(_("動画"), "*.mp4"), (_("すべて"), "*.*")])
        if not files:
            return

        def work():
            for f in files:
                base, ext = os.path.splitext(f)
                out = base + "_silent" + ext
                r = subprocess.run([R.FFMPEG, "-y", "-loglevel", "error", "-i", f,
                                    "-c:v", "copy", "-an", out],
                                   capture_output=True, text=True, **NO_WINDOW)
                ok = r.returncode == 0
                name = os.path.basename(out)
                self.msgs.put(("line", _("音を消しました: {name}", name=name) if ok
                               else _("失敗: {name}", name=name)))
        threading.Thread(target=work, daemon=True).start()
