"""Billbo's four mascots, taken from the showcase page Ishan chose (prototype/web/mascots.html, served at /mascots; 12 Dec 2026).

    python design/extract_mascots.py

Writes prototype/web/mascot/*.svg: each creature as a standalone SVG that animates by itself (floating,
blinking, swaying; off under "reduce motion"), plus an avatar per mood for chat and notifications.

    ready    -> master.svg           plush lobster
    thinking -> master-thinking.svg  octopus with a lime calculation orb and three agent dots
    happy    -> master-happy.svg     ledger sea turtle
    alert    -> master-alert.svg     pufferfish with a warning badge
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "prototype" / "web" / "mascots.html"
OUT = ROOT / "prototype" / "web" / "mascot"
FILES = {"ready": "master", "thinking": "master-thinking", "happy": "master-happy", "alert": "master-alert"}
NAMES = {"ready": "lobster", "thinking": "octopus", "happy": "sea turtle", "alert": "pufferfish"}

# The page's own idle motion, scoped into each file so the SVG moves wherever it is shown.
STYLE = """<style>
  .bob { animation: floatBob 3.4s ease-in-out infinite; }
  .blink-group { transform-origin: 150px 144px; animation: naturalBlink 4.8s infinite; }
  .arm-l-idle { transform-origin: 84px 158px; animation: swayLeft 3s ease-in-out infinite; }
  .arm-r-idle { transform-origin: 216px 158px; animation: swayRight 3s ease-in-out infinite; }
  .antenna-l { transform-origin: 126px 86px; animation: antennaWiggle 2.8s ease-in-out infinite; }
  .antenna-r { transform-origin: 174px 86px; animation: antennaWiggle 2.8s ease-in-out infinite reverse; }
  .tentacle-sway { transform-origin: 150px 210px; animation: tentacleWave 2.6s ease-in-out infinite; }
  .orb-float { animation: orbFloat 2s ease-in-out infinite; }
  .dots-pulse circle { transform-box: fill-box; transform-origin: center; animation: thinkingDot 1.3s ease-in-out infinite; }
  .dots-pulse circle:nth-child(2) { animation-delay: .2s; } .dots-pulse circle:nth-child(3) { animation-delay: .4s; }
  .sparkle-twinkle { transform-box: fill-box; transform-origin: center; animation: sparklePop 1.6s ease-in-out infinite alternate; }
  .alert-badge-pulse { transform-origin: 234px 82px; animation: alertJitter .9s ease-in-out infinite; }
  .alert-ring-ping { transform-origin: 234px 82px; animation: alertPing 1.4s cubic-bezier(0, 0, .2, 1) infinite; }
  @keyframes floatBob { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-10px); } }
  @keyframes naturalBlink { 0%, 92%, 100% { transform: scaleY(1); } 95.5% { transform: scaleY(.08); } }
  @keyframes swayLeft { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(-9deg); } }
  @keyframes swayRight { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(9deg); } }
  @keyframes antennaWiggle { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(6deg); } }
  @keyframes tentacleWave { 0%, 100% { transform: translateY(0) skewX(0); } 50% { transform: translateY(3px) skewX(2.5deg); } }
  @keyframes orbFloat { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-6px); } }
  @keyframes thinkingDot { 0%, 100% { opacity: .3; transform: translateY(0) scale(.9); } 50% { opacity: 1; transform: translateY(-5px) scale(1.15); } }
  @keyframes sparklePop { 0% { opacity: .4; transform: scale(.75) rotate(-10deg); } 100% { opacity: 1; transform: scale(1.18) rotate(12deg); } }
  @keyframes alertJitter { 0%, 100% { transform: translateY(0) scale(1); } 50% { transform: translateY(-5px) scale(1.08); } }
  @keyframes alertPing { 0% { transform: scale(.85); opacity: .8; } 100% { transform: scale(1.75); opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
</style>"""


def svgs(html):
    out = {}
    for mode in FILES:
        m = re.search(rf'<svg id="svg-{mode}"[^>]*>(.*?)</svg>', html, re.S)
        if not m:
            raise SystemExit(f"no svg for {mode} in {SRC.name}")
        out[mode] = m.group(1)
    return out


def standalone(mode, inner):
    defs = re.search(r"<defs>.*?</defs>", inner, re.S).group(0)
    body = inner.replace(defs, "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300" fill="none" role="img" '
            f'aria-label="Billbo Master Accountant, {NAMES[mode]} ({mode})"><title>Billbo, {mode}: the {NAMES[mode]}</title>'
            f'{defs}{STYLE}<ellipse cx="150" cy="282" rx="60" ry="8" fill="#000" fill-opacity=".28"/>'
            f'<g class="bob">{body}</g></svg>\n')


def avatar(mode, inner):
    """Head and visor in a round frame, for chat bubbles and notifications (no motion)."""
    defs = re.search(r"<defs>.*?</defs>", inner, re.S).group(0)
    body = inner.replace(defs, "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="60 60 180 180" fill="none" role="img" '
            f'aria-label="Billbo ({NAMES[mode]})"><title>Billbo ({NAMES[mode]})</title>{defs}'
            f'<defs><clipPath id="av-{mode}"><circle cx="150" cy="150" r="90"/></clipPath></defs>'
            f'<circle cx="150" cy="150" r="90" fill="#2F3337"/><g clip-path="url(#av-{mode})">{body}</g></svg>\n')


def main():
    html = SRC.read_text(encoding="utf-8")
    OUT.mkdir(parents=True, exist_ok=True)
    for mode, inner in svgs(html).items():
        (OUT / f"{FILES[mode]}.svg").write_text(standalone(mode, inner), encoding="utf-8")
        (OUT / f"{FILES[mode]}-avatar.svg").write_text(avatar(mode, inner), encoding="utf-8")
    print("wrote", ", ".join(sorted(p.name for p in OUT.glob("*.svg"))))


if __name__ == "__main__":
    main()
