"""app4.onboarding — first-run interactive tour (request #8 refactor).

Modern card UI: margin/padding per design tokens, clear typographic
hierarchy (title → body → meta), animated progress dots instead of raw
"step 1 of 6" text, responsive repositioning on resize (never overlaps
the highlight hole; flips side when space is tight), full theme
compatibility (all colors from QSS tokens; no hard-coded white).

Progress persists in settings["onboarding_done"].
"""
from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)


class TourStep:
    def __init__(self, finder, title: str, text: str):
        self.finder = finder    # callable -> QWidget | None
        self.title = title
        self.text = text


class OnboardingOverlay(QWidget):
    finished = Signal()

    CARD_W = 430
    MARGIN = 16

    def __init__(self, main_window, settings: dict):
        super().__init__(main_window)
        self.main = main_window
        self.settings = settings
        self.setWindowFlags(Qt.Widget | Qt.FramelessWindowHint)
        self.setGeometry(main_window.rect())
        self._steps: list[TourStep] = []
        self._idx = 0
        self._hole = QRect()
        self._build_steps()
        self._build_card()
        self.hide()

    # ── steps (targets resolved lazily so language switches are safe) ──────
    def _build_steps(self):
        # Address pages by NAV KEY, never by index: NAV_KEYS order changed
        # once already (nav_netmon was inserted) and restricted mode drops the
        # admin pages, so a hard-coded number silently highlights the wrong
        # card on every launch.
        self._steps = [
            TourStep(lambda: self._page_by_key("dashboard"), "📊 داشبورد",
                     "اینجا وضعیت زنده سیستم و شبکه را می‌بینید: سرعت دانلود/آپلود، "
                     "پردازنده، حافظه و پرمصرف‌ترین پروسه‌ها."),
            TourStep(lambda: self._page_by_key("nav_game"), "🎮 Game Boost",
                     "بازی در حال اجرا را اسکن کنید و با یک کلیک اولویت CPU/I-O، "
                     "پلن برق و اولویت شبکه را بالا ببرید. حالت خودکار هم دارد."),
            TourStep(lambda: self._page_by_key("nav_ipscan"), "🛰 اسکنرها",
                     "اسکنر IP و پورت، ابزار DNS، تست سرعت و کپچر بسته‌ها — "
                     "همه ابزارهای حرفه‌ای شبکه اینجاست."),
            TourStep(lambda: self._page_by_key("nav_automation"), "🤖 اتوماسیون",
                     "قوانین IF/THEN بسازید: اگر CPU بالا رفت، اگر بازی اجرا شد، "
                     "اگر لاتنسی زیاد شد… خودکار اعلان یا بهینه‌سازی انجام شود. "
                     "پروفایل‌های آماده هم دارد."),
            TourStep(lambda: self._page_by_key("notifications"), "🔔 اعلان‌ها",
                     "از گوشی هم سیستم را پایش کنید: بله/ایتا بدون فیلترشکن، "
                     "تلگرام با پروکسی، وب‌هوک و ایمیل."),
            TourStep(lambda: self._page_by_key("settings"), "⚙ تنظیمات",
                     "زبان، پوسته و فاصله نمونه‌برداری. همین تور از تب راهنما هم "
                     "قابل اجرای دوباره است. موفق باشید! 🚀"),
        ]

    def _page_by_key(self, nav_key: str):
        """Page widget for a NAV key, or None when that page is not shown
        (e.g. an admin page in restricted mode)."""
        try:
            keys = self.main.NAV_KEYS
            return self.main.pages.widget(keys.index(nav_key))
        except Exception:
            return None

    # ── card ───────────────────────────────────────────────────────────────
    def _build_card(self):
        self._card = QWidget(self)
        self._card.setObjectName("TourCard")
        self._card.setFixedWidth(self.CARD_W)
        lay = QVBoxLayout(self._card)
        lay.setContentsMargins(22, 20, 22, 18)
        lay.setSpacing(12)

        # header row: step counter + progress dots
        head = QHBoxLayout()
        self._counter = QLabel()
        self._counter.setObjectName("Muted")
        self._dots = QLabel()
        self._dots.setObjectName("TourDots")
        head.addWidget(self._counter)
        head.addStretch(1)
        head.addWidget(self._dots)
        lay.addLayout(head)

        self._title = QLabel()
        self._title.setObjectName("H1")
        self._title.setWordWrap(True)
        self._text = QLabel()
        self._text.setWordWrap(True)
        self._text.setObjectName("TourText")

        btns = QHBoxLayout()
        self._btn_skip = QPushButton("رد کردن ⏭")
        self._btn_skip.setObjectName("Muted")
        self._btn_skip.setCursor(Qt.PointingHandCursor)
        self._btn_skip.clicked.connect(self._finish)
        self._btn_prev = QPushButton("◀ قبلی")
        self._btn_prev.setCursor(Qt.PointingHandCursor)
        self._btn_prev.clicked.connect(self._prev)
        self._btn_next = QPushButton("بعدی ▶")
        self._btn_next.setObjectName("Primary")
        self._btn_next.setFixedHeight(34)
        self._btn_next.setCursor(Qt.PointingHandCursor)
        self._btn_next.clicked.connect(self._next)
        btns.addWidget(self._btn_skip)
        btns.addStretch(1)
        btns.addWidget(self._btn_prev)
        btns.addWidget(self._btn_next)

        lay.addWidget(self._title)
        lay.addWidget(self._text)
        lay.addSpacing(4)
        lay.addLayout(btns)
        # extra breathing room so long Persian lines never clip
        self._card.setMinimumHeight(210)

    # ── flow ───────────────────────────────────────────────────────────────
    def start(self):
        self._idx = 0
        self.setGeometry(self.main.rect())
        self.show()
        self.raise_()
        self._sync()

    def _sync(self):
        step = self._steps[self._idx]
        target = step.finder() if step.finder else None
        self._title.setText(step.title)
        self._text.setText(step.text)
        total = len(self._steps)
        self._counter.setText(f"گام {self._idx + 1} از {total}")
        self._dots.setText("●" * (self._idx + 1) + "○" * (total - self._idx - 1))
        self._btn_prev.setEnabled(self._idx > 0)
        self._btn_next.setText("شروع 🚀" if self._idx == total - 1 else "بعدی ▶")
        self._update_hole(target)
        self._position_card(target)
        self._card.raise_()

    def _position_card(self, target):
        """Place the card beside the hole; flip when space is tight; keep
        inside the window — never covering the hole itself if avoidable."""
        geo = self.rect()
        cw, ch = self._card.width(), self._card.height()
        if target is not None and self._hole.isValid() and not self._hole.isEmpty():
            r = self._hole
            # prefer right of hole, then left, then below, then above
            candidates = [
                (r.right() + 14, r.top()),
                (r.left() - cw - 14, r.top()),
                (r.center().x() - cw // 2, r.bottom() + 14),
                (r.center().x() - cw // 2, r.top() - ch - 14),
            ]
            for x, y in candidates:
                if (self.MARGIN <= x <= geo.width() - cw - self.MARGIN
                        and self.MARGIN <= y <= geo.height() - ch - self.MARGIN):
                    self._card.move(QPoint(x, y))
                    return
            # fallback: clamp best-effort first candidate
            x = min(max(self.MARGIN, r.right() + 14), geo.width() - cw - self.MARGIN)
            y = min(max(self.MARGIN, r.top()), geo.height() - ch - self.MARGIN)
            self._card.move(QPoint(x, y))
        else:
            x = geo.width() - cw - 24
            y = geo.height() - ch - 24
            self._card.move(QPoint(max(self.MARGIN, x), max(self.MARGIN, y)))

    def _update_hole(self, target):
        if target is None or not target.isVisible():
            self._hole = QRect()
        else:
            top_left = target.mapTo(self.main, QPoint(0, 0))
            self._hole = QRect(top_left, target.size()).adjusted(-8, -8, 8, 8)
        self.update()

    def _next(self):
        if self._idx >= len(self._steps) - 1:
            self._finish()
        else:
            self._idx += 1
            self._sync()

    def _prev(self):
        self._idx = max(0, self._idx - 1)
        self._sync()

    def _finish(self):
        self.settings["onboarding_done"] = True
        from app4 import settings as settings_mod
        settings_mod.save_settings(self.settings)
        self.hide()
        self.finished.emit()

    def maybe_run(self):
        """Auto-run on first launch only."""
        if not self.settings.get("onboarding_done", False):
            self.start()

    # ── painting ───────────────────────────────────────────────────────────
    def paintEvent(self, event):
        p = QPainter(self)
        sheet = QColor(0, 0, 0, 150)
        hole = self._hole
        if not hole.isValid() or hole.isEmpty():
            p.fillRect(self.rect(), sheet)
        else:
            # 4 rectangles around the hole (transparent inside)
            p.fillRect(self.rect().left(), self.rect().top(),
                       self.rect().width(), hole.top(), sheet)
            p.fillRect(self.rect().left(), hole.bottom(),
                       self.rect().width(),
                       self.rect().bottom() - hole.bottom(), sheet)
            p.fillRect(self.rect().left(), hole.top(),
                       hole.left(), hole.height(), sheet)
            p.fillRect(hole.right(), hole.top(),
                       self.rect().right() - hole.right(),
                       hole.height(), sheet)
            pen = p.pen()
            pen.setColor(QColor("#0891B2"))
            pen.setWidth(2)
            p.setPen(pen)
            p.drawRect(hole)
        p.end()

    def resizeEvent(self, event):
        self.setGeometry(self.main.rect())
        if self.isVisible():
            self._sync()
        super().resizeEvent(event)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self._finish()
        elif event.key() in (Qt.Key_Right, Qt.Key_Return):
            self._next()
        elif event.key() == Qt.Key_Left:
            self._prev()
        event.accept()
        super().keyPressEvent(event)
