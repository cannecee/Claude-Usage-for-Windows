#!/usr/bin/env python3
"""
Claude Usage Bar for Windows
Shows Claude Pro/Max subscription usage via claude.ai session cookie.
"""

import threading
import json
import time
from pathlib import Path
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, List, Tuple

from curl_cffi import requests as cf_requests
import pystray
from PIL import Image, ImageDraw, ImageFont
import tkinter as tk

# ── Config ────────────────────────────────────────────────────────────────────

CONFIG_DIR   = Path.home() / ".config" / "claude-usage-bar"
CONFIG_FILE  = CONFIG_DIR / "config.json"
HISTORY_FILE = CONFIG_DIR / "history.json"

DARK_BG = "#0f0f1a"
CARD_BG = "#1a1a2e"
ACCENT  = "#cc85ff"
TEXT    = "#e0e0e0"
DIM     = "#888888"
GREEN   = "#6fcf97"
YELLOW  = "#f2c94c"
RED     = "#eb5757"
BLUE    = "#56ccf2"
ORANGE  = "#f2994a"

POLL_PRESETS = [
    ("5 min",  300),
    ("15 min", 900),
    ("30 min", 1800),
    ("1 hr",   3600),
]

_HEADERS = {
    "Accept":                "application/json",
    "Referer":               "https://claude.ai/",
    "anthropic-client-type": "web",
}


def load_config() -> Dict:
    if CONFIG_FILE.exists():
        try:
            return json.loads(CONFIG_FILE.read_text("utf-8"))
        except Exception:
            pass
    return {"session_key": "", "refresh_interval": 300, "always_on_top": False}


def save_config(cfg: Dict):
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_FILE.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


# ── History ───────────────────────────────────────────────────────────────────

class HistoryManager:
    MAX_ENTRIES = 2000  # ~30 days at 5-min intervals

    def __init__(self):
        self._lock    = threading.Lock()
        self._entries: List[Dict] = []
        self._load()

    def _load(self):
        if HISTORY_FILE.exists():
            try:
                data = json.loads(HISTORY_FILE.read_text("utf-8"))
                self._entries = (data if isinstance(data, list) else [])[-self.MAX_ENTRIES:]
            except Exception:
                self._entries = []

    def _save(self):
        CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        HISTORY_FILE.write_text(json.dumps(self._entries), encoding="utf-8")

    def add(self, raw: Dict):
        five  = raw.get("five_hour")  or {}
        seven = raw.get("seven_day")  or {}
        opus  = raw.get("seven_day_opus") or {}
        extra = raw.get("extra_usage") or {}
        entry = {
            "ts":        datetime.now(timezone.utc).isoformat(),
            "five_pct":  _pct(five),
            "seven_pct": _pct(seven),
            "opus_pct":  _pct(opus),
            "extra_usd": (extra.get("used_credits") or 0) if extra.get("is_enabled") else None,
        }
        with self._lock:
            self._entries.append(entry)
            self._entries = self._entries[-self.MAX_ENTRIES:]
            self._save()

    def get_range(self, hours: float) -> List[Dict]:
        cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
        with self._lock:
            return [e for e in self._entries if _parse_ts(e["ts"]) >= cutoff]


# ── Helpers ───────────────────────────────────────────────────────────────────

def _pct(block: Dict) -> float:
    v = block.get("utilization") or 0
    return v / 100.0 if v > 1 else float(v)


def _parse_ts(ts: str) -> datetime:
    try:
        return datetime.fromisoformat(ts)
    except Exception:
        return datetime.min.replace(tzinfo=timezone.utc)


def _fmt_reset(resets_at: str) -> str:
    try:
        dt   = datetime.fromisoformat(resets_at.replace("Z", "+00:00"))
        diff = dt - datetime.now(timezone.utc)
        s    = int(diff.total_seconds())
        if s <= 0:   return "now"
        if s < 60:   return f"{s}s"
        if s < 3600: return f"{s // 60}m {s % 60}s"
        if s < 86400:return f"{s // 3600}h {(s % 3600) // 60}m"
        return f"{s // 86400}d {(s % 86400) // 3600}h"
    except Exception:
        return resets_at


# ── Claude.ai API ─────────────────────────────────────────────────────────────

class ClaudeWebAPI:
    BASE = "https://claude.ai/api"

    def __init__(self, session_key: str):
        self._session = cf_requests.Session(impersonate="chrome124")
        self._cookies = {"sessionKey": session_key}

    def _get(self, path: str) -> cf_requests.Response:
        return self._session.get(
            f"{self.BASE}{path}",
            cookies=self._cookies,
            headers=_HEADERS,
            timeout=15,
        )

    def fetch_all(self) -> Dict:
        try:
            r = self._get("/organizations")
            if r.status_code != 200:
                return {"ok": False, "error": f"Could not get org ({r.status_code}) — sessionKey may be invalid."}
            orgs = r.json()
            if not orgs:
                return {"ok": False, "error": "No organization found."}
            org_id = orgs[0].get("uuid") or orgs[0].get("id")

            r2 = self._get(f"/organizations/{org_id}/usage")
            if r2.status_code != 200:
                return {"ok": False, "error": f"Could not get usage ({r2.status_code})"}

            raw    = r2.json()
            models = {}
            try:
                r3 = self._get(f"/organizations/{org_id}/usage/models")
                if r3.status_code == 200:
                    models = r3.json()
            except Exception:
                pass

            return {
                "ok":        True,
                "data":      raw,
                "models":    models,
                "fetched_at": datetime.now().isoformat(),
            }
        except Exception as exc:
            return {"ok": False, "error": str(exc)}


# ── Icon — dual horizontal bars ───────────────────────────────────────────────

def make_icon(five_pct: Optional[float] = None,
              seven_pct: Optional[float] = None,
              error: bool = False) -> Image.Image:
    size = 64
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d   = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, 62, 62], radius=10, fill=(20, 20, 40, 230))

    if error:
        d.line([16, 16, 48, 48], fill=(235, 87, 87), width=5)
        d.line([48, 16, 16, 48], fill=(235, 87, 87), width=5)
        return img

    if five_pct is None and seven_pct is None:
        try:
            font = ImageFont.truetype("arialbd.ttf", 34)
        except Exception:
            font = ImageFont.load_default()
        d.text((18, 12), "C", fill=(180, 130, 255), font=font)
        return img

    try:
        lbl_font = ImageFont.truetype("arial.ttf", 9)
        pct_font = ImageFont.truetype("arial.ttf", 10)
    except Exception:
        lbl_font = pct_font = ImageFont.load_default()

    BAR_X = 8
    BAR_W = 38
    BAR_H = 7
    TRACK = (50, 50, 80)

    def bar_fill_color(used: float):
        if used < 0.5:  return (111, 207, 151)   # green
        if used < 0.8:  return (242, 201, 76)     # yellow
        return (235, 87, 87)                       # red

    # ── 5h bar (top half) ──
    y1 = 13
    d.text((BAR_X, y1 - 10), "5h", fill=(160, 160, 200), font=lbl_font)
    d.rounded_rectangle([BAR_X, y1, BAR_X + BAR_W, y1 + BAR_H], radius=3, fill=TRACK)
    if five_pct is not None and five_pct > 0:
        fw = max(3, int(BAR_W * min(five_pct, 1.0)))
        d.rounded_rectangle([BAR_X, y1, BAR_X + fw, y1 + BAR_H],
                             radius=3, fill=bar_fill_color(five_pct))
    if five_pct is not None:
        d.text((BAR_X + BAR_W + 3, y1), f"{int(five_pct * 100)}%",
               fill=(220, 220, 220), font=pct_font)

    # ── 7d bar (bottom half) ──
    y2 = 38
    d.text((BAR_X, y2 - 10), "7d", fill=(160, 160, 200), font=lbl_font)
    d.rounded_rectangle([BAR_X, y2, BAR_X + BAR_W, y2 + BAR_H], radius=3, fill=TRACK)
    if seven_pct is not None and seven_pct > 0:
        fw = max(3, int(BAR_W * min(seven_pct, 1.0)))
        d.rounded_rectangle([BAR_X, y2, BAR_X + fw, y2 + BAR_H],
                             radius=3, fill=bar_fill_color(seven_pct))
    if seven_pct is not None:
        d.text((BAR_X + BAR_W + 3, y2), f"{int(seven_pct * 100)}%",
               fill=(220, 220, 220), font=pct_font)

    return img


# ── History Chart ─────────────────────────────────────────────────────────────

class HistoryChart(tk.Frame):
    RANGES = [("1h", 1), ("6h", 6), ("1d", 24), ("7d", 168), ("30d", 720)]
    SERIES = [
        ("5-Hour", "five_pct",  "#56ccf2"),
        ("7-Day",  "seven_pct", "#6fcf97"),
        ("Opus",   "opus_pct",  "#cc85ff"),
    ]

    def __init__(self, parent, history: HistoryManager, **kw):
        super().__init__(parent, bg=DARK_BG, **kw)
        self._history    = history
        self._range_hrs  = 24
        self._hover_x: Optional[int] = None
        self._entries: List[Dict]    = []
        self._range_btns: Dict       = {}
        self._build()

    def _build(self):
        # Range buttons
        top = tk.Frame(self, bg=DARK_BG)
        top.pack(fill="x", padx=14, pady=(6, 2))
        tk.Label(top, text="History:", bg=DARK_BG, fg=DIM,
                 font=("Segoe UI", 8)).pack(side="left", padx=(0, 6))
        for lbl, hrs in self.RANGES:
            b = tk.Label(top, text=lbl, bg=CARD_BG, fg=DIM,
                         font=("Segoe UI", 8), padx=6, pady=2, cursor="hand2")
            b.pack(side="left", padx=2)
            b.bind("<Button-1>", lambda e, h=hrs: self._set_range(h))
            self._range_btns[hrs] = b
        self._set_range(24, init=True)

        # Canvas
        self._canvas = tk.Canvas(self, bg=CARD_BG, height=110,
                                  highlightthickness=1, highlightbackground="#2a2a4a")
        self._canvas.pack(fill="x", padx=14, pady=(2, 4))
        self._canvas.bind("<Motion>",    self._on_hover)
        self._canvas.bind("<Leave>",     self._on_leave)
        self._canvas.bind("<Configure>", lambda e: self.refresh())

        # Legend
        leg = tk.Frame(self, bg=DARK_BG)
        leg.pack(fill="x", padx=14)
        for lbl, _, color in self.SERIES:
            tk.Label(leg, text="■", fg=color, bg=DARK_BG,
                     font=("Segoe UI", 8)).pack(side="left")
            tk.Label(leg, text=lbl, fg=DIM, bg=DARK_BG,
                     font=("Segoe UI", 8)).pack(side="left", padx=(0, 8))

        # Hover tooltip
        self._tooltip = tk.Label(self, text="", bg=DARK_BG, fg=TEXT,
                                  font=("Segoe UI", 8))
        self._tooltip.pack(anchor="w", padx=14, pady=(2, 4))

    def _set_range(self, hrs: int, init: bool = False):
        self._range_hrs = hrs
        for h, b in self._range_btns.items():
            b.configure(bg=ACCENT if h == hrs else CARD_BG,
                        fg="white" if h == hrs else DIM)
        if not init:
            self.refresh()

    def refresh(self):
        self._entries = self._history.get_range(self._range_hrs)
        self._draw()

    def _draw(self):
        c = self._canvas
        c.delete("all")
        W = c.winfo_width()
        H = c.winfo_height()
        if W < 20 or H < 20:
            return

        PL, PR, PT, PB = 28, 8, 8, 18
        pw = W - PL - PR
        ph = H - PT - PB

        entries = self._entries
        if not entries:
            c.create_text(W // 2, H // 2, text="No data yet",
                          fill=DIM, font=("Segoe UI", 9))
            return

        # Y axis grid
        for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
            y = PT + ph * (1 - frac)
            c.create_line(PL, y, W - PR, y, fill="#2a2a4a", dash=(2, 4))
            c.create_text(PL - 4, y, text=f"{int(frac * 100)}",
                          fill=DIM, font=("Segoe UI", 7), anchor="e")

        ts_list = [_parse_ts(e["ts"]).timestamp() for e in entries]
        ts_min, ts_max = ts_list[0], ts_list[-1]
        ts_rng = max(ts_max - ts_min, 1)

        def xy(i: int, key: str) -> Tuple[float, float]:
            x = PL + (ts_list[i] - ts_min) / ts_rng * pw
            y = PT + ph * (1 - (entries[i].get(key) or 0))
            return x, y

        for _, key, color in self.SERIES:
            pts = [xy(i, key) for i in range(len(entries))]
            if len(pts) >= 2:
                c.create_line([c for p in pts for c in p],
                              fill=color, width=1.5, smooth=True)

        # Hover crosshair
        if self._hover_x is not None:
            hx = self._hover_x
            if PL <= hx <= W - PR:
                c.create_line(hx, PT, hx, H - PB,
                              fill="#ffffff", dash=(2, 3), width=1)
                ratio = (hx - PL) / pw
                target = ts_min + ratio * ts_rng
                idx = min(range(len(ts_list)),
                          key=lambda i: abs(ts_list[i] - target))
                e = entries[idx]
                parts = [f"{lbl}: {int((e.get(key) or 0) * 100)}%"
                         for lbl, key, _ in self.SERIES]
                try:
                    ts_str = datetime.fromisoformat(e["ts"]).astimezone().strftime("%d.%m %H:%M")
                except Exception:
                    ts_str = ""
                self._tooltip.configure(text=f"{ts_str}  |  " + "  ".join(parts))

    def _on_hover(self, event):
        self._hover_x = event.x
        self._draw()

    def _on_leave(self, _event):
        self._hover_x = None
        self._tooltip.configure(text="")
        self._draw()


# ── Usage Popup ───────────────────────────────────────────────────────────────

class UsagePopup:
    def __init__(self, history: HistoryManager, cfg: Dict):
        self._history = history
        self._cfg_ref = cfg
        self._data: Optional[Dict]     = None
        self._lock  = threading.Lock()
        self._root: Optional[tk.Tk]    = None
        self._body: Optional[tk.Frame] = None
        self._dot:  Optional[tk.Label] = None
        self._pin:  Optional[tk.Label] = None
        self._chart: Optional[HistoryChart] = None
        self._always_on_top = bool(cfg.get("always_on_top", False))
        self.visible = False

    def update_data(self, data: Dict):
        with self._lock:
            self._data = data
        if self.visible and self._root:
            self._root.after(0, self._redraw)

    def show(self):
        if self.visible:
            if self._root:
                self._root.after(0, lambda: (self._root.deiconify(), self._root.lift()))
            return
        self.visible = True
        threading.Thread(target=self._run, daemon=True).start()

    def hide(self):
        if self._root:
            self._root.after(0, self._close)

    # ── Internal ──────────────────────────────────────────────────────────────

    def _close(self):
        if self._root:
            try:
                self._root.destroy()
            except Exception:
                pass
        self._root  = None
        self._body  = None
        self._dot   = None
        self._pin   = None
        self._chart = None
        self.visible = False

    def _run(self):
        root = tk.Tk()
        self._root = root
        root.title("Claude Usage")
        root.configure(bg=DARK_BG)
        root.resizable(False, False)
        root.protocol("WM_DELETE_WINDOW", self._close)
        root.attributes("-topmost", self._always_on_top)

        W, H = 400, 680
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{W}x{H}+{sw - W - 16}+{sh - H - 60}")

        # Header
        hdr = tk.Frame(root, bg=DARK_BG)
        hdr.pack(fill="x", padx=16, pady=(14, 0))
        tk.Label(hdr, text="Claude Usage", font=("Segoe UI", 14, "bold"),
                 bg=DARK_BG, fg=ACCENT).pack(side="left")
        right = tk.Frame(hdr, bg=DARK_BG)
        right.pack(side="right")
        self._dot = tk.Label(right, text="●", font=("Segoe UI", 11),
                             bg=DARK_BG, fg=DIM)
        self._dot.pack(side="right", padx=(8, 0))
        self._pin = tk.Label(
            right,
            text="📌" if self._always_on_top else "📍",
            font=("Segoe UI", 12),
            bg=DARK_BG,
            fg=(ACCENT if self._always_on_top else DIM),
            cursor="hand2",
        )
        self._pin.pack(side="right")
        self._pin.bind("<Button-1>", lambda _e: self._toggle_topmost())
        tk.Frame(root, bg=ACCENT, height=2).pack(fill="x", padx=16, pady=(8, 0))

        # Scrollable body
        outer = tk.Canvas(root, bg=DARK_BG, highlightthickness=0)
        sb = tk.Scrollbar(root, orient="vertical", command=outer.yview,
                          bg=CARD_BG, troughcolor=DARK_BG, width=7)
        outer.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        outer.pack(side="left", fill="both", expand=True)

        self._body = tk.Frame(outer, bg=DARK_BG)
        win = outer.create_window((0, 0), window=self._body, anchor="nw")
        outer.bind("<Configure>", lambda e: outer.itemconfig(win, width=e.width))
        self._body.bind("<Configure>",
                        lambda e: outer.configure(scrollregion=outer.bbox("all")))
        root.bind_all("<MouseWheel>",
                      lambda e: outer.yview_scroll(int(-e.delta / 120), "units"))

        self._redraw()
        root.mainloop()
        self.visible = False
        self._root  = None
        self._body  = None
        self._dot   = None
        self._pin   = None
        self._chart = None

    # ── Drawing ───────────────────────────────────────────────────────────────

    def _redraw(self):
        if not self._body:
            return
        for w in self._body.winfo_children():
            w.destroy()
        self._chart = None

        with self._lock:
            data = self._data

        if data is None:
            self._lbl(self._body, "Loading data…", fg=DIM, pady=30)
            return

        if not data.get("ok"):
            card = self._card()
            self._lbl(card, f"⚠  {data.get('error', 'Unknown error')}",
                      fg=RED, wraplength=340, justify="left")
            self._lbl(card, "\nRight click → Settings → enter sessionKey.", fg=DIM)
            if self._dot:
                self._dot.configure(fg=RED)
            return

        raw    = data.get("data", {})
        models = data.get("models", {})
        self._draw_usage(raw, models)
        self._draw_chart()

        foot = tk.Frame(self._body, bg=DARK_BG)
        foot.pack(fill="x", padx=16, pady=(4, 10))
        try:
            ts = datetime.fromisoformat(data["fetched_at"]).strftime("%H:%M:%S")
        except Exception:
            ts = ""
        if ts:
            self._lbl(foot, f"Updated: {ts}", fg=DIM, font_size=8)

    def _draw_usage(self, raw: Dict, models: Dict):
        five  = raw.get("five_hour")      or {}
        seven = raw.get("seven_day")      or {}
        opus  = raw.get("seven_day_opus") or {}
        extra = raw.get("extra_usage")    or {}

        if five:
            self._usage_card(
                title="5-Hour Session Limit",
                used_pct=_pct(five),
                resets_at=five.get("resets_at", ""),
                bar_color=BLUE,
                note="Triggered when too many messages are sent in a short time.",
            )
        if seven:
            self._usage_card(
                title="7-Day Limit (All Models)",
                used_pct=_pct(seven),
                resets_at=seven.get("resets_at", ""),
                bar_color=GREEN,
                note="Total weekly usage.",
            )
        if opus:
            self._usage_card(
                title="7-Day Opus Limit",
                used_pct=_pct(opus),
                resets_at=opus.get("resets_at", ""),
                bar_color=ACCENT,
                note="Separate weekly limit for Opus model.",
            )

        if models:
            self._draw_model_breakdown(models)

        if extra.get("is_enabled") and extra.get("monthly_limit"):
            used   = extra.get("used_credits") or 0
            budget = extra.get("monthly_limit") or 1
            pct_ex = used / budget
            card   = self._card()
            row    = tk.Frame(card, bg=CARD_BG)
            row.pack(fill="x")
            tk.Label(row, text="Extra Usage (Monthly)",
                     bg=CARD_BG, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(side="left")
            tk.Label(row, text=f"${used:.2f} / ${budget:.2f}",
                     bg=CARD_BG, fg=ORANGE, font=("Segoe UI", 9, "bold")).pack(side="right")
            self._progress_bar(card, pct_ex, ORANGE)
            remaining_usd = budget - used
            tk.Label(card, text=f"Remaining: ${remaining_usd:.2f}",
                     bg=CARD_BG,
                     fg=(GREEN if pct_ex < 0.5 else (YELLOW if pct_ex < 0.8 else RED)),
                     font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))

        if not (five or seven or opus):
            card = self._card()
            self._lbl(card, "No usage data found.", fg=DIM)

        if self._dot:
            self._dot.configure(fg=GREEN)

    def _toggle_topmost(self):
        self._always_on_top = not self._always_on_top
        self._cfg_ref["always_on_top"] = self._always_on_top
        try:
            save_config(self._cfg_ref)
        except Exception:
            pass

        if self._root:
            try:
                self._root.attributes("-topmost", self._always_on_top)
                if self._always_on_top:
                    self._root.lift()
            except Exception:
                pass

        if self._pin:
            self._pin.configure(
                text="📌" if self._always_on_top else "📍",
                fg=(ACCENT if self._always_on_top else DIM),
            )

    def _draw_model_breakdown(self, models: Dict):
        items: List[Dict] = []
        if isinstance(models, list):
            items = models
        elif isinstance(models, dict):
            items = [{"name": k, **v} for k, v in models.items()]
        if not items:
            return

        card = self._card()
        tk.Label(card, text="Model Breakdown",
                 bg=CARD_BG, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w", pady=(0, 4))

        MODEL_COLORS = {
            "opus":    ACCENT,
            "sonnet":  BLUE,
            "haiku":   GREEN,
        }

        for item in items[:8]:
            name = item.get("name") or item.get("model") or "Unknown"
            val  = _pct(item)
            short = name
            color = DIM
            for key, c in MODEL_COLORS.items():
                if key in name.lower():
                    short = key.capitalize()
                    color = c
                    break

            row = tk.Frame(card, bg=CARD_BG)
            row.pack(fill="x", pady=1)
            tk.Label(row, text=short, bg=CARD_BG, fg=color,
                     font=("Segoe UI", 8), width=10, anchor="w").pack(side="left")
            bar = tk.Frame(row, bg="#2a2a4a", height=6, width=180)
            bar.pack(side="left", padx=4)
            bar.pack_propagate(False)
            fill = max(0, int(180 * min(val, 1.0)))
            if fill:
                tk.Frame(bar, bg=color, height=6, width=fill).place(x=0, y=0)
            tk.Label(row, text=f"{int(val * 100)}%",
                     bg=CARD_BG, fg=DIM, font=("Segoe UI", 8)).pack(side="left", padx=4)

    def _draw_chart(self):
        tk.Frame(self._body, bg=ACCENT, height=1).pack(fill="x", padx=16, pady=(8, 0))
        tk.Label(self._body, text="Usage History",
                 bg=DARK_BG, fg=TEXT, font=("Segoe UI", 9, "bold")).pack(anchor="w", padx=16, pady=(6, 0))
        self._chart = HistoryChart(self._body, self._history)
        self._chart.pack(fill="x")
        self._chart.refresh()

    def _usage_card(self, title: str, used_pct: float,
                    resets_at: str, bar_color: str, note: str = ""):
        card = self._card()
        row  = tk.Frame(card, bg=CARD_BG)
        row.pack(fill="x")
        tk.Label(row, text=title, bg=CARD_BG, fg=TEXT,
                 font=("Segoe UI", 9, "bold")).pack(side="left")
        tk.Label(row, text=f"{int(used_pct * 100)}% used",
                 bg=CARD_BG, fg=TEXT, font=("Segoe UI", 9)).pack(side="right")
        self._progress_bar(card, used_pct, bar_color)
        remaining = max(0.0, 1.0 - used_pct)
        rem_color = GREEN if remaining > 0.5 else (YELLOW if remaining > 0.2 else RED)
        tk.Label(card, text=f"Remaining: {int(remaining * 100)}%",
                 bg=CARD_BG, fg=rem_color, font=("Segoe UI", 9)).pack(anchor="w", pady=(2, 0))
        if resets_at:
            self._lbl(card, f"Resets in: {_fmt_reset(resets_at)}", fg=DIM, font_size=8)
        if note:
            self._lbl(card, note, fg=DIM, font_size=8)

    def _progress_bar(self, parent: tk.Widget, pct: float, color: str):
        W = 344
        track = tk.Frame(parent, bg="#2a2a4a", height=7, width=W)
        track.pack(anchor="w", pady=(5, 3))
        track.pack_propagate(False)
        fill = max(0, int(W * min(pct, 1.0)))
        if fill:
            tk.Frame(track, bg=color, height=7, width=fill).place(x=0, y=0)

    def _card(self) -> tk.Frame:
        f = tk.Frame(self._body, bg=CARD_BG, padx=12, pady=10)
        f.pack(fill="x", padx=14, pady=4)
        return f

    def _lbl(self, parent, text: str, fg: str = TEXT, font_size: int = 9,
             pady: int = 0, wraplength: int = 0, justify: str = "left"):
        kw: Dict = dict(text=text, bg=parent.cget("bg"), fg=fg,
                        font=("Segoe UI", font_size), justify=justify)
        if wraplength:
            kw["wraplength"] = wraplength
        tk.Label(parent, **kw).pack(anchor="w", pady=pady)


# ── Settings Window ───────────────────────────────────────────────────────────

class SettingsWindow:
    def __init__(self, cfg: Dict, on_save):
        self.cfg     = cfg
        self.on_save = on_save

    def show(self):
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self):
        root = tk.Tk()
        root.title("Claude Usage Bar — Settings")
        root.configure(bg=DARK_BG)
        root.resizable(False, False)
        root.attributes("-topmost", True)

        W, H = 490, 430
        sw, sh = root.winfo_screenwidth(), root.winfo_screenheight()
        root.geometry(f"{W}x{H}+{(sw - W) // 2}+{(sh - H) // 2}")

        tk.Label(root, text="Settings", font=("Segoe UI", 14, "bold"),
                 bg=DARK_BG, fg=ACCENT).pack(pady=(18, 6))
        tk.Frame(root, bg=ACCENT, height=2).pack(fill="x", padx=16)

        guide = tk.Frame(root, bg=CARD_BG, padx=14, pady=10)
        guide.pack(fill="x", padx=16, pady=(12, 0))
        tk.Label(guide, text="How to get your sessionKey",
                 bg=CARD_BG, fg=ACCENT, font=("Segoe UI", 9, "bold")).pack(anchor="w")
        tk.Label(guide,
                 text=(
                     "1. Open claude.ai in your browser and sign in.\n"
                     "2. Press F12 → Application → Cookies → https://claude.ai\n"
                     "3. Copy the Value for the 'sessionKey' cookie (starts with sk-ant-sid…).\n"
                     "4. Paste it below → Save."
                 ),
                 bg=CARD_BG, fg=TEXT, font=("Segoe UI", 8),
                 justify="left").pack(anchor="w", pady=(4, 0))

        frame = tk.Frame(root, bg=DARK_BG, padx=16)
        frame.pack(fill="x", pady=(12, 0))
        tk.Label(frame, text="sessionKey:", bg=DARK_BG, fg=TEXT,
                 font=("Segoe UI", 10)).pack(anchor="w")
        key_var = tk.StringVar(value=self.cfg.get("session_key", ""))
        entry   = tk.Entry(frame, textvariable=key_var, bg=CARD_BG, fg=TEXT,
                           insertbackground=TEXT, font=("Consolas", 8),
                           relief="flat", bd=4, show="*")
        entry.pack(fill="x", pady=(4, 4))
        show_var = tk.BooleanVar()
        tk.Checkbutton(frame, text="Show", variable=show_var,
                       command=lambda: entry.configure(show="" if show_var.get() else "*"),
                       bg=DARK_BG, fg=DIM, activebackground=DARK_BG,
                       selectcolor=CARD_BG, font=("Segoe UI", 8)).pack(anchor="w")

        # Polling interval presets
        frame2 = tk.Frame(root, bg=DARK_BG, padx=16)
        frame2.pack(fill="x", pady=(14, 0))
        tk.Label(frame2, text="Refresh interval:",
                 bg=DARK_BG, fg=TEXT, font=("Segoe UI", 10)).pack(anchor="w", pady=(0, 6))
        preset_row = tk.Frame(frame2, bg=DARK_BG)
        preset_row.pack(anchor="w")

        current  = self.cfg.get("refresh_interval", 300)
        self._iv = tk.IntVar(value=current)
        btns: Dict[int, tk.Label] = {}

        for lbl, secs in POLL_PRESETS:
            b = tk.Label(preset_row, text=lbl, bg=CARD_BG, fg=DIM,
                         font=("Segoe UI", 10), padx=14, pady=6,
                         cursor="hand2", relief="flat")
            b.pack(side="left", padx=4)
            btns[secs] = b

        def select(secs: int):
            self._iv.set(secs)
            for s, b in btns.items():
                b.configure(bg=ACCENT if s == secs else CARD_BG,
                            fg="white" if s == secs else DIM)

        for lbl, secs in POLL_PRESETS:
            btns[secs].bind("<Button-1>", lambda e, s=secs: select(s))

        closest = min(POLL_PRESETS, key=lambda x: abs(x[1] - current))
        select(closest[1])

        # Buttons
        bf = tk.Frame(root, bg=DARK_BG)
        bf.pack(pady=20)

        def save():
            self.cfg["session_key"]      = key_var.get().strip()
            self.cfg["refresh_interval"] = self._iv.get()
            save_config(self.cfg)
            self.on_save(self.cfg)
            root.destroy()

        tk.Button(bf, text="  Save  ", command=save,
                  bg=ACCENT, fg="white", font=("Segoe UI", 10, "bold"),
                  padx=10, pady=6, relief="flat", cursor="hand2").pack(side="left", padx=6)
        tk.Button(bf, text="  Cancel  ", command=root.destroy,
                  bg="#2a2a4a", fg=TEXT, font=("Segoe UI", 10),
                  padx=10, pady=6, relief="flat", cursor="hand2").pack(side="left", padx=6)

        root.mainloop()


# ── Main App ──────────────────────────────────────────────────────────────────

class ClaudeUsageBar:
    def __init__(self):
        self.cfg      = load_config()
        self._history = HistoryManager()
        self._popup   = UsagePopup(self._history, self.cfg)
        self._tray: Optional[pystray.Icon] = None
        self._running = True

    def run(self):
        menu = pystray.Menu(
            pystray.MenuItem("Show Usage",  self._on_show,    default=True),
            pystray.MenuItem("Refresh Now", self._on_refresh),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Settings",    self._on_settings),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Quit",        self._on_quit),
        )
        self._tray = pystray.Icon(
            "claude-usage", make_icon(), "Claude Usage Bar", menu
        )
        threading.Thread(target=self._loop, daemon=True).start()
        threading.Thread(target=lambda: (time.sleep(0.7), self._popup.show()), daemon=True).start()
        self._tray.run()

    def _loop(self):
        time.sleep(1)
        while self._running:
            self._fetch()
            interval = int(self.cfg.get("refresh_interval", 300))
            for _ in range(interval * 10):
                if not self._running:
                    return
                time.sleep(0.1)

    def _fetch(self):
        sk = self.cfg.get("session_key", "").strip()
        if not sk:
            self._popup.update_data(
                {"ok": False, "error": "No sessionKey set. Right-click → Settings."}
            )
            self._set_icon(error=True, title="Claude Usage Bar — setup required")
            return

        result = ClaudeWebAPI(sk).fetch_all()
        self._popup.update_data(result)

        if result.get("ok"):
            raw        = result.get("data", {})
            self._history.add(raw)
            five_used  = _pct(raw.get("five_hour") or {})
            seven_used = _pct(raw.get("seven_day")  or {})
            self._set_icon(
                five_pct=five_used,
                seven_pct=seven_used,
                title=f"Claude Usage Bar — 5h: {int(five_used*100)}% · 7d: {int(seven_used*100)}% used",
            )
        else:
            self._set_icon(error=True, title="Claude Usage Bar — error")

    def _set_icon(self, five_pct: Optional[float] = None,
                  seven_pct: Optional[float] = None,
                  error: bool = False, title: str = "Claude Usage Bar"):
        if self._tray:
            self._tray.icon  = make_icon(five_pct=five_pct, seven_pct=seven_pct, error=error)
            self._tray.title = title

    def _on_show(self, *_):    self._popup.show()
    def _on_refresh(self, *_): threading.Thread(target=self._fetch, daemon=True).start()

    def _on_settings(self, *_):
        def on_save(c):
            self.cfg = c
            threading.Thread(target=self._fetch, daemon=True).start()
        SettingsWindow(dict(self.cfg), on_save).show()

    def _on_quit(self, *_):
        self._running = False
        self._popup.hide()
        if self._tray:
            self._tray.stop()


if __name__ == "__main__":
    ClaudeUsageBar().run()
