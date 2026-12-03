"""Build the profile card shown in README.md.

Writes four SVGs into assets/:
    profile-light.svg          desktop, GitHub light theme
    profile-dark.svg           desktop, GitHub dark theme
    profile-compact-light.svg  phones, light
    profile-compact-dark.svg   phones, dark

The look follows bqckf1sh.github.io: Fraunces + DM Mono, hairlines, one accent.
Fonts are subset to the glyphs actually used and embedded as base64 WOFF2,
because GitHub shows SVGs as <img>, and an <img> SVG cannot load fonts from
anywhere else.

Edit the text in CONTENT, then run (fonts come from the website repo):

    uv run --no-project --with fonttools --with brotli \
        python tools/build.py --fonts ../BqckF1sh.github.io/assets/fonts
"""

from __future__ import annotations

import argparse
import base64
import io
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from xml.sax.saxutils import escape

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

# --------------------------------------------------------------------------
# content
# --------------------------------------------------------------------------
CONTENT = {
    "handle": "bqckf1sh",
    "site": "bqckf1sh.github.io",
    "title": "BqckF1sh",
    "subtitle": "Data Science & AI · Germany",
    "section": ("What I", "work on"),
    "rows": [
        ("Autonomous driving",
         "SLAM and state estimation for a Formula Student driverless car.",
         "C++ · ROS 2"),
        ("Robot learning",
         "Robot arms that learn from demonstrations, in simulation and on hardware.",
         "Python · LeRobot · MuJoCo"),
        ("Computer vision",
         "Detection, segmentation, and shrinking large models into small ones.",
         "PyTorch · YOLO · SAM"),
    ],
    "stack": "Python · C++ · ROS 2 · PyTorch · Linux",
    "link": "Website",
}

# Never allowed to appear in the output: an <img> SVG cannot load anything
# external, so any URL inside it would silently fail on GitHub.
FORBIDDEN = ("http://", "https://")

THEMES = {
    "light": {"ink": "#0B0B0D", "dim": "#5f5b54", "acc": "#5A6873", "rule": "#dcd8cf"},
    "dark":  {"ink": "#E7E3DA", "dim": "#8B877E", "acc": "#A8BCCB", "rule": "#2a2e35"},
}

# --------------------------------------------------------------------------
# fonts
# --------------------------------------------------------------------------
# family name used inside the SVG -> (source file, axis location or None)
FACES = {
    "FrauncesHero": ("fraunces-latin-var.woff2", {"wght": 340, "opsz": 108, "SOFT": 0, "WONK": 1}),
    "FrauncesRow":  ("fraunces-latin-var.woff2", {"wght": 400, "opsz": 32,  "SOFT": 0, "WONK": 1}),
    "MonoLight":    ("dm-mono-300.woff2", None),
    "MonoRegular":  ("dm-mono-400.woff2", None),
}


class Face:
    """A subset, static font: knows its advance widths and its base64 WOFF2."""

    def __init__(self, path: Path, location: dict | None, text: str):
        font = TTFont(path)
        if location:
            font = instancer.instantiateVariableFont(font, location)
        opts = subset.Options()
        opts.flavor = "woff2"
        opts.layout_features = ["kern", "liga"]
        opts.name_IDs = []
        opts.notdef_outline = True
        sub = subset.Subsetter(opts)
        sub.populate(text=text)
        sub.subset(font)
        self.font = font
        self.cmap = font.getBestCmap()
        self.upm = font["head"].unitsPerEm
        missing = sorted({c for c in text if ord(c) not in self.cmap})
        if missing:
            raise SystemExit(f"{path.name}: missing glyphs {missing!r}")
        buf = io.BytesIO()
        font.flavor = "woff2"
        font.save(buf)
        self.b64 = base64.b64encode(buf.getvalue()).decode("ascii")

    def width(self, s: str, size: float, tracking: float = 0.0) -> float:
        """Advance width in px, without kerning; tracking is in em."""
        adv = sum(self.font["hmtx"][self.cmap[ord(c)]][0] for c in s)
        return adv * size / self.upm + tracking * size * max(len(s) - 1, 0)


def strings_per_face() -> dict[str, str]:
    c = CONTENT
    return {
        "FrauncesHero": c["title"],
        "FrauncesRow": "".join(r[0] for r in c["rows"]),
        "MonoLight": c["subtitle"] + "".join(r[1] for r in c["rows"]),
        "MonoRegular": "".join([
            c["handle"].upper(), c["site"].upper(), " ".join(c["section"]).upper(),
            "".join(r[2].upper() for r in c["rows"]), "[0123]",
            "STACK ", c["stack"].upper(), c["link"].upper(),
        ]),
    }


# --------------------------------------------------------------------------
# layout
# --------------------------------------------------------------------------
# Two layouts. Desktop matches GitHub's README column (~830-890 px), so it
# renders close to 1:1. Compact is drawn for a ~345 px phone column and
# stacks everything into one column so the small type stays readable.
LAYOUTS = {
    "desktop": {"W": 880, "hero": 96, "col": 170, "idx_w": 48},
    "compact": {"W": 400, "hero": 76, "col": 0,   "idx_w": 40},
}

MONO_S = 10.5     # small caps-style labels
TRACK = 0.16      # letter-spacing for labels, in em


def text(x, y, s, cls, extra=""):
    return f'<text x="{x:.1f}" y="{y:.1f}" class="{cls}"{extra}>{escape(s)}</text>'


def tracked(size, track):
    return f' letter-spacing="{size * track:.2f}"'


def arrow(x, y, size, cls):
    """North-east arrow from (x, y) bottom-left; DM Mono has no U+2197."""
    s = size
    return (f'<path class="{cls}" fill="none" stroke-width="1.1" '
            f'd="M{x:.1f} {y:.1f} L{x + s:.1f} {y - s:.1f} M{x + s * .35:.1f} {y - s:.1f} '
            f'H{x + s:.1f} V{y - s * .65:.1f}"/>')


def rule(x1, x2, y):
    return f'<path d="M{x1} {y + .5:.1f} H{x2}" class="rule"/>'


def wrap(face: Face, s: str, size: float, max_w: float) -> list[str]:
    lines, cur = [], ""
    for w in s.split(" "):
        trial = f"{cur} {w}".strip()
        if cur and face.width(trial, size) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    lines.append(cur)
    return lines


def build_svg(theme: str, layout: str, faces: dict[str, Face]) -> str:
    t, c, L = THEMES[theme], CONTENT, LAYOUTS[layout]
    W, compact = L["W"], layout == "compact"
    mono, mono_l = faces["MonoRegular"], faces["MonoLight"]
    out: list[str] = []

    # --- rail: mark + handle, site link ---------------------------------
    rail_s, rail_t = 11.5, 0.22
    out.append('<rect x="0.5" y="8.5" width="15" height="15" class="ln" fill="none"/>'
               '<path d="M0.5 16 H15.5" class="ln"/>'
               '<rect x="6.5" y="14.5" width="3" height="3" class="ac"/>')
    out.append(text(28, 20.5, c["handle"].upper(), "rail ink", tracked(rail_s, rail_t)))
    site = c["site"].upper()
    site_w = mono.width(site, rail_s, rail_t)
    out.append(text(W - 21 - site_w, 20.5, site, "rail dim", tracked(rail_s, rail_t)))
    out.append(arrow(W - 9.5, 20, 8, "ln-dim"))
    out.append(rule(0, W, 40))

    # --- hero -----------------------------------------------------------
    hs = L["hero"]
    base = 40 + 42 + hs * 0.7           # cap height of Fraunces is 0.7 em
    out.append(text(-hs * 0.04, base, c["title"], "hero ink",
                    f' font-size="{hs}" letter-spacing="{-hs * 0.033:.2f}"'))
    sub_y = base + hs * 0.25 + 26      # clear the descender of "q"
    out.append(text(0, sub_y, c["subtitle"], "sub dim"))

    # --- work -----------------------------------------------------------
    top = sub_y + 38
    out.append(rule(0, W, top))
    if compact:
        out.append(text(0, top + 28, " ".join(c["section"]).upper(), "lbl dim", tracked(MONO_S, 0.2)))
        y = top + 50
    else:
        for i, line in enumerate(c["section"]):
            out.append(text(0, top + 30 + i * 18, line.upper(), "lbl dim", tracked(MONO_S, 0.2)))
        y = top + 22

    col, tx = L["col"], L["col"] + L["idx_w"]
    desc_s = 13.5
    for i, (title, desc, meta) in enumerate(c["rows"]):
        b = y + 24
        out.append(text(col, b - 1, f"[0{i + 1}]", "idx ac"))
        out.append(text(tx, b, title, "row ink", ' letter-spacing="-0.4"'))
        lines = wrap(mono_l, desc, desc_s, W - tx)
        for j, ln in enumerate(lines):
            out.append(text(tx, b + 26 + j * 21, ln, "desc dim"))
        last = b + 26 + (len(lines) - 1) * 21
        m = meta.upper()
        if compact:                       # meta goes under the description
            last += 24
            out.append(text(tx, last, m, "lbl dim", tracked(MONO_S, 0.14)))
        else:                             # meta sits right, on the title line
            mw = mono.width(m, MONO_S, 0.14)
            out.append(text(W - mw, b - 2, m, "lbl dim", tracked(MONO_S, 0.14)))
        bottom = last + 22
        out.append(rule(col, W, bottom))
        y = bottom + 14

    # --- footer: stack + website ----------------------------------------
    ft = y + 18
    out.append(rule(0, W, ft))
    label = "STACK "
    out.append(text(0, ft + 27, label, "lbl dim", tracked(MONO_S, TRACK)))
    out.append(text(mono.width(label, MONO_S, TRACK) + MONO_S * TRACK, ft + 27,
                    c["stack"].upper(), "lbl ink", tracked(MONO_S, TRACK)))
    link = c["link"].upper()
    lw = mono.width(link, MONO_S, TRACK)
    if compact:                           # own line, left-aligned
        ly, lx = ft + 54, 0
    else:
        ly, lx = ft + 27, W - 19 - lw
    out.append(text(lx, ly, link, "lbl ink", tracked(MONO_S, TRACK)))
    out.append(f'<path d="M{lx} {ly + 5.5} H{lx + lw:.1f}" class="rule"/>')
    out.append(arrow(lx + lw + 10.5, ly - 0.5, 7, "ln"))
    height = round(ly + 17)

    css = "".join(
        f'@font-face{{font-family:"{name}";src:url(data:font/woff2;base64,{f.b64}) format("woff2")}}'
        for name, f in faces.items())
    css += (
        f'.ink{{fill:{t["ink"]}}}.dim{{fill:{t["dim"]}}}.ac{{fill:{t["acc"]}}}'
        f'.ln{{stroke:{t["ink"]}}}.ln-dim{{stroke:{t["dim"]}}}.rule{{stroke:{t["rule"]};stroke-width:1}}'
        '.rail,.lbl,.idx{font-family:MonoRegular,ui-monospace,monospace}'
        f'.rail{{font-size:11.5px}}.lbl{{font-size:{MONO_S}px}}.idx{{font-size:11.5px}}'
        '.sub,.desc{font-family:MonoLight,ui-monospace,monospace}.sub{font-size:14.5px}.desc{font-size:13.5px}'
        '.hero{font-family:FrauncesHero,Georgia,serif}'
        '.row{font-family:FrauncesRow,Georgia,serif;font-size:24px}'
    )
    alt = f'{c["title"]} — {c["subtitle"]}'
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {height}" '
        f'width="{W}" height="{height}" role="img" aria-label="{escape(alt)}">'
        f'<style>{css}</style>' + "".join(out) + "</svg>\n"
    )


# --------------------------------------------------------------------------
# checks + main
# --------------------------------------------------------------------------
def check(svg: str, name: str) -> None:
    ET.fromstring(svg)  # well-formed
    body = svg.replace('xmlns="http://www.w3.org/2000/svg"', "")
    for bad in FORBIDDEN:
        if bad in body:
            raise SystemExit(f"{name}: forbidden text {bad!r}")
    c = CONTENT
    expected = [c["title"], escape(c["subtitle"]), c["stack"].upper(), c["link"].upper()]
    expected += [r[0] for r in c["rows"]]
    for s in expected:
        if s not in svg:
            raise SystemExit(f"{name}: missing {s!r}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--fonts", required=True, type=Path, help="website assets/fonts directory")
    ap.add_argument("--out", type=Path, default=Path(__file__).resolve().parent.parent / "assets")
    args = ap.parse_args()

    texts = strings_per_face()
    faces = {name: Face(args.fonts / src, loc, texts[name] + " ") for name, (src, loc) in FACES.items()}

    args.out.mkdir(parents=True, exist_ok=True)
    n = 0
    for layout in LAYOUTS:
        for theme in THEMES:
            svg = build_svg(theme, layout, faces)
            name = f"profile-{theme}.svg" if layout == "desktop" else f"profile-{layout}-{theme}.svg"
            check(svg, name)
            (args.out / name).write_text(svg, encoding="utf-8")
            print(f"{name}: {len(svg) / 1024:.1f} KB")
            n += 1
    print(f"{n} SVGs OK")


if __name__ == "__main__":
    sys.exit(main())
