"""Save the dashboard's report view as docs/Executive-Report.pdf, and its pages as README screenshots.

The report uses the same data, calculations and charts as the dashboard, so the two cannot disagree.
Needs Google Chrome or `playwright install chromium`.
"""
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import Error, sync_playwright

DOCS = Path(__file__).resolve().parents[1] / "docs"


class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, *_):
        pass


def serve():
    """Serve docs/ on a free local port. Returns the address and the server."""
    server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(DOCS)))
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{server.server_port}/", server


def launch(p):
    try:
        return p.chromium.launch(channel="chrome")
    except Error:
        return p.chromium.launch()


if __name__ == "__main__":
    url, server = serve()
    with sync_playwright() as p:
        browser = launch(p)
        page = browser.new_page(viewport={"width": 703, "height": 1000})  # 186 mm, the printable width of a Letter page
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(url + "#report")
        page.evaluate("document.fonts.ready")
        page.wait_for_timeout(300)
        assert not errors, errors
        foot = '<div style="font:8px Arial;color:#5f6771;width:100%;padding:0 15mm;display:flex;justify-content:space-between"><span>Larkfield Community Shelters (fictional). Synthetic data.</span><span>Page <span class="pageNumber"></span> of <span class="totalPages"></span></span></div>'
        page.pdf(path=str(DOCS / "Executive-Report.pdf"), prefer_css_page_size=True, print_background=True, display_header_footer=True, header_template="<span></span>", footer_template=foot, tagged=True)
        images = DOCS.parent / "documentation/images"
        images.mkdir(exist_ok=True)
        for view, height in (("overview", 1360), ("workforce", 1170), ("finance", 1130), ("operations", 1170), ("scenarios", 1100)):
            shot = browser.new_page(viewport={"width": 1440, "height": height}, device_scale_factor=1.5)
            shot.goto(f"{url}#{view}")
            shot.evaluate("document.fonts.ready")
            shot.wait_for_timeout(200)
            shot.screenshot(path=str(images / f"{view}.png"))
            if view == "overview":  # link preview for shared posts
                shot.set_viewport_size({"width": 1200, "height": 630})
                shot.wait_for_timeout(200)
                shot.screenshot(path=str(DOCS / "preview.png"))
        browser.close()
    server.shutdown()
    print("docs/Executive-Report.pdf, documentation/images")
