"""Thin wrappers around the git CLI. grokmap shells out to git and has no other dependencies."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


class GitError(RuntimeError):
    pass


# Grok-map only reads repositories, including ones it doesn't trust. These keep git from running
# programs that config can name (an fsmonitor hook, an external diff tool), and from colouring or
# reformatting output that grokmap parses, however git is invoked below.
_NULL = "NUL" if os.name == "nt" else "/dev/null"
SAFE_CONFIG = [
    "-c", "core.fsmonitor=false",
    "-c", "diff.external=",
    "-c", f"core.attributesFile={_NULL}",
    "-c", "color.ui=never",
    "-c", "color.diff=never",
    "-c", "color.grep=never",
    "-c", "color.blame=never",
    "-c", "log.showSignature=false",
    "-c", "diff.noprefix=false",
    "-c", "diff.mnemonicPrefix=false",
    "-c", "core.quotePath=false",
]  # fmt: skip

_filter_cache: dict[str, list[str]] = {}


def _filter_overrides(cwd: Path, env: dict[str, str]) -> list[str]:
    """Blank out every configured clean/smudge filter.

    A repository's .gitattributes can name a filter (`*.py filter=x`); when git reads the working
    tree it runs `filter.x.clean` from any config level. grokmap never needs filters, so it turns
    every one it can see off for its own git calls.
    """
    key = str(cwd)
    if key not in _filter_cache:
        proc = subprocess.run(
            ["git", "-c", "core.fsmonitor=false", "config", "--name-only", "--get-regexp", r"^filter\."],
            cwd=key, capture_output=True, text=True, encoding="utf-8", errors="replace", env=env,
        )  # fmt: skip
        names = set()
        for line in proc.stdout.splitlines():
            name = line.strip()[len("filter.") :]
            if "." in name:
                names.add(name.rsplit(".", 1)[0])
        out: list[str] = []
        for name in sorted(names):
            for opt in ("clean=", "smudge=", "process=", "required=false"):
                out += ["-c", f"filter.{name}.{opt}"]
        _filter_cache[key] = out
    return _filter_cache[key]


def git_timeout() -> float:
    """Seconds one git call may take (GROKMAP_GIT_TIMEOUT, default 120): a hung blame mustn't hang grokmap."""
    try:
        return max(1.0, float(os.environ.get("GROKMAP_GIT_TIMEOUT", "120")))
    except ValueError:
        return 120.0


def run_git(
    args: list[str],
    cwd: Path,
    input_text: str | None = None,
    check: bool = True,
    safe: bool = True,
    timeout: float | None = None,
) -> str:
    env = dict(os.environ)
    env.setdefault("LC_ALL", "C")
    env["GIT_OPTIONAL_LOCKS"] = "0"
    env["GIT_ATTR_NOSYSTEM"] = "1"
    env.pop("GIT_EXTERNAL_DIFF", None)
    prefix = [*SAFE_CONFIG, *_filter_overrides(cwd, env)] if safe else []
    try:
        proc = subprocess.run(
            ["git", *prefix, *args],
            cwd=str(cwd),
            input=input_text,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            timeout=timeout or git_timeout(),
        )
    except subprocess.TimeoutExpired:
        raise GitError(
            f"git {args[0] if args else ''} took longer than {timeout or git_timeout():.0f} s and was stopped"
        ) from None
    if check and proc.returncode != 0:
        raise GitError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout


def resolve_commit(root: Path, rev: str) -> str:
    """The commit a user- or agent-supplied revision names, as a full sha.

    Never pass such a revision to git directly: one that starts with "-" would be read as an
    option (for example `--output=FILE`, which makes `git diff` overwrite FILE).
    """
    rev = (rev or "").strip()
    if not rev or rev.startswith("-") or any(c in rev for c in "\0\n\r"):
        raise GitError(f"not a valid revision: {rev!r}")
    sha = run_git(["rev-parse", "--verify", "--quiet", "--end-of-options", f"{rev}^{{commit}}"], root, check=False).strip()
    if not sha:
        raise GitError(f"unknown revision: {rev}")
    return sha


def repo_root(start: Path) -> Path:
    try:
        out = run_git(["rev-parse", "--show-toplevel"], start).strip()
    except (GitError, FileNotFoundError) as exc:
        raise GitError(f"{start} is not inside a git repository") from exc
    return Path(out)


def head_sha(root: Path) -> str | None:
    out = run_git(["rev-parse", "--verify", "-q", "HEAD"], root, check=False).strip()
    return out or None


def current_user(root: Path) -> str:
    for key in ("user.email", "user.name"):
        out = run_git(["config", key], root, check=False).strip()
        if out:
            return out
    return os.environ.get("USER") or os.environ.get("USERNAME") or "unknown"


@dataclass(frozen=True)
class TrackedFile:
    path: str  # repo-relative, forward slashes
    blob: str  # blob sha at HEAD


def tracked_files(root: Path) -> list[TrackedFile]:
    """Files tracked at HEAD with their blob ids (regular files only, no submodules)."""
    out = run_git(["ls-tree", "-r", "-z", "--full-tree", "HEAD"], root, check=False)
    files: list[TrackedFile] = []
    for entry in out.split("\0"):
        if not entry:
            continue
        meta, _, path = entry.partition("\t")
        parts = meta.split()
        if len(parts) != 3 or parts[1] != "blob" or parts[0] == "120000":
            continue
        files.append(TrackedFile(path=path, blob=parts[2]))
    return files


@dataclass
class CommitInfo:
    sha: str
    author_name: str
    author_email: str
    time: int
    message: str


def existing_commits(root: Path, shas: list[str]) -> list[str]:
    """The shas that name commits this repository still has (gc and shallow clones drop some)."""
    if not shas:
        return []
    out = run_git(["cat-file", "--batch-check=%(objectname) %(objecttype)"], root, input_text="\n".join(shas) + "\n", check=False)
    return [line.split()[0] for line in out.splitlines() if line.endswith(" commit")]


def commit_infos(root: Path, shas: list[str]) -> dict[str, CommitInfo]:
    """Fetch author and full message for many commits in one git call. Unknown shas are left out."""
    result: dict[str, CommitInfo] = {}
    shas = [s for s in shas if len(s) == 40 and all(c in "0123456789abcdef" for c in s)]
    if not shas:
        return result
    fmt = "%H%x00%an%x00%ae%x00%at%x00%B%x1e"
    args = ["log", "--no-walk=unsorted", "--stdin", f"--format={fmt}"]
    try:
        out = run_git(args, root, input_text="\n".join(shas) + "\n")
    except GitError:  # a commit that no longer exists (gc'd, outside a shallow clone): skip those
        shas = existing_commits(root, shas)
        out = run_git(args, root, input_text="\n".join(shas) + "\n") if shas else ""
    for record in out.split("\x1e"):
        record = record.lstrip("\n")
        if not record:
            continue
        parts = record.split("\x00")
        if len(parts) < 5:
            continue
        sha, name, email, ts, message = parts[0], parts[1], parts[2], parts[3], "\x00".join(parts[4:])
        try:
            t = int(ts)
        except ValueError:
            t = 0
        result[sha] = CommitInfo(sha, name, email, t, message)
    return result


def is_shallow(root: Path) -> bool:
    return run_git(["rev-parse", "--is-shallow-repository"], root, check=False).strip() == "true"


def shallow_commits(root: Path) -> set[str]:
    """The commits a shallow clone was cut at (their parents are missing)."""
    out = run_git(["rev-parse", "--git-path", "shallow"], root, check=False).strip()
    p = Path(out) if out else root / ".git" / "shallow"
    p = p if p.is_absolute() else root / p
    try:
        return set(p.read_text(encoding="utf-8").split())
    except OSError:
        return set()


def reachable(root: Path, head: str) -> set[str]:
    """Every commit reachable from head: blame can only name these."""
    return set(run_git(["rev-list", head], root, check=False).split())


_SHA = re.compile(r"[0-9a-f]{7,40}", re.IGNORECASE)


def ignore_revs(root: Path, extra: list[str] | None = None) -> list[str]:
    """Commits blame should look past: .git-blame-ignore-revs plus `ignore_commits` from config.

    Only full hex commit ids this repository has are kept, because git blame stops with an error on
    any it can't find (a shallow clone, a rewritten history).
    """
    wanted = list(extra or [])
    f = root / ".git-blame-ignore-revs"
    try:
        if f.is_file() and not f.is_symlink():
            for line in f.read_text(encoding="utf-8", errors="replace").splitlines():
                word = line.split("#", 1)[0].strip()
                if word and _SHA.fullmatch(word):
                    wanted.append(word)
    except OSError:
        pass
    if not wanted:
        return []
    out = run_git(
        ["cat-file", "--batch-check=%(objectname) %(objecttype)"], root, input_text="\n".join(wanted) + "\n", check=False
    )
    return sorted({line.split()[0] for line in out.splitlines() if line.endswith(" commit")})


def blame_args(ignore: list[str] | None = None) -> list[str]:
    # The parser needs each line and its commit, not a copy of the author metadata per line.
    args = ["blame", "--no-textconv", "--porcelain", "-w"]
    for sha in ignore or []:
        args += ["--ignore-rev", sha]
    return args


def blame_porcelain(root: Path, path: str, rev: str = "HEAD", ignore: list[str] | None = None) -> str:
    return run_git([*blame_args(ignore), rev, "--", path], root)


def diff_files(root: Path, base: str | None, staged: bool) -> list[str]:
    """Paths changed relative to base (or the working tree vs HEAD)."""
    args = ["diff", "--no-ext-diff", "--no-textconv", "--name-only", "--diff-filter=AMR", "-z"]
    if staged:
        args.append("--cached")
    if base:
        args.append(resolve_commit(root, base))
    out = run_git(args, root)
    paths = [p for p in out.split("\0") if p]
    if not staged and not base:
        # include untracked files too: an agent often writes brand-new files
        extra = run_git(["ls-files", "--others", "--exclude-standard", "-z"], root)
        paths += [p for p in extra.split("\0") if p]
    return sorted(set(paths))


def diff_added_lines(root: Path, path: str, base: str | None, staged: bool) -> list[tuple[int, int]] | None:
    """Line ranges (1-based, inclusive) added in the working copy of path. None = whole file is new."""
    args = ["diff", "--no-ext-diff", "--no-textconv", "-U0", "--no-color"]
    if staged:
        args.append("--cached")
    if base:
        args.append(resolve_commit(root, base))
    args += ["--", path]
    out = run_git(args, root, check=False)
    if not out.strip():
        tracked = run_git(["ls-files", "--error-unmatch", "--", path], root, check=False).strip()
        return None if not tracked else []
    ranges: list[tuple[int, int]] = []
    for line in out.splitlines():
        if line.startswith("@@"):
            try:
                plus = line.split("+", 1)[1].split(" ", 1)[0]
            except IndexError:
                continue
            if "," in plus:
                start_s, count_s = plus.split(",", 1)
                start, count = int(start_s), int(count_s)
            else:
                start, count = int(plus), 1
            if count > 0:
                ranges.append((start, start + count - 1))
    return ranges


_renames: dict[tuple[str, str], dict[str, list[str]]] = {}


def former_paths(root: Path, head: str | None) -> dict[str, list[str]]:
    """For each path renamed in the history of HEAD, the names it had before (newest first).

    blame follows renames, so lines in `b.py` can be the ones someone checked as `a.py`. One
    `git log` for the whole history, kept in memory per HEAD.
    """
    if not head:
        return {}
    key = (str(root), head)
    if key not in _renames:
        out = run_git(["log", "-M", "--diff-filter=R", "--name-status", "-z", "--format=", head], root, check=False)
        parts = out.strip("\0\n").split("\0")
        older: dict[str, str] = {}
        i = 0
        while i + 2 < len(parts):
            status, old, new = parts[i].strip(), parts[i + 1], parts[i + 2]
            if status.startswith("R") and new not in older:  # newest rename of a name wins
                older[new] = old
            i += 3
        chains: dict[str, list[str]] = {}
        for new in older:
            seen, cur, chain = {new}, new, []
            while cur in older and older[cur] not in seen:
                cur = older[cur]
                seen.add(cur)
                chain.append(cur)
            chains[new] = chain
        _renames[key] = chains
    return _renames[key]
