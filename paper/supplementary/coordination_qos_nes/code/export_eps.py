import argparse
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("figure_pdf", type=Path)
    parser.add_argument("output_eps", type=Path)
    args = parser.parse_args()
    output = args.output_eps.resolve()
    if output.exists():
        parser.error(f"Output already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory(dir=output.parent) as directory:
        intermediate = Path(directory) / "source.eps"
        converted = Path(directory) / "outlined.eps"
        subprocess.run(["pdftops", "-f", "1", "-l", "1", "-eps", "-level3",
                        "-rasterize", "never", str(args.figure_pdf.resolve()), str(intermediate)], check=True)
        subprocess.run(["gs", "-q", "-dSAFER", "-dNOPAUSE", "-dBATCH", "-dEPSCrop",
                        "-sDEVICE=eps2write", "-dNoOutputFonts", "-dAutoRotatePages=/None",
                        "-dDownsampleColorImages=false", "-dDownsampleGrayImages=false",
                        "-dDownsampleMonoImages=false", "-r2880",
                        "-sOutputFile=" + str(converted), str(intermediate)], check=True)
        converted.rename(output)


if __name__ == "__main__":
    main()
