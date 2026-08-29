"""Publish the latest CHelper APK to the AutoPatch release API.

The GitHub Actions token is read from ``AUTOPATCH_TOKEN``. The script uses
only the Python standard library so the workflow does not need to install
dependencies.
"""

from __future__ import annotations

import argparse
import http.client
import json
import os
import ssl
import subprocess
import sys
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit


DEFAULT_BASE_URL = "https://autopatch.lansn.icu"
RELEASE_API_PATH = "/api/v1/releases"
APK_CONTENT_TYPE = "application/vnd.android.package-archive"
UPLOAD_CHUNK_SIZE = 1024 * 1024


class PublishError(RuntimeError):
    """An expected validation, network, or API error."""


@dataclass(frozen=True)
class Release:
    version: str
    release_notes: str
    apk_path: Path


@dataclass(frozen=True)
class MultipartBody:
    boundary: str
    prefix: bytes
    suffix: bytes
    content_length: int


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metadata",
        type=Path,
        default=Path("api/apk-latest.json"),
        help="APK metadata JSON path (default: %(default)s)",
    )
    parser.add_argument(
        "--apk",
        type=Path,
        default=Path("api/CHelper-latest.apk"),
        help="APK path (default: %(default)s)",
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("AUTOPATCH_BASE_URL", DEFAULT_BASE_URL),
        help=f"AutoPatch base URL (default: {DEFAULT_BASE_URL})",
    )
    parser.add_argument(
        "--channel",
        default=os.environ.get("AUTOPATCH_CHANNEL", "stable"),
        help="Release channel (default: stable)",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=600,
        help="Socket timeout in seconds (default: %(default)s)",
    )
    parser.add_argument(
        "--if-metadata-changed",
        action="store_true",
        help=(
            "Publish only when metadata changed between BEFORE_SHA and "
            "GITHUB_SHA; intended for GitHub Actions"
        ),
    )
    return parser.parse_args()


def _optional_string(data: dict[str, Any], key: str) -> str:
    value = data.get(key)
    if value is None:
        return ""
    if not isinstance(value, str):
        raise PublishError(f"{key} must be a string")
    return value.strip()


def load_release(metadata_path: Path, apk_path: Path) -> Release:
    try:
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except FileNotFoundError as exc:
        raise PublishError(f"metadata file not found: {metadata_path}") from exc
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise PublishError(f"unable to read {metadata_path}: {exc}") from exc

    if not isinstance(metadata, dict):
        raise PublishError(f"{metadata_path} must contain a JSON object")

    version = _optional_string(metadata, "version")
    version_name = _optional_string(metadata, "version_name")
    if version and version_name and version != version_name:
        raise PublishError(
            f"version ({version}) and version_name ({version_name}) do not match"
        )

    resolved_version = version_name or version
    if not resolved_version:
        raise PublishError("version_name or version must be a non-empty string")

    changelog = metadata.get("changelog", "")
    if not isinstance(changelog, str):
        raise PublishError("changelog must be a string")

    try:
        apk_size = apk_path.stat().st_size
    except FileNotFoundError as exc:
        raise PublishError(f"APK file not found: {apk_path}") from exc
    except OSError as exc:
        raise PublishError(f"unable to inspect {apk_path}: {exc}") from exc
    if apk_size == 0:
        raise PublishError(f"APK file is empty: {apk_path}")

    return Release(
        version=resolved_version,
        release_notes=changelog,
        apk_path=apk_path,
    )


def metadata_changed(metadata_path: Path) -> bool:
    before_sha = os.environ.get("BEFORE_SHA", "")
    current_sha = os.environ.get("GITHUB_SHA", "HEAD")

    if not before_sha or set(before_sha) == {"0"}:
        print("Pre-push commit is unavailable; publishing the current release.")
        return True

    commit_exists = subprocess.run(
        ["git", "cat-file", "-e", f"{before_sha}^{{commit}}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if commit_exists.returncode != 0:
        print(
            "Pre-push commit is not present in the checkout; "
            "publishing the current release."
        )
        return True

    changed = subprocess.run(
        [
            "git",
            "diff",
            "--quiet",
            before_sha,
            current_sha,
            "--",
            str(metadata_path),
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    if changed.returncode == 0:
        return False
    if changed.returncode == 1:
        return True

    print("Unable to compare commits; publishing the current release.")
    return True


def _form_field(boundary: str, name: str, value: str) -> bytes:
    return (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{name}"\r\n'
        "\r\n"
        f"{value}\r\n"
    ).encode("utf-8")


def build_multipart_body(
    release: Release,
    channel: str,
) -> MultipartBody:
    boundary = f"----CHelperRelease{uuid.uuid4().hex}"
    fields = {
        "channel": channel,
        "version": release.version,
        "release_notes": release.release_notes,
        "activate": "true",
    }
    prefix = b"".join(
        _form_field(boundary, name, value) for name, value in fields.items()
    )

    filename = release.apk_path.name.replace("\\", "_").replace('"', "_")
    prefix += (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="apk"; filename="{filename}"\r\n'
        f"Content-Type: {APK_CONTENT_TYPE}\r\n"
        "\r\n"
    ).encode("utf-8")
    suffix = f"\r\n--{boundary}--\r\n".encode("ascii")
    content_length = len(prefix) + release.apk_path.stat().st_size + len(suffix)

    return MultipartBody(
        boundary=boundary,
        prefix=prefix,
        suffix=suffix,
        content_length=content_length,
    )


def _connection_and_path(
    base_url: str,
    timeout: float,
) -> tuple[http.client.HTTPConnection, str]:
    parsed = urlsplit(base_url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise PublishError(f"invalid AutoPatch base URL: {base_url}")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise PublishError("AutoPatch base URL must not contain credentials or a query")

    request_path = f"{parsed.path.rstrip('/')}{RELEASE_API_PATH}"
    if parsed.scheme == "https":
        connection: http.client.HTTPConnection = http.client.HTTPSConnection(
            parsed.hostname,
            parsed.port,
            timeout=timeout,
            context=ssl.create_default_context(),
        )
    else:
        connection = http.client.HTTPConnection(
            parsed.hostname,
            parsed.port,
            timeout=timeout,
        )
    return connection, request_path


def _response_excerpt(body: bytes, limit: int = 2000) -> str:
    text = body.decode("utf-8", errors="replace").strip()
    if len(text) > limit:
        return f"{text[:limit]}..."
    return text


def publish_release(
    release: Release,
    *,
    base_url: str,
    channel: str,
    token: str,
    timeout: float,
) -> dict[str, Any]:
    if not channel.strip():
        raise PublishError("release channel must not be empty")
    if timeout <= 0:
        raise PublishError("timeout must be greater than zero")

    multipart = build_multipart_body(release, channel)
    connection, request_path = _connection_and_path(base_url, timeout)

    try:
        connection.putrequest("POST", request_path)
        connection.putheader("Authorization", f"Bearer {token}")
        connection.putheader("Accept", "application/json")
        connection.putheader(
            "Content-Type", f"multipart/form-data; boundary={multipart.boundary}"
        )
        connection.putheader("Content-Length", str(multipart.content_length))
        connection.putheader("User-Agent", "CHelper-GitHub-Actions/1.0")
        connection.endheaders()

        connection.send(multipart.prefix)
        with release.apk_path.open("rb") as apk_file:
            while chunk := apk_file.read(UPLOAD_CHUNK_SIZE):
                connection.send(chunk)
        connection.send(multipart.suffix)

        response = connection.getresponse()
        response_body = response.read()
    except (OSError, http.client.HTTPException) as exc:
        raise PublishError(f"failed to upload APK: {exc}") from exc
    finally:
        connection.close()

    excerpt = _response_excerpt(response_body)
    if not 200 <= response.status < 300:
        detail = f": {excerpt}" if excerpt else ""
        raise PublishError(f"AutoPatch returned HTTP {response.status}{detail}")

    try:
        payload = json.loads(response_body)
    except (UnicodeError, json.JSONDecodeError) as exc:
        raise PublishError(f"AutoPatch returned invalid JSON: {excerpt}") from exc
    if not isinstance(payload, dict) or payload.get("status") != 0:
        raise PublishError(f"AutoPatch returned an unsuccessful response: {excerpt}")
    return payload


def _github_annotation(message: str) -> str:
    return (
        message.replace("%", "%25")
        .replace("\r", "%0D")
        .replace("\n", "%0A")
    )


def main() -> int:
    args = parse_args()

    try:
        if args.if_metadata_changed and not metadata_changed(args.metadata):
            print(f"{args.metadata} did not change; skipping APK publication.")
            return 0

        token = os.environ.get("AUTOPATCH_TOKEN", "").strip()
        if not token:
            raise PublishError("AUTOPATCH_TOKEN is not configured")

        release = load_release(args.metadata, args.apk)
        publish_release(
            release,
            base_url=args.base_url,
            channel=args.channel,
            token=token,
            timeout=args.timeout,
        )
    except PublishError as exc:
        message = str(exc)
        if os.environ.get("GITHUB_ACTIONS") == "true":
            print(f"::error::{_github_annotation(message)}", file=sys.stderr)
        else:
            print(f"Error: {message}", file=sys.stderr)
        return 1

    print(
        f"Published and activated CHelper {release.version} "
        f"on the {args.channel} channel."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
