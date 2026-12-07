"""app4.tabs.tab_notifications — notification channels editor.

Same 5 channel kinds (Bale / Eitaa / Telegram+proxy / Webhook / Email),
edit-by-double-click, test-send and the live notification log. UI only —
sending happens in app4.notifier.
"""
from PySide6.QtCore import QThread, Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QHBoxLayout, QLineEdit, QListWidget,
    QListWidgetItem, QMessageBox, QPushButton, QTextEdit, QVBoxLayout,
    QWidget,
)

from app4 import notifier
from app4 import settings as settings_mod
from app4.strings import tr
from app4.ui_common import card, row_card, scroll_page

CHANNEL_ICONS = {"bale": "🟢", "eitaa": "🟠", "telegram": "🔵",
                 "webhook": "🔗", "email": "✉️"}
KINDS = ["bale", "eitaa", "telegram", "webhook", "email"]


class _SendTestWorker(QThread):
    """A test send is network I/O (SMTP/webhook timeouts) — never run it on
    the GUI thread; it used to freeze the window for seconds."""

    done = Signal(bool, str)

    def __init__(self, channel: dict, text: str, lang: str, parent=None):
        super().__init__(parent)
        self.channel, self.text, self.lang = channel, text, lang

    def run(self):
        try:
            notifier.send_text(self.channel, self.text, self.lang)
            self.done.emit(True, "OK")
        except notifier.NotifierError as exc:
            self.done.emit(False, str(exc))
        except Exception as exc:            # never let a sender crash the tab
            self.done.emit(False, f"{type(exc).__name__}: {exc}")


class NotificationsTab(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._build()
        self._refresh_list()

    # ── UI ────────────────────────────────────────────────────────────────
    def _build(self):
        t = lambda k: tr(self.main.lang, k)
        inner = QWidget()
        v = QVBoxLayout(inner)
        v.setContentsMargins(20, 20, 20, 20)
        v.setSpacing(14)

        c, cl = card(t("new_channel"))
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight)

        self.ch_kind = QComboBox()
        fa = getattr(self.main, "lang", "fa") == "fa"
        self.ch_kind.addItems([
            "Bale (بله)" if fa else "Bale",
            "Eitaa (ایتا)" if fa else "Eitaa",
            "Telegram", "Webhook", "Email (SMTP)"])
        self.ch_name = QLineEdit()
        self.ch_token = QLineEdit(); self.ch_token.setEchoMode(QLineEdit.Password)
        self.ch_chat = QLineEdit()
        self.ch_proxy = QLineEdit()
        self.ch_proxy.setPlaceholderText("socks5://127.0.0.1:1080")
        self.ch_url = QLineEdit()
        self.ch_url.setPlaceholderText("https://example.com/hook")
        self.ch_smtp = QLineEdit(); self.ch_smtp_port = QLineEdit("587")
        self.ch_user = QLineEdit()
        self.ch_pass = QLineEdit(); self.ch_pass.setEchoMode(QLineEdit.Password)
        self.ch_to = QLineEdit()
        self.ch_tls = QCheckBox(t("ch_smtp_tls"))

        self._form = form
        self._rows = [
            (self.ch_token, t("ch_token")), (self.ch_chat, t("ch_chat")),
            (self.ch_proxy, t("ch_proxy")), (self.ch_url, t("ch_url")),
            (self.ch_smtp, t("ch_smtp_host")), (self.ch_smtp_port, t("ch_smtp_port")),
            (self.ch_user, t("ch_smtp_user")), (self.ch_pass, t("ch_smtp_pass")),
            (self.ch_to, t("ch_smtp_to")), (self.ch_tls, t("ch_smtp_tls")),
        ]
        form.addRow(t("ch_type"), self.ch_kind)
        form.addRow(t("ch_name"), self.ch_name)
        for w, label in self._rows:
            form.addRow(label, w)
        cl.addLayout(form)

        btns = QHBoxLayout()
        add = QPushButton(t("add_channel"))
        add.setObjectName("Primary")
        add.clicked.connect(self._add)
        test = QPushButton(t("test_channel"))
        test.clicked.connect(self._test)
        del_btn = QPushButton(t("delete_channel"))
        del_btn.setObjectName("Danger")
        del_btn.clicked.connect(self._delete)
        btns.addWidget(add); btns.addWidget(test)
        btns.addStretch(1); btns.addWidget(del_btn)
        cl.addLayout(btns)
        self.ch_kind.currentIndexChanged.connect(self._kind_changed)
        self._kind_changed(0)
        v.addWidget(c)

        c2, cl2 = card(t("saved_channels"))
        self.ch_list = QListWidget()
        self.ch_list.itemDoubleClicked.connect(self._edit)
        cl2.addWidget(self.ch_list)
        v.addWidget(c2, 1)

        c3, cl3 = card(t("notif_log"))
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumHeight(150)
        cl3.addWidget(self.log_view)
        send_now = QPushButton("📤 " + t("send_status_now"))
        send_now.clicked.connect(self.main.send_status_now)
        cl3.addWidget(send_now)
        v.addWidget(c3)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.addWidget(scroll_page(inner))

    # ── form ↔ channel dicts ──────────────────────────────────────────────
    def _kind_changed(self, idx: int):
        visible = {0: ("token", "chat", "proxy"), 1: ("token", "chat", "proxy"),
                   2: ("token", "chat", "proxy"), 3: ("url",),
                   4: ("smtp", "smtp_port", "user", "pass", "to", "tls")}[idx]
        keys = ("token", "chat", "proxy", "url", "smtp", "smtp_port",
                "user", "pass", "to", "tls")
        for i, key in enumerate(keys, start=2):
            self._form.setRowVisible(i, key in visible)

    def _channel_from_form(self) -> dict | None:
        kind = KINDS[self.ch_kind.currentIndex()]
        ch = {"kind": kind,
              "name": self.ch_name.text().strip() or kind.title(),
              "enabled": True}
        if kind in ("bale", "eitaa", "telegram"):
            ch.update(token=self.ch_token.text().strip(),
                      chat=self.ch_chat.text().strip(),
                      proxy=self.ch_proxy.text().strip())
            if not ch["token"] or not ch["chat"]:
                return None
        elif kind == "webhook":
            ch["url"] = self.ch_url.text().strip()
            if not ch["url"]:
                return None
        else:
            ch.update(smtp_host=self.ch_smtp.text().strip(),
                      smtp_port=self.ch_smtp_port.text().strip() or "587",
                      smtp_user=self.ch_user.text().strip(),
                      smtp_pass=self.ch_pass.text(),
                      smtp_to=self.ch_to.text().strip(),
                      smtp_tls=self.ch_tls.isChecked())
            if not ch["smtp_host"] or not ch["smtp_to"]:
                return None
        return ch

    def _load_to_form(self, ch: dict):
        try:
            self.ch_kind.setCurrentIndex(KINDS.index(ch.get("kind", "bale")))
        except ValueError:
            self.ch_kind.setCurrentIndex(0)
        self.ch_name.setText(ch.get("name", ""))
        self.ch_token.setText(ch.get("token", ""))
        self.ch_chat.setText(str(ch.get("chat", "")))
        self.ch_proxy.setText(ch.get("proxy", ""))
        self.ch_url.setText(ch.get("url", ""))
        self.ch_smtp.setText(ch.get("smtp_host", ""))
        self.ch_smtp_port.setText(str(ch.get("smtp_port", "587")))
        self.ch_user.setText(ch.get("smtp_user", ""))
        self.ch_pass.setText(ch.get("smtp_pass", ""))
        self.ch_to.setText(ch.get("smtp_to", ""))
        self.ch_tls.setChecked(bool(ch.get("smtp_tls", True)))

    # ── actions ───────────────────────────────────────────────────────────
    def _save_channels(self):
        settings_mod.save_settings(self.main.settings)
        if self.main.engine:
            self.main.engine.set_channels(self.main.settings.get("channels", []))

    def _add(self):
        t = lambda k: tr(self.main.lang, k)
        ch = self._channel_from_form()
        if ch is None:
            QMessageBox.warning(self, t("app_title"), t("form_incomplete"))
            return
        self.main.settings.setdefault("channels", []).append(ch)
        self._save_channels()
        self._refresh_list()
        self.log(f"➕ {ch['name']} ({ch['kind']})")

    def _edit(self, item):
        row = self.ch_list.row(item)
        chs = self.main.settings.get("channels", [])
        if 0 <= row < len(chs):
            self._load_to_form(chs[row])

    def _delete(self):
        t = lambda k: tr(self.main.lang, k)
        row = self.ch_list.currentRow()
        chs = self.main.settings.get("channels", [])
        if row < 0 or row >= len(chs):
            QMessageBox.information(self, t("app_title"), t("pick_channel"))
            return
        removed = chs.pop(row)
        self._save_channels()
        self._refresh_list()
        self.log(f"🗑 {removed.get('name', '?')}")

    def _test(self):
        t = lambda k: tr(self.main.lang, k)
        row = self.ch_list.currentRow()
        chs = self.main.settings.get("channels", [])
        if row < 0 or row >= len(chs):
            QMessageBox.information(self, t("app_title"), t("pick_channel"))
            return
        ch = chs[row]
        if getattr(self, "_test_worker", None) and self._test_worker.isRunning():
            return
        name = ch.get("name", "?")
        self.log(f"🧪 {name} …")
        self._test_worker = _SendTestWorker(
            ch, f"🧪 {t('app_title')} — test", self.main.lang)
        self._test_worker.done.connect(
            lambda ok, msg: self.log(
                f"✅ {name} — {t('test_ok')}" if ok else f"❌ {name} — {msg[:200]}"))
        self._test_worker.start()

    def _refresh_list(self):
        self.ch_list.clear()
        for ch in self.main.settings.get("channels", []):
            icon = CHANNEL_ICONS.get(ch.get("kind"), "•")
            QListWidgetItem(f"{icon} {ch.get('name', '?')} — {ch.get('kind')}",
                            self.ch_list)

    def log(self, line: str):
        import datetime
        stamp = datetime.datetime.now().strftime("%H:%M:%S")
        self._lines = getattr(self, "_lines", [])
        self._lines.append(f"[{stamp}] {line}")
        self.log_view.setPlainText("\n".join(self._lines[-200:]))

    def log_results(self, results: list):
        for name, ok, detail in results:
            self.log(f"{'✅' if ok else '❌'} {name}: {detail}")
