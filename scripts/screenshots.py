"""Capture README screenshots of the running app and of the redlined Word file.

    streamlit run app/streamlit_app.py &
    pip install playwright && python scripts/screenshots.py --chrome /usr/bin/google-chrome
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import tempfile
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from contract_risk import analyze_file  # noqa: E402
from contract_risk.redline import redline_docx  # noqa: E402

OUT = ROOT / "docs" / "images"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://localhost:8501")
    ap.add_argument("--chrome", default=None)
    args = ap.parse_args()
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=args.chrome) if args.chrome else p.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=1.5)
        page.goto(args.url)
        page.wait_for_selector("text=Issues found", timeout=60_000)
        page.wait_for_timeout(2500)
        page.screenshot(path=OUT / "overview.png")
        page.get_by_role("tab", name="Export").click()
        page.wait_for_timeout(1500)
        page.screenshot(path=OUT / "export.png")

        page.locator('[data-testid="stSidebar"] [data-testid="stSelectbox"] input').first.click()
        page.get_by_role("option", name="Real CNET Promotion 1998").click()
        page.wait_for_timeout(3500)
        page.get_by_role("tab", name="Findings").click()
        page.wait_for_timeout(1000)
        page.screenshot(path=OUT / "real_contract.png")
        page.get_by_role("tab", name="Key terms").click()
        page.wait_for_timeout(1500)
        page.get_by_text("Exclusivity", exact=True).first.click()
        page.wait_for_timeout(1500)
        page.get_by_role("tab", name="Key terms").evaluate("el => el.scrollIntoView({block: 'start'})")
        page.wait_for_timeout(800)
        page.screenshot(path=OUT / "key_terms.png")
        browser.close()

    # First page of the tracked-changes file, rendered by LibreOffice.
    data, _ = redline_docx(analyze_file(ROOT / "data/samples/freelance_web_dev_risky.txt"))
    with tempfile.TemporaryDirectory() as tmp:
        docx_path = Path(tmp) / "redline.docx"
        docx_path.write_bytes(data)
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp, docx_path], check=True,
                       capture_output=True)
        subprocess.run(["pdftoppm", "-r", "110", "-png", "-singlefile", Path(tmp) / "redline.pdf",
                        OUT / "word_redline"], check=True)
    print(f"saved to {OUT}")


if __name__ == "__main__":
    main()
