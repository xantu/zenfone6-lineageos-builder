#!/usr/bin/env python3
"""Apply the I01WD changes to a synced Android tree, or verify an existing port."""

import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET


HERE = Path(__file__).resolve().parent
PATCHES = HERE / "patches"
KERNEL = "kernel/asus/sm8150-l24"


def git(project, *args, env=None):
    return subprocess.check_output(["git", "-C", project, *args], env=env)


def verify(project, patch):
    # Keep the real index untouched; include new files even on a patched, unstaged tree.
    with tempfile.TemporaryDirectory() as temp:
        env = dict(os.environ, GIT_INDEX_FILE=str(Path(temp) / "index"))
        git(project, "read-tree", "HEAD", env=env)
        git(project, "apply", "--cached", "--whitespace=error", patch, env=env)
        paths = git(project, "diff", "--cached", "--name-only", "--no-renames", "-z", env=env)
        files = [os.fsdecode(path) for path in paths.split(b"\0") if path]
        git(project, "diff", "--exit-code", "--quiet", "--", *files, env=env)
        deleted = git(project, "diff", "--cached", "--name-only", "--diff-filter=D",
                      "--no-renames", "-z", env=env)
        for name in deleted.split(b"\0"):
            if name and os.path.lexists(Path(project) / os.fsdecode(name)):
                raise SystemExit(f"{project}: deleted file still present: {os.fsdecode(name)}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("check", "apply", "verify", "unapply"))
    parser.add_argument("--resume", action="store_true", help="accept already transitioned projects")
    parser.add_argument("--all-pins", action="store_true", help="check every synced project revision")
    args = parser.parse_args()
    pins = {p.get("path", p.attrib["name"]): p.attrib["revision"]
            for p in ET.parse(HERE / "default.xml").findall("project")}
    patches = {str(p.relative_to(PATCHES).with_suffix("")): p
               for p in sorted(PATCHES.rglob("*.patch"))}
    if not patches:
        raise SystemExit("No port patches found")
    for project in pins if args.all_pins else [KERNEL, *patches]:
        if not (Path(project) / ".git").exists():
            raise SystemExit(f"{project}: missing checkout; complete repo sync first")
        if git(project, "rev-parse", "HEAD").decode().strip() != pins[project]:
            raise SystemExit(f"{project}: expected revision {pins[project]}")
    pending = []
    for project, patch in patches.items():
        if args.command in ("apply", "unapply"):
            # Rewriting files leaves stale stat data behind, which makes
            # "git apply --index" treat unchanged content as modified.
            git(project, "update-index", "-q", "--refresh")
        if args.command == "verify":
            verify(project, patch)
        elif args.command == "unapply":
            # Only reverse an exact match to the pinned port. A clean project
            # was already reversed by a previous interrupted update.
            if args.resume and subprocess.run(
                ["git", "-C", project, "apply", "--check", "--index", "--whitespace=error", patch],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ).returncode == 0:
                continue
            verify(project, patch)
            git(project, "apply", "--check", "--reverse", patch)
            pending.append((project, patch))
        elif args.command == "apply" and args.resume:
            if subprocess.run(
                ["git", "-C", project, "apply", "--check", "--index", "--whitespace=error", patch],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            ).returncode == 0:
                pending.append((project, patch))
            else:
                verify(project, patch)
        else:
            git(project, "apply", "--check", "--index", "--whitespace=error", patch)
            pending.append((project, patch))
    if args.command in ("apply", "unapply"):
        direction = ["--reverse"] if args.command == "unapply" else []
        for project, patch in pending:
            git(project, "apply", *direction, "--whitespace=error", patch)
    print(f"{args.command}: {len(patches)} projects, kernel {pins[KERNEL]}")


if __name__ == "__main__":
    main()
