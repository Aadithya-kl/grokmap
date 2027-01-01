import random
from collections import Counter
from datetime import UTC, datetime, timedelta

from grokmap import gitutil
from grokmap.config import Config
from grokmap.ledger import Record, append_records, load_ledger
from grokmap.quiz import mark
from grokmap.scan import is_meaningful, normalize, parse_blame, scan_repo
from grokmap.score import _RANK, FADING, SKIMMED, UNDERSTOOD, UNREAD, Matcher, evaluate, ranges


def test_parse_blame_handles_repeated_commits():
    sha = "1" * 40
    porcelain = (
        f"{sha} 1 1 2\nauthor A\nsummary s\nfilename f.py\n\tdef a():\n"
        f"{sha} 2 2\nauthor A\nsummary s\nfilename f.py\n\t    return 1\n"
    )
    assert parse_blame(porcelain) == [(1, sha, "def a():"), (2, sha, "    return 1")]


def test_compact_blame_preserves_interleaved_commits(repo):
    repo.write("f.py", "first\nold\n\tindented\nlast\n")
    a = repo.commit("original")
    repo.write("f.py", "first\nnew\n\tindented\nlast\n")
    b = repo.commit("change the middle")
    output = gitutil.blame_porcelain(repo.root, "f.py")
    assert output.count("\nauthor ") == 2
    assert parse_blame(output) == [(1, a, "first"), (2, b, "new"), (3, a, "\tindented"), (4, a, "last")]


def test_meaningful_lines():
    assert not is_meaningful(normalize("   "))
    assert not is_meaningful(normalize("});"))
    assert is_meaningful(normalize("return x"))
    assert normalize("  a   =  1 ") == "a = 1"


def test_ranges_bridge_small_gaps():
    assert ranges([1, 2, 3, 5, 6, 20]) == [(1, 6), (20, 20)]


def test_scan_attributes_lines_and_skips_noise(mixed_repo):
    scan = scan_repo(mixed_repo.root, Config())
    assert set(scan.files) == {"src/human.py", "src/ai.py", "src/bot.py"}
    res = evaluate(scan, [], Config())
    assert res.files["src/human.py"].human == 4 and res.files["src/human.py"].ai == 0
    assert res.files["src/ai.py"].tools == {"claude": 7}
    assert res.files["src/bot.py"].tools == {"copilot": 5}
    assert res.total.unread == 12 and res.total.debt_pct == 100 * 12 / 16
    assert res.by_dir["src"].lines == 16


def test_cache_round_trip(mixed_repo):
    first = scan_repo(mixed_repo.root, Config())
    assert (mixed_repo.root / ".git" / "grokmap" / "cache.json").exists()
    second = scan_repo(mixed_repo.root, Config())
    assert {p: [(ln.lineno, ln.sha, ln.h) for ln in f.lines] for p, f in first.files.items()} == {
        p: [(ln.lineno, ln.sha, ln.h) for ln in f.lines] for p, f in second.files.items()
    }


def test_quiz_marks_understanding_and_edits_reset_it(mixed_repo):
    root, cfg = mixed_repo.root, Config()
    mark(root, cfg, ["src/ai.py"], 0.9, "quiz", "dev@example.com", None)
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    ai = res.files["src/ai.py"]
    assert ai.understood == 7 and ai.unread == 0 and ai.debt == 0
    assert ai.people == {"dev@example.com": 7}

    # the agent rewrites one line: that line is new code nobody has understood
    p = root / "src/ai.py"
    p.write_text(p.read_text().replace('raise ValueError("negative radius")', 'raise ValueError(f"bad radius {r}")'))
    mixed_repo.commit("Better error" + "\n\nCo-Authored-By: Claude <noreply@anthropic.com>")
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    # the edited line and its two neighbours (whose context changed) need checking again
    assert res.files["src/ai.py"].understood == 4 and res.files["src/ai.py"].unread == 3


def test_review_low_scores_and_decay(mixed_repo):
    root, cfg = mixed_repo.root, Config()
    mark(root, cfg, ["src/bot.py"], 1.0, "review", "a@x.io", None)
    mark(root, cfg, ["src/ai.py"], 0.4, "quiz", "b@x.io", None)
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    assert res.files["src/bot.py"].skimmed == 5 and res.files["src/bot.py"].debt == 2.5
    assert res.files["src/ai.py"].skimmed == 7 and not res.files["src/ai.py"].people

    old = datetime.now(UTC) - timedelta(days=400)
    rec = load_ledger(root)[1]
    append_records(root, [Record(rec.path, "c@x.io", 1.0, "quiz", old, rec.hashes, keys=rec.keys)])
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    assert res.files["src/ai.py"].fading == 7 and res.files["src/ai.py"].people == {"c@x.io": 7}
    cfg.decay_days = 0
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    assert res.files["src/ai.py"].understood == 7


def test_mark_line_ranges_and_percent_scores(mixed_repo):
    root, cfg = mixed_repo.root, Config()
    recs = mark(root, cfg, ["src/ai.py:1-6"], 85, "quiz", "dev@example.com", None)
    assert recs[0].score == 0.85 and recs[0].size == 4
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    assert res.files["src/ai.py"].understood == 4 and res.files["src/ai.py"].unread == 3


def test_directory_mark_and_critical_paths(mixed_repo):
    root = mixed_repo.root
    cfg = Config(critical=["src/ai.py"])
    recs = mark(root, cfg, ["src"], 1, "explain", "dev@example.com", None)
    assert {r.path for r in recs} == {"src/human.py", "src/ai.py", "src/bot.py"}
    res = evaluate(scan_repo(root, cfg), load_ledger(root), cfg)
    assert res.total.debt == 0 and res.critical_files == ["src/ai.py"] and res.critical.lines == 7


def test_ledger_tolerates_garbage(mixed_repo):
    root = mixed_repo.root
    (root / ".grokmap").mkdir(exist_ok=True)
    (root / ".grokmap" / "ledger.jsonl").write_text(
        '# comment\nnot json\n{"path": "a.py", "score": 1, "lines": "abcdef12"}\n<<<<<<< HEAD\n'
    )
    recs = load_ledger(root)
    assert len(recs) == 1 and recs[0].hashes == frozenset({"abcdef12"})


def test_empty_repo(repo):
    scan = scan_repo(repo.root, Config())
    assert scan.head is None and not scan.files


def test_crlf_and_lf_lines_hash_the_same():
    from grokmap.scan import line_hash

    assert line_hash(normalize("return x\r")) == line_hash(normalize("return x"))


def test_own_config_is_not_counted(repo):
    repo.write(".grokmap.toml", "[grokmap]\nmax_debt = 10\n")
    repo.write("app.py", "print('hi')\n")
    repo.commit("setup")
    assert set(scan_repo(repo.root, Config()).files) == {"app.py"}


def _record(who: str, at: datetime, keys: tuple[str, ...] = (), hashes: frozenset[str] = frozenset()) -> Record:
    return Record("f.py", who, 0.9, "quiz", at, hashes, keys=keys)


def _naive_matcher(recs: list[tuple[str, Record]], lines: list[tuple[str, str, float | None]]):
    """The straightforward per-line scan over every record, as the reference for Matcher."""
    left = [Counter(rec.keys) for _, rec in recs]
    at = [rec.at.timestamp() for _, rec in recs]
    out = []
    for h, k, line_time in lines:
        state, best, knowers = UNREAD, -1, set()
        for i, (rstate, rec) in enumerate(recs):
            if rec.keys:
                if left[i][k] <= 0:
                    continue
                left[i][k] -= 1
            elif h not in rec.hashes or line_time is None or line_time > at[i]:
                continue
            if rstate in (UNDERSTOOD, FADING):
                knowers.add(rec.who)
            if _RANK[rstate] > best:
                best, state = _RANK[rstate], rstate
        out.append((state, knowers))
    return out


def _fast_matches(recs, lines):
    matcher = Matcher(recs)
    return [matcher.match(*ln) for ln in lines]


def test_matcher_agrees_with_scanning_every_record():
    now = datetime(2026, 6, 1, tzinfo=UTC)
    rnd = random.Random(20261231)
    for _ in range(25):  # a small key space, so records collide and repeated keys must be counted
        keys = [f"{i:08x}" for i in range(6)]
        hashes = [f"{i:08x}" for i in range(4)]
        recs = []
        for i in range(rnd.randrange(1, 9)):
            when = now + timedelta(days=rnd.randrange(-30, 30))
            state = rnd.choice((UNDERSTOOD, FADING, SKIMMED, UNREAD))
            if rnd.random() < 0.7:
                rec = _record(f"p{i}", when, keys=tuple(rnd.choice(keys) for _ in range(rnd.randrange(1, 5))))
            else:
                rec = _record(f"p{i}", when, hashes=frozenset(rnd.sample(hashes, rnd.randrange(1, 4))))
            recs.append((state, rec))
        lines = [
            (rnd.choice(hashes), rnd.choice(keys), rnd.choice([None, (now + timedelta(days=rnd.randrange(-30, 30))).timestamp()]))
            for _ in range(20)
        ]
        assert _fast_matches(recs, lines) == _naive_matcher(recs, lines)


def test_key_record_covers_no_more_lines_than_it_names():
    now = datetime(2026, 6, 1, tzinfo=UTC)
    rec = _record("Robin", now, keys=("aaaaaaaa", "aaaaaaaa", "bbbbbbbb"))
    matcher = Matcher([(UNDERSTOOD, rec)])
    assert matcher.match("h1", "aaaaaaaa", None)[0] == UNDERSTOOD
    assert matcher.match("h2", "aaaaaaaa", None)[0] == UNDERSTOOD
    assert matcher.match("h3", "aaaaaaaa", None)[0] == UNREAD
    assert matcher.match("h4", "bbbbbbbb", None)[0] == UNDERSTOOD


def test_legacy_record_only_covers_lines_committed_by_then():
    now = datetime(2026, 6, 1, tzinfo=UTC)
    rec = _record("Robin", now, hashes=frozenset({"deadbeef"}))
    assert Matcher([(UNDERSTOOD, rec)]).match("deadbeef", "", now.timestamp())[0] == UNDERSTOOD
    assert Matcher([(UNDERSTOOD, rec)]).match("deadbeef", "", now.timestamp() + 1)[0] == UNREAD
    assert Matcher([(UNDERSTOOD, rec)]).match("deadbeef", "", None)[0] == UNREAD
