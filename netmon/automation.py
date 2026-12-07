"""
netmon.automation
────────────────────
The "if X then Y" automation engine: profiles, rules, triggers and
actions (firewall changes, power plan, DNS, notifications...).
"""
from netmon._base import *
from netmon.data_tables import *
from netmon.firewall import *
from netmon.win_boost import *
from netmon.icmp import *

class AutomationEngine:
    """Rule/Profile engine for network automation."""

    # Hard cap on how deeply profiles may activate each other. Together with
    # the cycle check below this makes a misconfigured profile file (A→B→A, or
    # a profile that activates itself) a logged no-op instead of an endless
    # recursion that kills the engine with RecursionError.
    MAX_ACTION_DEPTH = 8

    def __init__(self, app: "NetMonV2"):
        self.app = app
        self.profiles: list[dict] = []
        self.rules: list[dict] = []
        self._trigger_state: dict[str, dict] = {}
        self._active_profiles: set[str] = set()
        self._cooldowns: dict[str, float] = {}
        self.last_fired: dict[str, float] = {}
        self.enabled: bool = True
        self._tick_running: bool = False
        # Nested activation chain, e.g. ["activate:gaming", "activate:iran"].
        self._action_stack: list[str] = []
        self.load()

    def load(self) -> None:
        if os.path.exists(AUTOMATION_RULES_FILE):
            try:
                with open(AUTOMATION_RULES_FILE, encoding="utf-8") as fh:
                    data = json.load(fh)
                if isinstance(data, dict):
                    self.profiles = data.get("profiles", [])
                    self.rules = data.get("rules", [])
                    return
            except Exception as exc:
                log.warning("Could not load %s: %s", AUTOMATION_RULES_FILE, exc)
        self.profiles = list(DEFAULT_AUTOMATION_DATA["profiles"])
        self.rules = list(DEFAULT_AUTOMATION_DATA["rules"])
        self.save()

    def save(self) -> None:
        try:
            # Atomic write — a crash mid-save can never corrupt the rules file.
            _atomic_write_json(
                AUTOMATION_RULES_FILE,
                {"profiles": self.profiles, "rules": self.rules},
            )
        except Exception as exc:
            log.warning("Could not save %s: %s", AUTOMATION_RULES_FILE, exc)

    def get_profile(self, profile_id: str) -> dict | None:
        for profile in self.profiles:
            if profile.get("id") == profile_id:
                return profile
        return None

    def activate_profile(self, profile_id: str, silent: bool = False) -> bool:
        profile = self.get_profile(profile_id)
        if not profile:
            return False
        if not self._enter_action(f"activate:{profile_id}"):
            return False
        try:
            self.execute_actions(profile.get("actions", []), silent=silent)
        finally:
            self._exit_action()
        self._active_profiles.add(profile_id)
        if not silent:
            self.app.after(
                0,
                lambda: self.app._automation_log(
                    f"✅ Profile activated: {profile.get('name', profile_id)}"
                ),
            )
        return True

    def deactivate_profile(self, profile_id: str, silent: bool = False) -> bool:
        profile = self.get_profile(profile_id)
        if not profile:
            return False
        if not self._enter_action(f"deactivate:{profile_id}"):
            return False
        try:
            self.execute_actions(profile.get("revert_actions", []), silent=silent)
        finally:
            self._exit_action()
        self._active_profiles.discard(profile_id)
        if not silent:
            self.app.after(
                0,
                lambda: self.app._automation_log(
                    f"↩ Profile deactivated: {profile.get('name', profile_id)}"
                ),
            )
        return True

    def _enter_action(self, key: str) -> bool:
        """Guard one nesting level of profile activation.

        Returns False when running the actions would recurse forever (the same
        activate/deactivate is already on the stack — profile A activating A,
        or a cycle A→B→A) or when the nesting is absurdly deep. The caller must
        then abort instead of executing its actions.
        """
        if key in self._action_stack:
            chain = " → ".join(self._action_stack + [key])
            log.warning("Automation: recursive profile activation refused (%s)", chain)
            self._log_ui(f"⚠ Recursive profile ignored: {chain}")
            return False
        if len(self._action_stack) >= self.MAX_ACTION_DEPTH:
            log.warning(
                "Automation: profile nesting deeper than %s refused",
                self.MAX_ACTION_DEPTH,
            )
            self._log_ui(
                f"⚠ Profiles nested more than {self.MAX_ACTION_DEPTH} levels deep — ignored"
            )
            return False
        self._action_stack.append(key)
        return True

    def _exit_action(self) -> None:
        if self._action_stack:
            self._action_stack.pop()

    def _log_ui(self, message: str) -> None:
        """Post one line to the Automation tab's log from any thread."""
        try:
            self.app.after(0, lambda m=message: self.app._automation_log(m))
        except Exception as exc:
            log.debug("automation log post failed: %s", exc)

    def execute_actions(self, actions: list[dict], silent: bool = False) -> None:
        for action in actions:
            self._execute_action(action, silent=silent)

    def _execute_action(self, action: dict, silent: bool = False) -> None:
        atype = action.get("type")

        def emit(message: str) -> None:
            if not silent:
                self.app.after(0, lambda m=message: self.app._automation_log(m))

        if atype == "power_plan":
            plan = action.get("plan", "High Performance")
            ok = win_set_power_plan(plan)
            emit(f"{'✅' if ok else '❌'} Power plan → {plan}")
        elif atype == "ram_trim":
            count = win_trim_working_sets()
            emit(f"✅ RAM trim: {count} process(es) trimmed")
        elif atype == "set_dns":
            primary = action.get("primary", "1.1.1.1")
            secondary = action.get("secondary", "")
            ok = self.app._apply_dns_silent(primary, secondary)
            emit(f"{'✅' if ok else '❌'} DNS → {primary}, {secondary or '(none)'}")
        elif atype == "flush_dns":
            ok = flush_dns_cache()
            emit(f"{'✅' if ok else '❌'} DNS cache flushed")
        elif atype == "activate_profile":
            self.activate_profile(action.get("profile_id", ""), silent=True)
            emit(f"▶ Sub-profile activated: {action.get('profile_id', '')}")
        elif atype == "deactivate_profile":
            self.deactivate_profile(action.get("profile_id", ""), silent=True)
            emit(f"↩ Sub-profile deactivated: {action.get('profile_id', '')}")
        elif atype == "notify":
            message = action.get("message", "Automation rule triggered")
            self.app.after(0, lambda m=message: self.app._automation_notify(m))
        elif atype == "io_priority":
            level = action.get("level", "High")
            exe = action.get("exe_path")
            if exe:
                n = self.app._apply_io_priority_to_path(exe, level, silent=True)
                emit(f"✅ I/O {level} → {os.path.basename(exe)} ({n} proc)")
            else:
                total = 0
                for path in list(getattr(self.app, "qos_managed_apps", {})):
                    total += self.app._apply_io_priority_to_path(path, level, silent=True)
                emit(f"✅ I/O {level} → all managed apps ({total} proc)")
        elif atype == "proc_priority":
            level = action.get("level", "High")
            exe = action.get("exe_path", "")
            n = self.app._apply_cpu_priority_to_path(exe, level) if exe else 0
            emit(f"{'✅' if n else '❌'} CPU priority {level} → {os.path.basename(exe) or '?'} ({n} proc)")
        elif atype == "fw_add_rule":
            rule_name = action.get("rule_name", "")
            port = action.get("port", "")
            protocol = action.get("protocol", "tcp")
            direction = action.get("direction", "out")
            fw_action = action.get("action", "block")
            program = action.get("program")
            remote_ip = action.get("remote_ip")
            if not rule_name or not port:
                emit("❌ fw_add_rule: rule_name and port are required")
            else:
                ok, msg = fw_add_rule(
                    name=rule_name, port=port, protocol=protocol,
                    direction=direction, action=fw_action,
                    program=program, remote_ip=remote_ip,
                )
                emit(f"{'✅' if ok else '❌'} Firewall rule {fw_action}: {rule_name} (port {port}) — {msg}")
        elif atype == "fw_remove_rule":
            rule_name = action.get("rule_name", "")
            port = action.get("port")
            protocol = action.get("protocol", "tcp")
            direction = action.get("direction", "out")
            if not rule_name and not port:
                emit("❌ fw_remove_rule: rule_name or port is required")
            else:
                ok, msg = fw_remove_rule(
                    name=rule_name or f"NetMon_Port_{port}",
                    port=port, protocol=protocol, direction=direction,
                )
                emit(f"{'✅' if ok else '❌'} Firewall rule removed: {rule_name or port} — {msg}")
        elif atype == "fw_block_port":
            port = action.get("port", "")
            protocol = action.get("protocol", "tcp")
            direction = action.get("direction", "out")
            rule_name = action.get("rule_name", f"NetMon_Block_{port}")
            if not port:
                emit("❌ fw_block_port: port is required")
            else:
                ok, msg = fw_add_rule(
                    name=rule_name, port=port, protocol=protocol,
                    direction=direction, action="block",
                )
                emit(f"{'✅' if ok else '❌'} Blocked port {port}/{protocol} ({direction}) — {msg}")
        elif atype == "fw_allow_port":
            port = action.get("port", "")
            protocol = action.get("protocol", "tcp")
            direction = action.get("direction", "in")
            rule_name = action.get("rule_name", f"NetMon_Allow_{port}")
            if not port:
                emit("❌ fw_allow_port: port is required")
            else:
                ok, msg = fw_add_rule(
                    name=rule_name, port=port, protocol=protocol,
                    direction=direction, action="allow",
                )
                emit(f"{'✅' if ok else '❌'} Allowed port {port}/{protocol} ({direction}) — {msg}")
        else:
            emit(f"⚠ Unknown action type: {atype}")

    def tick(self) -> None:
        if not self.enabled or self._tick_running:
            return
        self._tick_running = True
        try:
            now = time.time()
            for rule in list(self.rules):
                if not rule.get("enabled"):
                    continue
                rule_id = rule.get("id", rule.get("name", ""))
                cooldown = float(rule.get("cooldown_sec", 30))
                if now - self._cooldowns.get(rule_id, 0) < cooldown:
                    continue
                try:
                    fired = self._check_trigger(rule)
                except Exception as exc:
                    log.debug("trigger error on %s: %s", rule_id, exc)
                    continue
                if fired:
                    self.execute_actions(rule.get("actions", []), silent=True)
                    self._cooldowns[rule_id] = now
                    self.last_fired[rule_id] = now
                    self.app.after(
                        0,
                        lambda r=rule: self.app._automation_log(
                            f"⚡ Rule fired: {r.get('name', r.get('id', 'rule'))}"
                        ),
                    )
                    self.app.after(0, self.app._refresh_automation_ui)
        finally:
            self._tick_running = False

    def run_rule_now(self, rule_id: str) -> None:
        """Execute a rule's actions immediately (manual test)."""
        for rule in self.rules:
            if rule.get("id") == rule_id:
                self.execute_actions(rule.get("actions", []), silent=False)
                self.last_fired[rule_id] = time.time()
                self._cooldowns[rule_id] = time.time()
                self.app.after(
                    0,
                    lambda r=rule: self.app._automation_log(
                        f"🧪 Test run: {r.get('name', r.get('id'))}"
                    ),
                )
                return

    def _check_trigger(self, rule: dict) -> bool:
        trigger = rule.get("trigger", {})
        ttype = trigger.get("type")
        rule_id = rule.get("id", rule.get("name", ""))
        state = self._trigger_state.setdefault(rule_id, {"since": None})

        def hold(matched: bool, hold_sec: float) -> bool:
            if matched:
                if state["since"] is None:
                    state["since"] = time.time()
                return (time.time() - state["since"]) >= hold_sec
            state["since"] = None
            return False

        if ttype in ("ping_above", "ping_below"):
            host = trigger.get("host", "1.1.1.1")
            threshold = float(trigger.get("threshold_ms", 100))
            hold_sec = float(trigger.get("hold_sec", 10))
            samples = max(1, int(trigger.get("samples", 1)))
            values = [precise_ping(host, timeout=1.5) for _ in range(samples)]
            values = [v for v in values if v is not None]
            if not values:
                state["since"] = None
                return False
            ms = sum(values) / len(values)
            matched = ms >= threshold if ttype == "ping_above" else ms <= threshold
            return hold(matched, hold_sec)

        if ttype == "packet_loss_above":
            host = trigger.get("host", "1.1.1.1")
            threshold = float(trigger.get("threshold_pct", 20))
            samples = max(2, int(trigger.get("samples", 5)))
            lost = sum(1 for _ in range(samples) if precise_ping(host, timeout=1.2) is None)
            loss_pct = lost / samples * 100.0
            return hold(loss_pct >= threshold, float(trigger.get("hold_sec", 0)))

        if ttype in ("bandwidth_above", "bandwidth_below"):
            direction = trigger.get("direction", "down")
            hist = self.app.dl_hist if direction == "down" else self.app.ul_hist
            if not hist:
                return False
            mbps = float(hist[-1]) * 8.0  # MB/s -> Mbit/s
            threshold = float(trigger.get("threshold_mbps", 5))
            matched = mbps >= threshold if ttype == "bandwidth_above" else mbps <= threshold
            return hold(matched, float(trigger.get("hold_sec", 5)))

        if ttype in ("app_running", "app_not_running"):
            exe = (trigger.get("exe_path") or "").lower()
            name = (trigger.get("process_name") or "").lower()
            if not exe and not name:
                return False
            running = False
            for p in psutil.process_iter(["exe", "name"]):
                try:
                    pexe = (p.info.get("exe") or "").lower()
                    pname = (p.info.get("name") or "").lower()
                except Exception:
                    continue
                if (exe and pexe == exe) or (name and pname == name):
                    running = True
                    break
            matched = running if ttype == "app_running" else not running
            return hold(matched, float(trigger.get("hold_sec", 0)))

        if ttype == "cpu_above":
            threshold = float(trigger.get("threshold_pct", 85))
            return hold(psutil.cpu_percent(interval=0.4) >= threshold,
                        float(trigger.get("hold_sec", 10)))

        if ttype == "time_range":
            try:
                start_h, start_m = [int(x) for x in str(trigger.get("start", "22:00")).split(":")]
                end_h, end_m = [int(x) for x in str(trigger.get("end", "06:00")).split(":")]
            except Exception:
                return False
            now_t = datetime.datetime.now().time()
            start_t = datetime.time(start_h, start_m)
            end_t = datetime.time(end_h, end_m)
            if start_t <= end_t:
                return start_t <= now_t <= end_t
            return now_t >= start_t or now_t <= end_t

        return False

    def set_rule_enabled(self, rule_id: str, enabled: bool) -> None:
        for rule in self.rules:
            if rule.get("id") == rule_id:
                rule["enabled"] = enabled
                break
        self.save()

    # ── CRUD helpers used by the UI editor ───────────────────────────────
    @staticmethod
    def _slug(text: str, prefix: str) -> str:
        base = re.sub(r"[^a-z0-9]+", "_", (text or "").lower()).strip("_")
        return base or f"{prefix}_{int(time.time())}"

    def upsert_profile(self, profile: dict, original_id: str | None = None) -> str:
        pid = profile.get("id") or self._slug(profile.get("name", ""), "profile")
        profile["id"] = pid
        target = original_id or pid
        for i, existing in enumerate(self.profiles):
            if existing.get("id") == target:
                self.profiles[i] = profile
                self.save()
                return pid
        self.profiles.append(profile)
        self.save()
        return pid

    def delete_profile(self, profile_id: str) -> None:
        self.profiles = [p for p in self.profiles if p.get("id") != profile_id]
        self._active_profiles.discard(profile_id)
        self.save()

    def upsert_rule(self, rule: dict, original_id: str | None = None) -> str:
        rid = rule.get("id") or self._slug(rule.get("name", ""), "rule")
        rule["id"] = rid
        target = original_id or rid
        for i, existing in enumerate(self.rules):
            if existing.get("id") == target:
                self.rules[i] = rule
                self.save()
                return rid
        self.rules.append(rule)
        self.save()
        return rid

    def delete_rule(self, rule_id: str) -> None:
        self.rules = [r for r in self.rules if r.get("id") != rule_id]
        self._trigger_state.pop(rule_id, None)
        self._cooldowns.pop(rule_id, None)
        self.save()


__all__ = [n for n in list(globals()) if not n.startswith("__")]
