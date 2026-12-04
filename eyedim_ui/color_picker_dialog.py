"""Color picker dialog (phase 4)."""

from __future__ import annotations

import ctypes
import time

from PIL import ImageTk

from eyedim_ui.colors import rgb_to_hex
from eyedim_ui.color_picker import (
    apply_hsv_from_hex,
    eyedropper_action,
    initial_color_state,
    picker_layout,
    picker_position,
    state_hex,
    update_from_lum,
    update_from_spectrum,
    update_lum_wheel,
)


class ColorPickerDialog:
    def __init__(self, *, tk, root, translate, lang, scale, colors,
                 accent, history, max_history, default_accent,
                 set_dim_suppressed, set_accent_color,
                 build_spectrum, build_lum, feather_photo,
                 draw_round_rect, draw_vector,
                 sample_cursor_rgb, user32, dwmapi, dwm_corner,
                 apply_dark_titlebar, work_area, popup,
                 resource_path, normalize_hex, extract_hex):
        self._tk = tk
        self._root = root
        self._t = translate
        self._lang = lang
        self._scale = scale
        self._colors = colors
        self._accent = accent
        self._history = history
        self._max_history = max_history
        self._default_accent = default_accent
        self._set_dim_suppressed = set_dim_suppressed
        self._set_accent_color = set_accent_color
        self._build_spectrum = build_spectrum
        self._build_lum = build_lum
        self._feather_photo = feather_photo
        self._draw_round_rect = draw_round_rect
        self._draw_vector = draw_vector
        self._sample_cursor_rgb = sample_cursor_rgb
        self._user32 = user32
        self._dwmapi = dwmapi
        self._dwm_corner = dwm_corner
        self._apply_dark_titlebar = apply_dark_titlebar
        self._work_area = work_area
        self._popup = popup
        self._resource_path = resource_path
        self._normalize_hex = normalize_hex
        self._extract_hex = extract_hex
        self._rgb_to_hex = rgb_to_hex
        self.window = None
        self.picking = False
        self.opened_at = 0.0

    def _color(self, name):
        return self._colors[name]()

    @property
    def PANEL_BG(self):
        return self._color("panel")

    @property
    def BORDER_COLOR(self):
        return self._color("border")

    @property
    def TEXT_COLOR(self):
        return self._color("text")

    @property
    def MUTED_COLOR(self):
        return self._color("muted")

    @property
    def FIELD_BG(self):
        return self._color("field_bg")

    @property
    def FIELD_FG(self):
        return self._color("field_fg")

    @property
    def BTN_BG(self):
        return self._color("btn")

    @property
    def BTN_BG_HOVER(self):
        return self._color("btn_hover")

    @property
    def ACCENT_SOFT(self):
        return self._color("accent_soft")

    @property
    def ACCENT_SOFT_HOVER(self):
        return self._color("accent_soft_hover")

    def is_open(self):
        return self.window is not None

    def open(self):
        if self.window is not None:
            try:
                self.window.focus_force()
                return
            except Exception:
                self.window = None
        self.show()

    def close(self):
        self.picking = False
        self._set_dim_suppressed(False)
        win = self.window
        self.window = None
        if win:
            try:
                win.attributes("-alpha", 1.0)
            except Exception:
                pass
            try:
                win.destroy()
            except Exception:
                pass

    def show(self):
        if self.window is not None:
            try:
                self.window.focus_force()
                return
            except Exception:
                self.window = None

        self.picking = True
        prev_accent = self._accent()
        state = initial_color_state(self._accent())
        scale = self._scale()
        layout = picker_layout(scale)
        spec_w = layout["spec_w"]
        spec_h = layout["spec_h"]
        lum_w = layout["lum_w"]
        swatch_sz = layout["swatch_sz"]
        ctrl_h = layout["ctrl_h"]

        self._root.update_idletasks()
        win = self._tk.Toplevel(self._root)
        self.window = win
        win.withdraw()
        win.title(self._t("color_dialog_title"))
        try:
            win.iconbitmap(self._resource_path("icon.ico"))
        except Exception:
            pass
        win.minsize(int(310 * scale), 1)
        win.attributes("-topmost", True)
        win.resizable(False, False)
        win.configure(bg=self.PANEL_BG)

        win.update_idletasks()
        try:
            hwnd = self._user32.GetParent(win.winfo_id())
            if not hwnd:
                hwnd = win.winfo_id()
            self._dwmapi.DwmSetWindowAttribute(
                hwnd, self._dwm_corner,
                ctypes.byref(ctypes.c_int(2)), ctypes.sizeof(ctypes.c_int))
            self._apply_dark_titlebar(hwnd)
        except Exception:
            pass

        outer = self._tk.Frame(win, padx=int(12 * scale), pady=int(12 * scale), bg=self.PANEL_BG)
        outer.pack(fill=self._tk.BOTH, expand=True)

        top_row = self._tk.Frame(outer, bg=self.PANEL_BG)
        top_row.pack(anchor="w")

        spec_canvas = self._tk.Canvas(top_row, width=spec_w, height=spec_h,
                               highlightthickness=1, highlightbackground=self.BORDER_COLOR,
                               bg=self.PANEL_BG, cursor="crosshair")
        spec_canvas.pack(side=self._tk.LEFT)

        lum_canvas = self._tk.Canvas(top_row, width=lum_w, height=spec_h,
                              highlightthickness=1, highlightbackground=self.BORDER_COLOR,
                              bg=self.PANEL_BG, cursor="hand2")
        lum_canvas.pack(side=self._tk.LEFT, padx=(int(8 * scale), 0))

        imgs = {"spec": None, "spec_key": None, "lum": None, "lum_key": None}

        def current_hex():
            return state_hex(state)

        def render_spectrum():
            lum_q = int(round(state["lum"] * 100))
            k = (spec_w, spec_h, lum_q)
            if imgs["spec_key"] != k or imgs["spec"] is None:
                pil_s = self._build_spectrum(spec_w, spec_h, state["lum"])
                imgs["spec"] = ImageTk.PhotoImage(pil_s, master=spec_canvas)
                imgs["spec_key"] = k
            spec_canvas.delete("all")
            spec_canvas.create_image(0, 0, image=imgs["spec"], anchor="nw")

            cx = (state["hue"] % 360.0) / 359.0 * (spec_w - 1)
            t_y = ((1.0 - state["sat"]) / 0.92) ** (1.0 / 1.25)
            cy = max(0.0, min(float(spec_h - 1), t_y * (spec_h - 1)))
            spec_canvas.create_line(cx - 7, cy, cx - 2, cy, fill="#ffffff", width=2)
            spec_canvas.create_line(cx + 2, cy, cx + 7, cy, fill="#ffffff", width=2)
            spec_canvas.create_line(cx, cy - 7, cx, cy - 2, fill="#ffffff", width=2)
            spec_canvas.create_line(cx, cy + 2, cx, cy + 7, fill="#ffffff", width=2)
            spec_canvas.create_line(cx - 6, cy, cx - 2, cy, fill="#111111", width=1)
            spec_canvas.create_line(cx + 2, cy, cx + 6, cy, fill="#111111", width=1)
            spec_canvas.create_line(cx, cy - 6, cx, cy - 2, fill="#111111", width=1)
            spec_canvas.create_line(cx, cy + 2, cx, cy + 6, fill="#111111", width=1)

        def render_lum():
            lk = (lum_w, spec_h, int(round(state["hue"])) % 360, int(round(state["sat"] * 100)))
            if imgs["lum_key"] != lk or imgs["lum"] is None:
                pil_l = self._build_lum(lum_w, spec_h, state["hue"], state["sat"])
                imgs["lum"] = ImageTk.PhotoImage(pil_l, master=lum_canvas)
                imgs["lum_key"] = lk
            lum_canvas.delete("all")
            lum_canvas.create_image(0, 0, image=imgs["lum"], anchor="nw")
            ly = (1.0 - state["lum"]) / 0.88 * (spec_h - 1)
            ly = max(1.0, min(float(spec_h - 2), ly))
            lum_canvas.create_rectangle(0, ly - 2, lum_w - 1, ly + 2,
                                        outline="#18181b", fill="#ffffff", width=1)

        def apply_hsv_from_hex_local(norm_hex):
            apply_hsv_from_hex(state, norm_hex)
            render_lum()
            render_spectrum()

        def on_spec_event(event):
            update_from_spectrum(state, event.x, event.y, spec_w, spec_h)
            render_spectrum()
            render_lum()
            update_live_preview(current_hex())

        def on_lum_event(event):
            update_from_lum(state, event.y, spec_h)
            render_lum()
            render_spectrum()
            update_live_preview(current_hex())

        def on_lum_wheel(event):
            update_lum_wheel(
                state, getattr(event, "delta", 0), getattr(event, "num", 0))
            render_lum()
            render_spectrum()
            update_live_preview(current_hex())

        spec_canvas.bind("<Button-1>", on_spec_event)
        spec_canvas.bind("<B1-Motion>", on_spec_event)
        lum_canvas.bind("<Button-1>", on_lum_event)
        lum_canvas.bind("<B1-Motion>", on_lum_event)
        lum_canvas.bind("<MouseWheel>", on_lum_wheel)
        lum_canvas.bind("<Button-4>", on_lum_wheel)
        lum_canvas.bind("<Button-5>", on_lum_wheel)

        bottom_section = self._tk.Frame(outer, bg=self.PANEL_BG)
        bottom_section.pack(fill=self._tk.X, pady=(int(10 * scale), 0))

        swatch_canvas = self._tk.Canvas(bottom_section, width=swatch_sz, height=swatch_sz,
                                  bg=self.PANEL_BG, highlightthickness=0)
        swatch_canvas.pack(side=self._tk.LEFT, anchor="s")

        right_col = self._tk.Frame(bottom_section, bg=self.PANEL_BG)
        right_col.pack(side=self._tk.LEFT, fill=self._tk.BOTH, expand=True, padx=(int(10 * scale), 0))

        self._tk.Label(right_col, text=self._t("color_recent"), font=("Segoe UI", 8),
                 fg=self.MUTED_COLOR, bg=self.PANEL_BG).pack(anchor="w", pady=(0, int(4 * scale)))

        history_frame = self._tk.Frame(right_col, bg=self.PANEL_BG)
        history_frame.pack(anchor="w")

        def select_history_color(col):
            norm = self._normalize_hex(col, self._default_accent)
            apply_hsv_from_hex_local(norm)
            update_live_preview(norm)

        for col in self._history()[:self._max_history]:
            sw = self._tk.Canvas(history_frame, width=int(21 * scale), height=int(21 * scale),
                           bg=self.PANEL_BG, highlightthickness=0, cursor="hand2")
            sw.pack(side=self._tk.LEFT, padx=(0, int(4 * scale)))
            sw.create_rectangle(0, 0, int(20 * scale), int(20 * scale), fill=col,
                                outline=self.TEXT_COLOR if col == state["hex"] else self.BORDER_COLOR, width=1)
            sw.bind("<Button-1>", lambda e, c=col: select_history_color(c))

        controls_row = self._tk.Frame(right_col, bg=self.PANEL_BG)
        controls_row.pack(fill=self._tk.X, pady=(int(8 * scale), 0))

        hex_var = self._tk.StringVar(value=state["hex"].upper())
        _updating_hex_entry = False

        def _set_entry_text(txt):
            nonlocal _updating_hex_entry
            _updating_hex_entry = True
            try:
                hex_var.set(txt)
            finally:
                _updating_hex_entry = False

        def _paint_swatch(hex_col):
            swatch_canvas.delete("all")
            swatch_canvas.create_rectangle(0, 0, swatch_sz - 1, swatch_sz - 1,
                                           fill=hex_col, outline=self.BORDER_COLOR, width=1)

        def sync_from_hex_string(raw_text, apply_preview=True):
            extracted = self._extract_hex(raw_text)
            if not extracted:
                return False
            apply_hsv_from_hex_local(extracted)
            if apply_preview:
                update_live_preview(extracted, sync_entry=False)
            else:
                state["hex"] = extracted
                _paint_swatch(extracted)
            return True

        def on_hex_var_change(*args):
            if _updating_hex_entry:
                return
            extracted = self._extract_hex(hex_var.get())
            if extracted:
                sync_from_hex_string(extracted, apply_preview=True)

        hex_var.trace_add("write", on_hex_var_change)

        hex_border = self._tk.Frame(controls_row, bg=self.BORDER_COLOR, padx=1, pady=1,
                              width=int(78 * scale), height=ctrl_h)
        hex_border.pack(side=self._tk.LEFT)
        hex_border.pack_propagate(False)

        hex_entry = self._tk.Entry(
            hex_border,
            textvariable=hex_var,
            font=("Segoe UI", 8),
            fg=self.FIELD_FG,
            bg=self.FIELD_BG,
            readonlybackground=self.FIELD_BG,
            relief="flat",
            bd=0,
            justify="center",
            insertbackground=self.TEXT_COLOR,
            highlightthickness=0,
            exportselection=True,
        )
        hex_entry.pack(fill=self._tk.BOTH, expand=True)

        def do_hex_copy(event=None):
            try:
                if hex_entry.selection_present():
                    txt = hex_entry.selection_get()
                else:
                    txt = hex_var.get().strip() or state["hex"].upper()
                win.clipboard_clear()
                win.clipboard_append(txt)
                win.update()
            except Exception:
                pass
            return "break"

        def do_hex_cut(event=None):
            do_hex_copy()
            try:
                if hex_entry.selection_present():
                    hex_entry.delete(self._tk.SEL_FIRST, self._tk.SEL_LAST)
                else:
                    _set_entry_text("")
            except Exception:
                pass
            return "break"

        def do_hex_paste(event=None):
            hex_entry.focus_set()
            try:
                clip = win.clipboard_get()
            except Exception:
                return "break"
            extracted = self._extract_hex(clip)
            if extracted:
                _set_entry_text(extracted.upper())
                hex_entry.icursor(self._tk.END)
                sync_from_hex_string(extracted, apply_preview=True)
            return "break"

        def do_hex_select_all(event=None):
            hex_entry.focus_set()
            hex_entry.select_range(0, self._tk.END)
            hex_entry.icursor(self._tk.END)
            return "break"

        def on_hex_ctrl_key(event):
            kc = getattr(event, "keycode", 0)
            if kc == 67:
                return do_hex_copy(event)
            elif kc == 86:
                return do_hex_paste(event)
            elif kc == 88:
                return do_hex_cut(event)
            elif kc == 65:
                return do_hex_select_all(event)
            return None

        def on_hex_click(event=None):
            hex_entry.focus_set()

        def on_hex_enter(event=None):
            extracted = self._extract_hex(hex_var.get())
            if extracted:
                _set_entry_text(extracted.upper())
                if sync_from_hex_string(extracted, apply_preview=True):
                    apply_and_close()
            return "break"

        def on_hex_focus_out(event=None):
            extracted = self._extract_hex(hex_var.get())
            if extracted:
                _set_entry_text(extracted.upper())
                sync_from_hex_string(extracted, apply_preview=True)
            else:
                _set_entry_text(state["hex"].upper())

        hex_menu = self._tk.Menu(hex_entry, tearoff=0)
        hex_menu.add_command(label="Копировать" if self._lang() == "ru" else "Copy", command=do_hex_copy)
        hex_menu.add_command(label="Вставить" if self._lang() == "ru" else "Paste", command=do_hex_paste)
        hex_menu.add_command(label="Выделить всё" if self._lang() == "ru" else "Select All", command=do_hex_select_all)

        def show_hex_menu(event):
            hex_entry.focus_set()
            try:
                hex_menu.tk_popup(event.x_root, event.y_root)
            finally:
                hex_menu.grab_release()

        hex_entry.bind("<Button-1>", on_hex_click)
        hex_entry.bind("<Button-3>", show_hex_menu)
        hex_entry.bind("<Control-KeyPress>", on_hex_ctrl_key)
        hex_entry.bind("<Shift-Insert>", do_hex_paste)
        hex_entry.bind("<Control-Insert>", do_hex_copy)
        hex_entry.bind("<Return>", on_hex_enter)
        hex_entry.bind("<FocusOut>", on_hex_focus_out)

        eye_canvas = self._tk.Canvas(controls_row, width=ctrl_h, height=ctrl_h, bg=self.PANEL_BG,
                               highlightthickness=0, cursor="hand2")
        eye_canvas.pack(side=self._tk.LEFT, padx=(int(6 * scale), 0))

        def draw_eye_btn(hover=False):
            eye_canvas.delete("all")
            if state["sampling"]:
                col = self.ACCENT_SOFT_HOVER if hover else self.ACCENT_SOFT
            else:
                col = self.BTN_BG_HOVER if hover else self.BTN_BG
            self._draw_round_rect(eye_canvas, ctrl_h, ctrl_h, col, radius=6)
            photo = self._feather_photo(int(round(ctrl_h * 0.52)), self.TEXT_COLOR)
            if photo is not None:
                eye_canvas.create_image(ctrl_h // 2, ctrl_h // 2,
                                        image=photo, anchor="center")
            else:
                self._draw_vector(eye_canvas, ctrl_h // 2, ctrl_h // 2,
                                       color=self.TEXT_COLOR)

        def update_live_preview(hex_col, sync_entry=True):
            state["hex"] = hex_col
            self._set_accent_color(hex_col, record_history=False, persist=False)
            _paint_swatch(hex_col)
            if sync_entry:
                _set_entry_text(hex_col.upper())
            draw_eye_btn()

        def stop_eyedropper(restore_on_cancel=False):
            if state["sample_job"] is not None:
                try:
                    self._root.after_cancel(state["sample_job"])
                except Exception:
                    pass
                state["sample_job"] = None
            if state["sampling"]:
                state["sampling"] = False
                state["wait_release"] = False
                self._set_dim_suppressed(False)
                try:
                    win.attributes("-alpha", 1.0)
                except Exception:
                    pass
                if self._popup() is not None:
                    try:
                        self._popup().attributes("-alpha", 1.0)
                    except Exception:
                        pass
                if restore_on_cancel:
                    apply_hsv_from_hex_local(state["sample_prev_hex"])
                    update_live_preview(state["sample_prev_hex"])
                draw_eye_btn(False)

        def _poll_eyedropper():
            if not state["sampling"] or self.window is not win:
                return
            l_state = self._user32.GetAsyncKeyState(0x01)
            r_state = self._user32.GetAsyncKeyState(0x02)
            esc_state = self._user32.GetAsyncKeyState(0x1B)
            l_down = bool(l_state & 0x8000)
            l_pressed = bool(l_state & 0x8001)
            r_pressed = bool(r_state & 0x8001)
            esc_pressed = bool(esc_state & 0x8001)

            action = eyedropper_action(
                l_down, l_pressed, r_pressed, esc_pressed,
                state["wait_release"])
            if action == "release_done":
                state["wait_release"] = False
            elif action == "cancel":
                stop_eyedropper(restore_on_cancel=True)
                return
            elif action in ("sample", "sample_finish"):
                rgb = self._sample_cursor_rgb()
                if rgb is not None:
                    sampled_hex = self._rgb_to_hex(*rgb)
                    if sampled_hex != state["hex"]:
                        apply_hsv_from_hex_local(sampled_hex)
                        update_live_preview(sampled_hex)
                if action == "sample_finish":
                    stop_eyedropper(restore_on_cancel=False)
                    try:
                        win.focus_force()
                    except Exception:
                        pass
                    return

            state["sample_job"] = self._root.after(16, _poll_eyedropper)

        def start_eyedropper(e=None):
            if state["sampling"]:
                stop_eyedropper(restore_on_cancel=True)
                return
            self._user32.GetAsyncKeyState(0x01)
            self._user32.GetAsyncKeyState(0x02)
            self._user32.GetAsyncKeyState(0x1B)
            state["sample_prev_hex"] = state["hex"]
            state["sampling"] = True
            state["wait_release"] = True
            self._set_dim_suppressed(True)
            draw_eye_btn(True)
            try:
                win.attributes("-alpha", 0.92)
            except Exception:
                pass
            if self._popup() is not None:
                try:
                    self._popup().attributes("-alpha", 0.85)
                except Exception:
                    pass
            state["sample_job"] = self._root.after(16, _poll_eyedropper)

        eye_canvas.bind("<Enter>", lambda e: draw_eye_btn(True))
        eye_canvas.bind("<Leave>", lambda e: draw_eye_btn(False))
        eye_canvas.bind("<Button-1>", start_eyedropper)

        def dismiss_without_apply(e=None):
            stop_eyedropper(restore_on_cancel=False)
            self._set_accent_color(prev_accent, record_history=False, persist=False)
            self.close()
            if self._popup() is not None:
                try:
                    self._popup().focus_force()
                except Exception:
                    pass

        def apply_and_close(e=None):
            stop_eyedropper(restore_on_cancel=False)
            self._set_accent_color(state["hex"], record_history=True, persist=True)
            self.close()
            if self._popup() is not None:
                try:
                    self._popup().focus_force()
                except Exception:
                    pass

        apply_w = int(88 * scale)
        apply_canvas = self._tk.Canvas(controls_row, width=apply_w, height=ctrl_h, bg=self.PANEL_BG,
                                 highlightthickness=0, cursor="hand2")
        apply_canvas.pack(side=self._tk.RIGHT, padx=(int(6 * scale), 0))

        def draw_apply_btn(hover=False):
            apply_canvas.delete("all")
            col = self.BTN_BG_HOVER if hover else self.BTN_BG
            self._draw_round_rect(apply_canvas, apply_w, ctrl_h, col, radius=6)
            apply_canvas.create_text(apply_w / 2, ctrl_h / 2, text=self._t("color_apply"),
                                     fill=self.TEXT_COLOR, font=("Segoe UI", 9), anchor="center")

        apply_canvas.bind("<Enter>", lambda e: draw_apply_btn(True))
        apply_canvas.bind("<Leave>", lambda e: draw_apply_btn(False))
        apply_canvas.bind("<Button-1>", apply_and_close)
        draw_apply_btn(False)

        render_lum()
        render_spectrum()
        update_live_preview(state["hex"])

        win.update_idletasks()
        pw = max(int(310 * scale), win.winfo_reqwidth())
        ph = win.winfo_reqheight()
        wl, wt, wr, wb = self._work_area()
        popup_rect = None
        if self._popup() is not None:
            popup_rect = (
                self._popup().winfo_x(), self._popup().winfo_y(),
                self._popup().winfo_width(), self._popup().winfo_height())
        x_pos, y_pos = picker_position(
            pw, ph, popup_rect, (wl, wt, wr, wb))
        win.geometry(f"{pw}x{ph}+{x_pos}+{y_pos}")

        win.protocol("WM_DELETE_WINDOW", dismiss_without_apply)
        win.bind("<Escape>", dismiss_without_apply)
        win.bind("<Return>", lambda e: None if e.widget is hex_entry else apply_and_close(e))

        win.deiconify()
        win.focus_force()
        self.opened_at = time.monotonic()
