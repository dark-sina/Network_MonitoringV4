"""
netmon.tabs.help
───────────────
Help tab: renders HELP_TEXT and implements the in-app help search.

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class HelpMixin:
    def _build_help(self):
        t = self.t_help
        t.grid_columnconfigure(0, weight=1)
        t.grid_rowconfigure(0, weight=1)

        hf = ctk.CTkFrame(t, fg_color="transparent")
        hf.grid(row=0, column=0, sticky="nsew", padx=10, pady=10)
        hf.grid_columnconfigure(0, weight=1)
        hf.grid_rowconfigure(2, weight=1)

        hdr = ctk.CTkFrame(hf, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew", pady=(0, 8))
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr,
            text=f"📖 راهنمای کاربر — NETWORK MONITOR v{APP_VERSION}",
            font=ctk.CTkFont(family=ui_family(), size=18, weight="bold"),
            text_color=NEON_CYAN,
        ).grid(row=0, column=0, sticky="w")
        self.btn_update_check = ctk.CTkButton(
            hdr,
            text="🔄 بررسی به‌روزرسانی",
            width=180,
            height=30,
            fg_color=NEON_GREEN,
            hover_color="#238636",
            text_color="#FFF",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=lambda: self._check_for_updates(True),
        )
        self.btn_update_check.grid(row=0, column=2, sticky="e", padx=(8, 0))
        ctk.CTkButton(
            hdr,
            text="🎓 نمایش دوباره تور آموزشی",
            width=190,
            height=30,
            fg_color=NEON_BLUE,
            hover_color="#1A60DD",
            text_color="#FFF",
            font=ctk.CTkFont(size=13, weight="bold"),
            command=self._start_tutorial,
        ).grid(row=0, column=1, sticky="e")

        # ── Search bar: find any word in the guide ────────────────────────
        sbar = ctk.CTkFrame(hf, fg_color="transparent")
        sbar.grid(row=1, column=0, sticky="ew", pady=(0, 10))
        sbar.grid_columnconfigure(0, weight=1)

        self.help_search_var = ctk.StringVar()
        self.help_search_var.trace_add("write", lambda *_: self._help_search(0))
        search_entry = ctk.CTkEntry(
            sbar,
            textvariable=self.help_search_var,
            placeholder_text="🔍 جستجو در راهنما…",
            height=32,
        )
        search_entry.grid(row=0, column=0, sticky="ew", padx=(0, 8))
        search_entry.bind("<Return>", lambda _e: self._help_search(0))

        self.btn_help_prev = ctk.CTkButton(
            sbar, text="▲", width=36, height=32,
            command=lambda: self._help_search(-1),
        )
        self.btn_help_prev.grid(row=0, column=1, padx=2)
        self.btn_help_next = ctk.CTkButton(
            sbar, text="▼", width=36, height=32,
            command=lambda: self._help_search(1),
        )
        self.btn_help_next.grid(row=0, column=2, padx=2)
        self.lbl_help_count = ctk.CTkLabel(
            sbar, text="", font=ctk.CTkFont(size=13, weight="bold"),
            text_color=TEXT_MUTED,
        )
        self.lbl_help_count.grid(row=0, column=3, padx=(8, 0))

        sf = ctk.CTkFrame(
            hf, fg_color=BG_CARD, corner_radius=12, border_width=1, border_color=BORDER
        )
        sf.grid(row=2, column=0, sticky="nsew")
        ht = ctk.CTkTextbox(
            sf, fg_color=BG_HEADER, font=(mono_family(), 14), text_color=TEXT_PRIMARY
        )
        ht.pack(fill="both", expand=True, padx=14, pady=14)
        ht.insert("0.0", HELP_TEXT)
        # Tk has no bidi engine, so every Persian line is right-justified
        # explicitly (the text stays logical, which keeps search working).
        self._help_rtl_lines = apply_rtl_paragraph_tags(ht, HELP_TEXT)
        ht.configure(state="disabled")
        # Search highlight style (bright yellow — readable in both themes).
        ht.tag_config("help_hl", background="#FFD84D", foreground="#111827")
        ht.tag_config(
            "help_hl_current",
            background="#00E5FF",
            foreground="#06222B",
        )
        self.help_textbox = ht
        self._help_matches: list = []
        self._help_idx = 0

    def _help_search(self, direction: int = 0):
        """Search the guide for the typed word(s).

        direction: 0 = new search (reset), 1 = next match, -1 = previous.
        All matches are highlighted; the current one is scrolled into view
        and shown with a different color.
        """
        ht = getattr(self, "help_textbox", None)
        if ht is None:
            return
        query = self.help_search_var.get().strip()
        ht.tag_remove("help_hl", "1.0", "end")
        ht.tag_remove("help_hl_current", "1.0", "end")
        if not query:
            self.lbl_help_count.configure(text="")
            return
        # Collect every match (case-insensitive).
        matches: list = []
        pos = "1.0"
        try:
            while True:
                pos = ht.search(query, pos, stopindex="end", nocase=True)
                if not pos:
                    break
                matches.append(pos)
                pos = ht.index(f"{pos}+{len(query)}c")
        except Exception:
            pass
        self._help_matches = matches
        if not matches:
            self.lbl_help_count.configure(text="موردی پیدا نشد")
            return
        # Highlight everything…
        for m in matches:
            ht.tag_add("help_hl", m, ht.index(f"{m}+{len(query)}c"))
        # …then move to the requested one.
        if direction == 0:
            self._help_idx = 0
        else:
            self._help_idx = (self._help_idx + direction) % len(matches)
        cur = matches[self._help_idx]
        ht.tag_add("help_hl_current", cur, ht.index(f"{cur}+{len(query)}c"))
        ht.see(cur)
        self.lbl_help_count.configure(
            text=f"{self._help_idx + 1} از {len(matches)}"
        )

    # ════════════════════════════════════════════════════════════════════════
    #  TAB 11 — QOS / GAME BOOST (Windows Only)
    # ════════════════════════════════════════════════════════════════════════
