"""Keep delayed logon starts and Task Scheduler retries from undoing Quit."""
from __future__ import annotations

import logging
from pathlib import Path

log = logging.getLogger(__name__)


def current_login() -> str:
    """An interactive Windows logon, distinct even if a session ID is reused after reboot."""
    import win32api
    import win32con
    import win32security as security

    handle = security.OpenProcessToken(win32api.GetCurrentProcess(), win32con.TOKEN_QUERY)
    try:
        login = security.GetTokenInformation(handle, security.TokenStatistics)["AuthenticationId"]
    finally:
        handle.Close()
    when = security.LsaGetLogonSessionData(login)["LogonTime"]
    return f"{login}-{when.timestamp()}"


class LoginStart:
    def __init__(self, data: Path):
        self.path = data / "quit-login"

    def allowed(self, explicit: bool) -> bool:
        try:
            if self.path.exists():
                if not explicit and self.path.read_text(encoding="ascii") == current_login():
                    return False
                self.path.unlink(missing_ok=True)
        except Exception:
            log.warning("Unable to check the previous login")
        return True

    def quit(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            self.path.write_text(current_login(), encoding="ascii")
        except Exception:
            log.warning("Unable to record Quit for this login")
