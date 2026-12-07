"""GUI QuadVid - wizard 4 halaman, PySide6.

Tema dark yang sama seperti AudioSplitter: latar #0e1015, kartu #171a21,
aksen cyan-teal #22d3ee, tombol gradasi teal ke ungu, log cyan monospace.

Halaman:
  1. Pilih Video Master - pilih file, tampilkan info video + saran export
  2. Pengaturan Crop    - grid 4 (2x2) atau 6 (3x2), tabel segmen
                         (nama crop, mirror, duplikat / naik / turun / hapus)
  3. Lokasi Simpan      - folder output (default kosong), preset 720p / FHD
  4. Proses             - progress, persen, log export

Pengaturan angka TIDAK pakai QSpinBox (pelajaran AudioSplitter: nilai
spinbox tidak tampil di build Windows). Semua angka pakai QComboBox preset.
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QMainWindow,
    QProgressBar,
    QPushButton,
    QStackedWidget,
    QTableWidget,
    QTableWidgetItem,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from . import __version__
from .cropper import (
    EXPORT_PRESETS,
    SPEED_PRESETS,
    CropSegment,
    build_export_command,
    crop_regions,
    segments_from_regions,
    total_duration,
)
from .ffmpeg_utils import (
    check_ffmpeg_available,
    check_output_disk_space,
    detect_hw_encoders,
    estimate_output_bytes,
    format_bytes_id,
    format_time,
    get_video_info,
    no_window_kwargs,
    select_qsv_codec,
)
from .progress import format_ffmpeg_error, run_ffmpeg_with_progress

STYLE = """
QWidget { font-family: "Segoe UI", sans-serif; font-size: 10pt; color: #e6e9ef; }
QMainWindow { background: #0e1015; }
QGroupBox {
    background: #171a21; border: 1px solid #262b36; border-radius: 16px;
    margin-top: 12px; padding: 18px; font-weight: 600; color: #f1f5f9;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #f8fafc; }
QLabel { color: #e6e9ef; }
QLabel#muted { color: #8b93a5; }
QLabel#title { font-size: 18pt; font-weight: 700; color: #ffffff; }
QLabel#subtitle { color: #8b93a5; font-size: 9pt; }
QLabel#bigPercent { font-size: 32pt; font-weight: 700; color: #22d3ee; }
QLabel#spinnerIcon { font-size: 28pt; font-weight: 700; color: #22d3ee; }
QLabel#statusBig { font-size: 13pt; font-weight: 700; color: #f8fafc; }
QLabel#stepActive {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #6366f1);
    color: white; font-weight: 700; border-radius: 8px; padding: 8px 10px;
}
QLabel#stepDone {
    background: #0f2a33; color: #2dd4bf; font-weight: 700;
    border: 1px solid #2dd4bf; border-radius: 8px; padding: 8px 10px;
}
QLabel#stepTodo {
    background: #1c2029; color: #8b93a5;
    border: 1px solid #262b36; border-radius: 8px; padding: 8px 10px;
}
QFrame#dropZone { background: #171a21; border: 2px dashed #22d3ee; border-radius: 12px; }
QFrame#appHeader { background: #171a21; border: none; border-bottom: 1px solid #2e3442; border-radius: 0; }
QFrame#stepperBar { background: #0e1015; border: none; border-bottom: 1px solid #262b36; border-radius: 0; }
QFrame#appFooter { background: #12161f; border: none; border-top: 1px solid #2e3442; border-radius: 0; }
QFrame#card { background: #171a21; border: 1px solid #262b36; border-radius: 12px; }
QPushButton {
    background: #1c2029; border: 1px solid #2e3442; border-radius: 8px;
    padding: 8px 16px; min-height: 34px; color: #67e8f9;
}
QPushButton:hover { background: #232833; border-color: #22d3ee; }
QPushButton:disabled { background: #171a21; border-color: #262b36; color: #5b6474; }
QPushButton#primary {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #0d9488, stop:1 #6366f1);
    border: 1px solid #0d9488; color: white;
    font-weight: 700; min-height: 40px;
}
QPushButton#primary:hover {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14b8a6, stop:1 #818cf8);
    border-color: #14b8a6;
}
QPushButton#primary:disabled {
    background: #2a2f3a; border: 1px solid #262b36; color: #5b6474;
}
QComboBox, QLineEdit {
    background: #0a0d12; border: 1px solid #2e3442; border-radius: 8px;
    padding: 6px 10px; min-height: 36px; color: #f1f5f9;
    selection-background-color: #0e7490; selection-color: white;
}
QComboBox:focus, QLineEdit:focus { border: 1px solid #22d3ee; }
QComboBox QAbstractItemView {
    background: #171a21; color: #e6e9ef; border: 1px solid #2e3442;
    selection-background-color: #0e7490;
}
QTableWidget {
    background: #171a21; border: 1px solid #262b36; border-radius: 12px;
    gridline-color: #262b36; alternate-background-color: #1c2029; color: #e6e9ef;
}
QTableWidget::item:selected { background: #0e7490; color: white; }
QHeaderView::section {
    background: #0a0d12; color: #aab2c0; font-weight: 600;
    border: none; border-bottom: 1px solid #262b36; padding: 8px;
}
QProgressBar {
    border: 1px solid #2e3442; border-radius: 10px; background: #0a0d12;
    text-align: center; min-height: 22px; color: #e6e9ef;
}
QProgressBar::chunk {
    background: qlineargradient(x1:0, y1:0, x2:1, y2:0, stop:0 #14b8a6, stop:1 #6366f1);
    border-radius: 9px;
}
QTextEdit#logBox {
    background: #05070a; color: #22d3ee; border: 1px solid #262b36;
    font-family: "Consolas", monospace; font-size: 9pt; border-radius: 10px;
}
QScrollBar:vertical { background: #0a0d12; width: 12px; border: none; }
QScrollBar::handle:vertical { background: #2e3442; border-radius: 6px; min-height: 30px; }
QScrollBar::handle:vertical:hover { background: #22d3ee; }
"""


# Frame ikon spinner (v0.1.2): karakter lingkaran seperempat yang berganti
# lewat QTimer — tanpa file gambar/GIF eksternal, jadi tidak perlu
# di-bundle PyInstaller. "◐◑◒◓" didukung font Segoe UI di Windows.
# Lebar widget dibuat tetap (fixed size) supaya layout tidak loncat
# saat karakternya berganti.
SPIN_FRAMES = ("◐", "◑", "◒", "◓")


class ModernDialog(QDialog):
    """Dialog notifikasi modern (pengganti QMessageBox), tema sama."""

    KINDS = {
        "success": ("✓", "#2dd4bf"),
        "warning": ("!", "#f59e0b"),
        "error": ("✕", "#ef4444"),
        "info": ("i", "#22d3ee"),
    }

    def __init__(self, parent, kind, title, message, secondary_text=None,
                 primary_text="OK"):
        super().__init__(parent)
        self.secondary_text = secondary_text
        self.secondary_clicked = False
        self.primary_text = primary_text
        symbol, color = self.KINDS.get(kind, self.KINDS["info"])
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Dialog)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setModal(True)
        self.setFixedWidth(440)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(10, 10, 10, 10)
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: #171a21; border: 1px solid #2e3442; border-radius: 16px; }"
            "QLabel#dialogTitle { font-size: 14pt; font-weight: 700; color: #ffffff; }"
            "QLabel#dialogMsg { color: #aab2c0; font-size: 10pt; }"
            "QPushButton#primary { background: qlineargradient(x1:0, y1:0, x2:1, y2:0,"
            " stop:0 #0d9488, stop:1 #6366f1); border: 1px solid #0d9488;"
            " color: white; font-weight: 700; min-height: 40px; border-radius: 8px;"
            " padding: 8px 16px; }"
        )
        layout = QVBoxLayout(card)
        layout.setContentsMargins(24, 16, 24, 24)
        layout.setSpacing(12)
        icon = QLabel(symbol)
        icon.setAlignment(Qt.AlignCenter)
        icon.setFixedSize(64, 64)
        icon.setStyleSheet(
            f"background: {color}; color: #0e1015; font-size: 28pt; font-weight: 700;"
            " border-radius: 32px;"
        )
        icon_wrap = QHBoxLayout()
        icon_wrap.addStretch()
        icon_wrap.addWidget(icon)
        icon_wrap.addStretch()
        layout.addLayout(icon_wrap)
        title_label = QLabel(title)
        title_label.setObjectName("dialogTitle")
        title_label.setAlignment(Qt.AlignCenter)
        layout.addWidget(title_label)
        msg_label = QLabel(message)
        msg_label.setObjectName("dialogMsg")
        msg_label.setAlignment(Qt.AlignCenter)
        msg_label.setWordWrap(True)
        layout.addWidget(msg_label)
        btn_row = QHBoxLayout()
        if secondary_text:
            btn_secondary = QPushButton(secondary_text)
            btn_secondary.clicked.connect(self._on_secondary)
            btn_row.addWidget(btn_secondary, stretch=1)
        btn_ok = QPushButton(primary_text)
        btn_ok.setObjectName("primary")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        btn_row.addWidget(btn_ok, stretch=1)
        layout.addLayout(btn_row)
        outer.addWidget(card)

    def _on_secondary(self):
        self.secondary_clicked = True
        self.accept()


def show_dialog(parent, kind, title, message, secondary_text=None,
                primary_text="OK"):
    """Tampilkan ModernDialog. Return True kalau tombol secondary ditekan.

    Pemakaian lama tidak berubah (primary default "OK"). Untuk dialog
    konfirmasi tutup (v0.1.4), primary diisi aksi aman ("Tetap di
    Aplikasi" / "Lanjutkan Export") dan secondary aksi tutup, jadi
    True = user memilih menutup.
    """
    dialog = ModernDialog(
        parent, kind, title, message, secondary_text,
        primary_text=primary_text,
    )
    dialog.exec()
    return dialog.secondary_clicked


def _combo(items, current=None, width=None):
    box = QComboBox()
    for item in items:
        if isinstance(item, tuple):
            box.addItem(item[0], item[1])
        else:
            box.addItem(str(item), item)
    if current is not None:
        idx = box.findData(current)
        if idx >= 0:
            box.setCurrentIndex(idx)
    if width:
        box.setFixedWidth(width)
    return box


class ExportWorker(QThread):
    """Export video di thread sendiri supaya UI tidak beku.

    Menjalankan satu perintah ffmpeg (dari cropper.build_export_command)
    dengan -progress pipe:1. Progress dibaca lewat
    progress.run_ffmpeg_with_progress (v0.1.3): readline() line-by-line
    + drain stderr di thread terpisah, dan persen dihitung dari
    out_time_us (mikrodetik) — BUKAN dari out_time_ms yang di ffmpeg
    8/9 ternyata juga berisi mikrodetik (rumus lama salah 1000x dan
    persen langsung melonjak ke 99). Speed di-throttle: hanya di-emit
    kalau nilainya berubah >= 0,1x atau sudah 5 detik sejak emit
    terakhir, supaya log/GUI tidak kebanjiran sinyal.

    v0.1.3: worker menyimpan proc di self.proc dan punya stop() —
    kalau app ditutup saat export berjalan, ffmpeg harus dimatikan,
    kalau tidak dia jadi proses yatim yang terus makan CPU 100%.
    """

    progress = Signal(int)
    speed_updated = Signal(str)
    finished_ok = Signal(str)
    failed = Signal(str)
    cancelled = Signal()

    def __init__(self, input_path, segments, duration, preset, output_path,
                 has_audio=True, speed="cepat", codec=None):
        super().__init__()
        self.input_path = Path(input_path)
        self.segments = list(segments)
        self.duration = duration
        self.preset = preset
        self.output_path = Path(output_path)
        self.has_audio = has_audio
        self.speed = speed
        # v0.1.5: codec hardware hasil resolusi GUI (hevc_qsv / h264_qsv).
        # None = pakai codec dari SPEED_PRESETS[speed].
        self.codec = codec
        self.total = total_duration(duration, segments)
        self.proc = None
        self._stopped = False

    def stop(self):
        """Hentikan export: terminate proses ffmpeg, kill kalau bandel.

        Aman dipanggil dari thread GUI (misal MainWindow.closeEvent
        atau tombol Batalkan). Setelah ini run() akan melihat
        self._stopped dan meng-emit cancelled, bukan failed.
        """
        self._stopped = True
        proc = self.proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass
            try:
                proc.wait(timeout=3)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def run(self):
        try:
            from .ffmpeg_utils import find_ffmpeg

            ffmpeg = find_ffmpeg()
            cmd = build_export_command(
                ffmpeg, self.input_path, self.segments, self.duration,
                self.preset, self.output_path, has_audio=self.has_audio,
                speed=self.speed, codec=self.codec,
            )
            # Sisipkan -progress sebelum file output (elemen terakhir).
            cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
            self.output_path.parent.mkdir(parents=True, exist_ok=True)
            last_speed = [0.0]
            last_emit = [0.0]

            def _on_pct(pct, _done):
                self.progress.emit(pct)

            def _on_speed(value):
                now = time.monotonic()
                if abs(value - last_speed[0]) >= 0.1 or now - last_emit[0] >= 5.0:
                    last_speed[0] = value
                    last_emit[0] = now
                    self.speed_updated.emit(f"{value:.2f}x")

            # v0.1.5: run_ffmpeg_with_progress mengembalikan stderr
            # LENGKAP (bukan cuma 500 karakter terakhir), supaya penyebab
            # gagal bisa dicari dan disimpan ke file log.
            returncode, stderr_text = run_ffmpeg_with_progress(
                cmd, self.total, _on_pct, _on_speed,
                no_window_kwargs(), on_proc=lambda p: setattr(self, "proc", p),
            )
            self.proc = None
            if self._stopped:
                self.cancelled.emit()
                return
            if returncode != 0:
                log_path = self._write_ffmpeg_log(stderr_text)
                msg = format_ffmpeg_error(returncode, stderr_text)
                if log_path:
                    msg += f"\nLog lengkap ffmpeg: {log_path}"
                raise RuntimeError(msg)
            self.progress.emit(100)
            self.finished_ok.emit(str(self.output_path))
        except Exception as exc:  # noqa: BLE001
            self.proc = None
            if self._stopped:
                self.cancelled.emit()
            else:
                self.failed.emit(str(exc))

    def _write_ffmpeg_log(self, stderr_text: str) -> str | None:
        """Simpan stderr ffmpeg lengkap ke file di samping output.

        Misal output "Sungai_crop4_720p.mp4" -> log
        "Sungai_crop4_720p.ffmpeg.log". Best-effort: kalau gagal
        ditulis (misal folder tidak bisa ditulis), kembalikan None
        dan export tetap dilaporkan gagal seperti biasa.
        v0.1.5: dulu dialog gagal hanya menampilkan 500 karakter
        terakhir stderr (ringkasan x265 + "Conversion failed!") sehingga
        penyebab asli kegagalan tidak kelihatan.
        """
        try:
            log_path = self.output_path.with_name(
                f"{self.output_path.stem}.ffmpeg.log"
            )
            log_path.write_text(stderr_text or "(stderr kosong)", encoding="utf-8")
            return str(log_path)
        except Exception:  # noqa: BLE001 - log gagal ditulis, bukan fatal
            return None


class MainWindow(QMainWindow):
    STEPS = ["1. Pilih Video", "2. Pengaturan Crop", "3. Lokasi Simpan", "4. Proses"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"QuadVid v{__version__} - Crop 1 Video Jadi Video Panjang")
        self.resize(1080, 700)
        self.setMinimumSize(960, 540)
        self.setAcceptDrops(True)
        self.setStyleSheet(STYLE)

        self.input_path: Path | None = None
        self.duration: float = 0.0
        self.video_info: dict = {}
        self.segments: list[CropSegment] = []
        self.grid = 4
        # v0.1.5: hasil deteksi encoder hardware ({nama: tersedia}),
        # diisi di akhir __init__ lewat detect_hw_encoders().
        self.hw_encoders: dict[str, bool] = {}
        self.worker: ExportWorker | None = None
        self._export_start = 0.0
        self._last_speed = ""
        self._last_pct = 0
        self.current_page = 0
        self._spin_timer = QTimer(self)
        self._spin_timer.timeout.connect(self._tick_spinner)
        self._spin_dots = 0
        self._spin_frame = 0

        central = QWidget()
        self.setCentralWidget(central)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)

        # HEADER
        header = QFrame()
        header.setObjectName("appHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(16, 12, 16, 12)
        header_layout.setSpacing(14)
        title_box = QVBoxLayout()
        title_box.setSpacing(4)
        title = QLabel("QuadVid")
        title.setObjectName("title")
        title_box.addWidget(title)
        subtitle = QLabel(
            f"Crop 1 video master jadi video panjang  •  720p / FHD 30fps  •  H.265  •  v{__version__}"
        )
        subtitle.setObjectName("subtitle")
        title_box.addWidget(subtitle)
        header_layout.addLayout(title_box, stretch=1)
        layout.addWidget(header)

        # STEPPER
        stepper_bar = QFrame()
        stepper_bar.setObjectName("stepperBar")
        stepper_layout = QHBoxLayout(stepper_bar)
        stepper_layout.setContentsMargins(16, 10, 16, 10)
        stepper_layout.setSpacing(6)
        self.step_labels: list[QLabel] = []
        for i, name in enumerate(self.STEPS):
            lab = QLabel(name)
            lab.setObjectName("stepTodo")
            lab.setAlignment(Qt.AlignCenter)
            self.step_labels.append(lab)
            stepper_layout.addWidget(lab, stretch=1)
            if i < len(self.STEPS) - 1:
                arrow = QLabel("›")
                arrow.setObjectName("muted")
                stepper_layout.addWidget(arrow)
        layout.addWidget(stepper_bar)

        # BODY
        body = QWidget()
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(16, 14, 16, 14)
        body_layout.setSpacing(12)
        self.stack = QStackedWidget()
        self.stack.addWidget(self._build_page1())
        self.stack.addWidget(self._build_page2())
        self.stack.addWidget(self._build_page3())
        self.stack.addWidget(self._build_page4())
        body_layout.addWidget(self.stack, stretch=1)
        layout.addWidget(body, stretch=1)

        # FOOTER
        footer = QFrame()
        footer.setObjectName("appFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(16, 12, 16, 12)
        footer_layout.setSpacing(8)
        nav = QHBoxLayout()
        self.btn_back = QPushButton("‹  Kembali")
        self.btn_back.clicked.connect(self._go_back)
        self.btn_next = QPushButton("Lanjut  ›")
        self.btn_next.setObjectName("primary")
        self.btn_next.clicked.connect(self._go_next)
        nav.addWidget(self.btn_back)
        nav.addStretch()
        nav.addWidget(self.btn_next)
        footer_layout.addLayout(nav)
        layout.addWidget(footer)

        self._go_to_page(0)
        ok, msg = check_ffmpeg_available()
        if ok:
            self._log(f"ffmpeg OK: {msg}")
        else:
            self._log(f"PERINGATAN: {msg}")
            self._show_dialog(
                "warning", "ffmpeg tidak ditemukan",
                "ffmpeg tidak ditemukan di komputer ini.\n\n"
                "Aplikasi butuh ffmpeg untuk crop dan export video.",
            )
        # v0.1.5: deteksi encoder hardware sekali saat startup.
        # Hasilnya dipakai untuk preset "hardware" (QuickSync) dan
        # ditampilkan di halaman 3. Default kecepatan TETAP "cepat"
        # (CPU) — preset hardware hanya dipilih user secara sadar,
        # tidak otomatis, supaya aman di mesin tanpa GPU.
        try:
            self.hw_encoders = detect_hw_encoders()
        except Exception:  # noqa: BLE001 - deteksi gagal = tidak tersedia
            self.hw_encoders = {}
        qsv = select_qsv_codec(self.hw_encoders)
        if qsv == "hevc_qsv":
            self._log("QuickSync: hevc_qsv tersedia (Intel, H.265 hardware)")
        elif qsv == "h264_qsv":
            self._log(
                "QuickSync: hevc_qsv tidak didukung GPU ini, "
                "fallback h264_qsv tersedia (H.264 hardware)"
            )
        else:
            self._log(
                "QuickSync: tidak ditemukan di laptop ini "
                "(cek driver Intel Graphics)"
            )

    # ---------- Halaman 1: Pilih Video Master ----------
    def _build_page1(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        drop = QFrame()
        drop.setObjectName("dropZone")
        drop.setMinimumHeight(200)
        drop_layout = QVBoxLayout(drop)
        drop_layout.setContentsMargins(20, 20, 20, 20)
        drop_hint = QLabel("Seret file video ke sini")
        drop_hint.setStyleSheet("font-size: 14pt; font-weight: 700; color: #f8fafc;")
        drop_hint.setAlignment(Qt.AlignCenter)
        drop_sub = QLabel("MP4, MKV, MOV, AVI  •  contoh: video master 10 menit")
        drop_sub.setObjectName("muted")
        drop_sub.setAlignment(Qt.AlignCenter)
        btn_row = QHBoxLayout()
        btn_row.addStretch()
        btn_file = QPushButton("Pilih File Video...")
        btn_file.setObjectName("primary")
        btn_file.setFixedWidth(200)
        btn_file.clicked.connect(self.pick_file)
        btn_row.addWidget(btn_file)
        btn_row.addStretch()
        drop_layout.addWidget(drop_hint)
        drop_layout.addWidget(drop_sub)
        drop_layout.addLayout(btn_row)
        layout.addWidget(drop)

        self.meta_box = QGroupBox("Info video master")
        meta_layout = QVBoxLayout(self.meta_box)
        self.meta_values: dict[str, QLabel] = {}
        fields = [
            ("Nama file", "name"), ("Resolusi", "resolution"),
            ("Durasi", "duration"), ("FPS", "fps"), ("Codec", "codec"),
            ("Bitrate", "bitrate"), ("Audio", "audio"),
            ("Ukuran file", "size"), ("Saran export", "suggest"),
        ]
        for label, key in fields:
            row = QHBoxLayout()
            row.addWidget(QLabel(f"{label}:"))
            val = QLabel("-")
            val.setStyleSheet("font-weight: 600; color: #f8fafc;")
            val.setWordWrap(True)
            row.addWidget(val, stretch=1)
            meta_layout.addLayout(row)
            self.meta_values[key] = val
        self.meta_box.setVisible(False)
        layout.addWidget(self.meta_box)
        layout.addStretch()
        return page

    def _update_meta(self):
        if not self.input_path or not self.video_info:
            self.meta_box.setVisible(False)
            return
        info = self.video_info
        size_mb = self.input_path.stat().st_size / 1024 / 1024
        suggest = info.get("suggested_preset", "720p")
        suggest_text = (
            f"{suggest} — sumber 4K, tiap crop pas FHD"
            if suggest == "1080p"
            else "720p — sumber FHD, crop di-upscale cuma 1,33x (lebih tajam)"
        )
        values = {
            "name": self.input_path.name,
            "resolution": f"{info.get('width')}x{info.get('height')}",
            "duration": format_time(self.duration),
            "fps": f"{info.get('fps'):.2f} fps" if info.get("fps") else "-",
            "codec": str(info.get("codec") or "-"),
            "bitrate": f"{info.get('bitrate_kbps') or 0} kbps" if info.get("bitrate_kbps") else "-",
            "audio": str(info.get("audio_codec") or "-") if info.get("has_audio") else "Tidak ada audio",
            "size": f"{size_mb:.1f} MB",
            "suggest": suggest_text,
        }
        for key, text in values.items():
            self.meta_values[key].setText(text)
        self.meta_box.setVisible(True)

    # ---------- Halaman 2: Pengaturan Crop ----------
    def _build_page2(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(12)

        top = QHBoxLayout()
        top.addWidget(QLabel("Jumlah crop:"))
        self.grid_combo = _combo(
            [("4 bagian (grid 2x2)", 4), ("6 bagian (grid 3x2)", 6)],
            current=4, width=220,
        )
        self.grid_combo.currentIndexChanged.connect(self._on_grid_changed)
        top.addWidget(self.grid_combo)
        top.addStretch()
        hint = QLabel("Tiap crop jadi 1 segmen. 10 menit x 4 crop = 40 menit.")
        hint.setObjectName("muted")
        top.addWidget(hint)
        layout.addLayout(top)

        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["No", "Crop", "Mirror", "Durasi"])
        self.table.setAlternatingRowColors(True)
        self.table.setSelectionBehavior(QTableWidget.SelectRows)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(36)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.Fixed)
        header.setSectionResizeMode(1, QHeaderView.Stretch)
        header.setSectionResizeMode(2, QHeaderView.Fixed)
        header.setSectionResizeMode(3, QHeaderView.Fixed)
        self.table.setColumnWidth(0, 56)
        self.table.setColumnWidth(2, 90)
        self.table.setColumnWidth(3, 120)
        layout.addWidget(self.table, stretch=1)

        btns = QHBoxLayout()
        self.btn_duplicate = QPushButton("Duplikat")
        self.btn_duplicate.clicked.connect(self._duplicate_selected)
        self.btn_up = QPushButton("Naik")
        self.btn_up.clicked.connect(lambda: self._move_selected(-1))
        self.btn_down = QPushButton("Turun")
        self.btn_down.clicked.connect(lambda: self._move_selected(1))
        self.btn_delete = QPushButton("Hapus")
        self.btn_delete.clicked.connect(self._delete_selected)
        for btn in (self.btn_duplicate, self.btn_up, self.btn_down, self.btn_delete):
            btns.addWidget(btn)
        btns.addStretch()
        self.seg_status = QLabel("Belum ada segmen. Pilih video di halaman 1.")
        self.seg_status.setObjectName("muted")
        btns.addWidget(self.seg_status)
        layout.addLayout(btns)
        return page

    def _on_grid_changed(self):
        self.grid = int(self.grid_combo.currentData())
        if self.input_path and self.video_info:
            self._generate_segments()

    def _generate_segments(self):
        regions = crop_regions(
            self.video_info["width"], self.video_info["height"], self.grid
        )
        self.segments = segments_from_regions(regions)
        self._fill_table()
        self._update_seg_status()

    def _fill_table(self):
        self.table.blockSignals(True)
        self.table.setRowCount(len(self.segments))
        for i, seg in enumerate(self.segments):
            self.table.setItem(i, 0, QTableWidgetItem(str(i + 1)))
            self.table.setItem(i, 1, QTableWidgetItem(seg.name))
            check = QTableWidgetItem()
            check.setFlags(Qt.ItemIsUserCheckable | Qt.ItemIsEnabled)
            check.setCheckState(Qt.Checked if seg.mirror else Qt.Unchecked)
            check.setText("Mirror")
            self.table.setItem(i, 2, check)
            self.table.setItem(i, 3, QTableWidgetItem(format_time(self.duration)))
        self.table.blockSignals(False)

    def _read_segments(self) -> list[CropSegment]:
        """Baca centang mirror dari tabel, segmen lain ikut daftar lama."""
        segs: list[CropSegment] = []
        for row in range(self.table.rowCount()):
            if row >= len(self.segments):
                break
            seg = self.segments[row]
            item = self.table.item(row, 2)
            mirror = item is not None and item.checkState() == Qt.Checked
            segs.append(CropSegment(
                index=row + 1, name=seg.name, x=seg.x, y=seg.y,
                w=seg.w, h=seg.h, mirror=mirror,
            ))
        return segs

    def _update_seg_status(self):
        if not self.segments:
            self.seg_status.setText("Belum ada segmen.")
            return
        total = total_duration(self.duration, self.segments)
        self.seg_status.setText(
            f"{len(self.segments)} segmen  •  durasi hasil {format_time(total)}"
        )

    def _selected_row(self) -> int:
        row = self.table.currentRow()
        if row < 0:
            self._show_dialog("warning", "Belum ada baris dipilih", "Klik dulu baris segmennya.")
        return row

    def _duplicate_selected(self):
        row = self._selected_row()
        if row < 0:
            return
        segs = self._read_segments()
        src = segs[row]
        copy = CropSegment(
            index=row + 2, name=src.name, x=src.x, y=src.y,
            w=src.w, h=src.h, mirror=src.mirror,
        )
        segs.insert(row + 1, copy)
        self.segments = segs
        self._fill_table()
        self._update_seg_status()
        self._log(f"Segmen '{src.name}' diduplikat.")

    def _move_selected(self, delta: int):
        row = self._selected_row()
        if row < 0:
            return
        segs = self._read_segments()
        target = row + delta
        if target < 0 or target >= len(segs):
            return
        segs[row], segs[target] = segs[target], segs[row]
        self.segments = segs
        self._fill_table()
        self.table.selectRow(target)
        self._update_seg_status()

    def _delete_selected(self):
        row = self._selected_row()
        if row < 0:
            return
        segs = self._read_segments()
        del segs[row]
        self.segments = segs
        self._fill_table()
        self._update_seg_status()
        self._log("1 segmen dihapus.")

    # ---------- Halaman 3: Lokasi Simpan ----------
    def _build_page3(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setSpacing(14)

        box = QGroupBox("Lokasi penyimpanan")
        box_layout = QVBoxLayout(box)
        box_layout.setSpacing(12)
        box_layout.addWidget(QLabel("Folder output:"))
        out_row = QHBoxLayout()
        # Default sengaja kosong: user yang pilih sendiri foldernya, supaya
        # tidak lupa hasil export-nya tersimpan di mana (pola AudioSplitter).
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText("Belum dipilih – klik Pilih... untuk memilih folder")
        out_row.addWidget(self.output_edit, stretch=1)
        btn_out = QPushButton("Pilih...")
        btn_out.setFixedWidth(90)
        btn_out.clicked.connect(self.pick_output_dir)
        out_row.addWidget(btn_out)
        box_layout.addLayout(out_row)

        preset_row = QHBoxLayout()
        preset_row.addWidget(QLabel("Preset export:"))
        self.preset_combo = QComboBox()
        for key, preset in EXPORT_PRESETS.items():
            self.preset_combo.addItem(preset["label"], key)
        self.preset_combo.setCurrentIndex(0)
        preset_row.addWidget(self.preset_combo, stretch=1)
        box_layout.addLayout(preset_row)

        # Kecepatan export (v0.1.1): v0.1.0 selalu libx265 medium dan
        # lambat di CPU. Default "cepat" (libx265 veryfast).
        speed_row = QHBoxLayout()
        speed_row.addWidget(QLabel("Kecepatan export:"))
        self.speed_combo = QComboBox()
        for key, cfg in SPEED_PRESETS.items():
            self.speed_combo.addItem(cfg["label"], key)
        idx_cepat = self.speed_combo.findData("cepat")
        if idx_cepat >= 0:
            self.speed_combo.setCurrentIndex(idx_cepat)
        speed_row.addWidget(self.speed_combo, stretch=1)
        box_layout.addLayout(speed_row)
        # v0.1.5: status deteksi QuickSync, supaya user tahu preset
        # "hardware" bisa dipakai atau tidak SEBELUM menekan export.
        self.hw_label = QLabel("")
        self.hw_label.setObjectName("muted")
        self.hw_label.setWordWrap(True)
        box_layout.addWidget(self.hw_label)
        layout.addWidget(box)

        self.summary_box = QGroupBox("Ringkasan")
        summary_layout = QVBoxLayout(self.summary_box)
        self.summary_label = QLabel("-")
        self.summary_label.setWordWrap(True)
        summary_layout.addWidget(self.summary_label)
        layout.addWidget(self.summary_box)
        layout.addStretch()
        return page

    def _hw_status_text(self) -> str:
        """Teks status QuickSync untuk halaman 3 (v0.1.5)."""
        qsv = select_qsv_codec(self.hw_encoders)
        if qsv == "hevc_qsv":
            return "Intel QuickSync: hevc_qsv tersedia (H.265 hardware)"
        if qsv == "h264_qsv":
            return (
                "Intel QuickSync: hevc_qsv tidak didukung GPU ini, "
                "fallback h264_qsv tersedia (H.264 hardware)"
            )
        return (
            "Intel QuickSync: tidak ditemukan di laptop ini "
            "(cek driver Intel Graphics)"
        )

    def _speed_summary_text(self, speed_key: str) -> str:
        """Teks codec+kualitas untuk ringkasan, misal
        'libx265 veryfast CRF 24' atau 'hevc_qsv veryfast Q24'.

        Preset hardware menampilkan codec HASIL RESOLUSI deteksi
        (hevc_qsv / h264_qsv), bukan selalu hevc_qsv.
        """
        speed_cfg = SPEED_PRESETS.get(speed_key, {})
        codec = speed_cfg.get("codec", "-")
        if speed_key == "hardware":
            codec = select_qsv_codec(self.hw_encoders) or codec
        if "global_quality" in speed_cfg:
            return (
                f"{codec} {speed_cfg.get('preset', '')} "
                f"Q{speed_cfg.get('global_quality', '-')}"
            )
        return (
            f"{codec} {speed_cfg.get('preset', '')} "
            f"CRF {speed_cfg.get('crf', '-')}"
        )

    def _refresh_page3(self):
        self.hw_label.setText(self._hw_status_text())
        if self.table.rowCount():
            self.segments = self._read_segments()
        if not self.input_path or not self.segments:
            self.summary_label.setText("Belum ada video / segmen.")
            return
        total = total_duration(self.duration, self.segments)
        preset = self.preset_combo.currentData()
        size = EXPORT_PRESETS[preset]
        self.summary_label.setText(
            f"Video master: {self.input_path.name} ({format_time(self.duration)})\n"
            f"Segmen: {len(self.segments)}  •  Durasi hasil: {format_time(total)}\n"
            f"Export: {size['width']}x{size['height']} 30fps, "
            f"{self._speed_summary_text(self.speed_combo.currentData())}, AAC 128k"
        )

    # ---------- Halaman 4: Proses ----------
    def _build_page4(self):
        page = QWidget()
        layout = QHBoxLayout(page)
        layout.setSpacing(14)

        left_box = QGroupBox("Export")
        left_layout = QVBoxLayout(left_box)
        left_layout.setSpacing(12)
        self.status_big = QLabel("Siap export")
        self.status_big.setObjectName("statusBig")
        self.status_big.setAlignment(Qt.AlignCenter)
        left_layout.addWidget(self.status_big)
        self.spinner_label = QLabel("")
        self.spinner_label.setAlignment(Qt.AlignCenter)
        self.spinner_label.setObjectName("muted")
        left_layout.addWidget(self.spinner_label)
        # v0.1.2: persen/progress TIDAK ditampilkan sebelum export ditekan.
        # Kalau sudah tampil "0%" sejak awal, user mengira export sudah
        # jalan tapi macet. Keduanya baru dimunculkan di export_video().
        # Ikon spinner ada di LUAR (di samping kiri) angka persen, dalam
        # satu baris terpusat: [ikon muter] [0%]. Lebar ikon dibuat tetap
        # supaya baris tidak loncat saat karakternya berganti.
        percent_row = QHBoxLayout()
        percent_row.setSpacing(12)
        percent_row.addStretch()
        self.spinner_icon = QLabel("")
        self.spinner_icon.setObjectName("spinnerIcon")
        self.spinner_icon.setAlignment(Qt.AlignCenter)
        self.spinner_icon.setFixedSize(40, 56)
        self.spinner_icon.setVisible(False)
        percent_row.addWidget(self.spinner_icon)
        self.percent_label = QLabel("")
        self.percent_label.setObjectName("bigPercent")
        self.percent_label.setAlignment(Qt.AlignCenter)
        self.percent_label.setVisible(False)
        percent_row.addWidget(self.percent_label)
        percent_row.addStretch()
        left_layout.addLayout(percent_row)
        self.big_progress = QProgressBar()
        self.big_progress.setFixedHeight(22)
        self.big_progress.setRange(0, 100)
        self.big_progress.setValue(0)
        self.big_progress.setVisible(False)
        left_layout.addWidget(self.big_progress)
        self.speed_label = QLabel("")
        self.speed_label.setAlignment(Qt.AlignCenter)
        self.speed_label.setObjectName("muted")
        self.speed_label.setWordWrap(True)
        left_layout.addWidget(self.speed_label)
        self.current_file_label = QLabel("")
        self.current_file_label.setAlignment(Qt.AlignCenter)
        self.current_file_label.setObjectName("muted")
        self.current_file_label.setWordWrap(True)
        left_layout.addWidget(self.current_file_label)
        self.btn_start_export = QPushButton("Mulai Export")
        self.btn_start_export.setObjectName("primary")
        self.btn_start_export.setMinimumHeight(44)
        self.btn_start_export.clicked.connect(self.export_video)
        left_layout.addWidget(self.btn_start_export)
        # v0.1.3: tombol batalkan export — hanya aktif saat export jalan.
        self.btn_cancel_export = QPushButton("Batalkan Export")
        self.btn_cancel_export.setMinimumHeight(40)
        self.btn_cancel_export.setEnabled(False)
        self.btn_cancel_export.clicked.connect(self._cancel_export)
        left_layout.addWidget(self.btn_cancel_export)
        row = QHBoxLayout()
        self.btn_open_folder = QPushButton("Buka Folder Hasil")
        self.btn_open_folder.setEnabled(False)
        self.btn_open_folder.clicked.connect(self._open_output_folder)
        self.btn_again = QPushButton("Edit Video Lain")
        self.btn_again.clicked.connect(self._reset_wizard)
        row.addWidget(self.btn_open_folder, stretch=1)
        row.addWidget(self.btn_again, stretch=1)
        left_layout.addLayout(row)
        left_layout.addStretch()
        layout.addWidget(left_box, stretch=3)

        right_box = QGroupBox("Log")
        right_layout = QVBoxLayout(right_box)
        self.log = QTextEdit()
        self.log.setObjectName("logBox")
        self.log.setReadOnly(True)
        right_layout.addWidget(self.log, stretch=1)
        layout.addWidget(right_box, stretch=2)
        return page

    def _set_page4_idle(self):
        """Kembalikan halaman 4 ke state idle (v0.1.2).

        Persen dikosongkan + disembunyikan, progress bar disembunyikan,
        spinner dan speed dikosongkan. Status dan ringkasan file TIDAK
        disentuh di sini — pemanggil yang mengaturnya.
        """
        self.percent_label.setText("")
        self.percent_label.setVisible(False)
        self.big_progress.setValue(0)
        self.big_progress.setVisible(False)
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self._spin_frame = 0
        self.spinner_label.setText("")
        self.speed_label.setText("")
        self.btn_cancel_export.setEnabled(False)

    def _refresh_page4_summary(self):
        # Kalau export sedang jalan, jangan reset tampilannya — persen
        # dan progress bar harus tetap terlihat selama export.
        if self.worker is not None and self.worker.isRunning():
            return
        if not self.segments:
            self.status_big.setText("Belum ada segmen")
            self.current_file_label.setText("Kembali ke halaman 2 dan buat segmen crop.")
            self.btn_start_export.setEnabled(False)
            self._set_page4_idle()
            return
        self.btn_start_export.setEnabled(True)
        total = total_duration(self.duration, self.segments)
        preset = self.preset_combo.currentData()
        speed_cfg = SPEED_PRESETS.get(self.speed_combo.currentData(), {})
        self.status_big.setText(f"Siap export {len(self.segments)} segmen")
        self.current_file_label.setText(
            f"Durasi hasil {format_time(total)}  •  {preset}  •  "
            f"{speed_cfg.get('label', '')}  •  ke {self.output_edit.text()}"
        )
        # v0.1.2: masuk halaman 4 tanpa export yang jalan = idle, jadi
        # jangan biarkan sisa 100% / 0% dari export sebelumnya nyangkut.
        self._set_page4_idle()

    # ---------- Navigasi wizard ----------
    def _go_to_page(self, index):
        self.current_page = index
        self.stack.setCurrentIndex(index)
        for i, lab in enumerate(self.step_labels):
            if i < index:
                lab.setObjectName("stepDone")
                lab.setText(f"✓ {self.STEPS[i]}")
            elif i == index:
                lab.setObjectName("stepActive")
                lab.setText(self.STEPS[i])
            else:
                lab.setObjectName("stepTodo")
                lab.setText(self.STEPS[i])
            lab.setStyleSheet("")
        self.btn_back.setEnabled(index > 0)
        self.btn_next.setVisible(index < 3)
        self.btn_next.setText("Lanjut  ›" if index < 2 else "Ke Proses  ›")
        if index == 2:
            self._refresh_page3()
        if index == 3:
            self._refresh_page4_summary()

    def _go_back(self):
        if self.current_page > 0:
            self._go_to_page(self.current_page - 1)

    def _go_next(self):
        if self.current_page == 0 and not self.input_path:
            self._show_dialog("warning", "Belum ada file", "Pilih file video dulu di halaman 1.")
            return
        if self.current_page == 1 and not self.segments:
            self._show_dialog(
                "warning", "Belum ada segmen",
                "Pilih video dulu, lalu segmen crop dibuat otomatis di halaman 2.",
            )
            return
        if self.current_page == 2 and not self.output_edit.text().strip():
            self._show_dialog("warning", "Folder output kosong", "Pilih folder output dulu.")
            return
        if self.current_page < 3:
            self._go_to_page(self.current_page + 1)

    def _confirm_close(self, title, message, stay_text, close_text):
        """Dialog konfirmasi tutup (v0.1.4). Return True = user memilih tutup.

        Tombol utama (default, gradasi, ditekan kalau Enter) adalah aksi
        AMAN — tetap di aplikasi / lanjutkan export. Tombol kedua adalah
        aksi tutup. show_dialog mengembalikan True hanya kalau tombol
        kedua (tutup) yang ditekan, jadi nilainya tidak terbalik.
        """
        return self._show_dialog(
            "warning", title, message,
            secondary_text=close_text, primary_text=stay_text,
        )

    def closeEvent(self, event):
        """Tutup aplikasi: tanya dulu, lalu tutup dengan bersih.

        v0.1.4: kalau tombol close (X) tidak sengaja kepencet, aplikasi
        tidak boleh langsung tertutup dan menghilangkan export /
        pengaturan. Jadi ada dialog konfirmasi dulu:
        - export sedang berjalan -> dialog peringatan (tutup akan
          membatalkan export + mematikan ffmpeg);
        - ada video dipilih tapi tidak export -> dialog ringan
          (pengaturan crop yang belum diexport akan hilang);
        - masih kosong (belum ada video) -> tutup langsung, tanpa dialog.
        Kalau user memilih tetap di aplikasi: event.ignore() dan worker
        TIDAK di-stop, export lanjut seperti biasa.
        v0.1.3: setelah user mengiyakan tutup saat export berjalan,
        stop spinner, matikan worker + ffmpeg-nya, tunggu sebentar,
        baru terima close — supaya tidak ada ffmpeg.exe yatim yang
        terus meng-encode di belakang (CPU 100%).
        """
        worker = getattr(self, "worker", None)
        exporting = worker is not None and worker.isRunning()
        if exporting:
            if not self._confirm_close(
                "Export sedang berjalan",
                "Menutup aplikasi akan membatalkan export dan mematikan "
                "ffmpeg. Yakin mau menutup?",
                "Lanjutkan Export", "Tutup & Batalkan Export",
            ):
                event.ignore()
                return
        elif getattr(self, "input_path", None) is not None:
            if not self._confirm_close(
                "Tutup QuadVid?",
                "Pengaturan crop yang belum diexport akan hilang.",
                "Tetap di Aplikasi", "Tutup Aplikasi",
            ):
                event.ignore()
                return
        try:
            self._spin_timer.stop()
        except Exception:
            pass
        if exporting:
            worker.stop()
            worker.wait(5000)
        event.accept()

    def _cancel_export(self):
        """Batalkan export yang sedang berjalan (v0.1.3).

        Memanggil worker.stop(): ffmpeg di-terminate, lalu worker
        meng-emit cancelled dan _on_export_cancelled yang merapikan
        tampilan. Tanpa dialog.
        """
        worker = getattr(self, "worker", None)
        if worker is None or not worker.isRunning():
            return
        self.btn_cancel_export.setEnabled(False)
        self.status_big.setText("Membatalkan...")
        worker.stop()

    def _on_export_cancelled(self):
        self._spin_timer.stop()
        self.spinner_label.setText("")
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.speed_label.setText("")
        self.status_big.setText("Export dibatalkan")
        self.current_file_label.setText("Export dibatalkan oleh pengguna.")
        self.btn_start_export.setEnabled(True)
        self.btn_cancel_export.setEnabled(False)
        self._log("Export dibatalkan oleh pengguna.")

    def _reset_wizard(self):
        self.input_path = None
        self.duration = 0.0
        self.video_info = {}
        self.segments = []
        self.table.setRowCount(0)
        self._update_seg_status()
        self._spin_timer.stop()
        # v0.1.2: reset ke idle — persen kosong + disembunyikan,
        # bukan "0%" yang kelihatan seperti export macet.
        self._set_page4_idle()
        self._export_start = 0.0
        self._last_speed = ""
        self._last_pct = 0
        self.status_big.setText("Siap export")
        self.btn_open_folder.setEnabled(False)
        self.btn_start_export.setEnabled(True)
        self._update_meta()
        self._go_to_page(0)

    # ---------- drag & drop ----------
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dropEvent(self, event):
        urls = event.mimeData().urls()
        if urls:
            self.set_input_file(Path(urls[0].toLocalFile()))

    # ---------- helpers ----------
    def _show_dialog(self, kind, title, message, secondary_text=None,
                     primary_text="OK"):
        return show_dialog(
            self, kind, title, message, secondary_text,
            primary_text=primary_text,
        )

    def _log(self, text: str):
        self.log.append(text)

    def _tick_spinner(self):
        self._spin_dots = (self._spin_dots + 1) % 4
        self.spinner_label.setText("Memproses" + "." * self._spin_dots)
        # Ikon muter: ganti frame tiap tick (150ms). Hanya kelihatan
        # saat export jalan, karena spinner_icon hidden di state idle.
        self._spin_frame = (self._spin_frame + 1) % len(SPIN_FRAMES)
        self.spinner_icon.setText(SPIN_FRAMES[self._spin_frame])

    def pick_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Pilih video master",
            "", "Video (*.mp4 *.mkv *.mov *.avi *.webm)",
        )
        if path:
            self.set_input_file(Path(path))

    def pick_output_dir(self):
        path = QFileDialog.getExistingDirectory(self, "Pilih folder output")
        if path:
            self.output_edit.setText(path)
            self._refresh_page3()

    def _open_output_folder(self):
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices

        if not self.output_edit.text().strip():
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.output_edit.text()))

    def set_input_file(self, path: Path):
        if not path.exists():
            self._show_dialog("warning", "File tidak ada", str(path))
            return
        self.input_path = path
        self.segments = []
        self.table.setRowCount(0)
        try:
            self.video_info = get_video_info(path)
            self.duration = self.video_info["duration"]
            self._update_meta()
            # Saran preset otomatis dari resolusi sumber (ffprobe).
            suggest = self.video_info.get("suggested_preset", "720p")
            idx = self.preset_combo.findData(suggest)
            if idx >= 0:
                self.preset_combo.setCurrentIndex(idx)
            self._generate_segments()
            self._log(
                f"Dibuka: {path} ({format_time(self.duration)}, "
                f"{self.video_info['width']}x{self.video_info['height']}, "
                f"saran export {suggest})"
            )
        except Exception as exc:  # noqa: BLE001
            self._show_dialog("warning", "Gagal membaca file", str(exc))

    def export_video(self):
        if not self.input_path:
            self._show_dialog("warning", "Belum ada file", "Pilih file video dulu.")
            return
        if not self.segments:
            self._show_dialog("warning", "Belum ada segmen", "Buat segmen crop dulu di halaman 2.")
            return
        output_dir = self.output_edit.text().strip()
        if not output_dir:
            self._show_dialog(
                "warning", "Folder output belum dipilih",
                "Pilih dulu folder penyimpanannya, supaya hasil export-nya "
                "tidak hilang entah di mana.",
            )
            return
        segments = self._read_segments()
        preset = self.preset_combo.currentData()
        speed = self.speed_combo.currentData()
        # v0.1.5: preset hardware — pastikan QSV benar-benar ada di
        # mesin ini SEBELUM export dimulai, jangan biarkan ffmpeg gagal
        # di tengah jalan dengan error yang membingungkan. Resolusi
        # codec: hevc_qsv utama, fallback h264_qsv untuk GPU lama.
        hw_codec = None
        if speed == "hardware":
            hw_codec = select_qsv_codec(self.hw_encoders)
            if hw_codec is None:
                self._show_dialog(
                    "warning", "Intel QuickSync tidak ditemukan",
                    "Encoder hardware Intel (QuickSync) tidak ditemukan "
                    "di laptop ini.\n\n"
                    "Coba update driver Intel Graphics, atau pakai "
                    "preset Paling Cepat (H.264 CPU).",
                )
                return
        # v0.1.5: cek ruang disk SEBELUM export — perkiraan ukuran
        # hasil dari durasi total (bitrate ~5 Mbps + audio 128k).
        # Kalau ruang kurang, gagalkan dengan pesan jelas, bukan gagal
        # di tengah encode setelah file tumbuh (kasus yang dulu tidak
        # bisa didiagnosis karena dialog hanya menampilkan ringkasan).
        total_out = total_duration(self.duration, segments)
        needed = estimate_output_bytes(total_out)
        disk_ok, free_bytes, _need = check_output_disk_space(output_dir, needed)
        if not disk_ok:
            drive = Path(output_dir).drive or output_dir
            self._show_dialog(
                "warning", "Ruang disk tidak cukup",
                f"Ruang kosong di {drive} hanya {format_bytes_id(free_bytes)}, "
                f"sementara perkiraan file hasil ~{format_bytes_id(needed)}.\n\n"
                "Kosongkan ruang dulu atau pilih folder output di drive lain.",
            )
            return
        stem = self.input_path.stem
        safe = "".join(c if c.isalnum() or c in "._-" else "_" for c in stem)
        output_path = Path(output_dir) / f"{safe}_crop{len(segments)}_{preset}.mp4"

        self._go_to_page(3)
        self.status_big.setText("Mengexport...")
        self.spinner_label.setText("Memproses")
        # v0.1.2: ikon spinner mulai berputar di sini (150ms/frame),
        # di samping kiri angka persen. Sebelumnya hidden di state idle.
        self._spin_frame = 0
        self.spinner_icon.setText(SPIN_FRAMES[0])
        self.spinner_icon.setVisible(True)
        self._spin_timer.start(150)
        # v0.1.2: persen/progress BARU dimunculkan di sini, saat export
        # benar-benar dimulai (sebelumnya disembunyikan di state idle).
        self.big_progress.setValue(0)
        self.big_progress.setVisible(True)
        self.percent_label.setText("0%")
        self.percent_label.setVisible(True)
        self.speed_label.setText("")
        self._export_start = time.monotonic()
        self._last_speed = ""
        self._last_pct = 0
        self.btn_start_export.setEnabled(False)
        self.btn_open_folder.setEnabled(False)
        self.btn_cancel_export.setEnabled(True)
        self.worker = ExportWorker(
            self.input_path, segments, self.duration, preset, output_path,
            has_audio=bool(self.video_info.get("has_audio", True)),
            speed=speed, codec=hw_codec,
        )
        self.worker.progress.connect(self._on_export_progress)
        self.worker.speed_updated.connect(self._on_export_speed)
        self.worker.finished_ok.connect(self._on_export_done)
        self.worker.failed.connect(self._on_export_failed)
        self.worker.cancelled.connect(self._on_export_cancelled)
        self.worker.start()
        speed_cfg = SPEED_PRESETS.get(speed, {})
        if hw_codec:
            self._log(f"Hardware: {hw_codec} (Intel QuickSync)")
        self._log(
            f"Mengexport {len(segments)} segmen ({format_time(total_duration(self.duration, segments))}) "
            f"ke {output_path} ... [{speed_cfg.get('label', speed)}]"
        )

    def _update_speed_eta_label(self):
        """Tampilkan 'Kecepatan 1,2x • Perkiraan selesai ~12 menit lagi'.

        ETA dari persen + waktu berjalan: sisa = elapsed/pct*(100-pct).
        Kalau belum ada persen/speed, label dikosongkan.
        """
        if not self._export_start or self._last_pct <= 0:
            if self._last_speed:
                self.speed_label.setText(
                    f"Kecepatan {self._last_speed.replace('.', ',')}"
                )
            return
        elapsed = time.monotonic() - self._export_start
        remaining = elapsed / self._last_pct * (100 - self._last_pct)
        if remaining >= 60:
            eta = f"~{int(remaining // 60)} menit lagi"
        else:
            eta = f"~{int(remaining)} detik lagi"
        speed_txt = (
            f"Kecepatan {self._last_speed.replace('.', ',')} • "
            if self._last_speed else ""
        )
        self.speed_label.setText(f"{speed_txt}Perkiraan selesai {eta}")

    def _on_export_speed(self, value):
        self._last_speed = value
        self._update_speed_eta_label()

    def _on_export_progress(self, pct):
        self._last_pct = pct
        self.big_progress.setVisible(True)
        self.big_progress.setValue(pct)
        self.percent_label.setVisible(True)
        self.percent_label.setText(f"{pct}%")
        self._update_speed_eta_label()

    def _on_export_done(self, result):
        self._spin_timer.stop()
        self.spinner_label.setText("")
        # Selesai: spinner berhenti + disembunyikan, persen 100% tetap tampil.
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        self.big_progress.setVisible(True)
        self.big_progress.setValue(100)
        self.percent_label.setVisible(True)
        self.percent_label.setText("100%")
        self.speed_label.setText("")
        self.status_big.setText("Selesai! Video berhasil dibuat.")
        self.current_file_label.setText(f"Disimpan di: {self.output_edit.text()}")
        self.btn_open_folder.setEnabled(True)
        self.btn_start_export.setEnabled(True)
        self.btn_cancel_export.setEnabled(False)
        self._log(f"Selesai! File berhasil dibuat: {result}")
        if self._show_dialog(
            "success", "Selesai",
            f"Berhasil export video ke:\n{self.output_edit.text()}",
            secondary_text="Buka Folder",
        ):
            self._open_output_folder()

    def _on_export_failed(self, msg):
        self._spin_timer.stop()
        self.spinner_label.setText("")
        # Gagal: spinner berhenti + disembunyikan.
        self.spinner_icon.setText("")
        self.spinner_icon.setVisible(False)
        # Gagal itu sesudah export ditekan, jadi persen/progress boleh
        # tetap terlihat (menunjukkan progres terakhir sebelum gagal).
        self.big_progress.setVisible(True)
        self.percent_label.setVisible(True)
        self.speed_label.setText("")
        self.status_big.setText("Export gagal")
        self.current_file_label.setText(msg)
        self.btn_start_export.setEnabled(True)
        self.btn_cancel_export.setEnabled(False)
        self._log(f"Gagal: {msg}")
        self._show_dialog("error", "Export gagal", msg)


def main():
    app = QApplication([])
    app.setStyle("Fusion")
    app.setFont(QFont("Segoe UI", 10))
    window = MainWindow()
    window.show()
    app.exec()


if __name__ == "__main__":
    main()
