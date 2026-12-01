import io  # noqa: I001
import zipfile
from pathlib import PurePosixPath


IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp"}


def list_archive_images(archive_bytes: bytes, max_entries: int = 5000, max_uncompressed_bytes: int = 500 * 1024 * 1024) -> list[dict]:
    results = []
    total_size = 0
    with zipfile.ZipFile(io.BytesIO(archive_bytes)) as archive:
        entries = archive.infolist()
        if len(entries) > max_entries:
            raise ValueError(f"Archive contains more than {max_entries} entries.")
        for entry in entries:
            path = PurePosixPath(entry.filename)
            if path.is_absolute() or ".." in path.parts:
                raise ValueError("Archive contains an unsafe file path.")
            if entry.is_dir() or path.suffix.lower() not in IMAGE_EXTENSIONS:
                continue
            total_size += entry.file_size
            if total_size > max_uncompressed_bytes:
                raise ValueError("Archive expands beyond the allowed uncompressed size.")
            results.append({
                "archive_path": entry.filename,
                "filename": path.name,
                "size_bytes": entry.file_size,
            })
    return results
