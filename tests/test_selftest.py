from medconv.cli import main


def test_selftest_passes(capsys, tmp_path, monkeypatch):
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setenv("MEDCONV_SETTINGS", str(tmp_path / "s.ini"))
    assert main(["selftest", "--gui"]) == 0
    out = capsys.readouterr().out
    assert "all checks passed" in out and "FAIL" not in out
