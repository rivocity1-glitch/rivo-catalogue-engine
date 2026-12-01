import io
import zipfile

from app.services.archive_import import list_archive_images


def test_lists_supported_archive_images():
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("Everest/masala.png", b"image")
        archive.writestr("notes.txt", "ignore")
    result = list_archive_images(buffer.getvalue())
    assert len(result) == 1
    assert result[0]["filename"] == "masala.png"


def test_rejects_parent_path_entries():
    import pytest

    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr("../outside.png", b"image")
    with pytest.raises(ValueError):
        list_archive_images(buffer.getvalue())
