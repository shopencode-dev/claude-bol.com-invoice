#!/usr/bin/env python3
"""Build the settings artifact: templates/settings.html plus the default invoice template.

The page needs the default template, a made-up invoice per language and the lists
of required fields for its live preview. They are filled in here so they exist only once.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import invoice  # noqa: E402
import render  # noqa: E402


def build():
    samples = {code: invoice.sample_context(code) for code in invoice.LANGUAGES}
    boot = json.dumps({
        "template": render.DEFAULT_TEMPLATE.read_text(encoding="utf-8"),
        "samples": samples, "required": {code: render.required_fields(sample) for code, sample in samples.items()},
    }, ensure_ascii=False).replace("<", "\\u003c")
    page = (render.ROOT / "templates" / "settings.html").read_text(encoding="utf-8")
    version = json.loads((render.ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))["version"]
    for placeholder, value in (("__VERSION__", version), ('"__BOOT__"', boot)):
        if page.count(placeholder) != 1:
            raise SystemExit(f"settings.html must contain {placeholder} exactly once")
        page = page.replace(placeholder, value)
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--out", required=True, help="file to write, e.g. <work folder>/index.html")
    target = Path(parser.parse_args().out)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build(), encoding="utf-8")
    print(target.resolve())
