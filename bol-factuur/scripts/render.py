#!/usr/bin/env python3
"""Fill the invoice template and turn it into a PDF, without network access.

  render.py pdf --plan plan.json --out-dir DIR [--logo FILE] [--template FILE]
  render.py check-template --template FILE

The filled page is checked before printing: every legally required field must
be visible and no bank account number may appear, also in a custom template.
"""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_TEMPLATE = ROOT / "templates" / "factuur.html"
MAX_BYTES = 2_000_000  # bol.com accepts at most 2 MB
CSP = ('<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; '
       'style-src \'unsafe-inline\'; img-src data:; font-src data:">')
NO_ENGINE = ("No PDF engine: Chrome or Chromium was not found. "
             "`python3 -m pip install weasyprint==70.0` can be used instead.")

IBAN = re.compile(r"(?<![A-Z0-9])[A-Z]{2}\d{2}(?:[A-Z0-9]{11,30}|(?: [A-Z0-9]{4}){2,7}(?: [A-Z0-9]{1,4})?)(?![A-Z0-9])")


class TemplateProblem(Exception):
    """The template cannot be used; the message is shown to the user."""


# --- checks on the filled page ---------------------------------------------

def find_iban(text):
    """First valid IBAN in the text, or the word IBAN itself; None if absent."""
    if re.search(r"\bIBAN\b", text, re.I):
        return "IBAN"
    for match in IBAN.finditer(text.replace("\u00a0", " ").upper()):
        value = match[0].replace(" ", "")
        if re.fullmatch(r"NL\d{9}B\d{2}", value):
            continue
        if int("".join(str(int(c, 36)) for c in value[4:] + value[:4])) % 97 == 1:
            return value
    return None


class _VisibleText(HTMLParser):
    HIDDEN = {"style", "script", "title", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts, self.depth = [], 0

    def handle_starttag(self, tag, attrs):
        self.depth += tag in self.HIDDEN

    def handle_endtag(self, tag):
        if tag in self.HIDDEN and self.depth:
            self.depth -= 1

    def handle_data(self, data):
        if not self.depth:
            self.parts.append(data)


def required_fields(c):
    """(label, text) of everything that must be readable on the invoice."""
    s, k, i = c["seller"], c["customer"], c["invoice"]
    fields = [
        ("seller legal name", s["legal_name"]), ("seller address", s["street"]), ("seller postcode", s["postcode"]),
        ("seller city", s["city"]), ("seller contact details", s["email"] or s["phone"]),
        ("KVK number", s["kvk"]), ("VAT identification number", s["vat_id"]),
        ("customer name", k["name"]), ("customer address", k["street"]), ("customer postcode and city", k["postcode_city"]),
        ("customer country", k["country"]), ("customer KVK number", k["kvk"]), ("customer VAT number", k["vat_id"]),
        ("invoice number", i["number"]), ("invoice date", i["date"]), ("delivery date", i["delivery_date"]),
        ("bol order number", i["order_number"]),
        ("total excluding VAT", c["totals"]["net"]), ("total including VAT", c["totals"]["gross"]),
    ]
    for line in c["lines"]:
        fields += [("product description", line["title"]), ("quantity", line["quantity"]),
                   ("unit price excluding VAT", line["unit_net"]), ("line amount excluding VAT", line["net"])]
    for group in c["vat_groups"]:
        fields += [("VAT rate", group["rate"]), ("VAT amount", group["vat"])]
    return [(label, text) for label, text in fields if text]


def check_html(html, context):
    parser = _VisibleText()
    parser.feed(html)
    text = " ".join(" ".join(parser.parts).split())
    missing = {label: None for label, value in required_fields(context) if " ".join(value.split()) not in text}
    if missing:
        raise TemplateProblem("required fields missing from the template: " + ", ".join(missing))
    if find_iban("\n".join(" ".join(p.split()) for p in parser.parts)):
        raise TemplateProblem("the invoice may not show a bank account number (IBAN)")


# --- HTML ------------------------------------------------------------------

def load_template(path):
    """HTML file, or the store document {"data": {"html": ...}} saved to a file."""
    text = Path(path).read_text(encoding="utf-8")
    try:
        doc = json.loads(text)
        text = doc.get("data", doc)["html"]
    except (json.JSONDecodeError, AttributeError, KeyError, TypeError):
        pass
    if not isinstance(text, str) or "<" not in text:
        raise TemplateProblem("the template file is empty or not HTML")
    return text


def logo_data_uri(path):
    data = Path(path).read_bytes()
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        kind = "image/png"
    elif data.startswith(b"\xff\xd8\xff"):
        kind = "image/jpeg"
    elif b"<svg" in data[:2000].lower():
        kind = "image/svg+xml"
    else:
        raise TemplateProblem("the logo must be PNG, JPG or SVG")
    return f"data:{kind};base64,{base64.b64encode(data).decode()}"


def build_html(context, template=None, logo=None):
    """Fill the template with escaped values and check the result."""
    try:
        from jinja2 import StrictUndefined, TemplateError
        from jinja2.sandbox import SandboxedEnvironment
    except ImportError as error:
        raise TemplateProblem("Jinja2 is not installed: `python3 -m pip install jinja2==3.1.6`") from error
    if template is None:
        template = DEFAULT_TEMPLATE.read_text(encoding="utf-8")
    context = {**context, "seller": {**context["seller"], "logo": logo or ""}}
    env = SandboxedEnvironment(autoescape=True, undefined=StrictUndefined, trim_blocks=True, lstrip_blocks=True)
    try:
        html = env.from_string(template).render(context)
    except (TemplateError, TypeError, ValueError) as error:
        raise TemplateProblem(f"{type(error).__name__}: {error}") from error
    check_html(html, context)
    head = re.search(r"<head[^>]*>", html, re.I)
    if not head:
        raise TemplateProblem("the template has no <head>")
    return html[:head.end()] + CSP + html[head.end():]


# --- PDF -------------------------------------------------------------------

def find_chrome():
    candidates = [os.environ.get("CHROME_PATH"), "google-chrome", "google-chrome-stable", "chromium",
                  "chromium-browser", "chrome", "/opt/pw-browsers/chromium",
                  "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
                  r"C:\Program Files\Google\Chrome\Application\chrome.exe"]
    for candidate in filter(None, candidates):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def find_engine():
    """('chrome', path), ('weasyprint', None) or None."""
    chrome = find_chrome()
    if chrome:
        return "chrome", chrome
    try:
        from weasyprint.urls import URLFetcher  # noqa: F401  (missing in old versions)
        return "weasyprint", None
    except (ImportError, OSError):
        return None


def _chrome_pdf(chrome, html, target):
    with tempfile.TemporaryDirectory(prefix="bol-factuur-", ignore_cleanup_errors=True) as tmp:
        page = Path(tmp, "factuur.html")
        page.write_text(html, encoding="utf-8")
        command = [chrome, "--headless", "--disable-gpu", "--disable-extensions", "--no-first-run",
                   "--disable-background-networking", "--host-resolver-rules=MAP * ~NOTFOUND",
                   f"--user-data-dir={Path(tmp, 'profile')}", "--no-pdf-header-footer",
                   f"--print-to-pdf={target}"]
        if hasattr(os, "geteuid") and os.geteuid() == 0:
            command.append("--no-sandbox")  # Chrome refuses to start as root otherwise
        try:
            done = subprocess.run([*command, page.as_uri()], capture_output=True, text=True, timeout=90)
        except subprocess.TimeoutExpired as error:
            raise RuntimeError("Chrome did not respond within 90 seconds") from error
        if not target.exists():
            raise RuntimeError("Chrome could not make the PDF: " + done.stderr.strip()[-500:])


def _weasy_pdf(html, target):
    import weasyprint
    from weasyprint.urls import URLFetcher
    fetcher = URLFetcher(allowed_protocols=("data",))
    weasyprint.HTML(string=html, url_fetcher=fetcher).write_pdf(target)


def write_pdf(html, target):
    target = Path(target).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.unlink(missing_ok=True)
    engine = find_engine()
    if not engine:
        raise RuntimeError(NO_ENGINE)
    if engine[0] == "chrome":
        _chrome_pdf(engine[1], html, target)
    else:
        _weasy_pdf(html, target)
    size = target.stat().st_size
    if not target.read_bytes().startswith(b"%PDF-"):
        target.unlink()
        raise RuntimeError("the output is not a valid PDF")
    if size > MAX_BYTES:
        target.unlink()
        raise RuntimeError(f"the PDF is {size / 1e6:.1f} MB; bol.com accepts at most 2 MB. Use a smaller logo")
    return target, size


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("pdf")
    p.add_argument("--plan", required=True)
    p.add_argument("--out-dir", required=True)
    p.add_argument("--logo")
    p.add_argument("--no-logo", action="store_true", help="print the trade name although a logo is set")
    p.add_argument("--template")
    t = sub.add_parser("check-template")
    t.add_argument("--template", required=True)
    args = parser.parse_args(argv)
    try:
        template = load_template(args.template) if args.template else None
        if args.command == "check-template":
            import invoice
            for code, language in invoice.LANGUAGES.items():
                try:
                    build_html(invoice.sample_context(code), template)
                except TemplateProblem as error:
                    raise TemplateProblem(f"{language['name']} invoice: {error}") from error
            print(json.dumps({"status": "ok"}))
            return 0
        plan = json.loads(Path(args.plan).read_text(encoding="utf-8"))
        if plan["logo_asset"] and not args.logo and not args.no_logo:
            raise RuntimeError(f"the profile has a logo ({plan['logo_asset']}); pass its file with --logo")
        html = build_html(plan["context"], template, logo_data_uri(args.logo) if args.logo else None)
        target, size = write_pdf(html, Path(args.out_dir) / plan["filename"])
    except (OSError, ValueError, KeyError, RuntimeError, TemplateProblem) as error:
        print(json.dumps({"status": "error", "message": str(error)}, ensure_ascii=False))
        return 2
    print(json.dumps({"status": "ok", "pdf": str(target), "bytes": size}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
