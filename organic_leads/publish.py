"""Publish the encrypted results page while the search is still running.

The page is force-pushed as a single commit to the `gh-pages` branch, which
GitHub Pages serves ("Deploy from a branch"). Each campaign owns one folder
of that branch (Panama the root page, Dublin South `dublin/`); a publish
replaces only its own folder and keeps the others. Pushes are spaced out
(default every 8 minutes) to stay well under Pages' ~10 builds per hour; the
final publish always goes out.

Without GITHUB_TOKEN / GITHUB_REPOSITORY in the environment (a local run)
the page is only written to disk.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path

from build_page import build_rows

BRANCH = "gh-pages"


class Publisher:
    ROOT_FILES = ("index.html", ".nojekyll", "robots.txt")

    def __init__(self, site_dir: str, password: str, columns: list[str],
                 every: float = 480, subdir: str = "", title: str = "Panama organic leads",
                 lang: str = "es", region: str = "PA", template: Path | None = None):
        self.title, self.lang, self.region = title, lang, region
        self.template = template
        self.site = Path(site_dir)
        self.subdir = subdir.strip("/")
        self.password = password
        self.columns = columns
        self.every = every
        self.last_push = 0.0
        self.token = os.environ.get("GITHUB_TOKEN")
        self.repo = os.environ.get("GITHUB_REPOSITORY")

    def publish(self, leads: list[dict], status: dict, force: bool = False,
                extra: dict | None = None) -> bool:
        if not force and time.monotonic() - self.last_push < self.every:
            return False
        rows = [{c: ("" if l.get(c) is None else l.get(c)) for c in self.columns} for l in leads]
        build_rows(rows, self.columns, str(self.site / "index.html"), self.password, status,
                   title=self.title, lang=self.lang, region=self.region,
                   template=self.template, extra=extra)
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
        ident = ["-c", "user.name=github-actions[bot]",
                 "-c", "user.email=41898282+github-actions[bot]@users.noreply.github.com"]
        url = os.environ.get("PUBLISH_REMOTE") or \
            f"https://x-access-token:{self.token}@github.com/{self.repo}.git"
        work = Path(tempfile.mkdtemp(prefix="pages-"))

        def git(*args) -> bool:
            # Output is swallowed: it could echo the URL, and logs are public.
            return subprocess.run(["git", *args], cwd=work, capture_output=True).returncode == 0

        try:
            if not git("init", "-q", "-b", BRANCH):
                return False
            # Start from what is published now, so other campaigns' pages stay.
            if git("fetch", "-q", "--depth=1", url, BRANCH):
                git("checkout", "-q", "FETCH_HEAD", "--", ".")
            if self.subdir:
                target = work / self.subdir
                if target.exists():
                    shutil.rmtree(target)
                shutil.copytree(self.site, target)
                for f in self.ROOT_FILES[1:]:  # .nojekyll and robots.txt at the root
                    shutil.copy2(self.site / f, work / f)
            else:
                for f in self.ROOT_FILES:
                    shutil.copy2(self.site / f, work / f)
            return (git("add", "-A")
                    and git(*ident, "commit", "-q", "-m", "Results pages (encrypted)")
                    and git("push", "-q", "-f", url, BRANCH))
        finally:
            shutil.rmtree(work, ignore_errors=True)
