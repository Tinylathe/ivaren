"""Create the J.A.R.V.I.S. icon and a "Jarvis" shortcut on the Desktop (Bureau) that opens the big window.

Run: .venv\Scripts\python.exe scripts\make_shortcut.py
"""
from pathlib import Path

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
ICON = ROOT / "assets" / "jarvis.ico"


def draw_icon(size: int = 256) -> Image.Image:
    # Draw large so the three overlapping loops survive downsampling to 16 px.
    img = Image.new("RGBA", (512, 512))
    d = ImageDraw.Draw(img)
    d.ellipse((0, 0, 511, 511), fill="#201b2c")
    mask = Image.new("L", img.size)
    ring = Image.new("L", img.size)
    ImageDraw.Draw(ring).ellipse((96, 40, 416, 472), outline=255, width=38)
    for angle in (0, 60, 120):
        mask.paste(255, mask=ring.rotate(angle, resample=Image.Resampling.BICUBIC))
    silk = Image.new("RGBA", img.size)
    brush = ImageDraw.Draw(silk)
    for y in range(512):
        t = y / 511
        color = (round(255 - 78 * t**2), round(187 - 43 * t), round(120 + 135 * t))
        brush.line((0, y, 511, y), fill=color)
    img.paste(silk, mask=mask)
    for x, height in ((192, 38), (256, 82), (320, 48)):
        d.rounded_rectangle((x - 16, 256 - height, x + 16, 256 + height), 16, fill="#fff8f2")
    return img.resize((size, size), Image.Resampling.LANCZOS)


def main() -> None:
    ICON.parent.mkdir(exist_ok=True)
    draw_icon().save(ICON, sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
    import win32com.client
    shell = win32com.client.Dispatch("WScript.Shell")
    desktop = Path(shell.SpecialFolders("Desktop"))
    path = desktop / "Jarvis.lnk"
    lnk = shell.CreateShortcut(str(path))
    if path.exists() and Path(lnk.WorkingDirectory) != ROOT:
        raise FileExistsError("Another copy already has a Desktop shortcut. It was left alone.")
    lnk.TargetPath = str(ROOT / ".venv" / "Scripts" / "pythonw.exe")
    lnk.Arguments = "-m jarvis --show"
    lnk.WorkingDirectory = str(ROOT)
    lnk.IconLocation = f"{ICON},0"
    lnk.Description = "J.A.R.V.I.S. - open the window (chat by typing or voice)"
    lnk.Save()
    print(f"shortcut: {desktop / 'Jarvis.lnk'}")


if __name__ == "__main__":
    main()
