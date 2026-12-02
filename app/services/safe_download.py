import asyncio  # noqa: I001
import ipaddress
import socket
from pathlib import PurePosixPath
from urllib.parse import unquote, urlsplit

import httpx


ALLOWED_IMAGE_TYPES = {"image/jpeg", "image/png", "image/webp"}


def validate_source_url(url: str, allowed_hosts: set[str] | None = None) -> tuple[str, str]:
    parsed = urlsplit(url)
    if parsed.scheme.lower() != "https":
        raise ValueError("Image source URLs must use HTTPS.")
    if not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Image source URL is invalid.")
    if parsed.port not in {None, 443}:
        raise ValueError("Only standard HTTPS port 443 is allowed.")
    hostname = parsed.hostname.casefold().rstrip(".")
    if allowed_hosts is not None and hostname not in {host.casefold().rstrip(".") for host in allowed_hosts}:
        raise ValueError(f"Image source host is not allowlisted: {hostname}")
    filename = PurePosixPath(unquote(parsed.path)).name or "product-image"
    return hostname, filename[:180]


async def _resolve_public_host(hostname: str) -> None:
    try:
        records = await asyncio.to_thread(
            socket.getaddrinfo,
            hostname,
            443,
            type=socket.SOCK_STREAM,
        )
    except OSError as exc:
        raise ValueError("Could not resolve the approved image source host.") from exc
    addresses = {record[4][0] for record in records}
    if not addresses:
        raise ValueError("Image source host did not resolve to an IP address.")
    for address in addresses:
        ip = ipaddress.ip_address(address.split("%", 1)[0])
        if not ip.is_global:
            raise ValueError("Image source host resolves to a non-public IP address.")


async def download_authorized_image(
    url: str,
    allowed_hosts: set[str] | None,
    max_bytes: int,
    timeout_seconds: float = 15.0,
) -> tuple[bytes, str, str]:
    hostname, filename = validate_source_url(url, allowed_hosts)
    await _resolve_public_host(hostname)

    async with httpx.AsyncClient(
        timeout=timeout_seconds,
        follow_redirects=False,
        trust_env=False,
        headers={"User-Agent": "RivoCatalogueEngine/0.2"},
    ) as client:
        async with client.stream("GET", url) as response:
            if 300 <= response.status_code < 400:
                raise ValueError("Image source redirects are not followed. Add the final HTTPS URL to the manifest.")
            response.raise_for_status()
            # Validate the actual connected peer as well as the preflight DNS result.
            # This closes the DNS-rebinding gap between lookup and HTTP connection.
            network_stream = response.extensions.get("network_stream")
            peer = network_stream.get_extra_info("server_addr") if network_stream else None
            if not peer:
                raise ValueError("Could not verify the connected image-source IP address.")
            peer_ip = ipaddress.ip_address(str(peer[0]).split("%", 1)[0])
            if not peer_ip.is_global:
                raise ValueError("Image source connection resolved to a non-public IP address.")
            content_type = response.headers.get("content-type", "").split(";", 1)[0].strip().lower()
            if content_type not in ALLOWED_IMAGE_TYPES:
                raise ValueError(f"URL did not return a supported image content type: {content_type or 'unknown'}")
            declared_size = response.headers.get("content-length")
            if declared_size and int(declared_size) > max_bytes:
                raise ValueError("Remote image exceeds the configured download limit.")
            chunks = []
            total = 0
            async for chunk in response.aiter_bytes():
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError("Remote image exceeds the configured download limit.")
                chunks.append(chunk)
    return b"".join(chunks), content_type, filename
