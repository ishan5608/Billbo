"""Billbo's logo, drawn as plain SVG so it stays sharp at any size.

    python design/make_brand.py     (writes prototype/web/logo.svg, logo-mark.svg and favicon.svg)

Palette (Ishan, 12 Dec 2026): charcoal #222629, graphite #474B4F, slate #6B6E70, lime #86C232, moss #61892F.
The four mascots come from prototype/web/mascots.html via design/extract_mascots.py.
"""
from pathlib import Path

OUT = Path(__file__).resolve().parent.parent / "prototype" / "web"
INK, GRAPHITE, SLATE, LIME, MOSS, PAPER, AMBER = "#222629", "#474B4F", "#6B6E70", "#86C232", "#61892F", "#F4F6F2", "#F2B441"

# ---------- logo ----------
# The mark: a lime bill with a torn edge, two printed lines and a tick: "your bills, sorted".
RECEIPT = ("M9 5.5h14a2 2 0 0 1 2 2V26l-2.5-1.8L20 26l-2.5-1.8L15 26l-2.5-1.8L10 26 7 24.2V7.5a2 2 0 0 1 2-2z")
MARK = (f'<path d="{RECEIPT}" fill="{LIME}"/>'
        f'<path d="M11 10.5h10M11 14.5h7" stroke="{INK}" stroke-width="2" stroke-linecap="round"/>'
        f'<path d="M11.5 19.4l2.4 2.4 5.2-5.3" fill="none" stroke="{INK}" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round"/>')


def logo_files():
    (OUT / "favicon.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><rect width="32" height="32" rx="8" fill="{INK}"/>'
        f'<g transform="translate(0 0.5)">{MARK}</g></svg>\n', encoding="utf-8")
    (OUT / "logo-mark.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="5 4 22 24"><title>Billbo</title>{MARK}</svg>\n', encoding="utf-8")
    # Wordmark lock-up for slides and the deck (text as text: Bahnschrift on Windows, a condensed sans elsewhere).
    (OUT / "logo.svg").write_text(
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 168 40"><title>Billbo</title>'
        f'<g transform="translate(-4 1) scale(1.2)">{MARK}</g>'
        f'<text x="40" y="29" font-family="Bahnschrift, \'DIN Alternate\', \'Roboto Condensed\', Arial Narrow, sans-serif" '
        f'font-size="28" font-weight="600" letter-spacing="-0.4" fill="{PAPER}">Billbo</text></svg>\n', encoding="utf-8")


def main():
    logo_files()
    print("wrote logo.svg, logo-mark.svg and favicon.svg (the mascots come from design/extract_mascots.py)")


if __name__ == "__main__":
    main()
