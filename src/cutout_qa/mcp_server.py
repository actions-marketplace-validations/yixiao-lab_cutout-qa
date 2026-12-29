#!/usr/bin/env python3
"""
cutout-qa MCP Server (Model Context Protocol over stdio, JSON-RPC 2.0).

Zero third-party MCP SDK required — runs on Python >= 3.9 + Pillow only.
Exposes three local, offline image QA tools for AI coding agents:
  1. audit_amazon_white_bg   — checks pure #FFFFFF border %, >=85% subject height, >=1000px floor
  2. audit_alpha_halo        — checks transparent PNG alpha coverage and dark premultiplied edge halos
  3. audit_passport_300dpi   — checks 300 DPI dimensions for US (600x600) and Japan/EU (413x531) specs

Usage:
  uvx cutout-qa mcp
  uvx cutout-qa mcp --online  (also expose user-approved Remove Bg API calls)
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from PIL import Image

from . import __version__, online as remote

AUDITS = {
    "audit_amazon_white_bg": ("amazon", "amazon-white-background"),
    "audit_alpha_halo": ("alpha", "make-background-transparent"),
    "audit_passport_300dpi": ("passport", "passport-photo-background"),
}


def site_link(tool: str, page: str) -> str:
    # Routes and attribution use fixed identifiers only, never image or account data.
    return (f"https://remove-bg.cc/{page}?utm_source=cutout_qa&utm_medium=mcp"
            f"&utm_campaign=cutout_examples&utm_content={tool}")



SERVER_INFO = {
    "name": "cutout-qa-mcp",
    "version": __version__,
    "description": "Local offline MCP server auditing e-commerce pure-white (#FFFFFF) product borders, transparent PNG alpha halos, and 300 DPI passport/ID dimensions.",
}

TOOLS = [
    {
        "name": "audit_amazon_white_bg",
        "description": "Audit a local product image for Amazon main-listing compliance: pure #FFFFFF (255,255,255) border coverage, >=85% subject height occupancy, and >=1000px longest side.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or relative path to a local PNG/JPG/WebP image."}
            },
            "required": ["path"],
        },
    },
    {
        "name": "audit_alpha_halo",
        "description": "Audit a local transparent PNG/WebP cutout for dark premultiplied alpha-channel edge halos (0 < alpha < 255 with Rec.601 luminance < 80).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or relative path to a local PNG/WebP cutout."}
            },
            "required": ["path"],
        },
    },
    {
        "name": "audit_passport_300dpi",
        "description": "Verify local passport/ID photo pixel dimensions against 300 DPI requirements (us: 600x600 px 2x2 in; jp: 413x531 px 35x45 mm).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "path": {"type": "string", "description": "Absolute or relative path to a local image file."},
                "spec": {"type": "string", "enum": ["us", "jp"], "default": "us"},
            },
            "required": ["path"],
        },
    },
]


def inspect_image(path_str: str, mode: str, spec: str = "us") -> dict[str, Any]:
    path = Path(path_str).expanduser()
    if not path.is_file():
        return {"error": f"File not found: {path}"}

    im = Image.open(path)
    dpi = im.info.get("dpi", (None, None))
    rgba = im.convert("RGBA")
    w, h = rgba.size
    px = rgba.load()

    border_total = 0
    border_pure_white = 0
    transparent_px = 0
    semi_transparent = 0
    dark_halo_px = 0
    bg_sample = px[0, 0]
    min_y, max_y = h, -1

    for y in range(h):
        for x in range(w):
            r, g, b, a = px[x, y]
            if x == 0 or x == w - 1 or y == 0 or y == h - 1:
                border_total += 1
                if a == 255 and r == 255 and g == 255 and b == 255:
                    border_pure_white += 1
            if a == 0:
                transparent_px += 1
            elif 0 < a < 255:
                semi_transparent += 1
                if (0.299 * r + 0.587 * g + 0.114 * b) < 80.0:
                    dark_halo_px += 1
            if a > 10 and (r, g, b, a) != bg_sample:
                if y < min_y:
                    min_y = y
                if y > max_y:
                    max_y = y

    border_white_pct = round((border_pure_white / border_total) * 100.0, 2) if border_total else 0.0
    subject_height_pct = round(((max_y - min_y + 1) / h) * 100.0, 1) if max_y >= min_y else 0.0
    dark_halo_ratio_pct = round((dark_halo_px / semi_transparent) * 100.0, 2) if semi_transparent else 0.0

    passed = True
    reasons: list[str] = []
    if mode == "amazon":
        if max(w, h) < 1000:
            passed = False
            reasons.append(f"longest side {max(w, h)}px < 1000px minimum")
        if border_white_pct < 99.5:
            passed = False
            reasons.append(f"pure #FFFFFF border {border_white_pct}% < 99.5%")
        if subject_height_pct < 85.0:
            passed = False
            reasons.append(f"subject height {subject_height_pct}% < 85.0%")
    elif mode == "alpha":
        if transparent_px == 0:
            passed = False
            reasons.append("no transparent pixels (alpha=0) detected")
        if dark_halo_ratio_pct > 25.0 and dark_halo_px > 200:
            passed = False
            reasons.append(f"dark alpha halo detected: {dark_halo_px} px ({dark_halo_ratio_pct}%)")
    elif mode == "passport":
        req_w, req_h = (600, 600) if spec == "us" else (413, 531)
        if w < req_w or h < req_h:
            passed = False
            reasons.append(f"dimensions {w}x{h} below {spec.upper()} 300 DPI minimum {req_w}x{req_h}")

    return {
        "file": path.name,
        "mode": mode,
        "width_px": w,
        "height_px": h,
        "dpi": list(dpi) if isinstance(dpi, tuple) else dpi,
        "border_pure_white_pct": border_white_pct,
        "subject_height_pct": subject_height_pct,
        "transparent_px": transparent_px,
        "semi_transparent_px": semi_transparent,
        "dark_halo_px": dark_halo_px,
        "dark_halo_ratio_pct": dark_halo_ratio_pct,
        "pass": passed,
        "reasons": reasons,
    }


def send(msg: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(msg) + "\n")
    sys.stdout.flush()


def handle_request(req: dict[str, Any], *, online: bool = False) -> None:
    method = req.get("method")
    req_id = req.get("id")
    params = req.get("params") or {}

    if method == "initialize":
        info = dict(SERVER_INFO)
        if online:
            info["description"] = "Local image audits plus optional user-approved online HD removal (1 credit)."
        send({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": info,
            },
        })
    elif method == "ping":
        send({"jsonrpc": "2.0", "id": req_id, "result": {}})
    elif method == "notifications/initialized":
        return
    elif method == "tools/list":
        tools = TOOLS + [remote.TOOL] if online else TOOLS
        send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools}})
    elif method == "tools/call":
        name = params.get("name")
        args = params.get("arguments") or {}
        if req_id is None:  # Notifications cannot authorize a billable tool call.
            return
        if online and name == remote.TOOL["name"]:
            res = remote.remove_background(args if isinstance(args, dict) else {})
            res["website"] = site_link(name, "developers")
        elif isinstance(name, str) and name in AUDITS:
            try:
                if not isinstance(args, dict) or not isinstance(args.get("path"), str):
                    raise ValueError("Provide a local image path.")
                spec = args.get("spec", "us")
                if spec not in ("us", "jp"):
                    raise ValueError("Invalid passport spec.")
                mode, page = AUDITS[name]
                res = inspect_image(args["path"], mode, spec)
                if "error" not in res:
                    res["website"] = site_link(name, page)
            except (OSError, ValueError, RuntimeError, Image.DecompressionBombError) as exc:
                res = {"error": str(exc)}
        else:
            send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32602, "message": "Unknown tool"}})
            return
        send({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "isError": "error" in res,
                "content": [{"type": "text", "text": json.dumps(res, indent=2)}],
            },
        })
    elif req_id is not None:
        send({"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})


def serve(*, online: bool = False) -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(req, dict) and isinstance(req.get("params", {}), dict):
            handle_request(req, online=online)


def main() -> None:
    from .cli import main as cli

    cli(["mcp", *sys.argv[1:]])


if __name__ == "__main__":
    main()
