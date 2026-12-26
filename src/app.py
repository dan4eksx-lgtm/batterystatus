#!/usr/bin/env python3
from datetime import datetime
import fcntl
import math
from pathlib import Path
import signal
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
import collector
import common

import cairo
import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, GLib, Gtk

try:
    gi.require_version("AyatanaAppIndicator3", "0.1")
    from gi.repository import AyatanaAppIndicator3 as AppIndicator
except (ValueError, ImportError):
    gi.require_version("AppIndicator3", "0.1")
    from gi.repository import AppIndicator3 as AppIndicator

CSS = """
window {
    background-color: #151821;
    color: #e5e7eb;
}
headerbar {
    background-color: #1b1f2b;
    background-image: none;
    border-bottom: 1px solid #2b3142;
    box-shadow: none;
}
.card {
    background-color: #1e2230;
    border: 1px solid #2f3548;
    border-radius: 12px;
    padding: 14px;
}
.muted {
    color: #94a3b8;
    font-size: 12px;
}
.section-title {
    color: #cbd5e1;
    font-size: 13px;
    font-weight: bold;
}
.hero-num {
    color: #f8fafc;
    font-size: 36px;
    font-weight: bold;
}
.metric-val {
    color: #f8fafc;
    font-size: 18px;
    font-weight: bold;
}
.badge-good { color: #34d399; font-weight: bold; }
.badge-blue { color: #60a5fa; font-weight: bold; }
.badge-warn { color: #fbbf24; font-weight: bold; }
.badge-bad  { color: #f87171; font-weight: bold; }

progressbar trough {
    background-color: #2c3244;
    border-radius: 6px;
    min-height: 10px;
    border: none;
}
progressbar progress {
    border-radius: 6px;
    min-height: 10px;
    border: none;
    background-image: none;
}
.bar-charge progress { background-color: #34d399; }
.bar-good progress   { background-color: #60a5fa; }
.bar-warn progress   { background-color: #fbbf24; }
.bar-low progress    { background-color: #f87171; }

button.mode-btn {
    background-color: #262b3b;
    background-image: none;
    border: 1px solid #353c52;
    border-radius: 8px;
    padding: 4px 12px;
    color: #cbd5e1;
    box-shadow: none;
}
button.mode-btn:hover {
    background-color: #30374c;
}
button.mode-btn.mode-active {
    background-color: #2563eb;
    border-color: #3b82f6;
    color: #ffffff;
    font-weight: bold;
}
button.mode-btn.mode-active:hover {
    background-color: #1d4ed8;
}
"""

STATUS_RU = {
    "Charging": "Заряжается",
    "Discharging": "От батареи",
    "Full": "Полностью заряжена",
    "Not charging": "От сети (не заряжается)",
    "Unknown": "Неизвестно",
}


def hex_rgb(h):
    h = h.lstrip("#")
    return int(h[0:2], 16) / 255.0, int(h[2:4], 16) / 255.0, int(h[4:6], 16) / 255.0


def set_class(widget, target, choices):
    ctx = widget.get_style_context()
    for c in choices:
        if ctx.has_class(c):
            ctx.remove_class(c)
    if target:
        ctx.add_class(target)


def pick_tray_icon(cap, status):
    if status == "Charging":
        if cap >= 90:
            return "battery-full-charging-symbolic"
        if cap >= 50:
            return "battery-good-charging-symbolic"
        if cap >= 20:
            return "battery-low-charging-symbolic"
        return "battery-caution-charging-symbolic"
    if status == "Full":
        return "battery-full-charged-symbolic"
    if cap >= 90:
        return "battery-full-symbolic"
    if cap >= 45:
        return "battery-good-symbolic"
    if cap >= 20:
        return "battery-low-symbolic"
    return "battery-caution-symbolic"


def health_label(pct):
    if pct is None:
        return "Н/Д", "muted", "#94a3b8"
    if pct >= 85:
        return "Отличное", "badge-good", "#34d399"
    if pct >= 70:
        return "Хорошее", "badge-blue", "#60a5fa"
    if pct >= 55:
        return "Среднее", "badge-warn", "#fbbf24"
    return "Изношена", "badge-bad", "#f87171"


def draw_empty_msg(cr, w, h, text):
    cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
    cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
    cr.set_font_size(12)
    ext = cr.text_extents(text)
    cr.move_to((w - ext.width) / 2, (h + ext.height) / 2)
    cr.show_text(text)


def rounded_rect(cr, x, y, w, h, r):
    r = min(r, w / 2, h / 2)
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2, 0)
    cr.arc(x + w - r, y + h - r, r, 0, math.pi / 2)
    cr.arc(x + r, y + h - r, r, math.pi / 2, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3 * math.pi / 2)
    cr.close_path()


class BattWatchApp:
    def __init__(self):
        self.bat = None
        self.data = None
        self.chart_mode = "day"
        self.ui_timer_id = None

        self._apply_css()
        self._build_indicator()
        self._build_window()

        # Если БД пустая — сразу снять первую точку
        self.refresh_tray()
        self.bat = common.read_battery()
        self.data = common.load_dashboard_data(self.bat)
        if self.data["total_samples"] == 0:
            collector.collect_once()
            self.data = common.load_dashboard_data(self.bat)
        self._update_ui_widgets()

        # В фоне раз в 30 сек обновляется ТОЛЬКО текст в трее
        GLib.timeout_add_seconds(30, self.refresh_tray)

    def _apply_css(self):
        provider = Gtk.CssProvider()
        provider.load_from_data(CSS.encode("utf-8"))
        Gtk.StyleContext.add_provider_for_screen(
            Gdk.Screen.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION,
        )

    def _build_indicator(self):
        self.indicator = AppIndicator.Indicator.new(
            "battwatch-tray",
            "battery-good-symbolic",
            AppIndicator.IndicatorCategory.SYSTEM_SERVICES,
        )
        self.indicator.set_status(AppIndicator.IndicatorStatus.ACTIVE)

        menu = Gtk.Menu()

        self.menu_status = Gtk.MenuItem(label="Загрузка...")
        self.menu_status.set_sensitive(False)
        menu.append(self.menu_status)
        menu.append(Gtk.SeparatorMenuItem())

        mi_stats = Gtk.MenuItem(label="Открыть статистику")
        mi_stats.connect("activate", lambda *_: self.show_window("stats"))
        menu.append(mi_stats)

        mi_health = Gtk.MenuItem(label="Здоровье АКБ")
        mi_health.connect("activate", lambda *_: self.show_window("health"))
        menu.append(mi_health)

        mi_ref = Gtk.MenuItem(label="Обновить сейчас")
        mi_ref.connect("activate", self.on_manual_refresh)
        menu.append(mi_ref)

        menu.append(Gtk.SeparatorMenuItem())

        mi_quit = Gtk.MenuItem(label="Выход")
        mi_quit.connect("activate", lambda *_: Gtk.main_quit())
        menu.append(mi_quit)

        menu.show_all()
        self.indicator.set_menu(menu)

    def _make_card(self):
        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        box.get_style_context().add_class("card")
        return box

    def _make_metric_card(self, title):
        card = self._make_card()
        lbl_t = Gtk.Label(label=title, xalign=0)
        lbl_t.get_style_context().add_class("muted")
        lbl_v = Gtk.Label(label="—", xalign=0)
        lbl_v.get_style_context().add_class("metric-val")
        lbl_s = Gtk.Label(label="", xalign=0)
        lbl_s.get_style_context().add_class("muted")
        card.pack_start(lbl_t, False, False, 0)
        card.pack_start(lbl_v, False, False, 0)
        card.pack_start(lbl_s, False, False, 0)
        return card, lbl_v, lbl_s

    def _build_window(self):
        self.win = Gtk.Window(title="BattWatch")
        self.win.set_default_size(740, 700)
        self.win.set_position(Gtk.WindowPosition.CENTER)
        self.win.connect("delete-event", self.on_close_to_tray)

        hb = Gtk.HeaderBar()
        hb.set_show_close_button(True)
        self.win.set_titlebar(hb)

        self.stack = Gtk.Stack()
        self.stack.set_transition_type(Gtk.StackTransitionType.SLIDE_LEFT_RIGHT)
        self.stack.set_transition_duration(180)

        switcher = Gtk.StackSwitcher()
        switcher.set_stack(self.stack)
        hb.set_custom_title(switcher)

        btn_ref = Gtk.Button.new_from_icon_name("view-refresh-symbolic", Gtk.IconSize.BUTTON)
        btn_ref.set_tooltip_text("Снять показания сейчас")
        btn_ref.connect("clicked", self.on_manual_refresh)
        hb.pack_end(btn_ref)

        self.stack.add_titled(self._build_stats_tab(), "stats", "Статистика")
        self.stack.add_titled(self._build_health_tab(), "health", "Здоровье АКБ")

        self.win.add(self.stack)

    def _build_stats_tab(self):
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(14)
        root.set_margin_bottom(16)
        root.set_margin_start(16)
        root.set_margin_end(16)

        # Главная карточка заряда
        hero = self._make_card()
        top_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)

        left_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
        self.lbl_pct = Gtk.Label(label="—%", xalign=0)
        self.lbl_pct.get_style_context().add_class("hero-num")
        self.lbl_status = Gtk.Label(label="—", xalign=0)
        self.lbl_status.get_style_context().add_class("muted")
        left_box.pack_start(self.lbl_pct, False, False, 0)
        left_box.pack_start(self.lbl_status, False, False, 0)

        right_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        right_box.set_valign(Gtk.Align.CENTER)
        self.lbl_eta_title = Gtk.Label(label="Осталось", xalign=1)
        self.lbl_eta_title.get_style_context().add_class("muted")
        self.lbl_eta = Gtk.Label(label="—", xalign=1)
        self.lbl_eta.get_style_context().add_class("metric-val")
        self.lbl_power = Gtk.Label(label="—", xalign=1)
        self.lbl_power.get_style_context().add_class("muted")
        right_box.pack_start(self.lbl_eta_title, False, False, 0)
        right_box.pack_start(self.lbl_eta, False, False, 0)
        right_box.pack_start(self.lbl_power, False, False, 0)

        top_row.pack_start(left_box, True, True, 0)
        top_row.pack_end(right_box, False, False, 0)

        self.prog_bat = Gtk.ProgressBar()
        hero.pack_start(top_row, False, False, 0)
        hero.pack_start(self.prog_bat, False, False, 4)
        root.pack_start(hero, False, False, 0)

        # Компактные метрики
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        c1, self.lbl_s_health, self.lbl_s_health_sub = self._make_metric_card("Здоровье АКБ")
        c2, self.lbl_s_scr_today, self.lbl_s_scr_bat = self._make_metric_card("Экран сегодня")
        c3, self.lbl_s_scr_est, self.lbl_s_scr_est_sub = self._make_metric_card("Полный цикл экрана")
        grid.attach(c1, 0, 0, 1, 1)
        grid.attach(c2, 1, 0, 1, 1)
        grid.attach(c3, 2, 0, 1, 1)
        root.pack_start(grid, False, False, 0)

        # Карточка с графиками и переключателем День / 7 дней
        chart_card = self._make_card()
        hdr = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        lbl_g = Gtk.Label(label="Графики статистики", xalign=0)
        lbl_g.get_style_context().add_class("section-title")
        hdr.pack_start(lbl_g, True, True, 0)

        self.btn_day = Gtk.Button(label="За день (24 ч)")
        self.btn_day.get_style_context().add_class("mode-btn")
        self.btn_day.get_style_context().add_class("mode-active")
        self.btn_day.connect("clicked", lambda *_: self.set_chart_mode("day"))

        self.btn_week = Gtk.Button(label="За 7 дней")
        self.btn_week.get_style_context().add_class("mode-btn")
        self.btn_week.connect("clicked", lambda *_: self.set_chart_mode("week"))

        hdr.pack_end(self.btn_week, False, False, 0)
        hdr.pack_end(self.btn_day, False, False, 0)
        chart_card.pack_start(hdr, False, False, 0)

        self.lbl_c1_title = Gtk.Label(label="Уровень заряда, %", xalign=0)
        self.lbl_c1_title.get_style_context().add_class("muted")
        self.da_top = Gtk.DrawingArea()
        self.da_top.set_size_request(-1, 185)
        self.da_top.connect("draw", self.on_draw_top)

        self.lbl_c2_title = Gtk.Label(label="Мощность заряда / разряда, Вт", xalign=0)
        self.lbl_c2_title.get_style_context().add_class("muted")
        self.da_bottom = Gtk.DrawingArea()
        self.da_bottom.set_size_request(-1, 150)
        self.da_bottom.connect("draw", self.on_draw_bottom)

        chart_card.pack_start(self.lbl_c1_title, False, False, 2)
        chart_card.pack_start(self.da_top, False, False, 0)
        chart_card.pack_start(self.lbl_c2_title, False, False, 4)
        chart_card.pack_start(self.da_bottom, False, False, 0)
        root.pack_start(chart_card, False, False, 0)

        self.lbl_footer = Gtk.Label(label="", xalign=0)
        self.lbl_footer.get_style_context().add_class("muted")
        root.pack_start(self.lbl_footer, False, False, 0)

        scroll.add(root)
        return scroll

    def _build_health_tab(self):
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        root = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=12)
        root.set_margin_top(14)
        root.set_margin_bottom(16)
        root.set_margin_start(16)
        root.set_margin_end(16)

        # Круговой индикатор здоровья
        hero = self._make_card()
        hrow = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=18)

        self.da_gauge = Gtk.DrawingArea()
        self.da_gauge.set_size_request(150, 140)
        self.da_gauge.connect("draw", self.on_draw_gauge)
        hrow.pack_start(self.da_gauge, False, False, 0)

        info = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
        info.set_valign(Gtk.Align.CENTER)
        self.lbl_h_state = Gtk.Label(label="—", xalign=0)
        self.lbl_h_state.get_style_context().add_class("metric-val")
        self.lbl_h_loss = Gtk.Label(label="—", xalign=0)
        self.lbl_h_loss.get_style_context().add_class("muted")
        self.lbl_h_loss.set_line_wrap(True)
        self.lbl_h_capline = Gtk.Label(label="—", xalign=0)
        self.lbl_h_capline.set_line_wrap(True)
        info.pack_start(self.lbl_h_state, False, False, 0)
        info.pack_start(self.lbl_h_capline, False, False, 0)
        info.pack_start(self.lbl_h_loss, False, False, 0)
        hrow.pack_start(info, True, True, 0)

        hero.pack_start(hrow, False, False, 0)
        root.pack_start(hero, False, False, 0)

        # Сетка технических параметров здоровья
        grid = Gtk.Grid(column_spacing=12, row_spacing=12, column_homogeneous=True)
        m1, self.lbl_h_real, self.lbl_h_real_sub = self._make_metric_card("Текущая ёмкость")
        m2, self.lbl_h_design, self.lbl_h_design_sub = self._make_metric_card("Заводская ёмкость")
        m3, self.lbl_h_cycles, self.lbl_h_cycles_sub = self._make_metric_card("Циклы перезарядки")
        m4, self.lbl_h_volt, self.lbl_h_volt_sub = self._make_metric_card("Напряжение")
        m5, self.lbl_h_temp, self.lbl_h_temp_sub = self._make_metric_card("Температура АКБ")
        m6, self.lbl_h_tech, self.lbl_h_tech_sub = self._make_metric_card("Модель и тип")

        grid.attach(m1, 0, 0, 1, 1)
        grid.attach(m2, 1, 0, 1, 1)
        grid.attach(m3, 0, 1, 1, 1)
        grid.attach(m4, 1, 1, 1, 1)
        grid.attach(m5, 0, 2, 1, 1)
        grid.attach(m6, 1, 2, 1, 1)
        root.pack_start(grid, False, False, 0)

        # График деградации ёмкости
        trend_card = self._make_card()
        lbl_tr = Gtk.Label(label="Динамика реальной ёмкости (до 30 дней), Вт·ч", xalign=0)
        lbl_tr.get_style_context().add_class("section-title")
        self.da_health = Gtk.DrawingArea()
        self.da_health.set_size_request(-1, 155)
        self.da_health.connect("draw", self.on_draw_health_trend)
        trend_card.pack_start(lbl_tr, False, False, 0)
        trend_card.pack_start(self.da_health, False, False, 0)
        root.pack_start(trend_card, False, False, 0)

        # Короткая памятка
        tips_card = self._make_card()
        lbl_tp = Gtk.Label(label="Как замедлить износ", xalign=0)
        lbl_tp.get_style_context().add_class("section-title")
        lbl_body = Gtk.Label(
            label=(
                "• Старайтесь не разряжать батарею в 0% — оптимально держать рабочий диапазон 20–80%.\n"
                "• Главный враг лития — постоянный нагрев при 100% заряде (игры/нагрузка на горячем ноутбуке).\n"
                "• Замедляйте деградацию калибровкой не чаще раза в несколько месяцев — глубокие циклы её ускоряют."
            ),
            xalign=0,
        )
        lbl_body.get_style_context().add_class("muted")
        lbl_body.set_line_wrap(True)
        tips_card.pack_start(lbl_tp, False, False, 0)
        tips_card.pack_start(lbl_body, False, False, 0)
        root.pack_start(tips_card, False, False, 0)

        scroll.add(root)
        return scroll

    def set_chart_mode(self, mode):
        self.chart_mode = mode
        if mode == "day":
            self.btn_day.get_style_context().add_class("mode-active")
            self.btn_week.get_style_context().remove_class("mode-active")
            self.lbl_c1_title.set_text("Уровень заряда, %")
            self.lbl_c2_title.set_text("Мощность заряда / разряда, Вт")
        else:
            self.btn_week.get_style_context().add_class("mode-active")
            self.btn_day.get_style_context().remove_class("mode-active")
            self.lbl_c1_title.set_text("Время экрана по дням, ч (синий — от батареи)")
            self.lbl_c2_title.set_text("Расход энергии за день, Вт·ч")
        self.da_top.queue_draw()
        self.da_bottom.queue_draw()

    def refresh_tray(self):
        bat = common.read_battery()
        if bat is None:
            self.indicator.set_label("Н/Д", "100%")
            self.menu_status.set_label("Батарея не найдена")
            return True

        cap = bat["capacity"]
        st = bat["status"]
        self.indicator.set_icon_full(pick_tray_icon(cap, st), f"Заряд {cap}%")
        suffix = " ⚡" if st == "Charging" else ""
        self.indicator.set_label(f"{cap}%{suffix}", "100% ⚡")

        pw_txt = f" · {bat['power_w']:.1f} Вт" if bat.get("power_w") is not None else ""
        st_ru = STATUS_RU.get(st, st)
        self.menu_status.set_label(f"{st_ru}: {cap}%{pw_txt}")
        return True

    def on_ui_tick(self):
        if not self.win.get_visible():
            self.ui_timer_id = None
            return False
        self.bat = common.read_battery()
        self.data = common.load_dashboard_data(self.bat)
        self._update_ui_widgets()
        return True

    def on_manual_refresh(self, *_):
        collector.collect_once()
        self.refresh_tray()
        self.bat = common.read_battery()
        self.data = common.load_dashboard_data(self.bat)
        self._update_ui_widgets()

    def show_window(self, tab_name="stats"):
        self.bat = common.read_battery()
        self.data = common.load_dashboard_data(self.bat)
        self._update_ui_widgets()
        self.stack.set_visible_child_name(tab_name)
        self.win.show_all()
        self.win.present()
        if self.ui_timer_id is None:
            self.ui_timer_id = GLib.timeout_add_seconds(10, self.on_ui_tick)

    def on_close_to_tray(self, widget, event):
        if self.ui_timer_id is not None:
            GLib.source_remove(self.ui_timer_id)
            self.ui_timer_id = None
        widget.hide()
        return True

    def _update_ui_widgets(self):
        bat = self.bat
        d = self.data
        if bat is None:
            self.lbl_pct.set_text("Н/Д")
            self.lbl_status.set_text("Датчик батареи не найден в /sys/class/power_supply/")
            return

        cap = bat["capacity"]
        st = bat["status"]
        self.lbl_pct.set_text(f"{cap}%")
        ac_note = " · кабель подключён" if bat["ac_online"] else " · автономно"
        self.lbl_status.set_text(f"{STATUS_RU.get(st, st)}{ac_note}")

        self.prog_bat.set_fraction(max(0.0, min(1.0, cap / 100.0)))
        bar_classes = ["bar-charge", "bar-good", "bar-warn", "bar-low"]
        if st == "Charging":
            set_class(self.prog_bat, "bar-charge", bar_classes)
        elif cap >= 50:
            set_class(self.prog_bat, "bar-good", bar_classes)
        elif cap >= 20:
            set_class(self.prog_bat, "bar-warn", bar_classes)
        else:
            set_class(self.prog_bat, "bar-low", bar_classes)

        eta = d["eta_h"]
        if st == "Charging":
            self.lbl_eta_title.set_text("До полного заряда")
            self.lbl_eta.set_text(common.fmt_duration(eta) if eta is not None else "Вычисляется...")
        elif st == "Discharging":
            self.lbl_eta_title.set_text("До разряда")
            self.lbl_eta.set_text(common.fmt_duration(eta) if eta is not None else "Вычисляется...")
        else:
            self.lbl_eta_title.set_text("Питание от сети")
            self.lbl_eta.set_text("Заряд не расходуется")

        pw_live = bat.get("power_w")
        pw_avg = d.get("avg_power_w")
        if pw_live is not None and pw_live > 0.05:
            avg_s = f" (ср. {pw_avg:.1f} Вт)" if pw_avg else ""
            self.lbl_power.set_text(f"Мощность: {pw_live:.1f} Вт{avg_s}")
        else:
            self.lbl_power.set_text("Мощность: 0.0 Вт (холостой ход)")

        hp = bat.get("health_pct")
        h_word, h_cls, _ = health_label(hp)
        self.lbl_s_health.set_text(f"{hp:.1f}%" if hp is not None else "Н/Д")
        set_class(self.lbl_s_health, h_cls, ["badge-good", "badge-blue", "badge-warn", "badge-bad"])
        if bat["energy_full_wh"] and bat["energy_design_wh"]:
            self.lbl_s_health_sub.set_text(f"{bat['energy_full_wh']:.1f} / {bat['energy_design_wh']:.1f} Вт·ч")
        else:
            self.lbl_s_health_sub.set_text(h_word)

        self.lbl_s_scr_today.set_text(common.fmt_duration(d["screen_today_h"]) if d["screen_today_h"] > 0 else "0 мин")
        self.lbl_s_scr_bat.set_text(f"от АКБ: {common.fmt_duration(d['screen_bat_today_h']) if d['screen_bat_today_h'] > 0 else '0 мин'}")

        if d["est_full_screen_h"] is not None:
            self.lbl_s_scr_est.set_text(f"~{common.fmt_duration(d['est_full_screen_h'])}")
            self.lbl_s_scr_est_sub.set_text(d["est_source"])
        else:
            self.lbl_s_scr_est.set_text("—")
            self.lbl_s_scr_est_sub.set_text("появится при работе от АКБ")

        self.lbl_footer.set_text(
            f"Точек в базе: {d['total_samples']} · сбор раз в 2 мин (systemd timer) · "
            f"устройство: {bat['name']}"
        )

        # Вкладка здоровья
        self.lbl_h_state.set_text(f"Состояние: {h_word}")
        set_class(self.lbl_h_state, h_cls, ["badge-good", "badge-blue", "badge-warn", "badge-bad"])
        if bat["energy_full_wh"] and bat["energy_design_wh"]:
            diff = bat["energy_design_wh"] - bat["energy_full_wh"]
            wear = max(0.0, 100.0 - hp)
            self.lbl_h_capline.set_text(
                f"Сейчас доступно {bat['energy_full_wh']:.2f} Вт·ч из заводских {bat['energy_design_wh']:.2f} Вт·ч."
            )
            if diff > 0:
                self.lbl_h_loss.set_text(f"Износ: {wear:.1f}% (−{diff:.2f} Вт·ч от новой)")
            else:
                self.lbl_h_loss.set_text("Ёмкость не ниже заводской.")
        else:
            self.lbl_h_capline.set_text("Контроллер не передаёт полную ёмкость в Вт·ч.")
            self.lbl_h_loss.set_text("")

        self.lbl_h_real.set_text(f"{bat['energy_full_wh']:.2f} Вт·ч" if bat["energy_full_wh"] else "Н/Д")
        now_wh = bat.get("energy_now_wh")
        self.lbl_h_real_sub.set_text(f"сейчас внутри: {now_wh:.2f} Вт·ч" if now_wh is not None else "")

        self.lbl_h_design.set_text(f"{bat['energy_design_wh']:.2f} Вт·ч" if bat["energy_design_wh"] else "Н/Д")
        self.lbl_h_design_sub.set_text("заявлено производителем")

        if bat["cycle_count"] is not None:
            self.lbl_h_cycles.set_text(str(bat["cycle_count"]))
            self.lbl_h_cycles_sub.set_text("из контроллера АКБ")
        elif d["eq_cycles"] is not None:
            self.lbl_h_cycles.set_text(f"~{d['eq_cycles']:.2f}")
            self.lbl_h_cycles_sub.set_text("экв. циклов (EC не отдаёт счётчик)")
        else:
            self.lbl_h_cycles.set_text("Н/Д")
            self.lbl_h_cycles_sub.set_text("EC не отдаёт параметр")

        self.lbl_h_volt.set_text(f"{bat['voltage_v']:.2f} В" if bat["voltage_v"] else "Н/Д")
        self.lbl_h_volt_sub.set_text(
            f"проектное: {bat['voltage_design_v']:.2f} В" if bat["voltage_design_v"] else ""
        )

        if bat["temp_c"] is not None:
            self.lbl_h_temp.set_text(f"{bat['temp_c']:.1f} °C")
            self.lbl_h_temp_sub.set_text("норма до ~40 °C" if bat["temp_c"] <= 40 else "высокий нагрев!")
        else:
            self.lbl_h_temp.set_text("Нет датчика")
            self.lbl_h_temp_sub.set_text("не передаётся контроллером")

        self.lbl_h_tech.set_text(bat["technology"])
        self.lbl_h_tech_sub.set_text(f"{bat['manufacturer']} · {bat['model_name']}")

        self.da_top.queue_draw()
        self.da_bottom.queue_draw()
        self.da_gauge.queue_draw()
        self.da_health.queue_draw()

    def on_draw_gauge(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        cx, cy = w / 2, h / 2 + 6
        r = min(w, h) * 0.39
        lw = 12

        hp = self.bat.get("health_pct") if self.bat else None
        _, _, col_hex = health_label(hp)
        start = 0.75 * math.pi
        sweep = 1.5 * math.pi

        cr.set_line_width(lw)
        cr.set_line_cap(cairo.LINE_CAP_ROUND)
        cr.set_source_rgba(0.18, 0.21, 0.28, 1.0)
        cr.arc(cx, cy, r, start, start + sweep)
        cr.stroke()

        if hp is not None:
            frac = max(0.0, min(1.0, hp / 100.0))
            cr.set_source_rgb(*hex_rgb(col_hex))
            cr.arc(cx, cy, r, start, start + sweep * frac)
            cr.stroke()

        txt = f"{hp:.0f}%" if hp is not None else "—"
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        cr.set_font_size(24)
        cr.set_source_rgb(0.97, 0.98, 0.99)
        ext = cr.text_extents(txt)
        cr.move_to(cx - ext.width / 2, cy + 5)
        cr.show_text(txt)

        sub = "здоровье"
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(11)
        cr.set_source_rgb(0.58, 0.64, 0.72)
        ext2 = cr.text_extents(sub)
        cr.move_to(cx - ext2.width / 2, cy + 25)
        cr.show_text(sub)

    def _draw_line_chart(self, cr, w, h, pts, y_min, y_max, color_hex, unit="", ticks=4, fmt="{:.0f}", fill_status=False):
        pad_l, pad_r, pad_t, pad_b = 44, 14, 14, 26
        pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
        if pw < 40 or ph < 30:
            return
        if len(pts) < 2:
            draw_empty_msg(cr, w, h, "Накапливаются данные... (нужно хотя бы 2 замера)")
            return

        t_min, t_max = pts[0][0], pts[-1][0]
        span_t = max(1, t_max - t_min)
        span_y = max(0.01, y_max - y_min)

        # Горизонтальная сетка
        cr.set_line_width(1)
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10)
        for i in range(ticks + 1):
            frac = i / ticks
            yv = y_min + span_y * frac
            yy = pad_t + ph - frac * ph
            cr.set_source_rgba(0.22, 0.26, 0.34, 0.7)
            cr.move_to(pad_l, yy)
            cr.line_to(w - pad_r, yy)
            cr.stroke()
            lbl = fmt.format(yv) + unit
            cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
            ext = cr.text_extents(lbl)
            cr.move_to(pad_l - ext.width - 6, yy + 3.5)
            cr.show_text(lbl)

        # Подписи времени по оси X
        for i in range(5):
            frac = i / 4
            tx = t_min + span_t * frac
            xx = pad_l + frac * pw
            lbl = datetime.fromtimestamp(tx).strftime("%H:%M")
            ext = cr.text_extents(lbl)
            x_draw = max(pad_l, min(w - pad_r - ext.width, xx - ext.width / 2))
            cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
            cr.move_to(x_draw, h - 7)
            cr.show_text(lbl)

        coords = []
        for item in pts:
            t, val = item[0], item[1]
            cx = pad_l + ((t - t_min) / span_t) * pw
            cy = pad_t + ph - ((val - y_min) / span_y) * ph
            cy = max(pad_t, min(pad_t + ph, cy))
            coords.append((cx, cy, item[2] if len(item) > 2 else None))

        r, g, b = hex_rgb(color_hex)

        # Заливка под кривой
        grad = cairo.LinearGradient(0, pad_t, 0, pad_t + ph)
        grad.add_color_stop_rgba(0, r, g, b, 0.34)
        grad.add_color_stop_rgba(1, r, g, b, 0.02)
        cr.move_to(coords[0][0], pad_t + ph)
        for cx, cy, _ in coords:
            cr.line_to(cx, cy)
        cr.line_to(coords[-1][0], pad_t + ph)
        cr.close_path()
        cr.set_source(grad)
        cr.fill()

        # Линия графика
        cr.set_line_width(2.2)
        cr.set_line_join(cairo.LINE_JOIN_ROUND)
        cr.set_source_rgb(r, g, b)
        cr.move_to(coords[0][0], coords[0][1])
        for cx, cy, _ in coords[1:]:
            cr.line_to(cx, cy)
        cr.stroke()

        # Полоска статуса снизу (зелёный = зарядка, янтарный = от батареи)
        if fill_status:
            y_bar = pad_t + ph + 1
            seg_w = max(2.0, pw / max(1, len(coords) - 1))
            for cx, _, st in coords:
                if st == "Charging":
                    cr.set_source_rgba(0.20, 0.83, 0.60, 0.9)
                elif st == "Discharging":
                    cr.set_source_rgba(0.98, 0.75, 0.14, 0.9)
                else:
                    cr.set_source_rgba(0.38, 0.65, 0.98, 0.55)
                cr.rectangle(cx - seg_w / 2, y_bar, seg_w + 0.5, 3)
                cr.fill()

    def _draw_bar_chart(self, cr, w, h, bars, unit="", fmt="{:.1f}", overlay=False):
        pad_l, pad_r, pad_t, pad_b = 44, 14, 20, 26
        pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
        if pw < 40 or ph < 30 or not bars:
            return

        max_v = max(0.5, max(b["val"] for b in bars)) * 1.15
        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10)

        for i in range(4):
            frac = i / 3
            yv = max_v * frac
            yy = pad_t + ph - frac * ph
            cr.set_line_width(1)
            cr.set_source_rgba(0.22, 0.26, 0.34, 0.7)
            cr.move_to(pad_l, yy)
            cr.line_to(w - pad_r, yy)
            cr.stroke()
            lbl = fmt.format(yv) + unit
            ext = cr.text_extents(lbl)
            cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
            cr.move_to(pad_l - ext.width - 6, yy + 3.5)
            cr.show_text(lbl)

        n = len(bars)
        slot = pw / n
        bw = min(44, slot * 0.60)
        for idx, b in enumerate(bars):
            bx = pad_l + idx * slot + (slot - bw) / 2
            bh = (b["val"] / max_v) * ph
            if bh > 1:
                rounded_rect(cr, bx, pad_t + ph - bh, bw, bh, 5)
                cr.set_source_rgba(*hex_rgb(b["color"]), 0.42 if overlay else 0.9)
                cr.fill()
            if overlay and b.get("sub_val", 0) > 0:
                sbh = (b["sub_val"] / max_v) * ph
                rounded_rect(cr, bx, pad_t + ph - sbh, bw, sbh, 5)
                cr.set_source_rgba(*hex_rgb("#3b82f6"), 0.95)
                cr.fill()

            # Значение сверху
            if b["val"] > 0:
                vtxt = fmt.format(b["val"])
                ext = cr.text_extents(vtxt)
                cr.set_source_rgb(0.88, 0.91, 0.95)
                cr.move_to(bx + (bw - ext.width) / 2, pad_t + ph - bh - 5)
                cr.show_text(vtxt)

            # День недели снизу
            dlbl = b["label"]
            ext2 = cr.text_extents(dlbl)
            cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
            cr.move_to(bx + (bw - ext2.width) / 2, h - 7)
            cr.show_text(dlbl)

    def on_draw_top(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        if not self.data:
            return
        if self.chart_mode == "day":
            pts = [(r[0], float(r[1]), r[2]) for r in self.data["day_rows"] if r[1] is not None]
            self._draw_line_chart(cr, w, h, pts, 0.0, 100.0, "#60a5fa", unit="%", fill_status=True)
        else:
            bars = [
                {
                    "label": s["label"],
                    "val": s["screen_on_h"],
                    "sub_val": s["screen_bat_h"],
                    "color": "#64748b",
                }
                for s in self.data["week_stats"]
            ]
            self._draw_bar_chart(cr, w, h, bars, unit=" ч", fmt="{:.1f}", overlay=True)

    def on_draw_bottom(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        if not self.data:
            return
        if self.chart_mode == "day":
            pts = [(r[0], float(r[3]), r[2]) for r in self.data["day_rows"] if r[3] is not None]
            if len(pts) < 2:
                draw_empty_msg(cr, w, h, "Накапливаются данные о мощности...")
                return
            mx = max(5.0, max(p[1] for p in pts) * 1.15)
            self._draw_line_chart(cr, w, h, pts, 0.0, mx, "#fbbf24", unit=" Вт", fmt="{:.0f}")
        else:
            bars = [
                {"label": s["label"], "val": s["discharge_wh"], "color": "#34d399"}
                for s in self.data["week_stats"]
            ]
            self._draw_bar_chart(cr, w, h, bars, unit="", fmt="{:.0f}")

    def on_draw_health_trend(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        if not self.data or len(self.data["health_hist"]) < 2:
            draw_empty_msg(cr, w, h, "Тренд ёмкости появится после 2+ дней сбора")
            return
        hist = self.data["health_hist"]
        vals = [x["energy_full"] for x in hist]
        design = hist[-1]["energy_design"] or max(vals)
        pad_l, pad_r, pad_t, pad_b = 48, 14, 14, 26
        pw, ph = w - pad_l - pad_r, h - pad_t - pad_b
        y_min = max(0.0, min(vals) * 0.92)
        y_max = max(design, max(vals)) * 1.05
        span_y = max(0.1, y_max - y_min)

        cr.select_font_face("Sans", cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        cr.set_font_size(10)
        for i in range(4):
            frac = i / 3
            yv = y_min + span_y * frac
            yy = pad_t + ph - frac * ph
            cr.set_line_width(1)
            cr.set_source_rgba(0.22, 0.26, 0.34, 0.7)
            cr.move_to(pad_l, yy)
            cr.line_to(w - pad_r, yy)
            cr.stroke()
            lbl = f"{yv:.1f}"
            ext = cr.text_extents(lbl)
            cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
            cr.move_to(pad_l - ext.width - 6, yy + 3.5)
            cr.show_text(lbl)

        # Пунктирная заводская линия
        y_des = pad_t + ph - ((design - y_min) / span_y) * ph
        cr.set_dash([5, 4])
        cr.set_source_rgba(0.98, 0.75, 0.14, 0.65)
        cr.move_to(pad_l, y_des)
        cr.line_to(w - pad_r, y_des)
        cr.stroke()
        cr.set_dash([])

        n = len(hist)
        coords = []
        for idx, x in enumerate(hist):
            cx = pad_l + (idx / max(1, n - 1)) * pw
            cy = pad_t + ph - ((x["energy_full"] - y_min) / span_y) * ph
            coords.append((cx, cy))

        cr.set_line_width(2.2)
        cr.set_source_rgb(*hex_rgb("#34d399"))
        cr.move_to(coords[0][0], coords[0][1])
        for cx, cy in coords[1:]:
            cr.line_to(cx, cy)
        cr.stroke()

        for cx, cy in coords:
            cr.arc(cx, cy, 3, 0, 2 * math.pi)
            cr.fill()

        first_d = hist[0]["day"][5:]
        last_d = hist[-1]["day"][5:]
        cr.set_source_rgba(0.58, 0.64, 0.72, 1.0)
        cr.move_to(pad_l, h - 7)
        cr.show_text(first_d)
        ext = cr.text_extents(last_d)
        cr.move_to(w - pad_r - ext.width, h - 7)
        cr.show_text(last_d)


def main():
    signal.signal(signal.SIGINT, signal.SIG_DFL)
    lock_path = Path.home() / ".cache" / "battwatch.lock"
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    lock_fp = open(lock_path, "w")
    try:
        fcntl.flock(lock_fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("BattWatch уже запущен в трее.")
        return

    BattWatchApp()
    Gtk.main()


if __name__ == "__main__":
    main()
