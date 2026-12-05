"""
netmon.tabs.automation_tab
─────────────────────────
Automation tab: profile/rule editors and dialogs (UI layer over netmon.automation.AutomationEngine).

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class AutomationTabMixin:
    def _build_automation(self):
        """Rule/Profile engine UI for network automation."""
        t = self.t_auto
        t.grid_columnconfigure((0, 1), weight=1, uniform="auto")
        t.grid_rowconfigure(0, weight=1)

        # ── Profiles (left) ──
        left = self._card(t, row=0, col=0, padx=(8, 4), pady=8)
        left.grid_rowconfigure(2, weight=1)
        self._section_title(left, "\U0001f4e6 PROFILES", NEON_PURPLE, row=0)
        ctk.CTkLabel(
            left,
            text="One-click bundles: activate a whole set of settings at once",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=14, pady=(0, 6))
        self.auto_profiles_frame = ctk.CTkScrollableFrame(
            left, fg_color=BG_HEADER, corner_radius=8
        )
        self.auto_profiles_frame.grid(
            row=2, column=0, sticky="nsew", padx=12, pady=(4, 4)
        )
        self.auto_profiles_frame.grid_columnconfigure(0, weight=1)
        pbtns = ctk.CTkFrame(left, fg_color="transparent")
        pbtns.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 12))
        ctk.CTkButton(
            pbtns, text="\u2795 New Profile", height=30, fg_color=NEON_PURPLE,
            command=lambda: self._auto_edit_profile(None),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            pbtns, text="\u21a9 Revert All", height=30, fg_color=NEON_AMBER,
            command=self._auto_deactivate_all,
        ).pack(side="left")

        # ── Rules (right) ──
        right = self._card(t, row=0, col=1, padx=(4, 8), pady=8)
        right.grid_rowconfigure(2, weight=1)
        head = ctk.CTkFrame(right, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))
        head.grid_columnconfigure(0, weight=1)
        self._section_title_inline(head, "\u26a1 RULES", NEON_AMBER)
        self.auto_engine_var = ctk.BooleanVar(value=True)
        ctk.CTkSwitch(
            head, text="Engine ON", variable=self.auto_engine_var,
            command=self._auto_toggle_engine,
        ).pack(side="right")

        ctk.CTkLabel(
            right,
            text="IF this happens … THEN do that — automatically",
            font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED,
            anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=14, pady=(0, 6))
        self.auto_rules_frame = ctk.CTkScrollableFrame(
            right, fg_color=BG_HEADER, corner_radius=8
        )
        self.auto_rules_frame.grid(
            row=2, column=0, sticky="nsew", padx=12, pady=(4, 4)
        )
        self.auto_rules_frame.grid_columnconfigure(0, weight=1)

        rbtns = ctk.CTkFrame(right, fg_color="transparent")
        rbtns.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 4))
        ctk.CTkButton(
            rbtns, text="\u2795 New Rule", height=30, fg_color=NEON_AMBER,
            text_color="#000", command=lambda: self._auto_edit_rule(None),
        ).pack(side="left", padx=(0, 6))
        ctk.CTkButton(
            rbtns, text="\u27f3 Reload", height=30,
            command=self._auto_reload_from_disk,
        ).pack(side="left")

        self.auto_log = ctk.CTkTextbox(
            right, height=100, fg_color=BG_HEADER, font=(mono_family(), 12), text_color=NEON_GREEN
        )
        self.auto_log.grid(row=4, column=0, sticky="ew", padx=12, pady=(4, 12))

        self._refresh_automation_ui()

    def _refresh_automation_ui(self):
        """Rebuild profile and rule cards from automation engine state."""
        if not hasattr(self, "auto_profiles_frame"):
            return
        for w in self.auto_profiles_frame.winfo_children():
            w.destroy()
        for w in self.auto_rules_frame.winfo_children():
            w.destroy()

        for profile in self.automation.profiles:
            pid = profile.get("id", "")
            active = pid in self.automation._active_profiles
            f = ctk.CTkFrame(
                self.auto_profiles_frame, fg_color=BG_CARD, corner_radius=10,
                border_width=1, border_color=(NEON_GREEN if active else BORDER),
            )
            f.pack(fill="x", padx=4, pady=4)
            icon = "\U0001f7e2" if active else "\u26aa"
            ctk.CTkLabel(
                f,
                text=f"{icon} {profile.get('name', pid)}",
                font=ctk.CTkFont(size=14, weight="bold"),
                anchor="w",
            ).pack(fill="x", padx=10, pady=(8, 2))
            ctk.CTkLabel(
                f,
                text=profile.get("description", ""),
                font=ctk.CTkFont(size=12),
                text_color=TEXT_MUTED,
                anchor="w",
                wraplength=340,
            ).pack(fill="x", padx=10, pady=(0, 2))
            ctk.CTkLabel(
                f,
                text=self._auto_actions_summary(profile.get("actions", [])),
                font=ctk.CTkFont(family=mono_family(), size=11),
                text_color=NEON_CYAN,
                anchor="w",
                wraplength=340,
            ).pack(fill="x", padx=10, pady=(0, 6))
            btns = ctk.CTkFrame(f, fg_color="transparent")
            btns.pack(fill="x", padx=10, pady=(0, 8))
            ctk.CTkButton(
                btns, text="Activate", width=74, height=28, fg_color=NEON_GREEN, text_color="#000",
                command=lambda p=pid: self._auto_activate_profile(p),
            ).pack(side="left", padx=(0, 4))
            ctk.CTkButton(
                btns, text="Deactivate", width=84, height=28, fg_color=NEON_AMBER,
                command=lambda p=pid: self._auto_deactivate_profile(p),
            ).pack(side="left")
            ctk.CTkButton(
                btns, text="\u2715", width=30, height=28, fg_color="#EF4444",
                command=lambda p=pid: self._auto_delete_profile(p),
            ).pack(side="right")
            ctk.CTkButton(
                btns, text="\u270e Edit", width=64, height=28, fg_color=NEON_BLUE,
                command=lambda p=pid: self._auto_edit_profile(p),
            ).pack(side="right", padx=4)

        for rule in self.automation.rules:
            rid = rule.get("id", "")
            enabled = rule.get("enabled", False)
            trigger = rule.get("trigger", {})
            trig_desc = self._auto_trigger_summary(trigger)
            last = self.automation.last_fired.get(rid)
            last_txt = (
                datetime.datetime.fromtimestamp(last).strftime("%H:%M:%S") if last else "never"
            )

            f = ctk.CTkFrame(
                self.auto_rules_frame, fg_color=BG_CARD, corner_radius=10,
                border_width=1, border_color=(NEON_GREEN if enabled else BORDER),
            )
            f.pack(fill="x", padx=4, pady=4)
            top = ctk.CTkFrame(f, fg_color="transparent")
            top.pack(fill="x", padx=10, pady=(8, 2))
            ctk.CTkLabel(
                top,
                text=rule.get("name", rid),
                font=ctk.CTkFont(size=14, weight="bold"),
                anchor="w",
            ).pack(side="left")
            sw_var = ctk.BooleanVar(value=enabled)
            ctk.CTkSwitch(
                top, text="", variable=sw_var, width=40,
                command=lambda r=rid, v=sw_var: self._auto_toggle_rule(r, v.get()),
            ).pack(side="right")
            ctk.CTkLabel(
                f,
                text=f"Trigger: {trig_desc}",
                font=ctk.CTkFont(size=12),
                text_color=TEXT_MUTED,
                anchor="w",
                wraplength=340,
            ).pack(fill="x", padx=10)
            ctk.CTkLabel(
                f,
                text=f"Do: {self._auto_actions_summary(rule.get('actions', []))}",
                font=ctk.CTkFont(family=mono_family(), size=11),
                text_color=NEON_CYAN,
                anchor="w",
                wraplength=340,
            ).pack(fill="x", padx=10, pady=(2, 0))
            ctk.CTkLabel(
                f,
                text=f"cooldown {rule.get('cooldown_sec', 30)}s  \u2022  last fired: {last_txt}",
                font=ctk.CTkFont(size=11),
                text_color=TEXT_MUTED,
                anchor="w",
            ).pack(fill="x", padx=10, pady=(2, 4))
            rb = ctk.CTkFrame(f, fg_color="transparent")
            rb.pack(fill="x", padx=10, pady=(0, 8))
            ctk.CTkButton(
                rb, text="\U0001f9ea Test Run", width=90, height=26, fg_color=NEON_GREEN,
                text_color="#000", command=lambda r=rid: self._auto_test_rule(r),
            ).pack(side="left")
            ctk.CTkButton(
                rb, text="\u2715", width=30, height=26, fg_color="#EF4444",
                command=lambda r=rid: self._auto_delete_rule(r),
            ).pack(side="right")
            ctk.CTkButton(
                rb, text="\u270e Edit", width=64, height=26, fg_color=NEON_BLUE,
                command=lambda r=rid: self._auto_edit_rule(r),
            ).pack(side="right", padx=4)

    @staticmethod
    def _auto_actions_summary(actions: list[dict]) -> str:
        if not actions:
            return "(no actions)"
        parts = []
        for a in actions:
            t = a.get("type", "?")
            if t == "power_plan":
                parts.append(f"power:{a.get('plan', '?')}")
            elif t == "set_dns":
                parts.append(f"dns:{a.get('primary', '?')}")
            elif t == "io_priority":
                parts.append(f"io:{a.get('level', 'High')}")
            elif t == "proc_priority":
                parts.append(f"cpu:{a.get('level', 'High')}")
            elif t in ("activate_profile", "deactivate_profile"):
                parts.append(f"{t.split('_')[0]}:{a.get('profile_id', '?')}")
            else:
                parts.append(t)
        return " \u2192 ".join(parts)

    @staticmethod
    def _auto_trigger_summary(trigger: dict) -> str:
        t = trigger.get("type", "?")
        if t in ("ping_above", "ping_below"):
            sign = ">" if t == "ping_above" else "<"
            return f"ping {trigger.get('host', '?')} {sign} {trigger.get('threshold_ms', '?')}ms"
        if t == "packet_loss_above":
            return f"loss {trigger.get('host', '?')} > {trigger.get('threshold_pct', '?')}%"
        if t in ("bandwidth_above", "bandwidth_below"):
            sign = ">" if t == "bandwidth_above" else "<"
            return f"{trigger.get('direction', 'down')}link {sign} {trigger.get('threshold_mbps', '?')} Mbps"
        if t in ("app_running", "app_not_running"):
            who = trigger.get("process_name") or trigger.get("exe_path") or "?"
            return f"{t.replace('_', ' ')}: {os.path.basename(str(who))}"
        if t == "cpu_above":
            return f"CPU > {trigger.get('threshold_pct', '?')}%"
        if t == "time_range":
            return f"time {trigger.get('start', '?')} \u2192 {trigger.get('end', '?')}"
        return t

    # ── editor dialogs ───────────────────────────────────────────────────
    _AUTO_TRIGGER_TYPES = [
        ("ping_above", "📡 Ping is above … ms"),
        ("ping_below", "📡 Ping is below … ms"),
        ("packet_loss_above", "📉 Packet loss above … %"),
        ("bandwidth_above", "🚀 Speed is above … Mbps"),
        ("bandwidth_below", "🐢 Speed is below … Mbps"),
        ("app_running", "🟢 A program is running"),
        ("app_not_running", "⚫ A program is not running"),
        ("cpu_above", "🔥 CPU usage above … %"),
        ("time_range", "🕐 Inside a time range"),
    ]
    _AUTO_ACTION_TYPES = [
        ("power_plan", "🔋 Change power plan"),
        ("ram_trim", "🧹 Free RAM (trim)"),
        ("set_dns", "🌐 Set DNS servers"),
        ("flush_dns", "♻️ Flush DNS cache"),
        ("io_priority", "💾 Set I/O priority"),
        ("proc_priority", "⚙️ Set CPU priority"),
        ("fw_add_rule", "🛡️ Add firewall rule"),
        ("fw_remove_rule", "🗑️ Remove firewall rule"),
        ("fw_block_port", "🚫 Block a port"),
        ("fw_allow_port", "✅ Allow a port"),
        ("activate_profile", "▶ Activate a profile"),
        ("deactivate_profile", "⏹ Deactivate a profile"),
        ("notify", "🔔 Show a notification"),
    ]

    def _auto_row_label(self, parent, text):
        ctk.CTkLabel(
            parent, text=text, font=ctk.CTkFont(size=12), text_color=TEXT_MUTED,
            anchor="w",
        ).pack(anchor="w", padx=4, pady=(6, 2))

    def _auto_action_row(self, parent, action: dict | None,
                         profiles: list[dict],
                         on_remove=None) -> dict:
        """One row of the actions builder. Returns {type_var, refs, frame}."""
        fr = ctk.CTkFrame(parent, fg_color=BG_HEADER, corner_radius=8)
        fr.pack(fill="x", padx=4, pady=3)
        fr.grid_columnconfigure(1, weight=1)
        raw_type = (action or {}).get("type", "power_plan")
        type_label = next(
            (lbl for k, lbl in self._AUTO_ACTION_TYPES if k == raw_type),
            self._AUTO_ACTION_TYPES[0][1],
        )
        type_var = ctk.StringVar(value=type_label)
        row: dict = {"frame": fr, "type_var": type_var, "refs": {}}

        def rebuild(*_args, act: dict | None = None):
            for w in fields.winfo_children():
                w.destroy()
            row["refs"].clear()
            cur = act or {}
            t = next(
                (k for k, lbl in self._AUTO_ACTION_TYPES if lbl == type_var.get()),
                type_var.get(),
            )

            def fentry(key, default, width=150):
                e = ctk.CTkEntry(fields, height=28, width=width)
                e.insert(0, str(default))
                e.pack(side="left", padx=(4, 6))
                row["refs"][key] = e

            def fcombo(key, values, default):
                v = ctk.StringVar(value=str(default))
                ctk.CTkComboBox(
                    fields, variable=v, values=values, height=28, width=120
                ).pack(side="left", padx=(4, 6))
                row["refs"][key] = v

            if t == "power_plan":
                self._auto_row_label(fields, "Plan")
                fcombo("plan", ["High Performance", "Balanced", "Ultimate Performance", "Power saver"],
                       cur.get("plan", "High Performance"))
            elif t == "set_dns":
                self._auto_row_label(fields, "Primary / Secondary")
                fentry("primary", cur.get("primary", "1.1.1.1"), 130)
                fentry("secondary", cur.get("secondary", ""), 130)
            elif t in ("io_priority", "proc_priority"):
                self._auto_row_label(fields, "Level + program (.exe path — empty = all managed)")
                fcombo("level", ["High", "Normal", "Low"], cur.get("level", "High"))
                fentry("exe_path", cur.get("exe_path", ""), 170)
            elif t in ("activate_profile", "deactivate_profile"):
                self._auto_row_label(fields, "Profile")
                names = [p.get("id", "?") for p in profiles] or [""]
                fcombo("profile_id", names, cur.get("profile_id", names[0]))
            elif t == "notify":
                self._auto_row_label(fields, "Message")
                fentry("message", cur.get("message", "Automation rule triggered"), 220)
            elif t == "fw_add_rule":
                self._auto_row_label(fields, "Rule name / Port / Protocol / Direction / Action")
                fentry("rule_name", cur.get("rule_name", "NetMon_Rule_"), 150)
                fentry("port", cur.get("port", "445"), 60)
                fcombo("protocol", ["tcp", "udp", "both"], cur.get("protocol", "tcp"))
                fcombo("direction", ["in", "out"], cur.get("direction", "out"))
                fcombo("action", ["block", "allow"], cur.get("action", "block"))
            elif t == "fw_remove_rule":
                self._auto_row_label(fields, "Rule name to remove")
                fentry("rule_name", cur.get("rule_name", "NetMon_Rule_"), 180)
            elif t == "fw_block_port":
                self._auto_row_label(fields, "Port / Protocol / Direction")
                fentry("port", cur.get("port", "445"), 60)
                fcombo("protocol", ["tcp", "udp", "both"], cur.get("protocol", "tcp"))
                fcombo("direction", ["in", "out"], cur.get("direction", "out"))
            elif t == "fw_allow_port":
                self._auto_row_label(fields, "Port / Protocol / Direction")
                fentry("port", cur.get("port", "80"), 60)
                fcombo("protocol", ["tcp", "udp", "both"], cur.get("protocol", "tcp"))
                fcombo("direction", ["in", "out"], cur.get("direction", "in"))
            # ram_trim / flush_dns need no fields

        combo = ctk.CTkComboBox(
            fr,
            variable=type_var,
            values=[t for t, _ in self._AUTO_ACTION_TYPES],
            width=210,
            height=28,
            command=rebuild,
        )
        combo.grid(row=0, column=0, padx=(6, 2), pady=6)
        # Rebuild on ANY change to the type (user picks it or it is set
        # programmatically) so the fields always match the selected type.
        type_var.trace_add("write", rebuild)
        fields = ctk.CTkFrame(fr, fg_color="transparent")
        fields.grid(row=0, column=1, sticky="ew", padx=4, pady=6)
        def remove_row():
            try:
                row["frame"].destroy()
            except Exception:
                pass
            if on_remove is not None:
                try:
                    on_remove(row)
                except Exception:
                    pass

        ctk.CTkButton(
            fr, text="\u2715", width=28, height=26, fg_color="#EF4444",
            command=remove_row,
        ).grid(row=0, column=2, padx=6, pady=6)
        rebuild(act=action)
        return row

    def _auto_json_dialog(self, title: str, fields: list[tuple[str, str, str]]):
        """Modal editor. fields = [(key, label, initial_value)]. Returns dict|None."""
        win = ctk.CTkToplevel(self)
        win.title(title)
        win.geometry("620x560")
        win.transient(self)
        win.grab_set()
        result: dict = {}
        widgets: dict[str, object] = {}

        ctk.CTkLabel(
            win, text=title, font=ctk.CTkFont(size=16, weight="bold")
        ).pack(anchor="w", padx=16, pady=(14, 8))

        for key, label, initial in fields:
            ctk.CTkLabel(win, text=label, font=ctk.CTkFont(size=12),
                         text_color=TEXT_MUTED).pack(anchor="w", padx=16)
            if "\n" in initial or key in ("actions", "revert_actions", "trigger"):
                box = ctk.CTkTextbox(win, height=110, font=(mono_family(), 12))
                box.insert("1.0", initial)
                box.pack(fill="x", padx=16, pady=(2, 8))
                widgets[key] = box
            else:
                ent = ctk.CTkEntry(win, height=32)
                ent.insert(0, initial)
                ent.pack(fill="x", padx=16, pady=(2, 8))
                widgets[key] = ent

        ctk.CTkLabel(
            win,
            text=("Trigger types: ping_above, ping_below, packet_loss_above, bandwidth_above,\n"
                  "bandwidth_below, app_running, app_not_running, cpu_above, time_range\n"
                  "Action types: power_plan, ram_trim, set_dns, flush_dns, io_priority,\n"
                  "proc_priority, activate_profile, deactivate_profile, notify,\n"
                  "fw_add_rule, fw_remove_rule, fw_block_port, fw_allow_port"),
            font=ctk.CTkFont(family=mono_family(), size=11),
            text_color=TEXT_MUTED,
            justify="left",
        ).pack(anchor="w", padx=16, pady=(0, 8))

        state = {"ok": False}

        def on_save():
            for key, widget in widgets.items():
                raw = (
                    widget.get("1.0", "end").strip()
                    if isinstance(widget, ctk.CTkTextbox)
                    else widget.get().strip()
                )
                if key in ("actions", "revert_actions", "trigger"):
                    try:
                        result[key] = json.loads(raw or ("[]" if key != "trigger" else "{}"))
                    except Exception as exc:
                        messagebox.showerror("Invalid JSON", f"{key}: {exc}", parent=win)
                        return
                else:
                    result[key] = raw
            state["ok"] = True
            win.destroy()

        btns = ctk.CTkFrame(win, fg_color="transparent")
        btns.pack(fill="x", padx=16, pady=(4, 14))
        ctk.CTkButton(btns, text="Save", width=100, height=34, fg_color=NEON_GREEN,
                      text_color="#000", command=on_save).pack(side="left")
        ctk.CTkButton(btns, text="Cancel", width=100, height=34, fg_color=NEON_AMBER,
                      command=win.destroy).pack(side="left", padx=8)

        self.wait_window(win)
        return result if state["ok"] else None

    def _auto_edit_profile(self, profile_id: str | None):
        profile = self.automation.get_profile(profile_id) if profile_id else None
        data = self._auto_profile_dialog(profile)
        if not data:
            return
        self._auto_save_profile_from_data(profile, data)

    def _auto_profile_dialog(self, profile: dict | None) -> dict | None:
        """User-friendly profile editor: name + description + a visual actions
        builder (and revert actions) — no JSON typing needed."""
        is_new = profile is None
        win = ctk.CTkToplevel(self)
        win.title("New Profile" if is_new else "Edit Profile")
        win.geometry("680x640")
        win.minsize(560, 420)
        win.transient(self)
        win.grab_set()
        body = ctk.CTkScrollableFrame(win, fg_color=BG_CARD, corner_radius=10)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        body.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(body, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr, text=win.title(), font=ctk.CTkFont(size=16, weight="bold"),
            text_color=NEON_PURPLE,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            hdr, text="\u2699 JSON", width=90, height=28, fg_color=BG_SIDEBAR,
            text_color=TEXT_MUTED, font=ctk.CTkFont(size=12),
            command=lambda: self._auto_profile_dialog_advanced(win, profile),
        ).grid(row=0, column=1, sticky="e")

        cur = profile or {}
        ridx = [1]

        def row(label, widget, value=None):
            ctk.CTkLabel(
                body, text=label, font=ctk.CTkFont(size=12), text_color=TEXT_MUTED,
                anchor="w",
            ).grid(row=ridx[0], column=0, sticky="w", pady=(8, 2))
            ridx[0] += 1
            if value is not None:
                widget.insert(0, str(value))
            widget.grid(row=ridx[0], column=0, sticky="ew", pady=(0, 2))
            ridx[0] += 1
            return widget

        name_entry = row("Profile name", ctk.CTkEntry(body, height=32), cur.get("name", ""))
        desc_entry = row("Description (what it does)", ctk.CTkEntry(body, height=32),
                         cur.get("description", ""))

        def actions_section(title: str, color, items: list) -> list[dict]:
            ctk.CTkLabel(
                body, text=title, font=ctk.CTkFont(size=13, weight="bold"),
                text_color=color, anchor="w",
            ).grid(row=ridx[0], column=0, sticky="w", pady=(14, 2))
            ridx[0] += 1
            frame = ctk.CTkFrame(body, fg_color="transparent")
            frame.grid(row=ridx[0], column=0, sticky="ew")
            ridx[0] += 1
            rows: list[dict] = []
            for a in items or []:
                rows.append(self._auto_action_row(
                    frame, a, self.automation.profiles,
                    on_remove=lambda r, rows=rows: rows.remove(r),
                ))
            ctk.CTkButton(
                body, text="\u2795 Add action", height=30, fg_color=color,
                text_color="#000",
                command=lambda rows=rows, frame=frame: rows.append(
                    self._auto_action_row(
                        frame, None, self.automation.profiles,
                        on_remove=lambda r, rows=rows: rows.remove(r),
                    )
                ),
            ).grid(row=ridx[0], column=0, sticky="w", pady=(2, 4))
            ridx[0] += 1
            return rows

        action_rows = actions_section("\U0001f527 ACTIONS — applied when activated",
                                      NEON_GREEN, cur.get("actions", []))
        revert_rows = actions_section("\U0001f504 REVERT ACTIONS — applied when deactivated",
                                      NEON_AMBER, cur.get("revert_actions", []))

        def collect(rows) -> list:
            out = []
            for r in rows:
                if not r["frame"].winfo_exists():
                    continue
                a = {"type": next(
                    (k for k, lbl in self._AUTO_ACTION_TYPES
                     if lbl == r["type_var"].get()),
                    r["type_var"].get(),
                )}
                for k, v in r["refs"].items():
                    if isinstance(v, ctk.StringVar):
                        val = v.get()
                        if val:
                            a[k] = val
                    else:
                        val = v.get().strip()
                        if val:
                            a[k] = val
                if a.get("type") in ("io_priority", "proc_priority") and not a.get("exe_path"):
                    a.pop("exe_path", None)
                out.append(a)
            return out

        result: list = []

        def on_save():
            result.append({
                "name": name_entry.get().strip(),
                "description": desc_entry.get().strip(),
                "actions": collect(action_rows),
                "revert_actions": collect(revert_rows),
            })
            win.destroy()

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=ridx[0], column=0, sticky="e", pady=(10, 2))
        ridx[0] += 1
        ctk.CTkButton(btns, text="Cancel", width=100, height=34, fg_color=BG_SIDEBAR,
                      command=win.destroy).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Save Profile", width=120, height=34, fg_color=NEON_PURPLE,
                      text_color="#FFF", command=on_save).pack(side="left", padx=6)
        self.wait_window(win)
        return result[0] if result else None

    def _auto_profile_dialog_advanced(self, win, profile):
        """Switch the structured profile editor to the raw-JSON editor."""
        try:
            win.destroy()
        except Exception:
            pass
        data = self._auto_json_dialog(
            "Edit Profile (JSON)" if profile else "New Profile (JSON)",
            [
                ("name", "Name", (profile or {}).get("name", "")),
                ("description", "Description", (profile or {}).get("description", "")),
                ("actions", "Actions (JSON list)",
                 json.dumps((profile or {}).get("actions", []), indent=2, ensure_ascii=False)),
                ("revert_actions", "Revert actions (JSON list)",
                 json.dumps((profile or {}).get("revert_actions", []), indent=2, ensure_ascii=False)),
            ],
        )
        if data:
            self._auto_save_profile_from_data(profile, data)

    def _auto_save_profile_from_data(self, profile: dict | None, data: dict):
        new_profile = {
            "id": (profile or {}).get("id") or self.automation._slug(data.get("name", ""), "profile"),
            "name": data.get("name") or "Untitled profile",
            "description": data.get("description", ""),
            "actions": data.get("actions") or [],
            "revert_actions": data.get("revert_actions") or [],
        }
        self.automation.upsert_profile(new_profile, original_id=(profile or {}).get("id"))
        self._automation_log(f"\U0001f4be Profile saved: {new_profile['name']}")
        self._refresh_automation_ui()

    def _auto_delete_profile(self, profile_id: str):
        if not messagebox.askyesno("Delete Profile", f"Delete profile '{profile_id}'?"):
            return
        self.automation.delete_profile(profile_id)
        self._automation_log(f"\U0001f5d1 Profile deleted: {profile_id}")
        self._refresh_automation_ui()

    def _auto_edit_rule(self, rule_id: str | None):
        rule = next((r for r in self.automation.rules if r.get("id") == rule_id), None) if rule_id else None
        data = self._auto_rule_dialog(rule)
        if not data:
            return
        self._auto_save_rule_from_data(rule, data)

    def _auto_rule_dialog(self, rule: dict | None) -> dict | None:
        """User-friendly rule editor: pick a trigger from a dropdown, fill in
        the fields that apply, and build actions with a visual builder — no
        JSON typing needed."""
        is_new = rule is None
        win = ctk.CTkToplevel(self)
        win.title("New Rule" if is_new else "Edit Rule")
        win.geometry("680x640")
        win.minsize(560, 420)
        win.transient(self)
        win.grab_set()
        body = ctk.CTkScrollableFrame(win, fg_color=BG_CARD, corner_radius=10)
        body.pack(fill="both", expand=True, padx=12, pady=12)
        body.grid_columnconfigure(0, weight=1)

        hdr = ctk.CTkFrame(body, fg_color="transparent")
        hdr.grid(row=0, column=0, sticky="ew")
        hdr.grid_columnconfigure(0, weight=1)
        ctk.CTkLabel(
            hdr, text=win.title(), font=ctk.CTkFont(size=16, weight="bold"),
            text_color=NEON_AMBER,
        ).grid(row=0, column=0, sticky="w")
        ctk.CTkButton(
            hdr, text="\u2699 JSON", width=90, height=28, fg_color=BG_SIDEBAR,
            text_color=TEXT_MUTED, font=ctk.CTkFont(size=12),
            command=lambda: self._auto_rule_dialog_advanced(win, rule),
        ).grid(row=0, column=1, sticky="e")

        cur = rule or {}
        ridx = [1]

        def row(label, widget, value=None):
            ctk.CTkLabel(
                body, text=label, font=ctk.CTkFont(size=12), text_color=TEXT_MUTED,
                anchor="w",
            ).grid(row=ridx[0], column=0, sticky="w", pady=(8, 2))
            ridx[0] += 1
            if value is not None:
                widget.insert(0, str(value))
            widget.grid(row=ridx[0], column=0, sticky="ew", pady=(0, 2))
            ridx[0] += 1
            return widget

        name_entry = row("Rule name", ctk.CTkEntry(body, height=32), cur.get("name", ""))
        cd_entry = row("Wait between runs (seconds, min 5)",
                       ctk.CTkEntry(body, height=32), cur.get("cooldown_sec", 30))

        # ── Trigger ──
        ctk.CTkLabel(
            body, text="\u26a1 WHEN — the condition to check",
            font=ctk.CTkFont(size=13, weight="bold"), text_color=NEON_GREEN,
            anchor="w",
        ).grid(row=ridx[0], column=0, sticky="w", pady=(14, 2))
        ridx[0] += 1
        trig = cur.get("trigger") or {}
        trig_type = trig.get("type", "ping_above")
        trig_label = next(
            (lbl for k, lbl in self._AUTO_TRIGGER_TYPES if k == trig_type),
            self._AUTO_TRIGGER_TYPES[0][1],
        )
        ttype_var = ctk.StringVar(value=trig_label)
        ctk.CTkComboBox(
            body, variable=ttype_var,
            values=[t for _, t in self._AUTO_TRIGGER_TYPES],
            height=32,
        ).grid(row=ridx[0], column=0, sticky="ew", pady=(0, 4))
        ridx[0] += 1
        trig_fields = ctk.CTkFrame(body, fg_color="transparent")
        trig_fields.grid(row=ridx[0], column=0, sticky="ew")
        trig_fields.grid_columnconfigure(0, weight=1)
        ridx[0] += 1
        trig_refs: dict = {}

        def rebuild_trigger(*_args):
            for w in trig_fields.winfo_children():
                w.destroy()
            trig_refs.clear()
            key = ttype_var.get()
            atype = next((k for k, lbl in self._AUTO_TRIGGER_TYPES if lbl == key), "ping_above")
            trig_refs["type"] = atype

            def fentry(label, k, default, width=170):
                fr = ctk.CTkFrame(trig_fields, fg_color="transparent")
                fr.pack(fill="x", padx=4, pady=3)
                ctk.CTkLabel(
                    fr, text=label, font=ctk.CTkFont(size=12),
                    text_color=TEXT_MUTED, width=170, anchor="w",
                ).pack(side="left")
                e = ctk.CTkEntry(fr, height=28, width=width)
                e.insert(0, str(default))
                e.pack(side="right", fill="x", expand=True, padx=(6, 0))
                trig_refs[k] = e

            if atype in ("ping_above", "ping_below"):
                fentry("Host / IP", "host", trig.get("host", "1.1.1.1"))
                fentry("Threshold (ms)", "threshold_ms", trig.get("threshold_ms", 120))
                fentry("Hold for (seconds)", "hold_sec", trig.get("hold_sec", 15))
            elif atype == "packet_loss_above":
                fentry("Host / IP", "host", trig.get("host", "1.1.1.1"))
                fentry("Loss above (%)", "threshold_pct", trig.get("threshold_pct", 20))
                fentry("Hold for (seconds)", "hold_sec", trig.get("hold_sec", 0))
            elif atype in ("bandwidth_above", "bandwidth_below"):
                fr = ctk.CTkFrame(trig_fields, fg_color="transparent")
                fr.pack(fill="x", padx=4, pady=3)
                ctk.CTkLabel(
                    fr, text="Direction", font=ctk.CTkFont(size=12),
                    text_color=TEXT_MUTED, width=170, anchor="w",
                ).pack(side="left")
                dvar = ctk.StringVar(
                    value="Down" if trig.get("direction", "down") == "down" else "Up"
                )
                ctk.CTkComboBox(fr, variable=dvar, values=["Down", "Up"], height=28, width=120).pack(side="right")
                trig_refs["direction"] = dvar
                fentry("Threshold (Mbps)", "threshold_mbps", trig.get("threshold_mbps", 5))
                fentry("Hold for (seconds)", "hold_sec", trig.get("hold_sec", 5))
            elif atype in ("app_running", "app_not_running"):
                fentry("Program (.exe path or name)", "process_name",
                       trig.get("process_name") or trig.get("exe_path") or "")
                fentry("Hold for (seconds)", "hold_sec", trig.get("hold_sec", 0))
            elif atype == "cpu_above":
                fentry("CPU above (%)", "threshold_pct", trig.get("threshold_pct", 85))
                fentry("Hold for (seconds)", "hold_sec", trig.get("hold_sec", 10))
            elif atype == "time_range":
                fentry("Start (HH:MM)", "start", trig.get("start", "22:00"))
                fentry("End (HH:MM)", "end", trig.get("end", "06:00"))

        # ── Actions ──
        ctk.CTkLabel(
            body, text="\U0001f527 THEN — what to do",
            font=ctk.CTkFont(size=13, weight="bold"), text_color=NEON_CYAN,
            anchor="w",
        ).grid(row=ridx[0], column=0, sticky="w", pady=(14, 2))
        ridx[0] += 1
        act_frame = ctk.CTkFrame(body, fg_color="transparent")
        act_frame.grid(row=ridx[0], column=0, sticky="ew")
        ridx[0] += 1
        action_rows: list[dict] = []
        for a in cur.get("actions", []) or []:
            action_rows.append(self._auto_action_row(
                act_frame, a, self.automation.profiles,
                on_remove=lambda r, rows=action_rows: rows.remove(r),
            ))
        ctk.CTkButton(
            body, text="\u2795 Add action", height=30, fg_color=NEON_GREEN,
            text_color="#000",
            command=lambda: action_rows.append(self._auto_action_row(
                act_frame, None, self.automation.profiles,
                on_remove=lambda r, rows=action_rows: rows.remove(r),
            )),
        ).grid(row=ridx[0], column=0, sticky="w", pady=(2, 4))
        ridx[0] += 1

        ttype_var.trace_add("write", rebuild_trigger)
        rebuild_trigger()
        result: list = []

        def collect_trigger() -> dict:
            out: dict = {}
            for k, v in trig_refs.items():
                if k == "type":
                    out["type"] = v
                elif isinstance(v, ctk.StringVar):
                    out[k] = v.get()
                else:
                    txt = v.get().strip()
                    if not txt:
                        continue
                    if k in ("threshold_ms", "threshold_pct", "threshold_mbps", "hold_sec"):
                        try:
                            out[k] = float(txt)
                        except ValueError:
                            pass
                    else:
                        out[k] = txt
            if "direction" in out:
                out["direction"] = "down" if out["direction"] == "Down" else "up"
            return out

        def collect_actions() -> list:
            out = []
            for r in action_rows:
                if not r["frame"].winfo_exists():
                    continue
                a = {"type": next(
                    (k for k, lbl in self._AUTO_ACTION_TYPES
                     if lbl == r["type_var"].get()),
                    r["type_var"].get(),
                )}
                for k, v in r["refs"].items():
                    if isinstance(v, ctk.StringVar):
                        val = v.get()
                        if val:
                            a[k] = val
                    else:
                        val = v.get().strip()
                        if val:
                            a[k] = val
                if a.get("type") in ("io_priority", "proc_priority") and not a.get("exe_path"):
                    a.pop("exe_path", None)
                out.append(a)
            return out

        def on_save():
            result.append({
                "name": name_entry.get().strip(),
                "cooldown_sec": cd_entry.get().strip(),
                "trigger": collect_trigger(),
                "actions": collect_actions(),
            })
            win.destroy()

        btns = ctk.CTkFrame(body, fg_color="transparent")
        btns.grid(row=ridx[0], column=0, sticky="e", pady=(10, 2))
        ridx[0] += 1
        ctk.CTkButton(btns, text="Cancel", width=100, height=34, fg_color=BG_SIDEBAR,
                      command=win.destroy).pack(side="left", padx=6)
        ctk.CTkButton(btns, text="Save Rule", width=120, height=34, fg_color=NEON_GREEN,
                      text_color="#000", command=on_save).pack(side="left", padx=6)
        self.wait_window(win)
        return result[0] if result else None

    def _auto_rule_dialog_advanced(self, win, rule):
        """Switch the structured rule editor to the raw-JSON editor."""
        try:
            win.destroy()
        except Exception:
            pass
        default_trigger = {"type": "ping_above", "host": "1.1.1.1",
                           "threshold_ms": 120, "hold_sec": 15}
        data = self._auto_json_dialog(
            "Edit Rule (JSON)" if rule else "New Rule (JSON)",
            [
                ("name", "Name", (rule or {}).get("name", "")),
                ("cooldown_sec", "Cooldown (seconds)", str((rule or {}).get("cooldown_sec", 30))),
                ("trigger", "Trigger (JSON object)",
                 json.dumps((rule or {}).get("trigger", default_trigger), indent=2, ensure_ascii=False)),
                ("actions", "Actions (JSON list)",
                 json.dumps((rule or {}).get("actions", []), indent=2, ensure_ascii=False)),
            ],
        )
        if data:
            self._auto_save_rule_from_data(rule, data)

    def _auto_save_rule_from_data(self, rule: dict | None, data: dict):
        try:
            cooldown = max(5, int(float(data.get("cooldown_sec") or 30)))
        except Exception:
            cooldown = 30
        new_rule = {
            "id": (rule or {}).get("id") or self.automation._slug(data.get("name", ""), "rule"),
            "name": data.get("name") or "Untitled rule",
            "enabled": (rule or {}).get("enabled", False),
            "cooldown_sec": cooldown,
            "trigger": data.get("trigger") or {},
            "actions": data.get("actions") or [],
        }
        self.automation.upsert_rule(new_rule, original_id=(rule or {}).get("id"))
        self._automation_log(f"\U0001f4be Rule saved: {new_rule['name']}")
        self._refresh_automation_ui()

    def _auto_delete_rule(self, rule_id: str):
        if not messagebox.askyesno("Delete Rule", f"Delete rule '{rule_id}'?"):
            return
        self.automation.delete_rule(rule_id)
        self._automation_log(f"\U0001f5d1 Rule deleted: {rule_id}")
        self._refresh_automation_ui()

    def _auto_test_rule(self, rule_id: str):
        threading.Thread(
            target=self.automation.run_rule_now, args=(rule_id,), daemon=True
        ).start()

    def _auto_toggle_engine(self):
        self.automation.enabled = self.auto_engine_var.get()
        self._automation_log(
            f"Engine {'enabled' if self.automation.enabled else 'disabled'}"
        )

    def _auto_deactivate_all(self):
        for pid in list(self.automation._active_profiles):
            self.automation.deactivate_profile(pid)
        self._refresh_automation_ui()

    def _auto_reload_from_disk(self):
        self.automation.load()
        self._automation_log("\u27f3 Rules reloaded from disk")
        self._refresh_automation_ui()

    def _automation_log(self, message: str):
        if not hasattr(self, "auto_log"):
            return
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.auto_log.insert("end", f"[{ts}] {message}\n")
        self.auto_log.see("end")

    def _automation_notify(self, message: str):
        self._automation_log(message)
        self._notify_user(f"🤖 {message[:40]}")

    def _auto_activate_profile(self, profile_id: str):
        self.automation.activate_profile(profile_id)
        self._refresh_automation_ui()

    def _auto_deactivate_profile(self, profile_id: str):
        self.automation.deactivate_profile(profile_id)
        self._refresh_automation_ui()

    def _auto_toggle_rule(self, rule_id: str, enabled: bool):
        self.automation.set_rule_enabled(rule_id, enabled)
        self._automation_log(f"Rule {'enabled' if enabled else 'disabled'}: {rule_id}")
        self._refresh_automation_ui()

