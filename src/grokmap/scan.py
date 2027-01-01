"""Walk the repository at HEAD and attribute every meaningful line to the commit that wrote it."""

from __future__ import annotations

import hashlib
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass, field
from pathlib import Path

from grokmap import gitutil
from grokmap.config import Config
from grokmap.detect import Detector
from grokmap.fsutil import UnsafePathError, safe_write

CACHE_VERSION = 6
BOUNDARY = "boundary"  # a line from beyond a shallow clone's history: who wrote it is unknown
STATE_DIR = ".grokmap"
_TRIVIAL = re.compile(r"^[\W_]{0,3}$")
_WS = re.compile(r"\s+")

_HASH_COMMENT_EXTS = {
    ".py",
    ".pyi",
    ".sh",
    ".bash",
    ".zsh",
    ".rb",
    ".pl",
    ".r",
    ".yaml",
    ".yml",
    ".toml",
    ".ini",
    ".cfg",
    ".conf",
}
_SLASH_COMMENT_EXTS = {
    ".ts",
    ".tsx",
    ".js",
    ".jsx",
    ".mjs",
    ".cjs",
    ".go",
    ".rs",
    ".java",
    ".kt",
    ".swift",
    ".c",
    ".h",
    ".cc",
    ".cpp",
    ".hpp",
    ".cs",
    ".scala",
    ".php",
    ".css",
    ".scss",
    ".sass",
    ".less",
}
_DASH_COMMENT_EXTS = {".sql", ".lua", ".hs", ".elm", ".ada"}
_HTML_COMMENT_EXTS = {".html", ".htm", ".xml", ".svg", ".md", ".vue", ".svelte"}
_IMPORT_RE = re.compile(r"^(?:import\s+|from\s+\S+\s+import\s+|use\s+|#include\s*[<\"])|(?:\brequire\s*\()")


def normalize(line: str) -> str:
    return _WS.sub(" ", line.strip())


def is_comment_only(norm: str, path: str) -> bool:
    ext = Path(path).suffix.lower() if path else ""
    if norm.startswith("#") and (not ext or ext in _HASH_COMMENT_EXTS):
        # Keep C preprocessor directives (e.g. `#include`, `#define`) out of comment skipping.
        return ext not in _SLASH_COMMENT_EXTS
    if norm.startswith("//") and (not ext or ext in _SLASH_COMMENT_EXTS):
        return True
    if norm.startswith("--") and (not ext or ext in _DASH_COMMENT_EXTS):
        return True
    if norm.startswith("/*") and norm.endswith("*/") and len(norm) >= 4:
        return not ext or ext in _SLASH_COMMENT_EXTS
    if norm.startswith("<!--") and norm.endswith("-->") and len(norm) >= 7:
        return not ext or ext in _HTML_COMMENT_EXTS
    return False


def is_import_line(norm: str, path: str) -> bool:
    del path  # reserved for future language-specific rules
    return bool(_IMPORT_RE.search(norm))


def is_meaningful(norm: str, path: str = "", skip: list[str] | tuple[str, ...] = ()) -> bool:
    """Skip blank lines and lone punctuation such as `}` or `});` — nothing to understand there."""
    if not norm or _TRIVIAL.match(norm):
        return False
    if skip:
        if "comments" in skip and is_comment_only(norm, path):
            return False
        if "imports" in skip and is_import_line(norm, path):
            return False
    return True


def line_hash(norm: str) -> str:
    # a short fingerprint to match lines across edits, not a security measure
    return hashlib.sha1(norm.encode("utf-8", "replace"), usedforsecurity=False).hexdigest()[:8]


def context_keys(norms: list[str]) -> list[str]:
    """One key per meaningful line: the line together with its meaningful neighbours.

    Two identical lines in different places (`return None`, `if y is None:`) get different keys,
    so understanding recorded for one never covers the other, or a copy an agent adds later.
    Whitespace-only edits keep the keys, as with line_hash.
    """
    out = []
    for i, norm in enumerate(norms):
        prev = norms[i - 1] if i else ""
        nxt = norms[i + 1] if i + 1 < len(norms) else ""
        out.append(line_hash(f"{prev}\n{norm}\n{nxt}"))
    return out


def keyed_lines(
    texts: list[str],
    path: str = "",
    skip: list[str] | tuple[str, ...] = (),
) -> list[tuple[int, str, str]]:
    """(lineno, line_hash, context key) for each meaningful line of a whole file, numbered from 1."""
    rows = [(n, norm) for n, raw in enumerate(texts, start=1) if is_meaningful(norm := normalize(raw), path, skip)]
    keys = context_keys([norm for _, norm in rows])
    return [(n, line_hash(norm), k) for (n, norm), k in zip(rows, keys, strict=True)]


@dataclass
class Line:
    lineno: int
    sha: str
    h: str  # the line's own hash (legacy ledger records match on this)
    k: str  # the line in context (what new ledger records match on)


@dataclass
class FileScan:
    path: str
    lines: list[Line]


@dataclass
class CommitMeta:
    sha: str
    tool: str | None
    author: str
    email: str
    time: int
    summary: str


@dataclass
class Scan:
    root: Path
    head: str | None
    files: dict[str, FileScan] = field(default_factory=dict)
    commits: dict[str, CommitMeta] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    excluded: int = 0  # tracked files left out by include/exclude
    shallow: bool = False  # a shallow clone: older lines can't be attributed


def parse_blame(porcelain: str) -> list[tuple[int, str, str]]:
    """Return (final_lineno, sha, content) for each line of `git blame --porcelain` output."""
    out: list[tuple[int, str, str]] = []
    sha = ""
    lineno = 0
    expect_header = True
    for raw in porcelain.split("\n"):
        if raw.startswith("\t"):
            out.append((lineno, sha, raw[1:]))
            expect_header = True
            continue
        if expect_header and raw:
            parts = raw.split(" ")
            if len(parts) >= 3 and len(parts[0]) >= 40:
                sha = parts[0]
                try:
                    lineno = int(parts[2])
                except ValueError:
                    lineno = 0
                expect_header = False
    return out


STATE_GITIGNORE = "# local files, safe to delete\ncache.json\n*.tmp\n"


def _cache_path(root: Path) -> Path:
    """The blame cache lives inside git's own directory, never in the working tree.

    A repository can't plant files or links there by being cloned, and the cache can never be
    committed, so neither a malicious checkout nor a pull request can feed grokmap a forged cache.
    """
    git_path = gitutil.run_git(["rev-parse", "--git-path", "grokmap/cache.json"], root, check=False).strip()
    if not git_path:
        return root / ".git" / "grokmap" / "cache.json"
    p = Path(git_path)
    return p if p.is_absolute() else root / p


def _empty_cache() -> dict:
    return {"version": CACHE_VERSION, "header": {}, "blame": {}, "commits": {}}


def _load_cache(root: Path) -> dict:
    p = _cache_path(root)
    try:
        if os.path.islink(p) or not p.is_file():
            return _empty_cache()
        data = json.loads(p.read_text(encoding="utf-8"))
        if data.get("version") != CACHE_VERSION:
            return _empty_cache()
        shas = data.get("shas", [])
        # blame lines store an index into the sha table: each sha once, not once per line
        blame = {
            path: {"blob": e["blob"], "lines": [[ln[0], shas[ln[1]], ln[2], ln[3]] for ln in e["lines"]]}
            for path, e in data.get("blame", {}).items()
        }
        return {"version": CACHE_VERSION, "header": data.get("header", {}), "blame": blame, "commits": data.get("commits", {})}
    except (OSError, ValueError, KeyError, IndexError, TypeError):
        return _empty_cache()


def _save_cache(root: Path, data: dict) -> None:
    index: dict[str, int] = {}
    blame = {}
    for path, e in data["blame"].items():
        rows = []
        for lineno, sha, h, k in e["lines"]:
            rows.append([lineno, index.setdefault(sha, len(index)), h, k])
        blame[path] = {"blob": e["blob"], "lines": rows}
    out = {"version": CACHE_VERSION, "header": data["header"], "shas": list(index), "blame": blame, "commits": data["commits"]}
    p = _cache_path(root)
    try:
        safe_write(p, json.dumps(out, separators=(",", ":")), p.parent.parent)
    except (OSError, UnsafePathError):
        pass  # read-only checkout, or something odd in .git: caching is best-effort


def _minified(rows: list[tuple[int, str, str]]) -> bool:
    """Minified or generated one-liners (average line over 500 characters): nothing to quiz on."""
    return bool(rows) and sum(len(c) for _, _, c in rows) / len(rows) > 500


def text_files_at_head(root: Path, paths: set[str] | None = None) -> set[str]:
    """Tracked text files at HEAD, or only the given ones (a partial scan of a few paths)."""
    if paths is not None and not paths:
        return set()
    args = ["grep", "--no-textconv", "-I", "-l", "-z", "-e", "", "HEAD", "--"]
    if paths is not None:
        # `:(literal)` keeps a file name that looks like pathspec magic (":...") a plain path
        specs = [f":(literal){p}" for p in sorted(paths)]
        if sum(len(s) + 1 for s in specs) <= 16000:  # one command line on every supported OS
            args += specs
        # else: too many paths to spell out; grep everything and let scan_repo's `only` filter
        # narrow it down, as before
    out = gitutil.run_git(args, root, check=False)
    files = set()
    for item in out.split("\0"):
        if item.startswith("HEAD:"):
            files.add(item[5:])
    return files


def workers() -> int:
    """Blame processes to run at once: GROKMAP_JOBS, or the CPUs this process may use (2 to 16)."""
    try:
        return max(1, min(64, int(os.environ["GROKMAP_JOBS"])))
    except (KeyError, ValueError):
        pass
    n = getattr(os, "process_cpu_count", lambda: None)()
    if n is None:
        try:
            n = len(os.sched_getaffinity(0))
        except (AttributeError, OSError):
            n = os.cpu_count() or 4
    return max(2, min(16, n))


SAVE_EVERY_FILES = 200
SAVE_EVERY_SECONDS = 10.0


def scan_repo(root: Path, cfg: Config, use_cache: bool = True, progress=None, only: set[str] | None = None) -> Scan:
    """Blame every included text file at HEAD (or just the paths in `only`).

    The blame cache is keyed by file content and checked against history: an entry is reused only
    while every commit it names is still reachable from HEAD, so an amend, a rebase, a squash merge
    or an unshallowed clone re-blames the files they touched. `use_cache=False` ignores the cache
    but still writes a fresh one. Work is saved every 200 files or 10 seconds, and when the scan is
    interrupted, so a big repository gets there across several runs.
    """
    head = gitutil.head_sha(root)
    scan = Scan(root=root, head=head)
    if head is None:
        return scan
    scan.shallow = gitutil.is_shallow(root)
    ignore = gitutil.ignore_revs(root, cfg.ignore_commits)
    cut = gitutil.shallow_commits(root) if scan.shallow else set()
    header = {
        "max_file_lines": cfg.max_file_lines,
        "shallow": scan.shallow,
        "ignore": hashlib.sha1("\n".join(ignore).encode(), usedforsecurity=False).hexdigest()[:12],
        "skip": sorted(cfg.skip),
    }
    cache = _load_cache(root) if use_cache else _empty_cache()
    if cache["header"] != header:
        cache["blame"] = {}  # blame was computed under other settings
    old_blame: dict = cache["blame"]
    commit_cache: dict = cache["commits"]
    dirty = not use_cache or cache["header"] != header
    known: set[str] | None = None  # commits reachable from HEAD, computed only if the cache is used

    def still_valid(entry: dict) -> bool:
        nonlocal known
        if known is None:
            known = gitutil.reachable(root, head)
        return all(ln[1] in known or ln[1] == BOUNDARY for ln in entry["lines"])

    tracked = gitutil.tracked_files(root)
    # A partial scan (a pull request's changed files, or one folder) must not pay for grepping
    # every blob in the repository just to tell text from binary.
    wanted = None if only is None else {tf.path for tf in tracked if tf.path in only}
    text_files = text_files_at_head(root, wanted)
    todo = []
    for tf in tracked:
        if only is not None and tf.path not in only:
            continue
        if not cfg.is_included(tf.path):
            scan.excluded += 1
            continue
        if tf.path not in text_files:
            scan.skipped.append(tf.path)
            continue
        todo.append(tf)

    def work(tf: gitutil.TrackedFile):
        cached = old_blame.get(tf.path)
        if cached and cached.get("blob") == tf.blob and still_valid(cached):
            return tf, cached["lines"], True
        try:
            porcelain = gitutil.blame_porcelain(root, tf.path, ignore=ignore)
        except gitutil.GitError:
            return tf, None, False
        rows = parse_blame(porcelain)
        if len(rows) > cfg.max_file_lines or _minified(rows):
            return tf, None, False
        keyed = keyed_lines([content for _, _, content in rows], tf.path, cfg.skip)
        # in a shallow clone, blame pins everything older on the commits at the cut: unknown, not theirs
        return tf, [[rows[n - 1][0], BOUNDARY if rows[n - 1][1] in cut else rows[n - 1][1], h, k] for n, h, k in keyed], False

    new_blame: dict = {}
    pending = 0
    last_save = time.monotonic()

    def save(final: bool) -> None:
        nonlocal pending, last_save
        if not (use_cache or final) and not dirty:
            return
        if final and only is None:
            blame = new_blame  # files that are gone drop out
        else:
            blame = {**old_blame, **new_blame}  # keep what other runs already knew
        _save_cache(root, {"header": header, "blame": blame, "commits": commit_cache})
        pending, last_save = 0, time.monotonic()

    done = 0
    finished = False
    try:
        with ThreadPoolExecutor(max_workers=workers()) as pool:
            futures = [pool.submit(work, tf) for tf in todo]
            try:
                for fut in as_completed(futures):
                    tf, lines, hit = fut.result()
                    done += 1
                    if progress:
                        progress(done, len(todo))
                    if lines is None:
                        scan.skipped.append(tf.path)
                        if tf.path in old_blame:
                            dirty = True
                        continue
                    new_blame[tf.path] = {"blob": tf.blob, "lines": lines}
                    if not hit:
                        dirty = True
                        pending += 1
                        if pending >= SAVE_EVERY_FILES or time.monotonic() - last_save > SAVE_EVERY_SECONDS:
                            save(False)
            except BaseException:
                for f in futures:
                    f.cancel()
                raise
        finished = True
    finally:
        if not finished and pending:
            save(False)  # interrupted (Ctrl-C, a timeout): keep what was blamed so far

    for path in sorted(new_blame):
        lines = new_blame[path]["lines"]
        if lines:
            scan.files[path] = FileScan(path, [Line(*row) for row in lines])
    if only is None and set(old_blame) - set(new_blame):
        dirty = True

    # commit metadata (cached raw, AI detection re-run every time so config changes apply)
    shas = sorted({ln.sha for f in scan.files.values() for ln in f.lines} - {BOUNDARY})
    missing = [s for s in shas if s not in commit_cache]
    for i in range(0, len(missing), 500):
        infos = gitutil.commit_infos(root, missing[i : i + 500])
        for sha, info in infos.items():
            commit_cache[sha] = [info.author_name, info.author_email, info.time, info.message[:6000]]
            dirty = True
    detector = Detector.build(cfg.ai_patterns, cfg.ai_commits)
    for sha in [*shas, BOUNDARY]:
        raw = commit_cache.get(sha)
        if raw is None:
            # uncommitted, unknown or beyond a shallow boundary: treat as human so we never over-claim
            scan.commits[sha] = CommitMeta(sha, None, "unknown", "", 0, "")
            continue
        info = gitutil.CommitInfo(sha, raw[0], raw[1], raw[2], raw[3])
        summary = raw[3].strip().splitlines()[0] if raw[3].strip() else ""
        scan.commits[sha] = CommitMeta(sha, detector.tool_for(info), raw[0], raw[1], raw[2], summary[:120])

    if dirty:
        if only is None:
            commit_cache = {s: commit_cache[s] for s in shas if s in commit_cache}
        save(True)
    return scan
