"""Logika crop spasial + perintah export ffmpeg.

Ide inti (sudah disepakati dengan user):
- 1 video master, misal 10 menit, di-crop gambarnya jadi 4 bagian
  (grid 2x2: 2 atas + 2 bawah) atau 6 bagian (grid 3x2).
- Tiap crop jadi satu segmen dengan visual beda, lalu digabung
  berurutan jadi satu video panjang: 10 menit x 4 crop = 40 menit.
- Mirror (hflip) per segmen: segmen yang sama tapi di-mirror
  kelihatan beda, jadi durasi bisa jadi 2x.

Export dilakukan dalam SATU perintah ffmpeg (satu kali encode):
  split video -> crop tiap segmen -> scale -> hflip (kalau mirror)
  -> fps 30 -> concat. Audio: tiap segmen pakai audio penuh master
  (atrim 0:durasi), lalu concat audio juga. Jangan export per-segmen
  lalu gabung lagi, itu encode 2x dan kualitas turun.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

# Preset export: kunci -> lebar x tinggi output.
# 720p default untuk sumber FHD (crop 960x540 -> 1280x720 cuma 1,33x),
# FHD untuk sumber 4K (crop 1920x1080 pas, tanpa upscale).
EXPORT_PRESETS: dict[str, dict] = {
    "720p": {
        "label": "720p (1280x720) — disarankan kalau sumber FHD",
        "width": 1280,
        "height": 720,
    },
    "1080p": {
        "label": "FHD (1920x1080) — disarankan kalau sumber 4K",
        "width": 1920,
        "height": 1080,
    },
}

# Preset kecepatan export (v0.1.1): v0.1.0 selalu pakai libx265 preset
# medium CRF 23 di CPU — lambat (~0,3-0,6x realtime, masih 0% setelah
# 2 menit untuk output 40 menit). "cepat" sekarang jadi default GUI.
SPEED_PRESETS: dict[str, dict] = {
    "seimbang": {
        "label": "Seimbang — H.265, kualitas paling kecil",
        "codec": "libx265",
        "preset": "medium",
        "crf": 23,
    },
    "cepat": {
        "label": "Cepat — H.265 veryfast (disarankan)",
        "codec": "libx265",
        "preset": "veryfast",
        "crf": 24,
    },
    "paling_cepat": {
        "label": "Paling Cepat — H.264 veryfast, file lebih besar",
        "codec": "libx264",
        "preset": "veryfast",
        "crf": 23,
    },
    # v0.1.5 — Hardware Intel QuickSync (QSV). Encode dikerjakan GPU
    # Intel, bukan CPU: di laptop i3 gen 11 (Iris Xe/UHD) QSV HEVC
    # didukung, jadi preset ini seharusnya jauh lebih cepat dari
    # libx265 CPU (yang di export Sungai hanya 0,5-0,64x realtime).
    # PERHATIAN: encoder QSV TIDAK pakai -crf seperti libx265/libx264,
    # tapi -global_quality (1-51, makin kecil makin bagus; 24 setara
    # kira-kira CRF 24). QSV juga tidak butuh -pix_fmt yuv420p — ffmpeg
    # otomatis mengonversi ke format hardware (nv12) saat encode.
    # "hw": True menandai preset ini supaya build_export_command
    # memakai aturan QSV (global_quality, tanpa -crf/-pix_fmt).
    # Codec di sini adalah pilihan UTAMA (hevc_qsv); kalau GPU-nya
    # Intel HD lama yang belum bisa HEVC, GUI menggantinya ke h264_qsv
    # lewat argumen codec= di build_export_command.
    "hardware": {
        "label": "Hardware Intel QuickSync — H.265, paling cepat",
        "codec": "hevc_qsv",
        "preset": "veryfast",
        "global_quality": 24,
        "hw": True,
    },
}

# Nama tiap posisi crop, dibaca dari kiri ke kanan, atas ke bawah.
_NAMES_4 = ["Kiri Atas", "Kanan Atas", "Kiri Bawah", "Kanan Bawah"]
_NAMES_6 = [
    "Kiri Atas", "Tengah Atas", "Kanan Atas",
    "Kiri Bawah", "Tengah Bawah", "Kanan Bawah",
]


@dataclass
class CropSegment:
    """Satu segmen hasil crop: satu kotak dari grid + opsi mirror."""
    index: int  # 1-based, urutan di video hasil
    name: str  # misal "Kiri Atas"
    x: int
    y: int
    w: int
    h: int
    mirror: bool = False

    @property
    def label(self) -> str:
        return f"{self.name} (Mirror)" if self.mirror else self.name

    def to_dict(self) -> dict:
        return {
            "id": self.index, "name": self.name, "x": self.x, "y": self.y,
            "w": self.w, "h": self.h, "mirror": self.mirror,
        }


def crop_regions(width: int, height: int, grid: int) -> list[dict]:
    """Hitung kotak crop untuk grid 4 (2x2) atau 6 (3x2).

    Returns list dict {id, name, x, y, w, h}, urutan kiri->kanan,
    atas->bawah. Kolom/baris terakhir mengambil sisa pixel supaya
    lebar x tinggi total tetap sama persis dengan sumber walau
    resolusi tidak habis dibagi grid.
    """
    if grid == 4:
        cols, rows, names = 2, 2, _NAMES_4
    elif grid == 6:
        cols, rows, names = 3, 2, _NAMES_6
    else:
        raise ValueError("Grid harus 4 (2x2) atau 6 (3x2)")
    if width <= 0 or height <= 0:
        raise ValueError("Lebar dan tinggi video harus > 0")
    regions: list[dict] = []
    cell_w = width // cols
    cell_h = height // rows
    for row in range(rows):
        for col in range(cols):
            idx = row * cols + col
            x = col * cell_w
            y = row * cell_h
            # Kolom/baris terakhir: pakai sisa supaya tidak ada pixel hilang.
            w = width - x if col == cols - 1 else cell_w
            h = height - y if row == rows - 1 else cell_h
            regions.append({
                "id": idx + 1, "name": names[idx],
                "x": x, "y": y, "w": w, "h": h,
            })
    return regions


def segments_from_regions(regions: list[dict]) -> list[CropSegment]:
    """Bungkus hasil crop_regions() jadi daftar CropSegment."""
    return [
        CropSegment(
            index=r["id"], name=r["name"], x=r["x"], y=r["y"],
            w=r["w"], h=r["h"], mirror=False,
        )
        for r in regions
    ]


def _segment_fields(seg) -> tuple[str, int, int, int, int, bool]:
    """Terima CropSegment atau dict, kembalikan (name, x, y, w, h, mirror)."""
    if isinstance(seg, dict):
        return (
            str(seg.get("name", "?")), int(seg["x"]), int(seg["y"]),
            int(seg["w"]), int(seg["h"]), bool(seg.get("mirror", False)),
        )
    return seg.name, seg.x, seg.y, seg.w, seg.h, bool(seg.mirror)


def build_filter_complex(
    segments: list,
    duration: float,
    preset: str = "720p",
    has_audio: bool = True,
) -> str:
    """Filter graph ffmpeg untuk crop + mirror + concat semua segmen.

    Video: [0:v]split=N, tiap cabang crop -> scale lanczos ->
    unsharp tipis -> hflip (kalau mirror) -> fps 30 -> concat.
    Audio: [0:a]asplit=N, tiap cabang atrim 0:durasi (audio penuh
    master diulang tiap segmen) -> concat bareng videonya.
    """
    if not segments:
        raise ValueError("Tidak ada segmen untuk di-export")
    if duration <= 0:
        raise ValueError("Durasi video master harus > 0")
    if preset not in EXPORT_PRESETS:
        raise ValueError(f"Preset tidak dikenal: {preset!r} (pilih 720p / 1080p)")
    out_w = EXPORT_PRESETS[preset]["width"]
    out_h = EXPORT_PRESETS[preset]["height"]
    n = len(segments)

    parts: list[str] = []
    # --- video ---
    parts.append(f"[0:v]split={n}" + "".join(f"[v{i}]" for i in range(n)))
    video_labels: list[str] = []
    for i, seg in enumerate(segments):
        _name, x, y, w, h, mirror = _segment_fields(seg)
        # Urutan filter: crop -> scale (lanczos) -> unsharp tipis ->
        # hflip (kalau mirror) -> fps 30 -> format + settb.
        chain = (
            f"[v{i}]crop={w}:{h}:{x}:{y},"
            f"scale={out_w}:{out_h}:flags=lanczos,"
            f"unsharp=5:5:0.5"
        )
        if mirror:
            chain += ",hflip"
        chain += ",fps=30,format=yuv420p,settb=AVTB"
        parts.append(chain + f"[vout{i}]")
        video_labels.append(f"[vout{i}]")

    # --- audio (tiap segmen = audio penuh master) ---
    audio_labels: list[str] = []
    if has_audio:
        parts.append(f"[0:a]asplit={n}" + "".join(f"[a{i}]" for i in range(n)))
        for i in range(n):
            parts.append(
                f"[a{i}]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS[aout{i}]"
            )
            audio_labels.append(f"[aout{i}]")

    # --- concat: video+audio tiap segmen berurutan ---
    concat_inputs = ""
    for i in range(n):
        concat_inputs += video_labels[i]
        if has_audio:
            concat_inputs += audio_labels[i]
    if has_audio:
        parts.append(f"{concat_inputs}concat=n={n}:v=1:a=1[v][a]")
    else:
        parts.append(f"{concat_inputs}concat=n={n}:v=1:a=0[v]")
    return ";".join(parts)


def build_export_command(
    ffmpeg: str,
    input_path: str | Path,
    segments: list,
    duration: float,
    preset: str = "720p",
    output_path: str | Path = "output.mp4",
    has_audio: bool = True,
    crf: int | None = None,
    speed: str = "cepat",
    codec: str | None = None,
) -> list[str]:
    """Perintah ffmpeg lengkap (list, siap untuk subprocess).

    Satu perintah, satu kali encode: codec/preset/kualitas diambil
    dari SPEED_PRESETS[speed] (default "cepat": libx265 veryfast
    CRF 24), audio AAC 128k, 30fps, +faststart supaya bisa langsung
    diputar. Argumen crf eksplisit (kalau diisi) menimpa CRF preset.
    Argumen codec eksplisit menimpa codec preset — dipakai preset
    "hardware" untuk fallback hevc_qsv -> h264_qsv di GPU lama
    (kualitas tetap -global_quality dari preset, bukan -crf).

    Aturan kualitas per jenis preset:
    - CPU (libx265/libx264): -crf <nilai>.
    - Hardware QSV (hevc_qsv/h264_qsv): -global_quality <nilai>,
      TANPA -crf dan TANPA -pix_fmt (ffmpeg mengonversi otomatis
      ke format hardware nv12).
    """
    if speed not in SPEED_PRESETS:
        raise ValueError(
            f"Kecepatan export tidak dikenal: {speed!r} "
            f"(pilih {', '.join(SPEED_PRESETS)})"
        )
    speed_cfg = SPEED_PRESETS[speed]
    codec = speed_cfg["codec"] if codec is None else codec
    ffmpeg_preset = speed_cfg["preset"]
    is_hw = bool(speed_cfg.get("hw"))
    filter_complex = build_filter_complex(segments, duration, preset, has_audio)
    cmd: list[str] = [
        ffmpeg, "-y",
        "-i", str(input_path),
        "-filter_complex", filter_complex,
        "-map", "[v]",
    ]
    if has_audio:
        cmd += ["-map", "[a]"]
    cmd += ["-c:v", codec, "-preset", ffmpeg_preset]
    if is_hw:
        # QSV: kualitas lewat -global_quality, bukan -crf.
        quality = speed_cfg.get("global_quality", 24)
        cmd += ["-global_quality", str(quality)]
    else:
        crf_val = speed_cfg["crf"] if crf is None else crf
        cmd += ["-crf", str(crf_val), "-pix_fmt", "yuv420p"]
    if has_audio:
        cmd += ["-c:a", "aac", "-b:a", "128k"]
    cmd += ["-movflags", "+faststart", str(output_path)]
    return cmd


def total_duration(duration: float, segments: list) -> float:
    """Durasi video hasil = durasi master x jumlah segmen."""
    return float(duration) * len(segments)
