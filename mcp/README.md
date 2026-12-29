# Cutout QA for MCP clients

Run three local image checks in an MCP client such as Claude Code, Claude Desktop or Cursor. The default server works offline after installation. Each report includes a link to the relevant Remove Bg tool. Opening a link is optional. The links contain fixed campaign labels and a tool name, with no image, path, or account data.

| Tool | Local check | Web tool |
| --- | --- | --- |
| `audit_amazon_white_bg` | Pure white border coverage, subject height and longest side | [Amazon white background](https://remove-bg.cc/amazon-white-background?utm_source=github&utm_medium=readme&utm_campaign=cutout_examples&utm_content=mcp_amazon) |
| `audit_alpha_halo` | Transparent pixels and dark, partly transparent edges | [Transparent background](https://remove-bg.cc/make-background-transparent?utm_source=github&utm_medium=readme&utm_campaign=cutout_examples&utm_content=mcp_alpha) |
| `audit_passport_300dpi` | Minimum dimensions for the US or Japanese preset | [Passport background](https://remove-bg.cc/passport-photo-background?utm_source=github&utm_medium=readme&utm_campaign=cutout_examples&utm_content=mcp_passport) |

## Local setup

Add this entry to your client's MCP configuration. The server communicates over stdio.

```json
{
  "mcpServers": {
    "cutout-qa": {
      "command": "uvx",
      "args": ["cutout-qa@0.2.0", "mcp"]
    }
  }
}
```

The existing `uvx cutout-qa` launch command with piped stdin also starts the offline server. With Python 3.9+ you can run `pip install cutout-qa==0.2.0` and use `cutout-qa-mcp`. From a source checkout, install Pillow and run `python3 mcp/server.py`.

Ask your client to run `audit_alpha_halo` with a local PNG path. The report includes the number of dark edge pixels, a pass flag and any reasons for a failed check. It does not trigger an upload or automatic fix.

## Optional online background removal

1. Create your own API key through the [Remove Bg developer page](https://remove-bg.cc/developers?utm_source=github&utm_medium=readme&utm_campaign=cutout_examples&utm_content=mcp_api). Supply it securely through the server process environment as `REMOVE_BG_API_KEY`. Keep it out of chat, command arguments, tool inputs and version control.
2. Set the server arguments to `["cutout-qa@0.2.0", "mcp", "--online"]` and restart your client. The three audits still run offline. The fourth tool, `remove_background`, uses the Remove Bg API.
3. Require your client to ask for approval on **every** `remove_background` call. Confirm the exact file, upload of its original bytes including embedded metadata, and **1 HD credit** per successful image. The server relies on the client to obtain permission. Only use images you have permission to send to remove-bg.cc.

A call after explicit approval looks like this.

```json
{
  "path": "/path/to/product.jpg",
  "confirm_upload_and_spend_one_credit": true
}
```

Use a local, single-frame PNG, JPEG or WebP up to 12 MiB and 40 megapixels. The server sends one HTTPS POST to `https://remove-bg.cc/v1/removebg`, marked `X-RemoveBG-Client: cutout-qa-mcp` for source tracking. It accepts a PNG up to 32 MiB and 40 megapixels. The result is saved beside the source as `product.cutout.png`. Existing outputs are never overwritten. The tool returns the saved path, pixel dimensions, credit cost and a developer link.

No automatic retries or redirects are performed. If a connection is interrupted, the local save fails or the returned image is invalid, check [your balance with GET /v1/account](https://remove-bg.cc/developers?utm_source=github&utm_medium=readme&utm_campaign=cutout_examples&utm_content=mcp_balance#rb-dev-code-panel) before requesting another image. Starting the server or running an audit never spends a credit.
