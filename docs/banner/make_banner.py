"""Render the README banner and GitHub social preview as HTML, for a headless
browser to screenshot. Usage: python docs/banner/make_banner.py <out_dir>"""

import random
import re
import sys
from pathlib import Path

NAVY, CYAN, BLUE, MUTED = "#0d1117", "#39d0ff", "#2f81f7", "#8b949e"


def art(w: int, h: int, x0: float, seed: int = 7) -> str:
    """Datasheet page on the left of the art area, traces flowing right into a chip."""
    rnd = random.Random(seed)
    s = h / 500                                   # scale everything from the 1600x500 design
    px, py, pw, ph = x0, h * 0.14, 230 * s, h * 0.72
    chip_cx, chip_cy, chip = w - 210 * s, h / 2, 150 * s
    out = [f"<defs>"
           f"<radialGradient id=glow cx=0.5 cy=0.5 r=0.5><stop offset=0 stop-color='{CYAN}' stop-opacity=.35/>"
           f"<stop offset=1 stop-color='{CYAN}' stop-opacity=0/></radialGradient>"
           f"<linearGradient id=trace x1=0 x2=1><stop offset=0 stop-color='{BLUE}' stop-opacity=.15/>"
           f"<stop offset=1 stop-color='{CYAN}'/></linearGradient>"
           f"<linearGradient id=page x1=0 x2=1><stop offset=0 stop-color='#c9d1d9' stop-opacity=.10/>"
           f"<stop offset=1 stop-color='#c9d1d9' stop-opacity=.03/></linearGradient>"
           f"<filter id=blur><feGaussianBlur stdDeviation='{2.2 * s}'/></filter></defs>"]
    # datasheet page: register table rows that fade out to the right
    out.append(f"<rect x={px} y={py} width={pw} height={ph} rx={6 * s} fill='url(#page)' stroke='#30363d'/>")
    out.append(f"<rect x={px + 18 * s} y={py + 20 * s} width={120 * s} height={7 * s} rx={3 * s} fill='#c9d1d9' opacity=.35/>")
    rows = 13
    ys = []
    for i in range(rows):
        y = py + 50 * s + i * (ph - 70 * s) / rows
        ys.append(y)
        for j, cw in enumerate((34, 70, 26, 44)):
            cx = px + 18 * s + sum((34, 70, 26, 44)[:j]) * s + j * 8 * s
            out.append(f"<rect x={cx:.1f} y={y:.1f} width={cw * s * rnd.uniform(.6, 1):.1f} height={5 * s} "
                       f"rx={2 * s} fill='#8b949e' opacity={.25 + .1 * (j == 0):.2f}/>")
    # traces: each row leaves the page and routes (orthogonally) into a chip pin
    pins = 9
    for i in range(pins):
        y0 = ys[1 + i * (rows - 2) // pins] + 2.5 * s
        pin_y = chip_cy - chip / 2 + chip * (i + .5) / pins
        xa = px + pw + 4 * s
        # Non-crossing bus: the further a trace sits from the middle, the later it turns.
        reach = abs(i - (pins - 1) / 2) / ((pins - 1) / 2)
        xm = xa + (chip_cx - chip / 2 - 40 * s - xa) * (.25 + .65 * reach)
        d = f"M{xa:.1f},{y0:.1f} H{xm:.1f} V{pin_y:.1f} H{chip_cx - chip / 2:.1f}"
        out.append(f"<path d='{d}' fill=none stroke='url(#trace)' stroke-width={6 * s} opacity=.35 filter=url(#blur)/>")
        out.append(f"<path d='{d}' fill=none stroke='url(#trace)' stroke-width={1.6 * s} stroke-linecap=round/>")
        out.append(f"<circle cx={xm:.1f} cy={pin_y:.1f} r={2.6 * s} fill='{CYAN}'/>")
    # chip with pins and glow
    out.append(f"<circle cx={chip_cx} cy={chip_cy} r={chip * 1.3} fill='url(#glow)'/>")
    for k in range(pins):
        t = chip_cy - chip / 2 + chip * (k + .5) / pins
        out.append(f"<rect x={chip_cx + chip / 2} y={t - 3 * s} width={14 * s} height={6 * s} fill='#3d444d'/>")
        out.append(f"<rect x={chip_cx - chip / 2 - 14 * s} y={t - 3 * s} width={14 * s} height={6 * s} fill='{CYAN}' opacity=.8/>")
    out.append(f"<rect x={chip_cx - chip / 2} y={chip_cy - chip / 2} width={chip} height={chip} rx={10 * s} "
               f"fill='#161b22' stroke='{CYAN}' stroke-width={1.5 * s}/>")
    out.append(f"<rect x={chip_cx - chip / 2 + 16 * s} y={chip_cy - chip / 2 + 16 * s} width={chip - 32 * s} "
               f"height={chip - 32 * s} rx={6 * s} fill=none stroke='#30363d'/>")
    for gx in range(4):
        for gy in range(4):
            out.append(f"<rect x={chip_cx - 40 * s + gx * 22 * s} y={chip_cy - 40 * s + gy * 22 * s} width={14 * s} "
                       f"height={14 * s} rx={2 * s} fill='{BLUE}' opacity={rnd.uniform(.25, .9):.2f}/>")
    svg = re.sub(r"=([^\s'\">/]+)", r'="\1"', "".join(out))   # quote every bare attribute value
    return f"<svg width='{w}' height='{h}' style='position:absolute;inset:0'>{svg}</svg>"


def page(w: int, h: int, title_x: float, art_x: float, title_px: int, centered: bool = False,
         art_h: int | None = None) -> str:
    grid = ("background-image:radial-gradient(#ffffff0d 1px,transparent 1px);background-size:22px 22px;")
    text_style = f"left:{title_x}px;top:50%;transform:translateY(-50%);" if not centered else \
        f"left:0;right:0;bottom:{h * .09}px;text-align:center;"
    return f"""<!DOCTYPE html><html><head><meta charset=utf-8><style>
html,body{{margin:0;width:{w}px;height:{h}px;overflow:hidden;background:{NAVY};{grid}}}
.t{{position:absolute;{text_style}font-family:'Segoe UI',system-ui,sans-serif;color:#f0f6fc}}
h1{{margin:0;font-size:{title_px}px;font-weight:700;letter-spacing:-.02em}}
h1 span{{background:linear-gradient(90deg,{CYAN},{BLUE});-webkit-background-clip:text;color:transparent}}
p{{margin:{title_px * .25}px 0 0;font-size:{title_px * .36}px;color:{MUTED}}}
.stats{{margin-top:{title_px * .4}px;font-size:{title_px * .27}px;color:#c9d1d9;font-family:Consolas,monospace}}
.stats b{{color:{CYAN};font-weight:600}}
</style></head><body>{art(w if not art_h else art_x * 2 + 720 * art_h / 500, art_h or h, art_x)}
<div class=t><h1>Datasheet <span>→</span> driver</h1>
<p>Sensor datasheet PDF in. Tested FPGA driver out.</p>
<div class=stats><b>563/563</b> register facts · <b>5</b> vendors · SystemVerilog · iCE40</div></div>
</body></html>"""


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    (out / "banner.html").write_text(page(1600, 500, 80, 860, 64), encoding="utf-8")
    social = page(1280, 640, 0, 300, 58, centered=True, art_h=400)
    (out / "social.html").write_text(social, encoding="utf-8")
