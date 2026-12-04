#!/usr/bin/env python3
"""The link to the paper, in every place the page has one.

  python tools/paper_link.py online 2612.01234   # the preprint is listed on arXiv
  python tools/paper_link.py pending             # back to "arXiv, soon"
  python tools/paper_link.py qr                  # draw the QR code again (needs: pip install segno)

`online` and `pending` set everything that depends on the listing: the forward
(paper/index.html) and, between their markers in index.html, the Paper button in the title
block and the BibTeX entry. Both can be run again at any time.

The QR code (assets/img/paper-qr.png and .svg, for slides, posters and video; the page itself
does not show it) holds a fixed address of the project page, ADDRESS below, and never the
arXiv address: the forward at that address leads to arXiv, so the code never has to change.
"""
from __future__ import annotations

import argparse
import re
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
ADDRESS = "https://ai-sound-design.github.io/paper"
SHOWN = ADDRESS.split("//", 1)[1]

ICON = ('<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M14 3H7a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V8z"/>'
        '<path d="M14 3v5h5M9 13h6M9 17h6"/></svg>')
BUTTON = {
    "pending": """    <span class="btn is-off" aria-disabled="true" title="The preprint is on its way to arXiv">
      %(icon)s
      Paper <small>arXiv, soon</small>
    </span>""",
    "online": """    <a class="btn" href="%(url)s" rel="noopener">
      %(icon)s
      Paper <small>arXiv</small>
    </a>""",
}

# The key is the one arXiv exports. "Anes Silveira, Rodolfo": a compound surname, as Google Scholar lists him; written
# "Rodolfo Anes Silveira", BibTeX would take Silveira alone for the surname
BIBTEX = """<pre><code id="bibtex-paper">@misc{weber2026syntheticreferenceaudiogenerated,
  title         = {Synthetic Reference Audio: Generated Sound as an
                   Intermediate Step to Real Library Recordings in
                   Film Sound Design},
  author        = {Christoph Johannes Weber and Ludwig Degenhardt and
                   Anes Silveira, Rodolfo and Andreas Butz and Sylvia Rothe},
  year          = {2026},
%(last)s
}</code></pre>"""
LAST = {
    "pending": "  note          = {Preprint}",
    "online": ("  eprint        = {%(id)s},\n  archivePrefix = {arXiv},\n  primaryClass  = {%(primary)s},\n"
               "  url           = {https://arxiv.org/abs/%(id)s}"),
}

FORWARD = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Synthetic Reference Audio: the paper</title>
<meta name="robots" content="noindex">
<!-- Where the QR code leads. Written by tools/paper_link.py; do not move this file. -->
<meta http-equiv="refresh" content="0; url=%(to)s">
<script>location.replace("%(to)s");</script>
</head>
<body>
<p>%(text)s</p>
</body>
</html>
"""
FORWARD_TEXT = {
    "pending": 'The preprint of <cite>Synthetic Reference Audio</cite> is on its way to arXiv. <a href="%(to)s">To the project page</a>',
    "online": '<cite>Synthetic Reference Audio</cite> is on arXiv: <a href="%(to)s">arXiv:%(id)s</a>',
}


def between(text: str, name: str, block: str) -> str:
    """`text` with `block` between the markers <!--NAME--> and <!--/NAME-->."""
    start, end = "<!--%s-->" % name, "<!--/%s-->" % name
    if text.count(start) != 1 or text.count(end) != 1:
        raise SystemExit("index.html: the markers %s and %s must be there exactly once" % (start, end))
    a, b = text.index(start) + len(start), text.index(end)
    indent = text[text.rfind("\n", 0, text.index(start)) + 1:text.index(start)]
    return text[:a] + "\n" + block + "\n" + indent + text[b:]


def arxiv_id(given: str) -> str:
    """2612.01234 from that number, with or without version, `arXiv:` or the address in front."""
    found = re.fullmatch(r"(?:https?://arxiv\.org/(?:abs|pdf)/|arxiv:)?(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?", given.strip(), re.IGNORECASE)
    if not found:
        raise SystemExit("not an arXiv number: %s (expected something like 2612.01234)" % given)
    return found.group(1)


def write_state(state: str, number: str = "", primary: str = "cs.SD") -> None:
    values = {"icon": ICON, "id": number, "primary": primary,
              "url": "https://arxiv.org/abs/" + number}
    page = SITE / "index.html"
    text = page.read_text(encoding="utf-8")
    text = between(text, "PAPER-BUTTON", BUTTON[state] % values)
    text = between(text, "PAPER-BIBTEX", BIBTEX % {"last": LAST[state] % values})
    page.write_text(text, encoding="utf-8", newline="\n")

    to = values["url"] if state == "online" else "../"
    forward = SITE / "paper" / "index.html"
    forward.parent.mkdir(exist_ok=True)
    forward.write_text(FORWARD % {"to": to, "text": FORWARD_TEXT[state] % {"to": to, "id": number}}, encoding="utf-8", newline="\n")
    print("paper %s: Paper button and BibTeX in index.html; %s forwards to %s"
          % (state + (" as arXiv:" + number if number else ""), SHOWN, values["url"] if state == "online" else "the project page"))


def draw_qr() -> None:
    try:
        import segno
    except ImportError:
        raise SystemExit("drawing the QR code needs segno: pip install segno")
    code = segno.make(ADDRESS, error="q", micro=False, boost_error=True)
    images = SITE / "assets" / "img"
    # the quiet zone of four modules is part of both files, so they can be placed anywhere
    code.save(str(images / "paper-qr.svg"), border=4, dark="#080b10", light="#ffffff", xmldecl=False, svgns=True, nl=False, omitsize=True)
    code.save(str(images / "paper-qr.png"), border=4, scale=24, dark="#000000", light="#ffffff")
    print("QR code for %s (version %s, error correction %s): assets/img/paper-qr.png and .svg, for slides, posters and video"
          % (ADDRESS, code.version, code.error))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    commands = parser.add_subparsers(dest="command", required=True)
    online = commands.add_parser("online", help="the preprint is listed on arXiv")
    online.add_argument("arxiv", help="arXiv number or address, e.g. 2612.01234")
    online.add_argument("--primary-class", default="cs.SD", help="primary class for the BibTeX entry, as arXiv lists it (default: cs.SD)")
    commands.add_parser("pending", help='back to "arXiv, soon"')
    commands.add_parser("qr", help="draw the QR code again")
    args = parser.parse_args()
    if args.command == "online":
        write_state("online", arxiv_id(args.arxiv), args.primary_class)
    elif args.command == "pending":
        write_state("pending")
    else:
        draw_qr()


if __name__ == "__main__":
    main()
