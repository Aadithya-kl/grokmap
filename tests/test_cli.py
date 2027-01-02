import csv
import json
import re
import xml.etree.ElementTree as ET

import pytest
from conftest import CLAUDE_TRAILER

from grokmap.cli import main
from grokmap.prdiff import MARKER


def run(capsys, *args):
    code = main(list(args))
    out = capsys.readouterr()
    return code, out.out, out.err


def test_status_and_json(mixed_repo, capsys):
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "status")
    assert code == 0 and "Comprehension debt" in out and "src/ai.py" in out and "claude 7" in out
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "status", "--json")
    data = json.loads(out)
    assert data["total"]["ai"] == 12 and data["files"]["src/bot.py"]["tools"] == {"copilot": 5}


def test_status_critical_only_uses_critical_totals_in_every_format(mixed_repo, capsys, tmp_path):
    mixed_repo.write(".grokmap.toml", '[grokmap]\ncritical = ["src/bot.py"]\n')
    args = ("-C", str(mixed_repo.root), "status")
    plain = json.loads(run(capsys, *args, "--json")[1])
    assert plain["total"]["ai"] == 12

    args = (*args, "--critical-only")
    code, out, err = run(capsys, *args)
    assert code == 0 and not err
    assert "5 in 1 file" in out and "src/bot.py" in out and "src/ai.py" not in out

    target = tmp_path / "critical.json"
    code, out, err = run(capsys, *args, "--markdown", "--json-out", str(target))
    assert code == 0 and not err
    assert "5 of 5 lines" in out and "src/bot.py" in out and "src/ai.py" not in out
    code, out, err = run(capsys, *args, "--json")
    assert code == 0 and not err
    data = json.loads(out)
    assert data == json.loads(target.read_text(encoding="utf-8"))
    assert data["total"] == data["critical"] == plain["critical"]
    assert list(data["files"]) == data["critical_files"] == ["src/bot.py"]

    code, out, err = run(capsys, *args, "--format", "csv")
    assert code == 0 and not err
    assert [row[0] for row in csv.reader(out.splitlines())] == ["path", "src/bot.py"]


def test_status_critical_only_without_matches_keeps_json_usable(mixed_repo, capsys):
    args = ("-C", str(mixed_repo.root), "status", "--critical-only", "--json")
    for patterns, message in [("[]", "no critical paths configured"), ('["missing/**"]', "no files match")]:
        mixed_repo.write(".grokmap.toml", f"[grokmap]\ncritical = {patterns}\n")
        code, out, err = run(capsys, *args)
        assert code == 0 and message in err
        data = json.loads(out)
        assert data["files"] == {} and data["critical_files"] == []
        assert data["total"]["lines"] == 0 and data["critical"] is None


def test_status_critical_only_author_filters_rows_not_scope(mixed_repo, repo_with_understanders, capsys):
    mixed_repo.write(".grokmap.toml", '[grokmap]\ncritical = ["src/bot.py"]\n')
    args = (*repo_with_understanders, "status", "--critical-only", "--author")
    data = json.loads(run(capsys, *args, "Dana Lee", "--json")[1])
    assert data["files"] == {} and data["critical_files"] == []
    assert data["total"]["ai"] == 5
    data = json.loads(run(capsys, *args, "dev@example.com", "--json")[1])
    assert list(data["files"]) == ["src/bot.py"]
    assert data["total"]["ai"] == 5


def test_status_top_limit_and_unlimited(mixed_repo, capsys):
    root = str(mixed_repo.root)
    code, out_one, _ = run(capsys, "-C", root, "status", "--top", "1")
    assert code == 0
    assert "src/ai.py" in out_one
    assert "src/bot.py" not in out_one

    code, out_all, _ = run(capsys, "-C", root, "status", "--top", "0")
    assert code == 0
    assert "src/ai.py" in out_all
    assert "src/bot.py" in out_all

    code, md_one, _ = run(capsys, "-C", root, "status", "--markdown", "--top", "1")
    assert code == 0 and "src/ai.py" in md_one and "src/bot.py" not in md_one

    code, md_all, _ = run(capsys, "-C", root, "status", "--markdown", "--top", "0")
    assert code == 0 and "src/ai.py" in md_all and "src/bot.py" in md_all

    code, _, err = run(capsys, "-C", root, "status", "--top", "-1")
    assert code == 2 and "--top" in err


def test_status_sort_modes(repo, capsys):
    from conftest import CLAUDE_TRAILER

    # Three files with distinct orderings across debt, lines, ai, and name:
    # - src/a_big.py:  22 lines (20 human + 2 AI), debt 2.0
    # - src/z_ai.py:   10 lines (10 AI, reviewed -> skimmed), debt 5.0
    # - src/m_debt.py:  7 lines (7 AI, unread), debt 7.0
    repo.write("src/a_big.py", "\n".join(f"h{i} = {i}" for i in range(20)) + "\n")
    repo.commit("human baseline")
    repo.write("src/a_big.py", "\n".join(f"h{i} = {i}" for i in range(20)) + "\na1 = 1\na2 = 2\n")
    repo.write("src/z_ai.py", "\n".join(f"z{i} = {i}" for i in range(10)) + "\n")
    repo.write("src/m_debt.py", "\n".join(f"m{i} = {i}" for i in range(7)) + "\n")
    repo.commit("add ai code" + CLAUDE_TRAILER)

    root = str(repo.root)
    assert run(capsys, "-C", root, "mark", "src/z_ai.py", "--score", "0.5", "--method", "review", "--who", "Dev")[0] == 0

    def listed_order(output: str) -> list[str]:
        return re.findall(r"src/(?:a_big|m_debt|z_ai)\.py", output)

    expected = {
        "debt": ["src/m_debt.py", "src/z_ai.py", "src/a_big.py"],
        "lines": ["src/a_big.py", "src/z_ai.py", "src/m_debt.py"],
        "ai": ["src/z_ai.py", "src/m_debt.py", "src/a_big.py"],
        "name": ["src/a_big.py", "src/m_debt.py", "src/z_ai.py"],
    }
    for mode, want in expected.items():
        code, out, err = run(capsys, "-C", root, "status", "--sort", mode)
        assert code == 0 and not err
        assert listed_order(out) == want

        code, md, err = run(capsys, "-C", root, "status", "--sort", mode, "--markdown")
        assert code == 0 and not err
        assert listed_order(md) == want

    # Default matches --sort debt.
    code, default_out, _ = run(capsys, "-C", root, "status")
    assert code == 0 and listed_order(default_out) == expected["debt"]


def test_status_csv(mixed_repo, capsys):
    root = str(mixed_repo.root)
    _, out, _ = run(capsys, "-C", root, "status", "--json")
    files = json.loads(out)["files"]
    code, out, _ = run(capsys, "-C", root, "status", "--format", "csv")
    assert code == 0 and "Comprehension debt" not in out
    rows = list(csv.reader(out.splitlines()))
    assert rows[0] == ["path", "lines", "ai_lines", "unread", "debt_pct"]
    assert len(rows) - 1 == len(files)
    assert [row[0] for row in rows[1:]] == sorted(files)
    for row in rows[1:]:
        assert int(row[1]) >= 0 and int(row[2]) >= 0 and int(row[3]) >= 0
        float(row[4])


def test_status_json_out_matches_json_from_one_run(mixed_repo, capsys, tmp_path):
    root = str(mixed_repo.root)
    _, plain_json, _ = run(capsys, "-C", root, "status", "--json")
    target = tmp_path / "out.json"
    code, out, _ = run(capsys, "-C", root, "status", "--markdown", "--json-out", str(target))
    assert code == 0 and out.startswith("### Grok-map")
    assert json.loads(target.read_text(encoding="utf-8")) == json.loads(plain_json)


@pytest.fixture
def repo_with_understanders(mixed_repo, capsys):
    args = ("-C", str(mixed_repo.root))
    assert run(capsys, *args, "mark", "src/ai.py", "--score", "1", "--who", "Dana Lee")[0] == 0
    assert run(capsys, *args, "mark", "src/bot.py", "--score", "1", "--who", "dev@example.com")[0] == 0
    assert run(capsys, *args, "mark", "src/ai.py", "--score", "1", "--method", "review", "--who", "Reviewer")[0] == 0
    return args


def test_status_author_filters_text_and_json_by_ledger_identity(repo_with_understanders, capsys, tmp_path):
    args = (*repo_with_understanders, "status")
    target = tmp_path / "status.json"
    code, out, err = run(capsys, *args, "--author", "dana lee", "--json-out", str(target))
    assert code == 0 and not err
    assert "src/ai.py" in out and "src/bot.py" not in out and "src/human.py" not in out
    assert set(json.loads(target.read_text(encoding="utf-8"))["files"]) == {"src/ai.py"}

    code, out, err = run(capsys, *args, "--author", "DEV@EXAMPLE.COM", "--json")
    assert code == 0 and not err
    filtered = json.loads(out)
    assert set(filtered["files"]) == {"src/bot.py"}
    assert filtered["files"]["src/bot.py"]["people"] == {"dev@example.com": 5}

    plain = json.loads(run(capsys, *args, "--json")[1])
    assert set(plain["files"]) == {"src/ai.py", "src/bot.py", "src/human.py"}
    assert filtered["total"] == plain["total"]


def test_status_author_filters_markdown_and_csv(repo_with_understanders, capsys):
    args = (*repo_with_understanders, "status", "--author", "Dana Lee")
    code, out, err = run(capsys, *args, "--markdown")
    assert code == 0 and not err
    assert "src/ai.py" in out and "src/bot.py" not in out

    code, out, err = run(capsys, *args, "--format", "csv")
    assert code == 0 and not err
    assert [row[0] for row in csv.reader(out.splitlines())] == ["path", "src/ai.py"]


@pytest.mark.parametrize("author", ["Reviewer", "unknown@example.com"])
def test_status_author_no_match_is_empty(repo_with_understanders, capsys, author):
    args = (*repo_with_understanders, "status", "--author", author)
    code, out, err = run(capsys, *args)
    assert code == 0 and not err
    assert "No files match the author filter." in out
    assert "src/ai.py" not in out and "src/bot.py" not in out

    code, out, err = run(capsys, *args, "--json")
    assert code == 0 and not err
    assert json.loads(out)["files"] == {}


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (["--quiet"], 1),
        (["-q", "--max-debt", "80"], 0),
        (["--quiet", "--json"], 1),
        (["--quiet", "--critical"], 0),
    ],
)
def test_check_quiet(mixed_repo, capsys, args, expected):
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "check", *args)
    assert code == expected
    assert out == ""


def test_check_exit_codes(mixed_repo, capsys):
    root = str(mixed_repo.root)
    assert run(capsys, "-C", root, "check")[0] == 1
    assert run(capsys, "-C", root, "check", "--max-debt", "80")[0] == 0
    code, out, _ = run(capsys, "-C", root, "check", "--critical")
    assert code == 0 and "no critical paths" in out


@pytest.mark.parametrize("command", ["critical", "ignore"])
def test_path_edits_json(mixed_repo, capsys, command):
    args = ("-C", str(mixed_repo.root), command)
    code, out, _ = run(capsys, *args, "src", "README.md", "--json")
    assert code == 0
    assert json.loads(out) == {"schema_version": 1, "paths": ["src/**", "README.md"], "remove": False}

    code, out, _ = run(capsys, *args, "src", "--remove", "--json")
    assert code == 0
    assert json.loads(out) == {"schema_version": 1, "paths": ["README.md"], "remove": True}


def test_quiz_then_mark_round_trip(mixed_repo, capsys):
    root = str(mixed_repo.root)
    code, out, _ = run(capsys, "-C", root, "quiz", "src/ai.py")
    assert code == 0 and "## Code to quiz on" in out and "negative radius" in out
    cmd = re.search(r"grokmap mark (\S+) --lines (\S+)", out)
    assert cmd and cmd.group(1) == "src/ai.py"
    code, out, _ = run(capsys, "-C", root, "mark", "src/ai.py", "--lines", cmd.group(2), "--score", "1")
    assert code == 0 and "understood" in out
    code, out, _ = run(capsys, "-C", root, "quiz", "src/ai.py")
    assert "Nothing to quiz" in out
    code, out, _ = run(capsys, "-C", root, "who", "src")
    assert "dev@example.com: understands 7 of 12" in out


def _record_fading_pass(root, spec):
    from dataclasses import replace
    from datetime import UTC, datetime, timedelta

    from grokmap.config import Config
    from grokmap.ledger import append_records
    from grokmap.quiz import mark

    cfg = Config()
    # A teammate's current pass must not hide my fading lines.
    rec = mark(root, cfg, [spec], 1, "quiz", "other@example.com", None)[0]
    old = datetime.now(UTC) - timedelta(days=cfg.decay_days + 1)
    append_records(root, [replace(rec, who="dev@example.com", at=old)])


def test_quiz_stale_only_filters_before_truncation(mixed_repo, capsys):
    root = mixed_repo.root
    _record_fading_pass(root, "src/ai.py:4-6")
    record = ("-C", str(root), "mark", "src/ai.py", "--score", "1")
    # A fresh pass between two fading lines must not be bridged into the mark command.
    assert run(capsys, *record, "--lines", "5")[0] == 0
    assert run(capsys, *record, "--lines", "7", "--method", "review")[0] == 0

    args = ("-C", str(root), "quiz")
    code, out, _ = run(capsys, *args, "--stale-only", "--format", "json", "--max-lines", "2")
    data = json.loads(out)
    assert code == 0 and not data["truncated"]
    assert [t["path"] for t in data["targets"]] == ["src/ai.py"]
    assert data["targets"][0]["ranges"] == [[4, 4], [6, 6]]
    assert set(data["targets"][0]["lines"]) == {"4", "6"}

    _, brief, _ = run(capsys, *args, "--stale-only")
    assert "grokmap mark src/ai.py --lines 4,6" in brief
    assert "negative radius" in brief and "if r < 0" not in brief and "circumference" not in brief
    _, normal, _ = run(capsys, *args)
    assert "circumference" in normal and "negative radius" in normal

    assert run(capsys, *record, "--lines", "4,6")[0] == 0
    code, out, _ = run(capsys, *args, "--stale-only", "--format", "json")
    data = json.loads(out)
    assert code == 0 and data["targets"] == []
    assert "fading" in data["nothing_reason"]


def test_quiz_stale_only_scopes_diff_to_expired_passes(mixed_repo, capsys):
    root = mixed_repo.root
    _record_fading_pass(root, "src/bot.py:2")
    args = ("-C", str(root), "quiz", "--diff", "HEAD~1", "--stale-only", "--format", "json")
    code, out, _ = run(capsys, *args)
    assert code == 0 and json.loads(out)["targets"][0]["ranges"] == [[2, 2]]
    mixed_repo.write(".grokmap.toml", "[grokmap]\ndecay_days = 0\n")
    assert json.loads(run(capsys, *args)[1])["targets"] == []


def test_quiz_uncommitted_includes_new_files(mixed_repo, capsys):
    (mixed_repo.root / "src" / "new.py").write_text("def fresh():\n    return 42\n")
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "quiz", "--uncommitted")
    assert "src/new.py" in out and "return 42" in out and "not committed yet" in out
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "quiz", "--uncommitted", "--format", "json")
    assert json.loads(out)["targets"][0]["path"] == "src/new.py"


def test_quiz_brief_is_capped(mixed_repo, capsys):
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "quiz", "--max-lines", "3", "--format", "json")
    data = json.loads(out)
    assert data["truncated"] and sum(len(t["lines"]) for t in data["targets"]) == 3


def test_mark_errors(mixed_repo, capsys):
    root = str(mixed_repo.root)
    assert run(capsys, "-C", root, "mark", "nope.py", "--score", "1")[0] == 2
    assert run(capsys, "-C", root, "mark", "src/ai.py", "--score", "-1")[0] == 2
    assert run(capsys, "-C", root, "mark", "src/ai.py", "src/bot.py", "--lines", "1-2", "--score", "1")[0] == 2


def test_report_has_no_per_person_table_unless_asked(mixed_repo, capsys, tmp_path):
    root = str(mixed_repo.root)
    plain, ranked = tmp_path / "a.html", tmp_path / "b.html"
    assert run(capsys, "-C", root, "report", "-o", str(plain))[0] == 0
    assert run(capsys, "-C", root, "report", "-o", str(ranked), "--by-person")[0] == 0
    assert '"by_person":false' in plain.read_text(encoding="utf-8")
    assert '"by_person":true' in ranked.read_text(encoding="utf-8")
    assert 'id="by-person-card" hidden' in plain.read_text(encoding="utf-8")


@pytest.mark.parametrize("critical", [False, True])
def test_report_critical_filter(mixed_repo, capsys, tmp_path, critical):
    root = str(mixed_repo.root)
    if critical:
        assert run(capsys, "-C", root, "critical", "src/ai.py", "src/human.py")[0] == 0
    report = tmp_path / "report.html"
    assert run(capsys, "-C", root, "report", "-o", str(report))[0] == 0
    html = report.read_text(encoding="utf-8")
    assert '<label hidden><input type="checkbox" id="crit-only"> critical paths only</label>' in html
    payload = json.loads(html.split("const DATA = ", 1)[1].split(";\n", 1)[0])
    flagged = {file["p"] for file in payload["files"] if file["c"]}
    assert flagged == ({"src/ai.py", "src/human.py"} if critical else set())


def test_badge_style_and_custom_label(mixed_repo, capsys, tmp_path):
    output = tmp_path / "badge.svg"
    args = ("-C", str(mixed_repo.root), "badge", "-o", str(output))

    assert run(capsys, *args)[0] == 0
    default = output.read_bytes()
    assert run(capsys, *args, "--style", "flat")[0] == 0
    assert output.read_bytes() == default
    assert ET.fromstring(default).find(".//{*}clipPath/{*}rect").get("rx") == "3"

    label = 'ai debt & "review" <team>'
    assert run(capsys, *args, "--style", "flat-square", "--label", label)[0] == 0
    svg = ET.parse(output).getroot()
    assert svg.find(".//{*}clipPath/{*}rect").get("rx") == "0"
    assert svg.get("aria-label").startswith(label + ": ")
    assert label in [text.text for text in svg.iter("{http://www.w3.org/2000/svg}text")]

    assert run(capsys, *args, "--json", "--label", label)[0] == 0
    assert json.loads(output.read_text())["label"] == label


@pytest.mark.parametrize("flag", ["-o", "--out"])
def test_badge_output_flag(mixed_repo, capsys, tmp_path, flag):
    output = tmp_path / "docs" / "badge.svg"

    code, _, _ = run(
        capsys,
        "-C",
        str(mixed_repo.root),
        "badge",
        flag,
        str(output),
    )

    assert code == 0
    assert output.is_file()
    assert "comprehension debt" in output.read_text(encoding="utf-8")


def test_report_and_badge(mixed_repo, capsys, tmp_path):
    root = str(mixed_repo.root)
    (mixed_repo.root / "src" / "evil.py").write_text('X = "</script><script>alert(1)</script>"\n')
    mixed_repo.commit("tricky file" + "\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    report = tmp_path / "r.html"
    assert run(capsys, "-C", root, "report", "-o", str(report), "--name", "<demo>")[0] == 0
    html = report.read_text()
    assert "/*__GROKMAP_DATA__*/" not in html and '"src/ai.py"' in html
    # the file's content can't close the data <script> early: every </script> ends one of our own tags
    assert html.count("</script>") == html.count("<script")
    assert "</script><script>alert(1)" not in html
    assert "&lt;demo&gt;" in html
    badge = tmp_path / "b.svg"
    assert run(capsys, "-C", root, "badge", "-o", str(badge))[0] == 0
    assert "comprehension debt" in badge.read_text() and "%" in badge.read_text()


def test_init(repo, capsys):
    repo.write("a.py", "x = 1\n")
    repo.commit("init")
    assert run(capsys, "-C", str(repo.root), "init")[0] == 0
    assert (repo.root / ".grokmap.toml").exists()
    assert "merge=union" in (repo.root / ".gitattributes").read_text()
    assert run(capsys, "-C", str(repo.root), "init")[0] == 0
    assert (repo.root / ".gitattributes").read_text().count("merge=union") == 1


@pytest.mark.parametrize(
    "shell,marker",
    [("bash", "complete -F"), ("zsh", "compdef"), ("fish", "complete -c grokmap")],
)
def test_completion(shell, marker, capsys):
    code, out, err = run(capsys, "completion", shell)
    assert code == 0 and not err
    assert "status" in out and "quiz" in out and "completion" in out
    assert marker in out


def test_completion_rejects_unknown_shell():
    with pytest.raises(SystemExit) as exc:
        main(["completion", "powershell"])
    assert exc.value.code == 2


def test_not_a_repo(tmp_path, capsys):
    code, _, err = run(capsys, "-C", str(tmp_path), "status")
    assert code == 2 and "not inside a git repository" in err


@pytest.mark.parametrize(
    "debt,ai,color",
    [(0, 0, "#6b7280"), (9.9, 5, "#0a8f1e"), (10, 5, "#7a9a01"), (24.9, 5, "#7a9a01"), (25, 5, "#c77c02"), (50, 5, "#c62828")],
)
def test_badge_colour_thresholds(debt, ai, color):
    from grokmap.badge import badge_color

    assert badge_color(debt, ai) == color


def test_text_outputs(mixed_repo, capsys):
    root = str(mixed_repo.root)
    code, out, _ = run(capsys, "-C", root, "status", "--markdown")
    assert code == 0 and out.startswith("### Grok-map") and "| `src/ai.py` |" in out
    code, out, _ = run(capsys, "-C", root, "lines", "src/ai.py")
    assert code == 0 and "src/ai.py" in out
    run(capsys, "-C", root, "mark", "src/ai.py", "--score", "1", "--who", "p@x.io")
    code, out, _ = run(capsys, "-C", root, "progress")
    assert code == 0 and "understood" in out
    code, out, _ = run(capsys, "-C", root, "config")
    assert code == 0 and "pass_score" in out and "decay_days" in out


def test_progress_formats_match_weekly_data(mixed_repo, capsys):
    args = ("-C", str(mixed_repo.root))
    assert run(capsys, *args, "mark", "src/ai.py", "--score", "1", "--who", "dev@example.com")[0] == 0
    assert run(capsys, *args, "mark", "src/bot.py", "--score", "0.5", "--method", "review", "--who", "pal@example.com")[0] == 0
    args += ("progress", "--who", "dev@example.com", "--weeks", "3")
    code, legacy, _ = run(capsys, *args, "--json")
    assert code == 0
    data = json.loads(legacy)
    assert data["weeks"][-1]["checked"] > data["weeks"][-1]["me"] > 0
    for flags in (("--format", "json"), ("--json", "--format", "json")):
        code, out, err = run(capsys, *args, *flags)
        assert code == 0 and not err and json.loads(out) == data

    code, out, err = run(capsys, *args, "--format", "csv")
    assert code == 0 and not err
    assert len(out.splitlines()) == len(data["weeks"]) + 1 and "\r" not in out
    rows = csv.DictReader(out.splitlines())
    columns = ["start", "checked", "understood_lines", "me", "ai", "understood", "understood_pct"]
    assert rows.fieldnames == columns
    assert list(rows) == [{key: str(week[key]) for key in columns} for week in data["weeks"]]

    code, out, err = run(capsys, *args, "--format", "md")
    assert code == 0 and not err
    lines = out.splitlines()
    assert (
        lines[0]
        == "| Week starting | Team checked this week | Team understood this week | You checked this week | AI lines | Understood at week end | Understood % at week end |"
    )
    expected = [
        "| " + " | ".join(str(week[key]) for key in columns[:-1]) + f" | {week['understood_pct']:.1f}% |"
        for week in data["weeks"]
    ]
    assert lines[2:] == expected
    assert run(capsys, *args) == run(capsys, *args, "--format", "text")


def test_progress_formats_without_records(repo, capsys):
    args = ("-C", str(repo.root), "progress", "--weeks", "2")
    code, out, err = run(capsys, *args, "--format", "csv")
    assert code == 0 and not err
    rows = list(csv.DictReader(out.splitlines()))
    assert len(rows) == 2
    assert all(float(value) == 0 for row in rows for key, value in row.items() if key != "start")
    code, out, err = run(capsys, *args, "--format", "md")
    assert code == 0 and not err and len(out.splitlines()) == 4


@pytest.mark.parametrize("fmt", ["text", "md", "csv"])
def test_progress_conflicting_formats(mixed_repo, capsys, fmt):
    code, out, err = run(capsys, "-C", str(mixed_repo.root), "progress", "--json", "--format", fmt)
    assert code == 2 and not out and "--json" in err and "--format" in err


def test_check_json(mixed_repo, capsys):
    root = str(mixed_repo.root)
    code, out, _ = run(capsys, "-C", root, "check", "--json")
    assert code == 1
    data = json.loads(out)
    assert data["schema_version"] == 1
    assert data["ok"] is False
    assert data["scope"] == "repository"
    assert data["debt_pct"] > data["limit"]
    assert data["worst_files"] and all({"path", "unread", "debt_pct"} <= set(f) for f in data["worst_files"])

    code, out, _ = run(capsys, "-C", root, "check", "--max-debt", "80", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["ok"] is True and data["limit"] == 80 and data["worst_files"] == []

    code, out, _ = run(capsys, "-C", root, "check", "--critical", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["ok"] is True and data["scope"] == "critical paths" and data["skipped"] is True


def test_diff_max_new_debt_gates_the_lines_a_branch_adds(mixed_repo, capsys):
    mixed_repo.git("checkout", "-q", "-b", "feature")
    mixed_repo.write("src/new.py", "def f():\n    return 1\n")
    mixed_repo.commit("ai" + CLAUDE_TRAILER)
    mixed_repo.write("src/more.py", "def g():\n    return 2\n")
    mixed_repo.commit("human")
    diff = ("-C", str(mixed_repo.root), "diff", "--base", "main")

    code, out, _ = run(capsys, *diff, "--max-new-debt", "50")
    assert code == 0 and "PASS" in out and "50.0%" in out
    code, out, _ = run(capsys, *diff, "--max-new-debt", "49.5")
    assert code == 1 and "FAIL" in out and "(limit 49.5%)" in out
    code, out, _ = run(capsys, *diff, "--max-new-debt", "49.5", "--markdown")
    assert code == 1 and out.startswith(MARKER) and "FAIL" not in out

    code, out, _ = run(capsys, *diff, "--max-new-debt", "49.5", "--json")
    data = json.loads(out)
    assert code == 1 and data["ok"] is False and data["limit"] == 49.5 and data["debt_pct"] == 50.0
    code, out, _ = run(capsys, *diff, "--max-new-debt", "50", "--json")
    assert code == 0 and json.loads(out)["ok"] is True
    # ok always agrees with the exit code, also when another limit is the one that fails
    code, out, _ = run(capsys, *diff, "--max-new-debt", "50", "--max-unread", "0", "--json")
    assert code == 1 and json.loads(out)["ok"] is False

    code, out, _ = run(capsys, *diff, "--json")
    data = json.loads(out)
    assert code == 0 and data["debt_pct"] == 50.0 and "ok" not in data and "limit" not in data


def test_diff_max_new_debt_passes_when_the_branch_adds_nothing(mixed_repo, capsys):
    code, out, _ = run(capsys, "-C", str(mixed_repo.root), "diff", "--base", "HEAD", "--max-new-debt", "0", "--json")
    data = json.loads(out)
    assert code == 0 and data["ok"] is True and data["limit"] == 0 and data["debt_pct"] == 0


def test_who_json(mixed_repo, capsys):
    root = str(mixed_repo.root)
    run(capsys, "-C", root, "mark", "src/ai.py", "--score", "1", "--who", "dev@example.com")
    code, out, _ = run(capsys, "-C", root, "who", "src", "--json")
    assert code == 0
    data = json.loads(out)
    assert data["schema_version"] == 1
    assert data["path"] == "src"
    assert data["ai_lines"] == 12
    assert data["lines"] > 0
    assert isinstance(data["debt_pct"], float)
    assert data["people"] == [{"person": "dev@example.com", "lines": 7, "pct": 58.3}]
    assert isinstance(data["owners"], list)


def test_no_color_env_and_flag_omit_ansi(mixed_repo, capsys, monkeypatch):
    import grokmap.cli as cli

    root = str(mixed_repo.root)
    monkeypatch.setattr(cli.sys.stdout, "isatty", lambda: True)
    monkeypatch.delenv("NO_COLOR", raising=False)
    code, out, _ = run(capsys, "-C", root, "status")
    assert code == 0 and "\x1b[" in out
    monkeypatch.setenv("NO_COLOR", "1")
    code, out, _ = run(capsys, "-C", root, "status")
    assert code == 0 and "\x1b[" not in out and "Comprehension debt" in out
    monkeypatch.delenv("NO_COLOR")
    code, out, _ = run(capsys, "--no-color", "-C", root, "status")
    assert code == 0 and "\x1b[" not in out and "Comprehension debt" in out
    code, out, _ = run(capsys, "--no-color", "-C", root, "status", "--json")
    assert code == 0 and json.loads(out)["total"]["ai"] == 12


def test_doctor_command(mixed_repo, capsys):
    root = str(mixed_repo.root)
    code, out, err = run(capsys, "-C", root, "doctor")
    assert code == 0
    assert "grokmap doctor:" in out
    assert "python" in out
    assert "git" in out
    assert "(OK)" in out


def test_doctor_command_json(mixed_repo, capsys):
    root = str(mixed_repo.root)
    code, out, err = run(capsys, "-C", root, "doctor", "--json")
    assert code == 0
    data = json.loads(out)
    assert "python" in data
    assert data["git_available"] is True
    assert data["is_git_repo"] is True
    assert data["healthy"] is True


def test_doctor_not_a_repo(tmp_path, capsys):
    code, out, err = run(capsys, "-C", str(tmp_path), "doctor")
    assert code == 1
    assert "not a git repository" in out


def test_tour_json_lists_totals_and_where_to_start_without_writing(mixed_repo, capsys):
    root = mixed_repo.root

    def worktree():
        return sorted(p.relative_to(root).as_posix() for p in root.rglob("*") if ".git" not in p.relative_to(root).parts)

    before = worktree()
    code, out, _ = run(capsys, "-C", str(root), "tour", "--json")
    data = json.loads(out)
    assert code == 0 and data["schema_version"] == 1 and data["repo"] == root.name and data["head"]
    assert data["shallow"] is False
    status = json.loads(run(capsys, "-C", str(root), "status", "--json", "--no-cache")[1])
    assert data["total"] == status["total"]
    first = data["start_with"][0]
    assert first == {"path": "src/ai.py", "unread": status["files"]["src/ai.py"]["unread"], "critical": False, "owners": []}
    assert worktree() == before


def test_tour_json_on_a_repo_without_ai_code_has_nowhere_to_start(repo, capsys):
    repo.write("a.py", "x = 1\n")
    repo.commit("human")
    code, out, _ = run(capsys, "-C", str(repo.root), "tour", "--json")
    data = json.loads(out)
    assert code == 0 and data["total"]["ai"] == 0 and data["start_with"] == []
