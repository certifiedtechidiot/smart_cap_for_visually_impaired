"""
Exports Final Cut Pro 7 XML (Envision_Opening_Edit.xml) from timeline_resolved.json
so the entire edit (V1 visuals, V2 A-roll, A1 dialogue, A2 SFX, A3 music) can be tweaked
directly inside DaVinci Resolve, Adobe Premiere Pro, or CapCut.
"""
import json
import os
import urllib.parse
import xml.etree.ElementTree as ET
from xml.dom import minidom

BASE_DIR = os.path.dirname(os.path.abspath(__file__))


def pathurl(p):
    p_full = p if os.path.isabs(p) else os.path.join(BASE_DIR, p)
    p_abs = os.path.abspath(p_full).replace("\\", "/")
    return "file://localhost/" + urllib.parse.quote(p_abs, safe="/:")


def add_clipitem(track, idx, name, file_id, file_path, file_dur_frames, fps, start_f, end_f, in_f, out_f, is_audio=False):
    ci = ET.SubElement(track, "clipitem", id=f"{'a' if is_audio else 'v'}clip-{idx}")
    ET.SubElement(ci, "name").text = name
    ET.SubElement(ci, "duration").text = str(file_dur_frames)
    rate = ET.SubElement(ci, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"
    ET.SubElement(ci, "start").text = str(start_f)
    ET.SubElement(ci, "end").text = str(end_f)
    ET.SubElement(ci, "in").text = str(in_f)
    ET.SubElement(ci, "out").text = str(out_f)

    f_el = ET.SubElement(ci, "file", id=file_id)
    ET.SubElement(f_el, "name").text = os.path.basename(file_path)
    ET.SubElement(f_el, "pathurl").text = pathurl(file_path)
    fr = ET.SubElement(f_el, "rate")
    ET.SubElement(fr, "timebase").text = str(fps)
    ET.SubElement(fr, "ntsc").text = "FALSE"
    ET.SubElement(f_el, "duration").text = str(file_dur_frames)
    media = ET.SubElement(f_el, "media")
    if not is_audio:
        v = ET.SubElement(media, "video")
        sc = ET.SubElement(v, "samplecharacteristics")
        ET.SubElement(sc, "width").text = "1920"
        ET.SubElement(sc, "height").text = "1080"
    a = ET.SubElement(media, "audio")
    ET.SubElement(a, "channelcount").text = "2"
    return ci


def main():
    res_path = os.path.join(BASE_DIR, "timeline_resolved.json")
    with open(res_path, encoding="utf-8") as f:
        data = json.load(f)

    cfg = data["config"]
    segs = data["segments"]
    total_frames = int(data["total_frames"])
    fps = int(cfg["fps"])

    xmeml = ET.Element("xmeml", version="4")
    seq = ET.SubElement(xmeml, "sequence", id="seq-envision-opening")
    ET.SubElement(seq, "name").text = cfg["project"]
    ET.SubElement(seq, "duration").text = str(total_frames)
    rate = ET.SubElement(seq, "rate")
    ET.SubElement(rate, "timebase").text = str(fps)
    ET.SubElement(rate, "ntsc").text = "FALSE"

    media = ET.SubElement(seq, "media")
    video = ET.SubElement(media, "video")
    fmt = ET.SubElement(video, "format")
    vsc = ET.SubElement(fmt, "samplecharacteristics")
    ET.SubElement(vsc, "width").text = "1920"
    ET.SubElement(vsc, "height").text = "1080"

    v1_bg = ET.SubElement(video, "track")
    v2_aroll = ET.SubElement(video, "track")

    audio = ET.SubElement(media, "audio")
    a1_voice = ET.SubElement(audio, "track")
    a2_sfx = ET.SubElement(audio, "track")
    a3_music = ET.SubElement(audio, "track")

    file_counter = {}

    def fid(path):
        if path not in file_counter:
            file_counter[path] = f"file-{len(file_counter) + 1}"
        return file_counter[path]

    clip_idx = 1
    for s in segs:
        st_f = s["timeline_start_frame"]
        en_f = s["timeline_end_frame"]
        n_f = s["n_frames"]

        if s.get("bg_clip"):
            bg_p = os.path.join(BASE_DIR, s["bg_clip"])
            bg_in_f = int(round(float(s.get("bg_in", 0.0)) * fps))
            add_clipitem(v1_bg, clip_idx, s["label"] + " (Visual)", fid(bg_p), bg_p, bg_in_f + n_f + 300, fps, st_f, en_f, bg_in_f, bg_in_f + n_f, is_audio=False)
            clip_idx += 1

        if s["source"] != "none":
            src_p = cfg["sources"][s["source"]]
            in_f = int(round(float(s["in"]) * fps))
            add_clipitem(v2_aroll, clip_idx, f"{s['label']} [{s['mode']}]", fid(src_p), src_p, in_f + n_f + 600, fps, st_f, en_f, in_f, in_f + n_f, is_audio=False)
            clip_idx += 1
            add_clipitem(a1_voice, clip_idx, s["label"] + " (Voice)", fid(src_p), src_p, in_f + n_f + 600, fps, st_f, en_f, in_f, in_f + n_f, is_audio=True)
            clip_idx += 1

        if s.get("sfx") and s["sfx"] in cfg["sources"]:
            sfx_p = cfg["sources"][s["sfx"]]
            add_clipitem(a2_sfx, clip_idx, s["sfx"], fid(sfx_p), sfx_p, 120, fps, st_f, min(en_f, st_f + 60), 0, min(n_f, 60), is_audio=True)
            clip_idx += 1
        for ex in s.get("extra_sfx", []):
            if ex.get("sfx") and ex["sfx"] in cfg["sources"]:
                sfx_p = cfg["sources"][ex["sfx"]]
                ex_f = st_f + int(round(float(ex.get("offset_sec", 0.0)) * fps))
                add_clipitem(a2_sfx, clip_idx, ex["sfx"], fid(sfx_p), sfx_p, 120, fps, ex_f, min(total_frames, ex_f + 60), 0, 60, is_audio=True)
                clip_idx += 1

    music_p = cfg["sources"].get("music")
    if music_p and os.path.exists(music_p):
        add_clipitem(a3_music, clip_idx, os.path.basename(music_p), fid(music_p), music_p, total_frames, fps, 0, total_frames, 0, total_frames, is_audio=True)

    raw_xml = ET.tostring(xmeml, encoding="utf-8")
    pretty = minidom.parseString(raw_xml).toprettyxml(indent="  ")
    pretty = pretty.replace('<?xml version="1.0" ?>', '<?xml version="1.0" encoding="UTF-8"?>\n<!DOCTYPE xmeml>')
    xml_out = os.path.join(BASE_DIR, f"{cfg['project']}_Edit.xml")
    with open(xml_out, "w", encoding="utf-8") as f:
        f.write(pretty)
    print(f"Wrote FCP7 XML: {xml_out}")


if __name__ == "__main__":
    main()
