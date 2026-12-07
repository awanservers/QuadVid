# QuadVid v0.1.6

Aplikasi Windows ringan untuk **crop spasial 1 video master jadi video panjang**,
pakai ffmpeg. Bukan gabung banyak video, bukan potong waktu.

## Cara kerja

1. Pilih 1 video master, misal 10 menit.
2. Gambarnya di-crop jadi **4 bagian (grid 2x2: 2 atas + 2 bawah)** atau
   **6 bagian (grid 3x2)**. Tiap crop jadi segmen dengan visual beda.
3. Segmen digabung berurutan jadi satu video panjang:
   10 menit x 4 crop = **40 menit**, x 6 crop = **60 menit**.
4. Tiap segmen bisa di-**mirror** (hflip) supaya kelihatan beda dan
   durasi jadi 2x. Segmen juga bisa diduplikat / diurutkan ulang.

Export dilakukan dalam **satu perintah ffmpeg, satu kali encode**
(crop → scale lanczos + unsharp tipis → hflip kalau mirror → fps 30 →
concat), supaya kualitas tidak turun dan file tetap kecil.

## Export

- Preset: **720p (1280x720)** atau **FHD (1920x1080)**, 30fps, audio
  AAC 128k.
- Kecepatan export (baru di v0.1.1, karena v0.1.0 lambat — masih 0%
  setelah 2 menit untuk output 40 menit):
  - **Seimbang** — H.265 (libx265) preset medium, CRF 23. Paling kecil
    filenya, paling lambat (~0,3-0,6x realtime di CPU).
  - **Cepat (disarankan)** — H.265 (libx265) preset veryfast, CRF 24.
    2-3x lebih cepat dari Seimbang, file cuma sedikit lebih besar.
  - **Paling Cepat** — H.264 (libx264) preset veryfast, CRF 23.
    Paling cepat, tapi file lebih besar dari H.265.
  - **Hardware Intel QuickSync** — H.265 (hevc_qsv) preset veryfast,
    kualitas Q24. Encode dikerjakan GPU Intel, bukan CPU — di laptop
    i3 gen 11 (Iris Xe/UHD) ini seharusnya jauh lebih cepat dari
    libx265 CPU (yang di export Sungai hanya 0,5-0,64x realtime,
    ETA ~38 menit; perkiraan kasar QSV 2-5x lebih cepat, jadi
    ~10-15 menit — perkiraan, bukan hasil ukur). QSV pakai
    `-global_quality`, bukan `-crf`. Kalau GPU-nya Intel HD lama
    yang belum bisa HEVC, otomatis fallback ke H.264 QSV
    (h264_qsv). Aplikasi mendeteksi encoder yang tersedia dari
    `ffmpeg -encoders` saat startup dan menampilkannya di halaman 3;
    kalau QuickSync tidak ditemukan, export dibatalkan dengan dialog
    yang jelas ("coba update driver Intel Graphics, atau pakai
    preset Paling Cepat"). Default kecepatan tetap **Cepat (CPU)** —
    preset hardware hanya dipilih user secara sadar.
  Selama export, halaman Proses menampilkan kecepatan (misal 1,2x)
  dan perkiraan waktu selesai (ETA).
- Saran otomatis dari resolusi sumber (ffprobe):
  - Sumber FHD (1920x1080) → saran **720p**. Crop 960x540 di-upscale
    ke 1280x720 cuma 1,33x, jadi lebih tajam, file lebih kecil.
  - Sumber 4K (3840x2160) → saran **FHD**. Tiap crop pas 1920x1080,
    tanpa upscale, tajam utuh.

## Wizard

1. **Pilih Video** — file master + info (resolusi, durasi, fps, codec,
   ukuran, saran export).
2. **Pengaturan Crop** — combo grid 4 / 6, tabel segmen (nama crop,
   centang mirror, durasi), tombol Duplikat / Naik / Turun / Hapus.
3. **Lokasi Simpan** — folder output (default kosong, user pilih
   sendiri), preset export 720p / FHD.
4. **Proses** — progress, persen, log export.

## Menjalankan

```bash
pip install -r requirements.txt
python main.py
```

Butuh ffmpeg + ffprobe di PATH (di Windows ikut dibundel di exe).

## Tes

```bash
pip install pytest
python -m pytest tests/ -v -m "not ffmpeg"   # logika + smoke test GUI
python -m pytest tests/ -v -m ffmpeg          # end-to-end (butuh ffmpeg)
```

## Build Windows (GitHub Actions)

Push tag `v0.1.6` → workflow build exe `QuadVid-v0.1.6.exe`
(PyInstaller --onefile --windowed, ffmpeg dibundel).

## Changelog singkat

- **v0.1.6** — Perbaikan build v0.1.5 yang gagal di CI Windows
  (langkah "Run tests"): tes cek ruang disk memakai path `"/tmp"`
  yang tidak ada di Windows runner (C:\tmp tidak ada), sehingga
  `disk_usage` gagal dan tesnya gagal. Sekarang tes memakai
  `tmp_path` (folder beneran di semua OS). Isi v0.1.5 (preset
  hardware QuickSync + pelaporan error) tidak berubah.
- **v0.1.5** — Preset hardware **Intel QuickSync** (hevc_qsv utama,
  fallback h264_qsv untuk Intel HD lama, pakai `-global_quality`
  bukan `-crf`) + deteksi encoder dari `ffmpeg -encoders` saat
  startup (status tampil di halaman 3 dan Log) + dialog jelas kalau
  QuickSync tidak ditemukan. Juga perbaikan pelaporan error export:
  dialog gagal sekarang menampilkan baris error asli dari stderr
  (bukan cuma ringkasan x265 + "Conversion failed!"), stderr ffmpeg
  lengkap disimpan ke file `<nama_output>.ffmpeg.log` di samping
  hasil export, dan ruang disk drive output dicek SEBELUM export
  dimulai (perkiraan ukuran dari durasi total). Latar belakang:
  export Sungai di v0.1.3 gagal setelah 2 mnt 16 dtk dengan kode
  4294967284 (-12) tanpa penyebab yang kelihatan — user sudah
  memastikan bukan karena menekan Batalkan/tutup app dan bukan
  karena disk penuh (sisa D: 30 GB), jadi penyebab pastinya masih
  belum diketahui; perbaikan ini supaya kegagalan berikutnya bisa
  didiagnosis dari log lengkapnya. Jalur Batalkan sudah diaudit:
  menekan Batalkan memicu `cancelled`, bukan `failed` (cek
  `_stopped` sebelum raise) — jadi dialog gagal itu kegagalan asli.
- **v0.1.4** — Konfirmasi sebelum menutup aplikasi: kalau tombol close
  (X) tidak sengaja kepencet, muncul dialog dulu. Saat export sedang
  berjalan: "Export sedang berjalan — menutup akan membatalkan export"
  dengan tombol [Lanjutkan Export] (aman, default) vs [Tutup &
  Batalkan Export]. Kalau ada video dipilih tapi belum export: "Tutup
  QuadVid? Pengaturan crop yang belum diexport akan hilang" dengan
  tombol [Tetap di Aplikasi] vs [Tutup Aplikasi]. Kalau aplikasi masih
  kosong: tutup langsung tanpa dialog. Setelah user mengiyakan tutup
  saat export berjalan, ffmpeg tetap dimatikan bersih seperti v0.1.3.
- **v0.1.3** — Perbaikan bug persen export yang diam di 0%: progress
  ffmpeg sekarang dibaca line-by-line dengan `readline()` (bufsize=1)
  dan stderr dikuras di thread terpisah, jadi persen bergerak selama
  export berjalan. Persen juga dihitung dari `out_time_us`
  (mikrodetik) — sebelumnya rumus memakai `out_time_ms` yang di
  ffmpeg 8/9 ternyata juga berisi mikrodetik, jadi persen langsung
  melonjak ke 99. Ditambah tombol "Batalkan Export" dan closeEvent
  yang bersih: menutup app saat export berjalan mematikan ffmpeg
  (sebelumnya ffmpeg jadi proses yatim dan CPU 100%).
- **v0.1.2** — Perbaikan UX halaman Export: sebelum tombol Mulai Export
  ditekan, persen dan progress bar disembunyikan (dulu tampil "0%"
  sejak awal, dikira export sudah jalan tapi macet). Persen baru
  muncul saat export benar-benar dimulai. Tombol Mulai Export yang
  nonaktif juga dibuat lebih jelas redup/abu-abu. Saat export sedang
  berjalan, ada ikon spinner yang berputar di samping kiri angka
  persen (karakter ◐◑◒◓, 28pt warna cyan, lebar tetap 40px supaya
  layout tidak loncat, ganti frame tiap 150ms); spinner hanya tampil
  saat mengekspor, dan berhenti + disembunyikan saat selesai/gagal.
- **v0.1.1** — Preset kecepatan export (Seimbang / Cepat / Paling Cepat)
  + tampilan kecepatan dan ETA di halaman Proses.
- **v0.1.0** — Rilis pertama: crop 4/6 + mirror, export 720p/FHD H.265.

## Rencana berikutnya (belum di v0.1)

Overlay, tambah musik (download YouTube via yt-dlp), spectrum,
overlay debu, acak metadata.
