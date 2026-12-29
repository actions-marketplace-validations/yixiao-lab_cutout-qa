"""Exercise the local server through the CLI's stdio interface."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from PIL import Image

from cutout_qa import __version__


class TestMCP(unittest.TestCase):
    def test_stdio(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            product = Image.new("RGB", (1000, 1000), "white")
            product.paste("red", (100, 50, 900, 950))
            product.save(root / "product.png")
            Image.new("RGBA", (64, 64)).save(root / "alpha.png")
            Image.new("RGB", (600, 600), "white").save(root / "id.png", dpi=(300, 300))
            (root / "bad.png").write_bytes(b"invalid image")
            examples = {
                "audit_amazon_white_bg": ("product.png", "amazon"),
                "audit_alpha_halo": ("alpha.png", "alpha"),
                "audit_passport_300dpi": ("id.png", "passport"),
            }
            requests = [
                {"id": 1, "method": "initialize", "params": {
                    "protocolVersion": "2024-11-05", "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                }},
                {"method": "notifications/initialized"},
                {"id": 2, "method": "tools/list"},
                {"id": 3, "method": "tools/call", "params": {
                    "name": "audit_alpha_halo", "arguments": {"path": str(root / "bad.png")},
                }},
            ]
            for i, (name, (file, _)) in enumerate(examples.items(), 4):
                requests.append({"id": i, "method": "tools/call", "params": {
                    "name": name, "arguments": {"path": str(root / file)},
                }})
            data = "".join(json.dumps(dict(jsonrpc="2.0", **req)) + "\n" for req in requests)
            for args in (["mcp"], []):
                with self.subTest(args=args):
                    run = subprocess.run(
                        [sys.executable, "-m", "cutout_qa.cli", *args],
                        input=data, capture_output=True, text=True, check=True, timeout=20,
                    )
                    replies = [json.loads(line) for line in run.stdout.splitlines()]
                    self.assertEqual([r["id"] for r in replies], list(range(1, 7)))
                    results = [r["result"] for r in replies]
                    self.assertEqual(results[0]["serverInfo"]["version"], __version__)
                    self.assertEqual({t["name"] for t in results[1]["tools"]}, set(examples))
                    self.assertTrue(results[2]["isError"])
                    for result, (file, mode) in zip(results[3:], examples.values()):
                        self.assertFalse(result["isError"])
                        audit = json.loads(result["content"][0]["text"])
                        self.assertEqual((audit["file"], audit["mode"]), (file, mode))
                        self.assertTrue(audit["pass"])
