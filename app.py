#!/usr/bin/env python3
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import sys
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import gi  # noqa: E402

gi.require_version("Gtk", "3.0")
from gi.repository import Gdk, GLib, Gtk, Pango  # noqa: E402

import cairo  # noqa: E402

import collector  # noqa: E402
import common  # noqa: E402

INDICATOR_LIB = None
try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator  # type: ignore

    INDICATOR_LIB = "ayatana"
except Exception:
    try:
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3 as AppIndicator  # type: ignore

        INDICATOR_LIB = "appindicator"
    except Exception:
        AppIndicator = None  # type: ignore


IOS_DARK = {
    "bg": "#000000",
    "card": "#1C1C1E",
    "card2": "#2C2C2E",
    "sep": "#38383A",
    "fg": "#FFFFFF",
    "muted": "#8E8E93",
    "green": "#30D158",
    "blue": "#0A84FF",
    "orange": "#FF9F0A",
    "red": "#FF453A",
    "purple": "#BF5AF2",
    "teal": "#64D2FF",
    "seg_bg": "#1C1C1E",
    "seg_active": "#3A3A3C",
    "header": "#0E0E10",
    "track": "#2C2C2E",
}

IOS_LIGHT = {
    "bg": "#F2F2F7",
    "card": "#FFFFFF",
    "card2": "#E5E5EA",
    "sep": "#D1D1D6",
    "fg": "#000000",
    "muted": "#6E6E73",
    "green": "#34C759",
    "blue": "#007AFF",
    "orange": "#FF9500",
    "red": "#FF3B30",
    "purple": "#AF52DE",
    "teal": "#32ADE6",
    "seg_bg": "#E5E5EA",
    "seg_active": "#FFFFFF",
    "header": "#F2F2F7",
    "track": "#E5E5EA",
}

BADGE_PALETTE = [
    ("#0A84FF", "#0055D4"),
    ("#30D158", "#1E9E40"),
    ("#FF9F0A", "#E06D00"),
    ("#FF453A", "#C92A2A"),
    ("#BF5AF2", "#7E22CE"),
    ("#64D2FF", "#0088CC"),
    ("#FF375F", "#BE123C"),
    ("#5E5CE6", "#3730A3"),
]


def hex_rgb(color: str) -> tuple[float, float, float]:
    c = color.lstrip("#")
    return (int(c[0:2], 16) / 255.0, int(c[2:4], 16) / 255.0, int(c[4:6], 16) / 255.0)


def rounded_rect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    if w <= 0 or h <= 0:
        return
    r = max(0.0, min(r, w / 2.0, h / 2.0))
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


def build_css(p: dict[str, str]) -> bytes:
    css = f"""
    window, .bw-root {{
        background-color: {p['bg']};
        color: {p['fg']};
        font-family: "SF Pro Display", "SF Pro Text", "Inter", "Ubuntu Sans", "Ubuntu", sans-serif;
    }}
    headerbar.bw-header {{
        background-color: {p['header']};
        background-image: none;
        border-bottom: 1px solid {p['sep']};
        box-shadow: none;
        color: {p['fg']};
        padding: 4px 10px;
    }}
    headerbar.bw-header .title {{
        color: {p['fg']};
        font-weight: 700;
        font-size: 15px;
    }}
    headerbar.bw-header .subtitle {{
        color: {p['muted']};
        font-size: 11px;
    }}
    .ios-card {{
        background-color: {p['card']};
        border-radius: 16px;
        border: 1px solid {p['sep']};
        padding: 14px 16px;
    }}
    .ios-row {{
        padding: 9px 2px;
        border-bottom: 1px solid {p['sep']};
    }}
    .ios-row-last {{
        padding: 9px 2px;
        border-bottom: none;
    }}
    .ios-seg-box {{
        background-color: {p['seg_bg']};
        border-radius: 11px;
        padding: 3px;
        border: 1px solid {p['sep']};
    }}
    button.ios-seg {{
        background-color: transparent;
        background-image: none;
        border: none;
        box-shadow: none;
        border-radius: 8px;
        color: {p['muted']};
        font-weight: 600;
        font-size: 13px;
        padding: 5px 14px;
        min-height: 22px;
    }}
    button.ios-seg:hover {{
        color: {p['fg']};
    }}
    button.ios-seg.active {{
        background-color: {p['seg_active']};
        color: {p['fg']};
        box-shadow: 0 1px 3px rgba(0,0,0,0.28);
    }}
    button.ios-icon-btn {{
        background-color: {p['card2']};
        background-image: none;
        border: none;
        box-shadow: none;
        border-radius: 9px;
        color: {p['fg']};
        padding: 5px 10px;
        font-size: 12px;
        font-weight: 600;
        min-height: 22px;
    }}
    button.ios-icon-btn:hover {{
        background-color: {p['blue']};
        color: #FFFFFF;
    }}
    button.ios-app-btn {{
        background-color: transparent;
        background-image: none;
        border: none;
        box-shadow: none;
        border-radius: 10px;
        padding: 7px 6px;
        color: {p['fg']};
    }}
    button.ios-app-btn:hover {{
        background-color: {p['card2']};
    }}
    .ios-pill {{
        background-color: {p['card2']};
        border-radius: 12px;
        padding: 8px 12px;
    }}
    .hero-pct {{
        font-size: 46px;
        font-weight: 700;
        color: {p['fg']};
    }}
    .section-title {{
        font-size: 12px;
        font-weight: 700;
        color: {p['muted']};
        letter-spacing: 0.4px;
    }}
    .card-title {{
        font-size: 15px;
        font-weight: 700;
        color: {p['fg']};
    }}
    .muted {{
        color: {p['muted']};
        font-size: 12px;
    }}
    .val-big {{
        font-size: 16px;
        font-weight: 700;
        color: {p['fg']};
    }}
    .val-green {{ color: {p['green']}; font-weight: 700; }}
    .val-blue {{ color: {p['blue']}; font-weight: 700; }}
    .val-orange {{ color: {p['orange']}; font-weight: 700; }}
    .val-red {{ color: {p['red']}; font-weight: 700; }}
    .health-pct {{
        font-size: 38px;
        font-weight: 700;
    }}
    scrollbar slider {{
        background-color: {p['sep']};
        border-radius: 4px;
        min-width: 6px;
    }}
    """
    return css.encode("utf-8")


class BatteryPillWidget(Gtk.DrawingArea):
    def __init__(self, app_ref: "BattWatchApp") -> None:
        super().__init__()
        self.app_ref = app_ref
        self.set_size_request(96, 48)
        self.percent = 0.0
        self.status = "Unknown"
        self.connect("draw", self.on_draw)

    def update_state(self, percent: float, status: str) -> None:
        self.percent = max(0.0, min(100.0, percent))
        self.status = status
        self.queue_draw()

    def on_draw(self, _widget: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app_ref.palette()
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        bw, bh = min(82.0, w - 12.0), min(40.0, h - 8.0)
        bx = (w - bw - 6.0) / 2.0
        by = (h - bh) / 2.0

        # Outer shell
        cr.set_source_rgba(*hex_rgb(p["muted"]), 0.65)
        cr.set_line_width(2.2)
        rounded_rect(cr, bx, by, bw, bh, 9.0)
        cr.stroke()

        # Terminal nub
        nub_w, nub_h = 4.2, bh * 0.36
        cr.set_source_rgba(*hex_rgb(p["muted"]), 0.65)
        rounded_rect(cr, bx + bw + 2.5, by + (bh - nub_h) / 2.0, nub_w, nub_h, 2.0)
        cr.fill()

        # Fill
        pad = 4.0
        fw = max(0.0, (bw - pad * 2.0) * (self.percent / 100.0))
        fh = bh - pad * 2.0
        if self.status == "Charging":
            fc = p["green"]
        elif self.percent <= 20:
            fc = p["red"]
        elif self.percent <= 35:
            fc = p["orange"]
        else:
            fc = p["green"]
        if fw > 1.5:
            cr.set_source_rgb(*hex_rgb(fc))
            rounded_rect(cr, bx + pad, by + pad, fw, fh, 5.5)
            cr.fill()

        # Charging bolt overlay
        if self.status == "Charging":
            cx, cy = bx + bw / 2.0, by + bh / 2.0
            cr.set_source_rgba(1.0, 1.0, 1.0, 0.95)
            cr.move_to(cx + 2.0, cy - 11.0)
            cr.line_to(cx - 6.0, cy + 1.0)
            cr.line_to(cx - 0.5, cy + 1.0)
            cr.line_to(cx - 2.0, cy + 11.0)
            cr.line_to(cx + 6.0, cy - 1.0)
            cr.line_to(cx + 0.5, cy - 1.0)
            cr.close_path()
            cr.fill()
        return False


class AppBadgeWidget(Gtk.DrawingArea):
    def __init__(self, app_name: str, icon_name: str, size: int = 34) -> None:
        super().__init__()
        self.app_name = app_name
        self.icon_name = icon_name
        self.size = size
        self.set_size_request(size, size)
        self.set_valign(Gtk.Align.CENTER)
        self.pixbuf = self._load_icon(icon_name, size - 4)
        self.connect("draw", self.on_draw)

    @staticmethod
    def _load_icon(icon_name: str, px: int):
        try:
            theme = Gtk.IconTheme.get_default()
            if theme and icon_name and theme.has_icon(icon_name):
                return theme.load_icon(icon_name, px, Gtk.IconLookupFlags.FORCE_SIZE)
        except Exception:
            pass
        return None

    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        s = float(self.size)
        if self.pixbuf is not None:
            rounded_rect(cr, 0, 0, s, s, 8.5)
            cr.clip()
            ox = (s - self.pixbuf.get_width()) / 2.0
            oy = (s - self.pixbuf.get_height()) / 2.0
            Gdk.cairo_set_source_pixbuf(cr, self.pixbuf, ox, oy)
            cr.paint()
            return False

        h_idx = int(hashlib.md5(self.app_name.encode("utf-8")).hexdigest()[:6], 16) % len(BADGE_PALETTE)
        c1, c2 = BADGE_PALETTE[h_idx]
        grad = cairo.LinearGradient(0, 0, 0, s)
        grad.add_color_stop_rgb(0.0, *hex_rgb(c1))
        grad.add_color_stop_rgb(1.0, *hex_rgb(c2))
        cr.set_source(grad)
        rounded_rect(cr, 0, 0, s, s, 8.5)
        cr.fill()

        letters = "".join(w[0] for w in self.app_name.split()[:2] if w).upper() or self.app_name[:1].upper()
        cr.set_source_rgb(1.0, 1.0, 1.0)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12.5 if len(letters) > 1 else 14.5)
        ext = cr.text_extents(letters)
        cr.move_to((s - ext.width) / 2.0 - ext.x_bearing, (s - ext.height) / 2.0 - ext.y_bearing)
        cr.show_text(letters)
        return False


class RoundedBarWidget(Gtk.DrawingArea):
    def __init__(self, app_ref: "BattWatchApp", ratio: float, color_key: str) -> None:
        super().__init__()
        self.app_ref = app_ref
        self.ratio = max(0.0, min(1.0, ratio))
        self.color_key = color_key
        self.set_size_request(120, 7)
        self.set_hexpand(True)
        self.connect("draw", self.on_draw)

    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app_ref.palette()
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        cr.set_source_rgb(*hex_rgb(p["track"]))
        rounded_rect(cr, 0, 0, w, h, h / 2.0)
        cr.fill()
        fw = w * self.ratio
        if fw > 0.5:
            cr.set_source_rgb(*hex_rgb(p.get(self.color_key, p["green"])))
            rounded_rect(cr, 0, 0, max(fw, h), h, h / 2.0)
            cr.fill()
        return False


class BatteryChartWidget(Gtk.DrawingArea):
    """iOS Settings -> Battery Level graph (0-100% + green charging bar underneath + hover tooltip)."""

    def __init__(self, app_ref: "BattWatchApp") -> None:
        super().__init__()
        self.app_ref = app_ref
        self.points: list[dict[str, Any]] = []
        self.range_key = "24h"
        self.hover_x: float | None = None
        self.set_size_request(-1, 152)
        self.set_hexpand(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.on_draw)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("leave-notify-event", self._on_leave)

    def set_data(self, points: list[dict[str, Any]], range_key: str) -> None:
        self.points = points
        self.range_key = range_key
        self.queue_draw()

    def _on_motion(self, _w: Gtk.Widget, ev: Gdk.EventMotion) -> bool:
        self.hover_x = ev.x
        self.queue_draw()
        return False

    def _on_leave(self, _w: Gtk.Widget, _ev: Gdk.EventCrossing) -> bool:
        self.hover_x = None
        self.queue_draw()
        return False

    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app_ref.palette()
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        pad_l, pad_r, pad_t, pad_b = 10.0, 38.0, 12.0, 26.0
        cw = max(10.0, w - pad_l - pad_r)
        ch = max(10.0, h - pad_t - pad_b)

        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10.0)

        # Horizontal dashed grid
        for pct in (0, 50, 100):
            yy = pad_t + ch * (1.0 - pct / 100.0)
            cr.set_source_rgba(*hex_rgb(p["sep"]), 0.75)
            cr.set_line_width(1.0)
            cr.set_dash([3.0, 4.0] if pct == 50 else [])
            cr.move_to(pad_l, yy)
            cr.line_to(pad_l + cw, yy)
            cr.stroke()
            cr.set_dash([])
            cr.set_source_rgb(*hex_rgb(p["muted"]))
            cr.move_to(pad_l + cw + 6.0, yy + 3.5)
            cr.show_text(f"{pct}%")

        if len(self.points) < 2:
            cr.set_source_rgb(*hex_rgb(p["muted"]))
            cr.set_font_size(12.0)
            msg = "Накапливаю точки истории… (обновляется каждую минуту)"
            ext = cr.text_extents(msg)
            cr.move_to(pad_l + (cw - ext.width) / 2.0, pad_t + ch / 2.0)
            cr.show_text(msg)
            return False

        ts_min = self.points[0]["ts"]
        ts_max = max(self.points[-1]["ts"], ts_min + 60)

        def x_of(ts: float) -> float:
            return pad_l + cw * ((ts - ts_min) / (ts_max - ts_min))

        def y_of(pct: float) -> float:
            return pad_t + ch * (1.0 - max(0.0, min(100.0, pct)) / 100.0)

        # Charging band strip along bottom
        strip_y = pad_t + ch + 3.0
        for i in range(len(self.points) - 1):
            pt = self.points[i]
            if pt.get("charging"):
                x1 = x_of(pt["ts"])
                x2 = x_of(self.points[i + 1]["ts"])
                cr.set_source_rgba(*hex_rgb(p["green"]), 0.55)
                cr.rectangle(x1, strip_y, max(1.5, x2 - x1), 3.0)
                cr.fill()

        # Area fill
        grad = cairo.LinearGradient(0, pad_t, 0, pad_t + ch)
        gr, gg, gb = hex_rgb(p["green"])
        grad.add_color_stop_rgba(0.0, gr, gg, gb, 0.40)
        grad.add_color_stop_rgba(1.0, gr, gg, gb, 0.03)

        cr.move_to(x_of(self.points[0]["ts"]), pad_t + ch)
        for pt in self.points:
            cr.line_to(x_of(pt["ts"]), y_of(pt["percent"]))
        cr.line_to(x_of(self.points[-1]["ts"]), pad_t + ch)
        cr.close_path()
        cr.set_source(grad)
        cr.fill()

        # Stroke line
        cr.set_source_rgb(gr, gg, gb)
        cr.set_line_width(2.2)
        cr.move_to(x_of(self.points[0]["ts"]), y_of(self.points[0]["percent"]))
        for pt in self.points[1:]:
            cr.line_to(x_of(pt["ts"]), y_of(pt["percent"]))
        cr.stroke()

        # X axis labels
        cr.set_font_size(10.0)
        cr.set_source_rgb(*hex_rgb(p["muted"]))
        fmt = "%H:%M" if self.range_key == "24h" else "%d.%m"
        ticks = 5
        for i in range(ticks):
            frac = i / (ticks - 1)
            t_val = ts_min + frac * (ts_max - ts_min)
            label = datetime.fromtimestamp(t_val).strftime(fmt)
            ext = cr.text_extents(label)
            tx = pad_l + frac * cw - ext.width / 2.0
            tx = max(pad_l, min(pad_l + cw - ext.width, tx))
            cr.move_to(tx, h - 6.0)
            cr.show_text(label)

        # Hover tooltip
        if self.hover_x is not None and pad_l <= self.hover_x <= pad_l + cw:
            nearest = min(self.points, key=lambda pt: abs(x_of(pt["ts"]) - self.hover_x))
            nx, ny = x_of(nearest["ts"]), y_of(nearest["percent"])
            cr.set_source_rgba(*hex_rgb(p["muted"]), 0.55)
            cr.set_line_width(1.0)
            cr.move_to(nx, pad_t)
            cr.line_to(nx, pad_t + ch)
            cr.stroke()

            cr.set_source_rgb(gr, gg, gb)
            cr.arc(nx, ny, 4.5, 0, 2 * math.pi)
            cr.fill()
            cr.set_source_rgb(1, 1, 1)
            cr.arc(nx, ny, 2.0, 0, 2 * math.pi)
            cr.fill()

            st = "⚡" if nearest.get("charging") else ""
            t_fmt = datetime.fromtimestamp(nearest["ts"]).strftime("%d.%m %H:%M")
            text = f"{t_fmt}  •  {nearest['percent']:.0f}% {st}  •  {nearest.get('power_w', 0.0):.1f} Вт"
            cr.set_font_size(10.5)
            ext = cr.text_extents(text)
            tw, th = ext.width + 14.0, 22.0
            tx = nx + 10.0 if nx + 10.0 + tw < w - 4 else nx - tw - 10.0
            ty = max(4.0, min(pad_t + ch - th, ny - th / 2.0))
            cr.set_source_rgba(*hex_rgb(p["card2"]), 0.96)
            rounded_rect(cr, tx, ty, tw, th, 7.0)
            cr.fill()
            cr.set_source_rgba(*hex_rgb(p["sep"]), 0.9)
            cr.set_line_width(1.0)
            rounded_rect(cr, tx, ty, tw, th, 7.0)
            cr.stroke()
            cr.set_source_rgb(*hex_rgb(p["fg"]))
            cr.move_to(tx + 7.0, ty + 14.5)
            cr.show_text(text)
        return False


class PowerBarsWidget(Gtk.DrawingArea):
    """iOS-style blue vertical activity/power bars."""

    def __init__(self, app_ref: "BattWatchApp") -> None:
        super().__init__()
        self.app_ref = app_ref
        self.buckets: list[dict[str, Any]] = []
        self.range_key = "24h"
        self.hover_x: float | None = None
        self.set_size_request(-1, 108)
        self.set_hexpand(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.on_draw)
        self.connect("motion-notify-event", self._on_motion)
        self.connect("leave-notify-event", self._on_leave)

    def set_data(self, buckets: list[dict[str, Any]], range_key: str) -> None:
        self.buckets = buckets
        self.range_key = range_key
        self.queue_draw()

    def _on_motion(self, _w: Gtk.Widget, ev: Gdk.EventMotion) -> bool:
        self.hover_x = ev.x
        self.queue_draw()
        return False

    def _on_leave(self, _w: Gtk.Widget, _ev: Gdk.EventCrossing) -> bool:
        self.hover_x = None
        self.queue_draw()
        return False

    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app_ref.palette()
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        pad_l, pad_r, pad_t, pad_b = 10.0, 38.0, 10.0, 22.0
        cw = max(10.0, w - pad_l - pad_r)
        ch = max(10.0, h - pad_t - pad_b)

        max_w = max([b["avg_w"] for b in self.buckets], default=0.0)
        max_w = max(10.0, math.ceil(max_w / 10.0) * 10.0)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(9.5)
        for frac, val in ((0.0, 0), (1.0, int(max_w))):
            yy = pad_t + ch * (1.0 - frac)
            cr.set_source_rgba(*hex_rgb(p["sep"]), 0.7)
            cr.set_line_width(1.0)
            cr.move_to(pad_l, yy)
            cr.line_to(pad_l + cw, yy)
            cr.stroke()
            cr.set_source_rgb(*hex_rgb(p["muted"]))
            cr.move_to(pad_l + cw + 5.0, yy + 3.0)
            cr.show_text(f"{val}W")

        n = len(self.buckets)
        if n == 0:
            return False
        step = cw / n
        bar_w = max(2.0, step * 0.62)
        br, bg, bb = hex_rgb(p["blue"])
        hovered_idx: int | None = None

        for i, b in enumerate(self.buckets):
            bx = pad_l + i * step + (step - bar_w) / 2.0
            bh = (b["avg_w"] / max_w) * ch if max_w > 0 else 0.0
            by = pad_t + ch - bh
            is_h = self.hover_x is not None and pad_l + i * step <= self.hover_x < pad_l + (i + 1) * step
            if is_h:
                hovered_idx = i
            if bh > 0.6:
                cr.set_source_rgba(br, bg, bb, 1.0 if is_h else (0.85 if b["has_data"] else 0.25))
                rounded_rect(cr, bx, by, bar_w, max(bh, 2.5), min(3.5, bar_w / 2.0))
                cr.fill()
            else:
                cr.set_source_rgba(*hex_rgb(p["track"]), 0.7)
                rounded_rect(cr, bx, pad_t + ch - 2.0, bar_w, 2.0, 1.0)
                cr.fill()

        # Labels
        cr.set_source_rgb(*hex_rgb(p["muted"]))
        stride = max(1, n // 6)
        for i in range(0, n, stride):
            lbl = self.buckets[i]["label"]
            ext = cr.text_extents(lbl)
            lx = pad_l + i * step + step / 2.0 - ext.width / 2.0
            lx = max(pad_l, min(pad_l + cw - ext.width, lx))
            cr.move_to(lx, h - 5.0)
            cr.show_text(lbl)

        if hovered_idx is not None:
            b = self.buckets[hovered_idx]
            text = f"{b['label']}  •  {b['avg_w']:.1f} Вт (ср.)"
            cr.set_font_size(10.0)
            ext = cr.text_extents(text)
            tw, th = ext.width + 12.0, 20.0
            nx = pad_l + hovered_idx * step + step / 2.0
            tx = max(4.0, min(w - tw - 4.0, nx - tw / 2.0))
            cr.set_source_rgba(*hex_rgb(p["card2"]), 0.96)
            rounded_rect(cr, tx, 2.0, tw, th, 6.0)
            cr.fill()
            cr.set_source_rgb(*hex_rgb(p["fg"]))
            cr.move_to(tx + 6.0, 15.5)
            cr.show_text(text)
        return False


class HealthTrendWidget(Gtk.DrawingArea):
    def __init__(self, app_ref: "BattWatchApp") -> None:
        super().__init__()
        self.app_ref = app_ref
        self.rows: list[dict[str, Any]] = []
        self.set_size_request(-1, 118)
        self.set_hexpand(True)
        self.connect("draw", self.on_draw)

    def set_data(self, rows: list[dict[str, Any]]) -> None:
        self.rows = rows
        self.queue_draw()

    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app_ref.palette()
        w = self.get_allocated_width()
        h = self.get_allocated_height()
        pad_l, pad_r, pad_t, pad_b = 12.0, 42.0, 12.0, 22.0
        cw = max(10.0, w - pad_l - pad_r)
        ch = max(10.0, h - pad_t - pad_b)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(9.5)

        if len(self.rows) < 2:
            cr.set_source_rgb(*hex_rgb(p["muted"]))
            msg = "Тренд деградации появится после нескольких дней замеров"
            ext = cr.text_extents(msg)
            cr.move_to(max(pad_l, (w - ext.width) / 2.0), h / 2.0)
            cr.show_text(msg)
            return False

        vals = [r["health_pct"] for r in self.rows]
        lo = max(0.0, math.floor((min(vals) - 2.0) / 5.0) * 5.0)
        hi = min(105.0, math.ceil((max(vals) + 2.0) / 5.0) * 5.0)
        if hi - lo < 5.0:
            hi = lo + 5.0

        for val in (lo, (lo + hi) / 2.0, hi):
            yy = pad_t + ch * (1.0 - (val - lo) / (hi - lo))
            cr.set_source_rgba(*hex_rgb(p["sep"]), 0.7)
            cr.move_to(pad_l, yy)
            cr.line_to(pad_l + cw, yy)
            cr.stroke()
            cr.set_source_rgb(*hex_rgb(p["muted"]))
            cr.move_to(pad_l + cw + 5.0, yy + 3.0)
            cr.show_text(f"{val:.0f}%")

        cr.set_source_rgb(*hex_rgb(p["orange"]))
        cr.set_line_width(2.2)
        n = len(self.rows)
        for i, r in enumerate(self.rows):
            xx = pad_l + (i / (n - 1)) * cw
            yy = pad_t + ch * (1.0 - (r["health_pct"] - lo) / (hi - lo))
            if i == 0:
                cr.move_to(xx, yy)
            else:
                cr.line_to(xx, yy)
        cr.stroke()

        for i in (0, n - 1):
            xx = pad_l + (i / (n - 1)) * cw
            lbl = self.rows[i]["day"][5:]
            ext = cr.text_extents(lbl)
            cr.set_source_rgb(*hex_rgb(p["muted"]))
            cr.move_to(max(pad_l, min(pad_l + cw - ext.width, xx - ext.width / 2.0)), h - 5.0)
            cr.show_text(lbl)
        return False


class BattWatchApp(Gtk.Window):
    def __init__(self) -> None:
        super().__init__(title=common.APP_NAME)
        self.settings = common.load_settings()
        self.laptop_model = common.get_laptop_model()
        self.theme_name: str = self.settings.get("theme", "dark")
        self.range_key: str = self.settings.get("range_key", "24h")
        self.app_metric: str = self.settings.get("app_metric", "pct")
        self.active_tab = "overview"

        self.css_provider = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            self.css_provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )
        self._apply_theme()

        self.set_default_size(940, 760)
        self.set_size_request(740, 560)
        self.set_position(Gtk.WindowPosition.CENTER)
        try:
            self.set_default_icon_name("battwatch")
        except Exception:
            pass

        self.indicator = None
        self.tray_available = False
        self._init_tray()

        self.last_bat: dict[str, Any] = {}
        self.last_sensors: dict[str, Any] = {}
        self.nvidia_info: str | None = None
        self._build_ui()

        self.connect("delete-event", self._on_delete_event)

        # Ensure DB has initial rows immediately on fresh start
        threading.Thread(target=self._bootstrap_and_refresh, daemon=True).start()
        GLib.timeout_add_seconds(3, self._tick_live)
        GLib.timeout_add_seconds(30, self._tick_history)

    def palette(self) -> dict[str, str]:
        return IOS_DARK if self.theme_name == "dark" else IOS_LIGHT

    def _apply_theme(self) -> None:
        self.css_provider.load_from_data(build_css(self.palette()))
        settings = Gtk.Settings.get_default()
        if settings:
            settings.set_property("gtk-application-prefer-dark-theme", self.theme_name == "dark")

    def _init_tray(self) -> None:
        if AppIndicator is None or not self.settings.get("tray_enabled", True):
            return
        try:
            ind = AppIndicator.Indicator.new(
                "battwatch-indicator",
                "battwatch",
                AppIndicator.IndicatorCategory.HARDWARE,
            )
            ind.set_status(AppIndicator.IndicatorStatus.ACTIVE)
            menu = Gtk.Menu()

            item_open = Gtk.MenuItem(label="Открыть BattWatch")
            item_open.connect("activate", lambda _w: self._show_window())
            menu.append(item_open)

            item_ref = Gtk.MenuItem(label="Обновить замер сейчас")
            item_ref.connect("activate", lambda _w: self._manual_refresh())
            menu.append(item_ref)

            menu.append(Gtk.SeparatorMenuItem())
            item_quit = Gtk.MenuItem(label="Выход")
            item_quit.connect("activate", lambda _w: Gtk.main_quit())
            menu.append(item_quit)

            menu.show_all()
            ind.set_menu(menu)
            self.indicator = ind
            self.tray_available = True
        except Exception:
            self.tray_available = False

    def _show_window(self) -> None:
        self.show_all()
        self.present()

    def _on_delete_event(self, _w: Gtk.Widget, _ev: Gdk.Event) -> bool:
        if self.tray_available:
            self.hide()
            return True
        Gtk.main_quit()
        return False

    def _build_ui(self) -> None:
        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        hb.get_style_context().add_class("bw-header")
        hb.set_title(common.APP_NAME)
        hb.set_subtitle(f"v{common.APP_VERSION} • {self.laptop_model}")
        self.set_titlebar(hb)

        btn_refresh = Gtk.Button(label="↻")
        btn_refresh.set_tooltip_text("Сделать замер и обновить графики")
        btn_refresh.get_style_context().add_class("ios-icon-btn")
        btn_refresh.connect("clicked", lambda _w: self._manual_refresh())
        hb.pack_end(btn_refresh)

        self.btn_theme = Gtk.Button(label="☀" if self.theme_name == "dark" else "☾")
        self.btn_theme.set_tooltip_text("Светлая / тёмная тема")
        self.btn_theme.get_style_context().add_class("ios-icon-btn")
        self.btn_theme.connect("clicked", self._toggle_theme)
        hb.pack_end(self.btn_theme)

        btn_export = Gtk.Button(label="Экспорт")
        btn_export.set_tooltip_text("Сохранить отчёт в ~/Downloads")
        btn_export.get_style_context().add_class("ios-icon-btn")
        btn_export.connect("clicked", lambda _w: self._export_report())
        hb.pack_start(btn_export)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        root.get_style_context().add_class("bw-root")
        self.add(root)

        # Top iOS segmented navigation bar
        nav_wrap = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        nav_wrap.set_margin_start(18)
        nav_wrap.set_margin_end(18)
        nav_wrap.set_margin_top(12)
        nav_wrap.set_margin_bottom(6)
        root.pack_start(nav_wrap, False, False, 0)

        tab_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        tab_box.get_style_context().add_class("ios-seg-box")
        self.tab_buttons: dict[str, Gtk.Button] = {}
        for key, title in (
            ("overview", "Обзор"),
            ("apps", "Приложения"),
            ("health", "Здоровье и датчики"),
        ):
            b = Gtk.Button(label=title)
            b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, k=key: self._switch_tab(k))
            tab_box.pack_start(b, False, False, 0)
            self.tab_buttons[key] = b
        nav_wrap.pack_start(tab_box, False, False, 0)

        # Right range segmented control (24h / 10d)
        range_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        range_box.get_style_context().add_class("ios-seg-box")
        self.range_buttons: dict[str, Gtk.Button] = {}
        for key, title in (("24h", "24 ч"), ("10d", "10 дн")):
            b = Gtk.Button(label=title)
            b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, k=key: self._switch_range(k))
            range_box.pack_start(b, False, False, 0)
            self.range_buttons[key] = b
        nav_wrap.pack_end(range_box, False, False, 0)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE)
        self.stack.set_transition_duration(180)
        root.pack_start(self.stack, True, True, 0)

        self.stack.add_named(self._build_overview_page(), "overview")
        self.stack.add_named(self._build_apps_page(), "apps")
        self.stack.add_named(self._build_health_page(), "health")

        self._sync_segment_styles()

    def _make_card(self, spacing: int = 10) -> Gtk.Box:
        card = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=spacing)
        card.get_style_context().add_class("ios-card")
        return card

    def _make_scroll_page(self) -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
        sw = Gtk.ScrolledWindow()
        sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        inner = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        inner.set_margin_start(18)
        inner.set_margin_end(18)
        inner.set_margin_top(8)
        inner.set_margin_bottom(18)
        sw.add(inner)
        return sw, inner

    def _build_overview_page(self) -> Gtk.Widget:
        sw, box = self._make_scroll_page()

        # Hero battery card
        hero = self._make_card(12)
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        self.hero_pill = BatteryPillWidget(self)
        top_row.pack_start(self.hero_pill, False, False, 0)

        mid = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.lbl_hero_pct = Gtk.Label(label="—%")
        self.lbl_hero_pct.set_xalign(0.0)
        self.lbl_hero_pct.get_style_context().add_class("hero-pct")
        self.lbl_hero_status = Gtk.Label(label="Чтение датчиков…")
        self.lbl_hero_status.set_xalign(0.0)
        self.lbl_hero_status.get_style_context().add_class("muted")
        mid.pack_start(self.lbl_hero_pct, False, False, 0)
        mid.pack_start(self.lbl_hero_status, False, False, 0)
        top_row.pack_start(mid, True, True, 0)

        right_health = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        right_health.set_valign(Gtk.Align.CENTER)
        t_hl = Gtk.Label(label="МАКС. ЁМКОСТЬ")
        t_hl.set_xalign(1.0)
        t_hl.get_style_context().add_class("section-title")
        self.lbl_hero_health = Gtk.Label(label="—%")
        self.lbl_hero_health.set_xalign(1.0)
        self.lbl_hero_health.get_style_context().add_class("val-green")
        self.lbl_hero_cycles = Gtk.Label(label="Циклы: —")
        self.lbl_hero_cycles.set_xalign(1.0)
        self.lbl_hero_cycles.get_style_context().add_class("muted")
        right_health.pack_start(t_hl, False, False, 0)
        right_health.pack_start(self.lbl_hero_health, False, False, 0)
        right_health.pack_start(self.lbl_hero_cycles, False, False, 0)
        top_row.pack_end(right_health, False, False, 0)
        hero.pack_start(top_row, False, False, 0)

        # Quick stat pills
        stats_grid = Gtk.Grid()
        stats_grid.set_column_spacing(8)
        stats_grid.set_column_homogeneous(True)
        self.pill_labels: dict[str, Gtk.Label] = {}
        for idx, (key, title) in enumerate(
            [
                ("power", "МОЩНОСТЬ"),
                ("voltage", "НАПРЯЖЕНИЕ"),
                ("current", "ТОК"),
                ("temp", "ТЕМПЕРАТУРА"),
                ("energy", "ЗАРЯД ВТ·Ч"),
            ]
        ):
            pill = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            pill.get_style_context().add_class("ios-pill")
            lt = Gtk.Label(label=title)
            lt.set_xalign(0.0)
            lt.get_style_context().add_class("section-title")
            lv = Gtk.Label(label="—")
            lv.set_xalign(0.0)
            lv.get_style_context().add_class("val-big")
            pill.pack_start(lt, False, False, 0)
            pill.pack_start(lv, False, False, 0)
            stats_grid.attach(pill, idx, 0, 1, 1)
            self.pill_labels[key] = lv
        hero.pack_start(stats_grid, False, False, 0)
        box.pack_start(hero, False, False, 0)

        # Graphs card (iOS Battery Level + Activity)
        charts_card = self._make_card(8)
        ch_head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        lbl_lvl = Gtk.Label(label="УРОВЕНЬ ЗАРЯДА")
        lbl_lvl.get_style_context().add_class("section-title")
        self.lbl_chart_note = Gtk.Label(label="Зелёная полоса внизу — зарядка от сети")
        self.lbl_chart_note.get_style_context().add_class("muted")
        ch_head.pack_start(lbl_lvl, False, False, 0)
        ch_head.pack_end(self.lbl_chart_note, False, False, 0)
        charts_card.pack_start(ch_head, False, False, 0)

        self.bat_chart = BatteryChartWidget(self)
        charts_card.pack_start(self.bat_chart, False, False, 0)

        lbl_pwr = Gtk.Label(label="АКТИВНОСТЬ / СРЕДНЯЯ МОЩНОСТЬ (ВТ)")
        lbl_pwr.set_xalign(0.0)
        lbl_pwr.set_margin_top(6)
        lbl_pwr.get_style_context().add_class("section-title")
        charts_card.pack_start(lbl_pwr, False, False, 0)

        self.pwr_chart = PowerBarsWidget(self)
        charts_card.pack_start(self.pwr_chart, False, False, 0)
        box.pack_start(charts_card, False, False, 0)

        # Top apps preview card
        top_card = self._make_card(6)
        th = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        tl = Gtk.Label(label="РАСХОД АККУМУЛЯТОРА ПО ПРИЛОЖЕНИЯМ")
        tl.get_style_context().add_class("section-title")
        btn_all = Gtk.Button(label="Все приложения →")
        btn_all.get_style_context().add_class("ios-icon-btn")
        btn_all.connect("clicked", lambda _w: self._switch_tab("apps"))
        th.pack_start(tl, False, False, 0)
        th.pack_end(btn_all, False, False, 0)
        top_card.pack_start(th, False, False, 0)

        self.lbl_preview_source = Gtk.Label(label="")
        self.lbl_preview_source.set_xalign(0.0)
        self.lbl_preview_source.get_style_context().add_class("muted")
        top_card.pack_start(self.lbl_preview_source, False, False, 0)

        self.overview_apps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        top_card.pack_start(self.overview_apps_box, False, False, 0)
        box.pack_start(top_card, False, False, 0)

        # System summary strip
        sys_card = self._make_card(6)
        st = Gtk.Label(label="БЫСТРЫЙ СТАТУС СИСТЕМЫ")
        st.set_xalign(0.0)
        st.get_style_context().add_class("section-title")
        sys_card.pack_start(st, False, False, 0)
        self.lbl_sys_strip = Gtk.Label(label="—")
        self.lbl_sys_strip.set_xalign(0.0)
        self.lbl_sys_strip.set_line_wrap(True)
        self.lbl_sys_strip.get_style_context().add_class("muted")
        sys_card.pack_start(self.lbl_sys_strip, False, False, 0)
        box.pack_start(sys_card, False, False, 0)
        return sw

    def _build_apps_page(self) -> Gtk.Widget:
        sw, box = self._make_scroll_page()

        ctrl_card = self._make_card(8)
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
        title_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t1 = Gtk.Label(label="Потребление по приложениям")
        t1.set_xalign(0.0)
        t1.get_style_context().add_class("card-title")
        self.lbl_apps_subtitle = Gtk.Label(label="Оценка доли расхода по CPU и дисковому I/O за время работы")
        self.lbl_apps_subtitle.set_xalign(0.0)
        self.lbl_apps_subtitle.get_style_context().add_class("muted")
        title_box.pack_start(t1, False, False, 0)
        title_box.pack_start(self.lbl_apps_subtitle, False, False, 0)
        row.pack_start(title_box, True, True, 0)

        metric_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        metric_box.get_style_context().add_class("ios-seg-box")
        self.metric_buttons: dict[str, Gtk.Button] = {}
        for key, title in (("pct", "% АКБ"), ("wh", "Вт·ч / CPU")):
            b = Gtk.Button(label=title)
            b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, k=key: self._switch_metric(k))
            metric_box.pack_start(b, False, False, 0)
            self.metric_buttons[key] = b
        row.pack_end(metric_box, False, False, 0)
        ctrl_card.pack_start(row, False, False, 0)
        box.pack_start(ctrl_card, False, False, 0)

        list_card = self._make_card(4)
        hint = Gtk.Label(label="Нажми на любое приложение, чтобы посмотреть детали (процессы, ОЗУ, I/O, время CPU)")
        hint.set_xalign(0.0)
        hint.get_style_context().add_class("muted")
        hint.set_margin_bottom(4)
        list_card.pack_start(hint, False, False, 0)
        self.full_apps_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        list_card.pack_start(self.full_apps_box, False, False, 0)
        box.pack_start(list_card, False, False, 0)

        # Live RAM top snapshot card
        ram_card = self._make_card(6)
        rt = Gtk.Label(label="СЕЙЧАС В ПАМЯТИ (ТОП ПО ОЗУ)")
        rt.set_xalign(0.0)
        rt.get_style_context().add_class("section-title")
        ram_card.pack_start(rt, False, False, 0)
        self.live_ram_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        ram_card.pack_start(self.live_ram_box, False, False, 0)
        box.pack_start(ram_card, False, False, 0)
        return sw

    def _build_health_page(self) -> Gtk.Widget:
        sw, box = self._make_scroll_page()

        # iPhone-style Battery Health hero card
        h_card = self._make_card(10)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=16)
        left = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t_cap = Gtk.Label(label="МАКСИМАЛЬНАЯ ЁМКОСТЬ")
        t_cap.set_xalign(0.0)
        t_cap.get_style_context().add_class("section-title")
        self.lbl_health_big = Gtk.Label(label="—%")
        self.lbl_health_big.set_xalign(0.0)
        self.lbl_health_big.get_style_context().add_class("health-pct")
        self.lbl_health_msg = Gtk.Label(label="—")
        self.lbl_health_msg.set_xalign(0.0)
        self.lbl_health_msg.set_line_wrap(True)
        self.lbl_health_msg.get_style_context().add_class("muted")
        left.pack_start(t_cap, False, False, 0)
        left.pack_start(self.lbl_health_big, False, False, 0)
        left.pack_start(self.lbl_health_msg, False, False, 0)
        top.pack_start(left, True, True, 0)
        h_card.pack_start(top, False, False, 0)

        self.health_rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        h_card.pack_start(self.health_rows_box, False, False, 0)
        box.pack_start(h_card, False, False, 0)

        # Degradation chart
        tr_card = self._make_card(6)
        tt = Gtk.Label(label="ТРЕНД ЁМКОСТИ ПО ДНЯМ")
        tt.set_xalign(0.0)
        tt.get_style_context().add_class("section-title")
        tr_card.pack_start(tt, False, False, 0)
        self.health_chart = HealthTrendWidget(self)
        tr_card.pack_start(self.health_chart, False, False, 0)
        box.pack_start(tr_card, False, False, 0)

        # Power profile switcher card
        self.profile_card = self._make_card(8)
        pt = Gtk.Label(label="РЕЖИМ ПИТАНИЯ (LINUX POWER PROFILES)")
        pt.set_xalign(0.0)
        pt.get_style_context().add_class("section-title")
        self.profile_card.pack_start(pt, False, False, 0)
        pbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        pbox.get_style_context().add_class("ios-seg-box")
        self.profile_buttons: dict[str, Gtk.Button] = {}
        for key, label in (
            ("power-saver", "Эконом"),
            ("balanced", "Сбалансированный"),
            ("performance", "Производительность"),
        ):
            b = Gtk.Button(label=label)
            b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, k=key: self._set_profile(k))
            pbox.pack_start(b, True, True, 0)
            self.profile_buttons[key] = b
        self.profile_card.pack_start(pbox, False, False, 0)
        box.pack_start(self.profile_card, False, False, 0)

        # Hardware & sensors card
        s_card = self._make_card(6)
        sh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        st = Gtk.Label(label="ДАТЧИКИ ЖЕЛЕЗА И СИСТЕМЫ")
        st.get_style_context().add_class("section-title")
        self.btn_gpu = Gtk.Button(label="Проверить GPU (nvidia-smi)")
        self.btn_gpu.get_style_context().add_class("ios-icon-btn")
        self.btn_gpu.connect("clicked", lambda _w: self._check_nvidia())
        sh.pack_start(st, False, False, 0)
        sh.pack_end(self.btn_gpu, False, False, 0)
        s_card.pack_start(sh, False, False, 0)

        self.sensors_rows_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        s_card.pack_start(self.sensors_rows_box, False, False, 0)
        box.pack_start(s_card, False, False, 0)

        # Peripheral batteries card (mouse, keyboard, headset if exposed in sysfs)
        self.periph_card = self._make_card(6)
        pt2 = Gtk.Label(label="ВНЕШНИЕ УСТРОЙСТВА (SYSFS)")
        pt2.set_xalign(0.0)
        pt2.get_style_context().add_class("section-title")
        self.periph_card.pack_start(pt2, False, False, 0)
        self.periph_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.periph_card.pack_start(self.periph_box, False, False, 0)
        box.pack_start(self.periph_card, False, False, 0)
        return sw

    def _kv_row(self, key_text: str, val_text: str, is_last: bool = False, val_class: str | None = None) -> Gtk.Box:
        row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        row.get_style_context().add_class("ios-row-last" if is_last else "ios-row")
        lk = Gtk.Label(label=key_text)
        lk.set_xalign(0.0)
        lk.get_style_context().add_class("muted")
        lv = Gtk.Label(label=val_text)
        lv.set_xalign(1.0)
        lv.set_line_wrap(True)
        lv.set_max_width_chars(46)
        if val_class:
            lv.get_style_context().add_class(val_class)
        row.pack_start(lk, False, False, 0)
        row.pack_end(lv, True, True, 0)
        return row

    def _sync_segment_styles(self) -> None:
        for k, b in self.tab_buttons.items():
            ctx = b.get_style_context()
            ctx.add_class("active") if k == self.active_tab else ctx.remove_class("active")
        for k, b in self.range_buttons.items():
            ctx = b.get_style_context()
            ctx.add_class("active") if k == self.range_key else ctx.remove_class("active")
        for k, b in self.metric_buttons.items():
            ctx = b.get_style_context()
            ctx.add_class("active") if k == self.app_metric else ctx.remove_class("active")

    def _switch_tab(self, key: str) -> None:
        self.active_tab = key
        self.stack.set_visible_child_name(key)
        self._sync_segment_styles()

    def _switch_range(self, key: str) -> None:
        self.range_key = key
        self.settings["range_key"] = key
        common.save_settings(self.settings)
        self._sync_segment_styles()
        threading.Thread(target=self._refresh_history_worker, daemon=True).start()

    def _switch_metric(self, key: str) -> None:
        self.app_metric = key
        self.settings["app_metric"] = key
        common.save_settings(self.settings)
        self._sync_segment_styles()
        threading.Thread(target=self._refresh_history_worker, daemon=True).start()

    def _toggle_theme(self, _w: Gtk.Widget) -> None:
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.settings["theme"] = self.theme_name
        common.save_settings(self.settings)
        self.btn_theme.set_label("☀" if self.theme_name == "dark" else "☾")
        self._apply_theme()
        self.hero_pill.queue_draw()
        self.bat_chart.queue_draw()
        self.pwr_chart.queue_draw()
        self.health_chart.queue_draw()
        self.queue_draw()

    def _set_profile(self, profile: str) -> None:
        def work() -> None:
            common.set_power_profile(profile)
            self._refresh_live_worker()

        threading.Thread(target=work, daemon=True).start()

    def _check_nvidia(self) -> None:
        self.btn_gpu.set_sensitive(False)
        self.btn_gpu.set_label("Опрос…")

        def work() -> None:
            res = common.query_nvidia_smi() or "nvidia-smi недоступен или GPU не отвечает"
            GLib.idle_add(self._on_nvidia_result, res)

        threading.Thread(target=work, daemon=True).start()

    def _on_nvidia_result(self, res: str) -> bool:
        self.nvidia_info = res
        self.btn_gpu.set_sensitive(True)
        self.btn_gpu.set_label("Проверить GPU (nvidia-smi)")
        self._render_sensors(self.last_sensors)
        return False

    def _bootstrap_and_refresh(self) -> None:
        try:
            conn = common.connect_db()
            cnt = conn.execute("SELECT COUNT(*) FROM bw_samples").fetchone()[0]
            app_cnt = conn.execute("SELECT COUNT(*) FROM bw_app_usage").fetchone()[0]
            conn.close()
            if cnt < 2:
                collector.collect_once()
                time.sleep(1.5)
                collector.collect_once()
            elif app_cnt == 0:
                collector.collect_once()
        except Exception:
            pass
        self._refresh_live_worker()
        self._refresh_history_worker()

    def _manual_refresh(self) -> None:
        def work() -> None:
            try:
                collector.collect_once()
            except Exception:
                pass
            self._refresh_live_worker()
            self._refresh_history_worker()

        threading.Thread(target=work, daemon=True).start()

    def _tick_live(self) -> bool:
        threading.Thread(target=self._refresh_live_worker, daemon=True).start()
        return True

    def _tick_history(self) -> bool:
        threading.Thread(target=self._refresh_history_worker, daemon=True).start()
        return True

    def _refresh_live_worker(self) -> None:
        bat = common.read_battery_info()
        sensors = common.read_system_sensors()
        procs = common.read_proc_snapshot()
        ram_grouped: dict[str, dict[str, Any]] = {}
        for pdata in procs.values():
            app = pdata["app"]
            g = ram_grouped.get(app)
            if g is None:
                ram_grouped[app] = {"app": app, "icon": pdata["icon"], "rss_mb": pdata["rss_mb"], "pids": 1}
            else:
                g["rss_mb"] += pdata["rss_mb"]
                g["pids"] += 1
        top_ram = sorted(ram_grouped.values(), key=lambda x: x["rss_mb"], reverse=True)[:8]
        GLib.idle_add(self._apply_live, bat, sensors, top_ram)

    def _apply_live(self, bat: dict[str, Any], sensors: dict[str, Any], top_ram: list[dict[str, Any]]) -> bool:
        self.last_bat = bat
        self.last_sensors = sensors

        if bat["present"]:
            pct = bat["percent"]
            status = bat["status"]
            self.hero_pill.update_state(pct, status)
            self.lbl_hero_pct.set_text(f"{pct:.0f}%")

            if status == "Charging":
                eta = f" • до 100%: ~{common.format_duration(bat['time_to_full_min'])}" if bat["time_to_full_min"] else ""
                self.lbl_hero_status.set_text(f"⚡ Заряжается{eta}")
            elif status == "Discharging":
                eta = f" • осталось: ~{common.format_duration(bat['time_to_empty_min'])}" if bat["time_to_empty_min"] else ""
                self.lbl_hero_status.set_text(f"От аккумулятора{eta}")
            elif status == "Full":
                self.lbl_hero_status.set_text("Полностью заряжена (от сети)")
            else:
                ac_txt = "от сети" if bat["ac_online"] else "неизвестно"
                self.lbl_hero_status.set_text(f"{status} ({ac_txt})")

            self.pill_labels["power"].set_text(f"{bat['power_w']:.1f} Вт")
            self.pill_labels["voltage"].set_text(f"{bat['voltage_v']:.2f} В" if bat["voltage_v"] else "—")
            self.pill_labels["current"].set_text(f"{bat['current_a']:.2f} А" if bat["current_a"] else "—")
            self.pill_labels["temp"].set_text(f"{bat['temp_c']:.1f} °C" if bat["temp_c"] is not None else "Н/Д")
            if bat["energy_wh"] is not None and bat["full_wh"] is not None:
                self.pill_labels["energy"].set_text(f"{bat['energy_wh']:.1f}/{bat['full_wh']:.1f}")
            else:
                self.pill_labels["energy"].set_text("—")

            if bat["health_pct"] is not None:
                hp = bat["health_pct"]
                self.lbl_hero_health.set_text(f"{hp:.1f}%")
                ctx = self.lbl_hero_health.get_style_context()
                for c in ("val-green", "val-orange", "val-red"):
                    ctx.remove_class(c)
                ctx.add_class("val-green" if hp >= 85 else ("val-orange" if hp >= 70 else "val-red"))
            self.lbl_hero_cycles.set_text(f"Циклы: {bat['cycle_count']}" if bat["cycle_count"] is not None else "Циклы: Н/Д")

            # Tray title
            if self.indicator is not None:
                prefix = "⚡" if status == "Charging" else ""
                try:
                    self.indicator.set_label(f"{prefix}{pct:.0f}% • {bat['power_w']:.1f}W", "100% • 99.9W")
                except Exception:
                    pass
        else:
            self.lbl_hero_pct.set_text("Н/Д")
            self.lbl_hero_status.set_text("Аккумулятор не обнаружен в /sys/class/power_supply")

        # Quick system strip
        freq_s = f"{sensors['cpu_freq_ghz']:.2f} ГГц" if sensors.get("cpu_freq_ghz") else "—"
        br_s = f"{sensors['brightness_pct']}%" if sensors.get("brightness_pct") is not None else "—"
        prof_map = {"power-saver": "Эконом", "balanced": "Баланс", "performance": "Произв."}
        prof_s = prof_map.get(sensors.get("power_profile") or "", "—")
        self.lbl_sys_strip.set_text(
            f"CPU: {freq_s} (load {sensors['load1']:.2f})   •   "
            f"ОЗУ: {sensors['mem_used_gb']:.1f}/{sensors['mem_total_gb']:.1f} ГБ   •   "
            f"Яркость: {br_s}   •   "
            f"Профиль: {prof_s}   •   "
            f"GPU: {sensors['gpu_state']}"
        )

        self._render_health_card(bat)
        self._render_sensors(sensors)
        self._render_peripherals(bat.get("peripherals", []))
        self._render_live_ram(top_ram)
        return False

    def _clear_box(self, box: Gtk.Box) -> None:
        for ch in box.get_children():
            box.remove(ch)

    def _render_health_card(self, bat: dict[str, Any]) -> None:
        hp = bat.get("health_pct")
        if hp is not None:
            self.lbl_health_big.set_text(f"{hp:.1f}%")
            ctx = self.lbl_health_big.get_style_context()
            for c in ("val-green", "val-orange", "val-red"):
                ctx.remove_class(c)
            if hp >= 85:
                ctx.add_class("val-green")
                msg = "Отличное состояние. Аккумулятор держит нормальную пиковую производительность."
            elif hp >= 70:
                ctx.add_class("val-orange")
                msg = "Умеренный износ. Автономность заметно ниже новой батареи, но работать ещё можно."
            else:
                ctx.add_class("val-red")
                msg = "Сильный износ. Стоит задуматься о замене аккумулятора."
            self.lbl_health_msg.set_text(msg)
        else:
            self.lbl_health_big.set_text("—%")
            self.lbl_health_msg.set_text("Недостаточно данных из драйвера батареи.")

        self._clear_box(self.health_rows_box)
        rows = [
            ("Текущая полная ёмкость", f"{bat['full_wh']:.2f} Вт·ч" + (f" ({bat['full_mah']:.0f} мА·ч)" if bat.get("full_mah") else "") if bat.get("full_wh") else "—"),
            ("Паспортная (заводская) ёмкость", f"{bat['design_wh']:.2f} Вт·ч" + (f" ({bat['design_mah']:.0f} мА·ч)" if bat.get("design_mah") else "") if bat.get("design_wh") else "—"),
            ("Износ батареи", f"{bat['wear_pct']:.1f}%" if bat.get("wear_pct") is not None else "—"),
            ("Циклы перезарядки", str(bat["cycle_count"]) if bat.get("cycle_count") is not None else "Не передаётся контроллером"),
            ("Лимит заряда (BIOS/EC)", f"{bat['charge_control_end']}%" if bat.get("charge_control_end") is not None else "100% / не задан"),
            ("Устройство / Производитель", f"{bat.get('name', '—')} • {bat.get('manufacturer', '—')}"),
            ("Модель / Технология", f"{bat.get('model', '—')} • {bat.get('technology', '—')}"),
            ("Серийный номер", str(bat.get("serial", "—"))),
        ]
        for idx, (k, v) in enumerate(rows):
            self.health_rows_box.pack_start(self._kv_row(k, v, idx == len(rows) - 1), False, False, 0)
        self.health_rows_box.show_all()

    def _render_sensors(self, sensors: dict[str, Any]) -> None:
        prof = sensors.get("power_profile")
        if prof is None:
            self.profile_card.hide()
        else:
            self.profile_card.show()
            for k, b in self.profile_buttons.items():
                ctx = b.get_style_context()
                ctx.add_class("active") if k == prof else ctx.remove_class("active")

        self._clear_box(self.sensors_rows_box)
        items: list[tuple[str, str, str | None]] = [
            ("Графика (пассивно)", sensors.get("gpu_state", "—"), None),
        ]
        if self.nvidia_info:
            items.append(("NVIDIA (nvidia-smi)", self.nvidia_info, "val-green"))
        items.extend(
            [
                ("CPU (ядра / частота)", f"{sensors.get('cpu_count', '—')} пот. • {sensors['cpu_freq_ghz']:.2f} ГГц" if sensors.get("cpu_freq_ghz") else f"{sensors.get('cpu_count', '—')} пот.", None),
                ("Нагрузка (1м / 5м)", f"{sensors.get('load1', 0):.2f} / {sensors.get('load5', 0):.2f}", None),
                ("Оперативная память", f"{sensors.get('mem_used_gb', 0):.1f} / {sensors.get('mem_total_gb', 0):.1f} ГБ", None),
                ("Диск /", f"{sensors.get('disk_used_gb', 0):.1f} / {sensors.get('disk_total_gb', 0):.1f} ГБ", None),
                ("Яркость экрана", f"{sensors['brightness_pct']}%" if sensors.get("brightness_pct") is not None else "Н/Д", None),
                ("Ядро Linux / Аптайм", f"{sensors.get('kernel', '—')} • {common.format_duration(sensors.get('uptime_min'))}", None),
            ]
        )
        for th in sensors.get("thermals", []):
            tc = th["temp_c"]
            cls = "val-red" if tc >= 85 else ("val-orange" if tc >= 70 else "val-green")
            items.append((th["label"], f"{tc:.1f} °C", cls))

        for idx, (k, v, cls) in enumerate(items):
            self.sensors_rows_box.pack_start(self._kv_row(k, v, idx == len(items) - 1, cls), False, False, 0)
        self.sensors_rows_box.show_all()

    def _render_peripherals(self, devices: list[dict[str, Any]]) -> None:
        if not devices:
            self.periph_card.hide()
            return
        self.periph_card.show()
        self._clear_box(self.periph_box)
        for idx, d in enumerate(devices):
            self.periph_box.pack_start(
                self._kv_row(d["name"], f"{d['percent']}% ({d['status']})", idx == len(devices) - 1),
                False,
                False,
                0,
            )
        self.periph_box.show_all()

    def _render_live_ram(self, top_ram: list[dict[str, Any]]) -> None:
        self._clear_box(self.live_ram_box)
        max_rss = max([r["rss_mb"] for r in top_ram], default=1.0)
        for r in top_ram:
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            row.set_margin_top(2)
            row.set_margin_bottom(2)
            badge = AppBadgeWidget(r["app"], r["icon"], 28)
            row.pack_start(badge, False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            head = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            ln = Gtk.Label(label=f"{r['app']} ({r['pids']} proc)")
            ln.set_xalign(0.0)
            lv = Gtk.Label(label=f"{r['rss_mb']:.0f} МБ")
            lv.get_style_context().add_class("muted")
            head.pack_start(ln, True, True, 0)
            head.pack_end(lv, False, False, 0)
            col.pack_start(head, False, False, 0)
            col.pack_start(RoundedBarWidget(self, r["rss_mb"] / max(1.0, max_rss), "purple"), False, False, 0)
            row.pack_start(col, True, True, 0)
            self.live_ram_box.pack_start(row, False, False, 0)
        self.live_ram_box.show_all()

    def _refresh_history_worker(self) -> None:
        now_i = int(time.time())
        span = 86400 if self.range_key == "24h" else 10 * 86400
        since = now_i - span

        conn = common.connect_db()
        try:
            raw_samples = conn.execute(
                "SELECT ts, percent, status, ac_online, power_w FROM bw_samples WHERE ts >= ? ORDER BY ts ASC",
                (since,),
            ).fetchall()

            points = [
                {
                    "ts": int(r["ts"]),
                    "percent": float(r["percent"]),
                    "charging": r["status"] == "Charging" or int(r["ac_online"] or 0) == 1,
                    "power_w": float(r["power_w"] or 0.0),
                }
                for r in raw_samples
            ]
            # Downsample gently for crisp fast rendering
            if len(points) > 260:
                step = len(points) / 260.0
                points = [points[int(i * step)] for i in range(260)]

            # Activity buckets
            n_buckets = 24 if self.range_key == "24h" else 10
            b_size = span / n_buckets
            buckets: list[dict[str, Any]] = []
            for i in range(n_buckets):
                bs = since + i * b_size
                be = bs + b_size
                vals = [float(r["power_w"] or 0.0) for r in raw_samples if bs <= int(r["ts"]) < be]
                lbl = datetime.fromtimestamp(bs).strftime("%H:%M" if self.range_key == "24h" else "%d.%m")
                buckets.append({"label": lbl, "avg_w": (sum(vals) / len(vals)) if vals else 0.0, "has_data": bool(vals)})

            # Per-app battery share (prefer discharging intervals)
            dis_count = conn.execute(
                "SELECT COUNT(*) FROM bw_app_usage WHERE ts >= ? AND is_discharging = 1",
                (since,),
            ).fetchone()[0]
            mode_dis = dis_count >= 1
            where_extra = "AND is_discharging = 1" if mode_dis else ""
            raw_apps = conn.execute(
                f"""
                SELECT
                    app_name,
                    MAX(icon_name) AS icon_name,
                    SUM(cpu_sec) AS cpu_sec,
                    SUM(io_mb) AS io_mb,
                    AVG(rss_mb) AS avg_rss,
                    MAX(pid_count) AS max_pids,
                    SUM(score) AS score,
                    SUM(est_wh) AS est_wh,
                    MAX(ts) AS last_ts
                FROM bw_app_usage
                WHERE ts >= ? {where_extra}
                GROUP BY app_name
                ORDER BY {"est_wh DESC, score DESC" if mode_dis else "score DESC"}
                LIMIT 20
                """,
                (since,),
            ).fetchall()

            total_wh = sum(float(r["est_wh"] or 0.0) for r in raw_apps)
            total_score = sum(float(r["score"] or 0.0) for r in raw_apps)
            apps_list = []
            for r in raw_apps:
                wh = float(r["est_wh"] or 0.0)
                sc = float(r["score"] or 0.0)
                if mode_dis and total_wh > 1e-6:
                    share = (wh / total_wh) * 100.0
                elif total_score > 1e-6:
                    share = (sc / total_score) * 100.0
                else:
                    share = 0.0
                apps_list.append(
                    {
                        "app_name": str(r["app_name"]),
                        "icon_name": str(r["icon_name"] or ""),
                        "cpu_sec": float(r["cpu_sec"] or 0.0),
                        "io_mb": float(r["io_mb"] or 0.0),
                        "avg_rss": float(r["avg_rss"] or 0.0),
                        "max_pids": int(r["max_pids"] or 1),
                        "est_wh": wh,
                        "share_pct": share,
                        "last_ts": int(r["last_ts"] or 0),
                    }
                )

            health_rows = [
                {"day": str(r["day"]), "health_pct": float(r["health_pct"])}
                for r in conn.execute("SELECT day, health_pct FROM bw_health_daily ORDER BY day ASC LIMIT 120").fetchall()
            ]
        finally:
            conn.close()

        GLib.idle_add(self._apply_history, points, buckets, apps_list, mode_dis, total_wh, health_rows)

    def _apply_history(
        self,
        points: list[dict[str, Any]],
        buckets: list[dict[str, Any]],
        apps_list: list[dict[str, Any]],
        mode_dis: bool,
        total_wh: float,
        health_rows: list[dict[str, Any]],
    ) -> bool:
        self.bat_chart.set_data(points, self.range_key)
        self.pwr_chart.set_data(buckets, self.range_key)
        self.health_chart.set_data(health_rows)

        period_txt = "за 24 часа" if self.range_key == "24h" else "за 10 дней"
        if not apps_list:
            src_txt = f"Собираю статистику процессов {period_txt} — подожди 1–2 минуты или нажми ↻"
        elif mode_dis:
            src_txt = f"Оценка расхода от АКБ {period_txt} (всего учтено ~{total_wh:.2f} Вт·ч, по CPU/IO)"
        else:
            src_txt = f"Ноутбук был преимущественно от сети {period_txt} — показана доля нагрузки (CPU/IO)"
        self.lbl_preview_source.set_text(src_txt)
        self.lbl_apps_subtitle.set_text(src_txt)

        self._populate_apps_list(self.overview_apps_box, apps_list[:5], mode_dis)
        self._populate_apps_list(self.full_apps_box, apps_list, mode_dis)
        return False

    def _populate_apps_list(self, container: Gtk.Box, items: list[dict[str, Any]], mode_dis: bool) -> None:
        self._clear_box(container)
        if not items:
            empty = Gtk.Label(label="Данных по процессам пока мало. Нажми ↻ через пару секунд или подожди срабатывания таймера.")
            empty.set_xalign(0.0)
            empty.set_line_wrap(True)
            empty.get_style_context().add_class("muted")
            container.pack_start(empty, False, False, 4)
            container.show_all()
            return

        max_share = max([x["share_pct"] for x in items], default=1.0)
        for item in items:
            btn = Gtk.Button()
            btn.get_style_context().add_class("ios-app-btn")
            btn.connect("clicked", lambda _w, it=item, md=mode_dis: self._show_app_dialog(it, md))

            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            row.pack_start(AppBadgeWidget(item["app_name"], item["icon_name"], 36), False, False, 0)

            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
            ln = Gtk.Label(label=item["app_name"])
            ln.set_xalign(0.0)
            ln.set_ellipsize(Pango.EllipsizeMode.END)
            top.pack_start(ln, True, True, 0)

            if self.app_metric == "pct":
                right_txt = f"{item['share_pct']:.1f}%"
            else:
                if mode_dis and item["est_wh"] > 0.005:
                    right_txt = f"{item['est_wh']:.2f} Вт·ч • CPU {common.format_cpu_time(item['cpu_sec'])}"
                else:
                    right_txt = f"CPU {common.format_cpu_time(item['cpu_sec'])} • {item['io_mb']:.0f} МБ I/O"
            lr = Gtk.Label(label=right_txt)
            lr.get_style_context().add_class("val-green" if (mode_dis and self.app_metric == "pct") else "muted")
            top.pack_end(lr, False, False, 0)
            col.pack_start(top, False, False, 0)

            ratio = item["share_pct"] / max(1.0, max_share)
            color_key = "orange" if item["share_pct"] >= 35 else ("green" if mode_dis else "blue")
            col.pack_start(RoundedBarWidget(self, ratio, color_key), False, False, 0)

            sub = Gtk.Label(
                label=f"CPU: {common.format_cpu_time(item['cpu_sec'])}   •   I/O: {item['io_mb']:.1f} МБ   •   ОЗУ: ~{item['avg_rss']:.0f} МБ"
            )
            sub.set_xalign(0.0)
            sub.get_style_context().add_class("muted")
            col.pack_start(sub, False, False, 0)

            row.pack_start(col, True, True, 0)
            btn.add(row)
            container.pack_start(btn, False, False, 0)
        container.show_all()

    def _show_app_dialog(self, item: dict[str, Any], mode_dis: bool) -> None:
        dlg = Gtk.Dialog(title=item["app_name"], transient_for=self, flags=0)
        dlg.add_button("Закрыть", Gtk.ResponseType.CLOSE)
        dlg.set_default_size(380, -1)
        area = dlg.get_content_area()
        card = self._make_card(4)
        card.set_margin_start(14)
        card.set_margin_end(14)
        card.set_margin_top(14)
        card.set_margin_bottom(10)

        rows = [
            ("Доля в периоде", f"{item['share_pct']:.1f}%"),
            ("Оценка энергии", f"{item['est_wh']:.3f} Вт·ч" if mode_dis else "Сеть (не от АКБ)"),
            ("Процессорное время", common.format_cpu_time(item["cpu_sec"])),
            ("Чтение/запись диска", f"{item['io_mb']:.1f} МБ"),
            ("Среднее ОЗУ (RSS)", f"{item['avg_rss']:.0f} МБ"),
            ("Макс. процессов", str(item["max_pids"])),
            ("Последняя активность", datetime.fromtimestamp(item["last_ts"]).strftime("%d.%m %H:%M") if item["last_ts"] else "—"),
        ]
        for idx, (k, v) in enumerate(rows):
            card.pack_start(self._kv_row(k, v, idx == len(rows) - 1), False, False, 0)
        area.add(card)
        dlg.show_all()
        dlg.run()
        dlg.destroy()

    def _export_report(self) -> None:
        dl_dir = Path.home() / "Downloads"
        dl_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        json_path = dl_dir / f"battwatch_report_{stamp}.json"
        csv_path = dl_dir / f"battwatch_samples_{stamp}.csv"

        conn = common.connect_db()
        try:
            samples = [dict(r) for r in conn.execute("SELECT * FROM bw_samples ORDER BY ts DESC LIMIT 2000").fetchall()]
            apps = [dict(r) for r in conn.execute("SELECT * FROM bw_app_usage ORDER BY ts DESC LIMIT 1000").fetchall()]
        finally:
            conn.close()

        payload = {
            "app": f"{common.APP_NAME} {common.APP_VERSION}",
            "laptop": self.laptop_model,
            "exported_at": datetime.now().isoformat(),
            "battery": self.last_bat,
            "sensors": self.last_sensors,
            "samples_count": len(samples),
            "app_rows_count": len(apps),
        }
        json_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        if samples:
            with csv_path.open("w", newline="", encoding="utf-8") as fh:
                writer = csv.DictWriter(fh, fieldnames=list(samples[0].keys()))
                writer.writeheader()
                writer.writerows(samples)

        dlg = Gtk.MessageDialog(
            transient_for=self,
            flags=0,
            message_type=Gtk.MessageType.INFO,
            buttons=Gtk.ButtonsType.OK,
            text="Отчёт сохранён",
        )
        dlg.format_secondary_text(f"JSON: {json_path}\nCSV: {csv_path}")
        dlg.run()
        dlg.destroy()


def main() -> None:
    GLib.set_prgname("battwatch")
    GLib.set_application_name(common.APP_NAME)
    win = BattWatchApp()
    win.show_all()
    Gtk.main()


if __name__ == "__main__":
    main()
