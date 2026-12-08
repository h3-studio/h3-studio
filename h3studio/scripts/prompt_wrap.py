"""高速・最速（pi-H3）のときだけ、書かれた文を MiniMax H3 の公式の書式に包む。

短い文のまま pi-H3 で作ると、カメラが寄る・表情が大げさになる。公式の書式に
「カメラを止める」「元の画像の見た目を保つ」を足すと、ほぼ直る（2026-12-08 の試験）。
"""
import re

OFFICIAL = re.compile(r"integrated_multimodal_description\s*:", re.I)
LABEL = re.compile(r"\b(sound|audio|music)\s*:", re.I)
DEFAULT_VISUAL = "The scene comes to life"
DEFAULT_SOUND = "Natural ambient sound matching the scene"
TEMPLATE = (
    "integrated_multimodal_description: [Shot 1] A fixed shot that keeps the exact look, "
    "style and framing of the first frame. {visual}. The camera stays completely still with "
    "no zoom and no push-in. Movements and expressions stay natural and subtle.\n\n"
    "overall_soundscape: {sound}.\n\n"
    "non_diegetic_music: {music}.")


def _tidy(text):
    """改行・続く空白を1つにまとめ、末尾の「.」と空白を取る（書式の側で「.」を付ける）。"""
    text = " ".join(text.split())
    while text.endswith(".") and not text.endswith("..."):
        text = text[:-1].rstrip()
    return text.rstrip()


def split_prompt(prompt):
    """文を (絵, 音, 音楽) に分ける。目印 Sound:/Audio: の後ろは音、Music: の後ろは音楽。"""
    parts = {"visual": [], "sound": [], "music": []}
    cur, pos = "visual", 0
    for m in LABEL.finditer(prompt):
        parts[cur].append(prompt[pos:m.start()])
        cur = "music" if m.group(1).lower() == "music" else "sound"
        pos = m.end()
    parts[cur].append(prompt[pos:])
    return tuple(_tidy(" ".join(parts[k])) for k in ("visual", "sound", "music"))


def wrap_prompt(prompt, suffix=""):
    """公式の書式に包んだ文を返す。すでに公式の書式なら、末尾の文を足すだけ。"""
    suffix = " ".join((suffix or "").split())
    if OFFICIAL.search(prompt or ""):
        return f"{prompt}\n{suffix}" if suffix else prompt
    visual, sound, music = split_prompt(prompt or "")
    extra = _tidy(suffix)
    if extra:
        visual = f"{visual}. {extra}" if visual else extra
    return TEMPLATE.format(visual=visual or DEFAULT_VISUAL, sound=sound or DEFAULT_SOUND,
                           music=music or "None")
