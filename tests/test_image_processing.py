import io

from PIL import Image

from app.services.image_processing import process_image


def test_processes_png_to_square_webp():
    source = Image.new("RGB", (400, 200), "red")
    buffer = io.BytesIO()
    source.save(buffer, format="PNG")

    result = process_image(buffer.getvalue())

    assert result.content_type == "image/webp"
    assert result.width == 1000
    assert result.height == 1000
    assert result.sha256
    assert result.perceptual_hash
