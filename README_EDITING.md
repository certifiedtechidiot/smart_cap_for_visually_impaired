# Envision SmartCap — Editable Opening Pitch Project (`D:\envision_pitch_video`)

Everything here is modular, frame-locked (`60 fps`, `48 kHz` = `800 samples/frame`), and editable for both code rebuilds and NLEs (Premiere Pro / DaVinci Resolve / CapCut).

## Quick Edits
1. **Change cuts, zoom, PiP/Fullscreen mode, music or SFX (`timeline.json`):**
   - Adjust `"in"` / `"out"` seconds on any segment or switch `"mode"` between `"fullscreen"` and `"pip_lr"`.
   - Set `"sources.music": null` or adjust `"audio.music_gain_db"` to mute/change background music.
   - To add Part 2 (**Working Demo**), drop the demo clip path under `"sources"` and append new segment objects to `"segments"` (keep total duration strictly between `60s` and `90s`!).
2. **Edit subtitles (`subtitles.json`):**
   - Change any caption text, `"start"` / `"end"` seconds, or `"layout"` (`"center"` vs `"pip"`).
   - Also exports `output/subtitles.srt` + `Envision_Opening_Subtitles.srt`.
3. **Edit motion graphics cards (`scenes/*.html`):**
   ```powershell
   & "C:\Program Files\Python310\python.EXE" D:\envision_pitch_video\scripts\build_motion_assets.py
   ```
4. **Rebuild MP4 + Subtitles + FCP7 XML in one command:**
   ```powershell
   & "C:\Program Files\Python310\python.EXE" D:\envision_pitch_video\render_video.py
   ```

## Open in Premiere Pro / DaVinci Resolve / CapCut
- Import `Envision_Opening_Edit.xml` (`V1` Graphics/Hardware, `V2` Speaker A-roll, `A1` Dialogue, `A2` SFX, `A3` Music).
- Import `output/subtitles.srt` if you want editable NLE caption tracks.
