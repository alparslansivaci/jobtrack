# jobtrack

[![CI](https://github.com/alparslansivaci/jobtrack/actions/workflows/ci.yml/badge.svg)](https://github.com/alparslansivaci/jobtrack/actions/workflows/ci.yml)
[![Python 3.10+](https://img.shields.io/badge/python-3.10%2B-2d648e)](pyproject.toml)
[![License MIT](https://img.shields.io/badge/license-MIT-167566)](LICENSE)

Track job applications in SQLite and compare saved descriptions with a PDF or plain-text CV. Everything runs locally. The CV stays in memory and jobtrack never sends it to an external service.

![Terminal ranking of three sample listings. Orbit matches C++, while Lumen calls for C# and .NET.](examples/match.png)

I started this project when my internship spreadsheet passed fifty rows. I wanted to see which applications had moved forward and which listings mentioned skills missing from my CV.

## Quick start

Use Python 3.10 or later. From a macOS or Linux terminal, run

```sh
git clone https://github.com/alparslansivaci/jobtrack.git
cd jobtrack
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
```

On Windows, create the environment with `py -m venv .venv` and activate it with `.\.venv\Scripts\Activate.ps1` in PowerShell.

### Try the sample data

The following commands use a temporary database in a subshell. Your own application history stays separate. The [fictional CV](examples/cv.pdf) and [plain-text copy](examples/cv.txt) produce the same ranking.

```sh
(
  export JOBTRACK_DB="$(mktemp -d)/demo.db"
  jobtrack add --company Orbit --role "Search intern" \
    --description "C++17 Python SQL Git search index query latency"
  jobtrack add --company Lumen --role "Backend intern" \
    --description "C# SQL .NET Docker"
  jobtrack add --company Fjord --role "Data intern" \
    --description "Python SQL PostgreSQL data pipeline dbt"
  jobtrack update 1 --status interview
  jobtrack update 3 --status assessment
  jobtrack list
  jobtrack match --cv examples/cv.pdf
)
```

![Application history showing an assessment, a submitted application and an interview.](examples/list.png)

### Track your own applications

```sh
jobtrack add --company Acme --role "Software engineer" --description-file posting.txt
jobtrack list --status applied
jobtrack update 1 --status interview
jobtrack match --cv ~/Documents/cv.pdf
jobtrack stats
```

Replace `1` with the ID printed by `add` or shown in `list`. Use the application ID for edits. The rank in `match` changes with the CV and the set of listings.

| Command | What it does |
| --- | --- |
| `add` | Saves a company and role. Include `--description "…"` or `--description-file PATH` to enable matching. |
| `list` | Shows the most recent applications first. Use `--status` to select one stage. |
| `update ID` | Changes the status, replaces the description, or does both in one transaction. Editing only the description preserves the status timestamp. |
| `match --cv PATH` | Ranks every application with a description and shows up to three shared and three missing keywords per row. |
| `stats` | Reports totals, active and closed counts, response rate, and breakdowns by status and source. |

Add a missing description later with `jobtrack update 7 --description-file posting.pdf`. Both file options accept UTF-8 text and PDFs with selectable text. Run OCR on image-only scans first. Export a password-free copy of an encrypted PDF before matching.

The default database is `~/.jobtrack/jobtrack.db`. Set `JOBTRACK_DB` to use another SQLite file. The database stores application details and job descriptions. Keep personal databases, CVs and private listings outside the repository.

## How matching works

The [matcher](jobtrack/matcher.py) fits one TF-IDF vocabulary across the CV and all saved descriptions. It compares each listing with the CV using cosine similarity and scales the result from 0 to 10. Scores measure word overlap. Their best use is comparing listings in the same run, since adding a listing can change term weights.

**Why punctuation matters.** The default tokenizer discarded both `C++` and `C#`. Given `C++ SQL` and `C# SQL`, it saw only `SQL` and returned a perfect match. The tokenizer now preserves `C`, `C++`, `C#`, `F#`, `R` and `.NET`. It also recognizes `C++17` as `C++`.

```python
from jobtrack.matcher import match_score

result = match_score("C++ SQL", "C# SQL")
print(result.score)             # 3.4
print(result.strong_matches)    # ['sql']
print(result.missing_keywords)  # ['c#']
```

Term weights come from the listing. Equal weights break alphabetically and equal scores retain input order. English stop words and common hiring terms are filtered. The matcher has no synonym dictionary, so `ML` and `machine learning` can still score differently.

## Development

```sh
python -m pip install -e ".[dev]"
python -m pytest --cov=jobtrack --cov-report=term-missing
```

[CI](.github/workflows/ci.yml) runs the suite on Python 3.10 through 3.13. Tests use temporary databases and synthetic documents. They cover ranking, PDF extraction, invalid input, status changes and database isolation.

| Module | Responsibility |
| --- | --- |
| [cli.py](jobtrack/cli.py) | Command parsing, exit codes and terminal tables |
| [documents.py](jobtrack/documents.py) | Local PDF and UTF-8 text extraction |
| [matcher.py](jobtrack/matcher.py) | Tokenization, scoring and keyword ranking |
| [database.py](jobtrack/database.py) | SQLite queries and transactions |
| [models.py](jobtrack/models.py) | Pydantic records and application statuses |
| [stats.py](jobtrack/stats.py) | Counts and response metrics |

## Roadmap

- **CLI** — Add pagination, CSV export and a report of recurring missing skills.
- **Follow-ups** — Support posting URLs, interview notes and reminders for unanswered applications.
- **Web** — Expose the existing SQLite data through a small FastAPI service and a read-only dashboard.
- **Matching** — Compare multiple CV versions and explore an optional semantic matcher.
- **Mobile** — Add single-user sync, quick status updates and reminders.

## License

[MIT](LICENSE)
