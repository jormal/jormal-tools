#!/usr/bin/env python3
"""Root dispatcher for jormal-tools.

Discovers tools under ./tools/ and runs them in their own uv-managed
environment so each tool keeps its own dependencies and version.
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TOOLS_DIR = ROOT / "tools"


def discover_tools() -> list[str]:
    if not TOOLS_DIR.is_dir():
        return []
    return sorted(
        p.name
        for p in TOOLS_DIR.iterdir()
        if p.is_dir() and (p / "pyproject.toml").is_file()
    )


def list_tools() -> int:
    tools = discover_tools()
    if not tools:
        print("No tools registered under ./tools/")
        return 0
    print("Available tools:")
    for name in tools:
        print(f"  {name}")
    return 0


def run_tool(name: str, args: list[str]) -> int:
    tool_dir = TOOLS_DIR / name
    if not (tool_dir / "pyproject.toml").is_file():
        print(f"error: tool '{name}' not found at {tool_dir}", file=sys.stderr)
        return 1
    if shutil.which("uv") is None:
        print(
            "error: 'uv' is required. See https://docs.astral.sh/uv/",
            file=sys.stderr,
        )
        return 1
    cmd = ["uv", "run", "--project", str(tool_dir), name, *args]
    return subprocess.call(cmd)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tools.py",
        description="Dispatcher for independently managed Python tools under ./tools/.",
        epilog="With no arguments, lists registered tools.",
    )
    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="List registered tools and exit.",
    )
    parser.add_argument(
        "tool",
        nargs="?",
        help="Tool name (a subdirectory of ./tools/ that contains a pyproject.toml).",
    )
    parser.add_argument(
        "tool_args",
        nargs=argparse.REMAINDER,
        help="Arguments forwarded verbatim to the tool.",
    )
    return parser


def main(argv: list[str]) -> int:
    args = build_parser().parse_args(argv[1:])
    if args.list or args.tool is None:
        return list_tools()
    return run_tool(args.tool, args.tool_args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
