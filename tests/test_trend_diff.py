import json

import pytest
from conftest import CLAUDE_TRAILER

from grokmap.cli import main
from grokmap.config import Config
from grokmap.prdiff import MARKER, compute, render_markdown
from grokmap.quiz import mark
from grokmap.trend import collect, renamed_path, render_text, to_json


def test_renamed_paths():
    assert renamed_path("src/a.py") == "src/a.py"
    assert renamed_path("old.py => new.py") == "new.py"
    assert renamed_path("src/{core => engine}/x.py") == "src/engine/x.py"
    assert renamed_path("src/{ => sub}/x.py") == "src/sub/x.py"


def test_trend_counts_lines_by_agent(mixed_repo):
    by, buckets = collect(mixed_repo.root, Config(), by="week")
    data = to_json(by, buckets)
    # numstat counts blank lines too; package-lock.json and the binary are excluded
    assert data["summary"]["tools"] == {"claude": 11, "copilot": 5}
    assert data["summary"]["human"] == 6
    assert all(p["start"] <= q["start"] for p, q in zip(data["periods"], data["periods"][1:], strict=False))
    text = render_text(by, buckets)
    assert "By agent: claude 11, copilot 5" in text


def test_trend_by_month_and_empty_repo(mixed_repo, tmp_path):
    from conftest import Repo

    by, buckets = collect(mixed_repo.root, Config(), by="month")
    assert by == "month" and len(buckets) == 1 and buckets[0].start.day == 1
    assert collect(Repo(tmp_path / "empty").root, Config()) == ("week", [])


@pytest.mark.parametrize("by", ["week", "month"])
def test_trend_filters_author_dates_before_bucketing(repo, capsys, by):
    # All four commits fall in the same UTC week and month. The middle two
    # bracket January 2 in UTC despite the different local author dates.
    dates = ["2026-01-01T23:59:59Z", "2026-01-01T19:00:00-05:00", "2026-01-03T00:59:59+01:00", "2026-01-03T00:00:00Z"]
    for i, stamp in enumerate(dates):
        repo.write(f"f{i}.py", "x = 1\n" * (i + 1))
        repo.git("add", "-A")
        repo.git("commit", "-qm", f"change {i}", "--date", stamp)

    args = ["-C", str(repo.root), "trend", "--by", by, "--json"]
    assert main([*args, "--since", "2026-01-02", "--until", "2026-01-02"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["summary"]["human"] == 5
    assert len(data["periods"]) == 1

    # Changing the range must not require rebuilding the history cache.
    assert main([*args, "--until", "2026-01-02", "--commits"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["human"] == 3
    assert main([*args, "--until", "2025-12-31"]) == 0
    assert json.loads(capsys.readouterr().out)["periods"] == []


@pytest.mark.parametrize(
    ("args", "message"),
    [
        (["--until", "2026-02-29"], "--until"),
        (["--until", "20260101"], "YYYY-MM-DD"),
        (["--since", "2026-02-30"], "since"),
        (["--since", "2026-01-03", "--until", "2026-01-02"], "--since"),
    ],
)
def test_trend_rejects_invalid_date_ranges(repo, capsys, args, message):
    assert main(["-C", str(repo.root), "trend", *args]) == 2
    result = capsys.readouterr()
    assert message in result.err
    assert not result.out


def test_pr_diff_only_counts_branch_lines(mixed_repo):
    repo = mixed_repo
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("src/new.py", "def f():\n    return 1\n")
    p = repo.root / "src" / "ai.py"
    p.write_text(p.read_text() + "\n\ndef diameter(r):\n    return 2 * r\n")
    repo.commit("feature" + CLAUDE_TRAILER)
    repo.write("src/human.py", (repo.root / "src/human.py").read_text() + "\n\ndef mul(a, b):\n    return a * b\n")
    repo.commit("human change")

    d = compute(repo.root, Config(), "main")
    by_path = {f.path: f for f in d.files}
    assert by_path["src/new.py"].ai == 2
    assert by_path["src/ai.py"].ai == 2  # the 7 older Claude lines predate the branch
    assert by_path["src/human.py"].human == 2 and by_path["src/human.py"].ai == 0
    assert d.ai == 4 and d.unread == 4 and d.commits == 2

    mark(repo.root, Config(), ["src/new.py"], 1.0, "quiz", "dev@example.com", None)
    d = compute(repo.root, Config(), "main")
    assert d.understood == 2 and d.unread == 2
    md = render_markdown(d)
    assert md.startswith(MARKER) and "**4 AI-written lines**" in md and "grokmap quiz --diff main" in md


def test_pr_diff_debt_weighs_lines_like_the_repository_debt(mixed_repo):
    repo = mixed_repo
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("src/new.py", "def f():\n    return 1\n")
    repo.commit("ai" + CLAUDE_TRAILER)
    repo.write("src/more.py", "def g():\n    return 2\n")
    repo.commit("human")
    assert compute(repo.root, Config(), "main").debt_pct == 50.0

    mark(repo.root, Config(), ["src/new.py"], 1.0, "review", "dev@example.com", None)
    assert compute(repo.root, Config(), "main").debt_pct == 25.0  # skimmed lines count half
    mark(repo.root, Config(), ["src/new.py"], 1.0, "quiz", "dev@example.com", None)
    assert compute(repo.root, Config(), "main").debt_pct == 0.0


def test_pr_diff_cli(mixed_repo, capsys):
    repo = mixed_repo
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("src/x.py", "VALUE = 1\n")
    repo.commit("x" + CLAUDE_TRAILER)
    root = str(repo.root)
    assert main(["-C", root, "diff", "--base", "main", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["ai"] == 1
    assert main(["-C", root, "diff", "--base", "main", "--max-unread", "0"]) == 1
    capsys.readouterr()
    assert main(["-C", root, "diff", "--base", "no-such-branch"]) == 2


def test_report_contains_trend_and_note(mixed_repo, capsys, tmp_path):
    out = tmp_path / "r.html"
    assert main(["-C", str(mixed_repo.root), "report", "-o", str(out), "--note", "hello <world>"]) == 0
    html = out.read_text()
    assert '"trend":{"by":' in html and '"note":"hello \\u003cworld\\u003e"' in html
    assert main(["-C", str(mixed_repo.root), "trend", "--json"]) == 0


def test_ci_reads_the_base_branchs_config_and_ledger(mixed_repo, tmp_path, capsys):
    """A pull request can't pass its own gate by adding ledger lines or loosening .grokmap.toml."""
    import json

    from grokmap.cli import main

    repo = mixed_repo
    base_dir = tmp_path / "base"
    base_dir.mkdir()
    (base_dir / "ledger.jsonl").write_text("")
    repo.git("checkout", "-q", "-b", "pr")
    repo.write("src/pr.py", "def f():\n    return 1\n")
    repo.commit("feature" + CLAUDE_TRAILER)
    assert main(["-C", str(repo.root), "mark", "src/pr.py", "--score", "1", "--who", "me@x.io"]) == 0
    (repo.root / ".grokmap.toml").write_text('[grokmap]\nexclude = ["**"]\n')
    repo.commit("self-approve")
    capsys.readouterr()

    # trusting the branch: the PR passes its own gate
    assert main(["-C", str(repo.root), "diff", "--base", "main", "--max-unread", "0"]) == 0
    capsys.readouterr()
    # trusting the base branch: it doesn't, and the self-reported record is listed
    flags = ["--config-file", str(base_dir / "missing.toml"), "--ledger-file", str(base_dir / "ledger.jsonl")]
    assert main([*flags, "-C", str(repo.root), "diff", "--base", "main", "--max-unread", "0"]) == 1
    capsys.readouterr()
    assert main([*flags, "-C", str(repo.root), "diff", "--base", "main", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["unread"] == 2 and out["self_reported"]["records"][0]["who"] == "me@x.io"
    assert main([*flags, "-C", str(repo.root), "diff", "--base", "main", "--markdown"]) == 0
    md = capsys.readouterr().out
    assert "Self-reported in this PR" in md and "`me@x.io`" in md
    assert main([*flags, "-C", str(repo.root), "check", "--max-debt", "10"]) == 1


def test_trend_counts_commits_and_merged_changes(repo, capsys):
    import json

    from grokmap.cli import main

    repo.write("a.py", "x = 1\n")
    repo.commit("human base")
    repo.git("checkout", "-q", "-b", "agent")
    for i in range(3):
        repo.write(f"f{i}.py", f"y = {i}\n")
        repo.commit(f"agent {i}" + CLAUDE_TRAILER)
    repo.git("checkout", "-q", "main")
    repo.git("merge", "-q", "--no-ff", "agent", "-m", "merge the agent branch", env={"GIT_AUTHOR_DATE": "2026-01-07T12:00:00Z"})
    root = str(repo.root)
    assert main(["-C", root, "trend", "--commits", "--json"]) == 0
    s = json.loads(capsys.readouterr().out)["summary"]
    assert (s["ai"], s["human"]) == (3, 1)  # every non-merge commit
    assert main(["-C", root, "trend", "--commits", "--first-parent", "--json"]) == 0
    s = json.loads(capsys.readouterr().out)["summary"]
    assert (s["ai"], s["human"]) == (1, 1)  # the base commit, and the merge standing for the whole agent branch
    args = ["-C", root, "trend", "--commits", "--first-parent", "--json"]
    assert main([*args, "--until", "2026-01-06"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["ai"] == 0
    assert main([*args, "--since", "2026-01-07", "--until", "2026-01-07"]) == 0
    assert json.loads(capsys.readouterr().out)["summary"]["ai"] == 1
    assert main(["-C", root, "trend", "--first-parent"]) == 2
