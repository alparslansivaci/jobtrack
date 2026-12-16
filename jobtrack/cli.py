"""Command-line interface for tracking applications and matching local CVs."""

import argparse
import sys
from pathlib import Path

from rich import box
from rich.console import Console
from rich.table import Table
from rich.text import Text

from jobtrack.database import (
    add_application,
    init_db,
    list_applications,
    update_application,
)
from jobtrack.documents import DocumentError, read_document
from jobtrack.models import Application, MatchResult, Status
from jobtrack.stats import summary


def _description_options(parser: argparse.ArgumentParser) -> None:
    options = parser.add_mutually_exclusive_group()
    options.add_argument(
        "--description", help="Job description to save with the application"
    )
    options.add_argument(
        "--description-file",
        type=Path,
        metavar="PATH",
        help="Load the job description from a UTF-8 text file or PDF",
    )


def _description(args: argparse.Namespace) -> str | None:
    if args.description_file is not None:
        return read_document(args.description_file, "job description")
    if args.description is None:
        return None
    if not args.description.strip():
        raise DocumentError("The job description cannot be blank.")
    return args.description.strip()


def cmd_add(args: argparse.Namespace) -> int:
    """Validate the optional description before creating a record."""
    app = Application(
        company=args.company, role=args.role, job_description=_description(args)
    )
    init_db()
    new_id = add_application(app)
    print(f"Added application #{new_id}: {app.company} — {app.role}")
    return 0


def _status_style(status: str) -> str:
    styles = {
        "applied": "blue",
        "assessment": "cyan",
        "interview": "yellow",
        "offer": "green",
        "rejected": "red",
        "withdrawn": "dim",
        "ghosted": "magenta",
    }
    return styles.get(status, "white")


def _score_style(score: float) -> str:
    if score >= 7.5:
        return "green"
    if score >= 5.0:
        return "yellow"
    return "default"


def _table(title: str) -> Table:
    return Table(
        title=title,
        title_justify="left",
        title_style="bold",
        header_style="bold cyan",
        box=box.SIMPLE_HEAVY,
        pad_edge=False,
    )


def cmd_list(args: argparse.Namespace) -> int:
    """
    Print applications as a rich table, optionally filtered by status.

    The filter lives in the database layer (a WHERE clause), not here —
    the CLI just converts the argparse string to a Status enum and
    passes it through. argparse's `choices` already rejected anything
    that isn't a valid status, so the Status() construction can't raise.

    Empty results are a real user state (first-time use, or no
    applications in the requested status), not an error — we print a
    hint instead of an empty table. The hint differs: an empty database
    should nudge toward `add`, an empty filter should say which status
    had no matches. Exit code stays 0 either way because "nothing to
    show" isn't a failure.
    """
    init_db()
    status = Status(args.status) if args.status else None
    apps = list_applications(status=status)

    if not apps:
        if status is None:
            print("No applications yet. Try jobtrack add --company X --role Y")
        else:
            print(f"No applications with status '{status.value}'.")
        return 0

    title = f"Applications ({len(apps)})"
    if status is not None:
        title = f"Applications — {status.value} ({len(apps)})"
    table = _table(title)
    table.add_column("ID", justify="right", style="dim")
    table.add_column("Company")
    table.add_column("Role")
    table.add_column("Source", style="dim")
    table.add_column("Status")
    table.add_column("Applied", style="dim")

    for app in apps:
        table.add_row(
            str(app.id),
            Text(app.company),
            Text(app.role),
            Text(app.source),
            f"[{_status_style(app.status.value)}]{app.status.value}[/]",
            app.applied_at.strftime("%Y-%m-%d"),
        )

    console = Console()
    console.print(table)
    return 0


def cmd_stats(args: argparse.Namespace) -> int:
    """
    Print the summary statistics in a readable layout.

    Why call summary() (the facade) instead of the individual stat
    functions? The CLI is presentation — composition is the stats
    module's job. If I called total_count, response_rate, etc. one
    by one here, the CLI would have to know which functions exist
    and in what order to present them. summary() centralizes that
    contract.

    Empty database returns a 0% response rate and empty breakdowns
    — the underlying stat functions are total in the math sense
    (defined on empty input), so the CLI doesn't need a special case.
    """
    init_db()
    apps = list_applications()
    data = summary(apps)
    console = Console()

    # Top-line numbers — what the user wants at a glance.
    console.print(f"\n[bold]Total applications:[/bold] {data['total']}")
    console.print(
        f"[bold]Active:[/bold] {data['active_vs_closed']['active']}  "
        f"[bold]Closed:[/bold] {data['active_vs_closed']['closed']}"
    )
    console.print(f"[bold]Response rate:[/bold] {data['response_rate']}%\n")

    # Status breakdown — one row per status, sorted by count descending
    # so the most common shows first. Sorting is a presentation choice,
    # not a stat function concern.
    if data["status_breakdown"]:
        status_table = _table("By status")
        status_table.add_column("Status")
        status_table.add_column("Count", justify="right")
        for status, count in sorted(
            data["status_breakdown"].items(),
            key=lambda item: item[1],
            reverse=True,
        ):
            status_table.add_row(
                f"[{_status_style(status)}]{status}[/]",
                str(count),
            )
        console.print(status_table)

    # Source breakdown — same shape as status, different data.
    if data["source_breakdown"]:
        source_table = _table("By source")
        source_table.add_column("Source")
        source_table.add_column("Count", justify="right")
        for source, count in sorted(
            data["source_breakdown"].items(),
            key=lambda item: item[1],
            reverse=True,
        ):
            source_table.add_row(Text(source), str(count))
        console.print(source_table)

    return 0


def cmd_update(args: argparse.Namespace) -> int:
    """Apply description and status changes in a single transaction."""
    status = Status(args.status) if args.status is not None else None
    description = _description(args)
    init_db()
    if not update_application(args.id, status=status, job_description=description):
        print(f"No application found with id {args.id}")
        return 1

    changes = []
    if status is not None:
        changes.append(status.value)
    if description is not None:
        changes.append("description saved")
    print(f"Updated application #{args.id} → {', '.join(changes)}")
    return 0


def cmd_match(args: argparse.Namespace) -> int:
    """Rank saved descriptions without storing the contents of the CV."""
    cv_text = read_document(args.cv)
    init_db()
    apps = list_applications()
    if not apps:
        print("No applications in the database yet.")
        return 0

    # Keep imports of NumPy and scikit-learn off the other commands' startup path.
    from jobtrack.matcher import rank_jobs

    ranked = rank_jobs(cv_text, apps)
    if not ranked:
        print("No applications with a job description to match against.")
        print('Try jobtrack update ID --description "Python SQL"')
        return 0

    _print_matches(Console(), ranked)
    return 0


def _print_matches(
    console: Console, ranked: list[tuple[Application, MatchResult]]
) -> None:
    """Allow full keywords to wrap on small screens instead of truncating them."""
    title = f"CV match ranking ({len(ranked)} scored)"
    if console.width < 72:
        console.print(Text(title, style="bold"))
        for rank, (app, result) in enumerate(ranked, start=1):
            console.print(
                Text(
                    f"{rank}. {app.company} — {app.role}  {result.score:.1f}/10",
                    style="bold cyan",
                )
            )
            console.print(
                Text("   Matched: " + (", ".join(result.strong_matches[:3]) or "—"))
            )
            console.print(
                Text("   Missing: " + (", ".join(result.missing_keywords[:3]) or "—"))
            )
        return

    table = _table(title)
    table.add_column("Rank", justify="right", style="dim", no_wrap=True)
    table.add_column("Score", justify="right", no_wrap=True)
    table.add_column("Company")
    table.add_column("Role")
    table.add_column("Matched", overflow="fold", style="green")
    table.add_column("Missing keywords", overflow="fold", style="yellow")

    for rank, (app, result) in enumerate(ranked, start=1):
        table.add_row(
            str(rank),
            Text(f"{result.score:.1f}", style=_score_style(result.score)),
            Text(app.company),
            Text(app.role),
            Text(", ".join(result.strong_matches[:3]) or "—"),
            Text(", ".join(result.missing_keywords[:3]) or "—"),
        )
    console.print(table)


def build_parser() -> argparse.ArgumentParser:
    """
    Build the top-level parser and all subcommand parsers.

    Why a separate function? It makes the parser construct-able from
    tests without going through sys.argv, and it keeps main() small.
    """
    parser = argparse.ArgumentParser(
        prog="jobtrack",
        description="Track internship applications from the command line.",
    )
    subparsers = parser.add_subparsers(
        dest="command",
        required=True,
        help="Available commands",
    )

    # add
    p_add = subparsers.add_parser("add", help="Add a new application")
    p_add.add_argument("--company", required=True, help="Company name")
    p_add.add_argument("--role", required=True, help="Role/position title")
    _description_options(p_add)
    p_add.set_defaults(func=cmd_add)

    # list
    p_list = subparsers.add_parser("list", help="List applications")
    p_list.add_argument(
        "--status",
        choices=[s.value for s in Status],
        help="Only show applications with this status",
    )
    p_list.set_defaults(func=cmd_list)

    # stats
    p_stats = subparsers.add_parser("stats", help="Show summary statistics")
    p_stats.set_defaults(func=cmd_stats)

    # update
    p_update = subparsers.add_parser("update", help="Change the status or description")
    p_update.add_argument("id", type=int, help="Application ID")
    p_update.add_argument(
        "--status", choices=[s.value for s in Status], help="New status"
    )
    _description_options(p_update)
    p_update.set_defaults(func=cmd_update)

    # match
    p_match = subparsers.add_parser("match", help="Rank applications against a CV")
    p_match.add_argument(
        "--cv",
        type=Path,
        required=True,
        metavar="PATH",
        help="Path to your CV (UTF-8 text or a PDF with selectable text)",
    )
    p_match.set_defaults(func=cmd_match)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if (
        args.command == "update"
        and args.status is None
        and args.description is None
        and args.description_file is None
    ):
        parser.error("update requires --status, --description or --description-file")
    try:
        return args.func(args)
    except DocumentError as exc:
        print(exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
