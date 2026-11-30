import argparse
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

import matplotlib
from fontTools.ttLib import TTFont
from matplotlib import font_manager
from complexity_encdec import plot


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output_directory", type=Path)
    output = parser.parse_args().output_directory.resolve()
    output.mkdir(parents=True, exist_ok=True)
    source = Path(__file__).resolve().parent
    with TemporaryDirectory() as temp:
        font_path = Path(temp) / "Inter-Regular.otf"
        with TTFont(source / "fonts" / "Inter-Regular.woff2") as font:
            font.flavor = None
            font.save(font_path)
        font_manager.fontManager.addfont(str(font_path))
        matplotlib.rcParams.update({
            "font.family": "Inter", "text.hinting": "none",
            "svg.fonttype": "path", "pdf.fonttype": 42,
        })
        for name, show_depth in (("runtime_classical", True),):
            svg = output / f"{name}.svg"
            plot(str(svg), show_depth=show_depth)
            plot(str(svg.with_suffix(".png")), show_depth=show_depth)
            write_eps_pdf(svg)


def write_eps_pdf(svg):
    eps = svg.with_suffix(".eps")
    subprocess.run([
        "inkscape", str(svg), "--export-area-page", "--export-text-to-path",
        "--export-filename=" + str(eps),
    ], check=True)
    eps_bytes = eps.read_bytes()
    integer_bbox = b"%%BoundingBox: 0 0 519 332\n"
    highres_bbox = b"%%HiResBoundingBox: 0 0 518.4 331.2\n"
    if b"1 0 0 -1 0 332 cm q" in eps_bytes:
        eps_bytes = eps_bytes.replace(b"1 0 0 -1 0 332 cm q", b"1 0 0 -1 0 331.2 cm q", 1)
        if b"%%HiResBoundingBox:" not in eps_bytes:
            eps_bytes = eps_bytes.replace(integer_bbox, integer_bbox + highres_bbox, 1)
        eps.write_bytes(eps_bytes)
    subprocess.run([
        "gs", "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-dEPSCrop",
        "-sDEVICE=pdfwrite", "-sOutputFile=" + str(eps.with_suffix(".pdf")), str(eps),
    ], check=True)


if __name__ == "__main__":
    main()
