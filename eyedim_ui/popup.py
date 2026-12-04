"""Popup window construction (phase 4)."""

from __future__ import annotations


def show_popup_ui(app):
    if app.popup_window is not None:
        app.close_popup()
        return
    app._destroy_orphan_popups()
    if app.time.monotonic() - app._last_popup_close_at < 0.3:
        return

    app.close_about()

    sel = app.state.selection()
    scale = app._ui_scale()
    pw = int(round(app.POPUP_W * scale))
    ph = int(round(app.popup_height() * scale))

    win = app.tk.Toplevel(app.root_window)
    app.popup_window = win
    win._is_eyedim_popup = True
    win.title(app.t("window_title"))
    win.geometry(f"{pw}x{ph}")
    win.attributes("-topmost", True)
    win.resizable(False, False)
    win.overrideredirect(True)

    win.update_idletasks()
    try:
        hwnd = app._user32.GetParent(win.winfo_id())
        if not hwnd:
            hwnd = win.winfo_id()
        app._dwmapi.DwmSetWindowAttribute(
            hwnd, app.DWMWA_WINDOW_CORNER_PREFERENCE,
            app.ctypes.byref(app.ctypes.c_int(2)), app.ctypes.sizeof(app.ctypes.c_int))
    except Exception:
        pass

    x_pos, y_pos = app._popup_screen_position(pw, ph)
    win.geometry(f"+{x_pos}+{y_pos}")

    frame = app.tk.Frame(win, padx=int(16 * scale), pady=int(14 * scale), bg=app.PANEL_BG)
    win.config(bg=app.PANEL_BG)
    frame.pack(fill=app.tk.BOTH, expand=True)
    frame.columnconfigure(1, weight=1)

    head = app.tk.Frame(frame, bg=app.PANEL_BG)
    head.grid(row=0, column=0, columnspan=4, sticky="ew", pady=(0, int(4 * scale)))

    app.mini_map_canvas_ref = app.tk.Canvas(head, width=int(app.MINI_W * scale),
                                    height=int(app.MINI_H * scale), bg=app.PANEL_BG,
                                    highlightthickness=0, cursor="hand2")
    app.mini_map_canvas_ref.pack(side="left")
    app.mini_map_canvas_ref.bind("<Button-1>", app._on_map_click)
    app.mini_map_canvas_ref.bind("<Motion>", app._on_map_motion)
    app.mini_map_canvas_ref.bind("<Leave>", app._on_map_leave)

    text_box = app.tk.Frame(head, bg=app.PANEL_BG)
    text_box.pack(side="left", padx=(int(9 * scale), 0), fill="y")
    app.target_name_ref = app.tk.Label(text_box, text=app._target_name(),
                               font=("Segoe UI", 9, "bold"), fg=app.TEXT_COLOR,
                               bg=app.PANEL_BG, anchor="w", justify="left")
    app.target_name_ref.pack(anchor="w")
    app.target_sub_ref = app.tk.Label(text_box, text=app._target_subtitle(),
                              font=("Segoe UI", 7), fg=app.MUTED_COLOR,
                              bg=app.PANEL_BG, anchor="w", justify="left")
    app.target_sub_ref.pack(anchor="w")

    app.all_link_ref = app.tk.Canvas(head, width=int(44 * scale), height=int(30 * scale),
                             bg=app.PANEL_BG, highlightthickness=0, cursor="hand2")
    app.all_link_ref.pack(side="right")
    app.all_link_ref.bind("<Button-1>", lambda e: app._set_target("all"))
    app.all_link_ref.bind("<Enter>", app._on_link_enter)
    app.all_link_ref.bind("<Leave>", app._on_link_leave)

    app._popup_refresh_ref = app._refresh_target_ui
    app._popup_icons_ref = app._redraw_header_icons
    win.bind("<Key>", app._popup_key)

    canvas_sun = app.tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                           bg=app.PANEL_BG, highlightthickness=0)
    canvas_sun.grid(row=1, column=0, sticky="w", padx=(0, int(4 * scale)))
    app.draw_vector_sun(canvas_sun, int(13 * scale), int(11 * scale))
    app._attach_tooltip(canvas_sun, app.t("tooltip_brightness"))

    app.brightness_slider_ref = app._make_slider(frame, from_=0, to=100,
                                       command=app.set_brightness, initial=sel.brightness)
    app.brightness_slider_ref.grid(row=1, column=1, columnspan=2, sticky="ew",
                               padx=(0, int(6 * scale)))

    app.brightness_label_ref = app.tk.Label(frame, text=f"{sel.brightness}",
                                    font=("Segoe UI", 10), fg=app.TEXT_COLOR,
                                    bg=app.PANEL_BG, width=4, anchor="e")
    app.brightness_label_ref.grid(row=1, column=3, sticky="e")

    canvas_moon = app.tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                            bg=app.PANEL_BG, highlightthickness=0)
    canvas_moon.grid(row=2, column=0, sticky="w", padx=(0, int(4 * scale)),
                     pady=(int(2 * scale), 0))
    app.draw_vector_moon(canvas_moon, int(13 * scale), int(11 * scale), bg=app.PANEL_BG)
    app._attach_tooltip(canvas_moon, app.t("tooltip_night_light"))

    app.night_slider_ref = app._make_slider(frame, from_=0, to=100,
                                  command=app.set_night_light, initial=sel.night_light)
    app.night_slider_ref.grid(row=2, column=1, columnspan=2, sticky="ew",
                          padx=(0, int(6 * scale)), pady=(int(2 * scale), 0))

    app.night_label_ref = app.tk.Label(frame, text=f"{sel.night_light}",
                               font=("Segoe UI", 10), fg=app.TEXT_COLOR,
                               bg=app.PANEL_BG, width=4, anchor="e")
    app.night_label_ref.grid(row=2, column=3, sticky="e", pady=(int(2 * scale), 0))

    canvas_dim = app.tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                           bg=app.PANEL_BG, highlightthickness=0)
    canvas_dim.grid(row=3, column=0, sticky="w", padx=(0, int(4 * scale)),
                    pady=(int(2 * scale), 0))
    app.draw_vector_dim(canvas_dim, int(13 * scale), int(11 * scale))
    app._attach_tooltip(canvas_dim, app.t("tooltip_dim_overlay"))

    app.dim_slider_ref = app._make_slider(frame, from_=0, to=100,
                                command=app.set_dim, initial=sel.dim)
    app.dim_slider_ref.grid(row=3, column=1, columnspan=2, sticky="ew",
                        padx=(0, int(6 * scale)), pady=(int(2 * scale), 0))

    app.dim_label_ref = app.tk.Label(frame, text=f"{sel.dim}",
                             font=("Segoe UI", 10), fg=app.TEXT_COLOR,
                             bg=app.PANEL_BG, width=4, anchor="e")
    app.dim_label_ref.grid(row=3, column=3, sticky="e", pady=(int(2 * scale), 0))

    canvas_contrast = app.tk.Canvas(frame, width=int(26 * scale), height=int(22 * scale),
                                bg=app.PANEL_BG, highlightthickness=0)
    canvas_contrast.grid(row=4, column=0, sticky="w", padx=(0, int(4 * scale)),
                         pady=(int(2 * scale), 0))
    app.draw_vector_contrast(canvas_contrast, int(13 * scale), int(11 * scale))
    app._attach_tooltip(canvas_contrast, app.t("tooltip_contrast"))

    app.contrast_slider_ref = app._make_slider(frame, from_=0, to=100,
                                     command=app.set_contrast, initial=sel.contrast)
    app.contrast_slider_ref.grid(row=4, column=1, columnspan=2, sticky="ew",
                             padx=(0, int(6 * scale)), pady=(int(2 * scale), 0))

    app.contrast_label_ref = app.tk.Label(frame, text=f"{sel.contrast}",
                                  font=("Segoe UI", 10), fg=app.TEXT_COLOR,
                                  bg=app.PANEL_BG, width=4, anchor="e")
    app.contrast_label_ref.grid(row=4, column=3, sticky="e", pady=(int(2 * scale), 0))

    btn_canvas = app.tk.Canvas(frame, height=int(30 * scale), bg=app.PANEL_BG,
                           highlightthickness=0, cursor="hand2")
    btn_canvas.grid(row=5, column=0, columnspan=2, sticky="ew",
                    padx=(0, int(6 * scale)), pady=(int(8 * scale), 0))

    def current_bg():
        return app.BTN_BG

    def current_hover_bg():
        return app.BTN_BG_HOVER

    def draw_rounded_btn(bg_col):
        btn_canvas.delete("all")
        w = btn_canvas.winfo_width()
        h = btn_canvas.winfo_height()
        if w <= 1:
            w = int(196 * scale)
        if h <= 1:
            h = int(30 * scale)

        app.draw_round_rect(btn_canvas, w, h, bg_col)

        label = app.t("mode_default") if app.preset_active else app.t("mode_user")
        btn_canvas.create_text(w / 2, h / 2, text=label,
                               fill=app.TEXT_COLOR, font=("Segoe UI", 9),
                               anchor="center")

    btn_canvas.bind("<Configure>", lambda e: draw_rounded_btn(current_bg()))
    btn_canvas.bind("<Enter>", lambda e: draw_rounded_btn(current_hover_bg()))
    btn_canvas.bind("<Leave>", lambda e: draw_rounded_btn(current_bg()))

    def on_btn_click(e):
        app.toggle_preset()
        draw_rounded_btn(current_bg())

    btn_canvas.bind("<Button-1>", on_btn_click)
    app.mode_btn_redraw_ref = lambda: draw_rounded_btn(current_bg())

    pal_canvas = app.tk.Canvas(frame, width=int(30 * scale), height=int(30 * scale),
                           bg=app.PANEL_BG, highlightthickness=0, cursor="hand2")
    pal_canvas.grid(row=5, column=2, sticky="e", padx=(0, int(6 * scale)),
                    pady=(int(8 * scale), 0))

    def draw_palette_btn(hover=False):
        pal_canvas.delete("all")
        col = app.BTN_BG_HOVER if hover else app.BTN_BG
        app.draw_round_rect(pal_canvas, int(30 * scale), int(30 * scale), col)
        app.draw_vector_palette(pal_canvas, int(15 * scale), int(15 * scale),
                            dot_color=app.accent_color)

    def on_pick_color(e=None):
        if app.popup_window is not win:
            return
        app.open_color_picker()

    pal_canvas.bind("<Enter>", lambda e: draw_palette_btn(True))
    pal_canvas.bind("<Leave>", lambda e: draw_palette_btn(False))
    pal_canvas.bind("<Button-1>", on_pick_color)
    app.palette_btn_redraw_ref = lambda: draw_palette_btn(False)

    tog_canvas = app.tk.Canvas(frame, width=int(30 * scale), height=int(30 * scale),
                           bg=app.PANEL_BG, highlightthickness=0, cursor="hand2")
    tog_canvas.grid(row=5, column=3, sticky="e", pady=(int(8 * scale), 0))
    contrast_row_widgets = (canvas_contrast, app.contrast_slider_ref, app.contrast_label_ref)

    def draw_toggle(hover=False):
        tog_canvas.delete("all")
        if app.state.show_contrast:
            col = app.ACCENT_SOFT_HOVER if hover else app.ACCENT_SOFT
        else:
            col = app.BTN_BG_HOVER if hover else app.BTN_BG
        app.draw_round_rect(tog_canvas, int(30 * scale), int(30 * scale), col)
        app.draw_vector_contrast(tog_canvas, int(15 * scale), int(15 * scale))

    def apply_contrast_visibility():
        for wdg in contrast_row_widgets:
            if app.state.show_contrast:
                wdg.grid()
            else:
                wdg.grid_remove()
        h = int(round(app.popup_height() * scale))
        x_pos, y_pos = app._popup_screen_position(pw, h)
        win.geometry(f"{pw}x{h}+{x_pos}+{y_pos}")
        draw_toggle()
        draw_palette_btn()

    def on_toggle_contrast(e=None):
        with app._monitor_lock:
            app.state.show_contrast = not app.state.show_contrast
        app.restore_gamma_for_all_monitors()
        app.update_tray_icon()
        app.schedule_save()
        apply_contrast_visibility()

    tog_canvas.bind("<Enter>", lambda e: draw_toggle(True))
    tog_canvas.bind("<Leave>", lambda e: draw_toggle(False))
    tog_canvas.bind("<Button-1>", on_toggle_contrast)
    app._attach_tooltip(tog_canvas, app.t("tooltip_contrast"))
    apply_contrast_visibility()

    app._refresh_target_ui()
    app.update_popup_labels_and_sliders()
    app._popup_opened_at = app.time.monotonic()
    win.focus_force()
    app._raise_popup_above_dim()
    app._fade_in_window(win)
    app._start_mouse_watch()




def close_popup(app):
    app._cancel_popup_autoclose()
    app._cancel_popup_watch()
    app._cancel_mouse_watch()
    app._last_popup_close_at = app.time.monotonic()
    app._hide_tooltip()
    app.close_color_picker()
    app._hide_monitor_outline()
    app._mini_hover_key = None
    app._popup_refresh_ref = None
    app._popup_icons_ref = None
    app.mini_map_canvas_ref = None
    app.target_name_ref = None
    app.target_sub_ref = None
    app.all_link_ref = None
    app.dim_slider_ref = None
    app.dim_label_ref = None
    app.mode_btn_redraw_ref = None
    app.palette_btn_redraw_ref = None
    app.brightness_slider_ref = None
    app.night_slider_ref = None
    app.contrast_slider_ref = None
    app.brightness_label_ref = None
    app.night_label_ref = None
    app.contrast_label_ref = None
    if app.popup_window:
        win = app.popup_window
        # Hide before destroying: destroying a visible topmost window while
        # another app is being activated can leave a stale/partial window.
        try:
            win.withdraw()
            win.update_idletasks()
        except Exception:
            pass
        destroyed = False
        for _attempt in range(2):
            try:
                win.destroy()
                destroyed = True
                break
            except Exception as exc:
                app._tray_debug(f"close_popup destroy failed: {exc!r}")
                try:
                    win.withdraw()
                except Exception:
                    pass
        if not destroyed:
            try:
                win.tk.call("destroy", win._w)
            except Exception:
                pass
        app.popup_window = None
    app._destroy_orphan_popups()


def _cancel_popup_autoclose(app):

    if app._popup_close_job is not None:
        try:
            app.root_window.after_cancel(app._popup_close_job)
        except Exception:
            pass
        app._popup_close_job = None

def _popup_autoclose_check(app):

    app._popup_close_job = None
    if app.popup_window is None:
        return
    if (app.color_picker_dialog is not None
            and (app.color_picker_dialog.picking
                 or app.color_picker_dialog.is_open())):
        return
    if app.time.monotonic() - app._popup_opened_at < 0.5:
        app._popup_close_job = app.root_window.after(120, app._popup_autoclose_check)
        return
    app.close_popup()

def _schedule_popup_autoclose(app):

    app._cancel_popup_autoclose()
    app._popup_close_job = app.root_window.after(160, app._popup_autoclose_check)

def _cancel_popup_watch(app):

    if app._popup_watch_job is not None:
        try:
            app.root_window.after_cancel(app._popup_watch_job)
        except Exception:
            pass
        app._popup_watch_job = None

def _popup_watch_check(app):

    app._popup_watch_job = None
    if app.popup_window is None:
        return
    if app.color_picker_dialog is not None and app.color_picker_dialog.is_open():
        app._popup_watch_job = app.root_window.after(180, app._popup_watch_check)
        return
    if app.time.monotonic() - app._popup_opened_at < 0.5:
        app._popup_watch_job = app.root_window.after(180, app._popup_watch_check)
        return
    try:
        hwnd = app._dim_root_hwnd(app.popup_window) or app.popup_window.winfo_id()
        fg = app._user32.GetForegroundWindow()
        if fg and (fg == hwnd or app._user32.GetAncestor(fg, 2) == hwnd):
            app._popup_watch_job = app.root_window.after(180, app._popup_watch_check)
            return
    except Exception:
        pass
    app.close_popup()

def _start_popup_watch(app):

    app._cancel_popup_watch()
    app._popup_watch_job = app.root_window.after(200, app._popup_watch_check)

def _cancel_mouse_watch(app):

    if app._mouse_watch_job is not None:
        try:
            app.root_window.after_cancel(app._mouse_watch_job)
        except Exception:
            pass
        app._mouse_watch_job = None

def _hwnd_inside(app, hwnd, top):
    if not hwnd or not top:
        return False
    try:
        user32 = app._user32
        rh = user32.GetAncestor(hwnd, 2) or hwnd
        rt = user32.GetAncestor(top, 2) or top
        return rh == rt
    except Exception:
        return False

def _mouse_watch_check(app):

    app._mouse_watch_job = None
    if app.popup_window is None:
        app._destroy_orphan_popups()
        return
    try:
        import ctypes.wintypes as wt
        down = bool(app._user32.GetAsyncKeyState(0x01) & 0x8000)
        if not app._mouse_watch_armed:
            if not down:
                app._mouse_watch_armed = True
            app._mouse_watch_job = app.root_window.after(70, app._mouse_watch_check)
            return
        if down and not app._mouse_was_down:
            pt = wt.POINT()
            app._user32.GetCursorPos(app.ctypes.byref(pt))
            hwnd = app._user32.WindowFromPoint(pt)
            popup_hwnd = app._dim_root_hwnd(app.popup_window) or app.popup_window.winfo_id()
            if app.color_picker_dialog is not None and app.color_picker_dialog.is_open():
                # The click that opened the Color window is still inside the
                # popup; ignore that initiating click (and short follow-ups).
                if (app.color_picker_dialog is not None
                        and app.time.monotonic()
                        - app.color_picker_dialog.opened_at < 0.35):
                    app._mouse_was_down = down
                    app._mouse_watch_job = app.root_window.after(70, app._mouse_watch_check)
                    return
                color_hwnd = (app._dim_root_hwnd(app.color_picker_dialog.window)
                              or app.color_picker_dialog.window.winfo_id())
                if app._hwnd_inside(hwnd, color_hwnd):
                    app._mouse_was_down = down
                    app._mouse_watch_job = app.root_window.after(70, app._mouse_watch_check)
                    return
                app.close_color_picker()
                if app._hwnd_inside(hwnd, popup_hwnd):
                    try:
                        app.popup_window.focus_force()
                    except Exception:
                        pass
                    app._mouse_was_down = down
                    app._mouse_watch_job = app.root_window.after(70, app._mouse_watch_check)
                    return
            if not app._hwnd_inside(hwnd, popup_hwnd):
                app.close_popup()
                return
        app._mouse_was_down = down
    except Exception:
        pass
    if app.popup_window is not None:
        app._mouse_watch_job = app.root_window.after(70, app._mouse_watch_check)

def _start_mouse_watch(app):

    app._cancel_mouse_watch()
    app._mouse_watch_armed = bool(app._user32.GetAsyncKeyState(0x01) & 0x8000)
    app._mouse_was_down = app._mouse_watch_armed
    app._mouse_watch_job = app.root_window.after(80, app._mouse_watch_check)



def draw_mini_map(app, canvas=None, width=None, height=None):
    c = canvas if canvas is not None else app.mini_map_canvas_ref
    if c is None:
        return
    try:
        cw = width or c.winfo_width()
        ch = height or c.winfo_height()
        if cw <= 1 or ch <= 1:
            s = app._ui_scale()
            cw, ch = int(app.MINI_W * s), int(app.MINI_H * s)
        c.delete("all")
        app._mini_hit_boxes = []
        for m, x0, y0, x1, y1 in app._mini_map_boxes(cw, ch):
            active = (app.state.target == "all" or app.state.target == m["key"])
            hover = (app._mini_hover_key == m["key"]) and not active
            bw = max(1, int(round(x1 - x0)))
            bh = max(1, int(round(y1 - y0)))
            photo = app._monitor_photo(m, bw, bh, active, hover)
            c.create_image(round(x0), round(y0), image=photo,
                           anchor="nw", tags=("mon", m["key"]))
            app._mini_hit_boxes.append((m, x0, y0, x1, y1))
    except Exception:
        pass


def popup_key(app, event):
    if event.keysym == "Escape":
        app.close_popup()
        return "break"
    if event.keysym.lower() == "q" and (event.state & 0x4) and (event.state & 0x1):
        app.quit_app(None, None)
        return "break"
    if event.keysym == "0":
        app._set_target("all")
        return "break"
    if event.keysym.isdigit():
        idx = int(event.keysym) - 1
        if 0 <= idx < len(app.MONITORS):
            app._set_target(app.MONITORS[idx]["key"])
            return "break"
    return None
