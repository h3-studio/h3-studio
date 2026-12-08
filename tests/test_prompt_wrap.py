import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "h3studio", "scripts"))

import h3s_modes as M  # noqa: E402
from prompt_wrap import split_prompt, wrap_prompt  # noqa: E402

HEAD = ("integrated_multimodal_description: [Shot 1] A fixed shot that keeps the exact look, "
        "style and framing of the first frame. ")
TAIL = (". The camera stays completely still with no zoom and no push-in. "
        "Movements and expressions stay natural and subtle.\n\n")


def test_modes():
    assert M.MODE_VALUES == ["normal", "fast", "fastest"]
    assert M.MODE_STEPS == {"normal": 20, "fast": 4, "fastest": 2}
    assert set(M.MODE_LABELS) == set(M.MODE_VALUES)
    assert M.ADAPTERS == {"fast": "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors",
                          "fastest": "pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors"}


def test_same_as_the_tested_wrap():
    """試験で効いた形と同じになる。"""
    got = wrap_prompt("Lake at sunset, gentle waves, birds flying. Sound: Small wind and water sounds")
    assert got == (HEAD + "Lake at sunset, gentle waves, birds flying" + TAIL
                   + "overall_soundscape: Small wind and water sounds.\n\nnon_diegetic_music: None.")


def test_no_labels_gets_default_sound():
    got = wrap_prompt("The woman smiles.")
    assert got.startswith(HEAD + "The woman smiles" + TAIL)
    assert "overall_soundscape: Natural ambient sound matching the scene." in got
    assert got.endswith("non_diegetic_music: None.")


def test_audio_and_music_any_case():
    assert split_prompt("A dog runs. audio: barking. MUSIC: soft piano") == (
        "A dog runs", "barking", "soft piano")
    # 目印の後ろは次の目印の前まで（Music: の後ろの「A street」も音楽に入る）
    assert split_prompt("Music: drums. A street. Sound: cars") == ("", "cars", "drums. A street")


def test_official_format_is_left_alone():
    p = "Integrated_Multimodal_Description: [Shot 1] something"
    assert wrap_prompt(p) == p
    assert wrap_prompt(p, "Full body.") == p + "\nFull body."


def test_suffix_goes_to_the_picture_part():
    got = wrap_prompt("A lake. Sound: wind", "Full body shot,\n  fixed camera.")
    assert (HEAD + "A lake. Full body shot, fixed camera" + TAIL) in got
    assert "overall_soundscape: wind." in got


def test_spaces_newlines_and_dots_are_tidied():
    got = wrap_prompt("  A lake...\n at dawn.  ")
    assert (HEAD + "A lake... at dawn" + TAIL) in got
    assert ".." not in got.replace("A lake...", "")


def test_empty_prompt():
    assert (HEAD + "The scene comes to life" + TAIL) in wrap_prompt("")
