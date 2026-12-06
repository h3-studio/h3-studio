"""フォルダ内の mp4 をファイル名順に 1 本へ繋げる。

使い方: H3 動画スタジオの「動画を繋げる」ボタンから呼ばれる
出力:   そのフォルダ内に「_joined_<フォルダ名>.mp4」

- 全動画の形式 (解像度・fps・コーデック・音声) が揃っていれば再エンコードなしで結合 (劣化なし・数秒)
- 揃っていなければ 1 本目のサイズに合わせて変換してから結合 (余白は黒帯、音声の無い動画は無音を補う)
- 「_joined_」（昔の「_連結_」も）で始まるファイルと「_silent.mp4」で終わるファイルは対象外

--chains <保存先の親フォルダ>:
  H3 動画スタジオの「つなげて作る」で出来た動画を、画像ごと（1枚あたり複数本なら案ごと）に
  プロンプト1→2→3…の順で1本にまとめ、<保存先の親フォルダ> の中の「merged」フォルダ（昔の「まとめ」があればそちら）に書き出す。
  どの動画がどの画像の何番目かは batch_log.csv（親フォルダと日付フォルダ）から読む。
"""
import csv
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
import h3s_names as NM  # noqa: E402
import h3s_i18n  # noqa: E402
from h3s_i18n import _  # noqa: E402

h3s_i18n.init_from_env()

FFBIN = os.environ.get("H3S_FFBIN", "")


def _tool(name):
    p = os.path.join(FFBIN, name + ".exe") if FFBIN else ""
    return p if p and os.path.isfile(p) else (shutil.which(name) or name)


FFMPEG = _tool("ffmpeg")
FFPROBE = _tool("ffprobe")
COMFY_OUTPUT = os.path.join(os.environ.get("H3S_COMFY_DIR") or os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "ComfyUI"), "output")


def natural_key(s):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def probe(path):
    out = subprocess.run([FFPROBE, "-v", "error", "-show_streams", "-show_format",
                          "-of", "json", path], capture_output=True, text=True, encoding="utf-8")
    d = json.loads(out.stdout or "{}")
    v = next((s for s in d.get("streams", []) if s["codec_type"] == "video"), None)
    a = next((s for s in d.get("streams", []) if s["codec_type"] == "audio"), None)
    if v is None:
        return None
    return {
        "w": int(v["width"]), "h": int(v["height"]),
        "fps": v.get("r_frame_rate"), "vcodec": v.get("codec_name"), "pix": v.get("pix_fmt"),
        "acodec": a and a.get("codec_name"), "rate": a and a.get("sample_rate"),
        "ch": a and a.get("channels"),
        "dur": float(d.get("format", {}).get("duration", 0) or 0),
        "vdur": float(v.get("duration") or d.get("format", {}).get("duration", 0) or 0),
    }


def run(cmd):
    r = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if r.returncode != 0:
        print(r.stderr[-1500:])
        raise SystemExit(_("ffmpeg でエラーが発生しました。"))


def concat_copy(files, out, silent):
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as lf:
        for f in files:
            lf.write("file '" + f.replace("'", "'\\''") + "'\n")
        listfile = lf.name
    try:
        cmd = [FFMPEG, "-y", "-loglevel", "error", "-f", "concat", "-safe", "0",
               "-i", listfile, "-c", "copy", "-movflags", "+faststart"]
        if silent:
            cmd += ["-an"]
        run(cmd + [out])
    finally:
        os.remove(listfile)


def normalize(src, dst, w, h, fps, silent, has_audio, vdur):
    vf = (f"scale={w}:{h}:force_original_aspect_ratio=decrease,"
          f"pad={w}:{h}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,fps={fps},format=yuv420p")
    cmd = [FFMPEG, "-y", "-loglevel", "error", "-i", src]
    if not silent and not has_audio:
        cmd += ["-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
    cmd += ["-vf", vf, "-c:v", "libx264", "-crf", "18", "-preset", "medium"]
    if silent:
        cmd += ["-an"]
    else:
        if not has_audio:
            cmd += ["-map", "0:v:0", "-map", "1:a:0"]
        # 音声を映像とぴったり同じ長さにする (つなぎ目で映像に隙間ができないように)
        cmd += ["-af", "apad", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]
    run(cmd + ["-t", f"{vdur:.6f}", dst])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("folder", nargs="?")
    ap.add_argument("--silent", action="store_true", help="音声なしで書き出す")
    ap.add_argument("--dest", default=None, help="--chains で、まとめた動画の置き場所")
    ap.add_argument("--chains", default=None,
                    help="つなげて作った動画を画像ごとに1本にまとめる（保存先の親フォルダを指定）")
    args = ap.parse_args()
    if args.chains:
        return chains_main(args.chains, args.silent, args.dest)

    if not args.folder:
        print(_("繋げたい動画の入ったフォルダを指定してください。"))
        return 1
    folder = os.path.abspath(args.folder.strip('"'))
    if not os.path.isdir(folder):
        print(_("フォルダが見つかりません: {folder}", folder=folder))
        return 1

    names = sorted([f for f in os.listdir(folder)
                    if f.lower().endswith(".mp4") and not f.startswith(NM.JOINED_PREFIXES + NM.CHAIN_PREFIXES)
                    and not f.lower().endswith("_silent.mp4")], key=natural_key)
    if len(names) < 2:
        print(_("繋げる動画が {n} 本しかありません: {folder}", n=len(names), folder=folder))
        return 1

    files = [os.path.join(folder, n) for n in names]
    infos = [probe(f) for f in files]
    bad = [n for n, i in zip(names, infos) if i is None]
    if bad:
        print(_("読み込めない動画があります: {names}", names=", ".join(bad)))
        return 1

    print(_("フォルダ: {folder}", folder=folder))
    print(_("{n} 本を次の順で繋げます:", n=len(names)))
    total = 0.0
    for n, i in zip(names, infos):
        total += i["dur"]
        if i["acodec"]:
            print("  " + _("{name}  {w}x{h}  {sec:.1f}秒  音声あり", name=n, w=i["w"], h=i["h"], sec=i["dur"]))
        else:
            print("  " + _("{name}  {w}x{h}  {sec:.1f}秒  音声なし", name=n, w=i["w"], h=i["h"], sec=i["dur"]))

    base = os.path.basename(folder.rstrip("\\/"))
    out = os.path.join(folder, f"{NM.JOINED_PREFIX}{base}.mp4")
    join_files(files, infos, out, args.silent)
    res = probe(out)
    print("-" * 60)
    print(_("完成: {out}", out=out))
    if res["acodec"]:
        print(_("長さ {sec:.1f}秒（元の合計 {total:.1f}秒） / {w}x{h} / 音声あり",
                sec=res["dur"], total=total, w=res["w"], h=res["h"]))
    else:
        print(_("長さ {sec:.1f}秒（元の合計 {total:.1f}秒） / {w}x{h} / 音声なし",
                sec=res["dur"], total=total, w=res["w"], h=res["h"]))
    return 0


def join_files(files, infos, out, silent):
    """files を順に1本へ。形式が揃っていれば再エンコードなし、違えば1本目に合わせて変換。"""
    keys = {(i["w"], i["h"], i["fps"], i["vcodec"], i["pix"], i["acodec"], i["rate"], i["ch"])
            for i in infos}
    if len(keys) == 1 and (silent or infos[0]["acodec"]):
        print(_("形式がすべて同じなので、再エンコードせずに結合します（画質の劣化なし）。"))
        concat_copy(files, out, silent)
    else:
        w, h = infos[0]["w"], infos[0]["h"]
        num, den = (infos[0]["fps"] or "24/1").split("/")
        fps = round(int(num) / int(den or 1), 3)
        print(_("形式が揃っていないので、1本目に合わせて {w}x{h} / {fps}fps に変換してから結合します。", w=w, h=h, fps=fps))
        tmp = tempfile.mkdtemp(prefix="join_")
        try:
            parts = []
            for k, (f, i) in enumerate(zip(files, infos), 1):
                print("  " + _("変換中 {k}/{n}: {name}", k=k, n=len(files), name=os.path.basename(f)))
                dst = os.path.join(tmp, f"{k:04d}.mp4")
                normalize(f, dst, w, h, fps, silent, bool(i["acodec"]), i["vdur"])
                parts.append(dst)
            concat_copy(parts, out, silent)
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


def find_chains(base):
    """batch_log.csv から、つなげて作った動画の組を集める。

    返り値: [(画像名, 案, [動画1, 動画2, ...])]。プロンプト1から途切れずに続いている分だけ。
    同じ画像・案・番号の動画が何度か作られていたら、いちばん新しいものを使う。
    """
    dirs = [base]
    for n in sorted(os.listdir(base)):
        p = os.path.join(base, n)
        if os.path.isdir(p) and re.fullmatch(r"\d{8}", n):
            dirs.append(p)
    rows = []
    for d in dirs:
        p = os.path.join(d, NM.LOG_NAME)
        if not os.path.isfile(p):
            continue
        try:
            got = list(csv.reader(open(p, encoding="utf-8-sig")))
        except Exception:
            continue
        for order, r in enumerate(got[1:]):
            if len(r) < 9 or not NM.is_ok(r[6]) or not r[2].strip().isdigit():
                continue
            path = None
            for o in [x for x in r[8].split(";") if x.lower().endswith(".mp4")]:
                for c in (o if os.path.isabs(o) else os.path.join(COMFY_OUTPUT, o),
                          os.path.join(d, os.path.basename(o))):
                    if os.path.isfile(c):
                        path = c
                        break
                if path:
                    break
            if not path:
                continue
            var = int(r[9]) if len(r) > 9 and r[9].strip().isdigit() else 1
            mark = r[10] if len(r) > 10 else ""
            rows.append((r[0], order, r[1], var, int(r[2]), mark, path))
    rows.sort(key=lambda x: (x[0], x[1]))          # 古い順。後から来たものが新しい
    latest = {}
    for when, order, img, var, idx, mark, path in rows:
        latest[(img, var, idx)] = (mark, path)
    groups = {}
    for (img, var, idx), v in latest.items():
        groups.setdefault((img, var), {})[idx] = v
    out = []
    for (img, var), by_idx in groups.items():
        seq = []
        i = 1
        while i in by_idx:
            mark, path = by_idx[i]
            if i > 1 and not NM.is_chain(mark):      # つなげずに作った動画とは混ぜない
                break
            seq.append(path)
            i += 1
        if len(seq) >= 2 and any(NM.is_chain(by_idx[k][0]) for k in range(2, len(seq) + 1)):
            out.append((img, var, seq))
    out.sort(key=lambda x: (natural_key(x[0]), x[1]))
    return out


def merge_image(base, img, need, silent=False, var=None, many=None, dest=None):
    """1枚の画像の、つないだ動画をまとめる（生成処理から画像ごとに呼ぶ）。

    need = プロンプトの数。プロンプト1から need 本そろった組だけまとめる。
    返り値: [(案, 出来た動画 or None, 説明)]
    """
    dest = dest or NM.existing_or_new(base, NM.MERGED_DIR, NM.LEGACY_MERGED_DIR)
    chains = [c for c in find_chains(base) if c[0].lower() == img.lower()
              and (var is None or c[1] == var)]
    results = []
    if not chains:
        return results
    many_vars = many if many is not None else (len(chains) > 1 or any(v > 1 for _name, v, _seq in chains))
    stem = os.path.splitext(img)[0]
    for _name, var, seq in chains:
        if len(seq) < need:
            results.append((var, None, _("{n}本しかつながっていないので、まとめませんでした", n=len(seq))))
            continue
        os.makedirs(dest, exist_ok=True)
        name = f"{NM.CHAIN_PREFIX}{stem}" + (f"_v{var}" if many_vars else "") + ".mp4"
        out = os.path.join(dest, name)
        infos = [probe(f) for f in seq[:need]]
        if any(i is None for i in infos):
            results.append((var, None, _("読み込めない動画があるので、まとめませんでした")))
            continue
        try:
            join_files(seq[:need], infos, out, silent)
        except SystemExit as e:
            results.append((var, None, _("まとめられませんでした: {err}", err=e)))
            continue
        res = probe(out)
        results.append((var, out, _("{n}本 → {sec:.1f}秒", n=len(seq[:need]), sec=res["dur"]) if res else ""))
    return results


def chains_main(base, silent, dest=None):
    base = os.path.abspath(base.strip('"'))
    if not os.path.isdir(base):
        print(_("保存先が見つかりません: {base}", base=base))
        return 1
    chains = find_chains(base)
    if not chains:
        print(_("つなげて作った動画が見つかりません（「つなげて作る」で2本以上つながった画像がありません）。"))
        print(_("保存先: {base}", base=base))
        return 1
    many_vars = any(v > 1 for _name, v, _seq in chains)
    dest = os.path.abspath(dest.strip('"')) if dest else NM.existing_or_new(base, NM.MERGED_DIR, NM.LEGACY_MERGED_DIR)
    os.makedirs(dest, exist_ok=True)
    print(_("つないだ動画を画像ごとに1本にまとめます（{n} 組）→ {dest}", n=len(chains), dest=dest))
    made = 0
    for img, var, seq in chains:
        stem = os.path.splitext(img)[0]
        name = f"{NM.CHAIN_PREFIX}{stem}" + (f"_v{var}" if many_vars else "") + ".mp4"
        out = os.path.join(dest, name)
        infos = [probe(f) for f in seq]
        if any(i is None for i in infos):
            print("  " + _("{img}: 読み込めない動画があるので飛ばしました", img=img))
            continue
        if many_vars:
            print("- " + _("{img}（案{var}）: {n} 本", img=img, var=var, n=len(seq)))
        else:
            print("- " + _("{img}: {n} 本", img=img, n=len(seq)))
        for f in seq:
            print(f"    {os.path.basename(f)}")
        try:
            join_files(seq, infos, out, silent)
        except SystemExit as e:
            print("  " + _("失敗しました: {err}", err=e))
            continue
        res = probe(out)
        print("  → " + _("{name}（{sec:.1f}秒）", name=name, sec=res["dur"]))
        made += 1
    print("-" * 60)
    print(_("まとめた動画 {n} 本: {dest}", n=made, dest=dest))
    print(f"[CHAIN_DIR] {dest}")
    return 0 if made else 1


if __name__ == "__main__":
    sys.exit(main())
