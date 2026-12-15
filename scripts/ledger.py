"""Recall private editing lessons on this workstation. No uploads or media copies."""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="mode", required=True)
    show = sub.add_parser("show")
    show.add_argument("--project", help="Filter by literal project substring")
    show.add_argument("--limit", type=int, default=6)
    add = sub.add_parser("add")
    add.add_argument("--kind", choices=["test", "feedback", "candidate", "approved"], required=True)
    add.add_argument(
        "--confirmed", action="store_true", help="Only with explicit user approval of this version"
    )
    for k in ("project", "version", "note", "next"):
        add.add_argument("--" + k, required=True)
    a = cli.parse_args()
    path = (
        Path(
            os.environ.get(
                "VIDEO_EDITING_LOG", Path.home() / ".codex" / "video-editing" / "history.jsonl"
            )
        )
        .expanduser()
        .resolve()
    )
    if Path(__file__).resolve().parents[1] in path.parents or path.suffix != ".jsonl":
        sys.exit("Keep a private .jsonl outside the skill folder")
    if a.mode == "show":
        if a.limit < 1:
            sys.exit("Limit must be positive")
        entries = []
        if path.exists():
            with path.open(encoding="utf8") as f:
                for i, line in enumerate(f, 1):
                    if not line.strip():
                        continue
                    try:
                        r = json.loads(line)
                        if not a.project or a.project.casefold() in r["project"].casefold():
                            entries.append(r)
                    except (ValueError, TypeError, KeyError, AttributeError):
                        sys.exit(f"Check history entry {i}. No entries changed.")
        last = next((r for r in reversed(entries) if r.get("kind") == "approved"), None)
        print(json.dumps({"last_approved": last, "recent": entries[-a.limit :]}, indent=2))
        return
    if a.confirmed != (a.kind == "approved"):
        sys.exit("Use --confirmed only for explicit approval of the whole cut")
    if any(not getattr(a, k).strip() for k in ("project", "version", "note", "next")):
        sys.exit("Missing entry detail")
    row = {k: getattr(a, k) for k in ("project", "version", "kind", "note", "next")}
    row["utc"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(path, "a", encoding="utf8", opener=lambda p, flags: os.open(p, flags, 0o600)) as f:
        f.write(json.dumps(row) + "\n")
    print(f"Added {a.kind} to local history")


if __name__ == "__main__":
    main()
