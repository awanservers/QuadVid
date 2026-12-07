"""Utilitas ffmpeg / ffprobe untuk QuadVid.

Pola yang sama seperti AudioSplitter:
- semua subprocess ffmpeg/ffprobe pakai no_window_kwargs()
  supaya tidak muncul jendela console hitam di Windows.
- ffprobe dipakai untuk membaca info video master.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path


def no_window_kwargs() -> dict:
    """Kwargs supaya ffmpeg/ffprobe tidak membuka jendela console hitam
    di Windows. Di Linux/macOS tidak ada efek."""
    if sys.platform != "win32":
        return {}
    startupinfo = subprocess.STARTUPINFO()
    startupinfo.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    startupinfo.wShowWindow = subprocess.SW_HIDE
    return {
        "startupinfo": startupinfo,
        "creationflags": subprocess.CREATE_NO_WINDOW,
    }


def find_ffmpeg() -> str:
    """Cari ffmpeg: pertama di folder bundled, lalu di PATH."""
    candidates = [
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffmpeg.exe",
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffmpeg",
        Path(__file__).resolve().parent / "ffmpeg.exe",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    found = shutil.which("ffmpeg")
    if found:
        return found
    raise FileNotFoundError(
        "ffmpeg tidak ditemukan. Install ffmpeg dan pastikan ada di PATH, "
        "atau letakkan ffmpeg.exe di folder ffmpeg/bin/."
    )


def find_ffprobe() -> str:
    candidates = [
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffprobe.exe",
        Path(__file__).resolve().parent.parent / "ffmpeg" / "bin" / "ffprobe",
    ]
    for cand in candidates:
        if cand.exists():
            return str(cand)
    found = shutil.which("ffprobe")
    if found:
        return found
    return "ffprobe"


def check_ffmpeg_available() -> tuple[bool, str]:
    try:
        ffmpeg = find_ffmpeg()
        out = subprocess.run(
            [ffmpeg, "-version"], capture_output=True, text=True, timeout=10,
            **no_window_kwargs(),
        )
        first_line = (out.stdout or "").splitlines()[0] if out.stdout else ffmpeg
        return True, first_line
    except Exception as exc:  # noqa: BLE001 - tampilkan apa adanya ke user
        return False, str(exc)


def get_video_info(path: str | Path) -> dict:
    """Metadata video via ffprobe, untuk halaman 1 wizard.

    Returns dict: duration, width, height, fps, codec, format_name,
    bitrate_kbps, has_audio, audio_codec, suggested_preset.
    suggested_preset: "720p" kalau sumber FHD ke bawah, "1080p" kalau
    sumber 4K (3840x2160) ke atas — crop kuadran 4K pas 1920x1080.
    """
    ffprobe = find_ffprobe()
    cmd = [
        ffprobe, "-v", "quiet", "-print_format", "json",
        "-show_format", "-show_streams", str(path),
    ]
    result = subprocess.run(
        cmd, capture_output=True, text=True, timeout=60, **no_window_kwargs()
    )
    if result.returncode != 0:
        raise RuntimeError(f"ffprobe gagal membaca file: {result.stderr.strip()}")
    data = json.loads(result.stdout)
    fmt = data.get("format", {})
    streams = data.get("streams", [])
    video = next(
        (s for s in streams if s.get("codec_type") == "video"),
        streams[0] if streams else {},
    )
    audio = next(
        (s for s in streams if s.get("codec_type") == "audio"), None,
    )
    width = int(video.get("width", 0) or 0)
    height = int(video.get("height", 0) or 0)
    # fps: "30000/1001" -> 29.97, "30/1" -> 30
    fps = 0.0
    raw_fps = video.get("avg_frame_rate") or video.get("r_frame_rate") or "0/1"
    try:
        num, den = raw_fps.split("/")
        if float(den):
            fps = float(num) / float(den)
    except Exception:  # noqa: BLE001 - fps tidak dikenal, biarkan 0
        fps = 0.0
    bitrate = fmt.get("bit_rate")
    return {
        "duration": float(fmt.get("duration", 0) or 0),
        "width": width,
        "height": height,
        "fps": fps,
        "codec": video.get("codec_name", "-"),
        "format_name": fmt.get("format_name", "-"),
        "bitrate_kbps": int(int(bitrate) // 1000) if bitrate else 0,
        "has_audio": audio is not None,
        "audio_codec": audio.get("codec_name", "-") if audio else "-",
        "suggested_preset": suggest_preset(width, height),
    }


def suggest_preset(width: int, height: int) -> str:
    """Saran export dari resolusi sumber.

    Sumber 4K (3840x2160 ke atas) -> FHD, karena tiap crop kuadran
    pas 1920x1080 tanpa upscale. Sumber FHD ke bawah -> 720p, karena
    crop 960x540 di-upscale ke 1280x720 cuma 1,33x (lebih tajam,
    file lebih kecil, render lebih cepat).
    """
    if width >= 3840 or height >= 2160:
        return "1080p"
    return "720p"


def format_time(seconds: float) -> str:
    """Detik -> 'MM:SS' atau 'HH:MM:SS' kalau >= 1 jam."""
    seconds = max(0.0, float(seconds))
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    if hours:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"
