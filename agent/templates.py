"""Ready-made HTML invitations.

Every .html file in email_templates/ can be picked in the dashboard. The file itself is never
modified. At send time a few things are filled in on a copy:
  * {name} / {first_name}, with a formal salutation (recipient names are never used)
  * the working one-click unsubscribe link
  * the "why you got this" + postal address line (required before anything may be sent)
"""

from __future__ import annotations

import html as htmllib
import re
from pathlib import Path

TEMPLATE_DIR = Path(__file__).parent.parent / "email_templates"

# Optional extras per template (file name without .html). Files not listed here work too.
META = {
    "jimex_2027_electrical": {
        "label": "JIMEX 2027 - Electrical, Automation, Solar & Energy Expo",
        "subject": "Invitation to JIMEX 2027, Amman (14-17 June)",
    },
}

# <a href="mailto:...?subject=Unsubscribe..."> or href="{unsubscribe_url}"
_UNSUB_HREF_RE = re.compile(
    r"""(href\s*=\s*)(["'])(?:mailto:[^"']*subject=Unsubscribe[^"']*|\{\s*unsubscribe_url\s*\})\2""", re.I
)


def list_templates() -> list[dict]:
    out = []
    for path in sorted(TEMPLATE_DIR.glob("*.html")):
        meta = META.get(path.stem, {})
        out.append({"id": path.stem, "label": meta.get("label") or path.stem.replace("_", " "),
                    "subject": meta.get("subject", "")})
    return out


def load_template(template_id: str) -> str:
    # Look the id up among real files, so a crafted id can never read another file.
    for path in TEMPLATE_DIR.glob("*.html"):
        if path.stem == template_id:
            return path.read_text(encoding="utf-8")
    raise ValueError(f"Email template not found: {template_id!r}")


def render(template_id: str, salutation: str, unsub: str, footer_note: str) -> str:
    """footer_note is already HTML-escaped plain text."""
    page = load_template(template_id)

    page = re.sub(r"\{\s*(name|first_name)\s*\}", salutation, page, flags=re.I)

    href = htmllib.escape(unsub, quote=True)
    page, links = _UNSUB_HREF_RE.subn(lambda m: f"{m.group(1)}{m.group(2)}{href}{m.group(2)}", page)

    link = "" if links else f'<br><a href="{href}" style="color:#666666">Unsubscribe</a>'
    extra = (
        '<p style="margin:0;padding:10px 16px;text-align:center;font-family:Arial,Helvetica,sans-serif;'
        f'font-size:12px;line-height:18px;color:#666666">{footer_note}{link}</p>'
    )
    head, sep, tail = page.rpartition("</body>")
    return f"{head}{extra}\n{sep}{tail}" if sep else page + extra


def visible_html(page: str) -> str:
    """Drops comments, <head> and the hidden preview line, ready for the plain-text twin."""
    page = re.sub(r"(?s)<!--.*?-->", "", page)
    page = re.sub(r"(?is)<head\b.*?</head>", "", page)
    page = re.sub(r"""(?is)<div\b[^>]*style\s*=\s*["'][^"']*display\s*:\s*none[^>]*>.*?</div>""", "", page)
    return "\n".join(line.strip() for line in page.splitlines())
