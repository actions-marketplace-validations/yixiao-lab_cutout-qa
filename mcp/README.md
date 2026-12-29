# cutout-qa MCP Server (Stdio)

Local, offline Model Context Protocol (MCP) server wrapping the `cutout-qa` image verification checks for Claude Code, Cursor, Claude Desktop, and other MCP clients.

## Tools Exposed

- `audit_amazon_white_bg`: Checks pure `#FFFFFF` border %, `>=85%` subject height occupancy, and `>=1000 px` floor.
- `audit_alpha_halo`: Detects dark premultiplied alpha-channel edge halos (`0 < alpha < 255` with Rec.601 luma `< 80`).
- `audit_passport_300dpi`: Checks 300 DPI pixel minimums (`us`: `600x600 px`; `jp`: `413x531 px`).

## Local setup

Run `uvx cutout-qa@0.1.6 mcp` or install with `pip install "cutout-qa>=0.1.6"` and run `cutout-qa-mcp`.
Both commands wait for MCP requests on standard input. Existing clients that pipe requests to
`uvx cutout-qa` also work with version 0.1.6 or newer.

To run from a source checkout with Python 3.9 or later, use these commands.

```bash
pip install pillow
python3 mcp/server.py
```

## Example MCP Client Configuration

```json
{
  "mcpServers": {
    "cutout-qa": {
      "command": "uvx",
      "args": ["cutout-qa@0.1.6", "mcp"]
    }
  }
}
```
