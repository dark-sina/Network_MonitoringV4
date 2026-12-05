"""
netmon.tabs.firewall_tab
───────────────────────
Firewall tab: quick block/allow, custom rules and the active-rules list (UI layer over netmon.firewall).

This is a mixin: it only makes sense combined with the rest of the
NetMonV2 mixins in netmon.app.NetMonV2. All methods here were moved
verbatim from the original monolithic network_monitor.py — same
names, same bodies, same behavior — just grouped by which tab/feature
they belong to.
"""
from netmon.globals import *


class FirewallTabMixin:
    def _build_firewall(self):
        """Dedicated Firewall management tab — clean, simple layout."""
        t = self.t_fw
        t.grid_columnconfigure((0, 1), weight=1, uniform="fw")
        t.grid_rowconfigure(0, weight=1)

        # ── LEFT PANEL ──
        left = self._card(t, row=0, col=0, padx=(8, 4), pady=8)
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(0, weight=0)  # header
        left.grid_rowconfigure(1, weight=0)  # subtitle
        left.grid_rowconfigure(2, weight=0)  # block section
        left.grid_rowconfigure(3, weight=0)  # allow section
        left.grid_rowconfigure(4, weight=0)  # spacer
        left.grid_rowconfigure(5, weight=0)  # custom rule section
        left.grid_rowconfigure(6, weight=1)  # status

        self._section_title(left, "🛡️ FIREWALL", NEON_CYAN, row=0)
        ctk.CTkLabel(
            left,
            text="Block or allow ports with one click",
            font=ctk.CTkFont(size=12), text_color=TEXT_MUTED, anchor="w",
        ).grid(row=1, column=0, sticky="w", padx=14, pady=(0, 10))

        # ── BLOCK PORT SECTION ──
        block_frame = ctk.CTkFrame(left, fg_color=BG_HEADER, corner_radius=8)
        block_frame.grid(row=2, column=0, sticky="ew", padx=12, pady=(0, 8))
        block_frame.grid_columnconfigure(1, weight=1)
        self._section_title_inline(block_frame, "🚫 BLOCK PORT", "#EF4444")

        bp = ctk.CTkFrame(block_frame, fg_color="transparent")
        bp.pack(fill="x", padx=10, pady=(6, 10))
        bp.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(bp, text="Port:", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="white", width=50, anchor="w").grid(row=0, column=0, padx=(0, 6))
        self.fw_block_port_entry = ctk.CTkEntry(bp, height=32, placeholder_text="e.g. 445")
        self.fw_block_port_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.fw_block_proto_var = ctk.StringVar(value="TCP")
        ctk.CTkComboBox(bp, variable=self.fw_block_proto_var,
                        values=["TCP", "UDP", "Both"], height=32, width=80).grid(row=0, column=2, padx=(0, 6))
        self.fw_block_dir_var = ctk.StringVar(value="Outbound")
        ctk.CTkComboBox(bp, variable=self.fw_block_dir_var,
                        values=["Inbound", "Outbound"], height=32, width=100).grid(row=0, column=3, padx=(0, 6))
        ctk.CTkButton(
            bp, text="🚫 Block", width=80, height=32, fg_color="#EF4444",
            text_color="#FFF", command=self._fw_quick_block,
        ).grid(row=0, column=4)

        # ── ALLOW PORT SECTION ──
        allow_frame = ctk.CTkFrame(left, fg_color=BG_HEADER, corner_radius=8)
        allow_frame.grid(row=3, column=0, sticky="ew", padx=12, pady=(0, 8))
        allow_frame.grid_columnconfigure(1, weight=1)
        self._section_title_inline(allow_frame, "✅ ALLOW PORT", NEON_GREEN)

        ap = ctk.CTkFrame(allow_frame, fg_color="transparent")
        ap.pack(fill="x", padx=10, pady=(6, 10))
        ap.grid_columnconfigure(1, weight=1)
        ctk.CTkLabel(ap, text="Port:", font=ctk.CTkFont(size=12, weight="bold"),
                     text_color="white", width=50, anchor="w").grid(row=0, column=0, padx=(0, 6))
        self.fw_allow_port_entry = ctk.CTkEntry(ap, height=32, placeholder_text="e.g. 80")
        self.fw_allow_port_entry.grid(row=0, column=1, sticky="ew", padx=(0, 6))
        self.fw_allow_proto_var = ctk.StringVar(value="TCP")
        ctk.CTkComboBox(ap, variable=self.fw_allow_proto_var,
                        values=["TCP", "UDP", "Both"], height=32, width=80).grid(row=0, column=2, padx=(0, 6))
        self.fw_allow_dir_var = ctk.StringVar(value="Inbound")
        ctk.CTkComboBox(ap, variable=self.fw_allow_dir_var,
                        values=["Inbound", "Outbound"], height=32, width=100).grid(row=0, column=3, padx=(0, 6))
        ctk.CTkButton(
            ap, text="✅ Allow", width=80, height=32, fg_color=NEON_GREEN,
            text_color="#000", command=self._fw_quick_allow,
        ).grid(row=0, column=4)

        # ── SPACER ──
        spacer = ctk.CTkFrame(left, fg_color="transparent")
        spacer.grid(row=4, column=0, sticky="ew", pady=(0, 4))

        # ── CUSTOM RULE SECTION ──
        custom_frame = ctk.CTkFrame(left, fg_color=BG_HEADER, corner_radius=8)
        custom_frame.grid(row=5, column=0, sticky="ew", padx=12, pady=(0, 8))
        custom_frame.grid_columnconfigure(1, weight=1)
        self._section_title_inline(custom_frame, "📝 ADD CUSTOM RULE", NEON_AMBER)

        cf = ctk.CTkFrame(custom_frame, fg_color="transparent")
        cf.pack(fill="x", padx=10, pady=(6, 10))
        cf.grid_columnconfigure(1, weight=1)

        # Row 1: Name + Port + Protocol
        ctk.CTkLabel(cf, text="Name:", font=ctk.CTkFont(size=11),
                     text_color=TEXT_MUTED, width=50, anchor="w").grid(row=0, column=0, padx=(0, 4), pady=3)
        self.fw_custom_name = ctk.CTkEntry(cf, height=28, placeholder_text="MyRule")
        self.fw_custom_name.grid(row=0, column=1, sticky="ew", padx=(0, 8), pady=3)
        ctk.CTkLabel(cf, text="Port:", font=ctk.CTkFont(size=11),
                     text_color=TEXT_MUTED, width=40, anchor="w").grid(row=0, column=2, padx=(0, 4), pady=3)
        self.fw_custom_port = ctk.CTkEntry(cf, height=28, width=65, placeholder_text="445")
        self.fw_custom_port.grid(row=0, column=3, padx=(0, 8), pady=3)
        self.fw_custom_proto = ctk.StringVar(value="TCP")
        ctk.CTkLabel(cf, text="Proto:", font=ctk.CTkFont(size=11),
                     text_color=TEXT_MUTED, width=40, anchor="w").grid(row=0, column=4, padx=(0, 4), pady=3)
        ctk.CTkComboBox(cf, variable=self.fw_custom_proto,
                        values=["TCP", "UDP", "Both"], height=28, width=75).grid(row=0, column=5, padx=(0, 8), pady=3)

        # Row 2: Direction + Action + Button
        ctk.CTkLabel(cf, text="Dir:", font=ctk.CTkFont(size=11),
                     text_color=TEXT_MUTED, width=50, anchor="w").grid(row=1, column=0, padx=(0, 4), pady=3)
        self.fw_custom_dir = ctk.StringVar(value="Outbound")
        ctk.CTkComboBox(cf, variable=self.fw_custom_dir,
                        values=["Inbound", "Outbound"], height=28, width=100).grid(row=1, column=1, sticky="w", padx=(0, 8), pady=3)
        self.fw_custom_action = ctk.StringVar(value="Block")
        ctk.CTkLabel(cf, text="Action:", font=ctk.CTkFont(size=11),
                     text_color=TEXT_MUTED, width=50, anchor="w").grid(row=1, column=2, padx=(0, 4), pady=3)
        ctk.CTkComboBox(cf, variable=self.fw_custom_action,
                        values=["Block", "Allow"], height=28, width=80).grid(row=1, column=3, sticky="w", padx=(0, 8), pady=3)
        ctk.CTkButton(
            cf, text="➕ Add Rule", width=100, height=28, fg_color=NEON_CYAN,
            text_color="#000", command=self._fw_add_custom_rule,
        ).grid(row=1, column=4, columnspan=2, sticky="e")

        # ── STATUS ──
        self.fw_status_lbl = ctk.CTkLabel(
            left, text="", font=ctk.CTkFont(size=12),
            text_color=TEXT_MUTED, anchor="w",
        )
        self.fw_status_lbl.grid(row=6, column=0, sticky="w", padx=14, pady=(4, 4))

        # ── RIGHT PANEL: Rules list ──
        right = self._card(t, row=0, col=1, padx=(4, 8), pady=8)
        right.grid_columnconfigure(0, weight=1)
        right.grid_rowconfigure(2, weight=1)

        head = ctk.CTkFrame(right, fg_color="transparent")
        head.grid(row=0, column=0, sticky="ew", padx=12, pady=(10, 0))
        head.grid_columnconfigure(0, weight=1)
        self._section_title_inline(head, "📋 ACTIVE RULES", NEON_GREEN)
        ctk.CTkButton(
            head, text="🔄 Refresh", width=90, height=28,
            command=self._fw_refresh_rules_list,
        ).pack(side="right")

        self.fw_rules_frame = ctk.CTkScrollableFrame(
            right, fg_color=BG_HEADER, corner_radius=8
        )
        self.fw_rules_frame.grid(row=2, column=0, sticky="nsew", padx=12, pady=(8, 4))
        self.fw_rules_frame.grid_columnconfigure(0, weight=1)

        # Log
        self.fw_log = ctk.CTkTextbox(
            right, height=80, fg_color=BG_HEADER,
            font=(mono_family(), 11), text_color=NEON_GREEN,
        )
        self.fw_log.grid(row=3, column=0, sticky="ew", padx=12, pady=(4, 12))

        self._fw_refresh_rules_list()

    # ── Firewall helpers ──

    def _fw_log_msg(self, msg: str) -> None:
        if not hasattr(self, "fw_log"):
            return
        ts = datetime.datetime.now().strftime("%H:%M:%S")
        self.fw_log.insert("end", f"[{ts}] {msg}\n")
        self.fw_log.see("end")

    def _fw_refresh_rules_list(self) -> None:
        if not hasattr(self, "fw_rules_frame"):
            return
        for w in self.fw_rules_frame.winfo_children():
            w.destroy()

        rules = fw_list_rules("NetMon")
        if not rules:
            ctk.CTkLabel(
                self.fw_rules_frame,
                text="No rules yet.\nBlock or allow a port to get started.",
                font=ctk.CTkFont(size=13), text_color=TEXT_MUTED,
                justify="center",
            ).pack(padx=20, pady=40)
            if hasattr(self, "fw_status_lbl"):
                self.fw_status_lbl.configure(text="0 rules active")
            return

        for i, rule in enumerate(rules):
            name = rule.get("name", f"Rule #{i+1}")
            port = rule.get("port", "—")
            protocol = rule.get("protocol", "—")
            direction = rule.get("direction", "—")
            action = rule.get("action", "—")
            enabled = rule.get("enabled", True)

            is_block = action in ("block", "deny", "drop")
            icon = "🔒" if is_block else "🔓"
            accent = "#EF4444" if is_block else NEON_GREEN

            row = ctk.CTkFrame(
                self.fw_rules_frame, fg_color=BG_CARD, corner_radius=10,
                border_width=1, border_color=accent,
            )
            row.pack(fill="x", padx=4, pady=4)

            # ── Top row: icon + name + delete ──
            top = ctk.CTkFrame(row, fg_color="transparent")
            top.pack(fill="x", padx=12, pady=(10, 2))

            ctk.CTkLabel(
                top, text=f"{icon}  {name}",
                font=ctk.CTkFont(size=13, weight="bold"),
                text_color=accent, anchor="w",
            ).pack(side="left")

            ctk.CTkButton(
                top, text="🗑️ Remove", width=80, height=24, fg_color="transparent",
                border_width=1, border_color="#EF4444", text_color="#EF4444",
                hover_color="#3B1111",
                command=lambda n=name: self._fw_delete_rule_by_name(n),
            ).pack(side="right")

            # ── Bottom row: tags ──
            bottom = ctk.CTkFrame(row, fg_color="transparent")
            bottom.pack(fill="x", padx=12, pady=(0, 10))

            tag_fg = BG_HEADER
            for label, color in [
                (f"  {port}  ", NEON_CYAN),
                (f"  {protocol.upper()}  ", NEON_PURPLE),
                (f"  {direction}  ", NEON_AMBER),
                (f"  {action}  ", accent),
            ]:
                tag = ctk.CTkLabel(
                    bottom, text=label, font=ctk.CTkFont(size=11, weight="bold"),
                    fg_color=tag_fg, text_color=color, corner_radius=6,
                    height=22,
                )
                tag.pack(side="left", padx=(0, 4))

            if not enabled:
                ctk.CTkLabel(
                    bottom, text="  DISABLED  ",
                    font=ctk.CTkFont(size=10, weight="bold"),
                    fg_color="#3B1111", text_color="#EF4444",
                    corner_radius=6, height=22,
                ).pack(side="left", padx=(4, 0))

        if hasattr(self, "fw_status_lbl"):
            self.fw_status_lbl.configure(text=f"{len(rules)} rule(s) active")
        self._fw_log_msg(f"Refreshed: {len(rules)} rule(s) found")

    @staticmethod
    def _fw_dir(raw: str) -> str:
        """Map UI direction label to backend value ('in' / 'out')."""
        return "in" if "in" in raw.lower() and "out" not in raw.lower() else "out"

    def _fw_quick_block(self) -> None:
        port = self.fw_block_port_entry.get().strip()
        if not port:
            self._fw_log_msg("❌ Enter a port number")
            return
        proto = self.fw_block_proto_var.get().lower()
        direction = self._fw_dir(self.fw_block_dir_var.get())
        rule_name = f"NetMon_Block_{port}"
        ok, msg = fw_add_rule(
            name=rule_name, port=port, protocol=proto,
            direction=direction, action="block",
        )
        if ok:
            self._fw_log_msg(f"✅ Blocked {port}/{proto} ({direction})")
        else:
            self._fw_log_msg(f"❌ {msg}")
        self._fw_refresh_rules_list()

    def _fw_quick_allow(self) -> None:
        port = self.fw_allow_port_entry.get().strip()
        if not port:
            self._fw_log_msg("❌ Enter a port number")
            return
        proto = self.fw_allow_proto_var.get().lower()
        direction = self._fw_dir(self.fw_allow_dir_var.get())
        rule_name = f"NetMon_Allow_{port}"
        ok, msg = fw_add_rule(
            name=rule_name, port=port, protocol=proto,
            direction=direction, action="allow",
        )
        if ok:
            self._fw_log_msg(f"✅ Allowed {port}/{proto} ({direction})")
        else:
            self._fw_log_msg(f"❌ {msg}")
        self._fw_refresh_rules_list()

    def _fw_add_custom_rule(self) -> None:
        name = self.fw_custom_name.get().strip()
        port = self.fw_custom_port.get().strip()
        if not name or not port:
            self._fw_log_msg("❌ Name and Port are required")
            return
        proto = self.fw_custom_proto.get().lower()
        direction = self._fw_dir(self.fw_custom_dir.get())
        action = self.fw_custom_action.get().lower()
        ok, msg = fw_add_rule(
            name=name, port=port, protocol=proto,
            direction=direction, action=action,
        )
        if ok:
            self._fw_log_msg(f"✅ Added: {name} ({port}/{proto} {direction} {action})")
        else:
            self._fw_log_msg(f"❌ {msg}")
        self._fw_refresh_rules_list()

    def _fw_delete_rule_by_name(self, name: str) -> None:
        ok, msg = fw_remove_rule(name=name)
        if ok:
            self._fw_log_msg(f"✅ Removed: {name}")
        else:
            self._fw_log_msg(f"❌ {msg}")
        self._fw_refresh_rules_list()

    def _fw_run_cmd(self, cmd: list[str]) -> tuple[bool, str]:
        """Run a firewall command. Returns (success, output).

        Success is determined by the process's exit code (locale-independent),
        not by searching for English-only substrings like "Ok." / "Added" /
        "Deleted" in netsh's output — that check silently fails on non-English
        Windows locales (e.g. Persian), where netsh prints the same result in
        the system language, so a rule could be created/deleted successfully
        while the app still reported "Failed".
        """
        if not self._is_admin():
            messagebox.showerror(
                "Admin Required",
                "Firewall operations require administrator privileges.",
            )
            return False, "Admin required"
        try:
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                creationflags=CREATION_FLAGS,
                check=True,
            )
            return True, res.stdout
        except subprocess.CalledProcessError as e:
            log.error(f"Firewall command failed: {cmd}. Error: {e.stderr or e.stdout}")
            return False, (e.stderr or e.stdout)

    def _fw_block_app_by_path(self, path: str, show_success_msg: bool = True):
        """Creates a firewall rule to block a specific application path."""
        if not path or not os.path.exists(path):
            if show_success_msg:
                messagebox.showerror("Invalid Path", f"Path does not exist:\n{path}")
            return
        rule_name = f"NetMonBlock_{os.path.basename(path)}"
        cmd = [
            "netsh",
            "advfirewall",
            "firewall",
            "add",
            "rule",
            f"name={rule_name}",
            "dir=out",
            "action=block",
            f"program={path}",
            "enable=yes",
            "profile=any",
        ]
        ok, err = self._fw_run_cmd(cmd)
        if ok:
            if show_success_msg:
                messagebox.showinfo(
                    "Success",
                    f"Firewall rule '{rule_name}' created.\nApplication blocked.",
                )
            self._fw_update_blocked_cache()  # Force immediate cache refresh
        elif show_success_msg:
            messagebox.showerror("Firewall Error", f"Failed to create rule:\n{err}")

    def _fw_unblock_app_by_path(self, path: str, show_success_msg: bool = True):
        """Deletes a firewall rule associated with a specific application path."""
        if not path:
            return
        rule_name = f"NetMonBlock_{os.path.basename(path)}"
        cmd = [
            "netsh",
            "advfirewall",
            "firewall",
            "delete",
            "rule",
            f"name={rule_name}",
        ]
        ok, err = self._fw_run_cmd(cmd)
        # netsh also exits 0 (success) when no matching rule is found, which
        # is the correct outcome here too — the app ends up unblocked either way.
        if ok:
            if show_success_msg:
                messagebox.showinfo("Success", f"Firewall rule '{rule_name}' deleted.")
            self._fw_update_blocked_cache()  # Force immediate cache refresh
        elif show_success_msg:
            messagebox.showerror("Firewall Error", f"Failed to delete rule:\n{err}")

    def _fw_block_from_menu(self):
        """Handler for the 'Block' context menu item."""
        path = self._get_exe_path_from_selection()
        if path:
            self._fw_block_app_by_path(path)

    def _fw_unblock_from_menu(self):
        """Handler for the 'Unblock' context menu item."""
        path = self._get_exe_path_from_selection()
        if path:
            self._fw_unblock_app_by_path(path)

    def _fw_update_blocked_cache(self):
        """Worker to refresh the cache of blocked application paths."""
        if not IS_WINDOWS or self.fw_worker_running:
            return
        self.fw_worker_running = True
        try:
            cmd = [
                "netsh",
                "advfirewall",
                "firewall",
                "show",
                "rule",
                "name=all",
                "dir=out",
                "verbose",
            ]
            res = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                creationflags=CREATION_FLAGS,
                timeout=10,
                check=False,
            )

            blocked_paths = set()
            current_rule_name = None
            for line in res.stdout.splitlines():
                line = line.strip()
                if line.startswith("Rule Name:"):
                    current_rule_name = line.split(":", 1)[-1].strip()
                elif (
                    line.startswith("Program:")
                    and current_rule_name
                    and current_rule_name.startswith("NetMonBlock_")
                ):
                    path = line.split(":", 1)[-1].strip()
                    if path != "(null)":
                        blocked_paths.add(path)

            self.blocked_paths_cache = blocked_paths
            self.blocked_paths_ts = time.time()
        except Exception as e:
            log.exception(f"Firewall cache update error: {e}")
        finally:
            self.fw_worker_running = False

