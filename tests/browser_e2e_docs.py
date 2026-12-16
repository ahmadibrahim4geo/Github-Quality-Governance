#!/usr/bin/env python3
"""
Real Browser E2E, Accessibility, RTL/LTR, Contrast & Responsive Verification for GQG docs/.

Uses Playwright + Chromium/Chrome/Edge against a live local HTTP server.
Never treats HTTP 200 alone as sufficient proof.
"""

from __future__ import annotations

import argparse
import hashlib
import http.server
import json
import sys
import threading
from pathlib import Path
from typing import Any, Dict, List
from urllib.parse import urldefrag, urlsplit

from playwright.sync_api import sync_playwright

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCS_DIR = REPO_ROOT / "docs"

PAGES = sorted(path.relative_to(DOCS_DIR).as_posix() for path in DOCS_DIR.rglob("*.html"))
PREVIEW_MOUNT = "/Github-Quality-Governance"

VIEWPORTS = [
    {"name": "desktop", "width": 1280, "height": 800},
    {"name": "tablet", "width": 768, "height": 1024},
    {"name": "mobile", "width": 375, "height": 812},
]


def _launch_browser(pw: Any) -> Any:
    for ch in ("chrome", "msedge", None):
        try:
            if ch:
                return pw.chromium.launch(channel=ch, headless=True)
            return pw.chromium.launch(headless=True)
        except Exception:  # noqa: BLE001
            continue
    raise RuntimeError("No Chromium/Chrome/Edge browser available for Playwright.")


def run_browser_e2e(
    published_url: str | None = None,
    axe: Path | None = None,
    check_external: bool = False,
    screenshots_dir: Path | None = None,
) -> Dict[str, Any]:
    class _Handler(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            super().__init__(*args, directory=str(DOCS_DIR), **kwargs)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_GET(self) -> None:
            if not self.path.startswith(PREVIEW_MOUNT + "/"):
                self.send_error(404)
                return
            self.path = self.path[len(PREVIEW_MOUNT):]
            super().do_GET()

    errors: List[str] = []
    results: Dict[str, Any] = {
        "pages_tested": len(PAGES),
        "viewports_tested": [v["name"] for v in VIEWPORTS],
        "console_errors": [],
        "page_errors": [],
        "failed_requests": [],
        "contrast_violations": [],
        "overflow_violations": [],
        "accessibility_violations": [],
        "axe_checked_pages": 0,
        "screenshots": [],
        "external_results": {},
    }

    with http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler) as httpd:
        port = httpd.server_address[1]
        t = threading.Thread(target=httpd.serve_forever, daemon=True)
        t.start()
        base = published_url.rstrip("/") if published_url else f"http://127.0.0.1:{port}{PREVIEW_MOUNT}"
        base_origin = urlsplit(base)._replace(path="", query="", fragment="").geturl()
        links: set[str] = set()

        try:
            with sync_playwright() as pw:
                browser = _launch_browser(pw)
                results["browser_version"] = browser.version
                context = browser.new_context(viewport={"width": 1280, "height": 800})
                try:
                    context.grant_permissions(["clipboard-read", "clipboard-write"], origin=base_origin)
                except Exception:  # noqa: BLE001
                    pass
                page = context.new_page()

                page.on("console", lambda msg: results["console_errors"].append(msg.text) if msg.type == "error" else None)
                page.on("pageerror", lambda exc: results["page_errors"].append(str(exc)))
                page.on("requestfailed", lambda req: results["failed_requests"].append({"url": req.url, "failure": req.failure}))
                page.on(
                    "response",
                    lambda resp: results["failed_requests"].append({"url": resp.url, "status": resp.status})
                    if resp.status >= 400
                    else None,
                )

                # 1. Test index.html bilingual toggle + localStorage persistence + copy button
                page.goto(f"{base}/index.html", wait_until="networkidle")
                assert page.get_attribute("html", "lang") == "ar"
                assert page.get_attribute("html", "dir") == "rtl"
                assert page.locator("#lang-toggle").inner_text().strip() == "English"

                page.click("#lang-toggle")
                assert page.get_attribute("html", "lang") == "en"
                assert page.get_attribute("html", "dir") == "ltr"
                assert page.locator("#lang-toggle").inner_text().strip() == "\u0627\u0644\u0639\u0631\u0628\u064a\u0629"
                assert page.evaluate("window.localStorage.getItem('gqg_docs_lang')") == "en"

                # Navigate to subpage and back -> language preference persists
                page.click("a[href='guides/index.html']")
                page.wait_for_load_state("networkidle")
                assert "guides/index.html" in page.url
                page.goto(f"{base}/index.html", wait_until="networkidle")
                assert page.get_attribute("html", "lang") == "en"

                # Toggle back to Arabic and verify dynamic language-synced guide link + copy button
                page.click("#lang-toggle")
                assert page.get_attribute("html", "lang") == "ar"
                synced_link = page.locator("[data-href-ar][data-href-en]").first
                if synced_link.count() > 0:
                    assert synced_link.get_attribute("href") == synced_link.get_attribute("data-href-ar")
                copy_btn = page.locator("[data-copy-target='quickstart-code']")
                copy_btn.click()
                page.wait_for_timeout(150)
                copied_label = copy_btn.inner_text().strip()
                assert copied_label == "\u062a\u0645 \u0627\u0644\u0646\u0633\u062e", f"Unexpected copy feedback: {copied_label}"
                clip = page.evaluate("navigator.clipboard.readText()")
                expected_code = page.locator("#quickstart-code").text_content()
                assert clip.replace("\r\n", "\n").strip() == (expected_code or "").replace("\r\n", "\n").strip(), "Clipboard mismatch"

                # 2. Keyboard navigation & focus-visible outline check
                page.keyboard.press("Tab")
                focused_tag = page.evaluate("document.activeElement ? document.activeElement.tagName : null")
                assert focused_tag in {"A", "BUTTON"}, f"Unexpected focused element: {focused_tag}"
                outline_style = page.evaluate(
                    "document.activeElement ? getComputedStyle(document.activeElement).outlineStyle : 'none'"
                )
                assert outline_style != "none", "Keyboard focus outline missing!"

                # 3. Traverse all 10 pages across desktop, tablet, mobile viewports + WCAG contrast + RTL pre isolation
                for rel in PAGES:
                    for vp in VIEWPORTS:
                        page.set_viewport_size({"width": vp["width"], "height": vp["height"]})
                        response = page.goto(f"{base}/{rel}", wait_until="networkidle")
                        assert response is not None and response.ok, f"Page unavailable: {rel}"
                        assert page.locator("h1").count() == 1, f"Expected one visible page heading: {rel}"

                        # Overflow check
                        overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth + 2")
                        if overflow:
                            results["overflow_violations"].append({"page": rel, "viewport": vp["name"]})
                        if screenshots_dir and rel == "index.html" and vp["name"] in {"desktop", "mobile"}:
                            screenshots_dir.mkdir(parents=True, exist_ok=True)
                            shot_path = screenshots_dir / f"landing-{vp['name']}.png"
                            page.screenshot(path=str(shot_path), full_page=True)
                            shot_bytes = shot_path.read_bytes()
                            results["screenshots"].append({
                                "page": rel,
                                "viewport": vp["name"],
                                "path": str(shot_path),
                                "bytes": len(shot_bytes),
                                "sha256": hashlib.sha256(shot_bytes).hexdigest(),
                            })

                        # Direction & code isolation on desktop pass
                        if vp["name"] == "desktop":
                            links.update(page.locator("a[href]").evaluate_all("anchors => anchors.map(a => a.href)"))
                            html_lang = page.get_attribute("html", "lang")
                            html_dir = page.get_attribute("html", "dir")
                            if rel.startswith("ar/") or rel == "index.html":
                                assert html_lang == "ar" and html_dir == "rtl", f"Bad AR lang/dir on {rel}"
                            else:
                                assert html_lang == "en" and html_dir == "ltr", f"Bad EN lang/dir on {rel}"

                            pre_dirs = page.evaluate(
                                "Array.from(document.querySelectorAll('pre')).map(p => getComputedStyle(p).direction)"
                            )
                            for pd in pre_dirs:
                                assert pd == "ltr", f"Non-LTR pre block on {rel}: {pd}"

                            # WCAG AA contrast check on key text selectors
                            contrast_issues = page.evaluate(
                                """() => {
                                    function parseRgb(str) {
                                        const m = str.match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
                                        if (!m) return null;
                                        return [Number(m[1]), Number(m[2]), Number(m[3]), m[4] === undefined ? 1 : Number(m[4])];
                                    }
                                    function lum(rgb) {
                                        const a = rgb.slice(0, 3).map(v => {
                                            v /= 255;
                                            return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);
                                        });
                                        return 0.2126 * a[0] + 0.7152 * a[1] + 0.0722 * a[2];
                                    }
                                    function effectiveBg(el) {
                                        let cur = el;
                                        while (cur) {
                                            const c = parseRgb(getComputedStyle(cur).backgroundColor);
                                            if (c && c[3] > 0.85) return c;
                                            cur = cur.parentElement;
                                        }
                                        return [13, 17, 23, 1];
                                    }
                                    const out = [];
                                    for (const el of document.querySelectorAll('h1, h2, p, a, button, .badge, td, th, code')) {
                                        if (!el.innerText || !el.innerText.trim()) continue;
                                        const cs = getComputedStyle(el);
                                        if (cs.visibility === 'hidden' || cs.display === 'none') continue;
                                        const fg = parseRgb(cs.color);
                                        const bg = effectiveBg(el);
                                        if (!fg || !bg) continue;
                                        const l1 = Math.max(lum(fg), lum(bg));
                                        const l2 = Math.min(lum(fg), lum(bg));
                                        const ratio = (l1 + 0.05) / (l2 + 0.05);
                                        const fs = parseFloat(cs.fontSize || '16');
                                        const minReq = fs >= 24 || (fs >= 18.67 && Number(cs.fontWeight) >= 700) ? 3.0 : 4.5;
                                        if (ratio < minReq) {
                                            out.push({tag: el.tagName, text: el.innerText.slice(0, 40), ratio: Number(ratio.toFixed(2)), minReq});
                                        }
                                    }
                                    return out;
                                }"""
                            )
                            for ci in contrast_issues:
                                results["contrast_violations"].append({"page": rel, **ci})
                            if axe is not None:
                                page.add_script_tag(path=axe)
                                accessibility = page.evaluate("""async () => (await axe.run({runOnly: {
                                    type: 'tag', values: ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']
                                }})).violations.map(v => ({id: v.id, impact: v.impact,
                                    nodes: v.nodes.map(n => n.target)}))""")
                                results["axe_checked_pages"] += 1
                                results["accessibility_violations"].extend({"page": rel, **item} for item in accessibility)

                internal = {urldefrag(url)[0] for url in links if url.startswith(base + "/")}
                for url in sorted(internal):
                    response = context.request.get(url, timeout=15000)
                    if not response.ok:
                        errors.append(f"Internal navigation request failed: {url} ({response.status})")
                results["internal_routes_checked"] = len(internal)
                external = {urldefrag(url)[0] for url in links if url.startswith(("http://", "https://")) and urlsplit(url).netloc != urlsplit(base).netloc}
                for url in sorted(external):
                    if not check_external:
                        results["external_results"][url] = "NOT RUN"
                        continue
                    try:
                        response = context.request.get(url, timeout=15000)
                        results["external_results"][url] = response.status
                        if not response.ok:
                            errors.append(f"External navigation request failed: {url} ({response.status})")
                    except Exception as exc:
                        results["external_results"][url] = "BLOCKED"
                        errors.append(f"External navigation could not be verified: {url} ({exc})")

                browser.close()
        finally:
            httpd.shutdown()

    if results["console_errors"] or results["page_errors"] or results["failed_requests"]:
        errors.append("Console/page/network errors occurred.")
    if results["overflow_violations"]:
        errors.append(f"Responsive overflow violations: {results['overflow_violations']}")
    if results["contrast_violations"]:
        errors.append(f"WCAG contrast violations: {results['contrast_violations'][:5]}")
    if results["accessibility_violations"]:
        errors.append("axe-core found WCAG A/AA accessibility violations.")

    results["ok"] = len(errors) == 0
    results["errors"] = errors
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Verify the GQG showcase in a real browser.")
    parser.add_argument("--base-url", help="Check a deployed copy of the candidate showcase.")
    parser.add_argument("--axe", type=Path, help="Path to the installed axe-core axe.min.js.")
    parser.add_argument("--external", action="store_true", help="Verify external navigation links live.")
    parser.add_argument("--screenshots-dir", type=Path, help="Optional directory to capture desktop/mobile PNG screenshots.")
    args = parser.parse_args()
    res = run_browser_e2e(args.base_url, args.axe, args.external, args.screenshots_dir)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    sys.exit(0 if res["ok"] else 1)
