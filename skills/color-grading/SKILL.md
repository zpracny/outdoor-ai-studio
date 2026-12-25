---
name: color-grading
description: Unifies the exposure, contrast and colors of shots and photos naturally, without stylization.
---
# color-grading
## Procedure
1. Measure the shots (signalstats YAVG/YLOW/YHIGH/SATAVG on middle frames) and find outliers (blown highlights, washed-out, dark photos).
2. Per-clip correction `grade: {brightness, contrast, saturation, gamma}` (render: ffmpeg eq; the validator allows
   brightness ±0.15, contrast 0.8–1.25, saturation 0.7–1.3, gamma 0.8–1.25). It is recommended to stick to smaller values
   (brightness ±0.05, saturation 0.9–1.25) and to verify that the landscape stays natural.
3. After rendering, measure again (the brightness spread should decrease) and inspect the adjacent shots.
