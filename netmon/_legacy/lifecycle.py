"""
netmon.lifecycle
────────────────────
App lifecycle: startup/shutdown, system tray, settings persistence, tutorial overlay, keyboard shortcuts, the monitoring loop and the periodic worker threads.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class LifecycleMixin:
    def _on_app_close(self):
        """Close button: hide to system tray when available, otherwise quit."""
        if self._tray_icon is not None:
            self.withdraw()
            return
        self._shutdown()

    def _shutdown(self):
        """Full shutdown: stop every worker, save state, restore power plan."""
        try:
            self.running = False
            self.game_ping_running = False
            self.ping_looping = False
            self.ip_scan_running = False
            self.cancel_scan = True
            self.cancel_ping = True
            self.fw_worker_running = False
            self._qos_status_worker_running = False
            self.dns_test_running = False
            self.speedtest_run = False
            # Drop queued UI callbacks so nothing runs against a dead window.
            self._ui_pending = []
            if hasattr(self, "_ui_calls"):
                try:
                    while True:
                        self._ui_calls.get_nowait()
                except queue.Empty:
                    pass
                except Exception:
                    pass
            if IS_WINDOWS and self._restore_power_plan_on_exit:
                self._boost_restore_power_plan(silent=True)
            self._save_settings()
            if self._tray_icon is not None:
                self._tray_icon.stop()
        except Exception as exc:
            log.debug("shutdown error: %s", exc)
        finally:
            self.destroy()

    # ── System tray (optional, only when pystray + Pillow are installed) ──
    def _init_tray(self):
        self._tray_icon = None
        if not _TRAY_AVAILABLE:
            return
        try:
            menu = (
                pystray.MenuItem("Show / Hide", self._tray_toggle_window, default=True),
                pystray.MenuItem("Pause / Resume", self._tray_toggle_pause),
                pystray.MenuItem("Quit", self._tray_quit),
            )
            self._tray_icon = pystray.Icon(
                "netmon_v2", self._tray_image(), f"Network Monitor {APP_VERSION}", menu
            )
            threading.Thread(target=self._tray_icon.run, daemon=True).start()
        except Exception as exc:
            log.debug("tray init failed: %s", exc)
            self._tray_icon = None

    @staticmethod
    def _tray_image():
        # Prefer the supplied application artwork for the tray icon too.
        if _TRAY_AVAILABLE and os.path.exists(APP_ICON_PATH):
            try:
                icon = Image.open(APP_ICON_PATH).convert("RGBA")
                icon.thumbnail((56, 56), Image.Resampling.LANCZOS)
                canvas = Image.new("RGBA", (64, 64), "#0C1117")
                canvas.alpha_composite(
                    icon,
                    ((64 - icon.width) // 2, (64 - icon.height) // 2),
                )
                return canvas
            except Exception as exc:
                log.debug("custom tray icon setup failed: %s", exc)
        img = Image.new("RGB", (64, 64), "#0C1117")
        d = ImageDraw.Draw(img)
        d.ellipse((12, 12, 52, 52), outline="#0891B2", width=4)
        d.line((32, 12, 32, 52), fill="#0891B2", width=3)
        d.line((12, 32, 52, 32), fill="#0891B2", width=3)
        return img

    def _tray_toggle_window(self, _icon=None, _item=None):
        self.after(0, self._toggle_window_visibility)

    def _toggle_window_visibility(self):
        if self.state() == "normal":
            self.withdraw()
        else:
            self.deiconify()
            self.lift()

    def _tray_toggle_pause(self, _icon=None, _item=None):
        self.after(0, self.toggle_pause)

    def _tray_quit(self, _icon=None, _item=None):
        self.after(0, self._shutdown)

    # ── Thread-safe UI scheduling ─────────────────────────────────────────
    #
    # tkinter's after() MUST NOT be called from a thread other than the one
    # that created the interpreter: Tcl answers the foreign-thread call as if
    # it worked but never queues the callback, so the work is silently lost
    # (measured on this build: a finished process scan with 95 apps in hand
    # and its "scan finished" callback never ran, leaving the Game Boost pane
    # stuck on "Scanning for processes…" forever). Worker threads therefore
    # hand their callbacks to a queue that the main thread drains.
    _UI_PUMP_MS = 40

    def _init_ui_pump(self) -> None:
        """Create the worker→UI queue (call once, before the UI is built)."""
        self._ui_calls = queue.Queue()   # (delay_ms, callback)
        self._ui_pending: list = []      # main-thread heap of (due, seq, callback)
        self._ui_seq = 0
        self._ui_pump_job = None
        # Kick the drainer off; it reschedules itself while the app runs.
        try:
            self._ui_pump_job = self.after(self._UI_PUMP_MS, self._ui_pump)
        except Exception as exc:
            log.debug("could not start the ui pump: %s", exc)

    def _ui_post(self, ms: int, fn) -> None:
        """Queue a callback for the main thread. Safe from any thread: it
        never touches Tcl, which is the part that silently fails."""
        if not self.running:
            return
        if not hasattr(self, "_ui_calls"):
            self._init_ui_pump()
        try:
            self._ui_calls.put((max(0, int(ms)), fn))
        except Exception as exc:
            log.debug("ui post failed: %s", exc)

    def _ui_pump(self) -> None:
        """Main thread: run everything the workers posted, then reschedule."""
        if not getattr(self, "running", False):
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        now = time.monotonic()
        try:
            while True:
                ms, fn = self._ui_calls.get_nowait()
                self._ui_seq += 1
                heapq.heappush(
                    self._ui_pending, (now + ms / 1000.0, self._ui_seq, fn)
                )
        except queue.Empty:
            pass
        except Exception as exc:
            log.debug("ui pump queue error: %s", exc)
        while self._ui_pending and self._ui_pending[0][0] <= now:
            _, _, fn = heapq.heappop(self._ui_pending)
            try:
                fn()
            except Exception as exc:
                # One bad callback must never kill the pump for the others.
                log.debug("ui callback failed: %s", exc)
        try:
            self._ui_pump_job = self.after(self._UI_PUMP_MS, self._ui_pump)
        except Exception as exc:
            self._ui_pump_job = None
            log.debug("ui pump reschedule failed: %s", exc)

    def _safe_after(self, ms: int, fn) -> None:
        """Schedule fn on the main thread; skipped once the app is closing.

        Main-thread callers keep the plain after() (identical to the old
        behaviour, no added latency); callers on any other thread go through
        the queue, because their after() calls are silently dropped.
        """
        if not self.running:
            return
        if threading.current_thread() is not threading.main_thread():
            self._ui_post(ms, fn)
            return
        try:
            self.after(ms, fn)
        except Exception as exc:
            log.debug("after() skipped during shutdown: %s", exc)

    # ── User alerts: header text + bell + taskbar flash ───────────────────
    def _notify_user(self, message: str):
        """Make an alert impossible to miss (text + sound + taskbar flash)."""
        self.lbl_alert.configure(text=message[:60])
        try:
            self.bell()
        except Exception:
            pass
        self._flash_taskbar()

    def _flash_taskbar(self):
        if not IS_WINDOWS:
            return
        try:
            import ctypes

            class FLASHWINFO(ctypes.Structure):
                _fields_ = [
                    ("cbSize", ctypes.c_uint),
                    ("hwnd", ctypes.c_void_p),
                    ("dwFlags", ctypes.c_uint),
                    ("uCount", ctypes.c_uint),
                    ("dwTimeout", ctypes.c_uint),
                ]

            FLASHW_ALL = 0x03
            FLASHW_TIMERNOFG = 0x0C
            info = FLASHWINFO()
            info.cbSize = ctypes.sizeof(FLASHWINFO)
            info.hwnd = ctypes.c_void_p(self.winfo_id())
            info.dwFlags = FLASHW_ALL | FLASHW_TIMERNOFG
            info.uCount = 0
            info.dwTimeout = 0
            ctypes.windll.user32.FlashWindowEx(ctypes.byref(info))
        except Exception:
            pass

    def _toggle_pin(self):
        """Toggle always-on-top for the main window."""
        top = bool(self.attributes("-topmost"))
        self.attributes("-topmost", not top)
        self.btn_pin.configure(fg_color=(NEON_GREEN if not top else BG_CARD))

    # ── Settings persistence ──────────────────────────────────────────────
    def _load_settings(self) -> dict:
        try:
            if os.path.exists(SETTINGS_FILE):
                with open(SETTINGS_FILE, encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    return data
        except Exception as exc:
            log.warning("Could not load %s: %s", SETTINGS_FILE, exc)
        return {}

    def _save_settings(self):
        data = {
            "appearance": ctk.get_appearance_mode(),
            "geometry": self.geometry(),
            "last_tab": self.tabs.get() if hasattr(self, "tabs") else "dash",
            "tutorial_done": getattr(self, "tutorial_done", False),
            "qos_known_games": list(getattr(self, "_qos_custom_game_names", [])),
            "ping_hosts": self.ping_monitored_hosts,
            "qos_apps": {
                path: {
                    "name": info["name"],
                    "priority": info["priority_var"].get(),
                    "fw": info["fw_var"].get(),
                }
                for path, info in self.qos_managed_apps.items()
            },
        }
        try:
            _atomic_write_json(SETTINGS_FILE, data)
        except Exception as exc:
            log.warning("Could not save settings: %s", exc)

    def _apply_settings(self, settings: dict):
        try:
            mode = settings.get("appearance", "Dark")
            if mode in ("Dark", "Light"):
                ctk.set_appearance_mode(mode)
            geo = settings.get("geometry")
            if geo and isinstance(geo, str) and "x" in geo:
                # Re-clamp against the *current* screen: a layout saved on a
                # bigger monitor (or one whose second display is gone) must
                # still open fully visible.
                clamped = self._clamp_geometry(geo)
                if clamped:
                    self.geometry(clamped)
            for host in settings.get("ping_hosts", []):
                if host and host not in self.ping_monitored_hosts:
                    self._ping_add_host(host)
            for path, info in (
                settings.get("qos_apps", {}).items()
                if self.is_admin_mode
                else []
            ):
                if not path or path in self.qos_managed_apps:
                    continue
                name = info.get("name") or os.path.basename(path)
                priority_var = ctk.StringVar(value=info.get("priority", "High"))
                fw_var = ctk.BooleanVar(value=bool(info.get("fw", False)))
                widget = self._qos_create_managed_widget(
                    path, name, priority_var, fw_var
                )
                self.qos_managed_apps[path] = {
                    "name": name,
                    "widget": widget,
                    "priority_var": priority_var,
                    "fw_var": fw_var,
                }
            last_tab = settings.get("last_tab")
            if last_tab:
                try:
                    # The tab may have been saved in compact (short) form when
                    # the window was closed while narrow — map it back to the
                    # canonical full name so the restore always lands.
                    canonical = self._TAB_FULL.get(last_tab, last_tab)
                    if canonical not in self.tabs._name_list:
                        canonical = last_tab
                    self.tabs.set(canonical)
                except Exception:
                    pass
        except Exception as exc:
            log.debug("apply settings error: %s", exc)

    # ════════════════════════════════════════════════════════════════════════
    #  FIRST-RUN GUIDED TOUR — a 60-second wizard that walks through the
    #  most important tabs one by one, with a Skip button. Shows only once
    #  (remembered in settings) and can be re-run from the Help tab.
    # ════════════════════════════════════════════════════════════════════════
    _TUT_STEPS = [
        (
            "🖥  Dashboard",
            "داشبورد — مرکز فرمان 🖥",
            "اینجا سرعت زنده دانلود/آپلود، حجم مصرفی، نمودار پهنای باند، لیست "
            "فرآیندهای پرمصرف و اتصالات شبکه را می‌بینید.\n\n"
            "کلیک راست روی هر فرآیند: بستن (Kill)، نمودار زنده مصرف یا بلاک با "
            "فایروال. دوبار کلیک روی فرآیند = نمودار مصرف همان برنامه.",
        ),
        (
            "⚡  Speed Test",
            "تست سرعت ⚡",
            "دکمه 🚀 START SPEEDTEST را بزنید تا پینگ، جیتر و سرعت واقعی "
            "دانلود/آپلودتان اندازه‌گیری شود.\n\n"
            "پینگ زیر ۳۰ عالی، زیر ۸۰ خوب است. جیتر بالا یعنی اتصال «لرزان» — "
            "حتی با پینگ خوب.",
        ),
        (
            "📡  Ping Monitor",
            "پایشگر پینگ 📡",
            "کیفیت زنده اتصال‌تان را ببینید: یک هاست مثل 8.8.8.8 اضافه کنید و ▶ "
            "Start بزنید.\n\n"
            "خط صاف = اتصال پایدار، نقطه قرمز = بسته ازدست‌رفته (Packet Loss).",
        ),
        (
            "🚀  Game Boost",
            "گیم بوست 🚀",
            "اولویت شبکه (QoS) و CPU را برای بازی‌تان بالا ببرید تا لگ و پینگ "
            "کمتر شود.\n\n"
            "فقط ویندوز + نیازمند دسترسی Administrator. تنظیمات هر بازی ذخیره "
            "می‌شود و با اجرای بازی خودکار اعمال می‌شود.",
        ),
        (
            "🤖  Automation",
            "اتوماسیون 🤖",
            "قانون بسازید: «اگر پینگ بالای ۱۲۰ شد، DNS گیمینگ را فعال کن».\n\n"
            "برنامه خودش شرط‌ها را بررسی می‌کند و اقدام را اجرا می‌کند — بدون "
            "نیاز به نظارت شما.",
        ),
    ]

    def _maybe_show_tutorial(self):
        """Show the guided tour once, on the first run only."""
        if not getattr(self, "tutorial_done", False):
            self._start_tutorial()

    def _start_tutorial(self):
        if getattr(self, "_tut_active", False):
            return
        self._tut_active = True
        self._tut_step = 0
        self._tut_job = None
        self._tut_size = None
        try:
            self._tut_configure_id = self.bind(
                "<Configure>", self._on_tut_configure, add="+"
            )
        except Exception:
            self._tut_configure_id = None
        self._tut_show_step()

    def _on_tut_configure(self, _event=None):
        """Re-render the spotlight after the window is resized mid-tour so the
        hole and the card never drift off the actual tab button."""
        if not getattr(self, "_tut_active", False):
            return
        try:
            if (self.winfo_width(), self.winfo_height()) == getattr(
                self, "_tut_size", None
            ):
                return
            if self.winfo_width() < 60 or self.winfo_height() < 60:
                return
        except Exception:
            return
        job = getattr(self, "_tut_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
        self._tut_job = self.after(250, self._tut_show_step)

    def _tab_name_for(self, full_name: str) -> str | None:
        """Find the tab's *current* name (it may be a compact label on narrow
        windows) for a canonical full name."""
        names = list(getattr(self.tabs, "_name_list", []) or [])
        for n in names:
            if n == full_name:
                return n
            if self._TAB_FULL.get(n) == full_name:
                return n
        return None

    def _tut_show_step(self):
        self._tut_close_overlay()
        if self._tut_step >= len(self._TUT_STEPS):
            self._tut_finish()
            return
        full_name, title, desc = self._TUT_STEPS[self._tut_step]
        name = self._tab_name_for(full_name)
        if not name:
            # Standard mode intentionally omits privileged tabs.  Do not
            # show a tutorial card describing a tab the user cannot see.
            self._tut_step += 1
            self.after_idle(self._tut_show_step)
            return
        try:
            self.tabs.set(name)
        except Exception:
            pass

        W, H = self.winfo_width(), self.winfo_height()
        self._tut_size = (W, H)

        # Dim ONLY the header strip (the band with the tab buttons), never the
        # whole window — the explained tab's content stays fully visible so the
        # user can see what the step is talking about.
        self._tut_canvas = None
        self._tut_strips: list = []
        self._tut_ring = None

        # Spotlight around the current tab's button. NOTE: the hole must be a
        # REAL gap — four separate canvas strips around the button — because a
        # single canvas would paint its own background over the hole and hide
        # the button inside the cyan frame (an empty black box, as reported).
        btn_box = None
        if name:
            try:
                btn = self.tabs._segmented_button._buttons_dict.get(name)
                if btn is not None and btn.winfo_ismapped():
                    x = btn.winfo_rootx() - self.winfo_rootx()
                    y = btn.winfo_rooty() - self.winfo_rooty()
                    w, h = btn.winfo_width(), btn.winfo_height()
                    btn_box = (x, y, w, h)
            except Exception:
                btn_box = None

        # Band = just the tab-button row (the tabview itself fills the whole
        # window, so its size must NOT be used here).
        if btn_box:
            band_bottom = min(btn_box[1] + btn_box[3] + 12, max(H - 4, 12))
        else:
            try:
                tabs_y = self.tabs.winfo_rooty() - self.winfo_rooty()
            except Exception:
                tabs_y = 0
            band_bottom = min(max(tabs_y + 56, 60), max(H - 4, 60))

        if btn_box:
            x, y, w, h = btn_box
            pad = 6
            top = max(y - pad, 0)
            bottom = min(y + h + pad, band_bottom)
            left = max(x - pad, 0)
            right = min(x + w + pad, W)

            # NOTE: the tour used to draw "dimming" strips — Canvas widgets
            # filled with #04060A — around and above the tab button. A Canvas
            # has an OPAQUE background in Tk (stipple only dithers the drawn
            # rectangle, not the widget itself), so instead of dimming they
            # painted solid black bands over the header and the tab strip:
            # the first run of the app looked like the whole page had gone
            # black. The spotlight is now a real highlight (cyan ring here +
            # accent border and dimmed inactive tabs in _tut_apply_highlight),
            # leaving every pixel of the actual UI visible.

            # Translucent ring around the button: transparent fill so the tab
            # stays visible, cyan border so it reads as the highlight.
            ring = ctk.CTkFrame(
                self, fg_color="transparent", border_width=3,
                border_color=NEON_CYAN, corner_radius=0,
                width=max(right - left, 1), height=max(bottom - top, 1),
            )
            ring.place(x=left, y=top)
            # Ring must also be behind the button itself
            try:
                ring.lower(self.tabs._segmented_button)
            except Exception:
                try:
                    ring.lower()
                except Exception:
                    pass
            self._tut_ring = ring
        else:
            # Tab button not found/measured (yet) — just skip the ring. The
            # header stays fully visible, which is the point of this rewrite.
            self._tut_strips = []

        # Callout card (title + description + step counter + buttons).
        total = len(self._TUT_STEPS)
        card = ctk.CTkFrame(
            self,
            fg_color=BG_CARD,
            corner_radius=14,
            border_width=2,
            border_color=NEON_CYAN,
            width=min(W - 40, 620),
        )
        self._tut_card = card
        ctk.CTkLabel(
            card,
            text=f"🎓 تور آموزشی — قدم {self._tut_step + 1} از {total}",
            font=ctk.CTkFont(family=ui_family(), size=13, weight="bold"),
            text_color=NEON_CYAN,
        ).pack(anchor="w", padx=18, pady=(12, 2))
        ctk.CTkLabel(
            card,
            text=title,
            font=ctk.CTkFont(family=ui_family(), size=19, weight="bold"),
            text_color=TEXT_PRIMARY,
        ).pack(anchor="w", padx=18, pady=(0, 6))
        ctk.CTkLabel(
            card,
            text=desc,
            font=ctk.CTkFont(family=ui_family(), size=14),
            text_color=TEXT_MUTED,
            justify="left",
            anchor="w",
            wraplength=min(W - 90, 560),
        ).pack(anchor="w", padx=18, pady=(0, 10))

        btns = ctk.CTkFrame(card, fg_color="transparent")
        btns.pack(fill="x", padx=14, pady=(0, 14))
        last = self._tut_step == total - 1
        ctk.CTkButton(
            btns,
            text="⏭ رد شدن از تور (Skip)",
            width=150,
            height=32,
            fg_color=BG_SIDEBAR,
            text_color=TEXT_PRIMARY,
            command=self._tut_skip,
        ).pack(side="left", padx=6)
        ctk.CTkButton(
            btns,
            text="شروع استفاده 🚀" if last else "بعدی ←",
            width=170 if last else 120,
            height=32,
            fg_color=NEON_CYAN,
            hover_color="#00B8CC",
            text_color="#000",
            command=self._tut_next,
        ).pack(side="right", padx=6)
        if self._tut_step > 0:
            ctk.CTkButton(
                btns,
                text="→ قبلی",
                width=110,
                height=32,
                fg_color=BG_SIDEBAR,
                text_color=TEXT_PRIMARY,
                command=self._tut_prev,
            ).pack(side="right", padx=6)

        card.place(relx=0.5, rely=1.0, anchor="s", y=-12)
        # Keep the callout above the tab content it is describing.
        try:
            card.lift()
        except Exception:
            pass
        self._tut_apply_highlight()
        try:
            self.bind_all("<Escape>", self._tut_skip, add="+")
        except Exception:
            pass

    # ── Tour highlight (no opaque overlays — see _tut_show_step) ──────────
    def _tut_apply_highlight(self):
        """Accent the tab strip while the tour runs: a cyan border around the
        tab area and dimmed inactive tab buttons, so the current tab is obvious
        without hiding anything behind a black overlay. All original values are
        captured first and restored by _tut_restore_highlight()."""
        tabs = getattr(self, "tabs", None)
        if tabs is None:
            return
        if not getattr(self, "_tut_saved_tab_colors", None):
            saved = {}
            try:
                saved["border_width"] = tabs.cget("border_width")
            except Exception:
                pass
            try:
                saved["border_color"] = tabs.cget("border_color")
            except Exception:
                pass
            try:
                # CTkTabview.cget() forwards unknown names to the segmented
                # button, which does not know the tabview-level
                # "segmented_button_*" aliases (it raises ValueError), so the
                # original is read from the real segmented-button option.
                saved["segmented_button_unselected_color"] = (
                    tabs._segmented_button.cget("unselected_color")
                )
            except Exception:
                pass
            self._tut_saved_tab_colors = saved
        options = {"border_width": 2, "border_color": NEON_CYAN}
        if "segmented_button_unselected_color" in self._tut_saved_tab_colors:
            options["segmented_button_unselected_color"] = ("#243040", "#131A24")
        try:
            tabs.configure(**options)
        except Exception as exc:
            log.debug("tour highlight failed: %s", exc)

    def _tut_restore_highlight(self):
        saved = getattr(self, "_tut_saved_tab_colors", None)
        self._tut_saved_tab_colors = None
        tabs = getattr(self, "tabs", None)
        if not saved or tabs is None:
            return
        try:
            tabs.configure(**saved)
        except Exception as exc:
            log.debug("tour highlight restore failed: %s", exc)

    def _tut_next(self):
        self._tut_step += 1
        self._tut_show_step()

    def _tut_prev(self):
        self._tut_step = max(0, self._tut_step - 1)
        self._tut_show_step()

    def _tut_skip(self, _event=None):
        self._tut_finish()

    def _tut_finish(self):
        self.tutorial_done = True
        try:
            self._save_settings()
        except Exception:
            pass
        self._tut_active = False
        self._tut_close_overlay()
        self._tut_restore_highlight()
        cid = getattr(self, "_tut_configure_id", None)
        if cid:
            try:
                self.unbind("<Configure>", cid)
            except Exception:
                pass
            self._tut_configure_id = None
        try:
            self.unbind_all("<Escape>")
        except Exception:
            pass

    def _tut_close_overlay(self):
        job = getattr(self, "_tut_job", None)
        if job:
            try:
                self.after_cancel(job)
            except Exception:
                pass
            self._tut_job = None
        for c in list(getattr(self, "_tut_strips", []) or []):
            try:
                c.destroy()
            except Exception:
                pass
        self._tut_strips = []
        ring = getattr(self, "_tut_ring", None)
        if ring is not None:
            try:
                ring.destroy()
            except Exception:
                pass
            self._tut_ring = None
        canvas = getattr(self, "_tut_canvas", None)
        if canvas is not None:
            try:
                canvas.destroy()
            except Exception:
                pass
            self._tut_canvas = None
        card = getattr(self, "_tut_card", None)
        if card is not None:
            try:
                card.destroy()
            except Exception:
                pass
            self._tut_card = None

    # ── Keyboard shortcuts ────────────────────────────────────────────────
    def _bind_shortcuts(self):
        for seq, fn in (
            ("<Control-r>", self.force_refresh),
            ("<Control-R>", self.force_refresh),
            ("<Control-e>", self.export_csv),
            ("<Control-E>", self.export_csv),
            ("<Control-p>", self.toggle_pause),
            ("<Control-P>", self.toggle_pause),
            ("<Control-k>", self.kill_proc),
            ("<Control-K>", self.kill_proc),
        ):
            self.bind(seq, lambda _e, f=fn: f())

    def _monitoring_loop(self):
        tick = 0
        while self.running:
            try:
                if self.is_paused:
                    time.sleep(0.5)
                    continue

                dl, ul, diff, dt = self._get_speeds()
                if diff:
                    self.total_dl += diff.bytes_recv
                    self.total_ul += diff.bytes_sent

                # Fetch the connection table ONCE per tick and share it with
                # both _get_procs() and _get_conns() (previously each of them,
                # plus NetworkUsageMonitor, called psutil.net_connections()
                # separately — 2-3 redundant kernel-table scans every second).
                try:
                    connections = psutil.net_connections(kind="inet")
                except (psutil.AccessDenied, RuntimeError):
                    connections = []

                try:
                    procs = self._get_procs(diff, dt, connections=connections)
                    norm, susp = self._get_conns(connections=connections)
                except Exception as exc:
                    log.exception("Error getting procs/conns: %s", exc)
                    procs, norm, susp = [], [], []
                self.current_ip = local_ip()

                # Update firewall cache every 15 seconds
                if IS_WINDOWS and tick % 15 == 0 and not self.fw_worker_running:
                    threading.Thread(
                        target=self._fw_update_blocked_cache, daemon=True
                    ).start()

                # Update link speed every 15 seconds
                if tick % 15 == 0:
                    self._update_link_speed()

                # Ping every 5 ticks to reduce CPU
                if tick % 5 == 0:
                    threading.Thread(
                        target=self._ping_header_worker, daemon=True
                    ).start()
                    # Persist one bandwidth sample every ~5 s for the History tab
                    self.history.record_bandwidth(dl, ul)

                # Persist the hosts/IPs we're connected to every ~15 s so the
                # History tab can show what the user has been connecting to.
                if tick % 15 == 0:
                    threading.Thread(
                        target=self._record_connected_hosts_worker,
                        args=(connections,),
                        daemon=True,
                    ).start()

                # Game auto-detect every 10 ticks (~10s): recognize known
                # game executables the moment they launch and offer them in
                # the Game Boost managed list.
                if IS_WINDOWS and self.is_admin_mode and tick % 10 == 0:
                    try:
                        self._qos_auto_detect_games()
                    except Exception as exc:
                        log.debug("game auto-detect error: %s", exc)

                # Automation rules every 15 ticks (~15s)
                if self.is_admin_mode and tick % 15 == 0:
                    threading.Thread(
                        target=self.automation.tick, daemon=True
                    ).start()

                # Auto RAM trim every 300 ticks (~5 min)
                if (
                    IS_WINDOWS
                    and self._auto_ram_trim
                    and tick % 30 == 0
                    and (time.time() - self._last_ram_trim)
                    >= self._auto_ram_trim_interval
                ):
                    threading.Thread(
                        target=self._boost_ram_trim_worker, daemon=True
                    ).start()

                tick += 1
                self.dl_hist.append(dl)
                self.ul_hist.append(ul)

                self._safe_after(
                    0,
                    lambda d=dl, u=ul, p=procs, n=norm, s=susp: self._update_dashboard(
                        d, u, p, n, s
                    ),
                )

                # Network specs every 3 ticks
                if tick % 3 == 0:
                    specs = self._get_network_specs()
                    self._safe_after(
                        0,
                        lambda sp=specs, d=dl, u=ul: self._update_network_specs(
                            sp, d, u
                        ),
                    )

                time.sleep(1.0)
            except Exception as exc:
                log.exception("monitoring loop error: %s", exc)
                time.sleep(2.0)

    def _record_connected_hosts_worker(self, connections: list):
        """Extract established remote endpoints from the shared connection
        list and persist them (aggregated per day) for the History tab."""
        if self.hosts_worker_running:
            return  # previous pass still in flight — don't stack threads
        self.hosts_worker_running = True
        try:
            items: list[tuple] = []
            for cn in connections:
                if cn.status != psutil.CONN_ESTABLISHED or not cn.raddr or not cn.laddr:
                    continue
                proc = "?"
                if cn.pid:
                    try:
                        proc = psutil.Process(cn.pid).name()
                    except (psutil.NoSuchProcess, psutil.AccessDenied):
                        pass
                items.append((cn.raddr.ip, cn.raddr.port, proc))
            if items:
                self.history.record_connections(items)
        finally:
            self.hosts_worker_running = False

    def _start_monitoring(self):
        threading.Thread(target=self._monitoring_loop, daemon=True).start()

    def force_refresh(self):
        if self.refresh_worker_running:
            return  # a refresh is already running — ignore rapid re-clicks
        self.refresh_worker_running = True
        threading.Thread(target=self._refresh_worker, daemon=True).start()

    def _refresh_worker(self):
        try:
            dl, ul, diff, dt = self._get_speeds()
            try:
                connections = psutil.net_connections(kind="inet")
            except (psutil.AccessDenied, RuntimeError):
                connections = []
            p = self._get_procs(diff, dt, connections=connections)
            n, s = self._get_conns(connections=connections)
            self.current_ip = local_ip()
            self._safe_after(0, lambda: self._update_dashboard(dl, ul, p, n, s))
        finally:
            self.refresh_worker_running = False

    def toggle_pause(self):
        self.is_paused = not self.is_paused
        if self.is_paused:
            self.lbl_status.configure(text="⏸ PAUSED", text_color=NEON_AMBER)
            self.btn_pause.configure(text="▶ Resume")
        else:
            self.lbl_status.configure(text="◉ LIVE", text_color=NEON_GREEN)
            self.btn_pause.configure(text="⏸ Pause")

    def toggle_theme(self):
        if getattr(self, "_theme_switching", False):
            return  # Prevent rapid theme switches
        self._theme_switching = True

        mode = "Light" if ctk.get_appearance_mode() == "Dark" else "Dark"
        ctk.set_appearance_mode(mode)
        self._apply_tv_style()

        # Update figure background
        dark = mode == "Dark"
        self.fig.patch.set_facecolor(BG_CARD[1] if dark else BG_CARD[0])

        # Defer graph redraw to allow UI to update
        self.after_idle(self._draw_bw_plots)
        self.after(500, lambda: setattr(self, "_theme_switching", False))

    def export_csv(self):
        # One reusable menu: building a fresh Menu on every click leaked a
        # widget per click, since Tk keeps it as a child of the window forever.
        menu = getattr(self, "_export_menu", None)
        if menu is None or not menu.winfo_exists():
            menu = Menu(self, tearoff=0, bg=BG_SIDEBAR[1], fg=TEXT_PRIMARY[1])
            menu.add_command(
                label="Export Connections", command=lambda: self._export_data("conns")
            )
            menu.add_command(
                label="Export Processes", command=lambda: self._export_data("procs")
            )
            menu.add_command(
                label="Export IP Scan Results",
                command=lambda: self._export_data("ipscan"),
            )
            self._export_menu = menu

        # Anchor the menu under the Export button itself (it used to guess via
        # the parent's first child, which silently broke if the button row was
        # reordered), falling back to a sane spot in the window.
        btn = getattr(self, "btn_export", None) or self.btn_pause
        try:
            x = btn.winfo_rootx()
            y = btn.winfo_rooty() + btn.winfo_height()
        except Exception:
            x, y = self.winfo_rootx() + 40, self.winfo_rooty() + 80
        menu.post(x, y)

    def _export_data(self, data_type: str):
        fn = f"netmon_{data_type}_{datetime.datetime.now(datetime.timezone.utc).strftime('%Y%m%d_%H%M%S')}.csv"
        try:
            with open(fn, "w", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if data_type == "conns":
                    w.writerow(["Local", "Remote", "Status", "PID", "Alert"])
                    for item in self.tv_conn.get_children():
                        w.writerow(self.tv_conn.item(item)["values"])
                elif data_type == "procs":
                    # Match the actual treeview columns: Process, PID, Network, Conns, CPU, RAM, Firewall
                    headers = list(self.tv_proc["columns"])
                    w.writerow(headers)
                    for item in self.tv_proc.get_children():
                        w.writerow(self.tv_proc.item(item)["values"])
                elif data_type == "ipscan":
                    w.writerow(["IP", "Hostname", "Latency", "Status"])
                    for item in self.tv_ips.get_children():
                        w.writerow(self.tv_ips.item(item)["values"])
                else:
                    return
            messagebox.showinfo("Exported", f"Saved to:\n{os.path.abspath(fn)}")
        except Exception as exc:
            log.error(f"export_{data_type}: %s", exc)
            messagebox.showerror("Export Error", str(exc))

    def _uptime(self) -> str:
        d = datetime.datetime.now(datetime.timezone.utc) - self.start_time
        h, r = divmod(int(d.total_seconds()), 3600)
        m, s = divmod(r, 60)
        return f"{h:02d}:{m:02d}:{s:02d}"

    # ════════════════════════════════════════════════════════════════════════
    #  REWRITTEN DNS SETTER
    # ════════════════════════════════════════════════════════════════════════
