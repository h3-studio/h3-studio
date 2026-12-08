"""準備で取ってくるファイルの一覧と、途中で切れても続きから取れるダウンロード。"""
import errno
import hashlib
import http.client
import os
import re
import urllib.error
import urllib.request
from dataclasses import dataclass

from h3studio.scripts.h3s_i18n import N_, _

USER_AGENT = "H3VideoStudio"
# モデルは決まった版（コミット）に固定する。main を指すと、置き換えられたときに大きさ・sha が合わなくなる
HF_COMMIT = "4b53a35191437de05370da548e59aeabe2a5a09a"
HF = f"https://huggingface.co/Comfy-Org/MiniMax-H3/resolve/{HF_COMMIT}/"


@dataclass(frozen=True)
class Asset:
    key: str
    label: str
    url: str
    filename: str
    size: int = 0        # 0 = 決まっていない（取るたびに中身が変わるもの）
    sha256: str = ""


SEVEN_ZIP = Asset("7zr", N_("展開用の道具（7-Zip）"),
                  "https://github.com/ip7z/7zip/releases/download/26.06/7zr.exe", "7zr.exe",
                  600064, "e80db2dad715a6c5adabe292d31ed54e11f4e9b99ca349827b50573b175891bc")
COMFY_TAG = "v0.46.0"     # 済んだ印にもこの版を書く（違えば版上げ）
COMFY = Asset("comfyui", N_("ComfyUI 本体"),
              f"https://github.com/Comfy-Org/ComfyUI/releases/download/{COMFY_TAG}/"
              "ComfyUI_windows_portable_nvidia.7z", "ComfyUI_windows_portable_nvidia.7z",
              2085169944, "6a5255c7ec01fdc54bdbd8e4507073cf6acda2fbeea74ae1829a50681af5fac6")
# 高速モード（pi-H3）の部品。ComfyUI 0.45 以上が要る
PIFLOW_COMMIT = "f259c78d494b16536626617104383ec0d88c0960"
PIFLOW = Asset("piflow", N_("高速モードの部品（ComfyUI-piFlow）"),
               f"https://github.com/Lakonik/ComfyUI-piFlow/archive/{PIFLOW_COMMIT}.zip",
               "ComfyUI-piFlow.zip",
               10855526, "ae2048aab618b5c84096019aad3a7b5538c5998fd4eb27f58fb085d192e0b947")
# 版の決まったビルド（中身が入れ替わらない）。zip の中は ffmpeg-8.1.2-essentials_build/bin/ffmpeg.exe など
FFMPEG = Asset("ffmpeg", N_("動画をまとめる道具（FFmpeg）"),
               "https://github.com/GyanD/codexffmpeg/releases/download/8.1.2/"
               "ffmpeg-8.1.2-essentials_build.zip", "ffmpeg.zip",
               109728040, "db580001caa24ac104c8cb856cd113a87b0a443f7bdf47d8c12b1d740584a2ec")
MODELS = [
    Asset("diffusion", N_("H3 モデル本体"), HF + "diffusion_models/minimax_h3_fl2va_pruned_int8_convrot.safetensors",
          "minimax_h3_fl2va_pruned_int8_convrot.safetensors",
          20970379616, "e889202c41dafb67b10d67b97f0d8541508036a6090af23425a5c2615d03c47a"),
    Asset("text_encoder", N_("H3 の文を読む部分"), HF + "text_encoders/qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
          "qwen3vl_32b_minimax_h3_nvfp4_awq.safetensors",
          15687142551, "35a88d51044231fe332301d7a62aa81e3f2cba62febeb446e2c1e3e0ef76f2c6"),
    Asset("video_vae", N_("H3 の映像の変換部分"), HF + "vae/minimax_h3_video_vae_fp16.safetensors",
          "minimax_h3_video_vae_fp16.safetensors",
          5207808496, "7c1f131492e7eddacaac9069a61b81bdd39de5cc96561e677c5eab1cdce5e522"),
    Asset("audio_vae", N_("H3 の音の変換部分"), HF + "vae/minimax_h3_audio_vae_fp32.safetensors",
          "minimax_h3_audio_vae_fp32.safetensors",
          605254808, "8e505d95dd1561d47abd43d4238fd40d9bb1ae9e147ed0a4cba778d76ae4db48"),
]
PI_COMMIT = "dc5e89e06d898f014f705e6b1108fa5b25f3b396"
PI = f"https://huggingface.co/Lakonik/pi-H3/resolve/{PI_COMMIT}/"
ADAPTERS = [
    Asset("adapter_4step", N_("高速モードのアダプター（4ステップ）"),
          PI + "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors",
          "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors",
          2192176240, "107f17aa1b6e4e228f0fdfd7620090546c6b23fdc6a90d515a33dcfff7b7f3a6"),
    Asset("adapter_2step", N_("最速モードのアダプター（2ステップ）"),
          PI + "pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors",
          "pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors",
          2192176240, "486ec7a69badeafadc12876c6a45321f83dcbfb55775dd4f222e04657a3a9a5c"),
]
MODEL_SUBDIR = {"diffusion": "diffusion_models", "text_encoder": "text_encoders",
                "video_vae": "vae", "audio_vae": "vae",
                "adapter_4step": "loras", "adapter_2step": "loras"}
FFMPEG_APPROX = FFMPEG.size or 120 * 1024 * 1024    # 大きさの決まっていないときの、進み具合の目安


def by_key(key):
    for a in [SEVEN_ZIP, COMFY, PIFLOW, FFMPEG, *MODELS, *ADAPTERS]:
        if a.key == key:
            return a
    raise KeyError(key)


def size_of(asset):
    return asset.size or FFMPEG_APPROX


class DownloadError(Exception):
    """ダウンロードできなかった（もう一度押せば続きから取れることが多い）。"""


class DownloadStopped(Exception):
    """利用者が止めた。"""


def sha256_of(path, progress=None, stop=None, chunk=8 << 20):
    h = hashlib.sha256()
    done = 0
    total = os.path.getsize(path)
    with open(path, "rb") as f:
        while True:
            b = f.read(chunk)
            if not b:
                break
            h.update(b)
            done += len(b)
            if progress:
                progress(done, total)
            if stop and stop():
                raise DownloadStopped()
    return h.hexdigest()


DISK_FULL = N_("ディスクの空きが足りません。空きを増やしてから『続きから始める』を押してください。")
_WIN_DISK_FULL = (39, 112)        # ERROR_HANDLE_DISK_FULL・ERROR_DISK_FULL


class _Restart(Exception):
    """途中のファイルが相手と合わない（続きから取れない）。消して最初から取り直す合図。"""


def _is_disk_full(e):
    return e.errno == errno.ENOSPC or getattr(e, "winerror", None) in _WIN_DISK_FULL


def _content_range_start(value):
    """「bytes 100-299/300」の 100。読めなければ None。"""
    m = re.match(r"\s*bytes\s+(\d+)-", value or "")
    return int(m.group(1)) if m else None


def download(asset, dest, progress=None, stop=None, opener=urllib.request.urlopen,
             chunk=1 << 20, verify_progress=None):
    """asset を dest に保存する。途中のファイル（dest + ".part"）があれば続きから取る。

    相手が続きを受け付けない（HTTP 416）・頼んだ所と違う所から返してきたときは、
    途中のファイルを消して1回だけ最初から取り直す。"""
    if os.path.isfile(dest) and (not asset.size or os.path.getsize(dest) == asset.size):
        return dest
    os.makedirs(os.path.dirname(os.path.abspath(dest)), exist_ok=True)
    part = dest + ".part"
    for attempt in range(2):
        have = os.path.getsize(part) if os.path.isfile(part) else 0
        if asset.size and have > asset.size:
            os.remove(part)
            have = 0
        if asset.size and have == asset.size:
            break
        try:
            have = _fetch(asset, part, have, progress, stop, opener, chunk)
            break
        except _Restart:
            os.remove(part)
            if attempt:
                raise DownloadError(_("{label} を続きから取れませんでした。もう一度始めると最初から取ります。",
                                      label=_(asset.label))) from None
    if asset.size and have != asset.size:
        raise DownloadError(_("{label} のダウンロードが途中で切れました（もう一度始めると続きから取ります）",
                            label=_(asset.label)))
    if asset.sha256 and sha256_of(part, verify_progress, stop) != asset.sha256:
        os.remove(part)
        raise DownloadError(_("{label} のファイルが壊れていました。もう一度始めると取り直します。",
                            label=_(asset.label)))
    os.replace(part, dest)
    return dest


def _fetch(asset, part, have, progress, stop, opener, chunk):
    """1回分の通信。part に書き足して、書き終えた大きさを返す。"""
    headers = {"User-Agent": USER_AGENT}
    if have:
        headers["Range"] = f"bytes={have}-"
    try:
        resp = opener(urllib.request.Request(asset.url, headers=headers), timeout=60)
    except urllib.error.HTTPError as e:
        if e.code == 416 and have:
            raise _Restart() from e
        raise DownloadError(_("{label} をダウンロードできませんでした（HTTP {code}）",
                            label=_(asset.label), code=e.code)) from e
    except (urllib.error.URLError, OSError) as e:
        raise DownloadError(_("{label} をダウンロードできませんでした（{e}）", label=_(asset.label), e=e)) from e
    with resp:
        if have:
            if getattr(resp, "status", 200) != 206:
                have = 0                      # 続きから取れない相手なので最初から
            elif _content_range_start(resp.headers.get("Content-Range")) != have:
                raise _Restart()              # 頼んだ所と違う所から来た＝つなぐと壊れる
        length = resp.headers.get("Content-Length")
        total = asset.size or (have + int(length) if length else 0)
        try:
            with open(part, "ab" if have else "wb") as f:
                while True:
                    if stop and stop():
                        raise DownloadStopped()
                    try:
                        b = resp.read(chunk)
                    except (OSError, http.client.HTTPException) as e:
                        raise DownloadError(_("{label} のダウンロードが途中で切れました（もう一度始めると続きから取ります）",
                                          label=_(asset.label))) from e
                    if not b:
                        break
                    f.write(b)
                    have += len(b)
                    if progress:
                        progress(have, total)
        except OSError as e:
            if _is_disk_full(e):
                raise DownloadError(_(DISK_FULL)) from e
            raise
        # 短い本文は読み切りで空が返るだけなので、Content-Length と比べて確かめる
        if length is not None and have != total:
            raise DownloadError(_("{label} のダウンロードが途中で切れました（もう一度始めると続きから取ります）",
                                  label=_(asset.label)))
    return have
