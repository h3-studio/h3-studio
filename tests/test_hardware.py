import subprocess

from h3studio import hardware as hw


def test_parse_nvidia_smi():
    text = "NVIDIA GeForce RTX 4070 SUPER, 12282\nNVIDIA GeForce RTX 3060, 12288\n"
    assert hw.parse_nvidia_smi(text) == [("NVIDIA GeForce RTX 4070 SUPER", 12282),
                                         ("NVIDIA GeForce RTX 3060", 12288)]


def test_parse_ignores_garbage():
    assert hw.parse_nvidia_smi("No devices were found\n") == []


def test_query_gpus_without_nvidia_smi():
    def run(*a, **k):
        raise FileNotFoundError
    assert hw.query_gpus(run=run) == []


def test_query_gpus_ok():
    def run(*a, **k):
        return subprocess.CompletedProcess(a, 0, stdout="RTX 4090, 24564\n", stderr="")
    assert hw.query_gpus(run=run) == [("RTX 4090", 24564)]


def test_evaluate_all_ok():
    checks = hw.evaluate([("NVIDIA GeForce RTX 4070 SUPER", 12282)], 63.8, 500)
    assert [c.ok for c in checks] == [True, True, True]
    assert checks[0].show_value() == "NVIDIA GeForce RTX 4070 SUPER（12GB）"


def test_evaluate_small_gpu_and_ram_and_disk():
    checks = hw.evaluate([("RTX 3060 Ti", 8192)], 32, 20)
    assert [c.ok for c in checks] == [False, False, False]
    assert all(c.advice for c in checks)


def test_evaluate_no_gpu():
    checks = hw.evaluate([], 64, 100)
    assert checks[0].ok is False
    assert "NVIDIA" in checks[0].value


def test_free_disk_for_missing_folder(tmp_path):
    assert hw.free_disk_gb(str(tmp_path / "まだ無い" / "フォルダ")) > 0


def test_total_ram_is_positive():
    assert hw.total_ram_gb() > 1
