"""Tes pembaca progress ffmpeg (v0.1.3).

Bug yang diperbaiki: persen export diam di 0% selama export berjalan
(laporan user: file Sungai.mp4 05:23, export 4 segmen 21:33, v0.1.1).
Dua penyebab yang terbukti dari data mentah ffmpeg:
1. `out_time_ms` di ffmpeg 8/9 ternyata berisi MIKRODETIK
   (blok terakhir video 20 detik: out_time=00:00:19.933333,
   out_time_us=19933333, out_time_ms=19933333) — rumus lama
   `done_ms / 1000 / total` salah 1000x dan persen langsung melonjak
   ke 99 dalam ~2 detik.
2. `for line in proc.stdout:` + stderr PIPE yang tidak dibaca adalah
   pola klasik macet/buffering di pipe Windows.

Tes live (marker ffmpeg) menjalankan export beneran lewat helper
yang sama dengan GUI dan memastikan persen naik bertahap SEBELUM
proses selesai — bukan loncat 0 -> 100.
"""
import subprocess
import threading
import time

import pytest

from app.cropper import build_export_command, crop_regions, segments_from_regions
from app.ffmpeg_utils import find_ffmpeg, get_video_info
from app.progress import (
    parse_out_time_seconds,
    parse_speed_value,
    pct_from_seconds,
    run_ffmpeg_with_progress,
)


def test_parse_out_time_seconds():
    # out_time_us: mikrodetik, sumber utama.
    assert parse_out_time_seconds({"out_time_us": "5000000"}) == pytest.approx(5.0)
    assert parse_out_time_seconds({"out_time_us": "33333"}) == pytest.approx(0.033333)
    # out_time HH:MM:SS.xx, tidak ambigu.
    assert parse_out_time_seconds({"out_time": "00:01:30.50"}) == pytest.approx(90.5)
    assert parse_out_time_seconds({"out_time": "01:00:00.00"}) == pytest.approx(3600.0)
    # out_time_ms di ffmpeg 8/9 berisi MIKRODETIK (terbukti data mentah:
    # nilainya sama persis dengan out_time_us), jadi 5000000 -> 5 detik,
    # BUKAN 5000 detik seperti rumus lama.
    assert parse_out_time_seconds({"out_time_ms": "5000000"}) == pytest.approx(5.0)
    assert parse_out_time_seconds({"out_time_ms": "19933333"}) == pytest.approx(19.933333)
    # Blok awal encode: belum ada waktu output.
    assert parse_out_time_seconds({"out_time_us": "N/A", "out_time_ms": "N/A"}) is None
    assert parse_out_time_seconds({}) is None


def test_pct_from_seconds():
    assert pct_from_seconds(5.0, 20.0) == 25
    assert pct_from_seconds(0.0, 20.0) == 0
    assert pct_from_seconds(10.0, 20.0) == 50
    # Dibatasi 99 selama export (100 hanya saat selesai).
    assert pct_from_seconds(20.0, 20.0) == 99
    assert pct_from_seconds(25.0, 20.0) == 99
    assert pct_from_seconds(None, 20.0) == 0
    assert pct_from_seconds(5.0, 0) == 0


def test_parse_speed_value():
    assert parse_speed_value("1.23x") == pytest.approx(1.23)
    assert parse_speed_value("0.42x") == pytest.approx(0.42)
    assert parse_speed_value("N/A") is None
    assert parse_speed_value(None) is None


def _buat_master(path):
    subprocess.run(
        [
            "ffmpeg", "-y",
            "-f", "lavfi", "-i", "testsrc=size=1920x1080:rate=30:duration=5",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
            "-c:v", "libx264", "-pix_fmt", "yuv420p",
            "-c:a", "aac", "-b:a", "128k", "-shortest", str(path),
        ],
        check=True, capture_output=True,
    )


@pytest.mark.ffmpeg
def test_progress_naik_bertahap_sebelum_selesai(tmp_path):
    """Inti v0.1.3: persen harus bergerak SELAMA export berjalan.

    Master 5 detik, crop 4, 720p, speed cepat -> output 20 detik.
    Kumpulkan (waktu, pct) dari callback helper yang sama dengan GUI,
    lalu assert: ada pct di antara 1..98 SEBELUM proses selesai, dan
    urutannya tidak turun. Kalau helper masih memakai pola lama
    (buffering / rumus ms yang salah), tes ini gagal: pct akan
    loncat 0 -> 99 dalam sekejap atau baru muncul di akhir.
    """
    master = tmp_path / "master.mp4"
    _buat_master(master)
    info = get_video_info(master)
    segments = segments_from_regions(crop_regions(1920, 1080, 4))
    total = info["duration"] * len(segments)
    out = tmp_path / "hasil.mp4"
    cmd = build_export_command(
        find_ffmpeg(), master, segments, info["duration"], "720p", out,
        speed="cepat",
    )
    cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
    events: list[tuple[float, int]] = []
    speeds: list[float] = []
    t0 = time.monotonic()
    returncode, _stderr = run_ffmpeg_with_progress(
        cmd, total,
        on_progress=lambda pct, _done: events.append((time.monotonic() - t0, pct)),
        on_speed=lambda value: speeds.append(value),
    )
    assert returncode == 0
    assert out.exists() and out.stat().st_size > 0
    assert events, "tidak ada callback progress sama sekali"
    pcts = [pct for _t, pct in events]
    # Persen tidak turun.
    assert pcts == sorted(pcts), f"persen turun: {events}"
    # Ada persen menengah (1..98) — bukan cuma 0 lalu 99 di akhir.
    menengah = [pct for pct in pcts if 0 < pct < 99]
    assert menengah, f"tidak ada persen menengah, hanya: {pcts}"
    # Persen menengah pertama harus muncul selagi proses berjalan,
    # bukan di detik terakhir: total waktu export harus > 2 detik
    # dan ada event menengah setidaknya 1 detik sebelum akhir.
    durasi = events[-1][0]
    assert durasi > 2.0, f"export terlalu cepat untuk diuji: {durasi}"
    assert any(t < durasi - 1.0 for t, pct in events if 0 < pct < 99), (
        f"persen menengah baru muncul di akhir: {events}"
    )
    # Speed juga terbaca (bukan N/A terus).
    assert speeds, "tidak ada nilai speed yang terbaca"
    # Tabel progress untuk laporan (dicetak saat pytest -v -s).
    print("\nTabel progress (t detik -> pct):")
    for t, pct in events:
        print(f"  {t:6.2f}s -> {pct}%")


@pytest.mark.ffmpeg
def test_stop_memastikan_ffmpeg_mati(tmp_path):
    """Inti v0.1.3 (orphan ffmpeg): terminate proc harus mematikan
    ffmpeg dalam beberapa detik, dan run_ffmpeg_with_progress harus
    kembali (tidak menggantung di readline).

    Export panjang (crop 6, 30 detik output) dijalankan di thread,
    lalu proc di-terminate dari luar seperti yang dilakukan
    ExportWorker.stop() — mekanisme yang sama.
    """
    master = tmp_path / "master.mp4"
    _buat_master(master)
    info = get_video_info(master)
    segments = segments_from_regions(crop_regions(1920, 1080, 6))
    total = info["duration"] * len(segments)
    out = tmp_path / "hasil.mp4"
    cmd = build_export_command(
        find_ffmpeg(), master, segments, info["duration"], "720p", out,
        speed="cepat",
    )
    cmd = cmd[:-1] + ["-progress", "pipe:1", "-nostats", cmd[-1]]
    holder: dict = {}
    hasil: dict = {}

    def _jalan():
        rc, _err = run_ffmpeg_with_progress(
            cmd, total, on_proc=lambda p: holder.setdefault("proc", p),
        )
        hasil["rc"] = rc

    thread = threading.Thread(target=_jalan, daemon=True)
    t0 = time.monotonic()
    thread.start()
    # Tunggu sampai ffmpeg benar-benar jalan.
    for _ in range(100):
        if "proc" in holder:
            break
        time.sleep(0.05)
    assert "proc" in holder, "ffmpeg tidak kunjung jalan"
    proc = holder["proc"]
    assert proc.poll() is None, "ffmpeg sudah mati sebelum stop() dites"
    time.sleep(2.0)  # biarkan encode berjalan sebentar
    proc.terminate()
    try:
        proc.wait(timeout=5)
    except Exception:
        proc.kill()
        proc.wait(timeout=5)
    assert proc.poll() is not None, "ffmpeg MASIH HIDUP setelah terminate"
    thread.join(timeout=10)
    assert not thread.is_alive(), "run_ffmpeg_with_progress menggantung setelah proc mati"
    assert time.monotonic() - t0 < 30, "stop terlalu lama"
    print(f"\nStop test: ffmpeg mati setelah terminate, rc={hasil.get('rc')}")


def test_source_close_event_dan_stop():
    """Tes source (tanpa QApplication): gui.py harus punya
    closeEvent + ExportWorker.stop() + tombol Batalkan Export,
    supaya regresi orphan-ffmpeg ketangkap walau tes GUI di-skip
    di VM tanpa libEGL.
    """
    from pathlib import Path

    src = Path(__file__).resolve().parent.parent.joinpath("app", "gui.py").read_text(
        encoding="utf-8"
    )
    assert "def closeEvent" in src
    assert "worker.stop()" in src
    assert "def stop(self)" in src
    assert "proc.terminate()" in src
    assert "Batalkan Export" in src
    assert "btn_cancel_export" in src
    assert "cancelled" in src
    assert "_on_export_cancelled" in src
    # Progress baru: readline + drain stderr, bukan for-loop lama.
    assert "run_ffmpeg_with_progress" in src
    assert "for line in proc.stdout" not in src
