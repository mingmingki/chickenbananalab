"""Show a controlled development handoff in an independently verified local checkout."""
import argparse
import json
import re
import subprocess
from pathlib import Path
parser=argparse.ArgumentParser(description=__doc__)
parser.add_argument("ticket",type=Path)
args=parser.parse_args()
ticket=json.loads(args.ticket.read_text())
def git(*args):
    return subprocess.check_output(["git",*args],text=True).strip()
repo=ticket["repo"]
if not re.fullmatch(r"[A-Za-z0-9_.-]{1,39}/[A-Za-z0-9_.-]{1,100}",repo):
    raise SystemExit("Invalid repo")
url=git("remote","get-url","origin")
expected={f"https://github.com/{repo}",f"https://github.com/{repo}.git",f"git@github.com:{repo}.git",f"ssh://git@github.com/{repo}.git"}
if url not in expected or git("status","--porcelain"):
    raise SystemExit("Wrong origin or dirty checkout; no action taken")
if git("branch","--show-current") in ("","main","master"):
    raise SystemExit("Make a separate development branch first")
if ticket["engine"] not in ("codex","claude"):
    raise SystemExit("Unknown engine")
print(f"Verified checkout: {repo}, ticket {ticket['ticket']}, {ticket['engine']}")
print(ticket["prompt"])
print("No agent was launched. Review and pass this prompt to the selected agent.")
