"""Images (Nano Banana 3) and video (Gemini Omni Flash) through the Gemini API."""
import base64
import time
from pathlib import Path

from . import config, store

_client = None


def client():
    global _client
    if _client is None:
        from google import genai
        _client = genai.Client(api_key=config.need("GEMINI_API_KEY"))
    return _client


def _image_part(path: Path) -> dict:
    mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
    return {"type": "image", "data": base64.b64encode(path.read_bytes()).decode(), "mime_type": mime}


def _wait(interaction, max_minutes: int = 20):
    """Poll a background interaction until it finishes."""
    deadline = time.time() + max_minutes * 60
    while getattr(interaction, "status", "completed") in ("in_progress", "queued"):
        if time.time() > deadline:
            raise RuntimeError("Gemini took too long.")
        time.sleep(10)
        interaction = client().interactions.get(interaction.id)
    if interaction.status not in ("completed", None):
        raise RuntimeError(f"Gemini finished with status {interaction.status}")
    return interaction


def make_image(prompt: str, out: Path, references: list[Path] | None = None) -> Path:
    """One 9:16 image. References keep the same object/scene across start, middle and end."""
    if not store.can_spend(store.image_cost_usd() * config.USD_TO_INR):
        raise RuntimeError("Monthly budget reached: no more images this month.")
    parts = [_image_part(p) for p in (references or [])]
    parts.append({"type": "text", "text": prompt})
    interaction = client().interactions.create(
        model=config.IMAGE_MODEL,
        input=parts if references else prompt,
        response_format={"type": "image", "aspect_ratio": "9:16",
                         "image_size": config.IMAGE_SIZE, "mime_type": "image/jpeg"},
        timeout=300,
    )
    interaction = _wait(interaction, 5)
    image = interaction.output_image
    if image is None or not image.data:
        raise RuntimeError("Gemini returned no image (it may have been blocked by a safety filter).")
    out.write_bytes(base64.b64decode(image.data))
    store.record_spend(f"image {out.name}", store.image_cost_usd())
    return out


def make_video(prompt: str, first: Path | None, last: Path | None, out: Path, seconds: int | None = None,
               references: list[Path] | None = None) -> Path:
    """One video. With first (and last): it starts (and ends) on that picture. With references (at most 6): several shots with cuts,
    where the pictures only show what the characters and the room look like."""
    seconds = seconds or config.VIDEO_SECONDS
    cost = store.video_cost_usd(seconds)
    if not store.can_spend(cost * config.USD_TO_INR):
        raise RuntimeError("Monthly budget reached: no more videos this month.")
    interaction = client().interactions.create(
        model=config.VIDEO_MODEL,
        input=[_image_part(p) for p in (references or (first, last)) if p] + [{"type": "text", "text": prompt}],
        response_format={"type": "video", "aspect_ratio": "9:16",
                         "resolution": config.VIDEO_RESOLUTION,
                         "duration": f"{seconds}s", "delivery": "uri"},
        generation_config={"video_config": {"task": "reference_to_video" if references else "image_to_video"}},
        background=True,
        timeout=600,
    )
    store.record_spend(f"video {out.name}", cost)   # counted as soon as it is ordered
    interaction = _wait(interaction, 20)
    video = interaction.output_video
    if video is None:
        raise RuntimeError("Gemini returned no video (it may have been blocked by a safety filter).")
    if video.data:
        out.write_bytes(base64.b64decode(video.data))
        return out
    name = video.uri.rstrip("/").split("files/")[-1].split(":")[0]
    for _ in range(60):
        info = client().files.get(name=f"files/{name}")
        state = getattr(info.state, "name", str(info.state))
        if state == "ACTIVE":
            break
        if state == "FAILED":
            raise RuntimeError("Gemini video file failed.")
        time.sleep(5)
    client().files.download(file=video.uri, destination=str(out))
    return out
