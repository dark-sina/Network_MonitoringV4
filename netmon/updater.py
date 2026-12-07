"""netmon.updater
────────────────
Check-for-updates against GitHub Releases and, when a newer build is
found, download and run the Inno Setup installer.

How it works
────────────
* The latest release is read from
  ``https://api.github.com/repos/<owner>/<repo>/releases/latest``
  (stdlib ``urllib`` only — no new dependencies).
* The release tag (``v3.4.5`` or ``3.4.5``) is compared against
  ``APP_VERSION``.  Numbers are compared component-wise, so ``3.4.10``
  correctly beats ``3.4.9``.
* The asset named ``NetworkMonitor-Setup-<version>.exe`` (the file
  produced by ``installer/NetworkMonitor.iss``) is downloaded to the
  temp folder and launched with ``/SILENT`` after the app shuts down.

Repository configuration
────────────────────────
``DEFAULT_UPDATE_REPO`` below is a placeholder.  Point it at the real
repository either by editing that constant or by adding
``"update_repo": "owner/repo"`` to ``netmon_settings.json`` (the
settings key wins, so end users can follow a fork).

UI entry points (UpdaterMixin, merged into NetMonV2):
* Manual: the «🔄 بررسی به‌روزرسانی» button on the Help tab.
* Automatic: ``_maybe_auto_update_check`` is scheduled at startup and
  only speaks up when a newer version actually exists.
"""
from netmon.globals import *

import ssl  # noqa: F401  (used via _ssl_context)
import urllib.error  # noqa: F401  (HTTPError/URLError below)

__all__ = ["UpdaterMixin", "DEFAULT_UPDATE_REPO", "parse_version", "fetch_latest_release", "UpdateError"]

# ── Configuration ─────────────────────────────────────────────────────────
# Placeholder — replace with the real repository ("owner/repo") or set the
# "update_repo" key in netmon_settings.json (takes precedence).
DEFAULT_UPDATE_REPO = "dark-sina/Network_MonitoringV4"

_REPO_RE = re.compile(r"^[\w.\-]+/[\w.\-]+$")
_API_URL = "https://api.github.com/repos/{repo}/releases/latest"


class UpdateError(Exception):
    """Raised when the release cannot be fetched or parsed."""


# ── Pure helpers (unit-testable, no UI) ───────────────────────────────────
# A version-looking number anywhere inside a tag, e.g. "v3.4.5",
# "Network_Monitor_V3.4.4" or "release-3.10" → "3.4.5" / "3.4.4" / "3.10".
_VERSION_RE = re.compile(r"(\d+(?:\.\d+){1,3})")


def parse_version(text: str) -> tuple:
    """``"v3.4.10-beta"`` → ``(3, 4, 10)`` — first x.y[.z[…]] in the string.

    Tolerant of tag conventions like ``Network_Monitor_V3.4.4`` where the
    version is embedded mid-tag.
    """
    m = _VERSION_RE.search((text or "").strip())
    if not m:
        return (0,)
    return tuple(int(p) for p in m.group(1).split("."))


def is_newer(remote_tag: str, local_version: str) -> bool:
    """True when ``remote_tag`` names a release newer than ``local_version``."""
    a, b = parse_version(remote_tag), parse_version(local_version)
    width = max(len(a), len(b))
    a += (0,) * (width - len(a))
    b += (0,) * (width - len(b))
    return a > b


def _ssl_context():
    """Prefer the certifi bundle (ships with matplotlib); fall back to default."""
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        return ssl.create_default_context()


def _pick_asset(release: dict) -> dict | None:
    """Choose the installer asset: Setup exe first, portable zip second."""
    assets = release.get("assets") or []
    exes = [a for a in assets if str(a.get("name", "")).lower().endswith(".exe")]
    for a in exes:
        if str(a.get("name", "")).lower().startswith("networkmonitor-setup-"):
            return a
    if exes:
        return exes[0]
    zips = [a for a in assets if str(a.get("name", "")).lower().endswith(".zip")]
    if zips:
        return zips[0]
    return None


def fetch_latest_release(repo: str, timeout: int = 15) -> dict:
    """Return release info dict or raise :class:`UpdateError`.

    Returned keys: ``tag``, ``name``, ``html_url``, ``asset_name``,
    ``asset_url``, ``asset_size`` (bytes or 0), ``asset_kind``
    (``"setup"`` / ``"zip"`` / ``None``).
    """
    if not _REPO_RE.match(repo or ""):
        raise UpdateError(f"invalid repository id: {repo!r}")
    url = _API_URL.format(repo=repo)
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": f"NetworkMonitor/{APP_VERSION}",
            "Accept": "application/vnd.github+json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout, context=_ssl_context()) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        exc.close()
        if exc.code == 404:
            raise UpdateError(
                f"ریپو یا ریلیزی با آدرس {repo!r} پیدا نشد (HTTP 404)"
            ) from exc
        if exc.code == 403:
            raise UpdateError(
                "محدودیت نرخ درخواست گیت‌هاب (HTTP 403) — کمی بعد دوباره تلاش کنید"
            ) from exc
        raise UpdateError(f"خطای HTTP {exc.code} هنگام دریافت اطلاعات نسخه") from exc
    except urllib.error.URLError as exc:
        raise UpdateError(f"اتصال به گیت‌هاب ممکن نشد: {exc.reason}") from exc
    except Exception as exc:
        raise UpdateError(f"خطای ناشناخته هنگام دریافت نسخه: {exc}") from exc

    if not isinstance(data, dict) or not data.get("tag_name"):
        raise UpdateError("پاسخ گیت‌هاب قابل تفسیر نبود (ریلیزی منتشر نشده؟)")

    tag = str(data.get("tag_name", "")).strip()
    asset = _pick_asset(data)
    name = str(asset.get("name", "")) if asset else ""
    kind = None
    low = name.lower()
    if low.endswith(".exe"):
        kind = "setup"
    elif low.endswith(".zip"):
        kind = "zip"
    return {
        "tag": tag,
        "name": str(data.get("name") or tag),
        "html_url": str(data.get("html_url") or f"https://github.com/{repo}/releases"),
        "asset_name": name,
        "asset_url": str(asset.get("browser_download_url", "")) if asset else "",
        "asset_size": int(asset.get("size") or 0) if asset else 0,
        "asset_kind": kind,
    }


# ── UI mixin ──────────────────────────────────────────────────────────────
class UpdaterMixin:
    """Check-for-update UI, merged into NetMonV2 (see netmon.app)."""

    # ── entry points ───────────────────────────────────────────────────
    def _maybe_auto_update_check(self):
        """Silent startup check (skipped when update_autocheck is False)."""
        try:
            if self._load_settings().get("update_autocheck", True) is False:
                return
        except Exception:
            pass
        threading.Thread(
            target=self._update_worker, args=(False,), daemon=True
        ).start()

    def _check_for_updates(self, manual: bool = True):
        """Button handler: run a check in the background with UI feedback."""
        if getattr(self, "_update_busy", False):
            return
        self._update_busy = True
        btn = getattr(self, "btn_update_check", None)
        if manual and btn is not None:
            try:
                btn.configure(state="disabled", text="⏳ در حال بررسی…")
            except Exception:
                pass
        threading.Thread(target=self._update_worker, args=(manual,), daemon=True).start()

    # ── worker (background thread) ─────────────────────────────────────
    def _update_worker(self, manual: bool):
        def _restore_button():
            self._update_busy = False
            btn = getattr(self, "btn_update_check", None)
            if btn is not None:
                try:
                    btn.configure(state="normal", text="🔄 بررسی به‌روزرسانی")
                except Exception:
                    pass

        repo = self._update_repo()
        if repo is None:
            self.after(0, lambda: (_restore_button(), self._update_not_configured()) if manual else _restore_button())
            return
        try:
            info = fetch_latest_release(repo)
        except UpdateError as exc:
            msg = str(exc)
            if manual:
                self.after(0, lambda: (_restore_button(), messagebox.showerror(
                    "بررسی به‌روزرسانی", f"بررسی نسخه جدید ممکن نشد:\n\n{msg}"
                )))
            else:
                log.debug("auto update check failed: %s", msg)
                self.after(0, _restore_button)
            return
        except Exception as exc:  # never let the worker thread die noisily
            log.debug("update check crashed: %s", exc)
            self.after(0, _restore_button)
            return

        if not is_newer(info["tag"], APP_VERSION):
            if manual:
                self.after(0, lambda: (_restore_button(), messagebox.showinfo(
                    "بررسی به‌روزرسانی",
                    f"شما آخرین نسخه را دارید. ✔\n\n"
                    f"نسخه نصب‌شده: {APP_VERSION}\n"
                    f"آخرین نسخه منتشرشده: {info['tag']}",
                )))
            else:
                self.after(0, _restore_button)
            return

        # A newer release exists → tell the user.
        def _announce():
            _restore_button()
            try:
                self._notify_user(f"نسخه جدید {info['tag']} موجود است")
            except Exception:
                pass
            self.after(1500, lambda: self._offer_update_dialog(info))

        self.after(0, _announce)

    # ── configuration ──────────────────────────────────────────────────
    def _update_repo(self) -> "str | None":
        """Configured ``owner/repo`` or None when still the placeholder."""
        repo = DEFAULT_UPDATE_REPO
        try:
            repo = str(self._load_settings().get("update_repo") or DEFAULT_UPDATE_REPO).strip()
        except Exception:
            pass
        repo = repo.strip().strip("/")
        if repo in ("", "YOUR-GITHUB-USERNAME/NetworkMonitor") or not _REPO_RE.match(repo):
            return None
        return repo

    def _update_not_configured(self):
        try:
            messagebox.showinfo(
                "بررسی به‌روزرسانی",
                "آدرس ریپوی گیت‌هاب هنوز تنظیم نشده است.\n\n"
                "در فایل netmon_settings.json (کنار برنامه) این کلید را اضافه کنید:\n\n"
                '    "update_repo": "نام‌کاربری/NetworkMonitor"\n\n'
                "سپس دوباره دکمه بررسی را بزنید.",
            )
        except Exception:
            pass

    # ── offer dialog ───────────────────────────────────────────────────
    def _offer_update_dialog(self, info: dict):
        try:
            dlg = ctk.CTkToplevel(self)
            dlg.title("بروزرسانی Network Monitor")
            dlg.configure(fg_color=BG_ROOT)
            dlg.resizable(False, False)
            dlg.transient(self)
            dlg.geometry("+200+180")
            dlg.grab_set()
            dlg.protocol("WM_DELETE_WINDOW", dlg.destroy)

            body = ctk.CTkFrame(dlg, fg_color="transparent")
            body.pack(fill="both", expand=True, padx=24, pady=(20, 10))
            ctk.CTkLabel(
                body,
                text=f"🎉 نسخه جدید {info['tag']} منتشر شده است!",
                font=ctk.CTkFont(family=ui_family(), size=16, weight="bold"),
                text_color=NEON_GREEN,
            ).pack(anchor="w")
            ctk.CTkLabel(
                body,
                text=(
                    f"نسخه نصب‌شده: {APP_VERSION}\n"
                    f"نسخه جدید: {info['tag']} — {info['name']}"
                    + (
                        f"\nحجم دانلود: {info['asset_size'] / (1024 * 1024):.1f} MB"
                        if info["asset_kind"] == "setup"
                        else "\n(فایل نصب‌کننده در این ریلیز پیوست نشده — صفحه گیت‌هاب را ببینید)"
                    )
                ),
                justify="right",
                anchor="e",
                font=ctk.CTkFont(family=ui_family(), size=13),
                text_color=TEXT_PRIMARY,
            ).pack(anchor="e", pady=(8, 0))

            btns = ctk.CTkFrame(dlg, fg_color="transparent")
            btns.pack(fill="x", padx=24, pady=(6, 18))
            btns.grid_columnconfigure((0, 1, 2), weight=1)

            def _page():
                dlg.destroy()
                self._open_url(info["html_url"])

            def _download():
                dlg.destroy()
                self._start_update_download(info)

            ctk.CTkButton(
                btns, text="⬇️ دانلود و نصب", height=34,
                fg_color=NEON_GREEN, hover_color="#238636",
                font=ctk.CTkFont(size=13, weight="bold"),
                command=_download,
            ).grid(row=0, column=0, sticky="ew", padx=3)
            ctk.CTkButton(
                btns, text="🌐 صفحه گیت‌هاب", height=34,
                fg_color=NEON_BLUE, hover_color="#1A60DD",
                font=ctk.CTkFont(size=13),
                command=_page,
            ).grid(row=0, column=1, sticky="ew", padx=3)
            ctk.CTkButton(
                btns, text="بعداً", height=34,
                fg_color=BG_CARD, border_width=1, border_color=BORDER,
                text_color=TEXT_MUTED,
                font=ctk.CTkFont(size=13),
                command=dlg.destroy,
            ).grid(row=0, column=2, sticky="ew", padx=3)

            dlg.lift()
            dlg.focus_force()
        except Exception as exc:
            log.debug("update dialog failed: %s", exc)

    # ── download + install ─────────────────────────────────────────────
    def _start_update_download(self, info: dict):
        if info["asset_kind"] != "setup" or not info["asset_url"]:
            # No installer asset attached — sending the user to the page is
            # the honest fallback.
            self._open_url(info["html_url"])
            return
        if getattr(self, "_update_download_win", None) is not None:
            return  # already downloading

        dest = os.path.join(tempfile.gettempdir(), info["asset_name"] or "NetworkMonitor-Setup.exe")
        cancel = threading.Event()
        self._update_cancel_event = cancel

        dlg = ctk.CTkToplevel(self)
        self._update_download_win = dlg
        dlg.title("دانلود بروزرسانی")
        dlg.configure(fg_color=BG_ROOT)
        dlg.resizable(False, False)
        dlg.transient(self)
        dlg.geometry("+220+220")
        dlg.grab_set()

        wrap = ctk.CTkFrame(dlg, fg_color="transparent")
        wrap.pack(fill="both", expand=True, padx=24, pady=(18, 14))
        lbl = ctk.CTkLabel(
            wrap, text="در حال دانلود…",
            font=ctk.CTkFont(family=ui_family(), size=14, weight="bold"),
            text_color=TEXT_PRIMARY,
        )
        lbl.pack(anchor="w")
        bar = ctk.CTkProgressBar(wrap, progress_color=NEON_GREEN, height=14)
        bar.pack(fill="x", pady=(10, 6))
        bar.set(0)
        pct = ctk.CTkLabel(
            wrap, text="۰٪",
            font=ctk.CTkFont(family=mono_family(), size=12),
            text_color=TEXT_MUTED,
        )
        pct.pack(anchor="w")

        def _cancel():
            cancel.set()

        ctk.CTkButton(
            dlg, text="لغو", width=90, height=30,
            fg_color=NEON_PINK, hover_color="#B83D6E",
            command=_cancel,
        ).pack(pady=(0, 14))

        def _on_close():
            cancel.set()
            dlg.destroy()
            self._update_download_win = None

        dlg.protocol("WM_DELETE_WINDOW", _on_close)

        threading.Thread(
            target=self._download_worker, args=(info, dest, bar, pct, lbl, cancel),
            daemon=True,
        ).start()

    def _download_worker(self, info: dict, dest: str, bar, pct, lbl, cancel: threading.Event):
        done_flag = {"closed": False}

        def _close_dialog():
            if done_flag["closed"]:
                return
            done_flag["closed"] = True
            try:
                win = getattr(self, "_update_download_win", None)
                if win is not None:
                    win.destroy()
                    self._update_download_win = None
            except Exception:
                pass

        def _progress(done: int, total: int):
            frac = (done / total) if total else 0.0

            def _ui():
                try:
                    bar.set(frac)
                    pct.configure(
                        text=f"{min(100, int(frac * 100))}% — "
                        f"{done / (1024 * 1024):.1f} / {total / (1024 * 1024):.1f} MB"
                    )
                except Exception:
                    pass

            self.after(0, _ui)

        try:
            req = urllib.request.Request(
                info["asset_url"],
                headers={"User-Agent": f"NetworkMonitor/{APP_VERSION}"},
            )
            ctx = _ssl_context()
            with urllib.request.urlopen(req, timeout=30, context=ctx) as resp, open(dest, "wb") as fh:
                total = int(resp.headers.get("Content-Length") or info["asset_size"] or 0)
                got = 0
                while True:
                    if cancel.is_set():
                        raise InterruptedError("cancelled by user")
                    chunk = resp.read(65536)
                    if not chunk:
                        break
                    fh.write(chunk)
                    got += len(chunk)
                    _progress(got, total)
            if total and got != total:
                raise UpdateError("حجم فایل دانلودشده با منبع نمی‌خواند")
        except InterruptedError:
            try:
                os.remove(dest)
            except Exception:
                pass
            self.after(0, _close_dialog)
            return
        except Exception as exc:
            log.debug("update download failed: %s", exc)
            self.after(0, lambda: (
                _close_dialog(),
                messagebox.showerror(
                    "دانلود بروزرسانی",
                    f"دانلود ناموفق بود:\n\n{exc}\n\n"
                    f"می‌توانید فایل را دستی از این آدرس بگیرید:\n{info['html_url']}",
                ),
            ))
            return

        log.info("update downloaded to %s", dest)
        self.after(0, lambda: (_close_dialog(), self._apply_downloaded_update(info, dest)))

    def _apply_downloaded_update(self, info: dict, dest: str):
        if not messagebox.askyesno(
            "نصب بروزرسانی",
            f"نسخه {info['tag']} دانلود شد. ✔\n\n"
            "برنامه بسته می‌شود و نصب‌کننده اجرا می‌شود.\n"
            "ادامه می‌دهید؟",
        ):
            return
        try:
            # /SILENT keeps the update one-click; the installer is
            # PrivilegesRequired=lowest so no UAC prompt appears.
            subprocess.Popen(
                [dest, "/SILENT", "/NORESTART"],
                cwd=os.path.dirname(dest),
                creationflags=getattr(subprocess, "DETACHED_PROCESS", 0)
                | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
                close_fds=True,
            )
        except Exception as exc:
            log.debug("launching installer failed: %s", exc)
            self._open_url(info["html_url"])
            return
        # Give the installer a moment to start, then shut the app down so
        # its files are free to be replaced.
        self.after(1200, self._shutdown)

    # ── small helpers ──────────────────────────────────────────────────
    @staticmethod
    def _open_url(url: str):
        try:
            if IS_WINDOWS:
                os.startfile(url)  # type: ignore[attr-defined]
            else:
                import webbrowser

                webbrowser.open(url)
        except Exception as exc:
            log.debug("opening %s failed: %s", url, exc)
