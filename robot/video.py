"""Finishing touches with ffmpeg: 1080x1920, Tishzo logo, short hook text, even loudness.

Plain and smooth on purpose: normal speed, no zoom punches, no freeze at the end.
"""
import subprocess
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import config

W, H = 1080, 1920
FONTS = ["/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "C:/Windows/Fonts/seguisb.ttf",
         "C:/Windows/Fonts/arialbd.ttf"]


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
    """Big white words with a dark outline, near the top, for the first seconds."""
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    font = _font(78)
    words, lines = text.upper().split(), []
    for word in words:                      # wrap to fit the width
        if lines and draw.textlength(lines[-1] + " " + word, font=font) < W - 160:
            lines[-1] += " " + word
        else:
            lines.append(word)
    y = 330
    for line in lines[:3]:
        x = (W - draw.textlength(line, font=font)) / 2
        draw.text((x, y), line, font=font, fill="white", stroke_width=7, stroke_fill=(20, 20, 20))
        y += 96
    img.save(out)
    return out


def finish(raw: Path, out: Path, hook_text: str = "") -> Path:
    logo = config.ASSETS / "logo.png"
    work = out.parent
    length = duration(raw)
    inputs = ["-i", str(raw), "-i", str(logo)]
    graph = (f"[0:v]scale={W}:{H}:force_original_aspect_ratio=increase:flags=lanczos,"
             f"crop={W}:{H},setsar=1[base];"
             f"[base][1:v]overlay=W-w-35:290[v1]")
    last = "v1"
    if hook_text.strip():
        inputs += ["-i", str(hook_png(hook_text, work / "hook.png"))]
        graph += f";[v1][2:v]overlay=0:0:enable='lt(t,2.6)'[v2]"
        last = "v2"
    if has_audio(raw):
        # tiny 30 ms fades only (no audible fade-out), so the sound flows when the reel loops
        audio = (f"[0:a]loudnorm=I=-14:TP=-1.5:LRA=11,afade=t=in:d=0.03,"
                 f"afade=t=out:st={max(length - 0.03, 0):.2f}:d=0.03[a]")
    else:                                   # no sound: add silence so Instagram accepts it
        audio = f"anullsrc=r=48000:cl=stereo,atrim=0:{length:.2f}[a]"
    cmd = [ffmpeg(), "-y", *inputs, "-filter_complex", graph + ";" + audio,
           "-map", f"[{last}]", "-map", "[a]", "-c:v", "libx264", "-preset", "slow", "-crf", "19",
           "-pix_fmt", "yuv420p", "-maxrate", "7M", "-bufsize", "14M", "-c:a", "aac", "-b:a", "128k",
           "-ar", "48000", "-shortest", "-movflags", "+faststart", str(out)]
    run = subprocess.run(cmd, capture_output=True, text=True)
    if run.returncode != 0:
        raise RuntimeError("ffmpeg failed: " + run.stderr[-800:])
    return out


def frame(path: Path, at: float, out: Path) -> Path:
    subprocess.run([ffmpeg(), "-y", "-ss", f"{at:.2f}", "-i", str(path), "-frames:v", "1",
                    "-q:v", "2", str(out)], capture_output=True, check=True)
    return out


def seam_gap(path: Path) -> float:
    """How different the last frame is from the first (0 = identical). Used on the RAW clip."""
    from PIL import ImageChops, ImageStat
    a = Image.open(frame(path, 0.0, path.parent / "_seam_a.jpg")).convert("L").resize((72, 128))
    b = Image.open(frame(path, max(duration(path) - 0.05, 0), path.parent / "_seam_b.jpg")
                   ).convert("L").resize((72, 128))
    return round(ImageStat.Stat(ImageChops.difference(a, b)).mean[0], 1)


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
