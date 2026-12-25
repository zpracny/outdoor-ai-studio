---
name: hardware-resource-manager
description: Detekuje HW, FFmpeg, QSV, disk a výkon; volí profil zpracování a fallback.
---
<!-- translation-of: SKILL.md sha256=fd41dc28c7b265fb999b8e999c37ee2986aa1b10ee8c0150acec8b06e31c6e29 -->
# hardware-resource-manager
## Postup
1. `powershell -ExecutionPolicy Bypass -File "{R}/doctor.ps1"` → `reports/hardware.json`.
2. Naměřeno (i5-8500, 32 GB, UHD 630): 8K HEVC decode CPU ≈ 1× realtime, QSV ≈ 2,4×; statický 360 záběr ≈ 1–2 s
   výpočtu na 1 s, animovaný ≈ 3–12 s na 1 s; 40s náhled 9:16 ≈ 2 min. Jeden těžký ffmpeg proces najednou.
3. Analýzy běží na malých proxy (klasifikace 96×54, mapy 96×54 @ 4 fps, podpisy 32×18) a cachují se
   (`analysis/cache/`, klíč = fingerprint + verze algoritmu). Render segmentů cache = resume.
4. Výstup max. Full HD (16:9 1920×1080, 9:16 1080×1920, 1:1 1080×1080) – validátor větší odmítne.
