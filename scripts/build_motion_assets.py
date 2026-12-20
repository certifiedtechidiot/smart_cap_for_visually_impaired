import os
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from playwright.sync_api import sync_playwright

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

SPECS = [
    ("scene_01_problem_2_2b.html", "01_problem_2_2b.mp4", 4.5),
    ("scene_02_tc3_statement.html", "02_tc3_statement.mp4", 4.0),
    ("scene_03_smartcap_reveal.html", "03_smartcap_reveal.mp4", 4.0),
    ("scene_04_single_button.html", "04_single_button.mp4", 5.0),
    ("scene_05_modes_overview.html", "05_modes_overview.mp4", 16.5),
    ("scene_06_live_scenario.html", "06_live_scenario.mp4", 13.0),
    ("scene_07_detachable_snap.html", "07_detachable_snap.mp4", 10.5),
]


def render_one(item):
    html_name, out_name, dur = item
    t0 = time.time()
    fps = 60
    n_frames = int(round(dur * fps))
    url = "file:///" + os.path.join(BASE_DIR, "scenes", html_name).replace("\\", "/")
    out_dir = os.path.join(BASE_DIR, "assets", "generated")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, out_name)

    ff = subprocess.Popen(
        [
            "ffmpeg", "-y", "-nostats", "-loglevel", "error",
            "-f", "image2pipe", "-vcodec", "mjpeg", "-framerate", str(fps), "-i", "-",
            "-c:v", "libx264", "-preset", "fast", "-crf", "16", "-pix_fmt", "yuv420p",
            "-r", str(fps), out_path,
        ],
        stdin=subprocess.PIPE,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.PIPE,
    )

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
        page.goto(url, wait_until="networkidle", timeout=25000)
        page.evaluate("() => document.fonts.ready")
        # Verify at least primary sans font is ready (fallback-safe)
        fonts_ok = page.evaluate("() => document.fonts.status === 'loaded'")
        if not fonts_ok:
            raise RuntimeError(f"Fonts did not finish loading for {html_name}")
        for i in range(n_frames):
            t = i / fps
            page.evaluate(f"window.__setTime({t:.5f})")
            jpg = page.screenshot(type="jpeg", quality=95)
            ff.stdin.write(jpg)
            if i == int(n_frames * 0.55):
                snap = os.path.join(BASE_DIR, "scratch_snippets", out_name + "_mid.jpg")
                with open(snap, "wb") as jf:
                    jf.write(jpg)
        browser.close()

    ff.stdin.close()
    err = ff.stderr.read().decode("utf-8", errors="ignore")
    rc = ff.wait()
    if rc != 0:
        raise RuntimeError(f"ffmpeg failed on {out_name}: {err}")
    return f"{out_name}: {n_frames}f ({dur:.1f}s @ 60fps) in {time.time()-t0:.1f}s"


def main():
    os.makedirs(os.path.join(BASE_DIR, "scratch_snippets"), exist_ok=True)
    with ThreadPoolExecutor(max_workers=3) as ex:
        for res in ex.map(render_one, SPECS):
            print(res, flush=True)


if __name__ == "__main__":
    main()
