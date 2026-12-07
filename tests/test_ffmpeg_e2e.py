"""Tes end-to-end ffmpeg (marker ffmpeg): generate video tes, export
crop 4 ke 720p, verifikasi durasi / resolusi / fps hasil via ffprobe.

Video tes: testsrc 1920x1080 30fps 5 detik + audio sine, jadi video
master 5 detik. Export crop 4 -> durasi hasil harus ~20 detik
(5 detik x 4 segmen), resolusi 1280x720, fps 30.
"""
import subprocess

import pytest

from app.cropper import build_export_command, segments_from_regions, crop_regions
from app.ffmpeg_utils import find_ffmpeg, get_video_info

pytestmark = pytest.mark.ffmpeg


def _ffmpeg_tersedia():
    return subprocess.run(["which", "ffmpeg"], capture_output=True).returncode == 0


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


def test_export_crop4_720p(tmp_path):
    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    master = tmp_path / "master.mp4"
    _buat_master(master)
    info = get_video_info(master)
    assert info["width"] == 1920 and info["height"] == 1080
    assert info["duration"] == pytest.approx(5.0, abs=0.2)
    assert info["suggested_preset"] == "720p"

    segments = segments_from_regions(crop_regions(1920, 1080, 4))
    segments[1].mirror = True  # 1 segmen di-mirror, sisanya normal
    out = tmp_path / "hasil_720p.mp4"
    cmd = build_export_command(
        find_ffmpeg(), master, segments, info["duration"], "720p", out,
    )
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]

    assert out.exists() and out.stat().st_size > 0
    out_info = get_video_info(out)
    assert out_info["width"] == 1280
    assert out_info["height"] == 720
    assert out_info["fps"] == pytest.approx(30.0, abs=0.5)
    # 5 detik x 4 segmen = 20 detik.
    assert out_info["duration"] == pytest.approx(20.0, abs=0.5)
    assert out_info["codec"] == "hevc"


def test_export_crop6_fhd_cepat(tmp_path):
    """Grid 6 ke FHD, tapi pakai master kecil supaya cepat: cukup cek
    perintahnya jalan dan file hasil punya durasi 5x6=30 detik.
    Di-skip kalau ffmpeg lambat? Tidak — testsrc 5 detik tetap cepat."""
    if not _ffmpeg_tersedia():
        pytest.skip("ffmpeg tidak tersedia di mesin ini")
    master = tmp_path / "master.mp4"
    _buat_master(master)
    info = get_video_info(master)
    segments = segments_from_regions(crop_regions(1920, 1080, 6))
    out = tmp_path / "hasil_fhd.mp4"
    cmd = build_export_command(
        find_ffmpeg(), master, segments, info["duration"], "1080p", out,
    )
    result = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr[-2000:]
    out_info = get_video_info(out)
    assert out_info["width"] == 1920 and out_info["height"] == 1080
    assert out_info["duration"] == pytest.approx(30.0, abs=0.5)
