"""Tests: examples/ and doc/guide.md stay true.

Reads examples/ and doc/guide.md. Writes only to pytest's temp folder.
- examples/ holds exactly what tools/make_example.py writes;
- every example command in the guide runs, gives the exit code the guide says, and prints the
  output the guide shows.
"""

from __future__ import annotations

import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUIDE = ROOT / "doc" / "guide.md"
sys.path.insert(0, str(ROOT / "tools"))
import make_example  # noqa: E402


def files(folder: Path) -> dict[str, bytes]:
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def guide_commands() -> list[list[str]]:
    """The commands of the guide that run on examples/ (not those on the live site)."""
    lines = [ln.strip() for ln in GUIDE.read_text(encoding="utf-8").splitlines()]
    return [shlex.split(ln)[2:] for ln in lines
            if ln.startswith("python vispera_check.py --site examples/site ")]


def run(args: list[str]) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "vispera_check.py", *args], cwd=ROOT, capture_output=True, text=True)


def test_examples_are_what_the_script_makes(tmp_path):
    make_example.make(tmp_path)
    assert files(tmp_path) == files(ROOT / "examples"), "run: python tools/make_example.py"


def test_the_example_passes():
    r = run(["--site", "examples/site", "--keys", "examples/keys.csv", "--forecasts", "examples/forecasts.csv", "--to", "2026-12-26"])
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stdout.rstrip().endswith("ALL FORECASTS MATCH")


def test_every_command_of_the_guide_prints_what_the_guide_shows():
    guide = GUIDE.read_text(encoding="utf-8")
    commands = guide_commands()
    assert len(commands) == 4, commands
    for args in commands:
        r = run(args)
        want = 0 if r.stdout.rstrip().endswith("\nALL FORECASTS MATCH") else 1
        assert r.returncode == want and not r.stderr, (args, r.stdout, r.stderr)
        assert f"```text\n{r.stdout}```" in guide, f"the guide does not show the output of: {' '.join(args)}\n{r.stdout}"
