"""Print a Hebrew review of the change in Otzaria's publication decisions between two revisions."""

import argparse
import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
POLICY = "config/publication-exclusions.json"
# v0.3.1's release builder published every data/entries/*.json, while its
# checked-in dist still contained a 61-card preview. The published asset and
# this exact revision's entry filenames have the same 4,305 IDs.
LEGACY_V031 = "4a9b4d813738f1c7c65b00f80eb3598d0dca2eab"


def git(*args):
    return subprocess.check_output(["git", *args], cwd=ROOT, text=True, encoding="utf-8")


def snapshot(revision):
    commit = git("rev-parse", "--verify", "--end-of-options", revision + "^{commit}").strip()
    policy = {}
    if git("ls-tree", "--name-only", commit, "--", POLICY).strip():
        policy = json.loads(git("show", f"{commit}:{POLICY}"))
    if commit == LEGACY_V031:
        files = git("ls-tree", "--name-only", f"{commit}:data/entries").splitlines()
        return commit, policy, {name[:-5] for name in files if name.endswith(".json")}
    # The built catalogue includes the publication rules in force at this revision.
    # A staged entry file can belong to an identity still awaiting review.
    bundle = json.loads(git("show", f"{commit}:dist/biographies.json"))
    cards = {entry["id"] for entry in bundle["entries"]}
    return commit, policy, cards


def table(title, ids, decisions):
    if not ids:
        return []
    lines = [
        f"## {title} ({len(ids)})", "",
        "| אישיות | מזהה | נימוק מתועד | מקור |", "| --- | --- | --- | --- |",
    ]
    for person_id in sorted(ids, key=lambda key: (decisions[key]["name"], key)):
        row = decisions[person_id]
        name, reason = (row[key].replace("|", r"\|").replace("\n", " ") for key in ("name", "reason"))
        lines.append(f'| {name} | `{person_id}` | {reason} | [מקור](<{row["source"]}>) |')
    return lines + [""]


def report(previous, current):
    old_commit, old, before = snapshot(previous)
    new_commit, new, after = snapshot(current)
    added = new.keys() - old.keys()
    # For a historical review the queue is evaluated against that revision's registry and index.
    people = json.loads(git("show", f"{old_commit}:data/people.json"))
    index = json.loads(git("show", f"{old_commit}:data/index.json"))
    unwritten = added - before
    eligible = {key for key in unwritten if key in index and people.get(key, {}).get("scope") == "ok"}
    changed = {key for key in old.keys() & new.keys() if old[key] != new[key]}
    released = old.keys() - new.keys()
    lines = [
        f"# החלטות העריכה של מהדורת אוצריא · {current}", "",
        f"ההשוואה בין `{previous}` ל־`{current}` מבוססת על רשימת הבחירות המתועדות, "
        "קובצי הכרטיסים ומצב תור הכתיבה בשתי הגרסאות. הנימוקים והמזהים לקוחים מהמרשם המתאים לכל גרסה.", "",
        f"בגרסה הקודמת פורסמו {len(before):,} כרטיסים. בגרסה הנוכחית פורסמו {len(after):,}. "
        f"לרשימת הכרטיסים שהמהדורה משמיטה נוספו {len(added)} מזהים.", "",
    ]
    lines += table("כרטיסים שהופיעו בגרסה הקודמת והוסרו", added & before, new)
    lines += table("מועמדים שהיו כשירים לכתיבה וטרם פורסמו", eligible, new)
    lines += table("הכרעות לגבי מזהים נוספים שטרם פורסמו", unwritten - eligible, new)
    lines += table("הכרעות קיימות שנימוקן או תיעודן עודכנו", changed, new)
    if released:
        lines += ["## מזהים שהוסרו מרשימת ההשמטות", "",
                  "| אישיות | מזהה | כרטיס במהדורה הנוכחית |", "| --- | --- | --- |"]
        for key in sorted(released):
            name = old[key]["name"].replace("|", r"\|")
            lines.append(f"| {name} | `{key}` | {'קיים' if key in after else 'טרם פורסם'} |")
        lines.append("")
    lines += [
        f"[קובצי התצורה בגרסה הקודמת](https://github.com/Otzaria/toldot-gedolei-yisrael/tree/{old_commit}/config) · "
        f"[רשימת ההכרעות בגרסה הנוכחית](https://github.com/Otzaria/toldot-gedolei-yisrael/blob/{new_commit}/{POLICY})",
    ]
    return "\n".join(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", help="previous local Git tag or commit")
    parser.add_argument("current", help="new local Git tag or commit")
    args = parser.parse_args()
    print(report(args.previous, args.current))
