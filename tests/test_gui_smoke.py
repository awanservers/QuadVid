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


def test_halaman_export_idle_tidak_tampilkan_persen(tmp_path):
    """v0.1.2: sebelum Mulai Export ditekan, persen/progress disembunyikan.

    Dulu halaman 4 langsung menampilkan "0%" besar + progress bar 0%,
    jadi user mengira export sudah jalan tapi macet. Sekarang state
    idle hanya menampilkan "Siap export N segmen" + ringkasan.
    """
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
        win.show()
        win.set_input_file(src)
        assert len(win.segments) == 4
        # Masuk halaman 4 TANPA menekan export.
        win._go_to_page(3)
        assert "Siap export" in win.status_big.text()
        assert win.percent_label.text() == ""
        assert not win.percent_label.isVisible()
        assert not win.big_progress.isVisible()
        # v0.1.2 spinner: di idle ikon muter juga disembunyikan.
        assert win.spinner_icon.text() == ""
        assert not win.spinner_icon.isVisible()
        # Ikon spinner ukurannya tetap (tidak loncat saat berputar):
        # lebar fixed 40px, font 28pt (lebih kecil dari persen 32pt).
        assert win.spinner_icon.minimumWidth() == 40
        assert win.spinner_icon.maximumWidth() == 40
        # _tick_spinner mengganti frame ikon (simulasi 1 tick).
        win.spinner_icon.setVisible(True)
        win._tick_spinner()
        assert win.spinner_icon.text() in "◐◑◒◓"
        win._set_page4_idle()
        assert win.spinner_icon.text() == ""
        assert not win.spinner_icon.isVisible()
        # Ringkasan tetap tampil (info berguna sebelum export).
        assert "Durasi hasil" in win.current_file_label.text()
        assert win.btn_start_export.isEnabled()
        # v0.1.3: tombol Batalkan Export ada tapi nonaktif saat idle.
        assert win.btn_cancel_export.text() == "Batalkan Export"
        assert not win.btn_cancel_export.isEnabled()
        # Masuk ulang halaman 4 (misal dari halaman 3) tetap idle,
        # tidak nyangkut sisa persen dari export sebelumnya.
        win._go_to_page(2)
        win._go_to_page(3)
        assert win.percent_label.text() == ""
        assert not win.percent_label.isVisible()
        assert not win.big_progress.isVisible()
        assert not win.spinner_icon.isVisible()
    finally:
        win.close()


def test_source_halaman_export_idle_disembunyikan():
    """Tes source (tanpa QApplication): gui.py harus menyembunyikan
    persen/progress di state idle dan memunculkannya lagi saat export.

    Tes ini jalan walau di VM tanpa libEGL (GUI di-skip), supaya
    regresi v0.1.2 tetap ketangkap di CI/lokal.
    """
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent.joinpath("app", "gui.py").read_text(
        encoding="utf-8"
    )
    # _build_page4: persen dibuat kosong + hidden sejak awal.
    assert 'self.percent_label = QLabel("")' in src
    assert "self.percent_label.setVisible(False)" in src
    assert "self.big_progress.setVisible(False)" in src
    # _refresh_page4_summary / _set_page4_idle mengembalikan ke idle.
    assert "def _set_page4_idle" in src
    assert 'self.percent_label.setText("")' in src
    # export_video: persen/progress dimunculkan lagi saat export dimulai.
    assert "self.percent_label.setVisible(True)" in src
    assert "self.big_progress.setVisible(True)" in src
    # Tombol primary yang disabled harus jelas redup (bukan gradasi cerah).
    assert "QPushButton#primary:disabled" in src
    # v0.1.2 spinner: ada widget ikon di samping persen, frame berputar,
    # dan dimunculkan saat export dimulai / disembunyikan saat idle.
    assert "spinner_icon" in src
    assert 'SPIN_FRAMES = ("◐", "◑", "◒", "◓")' in src
    assert "QLabel#spinnerIcon" in src
    assert "self.spinner_icon.setVisible(True)" in src
    assert "self.spinner_icon.setVisible(False)" in src
    assert "self._spin_timer.start(150)" in src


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
