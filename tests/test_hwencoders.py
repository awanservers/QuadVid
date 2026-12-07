"""Tes deteksi encoder hardware + cek ruang disk (v0.1.5).

Latar belakang: export Sungai di laptop user (i3 gen 11, Intel HD /
Iris Xe) pakai libx265 CPU hanya 0,5-0,64x realtime (ETA ~38 menit
untuk output 21:33). Preset hardware baru memakai Intel QuickSync
(hevc_qsv utama, fallback h264_qsv untuk Intel HD lama).

Keterbatasan jujur: VM Linux ini dan CI Windows (windows-latest)
tidak punya GPU Intel, jadi encode QSV beneran tidak bisa jalan di
sana — tes e2e QSV di-skip kalau encoder tidak bisa dipakai, dan
kecepatan QSV TIDAK diklaim terukur di sini.
"""
import subprocess

import pytest

from app.ffmpeg_utils import (
    check_output_disk_space,
    detect_hw_encoders,
    estimate_output_bytes,
    format_bytes_id,
    parse_hw_encoders,
    select_qsv_codec,
)

# Contoh output `ffmpeg -encoders` (dipotong) dari mesin dengan QSV.
_CONTOH_DENGAN_QSV = """Encoders:
 V..... libx264              libx264 H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10
 V..... libx265              libx265 H.265 / HEVC
 V..... h264_qsv             H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10 (Intel Quick Sync Video acceleration)
 V..... hevc_qsv             HEVC (Intel Quick Sync Video acceleration)
 V..... h264_nvenc           NVIDIA NVENC H.264 encoder
 V..... hevc_nvenc           NVIDIA NVENC hevc encoder
 V....D av1_qsv              AV1 (Intel Quick Sync Video acceleration)
"""

_CONTOH_TANPA_QSV = """Encoders:
 V..... libx264              libx264 H.264 / AVC / MPEG-4 AVC / MPEG-4 part 10
 V..... libx265              libx265 H.265 / HEVC
 V..... h264_nvenc           NVIDIA NVENC H.264 encoder
"""


def test_parse_hw_encoders_dengan_qsv():
    hasil = parse_hw_encoders(_CONTOH_DENGAN_QSV)
    assert hasil["hevc_qsv"] is True
    assert hasil["h264_qsv"] is True
    assert hasil["av1_qsv"] is True
    assert hasil["h264_nvenc"] is True
    assert hasil["hevc_amf"] is False
    assert hasil["h264_amf"] is False


def test_parse_hw_encoders_tanpa_qsv():
    hasil = parse_hw_encoders(_CONTOH_TANPA_QSV)
    assert hasil["hevc_qsv"] is False
    assert hasil["h264_qsv"] is False
    # Encoder CPU tidak masuk daftar hardware.
    assert "libx264" not in hasil
    assert "libx265" not in hasil


def test_parse_hw_encoders_teks_kosong():
    hasil = parse_hw_encoders("")
    assert all(v is False for v in hasil.values())
    assert len(hasil) == 8


def test_select_qsv_codec_utamakan_hevc():
    # i3 gen 11 (Iris Xe/UHD): hevc_qsv tersedia -> pakai HEVC.
    assert select_qsv_codec({"hevc_qsv": True, "h264_qsv": True}) == "hevc_qsv"


def test_select_qsv_codec_fallback_h264():
    # Intel HD lama (sebelum Skylake): hanya h264_qsv.
    assert select_qsv_codec({"hevc_qsv": False, "h264_qsv": True}) == "h264_qsv"


def test_select_qsv_codec_tidak_ada():
    assert select_qsv_codec({"hevc_qsv": False, "h264_qsv": False}) is None
    assert select_qsv_codec({}) is None
    assert select_qsv_codec(None) is None


def test_detect_hw_encoders_ffmpeg_lokal():
    """Deteksi beneran terhadap ffmpeg lokal (VM ini).

    ffmpeg Ubuntu 8.1.2 mencantumkan hevc_qsv/h264_qsv di -encoders
    walau tidak ada GPU Intel — deteksi hanya membaca DAFTAR encoder,
    bukan membuktikan encode bisa jalan. Tes ini memastikan parsing
    terhadap output beneran konsisten dengan hasil parse manual.
    """
    if subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0:
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    hasil = detect_hw_encoders()
    assert isinstance(hasil, dict)
    assert set(hasil) == {
        "hevc_qsv", "h264_qsv", "av1_qsv",
        "hevc_nvenc", "h264_nvenc", "av1_nvenc",
        "hevc_amf", "h264_amf",
    }
    # ffmpeg lokal memang mencantumkan QSV di daftar encoder.
    assert hasil["hevc_qsv"] is True
    assert hasil["h264_qsv"] is True


def test_estimate_output_bytes():
    # Sungai: output 21:33 = 1293 detik, ~5 Mbps + 128k audio.
    # 1293 * 5128 * 1000 / 8 = ~829 MB.
    perkiraan = estimate_output_bytes(1293)
    assert 800_000_000 < perkiraan < 860_000_000
    assert estimate_output_bytes(0) == 0
    assert estimate_output_bytes(60) == 60 * 5128 * 1000 // 8


def test_check_output_disk_space(tmp_path):
    # Pakai tmp_path (folder beneran di semua OS), BUKAN "/tmp":
    # v0.1.5 gagal di CI Windows karena "/tmp" tidak ada di sana
    # (C:\tmp tidak ada) sehingga disk_usage gagal dan free = -1.
    ok, free, need = check_output_disk_space(tmp_path, 1024)
    assert ok is True
    assert free > 1024
    assert need == 1024
    # Butuh ruang yang mustahil besar -> tidak cukup.
    ok2, free2, need2 = check_output_disk_space(tmp_path, 10 ** 15)
    assert ok2 is False
    assert free2 == free
    assert need2 == 10 ** 15


def test_check_output_disk_space_path_tidak_ada_tidak_blokir():
    """Kalau drive/path tidak bisa dicek, kembalikan (True, -1, need)
    supaya export tidak diblokir oleh cek yang gagal — pemanggil
    lanjut dengan catatan di log. Diuji di sini supaya perilaku
    fallback ini tidak berubah diam-diam."""
    ok, free, need = check_output_disk_space("/tidak/ada/jalan/ini", 1024)
    assert ok is True
    assert free == -1
    assert need == 1024


def test_format_bytes_id():
    assert format_bytes_id(30 * 1024 ** 3).startswith("30,0 GB")
    assert format_bytes_id(829_000_000).startswith("790,")
    assert format_bytes_id(-1) == "-"


@pytest.mark.ffmpeg
def test_qsv_encode_trial_skip_tanpa_gpu(tmp_path):
    """Percobaan encode hevc_qsv beneran (2 detik, testsrc).

    Di mesin TANPA GPU Intel (VM ini, CI Windows) percobaan ini
    GAGAL dengan 'Error creating a MFX session' — itu yang
    diharapkan, jadi tes di-SKIP (bukan gagal). Di laptop user
    (i3 gen 11, Iris Xe) encode ini seharusnya BERHASIL.
    """
    if subprocess.run(["which", "ffmpeg"], capture_output=True).returncode != 0:
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    out = tmp_path / "qsv.mp4"
    result = subprocess.run(
        [
            "ffmpeg", "-y", "-v", "error",
            "-f", "lavfi", "-i", "testsrc=size=1280x720:rate=30:duration=2",
            "-c:v", "hevc_qsv", "-global_quality", "24",
            "-preset", "veryfast", str(out),
        ],
        capture_output=True, text=True, timeout=60,
    )
    if result.returncode != 0:
        pytest.skip(
            "QSV tidak bisa jalan di mesin ini (tanpa GPU Intel): "
            + (result.stderr.strip().splitlines() or [""])[0][:160]
        )
    assert out.exists() and out.stat().st_size > 0
