from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass

import imagehash
from PIL import Image, ImageOps, UnidentifiedImageError


@dataclass
class ProcessedImage:
    content: bytes
    sha256: str
    perceptual_hash: str
    width: int
    height: int
    content_type: str = "image/webp"


def process_image(raw: bytes, max_bytes: int = 12 * 1024 * 1024, size: int = 1000) -> ProcessedImage:
    if not raw:
        raise ValueError("Image file is empty.")
    if len(raw) > max_bytes:
        raise ValueError("Image exceeds the configured upload limit.")
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.format not in {"JPEG", "PNG", "WEBP"}:
                raise ValueError("Only JPEG, PNG, and WebP images are accepted.")
            if source.width * source.height > 40_000_000:
                raise ValueError("Image dimensions exceed the safe processing limit.")
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            image = ImageOps.exif_transpose(source)
            if image.mode in {"RGBA", "LA"} or "transparency" in image.info:
                rgba = image.convert("RGBA")
                white = Image.new("RGBA", rgba.size, "white")
                white.alpha_composite(rgba)
                image = white.convert("RGB")
            else:
                image = image.convert("RGB")
            image.thumbnail((size, size), Image.Resampling.LANCZOS)
            canvas = Image.new("RGB", (size, size), "white")
            x = (size - image.width) // 2
            y = (size - image.height) // 2
            canvas.paste(image, (x, y))
            perceptual_hash = str(imagehash.phash(canvas))
            output = io.BytesIO()
            canvas.save(output, format="WEBP", quality=84, method=6)
            processed = output.getvalue()
            return ProcessedImage(
                content=processed,
                sha256=hashlib.sha256(processed).hexdigest(),
                perceptual_hash=perceptual_hash,
                width=size,
                height=size,
            )
    except (UnidentifiedImageError, OSError, Image.DecompressionBombError) as exc:
        raise ValueError("The uploaded file is not a valid supported image.") from exc


def perceptually_similar(hash_a: str, hash_b: str, max_distance: int = 5) -> bool:
    try:
        return imagehash.hex_to_hash(hash_a) - imagehash.hex_to_hash(hash_b) <= max_distance
    except (ValueError, TypeError):
        return False
