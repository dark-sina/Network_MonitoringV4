"""
netmon.firewall
──────────────────
Cross-platform firewall rule management (Windows netsh advfirewall /
Linux ufw or iptables) used by the Firewall tab and by Automation
actions.
"""
from netmon._base import *

# ─── Firewall Rule Management ────────────────────────────────────────────────
def fw_add_rule(
    name: str,
    port: int | str,
    protocol: str = "tcp",
    direction: str = "out",
    action: str = "block",
    program: str | None = None,
    remote_ip: str | None = None,
) -> tuple[bool, str]:
    """
    Cross-platform firewall rule creator.
    Windows: uses `netsh advfirewall`.
    Linux: uses `ufw` if available, else `iptables`.
    Returns (success, message).
    """
    if not name:
        return False, "Rule name is required"

    # Normalize protocol: "both" → "any" on Windows, handled per-protocol on Linux
    if protocol == "both":
        protocol_win = "any"
    else:
        protocol_win = protocol

    if IS_WINDOWS:
        cmd = [
            "netsh", "advfirewall", "firewall", "add", "rule",
            f"name={name}",
            f"dir={direction}",
            f"action={action}",
            f"protocol={protocol_win}",
            f"localport={port}",
            "enable=yes",
            "profile=any",
        ]
        if program:
            cmd.append(f"program={program}")
        if remote_ip:
            cmd.append(f"remoteip={remote_ip}")
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True,
                creationflags=CREATION_FLAGS, timeout=10, check=True,
            )
            return True, res.stdout.strip()
        except subprocess.CalledProcessError as e:
            return False, (e.stderr or e.stdout or str(e))
        except Exception as e:
            return False, str(e)

    elif IS_LINUX:
        # Try ufw first (more user-friendly)
        ufw_available = False
        try:
            subprocess.run(
                ["ufw", "version"], capture_output=True, timeout=3,
                creationflags=CREATION_FLAGS,
            )
            ufw_available = True
        except Exception:
            pass

        if ufw_available:
            # ufw syntax: ufw [direction] deny|allow port/proto [from IP]
            # protocol="both" → create separate rules for tcp and udp
            ufw_protos = ["tcp", "udp"] if protocol == "both" else [protocol]
            last_ok = False
            last_msg = ""
            for proto in ufw_protos:
                rule_parts = ["ufw"]
                if direction == "in":
                    rule_parts.append("in")
                elif direction == "out":
                    rule_parts.append("out")
                if action == "block":
                    rule_parts.append("deny")
                else:
                    rule_parts.append("allow")
                rule_parts.append(f"{port}/{proto}")
                if remote_ip:
                    rule_parts.append("from")
                    rule_parts.append(remote_ip)
                try:
                    res = subprocess.run(
                        rule_parts, capture_output=True, text=True,
                        creationflags=CREATION_FLAGS, timeout=10, check=True,
                    )
                    last_ok = True
                    last_msg = res.stdout.strip()
                except subprocess.CalledProcessError as e:
                    last_msg = (e.stderr or e.stdout or str(e))
            if last_ok:
                return True, last_msg
            return False, last_msg
        else:
            # Fallback to iptables
            chain = "INPUT" if direction == "in" else "OUTPUT"
            target = "DROP" if action == "block" else "ACCEPT"
            # protocol="both" → create separate rules for tcp and udp
            protocols = ["tcp", "udp"] if protocol == "both" else [protocol]
            last_ok = False
            last_msg = ""
            for proto in protocols:
                cmd = [
                    "iptables", "-A", chain,
                    "-p", proto,
                    "--dport", str(port),
                    "-j", target,
                ]
                if remote_ip:
                    if direction == "in":
                        cmd.extend(["-s", remote_ip])
                    else:
                        cmd.extend(["-d", remote_ip])
                try:
                    res = subprocess.run(
                        cmd, capture_output=True, text=True,
                        creationflags=CREATION_FLAGS, timeout=10, check=True,
                    )
                    _fw_iptables_save_rule(name, cmd)
                    last_ok = True
                    last_msg = f"iptables rule added: {' '.join(cmd)}"
                except subprocess.CalledProcessError as e:
                    last_msg = (e.stderr or e.stdout or str(e))
            if last_ok:
                return True, last_msg
            return False, last_msg
        return False, "No firewall tool available"

    return False, "Unsupported OS for firewall rules"


def fw_remove_rule(
    name: str,
    port: int | str | None = None,
    protocol: str = "tcp",
    direction: str = "out",
) -> tuple[bool, str]:
    """
    Remove a firewall rule by name.
    Windows: uses `netsh advfirewall`.
    Linux: uses ufw delete or iptables -D.
    Returns (success, message).
    """
    if not name:
        return False, "Rule name is required"

    if IS_WINDOWS:
        cmd = [
            "netsh", "advfirewall", "firewall", "delete", "rule",
            f"name={name}",
        ]
        try:
            res = subprocess.run(
                cmd, capture_output=True, text=True,
                creationflags=CREATION_FLAGS, timeout=10, check=False,
            )
            return True, res.stdout.strip()
        except Exception as e:
            return False, str(e)

    elif IS_LINUX:
        ufw_available = False
        try:
            subprocess.run(
                ["ufw", "version"], capture_output=True, timeout=3,
                creationflags=CREATION_FLAGS,
            )
            ufw_available = True
        except Exception:
            pass

        if ufw_available:
            # Try to delete by rule number from ufw status
            try:
                res = subprocess.run(
                    ["ufw", "status", "numbered"], capture_output=True,
                    text=True, creationflags=CREATION_FLAGS, timeout=5,
                )
                # Find rule with matching port and delete it
                for line in res.stdout.splitlines():
                    if port and str(port) in line:
                        m = re.match(r"\[\s*(\d+)\]", line)
                        if m:
                            num = m.group(1)
                            subprocess.run(
                                ["ufw", "delete", num],
                                capture_output=True, text=True,
                                creationflags=CREATION_FLAGS, timeout=5,
                                check=True,
                            )
                            return True, f"ufw rule #{num} deleted"
            except Exception as e:
                return False, str(e)
            return True, "ufw rule not found (may already be removed)"
        else:
            # iptables: try to remove matching rule (try both DROP and ACCEPT)
            chain = "INPUT" if direction == "in" else "OUTPUT"
            removed = False
            protocols = ["tcp", "udp"] if protocol == "both" else [protocol]
            for proto in protocols:
                for target in ("DROP", "ACCEPT"):
                    cmd = [
                        "iptables", "-D", chain,
                        "-p", proto,
                        "--dport", str(port),
                        "-j", target,
                    ]
                    try:
                        res = subprocess.run(
                            cmd, capture_output=True, text=True,
                            creationflags=CREATION_FLAGS, timeout=10, check=False,
                        )
                        if res.returncode == 0:
                            removed = True
                    except Exception:
                        pass
            _fw_iptables_remove_rule(name)
            if removed:
                return True, f"iptables rule removed for port {port}"
            return True, f"iptables rule for port {port} removal attempted (may not have existed)"

    return False, "Unsupported OS for firewall rules"


def fw_list_rules(prefix: str = "NetMon") -> list[dict]:
    """
    List firewall rules matching a prefix.
    Returns list of dicts: [{name, port, protocol, direction, action, enabled}]
    """
    rules = []

    if IS_WINDOWS:
        try:
            res = subprocess.run(
                ["netsh", "advfirewall", "firewall", "show", "rule",
                 "name=all", "verbose"],
                capture_output=True, text=True,
                creationflags=CREATION_FLAGS, timeout=15, check=False,
            )
            current = {}
            for line in res.stdout.splitlines():
                line = line.strip()
                if line.startswith("Rule Name:"):
                    if current.get("name", "").startswith(prefix):
                        rules.append(current)
                    current = {"name": line.split(":", 1)[-1].strip()}
                elif line.startswith("Enabled:"):
                    current["enabled"] = "Yes" in line
                elif line.startswith("Direction:"):
                    current["direction"] = line.split(":", 1)[-1].strip().lower()
                elif line.startswith("Action:"):
                    current["action"] = line.split(":", 1)[-1].strip().lower()
                elif line.startswith("Protocol:"):
                    current["protocol"] = line.split(":", 1)[-1].strip().lower()
                elif line.startswith("LocalPort:"):
                    val = line.split(":", 1)[-1].strip()
                    if val and val != "Any":
                        current["port"] = val
            if current.get("name", "").startswith(prefix):
                rules.append(current)
        except Exception as exc:
            log.debug("fw_list_rules error: %s", exc)

    elif IS_LINUX:
        try:
            ufw_available = False
            try:
                subprocess.run(
                    ["ufw", "version"], capture_output=True, timeout=3,
                    creationflags=CREATION_FLAGS,
                )
                ufw_available = True
            except Exception:
                pass

            if ufw_available:
                res = subprocess.run(
                    ["ufw", "status", "verbose"], capture_output=True,
                    text=True, creationflags=CREATION_FLAGS, timeout=5,
                )
                for line in res.stdout.splitlines():
                    if line.startswith("[ ") and "]" in line:
                        parts = line.split("]")
                        if len(parts) >= 2:
                            detail = parts[-1].strip()
                            rules.append({
                                "name": line,
                                "port": detail.split()[0] if detail else "",
                                "protocol": "any",
                                "direction": "in/out",
                                "action": "allow" if "ALLOW" in line.upper() else "deny",
                                "enabled": True,
                            })
            else:
                res = subprocess.run(
                    ["iptables", "-L", "-n", "--line-numbers"],
                    capture_output=True, text=True,
                    creationflags=CREATION_FLAGS, timeout=5,
                )
                for line in res.stdout.splitlines():
                    if "dpt:" in line or "spt:" in line:
                        port_match = re.search(r"[ds]pt:(\d+)", line)
                        if port_match:
                            rules.append({
                                "name": f"iptables_{port_match.group(1)}",
                                "port": port_match.group(1),
                                "protocol": "tcp",
                                "direction": "out",
                                "action": "drop" if "DROP" in line else "accept",
                                "enabled": True,
                            })
        except Exception as exc:
            log.debug("fw_list_rules error: %s", exc)

    return rules


def fw_rule_exists(name: str) -> bool:
    """Check if a named firewall rule exists."""
    rules = fw_list_rules(name)
    return any(r.get("name") == name for r in rules)


_IPTABLES_RULES_FILE = "netmon_iptables_rules.json"


def _fw_iptables_save_rule(name: str, cmd: list[str]) -> None:
    """Persist an iptables rule for later removal."""
    try:
        existing = []
        if os.path.exists(_IPTABLES_RULES_FILE):
            with open(_IPTABLES_RULES_FILE, encoding="utf-8") as fh:
                existing = json.load(fh)
        existing.append({"name": name, "cmd": cmd})
        _atomic_write_json(_IPTABLES_RULES_FILE, existing)
    except Exception:
        pass


def _fw_iptables_remove_rule(name: str) -> None:
    """Remove a persisted iptables rule entry."""
    try:
        if not os.path.exists(_IPTABLES_RULES_FILE):
            return
        with open(_IPTABLES_RULES_FILE, encoding="utf-8") as fh:
            existing = json.load(fh)
        existing = [r for r in existing if r.get("name") != name]
        _atomic_write_json(_IPTABLES_RULES_FILE, existing)
    except Exception:
        pass


__all__ = [n for n in list(globals()) if not n.startswith("__")]
