import json
import tomllib
from datetime import UTC, datetime, timedelta

from conftest import CLAUDE_TRAILER

from grokmap.cli import main
from grokmap.config import Config, load_config
from grokmap.ledger import ledger_path, load_ledger
from grokmap.progress import progress, week_start
from grokmap.scan import scan_repo


def _ai_file(repo):
    repo.write("src/pay/charge.py", "def charge(c):\n    if c <= 0:\n        raise ValueError(c)\n    return c * 100\n")
    repo.commit("charge" + CLAUDE_TRAILER)
    return repo.root


def test_progress_weeks_streak_and_history(mixed_repo, capsys):
    root = _ai_file(mixed_repo)
    me = "dev@example.com"
    assert main(["-C", str(root), "mark", "src/pay/charge.py", "--score", "0.9", "--who", me]) == 0
    # move that record two weeks back, and add a review by someone else this week
    p = ledger_path(root)
    rec = json.loads(p.read_text().splitlines()[0])
    rec["at"] = (datetime.now(UTC) - timedelta(weeks=2)).isoformat()
    p.write_text(json.dumps(rec) + "\n")
    assert (
        main(["-C", str(root), "mark", "src/pay/charge.py", "--score", "0.5", "--method", "review", "--who", "pal@example.com"])
        == 0
    )
    capsys.readouterr()

    cfg = load_config(root)
    data = progress(scan_repo(root, cfg), load_ledger(root), cfg, me, weeks=4)
    assert [w["start"] for w in data["weeks"]][-1] == week_start(datetime.now(UTC)).date().isoformat()
    pcts = [w["understood_pct"] for w in data["weeks"]]
    assert pcts[0] == 0.0 and pcts[-1] > 0  # understood from two weeks ago onwards
    assert data["weeks"][1]["me"] == 4 and data["weeks"][1]["understood_lines"] == 4
    assert data["this_week"]["lines"] == 4 and data["this_week"]["understood"] == 0  # a review never counts as understood
    assert data["this_week"]["me"]["lines"] == 0
    assert data["streak_weeks"] == 0  # two weeks ago, then a gap

    assert main(["-C", str(root), "progress", "--who", me, "--json", "--weeks", "3"]) == 0
    assert len(json.loads(capsys.readouterr().out)["weeks"]) == 3


def test_config_set_and_show(mixed_repo, capsys):
    root = mixed_repo.root
    assert main(["-C", str(root), "config", "set", "pass_score", "0.8"]) == 0
    assert main(["-C", str(root), "config", "set", "decay_days", "90"]) == 0
    assert tomllib.loads((root / ".grokmap.toml").read_text())["grokmap"]["pass_score"] == 0.8
    for bad in (["pass_score", "1.5"], ["decay_days", "x"], ["ai_patterns", "1"]):
        assert main(["-C", str(root), "config", "set", *bad]) == 2
    capsys.readouterr()
    assert main(["-C", str(root), "config", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    assert data["source"] == ".grokmap.toml" and data["pass_score"] == 0.8 and data["decay_days"] == 90


def test_config_reset(mixed_repo, capsys):
    root = mixed_repo.root
    defaults = Config()

    assert main(["-C", str(root), "config", "set", "pass_score", "0.9"]) == 0
    assert main(["-C", str(root), "config", "set", "decay_days", "30"]) == 0
    assert main(["-C", str(root), "config", "set", "max_debt", "15"]) == 0
    capsys.readouterr()

    # Resetting one key restores its default without clobbering other overrides.
    assert main(["-C", str(root), "config", "reset", "pass_score"]) == 0
    out = capsys.readouterr().out
    assert f"pass_score = {defaults.pass_score}" in out
    cfg = load_config(root)
    assert cfg.pass_score == defaults.pass_score
    assert cfg.decay_days == 30
    assert cfg.max_debt == 15.0

    assert main(["-C", str(root), "config", "reset", "decay_days"]) == 0
    assert main(["-C", str(root), "config", "reset", "max_debt"]) == 0
    capsys.readouterr()
    raw = tomllib.loads((root / ".grokmap.toml").read_text())["grokmap"]
    assert raw["pass_score"] == defaults.pass_score
    assert raw["decay_days"] == defaults.decay_days
    assert raw["max_debt"] == defaults.max_debt

    for bad in ([], ["pass_score", "0.7"], ["ai_patterns"], ["unknown_key"]):
        assert main(["-C", str(root), "config", "reset", *bad]) == 2


def test_critical_paths_status_and_quiz(mixed_repo, capsys):
    root = _ai_file(mixed_repo)
    assert main(["-C", str(root), "quiz", "--critical"]) == 1  # none configured yet
    assert main(["-C", str(root), "critical", "src/pay"]) == 0
    assert load_config(root).critical == ["src/pay/**"]
    capsys.readouterr()
    assert main(["-C", str(root), "status", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["critical_files"] == ["src/pay/charge.py"]
    assert main(["-C", str(root), "quiz", "--critical", "--format", "json"]) == 0
    targets = json.loads(capsys.readouterr().out)["targets"]
    assert [t["path"] for t in targets] == ["src/pay/charge.py"]
    assert main(["-C", str(root), "critical", "--remove", "src/pay"]) == 0
    assert load_config(root).critical == []
