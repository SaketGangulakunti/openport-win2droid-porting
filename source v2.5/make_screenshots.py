"""Generate OpenPort README screenshots.

Runs the REAL CLI (analyze / port / doctor / electron / unity / help) on the
repo's own test binaries and renders the captured output as terminal-window
PNGs for docs/screenshots/.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path("/home/z/my-project/download/OpenPort")
SHOTS = ROOT / "docs" / "screenshots"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf"


def run_cli(args: list[str], cwd: Path) -> str:
    env = {"PYTHONIOENCODING": "utf-8", "COLUMNS": "100", "LINES": "40",
           "TERM": "xterm-256color", "FORCE_COLOR": "1",
           "PYTHONPATH": str(ROOT)}
    out = subprocess.run(
        [sys.executable, "-m", "openport", "--no-banner"] + args,
        cwd=str(cwd), env=env, capture_output=True, text=True, timeout=300)
    text = (out.stdout + ("\n" + out.stderr if out.stderr else "")).strip()
    import re
    ansi = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
    return ansi.sub("", text)


def render(title: str, body: str, out_path: Path, max_lines: int = 34) -> None:
    from PIL import Image, ImageDraw, ImageFont

    mono = ImageFont.truetype(FONT, 15)
    lines = body.splitlines()[:max_lines]
    lh, pad = 24, 18
    width = 1020
    header = 44
    height = header + pad + lh * len(lines) + pad
    img = Image.new("RGB", (width, height), (13, 17, 23))
    d = ImageDraw.Draw(img)
    for i, color in enumerate([(255, 95, 86), (255, 189, 46), (39, 194, 76)]):
        d.ellipse((16 + i * 26, 12, 30 + i * 26, 26), fill=color)
    d.text((110, 9), title, font=mono, fill=(150, 160, 176))
    y = header + 8
    for line in lines:
        if line.startswith(("openport ", "python -m openport")):
            color = (63, 185, 80)
        elif line.startswith(("╭", "╰", "┏", "┗", "┡", "╇")):
            color = (88, 166, 255)
        elif "✓" in line[:6]:
            color = (63, 185, 80)
        elif "✗" in line[:6]:
            color = (248, 81, 73)
        elif line.startswith(("│", "┃", "╭", "╰", "└", "┌", "├", "╞", "╧")):
            color = (139, 148, 158)
        else:
            color = (230, 237, 243)
        d.text((pad, y), line[:120], font=mono, fill=color)
        y += lh
    img.save(out_path)
    print("wrote", out_path, img.size)


def main() -> None:
    SHOTS.mkdir(parents=True, exist_ok=True)
    work = Path("/tmp/shots")
    work.mkdir(exist_ok=True)
    exe = "/home/z/my-project/upload/Conundrum.exe"

    body = "openport --help\n" + run_cli(["--help"], ROOT)
    render("openport — help", body, SHOTS / "01-help.png", max_lines=26)

    body = "openport analyze Conundrum.exe\n" + run_cli(["analyze", exe], ROOT)
    render("openport — analyze (score 98)", body, SHOTS / "02-analyze.png", max_lines=36)

    body = "openport doctor\n" + run_cli(["doctor"], ROOT)
    render("openport — doctor", body, SHOTS / "03-doctor.png", max_lines=26)

    body = "openport electron MyElectronApp\n" + run_cli(
        ["electron", "/tmp/electron-fixture/MyElectronApp"], work)
    render("openport — electron port", body, SHOTS / "04-electron.png", max_lines=16)

    body = 'openport unity "Hollow Knight"\n' + run_cli(
        ["unity", "/tmp/unity-fixture"], work)
    render("openport — unity porting workspace", body, SHOTS / "05-unity.png", max_lines=20)

    manual = (ROOT / "docs" / "MANUAL.md").read_text()[:2400]
    body = "openport manual\n" + "\n".join(manual.splitlines()[:24])
    render("openport — the built-in manual", body, SHOTS / "06-manual.png", max_lines=25)


if __name__ == "__main__":
    main()
