"""Input validation for repository submissions (runs in Django; never executes code)."""

import hashlib
import io
import ipaddress
import zipfile
from pathlib import PurePosixPath
from urllib.parse import urlparse

from django.conf import settings
from django.core.exceptions import ValidationError

MAX_ARCHIVE_MEMBERS = 2000
MAX_UNCOMPRESSED_BYTES = 50 * 1024 * 1024


def validate_repository_url(url: str) -> str:
    parsed = urlparse(url.strip())
    if parsed.scheme != "https":
        raise ValidationError("Only https:// Git URLs are accepted.")
    if parsed.username or parsed.password:
        raise ValidationError("Credentials must not be embedded in the URL.")
    if parsed.query or parsed.fragment:
        raise ValidationError("Query strings and fragments are not allowed.")
    host = (parsed.hostname or "").lower()
    if not host or host == "localhost" or host.endswith((".local", ".internal")):
        raise ValidationError("Repository host is not allowed.")
    try:
        ipaddress.ip_address(host)
        raise ValidationError("IP-address hosts are not allowed; use a public Git host name.")
    except ValueError:
        pass
    allowed = settings.GIT_ALLOWED_HOSTS
    if allowed and host not in allowed:
        raise ValidationError(f"Host {host} is not in the allow-list ({', '.join(allowed)}).")
    segments = [s for s in parsed.path.split("/") if s]
    if len(segments) < 2 or any(s in {".", ".."} for s in segments):
        raise ValidationError("URL path must look like /<owner>/<repository>.")
    return url.strip()


def validate_git_ref(ref: str) -> str:
    if not ref:
        return ref
    if ref.startswith("-") or ".." in ref or any(c in ref for c in " ~^:?*[\\"):
        raise ValidationError("Invalid git ref.")
    return ref


def inspect_archive(data: bytes, max_bytes: int | None = None) -> str:
    """Validate a ZIP archive's envelope and return its SHA-256 (hex)."""
    max_bytes = max_bytes or settings.MAX_ARCHIVE_BYTES
    if len(data) > max_bytes:
        raise ValidationError(f"Archive exceeds {max_bytes} bytes.")
    if not data.startswith(b"PK"):
        raise ValidationError("File is not a ZIP archive.")
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            members = zf.infolist()
    except zipfile.BadZipFile as exc:
        raise ValidationError("Corrupt ZIP archive.") from exc
    if len(members) > MAX_ARCHIVE_MEMBERS:
        raise ValidationError(f"Archive has more than {MAX_ARCHIVE_MEMBERS} entries.")
    total = 0
    has_python = False
    for info in members:
        name = info.filename.replace("\\", "/")
        path = PurePosixPath(name)
        if path.is_absolute() or ".." in path.parts or (path.parts and ":" in path.parts[0]):
            raise ValidationError(f"Unsafe path in archive: {name!r}")
        if (info.external_attr >> 16) & 0o170000 == 0o120000:
            raise ValidationError(f"Symbolic links are not allowed: {name!r}")
        total += info.file_size
        has_python = has_python or name.endswith(".py")
    if total > MAX_UNCOMPRESSED_BYTES:
        raise ValidationError("Archive expands beyond the uncompressed size limit.")
    if not has_python:
        raise ValidationError("Archive contains no Python files.")
    return hashlib.sha256(data).hexdigest()
