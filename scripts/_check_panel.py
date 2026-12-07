"""scripts/_check_panel.py — the phone panel must serve both languages.

Starts the real web server on a free loopback port for each language and
checks the served HTML: the language token is substituted, the document
declares the right lang/dir, and the English page carries no Persian text
outside the strings the panel legitimately keeps (none, in fact).

    .venv/Scripts/python.exe scripts/_check_panel.py
"""
import os
import re
import sys
import urllib.request

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app4 import webremote  # noqa: E402

FA = re.compile(r"[\u0600-\u06FF]")


def fetch(port: int, path: str = "/") -> str:
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as r:
        return r.read().decode("utf-8")


def main() -> int:
    fails = []

    def check(name, ok, detail=""):
        print(f"  {'PASS' if ok else 'FAIL'}  {name}{(' — ' + detail) if detail else ''}")
        if not ok:
            fails.append(name)

    for lang, expect_dir in (("fa", "rtl"), ("en", "ltr")):
        port = webremote.start(0, {"language": lang, "remote": {}})
        try:
            html = fetch(port)
        finally:
            webremote.stop()

        check(f"[{lang}] panel served", "<html" in html)
        check(f"[{lang}] no template tokens left", "__NM_" not in html)
        check(f"[{lang}] language injected", f'const LANG = "{lang}"' in html)
        check(f"[{lang}] dir={expect_dir} set by script", expect_dir in html)
        if lang == "en":
            # The page carries both string tables on purpose; only the markup
            # and the code outside them must be Persian-free in English.
            outside = re.sub(r"const LANG = .*?const STR=", "", html, flags=re.S)
            leaks = [ln.strip()[:70] for ln in outside.splitlines()
                     if FA.search(ln) and "data-i18n" not in ln]
            check("[en] no stray Persian outside the i18n tables",
                  not leaks, f"{len(leaks)}: {leaks[:2]}")
            check("[en] title is English", "Network Monitor — remote panel" in html)

    print(f"\n{len(fails)} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    raise SystemExit(main())
