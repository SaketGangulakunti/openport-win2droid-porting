#!/usr/bin/env python3
"""OpenPort v2.2 sample battery — ten detailed Python apps.

Each app is a *real* application (80-200 lines), built with PyInstaller,
ported through the full OpenPort pipeline, and the generated Android
project is validated by openport.core.validator.  The loop is:

    build  ->  openport port  ->  openport check  ->  summary

Run:  python3 scripts/make_samples.py            # all stages
      python3 scripts/make_samples.py --list     # what's in the battery
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

SAMPLES = ROOT / "samples"
OUT = ROOT / "samples-output"
RESULTS = ROOT / "samples-results.json"


# ===================================================================== apps
APPS: dict[str, dict] = {}


def app(slug: str, name: str, windowed: bool, strategy: str, summary: str):
    def deco(fn):
        APPS[slug] = {"name": name, "windowed": windowed, "src": fn.__doc__ or "",
                      "strategy": strategy, "summary": summary}
        return fn
    return deco


# ------------------------------------------------------------------- 1
@app("stardodger", "StarDodger", True, "PYGAME_BUILDOZER",
     "arcade dodging game — keyboard steering, lives, score")
def _stardodger() -> None:
    """import pygame
import random
import sys

WIDTH, HEIGHT = 800, 600
FPS = 60


class StarDodger:
    '''Dodge the falling stars, collect the green orbs.'''

    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, HEIGHT))
        pygame.display.set_caption("StarDodger")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas", 24)
        self.big = pygame.font.SysFont("consolas", 64)
        self.reset()

    def reset(self):
        self.px, self.py_ = WIDTH // 2, HEIGHT - 60
        self.stars = []            # falling hazards
        self.orbs = []             # collectibles
        self.score = 0
        self.lives = 3
        self.ticks = 0
        self.over = False

    def run(self):
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return
                if event.type == pygame.KEYDOWN and self.over \\
                            and event.key == pygame.K_RETURN:
                    self.reset()
            self.update()
            self.draw()
            self.clock.tick(FPS)

    def update(self):
        if self.over:
            return
        self.ticks += 1
        keys = pygame.key.get_pressed()
        if keys[pygame.K_LEFT]:
            self.px -= 7
        if keys[pygame.K_RIGHT]:
            self.px += 7
        if keys[pygame.K_UP]:
            self.py_ -= 5
        if keys[pygame.K_DOWN]:
            self.py_ += 5
        self.px = max(20, min(WIDTH - 20, self.px))
        self.py_ = max(40, min(HEIGHT - 20, self.py_))
        if self.ticks % 22 == 0:
            self.stars.append([random.randrange(20, WIDTH - 20), 0])
        if self.ticks % 150 == 0:
            self.orbs.append([random.randrange(20, WIDTH - 20), 0])
        for s in self.stars:
            s[1] += 6
        for o in self.orbs:
            o[1] += 4
        hit = [s for s in self.stars
               if abs(s[0] - self.px) < 18 and abs(s[1] - self.py_) < 18]
        if hit:
            self.lives -= 1
            self.stars = [s for s in self.stars if s not in hit]
            if self.lives <= 0:
                self.over = True
        got = [o for o in self.orbs
               if abs(o[0] - self.px) < 16 and abs(o[1] - self.py_) < 16]
        self.score += 10 * len(got)
        self.stars = [s for s in self.stars if s[1] < HEIGHT]
        self.orbs = [o for o in self.orbs if o[1] < HEIGHT and o not in got]

    def draw(self):
        self.screen.fill((12, 16, 26))
        pygame.draw.rect(self.screen, (90, 200, 255),
                         (self.px - 14, self.py_ - 14, 28, 28), border_radius=6)
        for s in self.stars:
            pygame.draw.circle(self.screen, (250, 210, 90), s, 9)
        for o in self.orbs:
            pygame.draw.circle(self.screen, (90, 230, 140), o, 7)
        hud = self.font.render(f"score {self.score}   lives {self.lives}", True, (230, 235, 245))
        self.screen.blit(hud, (12, 10))
        if self.over:
            self.screen.blit(self.big.render("GAME OVER", True, (255, 120, 120)), (240, 240))
            tip = self.font.render("Enter = restart", True, (200, 205, 215))
            self.screen.blit(tip, (320, 330))
        pygame.display.flip()


def main() -> int:
    StarDodger().run()
    pygame.quit()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 2
@app("slidepuzzle", "SlidePuzzle", True, "PYGAME_BUILDOZER",
     "3x3 picture-free sliding puzzle — mouse + arrow keys, timer, shuffle")
def _slidepuzzle() -> None:
    """import pygame
import random
import sys

N = 3
CELL = 120
GAP = 8
WIDTH = N * CELL + GAP * (N + 1)
FPS = 60


class SlidePuzzle:
    def __init__(self):
        pygame.init()
        self.screen = pygame.display.set_mode((WIDTH, WIDTH))
        pygame.display.set_caption("SlidePuzzle")
        self.clock = pygame.time.Clock()
        self.font = pygame.font.SysFont("consolas", 34)
        self.small = pygame.font.SysFont("consolas", 20)
        self.shuffle()
        self.moves = 0
        self.start = pygame.time.get_ticks()
        self.won = False

    def shuffle(self):
        self.grid = list(range(1, N * N)) + [0]
        while True:
            for _ in range(120):
                self._slide(random.randrange(4))
            if not self._solved():
                break

    def _solved(self):
        return self.grid == list(range(1, N * N)) + [0]

    def _slide(self, direction):
        blank = self.grid.index(0)
        row, col = divmod(blank, N)
        if direction == 0 and row > 0:      target = blank - N
        elif direction == 1 and col < N - 1: target = blank + 1
        elif direction == 2 and row < N - 1: target = blank + N
        elif direction == 3 and col > 0:   target = blank - 1
        else:
            return False
        self.grid[blank], self.grid[target] = self.grid[target], self.grid[blank]
        return True

    def run(self):
        while True:
            for event in pygame.event.get():
                if event.type == pygame.QUIT:
                    return 0
                if event.type == pygame.KEYDOWN:
                    key_dir = {pygame.K_UP: 2, pygame.K_DOWN: 0,
                               pygame.K_LEFT: 1, pygame.K_RIGHT: 3}
                    if event.key in key_dir and not self.won:
                        if self._slide(key_dir[event.key]):
                            self.moves += 1
                    if event.key == pygame.K_r:
                        self.shuffle()
                        self.moves = 0
                        self.won = False
                        self.start = pygame.time.get_ticks()
                if event.type == pygame.MOUSEBUTTONDOWN and not self.won:
                    x, y = pygame.mouse.get_pos()
                    col = (x - GAP) // (CELL + GAP)
                    row = (y - GAP) // (CELL + GAP)
                    if 0 <= row < N and 0 <= col < N:
                        idx = row * N + col
                        for direction in (0, 1, 2, 3):
                            blank = self.grid.index(0)
                            if self._try_slide(idx, blank, direction):
                                self.moves += 1
                                break
            if self._solved() and not self.won:
                self.won = True
            self.draw()
            self.clock.tick(FPS)

    def _try_slide(self, idx, blank, direction):
        row, col = divmod(idx, N)
        brow, bcol = divmod(blank, N)
        adjacent = {0: (row - 1 == brow and col == bcol),
                    1: (col + 1 == bcol and row == brow),
                    2: (row + 1 == brow and col == bcol),
                    3: (col - 1 == bcol and row == brow)}
        if adjacent.get(direction):
            self.grid[blank], self.grid[idx] = self.grid[idx], self.grid[blank]
            return True
        return False

    def draw(self):
        self.screen.fill((24, 28, 38))
        for i, value in enumerate(self.grid):
            row, col = divmod(i, N)
            x = GAP + col * (CELL + GAP)
            y = GAP + row * (CELL + GAP)
            if value:
                rect = pygame.Rect(x, y, CELL, CELL)
                pygame.draw.rect(self.screen, (58, 110, 190), rect, border_radius=10)
                text = self.font.render(str(value), True, (240, 244, 252))
                self.screen.blit(text, text.get_rect(center=rect.center))
        elapsed = (pygame.time.get_ticks() - self.start) // 1000
        hud = self.small.render(f"moves {self.moves}   time {elapsed}s   R = reshuffle", True, (190, 200, 215))
        self.screen.blit(hud, (GAP, WIDTH - 24))
        if self.won:
            overlay = pygame.Surface((WIDTH, 60))
            overlay.fill((20, 150, 100))
            self.screen.blit(overlay, (0, WIDTH // 2 - 30))
            msg = self.font.render(f"solved in {self.moves} moves!", True, (255, 255, 255))
            self.screen.blit(msg, msg.get_rect(center=(WIDTH // 2, WIDTH // 2)))
        pygame.display.flip()


def main() -> int:
    return SlidePuzzle().run() or 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 3
@app("tknotepad", "TkNotepad", True, "KIVY_BUILDOZER",
     "tkinter text editor — open/save, word count, find bar")
def _tknotepad() -> None:
    """import tkinter as tk
from tkinter import filedialog, messagebox


class TkNotepad:
    '''A tiny single-file notepad: open, save, count, find.'''

    def __init__(self):
        self.root = tk.Tk()
        self.root.title("TkNotepad")
        self.root.geometry("760x520")
        self.path = None
        self.text = tk.Text(self.root, wrap="word", font=("Consolas", 12))
        self.text.pack(fill="both", expand=True)
        menubar = tk.Menu(self.root)
        filemenu = tk.Menu(menubar, tearoff=0)
        filemenu.add_command(label="Open", command=self.open_file)
        filemenu.add_command(label="Save", command=self.save_file)
        filemenu.add_separator()
        filemenu.add_command(label="Exit", command=self.root.destroy)
        menubar.add_cascade(label="File", menu=filemenu)
        tools = tk.Menu(menubar, tearoff=0)
        tools.add_command(label="Word count", command=self.word_count)
        tools.add_command(label="Find...", command=self.show_find)
        menubar.add_cascade(label="Tools", menu=tools)
        self.root.config(menu=menubar)
        self.findbar = None

    def open_file(self):
        target = filedialog.askopenfilename(filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if target:
            try:
                self.text.delete("1.0", "end")
                self.text.insert("1.0", open(target, encoding="utf-8").read())
                self.path = target
                self.root.title(f"TkNotepad - {target}")
            except OSError as exc:
                messagebox.showerror("Open failed", str(exc))

    def save_file(self):
        target = self.path or filedialog.asksaveasfilename(defaultextension=".txt")
        if target:
            open(target, "w", encoding="utf-8").write(self.text.get("1.0", "end"))
            self.path = target

    def word_count(self):
        words = len(self.text.get("1.0", "end").split())
        chars = len(self.text.get("1.0", "end-1c"))
        messagebox.showinfo("Word count", f"{words} words\\n{chars} characters")

    def show_find(self):
        if self.findbar:
            self.findbar.destroy()
        self.findbar = tk.Frame(self.root)
        entry = tk.Entry(self.findbar)
        entry.pack(side="left", fill="x", expand=True)
        tk.Button(self.findbar, text="Find", command=lambda: self.find(entry.get())).pack(side="left")
        self.findbar.pack(fill="x")
        entry.focus_set()

    def find(self, needle):
        if not needle:
            return
        pos = self.text.search(needle, "1.0", stopindex="end")
        if pos:
            self.text.tag_remove("hit", "1.0", "end")
            end = f"{pos}+{len(needle)}c"
            self.text.tag_add("hit", pos, end)
            self.text.tag_config("hit", background="#ffe08a")
            self.text.see(pos)
        else:
            messagebox.showinfo("Not found", f"'{needle}' is not in the document.")

    def run(self):
        self.root.mainloop()


def main() -> int:
    TkNotepad().run()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 4
@app("webdesk", "WebDesk", True, "WEBVIEW_SHELL",
     "pywebview + flask dashboard served on 127.0.0.1 and shown in a window")
def _webdesk() -> None:
    """import threading
import time

import webview
from flask import Flask, jsonify

app = Flask(__name__)
START = time.time()


@app.route("/")
def index():
    return '''<!doctype html>
<html><head><meta charset="utf-8"><title>WebDesk</title>
<style>body{font-family:system-ui;background:#0f172a;color:#e2e8f0;
display:flex;flex-direction:column;align-items:center;justify-content:center;
height:100vh;margin:0}h1{font-size:2rem}#t{font-family:monospace;font-size:4rem}</style>
</head><body><h1>WebDesk dashboard</h1><div id="t">--:--:--</div>
<script>setInterval(()=>{fetch('/api/now').then(r=>r.json()).then(
d=>t.textContent=d.now)},1000)</script></body></html>'''


@app.route("/api/now")
def now():
    return jsonify({"now": time.strftime("%H:%M:%S"),
                    "uptime_s": int(time.time() - START)})


def main() -> int:
    server = threading.Thread(
        target=app.run, kwargs={"host": "127.0.0.1", "port": 8017, "debug": False},
        daemon=True)
    server.start()
    webview.create_window("WebDesk", "http://127.0.0.1:8017",
                          width=960, height=640)
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 5
@app("logstats", "LogStats", False, "CHAQUOPY",
     "argparse console tool — LEVEL filter, per-tag totals, percentile latency")
def _logstats() -> None:
    """import argparse
import re
import statistics
import sys
from collections import Counter, defaultdict

LINE_RE = re.compile(
    r"(?P<level>DEBUG|INFO|WARN|ERROR)\\s+(?P<latency_ms>[0-9.]+)ms\\s+(?P<tag>[\\w.]+)\\s+(?P<msg>.*)")


def parse(lines):
    rows = []
    for raw in lines:
        m = LINE_RE.match(raw.strip())
        if m:
            rows.append({"level": m.group("level"),
                         "latency": float(m.group("latency_ms")),
                         "tag": m.group("tag"),
                         "msg": m.group("msg")})
    return rows


def report(rows):
    levels = Counter(r["level"] for r in rows)
    tags = defaultdict(int)
    lat = [r["latency"] for r in rows]
    out = ["LogStats report", "=" * 40]
    out += [f"{level:6s} {count}" for level, count in sorted(levels.items())]
    for r in rows:
        tags[r["tag"]] += 1
    out += ["", "top tags:"]
    out += [f"  {tag:24s} {n}" for tag, n in
            Counter(tags).most_common(10)]
    if lat:
        out += ["", f"latency p50 {statistics.median(lat):.1f}ms",
                f"latency p95 {statistics.quantiles(lat, n=20)[18]:.1f}ms",
                f"latency max {max(lat):.1f}ms"]
    out += ["", f"total lines {len(rows)}"]
    return "\\n".join(out)


def main() -> int:
    parser = argparse.ArgumentParser(prog="logstats")
    parser.add_argument("logfile")
    parser.add_argument("--level", default="", help="only this LEVEL")
    args = parser.parse_args()
    try:
        lines = open(args.logfile, encoding="utf-8", errors="replace").read().splitlines()
    except OSError as exc:
        print(f"cannot read {args.logfile}: {exc}", file=sys.stderr)
        return 1
    rows = [r for r in parse(lines)
            if not args.level or r["level"] == args.level.upper()]
    print(report(rows))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 6
@app("miniblog", "MiniBlog", False, "CHAQUOPY",
     "flask local blog server — posts persisted to SQLite, REST + HTML")
def _miniblog() -> None:
    """import sqlite3
import time
from pathlib import Path

from flask import Flask, jsonify, request

app = Flask(__name__)
DB = Path("miniblog.db")


def init_db():
    with sqlite3.connect(DB) as db:
        db.execute('''CREATE TABLE IF NOT EXISTS posts (
            id INTEGER PRIMARY KEY,
            title TEXT NOT NULL,
            body TEXT NOT NULL,
            created REAL NOT NULL)''')
    return db


def list_posts():
    with sqlite3.connect(DB) as db:
        rows = db.execute(
            "SELECT id, title, body, created FROM posts ORDER BY id DESC").fetchall()
    return [{"id": r[0], "title": r[1], "body": r[2], "created": r[3]}
            for r in rows]


@app.route("/")
def home():
    posts = list_posts()
    items = "".join(f"<li><b>{p['title']}</b><br>{p['body']}</li>" for p in posts)
    return f"<!doctype html><h1>MiniBlog</h1><ul>{items}</ul>"


@app.route("/api/posts", methods=["GET"])
def api_list():
    return jsonify(list_posts())


@app.route("/api/posts", methods=["POST"])
def api_add():
    data = request.get_json(force=True)
    title = (data.get("title") or "").strip()
    body = (data.get("body") or "").strip()
    if not title:
        return jsonify({"error": "title required"}), 400
    with sqlite3.connect(DB) as db:
        db.execute("INSERT INTO posts (title, body, created) VALUES (?, ?, ?)",
                   (title, body, time.time()))
    return jsonify(list_posts()[0]), 201


def main() -> int:
    init_db()
    app.run(host="127.0.0.1", port=8018, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 7
@app("bottledash", "BottleDash", True, "WEBVIEW_SHELL",
     "bottle JSON dashboard + pywebview shell window on the local server")
def _bottledash() -> None:
    """import threading
import time

import webview
from bottle import Bottle, response

app = Bottle()
START = time.time()
HITS = {"count": 0}


@app.route("/api/stats")
def stats():
    HITS["count"] += 1
    response.content_type = "application/json"
    return ('{"hits": %d, "uptime_s": %d}'
            % (HITS["count"], int(time.time() - START)))


@app.route("/")
def index():
    response.content_type = "text/html"
    return '''<!doctype html><html><head><meta charset="utf-8"><title>BottleDash</title>
<style>body{font-family:system-ui;background:#111827;color:#f9fafb;
display:flex;flex-direction:column;align-items:center;justify-content:center;
height:100vh;margin:0}#h{font-family:monospace;font-size:3rem}</style></head>
<body><h1>BottleDash</h1><div id="h">0</div><p>requests served</p>
<script>setInterval(()=>{fetch('/api/stats').then(r=>r.json()).then(
d=>h.textContent=d.hits)},800)</script></body></html>'''


def main() -> int:
    server = threading.Thread(
        target=app.run, kwargs={"host": "127.0.0.1", "port": 8019, "quiet": True},
        daemon=True)
    server.start()
    webview.create_window("BottleDash", "http://127.0.0.1:8019",
                          width=800, height=600)
    webview.start()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 8
@app("ctktodo", "CtkTodo", True, "KIVY_BUILDOZER",
     "customtkinter todo manager — add/finish/delete, JSON persistence")
def _ctktodo() -> None:
    """import json
from pathlib import Path

import customtkinter as ctk

DB = Path("ctktodo.json")


class CtkTodo(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.title("CtkTodo")
        self.geometry("480x560")
        ctk.set_appearance_mode("dark")
        self.items = self.load()

        self.entry = ctk.CTkEntry(self, placeholder_text="new task…")
        self.entry.pack(fill="x", padx=12, pady=(12, 4))
        self.entry.bind("<Return>", lambda e: self.add())
        add_btn = ctk.CTkButton(self, text="Add", command=self.add)
        add_btn.pack(fill="x", padx=12)
        self.listbox = ctk.CTkScrollableFrame(self)
        self.listbox.pack(fill="both", expand=True, padx=12, pady=8)
        self.status = ctk.CTkLabel(self, text="")
        self.status.pack(pady=6)
        self.render()

    @staticmethod
    def load():
        try:
            return json.loads(DB.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []

    def save(self):
        DB.write_text(json.dumps(self.items), encoding="utf-8")

    def add(self):
        text = self.entry.get().strip()
        if text:
            self.items.append({"task": text, "done": False})
            self.entry.delete(0, "end")
            self.save()
            self.render()

    def toggle(self, index):
        self.items[index]["done"] = not self.items[index]["done"]
        self.save()
        self.render()

    def delete(self, index):
        self.items.pop(index)
        self.save()
        self.render()

    def render(self):
        for widget in self.listbox.winfo_children():
            widget.destroy()
        for i, item in enumerate(self.items):
            row = ctk.CTkFrame(self.listbox)
            row.pack(fill="x", pady=2)
            mark = "x" if item["done"] else " "
            label = ctk.CTkLabel(row, text=f"[{mark}] {item['task']}",
                                fg_color=("gray86", "gray17") if item["done"] else None)
            label.pack(side="left", fill="x", expand=True, padx=6, pady=4)
            label.bind("<Button-1>", lambda e, idx=i: self.toggle(idx))
            done = ctk.CTkButton(row, width=28, text="x" if not item["done"] else "o",
                                 command=lambda idx=i: self.toggle(idx))
            done.pack(side="right", padx=2)
            dele = ctk.CTkButton(row, width=28, text="-",
                                 command=lambda idx=i: self.delete(idx))
            dele.pack(side="right", padx=2)
        open_ = sum(1 for item in self.items if not item["done"])
        self.status.configure(text=f"{len(self.items)} tasks · {open_} open")


if __name__ == "__main__":
    CtkTodo().mainloop()
"""


# ------------------------------------------------------------------- 9
@app("qtcalc", "QtCalc", True, "CHAQUOPY",
     "PyQt6 calculator — grid keypad, keyboard input, running history")
def _qtcalc() -> None:
    """import sys

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (QApplication, QGridLayout, QLineEdit,
                              QPushButton, QVBoxLayout, QWidget)

KEYS = [
    ["C", "(", ")", "/"],
    ["7", "8", "9", "*"],
    ["4", "5", "6", "-"],
    ["1", "2", "3", "+"],
    ["0", ".", "=", "%"],
]


class QtCalc(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("QtCalc")
        self.history = []
        self.display = QLineEdit("0")
        self.display.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.display.setReadOnly(True)
        layout = QVBoxLayout(self)
        layout.addWidget(self.display)
        grid = QGridLayout()
        layout.addLayout(grid)
        for r, row in enumerate(KEYS):
            for c, key in enumerate(row):
                button = QPushButton(key)
                button.clicked.connect(
                    lambda _=False, k=key: self.press(k))
                grid.addWidget(button, r, c)

    def press(self, key):
        if key == "C":
            self.display.setText("0")
        elif key == "=":
            self.evaluate()
        else:
            current = self.display.text()
            self.display.setText("0" + key if current == "0" and key not in ".(" else current + key)

    def evaluate(self):
        try:
            value = eval(self.display.text(), {"__builtins__": {}}, {})  # noqa: S307
            self.history.append(f"{self.display.text()} = {value}")
            self.display.setText(str(value))
        except Exception:
            self.display.setText("error")

    def keyPressEvent(self, event):
        text = event.text()
        if text in "0123456789.+-*/()%":
            self.press(text)
        elif event.key() == Qt.Key.Key_Return.value:
            self.evaluate()
        elif event.key() == Qt.Key.Key_Escape.value:
            self.press("C")


def main() -> int:
    widget_app = QApplication(sys.argv)
    calc = QtCalc()
    calc.show()
    return widget_app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------- 10
@app("datacrunch", "DataCrunch", False, "CHAQUOPY",
     "numpy + PIL console tool — generates a dataset, stats and a PNG chart")
def _datacrunch() -> None:
    """import argparse
import random
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def make_chart(values, path):
    width, height = 640, 360
    img = Image.new("RGB", (width, height), (15, 23, 42))
    draw = ImageDraw.Draw(img)
    top = float(np.max(values)) or 1.0
    n = len(values)
    step = (width - 80) / max(1, n)
    for i, v in enumerate(values):
        h = int((height - 70) * v / top)
        x0 = 40 + i * step
        draw.rectangle((x0, height - 40 - h, x0 + step * 0.7, height - 40),
                       fill=(37, 99, 235))
    try:
        font = ImageFont.load_default(size=18)
    except TypeError:
        font = ImageFont.load_default()
    draw.text((40, 10), "DataCrunch histogram", fill=(226, 232, 240), font=font)
    img.save(path)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(prog="datacrunch")
    parser.add_argument("--rows", type=int, default=64)
    parser.add_argument("--seed", type=int, default=7)
    parser.add_argument("--chart", default="crunch.png")
    args = parser.parse_args()

    random.seed(args.seed)
    rng = np.random.default_rng(args.seed)
    values = rng.normal(100, 15, args.rows).clip(0).round(2)

    print(f"rows      {len(values)}")
    print(f"mean      {values.mean():.2f}")
    print(f"std       {values.std():.2f}")
    print(f"min/max   {values.min():.2f} / {values.max():.2f}")
    print(f"p95       {np.percentile(values, 95):.2f}")
    chart = make_chart(list(values), args.chart)
    print(f"chart     {chart}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------ 11
@app("psgtodo", "PsgTodo", True, "KIVY_BUILDOZER",
     "PySimpleGUI task manager — persistent JSON store, filters, priorities")
def _psgtodo() -> None:
    """import json
from pathlib import Path

import PySimpleGUI as sg

STORE = Path("psgtodo.json")
PRIORITIES = ["low", "normal", "high"]


def load():
    if STORE.exists():
        return json.loads(STORE.read_text(encoding="utf-8"))
    return []


def save(tasks):
    STORE.write_text(json.dumps(tasks, indent=2), encoding="utf-8")


def visible(tasks, flt):
    if flt == "all":
        return tasks
    key = {"open": False, "done": True}.get(flt)
    return [t for t in tasks if t["done"] is key]


def main() -> int:
    tasks = load()
    layout = [
        [sg.Text("PsgTodo", font=("Helvetica", 18)),
         sg.Push(), sg.Text("", key="-COUNT-", size=(24, 1))],
        [sg.Input("", key="-TITLE-", size=(34, 1), focus=True),
         sg.Combo(PRIORITIES, default_value="normal", key="-PRI-", size=(9, 1)),
         sg.Button("Add")],
        [sg.Listbox(values=[], key="-LIST-", size=(46, 14),
                    enable_events=True)],
        [sg.Radio("all", "flt", key="-ALL-", default=True),
         sg.Radio("open", "flt", key="-OPEN-"),
         sg.Radio("done", "flt", key="-DONE-")],
        [sg.Button("Toggle"), sg.Button("Delete"),
         sg.Push(), sg.Text("PsgTodo v1.0 · local store")],
    ]
    window = sg.Window("PsgTodo", layout, finalize=True)

    def refresh():
        flt = "all"
        for key in ("-ALL-", "-OPEN-", "-DONE-"):
            if window[key].get():
                flt = {"-ALL-": "all", "-OPEN-": "open", "-DONE-": "done"}[key]
        shown = visible(tasks, flt)
        window["-LIST-"].update(values=[
            f"[{'x' if t['done'] else ' '}] ({t['pri']:5s}) {t['title']}"
            for t in shown])
        open_n = sum(1 for t in tasks if not t["done"])
        window["-COUNT-"].update(f"{open_n} open / {len(tasks)} total")

    refresh()
    while True:
        event, values = window.read()
        if event in (sg.WIN_CLOSED, "Exit"):
            break
        if event == "Add":
            title = (values["-TITLE-"] or "").strip()
            if title:
                tasks.append({"title": title, "pri": values["-PRI-"],
                              "done": False})
                window["-TITLE-"].update("")
        elif event == "Toggle" and values["-LIST-"]:
            picked = values["-LIST-"][0]
            for t in visible(tasks, "all"):
                if f"[{'x' if t['done'] else ' '}] " + f"({t['pri']:5s}) " + t["title"] == picked:
                    t["done"] = not t["done"]
        elif event == "Delete" and values["-LIST-"]:
            picked = values["-LIST-"][0]
            tasks = [t for t in tasks
                     if f"[{'x' if t['done'] else ' '}] " + f"({t['pri']:5s}) " + t["title"] != picked]
        save(tasks)
        refresh()
    window.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------ 12
@app("remigallery", "RemiGallery", True, "CHAQUOPY",
     "remi web-UI gallery — SVG tiles, live filter, served on 127.0.0.1")
def _remigallery() -> None:
    """import random

import remi
from remi import ui


PALETTE = [("#0ea5e9", "#38bdf8"), ("#8b5cf6", "#a78bfa"),
           ("#10b981", "#34d399"), ("#f59e0b", "#fbbf24"),
           ("#ef4444", "#f87171"), ("#06b6d4", "#22d3ee")]


def tiles(n):
    rows = []
    for i in range(n):
        shade = PALETTE[i % len(PALETTE)]
        rows.append({"id": i, "color": shade[0], "light": shade[1],
                     "seed": random.randrange(0, 1000)})
    return rows


class RemiGallery(remi.App):
    def main(self):
        self.rows = tiles(12)
        container = ui.VBox(width=480, height=640, margin="0 auto")
        title = ui.Label("RemiGallery", _class="title")
        container.append(title)

        self.body = ui.VBox()
        container.append(self.body)

        controls = ui.HBox()
        shuffle = ui.Button("Shuffle")
        add = ui.Button("Add tile")
        remove = ui.Button("Remove tile")
        for w in (shuffle, add, remove):
            controls.append(w)
        shuffle.onclick.do(self.shuffle)
        add.onclick.do(self.add_tile)
        remove.onclick.do(self.remove_tile)
        container.append(controls)

        self.render()
        return container

    def render(self):
        self.body.empty()
        for row in self.rows:
            tile = ui.Widget(width=140, height=90)
            tile.style["background"] = f"linear-gradient(135deg, {row['color']}, {row['light']})"
            tile.style["border-radius"] = "10px"
            tile.style["margin"] = "6px"
            tile.set_on_click_listener(self, "on_tile", row["id"])
            self.body.append(tile)
        summary = ui.Label(f"{len(self.rows)} tiles", _class="muted")
        self.body.append(summary)

    def on_tile(self, emitter, tile_id):
        for row in self.rows:
            if row["id"] == tile_id:
                row["seed"] = random.randrange(0, 1000)
        self.render()
        return True

    def shuffle(self, emitter):
        random.shuffle(self.rows)
        self.render()
        return True

    def add_tile(self, emitter):
        self.rows = tiles(len(self.rows) + 1)
        self.render()
        return True

    def remove_tile(self, emitter):
        self.rows = self.rows[:-1] or tiles(1)
        self.render()
        return True


def main() -> int:
    conf = {"theme_color": "#0f172a"}
    remi.start(RemiGallery, title="RemiGallery", start_server=True,
               address="127.0.0.1", port=8082, conf=conf)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ------------------------------------------------------------------ 13
@app("eelnotes", "EelNotes", True, "CHAQUOPY",
     "eel app — JS front-end, Python sqlite3 notes API on 127.0.0.1:8000")
def _eelnotes() -> None:
    """import datetime as dt
import sqlite3
from pathlib import Path

import eel

WEB = Path("web")
DB = Path("notes.db")

PAGE = \"\"\"<!doctype html>
<html><head><meta charset="utf-8"><title>EelNotes</title>
<style>body{font-family:system-ui;background:#0f172a;color:#e2e8f0;
max-width:560px;margin:40px auto}button{margin:4px;padding:6px 12px}
input{padding:6px;margin:4px;width:70%}#notes{margin-top:16px}
.note{border-left:3px solid #38bdf8;padding:8px 12px;margin:8px 0;
background:#1e293b;border-radius:4px}.muted{color:#94a3b8;font-size:.8em}</style>
</head><body><h1>EelNotes</h1>
<input id="t" placeholder="note title"><input id="b" placeholder="body">
<button onclick="add()">Add</button><div id="notes"></div>
<script src="eel.js"></script>
<script>
async function add(){await eel.py_add(t.value, b.value)(); render()}
async function render(){const ns = await eel.py_list()();
notes.innerHTML = ns.map(n=>'<div class=note><b>'+n[1]+'</b><br>'+
(n[2]||'')+'<div class=muted>'+n[3]+'</div></div>').join('')}
render(); setInterval(render, 5000)</script></body></html>\"\"\"


def prepare():
    WEB.mkdir(exist_ok=True)
    (WEB / "index.html").write_text(PAGE, encoding="utf-8")
    with sqlite3.connect(DB) as cx:
        cx.execute("CREATE TABLE IF NOT EXISTS notes ("
                   "id INTEGER PRIMARY KEY, title TEXT, body TEXT, stamp TEXT)")


@eel.expose
def py_add(title, body):
    if not title:
        return False
    stamp = dt.datetime.now().strftime("%Y-%m-%d %H:%M")
    with sqlite3.connect(DB) as cx:
        cx.execute("INSERT INTO notes (title, body, stamp) VALUES (?,?,?)",
                   (title, body, stamp))
    return True


@eel.expose
def py_list():
    with sqlite3.connect(DB) as cx:
        return cx.execute(
            "SELECT id, title, body, stamp FROM notes "
            "ORDER BY id DESC LIMIT 50").fetchall()


@eel.expose
def py_count():
    with sqlite3.connect(DB) as cx:
        return cx.execute("SELECT COUNT(*) FROM notes").fetchone()[0]


def main() -> int:
    prepare()
    eel.init(str(WEB))
    size = (420, 640)
    eel.start("index.html", size=size, port=8000)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
"""


# ================================================================== stages
def write_sources() -> None:
    for slug_name, info in APPS.items():
        folder = SAMPLES / slug_name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "main.py").write_text(info["src"], encoding="utf-8")
        print(f"  wrote samples/{slug_name}/main.py ({len(info['src'].splitlines())} lines)")


def build_apps(reuse: bool = False) -> dict:
    built = {}
    for slug_name, info in APPS.items():
        src_dir = SAMPLES / slug_name
        dist = src_dir / "dist"
        dist.mkdir(exist_ok=True)
        exe_path = dist / (info["name"] + ".exe")
        if reuse and exe_path.exists():
            built[slug_name] = {"ok": True, "exe": str(exe_path),
                                "size": exe_path.stat().st_size, "build_s": 0}
            print(f"  reuse {info['name']} ({exe_path.stat().st_size / 1024 / 1024:.1f} MB)")
            continue
        cmd = [sys.executable, "-m", "PyInstaller", "--onefile",
               "--name", info["name"],
               "--distpath", str(dist),
               "--workpath", str(src_dir / "build"),
               "--specpath", str(src_dir / "build"),
               str(src_dir / "main.py")]
        if info["windowed"]:
            cmd.insert(4, "--noconsole")
        print(f"[build] {info['name']} …")
        started = time.time()
        proc = subprocess.run(cmd, capture_output=True, text=True)
        # PyInstaller names the binary without the extension on Linux
        produced = dist / info["name"]
        if produced.exists() and not exe_path.exists():
            produced.rename(exe_path)
        if proc.returncode != 0 or not exe_path.exists():
            print(f"  BUILD FAILED: {proc.stderr[-600:]}")
            built[slug_name] = {"ok": False, "error": proc.stderr[-300:]}
            continue
        size = exe_path.stat().st_size
        built[slug_name] = {"ok": True, "exe": str(exe_path), "size": size,
                            "build_s": round(time.time() - started, 1)}
        print(f"  ok — {size / 1024 / 1024:.1f} MB in {built[slug_name]['build_s']}s")
    return built


def port_apps(built: dict) -> dict:
    from openport.cli import main as cli_main
    results = {}
    for slug_name, info in APPS.items():
        if not built.get(slug_name, {}).get("ok"):
            results[slug_name] = {"port_ok": False, "why": "build failed"}
            continue
        workdir = OUT / slug_name
        workdir.mkdir(parents=True, exist_ok=True)
        import os
        old_cwd = os.getcwd()
        os.chdir(workdir)
        try:
            rc = cli_main(["--no-banner", "port", built[slug_name]["exe"]])
        except Exception as exc:               # never let one app kill the battery
            print(f"  port crashed: {exc}")
            rc = 2
        finally:
            os.chdir(old_cwd)
        manifest = {}
        op = workdir / "openport-output" / info["name"] / "openport.json"
        for candidate in (op, *(workdir).rglob("openport.json")):
            try:
                manifest = json.loads(Path(candidate).read_text(encoding="utf-8"))
                break
            except Exception:
                continue
        results[slug_name] = {"port_ok": rc == 0, "rc": rc, "manifest": manifest}
        print(f"[port] {info['name']}: rc={rc} strategy={manifest.get('strategy')}")
    return results


def check_projects(port_results: dict, built: dict) -> dict:
    from openport.core.validator import validate_project
    checks = {}
    for slug_name, info in APPS.items():
        pr = port_results.get(slug_name, {})
        if not pr.get("port_ok"):
            checks[slug_name] = {"validated": False, "why": "port failed"}
            continue
        # locate the generated project folder under this sample's output root
        workdir = OUT / slug_name / "openport-output" / info["name"]
        candidates = []
        for pattern in ("*-android", "*-pygame-android", "*-buildozer"):
            candidates += [p for p in workdir.rglob(pattern) if p.is_dir()]
        if not candidates:
            checks[slug_name] = {"validated": False, "why": "no project folder under " + str(workdir)}
            continue
        project = candidates[0]
        report = validate_project(project)
        checks[slug_name] = {
            "validated": True,
            "project": str(project),
            "kind": report.kind,
            "ok": report.ok,
            "passed": sum(1 for c in report.checks if c.ok),
            "total": len(report.checks),
            "failed": [{"name": c.name, "detail": c.detail} for c in report.failed],
        }
        status = "OK" if report.ok else f"{checks[slug_name]['passed']}/{checks[slug_name]['total']}"
        print(f"[check] {info['name']}: {status} ({report.kind})")
        for f in report.failed:
            print(f"    FAIL {f.name}: {f.detail}")
    return checks


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--write", action="store_true", help="only write sources")
    parser.add_argument("--build", action="store_true", help="only build")
    parser.add_argument("--no-build", action="store_true",
                        help="reuse existing dist/*.exe (fast re-port)")
    args = parser.parse_args()

    if args.list:
        for i, (slug_name, info) in enumerate(APPS.items(), 1):
            print(f"{i:2d}. {info['name']:12s} [{info['strategy']:16s}] {info['summary']}")
        return 0

    print("== OpenPort sample battery ==")
    write_sources()
    if args.write:
        return 0
    built = build_apps(reuse=args.no_build)
    if not any(b.get("ok") for b in built.values()):
        print("no apps built — stopping")
        return 1
    port_results = port_apps(built)
    checks = check_projects(port_results, built)

    ok_ports = sum(1 for r in port_results.values() if r.get("port_ok"))
    ok_projects = sum(1 for r in checks.values()
                     if r.get("validated") and r.get("ok"))
    summary = {
        "app_count": len(APPS),
        "built": built, "ports": {k: {kk: vv for kk, vv in v.items()
                                       if kk != "manifest"}
                                  for k, v in port_results.items()},
        "checks": checks,
        "headline": f"{ok_ports}/{len(APPS)} ported · {ok_projects}/{len(APPS)} projects pass validation",
    }
    RESULTS.write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\\n{summary['headline']}")
    return 0 if ok_projects == len(APPS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
