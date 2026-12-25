---
name: photo-storytelling
description: Zařadí fotografie do příběhu, chrání jejich hlavní motiv, volí celoobrazovkový výřez jen když nic podstatného nezmizí, jinak celou fotku na decentním pozadí; jemný zoom/posun.
---
<!-- translation-of: SKILL.md sha256=cf23e8762a11ef090656f656b2558271d44401282fbb620fbf4634b2f6dddf68 -->
# photo-storytelling
## Postup (implementováno: studio/aspect.py photo_fit, render)
1. Fotek málo a jen silné; chronologicky k místu ve videu.
2. Hlavní motiv označ ve video-vision: `subject_box` [x0,y0,x1,y1] (0–1). `photo_fit` zvolí:
   - `fit: cover` + `crop_x/crop_y` jen když se motiv (+3 % okraj, i na konci zoomu) vejde a ořez nepřekročí
     limit formátu (16:9 40 %, 1:1 50 %, 9:16 70 %);
   - jinak `fit: blur` s `bg: blur_dark` (výchozí, decentní), `blur`, `neutral` (tmavě šedá) nebo `black`.
   Bez `subject_box` se nikdy neořezává. Review hlásí `photo_subject_cropped` (P2) a `photo_subject_unknown`.
3. Pohyb: `zoom` 0.03–0.06, volitelně `zoom_base` + `pan_x/pan_y` (−1…1, posun jen uvnitř okraje zoomu –
   nikdy neodhalí okraj); subpixelově, bez pulzování. Žádný umělý pohyb objektů, žádné generativní úpravy.
4. Na výšku focené snímky ve 16:9: blur/pad; ve 9:16 často cover s motivem.
