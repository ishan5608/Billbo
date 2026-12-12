"""Billbo's logo and the Master Accountant mascot, drawn as plain SVG so they stay sharp at any size.

    python design/make_brand.py     (writes prototype/web/logo.svg, favicon.svg and web/mascot/*.svg)

Palette (Ishan, 12 Dec 2026): charcoal #222629, graphite #474B4F, slate #6B6E70, lime #86C232, moss #61892F.
The mascot is a bill (a till receipt) who became a chartered accountant: a green eyeshade, round glasses, a
pencil behind nothing, and the receipt's torn edge for a hem. Every part has an id so it can be animated later
(blink: #eyes, bob: the whole svg, wave: #arm-right).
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


# ---------- the Master Accountant ----------
def zigzag(x0=50, x1=150, top=196, low=206, teeth=8):
    pts, step = [], (x1 - x0) / (teeth * 2)
    for i in range(1, teeth * 2 + 1):
        pts.append(f"L{x1 - step * i:.2f} {low if i % 2 else top}")
    return " ".join(pts)


BODY = f"M50 42 Q50 24 68 24 H132 Q150 24 150 42 V196 {zigzag()} Z"
def stroke(w=4):
    return f'stroke="{INK}" stroke-width="{w}" stroke-linejoin="round" stroke-linecap="round"'


STROKE = stroke()


def limb(d):
    """An arm: a paper-coloured noodle with a charcoal outline, so it reads on dark and light backgrounds."""
    return (f'<path d="{d}" fill="none" stroke="{INK}" stroke-width="13" stroke-linecap="round"/>'
            f'<path d="{d}" fill="none" stroke="{PAPER}" stroke-width="6" stroke-linecap="round"/>')


def eyes(kind):
    if kind == "happy":   # closed, smiling eyes behind the glasses
        return (f'<g id="eyes" fill="none" {STROKE}><path d="M72 86 Q79 78 86 86"/><path d="M114 86 Q121 78 128 86"/></g>')
    dx, dy = {"up": (3, -4), "normal": (0, 0), "wide": (0, -1)}[kind]
    r = 6.5 if kind == "wide" else 5.5
    return (f'<g id="eyes"><circle cx="{79 + dx}" cy="{84 + dy}" r="{r}" fill="{INK}"/><circle cx="{121 + dx}" cy="{84 + dy}" r="{r}" fill="{INK}"/>'
            f'<circle cx="{81 + dx}" cy="{82 + dy}" r="1.9" fill="#fff"/><circle cx="{123 + dx}" cy="{82 + dy}" r="1.9" fill="#fff"/></g>')


def mouth(kind):
    return {
        "smile": f'<path id="mouth" d="M88 108 Q100 118 112 108" fill="none" {STROKE}/>',
        "open": (f'<path id="mouth" d="M86 106 Q100 126 114 106 Z" fill="{INK}" {STROKE}/>'
                 f'<path d="M93 114 Q100 119 107 114 Q100 111 93 114Z" fill="{LIME}"/>'),
        "hmm": f'<path id="mouth" d="M92 112 Q99 108 108 111" fill="none" {STROKE}/>',
        "o": f'<ellipse id="mouth" cx="100" cy="112" rx="5" ry="6" fill="{INK}"/>',
    }[kind]


def head(eye_kind, mouth_kind, brows=False):
    brow = (f'<g id="brows" fill="none" {STROKE}><path d="M68 60 Q78 55 88 59"/><path d="M112 59 Q122 55 132 60"/></g>'
            if brows else "")
    return (
        # eyeshade visor: a band round the head and a translucent green brim
        f'<g id="visor"><path d="M50 44 H150 V54 H50Z" fill="{MOSS}"/>'
        f'<path d="M40 56 Q100 74 160 56 L150 46 Q100 58 50 46Z" fill="{LIME}" {STROKE}/></g>'
        f'{brow}'
        # glasses
        f'<g id="glasses"><circle cx="79" cy="84" r="16" fill="#fff" fill-opacity=".55" {STROKE}/>'
        f'<circle cx="121" cy="84" r="16" fill="#fff" fill-opacity=".55" {STROKE}/>'
        f'<path d="M95 82 Q100 77 105 82" fill="none" {STROKE}/></g>'
        f'{eyes(eye_kind)}'
        f'<g id="cheeks" fill="{LIME}" fill-opacity=".45"><ellipse cx="62" cy="106" rx="7" ry="4"/><ellipse cx="138" cy="106" rx="7" ry="4"/></g>'
        f'{mouth(mouth_kind)}'
        f'<g id="bowtie"><path d="M100 128 L86 121 V135 Z M100 128 L114 121 V135 Z" fill="{LIME}" {stroke(3)}/>'
        f'<circle cx="100" cy="128" r="3.6" fill="{MOSS}" {stroke(3)}/></g>')


LINES = (f'<g id="print" stroke-linecap="round"><path d="M68 148 H132 M68 160 H118 M68 172 H126" stroke="#C9CCCB" stroke-width="5"/>'
         f'<path d="M68 186 H100" stroke="{INK}" stroke-width="5"/>'
         f'<path d="M110 186 L116 192 L130 177" fill="none" stroke="{MOSS}" stroke-width="5" stroke-linejoin="round"/></g>')

PENCIL = (f'<g id="pencil"><path d="M0 0 L8 -4 L40 -4 L40 4 L8 4 Z" fill="{LIME}" {STROKE}/>'
          f'<path d="M0 0 L8 -4 L8 4 Z" fill="#E9D7B0" {STROKE}/><circle cx="1.5" cy="0" r="1.8" fill="{INK}"/>'
          f'<path d="M40 -4 H46 V4 H40" fill="{SLATE}" {STROKE}/></g>')


def hand(x, y):
    return f'<circle cx="{x}" cy="{y}" r="9" fill="{PAPER}" {STROKE}/>'


def arms(pose):
    if pose == "idle":       # left hand relaxed, right hand holding the pencil up
        return (f'<g id="arm-left">{limb("M52 132 Q36 142 30 158")}{hand(29, 160)}</g>'
                f'<g id="arm-right">{limb("M148 130 Q164 122 170 106")}'
                f'<g transform="translate(160 118) rotate(-62) scale(1.2)">{PENCIL}</g>{hand(170, 104)}</g>')
    if pose == "thinking":   # hand at the chin, pencil tapping
        return (f'<g id="arm-left">{limb("M52 134 Q38 146 34 160")}{hand(33, 162)}</g>'
                f'<g id="arm-right">{limb("M148 140 Q142 142 132 136")}'
                f'<g transform="translate(166 96) rotate(128) scale(1.15)">{PENCIL}</g>{hand(130, 134)}</g>')
    if pose == "happy":      # both arms up
        return (f'<g id="arm-left">{limb("M52 128 Q34 112 30 88")}{hand(30, 84)}</g>'
                f'<g id="arm-right">{limb("M148 128 Q166 112 170 88")}'
                f'<g transform="translate(176 92) rotate(-100) scale(1.2)">{PENCIL}</g>{hand(170, 84)}</g>')
    if pose == "alert":      # one finger up: "one thing first"
        return (f'<g id="arm-left">{limb("M52 134 Q38 146 34 160")}{hand(33, 162)}</g>'
                f'<g id="arm-right">{limb("M148 128 Q166 116 168 92")}'
                f'{limb("M168 84 V66")}{hand(168, 90)}</g>')
    raise ValueError(pose)


def extras(pose):
    if pose == "thinking":
        return (f'<g id="thought"><circle cx="160" cy="38" r="4" fill="{PAPER}" {stroke(3)}/>'
                f'<circle cx="171" cy="24" r="6" fill="{PAPER}" {stroke(3)}/>'
                f'<rect x="168" y="-10" width="52" height="28" rx="14" fill="{PAPER}" {stroke(3)}/>'
                f'<g fill="{INK}"><circle cx="182" cy="4" r="3"/><circle cx="194" cy="4" r="3"/><circle cx="206" cy="4" r="3"/></g></g>')
    if pose == "happy":
        star = lambda x, y, s: (f'<path d="M{x} {y - s} Q{x} {y} {x + s} {y} Q{x} {y} {x} {y + s} Q{x} {y} {x - s} {y} '
                                f'Q{x} {y} {x} {y - s}Z" fill="{LIME}"/>')
        return f'<g id="sparkles">{star(18, 60, 9)}{star(184, 58, 8)}{star(8, 104, 5)}{star(196, 100, 6)}</g>'
    if pose == "alert":
        return (f'<g id="badge"><circle cx="186" cy="40" r="15" fill="{AMBER}" {stroke(3)}/>'
                f'<path d="M186 31 V42" stroke="{INK}" stroke-width="4" stroke-linecap="round"/><circle cx="186" cy="49" r="2.4" fill="{INK}"/></g>')
    return ""


POSES = {  # file name: (pose, eyes, mouth, brows, what it is for)
    "master": ("idle", "normal", "smile", False, "Idle: answering, ready to help"),
    "master-thinking": ("thinking", "up", "hmm", False, "Thinking: waiting for the AI"),
    "master-happy": ("happy", "happy", "open", False, "Happy: all checks pass, return filed"),
    "master-alert": ("alert", "wide", "o", False, "Alert: a due date, held-back credit or a notice"),
}


def mascot(pose, eye_kind, mouth_kind, brows, title):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-14 -16 232 252" role="img" aria-label="Billbo Master Accountant">'
            f'<title>Billbo Master Accountant ({title})</title>'
            f'<ellipse id="shadow" cx="100" cy="226" rx="46" ry="7" fill="#000" fill-opacity=".22"/>'
            f'<g id="master"><path id="body" d="{BODY}" fill="{PAPER}" {STROKE}/>{LINES}{head(eye_kind, mouth_kind, brows)}'
            f'{arms(pose)}{extras(pose)}</g></svg>\n')


def avatar():
    """Head and shoulders only, for chat bubbles and notifications later."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="34 18 132 116" role="img" aria-label="Billbo Master Accountant">'
            f'<title>Billbo Master Accountant</title><defs><clipPath id="c"><rect x="34" y="18" width="132" height="116" rx="58"/></clipPath></defs>'
            f'<rect x="34" y="18" width="132" height="116" rx="58" fill="{GRAPHITE}"/>'
            f'<g clip-path="url(#c)"><path d="{BODY}" fill="{PAPER}" {STROKE}/>{head("normal", "smile")}</g></svg>\n')


def main():
    logo_files()
    d = OUT / "mascot"
    d.mkdir(exist_ok=True)
    for name, (pose, e, m, brows, title) in POSES.items():
        (d / f"{name}.svg").write_text(mascot(pose, e, m, brows, title), encoding="utf-8")
    (d / "master-avatar.svg").write_text(avatar(), encoding="utf-8")
    print("wrote", ", ".join(sorted(p.name for p in d.glob("*.svg"))), "and the logo files")


if __name__ == "__main__":
    main()
