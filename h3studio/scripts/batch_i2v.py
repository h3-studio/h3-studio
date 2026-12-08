"""フォルダ内の画像を順番に MiniMax H3 の I2V（画像→動画）にかける。

H3 動画スタジオが ComfyUI 付属の Python でこのファイルを動かす。
接続先などは環境変数で受け取る:
  H3S_SERVER     ComfyUI の URL（例 http://127.0.0.1:8188）
  H3S_COMFY_DIR  ComfyUI のフォルダ（input / output がある所）
  H3S_FFBIN      ffmpeg.exe のあるフォルダ

プロンプトの決まり方（上から優先）:
  1. <画像名>.prompts.txt  その画像だけの複数プロンプト（1行1プロンプト）
  2. <画像名>.txt          その画像だけの単一プロンプト
  3. prompts.txt           フォルダ共通の複数プロンプト（1行1プロンプト）
  4. prompt.txt            フォルダ共通の単一プロンプト（改行込みで丸ごと1つ）
  5. --prompt で渡した文字列

フォルダに skip.txt があれば、そこに書かれたファイル名の画像は処理しない。
複数プロンプトのときは、1枚の画像に対して 1→2→3 と順に動画を作ってから次の画像へ進む。
既に出力がある組み合わせは飛ばすので、途中で止めても再実行で続きから再開できる。
"""
import argparse
import contextlib
import csv
import datetime
import glob
import io
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import h3s_names as NM  # noqa: E402
import h3s_i18n  # noqa: E402
from h3s_i18n import _  # noqa: E402
import h3s_modes as MODES  # noqa: E402
from prompt_wrap import wrap_prompt  # noqa: E402

h3s_i18n.init_from_env()

SERVER = os.environ.get("H3S_SERVER", "http://127.0.0.1:8188")
COMFY = os.environ.get("H3S_COMFY_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ComfyUI")
INPUT_DIR = os.path.join(COMFY, "input")
OUTPUT_DIR = os.path.join(COMFY, "output")
FFBIN = os.environ.get("H3S_FFBIN", "")
# ComfyUI はこの PC の中なので、PC のプロキシ設定を通さない（通すとつながらないことがある）
LOCAL_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

DIFFUSION = "minimax_h3_fl2va_pruned_int8_convrot.safetensors"
TEXT_ENC = "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors"
VIDEO_VAE = "minimax_h3_video_vae_fp16.safetensors"
AUDIO_VAE = "minimax_h3_audio_vae_fp32.safetensors"

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".bmp")
# 行頭の「1,」「2、」「3.」「4)」「- 」などの箇条書き記号
NUMBERING = re.compile(r"^\s*(?:[0-9０-９]+\s*[.,、．，)）:：]|[-・*])\s*")  # i18n-ok



def natural_key(s):
    """ファイル名の数字を数値として並べる (img2 < img10)。"""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def frame_count(seconds):
    """秒数を H3 の 17k+5 フレームグリッド(24fps)にスナップする。"""
    n = max(5, round(seconds * 24))
    while n % 17 != 5:
        n += 1
    return n


def safe_name(s):
    return re.sub(r'[\\/:*?"<>|]', "_", s)


def read_text(path):
    return open(path, encoding="utf-8-sig").read()


class StopRequested(Exception):
    """GUI から中止を頼まれた（合図ファイルが置かれた）。"""


STOPFILE = None


def stop_requested():
    return bool(STOPFILE) and os.path.exists(STOPFILE)


STOPAFTER = None


def stop_after_requested():
    """GUI の「この1本で停止」。今の1本は最後まで作り、次の1本に入る前に止まる。"""
    return bool(STOPAFTER) and os.path.exists(STOPAFTER)


FFMPEG_CANDIDATES = [os.path.join(FFBIN, "ffmpeg.exe")] if FFBIN else []


def find_ffmpeg():
    for c in FFMPEG_CANDIDATES:
        if os.path.isfile(c):
            return c
    return shutil.which("ffmpeg")


def extract_last_frame(video, out_png):
    """動画の最後の場面を PNG にする。成功なら None、失敗なら理由を返す。"""
    ff = find_ffmpeg()
    if not ff:
        return _("ffmpeg が見つかりません")
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        # 最後の1秒を読み、1枚ずつ上書きしていくので、残るのは最後のフレーム
        r = subprocess.run([ff, "-y", "-v", "error", "-sseof", "-1", "-i", video,
                            "-update", "1", "-q:v", "1", out_png],
                           capture_output=True, text=True, encoding="utf-8",
                           errors="replace", timeout=120, creationflags=flags)
    except Exception as e:
        return str(e)
    if r.returncode != 0 or not os.path.isfile(out_png):
        return (r.stderr or _("最後の場面を取り出せませんでした")).strip()[-300:]
    return None


def same_dir(a, b):
    return os.path.normcase(os.path.normpath(a)) == os.path.normcase(os.path.normpath(b))


def load_done(scan_dirs, image_folder=None):
    """batch_log.csv から「この画像を、このプロンプト・この案で作った」記録を集める。

    以前はファイル名だけで判断していたため、プロンプトを変えても同じ画像なら
    作成済み扱いになっていた。今は組み合わせで判断し、動画ファイルが
    実際に残っているものだけを作成済みとする。
    image_folder を渡すと、別の画像フォルダから作った記録は数えない
    （フォルダが変われば何度でも作れる）。画像フォルダの列が無い古い記録は数える。
    """
    done = {}      # (画像, プロンプト, 案, つなげたか, 枠番号) → 動画の場所
    for d in scan_dirs:
        p = os.path.join(d, NM.LOG_NAME)
        if not os.path.isfile(p):
            continue
        try:
            rows = list(csv.reader(open(p, encoding="utf-8-sig")))
        except Exception:
            continue
        for r in rows:
            if len(r) < 9 or not NM.is_ok(r[6]):
                continue
            if image_folder and len(r) > 11 and r[11] and not same_dir(r[11], image_folder):
                continue
            alive = None
            for o in [x for x in r[8].split(";") if x]:
                cands = [o if os.path.isabs(o) else os.path.join(OUTPUT_DIR, o),
                         os.path.join(d, os.path.basename(o))]
                for c in cands:
                    if os.path.isfile(c):
                        alive = c
                        break
                if alive:
                    break
            if not alive:
                continue
            var = int(r[9]) if len(r) > 9 and r[9].strip().isdigit() else 1
            chained = len(r) > 10 and NM.is_chain(r[10])
            # つなげて作った動画は、前の動画しだいで中身が変わるので、枠の番号も区別する
            # （同じ文のプロンプトが2つあっても、別の動画として扱う）
            pos = int(r[2]) if chained and r[2].strip().isdigit() else None
            done[(r[1].lower(), r[3], var, chained, pos)] = alive
    return done


def unique_dest(folder, name):
    """同じ名前のファイルがあれば、番号を進めて上書きしない名前にする。"""
    dst = os.path.join(folder, name)
    if not os.path.exists(dst):
        return dst
    m = re.match(r"^(.*_)(\d{5})(_\.\w+)$", name)
    if m:
        head, num, tail = m.groups()
        n = int(num)
        while True:
            n += 1
            cand = os.path.join(folder, f"{head}{n:05d}{tail}")
            if not os.path.exists(cand):
                return cand
    base, ext = os.path.splitext(name)
    n = 2
    while os.path.exists(os.path.join(folder, f"{base}_{n}{ext}")):
        n += 1
    return os.path.join(folder, f"{base}_{n}{ext}")


def read_skip_list(folder):
    """skip.txt に書かれたファイル名は処理しない（1行1ファイル名・# はコメント）。"""
    p = os.path.join(folder, "skip.txt")
    if not os.path.isfile(p):
        return set()
    out = set()
    for line in read_text(p).splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            out.add(line.lower())
    return out


def parse_prompt_list(path):
    """1行1プロンプトのファイルを読む。番号・箇条書き記号・空行・# は取り除く。"""
    out = []
    for line in read_text(path).splitlines():
        line = NUMBERING.sub("", line.strip())
        if line and not line.startswith("#"):
            out.append(line)
    return out



def with_suffix(prompt, suffix):
    """全部のプロンプトに共通の文を、本文の末尾に足す（空なら本文のまま）。"""
    return f"{prompt}\n{suffix}" if suffix else prompt


def _normal_workflow(image_rel, prompt, mp, length, steps, seed, prefix, silent):
    wf = {
        "6": {"class_type": "UNETLoader",
              "inputs": {"unet_name": DIFFUSION, "weight_dtype": "default"}},
        "13": {"class_type": "CLIPLoader",
               "inputs": {"clip_name": TEXT_ENC, "type": "minimax", "device": "default"}},
        "11": {"class_type": "VAELoader", "inputs": {"vae_name": VIDEO_VAE}},
        "114": {"class_type": "LoadImage", "inputs": {"image": image_rel}},
        # 画像の縦横比を保ったまま指定メガピクセルへ → そのサイズを動画のキャンバスにする
        "119": {"class_type": "ImageScaleToTotalPixels",
                "inputs": {"image": ["114", 0], "upscale_method": "lanczos",
                           "megapixels": mp, "resolution_steps": 32}},
        "120": {"class_type": "GetImageSize", "inputs": {"image": ["119", 0]}},
        "104": {"class_type": "MiniMaxH3ImageToVideo",
                "inputs": {"clip": ["13", 0], "vae": ["11", 0], "prompt": prompt,
                           "width": ["120", 0], "height": ["120", 1], "length": length,
                           "first_frame": ["114", 0]}},
        "15": {"class_type": "RandomNoise", "inputs": {"noise_seed": seed}},
        "17": {"class_type": "KSamplerSelect", "inputs": {"sampler_name": "res_multistep"}},
        "9": {"class_type": "BasicScheduler",
              "inputs": {"model": ["6", 0], "scheduler": "simple",
                         "steps": steps, "denoise": 1.0}},
        "16": {"class_type": "BasicGuider",
               "inputs": {"model": ["6", 0], "conditioning": ["104", 0]}},
        "14": {"class_type": "SamplerCustomAdvanced",
               "inputs": {"noise": ["15", 0], "guider": ["16", 0], "sampler": ["17", 0],
                          "sigmas": ["9", 0], "latent_image": ["104", 1]}},
        "10": {"class_type": "VAEDecode", "inputs": {"samples": ["14", 0], "vae": ["11", 0]}},
        "91": {"class_type": "CreateVideo",
               "inputs": {"images": ["10", 0], "fps": 24.0, "bit_depth": 8}},
        "92": {"class_type": "SaveVideo",
               "inputs": {"video": ["91", 0], "filename_prefix": prefix,
                          "format": "auto", "codec": "auto"}},
    }
    if not silent:
        wf["24"] = {"class_type": "VAELoader", "inputs": {"vae_name": AUDIO_VAE}}
        wf["23"] = {"class_type": "VAEDecodeAudio",
                    "inputs": {"samples": ["14", 0], "vae": ["24", 0]}}
        wf["91"]["inputs"]["audio"] = ["23", 0]
    return wf


def _pi_workflow(image_rel, prompt, mp, length, mode, seed, prefix, silent):
    """pi-H3 1.5（DWD・Spark なし）。公式 pi-H3-1_5-DWD のワークフローと同じ組み方。
    画像・文・長さ・seed・保存は ふつうと同じノード番号のまま、生成の部分だけを入れ替える。"""
    steps = MODES.MODE_STEPS[mode]
    wf = _normal_workflow(image_rel, prompt, mp, length, steps, seed, prefix, silent)
    wf["30"] = {"class_type": "Load LakonLab Adapter",
                "inputs": {"model": ["6", 0], "adapter_name": MODES.ADAPTERS[mode],
                           "adapter_strength": 1.0}}
    wf["31"] = {"class_type": "MiniMaxH3SigmaShift",
                "inputs": {"model": ["30", 0], "shift_video": 12.0, "shift_audio": 3.0}}
    wf["17"]["inputs"]["sampler_name"] = "euler"
    wf["9"] = {"class_type": "pi-Flow Scheduler",
               "inputs": {"model": ["31", 0], "steps": steps, "min_raw_t": 0.0,
                          "max_raw_t": 1.0, "final_step_size_scale": 0.5}}
    wf["16"]["inputs"]["model"] = ["31", 0]
    wf["10"] = {"class_type": "DWD Decode", "inputs": {"samples": ["14", 0]}}
    return wf


def build_workflow(image_rel, prompt, mp, length, steps, seed, prefix, silent, mode="normal"):
    if mode == "normal":
        return _normal_workflow(image_rel, prompt, mp, length, steps, seed, prefix, silent)
    return _pi_workflow(image_rel, prompt, mp, length, mode, seed, prefix, silent)


PI_NODES = ("pi-Flow Scheduler", "Load LakonLab Adapter", "DWD Decode")


def pi_nodes_ready():
    """ComfyUI に pi-H3 の部品（ComfyUI-piFlow）が読み込まれているか。"""
    try:
        return all(name in api("/object_info/" + urllib.parse.quote(name), timeout=10)
                   for name in PI_NODES)
    except Exception:
        return False


def api(path, payload=None, timeout=30):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(SERVER + path, data=data,
                                 headers={"Content-Type": "application/json"})
    with LOCAL_OPENER.open(req, timeout=timeout) as r:
        return json.load(r)


def wait_for(pid, label):
    t0 = time.time()
    while True:
        for _i in range(6):        # 0.5秒ごとに中止の合図を見る
            time.sleep(0.5)
            if stop_requested():
                raise StopRequested()
        hist = api(f"/history/{pid}")
        if pid in hist:
            entry = hist[pid]
            st = entry.get("status", {})
            elapsed = time.time() - t0
            print()
            if st.get("status_str") == "error":
                msg = ""
                for m in st.get("messages", []):
                    if m[0] == "execution_interrupted":
                        return "skipped", elapsed, _("中断されたので次へ進みました")
                    if m[0] == "execution_error":
                        msg = f"{m[1].get('node_type')}: {m[1].get('exception_message')}"
                return False, elapsed, msg.strip()[:300]
            files = []
            for out in entry.get("outputs", {}).values():
                for key in ("images", "videos", "gifs"):
                    for f in out.get(key, []):
                        files.append(os.path.join(f.get("subfolder", ""), f.get("filename", "")))
            return True, elapsed, ";".join(files)
        e = int(time.time() - t0)
        print("\r[WORKING]   " + _("{label} 生成中… {m}分{s:02d}秒", label=label, m=e // 60, s=e % 60),
              end="", flush=True)


def cancel_job(pid):
    """Ctrl+C されたとき、自分が投げたジョブだけを止める。

    他の人 (ComfyUI の画面など) が動かしているジョブは止めない。
    """
    try:
        q = api("/queue", timeout=10)
    except Exception:
        return
    running = [x[1] for x in q.get("queue_running", [])]
    if pid in running:
        try:
            api("/interrupt", {}, timeout=10)
            print("  " + _("生成中のジョブを中断しました。"))
        except Exception:
            pass
    elif any(x[1] == pid for x in q.get("queue_pending", [])):
        try:
            api("/queue", {"delete": [pid]}, timeout=10)
            print("  " + _("待機中のジョブを取り消しました。"))
        except Exception:
            pass
    else:
        print("  " + _("実行中のジョブは他の処理のものなので、そのままにしました。"))


def resolve_prompts(img_path, folder_list, folder_single, cli_prompt):
    """その画像に使うプロンプトの一覧と、どこから読んだかを返す。"""
    stem = os.path.splitext(img_path)[0]
    if os.path.isfile(stem + ".prompts.txt"):
        got = parse_prompt_list(stem + ".prompts.txt")
        if got:
            return got, NM.SRC_IMAGE_LIST
    if os.path.isfile(stem + ".txt"):
        got = read_text(stem + ".txt").strip()
        if got:
            return [got], NM.SRC_IMAGE_TXT
    if folder_list:
        return list(folder_list), NM.SRC_FOLDER_LIST
    if folder_single:
        return [folder_single], NM.SRC_FOLDER_TXT
    if cli_prompt:
        return [cli_prompt], NM.SRC_COMMON
    return [], None


class SafeOut:
    """アプリを閉じて読み手がいなくなっても、表示の失敗で処理が落ちないようにする。

    （アプリを閉じて中止したとき、中断の記録まで残らなくなるのを防ぐ）
    """

    def __init__(self, raw):
        self.raw = raw

    def write(self, s):
        try:
            return self.raw.write(s)
        except (OSError, ValueError):
            return len(s)

    def flush(self):
        try:
            self.raw.flush()
        except (OSError, ValueError):
            pass

    def __getattr__(self, name):
        return getattr(self.raw, name)


def main():
    sys.stdout = SafeOut(sys.stdout)
    sys.stderr = SafeOut(sys.stderr)
    ap = argparse.ArgumentParser(description="フォルダ内の画像を順番に H3 で動画化")  # i18n-ok
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--prompt", default=None, help="全画像共通のプロンプト")
    ap.add_argument("--mp", type=float, default=0.4, help="メガピクセル (推奨0.4〜0.6)")
    ap.add_argument("--seconds", type=float, default=5.0)
    ap.add_argument("--steps", type=int, default=20)
    ap.add_argument("--mode", choices=MODES.MODE_VALUES, default="normal",
                    help="速さ: normal（ふつう・--steps のステップ数）/ fast（高速・4）/ fastest（最速・2）")
    ap.add_argument("--seed", type=int, default=None, help="固定したい場合のみ")
    ap.add_argument("--merge-dest", default=None,
                    help="まとめた動画の置き場所（省略時は保存先の「まとめ」フォルダ）")
    ap.add_argument("--merge-chains", action="store_true",
                    help="つなげて作るとき、1枚の画像の分ができるたびに1本にまとめる（保存先の「まとめ」へ）")
    ap.add_argument("--chain", action="store_true",
                    help="つなげて作る: 前のプロンプトの動画の最後の場面から、次のプロンプトの動画を作る")
    ap.add_argument("--count", type=int, default=1,
                    help="1枚の画像（1つのプロンプト）につき何本作るか。seedを変えて作る")
    ap.add_argument("--vary-seed", action="store_true",
                    help="同じ画像でもプロンプトごとに別のseedを使う")
    ap.add_argument("--silent", action="store_true", help="音声なしで保存")
    ap.add_argument("--suffix", default="",
                    help="全部のプロンプトの末尾に足す文（共通の指示。例: 全身が映る・カメラ固定）")
    ap.add_argument("--redo", action="store_true",
                    help="（今はいつも作り直すので不要。前の呼び出し方のために残している）")
    ap.add_argument("--stopafter", default=None,
                    help="このファイルがあれば、今の1本が終わったところで止める（GUIの「この1本で停止」用）")
    ap.add_argument("--stopfile", default=None,
                    help="このファイルが作られたら中止する（GUIの「中止」ボタン用）")
    ap.add_argument("--outdir", default=None,
                    help="動画の保存先。指定しなければ output/video/batch/<フォルダ名>")
    ap.add_argument("--basedir", default=None,
                    help="日付フォルダの親（つないだ動画をまとめるときに使う）")
    args = ap.parse_args()

    global STOPFILE, STOPAFTER
    STOPFILE = args.stopfile
    STOPAFTER = args.stopafter
    suffix = " ".join(args.suffix.split())     # 改行や続く空白は1つにまとめる
    steps = args.steps if args.mode == "normal" else MODES.MODE_STEPS[args.mode]

    if not args.folder:
        print(_("画像の入ったフォルダを指定してください。"))
        return 1
    folder = os.path.abspath(args.folder.strip('"'))
    if not os.path.isdir(folder):
        print(_("フォルダが見つかりません: {folder}", folder=folder))
        return 1

    try:
        api("/system_stats", timeout=5)
    except Exception:
        print(_("ComfyUI に接続できません。H3 動画スタジオを開き直してください。"))
        return 1
    if args.mode != "normal" and not pi_nodes_ready():
        print(_("高速モードの部品が読み込めませんでした。ふつうで作るか、アプリを開き直して準備をやり直してください。"))
        return 1

    if args.mp < 0.2:
        print(_("注意: メガピクセル {mp} は低すぎます。0.2 未満だと緑の光のノイズが出ます。", mp=args.mp))
    if args.mp > 1.05:
        print(_("注意: メガピクセル {mp} は H3 のネイティブ上限(約1.0)を超えています。", mp=args.mp))

    images = sorted([f for f in os.listdir(folder)
                     if f.lower().endswith(IMAGE_EXTS)
                     and os.path.isfile(os.path.join(folder, f))], key=natural_key)
    if not images:
        print(_("画像が見つかりません: {folder}", folder=folder))
        return 1

    skip = read_skip_list(folder)
    if skip:
        before = len(images)
        images = [f for f in images if f.lower() not in skip]
        print(_("skip.txt により {n} 枚を除外しました。", n=before - len(images)))
        if not images:
            print(_("すべての画像が除外されています。"))
            return 1

    folder_list = []
    if os.path.isfile(os.path.join(folder, "prompts.txt")):
        folder_list = parse_prompt_list(os.path.join(folder, "prompts.txt"))
    folder_single = None
    if os.path.isfile(os.path.join(folder, "prompt.txt")):
        folder_single = read_text(os.path.join(folder, "prompt.txt")).strip() or None

    cli_prompt = args.prompt
    if any(not resolve_prompts(os.path.join(folder, f), folder_list, folder_single, cli_prompt)[0]
           for f in images):
        print(_("プロンプトが見つからない画像があります。プロンプトを入れてから始めてください。"))
        return 1

    # 実行する組み合わせ (画像 × プロンプト) を先に作る
    fname = safe_name(os.path.basename(folder.rstrip("\\/")))
    if args.outdir:
        out_dir = os.path.abspath(args.outdir.strip('"'))
    else:
        out_dir = os.path.join(OUTPUT_DIR, "video", "batch", fname)
    os.makedirs(out_dir, exist_ok=True)

    # ComfyUI は自分の output フォルダの中にしか保存できない。
    # 外を指定されたときは、いつもの場所に作ってから移す。
    rel = None
    try:
        r = os.path.relpath(out_dir, OUTPUT_DIR)
        if not r.startswith(".."):
            rel = r.replace("\\", "/")
    except Exception:
        pass
    prefix_base = rel if rel else f"video/batch/{fname}"
    move_after = rel is None

    # 出来ている動画は「今回の保存先」と「この画像フォルダ」の組み合わせでだけ探す。
    # 保存先（日付フォルダを含む）か画像フォルダが変われば、同じ画像でも何度でも作れる
    if move_after:
        print(_("保存先: {out}（生成後にここへ移します）", out=out_dir))
    elif args.outdir:
        print(_("保存先: {out}", out=out_dir))
    done_set = load_done([os.path.normpath(out_dir)], folder)
    jobs = []
    for img in images:
        prompts, src = resolve_prompts(os.path.join(folder, img), folder_list,
                                       folder_single, cli_prompt)
        stem = safe_name(os.path.splitext(img)[0])
        count = max(1, args.count)
        # 案ごとに別のseed。同じ案番号どうしはプロンプトが違っても同じseed（比べやすい）
        seeds_for_image = [random.randint(0, 2**50) for _i in range(count)]
        for idx, prompt in enumerate(prompts, 1):
            base_name = stem if len(prompts) == 1 else f"{stem}_p{idx}"
            for k in range(1, count + 1):
                name = base_name if count == 1 else f"{base_name}_v{k}"
                if args.seed is not None:
                    seed = args.seed + (k - 1)
                elif args.vary_seed:
                    seed = random.randint(0, 2**50)
                else:
                    seed = seeds_for_image[k - 1]
                chained = bool(args.chain) and idx > 1
                key = (img.lower(), prompt, k, chained, idx if chained else None)
                already = key in done_set
                jobs.append({"img": img, "idx": idx, "of": len(prompts), "prompt": prompt,
                             "src": src, "name": name, "seed": seed,
                             "var": k, "vars": count, "chain": chained,
                             "done_path": done_set.get(key),
                             # 出来ていても飛ばさず毎回作る。同じ名前があれば
                             # 00002, 00003… と番号を進めて保存する
                             "skip": False})

    if args.chain:
        # つなげて作るときは「組ごと」に進める:
        #   写真1: 組1（プロンプト1→2→3→4）→ 組2（1→2→3→4）… → 写真2 …
        # こうすると1組できるたびに、すぐ1本にまとめられる
        order = {img: i for i, img in enumerate(images)}
        jobs.sort(key=lambda j: (order.get(j["img"], 0), j["var"], j["idx"]))

    todo = [j for j in jobs if not j["skip"]]
    length = frame_count(args.seconds)

    # このフォルダをどの設定で処理したかを残す（次回、設定が変わったか判定するため）
    try:
        json.dump({"mp": args.mp, "seconds": args.seconds, "steps": steps, "mode": args.mode,
                   "silent": bool(args.silent), "length": length},
                  open(os.path.join(out_dir, "run_settings.json"), "w", encoding="utf-8"),
                  ensure_ascii=False)
    except Exception:
        pass
    print(_("フォルダ: {folder}", folder=folder))
    if args.silent:
        print(_("画像 {n} 枚 / {mp}MP / {frames}フレーム({sec:.1f}秒) / steps={steps} / 音声なし",
                n=len(images), mp=args.mp, frames=length, sec=length / 24, steps=steps))
    else:
        print(_("画像 {n} 枚 / {mp}MP / {frames}フレーム({sec:.1f}秒) / steps={steps} / 音声あり",
                n=len(images), mp=args.mp, frames=length, sec=length / 24, steps=steps))
    print(_("速さ: {mode}（{steps}ステップ）", mode=_(MODES.MODE_LABELS[args.mode]), steps=steps))
    nprompts = max(j["of"] for j in jobs)
    if nprompts > 1:
        per = nprompts * max(1, args.count)
        print(_("プロンプト {n} 種類（1枚の画像につき、プロンプト1から順に {per} 本ずつ作ります）:",
                n=nprompts, per=per))
        first = jobs[0]["img"]
        for j in jobs:      # 最初の画像の、案1だけを並べる（＝プロンプトの一覧）
            if j["img"] != first:
                break
            if j["var"] != 1:
                continue
            body = j["prompt"].replace("\n", " ")
            print(f"  {j['idx']}. {body[:60]}{'…' if len(body) > 60 else ''}")
    if args.chain and nprompts > 1:
        print(_("つなげて作る: プロンプト2からは、前のプロンプトの動画の最後の場面を元に作ります。"))
    if suffix:
        print(_("全部のプロンプトの末尾に足す文: {suffix}", suffix=suffix))
    print(_("作る動画 {n} 本（スキップ {skipped} 本）  出力先: {out}",
            n=len(todo), skipped=len(jobs) - len(todo), out=out_dir))
    print(f"[TOTAL] {len(todo)}")
    print("-" * 60)

    input_sub = os.path.join(INPUT_DIR, "batch", fname)
    os.makedirs(input_sub, exist_ok=True)
    log_path = os.path.join(out_dir, NM.LOG_NAME)
    new_log = not os.path.exists(log_path)

    done = skipped = failed = jumped = 0
    run_t0 = time.time()
    run_started = datetime.datetime.now()
    interrupted = False
    paused = False          # 「この1本で停止」で止まった（作りかけは無い）
    durations = []
    copied = set()
    with open(log_path, "a", newline="", encoding="utf-8-sig") as lf:
        log = csv.writer(lf)
        if new_log:
            log.writerow(NM.LOG_HEADER)
        n = 0
        last_video = {}     # (画像, 案) → (プロンプト番号, 出来た動画)。つなげて作るときに使う
        merge_base = os.path.abspath(args.basedir.strip('"')) if args.basedir else out_dir
        merge_on = bool(args.chain and args.merge_chains)
        merge_dest = os.path.abspath(args.merge_dest.strip('"')) if args.merge_dest else None
        cur_img = None
        cur_of = 1
        cur_var = 1
        cur_vars = 1
        made_in_img = False      # 今の組（写真×組）で新しく作った動画があるか
        shown_wrap = False

        def merge_now(img, of, var=None, nvars=1):
            """1組（プロンプト1→最後まで）ができたら、つないだ動画を1本にまとめる。"""
            if not merge_on or not img or of < 2:
                return
            try:
                here = os.path.dirname(os.path.abspath(__file__))
                if here not in sys.path:
                    sys.path.insert(0, here)
                import join_videos
                if nvars > 1:
                    print("  " + _("{img} の組{var}を1本にまとめます…", img=img, var=var))
                else:
                    print("  " + _("{img} の分を1本にまとめます…", img=img))
                with contextlib.redirect_stdout(io.StringIO()):   # 結合の細かい表示は出さない
                    results = join_videos.merge_image(merge_base, img, of, var=var,
                                                      many=nvars > 1, dest=merge_dest)
                if not results:
                    print("  " + _("まとめる動画が見つかりませんでした"))
                for var, out, note in results:
                    many = len(results) > 1
                    if out and many:
                        print("  → " + _("まとめました（案{var}）: {name}（{note}）",
                                        var=var, name=os.path.basename(out), note=note))
                    elif out:
                        print("  → " + _("まとめました: {name}（{note}）", name=os.path.basename(out), note=note))
                    elif many:
                        print("  → " + _("（案{var}）{note}", var=var, note=note))
                    else:
                        print(f"  → {note}")
            except Exception as e:
                print("  " + _("まとめられませんでした: {err}", err=e))

        for j in jobs:
            if (j["img"], j["var"]) != (cur_img, cur_var):   # 次の組に移る前に、前の組をまとめる
                if made_in_img:
                    merge_now(cur_img, cur_of, cur_var, cur_vars)
                cur_img, cur_of, made_in_img = j["img"], j["of"], False
                cur_var, cur_vars = j["var"], j.get("vars", 1)
            if stop_requested():        # 次の1本に入る前にも中止を確認する
                print()
                print(_("中止します…"))
                interrupted = True
                break
            if stop_after_requested() and not j["skip"]:
                print()
                print(_("予約どおり、ここで停止します（作りかけの動画はありません）。"))
                interrupted = True
                paused = True
                break
            chain_key = (j["img"], j["var"])
            if j["skip"]:
                print("[-] " + _("{name} … 出力済みのためスキップ", name=j["name"]))
                skipped += 1
                last_video[chain_key] = (j["idx"], j["done_path"])
                continue
            n += 1
            label = f"[{n}/{len(todo)}] {j['img']}"
            if j["of"] > 1:
                label += f" ({j['idx']}/{j['of']})"
            if j.get("vars", 1) > 1:
                label += " " + _("(案{v}/{n})", v=j["var"], n=j["vars"])

            start_mark = NM.START_CHAIN if j["chain"] else NM.START_IMAGE
            if j["chain"]:
                prev = last_video.get(chain_key)
                if not prev or prev[0] != j["idx"] - 1 or not prev[1]:
                    why = _("前のプロンプトの動画が無いため、つなげて作れません")
                    print(f"{label}  {why}")
                    log.writerow([datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), j["img"],
                                  j["idx"], j["prompt"], j["seed"], j["src"], NM.RESULT_FAILED, "", why,
                                  j.get("var", 1), start_mark, folder, suffix])
                    lf.flush()
                    failed += 1
                    last_video.pop(chain_key, None)
                    continue
                start_png = f"{j['name']}_start.png"
                err = extract_last_frame(prev[1], os.path.join(input_sub, start_png))
                if err:
                    why = _("前の動画の最後の場面を取り出せませんでした: {err}", err=err)
                    print(f"{label}  {why}")
                    log.writerow([datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), j["img"],
                                  j["idx"], j["prompt"], j["seed"], j["src"], NM.RESULT_FAILED, "", why,
                                  j.get("var", 1), start_mark, folder, suffix])
                    lf.flush()
                    failed += 1
                    last_video.pop(chain_key, None)
                    continue
                image_rel = f"batch/{fname}/{start_png}"
                label += " " + _("← {name} の最後の場面から", name=os.path.basename(prev[1]))
            else:
                if j["img"] not in copied:
                    shutil.copy2(os.path.join(folder, j["img"]),
                                 os.path.join(input_sub, j["img"]))
                    copied.add(j["img"])
                image_rel = f"batch/{fname}/{j['img']}"
            if args.mode == "normal":
                text = with_suffix(j["prompt"], suffix)
            else:
                text = wrap_prompt(j["prompt"], suffix)
                if not shown_wrap:
                    print("  " + _("高速用に整えた文: {prompt}", prompt=text.replace("\n", " ")))
                    shown_wrap = True
            wf = build_workflow(image_rel, text, args.mp, length, steps, j["seed"],
                                f"{prefix_base}/{j['name']}", args.silent, mode=args.mode)

            body = j["prompt"].replace("\n", " ")
            print(f"[ACTIVE] {j['img']}")
            print(f"{label}  seed={j['seed']}  {body[:50]}{'…' if len(body) > 50 else ''}")
            try:
                res = api("/prompt", {"prompt": wf, "client_id": "h3_batch_i2v"})
                # GUI がこの番号を見て「次の動画」ボタンで今の1本だけを止める
                print(f"[JOB] {res['prompt_id']}", flush=True)
            except urllib.error.HTTPError as e:
                b = e.read().decode("utf-8", "replace")[:500]
                print("  " + _("投入エラー: {err}", err=b))
                log.writerow([datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), j["img"],
                              j["idx"], j["prompt"], j["seed"], j["src"], NM.RESULT_SUBMIT_FAILED, "", b,
                              j.get("var", 1), start_mark, folder, suffix])
                last_video.pop(chain_key, None)
                lf.flush()
                failed += 1
                continue

            try:
                ok, sec, info = wait_for(res["prompt_id"], label)
            except (KeyboardInterrupt, StopRequested):
                print()
                print(_("中断します…"))
                cancel_job(res["prompt_id"])
                log.writerow([datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), j["img"],
                              j["idx"], j["prompt"], j["seed"], j["src"], NM.RESULT_INTERRUPTED, "", "",
                              j.get("var", 1), start_mark, folder, suffix])
                lf.flush()
                interrupted = True
                break
            if ok is True and move_after and info:
                moved = []
                for rel_path in info.split(";"):
                    src = os.path.join(OUTPUT_DIR, rel_path)
                    if os.path.isfile(src):
                        dst = unique_dest(out_dir, os.path.basename(src))
                        try:
                            shutil.move(src, dst)
                            moved.append(dst)
                        except Exception as e:
                            print("  " + _("移動できませんでした: {err}", err=e))
                            moved.append(src)
                if moved:
                    info = ";".join(moved)

            state = {True: NM.RESULT_OK, False: NM.RESULT_FAILED, "skipped": NM.RESULT_SKIPPED}[ok]
            log.writerow([datetime.datetime.now().strftime("%Y-%m-%d %H:%M"), j["img"], j["idx"],
                          j["prompt"], j["seed"], j["src"], state, f"{sec:.0f}", info,
                          j.get("var", 1), start_mark, folder, suffix])
            lf.flush()
            # 次のプロンプトをつなげるために、出来た動画の場所を覚えておく
            made = None
            if ok is True and info:
                for o in info.split(";"):
                    pth = o if os.path.isabs(o) else os.path.join(OUTPUT_DIR, o)
                    if pth.lower().endswith(".mp4") and os.path.isfile(pth):
                        made = pth
                        break
            if made:
                last_video[chain_key] = (j["idx"], made)
                made_in_img = True
            else:
                last_video.pop(chain_key, None)
            if ok == "skipped":
                jumped += 1
                print("  " + _("この1本は飛ばしました（{min:.1f}分）", min=sec / 60))
                print("[SKIPPED]")
            elif ok:
                done += 1
                durations.append(sec)
                remain = len(todo) - n
                eta = ""
                if remain:
                    m = sum(durations) / len(durations) * remain / 60
                    eta = "  " + _("残り{n}本 約{min:.0f}分", n=remain, min=m)
                print("  " + _("完了 {min:.1f}分", min=sec / 60) + eta)
                print(f"[DONE] {sec / 60:.1f}")
            else:
                failed += 1
                print("  " + _("失敗: {info}", info=info))
                print("[FAILED]")

        if made_in_img and not interrupted:   # 最後の組の分
            merge_now(cur_img, cur_of, cur_var, cur_vars)

    if move_after:      # 一時的に使った既定フォルダが空なら片付ける
        tmp_dir = os.path.join(OUTPUT_DIR, prefix_base.replace("/", os.sep))
        try:
            if os.path.isdir(tmp_dir) and not os.listdir(tmp_dir):
                os.rmdir(tmp_dir)
        except Exception:
            pass

    print("-" * 60)
    if interrupted:
        rest = len(todo) - done - failed - jumped
        print(_("中断しました。完了 {done} 本 / 残り {rest} 本", done=done, rest=rest))
        print(_("もう一度「動画を作る」を押せば、続きから作ります。"))
    else:
        if jumped:
            print(_("完了 {done} 本 / スキップ {skipped} 本 / 飛ばした {jumped} 本 / 失敗 {failed} 本",
                    done=done, skipped=skipped, jumped=jumped, failed=failed))
        else:
            print(_("完了 {done} 本 / スキップ {skipped} 本 / 失敗 {failed} 本",
                    done=done, skipped=skipped, failed=failed))
    print(_("出力先: {out}", out=out_dir))


    if interrupted:
        return 1
    return 0 if failed == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
