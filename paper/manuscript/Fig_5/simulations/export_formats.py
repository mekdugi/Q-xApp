import argparse
from pathlib import Path
import shutil
import subprocess


def export_artwork(output, stem="coordination"):
    artwork = Path(__file__).resolve().parent / "coordination_artwork.svg"
    output.mkdir(parents=True, exist_ok=True)
    svg = output / (stem + ".svg")
    if svg.resolve() != artwork:
        shutil.copyfile(artwork, svg)
    for ext, options in (("pdf", []), ("png", ["--export-dpi=600"])):
        subprocess.run(["inkscape", str(svg), "--export-area-page", "--export-text-to-path",
                        *options, "--export-filename=" + str(svg.with_suffix("." + ext))], check=True)
    subprocess.run(["pdftops", "-eps", "-level3", "-rasterize", "never",
                    str(svg.with_suffix(".pdf")), str(svg.with_suffix(".eps"))], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    export_artwork(parser.parse_args().output.resolve())
