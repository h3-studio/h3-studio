"""速さのモード（ふつう・高速・最速）。画面と生成スクリプトの両方が使う。

生成スクリプトは ComfyUI 付属の Python で scripts フォルダから単独で動くので、
文言の部品はどちらの読み込み方でも取れるようにする。
"""
try:
    from h3s_i18n import N_
except ImportError:          # 画面（h3studio パッケージ）から読むとき
    from h3studio.scripts.h3s_i18n import N_

MODE_VALUES = ["normal", "fast", "fastest"]
MODE_LABELS = {"normal": N_("ふつう"), "fast": N_("高速"), "fastest": N_("最速")}
MODE_STEPS = {"normal": 20, "fast": 4, "fastest": 2}
# pi-H3 1.5 のアダプター（ComfyUI の models/loras に置く）
ADAPTERS = {"fast": "pi_h3_1_5_4step_dwd_adapter_int8_convrot.safetensors",
            "fastest": "pi_h3_1_5_2step_dwd_adapter_int8_convrot.safetensors"}
