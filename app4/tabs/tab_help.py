"""app4.tabs.tab_help — searchable help, FAQ, troubleshooting + updater."""
from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton,
    QScrollArea, QTextEdit, QVBoxLayout, QWidget,
)

from app4 import __version__
from app4.help_db import DOCS, FAQ, TROUBLESHOOT
from app4.strings import tr
from app4.ui_common import card, scroll_page

DEFAULT_UPDATE_REPO = "dark-sina/network_monitoring"


class _Acc(QFrame):
    """One collapsible item (accordion row)."""

    def __init__(self, title: str, body: str, parent=None):
        super().__init__(parent)
        self.setObjectName("Card")
        lay = QVBoxLayout(self)
        lay.setContentsMargins(14, 10, 14, 10)
        self._head = QPushButton("▸  " + title)
        self._head.setCheckable(True)
        self._head.setStyleSheet("text-align: right; border: none; background: transparent;")
        self._body = QLabel(body)
        self._body.setWordWrap(True)
        self._body.hide()
        self._head.toggled.connect(self._toggle)
        lay.addWidget(self._head)
        lay.addWidget(self._body)

    def _toggle(self, checked):
        self._body.setVisible(checked)
        self._head.setText(self._head.text().replace("▾", "▸").replace("▸", "▾")
                           if checked else
                           self._head.text().replace("▾", "▸"))

    def matches(self, query: str) -> bool:
        q = query.lower().strip()
        return (not q or q in self._head.text().lower()
                or q in self._body.text().lower())


class HelpTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._worker = None
        self._asset = None
        self._build()

    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(12)

        # ── update card ──
        upd, uv = card("🔄 " + t("nav_help"))
        row = QHBoxLayout()
        check = QPushButton(t("upd_check"))
        check.setObjectName("Primary")
        check.clicked.connect(self._check)
        self.upd_status = QLabel(f"v{__version__} — {t('upd_hint')}")
        self.upd_status.setObjectName("Muted")
        self.upd_status.setWordWrap(True)
        row.addWidget(check)
        row.addWidget(self.upd_status, 1)
        uv.addLayout(row)
        self.install_btn = QPushButton("⬇ " + t("upd_download_install"))
        self.install_btn.setObjectName("Primary")
        self.install_btn.hide()
        self.install_btn.clicked.connect(self._download_install)
        uv.addWidget(self.install_btn)
        v.addWidget(upd)

        # ── search ──
        self.search = QLineEdit()
        self.search.setPlaceholderText("🔍 " + t("help_search"))
        self.search.textChanged.connect(self._filter)
        v.addWidget(self.search)

        # ── docs / faq / troubleshooting accordions ──
        self._accordion_items: list[tuple[str, _Acc]] = []
        self._add_section(v, t("help_docs"),
                          [(d["title"], d["body"], " ".join([d.get("keywords", ""), d["body"]]))
                           for d in DOCS])
        self._add_section(v, t("help_faq"),
                          [(f["q"], f["a"], f["q"] + f["a"]) for f in FAQ])
        for ts in TROUBLESHOOT:
            body = "\n".join(f"{i+1}. {s}" for i, s in enumerate(ts["steps"]))
            self._add_section(v, t("help_trouble"),
                              [(ts["title"], body, ts["title"] + body)])

        v.addStretch(1)
        # tour button
        tour = QPushButton("🎓 " + t("help_tour"))
        tour.setObjectName("Primary")
        tour.clicked.connect(lambda: self.main.start_tour(force=True))
        v.addWidget(tour)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    def _add_section(self, parent_lay, title: str, items):
        sec = QLabel(title)
        sec.setObjectName("H2")
        parent_lay.addWidget(sec)
        for t_title, t_body, t_all in items:
            acc = _Acc(t_title, t_body)
            parent_lay.addWidget(acc)
            self._accordion_items.append((t_all, acc))

    def _filter(self, text):
        for hay, acc in self._accordion_items:
            acc.setVisible(acc.matches(text))

    # ── updater (v3-compatible logic via netmon.updater) ──────────────────
    def _check(self):
        t = lambda k: tr(self.main.lang, k)
        self.upd_status.setText("⏳ …")
        class _W(QThread):
            done = Signal(object)
            failed = Signal(str)
            def run(self):
                try:
                    from netmon.updater import (_pick_asset, fetch_latest_release,
                                                is_newer)
                    rel = fetch_latest_release(DEFAULT_UPDATE_REPO, timeout=15)
                    asset = _pick_asset(rel)
                    if not asset:
                        self.failed.emit("no asset")
                        return
                    if not is_newer(rel.get("tag_name", ""), __version__):
                        self.done.emit({"up_to_date": True,
                                        "tag": rel.get("tag_name", "")})
                        return
                    self.done.emit({"up_to_date": False,
                                    "tag": rel.get("tag_name", ""),
                                    "url": asset["url"],
                                    "body": (rel.get("body") or "")[:300]})
                except Exception as exc:
                    self.failed.emit(str(exc))
        self._worker = _W()
        self._worker.done.connect(self._checked)
        self._worker.failed.connect(lambda e: self.upd_status.setText("❌ " + e))
        self._worker.start()

    def _checked(self, info):
        t = lambda k: tr(self.main.lang, k)
        if info.get("up_to_date"):
            self.upd_status.setText(f"✅ {t('upd_latest')} ({info.get('tag', '')})")
            return
        self._asset = info
        self.upd_status.setText(f"🆕 {t('upd_new')} {info.get('tag', '')}\n{info.get('body', '')}")
        self.install_btn.show()

    def _download_install(self):
        import os
        import subprocess
        import urllib.request
        t = lambda k: tr(self.main.lang, k)
        if not self._asset:
            return
        dest = os.path.join(os.environ.get("TEMP", "."),
                            f"NetworkMonitor-Setup-{self._asset.get('tag', 'new')}.exe")
        self.upd_status.setText("⬇ …")
        try:
            req = urllib.request.Request(self._asset["url"],
                                         headers={"User-Agent": "NetworkMonitor/4"})
            with urllib.request.urlopen(req, timeout=60) as r, open(dest, "wb") as fh:
                while True:
                    chunk = r.read(256 * 1024)
                    if not chunk:
                        break
                    fh.write(chunk)
        except Exception as exc:
            self.upd_status.setText("❌ " + str(exc))
            return
        if QMessageBox.question(self, t("app_title"),
                                t("upd_install_confirm")) == QMessageBox.Yes:
            subprocess.Popen(["cmd", "/c", dest, "/SILENT"])
