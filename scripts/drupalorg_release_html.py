#!/usr/bin/env python3
"""Build the HTML for the Drupal.org release form from a release notes draft.

Steps:

1. Copy the draft text from a start heading (default "### Requirements") to
   the end into {project}/summaries/{period}.upgrade.md. Headings move one
   level down (the report puts them under an "Upgrade notes" h3), and nested
   list items are indented with 4 spaces, as Python-Markdown needs.
2. Run release_notes.py for the period.
3. Post-process the report:
   - optional: put one organization first in the Organizations line;
   - move "Upgrade notes" after "Release notes from merge requests";
   - optional: add a "Changes since <previous> (compare)" line at the top.
4. Write the result to the output file.

Example:

    python3 scripts/drupalorg_release_html.py --period 1.0.0 \\
        --draft ~/path/1.0.0-release-notes-draft.md \\
        --out ~/path/1.0.0-drupalorg-release-notes.html \\
        --previous 1.0.0-rc3 --first-org "Salsa Digital"
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
from pathlib import Path

from project import ProjectConfig, add_project_argument

SCRIPTS_DIR = Path(__file__).resolve().parent


def draft_to_upgrade_markdown(draft: str, start_heading: str) -> str:
    """Return the upgrade notes Markdown for the report from the draft text."""
    pattern = re.compile(r"^" + re.escape(start_heading) + r"\s*$", re.M)
    match = pattern.search(draft)
    if not match:
        raise SystemExit(f"Start heading not found in the draft: {start_heading}")
    body = draft[match.start():]
    # One heading level down: the report renders these under an h3.
    body = re.sub(r"^(#{2,5}) ", r"#\1 ", body, flags=re.M)
    # Python-Markdown needs 4-space indentation for nested content.
    body = re.sub(r"(?m)^  (?=\S)", "    ", body)
    # A nested paragraph followed by a top-level item needs a blank line.
    body = re.sub(r"(?m)^(    (?!- )\S.*)\n(- )", r"\1\n\n\2", body)
    return body.rstrip() + "\n"


def put_org_first(html: str, org: str) -> str:
    """Move one organization to the start of the Organizations line."""
    match = re.search(r"(<p><strong>Organizations:</strong> )(.*?)(</p>)", html)
    if not match:
        raise SystemExit("No Organizations line in the report.")
    items = re.split(r", (?=<a )", match.group(2))
    first = [item for item in items if f">{org}<" in item]
    if len(first) != 1:
        raise SystemExit(f"Organization not found once in the report: {org}")
    ordered = first + [item for item in items if item not in first]
    return html[: match.start(2)] + ", ".join(ordered) + html[match.end(2):]


def move_upgrade_notes_last(html: str) -> str:
    """Move the Upgrade notes section to the end of the report."""
    start = html.find("<h3>Upgrade notes</h3>")
    if start == -1:
        return html
    end = html.find("<h3>", start + 1)
    if end == -1:
        return html
    section = html[start:end].rstrip("\n")
    rest = html[:start] + html[end:].rstrip("\n")
    return rest + "\n" + section + "\n"


def compare_line(project: ProjectConfig, previous: str, period: str) -> str:
    """Return the "Changes since <previous> (compare)" paragraph."""
    release = project.drupal_release_url(previous)
    compare = project.gitlab_compare_url(previous, period)
    return (
        f'<p>Changes since <a href="{release}">{previous}</a> '
        f'(<a href="{compare}">compare</a>)</p>\n'
    )


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--period", required=True, help="Release, e.g. 1.0.0.")
    parser.add_argument(
        "--draft", required=True, type=Path, help="Release notes draft (Markdown)."
    )
    parser.add_argument(
        "--out", required=True, type=Path, help="HTML file to write."
    )
    parser.add_argument(
        "--start-heading",
        default="### Requirements",
        help='First heading of the draft to copy (default: "### Requirements").',
    )
    parser.add_argument(
        "--previous",
        help="Previous release for the compare line, e.g. 1.0.0-rc3.",
    )
    parser.add_argument(
        "--first-org",
        help="Organization to show first in the Organizations line.",
    )
    add_project_argument(parser)
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    project = ProjectConfig.load(args.project)
    project.ensure_dirs()

    draft = args.draft.expanduser().read_text(encoding="utf-8")
    upgrade = project.summaries_dir / f"{args.period}.upgrade.md"
    upgrade.write_text(
        draft_to_upgrade_markdown(draft, args.start_heading), encoding="utf-8"
    )

    subprocess.run(
        [
            sys.executable,
            str(SCRIPTS_DIR / "release_notes.py"),
            "--period",
            args.period,
            "--project",
            args.project,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
    )

    html = project.release_notes_report(args.period).read_text(encoding="utf-8")
    if args.first_org:
        html = put_org_first(html, args.first_org)
    html = move_upgrade_notes_last(html)
    # release_notes.py adds the line itself after the release exists.
    if args.previous and "<p>Changes since " not in html:
        html = compare_line(project, args.previous, args.period) + html

    out = args.out.expanduser()
    out.write_text(html, encoding="utf-8")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
