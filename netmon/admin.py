"""
netmon.admin
────────────
Admin/root privilege detection and automatic elevation (UAC on
Windows, sudo/pkexec on Linux/macOS).
"""
from netmon._base import *

# ─── Admin Privilege Checker ──────────────────────────────────────────────
def _runtime_is_admin() -> bool:
    """Single source of truth for admin check — used everywhere."""
    try:
        if IS_WINDOWS:
            import ctypes

            # shell32.IsUserAnAdmin is the correct call (not shell.IsUserAnAdmin)
            return bool(ctypes.windll.shell32.IsUserAnAdmin())
        else:
            return os.getuid() == 0
    except Exception as exc:
        log.debug("Admin check error: %s", exc)
        return False


def check_admin_privileges() -> bool:
    """
    Ask once at startup whether the user wants an elevated launch.

    Returning ``False`` is intentional: the application supports a normal
    user-mode launch and hides features that require administrator access.
    The old behaviour silently forced a UAC/sudo relaunch, which prevented
    users from opening the non-privileged parts of the app.
    """
    if _runtime_is_admin():
        log.debug("Already running with admin privileges.")
        return True

    log.info("Not running with admin privileges; asking for launch mode.")
    # Use sys.argv[0] for reliability, especially with frozen executables
    script_path = os.path.abspath(sys.argv[0])

    def ask_for_elevation(is_windows: bool) -> bool:
        """Return whether the user explicitly requested an elevated launch."""
        try:
            from tkinter import Tk, messagebox

            root = Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            if is_windows:
                message = (
                    "Do you want to run Network Monitor as administrator?\n\n"
                    "Yes: enable all features, including Firewall, DNS changes, "
                    "Game Boost and Packet Capture.\n"
                    "No: open the app in standard mode with only non-admin "
                    "sections visible."
                )
            else:
                message = (
                    "Do you want to run Network Monitor with root privileges?\n\n"
                    "Yes: enable privileged features.\n"
                    "No: open the app in standard mode."
                )
            result = bool(messagebox.askyesno("Choose launch mode", message))
            root.destroy()
            return result
        except Exception as e:
            log.debug("Could not show launch-mode prompt: %s", e)
            # A failed prompt must not block the non-admin parts of the app.
            return False

    def show_escalation_error(exc):
        """Shows a Tkinter error message if escalation fails."""
        try:
            from tkinter import Tk, messagebox

            root = Tk()
            root.withdraw()
            root.attributes("-topmost", True)
            messagebox.showerror(
                "Escalation Failed", f"Could not restart with admin privileges:\n{exc}"
            )
            root.destroy()
        except Exception as e:
            log.debug("Could not show escalation error message box: %s", e)
        finally:
            sys.exit(1)

    if not ask_for_elevation(IS_WINDOWS):
        log.info("Starting in standard user mode.")
        return False

    if IS_WINDOWS:
        try:
            # Use PowerShell to restart with the 'RunAs' verb, which triggers the UAC prompt.
            if getattr(sys, "frozen", False):
                # Packaged app: the exe is both interpreter and script — no
                # extra argument needed (passing the exe path as an argument
                # would re-launch it with a spurious argv[1]).
                ps_command = f'Start-Process -FilePath "{sys.executable}" -Verb RunAs'
            else:
                ps_command = f'Start-Process -FilePath "{sys.executable}" -ArgumentList \'"{script_path}"\' -Verb RunAs'
            subprocess.Popen(
                [
                    "powershell",
                    "-NoProfile",
                    "-WindowStyle",
                    "Hidden",
                    "-Command",
                    ps_command,
                ],
                creationflags=CREATION_FLAGS,
            )
            sys.exit(0)  # Exit the non-elevated process
        except Exception as exc:
            log.error("Failed to escalate to admin: %s", exc)
            show_escalation_error(exc)

    elif IS_LINUX or IS_MACOS:
        try:
            # Use 'sudo' to re-run the script with root privileges.
            # os.execvp replaces the current process, so no sys.exit() is needed after.
            os.execvp("sudo", ["sudo", sys.executable, script_path, *sys.argv[1:]])
        except Exception as exc:
            log.error("Failed to escalate with sudo: %s", exc)
            show_escalation_error(exc)

    # Fallback for unsupported OS or if something goes wrong before platform-specific code
    log.warning("Unsupported OS for automatic privilege escalation; continuing normally.")
    return False


__all__ = [n for n in list(globals()) if not n.startswith("__")]
