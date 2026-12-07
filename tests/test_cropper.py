"""Tes logika crop + perintah export (tanpa ffmpeg, tanpa GUI)."""
import pytest

from app.cropper import (
    EXPORT_PRESETS,
    SPEED_PRESETS,
    build_export_command,
    build_filter_complex,
    crop_regions,
    segments_from_regions,
    total_duration,
)


def test_crop_regions_grid4_fhd():
    # FHD 1920x1080 -> 4 kotak 960x540, 2 atas + 2 bawah.
    regions = crop_regions(1920, 1080, 4)
    assert len(regions) == 4
    assert regions[0] == {"id": 1, "name": "Kiri Atas", "x": 0, "y": 0, "w": 960, "h": 540}
    assert regions[1] == {"id": 2, "name": "Kanan Atas", "x": 960, "y": 0, "w": 960, "h": 540}
    assert regions[2] == {"id": 3, "name": "Kiri Bawah", "x": 0, "y": 540, "w": 960, "h": 540}
    assert regions[3] == {"id": 4, "name": "Kanan Bawah", "x": 960, "y": 540, "w": 960, "h": 540}


def test_crop_regions_grid6_fhd():
    # FHD 1920x1080 -> 6 kotak 640x540, grid 3x2.
    regions = crop_regions(1920, 1080, 6)
    assert len(regions) == 6
    assert all(r["w"] == 640 and r["h"] == 540 for r in regions)
    assert regions[0]["name"] == "Kiri Atas" and regions[0]["x"] == 0
    assert regions[1]["name"] == "Tengah Atas" and regions[1]["x"] == 640
    assert regions[2]["name"] == "Kanan Atas" and regions[2]["x"] == 1280
    assert regions[3]["name"] == "Kiri Bawah" and regions[3]["y"] == 540
    assert regions[5]["name"] == "Kanan Bawah" and regions[5]["x"] == 1280


def test_crop_regions_grid_tidak_valid():
    with pytest.raises(ValueError):
        crop_regions(1920, 1080, 5)


def test_crop_regions_4k():
    # Master 4K: tiap kuadran pas 1920x1080 (FHD).
    regions = crop_regions(3840, 2160, 4)
    assert all(r["w"] == 1920 and r["h"] == 1080 for r in regions)


def test_total_duration():
    # 10 menit x 4 crop = 40 menit.
    assert total_duration(600, [1, 2, 3, 4]) == 2400
    assert total_duration(600, [1] * 6) == 3600


def _segments_mirror():
    segs = segments_from_regions(crop_regions(1920, 1080, 4))
    segs[1].mirror = True  # hanya segmen ke-2 yang di-mirror
    return segs


def test_build_filter_complex_720p():
    fc = build_filter_complex(_segments_mirror(), 600, "720p")
    # Crop tiap kuadran harus ada.
    assert "crop=960:540:0:0" in fc
    assert "crop=960:540:960:0" in fc
    assert "crop=960:540:0:540" in fc
    assert "crop=960:540:960:540" in fc
    # Scale ke 720p + lanczos + unsharp.
    assert "scale=1280:720:flags=lanczos" in fc
    assert "unsharp=5:5:0.5" in fc
    # hflip hanya 1x: untuk segmen mirror saja.
    assert fc.count("hflip") == 1
    # fps 30 dan concat 4 segmen (video + audio).
    assert "fps=30" in fc
    assert "concat=n=4:v=1:a=1" in fc
    # Audio tiap segmen = audio penuh master.
    assert fc.count("atrim=0:600.000") == 4


def test_build_filter_complex_fhd():
    fc = build_filter_complex(_segments_mirror(), 600, "1080p")
    assert "scale=1920:1080:flags=lanczos" in fc
    assert "concat=n=4:v=1:a=1" in fc


def test_build_filter_complex_tanpa_mirror_tanpa_hflip():
    segs = segments_from_regions(crop_regions(1920, 1080, 4))
    fc = build_filter_complex(segs, 600, "720p")
    assert "hflip" not in fc


def test_build_filter_complex_grid6():
    segs = segments_from_regions(crop_regions(1920, 1080, 6))
    fc = build_filter_complex(segs, 600, "720p")
    assert "crop=640:540:0:0" in fc
    assert "concat=n=6:v=1:a=1" in fc


def test_build_export_command():
    # CATATAN v0.1.1: default speed berubah dari "seimbang" (libx265 medium
    # CRF 23, v0.1.0) jadi "cepat" (libx265 veryfast CRF 24) karena v0.1.0
    # terlalu lambat di CPU. Tes ini disesuaikan dengan sadar.
    cmd = build_export_command(
        "ffmpeg", "master.mp4", _segments_mirror(), 600, "720p", "hasil.mp4",
    )
    assert cmd[0] == "ffmpeg"
    assert "-filter_complex" in cmd
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "crop=960:540:0:0" in fc
    assert "scale=1280:720" in fc
    assert "libx265" in cmd
    assert "veryfast" in cmd
    assert "24" in cmd  # CRF 24 (preset cepat)
    assert "aac" in cmd and "128k" in cmd
    assert cmd[-1] == "hasil.mp4"
    # Satu perintah saja, tidak ada export per-segmen di tengah.
    assert cmd.count("ffmpeg") == 1


def test_build_export_command_speed_seimbang():
    # Perilaku v0.1.0: libx265 medium CRF 23.
    cmd = build_export_command(
        "ffmpeg", "master.mp4", _segments_mirror(), 600, "720p", "hasil.mp4",
        speed="seimbang",
    )
    assert "libx265" in cmd
    assert "medium" in cmd
    assert "23" in cmd


def test_build_export_command_speed_paling_cepat():
    cmd = build_export_command(
        "ffmpeg", "master.mp4", _segments_mirror(), 600, "720p", "hasil.mp4",
        speed="paling_cepat",
    )
    assert "libx264" in cmd
    assert "veryfast" in cmd
    assert "23" in cmd


def test_build_export_command_speed_tidak_dikenal():
    with pytest.raises(ValueError):
        build_export_command(
            "ffmpeg", "master.mp4", _segments_mirror(), 600, "720p",
            "hasil.mp4", speed="super_cepat",
        )


def test_build_export_command_fhd():
    cmd = build_export_command(
        "ffmpeg", "master.mp4", _segments_mirror(), 600, "1080p", "hasil.mp4",
    )
    fc = cmd[cmd.index("-filter_complex") + 1]
    assert "scale=1920:1080" in fc


def test_export_presets():
    assert EXPORT_PRESETS["720p"]["width"] == 1280
    assert EXPORT_PRESETS["720p"]["height"] == 720
    assert EXPORT_PRESETS["1080p"]["width"] == 1920
    assert EXPORT_PRESETS["1080p"]["height"] == 1080


def test_speed_presets():
    assert SPEED_PRESETS["seimbang"]["codec"] == "libx265"
    assert SPEED_PRESETS["seimbang"]["preset"] == "medium"
    assert SPEED_PRESETS["seimbang"]["crf"] == 23
    assert SPEED_PRESETS["cepat"]["codec"] == "libx265"
    assert SPEED_PRESETS["cepat"]["preset"] == "veryfast"
    assert SPEED_PRESETS["cepat"]["crf"] == 24
    assert SPEED_PRESETS["paling_cepat"]["codec"] == "libx264"
    assert SPEED_PRESETS["paling_cepat"]["preset"] == "veryfast"
    assert SPEED_PRESETS["paling_cepat"]["crf"] == 23
    # v0.1.5: preset hardware Intel QuickSync (hevc_qsv utama).
    assert SPEED_PRESETS["hardware"]["codec"] == "hevc_qsv"
    assert SPEED_PRESETS["hardware"]["preset"] == "veryfast"
    assert SPEED_PRESETS["hardware"]["global_quality"] == 24
    assert SPEED_PRESETS["hardware"]["hw"] is True
    assert len(SPEED_PRESETS) == 4


def test_build_export_command_hardware_qsv():
    """v0.1.5: preset hardware memakai hevc_qsv + -global_quality.

    QSV TIDAK pakai -crf (itu khusus libx265/libx264) dan tidak
    pakai -pix_fmt (ffmpeg mengonversi otomatis ke format hardware).
    """
    cmd = build_export_command(
        "ffmpeg", "master.mp4", _segments_mirror(), 600, "720p", "hasil.mp4",
        speed="hardware",
    )
    assert "hevc_qsv" in cmd
    assert "-global_quality" in cmd
    assert "24" in cmd  # Q24 (global_quality 24)
    assert "veryfast" in cmd
    assert "-crf" not in cmd
    assert "-pix_fmt" not in cmd
    assert cmd[-1] == "hasil.mp4"


def test_build_export_command_hardware_fallback_h264_qsv():
    """v0.1.5: GPU Intel HD lama -> fallback h264_qsv via codec=.

    Kualitas tetap -global_quality dari preset, bukan -crf.
    """
    cmd = build_export_command(
        "ffmpeg", "master.mp4", _segments_mirror(), 600, "720p", "hasil.mp4",
        speed="hardware", codec="h264_qsv",
    )
    assert "h264_qsv" in cmd
    assert "hevc_qsv" not in cmd
    assert "-global_quality" in cmd
    assert "-crf" not in cmd
