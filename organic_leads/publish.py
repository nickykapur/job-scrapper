"""Publish the encrypted results page while the search is still running.

The page is force-pushed as a single commit to the `gh-pages` branch, which
GitHub Pages serves ("Deploy from a branch"). Pushes are spaced out (default
every 8 minutes) to stay well under Pages' ~10 builds per hour; the final
publish always goes out.

Without GITHUB_TOKEN / GITHUB_REPOSITORY in the environment (a local run)
the page is only written to disk.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import time
from pathlib import Path

from build_page import build_rows

BRANCH = "gh-pages"


class Publisher:
    def __init__(self, site_dir: str, password: str, columns: list[str],
                 every: float = 480):
        self.site = Path(site_dir)
        self.password = password
        self.columns = columns
        self.every = every
        self.last_push = 0.0
        self.token = os.environ.get("GITHUB_TOKEN")
        self.repo = os.environ.get("GITHUB_REPOSITORY")

    def publish(self, leads: list[dict], status: dict, force: bool = False) -> bool:
        if not force and time.monotonic() - self.last_push < self.every:
            return False
        rows = [{c: ("" if l.get(c) is None else l.get(c)) for c in self.columns} for l in leads]
        build_rows(rows, self.columns, str(self.site / "index.html"), self.password, status)
        (self.site / ".nojekyll").write_text("")
        (self.site / "robots.txt").write_text("User-agent: *\nDisallow: /\n")
        self.last_push = time.monotonic()
        if not (self.token and self.repo):
            return True
        ok = self._push()
        label = status.get("state")
        if status.get("total"):
            label += f" {status.get('checked', 0)}/{status['total']}"
        print(f"   page {'published' if ok else 'NOT published (push failed)'} ({label})")
        return ok

    def _push(self) -> bool:
        git_dir = self.site / ".git"
        if git_dir.exists():
            shutil.rmtree(git_dir)
        ident = ["-c", "user.name=github-actions[bot]",
                 "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
        url = os.environ.get("PUBLISH_REMOTE") or \
            f"https://x-access-token:{self.token}@github.com/{self.repo}.git"
        cmds = [
            ["git", "init", "-q", "-b", BRANCH],
            ["git", "add", "-A"],
            ["git", *ident, "commit", "-q", "-m", "Results page (encrypted)"],
            ["git", "push", "-q", "-f", url, BRANCH],
        ]
        for cmd in cmds:
            # Output is swallowed: it could echo the URL, and logs are public.
            r = subprocess.run(cmd, cwd=self.site, capture_output=True)
            if r.returncode != 0:
                return False
        return True
