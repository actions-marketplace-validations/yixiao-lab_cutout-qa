"""One user-approved HD cutout per call. No redirects, retries or remote inputs."""

from __future__ import annotations

import http.client
import io
import os
from pathlib import Path
from typing import Any

from PIL import Image

MAX_INPUT = 12 * 1024 * 1024
MAX_OUTPUT = 32 * 1024 * 1024
MAX_PIXELS = 40_000_000
CONSENT = "confirm_upload_and_spend_one_credit"
CHECK_BALANCE = "Check your credit balance before requesting another cutout."
TOOL = {
    "name": "remove_background",
    "description": (
        "Ask the user for explicit approval for this exact image before each call. "
        "Uploads the original local image, including any embedded metadata, to remove-bg.cc "
        "and spends 1 HD credit. Saves <stem>.cutout.png beside the original. "
        "Never auto-retry. Never ask the user to paste a key into chat."
    ),
    "inputSchema": {
        "type": "object",
        "properties": {
            "path": {"type": "string", "minLength": 1, "description": "Local PNG, JPEG or WebP, up to 12 MiB."},
            CONSENT: {"type": "boolean", "enum": [True], "description": "True only after user approval for this file and charge."},
        },
        "required": ["path", CONSENT],
        "additionalProperties": False,
    },
    "annotations": {"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": True},
}


class CutoutError(Exception):
    """Only fixed, public error messages may be returned to an MCP client."""


def _check_image(data: bytes, formats: list[str]) -> tuple[str, tuple[int, int]]:
    try:
        with Image.open(io.BytesIO(data), formats=formats) as image:
            if image.width * image.height > MAX_PIXELS or getattr(image, "is_animated", False):
                raise ValueError
            image.load()
            return Image.MIME[image.format], image.size
    except (Image.DecompressionBombError, OSError, ValueError, SyntaxError, KeyError, EOFError) as exc:
        raise CutoutError("Choose a valid, single-frame image of at most 40 megapixels.") from exc


def _submit(data: bytes, mime: str, key: str) -> tuple[bytes, tuple[int, int]]:
    # A direct HTTPSConnection does not follow redirects or honor proxy environment variables.
    conn = http.client.HTTPSConnection("remove-bg.cc", timeout=90)
    try:
        conn.request("POST", "/v1/removebg", body=data, headers={
            "Content-Type": mime,
            "Accept": "image/png",
            "X-Api-Key": key,
            "X-RemoveBG-Client": "cutout-qa-mcp",
        })
        response = conn.getresponse()
        if response.status in (401, 403):
            raise CutoutError("Check REMOVE_BG_API_KEY and access to the Remove Bg API.")
        if response.status == 402:
            raise CutoutError("Insufficient credits for an HD cutout.")
        if response.status != 200:
            raise CutoutError(f"Remove Bg returned HTTP {response.status}. {CHECK_BALANCE}")
        if response.getheader("Content-Type", "").split(";")[0].strip().lower() != "image/png":
            raise CutoutError(f"Expected a PNG response. {CHECK_BALANCE}")
        result = response.read(MAX_OUTPUT + 1)
        length = response.getheader("Content-Length")
        if len(result) > MAX_OUTPUT or (length is not None and length != str(len(result))):
            raise CutoutError(f"Unexpected output length. {CHECK_BALANCE}")
        try:
            _, dimensions = _check_image(result, ["PNG"])
        except CutoutError as exc:
            raise CutoutError(f"Remove Bg did not return a valid PNG. {CHECK_BALANCE}") from exc
        return result, dimensions
    except (OSError, http.client.HTTPException, ValueError) as exc:
        raise CutoutError(f"The request could not be completed. {CHECK_BALANCE}") from exc
    finally:
        conn.close()


def _save_cutout(path: Path, data: bytes, mime: str, key: str) -> dict[str, Any]:
    # Reserve a private output before any billable request, without following an existing symlink.
    target = path.with_name(f"{path.stem}.cutout.png")
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    except OSError as exc:
        raise CutoutError("Cannot create a new .cutout.png beside the source. No upload attempted.") from exc
    created = os.fstat(fd)
    complete = False
    try:
        with os.fdopen(fd, "wb") as output:
            result, (width, height) = _submit(data, mime, key)
            output.write(result)
        complete = True
    except OSError as exc:
        raise CutoutError(f"Could not save the downloaded PNG. {CHECK_BALANCE}") from exc
    finally:
        if not complete:
            try:
                if os.path.samestat(created, target.lstat()):
                    target.unlink()
            except OSError:
                pass
    return {"output": str(target), "width_px": width, "height_px": height, "credits_charged": 1}


def remove_background(args: dict[str, Any]) -> dict[str, Any]:
    if args.get(CONSENT) is not True:
        return {"error": "Obtain explicit approval to upload this image and spend 1 HD credit first."}
    if set(args) != {"path", CONSENT} or not isinstance(args["path"], str) or not args["path"]:
        return {"error": "Only a local image path and explicit consent are accepted."}
    key = os.environ.get("REMOVE_BG_API_KEY", "")
    if not key or not key.isascii() or not key.isprintable() or any(c.isspace() for c in key):
        return {"error": "Set REMOVE_BG_API_KEY in the local MCP environment. Never share it in chat."}
    try:
        path = Path(args["path"]).expanduser()
        if not path.is_file() or path.is_symlink():
            return {"error": "Choose a regular local image file."}
        with path.open("rb") as source:
            data = source.read(MAX_INPUT + 1)
        if len(data) > MAX_INPUT:
            return {"error": "Input exceeds the 12 MiB limit."}
        mime, _ = _check_image(data, ["PNG", "JPEG", "WEBP"])
        return _save_cutout(path, data, mime, key)
    except CutoutError as exc:
        return {"error": str(exc)}
    except (OSError, RuntimeError, ValueError):
        return {"error": "Could not read the local image."}
