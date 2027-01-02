"""0.8.0 scan correctness: excludes, config validation, cache vs history, shallow clones, briefs."""

import json
import subprocess

import pytest
from conftest import CLAUDE_TRAILER

from grokmap.cli import main
from grokmap.config import Config, ConfigError, load_config
from grokmap.scan import scan_repo


def test_partial_scan_checks_text_only_for_the_files_it_was_given(repo):
    repo.write("src/ok.py", "def ok():\n    return 1\n")
    repo.commit("human change")
    (repo.root / "src" / "blob.bin").write_bytes(b"\x00\x01\x02binary\n")
    repo.commit("binary")
    whole = scan_repo(repo.root, Config(), use_cache=False)
    assert set(whole.files) == {"src/ok.py"} and whole.skipped == ["src/blob.bin"]
    part = scan_repo(repo.root, Config(), use_cache=False, only={"src/ok.py"})
    assert set(part.files) == {"src/ok.py"}
    binary = scan_repo(repo.root, Config(), use_cache=False, only={"src/blob.bin"})
    assert binary.files == {} and binary.skipped == ["src/blob.bin"]


def test_partial_scan_handles_a_path_that_looks_like_a_glob(repo):
    repo.write("src/[id].py", "def x():\n    return 1\n")
    repo.commit("odd name")
    scan = scan_repo(repo.root, Config(), use_cache=False, only={"src/[id].py"})
    assert set(scan.files) == {"src/[id].py"}


@pytest.mark.parametrize(
    "path",
    ["src/app/build/compiler.py", "lib/vendor/x.py", "pkg/out/emit.go", "src/coverage/report.py", "src/target/aim.py"],
)
def test_nested_folders_named_like_build_output_are_scanned(path):
    assert Config().is_included(path)


@pytest.mark.parametrize(
    "path", ["build/x.py", "web/node_modules/a.js", "a/b/__pycache__/c.py", ".gitattributes", "sub/.gitmodules"]
)
def test_real_build_output_and_dependencies_are_excluded(path):
    assert not Config().is_included(path)


def test_status_reports_excluded_and_minified_files(mixed_repo, capsys):
    mixed_repo.write("dist/bundle.js", "x=1\n")
    mixed_repo.write("src/app.min2.js", ("a" * 900 + "\n") * 3)
    mixed_repo.commit("more")
    assert main(["-C", str(mixed_repo.root), "status", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["excluded_files"] >= 2  # package-lock.json, dist/bundle.js
    assert out["skipped_files"] >= 2 and "src/app.min2.js" not in out["files"]
    assert main(["-C", str(mixed_repo.root), "status"]) == 0
    assert "Not scanned" in capsys.readouterr().out


@pytest.mark.parametrize(
    "toml,err",
    [
        ("pass_score = 70", None),
        ("pass_score = 1.5", "pass_score"),
        ("decay_days = -3", "decay_days"),
        ("decay_days = 0", None),
        ("max_debt = 140", "max_debt"),
        ("exclude = 'docs'", "list of strings"),
        ("ignore_commits = ['not-a-sha']", "ignore_commits"),
        ("[grokmap.ai_patterns]\nbad = '(unclosed'", "regular expression"),
    ],
)
def test_config_values_are_validated_when_read(repo, toml, err):
    (repo.root / ".grokmap.toml").write_text(f"[grokmap]\n{toml}\n")
    if err is None:
        load_config(repo.root)
    else:
        with pytest.raises(ConfigError, match=err):
            load_config(repo.root)


def test_unknown_config_key_emits_warning(repo):
    (repo.root / ".grokmap.toml").write_text("[grokmap]\nmax_deebt = 30\n")
    with pytest.warns(UserWarning, match="unknown configuration key 'max_deebt'"):
        cfg = load_config(repo.root)
    assert cfg.max_debt == 40.0


def test_bad_config_is_a_clear_cli_error(mixed_repo, capsys):
    (mixed_repo.root / ".grokmap.toml").write_text("[grokmap]\ndecay_days = -3\n")
    assert main(["-C", str(mixed_repo.root), "status"]) == 2
    assert "bad configuration: decay_days" in capsys.readouterr().err


def test_config_set_allows_decay_days_zero(mixed_repo):
    assert main(["-C", str(mixed_repo.root), "config", "set", "decay_days", "0"]) == 0
    assert load_config(mixed_repo.root).decay_days == 0


# --- 3.1 the cache follows history ------------------------------------------------------------


def _ai(root):
    from grokmap.ledger import load_ledger
    from grokmap.scan import scan_repo
    from grokmap.score import evaluate

    cfg = load_config(root)
    return evaluate(scan_repo(root, cfg), load_ledger(root), cfg).total.ai


def test_amending_a_commit_is_seen_through_the_cache(repo):
    repo.write("a.py", "def f():\n    return 1\n")
    repo.commit("human")
    assert _ai(repo.root) == 0  # cached now
    repo.git("commit", "-q", "--amend", "-m", "actually AI" + CLAUDE_TRAILER)
    assert _ai(repo.root) == 2


def test_a_squash_merge_and_gc_is_seen_through_the_cache(repo):
    repo.write("base.py", "x = 1\n")
    repo.commit("base")
    repo.git("checkout", "-q", "-b", "agent")
    repo.write("a.py", "def f():\n    return 1\n")
    repo.commit("agent work" + CLAUDE_TRAILER)
    assert _ai(repo.root) == 2
    repo.git("checkout", "-q", "main")
    repo.git("merge", "-q", "--squash", "agent")
    repo.commit("squashed by a person")
    repo.git("branch", "-q", "-D", "agent")
    repo.git("reflog", "expire", "--expire=now", "--all")
    repo.git("gc", "-q", "--prune=now")
    assert _ai(repo.root) == 0  # the cached blame named a commit that no longer exists


def test_unshallowing_rescans(mixed_repo, tmp_path):
    src = mixed_repo.root
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{src}", str(clone)], check=True)
    shallow = _ai(clone)
    subprocess.run(["git", "-C", str(clone), "fetch", "-q", "--unshallow"], check=True)
    assert _ai(clone) == _ai(src) != shallow


def test_no_cache_ignores_but_rewrites_the_cache(repo):
    from grokmap.config import Config
    from grokmap.scan import _cache_path, scan_repo

    repo.write("a.py", "def f():\n    return 1\n")
    repo.commit("ai" + CLAUDE_TRAILER)
    scan_repo(repo.root, Config())
    p = _cache_path(repo.root)
    p.write_text('{"version": 5, "header": {}, "shas": [], "blame": {}, "commits": {}}')
    scan_repo(repo.root, Config(), use_cache=False)
    assert json.loads(p.read_text())["blame"]  # rewritten with the fresh result


def test_an_unchanged_repository_does_not_rewrite_the_cache(mixed_repo):
    from grokmap.config import Config
    from grokmap.scan import _cache_path, scan_repo

    scan_repo(mixed_repo.root, Config())
    p = _cache_path(mixed_repo.root)
    before = p.stat().st_mtime_ns
    p.write_text(p.read_text())  # same content, new mtime
    stamp = p.stat().st_mtime_ns
    scan_repo(mixed_repo.root, Config())
    assert p.stat().st_mtime_ns == stamp and stamp >= before


def test_the_cache_stores_each_sha_once(mixed_repo):
    from grokmap.config import Config
    from grokmap.scan import _cache_path, scan_repo

    scan_repo(mixed_repo.root, Config())
    data = json.loads(_cache_path(mixed_repo.root).read_text())
    assert len(data["shas"]) == len(set(data["shas"])) and all(
        isinstance(ln[1], int) for e in data["blame"].values() for ln in e["lines"]
    )


def test_commit_infos_skips_commits_that_no_longer_exist(mixed_repo):
    from grokmap import gitutil

    head = gitutil.head_sha(mixed_repo.root)
    infos = gitutil.commit_infos(mixed_repo.root, [head, "f" * 40])
    assert list(infos) == [head]


# --- 3.2 shallow clones -------------------------------------------------------------------------


def test_shallow_clones_warn_and_gates_refuse(mixed_repo, tmp_path, capsys):
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{mixed_repo.root}", str(clone)], check=True)
    assert main(["-C", str(clone), "status", "--json"]) == 0
    captured = capsys.readouterr()
    assert json.loads(captured.out)["shallow"] is True and "shallow clone" in captured.err
    diff = ["diff", "--base", "HEAD"]
    for cmd in (["check"], ["badge"], [*diff, "--max-unread", "0"], [*diff, "--max-new-debt", "0"]):
        assert main(["-C", str(clone), *cmd]) == 2
        assert "--allow-shallow" in capsys.readouterr().err
    assert main(["-C", str(clone), "check", "--allow-shallow", "--max-debt", "100"]) == 0
    capsys.readouterr()


def test_lines_beyond_a_shallow_boundary_are_unknown_not_the_boundary_commits(repo, tmp_path):
    repo.write("a.py", "def f():\n    return 1\n")
    repo.commit("human work")
    repo.write("b.py", "x = 2\n")
    repo.commit("tiny AI change" + CLAUDE_TRAILER)
    clone = tmp_path / "clone"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{repo.root}", str(clone)], check=True)
    # the boundary commit is the AI one; a.py's lines are older and must not be pinned on it
    assert _ai(clone) == 0


# --- 3.6 formatting commits ---------------------------------------------------------------------


def test_ignore_revs_keep_attribution_through_a_formatting_commit(repo):
    repo.write("a.py", "def f(x):\n    return 'a'\n")
    repo.commit("ai" + CLAUDE_TRAILER)
    repo.write("a.py", 'def f(x):\n    return "a"\n')  # a formatter's quote change
    fmt = repo.commit("ruff format")
    assert _ai(repo.root) == 1  # the reformatted line moved to the human formatting commit
    (repo.root / ".git-blame-ignore-revs").write_text(f"# formatting\n{fmt}\n")
    assert _ai(repo.root) == 2
    (repo.root / ".git-blame-ignore-revs").unlink()
    (repo.root / ".grokmap.toml").write_text(f'[grokmap]\nignore_commits = ["{fmt[:12]}"]\n')
    assert _ai(repo.root) == 2


# --- 3.8 interrupted scans keep their work ------------------------------------------------------


def test_an_interrupted_cold_scan_keeps_what_it_blamed(mixed_repo, monkeypatch):
    from grokmap import gitutil, scan

    calls = {"n": 0}
    real = gitutil.blame_porcelain

    def flaky(*a, **k):
        calls["n"] += 1
        if calls["n"] == 3:
            raise KeyboardInterrupt
        return real(*a, **k)

    monkeypatch.setattr(scan, "SAVE_EVERY_FILES", 1)
    monkeypatch.setattr(scan, "workers", lambda: 1)
    monkeypatch.setattr(gitutil, "blame_porcelain", flaky)
    with pytest.raises(KeyboardInterrupt):
        scan.scan_repo(mixed_repo.root, Config())
    saved = json.loads(scan._cache_path(mixed_repo.root).read_text())["blame"]
    assert len(saved) == 2  # the files blamed before the interruption


def test_workers_follow_grokmap_jobs(monkeypatch):
    from grokmap.scan import workers

    monkeypatch.setenv("GROKMAP_JOBS", "3")
    assert workers() == 3
    monkeypatch.delenv("GROKMAP_JOBS")
    assert 2 <= workers() <= 16


# --- 3.3 briefs match the text they show --------------------------------------------------------


def test_a_brief_on_a_file_with_uncommitted_edits_shows_the_right_lines(mixed_repo):
    from grokmap import agent_tools
    from grokmap.lines import file_lines

    root = mixed_repo.root
    p = root / "src" / "ai.py"
    original = p.read_text()
    p.write_text('"""A new module docstring."""\n\n# header line\n' + original)  # not committed
    brief = agent_tools.quiz_brief(["src/ai.py"], repo=str(root))
    text = p.read_text().splitlines()
    shown = "\n".join(brief["brief_markdown"].splitlines())
    assert "header line" not in shown  # uncommitted: not AI-written yet, so not quizzed
    assert "import math" in shown
    for spec in brief["record_with"]["paths"]:
        lo = int(spec.split(":")[1].split("-")[0])
        assert text[lo - 1].strip()  # the first line of each range is real code at that number

    agent_tools.record_understanding(None, 1.0, repo=str(root), quiz_id=brief["quiz_id"])
    mixed_repo.commit("docstring")
    states = {e["line"]: e["state"] for e in file_lines(root, load_config(root), "src/ai.py")["lines"]}
    ai = [s for s in states.values() if s not in ("human",)]
    assert ai and set(ai) == {"understood"}


# --- 3.5 trend -----------------------------------------------------------------------------------


def _trend(root, **kw):
    from grokmap import trend

    return trend.collect(root, load_config(root), "week", **kw)


def test_trend_uses_author_dates(repo):
    repo.write("a.py", "x = 1\ny = 2\n")
    env = {"GIT_AUTHOR_DATE": "2026-01-05T12:00:00", "GIT_COMMITTER_DATE": "2026-03-30T12:00:00"}
    repo.git("add", "-A")
    repo.git("commit", "-q", "-m", "rebased later" + CLAUDE_TRAILER, env=env)
    _, buckets = _trend(repo.root)
    assert [str(b.start) for b in buckets] == ["2026-01-05"]


def test_trend_applies_excludes_to_non_ascii_paths_and_follows_renames(repo):
    (repo.root / ".grokmap.toml").write_text('[grokmap]\nexclude = ["données/**"]\n', encoding="utf-8")
    repo.write("données/x.py", "a = 1\nb = 2\n")
    body = "".join(f"value_{i} = {i}\n" for i in range(8))  # big enough that git sees the rename on any platform
    repo.write("src/ok.py", body)
    repo.commit("add" + CLAUDE_TRAILER)
    repo.git("mv", "src/ok.py", "src/renamed.py")
    repo.write("src/renamed.py", body + "extra = 9\n")
    repo.commit("rename and grow" + CLAUDE_TRAILER)
    _, buckets = _trend(repo.root)
    # ok.py's 8 lines, then the one line added after the rename; données/ (2 more lines) is excluded
    assert sum(b.ai for b in buckets) == 9


def test_trend_cache_is_incremental_and_survives_rewrites(repo):
    from grokmap import trend

    repo.write("a.py", "x = 1\n")
    repo.commit("one" + CLAUDE_TRAILER)
    assert sum(b.ai for b in _trend(repo.root)[1]) == 1
    repo.write("b.py", "y = 2\n")
    repo.commit("two" + CLAUDE_TRAILER)
    assert sum(b.ai for b in _trend(repo.root)[1]) == 2
    assert json.loads(trend._cache_file(repo.root).read_text())["head"] == repo.git("rev-parse", "HEAD").strip()
    repo.git("reset", "-q", "--hard", "HEAD~1")
    assert sum(b.ai for b in _trend(repo.root)[1]) == 1  # rewound: the cache is rebuilt


def test_people_can_be_shown_as_pseudonyms(mixed_repo, capsys):
    root = mixed_repo.root
    main(["-C", str(root), "mark", "src/ai.py", "--score", "1", "--who", "priya@example.com"])
    (root / ".grokmap.toml").write_text('[grokmap]\npeople = "pseudonymous"\n')
    capsys.readouterr()
    assert main(["-C", str(root), "status", "--json"]) == 0
    people = json.loads(capsys.readouterr().out)["total"]["people"]
    assert list(people) and all(p.startswith("person-") for p in people) and "priya@example.com" not in str(people)
    assert "priya@example.com" in (root / ".grokmap" / "ledger.jsonl").read_text()  # the ledger is unchanged


def test_a_config_that_is_not_utf8_is_a_clear_error(repo):
    (repo.root / ".grokmap.toml").write_bytes('[grokmap]\nexclude = ["données/**"]\n'.encode("cp1252"))
    with pytest.raises(ConfigError, match="UTF-8"):
        load_config(repo.root)
