"""Finishing touches with ffmpeg: 1080x1920, the words, the little see-through Tishzo name, even loudness.

Plain and smooth on purpose: normal speed, no zoom punches, no freeze at the end.
"""
import re
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config

W, H = 1080, 1920
FONTS = ["/usr/share/fonts/truetype/open-sans/OpenSans-ExtraBold.ttf", "C:/Windows/Fonts/seguibl.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/arialbd.ttf"]


def ffmpeg() -> str:
    import imageio_ffmpeg
    return imageio_ffmpeg.get_ffmpeg_exe()


def _font(size: int):
    for path in FONTS:
        if Path(path).exists():
            return ImageFont.truetype(path, size)
    return ImageFont.load_default(size)


def duration(path: Path) -> float:
    out = subprocess.run([ffmpeg(), "-i", str(path)], capture_output=True, text=True).stderr
    for line in out.splitlines():
        if "Duration:" in line:
            h, m, s = line.split("Duration:")[1].split(",")[0].strip().split(":")
            return int(h) * 3600 + int(m) * 60 + float(s)
    raise RuntimeError("Could not read video length")


def has_audio(path: Path) -> bool:
    out = subprocess.run([ffmpeg(), "-i", str(path)], capture_output=True, text=True).stderr
    return "Audio:" in out


def hook_png(text: str, out: Path) -> Path:
    """Big friendly white words, two lines at most, near the top of the picture, above the eyes even in a close-up."""
    ruler = ImageDraw.Draw(Image.new("L", (1, 1)))
    words, size = text.split(), 96
    while True:
        font = _font(size)
        wide = lambda line: ruler.textlength(" ".join(line), font=font)
        splits = [(words,)] + [(words[:i], words[i:]) for i in range(1, len(words))]
        lines = min((x for x in splits if len(x) == 2 or wide(x[0]) <= 620), key=lambda x: max(map(wide, x)), default=(words,))
        if max(map(wide, lines)) <= 920 or size <= 44:
            break
        size -= 2
    text_layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(text_layer)
    top = font.getbbox("H", anchor="la")[1]
    for i, line in enumerate(lines):
        draw.text((W / 2, 270 - top + i * round(size * 1.16)), " ".join(line), font=font, anchor="ma", fill="white",
                  stroke_width=7, stroke_fill=(58, 36, 26))
    alpha = text_layer.getchannel("A").filter(ImageFilter.GaussianBlur(12)).point(lambda a: int(a * .35))
    shade = Image.new("RGBA", (W, H), (45, 25, 15, 0))
    shade.putalpha(alpha)
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.alpha_composite(shade, (0, 5))
    img.alpha_composite(text_layer)
    img.save(out)
    return out


def logo_png(out: Path) -> Path:
    """Our little see-through name, above the words, for the whole reel."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    logo = Image.open(config.ASSETS / "wordmark.png").convert("RGBA")
    logo = logo.resize((178, round(178 * logo.height / logo.width)), Image.LANCZOS)
    img.alpha_composite(logo, ((W - 178) // 2, 190))
    img.save(out)
    return out


def finish(raw: Path, out: Path, hook_text: str, sound: Path, until: float, words_until: float | None = None) -> Path:
    """1080x1920 reel: picture up to `until`, our words (until `words_until`, so they never cover the big faces later),
    our little see-through name, our sound at Instagram's loudness."""
    words, logo = hook_png(hook_text, out.parent / "hook.png"), logo_png(out.parent / "logo.png")
    graph = (f"[0:v]trim=0:{until:.3f},setpts=PTS-STARTPTS,scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
             f"crop={W}:{H},setsar=1[base];[base][1:v]overlay=0:0:format=auto:enable='lt(t,{words_until or until:.3f})'[w];"
             f"[w][3:v]overlay=0:0:format=auto,format=yuv420p[v];"
             f"[2:a]atrim=0:{until:.3f},{_loudness(sound)}aresample=48000[a]")
    cmd = [ffmpeg(), "-y", "-i", str(raw), "-i", str(words), "-i", str(sound), "-i", str(logo), "-filter_complex", graph,
           "-map", "[v]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "19",
           "-pix_fmt", "yuv420p", "-maxrate", "7M", "-bufsize", "14M", "-c:a", "aac", "-b:a", "128k",
           "-ar", "48000", "-t", f"{until:.3f}", "-movflags", "+faststart", str(out)]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + run.stderr[-800:])
    return out


def _loudness(sound: Path) -> str:
    """One steady gain to about -14 LUFS with a peak limiter. No pumping: the quiet, funny pause stays quiet."""
    out = subprocess.run([ffmpeg(), "-hide_banner", "-i", str(sound), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    gain = min(max(-13.6 - float(found[-1]), -12), 24) if found and float(found[-1]) > -60 else 0
    return f"volume={gain:.2f}dB,alimiter=limit=0.76:level=false:attack=2:release=60,"


def frame(path: Path, at: float, out: Path) -> Path:
    subprocess.run([ffmpeg(), "-y", "-ss", f"{at:.2f}", "-i", str(path), "-frames:v", "1",
                    "-q:v", "2", str(out)], capture_output=True, check=True)
    return out


def contact_sheet(path: Path, out: Path, every: float = 0.5) -> Path:
    """One picture with a frame every half second, so Claude can check the whole video."""
    length = duration(path)
    times = [round(t * every, 2) for t in range(int(length / every) + 1) if t * every < length - 0.05]
    cols, tw, th = 6, 270, 480
    rows = (len(times) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * tw, rows * (th + 30)), "white")
    draw = ImageDraw.Draw(sheet)
    for i, t in enumerate(times):
        f = frame(path, t, out.parent / f"_f{i}.jpg")
        thumb = Image.open(f).convert("RGB").resize((tw, th))
        x, y = (i % cols) * tw, (i // cols) * (th + 30)
        sheet.paste(thumb, (x, y + 30))
        draw.text((x + 6, y + 4), f"{t:.1f}s", fill="black", font=_font(22))
        f.unlink()
    sheet.save(out, quality=85)
    return out
