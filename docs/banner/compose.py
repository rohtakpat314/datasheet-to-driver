"""Overlay the title on docs/img/banner-art.jpg for the README banner and the
GitHub social card. Writes HTML for a headless browser to screenshot.
Usage: python docs/banner/compose.py <out_dir>"""

import sys
from pathlib import Path

ART = (Path(__file__).resolve().parent.parent / "img" / "banner-art.jpg").as_uri()
CYAN, BLUE = "#39d0ff", "#2f81f7"


def page(w: int, h: int, bg_size: str, bg_pos: str, text_css: str, title_px: int, align: str, fade: str) -> str:
    return f"""<!DOCTYPE html><html><head><meta charset=utf-8><style>
html,body{{margin:0;width:{w}px;height:{h}px;overflow:hidden;background:{fade}, url('{ART}') no-repeat #0c0f1b;
  background-size:auto, {bg_size};background-position:0 0, {bg_pos}}}
.t{{position:absolute;{text_css};text-align:{align};font-family:'Segoe UI',system-ui,sans-serif;color:#f0f6fc;
  text-shadow:0 2px 18px #0c0f1b}}
h1{{margin:0;font-size:{title_px}px;font-weight:700;letter-spacing:-.02em}}
h1 span{{background:linear-gradient(90deg,#f0a35e,{CYAN});-webkit-background-clip:text;color:transparent}}
p{{margin:{title_px * .22:.0f}px 0 0;font-size:{title_px * .36:.0f}px;color:#a9b4c0}}
.s{{margin-top:{title_px * .32:.0f}px;font:{title_px * .26:.0f}px Consolas,monospace;color:#c9d1d9}}
.s b{{color:{CYAN};font-weight:600}}
</style></head><body><div class=t>
<h1>Datasheet <span>→</span> driver</h1>
<p>Sensor datasheet PDF in. Tested FPGA driver out.</p>
<div class=s><b>563/563</b> register facts · <b>5</b> vendors · SystemVerilog · iCE40</div>
</div></body></html>"""


if __name__ == "__main__":
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    # Banner 1600x500: art at 1400px wide, shifted right so the title clears the glass strips;
    # the page colour matches the photo's edges and a gradient hides where the photo starts.
    (out / "banner.html").write_text(
        page(1600, 500, "1400px auto", "200px -40px", "left:64px;top:64px", 52, "left",
             "linear-gradient(90deg,#0c0f1b 200px,#0c0f1b00 380px)"), encoding="utf-8")
    # Social card 1280x640: art at full height, right-aligned; title in the dark band on top.
    (out / "social.html").write_text(
        page(1280, 640, "auto 640px", "right 0 top 40px", "left:0;right:0;top:38px", 50, "center",
             "linear-gradient(180deg,#0c0f1b 40px,#0c0f1b00 150px)"), encoding="utf-8")
