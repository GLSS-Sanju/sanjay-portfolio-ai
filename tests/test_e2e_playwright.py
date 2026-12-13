"""Playwright Chromium E2E test suite for Sanjay Portfolio."""
import os
import re
import sys
import time
import subprocess
from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BASE = os.environ.get("TEST_BASE_URL", "http://127.0.0.1:5000")
VENV_PY = os.path.join(ROOT, "venv", "Scripts", "python.exe")
PY_BIN = VENV_PY if os.path.exists(VENV_PY) else sys.executable

BAD_CONTENT = re.compile(
    r"pesiams|pes\s*iams|pes\s+institute|pes\s+pu|jss\s+college|national\s+service\s+scheme|\bnss\b|\byfs\b|youth\s+for\s+seva|mera\s+yuva|volunteer",
    re.I,
)

checks = []
def ok(name, cond, detail=""):
    checks.append((cond, name, detail))
    print(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))


def run():
    server = None
    if BASE.startswith("http://127.0.0.1"):
        env = os.environ.copy()
        env["FLASK_DEBUG"] = "0"
        env["PORT"] = "5000"
        server = subprocess.Popen(
            [PY_BIN, os.path.join(ROOT, "backend", "app.py")],
            cwd=ROOT,
            env=env,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        time.sleep(2.5)

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)
            ctx = browser.new_context(viewport={"width": 1280, "height": 800})
            page = ctx.new_page()

            # 1. Home, content rule & cookie consent
            page.goto(BASE, wait_until="domcontentloaded")
            page.wait_for_selector("#loader.hide", state="attached", timeout=5000)
            ok("Home title loaded", "Sanjay" in page.title(), page.title())
            nav_footer_txt = (page.locator("header").inner_text() + " " + page.locator("footer").inner_text()).lower()
            ok("No visible admin/login button in header or footer", "admin" not in nav_footer_txt and "login" not in nav_footer_txt)
            ok("No college/NSS/YFS text on home", BAD_CONTENT.search(page.inner_text("body")) is None)

            # 2. Orbiting planets intact and zero admin link
            ok("Orbiting tech planet icons render around photo", page.locator(".orbit-wrap .orbit-icon").count() >= 10)
            ok("No orbiting admin login link around photo", page.locator('.orbit-wrap a[href="/admin-console"]').count() == 0)

            # 3. Resume download links (PDF + DOCX) resolve HTTP 200
            r_pdf = page.request.get(BASE + "/assets/Sanjay_GL_Resume.pdf")
            r_docx = page.request.get(BASE + "/assets/Sanjay_GL_Resume.docx")
            ok("Resume PDF endpoint returns 200", r_pdf.status == 200)
            ok("Resume DOCX endpoint returns 200", r_docx.status == 200)

            # 4. Cookie banner Accept
            banner = page.locator("#cookie-consent-banner")
            ok("Cookie consent banner visible", banner.is_visible())
            banner.get_by_role("button", name="Accept").click()
            page.wait_for_timeout(300)
            ok("Cookie banner closes on Accept", not banner.is_visible())

            # 5. Chat XSS safety + recruiter Q&A
            page.locator("#chat-toggle").click()
            page.wait_for_timeout(200)
            page.locator("#chat-input").fill("<img src=x onerror=window.__xss=1> What programming languages has Sanjay learned?")
            page.locator("#chat-send").click()
            page.wait_for_timeout(1200)
            ok("XSS did not execute in chat", page.evaluate("window.__xss === undefined"))
            ok("Chat replies with Python", "Python" in page.locator("#chat-body").inner_text())

            # 6. Projects, Privacy, 404, and removed Admin routes return 404
            page.goto(BASE + "/projects", wait_until="domcontentloaded")
            ok("Projects page shows 117", "117" in page.content())
            ok("No college/NSS/YFS text on projects", BAD_CONTENT.search(page.inner_text("body")) is None)

            page.goto(BASE + "/privacy", wait_until="domcontentloaded")
            ok("Privacy mentions DPDP Act 2023", "DPDP" in page.inner_text("body"))

            resp404 = page.goto(BASE + "/nonexistent-route-check", wait_until="domcontentloaded")
            ok("Custom 404 page status", resp404.status == 404)

            resp_adm = page.goto(BASE + "/admin-console", wait_until="domcontentloaded")
            ok("Removed /admin-console returns 404", resp_adm.status == 404)

            # 7. Mobile viewport overflow check (320px)
            page.set_viewport_size({"width": 320, "height": 640})
            page.goto(BASE, wait_until="domcontentloaded")
            overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
            ok("No horizontal page overflow at 320px", not overflow)

            browser.close()
    finally:
        if server:
            server.terminate()
            try:
                server.wait(timeout=5)
            except Exception:
                server.kill()

    passed = sum(1 for c, _, _ in checks if c)
    failed = sum(1 for c, _, _ in checks if not c)
    print(f"\n=== PLAYWRIGHT E2E: {passed} PASSED, {failed} FAILED out of {len(checks)} ===")
    sys.exit(0 if failed == 0 else 1)


if __name__ == "__main__":
    run()
