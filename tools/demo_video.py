"""Short promotional video of the player, made from synthetic data only.

    QT_QPA_PLATFORM=offscreen python tools/demo_video.py OUT.mp4 [--lang it]

Uses the same CT phantom and ultrasound clip as the manual screenshots (made-up patient
name in the burned-in header), drives the real player window and records it, with a
caption under each scene. No real exam is used.
"""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from dataclasses import replace
from pathlib import Path

import imageio_ffmpeg
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from manual_screenshots import ct_phantom, ultrasound  # noqa: E402

W, H, BAR, FPS = 1280, 760, 96, 25
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
BG, ACCENT, TEXT, MUTED = (17, 24, 39), (56, 189, 248), (243, 244, 246), (156, 163, 175)

CAPTIONS = {
    "it": {
        "title": ("Tomolux", "Immagini mediche per la didattica", "gratuito · open source · offline"),
        "scroll": "Scorri TC, RM e PET con le finestre del file",
        "coronal": "Piani coronale e sagittale, con le proporzioni corrette",
        "mpr": "Vista a 3 piani con mirino sincronizzato",
        "us_text": "Ecografia: in alto il nome del paziente impresso nell'immagine…",
        "us_masked": "…nascosto automaticamente, anche nei file esportati",
        "export": "Esporta in MP4 per le slide, PNG con barra di scala, PDF",
        "end": (
            "Tomolux",
            "github.com/demartinogiuseppe/Tomolux",
            "Non è un dispositivo medico · non per uso diagnostico · dati sintetici",
        ),
    },
    "en": {
        "title": ("Tomolux", "Medical images for teaching", "free · open source · offline"),
        "scroll": "Scroll CT, MR and PET with the file's own windows",
        "coronal": "Coronal and sagittal planes, correctly proportioned",
        "mpr": "3-plane view with linked crosshair",
        "us_text": "Ultrasound: the patient's name burned into the image…",
        "us_masked": "…hidden automatically, in exported files too",
        "export": "Export MP4 for slides, PNG with scale bar, PDF",
        "end": (
            "Tomolux",
            "github.com/demartinogiuseppe/Tomolux",
            "Not a medical device · not for diagnostic use · synthetic data",
        ),
    },
}


def font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(FONT_BOLD if bold else FONT, size)


def card(lines: tuple[str, str, str]) -> Image.Image:
    im = Image.new("RGB", (W, H + BAR), BG)
    d = ImageDraw.Draw(im)
    big, mid, small = lines
    for text, f, color, y in (
        (big, font(96, True), TEXT, 300),
        (mid, font(40), ACCENT, 430),
        (small, font(26), MUTED, 510),
    ):
        tw = d.textlength(text, font=f)
        d.text(((W - tw) / 2, y), text, font=f, fill=color)
    return im


def with_caption(shot: Image.Image, caption: str) -> Image.Image:
    im = Image.new("RGB", (W, H + BAR), BG)
    im.paste(shot.resize((W, H), Image.Resampling.LANCZOS) if shot.size != (W, H) else shot, (0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([0, H, W, H + 6], fill=ACCENT)
    f = font(34)
    tw = d.textlength(caption, font=f)
    d.text(((W - tw) / 2, H + 28), caption, font=f, fill=TEXT)
    return im


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("out", type=Path)
    ap.add_argument("--lang", choices=sorted(CAPTIONS), default="it")
    args = ap.parse_args(argv)
    text = CAPTIONS[args.lang]

    with tempfile.TemporaryDirectory() as tmp:
        data = Path(tmp)
        os.environ["TOMOLUX_SETTINGS"] = str(data / "settings.ini")  # never touch the real preferences
        from PySide6.QtWidgets import QApplication

        from tomolux.gui.app import ExportDialog, MainWindow
        from tomolux.gui.settings import Settings, apply_language
        from tomolux.terms import TERMS_VERSION

        app = QApplication.instance() or QApplication(sys.argv[:1])
        apply_language(args.lang)
        ct_phantom(data / "ct")
        ultrasound(data / "us.dcm")

        writer = imageio_ffmpeg.write_frames(
            str(args.out),
            (W, H + BAR),
            fps=FPS,
            codec="libx264",
            pix_fmt_out="yuv420p",
            quality=8,
            output_params=["-movflags", "+faststart", "-profile:v", "high"],
            macro_block_size=8,
        )
        writer.send(None)

        def emit(im: Image.Image, seconds: float = 0.0, frames: int = 0) -> None:
            raw = np.ascontiguousarray(np.asarray(im.convert("RGB")))
            for _ in range(frames or max(1, round(seconds * FPS))):
                writer.send(raw)

        def pump() -> None:
            for _ in range(20):
                app.processEvents()

        def shot(widget) -> Image.Image:
            img = widget.grab().toImage().convertToFormat(widget.grab().toImage().Format.Format_RGB888)
            arr = np.frombuffer(img.constBits(), np.uint8).reshape(img.height(), img.bytesPerLine())
            return Image.fromarray(arr[:, : img.width() * 3].reshape(img.height(), img.width(), 3).copy())

        def fade(a: Image.Image, b: Image.Image, seconds: float = 0.4) -> None:
            n = round(seconds * FPS)
            for i in range(1, n + 1):
                emit(Image.blend(a, b, i / n), frames=1)

        settings = Settings(language=args.lang, accepted_terms=TERMS_VERSION)
        win = MainWindow(settings)
        win.resize(W, H)
        win.show()
        win.open_paths([data / "ct", data / "us.dcm"], wait=True)
        win.wait_for_tasks()
        ct = next(i for i, s in enumerate(win.series) if s.modality == "CT")
        us = next(i for i, s in enumerate(win.series) if s.modality == "US")

        title = card(text["title"])
        emit(title, 2.5)

        # CT: scroll through the slices
        win.select_index(ct)
        win.set_frame(8, force=True)
        pump()
        first = with_caption(shot(win), text["scroll"])
        fade(title, first)
        for k in list(range(8, 52)) + list(range(52, 28, -1)):
            win.set_frame(k, force=True)
            pump()
            emit(with_caption(shot(win), text["scroll"]), frames=2)
        last = with_caption(shot(win), text["scroll"])

        # coronal plane
        win.plane_combo.setCurrentIndex(win.plane_combo.findData("coronal"))
        pump()
        n = win.current.num_frames
        win.set_frame(n // 2 - 30, force=True)
        pump()
        fade(last, with_caption(shot(win), text["coronal"]))
        for k in range(n // 2 - 30, n // 2 + 30, 2):
            win.set_frame(k, force=True)
            pump()
            emit(with_caption(shot(win), text["coronal"]), frames=2)
        last = with_caption(shot(win), text["coronal"])
        win.plane_combo.setCurrentIndex(win.plane_combo.findData("acquired"))
        pump()

        # 3-plane view
        win.set_frame(30, force=True)
        win.set_layout("MPR")
        pump()
        mpr = with_caption(shot(win), text["mpr"])
        fade(last, mpr)
        emit(mpr, 2.6)
        win.set_layout("single")
        pump()

        # ultrasound: burned-in name shown, then masked; the difference marks where the text is
        def show_text(on: bool) -> None:  # as Settings -> "show burned-in text" does
            win.apply_settings(replace(win.settings, show_burned_text=on))
            pump()

        win.select_index(us)
        win.set_frame(0, force=True)
        show_text(True)
        shown = np.asarray(shot(win), np.int16)
        show_text(False)
        hidden = np.asarray(shot(win), np.int16)
        changed = np.argwhere(np.abs(shown - hidden).max(axis=2) > 40)
        rows = changed[:, 0]
        top = changed[rows < rows.min() + 40]  # the header line, not the side labels
        box = (int(top[:, 1].min()) - 8, int(top[:, 0].min()) - 6, int(top[:, 1].max()) + 8, int(top[:, 0].max()) + 6)

        def marked(im: Image.Image) -> Image.Image:
            im = im.copy()
            ImageDraw.Draw(im).rectangle(box, outline=(251, 191, 36), width=4)
            return im

        show_text(True)
        fade(mpr, with_caption(marked(shot(win)), text["us_text"]))
        for k in range(24):
            win.set_frame(k % 12, force=True)
            pump()
            emit(with_caption(marked(shot(win)), text["us_text"]), frames=3)
        before = with_caption(marked(shot(win)), text["us_text"])
        show_text(False)
        fade(before, with_caption(marked(shot(win)), text["us_masked"]), 0.6)
        for k in range(36):
            win.set_frame(k % 12, force=True)
            pump()
            emit(with_caption(marked(shot(win)), text["us_masked"]), frames=3)
        last = with_caption(shot(win), text["us_masked"])

        # export dialog over the dimmed player
        win.select_index(ct)
        win.set_frame(30, force=True)
        pump()
        back = Image.blend(shot(win).resize((W, H)), Image.new("RGB", (W, H), (0, 0, 0)), 0.55)
        dlg = ExportDialog(win, len(win.series), "~/Documenti/lezione", anonymize=True)
        dlg.formats["mp4"].setChecked(True)
        dlg.formats["png"].setChecked(True)
        dlg.formats["pdf"].setChecked(True)
        dlg.annotate.setChecked(True)
        dlg.show()
        pump()
        d = shot(dlg)
        scale = min(1.0, (H - 40) / d.height, (W - 40) / d.width)
        d = d.resize((round(d.width * scale), round(d.height * scale)), Image.Resampling.LANCZOS)
        back.paste(d, ((W - d.width) // 2, (H - d.height) // 2))
        export = with_caption(back, text["export"])
        fade(last, export)
        emit(export, 3.2)
        dlg.close()

        end = card(text["end"])
        fade(export, end, 0.6)
        emit(end, 3.5)
        writer.close()
        win.close()
    print(f"wrote {args.out} ({args.out.stat().st_size // 1024} KB)")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
