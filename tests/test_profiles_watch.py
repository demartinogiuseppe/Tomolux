"""Export profiles and the watch folder."""

from __future__ import annotations

import json
import os
import shutil
import sys

import pytest

from tomolux.cli import main
from tomolux.profiles import BUILTIN, ExportOptions, all_profiles, delete_profile, load_profile, save_profile
from tomolux.watch import STATE_NAME, WatchState, scan_once, watch


@pytest.fixture(autouse=True)
def config_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("TOMOLUX_CONFIG_DIR", str(tmp_path / "config"))
    return tmp_path / "config"


def test_builtin_profiles_are_valid():
    for name, (_desc, opts) in BUILTIN.items():
        opts.validate()
        assert load_profile(name) is not opts  # a copy, safe to modify


def test_save_load_delete(config_dir):
    opts = ExportOptions(formats=["png", "dcm"], depth="16", colormap="hot", slab="mip:10", masks=[(0, 0, 5, 5)])
    path = save_profile("my-profile", opts)
    assert path.parent == config_dir / "profiles"
    assert load_profile("my-profile") == opts
    assert all_profiles()["my-profile"][2] is False
    for bad in ("../evil", "a b", "", "x/y"):
        with pytest.raises(ValueError):
            save_profile(bad, opts)
    with pytest.raises(ValueError):
        save_profile("bad", ExportOptions(formats=["bmp"]))
    (config_dir / "profiles" / "broken.json").write_text("{not json")
    assert "broken" not in all_profiles()
    assert delete_profile("my-profile") and not delete_profile("my-profile")
    with pytest.raises(KeyError):
        load_profile("my-profile")


def test_cli_profile_with_overrides(ct_series, tmp_path):
    folder, _ = ct_series
    out = tmp_path / "o"
    assert main(["convert", str(folder), "-o", str(out), "--profile", "archive"]) == 0
    assert {p.suffix for p in out.rglob("*") if p.is_file()} == {".png", ".mkv", ".json"}
    out2 = tmp_path / "o2"
    assert main(["convert", str(folder), "-o", str(out2), "--profile", "archive", "-f", "tiff"]) == 0
    assert {p.suffix for p in out2.rglob("*") if p.is_file()} == {".tiff", ".json"}  # -f wins, depth stays full
    assert main(["convert", str(folder), "-o", str(out2), "--profile", "nope"]) == 2


def test_cli_profiles_command(capsys):
    assert main(["profiles", "list"]) == 0
    listing = capsys.readouterr().out
    assert "teaching" in listing and "archive" in listing
    assert main(["profiles", "save", "mine", "-f", "png", "--annotate", "--scale", "3"]) == 0
    assert main(["profiles", "show", "mine"]) == 0
    shown = json.loads(capsys.readouterr().out.split("\n", 1)[1])
    assert shown["formats"] == ["png"] and shown["annotate"] is True and shown["scale"] == 3
    assert main(["profiles", "delete", "mine"]) == 0
    assert main(["profiles", "show", "mine"]) == 1


def _drop_exam(src_folder, dst_folder):
    shutil.copytree(src_folder, dst_folder)


def test_watch_waits_for_files_to_settle(ct_series, tmp_path):
    folder, _ = ct_series
    inbox, out = tmp_path / "inbox", tmp_path / "out"
    inbox.mkdir()
    _drop_exam(folder, inbox / "exam1")
    state, log = WatchState(), []
    opts = ExportOptions(formats=["png"])
    report = lambda level, msg: log.append(msg)  # noqa: E731
    assert scan_once(inbox, out, opts, state, report, settle=10, now=1000.0) == 0  # just arrived
    assert scan_once(inbox, out, opts, state, report, settle=10, now=1005.0) == 0  # still settling
    assert scan_once(inbox, out, opts, state, report, settle=10, now=1011.0) == 5  # converted
    assert len(list(out.rglob("*.png"))) == 5
    assert scan_once(inbox, out, opts, state, report, settle=10, now=1100.0) == 0  # nothing new
    _drop_exam(folder, inbox / "exam2")  # a second exam arrives later
    scan_once(inbox, out, opts, state, report, settle=10, now=1200.0)
    assert scan_once(inbox, out, opts, state, report, settle=10, now=1211.0) == 5


def test_watch_once_state_and_output_inside_input(ct_series, tmp_path):
    folder, _ = ct_series
    inbox = tmp_path / "inbox"
    _drop_exam(folder, inbox)
    out = inbox / "converted"  # output inside the watched folder must not be re-read
    watch(inbox, out, ExportOptions(formats=["png"]), lambda *_: None, once=True)
    assert len(list(out.rglob("*.png"))) == 5
    state_text = (out / STATE_NAME).read_text()
    assert "inbox" not in state_text and ".dcm" not in state_text  # hashes only, no paths
    watch(inbox, out, ExportOptions(formats=["png"]), lambda *_: None, once=True)  # second run: nothing new
    assert len(list(out.rglob("*.png"))) == 5


def test_cli_watch_once(ct_series, tmp_path, capsys):
    folder, _ = ct_series
    assert main(["watch", str(folder), "-o", str(tmp_path / "w"), "--once", "--profile", "contact-sheet"]) == 0
    assert list((tmp_path / "w").glob("*_sheet.pdf"))
    assert main(["watch", str(tmp_path / "missing"), "-o", str(tmp_path / "w")]) == 2


def test_export_dialog_profiles(tmp_path, monkeypatch):
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    pytest.importorskip("PySide6.QtWidgets")
    from PySide6.QtWidgets import QApplication, QInputDialog, QWidget

    from tomolux.gui.app import ExportDialog

    app = QApplication.instance() or QApplication([])
    parent = QWidget()
    dlg = ExportDialog(parent, 1, str(tmp_path))
    dlg.profile.setCurrentIndex(dlg.profile.findData("archive"))
    assert dlg.depth_box.currentData() == "full"
    assert dlg.formats["mkv"].isChecked() and not dlg.formats["mp4"].isChecked()
    dlg.annotate.setChecked(True)
    monkeypatch.setattr(QInputDialog, "getText", lambda *a, **k: ("from-dialog", True))
    dlg._save_profile()
    saved = load_profile("from-dialog")
    assert saved.depth == "full" and saved.annotate is True and "mkv" in saved.formats
    assert dlg.profile.currentData() == "from-dialog"
    parent.deleteLater()
    app.processEvents()


@pytest.mark.skipif(sys.platform in ("win32", "darwin"), reason="XDG folders are used on Linux")
def test_profiles_move_over_from_medconv(tmp_path, monkeypatch):
    from tomolux.profiles import profiles_dir

    monkeypatch.delenv("TOMOLUX_CONFIG_DIR", raising=False)
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    legacy = tmp_path / "medconv" / "profiles"
    legacy.mkdir(parents=True)
    (legacy / "mine.json").write_text("{}")
    assert (profiles_dir() / "mine.json").is_file()
    assert profiles_dir() == tmp_path / "tomolux" / "profiles"


def test_watch_state_of_medconv_is_reused(tmp_path):
    indir, outdir = tmp_path / "in", tmp_path / "out"
    indir.mkdir()
    outdir.mkdir()
    (outdir / ".medconv_watch.json").write_text('{"processed": ["x"]}')
    watch(indir, outdir, ExportOptions(), lambda *a: None, once=True)
    assert "x" in json.loads((outdir / STATE_NAME).read_text())["processed"]
