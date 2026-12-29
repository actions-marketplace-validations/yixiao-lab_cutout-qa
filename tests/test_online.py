"""No request in these tests leaves the process or uses a real key."""
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from PIL import Image

from cutout_qa import mcp_server, online


class TestOnline(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.image = self.root / "private product.jpg"
        self.result = self.root / "private product.cutout.png"
        Image.new("RGB", (4, 3), "red").save(self.image)
        raw = io.BytesIO()
        Image.new("RGBA", (4, 3)).save(raw, format="PNG")
        self.png = raw.getvalue()
        self.args = {"path": str(self.image), online.CONSENT: True}
        self.secret = "test-key-must-not-appear"
        env = patch.dict(os.environ, {"REMOVE_BG_API_KEY": self.secret})
        env.start()
        self.addCleanup(env.stop)
        connect = patch("cutout_qa.online.http.client.HTTPSConnection")
        self.connect = connect.start()
        self.addCleanup(connect.stop)
        send = patch("cutout_qa.mcp_server.send")
        self.send = send.start()
        self.addCleanup(send.stop)
        self.connection = self.connect.return_value
        self.response = self.connection.getresponse.return_value
        self.response.status = 200
        self.response.read.return_value = self.png
        self.headers = {"Content-Type": "image/png", "Content-Length": str(len(self.png))}
        self.response.getheader.side_effect = self.headers.get

    def call(self, args, *, enabled=True, tool="remove_background"):
        self.send.reset_mock()
        mcp_server.handle_request({
            "jsonrpc": "2.0", "id": 7, "method": "tools/call",
            "params": {"name": tool, "arguments": args},
        }, online=enabled)
        self.send.assert_called_once()
        reply = self.send.call_args.args[0]
        self.assertNotIn(self.secret, json.dumps(reply))
        if "error" in reply:
            return reply
        result = reply["result"]
        data = json.loads(result["content"][0]["text"])
        self.assertEqual("error" in data, result["isError"])
        if "website" in data:
            self.assertNotIn("private", data["website"])
            url = urlsplit(data["website"])
            self.assertEqual((url.scheme, url.netloc), ("https", "remove-bg.cc"))
            self.assertEqual(parse_qs(url.query), {
                "utm_content": [tool], "utm_source": ["cutout_qa"],
                "utm_medium": ["mcp"], "utm_campaign": ["cutout_examples"],
            })
        return data

    def test_offline_cannot_upload_even_with_key_and_consent(self):
        self.assertEqual(self.call(self.args, enabled=False)["error"]["code"], -32602)
        for enabled in (True, False):
            mcp_server.handle_request({"method": "tools/list", "id": 1}, online=enabled)
            tools = self.send.call_args.args[0]["result"]["tools"]
            self.assertEqual(len(tools), 4 if enabled else 3)
            for name, (_, page) in mcp_server.AUDITS.items():
                result = self.call({"path": str(self.image)}, enabled=enabled, tool=name)
                self.assertEqual(urlsplit(result["website"]).path, "/" + page)
        self.connect.assert_not_called()

    def test_explicit_consent_and_only_expected_fields(self):
        for invalid in (None, False, 1, "true", []):
            self.assertIn("error", self.call({**self.args, online.CONSENT: invalid}))
        for args in ({"path": str(self.image)}, {**self.args, "api_key": self.secret},
                     {**self.args, "url": "https://example.org"}, {**self.args, "output": "x.png"}):
            self.assertIn("error", self.call(args))
        self.send.reset_mock()
        mcp_server.handle_request({"method": "tools/call", "params": {
            "name": "remove_background", "arguments": self.args,
        }}, online=True)
        self.send.assert_not_called()
        self.connect.assert_not_called()

    def test_invalid_inputs_and_key(self):
        for secret in ("", "key\r\nHEADER"):
            with patch.dict(os.environ, {"REMOVE_BG_API_KEY": secret}):
                self.assertIn("error", self.call(self.args))
        for path in ("https://example.org/test.png", "/dev/null", str(self.root)):
            self.assertIn("error", self.call({**self.args, "path": path}))
        with patch.object(online, "MAX_INPUT", 4):
            self.assertIn("error", self.call(self.args))
        with patch.object(online, "MAX_PIXELS", 6):
            self.assertIn("error", self.call(self.args))
        self.image.write_bytes(b"invalid")
        self.assertIn("error", self.call(self.args))
        self.connect.assert_not_called()
        self.assertFalse(self.result.exists())

    def test_single_direct_billed_request_and_no_overwrite(self):
        output = self.call(self.args)
        self.assertEqual(output["output"], str(self.result))
        self.assertEqual(output["credits_charged"], 1)
        self.assertEqual(urlsplit(output["website"]).path, "/developers")
        self.assertEqual(self.result.read_bytes(), self.png)
        if os.name == "posix":
            self.assertEqual(self.result.stat().st_mode & 0o077, 0)
        self.assertIn("error", self.call(self.args))
        self.assertEqual(self.result.read_bytes(), self.png)
        self.connect.assert_called_once_with("remove-bg.cc", timeout=90)
        self.connection.request.assert_called_once_with(
            "POST", "/v1/removebg", body=self.image.read_bytes(), headers={
                "Content-Type": "image/jpeg", "Accept": "image/png",
                "X-Api-Key": self.secret, "X-RemoveBG-Client": "cutout-qa-mcp",
            })
        self.response.read.assert_called_once_with(online.MAX_OUTPUT + 1)
        self.connection.close.assert_called_once()

    def test_redirect_or_failure_never_retried(self):
        self.headers["Location"] = "https://example.org/" + self.secret
        for status in (301, 307, 401, 402, 403, 500):
            self.connection.reset_mock()
            self.response.status = status
            self.assertIn("error", self.call(self.args))
            self.connection.request.assert_called_once()
            self.response.read.assert_not_called()
            self.assertFalse(self.result.exists())
        self.connection.reset_mock()
        self.connection.getresponse.side_effect = TimeoutError(self.secret)
        self.assertIn("balance", self.call(self.args)["error"])
        self.connection.request.assert_called_once()
        self.assertFalse(self.result.exists())

    def test_reject_invalid_responses_without_leaving_files(self):
        with patch.object(online, "MAX_OUTPUT", 10):
            self.assertIn("error", self.call(self.args))
        self.headers["Content-Length"] = "5"
        self.assertIn("error", self.call(self.args))
        del self.headers["Content-Length"]
        self.response.read.return_value = self.image.read_bytes()
        self.assertIn("error", self.call(self.args))
        self.headers["Content-Type"] = "text/plain"
        self.response.read.return_value = self.png
        self.assertIn("error", self.call(self.args))
        self.assertFalse(self.result.exists())
