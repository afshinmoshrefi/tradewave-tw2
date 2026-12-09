"""Cron installers must verify the installed crontab without a pipe race.

`set -o pipefail` + `crontab -l | grep -q PATTERN` fails at random: grep -q exits on the
first match, crontab -l then gets SIGPIPE (exit 141), and pipefail turns a present line
into "missing". This aborted staging release tw2-20261209-02. The installers read the
crontab into a string first (`grep -qF X <<<"$(crontab -l)"`).
"""
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RACY = re.compile(r"crontab -l\s*\|\s*grep\b[^\n]*-q")


def test_no_installer_pipes_crontab_into_grep_q():
    bad = [f"{p.relative_to(ROOT)}:{n}" for p in sorted((ROOT / "ops").rglob("*.sh"))
           for n, line in enumerate(p.read_text().splitlines(), 1) if RACY.search(line)]
    assert bad == []


def test_herestring_check_is_stable_under_pipefail():
    # A large listing with the match near the top: the racy pipe fails often here.
    script = ('set -euo pipefail; big() { echo "10 7 * * 1-5 job --send"; seq 1 200000; }; '
              'for i in $(seq 1 20); do grep -qF "job --send" <<<"$(big)" || exit 7; done')
    assert subprocess.run(["bash", "-c", script]).returncode == 0
