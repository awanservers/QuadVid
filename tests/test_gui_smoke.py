"""Smoke test GUI: bangun MainWindow beneran dalam mode offscreen.

Pelajaran AudioSplitter v0.3.2: crash QBoxLayout.addLayout() lolos ke
rilis karena GUI tidak pernah dibangun di CI. Tes ini membangun
MainWindow lengkap (keempat halaman wizard) tanpa jendela tampil.

Di mesin tanpa plugin platform Qt (misal VM Linux ini tanpa libEGL),
tes di-skip, bukan gagal. Di GitHub Actions (windows-latest) tes ini
jalan beneran dengan QT_QPA_PLATFORM=offscreen.
"""

import os
import sys

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest

pytestmark = pytest.mark.gui


def _qapp():
    try:
        from PySide6.QtWidgets import QApplication
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"PySide6 tidak bisa diimport: {exc}")
    app = QApplication.instance()
    if app is None:
        try:
            app = QApplication(sys.argv)
        except Exception as exc:  # noqa: BLE001
            pytest.skip(f"QApplication tidak bisa dibuat (tanpa plugin platform): {exc}")
    return app


def test_main_window_terbangun_dan_semua_halaman_bisa_dibuka():
    _qapp()
    from PySide6.QtWidgets import QLabel

    from app import __version__
    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        # Versi harus kelihatan di dalam aplikasi, supaya mudah dikenali.
        assert f"v{__version__}" in win.windowTitle()
        subtitle = win.findChild(QLabel, "subtitle")
        assert subtitle is not None
        assert f"v{__version__}" in subtitle.text()
        assert win.stack.count() == 4
        # Buka semua halaman satu per satu, pastikan tidak crash.
        for i in range(4):
            win._go_to_page(i)
            assert win.stack.currentIndex() == i
        # Halaman 1: tombol pilih video ada.
        from PySide6.QtWidgets import QPushButton

        labels = {b.text() for b in win.findChildren(QPushButton)}
        assert "Pilih File Video..." in labels
        assert "Mulai Export" in labels
        # Halaman 2: combo grid berisi 4 dan 6.
        assert win.grid_combo.findData(4) >= 0
        assert win.grid_combo.findData(6) >= 0
        # Halaman 3: folder output default harus kosong.
        assert win.output_edit.text() == ""
        # Halaman 3: preset export berisi 720p dan FHD.
        assert win.preset_combo.findData("720p") >= 0
        assert win.preset_combo.findData("1080p") >= 0
        # Halaman 3 (v0.1.1): combo kecepatan berisi 3 pilihan, default cepat.
        assert win.speed_combo.findData("seimbang") >= 0
        assert win.speed_combo.findData("cepat") >= 0
        assert win.speed_combo.findData("paling_cepat") >= 0
        assert win.speed_combo.currentData() == "cepat"
    finally:
        win.close()


def test_set_input_file_membuat_segmen_crop(tmp_path):
    """Dengan video beneran, set_input_file harus membuat 4 segmen."""
    import subprocess

    if subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0:
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    _qapp()
    from app.gui import MainWindow

    src = tmp_path / "master.mp4"
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30:duration=2",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=2",
            "-c:v", "libx264", "-c:a", "aac", "-shortest", str(src),
        ],
        check=True, capture_output=True,
    )
    win = MainWindow()
    try:
        win.set_input_file(src)
        assert win.duration == pytest.approx(2.0, abs=0.2)
        assert win.video_info["width"] == 1920
        assert win.video_info["suggested_preset"] == "720p"
        assert len(win.segments) == 4
        assert win.table.rowCount() == 4
        # Preset otomatis mengikuti saran ffprobe (FHD -> 720p).
        assert win.preset_combo.currentData() == "720p"
    finally:
        win.close()
