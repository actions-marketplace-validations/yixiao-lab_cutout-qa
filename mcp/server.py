#!/usr/bin/env python3
"""Keep the original source checkout launcher working without an install."""
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from cutout_qa.mcp_server import main

    main()
