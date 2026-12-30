from __future__ import annotations

import logging
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, ImageOps

logger = logging.getLogger(__name__)

WIDTH = 1080
HEIGHT = 1920
FPS = 24
DURATION_SECONDS = 8


def _font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold
        else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf",
    ]
    for candidate in candidates:
        try:
            return ImageFont.truetype(candidate, size=size)
        except OSError:
            continue
    return ImageFont.load_default()


def _make_overlay(headline: str, output: Path) -> None:
    canvas = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(canvas)
    font = _font(64, bold=True)
    words = (headline or "A new way to see the everyday.").split()
    lines: list[str] = []
    current = ""
    for word in words:
        candidate = f"{current} {word}".strip()
        if draw.textbbox((0, 0), candidate, font=font)[2] <= 900:
            current = candidate
        else:
            if current:
                lines.append(current)
            current = word
        if len(lines) == 3:
            break
    if current and len(lines) < 3:
        lines.append(current)
    lines = lines[:3]

    y = 190
    for line in lines:
        box = draw.textbbox((0, 0), line, font=font, stroke_width=1)
        width = box[2] - box[0]
        x = (WIDTH - width) // 2
        draw.text((x, y), line, font=font, fill=(255, 255, 255, 255),
                  stroke_width=2, stroke_fill=(10, 10, 20, 220))
        y += 82

    label_font = _font(28, bold=True)
    footer = "AIMAGIX.STUDIO  •  AI AD CONCEPT"
    footer_box = draw.textbbox((0, 0), footer, font=label_font)
    footer_width = footer_box[2] - footer_box[0]
    draw.rounded_rectangle(
        (WIDTH // 2 - footer_width // 2 - 28, HEIGHT - 170,
         WIDTH // 2 + footer_width // 2 + 28, HEIGHT - 105),
        radius=24, fill=(8, 12, 28, 185)
    )
    draw.text(((WIDTH - footer_width) // 2, HEIGHT - 155), footer,
              font=label_font, fill=(235, 245, 255, 255))
    canvas.save(output)


def render_reel(source_image: str | Path, output_video: str | Path, headline: str) -> Path:
    """Turn one generated 9:16 image into a short, silent, branded MP4 Reel."""
    source = Path(source_image)
    output = Path(output_video)
    output.parent.mkdir(parents=True, exist_ok=True)
    if not source.is_file():
        raise FileNotFoundError(f"Reel source image does not exist: {source}")

    overlay = output.with_suffix(".overlay.png")
    _make_overlay(headline, overlay)

    # Fit the artwork to 9:16, then apply a restrained Ken Burns push-in.
    # No third-party music is added, avoiding copyright and licensing surprises.
    vf = (
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,"
        f"crop={WIDTH}:{HEIGHT},"
        f"zoompan=z='min(zoom+0.0007,1.10)':d={FPS * DURATION_SECONDS}:"
        f"s={WIDTH}x{HEIGHT}:fps={FPS},"
        "format=yuv420p"
    )
    command = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-loop", "1", "-i", str(source),
        "-loop", "1", "-i", str(overlay),
        "-filter_complex", f"[0:v]{vf}[bg];[bg][1:v]overlay=0:0:shortest=1,format=yuv420p[v]",
        "-map", "[v]", "-t", str(DURATION_SECONDS), "-r", str(FPS),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "23",
        "-movflags", "+faststart", str(output),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True, timeout=180)
    except FileNotFoundError as exc:
        raise RuntimeError("ffmpeg is required to render Reels; install it in the workflow runner") from exc
    except subprocess.CalledProcessError as exc:
        raise RuntimeError(f"ffmpeg Reel rendering failed: {exc.stderr[-1200:]}") from exc
    finally:
        overlay.unlink(missing_ok=True)

    if not output.is_file() or output.stat().st_size < 20_000:
        raise RuntimeError("Reel renderer produced an empty or invalid MP4")
    logger.info("Rendered Reel: %s (%d bytes)", output, output.stat().st_size)
    return output
