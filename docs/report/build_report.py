"""Builds the PDF report: fills links.json into report.html, prints it with Chrome.

    python3 docs/report/build_report.py

Output: docs/report/<studentnumber>_<Firstname>_<Lastname>.pdf
(the file name format the instructor asked for)
"""
import json
import shutil
import subprocess
import tempfile
import unicodedata
from pathlib import Path

HERE = Path(__file__).resolve().parent
CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    shutil.which("google-chrome") or "", shutil.which("chromium") or "", shutil.which("chromium-browser") or "",
]


def ascii_name(text: str) -> str:
    text = text.replace("ı", "i").replace("İ", "I")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def main():
    links = json.loads((HERE / "links.json").read_text(encoding="utf-8"))
    html = (HERE / "report.html").read_text(encoding="utf-8")
    for key, value in links.items():
        html = html.replace("{{" + key + "}}", value)
    filled = HERE / "_report_filled.html"
    filled.write_text(html, encoding="utf-8")

    first, *rest = links["student_name"].split()
    pdf_name = f"{links['student_number']}_{ascii_name(first)}_{ascii_name('_'.join(rest))}.pdf"
    pdf = HERE / pdf_name
    chrome = next(c for c in CHROME_CANDIDATES if c and Path(c).exists())
    with tempfile.TemporaryDirectory() as profile:
        subprocess.run([chrome, "--headless=new", "--disable-gpu", f"--user-data-dir={profile}",
                        "--no-pdf-header-footer", f"--print-to-pdf={pdf}", filled.as_uri()],
                       check=True, capture_output=True)
    filled.unlink()
    print("written:", pdf)


if __name__ == "__main__":
    main()
