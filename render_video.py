"""
Modular editable builder for Envision SmartCap ATLAS TC3 pitch video.
Reads timeline.json + subtitles.json, generates/caches frame-exact 60fps segments
(800 samples/frame @ 48kHz), denoises + masters dialogue (-14 LUFS) + SFX + ducked music,
burns high-contrast subtitles LAST, and exports FCP7 XML + SRT + 1080p60 MP4 deliverables.
"""
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def run_cmd(cmd, desc="command"):
    res = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="ignore")
    if res.returncode != 0:
        raise RuntimeError(f"{desc} failed (rc={res.returncode}):\nCMD: {' '.join(cmd)}\nSTDERR:\n{res.stderr[-1500:]}")
    return res


def quantize_segments(cfg):
    fps = cfg["fps"]
    sr = cfg["sample_rate"]
    samples_per_frame = sr // fps  # 48000 / 60 = 800 exact samples/frame
    q_segs = []
    t_cursor_frames = 0
    for seg in cfg["segments"]:
        s = dict(seg)
        if s["source"] == "none":
            dur = float(s["duration"])
            n_frames = max(1, int(round(dur * fps)))
        else:
            raw_dur = float(s["out"]) - float(s["in"])
            n_frames = max(1, int(round(raw_dur * fps)))
            s["out"] = round(float(s["in"]) + n_frames / fps, 6)
        s["n_frames"] = n_frames
        s["exact_dur"] = n_frames / fps
        s["exact_samples"] = n_frames * samples_per_frame
        s["timeline_start_frame"] = t_cursor_frames
        s["timeline_start_sec"] = t_cursor_frames / fps
        t_cursor_frames += n_frames
        s["timeline_end_frame"] = t_cursor_frames
        s["timeline_end_sec"] = t_cursor_frames / fps
        q_segs.append(s)
    return q_segs, t_cursor_frames


def render_pip_mask_png(diameter, border_px, border_hex, out_path):
    """Generates anti-aliased circular alpha matte + border ring via 4x supersampling."""
    from PIL import Image, ImageDraw

    total = diameter + border_px * 2
    ss = 4
    S = total * ss
    hex_clean = border_hex.replace("0x", "").lstrip("#")
    border_col = tuple(int(hex_clean[i:i + 2], 16) for i in (0, 2, 4)) + (255,)

    ring = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    dr = ImageDraw.Draw(ring)
    dr.ellipse([0, 0, S - 1, S - 1], fill=border_col)
    inner_m = border_px * ss
    dr.ellipse([inner_m, inner_m, S - inner_m - 1, S - inner_m - 1], fill=(255, 255, 255, 0))
    ring.resize((total, total), Image.Resampling.LANCZOS).save(out_path)

    dm = diameter * ss
    mask = Image.new("L", (dm, dm), 0)
    ImageDraw.Draw(mask).ellipse([2, 2, dm - 3, dm - 3], fill=255)
    mask_path = out_path.replace("_ring.png", "_alpha.png")
    mask.resize((diameter, diameter), Image.Resampling.LANCZOS).save(mask_path)
    return out_path, mask_path


def resolve_path(p):
    return p if os.path.isabs(p) else os.path.join(BASE_DIR, p)


def render_video_segment(idx, seg, cfg, cache_dir, ring_png, alpha_png):
    fps = cfg["fps"]
    W, H = cfg["resolution"]
    out_v = os.path.join(cache_dir, f"v_{idx:02d}_{seg['id']}.mp4")
    n_frames = seg["n_frames"]
    mode = seg["mode"]

    if mode == "bg_only":
        bg_path = resolve_path(seg["bg_clip"])
        bg_in = float(seg.get("bg_in", 0.0))
        vf = (
            f"fps={fps},scale={W}:{H}:flags=lanczos,setsar=1,"
            f"trim=start_frame=0:end_frame={n_frames},setpts=PTS-STARTPTS"
        )
        run_cmd([
            "ffmpeg", "-y", "-ss", f"{bg_in:.5f}", "-i", bg_path, "-an",
            "-vf", vf, "-frames:v", str(n_frames),
            "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", out_v
        ], f"bg_only {seg['id']}")
        return out_v

    src_path = resolve_path(cfg["sources"][seg["source"]])
    t_in = float(seg["in"])

    if mode == "fullscreen":
        zoom = float(seg.get("zoom", 1.0))
        if zoom > 1.001:
            zw = int(round(W * zoom / 2) * 2)
            zh = int(round(H * zoom / 2) * 2)
            cx = (zw - W) // 2
            cy = int((zh - H) * 0.28)
            scale_crop = f"scale={zw}:{zh}:flags=lanczos,crop={W}:{H}:{cx}:{cy},"
        else:
            scale_crop = f"scale={W}:{H}:flags=lanczos,"
        vf = (
            f"fps={fps},{scale_crop}unsharp=3:3:0.35,setsar=1,"
            f"trim=start_frame=0:end_frame={n_frames},setpts=PTS-STARTPTS"
        )
        run_cmd([
            "ffmpeg", "-y", "-ss", f"{t_in:.5f}", "-i", src_path, "-an",
            "-vf", vf, "-frames:v", str(n_frames),
            "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", out_v
        ], f"fullscreen {seg['id']}")
        return out_v

    if mode == "pip_lr":
        bg_path = resolve_path(seg["bg_clip"])
        bg_in = float(seg.get("bg_in", 0.0))
        pip_d = cfg["pip"]["diameter_px"]
        border_px = cfg["pip"]["border_px"]
        hc = seg.get("head_crop_1080p", cfg["pip"]["head_crop_1080p"])
        rx = W - cfg["pip"]["margin_right_px"] - (pip_d + border_px * 2)
        ry = H - cfg["pip"]["margin_bottom_px"] - (pip_d + border_px * 2)

        fc = (
            f"[0:v]fps={fps},scale={W}:{H}:flags=lanczos,setsar=1,"
            f"trim=start_frame=0:end_frame={n_frames},setpts=PTS-STARTPTS[bg];"
            f"[1:v]fps={fps},scale={W}:{H}:flags=lanczos,unsharp=3:3:0.35,"
            f"crop={hc['w']}:{hc['h']}:{hc['x']}:{hc['y']},"
            f"scale={pip_d}:{pip_d}:flags=lanczos,format=rgba,"
            f"trim=start_frame=0:end_frame={n_frames},setpts=PTS-STARTPTS[face_sq];"
            f"[2:v]format=gray[alpha];"
            f"[face_sq][alpha]alphamerge[face_circ];"
            f"[bg][face_circ]overlay=x={rx + border_px}:y={ry + border_px}:shortest=1[with_face];"
            f"[with_face][3:v]overlay=x={rx}:y={ry}:shortest=1:format=auto,format=yuv420p[out]"
        )
        run_cmd([
            "ffmpeg", "-y",
            "-ss", f"{bg_in:.5f}", "-i", bg_path,
            "-ss", f"{t_in:.5f}", "-i", src_path,
            "-loop", "1", "-i", alpha_png,
            "-loop", "1", "-i", ring_png,
            "-filter_complex", fc, "-map", "[out]",
            "-an", "-frames:v", str(n_frames),
            "-c:v", "libx264", "-preset", "fast", "-crf", "15", "-pix_fmt", "yuv420p", out_v
        ], f"pip_lr {seg['id']}")
        return out_v

    raise ValueError(f"Unsupported mode: {mode}")


def fmt_ass_time(sec):
    cs = max(0, int(round(sec * 100)))
    h = cs // 360000
    m = (cs // 6000) % 60
    s = (cs // 100) % 60
    c = cs % 100
    return f"{h}:{m:02d}:{s:02d}.{c:02d}"


def fmt_srt_time(sec):
    ms = max(0, int(round(sec * 1000)))
    h = ms // 3600000
    m = (ms // 60000) % 60
    s = (ms // 1000) % 60
    r = ms % 1000
    return f"{h:02d}:{m:02d}:{s:02d},{r:03d}"


def build_subtitles_files(cfg, out_dir):
    sub_cfg = cfg.get("subtitles", {})
    if not sub_cfg.get("enabled", True):
        return None, None
    sub_json = os.path.join(BASE_DIR, sub_cfg.get("file", "subtitles.json"))
    with open(sub_json, encoding="utf-8") as f:
        cues = json.load(f)

    font = sub_cfg.get("font_name", "Segoe UI")
    fsize = int(sub_cfg.get("font_size", 52))
    pip_pad_r = cfg["pip"]["diameter_px"] + cfg["pip"]["border_px"] * 2 + cfg["pip"]["margin_right_px"] + 48

    ass_lines = [
        "[Script Info]",
        "ScriptType: v4.00+",
        "PlayResX: 1920",
        "PlayResY: 1080",
        "ScaledBorderAndShadow: yes",
        "WrapStyle: 2",
        "",
        "[V4+ Styles]",
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding",
        f"Style: Default,{font},{fsize},&H00FFFFFF,&H000000FF,&H1E1C1511,&H1E1C1511,-1,0,0,0,100,100,0,0,3,16,0,2,160,160,54,1",
        f"Style: PipLeft,{font},{fsize},&H00FFFFFF,&H000000FF,&H1E1C1511,&H1E1C1511,-1,0,0,0,100,100,0,0,3,16,0,2,150,{pip_pad_r},54,1",
        "",
        "[Events]",
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text",
    ]
    srt_blocks = []

    for i, c in enumerate(cues, start=1):
        st = float(c["start"])
        en = float(c["end"])
        raw_txt = c["text"].strip()
        ass_txt = raw_txt.replace("\n", r"\N")
        style = "PipLeft" if c.get("layout", "center") == "pip" else "Default"
        ass_lines.append(f"Dialogue: 0,{fmt_ass_time(st)},{fmt_ass_time(en)},{style},,0,0,0,,{ass_txt}")
        srt_blocks.append(f"{i}\n{fmt_srt_time(st)} --> {fmt_srt_time(en)}\n{raw_txt}\n")

    ass_path = os.path.join(out_dir, "subtitles.ass")
    srt_path = os.path.join(out_dir, "subtitles.srt")
    with open(ass_path, "w", encoding="utf-8") as f:
        f.write("\n".join(ass_lines) + "\n")
    with open(srt_path, "w", encoding="utf-8") as f:
        f.write("\n".join(srt_blocks))
    return ass_path, srt_path


def build_speech_track(q_segs, cfg, cache_dir):
    sr = cfg["sample_rate"]
    fade_s = cfg["audio"]["cut_fade_ms"] / 1000.0

    runs = []
    for s in q_segs:
        if s["source"] == "none":
            runs.append({"type": "silence", "samples": s["exact_samples"], "id": s["id"]})
            continue
        seg_gain = float(s.get("gain_db", 0.0))
        if (
            runs
            and runs[-1]["type"] == "speech"
            and runs[-1]["source"] == s["source"]
            and abs(seg_gain - runs[-1]["gain_db"]) < 0.05
            and abs(s["in"] - runs[-1]["out"]) < 0.025
        ):
            runs[-1]["out"] = s["out"]
            runs[-1]["samples"] += s["exact_samples"]
            runs[-1]["ids"].append(s["id"])
        else:
            runs.append({
                "type": "speech",
                "source": s["source"],
                "gain_db": seg_gain,
                "in": s["in"],
                "out": s["out"],
                "samples": s["exact_samples"],
                "ids": [s["id"]],
            })

    wav_parts = []
    for i, r in enumerate(runs):
        w_out = os.path.join(cache_dir, f"a_{i:02d}.wav")
        if r["type"] == "silence":
            dur = r["samples"] / sr
            run_cmd([
                "ffmpeg", "-y", "-f", "lavfi", "-i", f"anullsrc=r={sr}:cl=stereo",
                "-t", f"{dur:.6f}", "-c:a", "pcm_s16le", w_out
            ], f"silence {i}")
        else:
            dur = r["samples"] / sr
            src_path = resolve_path(cfg["sources"][r["source"]])
            fade_out_st = max(0.0, dur - fade_s)
            gain_filter = f"volume={r['gain_db']:.2f}dB," if abs(r.get("gain_db", 0.0)) > 0.05 else ""
            af = (
                f"aresample={sr}:async=1,"
                f"highpass=f=85,afftdn=nf=-22,{gain_filter}"
                f"afade=t=in:st=0:d={fade_s:.4f},"
                f"afade=t=out:st={fade_out_st:.6f}:d={fade_s:.4f},"
                f"apad=whole_len={r['samples']},atrim=0:{dur:.6f}"
            )
            run_cmd([
                "ffmpeg", "-y", "-ss", f"{r['in']:.5f}", "-i", src_path,
                "-vn", "-af", af, "-ac", "2", "-ar", str(sr), "-c:a", "pcm_s16le", w_out
            ], f"speech run {i}")
        wav_parts.append(w_out)

    concat_list = os.path.join(cache_dir, "audio_concat.txt")
    with open(concat_list, "w", encoding="utf-8") as f:
        for p in wav_parts:
            f.write(f"file '{p.replace(chr(92), '/')}'\n")

    raw_speech = os.path.join(cache_dir, "speech_raw.wav")
    run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_list, "-c:a", "pcm_s16le", raw_speech], "concat speech")

    I = cfg["audio"]["speech_target_lufs"]
    TP = cfg["audio"]["speech_true_peak"]
    p1 = subprocess.run([
        "ffmpeg", "-y", "-i", raw_speech,
        "-af", f"loudnorm=I={I}:TP={TP}:LRA=7:print_format=json", "-f", "null", "NUL"
    ], capture_output=True, text=True, encoding="utf-8", errors="ignore")
    m = re.search(r"\{[^{}]*\"input_i\"[^{}]*\}", p1.stderr, re.S)
    norm_speech = os.path.join(cache_dir, "speech_norm_14lufs.wav")
    if m:
        stats = json.loads(m.group(0))
        ln_filter = (
            f"loudnorm=I={I}:TP={TP}:LRA=7:linear=true:"
            f"measured_I={stats['input_i']}:measured_TP={stats['input_tp']}:"
            f"measured_LRA={stats['input_lra']}:measured_thresh={stats['input_thresh']}:"
            f"offset={stats['target_offset']}"
        )
    else:
        ln_filter = f"loudnorm=I={I}:TP={TP}:LRA=7"
    run_cmd(["ffmpeg", "-y", "-i", raw_speech, "-af", ln_filter, "-ar", str(sr), "-c:a", "pcm_s16le", norm_speech], "loudnorm pass 2")
    return norm_speech


def mix_final_audio(norm_speech, q_segs, total_frames, cfg, cache_dir):
    fps = cfg["fps"]
    sr = cfg["sample_rate"]
    total_dur = total_frames / fps
    music_db = cfg["audio"]["music_gain_db"]
    sfx_db = cfg["audio"]["sfx_gain_db"]
    outro_fade = cfg["audio"]["outro_fade_out_sec"]
    music_raw = cfg["sources"].get("music")
    music_path = resolve_path(music_raw) if music_raw else None
    has_music = bool(music_path and os.path.exists(music_path))

    sfx_items = []
    for s in q_segs:
        sfx_key = s.get("sfx")
        if sfx_key and sfx_key in cfg["sources"]:
            sfx_p = resolve_path(cfg["sources"][sfx_key])
            if os.path.exists(sfx_p):
                delay_ms = int(round(s["timeline_start_sec"] * 1000))
                sfx_items.append((sfx_p, delay_ms, float(s.get("sfx_gain_db", sfx_db))))
        for ex in s.get("extra_sfx", []):
            ex_key = ex.get("sfx")
            if ex_key and ex_key in cfg["sources"]:
                sfx_p = resolve_path(cfg["sources"][ex_key])
                if os.path.exists(sfx_p):
                    delay_ms = max(0, int(round((s["timeline_start_sec"] + float(ex.get("offset_sec", 0.0))) * 1000)))
                    sfx_items.append((sfx_p, delay_ms, float(ex.get("gain_db", sfx_db))))

    master_wav = os.path.join(cache_dir, "master_mix.wav")
    cmd = ["ffmpeg", "-y", "-i", norm_speech]
    idx_cursor = 1
    if has_music:
        cmd.extend(["-stream_loop", "-1", "-i", music_path])
        music_idx = idx_cursor
        idx_cursor += 1
    else:
        music_idx = None

    sfx_start_idx = idx_cursor
    for p, _, _ in sfx_items:
        cmd.extend(["-i", p])

    fc_parts = []
    fade_start = max(0.0, total_dur - outro_fade)
    if has_music:
        fc_parts.append(
            f"[{music_idx}:a]aresample={sr},loudnorm=I=-16:TP=-2:LRA=8,volume={music_db}dB,"
            f"atrim=0:{total_dur:.6f},asetpts=PTS-STARTPTS,afade=t=in:st=0:d=0.45,afade=t=out:st={fade_start:.4f}:d={outro_fade:.4f}[m_bed]"
        )
        fc_parts.append(f"[0:a]aresample={sr},atrim=0:{total_dur:.6f},asetpts=PTS-STARTPTS,asplit=2[sp_sc][sp_mix]")
        fc_parts.append(f"[m_bed][sp_sc]sidechaincompress=threshold=0.025:ratio=2.8:attack=35:release=320[m_duck]")
        base_inputs = "[sp_mix][m_duck]"
        n_base = 2
    else:
        fc_parts.append(f"[0:a]aresample={sr},atrim=0:{total_dur:.6f},asetpts=PTS-STARTPTS[sp_mix]")
        base_inputs = "[sp_mix]"
        n_base = 1

    sfx_labels = []
    for k, (_, d_ms, fx_db) in enumerate(sfx_items):
        in_idx = sfx_start_idx + k
        lbl = f"[fx{k}]"
        fc_parts.append(f"[{in_idx}:a]aresample={sr},volume={fx_db:.2f}dB,adelay={d_ms}|{d_ms}[fx{k}_d]")
        fc_parts.append(f"[fx{k}_d]apad=whole_dur={total_dur:.6f},atrim=0:{total_dur:.6f},asetpts=PTS-STARTPTS{lbl}")
        sfx_labels.append(lbl)

    mix_inputs = base_inputs + "".join(sfx_labels)
    n_mix = n_base + len(sfx_labels)
    fc_parts.append(
        f"{mix_inputs}amix=inputs={n_mix}:normalize=0:dropout_transition=0,"
        f"alimiter=limit=0.891:attack=5:release=50[aout]"
    )
    cmd.extend(["-filter_complex", ";".join(fc_parts), "-map", "[aout]", "-t", f"{total_dur:.6f}", "-ar", str(sr), "-c:a", "pcm_s16le", master_wav])
    run_cmd(cmd, "master audio mix")
    return master_wav


def main():
    timeline_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join(BASE_DIR, "timeline.json")
    with open(timeline_path, encoding="utf-8") as f:
        cfg = json.load(f)

    q_segs, total_frames = quantize_segments(cfg)
    fps = cfg["fps"]
    total_dur = total_frames / fps
    print(f"Timeline quantized: {len(q_segs)} segments, {total_frames} frames = {total_dur:.2f}s")
    assert total_dur <= cfg["max_duration_sec"], f"Duration {total_dur:.2f}s exceeds max {cfg['max_duration_sec']}s!"

    cache_dir = os.path.join(BASE_DIR, "cache")
    if os.path.exists(cache_dir):
        shutil.rmtree(cache_dir)
    os.makedirs(cache_dir, exist_ok=True)
    out_dir = os.path.join(BASE_DIR, "output")
    os.makedirs(out_dir, exist_ok=True)

    ring_png, alpha_png = render_pip_mask_png(
        cfg["pip"]["diameter_px"],
        cfg["pip"]["border_px"],
        cfg["pip"]["border_color"],
        os.path.join(cache_dir, "pip_ring.png"),
    )

    print("Rendering all video segments in parallel...")
    seg_videos = [None] * len(q_segs)
    with ThreadPoolExecutor(max_workers=4) as ex:
        futs = {ex.submit(render_video_segment, i, s, cfg, cache_dir, ring_png, alpha_png): i for i, s in enumerate(q_segs)}
        for fut, idx in ((f, futs[f]) for f in futs):
            seg_videos[idx] = fut.result()
            print(f"  done [{idx + 1}/{len(q_segs)}] {q_segs[idx]['id']} ({q_segs[idx]['exact_dur']:.2f}s)")

    v_list = os.path.join(cache_dir, "video_concat.txt")
    with open(v_list, "w", encoding="utf-8") as f:
        for vp in seg_videos:
            f.write(f"file '{vp.replace(chr(92), '/')}'\n")
    joined_video = os.path.join(cache_dir, "video_joined.mp4")
    run_cmd(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", v_list, "-c", "copy", joined_video], "concat video")

    print("Generating & checking subtitles (ASS + SRT)...")
    ass_path, srt_path = build_subtitles_files(cfg, out_dir)

    print("Building & loudness-normalizing denoised speech track (-14 LUFS)...")
    norm_speech = build_speech_track(q_segs, cfg, cache_dir)

    print("Mixing dialogue + SFX + ducked music...")
    master_wav = mix_final_audio(norm_speech, q_segs, total_frames, cfg, cache_dir)

    final_mp4 = os.path.join(out_dir, f"{cfg['project']}.mp4")
    print(f"Muxing final 1080p60 MP4 with burned subtitles -> {final_mp4}...")
    v_args = ["-i", joined_video, "-i", master_wav, "-map", "0:v:0", "-map", "1:a:0"]
    if ass_path:
        ass_esc = ass_path.replace("\\", "/").replace(":", "\\:")
        fonts_esc = r"C\:/Windows/Fonts"
        v_args.extend(["-vf", f"ass='{ass_esc}':fontsdir='{fonts_esc}'"])
    v_args.extend([
        "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-movflags", "+faststart",
        "-shortest", final_mp4
    ])
    run_cmd(["ffmpeg", "-y"] + v_args, "final mux")

    dl_dir = os.path.join(os.path.expanduser("~"), "Downloads", "envision pitch")
    if os.path.isdir(dl_dir):
        dl_copy = os.path.join(dl_dir, f"{cfg['project']}.mp4")
        shutil.copy2(final_mp4, dl_copy)
        old_srt = os.path.join(dl_dir, f"{cfg['project']}.srt")
        if os.path.exists(old_srt):
            os.remove(old_srt)
        if srt_path:
            # Keep distinct filename from MP4 so players like VLC don't auto-overlay external SRT over burned captions
            shutil.copy2(srt_path, os.path.join(dl_dir, "Envision_Full_Pitch_Subtitles.srt"))

    with open(os.path.join(BASE_DIR, "timeline_resolved.json"), "w", encoding="utf-8") as f:
        json.dump({"total_frames": total_frames, "total_dur": total_dur, "segments": q_segs, "config": cfg}, f, indent=2)

    import export_fcp7_xml
    export_fcp7_xml.main()

    print(f"SUCCESS: {final_mp4} ({os.path.getsize(final_mp4)/1024/1024:.2f} MB) | {total_dur:.2f}s @ {fps}fps")


if __name__ == "__main__":
    main()
