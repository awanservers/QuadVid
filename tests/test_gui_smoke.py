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
        # v0.1.5: preset hardware Intel QuickSync, default TETAP cepat
        # (CPU) — hardware hanya dipilih user secara sadar.
        assert win.speed_combo.findData("hardware") >= 0
        assert win.speed_combo.currentData() == "cepat"
        # v0.1.5: label status QuickSync ada di halaman 3.
        assert win.hw_label is not None
        assert "QuickSync" in win.hw_label.text()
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


class _FakeCloseEvent:
    """Pengganti QCloseEvent untuk memanggil closeEvent() langsung."""

    def __init__(self):
        self.accepted = False
        self.ignored = False

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.ignored = True


class _FakeWorker:
    """Worker pura-pura yang sedang berjalan, untuk tes closeEvent."""

    def __init__(self):
        self.stopped = False

    def isRunning(self):
        return True

    def stop(self):
        self.stopped = True

    def wait(self, _ms):
        return True


def test_konfirmasi_tutup_saat_export_berjalan():
    """v0.1.4: close saat export jalan harus bertanya dulu.

    Pilih "Lanjutkan Export" -> close di-ignore, worker TIDAK di-stop.
    Pilih "Tutup & Batalkan Export" -> worker.stop() dipanggil, close diterima.
    """
    _qapp()
    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        win.worker = _FakeWorker()
        calls = []
        win._show_dialog = lambda *a, **k: calls.append((a, k)) or False
        ev = _FakeCloseEvent()
        win.closeEvent(ev)
        assert ev.ignored and not ev.accepted
        assert not win.worker.stopped
        assert len(calls) == 1
        assert "Export sedang berjalan" in str(calls[0])
        # Sekarang pilih tutup (secondary = True).
        win._show_dialog = lambda *a, **k: True
        ev2 = _FakeCloseEvent()
        win.closeEvent(ev2)
        assert ev2.accepted and not ev2.ignored
        assert win.worker.stopped
    finally:
        win.close()


def test_konfirmasi_tutup_saat_ada_video_tanpa_export():
    """v0.1.4: ada video dipilih tapi tidak export -> dialog ringan.

    Pilih "Tetap di Aplikasi" -> close di-ignore. Pilih "Tutup
    Aplikasi" -> close diterima. Tanpa worker yang berjalan, stop()
    tidak dipanggil (tidak ada yang perlu dimatikan).
    """
    _qapp()
    from pathlib import Path

    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        win.input_path = Path("Sungai.mp4")
        win._show_dialog = lambda *a, **k: False
        ev = _FakeCloseEvent()
        win.closeEvent(ev)
        assert ev.ignored and not ev.accepted
        win._show_dialog = lambda *a, **k: True
        ev2 = _FakeCloseEvent()
        win.closeEvent(ev2)
        assert ev2.accepted and not ev2.ignored
    finally:
        win.close()


def test_tutup_langsung_saat_aplikasi_masih_kosong():
    """v0.1.4: belum ada video dipilih -> tutup langsung tanpa dialog."""
    _qapp()
    from app.gui import MainWindow

    win = MainWindow()
    try:
        win.show()
        assert win.input_path is None
        calls = []
        win._show_dialog = lambda *a, **k: calls.append(1) or True
        ev = _FakeCloseEvent()
        win.closeEvent(ev)
        assert ev.accepted and not ev.ignored
        assert calls == []
    finally:
        win.close()


def test_dialog_konfirmasi_label_tombol_jelas():
    """v0.1.4: tombol dialog tutup harus berlabel jelas, bukan "OK".

    Tombol utama (aman, default) = "Tetap di Aplikasi", tombol kedua
    (tutup) = "Tutup Aplikasi". Dibangun tanpa exec() supaya tidak blok.
    """
    _qapp()
    from PySide6.QtWidgets import QPushButton

    from app.gui import MainWindow, ModernDialog

    win = MainWindow()
    try:
        win.show()
        dlg = ModernDialog(
            win, "warning", "Tutup QuadVid?",
            "Pengaturan crop yang belum diexport akan hilang.",
            secondary_text="Tutup Aplikasi",
            primary_text="Tetap di Aplikasi",
        )
        labels = {b.text() for b in dlg.findChildren(QPushButton)}
        assert "Tetap di Aplikasi" in labels
        assert "Tutup Aplikasi" in labels
        assert "OK" not in labels
    finally:
        win.close()


def test_source_konfirmasi_tutup():
    """Tes source (tanpa QApplication): closeEvent + dialog tutup ada.

    Jalan walau di VM tanpa libEGL, supaya regresi v0.1.4 ketangkap.
    """
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent.joinpath("app", "gui.py").read_text(
        encoding="utf-8"
    )
    # closeEvent bertanya dulu, bukan langsung accept.
    assert "def closeEvent(self, event):" in src
    assert "def _confirm_close" in src
    assert "event.ignore()" in src
    # Kondisi 1: export sedang berjalan.
    assert "Export sedang berjalan" in src
    assert "Menutup aplikasi akan membatalkan export" in src
    assert '"Lanjutkan Export"' in src
    assert '"Tutup & Batalkan Export"' in src
    # Kondisi 2: ada video dipilih, tidak export.
    assert '"Tutup QuadVid?"' in src
    assert "Pengaturan crop yang belum diexport akan hilang" in src
    assert '"Tetap di Aplikasi"' in src
    assert '"Tutup Aplikasi"' in src
    # Kondisi 3: kosong -> tutup langsung (cek input_path di closeEvent).
    assert "self.input_path" in src
    # Setelah user mengiyakan tutup saat export: stop + tunggu (v0.1.3).
    assert "worker.stop()" in src
    assert "worker.wait(5000)" in src
    # Label tombol utama dialog bisa diubah (bukan hardcoded "OK" lagi).
    assert "primary_text" in src
    assert 'QPushButton(primary_text)' in src


def test_source_hardware_quicksync_dan_error_log():
    """Tes source (tanpa QApplication) v0.1.5: preset hardware +
    deteksi QSV + cek disk + log error lengkap ada di gui.py.

    Jalan walau di VM tanpa libEGL, supaya regresi ketangkap.
    """
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent.joinpath("app", "gui.py").read_text(
        encoding="utf-8"
    )
    # Preset hardware + deteksi + fallback.
    assert "select_qsv_codec" in src
    assert "detect_hw_encoders" in src
    assert "Intel QuickSync tidak ditemukan" in src
    assert "Coba update driver Intel Graphics" in src
    assert "hw_label" in src
    assert "QuickSync" in src
    # Cek ruang disk sebelum export.
    assert "check_output_disk_space" in src
    assert "estimate_output_bytes" in src
    assert "Ruang disk tidak cukup" in src
    # Error gagal: pesan diformat dari baris error + log lengkap disimpan.
    assert "format_ffmpeg_error" in src
    assert "_write_ffmpeg_log" in src
    assert ".ffmpeg.log" in src
    # Dialog gagal lama (500 karakter terakhir) sudah tidak dipakai.
    assert "stderr_tail[-500:]" not in src
    # Codec hardware diteruskan ke worker.
    assert "codec=hw_codec" in src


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
