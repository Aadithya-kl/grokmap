"""Build quiz briefs for coding agents and record the results in the ledger."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

from grokmap import gitutil
from grokmap.config import Config, parse_score
from grokmap.detect import check_person
from grokmap.ledger import Record, append_records, load_ledger
from grokmap.scan import FileScan, Line, Scan, keyed_lines, parse_blame
from grokmap.score import FADING, UNDERSTOOD, Matcher, _record_state, ranges

LANG = {
    ".py": "python",
    ".js": "javascript",
    ".jsx": "jsx",
    ".ts": "typescript",
    ".tsx": "tsx",
    ".go": "go",
    ".rs": "rust",
    ".java": "java",
    ".kt": "kotlin",
    ".rb": "ruby",
    ".php": "php",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".cs": "csharp",
    ".swift": "swift",
    ".sh": "bash",
    ".sql": "sql",
    ".html": "html",
    ".css": "css",
    ".scss": "scss",
    ".vue": "vue",
    ".svelte": "svelte",
    ".yml": "yaml",
    ".yaml": "yaml",
    ".toml": "toml",
    ".json": "json",
    ".md": "markdown",
    ".lua": "lua",
    ".dart": "dart",
    ".scala": "scala",
    ".ex": "elixir",
    ".exs": "elixir",
    ".zig": "zig",
}


@dataclass
class Target:
    path: str
    ranges: list[tuple[int, int]]
    tools: list[str]
    lines: dict[int, str]  # lineno -> text (only lines inside ranges)
    keys: dict[int, str] = field(default_factory=dict)  # lineno -> ledger key of each meaningful line shown


def parse_ranges(spec: str) -> list[tuple[int, int]]:
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            a, b = part.split("-", 1)
            lo, hi = int(a), int(b)
        else:
            lo = hi = int(part)
        if lo < 1 or hi < lo:
            raise ValueError(f"bad line range: {part}")
        out.append((lo, hi))
    return out


def format_ranges(rs: list[tuple[int, int]]) -> str:
    return ",".join(f"{a}-{b}" if a != b else str(a) for a, b in rs)


def inside_repo(root: Path, path: str) -> Path | None:
    """The file at a repository-relative path, or None if it is a symlink or resolves outside the repository."""
    full = root / path
    try:
        if full.is_symlink() or not full.resolve().is_relative_to(root.resolve()):
            return None
    except OSError:
        return None
    return full


def read_lines(root: Path, path: str) -> list[str]:
    # never follow a symlink: a branch could add one pointing at ~/.ssh or ~/.aws and the quiz
    # would hand that file's content to the coding agent
    full = inside_repo(root, path)
    if full is None:
        return []
    try:
        return full.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def known_matcher(records: list[Record], who: str, path: str, cfg: Config, former: tuple[str, ...] = ()) -> Matcher:
    """Match this person's records, including expired passes and former file names."""
    now = datetime.now(UTC)
    mine = [(_record_state(r, cfg, now), r) for r in records if r.who == who and (r.path == path or r.path in former)]
    return Matcher([(state, r) for state, r in mine if state in (UNDERSTOOD, FADING)])


def build_targets(
    root: Path,
    cfg: Config,
    who: str,
    scan: Scan | None,
    paths: list[str],
    diff_base: str | None,
    staged: bool,
    diff_mode: bool,
    include_human: bool = False,
    stale_only: bool = False,
) -> list[Target]:
    def needs_quiz(state: str) -> bool:
        return state == FADING if stale_only else state != UNDERSTOOD

    records = load_ledger(root)
    renamed = gitutil.former_paths(root, gitutil.head_sha(root))
    targets: list[Target] = []

    if diff_mode:
        for path in gitutil.diff_files(root, diff_base, staged):
            if not cfg.is_included(path) or (paths and not any(path == p or path.startswith(p.rstrip("/") + "/") for p in paths)):
                continue
            text = read_lines(root, path)
            if not text:
                continue
            added = gitutil.diff_added_lines(root, path, diff_base, staged)
            if added is None:
                added = [(1, len(text))]
            known = known_matcher(records, who, path, cfg, tuple(renamed.get(path, [])))
            spans = [(lo, min(hi, len(text))) for lo, hi in added]
            picked = []
            for n, h, k in keyed_lines(text, path, cfg.skip):
                if any(lo <= n <= hi for lo, hi in spans) and needs_quiz(known.match(h, k, None)[0]):
                    picked.append(n)
            if picked:
                rs = ranges(picked, bridge_gaps=not stale_only)
                targets.append(Target(path, rs, [], _slice(text, rs), _keys(text, rs, path, cfg.skip)))
        return targets

    if scan is None:
        return targets
    wanted = list(scan.files)
    if paths:
        norm_paths = [p.rstrip("/") for p in paths]
        wanted = [f for f in wanted if any(f == p or f.startswith(p + "/") or p in ("", ".") for p in norm_paths)]
    # line numbers must match the text the quiz shows: for a file with uncommitted edits, blame the
    # working tree (as `grokmap lines` does) instead of using the scan of HEAD
    edited = set(gitutil.run_git(["diff", "--no-ext-diff", "--name-only", "-z", "HEAD"], root, check=False).split("\0"))
    for path in sorted(wanted):
        fs = scan.files[path]
        if path in edited:
            fs = FileScan(path, worktree_lines(root, cfg, path))
        known = known_matcher(records, who, path, cfg, tuple(renamed.get(path, [])))
        picked, tools = [], set()
        for ln in fs.lines:
            meta = scan.commits.get(ln.sha)
            tool = meta.tool if meta else None
            if (tool or include_human) and needs_quiz(known.match(ln.h, ln.k, meta.time if meta else None)[0]):
                picked.append(ln.lineno)
                if tool:
                    tools.add(tool)
        if picked:
            text = read_lines(root, path)
            rs = ranges(picked, bridge_gaps=not stale_only)
            targets.append(Target(path, rs, sorted(tools) or ["human"], _slice(text, rs), _keys(text, rs, path, cfg.skip)))
    return targets


def worktree_lines(root: Path, cfg: Config, path: str) -> list[Line]:
    """Meaningful lines of the file as it is on disk, each with the commit that last changed it
    (all zeros for lines not committed yet)."""
    try:
        porcelain = gitutil.run_git([*gitutil.blame_args(gitutil.ignore_revs(root, cfg.ignore_commits)), "--", path], root)
    except gitutil.GitError:
        return []
    rows = parse_blame(porcelain)
    return [Line(rows[n - 1][0], rows[n - 1][1], h, k) for n, h, k in keyed_lines([c for _, _, c in rows], path, cfg.skip)]


def _keys(
    text: list[str],
    rs: list[tuple[int, int]],
    path: str = "",
    skip: list[str] | tuple[str, ...] = (),
) -> dict[int, str]:
    return {n: k for n, _, k in keyed_lines(text, path, skip) if any(lo <= n <= hi for lo, hi in rs)}


def _under(path: str, scopes: list[str]) -> bool:
    return not scopes or any(s in ("", ".") or path == s.rstrip("/") or path.startswith(s.rstrip("/") + "/") for s in scopes)


def check_paths(root: Path, paths: list[str], diff_mode: bool, diff_base: str | None, staged: bool) -> None:
    """A path that matches nothing is a typo, not 'nothing to quiz': raise LookupError naming it."""
    if not paths:
        return
    known = [tf.path for tf in gitutil.tracked_files(root)]
    if diff_mode:
        known += gitutil.diff_files(root, diff_base, staged)
    for p in paths:
        if p not in ("", ".") and not any(_under(k, [p]) for k in known):
            raise LookupError(f"no tracked file matches '{p}'")


def empty_reason(
    root: Path, cfg: Config, who: str, scan: Scan | None, paths: list[str], diff_base: str | None, staged: bool, diff_mode: bool
) -> str:
    """Why a brief came out empty, in words that don't claim understanding that wasn't shown."""
    where = f" in {', '.join(paths)}" if paths and paths not in ([""], ["."]) else ""
    if diff_mode:
        changed = [f for f in gitutil.diff_files(root, diff_base, staged) if cfg.is_included(f) and _under(f, paths)]
        if not changed:
            if staged:
                return f"No staged changes{where}."
            return f"No changes since {diff_base}{where}." if diff_base else f"No uncommitted changes{where}."
        return f"{who} already understands every changed line{where}."
    if scan is not None:
        for path, fs in scan.files.items():
            if _under(path, paths) and any((m := scan.commits.get(ln.sha)) and m.tool for ln in fs.lines):
                return f"{who} already understands every AI-written line{where}."
    return f"No AI-written code in scope{where}."


def _slice(text: list[str], rs: list[tuple[int, int]]) -> dict[int, str]:
    out = {}
    for lo, hi in rs:
        for n in range(lo, min(hi, len(text)) + 1):
            out[n] = text[n - 1]
    return out


def truncate(targets: list[Target], max_lines: int) -> tuple[list[Target], bool]:
    """Keep the brief small enough for one quiz: biggest chunks first, up to max_lines lines."""
    if max_lines <= 0:
        return targets, False
    budget = max_lines
    kept: list[Target] = []
    cut = False
    for t in sorted(targets, key=lambda t: -len(t.lines)):
        if budget <= 0:
            cut = True
            break
        rs_kept, lines_kept = [], {}
        for lo, hi in t.ranges:
            if budget <= 0:
                cut = True
                break
            span = [n for n in range(lo, hi + 1) if n in t.lines]
            if not span:
                continue
            if len(span) > budget:
                span = span[:budget]
                cut = True
            rs_kept.append((span[0], span[-1]))
            for n in span:
                lines_kept[n] = t.lines[n]
            budget -= len(span)
        if rs_kept:
            kept.append(Target(t.path, rs_kept, t.tools, lines_kept, {n: k for n, k in t.keys.items() if n in lines_kept}))
    kept.sort(key=lambda t: t.path)
    return kept, cut


QUIZ_RULES = """\
## How to run this quiz

You are checking that **{who}** understands this code well enough to debug it at 2am without an AI.

1. Read the code below yourself first. Find the parts that matter: the core logic, edge cases, error paths, and anything surprising.
2. Ask **{n_questions} questions, one at a time**, and wait for each answer before asking the next. Do not show the code again in the question and do not hint at the answer.
3. Good questions ask *why* and *what if*, not trivia:
   - "What happens if `X` is empty / null / huge?"
   - "Why is this done before that?"
   - "A user reports <symptom>. Where would you look first?"
   - "What would break if we removed this line?"
   Avoid questions answerable by re-reading a name (for example "what does `get_user` return?").
4. Grade each answer: **1** = correct and explains why, **0.5** = partly right or vague, **0** = wrong or "I don't know". Explain the right answer after each one, briefly.
5. Score = average of the grades. Then record it (this command covers exactly the lines shown below):

```
{mark_cmd}
```

If the person does not want a quiz, offer the lighter options instead: ask them to explain the change back in their own words (`--method explain`, you grade it), or record that they only skimmed it (`--method review`, counts as half-understood).
"""


HARD_RULES = """\
**Harder quiz requested.** Skip warm-up questions. Ask about failure modes, concurrency and ordering, \
security and trust boundaries, and how this code interacts with code outside the brief. Grade strictly: \
**1** only for an answer that would let them fix a real bug here without help.

"""


def render_markdown(
    targets: list[Target],
    who: str,
    truncated: bool,
    n_questions: int = 3,
    empty: str | None = None,
    level: str = "normal",
    stale_only: bool = False,
) -> str:
    total = sum(len(t.lines) for t in targets)
    if not targets:
        reason = empty or f"{who} already understands every AI-written line in scope."
        return f"# grokmap quiz brief\n\nNothing to quiz: {reason}\n"
    if len(targets) == 1:
        mark_cmd = f"grokmap mark {targets[0].path} --lines {format_ranges(targets[0].ranges)} --score <0..1> --method quiz"
    else:
        mark_cmd = (
            "grokmap mark " + " ".join(f"{t.path}:{format_ranges(t.ranges)}" for t in targets) + " --score <0..1> --method quiz"
        )
    n_q = max(n_questions, min(6, 2 + total // 80))
    if level == "hard":
        n_q = max(n_q, 4)
    scope = "where their understanding is fading" if stale_only else "they have not yet shown they understand"
    head = [
        "# grokmap quiz brief",
        "",
        f"Person: **{who}** · {total} lines in {len(targets)} file(s) {scope}.",
    ]
    if truncated:
        head.append("_The brief was cut to keep the quiz short. Run it again afterwards to cover the rest._")
    rules = QUIZ_RULES.format(who=who, n_questions=n_q, mark_cmd=mark_cmd)
    head += ["", (HARD_RULES + rules) if level == "hard" else rules, "## Code to quiz on", ""]
    body = []
    for t in targets:
        lang = LANG.get(Path(t.path).suffix.lower(), "")
        span = format_ranges(t.ranges)
        word = "line" if len(t.ranges) == 1 and t.ranges[0][0] == t.ranges[0][1] else "lines"
        origin = f"written by {', '.join(t.tools)}" if t.tools else "new or changed, not committed yet"
        body.append(f"### `{t.path}` — {word} {span} · {origin}")
        body.append("")
        for lo, hi in t.ranges:
            body.append(f"```{lang}")
            width = len(str(hi))
            for n in range(lo, hi + 1):
                if n in t.lines:
                    body.append(f"{str(n).rjust(width)} | {t.lines[n]}")
            body.append("```")
        body.append("")
    return "\n".join(head + body)


def render_json(targets: list[Target], who: str, truncated: bool, empty: str | None = None) -> str:
    return json.dumps(
        {
            "schema_version": 1,
            "who": who,
            "truncated": truncated,
            **({"nothing_reason": empty} if not targets and empty else {}),
            "targets": [
                {"path": t.path, "ranges": t.ranges, "tools": t.tools, "lines": {str(k): v for k, v in t.lines.items()}}
                for t in targets
            ],
        },
        indent=2,
    )


class BulkMark(ValueError):
    """A mark that would cover a lot at once (more than `limit` files, or the whole repository)."""

    def __init__(self, files: int, whole: bool):
        self.files, self.whole = files, whole
        what = "the whole repository" if whole else f"{files} files"
        super().__init__(f"that would record understanding for {what} at once")


def mark(
    root: Path,
    cfg: Config,
    specs: list[str],
    score: float,
    method: str,
    who: str,
    line_spec: str | None,
    note: str = "",
    extra: tuple[tuple[str, object], ...] = (),
    max_files: int | None = None,
) -> list[Record]:
    """Record understanding for files (optionally only some lines). Directories expand to their files."""
    score = parse_score(score)
    check_person(who, cfg.ai_patterns)

    jobs: list[tuple[str, list[tuple[int, int]] | None]] = []
    for spec in specs:
        path, rs = spec, None
        if ":" in spec and spec.rsplit(":", 1)[1].replace("-", "").replace(",", "").isdigit():
            path, r = spec.rsplit(":", 1)
            rs = parse_ranges(r)
        path = path.replace("\\", "/").rstrip("/")
        if path.startswith("./"):
            path = path[2:]
        full = root / path
        if inside_repo(root, path) is None:
            raise FileNotFoundError(f"not a file inside the repository: {path}")
        if full.is_dir():
            for f in sorted(full.rglob("*")):
                rel = f.relative_to(root).as_posix()
                if f.is_file() and cfg.is_included(rel) and "/.git/" not in f"/{rel}/":
                    jobs.append((rel, None))
        elif full.is_file():
            jobs.append((path, rs))
        else:
            raise FileNotFoundError(f"no such file or directory: {path}")
    whole = any(spec.split(":")[0].strip().rstrip("/") in ("", ".") for spec in specs)
    if max_files is not None and (whole or len(jobs) > max_files):
        raise BulkMark(len(jobs), whole)
    if line_spec:
        if len(jobs) != 1:
            raise ValueError("--lines only works with a single file (use path:10-40 for several)")
        jobs[0] = (jobs[0][0], parse_ranges(line_spec))

    now = datetime.now(UTC)
    records = []
    for path, rs in jobs:
        text = read_lines(root, path)
        keys = tuple(k for n, _, k in keyed_lines(text, path, cfg.skip) if not rs or any(lo <= n <= hi for lo, hi in rs))
        if keys:
            records.append(Record(path, who, score, method, now, frozenset(), note, keys, extra))
    if records:
        append_records(root, records)
    return records
