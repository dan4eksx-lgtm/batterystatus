#!/usr/bin/env python3
from __future__ import annotations
import csv, fcntl, hashlib, json, math, os, signal, sys, threading, time
from datetime import datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path: sys.path.insert(0, str(HERE))

import gi
gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("Pango", "1.0")
from gi.repository import Gtk, Gdk, GLib, Pango
import cairo
import collector, common

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppInd
except Exception:
    try:
        gi.require_version("AppIndicator3", "0.1")
        from gi.repository import AppIndicator3 as AppInd
    except Exception:
        AppInd = None

DARK = {
    "bg":"#000000", "card":"#1C1C1E", "card2":"#2C2C2E", "card_hi":"#232326",
    "sep":"#2F2F32", "fg":"#FFFFFF", "fg2":"#D1D1D6", "muted":"#8E8E93",
    "green":"#30D158", "blue":"#0A84FF", "cyan":"#64D2FF", "indigo":"#5E5CE6",
    "orange":"#FF9F0A", "red":"#FF453A", "purple":"#BF5AF2", "yellow":"#FFD60A",
    "seg":"#1C1C1E", "seg_a":"#3A3A3C", "hdr":"#0A0A0C", "trk":"#2C2C2E",
    "idle_bar":"#48484A",
}
LIGHT = {
    "bg":"#F2F2F7", "card":"#FFFFFF", "card2":"#EFEFF4", "card_hi":"#F7F7FA",
    "sep":"#E5E5EA", "fg":"#111111", "fg2":"#3C3C43", "muted":"#6E6E73",
    "green":"#34C759", "blue":"#007AFF", "cyan":"#32ADE6", "indigo":"#5856D6",
    "orange":"#FF9500", "red":"#FF3B30", "purple":"#AF52DE", "yellow":"#D4A100",
    "seg":"#E5E5EA", "seg_a":"#FFFFFF", "hdr":"#F2F2F7", "trk":"#E5E5EA",
    "idle_bar":"#AEAEB2",
}
BADGES = [
    ("#0A84FF","#0055D4"),("#30D158","#1E9E40"),("#FF9F0A","#E06D00"),
    ("#FF453A","#C92A2A"),("#BF5AF2","#7E22CE"),("#64D2FF","#0088CC"),
]

def rgb(c: str) -> tuple[float, float, float]:
    h = c.lstrip("#")
    return (int(h[0:2],16)/255.0, int(h[2:4],16)/255.0, int(h[4:6],16)/255.0)

def rrect(cr: cairo.Context, x: float, y: float, w: float, h: float, r: float) -> None:
    if w <= 0 or h <= 0: return
    r = max(0.0, min(r, w/2.0, h/2.0))
    cr.new_sub_path()
    cr.arc(x+w-r, y+r, r, -math.pi/2, 0); cr.arc(x+w-r, y+h-r, r, 0, math.pi/2)
    cr.arc(x+r, y+h-r, r, math.pi/2, math.pi); cr.arc(x+r, y+r, r, math.pi, 1.5*math.pi)
    cr.close_path()

def make_css(p: dict[str, str]) -> bytes:
    return f"""
    window, .bw-root {{
        background-color: {p['bg']};
        color: {p['fg']};
        font-family: "SF Pro Display", "Inter", "Ubuntu Sans", "Ubuntu", sans-serif;
    }}
    headerbar.bw-hdr {{
        background-color: {p['hdr']};
        background-image: none;
        border-bottom: 1px solid {p['sep']};
        box-shadow: none;
        color: {p['fg']};
        padding: 5px 12px;
    }}
    .ios-card {{
        background-color: {p['card']};
        border-radius: 18px;
        border: 1px solid {p['sep']};
        padding: 15px 17px;
    }}
    .ios-subcard {{
        background-color: {p['card2']};
        border-radius: 14px;
        padding: 11px 13px;
    }}
    .ios-pill {{
        background-color: {p['card2']};
        border-radius: 12px;
        padding: 8px 10px;
    }}
    .ios-row {{
        padding: 8px 2px;
        border-bottom: 1px solid {p['sep']};
    }}
    .ios-row-last {{
        padding: 8px 2px;
    }}
    .ios-vsep {{
        background-color: {p['sep']};
        min-width: 1px;
    }}
    .ios-seg-box {{
        background-color: {p['seg']};
        border-radius: 11px;
        padding: 3px;
        border: 1px solid {p['sep']};
    }}
    button.ios-seg {{
        background: transparent;
        background-image: none;
        border: none;
        box-shadow: none;
        border-radius: 8px;
        color: {p['muted']};
        font-weight: 600;
        font-size: 13px;
        padding: 5px 13px;
        min-height: 22px;
    }}
    button.ios-seg.active {{
        background-color: {p['seg_a']};
        color: {p['fg']};
    }}
    button.ios-btn {{
        background-color: {p['card2']};
        background-image: none;
        border: none;
        box-shadow: none;
        border-radius: 10px;
        color: {p['fg']};
        padding: 5px 11px;
        font-size: 12px;
        font-weight: 600;
        min-height: 22px;
    }}
    button.ios-btn:hover {{
        background-color: {p['blue']};
        color: #FFFFFF;
    }}
    button.ios-lp-on {{
        background-color: {p['yellow']};
        color: #000000;
    }}
    button.ios-kill {{
        background-color: {p['red']};
        background-image: none;
        border: none;
        border-radius: 10px;
        color: #FFFFFF;
        font-weight: 700;
        padding: 7px 14px;
    }}
    button.ios-app {{
        background: transparent;
        background-image: none;
        border: none;
        box-shadow: none;
        border-radius: 12px;
        padding: 7px 6px;
        color: {p['fg']};
    }}
    button.ios-app:hover {{
        background-color: {p['card2']};
    }}
    .hero-pct {{ font-size: 46px; font-weight: 700; color: {p['fg']}; }}
    .hero-eta {{ font-size: 30px; font-weight: 700; color: {p['fg']}; }}
    .tile-big {{ font-size: 23px; font-weight: 700; color: {p['fg']}; }}
    .tile-blue {{ font-size: 23px; font-weight: 700; color: {p['blue']}; }}
    .tile-green {{ font-size: 22px; font-weight: 700; color: {p['green']}; }}
    .tile-orange {{ font-size: 22px; font-weight: 700; color: {p['orange']}; }}
    .sec {{ font-size: 11px; font-weight: 700; color: {p['muted']}; }}
    .sec-blue {{ font-size: 11px; font-weight: 700; color: {p['blue']}; }}
    .ctitle {{ font-size: 15px; font-weight: 700; color: {p['fg']}; }}
    .muted {{ font-size: 12px; color: {p['muted']}; }}
    .fg2 {{ font-size: 12.5px; color: {p['fg2']}; }}
    .vbig {{ font-size: 14.5px; font-weight: 700; color: {p['fg']}; }}
    .vg {{ color: {p['green']}; font-weight: 700; }}
    .vb {{ color: {p['blue']}; font-weight: 700; }}
    .vo {{ color: {p['orange']}; font-weight: 700; }}
    .vr {{ color: {p['red']}; font-weight: 700; }}
    .chip-g {{ background-color: {p['card2']}; border-radius: 99px; padding: 3px 9px; font-size: 11px; font-weight: 700; color: {p['green']}; }}
    .chip-o {{ background-color: {p['card2']}; border-radius: 99px; padding: 3px 9px; font-size: 11px; font-weight: 700; color: {p['orange']}; }}
    .chip-b {{ background-color: {p['card2']}; border-radius: 99px; padding: 3px 9px; font-size: 11px; font-weight: 700; color: {p['blue']}; }}
    """.encode("utf-8")

class BatPill(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch") -> None:
        super().__init__(); self.app = app; self.pct = 0.0; self.st = "Unknown"
        self.set_size_request(100, 50); self.connect("draw", self.on_draw)
    def set_st(self, pct: float, st: str) -> None:
        self.pct, self.st = max(0.0, min(100.0, pct)), st; self.queue_draw()
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        bw, bh = min(84.0, w-14), min(42.0, h-8)
        bx, by = (w-bw-6)/2, (h-bh)/2
        cr.set_source_rgba(*rgb(p["muted"]), 0.65); cr.set_line_width(2.4)
        rrect(cr, bx, by, bw, bh, 11); cr.stroke()
        rrect(cr, bx+bw+2.5, by+bh*0.31, 4.5, bh*0.38, 2.2); cr.fill()
        fw = (bw-9) * (self.pct/100.0)
        fc = p["green"] if (self.st == "Charging" or self.pct > 35) else (p["red"] if self.pct <= 20 else p["orange"])
        if fw > 2.0:
            cr.set_source_rgb(*rgb(fc)); rrect(cr, bx+4.5, by+4.5, fw, bh-9, 6.5); cr.fill()
            cr.set_source_rgba(1, 1, 1, 0.16); rrect(cr, bx+4.5, by+4.5, fw, (bh-9)*0.42, 4); cr.fill()
        if self.st == "Charging":
            cx, cy = bx+bw/2, by+bh/2; cr.set_source_rgba(1, 1, 1, 0.96)
            cr.move_to(cx+2.5,cy-11); cr.line_to(cx-6.5,cy+1); cr.line_to(cx-0.5,cy+1)
            cr.line_to(cx-2.5,cy+11); cr.line_to(cx+6.5,cy-1); cr.line_to(cx+0.5,cy-1); cr.close_path(); cr.fill()
        return False

class HealthRing(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch") -> None:
        super().__init__(); self.app = app; self.pct: float | None = None
        self.set_size_request(116, 116); self.connect("draw", self.on_draw)
    def set_pct(self, pct: float | None) -> None:
        self.pct = pct; self.queue_draw()
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        cx, cy, rad = w/2.0, h/2.0, min(w, h)/2.0 - 11.0
        cr.set_line_width(10.0); cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgb(*rgb(p["trk"])); cr.arc(cx, cy, rad, 0, 2*math.pi); cr.stroke()
        if self.pct is not None:
            v = max(0.0, min(100.0, self.pct))
            col = p["green"] if v >= 85 else (p["orange"] if v >= 70 else p["red"])
            cr.set_source_rgb(*rgb(col))
            cr.arc(cx, cy, rad, -math.pi/2, -math.pi/2 + 2*math.pi*(v/100.0)); cr.stroke()
            txt = f"{v:.0f}%"
        else:
            txt = "—"
        cr.set_source_rgb(*rgb(p["fg"]))
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(24); e = cr.text_extents(txt)
        cr.move_to(cx - e.width/2 - e.x_bearing, cy - e.height/2 - e.y_bearing - 5); cr.show_text(txt)
        sub = "ёмкость"
        cr.set_source_rgb(*rgb(p["muted"])); cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10.5); e2 = cr.text_extents(sub)
        cr.move_to(cx - e2.width/2 - e2.x_bearing, cy + 16); cr.show_text(sub)
        return False

class Badge(Gtk.DrawingArea):
    def __init__(self, name: str, icon: str, sz: int = 34) -> None:
        super().__init__(); self.name, self.sz = name, sz
        self.set_size_request(sz, sz); self.set_valign(Gtk.Align.CENTER); self.pb = None
        try:
            th = Gtk.IconTheme.get_default()
            if th and icon and th.has_icon(icon): self.pb = th.load_icon(icon, sz-4, Gtk.IconLookupFlags.FORCE_SIZE)
        except Exception: pass
        self.connect("draw", self.on_draw)
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        s = float(self.sz)
        if self.pb is not None:
            rrect(cr, 0, 0, s, s, 9); cr.clip()
            Gdk.cairo_set_source_pixbuf(cr, self.pb, (s-self.pb.get_width())/2, (s-self.pb.get_height())/2); cr.paint(); return False
        c1, c2 = BADGES[int(hashlib.md5(self.name.encode()).hexdigest()[:6], 16) % len(BADGES)]
        g = cairo.LinearGradient(0, 0, 0, s); g.add_color_stop_rgb(0, *rgb(c1)); g.add_color_stop_rgb(1, *rgb(c2))
        cr.set_source(g); rrect(cr, 0, 0, s, s, 9); cr.fill()
        lt = "".join(x[0] for x in self.name.split()[:2] if x).upper() or self.name[:1].upper()
        cr.set_source_rgb(1,1,1); cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(12 if len(lt) > 1 else 14); e = cr.text_extents(lt)
        cr.move_to((s-e.width)/2 - e.x_bearing, (s-e.height)/2 - e.y_bearing); cr.show_text(lt); return False

class Bar(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch", ratio: float, col: str) -> None:
        super().__init__(); self.app, self.ratio, self.col = app, max(0.0, min(1.0, ratio)), col
        self.set_size_request(90, 7); self.set_hexpand(True); self.connect("draw", self.on_draw)
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        cr.set_source_rgb(*rgb(p["trk"])); rrect(cr, 0, 0, w, h, h/2); cr.fill()
        if self.ratio > 0.01:
            cr.set_source_rgb(*rgb(p.get(self.col, p["green"]))); rrect(cr, 0, 0, max(h, w*self.ratio), h, h/2); cr.fill()
        return False

class EnduranceStrip(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch") -> None:
        super().__init__(); self.app = app; self.cur_h = 0.0; self.hist_h = 0.0
        self.set_size_request(-1, 22); self.set_hexpand(True); self.connect("draw", self.on_draw)
    def set_vals(self, cur_min: float | None, hist_min: float | None) -> None:
        self.cur_h = (cur_min / 60.0) if cur_min else 0.0
        self.hist_h = (hist_min / 60.0) if hist_min else 0.0
        self.queue_draw()
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        bh = 10.0; y = (h - bh) / 2.0
        cr.set_source_rgb(*rgb(p["trk"])); rrect(cr, 0, y, w, bh, bh/2); cr.fill()
        mx = max(6.0, self.cur_h, self.hist_h)
        if self.hist_h > 0:
            hw = max(bh, w * min(1.0, self.hist_h / mx))
            cr.set_source_rgba(*rgb(p["blue"]), 0.45); rrect(cr, 0, y, hw, bh, bh/2); cr.fill()
        if self.cur_h > 0:
            cw = max(bh, w * min(1.0, self.cur_h / mx))
            col = p["green"] if self.cur_h >= 3.5 else (p["orange"] if self.cur_h >= 2.0 else p["red"])
            cr.set_source_rgb(*rgb(col)); rrect(cr, 0, y, cw, bh, bh/2); cr.fill()
        if self.hist_h > 0:
            mx_x = max(3.0, min(w - 3.0, w * min(1.0, self.hist_h / mx)))
            cr.set_source_rgb(*rgb(p["fg"])); cr.set_line_width(2.0)
            cr.move_to(mx_x, y - 3); cr.line_to(mx_x, y + bh + 3); cr.stroke()
        return False

class LevelChart(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch") -> None:
        super().__init__(); self.app, self.pts, self.rk, self.hx = app, [], "24h", None
        self.set_size_request(-1, 150); self.set_hexpand(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.on_draw)
        self.connect("motion-notify-event", lambda _w, e: (setattr(self, "hx", e.x), self.queue_draw(), False)[2])
        self.connect("leave-notify-event", lambda _w, _e: (setattr(self, "hx", None), self.queue_draw(), False)[2])
    def set_data(self, pts: list[dict[str, Any]], rk: str) -> None: self.pts, self.rk = pts, rk; self.queue_draw()
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        pl, pr, pt, pb = 6.0, 38.0, 10.0, 24.0; cw, ch = max(10.0, w-pl-pr), max(10.0, h-pt-pb)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL); cr.set_font_size(9.5)
        for pct in (0, 50, 100):
            yy = pt + ch * (1 - pct/100)
            cr.set_source_rgba(*rgb(p["sep"]), 0.85); cr.set_dash([3,4] if pct == 50 else [])
            cr.move_to(pl, yy); cr.line_to(pl+cw, yy); cr.stroke(); cr.set_dash([])
            cr.set_source_rgb(*rgb(p["muted"])); cr.move_to(pl+cw+6, yy+3); cr.show_text(f"{pct}%")
        if len(self.pts) < 2:
            cr.set_source_rgb(*rgb(p["muted"])); msg = "Накапливаю историю уровня заряда…"
            cr.move_to(pl + (cw - cr.text_extents(msg).width)/2, pt + ch/2); cr.show_text(msg); return False
        t0, t1 = self.pts[0]["ts"], max(self.pts[-1]["ts"], self.pts[0]["ts"] + 60)
        xo = lambda ts: pl + cw * ((ts - t0)/(t1 - t0))
        yo = lambda v: pt + ch * (1 - max(0, min(100, v))/100)
        for i in range(len(self.pts)-1):
            if self.pts[i]["chg"]:
                cr.set_source_rgba(*rgb(p["green"]), 0.65)
                rrect(cr, xo(self.pts[i]["ts"]), pt+ch+4, max(2.0, xo(self.pts[i+1]["ts"])-xo(self.pts[i]["ts"])), 3.5, 1.5); cr.fill()
        gr, gg, gb = rgb(p["green"])
        g = cairo.LinearGradient(0, pt, 0, pt+ch); g.add_color_stop_rgba(0, gr, gg, gb, 0.42); g.add_color_stop_rgba(1, gr, gg, gb, 0.02)
        cr.move_to(xo(self.pts[0]["ts"]), pt+ch)
        for x in self.pts: cr.line_to(xo(x["ts"]), yo(x["pct"]))
        cr.line_to(xo(self.pts[-1]["ts"]), pt+ch); cr.close_path(); cr.set_source(g); cr.fill()
        cr.set_source_rgb(gr, gg, gb); cr.set_line_width(2.4); cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.move_to(xo(self.pts[0]["ts"]), yo(self.pts[0]["pct"]))
        for x in self.pts[1:]: cr.line_to(xo(x["ts"]), yo(x["pct"]))
        cr.stroke()
        fmt = "%H:%M" if self.rk == "24h" else "%d.%m"
        cr.set_source_rgb(*rgb(p["muted"]))
        for i in range(5):
            f = i/4; lbl = datetime.fromtimestamp(t0 + f*(t1-t0)).strftime(fmt)
            e = cr.text_extents(lbl); cr.move_to(max(pl, min(pl+cw-e.width, pl+f*cw-e.width/2)), h-4); cr.show_text(lbl)
        if self.hx is not None and pl <= self.hx <= pl+cw:
            nr = min(self.pts, key=lambda x: abs(xo(x["ts"]) - self.hx))
            nx, ny = xo(nr["ts"]), yo(nr["pct"])
            cr.set_source_rgba(*rgb(p["muted"]), 0.5); cr.move_to(nx, pt); cr.line_to(nx, pt+ch); cr.stroke()
            cr.set_source_rgb(gr, gg, gb); cr.arc(nx, ny, 4.5, 0, 2*math.pi); cr.fill()
            sc_s = "" if nr.get("scr") is None else (" • экран вкл" if nr["scr"] == 1 else " • экран выкл")
            txt = f"{datetime.fromtimestamp(nr['ts']).strftime('%d.%m %H:%M')} • {nr['pct']:.0f}%{' ⚡' if nr['chg'] else ''} • {nr['w']:.1f} Вт{sc_s}"
            e = cr.text_extents(txt); tw, th = e.width+14, 22
            tx = nx+10 if nx+10+tw < w-4 else nx-tw-10; ty = max(4.0, min(pt+ch-th, ny-th/2))
            cr.set_source_rgba(*rgb(p["card2"]), 0.96); rrect(cr, tx, ty, tw, th, 7); cr.fill()
            cr.set_source_rgb(*rgb(p["fg"])); cr.move_to(tx+7, ty+15); cr.show_text(txt)
        return False

class ActivityChart(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch") -> None:
        super().__init__(); self.app, self.b, self.rk, self.hx = app, [], "24h", None
        self.set_size_request(-1, 128); self.set_hexpand(True)
        self.add_events(Gdk.EventMask.POINTER_MOTION_MASK | Gdk.EventMask.LEAVE_NOTIFY_MASK)
        self.connect("draw", self.on_draw)
        self.connect("motion-notify-event", lambda _w, e: (setattr(self, "hx", e.x), self.queue_draw(), False)[2])
        self.connect("leave-notify-event", lambda _w, _e: (setattr(self, "hx", None), self.queue_draw(), False)[2])
    def set_data(self, b: list[dict[str, Any]], rk: str) -> None:
        self.b, self.rk = b, rk; self.queue_draw()
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        pl, pr, pt, pb = 6.0, 38.0, 12.0, 22.0; cw, ch = max(10.0, w-pl-pr), max(10.0, h-pt-pb)
        mx_raw = max([x["on_m"] + x["off_m"] for x in self.b], default=0.0)
        mx = 60.0 if self.rk == "24h" else max(60.0, math.ceil(mx_raw / 60.0) * 60.0)
        if mx_raw > mx: mx = math.ceil(mx_raw / 15.0) * 15.0
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL); cr.set_font_size(9.5)
        for f in (0.0, 0.5, 1.0):
            yy = pt + ch*(1-f); cr.set_source_rgba(*rgb(p["sep"]), 0.8)
            cr.set_dash([3,4] if f == 0.5 else []); cr.move_to(pl, yy); cr.line_to(pl+cw, yy); cr.stroke(); cr.set_dash([])
            lbl = f"{int(mx*f)}м" if mx < 120 else f"{mx*f/60:.0f}ч"
            cr.set_source_rgb(*rgb(p["muted"])); cr.move_to(pl+cw+6, yy+3); cr.show_text(lbl)
        if not self.b: return False
        step = cw/len(self.b); bw = max(3.0, min(28.0, step*0.64)); hi = None
        for i, x in enumerate(self.b):
            bx = pl + i*step + (step-bw)/2
            ih = self.hx is not None and pl+i*step <= self.hx < pl+(i+1)*step
            if ih: hi = i
            on_h = (x["on_m"]/mx)*ch; off_h = (x["off_m"]/mx)*ch
            if on_h <= 0.6 and off_h <= 0.6:
                cr.set_source_rgba(*rgb(p["trk"]), 0.7); rrect(cr, bx, pt+ch-2.5, bw, 2.5, 1.2); cr.fill(); continue
            if on_h > 0.6:
                cr.set_source_rgba(*rgb(p["blue"]), 1.0 if ih else 0.90)
                rrect(cr, bx, pt+ch-on_h, bw, max(3.0, on_h), min(4.0, bw/2)); cr.fill()
            if off_h > 0.6:
                cr.set_source_rgba(*rgb(p["cyan"]), 0.85 if ih else 0.52)
                y_off = pt+ch-on_h-off_h - (1.5 if on_h > 0.6 else 0.0)
                rrect(cr, bx, max(pt, y_off), bw, max(2.5, off_h), min(3.5, bw/2)); cr.fill()
        cr.set_source_rgb(*rgb(p["muted"]))
        stride = max(1, len(self.b)//6)
        for i in range(0, len(self.b), stride):
            lb = self.b[i]["lbl"]; e = cr.text_extents(lb)
            cr.move_to(max(pl, min(pl+cw-e.width, pl+i*step+step/2-e.width/2)), h-4); cr.show_text(lb)
        if hi is not None:
            it = self.b[hi]
            w_s = f" • {it['w']:.1f} Вт" if it["w"] > 0.1 else ""
            txt = f"{it['lbl']} • Вкл: {common.fmt_dur(it['on_m'])} • Выкл: {common.fmt_dur(it['off_m'])}{w_s}"
            tw = cr.text_extents(txt).width+14; tx = max(4.0, min(w-tw-4, pl+hi*step+step/2-tw/2))
            cr.set_source_rgba(*rgb(p["card2"]), 0.96); rrect(cr, tx, 2, tw, 20, 7); cr.fill()
            cr.set_source_rgb(*rgb(p["fg"])); cr.move_to(tx+7, 15); cr.show_text(txt)
        return False

class HealthChart(Gtk.DrawingArea):
    def __init__(self, app: "BattWatch") -> None:
        super().__init__(); self.app, self.rows = app, []
        self.set_size_request(-1, 108); self.set_hexpand(True); self.connect("draw", self.on_draw)
    def set_data(self, rows: list[dict[str, Any]]) -> None: self.rows = rows; self.queue_draw()
    def on_draw(self, _w: Gtk.Widget, cr: cairo.Context) -> bool:
        p = self.app.pal(); w, h = self.get_allocated_width(), self.get_allocated_height()
        pl, pr, pt, pb = 10.0, 42.0, 10.0, 20.0; cw, ch = max(10.0, w-pl-pr), max(10.0, h-pt-pb)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL); cr.set_font_size(9.5)
        if len(self.rows) < 2:
            cr.set_source_rgb(*rgb(p["muted"])); msg = "Тренд появится после нескольких дней замеров"
            cr.move_to(max(pl, (w-cr.text_extents(msg).width)/2), h/2); cr.show_text(msg); return False
        vs = [r["h"] for r in self.rows]
        lo, hi = max(0.0, math.floor((min(vs)-2)/5)*5), min(105.0, math.ceil((max(vs)+2)/5)*5)
        if hi - lo < 5: hi = lo + 5
        for v in (lo, (lo+hi)/2, hi):
            yy = pt+ch*(1-(v-lo)/(hi-lo)); cr.set_source_rgba(*rgb(p["sep"]), 0.7); cr.move_to(pl, yy); cr.line_to(pl+cw, yy); cr.stroke()
            cr.set_source_rgb(*rgb(p["muted"])); cr.move_to(pl+cw+5, yy+3); cr.show_text(f"{v:.0f}%")
        cr.set_source_rgb(*rgb(p["orange"])); cr.set_line_width(2.4)
        for i, r in enumerate(self.rows):
            xx, yy = pl+(i/(len(self.rows)-1))*cw, pt+ch*(1-(r["h"]-lo)/(hi-lo))
            cr.move_to(xx, yy) if i == 0 else cr.line_to(xx, yy)
        cr.stroke(); return False

class BattWatch(Gtk.Window):
    def __init__(self, start_tray: bool = False) -> None:
        super().__init__(title=common.APP_NAME)
        self.cfg = common.load_settings()
        self.model = common.laptop_model()
        self.theme_mode = self.cfg.get("theme", "auto")
        self.rk = self.cfg.get("range_key", "24h")
        self.metric = self.cfg.get("app_metric", "pct")
        if self.metric not in {"pct", "time", "wh"}: self.metric = "pct"
        self.tab = "overview"
        self.syncing_sw = False
        self.last_bat: dict[str, Any] = {}
        self.last_sns: dict[str, Any] = {}
        self.last_est: dict[str, Any] = {}
        self.last_scr: dict[str, Any] = {}
        self.last_sleep: list[dict[str, Any]] = []
        self.nv_info: str | None = None
        self.ind = None; self.tray_ok = False
        self.tm_eta = None; self.tm_end = None; self.tm_scr = None

        self.css = Gtk.CssProvider()
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), self.css, Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        self._apply_theme()
        self.set_default_size(980, 820); self.set_size_request(760, 560); self.set_position(Gtk.WindowPosition.CENTER)
        try: self.set_default_icon_name("battwatch")
        except Exception: pass

        self._init_tray()
        self._build_ui()
        self.connect("delete-event", self._on_del)
        try: GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, self._on_usr1)
        except Exception: pass

        threading.Thread(target=self._bootstrap, daemon=True).start()
        GLib.timeout_add_seconds(3, lambda: (threading.Thread(target=self._live_work, daemon=True).start(), True)[1])
        GLib.timeout_add_seconds(30, lambda: (threading.Thread(target=self._hist_work, daemon=True).start(), True)[1])

        if not (start_tray and self.tray_ok): self.show_all()

    def is_dark(self) -> bool: return common.is_sys_dark() if self.theme_mode == "auto" else (self.theme_mode == "dark")
    def pal(self) -> dict[str, str]: return DARK if self.is_dark() else LIGHT
    def _apply_theme(self) -> None:
        try: self.css.load_from_data(make_css(self.pal()))
        except Exception as e: print(f"CSS warning: {e}", file=sys.stderr)
        s = Gtk.Settings.get_default()
        if s: s.set_property("gtk-application-prefer-dark-theme", self.is_dark())

    def _on_usr1(self) -> bool: self.show_all(); self.present(); return True
    def _on_del(self, _w: Gtk.Widget, _e: Gdk.Event) -> bool:
        if self.tray_ok: self.hide(); return True
        Gtk.main_quit(); return False

    def _init_tray(self) -> None:
        if AppInd is None or not self.cfg.get("tray_enabled", True): return
        try:
            ind = AppInd.Indicator.new("battwatch-ind", "battwatch", AppInd.IndicatorCategory.HARDWARE)
            m = Gtk.Menu()
            self.tm_eta = Gtk.MenuItem(label="Время: расчёт…"); self.tm_eta.set_sensitive(False); m.append(self.tm_eta)
            self.tm_end = Gtk.MenuItem(label="100%→0%: —"); self.tm_end.set_sensitive(False); m.append(self.tm_end)
            self.tm_scr = Gtk.MenuItem(label="Экран сегодня: —"); self.tm_scr.set_sensitive(False); m.append(self.tm_scr)
            m.append(Gtk.SeparatorMenuItem())
            for lbl, fn in [("Открыть BattWatch", lambda _w: (self.show_all(), self.present())),
                            ("Переключить «Эконом»", self._toggle_lp),
                            ("Обновить замер", lambda _w: self._manual_ref())]:
                it = Gtk.MenuItem(label=lbl); it.connect("activate", fn); m.append(it)
            m.append(Gtk.SeparatorMenuItem())
            iq = Gtk.MenuItem(label="Выход"); iq.connect("activate", lambda _w: Gtk.main_quit()); m.append(iq)
            m.show_all()
            ind.set_menu(m)
            ind.set_status(AppInd.IndicatorStatus.ACTIVE)
            self.ind = ind; self.tray_ok = True
        except Exception as e:
            print(f"Tray error: {e}", file=sys.stderr)
            self.tray_ok = False

    def _card(self, sp: int = 10) -> Gtk.Box:
        b = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=sp); b.get_style_context().add_class("ios-card"); return b
    def _scroll(self) -> tuple[Gtk.ScrolledWindow, Gtk.Box]:
        sw = Gtk.ScrolledWindow(); sw.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        bx = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=13)
        bx.set_margin_start(20); bx.set_margin_end(20); bx.set_margin_top(10); bx.set_margin_bottom(22)
        sw.add(bx); return sw, bx
    def _kv(self, k: str, v: str, last: bool = False, cls: str | None = None) -> Gtk.Box:
        r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        r.get_style_context().add_class("ios-row-last" if last else "ios-row")
        lk = Gtk.Label(label=k); lk.set_xalign(0); lk.get_style_context().add_class("muted")
        lv = Gtk.Label(label=v); lv.set_xalign(1); lv.set_line_wrap(True); lv.set_max_width_chars(48)
        if cls: lv.get_style_context().add_class(cls)
        r.pack_start(lk, False, False, 0); r.pack_end(lv, True, True, 0); return r
    def _clr(self, box: Gtk.Box) -> None:
        for ch in box.get_children(): box.remove(ch)

    def _build_ui(self) -> None:
        hb = Gtk.HeaderBar(); hb.set_show_close_button(True); hb.get_style_context().add_class("bw-hdr")
        hb.set_title(common.APP_NAME); hb.set_subtitle(f"v{common.APP_VERSION} • {self.model}"); self.set_titlebar(hb)

        b_ref = Gtk.Button(label="↻"); b_ref.get_style_context().add_class("ios-btn")
        b_ref.connect("clicked", lambda _w: self._manual_ref()); hb.pack_end(b_ref)
        self.b_th = Gtk.Button(label=self._th_lbl()); self.b_th.get_style_context().add_class("ios-btn")
        self.b_th.set_tooltip_text("Тема: Авто / Тёмная / Светлая"); self.b_th.connect("clicked", self._cyc_theme); hb.pack_end(self.b_th)
        self.b_lp = Gtk.Button(label="Эконом"); self.b_lp.get_style_context().add_class("ios-btn")
        self.b_lp.set_tooltip_text("Режим энергосбережения (power-saver + яркость 40%)")
        self.b_lp.connect("clicked", self._toggle_lp); hb.pack_end(self.b_lp)
        if self.cfg.get("lp_active"): self.b_lp.get_style_context().add_class("ios-lp-on")
        b_ex = Gtk.Button(label="Экспорт"); b_ex.get_style_context().add_class("ios-btn")
        b_ex.connect("clicked", lambda _w: self._export()); hb.pack_start(b_ex)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); root.get_style_context().add_class("bw-root"); self.add(root)
        nav = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        nav.set_margin_start(20); nav.set_margin_end(20); nav.set_margin_top(12); nav.set_margin_bottom(2)
        root.pack_start(nav, False, False, 0)

        tbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2); tbox.get_style_context().add_class("ios-seg-box")
        self.tbtns: dict[str, Gtk.Button] = {}
        for k, t in (("overview","Обзор"),("apps","Приложения"),("health","Состояние")):
            b = Gtk.Button(label=t); b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, kk=k: self._sw_tab(kk)); tbox.pack_start(b, False, False, 0); self.tbtns[k] = b
        nav.pack_start(tbox, False, False, 0)

        rbox = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2); rbox.get_style_context().add_class("ios-seg-box")
        self.rbtns: dict[str, Gtk.Button] = {}
        for k, t in (("24h","Последние 24 ч"),("10d","Последние 10 дн")):
            b = Gtk.Button(label=t); b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, kk=k: self._sw_rk(kk)); rbox.pack_start(b, False, False, 0); self.rbtns[k] = b
        nav.pack_end(rbox, False, False, 0)

        self.stack = Gtk.Stack(); self.stack.set_transition_type(Gtk.StackTransitionType.CROSSFADE); self.stack.set_transition_duration(180)
        root.pack_start(self.stack, True, True, 0)
        self.stack.add_named(self._pg_overview(), "overview")
        self.stack.add_named(self._pg_apps(), "apps")
        self.stack.add_named(self._pg_health(), "health")
        self._sync_segs()

    def _pg_overview(self) -> Gtk.Widget:
        sw, bx = self._scroll()

        # CARD 1: HERO BATTERY + BIG PROMINENT COUNTDOWN
        hero = self._card(12)
        top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)

        left = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=14); left.set_valign(Gtk.Align.CENTER)
        self.pill = BatPill(self); left.pack_start(self.pill, False, False, 0)
        ltxt = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.l_pct = Gtk.Label(label="—%"); self.l_pct.set_xalign(0); self.l_pct.get_style_context().add_class("hero-pct")
        self.l_st = Gtk.Label(label="Чтение датчиков…"); self.l_st.set_xalign(0); self.l_st.get_style_context().add_class("fg2")
        self.l_chip = Gtk.Label(label="Здоровье: —"); self.l_chip.set_xalign(0); self.l_chip.set_margin_top(2); self.l_chip.get_style_context().add_class("chip-g")
        ltxt.pack_start(self.l_pct, False, False, 0); ltxt.pack_start(self.l_st, False, False, 0)
        ltxt.pack_start(self.l_chip, False, False, 0); left.pack_start(ltxt, False, False, 0)
        top.pack_start(left, False, False, 0)

        vsep = Gtk.Box(); vsep.get_style_context().add_class("ios-vsep"); top.pack_start(vsep, False, False, 0)

        right = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3); right.set_valign(Gtk.Align.CENTER)
        self.l_eta_t = Gtk.Label(label="ОСТАЛОСЬ ВРЕМЕНИ"); self.l_eta_t.set_xalign(0); self.l_eta_t.get_style_context().add_class("sec")
        self.l_eta = Gtk.Label(label="—"); self.l_eta.set_xalign(0); self.l_eta.get_style_context().add_class("hero-eta")
        self.l_eta_s = Gtk.Label(label="расчёт по сглаженному расходу…"); self.l_eta_s.set_xalign(0); self.l_eta_s.set_line_wrap(True); self.l_eta_s.get_style_context().add_class("fg2")
        self.l_eta_2 = Gtk.Label(label=""); self.l_eta_2.set_xalign(0); self.l_eta_2.set_line_wrap(True); self.l_eta_2.get_style_context().add_class("muted")
        for w in (self.l_eta_t, self.l_eta, self.l_eta_s, self.l_eta_2): right.pack_start(w, False, False, 0)
        top.pack_start(right, True, True, 0)
        hero.pack_start(top, False, False, 0)

        gr = Gtk.Grid(); gr.set_column_spacing(8); gr.set_column_homogeneous(True); self.plbl: dict[str, Gtk.Label] = {}
        for i, (k, t) in enumerate([("p","МОЩНОСТЬ"),("v","НАПРЯЖ."),("a","ТОК"),("t","ТЕМП. АКБ"),("e","ВТ·Ч")]):
            pl = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); pl.get_style_context().add_class("ios-pill")
            lt = Gtk.Label(label=t); lt.set_xalign(0); lt.get_style_context().add_class("sec")
            lv = Gtk.Label(label="—"); lv.set_xalign(0); lv.get_style_context().add_class("vbig")
            pl.pack_start(lt, False, False, 0); pl.pack_start(lv, False, False, 0); gr.attach(pl, i, 0, 1, 1); self.plbl[k] = lv
        hero.pack_start(gr, False, False, 0); bx.pack_start(hero, False, False, 0)

        # CARD 2: DEDICATED ENDURANCE FORECAST (100% -> 0%)
        ec = self._card(9)
        eh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        et = Gtk.Label(label="СКОЛЬКО ПРОТЯНЕТ АКБ (100% → 0%)"); et.get_style_context().add_class("sec")
        self.l_lc = Gtk.Label(label=""); self.l_lc.get_style_context().add_class("muted")
        eh.pack_start(et, False, False, 0); eh.pack_end(self.l_lc, False, False, 0); ec.pack_start(eh, False, False, 0)

        egr = Gtk.Grid(); egr.set_column_spacing(10); egr.set_column_homogeneous(True)
        self.ev: dict[str, tuple[Gtk.Label, Gtk.Label]] = {}
        for i, (k, t, cls) in enumerate([
            ("now", "ПО ТЕКУЩЕЙ НАГРУЗКЕ", "tile-green"),
            ("hist", "СРЕДНЕЕ ЗА 7 ДНЕЙ", "tile-blue"),
            ("safe", "100% → 20% (БЕРЕЖНО)", "tile-orange"),
        ]):
            sc = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3); sc.get_style_context().add_class("ios-subcard")
            lt = Gtk.Label(label=t); lt.set_xalign(0); lt.get_style_context().add_class("sec")
            lv = Gtk.Label(label="—"); lv.set_xalign(0); lv.get_style_context().add_class(cls)
            ls = Gtk.Label(label=""); ls.set_xalign(0); ls.set_line_wrap(True); ls.get_style_context().add_class("muted")
            sc.pack_start(lt, False, False, 0); sc.pack_start(lv, False, False, 0); sc.pack_start(ls, False, False, 0)
            egr.attach(sc, i, 0, 1, 1); self.ev[k] = (lv, ls)
        ec.pack_start(egr, False, False, 0)
        self.end_strip = EnduranceStrip(self); ec.pack_start(self.end_strip, False, False, 0)
        self.l_bm = Gtk.Label(label="Ориентир по мощности: —"); self.l_bm.set_xalign(0); self.l_bm.set_line_wrap(True); self.l_bm.get_style_context().add_class("muted")
        ec.pack_start(self.l_bm, False, False, 0); bx.pack_start(ec, False, False, 0)

        # CARD 3: iOS STYLE PAIRED CHARTS (BATTERY LEVEL + SCREEN ACTIVITY)
        cc = self._card(8)
        ch = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        cl = Gtk.Label(label="УРОВЕНЬ ЗАРЯДА"); cl.get_style_context().add_class("sec")
        cn = Gtk.Label(label="Зелёная полоса — зарядка"); cn.get_style_context().add_class("muted")
        ch.pack_start(cl, False, False, 0); ch.pack_end(cn, False, False, 0); cc.pack_start(ch, False, False, 0)
        self.lchart = LevelChart(self); cc.pack_start(self.lchart, False, False, 0)

        ah = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL); ah.set_margin_top(6)
        al = Gtk.Label(label="АКТИВНОСТЬ ЭКРАНА"); al.get_style_context().add_class("sec")
        lg = Gtk.Label(label="● Синий: вкл   ● Голубой: выкл/фон"); lg.get_style_context().add_class("muted")
        ah.pack_start(al, False, False, 0); ah.pack_end(lg, False, False, 0); cc.pack_start(ah, False, False, 0)
        self.achart = ActivityChart(self); cc.pack_start(self.achart, False, False, 0)

        # Two big iOS Screen Time Tiles directly under the activity bars
        sgr = Gtk.Grid(); sgr.set_column_spacing(10); sgr.set_column_homogeneous(True); sgr.set_margin_top(4)
        sc1 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); sc1.get_style_context().add_class("ios-subcard")
        t1 = Gtk.Label(label="ЭКРАН ВКЛЮЧЁН"); t1.set_xalign(0); t1.get_style_context().add_class("sec-blue")
        self.l_son = Gtk.Label(label="—"); self.l_son.set_xalign(0); self.l_son.get_style_context().add_class("tile-blue")
        self.l_son_s = Gtk.Label(label="сбор данных запущен"); self.l_son_s.set_xalign(0); self.l_son_s.set_line_wrap(True); self.l_son_s.get_style_context().add_class("muted")
        for w in (t1, self.l_son, self.l_son_s): sc1.pack_start(w, False, False, 0)

        sc2 = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); sc2.get_style_context().add_class("ios-subcard")
        t2 = Gtk.Label(label="ЭКРАН ВЫКЛ. / СОН"); t2.set_xalign(0); t2.get_style_context().add_class("sec")
        self.l_soff = Gtk.Label(label="—"); self.l_soff.set_xalign(0); self.l_soff.get_style_context().add_class("tile-big")
        self.l_soff_s = Gtk.Label(label="простой и сон"); self.l_soff_s.set_xalign(0); self.l_soff_s.set_line_wrap(True); self.l_soff_s.get_style_context().add_class("muted")
        for w in (t2, self.l_soff, self.l_soff_s): sc2.pack_start(w, False, False, 0)
        sgr.attach(sc1, 0, 0, 1, 1); sgr.attach(sc2, 1, 0, 1, 1); cc.pack_start(sgr, False, False, 0)

        self.l_today = Gtk.Label(label=""); self.l_today.set_xalign(0); self.l_today.get_style_context().add_class("muted")
        cc.pack_start(self.l_today, False, False, 0)
        bx.pack_start(cc, False, False, 0)

        # CARD 4: INSIGHTS
        self.ins_card = self._card(5)
        it = Gtk.Label(label="СОВЕТЫ И ЗАМЕЧАНИЯ"); it.set_xalign(0); it.get_style_context().add_class("sec")
        self.ins_card.pack_start(it, False, False, 0)
        self.ins_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3); self.ins_card.pack_start(self.ins_box, False, False, 0)
        bx.pack_start(self.ins_card, False, False, 0)

        # CARD 5: APPS PREVIEW
        ac = self._card(6)
        aph = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        apl = Gtk.Label(label="РАСХОД АКБ ПО ПРИЛОЖЕНИЯМ"); apl.get_style_context().add_class("sec")
        ba = Gtk.Button(label="Все приложения →"); ba.get_style_context().add_class("ios-btn")
        ba.connect("clicked", lambda _w: self._sw_tab("apps"))
        aph.pack_start(apl, False, False, 0); aph.pack_end(ba, False, False, 0); ac.pack_start(aph, False, False, 0)
        self.l_src = Gtk.Label(label=""); self.l_src.set_xalign(0); self.l_src.get_style_context().add_class("muted")
        ac.pack_start(self.l_src, False, False, 0)
        self.ov_apps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); ac.pack_start(self.ov_apps, False, False, 0)
        bx.pack_start(ac, False, False, 0)

        # CARD 6: SESSIONS & SLEEP
        sc = self._card(5)
        st = Gtk.Label(label="ПОСЛЕДНИЕ РАЗРЯДЫ И СОН"); st.set_xalign(0); st.get_style_context().add_class("sec")
        sc.pack_start(st, False, False, 0)
        self.l_week = Gtk.Label(label=""); self.l_week.set_xalign(0); self.l_week.get_style_context().add_class("muted")
        sc.pack_start(self.l_week, False, False, 0)
        self.sess_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0); sc.pack_start(self.sess_box, False, False, 0)
        bx.pack_start(sc, False, False, 0)

        yc = self._card(4)
        yt = Gtk.Label(label="СТАТУС ЖЕЛЕЗА"); yt.set_xalign(0); yt.get_style_context().add_class("sec"); yc.pack_start(yt, False, False, 0)
        self.l_sys = Gtk.Label(label="—"); self.l_sys.set_xalign(0); self.l_sys.set_line_wrap(True); self.l_sys.get_style_context().add_class("muted")
        yc.pack_start(self.l_sys, False, False, 0); bx.pack_start(yc, False, False, 0)
        return sw

    def _pg_apps(self) -> Gtk.Widget:
        sw, bx = self._scroll()
        hc = self._card(8); row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
        tb = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        t1 = Gtk.Label(label="Активность и расход по приложениям"); t1.set_xalign(0); t1.get_style_context().add_class("ctitle")
        self.l_asub = Gtk.Label(label=""); self.l_asub.set_xalign(0); self.l_asub.get_style_context().add_class("muted")
        tb.pack_start(t1, False, False, 0); tb.pack_start(self.l_asub, False, False, 0); row.pack_start(tb, True, True, 0)
        mb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2); mb.get_style_context().add_class("ios-seg-box")
        self.mbtns: dict[str, Gtk.Button] = {}
        for k, t in (("pct","% АКБ"),("time","Экран / время"),("wh","Вт·ч / CPU")):
            b = Gtk.Button(label=t); b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, kk=k: self._sw_met(kk)); mb.pack_start(b, False, False, 0); self.mbtns[k] = b
        row.pack_end(mb, False, False, 0); hc.pack_start(row, False, False, 0); bx.pack_start(hc, False, False, 0)

        lc = self._card(4)
        hn = Gtk.Label(label="Нажми на приложение для деталей и безопасного завершения процесса"); hn.set_xalign(0); hn.get_style_context().add_class("muted")
        lc.pack_start(hn, False, False, 0)
        self.full_apps = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2); lc.pack_start(self.full_apps, False, False, 0)
        bx.pack_start(lc, False, False, 0)

        rc = self._card(5)
        rt = Gtk.Label(label="СЕЙЧАС В ПАМЯТИ (ТОП-8 ОЗУ)"); rt.set_xalign(0); rt.get_style_context().add_class("sec"); rc.pack_start(rt, False, False, 0)
        self.ram_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); rc.pack_start(self.ram_box, False, False, 0)
        bx.pack_start(rc, False, False, 0)
        return sw

    def _pg_health(self) -> Gtk.Widget:
        sw, bx = self._scroll()
        hc = self._card(10)
        ht = Gtk.Label(label="СОСТОЯНИЕ АККУМУЛЯТОРА"); ht.set_xalign(0); ht.get_style_context().add_class("sec"); hc.pack_start(ht, False, False, 0)
        htop = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)
        self.hring = HealthRing(self); htop.pack_start(self.hring, False, False, 0)
        hm = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4); hm.set_valign(Gtk.Align.CENTER)
        self.l_hbig = Gtk.Label(label="Максимальная ёмкость: —"); self.l_hbig.set_xalign(0); self.l_hbig.get_style_context().add_class("ctitle")
        self.l_hmsg = Gtk.Label(label="—"); self.l_hmsg.set_xalign(0); self.l_hmsg.set_line_wrap(True); self.l_hmsg.get_style_context().add_class("fg2")
        self.l_hcyc = Gtk.Label(label=""); self.l_hcyc.set_xalign(0); self.l_hcyc.get_style_context().add_class("muted")
        for w in (self.l_hbig, self.l_hmsg, self.l_hcyc): hm.pack_start(w, False, False, 0)
        htop.pack_start(hm, True, True, 0); hc.pack_start(htop, False, False, 0)
        self.h_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); hc.pack_start(self.h_rows, False, False, 0)
        bx.pack_start(hc, False, False, 0)

        tc = self._card(5); tt = Gtk.Label(label="ДИНАМИКА ЁМКОСТИ ПО ДНЯМ"); tt.set_xalign(0); tt.get_style_context().add_class("sec")
        self.hchart = HealthChart(self); tc.pack_start(tt, False, False, 0); tc.pack_start(self.hchart, False, False, 0)
        bx.pack_start(tc, False, False, 0)

        self.prof_card = self._card(6)
        pt = Gtk.Label(label="РЕЖИМ ПИТАНИЯ (POWER PROFILES)"); pt.set_xalign(0); pt.get_style_context().add_class("sec")
        self.prof_card.pack_start(pt, False, False, 0)
        pb = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2); pb.get_style_context().add_class("ios-seg-box")
        self.pbtns: dict[str, Gtk.Button] = {}
        for k, t in (("power-saver","Эконом"),("balanced","Баланс"),("performance","Производительность")):
            b = Gtk.Button(label=t); b.get_style_context().add_class("ios-seg")
            b.connect("clicked", lambda _w, kk=k: threading.Thread(target=lambda: (common.set_profile(kk), self._live_work()), daemon=True).start())
            pb.pack_start(b, True, True, 0); self.pbtns[k] = b
        self.prof_card.pack_start(pb, False, False, 0); bx.pack_start(self.prof_card, False, False, 0)

        oc = self._card(4)
        ot = Gtk.Label(label="УВЕДОМЛЕНИЯ И ПОВЕДЕНИЕ"); ot.set_xalign(0); ot.get_style_context().add_class("sec"); oc.pack_start(ot, False, False, 0)
        self.sw_notif = Gtk.Switch(); self.sw_notif.set_active(bool(self.cfg.get("notifications", True)))
        self.sw_notif.connect("notify::active", self._on_sw_notif)
        rn = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL); rn.get_style_context().add_class("ios-row")
        ln = Gtk.Label(label="Уведомления (20%, 80%, dGPU, нагрузка CPU)"); ln.set_xalign(0); rn.pack_start(ln, True, True, 0); rn.pack_end(self.sw_notif, False, False, 0)
        self.sw_auto = Gtk.Switch(); self.sw_auto.set_active(common.autostart_on())
        self.sw_auto.connect("notify::active", self._on_sw_auto)
        ra = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL); ra.get_style_context().add_class("ios-row-last")
        la = Gtk.Label(label="Автозапуск в трей при входе в Ubuntu"); la.set_xalign(0); ra.pack_start(la, True, True, 0); ra.pack_end(self.sw_auto, False, False, 0)
        oc.pack_start(rn, False, False, 0); oc.pack_start(ra, False, False, 0); bx.pack_start(oc, False, False, 0)

        sc = self._card(5); sh = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
        st = Gtk.Label(label="ДАТЧИКИ ЖЕЛЕЗА И СИСТЕМЫ"); st.get_style_context().add_class("sec")
        self.b_gpu = Gtk.Button(label="Проверить GPU (nvidia-smi)"); self.b_gpu.get_style_context().add_class("ios-btn")
        self.b_gpu.connect("clicked", self._check_nv); sh.pack_start(st, False, False, 0); sh.pack_end(self.b_gpu, False, False, 0)
        sc.pack_start(sh, False, False, 0); self.s_rows = Gtk.Box(orientation=Gtk.Orientation.VERTICAL); sc.pack_start(self.s_rows, False, False, 0)
        bx.pack_start(sc, False, False, 0)

        self.per_card = self._card(4)
        p2 = Gtk.Label(label="ВНЕШНИЕ БАТАРЕИ (SYSFS)"); p2.set_xalign(0); p2.get_style_context().add_class("sec")
        self.per_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        self.per_card.pack_start(p2, False, False, 0); self.per_card.pack_start(self.per_box, False, False, 0)
        bx.pack_start(self.per_card, False, False, 0)
        return sw

    def _th_lbl(self) -> str: return {"auto":"А","dark":"☾","light":"☀"}.get(self.theme_mode, "А")
    def _cyc_theme(self, _w: Gtk.Widget) -> None:
        order = ["auto", "dark", "light"]
        self.theme_mode = order[(order.index(self.theme_mode) + 1) % 3] if self.theme_mode in order else "auto"
        self.cfg["theme"] = self.theme_mode; common.save_settings(self.cfg)
        self.b_th.set_label(self._th_lbl()); self._apply_theme(); self.queue_draw()

    def _toggle_lp(self, _w: Gtk.Widget) -> None:
        def work() -> None:
            cur = bool(self.cfg.get("lp_active", False))
            if not cur:
                self.cfg["lp_prev_profile"] = common.get_profile()
                self.cfg["lp_prev_bright"] = common.read_brightness()
                common.set_profile("power-saver")
                if (self.cfg["lp_prev_bright"] or 0) > 40: common.set_brightness(40)
                self.cfg["lp_active"] = True
            else:
                common.set_profile(self.cfg.get("lp_prev_profile") or "balanced")
                if self.cfg.get("lp_prev_bright"): common.set_brightness(int(self.cfg["lp_prev_bright"]))
                self.cfg["lp_active"] = False
            common.save_settings(self.cfg)
            GLib.idle_add(lambda: (self.b_lp.get_style_context().add_class("ios-lp-on") if self.cfg["lp_active"] else self.b_lp.get_style_context().remove_class("ios-lp-on"), False)[1])
            self._live_work()
        threading.Thread(target=work, daemon=True).start()

    def _on_sw_notif(self, sw: Gtk.Switch, _p: Any) -> None:
        if self.syncing_sw: return
        self.cfg["notifications"] = sw.get_active(); common.save_settings(self.cfg)
    def _on_sw_auto(self, sw: Gtk.Switch, _p: Any) -> None:
        if self.syncing_sw: return
        common.set_autostart(sw.get_active())

    def _sync_segs(self) -> None:
        for k, b in self.tbtns.items(): b.get_style_context().add_class("active") if k == self.tab else b.get_style_context().remove_class("active")
        for k, b in self.rbtns.items(): b.get_style_context().add_class("active") if k == self.rk else b.get_style_context().remove_class("active")
        for k, b in self.mbtns.items(): b.get_style_context().add_class("active") if k == self.metric else b.get_style_context().remove_class("active")
    def _sw_tab(self, k: str) -> None: self.tab = k; self.stack.set_visible_child_name(k); self._sync_segs()
    def _sw_rk(self, k: str) -> None:
        self.rk = k; self.cfg["range_key"] = k; common.save_settings(self.cfg); self._sync_segs()
        threading.Thread(target=self._hist_work, daemon=True).start()
    def _sw_met(self, k: str) -> None:
        self.metric = k; self.cfg["app_metric"] = k; common.save_settings(self.cfg); self._sync_segs()
        threading.Thread(target=self._hist_work, daemon=True).start()

    def _check_nv(self, _w: Gtk.Widget) -> None:
        self.b_gpu.set_sensitive(False); self.b_gpu.set_label("Опрос…")
        def work() -> None:
            r = common.query_nvidia() or "nvidia-smi недоступен / GPU спит"
            GLib.idle_add(lambda: (setattr(self, "nv_info", r), self.b_gpu.set_sensitive(True),
                                   self.b_gpu.set_label("Проверить GPU (nvidia-smi)"), self._render_sns(self.last_sns), False)[4])
        threading.Thread(target=work, daemon=True).start()

    def _bootstrap(self) -> None:
        try:
            con = common.connect_db(); c = con.execute("SELECT COUNT(*) FROM bw_samples").fetchone()[0]; con.close()
            if c < 2: collector.collect_once(); time.sleep(1.5); collector.collect_once()
        except Exception: pass
        self._live_work(); self._hist_work()

    def _manual_ref(self) -> None:
        threading.Thread(target=lambda: (collector.collect_once(), self._live_work(), self._hist_work()), daemon=True).start()

    def _live_work(self) -> None:
        bat, sns, pr = common.read_battery(), common.read_sensors(), common.read_procs()
        est: dict[str, Any] = {}
        try:
            con = common.connect_db(); est = common.compute_estimates(bat, con, int(time.time())); con.close()
        except Exception: pass
        rg: dict[str, dict[str, Any]] = {}
        for pd in pr.values():
            g = rg.setdefault(pd["app"], {"app": pd["app"], "icon": pd["icon"], "rss": 0.0, "n": 0})
            g["rss"] += pd["rss_mb"]; g["n"] += 1
        top_ram = sorted(rg.values(), key=lambda x: x["rss"], reverse=True)[:8]
        GLib.idle_add(self._apply_live, bat, sns, est, top_ram)

    def _apply_live(self, bat: dict[str, Any], sns: dict[str, Any], est: dict[str, Any], ram: list[dict[str, Any]]) -> bool:
        self.last_bat, self.last_sns, self.last_est = bat, sns, est
        if bat["present"]:
            self.pill.set_st(bat["percent"], bat["status"])
            self.l_pct.set_text(f"{bat['percent']:.0f}%")
            if bat["status"] == "Charging": self.l_st.set_text("⚡ Идёт зарядка")
            elif bat["status"] == "Discharging": self.l_st.set_text("От аккумулятора")
            else: self.l_st.set_text("От сети • полная" if bat["status"] == "Full" else bat["status"])
            hp = bat.get("health_pct")
            if hp is not None:
                self.l_chip.set_text(f"Ёмкость {hp:.0f}%" + (f" • {bat['cycle_count']} ц." if bat.get("cycle_count") is not None else ""))
                cc = self.l_chip.get_style_context()
                for c in ("chip-g", "chip-o", "chip-b"): cc.remove_class(c)
                cc.add_class("chip-g" if hp >= 85 else "chip-o")
            self.plbl["p"].set_text(f"{bat['power_w']:.1f} Вт")
            self.plbl["v"].set_text(f"{bat['voltage_v']:.2f} В" if bat["voltage_v"] else "—")
            self.plbl["a"].set_text(f"{bat['current_a']:.2f} А" if bat["current_a"] else "—")
            self.plbl["t"].set_text(f"{bat['temp_c']:.1f}°C" if bat["temp_c"] is not None else "Н/Д")
            self.plbl["e"].set_text(f"{bat['energy_wh']:.1f}/{bat['full_wh']:.1f}" if bat["energy_wh"] is not None and bat["full_wh"] else "—")
            self._apply_estimates(est, bat)
            if self.ind:
                lbl_t = f"{'⚡' if bat['status']=='Charging' else ''}{bat['percent']:.0f}%"
                if est.get("tray_eta"): lbl_t += f" · {est['tray_eta']}"
                try: self.ind.set_label(lbl_t, "⚡100% · до 100% 99м")
                except Exception: pass
                if self.tm_eta:
                    et = f"{est.get('title','')}: {common.fmt_dur(est['eta_min'])}" if est.get("eta_min") else est.get("title", "—")
                    self.tm_eta.set_label(f"{et} ({bat['power_w']:.1f} Вт)")
                if self.tm_end:
                    em = est.get("end_now") or est.get("end_hist")
                    self.tm_end.set_label(f"Ресурс 100%→0%: ~{common.fmt_dur(em)}" if em else "Ресурс 100%→0%: накапливается")
        else:
            self.l_pct.set_text("Н/Д"); self.l_st.set_text("Аккумулятор не найден")

        tips = []
        dis = (bat.get("status") == "Discharging" and not bat.get("ac_online"))
        if dis and (sns.get("bright") or 0) >= 80: tips.append(f"• Яркость {sns['bright']}% от АКБ — снижение до 40–50% заметно продлит работу.")
        if dis and sns.get("profile") == "performance": tips.append("• Активен профиль «Производительность» от батареи — выгоднее «Эконом».")
        if dis and sns.get("dgpu_on"): tips.append("• NVIDIA dGPU не в D3cold — может потреблять лишние 5–15 Вт.")
        if bat.get("health_pct") is not None and bat["health_pct"] < 75: tips.append(f"• Заметный износ аккумулятора ({bat['health_pct']:.1f}% макс. ёмкости).")
        if self.last_sleep and self.last_sleep[0]["dph"] >= 2.0: tips.append(f"• Во сне ушло {self.last_sleep[0]['dph']:.1f}%/ч — проверь wake-устройства / s2idle.")
        if tips:
            self._clr(self.ins_box)
            for t in tips:
                lb = Gtk.Label(label=t); lb.set_xalign(0); lb.set_line_wrap(True); lb.get_style_context().add_class("vo" if ("NVIDIA" in t or "износ" in t) else "fg2")
                self.ins_box.pack_start(lb, False, False, 0)
            self.ins_box.show_all(); self.ins_card.show()
        else: self.ins_card.hide()

        fr = f"{sns['cpu_ghz']:.2f} ГГц" if sns.get("cpu_ghz") else "—"
        br = f"{sns['bright']}%" if sns.get("bright") is not None else "—"
        self.l_sys.set_text(f"CPU: {fr}  •  ОЗУ: {sns['mem_u']:.1f}/{sns['mem_t']:.1f} ГБ  •  Экран: {br}, {sns['hz']}  •  PRIME: {sns['prime']}  •  auto-cpufreq: {sns['autocpu']}  •  {sns['gpu']}")
        self._render_health(bat); self._render_sns(sns); self._render_per(bat.get("peripherals", [])); self._render_ram(ram)
        return False

    def _apply_estimates(self, e: dict[str, Any], b: dict[str, Any]) -> None:
        if not e: return
        self.l_eta_t.set_text(e["title"])
        ec = self.l_eta.get_style_context()
        for c in ("vg", "vb", "vo", "vr"): ec.remove_class(c)
        if e["kind"] == "dis" and e["eta_min"] is not None:
            self.l_eta.set_text(f"~{common.fmt_dur(e['eta_min'])}")
            ec.add_class("vr" if e["eta_min"] <= 35 else ("vo" if e["eta_min"] <= 90 else "vg"))
        elif e["kind"] == "chg" and e["eta_min"] is not None:
            self.l_eta.set_text(f"~{common.fmt_dur(e['eta_min'])}")
            ec.add_class("vg")
        elif e["kind"] == "full":
            self.l_eta.set_text("100%")
            ec.add_class("vg")
        else:
            self.l_eta.set_text("От сети" if b.get("ac_online") else "Расчёт…")
        self.l_eta_s.set_text(e.get("eta_sub", ""))
        self.l_eta_2.set_text(e.get("sec_lbl", ""))

        # Endurance cards
        en_now, en_hist, en_80 = e.get("end_now"), e.get("end_hist"), e.get("end_80")
        self.ev["now"][0].set_text(f"~{common.fmt_dur(en_now)}" if en_now else "От сети")
        self.ev["now"][1].set_text(f"при {e['smooth_w']:.1f} Вт" if en_now else "работает от кабеля")
        self.ev["hist"][0].set_text(f"~{common.fmt_dur(en_hist)}" if en_hist else "Сбор…")
        self.ev["hist"][1].set_text(f"ср. {e['hist_w']:.1f} Вт ({e['hist_n']} зам.)" if e.get("hist_w") else "нужны замеры от АКБ")
        self.ev["safe"][0].set_text(f"~{common.fmt_dur(en_80)}" if en_80 else "—")
        self.ev["safe"][1].set_text("реальный запас без 0%" if en_80 else "появится при расчёте")
        self.end_strip.set_vals(en_now or en_hist, en_hist)

        bms = [f"{int(w)} Вт: {common.fmt_dur(m)}" for w, m in e.get("bmarks", []) if m]
        if e.get("end_act"): bms.insert(0, f"Активный экран ({e['act_w']:.1f} Вт): ~{common.fmt_dur(e['end_act'])}")
        self.l_bm.set_text("Ориентиры по мощности (100%→0%):  " + "  •  ".join(bms) if bms else "")

        lc = e.get("last_charge")
        if lc:
            dt = datetime.fromtimestamp(lc["ts"])
            day_s = "сегодня" if dt.date() == datetime.now().date() else dt.strftime("%d.%m")
            self.l_lc.set_text(f"Посл. зарядка: до {lc['pct']:.0f}% ({day_s}, {dt.strftime('%H:%M')})")
        else:
            self.l_lc.set_text("")

    def _render_health(self, b: dict[str, Any]) -> None:
        hp = b.get("health_pct")
        self.hring.set_pct(hp)
        if hp is not None:
            self.l_hbig.set_text(f"Максимальная ёмкость: {hp:.1f}%")
            self.l_hmsg.set_text(
                "Отличное состояние аккумулятора — держит заряд близко к заводскому уровню." if hp >= 85
                else ("Умеренный естественный износ — батарея остаётся рабочей." if hp >= 70
                      else "Сильный износ — заметно сократилась автономность, стоит рассмотреть замену.")
            )
        self.l_hcyc.set_text(f"Циклы перезарядки: {b['cycle_count']}" if b.get("cycle_count") is not None else "Контроллер не передаёт число циклов")
        self._clr(self.h_rows)
        rs = [
            ("Текущая полная ёмкость", f"{b['full_wh']:.2f} Вт·ч" + (f" ({b['full_mah']:.0f} мА·ч)" if b.get("full_mah") else "") if b.get("full_wh") else "—"),
            ("Заводская ёмкость", f"{b['design_wh']:.2f} Вт·ч" + (f" ({b['design_mah']:.0f} мА·ч)" if b.get("design_mah") else "") if b.get("design_wh") else "—"),
            ("Износ", f"{b['wear_pct']:.1f}%" if b.get("wear_pct") is not None else "—"),
            ("Лимит заряда (EC)", f"{b['limit_end']}%" if b.get("limit_end") is not None else "100% / не задан"),
            ("Производитель / Модель", f"{b.get('mfg','—')} • {b.get('model','—')}"),
            ("Технология / Серийник", f"{b.get('tech','—')} • {b.get('serial','—')}"),
        ]
        for i, (k, v) in enumerate(rs): self.h_rows.pack_start(self._kv(k, v, i == len(rs)-1), False, False, 0)
        self.h_rows.show_all()

    def _render_sns(self, s: dict[str, Any]) -> None:
        if not s: return
        pr = s.get("profile")
        if pr is None: self.prof_card.hide()
        else:
            self.prof_card.show()
            for k, b in self.pbtns.items(): b.get_style_context().add_class("active") if k == pr else b.get_style_context().remove_class("active")
        self._clr(self.s_rows)
        items: list[tuple[str, str, str | None]] = [("Графика (пассивно)", s["gpu"], "vo" if s["dgpu_on"] else None)]
        if self.nv_info: items.append(("NVIDIA (nvidia-smi)", self.nv_info, "vg"))
        items.extend([
            ("PRIME / auto-cpufreq", f"{s['prime']} • {s['autocpu']}", None),
            ("Экран (яркость / частота)", f"{s['bright'] if s['bright'] is not None else '—'}% • {s['hz']}", None),
            ("CPU", f"{s['cpus']} пот. • {s['cpu_ghz']:.2f} ГГц" if s.get("cpu_ghz") else f"{s['cpus']} пот.", None),
            ("Load avg (1м / 5м)", f"{s['load1']:.2f} / {s['load5']:.2f}", None),
            ("ОЗУ / Диск /", f"{s['mem_u']:.1f}/{s['mem_t']:.1f} ГБ  •  {s['disk_u']:.0f}/{s['disk_t']:.0f} ГБ", None),
            ("Ядро / Аптайм", f"{s['kernel']} • {common.fmt_dur(s['uptime_m'])}", None),
        ])
        for f in s.get("fans", []): items.append((f["label"], f"{f['rpm']} RPM", None))
        for th in s.get("thermals", []):
            tc = th["temp_c"]; items.append((th["label"], f"{tc:.1f} °C", "vr" if tc >= 85 else ("vo" if tc >= 70 else "vg")))
        for i, (k, v, c) in enumerate(items): self.s_rows.pack_start(self._kv(k, v, i == len(items)-1, c), False, False, 0)
        self.s_rows.show_all()

    def _render_per(self, devs: list[dict[str, Any]]) -> None:
        if not devs: self.per_card.hide(); return
        self.per_card.show(); self._clr(self.per_box)
        for i, d in enumerate(devs): self.per_box.pack_start(self._kv(d["name"], f"{d['percent']}% ({d['status']})", i == len(devs)-1), False, False, 0)
        self.per_box.show_all()

    def _render_ram(self, ram: list[dict[str, Any]]) -> None:
        self._clr(self.ram_box); mx = max([x["rss"] for x in ram], default=1.0)
        for x in ram:
            r = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=10)
            r.pack_start(Badge(x["app"], x["icon"], 28), False, False, 0)
            c = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            h = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL)
            ln = Gtk.Label(label=f"{x['app']} ({x['n']})"); ln.set_xalign(0)
            lv = Gtk.Label(label=f"{x['rss']:.0f} МБ"); lv.get_style_context().add_class("muted")
            h.pack_start(ln, True, True, 0); h.pack_end(lv, False, False, 0)
            c.pack_start(h, False, False, 0); c.pack_start(Bar(self, x["rss"]/max(1.0, mx), "purple"), False, False, 0)
            r.pack_start(c, True, True, 0); self.ram_box.pack_start(r, False, False, 0)
        self.ram_box.show_all()

    def _hist_work(self) -> None:
        now_i = int(time.time()); span = 86400 if self.rk == "24h" else 10*86400; since = now_i - span
        con = common.connect_db()
        try:
            rs = con.execute("SELECT ts, percent, status, ac_online, power_w, screen_on FROM bw_samples WHERE ts>=? ORDER BY ts ASC", (since,)).fetchall()
            pts = [{"ts": int(r[0]), "pct": float(r[1]), "chg": r[2]=="Charging" or int(r[3] or 0)==1,
                    "w": float(r[4] or 0), "scr": r[5]} for r in rs]
            if len(pts) > 260: stp = len(pts)/260; pts = [pts[int(i*stp)] for i in range(260)]
            nb = 24 if self.rk == "24h" else 10
            scr = common.compute_screen_activity(con, since, now_i, nb, self.rk)
            dis_n = con.execute("SELECT COUNT(*) FROM bw_app_usage WHERE ts>=? AND is_discharging=1", (since,)).fetchone()[0]
            md = dis_n >= 1
            ra = con.execute(
                f"SELECT app_name, MAX(icon_name), SUM(cpu_sec), SUM(io_mb), AVG(rss_mb), MAX(pid_count), "
                f"SUM(score), SUM(est_wh), MAX(ts), "
                f"SUM(CASE WHEN screen_on=1 AND (cpu_sec>=0.05 OR io_mb>=0.2 OR app_name='Экран (подсветка)') THEN dt_sec ELSE 0 END) "
                f"FROM bw_app_usage WHERE ts>=? {'AND is_discharging=1' if md else ''} GROUP BY app_name "
                f"ORDER BY {'SUM(est_wh) DESC, SUM(score) DESC' if md else 'SUM(score) DESC'} LIMIT 20", (since,)
            ).fetchall()
            tw = sum(float(r[7] or 0) for r in ra); ts_ = sum(float(r[6] or 0) for r in ra)
            apps = [{"name": str(r[0]), "icon": str(r[1] or ""), "cpu": float(r[2] or 0), "io": float(r[3] or 0),
                     "rss": float(r[4] or 0), "pids": int(r[5] or 0), "wh": float(r[7] or 0),
                     "act_m": (scr["on_m"] if str(r[0]) == "Экран (подсветка)" else float(r[9] or 0) / 60.0),
                     "sh": (float(r[7] or 0)/tw*100 if (md and tw>1e-6) else (float(r[6] or 0)/ts_*100 if ts_>1e-6 else 0.0)),
                     "ts": int(r[8] or 0)} for r in ra]
            hr = [{"day": str(r[0]), "h": float(r[1])} for r in con.execute("SELECT day, health_pct FROM bw_health_daily ORDER BY day ASC LIMIT 120").fetchall()]
            sess = common.discharge_sessions(con)
            wk = common.weekly_compare(con, now_i)
            slp = [{"t0": int(r[0]), "dur": float(r[1]), "dr": float(r[2]), "dph": float(r[3])}
                   for r in con.execute("SELECT start_ts, duration_min, drain_pct, drain_pct_per_h FROM bw_sleep_events ORDER BY end_ts DESC LIMIT 4").fetchall()]
        finally: con.close()
        GLib.idle_add(self._apply_hist, pts, scr, apps, md, tw, hr, sess, wk, slp)

    def _apply_hist(self, pts, scr, apps, md, tw, hr, sess, wk, slp) -> bool:
        self.last_sleep, self.last_scr = slp, scr
        self.lchart.set_data(pts, self.rk)
        self.achart.set_data(scr["buckets"], self.rk)
        self.hchart.set_data(hr)

        if scr["has_data"]:
            self.l_son.set_text(common.fmt_dur(scr["on_m"]))
            self.l_son_s.set_text(f"от АКБ: {common.fmt_dur(scr['on_bat_m'])}  •  от сети: {common.fmt_dur(scr['on_ac_m'])}")
            self.l_soff.set_text(common.fmt_dur(scr["off_m"] + scr["sleep_m"]))
            self.l_soff_s.set_text(f"экран выкл./фон: {common.fmt_dur(scr['off_m'])}  •  сон: {common.fmt_dur(scr['sleep_m'])}")
            self.l_today.set_text(f"Сегодня: экран включён {common.fmt_dur(scr['td_on_m'])}  •  экран выключен {common.fmt_dur(scr['td_off_m'])}")
            if self.tm_scr: self.tm_scr.set_label(f"Экран сегодня: {common.fmt_dur(scr['td_on_m'])}")
        else:
            self.l_son.set_text("Сбор…")
            self.l_son_s.set_text("учёт экрана начался с v2.2.0")
            self.l_soff.set_text("—")
            self.l_soff_s.set_text("появится через пару минут")
            self.l_today.set_text("Первые минуты после обновления: собираю активность экрана…")

        ptxt = "за 24 ч" if self.rk == "24h" else "за 10 дн"
        st = (f"Оценка расхода от АКБ {ptxt} (~{tw:.2f} Вт·ч)" if md else f"Работа от сети {ptxt} — показана доля активности CPU/IO") if apps else f"Собираю данные {ptxt}…"
        self.l_src.set_text(st); self.l_asub.set_text(st)
        self._fill_apps(self.ov_apps, apps[:5], md); self._fill_apps(self.full_apps, apps, md)

        if wk["cur"] is not None and wk["prev"] is not None:
            diff = wk["cur"] - wk["prev"]
            self.l_week.set_text(f"Эта неделя от АКБ: {wk['cur']:.1f} Вт vs прошлая {wk['prev']:.1f} Вт ({'+' if diff>=0 else ''}{diff:.1f} Вт)")
        elif wk["cur"] is not None:
            self.l_week.set_text(f"Средний расход на этой неделе от АКБ: {wk['cur']:.1f} Вт")
        else:
            self.l_week.set_text("Сравнение недель появится после работы от АКБ")

        self._clr(self.sess_box)
        lines = [(f"{datetime.fromtimestamp(s['t0']).strftime('%d.%m %H:%M')} • {s['p0']:.0f}% → {s['p1']:.0f}%",
                  f"{common.fmt_dur(s['dur'])} • {s['avg_w']:.1f} Вт • топ: {s['top']}") for s in sess]
        for sl in slp:
            lines.append((f"Сон {datetime.fromtimestamp(sl['t0']).strftime('%d.%m %H:%M')} ({common.fmt_dur(sl['dur'])})",
                          f"−{sl['dr']:.1f}% ({sl['dph']:.1f}%/ч)"))
        if not lines: lines.append(("Сессий пока нет", "появятся после работы от АКБ / сна"))
        for i, (k, v) in enumerate(lines): self.sess_box.pack_start(self._kv(k, v, i == len(lines)-1), False, False, 0)
        self.sess_box.show_all()
        return False

    def _fill_apps(self, box: Gtk.Box, items: list[dict[str, Any]], md: bool) -> None:
        self._clr(box)
        if not items:
            lb = Gtk.Label(label="Данных по процессам пока мало. Нажми ↻ или подожди 1 минуту."); lb.set_xalign(0); lb.get_style_context().add_class("muted")
            box.pack_start(lb, False, False, 4); box.show_all(); return
        key_s = "act_m" if self.metric == "time" else "sh"
        mx = max([x[key_s] for x in items], default=1.0)
        for it in items:
            btn = Gtk.Button(); btn.get_style_context().add_class("ios-app")
            btn.connect("clicked", lambda _w, x=it, m=md: self._app_dlg(x, m))
            row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=11)
            row.pack_start(Badge(it["name"], it["icon"], 34), False, False, 0)
            col = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=3)
            top = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            ln = Gtk.Label(label=it["name"]); ln.set_xalign(0); ln.set_ellipsize(Pango.EllipsizeMode.END)
            if self.metric == "pct":
                rt = f"{it['sh']:.1f}%"; cls = "vg" if md else "vb"
            elif self.metric == "time":
                rt = f"акт. {common.fmt_dur(it['act_m'])}" if it["act_m"] >= 1 else "< 1 мин"; cls = "vb"
            else:
                rt = f"{it['wh']:.2f} Вт·ч" if (md and it["wh"] > 0.005) else f"CPU {common.fmt_cpu(it['cpu'])}"; cls = "muted"
            lr = Gtk.Label(label=rt); lr.get_style_context().add_class(cls)
            top.pack_start(ln, True, True, 0); top.pack_end(lr, False, False, 0)
            col.pack_start(top, False, False, 0)
            bar_c = "blue" if self.metric == "time" else ("orange" if it["sh"] >= 35 else ("green" if md else "blue"))
            col.pack_start(Bar(self, it[key_s]/max(1.0, mx), bar_c), False, False, 0)
            sub_t = ("Время включённого экрана и оценка подсветки" if it["name"] == "Экран (подсветка)" else
                     ("Активное время дискретки NVIDIA" if it["name"] == "NVIDIA dGPU (активна)" else
                      f"Акт. ~{common.fmt_dur(it['act_m'])}  •  CPU: {common.fmt_cpu(it['cpu'])}  •  ОЗУ: ~{it['rss']:.0f} МБ"))
            ls = Gtk.Label(label=sub_t); ls.set_xalign(0); ls.get_style_context().add_class("muted")
            col.pack_start(ls, False, False, 0); row.pack_start(col, True, True, 0); btn.add(row)
            box.pack_start(btn, False, False, 0)
        box.show_all()

    def _app_dlg(self, it: dict[str, Any], md: bool) -> None:
        d = Gtk.Dialog(title=it["name"], transient_for=self, flags=0); d.add_button("Закрыть", Gtk.ResponseType.CLOSE); d.set_default_size(370, -1)
        cd = self._card(4); cd.set_margin_start(14); cd.set_margin_end(14); cd.set_margin_top(12); cd.set_margin_bottom(10)
        rs = [("Доля", f"{it['sh']:.1f}%"), ("Время с активным экраном", f"~{common.fmt_dur(it['act_m'])}"),
              ("Энергия", f"{it['wh']:.3f} Вт·ч" if md else "От сети"),
              ("CPU время", common.fmt_cpu(it["cpu"])), ("Диск I/O", f"{it['io']:.1f} МБ"),
              ("ОЗУ (RSS)", f"{it['rss']:.0f} МБ"), ("Процессов", str(it["pids"])),
              ("Последняя запись", datetime.fromtimestamp(it["ts"]).strftime("%d.%m %H:%M") if it["ts"] else "—")]
        for i, (k, v) in enumerate(rs): cd.pack_start(self._kv(k, v, i == len(rs)-1), False, False, 0)
        if it["name"] not in common.PROTECTED and it["pids"] > 0:
            kb = Gtk.Button(label="Завершить процесс (SIGTERM)"); kb.get_style_context().add_class("ios-kill"); kb.set_margin_top(8)
            kb.connect("clicked", lambda _w: self._confirm_kill(it["name"], d)); cd.pack_start(kb, False, False, 0)
        d.get_content_area().add(cd); d.show_all(); d.run(); d.destroy()

    def _confirm_kill(self, name: str, parent: Gtk.Dialog) -> None:
        q = Gtk.MessageDialog(transient_for=parent, flags=0, message_type=Gtk.MessageType.WARNING, buttons=Gtk.ButtonsType.YES_NO, text=f"Завершить «{name}»?")
        q.format_secondary_text("Будет отправлен SIGTERM только твоим процессам. Несохранённые данные могут потеряться.")
        resp = q.run(); q.destroy()
        if resp == Gtk.ResponseType.YES:
            ok, sk = common.kill_app(name)
            m = Gtk.MessageDialog(transient_for=parent, flags=0, message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK, text=f"Отправлен SIGTERM: {ok} проц. (пропущено: {sk})")
            m.run(); m.destroy(); parent.destroy(); self._manual_ref()

    def _export(self) -> None:
        dl = Path.home() / "Downloads"; dl.mkdir(parents=True, exist_ok=True)
        st = datetime.now().strftime("%Y%m%d_%H%M%S")
        jp, cp = dl / f"battwatch_{st}.json", dl / f"battwatch_{st}.csv"
        con = common.connect_db()
        try: sm = [dict(r) for r in con.execute("SELECT * FROM bw_samples ORDER BY ts DESC LIMIT 2000").fetchall()]
        finally: con.close()
        jp.write_text(json.dumps({"app": f"{common.APP_NAME} {common.APP_VERSION}", "laptop": self.model,
                                  "battery": self.last_bat, "estimates": {k: str(v) for k, v in self.last_est.items()},
                                  "sensors": self.last_sns}, ensure_ascii=False, indent=2), encoding="utf-8")
        if sm:
            with cp.open("w", newline="", encoding="utf-8") as fh:
                w = csv.DictWriter(fh, fieldnames=list(sm[0].keys())); w.writeheader(); w.writerows(sm)
        m = Gtk.MessageDialog(transient_for=self, flags=0, message_type=Gtk.MessageType.INFO, buttons=Gtk.ButtonsType.OK, text="Отчёт сохранён")
        m.format_secondary_text(f"{jp}\n{cp}"); m.run(); m.destroy()

def main() -> None:
    if not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        print("Нет DISPLAY/WAYLAND_DISPLAY — запускай BattWatch из графической сессии.", file=sys.stderr); sys.exit(1)
    common.ensure_dir()
    lock_fh = open(common.LOCK_PATH, "a+")
    try: fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        try:
            pid = int(common.PID_PATH.read_text().strip())
            os.kill(pid, signal.SIGUSR1)
        except Exception: pass
        print("BattWatch уже запущен — поднимаю окно."); return
    common.PID_PATH.write_text(str(os.getpid()), encoding="utf-8")
    GLib.set_prgname("battwatch"); GLib.set_application_name(common.APP_NAME)
    _win = BattWatch(start_tray="--tray" in sys.argv)
    Gtk.main()

if __name__ == "__main__": main()
