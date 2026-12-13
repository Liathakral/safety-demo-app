"""Generate tiny placeholder JPEGs for the demo. The stub detector reads the file name only."""

from pathlib import Path

from PIL import Image, ImageDraw

OUT = Path(__file__).resolve().parent.parent / "samples"
NAMES = {
    "clear-site-1.jpg": (110, 140, 120),
    "no-helmet-gate2.jpg": (150, 130, 100),
    "open-edge-floor5.jpg": (120, 130, 150),
    "no-harness-under-load-crane3.jpg": (160, 120, 110),
}


def main() -> None:
    OUT.mkdir(exist_ok=True)
    for name, colour in NAMES.items():
        img = Image.new("RGB", (640, 360), colour)
        ImageDraw.Draw(img).text((20, 20), name, fill=(255, 255, 255))
        img.save(OUT / name, "JPEG", quality=70)
        print("wrote", OUT / name)


if __name__ == "__main__":
    main()
