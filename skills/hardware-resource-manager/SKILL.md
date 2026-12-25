---
name: hardware-resource-manager
description: Detects HW, FFmpeg, QSV, disk and performance; chooses the processing profile and fallback.
---
# hardware-resource-manager
## Procedure
1. `powershell -ExecutionPolicy Bypass -File "{R}/doctor.ps1"` → `reports/hardware.json`.
2. Measured (i5-8500, 32 GB, UHD 630): 8K HEVC decode CPU ≈ 1× realtime, QSV ≈ 2.4×; static 360 shot ≈ 1–2 s
   of computation per 1 s, animated ≈ 3–12 s per 1 s; 40s 9:16 preview ≈ 2 min. One heavy ffmpeg process at a time.
3. Analyses run on small proxies (classification 96×54, maps 96×54 @ 4 fps, signatures 32×18) and are cached
   (`analysis/cache/`, key = fingerprint + algorithm version). Segment render cache = resume.
4. Output max. Full HD (16:9 1920×1080, 9:16 1080×1920, 1:1 1080×1080) – the validator rejects anything larger.
