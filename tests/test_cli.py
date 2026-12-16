"""CLI integration tests run against a separate database for each test."""

from pathlib import Path

import pytest

from jobtrack import database
from jobtrack.cli import main


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    db_path = tmp_path / "test_jobtrack.db"
    monkeypatch.setenv("JOBTRACK_DB", str(db_path))
    return db_path


def test_add_inserts_into_database(temp_db, capsys):
    """
    The add command should insert a row and print a confirmation
    that includes the new id. Three things to verify:

      1. Exit code is 0 (happy path)
      2. stdout contains the new application id
      3. The database actually got the row
    """
    exit_code = main(["add", "--company", "Anthropic", "--role", "ML Intern"])

    # 1. Exit code
    assert exit_code == 0

    # 2. stdout — capsys captures print() output for assertions
    captured = capsys.readouterr()
    assert "Anthropic" in captured.out
    assert "ML Intern" in captured.out
    assert "#1" in captured.out  # first application id

    # 3. Database side effect — read it back through the real API,
    # not via raw SQL, to verify the public interface end-to-end.
    apps = database.list_applications()
    assert len(apps) == 1
    assert apps[0].company == "Anthropic"
    assert apps[0].role == "ML Intern"


def test_list_outputs_application(temp_db, capsys):
    """
    With a record in the database, `list` should print a table that
    contains the application's company and role.

    Note we don't assert the rich table's box-drawing characters or
    exact layout — that would be brittle (rich could change its
    style). We assert the data content, which is the actual contract.
    """
    # Arrange: insert one application by running add.
    main(["add", "--company", "Stripe", "--role", "Backend Engineer"])
    capsys.readouterr()  # discard add's output so list's output is clean

    # Act: run list.
    exit_code = main(["list"])

    # Assert: exit code + content.
    assert exit_code == 0

    captured = capsys.readouterr()
    assert "Stripe" in captured.out
    assert "Backend Engineer" in captured.out


def test_list_empty_database_shows_friendly_message(temp_db, capsys):
    """
    Running `list` on a fresh database should print a helpful hint,
    not a traceback or an empty table. Exit code stays 0 because
    "nothing to show" isn't a failure — it's a first-time user state.
    """
    exit_code = main(["list"])

    assert exit_code == 0

    captured = capsys.readouterr()
    # We assert on content, not exact wording — the message could be
    # rephrased without breaking the test, but the user-helpful intent
    # must remain.
    assert "No applications" in captured.out
    assert "jobtrack add" in captured.out  # suggested next step


def test_update_returns_exit_code_1_for_unknown_id(temp_db, capsys):
    """
    Updating a non-existent application id is a semantic error —
    the command is syntactically valid (right flag, valid status
    choice) but can't be fulfilled. The contract is exit code 1,
    distinct from argparse's exit code 2 for syntactic errors.

    This test pins that contract: if someone refactors cmd_update
    to silently no-op or to raise, this test catches it.
    """
    exit_code = main(["update", "99", "--status", "interview"])

    assert exit_code == 1

    captured = capsys.readouterr()
    assert "99" in captured.out  # mentions the id the user passed
    assert "no application" in captured.out.lower()  # the "not found" signal


def test_match_missing_cv_returns_exit_code_1(temp_db, capsys, tmp_path):
    """
    Pointing match at a file that doesn't exist is a semantic error,
    not a syntactic one — argparse accepted the path (any string is
    valid), but the filesystem says no such file. Exit code 1 with a
    helpful message that names the missing path.
    """
    missing_path = tmp_path / "does_not_exist.txt"

    exit_code = main(["match", "--cv", str(missing_path)])

    assert exit_code == 1

    captured = capsys.readouterr()
    assert "not found" in captured.out.lower()
    assert str(missing_path) in captured.out  # the user sees which path failed


def test_list_status_filter_shows_only_matching(temp_db, capsys):
    """
    `list --status X` should show applications in status X and hide
    the rest. Two applications, one moved to interview, then filter:
    the interview one appears, the still-applied one does not.

    We assert on company names because that's the user-visible
    contract; the table layout is rich's business.
    """
    main(["add", "--company", "Stripe", "--role", "Backend Engineer"])
    main(["add", "--company", "Anthropic", "--role", "ML Intern"])
    main(["update", "2", "--status", "interview"])
    capsys.readouterr()

    exit_code = main(["list", "--status", "interview"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Anthropic" in captured.out
    assert "Stripe" not in captured.out


def test_list_status_filter_with_no_matches_names_the_status(temp_db, capsys):
    """
    A filter that matches nothing is not the same as an empty database.
    The message should name the status the user asked for, and should
    NOT suggest `jobtrack add` — the user has applications, just none
    in that state. Exit code stays 0.
    """
    main(["add", "--company", "Stripe", "--role", "Backend Engineer"])
    capsys.readouterr()

    exit_code = main(["list", "--status", "offer"])

    assert exit_code == 0
    captured = capsys.readouterr()
    assert "offer" in captured.out
    assert "jobtrack add" not in captured.out


def test_list_rejects_unknown_status_with_exit_code_2(temp_db, capsys):
    """
    An invalid status value is a syntactic error — argparse rejects it
    via `choices` before cmd_list ever runs. argparse exits with code 2,
    which surfaces as SystemExit in-process. Pinning this keeps the
    exit-code layering honest: 2 for "you typed it wrong".
    """
    with pytest.raises(SystemExit) as exc_info:
        main(["list", "--status", "hired"])

    assert exc_info.value.code == 2


EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def test_pdf_and_text_rankings_match_and_cv_stays_out_of_database(
    temp_db, capsys, monkeypatch
):
    monkeypatch.setenv("COLUMNS", "110")
    for name, skills in [("Delta", "C# SQL"), ("Orbit", "C++ SQL")]:
        assert (
            main(["add", "--company", name, "--role", "Dev", "--description", skills])
            == 0
        )
    capsys.readouterr()
    rankings = []
    for filename in ("cv.pdf", "cv.txt"):
        assert main(["match", "--cv", str(EXAMPLES / filename)]) == 0
        rankings.append(capsys.readouterr().out)
    pdf, text = rankings
    assert pdf == text
    assert pdf.index("Orbit") < pdf.index("Delta")
    assert "c#" in pdf and "c++" in pdf
    assert "Mira Vale" not in pdf
    assert b"Mira Vale" not in temp_db.read_bytes()


def test_add_description_file_and_update_existing_application(tmp_path):
    file = tmp_path / "listing.txt"
    file.write_text("Python SQL", encoding="utf-8")
    assert (
        main(
            [
                "add",
                "--company",
                "Acme",
                "--role",
                "QA",
                "--description-file",
                str(file),
            ]
        )
        == 0
    )
    before = database.get_application(1)
    assert before.job_description == "Python SQL"
    assert main(["update", "1", "--description", "C++ SQL"]) == 0
    after = database.get_application(1)
    assert after.job_description == "C++ SQL"
    assert before.status == after.status
    assert before.last_status_change == after.last_status_change
    assert before.applied_at == after.applied_at
    assert main(["update", "1", "--status", "interview"]) == 0
    assert database.get_application(1).job_description == "C++ SQL"


def test_status_and_description_can_be_saved_together(tmp_path):
    assert main(["add", "--company", "Acme", "--role", "QA"]) == 0
    file = tmp_path / "listing.txt"
    file.write_text("Testing & automation", encoding="utf-8")
    assert (
        main(["update", "1", "--status", "offer", "--description-file", str(file)]) == 0
    )
    record = database.get_application(1)
    assert record.status.value == "offer"
    assert record.job_description == "Testing & automation"


def test_invalid_file_does_not_partially_update_a_record(tmp_path, capsys):
    assert main(["add", "--company", "A", "--role", "Dev", "--description", "SQL"]) == 0
    saved = database.get_application(1)
    missing = tmp_path / "missing.pdf"
    assert (
        main(["update", "1", "--status", "offer", "--description-file", str(missing)])
        == 1
    )
    assert "not found" in capsys.readouterr().out
    assert saved == database.get_application(1)


def test_blank_description_does_not_create_a_row(temp_db):
    assert main(["add", "--company", "A", "--role", "Dev", "--description", "  "]) == 1
    assert not temp_db.exists()


@pytest.mark.parametrize(
    "args",
    [
        ["update", "1"],
        [
            "add",
            "--company",
            "A",
            "--role",
            "Dev",
            "--description",
            "C++",
            "--description-file",
            "post.txt",
        ],
    ],
)
def test_incomplete_or_ambiguous_edits_are_usage_errors(args):
    with pytest.raises(SystemExit) as exc:
        main(args)
    assert exc.value.code == 2


def test_older_rows_can_be_made_scorable(temp_db, capsys):
    assert main(["add", "--company", "Pilot", "--role", "Developer"]) == 0
    cmd = ["match", "--cv", str(EXAMPLES / "cv.pdf")]
    assert main(cmd) == 0
    assert "--description" in capsys.readouterr().out
    assert main(["update", "1", "--description", "SQL"]) == 0
    assert main(cmd) == 0
    assert "Pilot" in capsys.readouterr().out


def test_bad_pdf_returns_an_error_without_a_traceback(tmp_path, capsys):
    bad = tmp_path / "broken.pdf"
    bad.write_bytes(b"%PDF-1.7 broken")
    assert main(["match", "--cv", str(bad)]) == 1
    captured = capsys.readouterr()
    assert "Cannot read PDF" in captured.out
    assert "Traceback" not in captured.err


def test_narrow_terminal_shows_the_full_keyword(monkeypatch, capsys):
    monkeypatch.setenv("COLUMNS", "48")
    main(
        [
            "add",
            "--company",
            "[HQ]",
            "--role",
            "Dev",
            "--description",
            "SQL Elasticsearch",
        ]
    )
    capsys.readouterr()
    assert main(["match", "--cv", str(EXAMPLES / "cv.pdf")]) == 0
    output = capsys.readouterr().out
    assert "[HQ]" in output and "elasticsearch" in output


def test_match_on_a_new_database(capsys):
    assert main(["match", "--cv", str(EXAMPLES / "cv.pdf")]) == 0
    assert "No applications" in capsys.readouterr().out


def test_stats_use_saved_status_after_description_edit(capsys):
    main(["add", "--company", "Orbit", "--role", "Backend"])
    main(["update", "1", "--status", "interview"])
    main(["update", "1", "--description", "SQL"])
    capsys.readouterr()
    assert main(["stats"]) == 0
    output = capsys.readouterr().out
    assert "interview" in output
    assert "100.0%" in output


def test_exact_cv_text_and_partial_matches(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("COLUMNS", "104")
    file = tmp_path / "skills.txt"
    file.write_text("C++ SQL", encoding="utf-8")
    main(["add", "--company", "Code", "--role", "Dev", "--description", "C# SQL"])
    main(["add", "--company", "Exact", "--role", "Dev", "--description", "C++ SQL"])
    main(["add", "--company", "SQLTeam", "--role", "Dev", "--description", "SQL"])
    capsys.readouterr()
    assert main(["match", "--cv", str(file)]) == 0
    output = capsys.readouterr().out
    assert "10.0" in output
    assert output.index("Exact") < output.index("SQLTeam") < output.index("Code")
