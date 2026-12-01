"""Generate multi-resolution Windows .ico and .png branding icons for LiveTranslate Cloud."""

from __future__ import annotations

import math
import struct
import sys
from pathlib import Path

from PyQt6.QtCore import QBuffer, QIODevice, QPointF, QRectF, Qt
from PyQt6.QtGui import (
    QColor,
    QFontDatabase,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)

def _base_resource_dir() -> Path:
    """Resolve resource base dir both in source mode and PyInstaller frozen bundles."""
    meipass = getattr(sys, "_MEIPASS", None)
    if meipass:
        return Path(meipass)
    return Path(__file__).resolve().parent


ASSETS_DIR = _base_resource_dir() / "assets"
FONTS_DIR = ASSETS_DIR / "fonts"
ICON_ICO_PATH = ASSETS_DIR / "app_icon.ico"
ICON_PNG_PATH = ASSETS_DIR / "app_icon.png"
ICON_SIZES = (16, 32, 48, 64, 128, 256)
ARABIC_FONT_FAMILY = "Zain"


def render_icon_image(size: int) -> QImage:
    """Render a crisp glowing blue-indigo rounded icon with soundwave + translation glyph."""
    img = QImage(size, size, QImage.Format.Format_ARGB32)
    img.fill(Qt.GlobalColor.transparent)

    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    # Coordinate space normalized to 256x256 for pixel-perfect scaling at all resolutions
    scale = size / 256.0
    p.scale(scale, scale)

    # 1. Rounded square base with vibrant cyan -> blue -> indigo gradient
    bg_rect = QRectF(14, 14, 228, 228)
    radius = 56.0
    bg_path = QPainterPath()
    bg_path.addRoundedRect(bg_rect, radius, radius)

    grad = QLinearGradient(20, 16, 236, 240)
    grad.setColorAt(0.0, QColor("#38bdf8"))   # Bright sky cyan
    grad.setColorAt(0.48, QColor("#3b82f6"))  # Vivid royal blue
    grad.setColorAt(1.0, QColor("#4f46e5"))   # Deep indigo
    p.fillPath(bg_path, grad)

    # 2. Subtle top-left glass specular highlight
    glow = QRadialGradient(QPointF(82, 68), 160)
    glow.setColorAt(0.0, QColor(255, 255, 255, 78))
    glow.setColorAt(0.55, QColor(255, 255, 255, 14))
    glow.setColorAt(1.0, QColor(255, 255, 255, 0))
    p.fillPath(bg_path, glow)

    # 3. Crisp inner rim border
    p.setPen(QPen(QColor(255, 255, 255, 72), 4.5))
    p.drawRoundedRect(QRectF(16.5, 16.5, 223, 223), radius - 2, radius - 2)

    # 4. Translucent inner speech-bubble badge (seamlessly united with tail)
    bubble_body = QPainterPath()
    bubble_body.addRoundedRect(QRectF(42, 48, 172, 144), 34, 34)
    tail = QPainterPath()
    tail.moveTo(74, 184)
    tail.lineTo(60, 218)
    tail.lineTo(108, 184)
    tail.closeSubpath()
    bubble = bubble_body.united(tail)
    p.fillPath(bubble, QColor(12, 18, 38, 66))
    p.setPen(QPen(QColor(255, 255, 255, 68), 3.0))
    p.drawPath(bubble)

    # 5. Left side: Crisp white audio soundwave bars (4 vertical rounded pills)
    bar_specs = [
        (68, 36),
        (90, 74),
        (112, 52),
    ]
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#ffffff"))
    center_y = 120.0
    bar_w = 13.5
    for cx, bar_h in bar_specs:
        bar_rect = QRectF(cx - bar_w / 2.0, center_y - bar_h / 2.0, bar_w, bar_h)
        p.drawRoundedRect(bar_rect, bar_w / 2.0, bar_w / 2.0)

    # 6. Right side: Stylized translation glyph (clean globe/language arcs + chevron)
    pen = QPen(QColor("#e0f2fe"), 11.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    # Clean stylized "A" / translation crossbar glyph representing multilingual subtitles
    glyph = QPainterPath()
    glyph.moveTo(142, 152)
    glyph.lineTo(166, 86)
    glyph.lineTo(190, 152)
    p.drawPath(glyph)

    # Crossbar with slight upward wave accent
    p.drawLine(QPointF(150, 132), QPointF(182, 132))

    # Top glowing cyan accent dot (live indicator)
    p.setPen(Qt.PenStyle.NoPen)
    p.setBrush(QColor("#67e8f9"))
    p.drawEllipse(QPointF(193, 74), 9.5, 9.5)

    p.end()
    return img


def _image_to_png_bytes(img: QImage) -> bytes:
    buf = QBuffer()
    buf.open(QIODevice.OpenModeFlag.WriteOnly)
    img.save(buf, "PNG")
    return bytes(buf.data())


def _write_ico(png_frames: list[tuple[int, bytes]], out_path: Path) -> None:
    """Write a standard Windows multi-resolution ICO file containing PNG-encoded frames."""
    count = len(png_frames)
    header = struct.pack("<HHH", 0, 1, count)  # Reserved=0, Type=1 (ICO), Count

    offset = 6 + 16 * count
    entries = bytearray()
    payload = bytearray()

    for size, data in png_frames:
        dim = 0 if size >= 256 else size  # 0 means 256px in ICO directory entry
        entries.extend(
            struct.pack(
                "<BBBBHHII",
                dim,       # Width
                dim,       # Height
                0,         # Color count
                0,         # Reserved
                1,         # Color planes
                32,        # Bits per pixel
                len(data), # Image size in bytes
                offset,    # Offset from start of file
            )
        )
        payload.extend(data)
        offset += len(data)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(header + bytes(entries) + bytes(payload))


def generate_app_icons(
    ico_path: Path = ICON_ICO_PATH,
    png_path: Path = ICON_PNG_PATH,
) -> tuple[Path, Path]:
    """Generate `assets/app_icon.ico` (16..256px) and `assets/app_icon.png` (256px)."""
    ASSETS_DIR.mkdir(parents=True, exist_ok=True)
    png_frames: list[tuple[int, bytes]] = []

    for sz in ICON_SIZES:
        img = render_icon_image(sz)
        png_bytes = _image_to_png_bytes(img)
        png_frames.append((sz, png_bytes))
        if sz == 256:
            png_path.write_bytes(png_bytes)

    _write_ico(png_frames, ico_path)
    return ico_path, png_path


def load_app_icon() -> QIcon:
    """Load the multi-resolution application QIcon from assets, generating it if missing."""
    if not ICON_ICO_PATH.exists() or not ICON_PNG_PATH.exists():
        try:
            generate_app_icons()
        except Exception:
            pass

    icon = QIcon()
    if ICON_ICO_PATH.exists():
        icon = QIcon(str(ICON_ICO_PATH))
    if icon.isNull() and ICON_PNG_PATH.exists():
        icon = QIcon(str(ICON_PNG_PATH))
    if icon.isNull():
        for sz in (32, 64, 128):
            icon.addPixmap(QPixmap.fromImage(render_icon_image(sz)))
    return icon


def load_bundled_fonts() -> list[str]:
    """Register bundled TTF fonts from assets/fonts (e.g. Zain for Arabic) with Qt."""
    loaded_families: list[str] = []
    if not FONTS_DIR.exists():
        return loaded_families
    for ttf_path in sorted(FONTS_DIR.glob("*.ttf")):
        font_id = QFontDatabase.addApplicationFont(str(ttf_path))
        if font_id >= 0:
            for fam in QFontDatabase.applicationFontFamilies(font_id):
                if fam not in loaded_families:
                    loaded_families.append(fam)
    return loaded_families


if __name__ == "__main__":
    import sys
    from PyQt6.QtGui import QGuiApplication

    _app = QGuiApplication(sys.argv)
    ico, png = generate_app_icons()
    print(f"Generated {ico} ({ico.stat().st_size} bytes) and {png} ({png.stat().st_size} bytes)")
