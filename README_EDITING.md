# Envision SmartCap — Editable Pitch Video Project (`D:\envision_pitch_video`)

Everything here is modular, frame-locked (`60 fps`, `48 kHz` = `800 samples/frame`), and editable for both code rebuilds and NLEs (Premiere Pro / DaVinci Resolve / CapCut). Total output stays strictly within the `60–90 second` hackathon pitch window.

## Quick Edits
1. **Change cuts, zoom, PiP/Fullscreen mode, music or SFX (`timeline.json`):**
   - Adjust `"in"` / `"out"` seconds on any segment or switch `"mode"` between `"fullscreen"` and `"pip_lr"`.
   - Set `"sources.music": null` or adjust `"audio.music_gain_db"` to mute/change background music.
   - Use `"extra_sfx": [{"sfx": "...", "offset_sec": ...}]` on any segment for timed snap/unsnap/shutter SFX cues, or `"gain_db"` to balance mic vs speaker volume across sources.
2. **Edit subtitles (`subtitles.json`):**
   - Change any caption text, `"start"` / `"end"` seconds, or `"layout"` (`"center"` vs `"pip"`).
   - Also exports `output/subtitles.srt` + `Envision_Full_Pitch_Subtitles.srt`.
3. **Edit motion graphics cards (`scenes/*.html`):**
   ```powershell
   & "C:\Program Files\Python310\python.EXE" D:\envision_pitch_video\scripts\build_motion_assets.py
   ```
4. **Rebuild MP4 + Subtitles + FCP7 XML in one command:**
   ```powershell
   & "C:\Program Files\Python310\python.EXE" D:\envision_pitch_video\render_video.py
   ```

## Open in Premiere Pro / DaVinci Resolve / CapCut
- Import `Envision_Full_Pitch_1080p60_Edit.xml` (`V1` Graphics/Hardware, `V2` Speaker A-roll, `A1` Dialogue, `A2` SFX, `A3` Music).
- Import `output/subtitles.srt` if you want editable NLE caption tracks.
