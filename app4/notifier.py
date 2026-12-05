"""app4.notifier — multi-channel remote notifications, Iran-filtering-proof.

Five channel kinds, all stdlib-only (no new pip dependencies):

* ``bale``      — Bale bot API (hosted in Iran, reachable without a VPN)
* ``eitaa``     — Eitaa bot API (also domestic)
* ``telegram``  — Telegram bot API, optionally through a SOCKS5/HTTP proxy
* ``webhook``   — any generic webhook endpoint (JSON POST)
* ``email``     — SMTP (with optional TLS)

Only the channel kind decides the endpoint; the same :func:`send_text`
interface is shared by every channel so callers never care about the
transport.
"""

import base64
import json
import smtplib
import ssl
import urllib.parse
import urllib.request

from app4 import __version__
from app4.strings import tr

USER_AGENT = f"NetworkMonitor/{__version__} Notifier"

TIMEOUT = 12  # seconds — short on purpose: notifications must never hang the UI


class NotifierError(Exception):
    """Raised with a user-facing (Persian-friendly) message."""


def _http_post_json(url: str, payload: dict, proxy: str = "") -> dict:
    data = json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json",
                                 "User-Agent": USER_AGENT},
        method="POST",
    )
    opener = urllib.request.build_opener(_proxy_handler(proxy))
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:
            body = resp.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001 — surface as friendly error
        raise NotifierError(_friendly(exc)) from exc
    try:
        return json.loads(body or "{}")
    except Exception:
        return {"raw": body}


def _proxy_handler(proxy: str):
    if not proxy:
        return urllib.request.ProxyHandler({})
    proxy = proxy.strip()
    if "://" not in proxy:
        proxy = "http://" + proxy
    return urllib.request.ProxyHandler({"http": proxy, "https": proxy})


def _friendly(exc: Exception, lang: str = "fa") -> str:
    """Convert network errors to a short, localized message."""
    s = str(exc)
    if "timed out" in s or "timeout" in s.lower():
        return tr(lang, "nt_timeout")
    if "Connection" in s and "refused" in s:
        return tr(lang, "nt_refused")
    if "getaddrinfo" in s or "Name or service" in s or "temporary failure" in s.lower():
        return tr(lang, "nt_dns")
    if "CERTIFICATE" in s.upper():
        return tr(lang, "nt_ssl")
    if "401" in s or "Unauthorized" in s:
        return tr(lang, "nt_401")
    if "404" in s:
        return tr(lang, "nt_404")
    if "429" in s:
        return tr(lang, "nt_429")
    return s[:200] or tr(lang, "nt_unknown")


# ─── Channel senders ────────────────────────────────────────────────────────

def send_bale(cfg: dict, text: str, lang: str = "fa") -> dict:
    """Bale messenger bot API (https://tapi.bale.ai)."""
    token = (cfg.get("token") or "").strip()
    chat = str(cfg.get("chat") or "").strip()
    if not token or not chat:
        raise NotifierError(tr(lang, "nt_need_token"))
    return _http_post_json(
        f"https://tapi.bale.ai/bot{token}/sendMessage",
        {"chat_id": chat, "text": text, "parse_mode": "HTML"},
        cfg.get("proxy", ""),
    )


def send_eitaa(cfg: dict, text: str, lang: str = "fa") -> dict:
    """Eitaa messenger bot API (https://eitaayar.ir)."""
    token = (cfg.get("token") or "").strip()
    chat = str(cfg.get("chat") or "").strip()
    if not token or not chat:
        raise NotifierError(tr(lang, "nt_need_token"))
    return _http_post_json(
        f"https://eitaayar.ir/api/{token}/sendMessage",
        {"chat_id": chat, "text": text},
        cfg.get("proxy", ""),
    )


def send_telegram(cfg: dict, text: str, lang: str = "fa") -> dict:
    """Telegram bot API — supports SOCKS5/HTTP proxy for filtered regions."""
    token = (cfg.get("token") or "").strip()
    chat = str(cfg.get("chat") or "").strip()
    if not token or not chat:
        raise NotifierError(tr(lang, "nt_need_token"))
    return _http_post_json(
        f"https://api.telegram.org/bot{token}/sendMessage",
        {"chat_id": chat, "text": text, "parse_mode": "HTML"},
        cfg.get("proxy", ""),
    )


def send_webhook(cfg: dict, text: str, lang: str = "fa") -> dict:
    url = (cfg.get("url") or "").strip()
    if not url:
        raise NotifierError(tr(lang, "nt_need_url"))
    return _http_post_json(
        url,
        {"content": text, "text": text, "message": text, "app": "NetworkMonitor",
         "version": __version__},
        cfg.get("proxy", ""),
    )


def send_email(cfg: dict, text: str, lang: str = "fa") -> dict:
    host = (cfg.get("smtp_host") or "").strip()
    if not host:
        raise NotifierError(tr(lang, "nt_need_smtp"))
    port = int(cfg.get("smtp_port") or 587)
    user = (cfg.get("smtp_user") or "").strip()
    password = (cfg.get("smtp_pass") or "")
    to = [a.strip() for a in (cfg.get("smtp_to") or "").split(",") if a.strip()]
    use_tls = bool(cfg.get("smtp_tls", True))
    if not to or not user:
        raise NotifierError(tr(lang, "nt_need_rcpt"))
    msg = (
        "From: Network Monitor <" + user + ">\r\n"
        "To: " + ", ".join(to) + "\r\n"
        "Subject: =?utf-8?B?"
        + base64.b64encode(tr(lang, "mail_subject").encode()).decode()
        + "?=\r\n"
        "MIME-Version: 1.0\r\n"
        "Content-Type: text/plain; charset=utf-8\r\n"
        "Content-Transfer-Encoding: 8bit\r\n"
        "\r\n" + text
    )
    try:
        if port == 465:
            server = smtplib.SMTP_SSL(host, port, timeout=TIMEOUT)
        else:
            server = smtplib.SMTP(host, port, timeout=TIMEOUT)
        try:
            if use_tls and port != 465:
                server.starttls(context=ssl.create_default_context())
            if password:
                server.login(user, password)
            server.sendmail(user, to, msg.encode("utf-8"))
        finally:
            server.quit()
    except NotifierError:
        raise
    except Exception as exc:
        raise NotifierError(_friendly(exc, lang)) from exc
    return {"ok": True}


SENDERS = {
    "bale": send_bale,
    "eitaa": send_eitaa,
    "telegram": send_telegram,
    "webhook": send_webhook,
    "email": send_email,
}


def send_text(cfg: dict, text: str, lang: str = "fa") -> dict:
    """Dispatch a text message through the channel described by ``cfg``."""
    kind = (cfg.get("kind") or "").strip().lower()
    sender = SENDERS.get(kind)
    if sender is None:
        raise NotifierError(tr(lang, "nt_bad_kind").format(kind=kind))
    return sender(cfg, text, lang)


def send_all(channels: list[dict], text: str,
             lang: str = "fa") -> list[tuple[str, bool, str]]:
    """Send to every enabled channel; returns [(name, ok, detail), ...]."""
    results = []
    for ch in channels:
        if not ch.get("enabled", True):
            continue
        try:
            send_text(ch, text, lang)
            results.append((ch.get("name") or ch.get("kind"), True, "OK"))
        except NotifierError as exc:
            results.append((ch.get("name") or ch.get("kind"), False, str(exc)))
    return results
