from h3studio.scripts import h3s_i18n as I
from h3studio.ui import fonts


def test_family_is_cached_per_language(monkeypatch):
    fonts._cache.clear()
    calls = []
    monkeypatch.setattr(fonts.tkfont, "families", lambda root=None: calls.append(1) or ["Yu Gothic UI"])
    I.set_language("ja")
    fonts.family()
    fonts.family()
    assert len(calls) == 1
    fonts._cache.clear()
