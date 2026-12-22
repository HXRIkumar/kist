"""Film the page while it replays a recorded call, and put the call's sound under it.

    uv run --with playwright python scripts/demo_video.py en wife --out docs/demo.mp4

The page must be running on port 8000 (scripts/run.sh start).
"""

from __future__ import annotations

import argparse
import subprocess
import tempfile
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
SIZE = {"width": 1280, "height": 800}
BUTTON = {
    "en": "Rohan himself",
    "hi": "Priya, in Hinglish",
    "wife": "Rohan's wife",
    "impostor": "Someone pretending",
    "attack": "Someone who wants",
}

PAST = {"police": "He is afraid", "interrupt": "He interrupts"}  # not on the first page


def film(script: str, folder: Path) -> Path:
    sound = ROOT / "web" / "public" / "recorded" / f"{script}.m4a"
    seconds = float(
        subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(sound)])
    )
    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chrome", args=["--autoplay-policy=no-user-gesture-required"])
        context = browser.new_context(viewport=SIZE, record_video_dir=str(folder), record_video_size=SIZE, device_scale_factor=1)
        started = time.monotonic()
        page = context.new_page()
        if script in BUTTON:
            page.goto("http://localhost:8000/#call")
            page.get_by_text(BUTTON[script]).first.click()
            page.wait_for_timeout(1500)
            page.get_by_role("button", name="Hear a recorded call").click()
        else:
            page.goto("http://localhost:8000/#records")
            page.wait_for_timeout(1500)
            page.get_by_role("button", name=PAST[script]).click()
        page.wait_for_function("document.querySelector('audio')?.currentTime > 0.05")
        lead = time.monotonic() - started - page.evaluate("document.querySelector('audio').currentTime")
        page.wait_for_timeout(int(seconds * 1000) + 800)
        video = page.video
        context.close()
        silent = Path(video.path())
        browser.close()
    out = folder / f"{script}.mp4"
    show_before = 1.5  # let the choice be seen before the phone is answered
    subprocess.run(
        ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{lead - show_before:.2f}", "-i", str(silent), "-itsoffset", f"{show_before}", "-i", str(sound),
         "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-crf", "24", "-preset", "slow", "-pix_fmt", "yuv420p", "-r", "25", "-c:a", "aac", "-b:a", "96k",
         "-t", f"{seconds + show_before + 0.6:.2f}", str(out)],
        check=True,
    )  # fmt: skip
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("scripts", nargs="+", choices=sorted(BUTTON | PAST))
    parser.add_argument("--out", type=Path, default=ROOT / "docs" / "demo.mp4")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as name:
        folder = Path(name)
        parts = [film(s, folder) for s in args.scripts]
        listing = folder / "parts.txt"
        listing.write_text("".join(f"file '{p}'\n" for p in parts))
        args.out.parent.mkdir(parents=True, exist_ok=True)
        subprocess.run(
            [
                "ffmpeg",
                "-y",
                "-loglevel",
                "error",
                "-f",
                "concat",
                "-safe",
                "0",
                "-i",
                str(listing),
                "-c",
                "copy",
                "-movflags",
                "+faststart",
                str(args.out),
            ],
            check=True,
        )
    print(args.out, f"{args.out.stat().st_size / 1e6:.1f} MB")


if __name__ == "__main__":
    main()
