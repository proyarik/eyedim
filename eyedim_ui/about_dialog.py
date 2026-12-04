"""About-window geometry and dialog (phase 4)."""

from __future__ import annotations

import io
import threading
import urllib.parse
import urllib.request
import webbrowser

from PIL import Image

from eyedim_ui.about import center_geometry, fit_about_size, initial_about_position


def qr_target(donate_url: str, project_url: str) -> str:
    if donate_url.startswith("http") and "your-donation-link" not in donate_url:
        return donate_url
    return project_url


class AboutDialog:
    def __init__(self, *, tk, translate, version, project_url, donate_url,
                 colors, scale, ui_call, resource_path, decorate_window,
                 root_provider):
        self._tk = tk
        self._t = translate
        self._version = version
        self._project_url = project_url
        self._donate_url = donate_url
        self._colors = colors
        self._scale = scale
        self._ui_call = ui_call
        self._resource_path = resource_path
        self._decorate = decorate_window
        self._root = root_provider
        self.window = None
        self.qr_cache = None

    def is_open(self) -> bool:
        return self.window is not None

    def _color(self, name: str) -> str:
        value = self._colors[name]
        return value() if callable(value) else value

    def close(self) -> None:
        win = self.window
        self.window = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass

    def show(self) -> None:
        root = self._root()
        if root is None:
            return
        if self.window is not None:
            try:
                self.window.focus_force()
                return
            except Exception:
                self.window = None
        tk = self._tk
        scale = self._scale()
        panel_bg = self._color("panel")
        muted = self._color("muted")
        accent = self._color("accent")
        accent_hover = self._color("accent_hover")
        win = tk.Toplevel(root)
        self.window = win
        win.withdraw()
        win.title(f"Eyedim {self._version}")
        try:
            win.iconbitmap(self._resource_path("icon.ico"))
        except Exception:
            pass
        win.geometry(f"{int(260 * scale)}x{int(304 * scale)}")
        win.attributes("-topmost", True)
        win.resizable(False, False)

        win.update_idletasks()
        self._decorate(win)
        screen_width = win.winfo_screenwidth()
        screen_height = win.winfo_screenheight()
        win.geometry(initial_about_position(
            scale, screen_width, screen_height))

        frame = tk.Frame(win, padx=int(12 * scale), pady=int(12 * scale),
                         bg=panel_bg)
        win.config(bg=panel_bg)
        frame.pack(fill=tk.BOTH, expand=True)

        tk.Label(frame, text=f"Eyedim {self._version}",
                 font=("Segoe UI", 11, "bold"),
                 bg=panel_bg).pack(anchor="w")
        tk.Label(frame, text=self._t("about_desc"), font=("Segoe UI", 8),
                 fg=muted, bg=panel_bg, justify="left",
                 wraplength=int(230 * scale)).pack(anchor="w", pady=(2, 6))
        tk.Label(frame, text=self._t("about_author"), font=("Segoe UI", 8),
                 bg=panel_bg, justify="left").pack(anchor="w", pady=(0, 4))

        site_row = tk.Frame(frame, bg=panel_bg)
        site_row.pack(anchor="w", pady=(0, 4))
        tk.Label(site_row, text=f"{self._t('about_site')}: ",
                 font=("Segoe UI", 8), fg=muted,
                 bg=panel_bg).pack(side="left")
        site_link = tk.Label(
            site_row, text="proyarik.github.io/eyedim",
            font=("Segoe UI", 8, "underline"), fg=accent,
            bg=panel_bg, cursor="hand2")
        site_link.pack(side="left")
        site_link.bind(
            "<Button-1>", lambda e: webbrowser.open(self._project_url))
        site_link.bind(
            "<Enter>",
            lambda e: site_link.config(fg=self._color("accent_hover")))
        site_link.bind(
            "<Leave>",
            lambda e: site_link.config(fg=self._color("accent")))

        tk.Label(frame, text=self._t("about_license"), font=("Segoe UI", 7),
                 fg=muted, bg=panel_bg, justify="left").pack(
                     anchor="w", pady=(0, 6))
        target = qr_target(self._donate_url, self._project_url)
        tk.Label(frame, text=self._t("about_support"),
                 font=("Segoe UI", 8, "bold"),
                 bg=panel_bg).pack(anchor="w", pady=(2, 2))
        qr_lbl = tk.Label(frame, text="...", font=("Segoe UI", 7),
                          fg=muted, bg=panel_bg)
        qr_lbl.pack()

        def fit_about():
            if self.window is not win:
                return
            win.update_idletasks()
            pw, ph = fit_about_size(
                scale, win.winfo_reqwidth(), win.winfo_reqheight())
            sw = win.winfo_screenwidth()
            sh = win.winfo_screenheight()
            win.geometry(center_geometry(pw, ph, sw, sh))

        def show_qr(data):
            if self.window is not win or qr_lbl is None:
                return
            try:
                from PIL import ImageTk
                qr_photo = ImageTk.PhotoImage(Image.open(io.BytesIO(data)))
                qr_lbl.config(image=qr_photo, text="")
                qr_lbl.image = qr_photo
                fit_about()
            except Exception:
                qr_lbl.config(text="[QR Code Loading Error]", fg="red")

        def fetch_qr():
            try:
                qr_url = ("https://api.qrserver.com/v1/create-qr-code/"
                          "?size=90x90&data="
                          + urllib.parse.quote(target))
                with urllib.request.urlopen(qr_url, timeout=5) as response:
                    self.qr_cache = response.read()
            except Exception:
                if qr_lbl is not None:
                    self._ui_call(
                        lambda: self.window is win and qr_lbl.config(
                            text="[QR Code Loading Error]", fg="red"))
                return
            self._ui_call(show_qr, self.qr_cache)

        if self.qr_cache:
            show_qr(self.qr_cache)
        else:
            threading.Thread(target=fetch_qr, daemon=True).start()

        def on_close():
            self.window = None
            win.destroy()

        win.protocol("WM_DELETE_WINDOW", on_close)
        fit_about()
        win.deiconify()
