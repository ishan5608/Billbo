"""Billbo's logo and the Master Accountant mascot, drawn as plain SVG so they stay sharp at any size.

    python design/make_brand.py     (writes prototype/web/logo.svg, favicon.svg and web/mascot/*.svg)

Palette (Ishan, 12 Dec 2026): charcoal #222629, graphite #474B4F, slate #6B6E70, lime #86C232, moss #61892F.
The mascot, the Master Accountant, is a plush lobster in a lime accountant's eyeshade (see the section below).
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


# ---------- the Master Accountant: a plush lobster ----------
# Style (Ishan, 12 Dec): soft and rotund like Meta's Jolly and OpenAI's dots: no outlines, a round body, glossy
# dot eyes, rosy cheeks and one accessory (the accountant's lime eyeshade). Four moods; the thinking mood shows
# three bouncing dots. Each SVG carries its own gentle animation (breathing, blinking, swaying antennae), which
# switches off for people who ask their system for less motion.
SHELL, SHELL_DEEP, SHELL_DARK, BELLY, CHEEK = "#F2654F", "#D9463A", "#B5352C", "#FFE3D6", "#FF9DB0"

DEFS = (f'<defs><radialGradient id="g-body" cx="38%" cy="30%" r="75%"><stop offset="0" stop-color="#FF9A80"/>'
        f'<stop offset=".55" stop-color="{SHELL}"/><stop offset="1" stop-color="{SHELL_DEEP}"/></radialGradient>'
        f'<radialGradient id="g-claw" cx="35%" cy="30%" r="80%"><stop offset="0" stop-color="#FF8C72"/>'
        f'<stop offset="1" stop-color="{SHELL_DEEP}"/></radialGradient>'
        f'<filter id="soft" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="2.2"/></filter></defs>')

ANIM = """<style>
  .breathe { animation: breathe 3.4s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 100%; }
  .blink { animation: blink 4.6s infinite; transform-box: fill-box; transform-origin: 50% 50%; }
  .sway-l { animation: sway 3.8s ease-in-out infinite; transform-box: fill-box; transform-origin: 100% 100%; }
  .sway-r { animation: sway 3.8s ease-in-out infinite reverse; transform-box: fill-box; transform-origin: 0% 100%; }
  .wave { animation: wave 1.2s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 100%; }
  .dot { animation: hop 1.2s ease-in-out infinite; transform-box: fill-box; }
  .dot:nth-child(2) { animation-delay: .15s; } .dot:nth-child(3) { animation-delay: .3s; }
  .pulse { animation: pulse 1.4s ease-in-out infinite; transform-box: fill-box; transform-origin: 50% 50%; }
  .rise { animation: rise 3s ease-in infinite; } .rise.b { animation-delay: 1.1s; } .rise.c { animation-delay: 2s; }
  @keyframes breathe { 0%, 100% { transform: scale(1, 1); } 50% { transform: scale(1.025, .975); } }
  @keyframes blink { 0%, 92%, 100% { transform: scaleY(1); } 95% { transform: scaleY(.1); } }
  @keyframes sway { 0%, 100% { transform: rotate(-3deg); } 50% { transform: rotate(4deg); } }
  @keyframes wave { 0%, 100% { transform: rotate(-8deg); } 50% { transform: rotate(8deg); } }
  @keyframes hop { 0%, 60%, 100% { transform: translateY(0); opacity: .55; } 30% { transform: translateY(-7px); opacity: 1; } }
  @keyframes pulse { 0%, 100% { transform: scale(1); } 50% { transform: scale(1.12); } }
  @keyframes rise { 0% { transform: translateY(0); opacity: 0; } 20% { opacity: .8; } 100% { transform: translateY(-46px); opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
</style>"""


def claw(cx, cy, r=21, angle=0, cls=""):
    """A plush lobster pincer, two rounded fingers with a gap, pointing up before rotation."""
    k = r / 21
    shape = ("M-16 14 Q-25 -4 -13 -23 Q-6 -32 -1 -25 L-3 -9 Q0 -5 3 -9 L6 -27 Q13 -33 18 -22 Q25 -4 16 14 Q0 25 -16 14Z")
    return (f'<g class="{cls}"><g transform="translate({cx} {cy}) rotate({angle}) scale({k})">'
            f'<path d="{shape}" fill="url(#g-claw)" stroke="{SHELL_DARK}" stroke-opacity=".55" stroke-width="1.6"/>'
            f'<ellipse cx="-8" cy="-12" rx="5" ry="8" fill="#fff" fill-opacity=".28" transform="rotate(-15 -8 -12)"/>'
            f'<path d="M-9 10 Q0 15 9 10" fill="none" stroke="{SHELL_DARK}" stroke-opacity=".45" stroke-width="2.4" stroke-linecap="round"/></g></g>')


def arm(x1, y1, x2, y2):
    mx, my = (x1 + x2) / 2, max(y1, y2) + 6
    return f'<path d="M{x1} {y1} Q{mx} {my} {x2} {y2}" fill="none" stroke="{SHELL_DEEP}" stroke-width="12" stroke-linecap="round"/>'


def face(eye="dot", mouth="smile"):
    if eye == "happy":
        eyes = (f'<g fill="none" stroke="{INK}" stroke-width="4.5" stroke-linecap="round">'
                f'<path d="M88 132 Q98 120 108 132"/><path d="M132 132 Q142 120 152 132"/></g>')
    else:
        dx, dy, r = {"dot": (0, 0, 11), "up": (4, -4, 11), "wide": (0, -1, 12.5)}[eye]
        eyes = (f'<g class="blink"><circle cx="{98 + dx}" cy="{130 + dy}" r="{r}" fill="{INK}"/>'
                f'<circle cx="{142 + dx}" cy="{130 + dy}" r="{r}" fill="{INK}"/>'
                f'<circle cx="{102 + dx}" cy="{125 + dy}" r="4" fill="#fff"/><circle cx="{146 + dx}" cy="{125 + dy}" r="4" fill="#fff"/>'
                f'<circle cx="{94.5 + dx}" cy="{135 + dy}" r="1.8" fill="#fff"/><circle cx="{138.5 + dx}" cy="{135 + dy}" r="1.8" fill="#fff"/></g>')
    mouths = {
        "smile": f'<path d="M112 150 Q120 158 128 150" fill="none" stroke="{INK}" stroke-width="3.6" stroke-linecap="round"/>',
        "open": (f'<path d="M110 145 Q120 162 130 145 Z" fill="{INK}" stroke="{INK}" stroke-width="3" stroke-linejoin="round"/>'
                 f'<path d="M114.5 152 Q120 157 125.5 152 Q120 149 114.5 152Z" fill="{CHEEK}"/>'),
        "hmm": f'<path d="M113 150 Q119 146 128 149" fill="none" stroke="{INK}" stroke-width="3.6" stroke-linecap="round"/>',
        "o": f'<ellipse cx="120" cy="150" rx="5" ry="6.2" fill="{INK}"/>',
    }
    cheeks = (f'<g fill="{CHEEK}" fill-opacity=".75" filter="url(#soft)"><ellipse cx="80" cy="148" rx="10" ry="6"/>'
              f'<ellipse cx="160" cy="148" rx="10" ry="6"/></g>')
    return cheeks + eyes + mouths[mouth]


def antennae(alert=False):
    if alert:  # straight up: on alert
        return (f'<g fill="none" stroke="{SHELL_DEEP}" stroke-width="4" stroke-linecap="round">'
                f'<path class="sway-l" d="M104 86 Q100 56 92 30"/><path class="sway-r" d="M136 86 Q140 56 148 30"/></g>'
                f'<circle cx="92" cy="28" r="5.5" fill="{SHELL}"/><circle cx="148" cy="28" r="5.5" fill="{SHELL}"/>')
    return (f'<g fill="none" stroke="{SHELL_DEEP}" stroke-width="4" stroke-linecap="round">'
            f'<path class="sway-l" d="M104 86 Q94 50 64 34"/><path class="sway-r" d="M136 86 Q146 50 176 34"/></g>'
            f'<circle cx="63" cy="33" r="5.5" fill="{SHELL}"/><circle cx="177" cy="33" r="5.5" fill="{SHELL}"/>')


VISOR = (f'<g><path d="M78 100 Q120 70 162 100 L158 108 Q120 84 82 108 Z" fill="{MOSS}"/>'
         f'<path d="M66 106 Q120 124 174 106 Q170 98 162 99 Q120 112 78 99 Q70 98 66 106 Z" fill="{LIME}"/>'
         f'<path d="M84 103 Q120 113 156 103" fill="none" stroke="#fff" stroke-opacity=".35" stroke-width="2.5" stroke-linecap="round"/></g>')

BODY = (f'<path d="M106 196 Q96 222 112 222 Q120 214 120 200 Q120 214 128 222 Q144 222 134 196 Z" fill="{SHELL_DEEP}"/>'
        f'<ellipse cx="120" cy="140" rx="64" ry="60" fill="url(#g-body)"/>'
        f'<ellipse cx="120" cy="174" rx="34" ry="19" fill="{BELLY}" fill-opacity=".5"/>'
        f'<path d="M96 170 Q120 178 144 170 M100 181 Q120 188 140 181" fill="none" stroke="{SHELL_DEEP}" stroke-opacity=".35" stroke-width="2.5" stroke-linecap="round"/>'
        f'<ellipse cx="98" cy="104" rx="20" ry="9" fill="#fff" fill-opacity=".16" transform="rotate(-18 98 104)"/>')


def bubbles():
    return (f'<g fill="none" stroke="#9FD6E8" stroke-opacity=".7" stroke-width="2">'
            f'<circle class="rise" cx="34" cy="186" r="5"/><circle class="rise b" cx="206" cy="176" r="4"/>'
            f'<circle class="rise c" cx="200" cy="196" r="2.5"/></g>')


def lobster(mood):
    alert = mood == "alert"
    if mood == "ready":
        arms = arm(66, 152, 44, 142) + arm(174, 152, 196, 142)
        claws = claw(38, 124, angle=-28) + claw(202, 124, angle=28, cls="wave")
        f, extra = face("dot", "smile"), ""
    elif mood == "thinking":
        arms = arm(66, 152, 44, 146) + arm(176, 166, 190, 168)
        claws = claw(38, 128, angle=-28) + claw(174, 150, r=17, angle=-48)
        f = face("up", "hmm")
        extra = (f'<g fill="{LIME}"><circle class="dot" cx="170" cy="58" r="6"/>'
                 f'<circle class="dot" cx="188" cy="58" r="6"/><circle class="dot" cx="206" cy="58" r="6"/></g>')
    elif mood == "happy":
        arms = arm(70, 130, 48, 96) + arm(170, 130, 192, 96)
        claws = claw(44, 76, angle=-14, cls="wave") + claw(196, 76, angle=14, cls="wave")
        f = face("happy", "open")
        star = lambda x, y, k: (f'<path class="pulse" d="M{x} {y - k} Q{x} {y} {x + k} {y} Q{x} {y} {x} {y + k} Q{x} {y} {x - k} {y} Q{x} {y} {x} {y - k}Z" fill="{LIME}"/>')
        extra = star(20, 58, 9) + star(222, 54, 8) + star(212, 128, 5) + star(26, 140, 5)
    elif mood == "alert":
        arms = arm(70, 152, 58, 116) + arm(170, 152, 182, 116)
        claws = claw(54, 96, angle=-8) + claw(186, 96, angle=8)
        f = face("wide", "o")
        extra = (f'<g class="pulse"><circle cx="206" cy="66" r="15" fill="{AMBER}"/>'
                 f'<path d="M206 57 V68" stroke="{INK}" stroke-width="4" stroke-linecap="round"/><circle cx="206" cy="75" r="2.4" fill="{INK}"/></g>')
    else:
        raise ValueError(mood)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 240 240" role="img" aria-label="Billbo Master Accountant, a lobster ({mood})">'
            f'<title>Billbo Master Accountant ({mood})</title>{DEFS}{ANIM}'
            f'<ellipse cx="120" cy="229" rx="52" ry="6" fill="#000" fill-opacity=".25"/>{bubbles()}'
            f'<g class="breathe">{antennae(alert)}{arms}{BODY}{VISOR}{f}{claws}</g>{extra}</svg>\n')


POSES = {"master": ("ready", "Ready: answering, the default"),
         "master-thinking": ("thinking", "Thinking: while the agents work"),
         "master-happy": ("happy", "Happy: all checks pass, a return is filed"),
         "master-alert": ("alert", "Alert: a due date, held-back credit or a notice")}


def avatar():
    """Head and claws only, for chat bubbles and notifications."""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="20 40 200 160" role="img" aria-label="Billbo Master Accountant">'
            f'<title>Billbo Master Accountant</title>{DEFS}<defs><clipPath id="c"><circle cx="120" cy="120" r="80"/></clipPath></defs>'
            f'<circle cx="120" cy="120" r="80" fill="{GRAPHITE}"/><g clip-path="url(#c)" transform="translate(0 6)">'
            f'{antennae()}{BODY}{VISOR}{face()}</g></svg>\n')


def main():
    logo_files()
    d = OUT / "mascot"
    d.mkdir(exist_ok=True)
    for name, (mood, _title) in POSES.items():
        (d / f"{name}.svg").write_text(lobster(mood), encoding="utf-8")
    (d / "master-avatar.svg").write_text(avatar(), encoding="utf-8")
    print("wrote", ", ".join(sorted(p.name for p in d.glob("*.svg"))), "and the logo files")


if __name__ == "__main__":
    main()
