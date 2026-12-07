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


# Encoder hardware yang dikenali (v0.1.5). QSV = Intel Quick Sync Video,
# NVENC = NVIDIA, AMF = AMD. Yang dipakai QuadVid saat ini hanya QSV,
# tapi deteksinya mencatat semuanya supaya log-nya informatif.
HW_ENCODERS: tuple[str, ...] = (
    "hevc_qsv", "h264_qsv", "av1_qsv",
    "hevc_nvenc", "h264_nvenc", "av1_nvenc",
    "hevc_amf", "h264_amf",
)

def parse_hw_encoders(encoders_text: str) -> dict[str, bool]:
    """Parse output `ffmpeg -encoders` jadi {nama_encoder: tersedia}.

    Murni string -> dict, supaya bisa dites tanpa ffmpeg beneran.
    Encoder yang tidak muncul di output dianggap tidak tersedia.
    """
    import re

    found: set[str] = set()
    # Format baris: " V..... libx264  ..." atau " V....D av1_qsv ...".
    # Kolom pertama V/A/S, lalu 5 karakter flag (titik atau huruf
    # seperti D/E), lalu spasi dan nama encoder.
    line_re = re.compile(r"^\s*[VAS].{5}\s+(\S+)\s")
    for line in (encoders_text or "").splitlines():
        match = line_re.match(line)
        if match:
            found.add(match.group(1))
    return {name: name in found for name in HW_ENCODERS}


def detect_hw_encoders(ffmpeg: str | None = None) -> dict[str, bool]:
    """Deteksi encoder hardware dari `ffmpeg -hide_banner -encoders`.

    Returns dict {nama: bool} untuk semua HW_ENCODERS. Kalau ffmpeg
    tidak ditemukan / perintah gagal, semua False (bukan exception) —
    pemanggil (GUI) tinggal menampilkan "tidak ditemukan".
    """
    try:
        exe = ffmpeg or find_ffmpeg()
        result = subprocess.run(
            [exe, "-hide_banner", "-encoders"],
            capture_output=True, text=True, timeout=15, **no_window_kwargs(),
        )
        if result.returncode != 0:
            return {name: False for name in HW_ENCODERS}
        return parse_hw_encoders(result.stdout or "")
    except Exception:  # noqa: BLE001 - deteksi gagal = tidak tersedia
        return {name: False for name in HW_ENCODERS}


def select_qsv_codec(available: dict[str, bool] | None) -> str | None:
    """Pilih encoder QSV yang bisa dipakai di mesin ini.

    Utamakan hevc_qsv (tetap H.265, file tetap kecil — didukung Intel
    HD generasi Skylake / HD 520 ke atas, termasuk i3 gen 11 Iris Xe).
    Fallback ke h264_qsv untuk Intel HD lama yang belum bisa HEVC.
    Return None kalau tidak ada QSV sama sekali (misal driver Intel
    belum terinstall / bukan GPU Intel).
    """
    available = available or {}
    if available.get("hevc_qsv"):
        return "hevc_qsv"
    if available.get("h264_qsv"):
        return "h264_qsv"
    return None


def estimate_output_bytes(
    total_seconds: float,
    video_bitrate_kbps: int = 5000,
    audio_bitrate_kbps: int = 128,
) -> int:
    """Perkiraan ukuran file hasil (byte) dari durasi total output.

    Default bitrate video 5000 kbps = yang terukur di export Sungai
    (bitrate=5047.1kbits/s di log ffmpeg), + audio AAC 128k. Ini
    perkiraan kasar untuk cek ruang disk — bukan janji ukuran persis.
    """
    if total_seconds <= 0:
        return 0
    total_kbps = int(video_bitrate_kbps) + int(audio_bitrate_kbps)
    return int(total_seconds * total_kbps * 1000 / 8)


def check_output_disk_space(
    output_dir: str | Path, needed_bytes: int
) -> tuple[bool, int, int]:
    """Cek ruang kosong di drive folder output.

    Returns (cukup, ruang_kosong_byte, butuh_byte). Kalau drive tidak
    bisa dicek (misal path belum ada / drive belum siap), kembalikan
    (True, -1, needed) supaya export tidak diblokir oleh cek yang
    gagal — pemanggil boleh lanjut dengan catatan di log.
    """
    try:
        usage = shutil.disk_usage(str(output_dir))
        return usage.free >= needed_bytes, int(usage.free), int(needed_bytes)
    except Exception:  # noqa: BLE001 - cek gagal = jangan blokir export
        return True, -1, int(needed_bytes)


def format_bytes_id(byte_count: int) -> str:
    """Byte -> '12,3 GB' / '850 MB' (format Indonesia, koma desimal)."""
    if byte_count < 0:
        return "-"
    if byte_count >= 1024 ** 3:
        return f"{byte_count / 1024 ** 3:,.1f} GB".replace(".", ",")
    if byte_count >= 1024 ** 2:
        return f"{byte_count / 1024 ** 2:,.1f} MB".replace(".", ",")
    return f"{byte_count} byte"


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
