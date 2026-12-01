import asyncio

import pytest

from app.services import safe_download
from app.services.safe_download import validate_source_url


def test_requires_https():
    with pytest.raises(ValueError):
        validate_source_url("http://images.example.com/item.jpg", {"images.example.com"})


def test_requires_explicit_host_allowlist():
    with pytest.raises(ValueError):
        validate_source_url("https://unknown.example.com/item.jpg", {"images.example.com"})


def test_rejects_nonstandard_ports():
    with pytest.raises(ValueError):
        validate_source_url("https://images.example.com:8443/item.jpg", {"images.example.com"})


def test_returns_allowlisted_host_and_filename():
    host, filename = validate_source_url(
        "https://images.example.com/catalog/item%20front.webp",
        {"images.example.com"},
    )
    assert host == "images.example.com"
    assert filename == "item front.webp"


def test_rejects_private_ip_resolution(monkeypatch):
    async def fake_to_thread(*args, **kwargs):
        return [(None, None, None, None, ("127.0.0.1", 443))]

    monkeypatch.setattr(safe_download.asyncio, "to_thread", fake_to_thread)
    with pytest.raises(ValueError):
        asyncio.run(safe_download._resolve_public_host("images.example.com"))
