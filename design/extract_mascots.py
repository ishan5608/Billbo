"""Billbo's four mascots, taken from the showcase pages Ishan brought (12 Dec 2026):
v1 = prototype/web/mascots.html (/mascots), v2 = prototype/web/mascots-v2.html (/mascots-v2).

    python design/extract_mascots.py

Writes prototype/web/mascot/*.svg (v1) and prototype/web/mascot/v2/*.svg (v2): each creature as a standalone
SVG that animates by itself (floating, blinking, swaying; off under "reduce motion"), plus an avatar per mood.

    ready    -> master.svg           plush lobster
    thinking -> master-thinking.svg  octopus with a lime calculation orb and three agent dots
    happy    -> master-happy.svg     ledger sea turtle
    alert    -> master-alert.svg     pufferfish with a warning badge
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "prototype" / "web"
FILES = {"ready": "master", "thinking": "master-thinking", "happy": "master-happy", "alert": "master-alert"}
NAMES = {"ready": "lobster", "thinking": "octopus", "happy": "sea turtle", "alert": "pufferfish"}

# Each page's own idle motion, scoped into each file so the SVG moves wherever it is shown.
STYLE_V1 = """<style>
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

STYLE_V2 = """<style>
  .bob { animation: floatBob 3.6s ease-in-out infinite; }
  .blink-eyes { transform-origin: 150px 135px; animation: blinkLoop 4.9s infinite; }
  .claw-l { transform-origin: 96px 150px; animation: clawSnapL 3.2s ease-in-out infinite; }
  .claw-r { transform-origin: 204px 150px; animation: clawSnapR 3.2s ease-in-out infinite; }
  .ant-l { transform-origin: 132px 86px; animation: antSway 2.9s ease-in-out infinite; }
  .ant-r { transform-origin: 168px 86px; animation: antSway 2.9s ease-in-out infinite reverse; }
  .octo-tentacles { transform-origin: 150px 190px; animation: tentacleUndulate 3.2s ease-in-out infinite; }
  .octo-orb { animation: orbLevitate 2.2s ease-in-out infinite; }
  .think-dots circle { animation: dotWave 1.35s ease-in-out infinite; }
  .think-dots circle:nth-child(2) { animation-delay: .2s; } .think-dots circle:nth-child(3) { animation-delay: .4s; }
  .flipper-l { transform-origin: 96px 146px; animation: turtleFlapL 2.5s ease-in-out infinite; }
  .flipper-r { transform-origin: 204px 146px; animation: turtleFlapR 2.5s ease-in-out infinite; }
  .sparkle-pop { transform-box: fill-box; transform-origin: center; animation: sparkleTwinkle 1.6s ease-in-out infinite alternate; }
  .puf-tail { transform-origin: 218px 168px; animation: fishTailWag 1.1s ease-in-out infinite; }
  .puf-fin-l { transform-origin: 86px 164px; animation: finFlutterL .75s ease-in-out infinite; }
  .puf-fin-r { transform-origin: 206px 168px; animation: finFlutterR .75s ease-in-out infinite; }
  .alert-badge { transform-origin: 244px 78px; animation: alertPulse .9s ease-in-out infinite; }
  .alert-ping { transform-origin: 244px 78px; animation: sonarPing 1.45s cubic-bezier(0, 0, .2, 1) infinite; }
  @keyframes floatBob { 0%, 100% { transform: translateY(0); } 50% { transform: translateY(-9px); } }
  @keyframes blinkLoop { 0%, 92%, 100% { transform: scaleY(1); } 95.5% { transform: scaleY(.08); } }
  @keyframes clawSnapL { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(-8deg); } }
  @keyframes clawSnapR { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(8deg); } }
  @keyframes antSway { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(7deg); } }
  @keyframes tentacleUndulate { 0%, 100% { transform: translateY(0) skewX(0); } 50% { transform: translateY(4px) skewX(3deg); } }
  @keyframes orbLevitate { 0%, 100% { transform: translateY(0) rotate(0); } 50% { transform: translateY(-7px) rotate(6deg); } }
  @keyframes dotWave { 0%, 100% { opacity: .3; transform: translateY(0); } 50% { opacity: 1; transform: translateY(-5px); } }
  @keyframes turtleFlapL { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(-11deg); } }
  @keyframes turtleFlapR { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(11deg); } }
  @keyframes sparkleTwinkle { 0% { opacity: .35; transform: scale(.75) rotate(-12deg); } 100% { opacity: 1; transform: scale(1.2) rotate(12deg); } }
  @keyframes fishTailWag { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(11deg); } }
  @keyframes finFlutterL { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(-16deg); } }
  @keyframes finFlutterR { 0%, 100% { transform: rotate(0); } 50% { transform: rotate(16deg); } }
  @keyframes alertPulse { 0%, 100% { transform: translateY(0) scale(1); } 50% { transform: translateY(-5px) scale(1.08); } }
  @keyframes sonarPing { 0% { transform: scale(.82); opacity: .85; } 100% { transform: scale(1.75); opacity: 0; } }
  @media (prefers-reduced-motion: reduce) { * { animation: none !important; } }
</style>"""

VERSIONS = {"v1": (WEB / "mascots.html", WEB / "mascot", STYLE_V1),
            "v2": (WEB / "mascots-v2.html", WEB / "mascot" / "v2", STYLE_V2)}


def svgs(html, src):
    out = {}
    for mode in FILES:
        m = re.search(rf'<svg id="svg-{mode}"[^>]*>(.*?)</svg>', html, re.S)
        if not m:
            raise SystemExit(f"no svg for {mode} in {src.name}")
        out[mode] = m.group(1)
    return out


def standalone(mode, inner, style):
    defs = re.search(r"<defs>.*?</defs>", inner, re.S).group(0)
    body = inner.replace(defs, "")
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 300" fill="none" role="img" '
            f'aria-label="Billbo Master Accountant, {NAMES[mode]} ({mode})"><title>Billbo, {mode}: the {NAMES[mode]}</title>'
            f'{defs}{style}<ellipse cx="150" cy="282" rx="60" ry="8" fill="#000" fill-opacity=".28"/>'
            f'<g class="bob">{body}</g></svg>\n')


# Where each creature's face sits, so the round avatar frames the face: (centre x, centre y, radius).
CROPS = {"v1": {m: (150, 150, 90) for m in FILES},
         "v2": {"ready": (150, 128, 82), "thinking": (150, 120, 84), "happy": (150, 112, 70), "alert": (142, 150, 84)}}


def avatar(mode, inner, tag):
    """The face and visor in a round frame, for chat bubbles and notifications (no motion)."""
    defs = re.search(r"<defs>.*?</defs>", inner, re.S).group(0)
    body = inner.replace(defs, "")
    cx, cy, r = CROPS[tag][mode]
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{cx - r} {cy - r} {2 * r} {2 * r}" fill="none" role="img" '
            f'aria-label="Billbo ({NAMES[mode]})"><title>Billbo ({NAMES[mode]})</title>{defs}'
            f'<defs><clipPath id="av-{tag}-{mode}"><circle cx="{cx}" cy="{cy}" r="{r}"/></clipPath></defs>'
            f'<circle cx="{cx}" cy="{cy}" r="{r}" fill="#2F3337"/><g clip-path="url(#av-{tag}-{mode})">{body}</g></svg>\n')


def main():
    for tag, (src, out, style) in VERSIONS.items():
        out.mkdir(parents=True, exist_ok=True)
        for mode, inner in svgs(src.read_text(encoding="utf-8"), src).items():
            (out / f"{FILES[mode]}.svg").write_text(standalone(mode, inner, style), encoding="utf-8")
            (out / f"{FILES[mode]}-avatar.svg").write_text(avatar(mode, inner, tag), encoding="utf-8")
        print(tag, "->", out.relative_to(ROOT), ":", ", ".join(sorted(p.name for p in out.glob("*.svg"))))


if __name__ == "__main__":
    main()
