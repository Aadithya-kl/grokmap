"""Configuration: `.grokmap.toml` at the repo root, or `[tool.grokmap]` in pyproject.toml."""

from __future__ import annotations

import difflib
import functools
import re
import tomllib
import warnings
from dataclasses import dataclass, field
from pathlib import Path

from grokmap.fsutil import check_target, safe_write

DEFAULT_EXCLUDE = [
    # dependencies and caches, wherever they are
    "**/node_modules/**",
    "**/__pycache__/**",
    "**/.venv/**",
    "**/venv/**",
    "**/.next/**",
    # build output and vendored code at the top of the repository (src/app/build/ is source)
    "vendor/**",
    "third_party/**",
    "dist/**",
    "build/**",
    "out/**",
    "target/**",
    "coverage/**",
    # git's own files
    ".gitmodules",
    ".gitattributes",
    # generated and lock files
    "*.lock",
    "package-lock.json",
    "pnpm-lock.yaml",
    "yarn.lock",
    "poetry.lock",
    "uv.lock",
    "Cargo.lock",
    "go.sum",
    "*.min.js",
    "*.min.css",
    "*.map",
    "*.snap",
    "*.pb.go",
    "*_pb2.py",
    # data, media and binaries
    "*.svg",
    "*.png",
    "*.jpg",
    "*.jpeg",
    "*.gif",
    "*.ico",
    "*.webp",
    "*.pdf",
    "*.zip",
    "*.gz",
    "*.woff",
    "*.woff2",
    "*.ttf",
    "*.eot",
    "*.mp4",
    "*.mp3",
    "*.wav",
    "*.csv",
    "*.tsv",
    "*.parquet",
    "*.ipynb",
    # grokmap's own state
    ".grokmap/**",
    ".grokmap.toml",
    "grokmap-report.html",
    "grokmap-badge.svg",
]


VALID_SKIP = ("comments", "imports")


@dataclass
class Config:
    pass_score: float = 0.7
    decay_days: int = 180
    max_debt: float = 40.0
    include: list[str] = field(default_factory=list)
    exclude: list[str] = field(default_factory=list)
    critical: list[str] = field(default_factory=list)
    packages: list[str] = field(default_factory=list)  # globs of the folders that are packages of a monorepo
    ai_patterns: dict[str, str] = field(default_factory=dict)
    ai_commits: dict[str, str] = field(default_factory=dict)
    owners: dict[str, list[str]] = field(default_factory=dict)  # glob -> people who should understand it
    max_file_lines: int = 20000
    ignore_commits: list[str] = field(default_factory=list)  # formatting commits blame should look past
    skip: list[str] = field(default_factory=list)  # optional line filters: "comments", "imports"
    people: str = "names"  # "pseudonymous": show people as stable pseudonyms instead of emails
    people_salt: str = ""

    def person(self, who: str) -> str:
        """How a person is shown in results (the ledger itself always keeps what was recorded)."""
        if self.people != "pseudonymous":
            return who
        import hashlib

        return "person-" + hashlib.sha256(f"{self.people_salt}:{who.strip().lower()}".encode()).hexdigest()[:6]

    def is_included(self, path: str) -> bool:
        return _included(path, tuple(self.include), tuple(self.exclude))

    def is_critical(self, path: str) -> bool:
        return any(match(path, g) for g in self.critical)

    def package_of(self, path: str) -> str | None:
        """The innermost folder above the file that `packages` lists, or None.

        Unlike in the other settings, a glob with no slash is a folder at the top of the repository.
        """
        parts = path.split("/")
        for i in range(len(parts) - 1, 0, -1):
            folder = "/".join(parts[:i])
            if _package_globs(tuple(self.packages)).fullmatch(folder):
                return folder
        return None


def match(path: str, pattern: str) -> bool:
    """Glob match, anchored at the repository root like .gitignore paths with a slash.

    `dir/**` matches everything below the top-level `dir`; `**/dir/**` matches a `dir` at any depth;
    a bare name or glob with no slash (`*.lock`) matches the file name at any depth.
    """
    if pattern.endswith("/**"):
        prefix = pattern[:-3]
        if not any(c in prefix for c in "*?["):
            return path == prefix or path.startswith(prefix + "/")
        rx = _glob(prefix)
        parts = path.split("/")
        return any(rx.fullmatch("/".join(parts[:i])) for i in range(1, len(parts) + 1))
    if "/" not in pattern:
        return _glob(pattern).fullmatch(path.rsplit("/", 1)[-1]) is not None
    return _glob(pattern).fullmatch(path) is not None


_DEFAULT_EXCLUDES = tuple(DEFAULT_EXCLUDE)


@functools.lru_cache(maxsize=8192)
def _included(path: str, include: tuple[str, ...], exclude: tuple[str, ...]) -> bool:
    """is_included, remembered by path and settings.

    The same file is asked about once per commit that touched it (`grokmap trend`) and once per
    scan, and every answer costs a few dozen glob matches. Since a repository has far fewer paths
    than path-commit pairs, caching the answer turns that work into one lookup.
    """
    if include and not any(match(path, g) for g in include):
        return False
    return not any(match(path, g) for g in _DEFAULT_EXCLUDES + exclude)


@functools.lru_cache(maxsize=512)
def _glob(pattern: str) -> re.Pattern[str]:
    """Translate a glob: `**` crosses folders, `*` and `?` stay within one path segment."""
    out, i = [], 0
    while i < len(pattern):
        c = pattern[i]
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
            continue
        if pattern.startswith("**", i):
            out.append(".*")
            i += 2
            continue
        out.append("[^/]*" if c == "*" else "[^/]" if c == "?" else re.escape(c))
        i += 1
    return re.compile("".join(out))


@functools.lru_cache(maxsize=8)
def _package_globs(globs: tuple[str, ...]) -> re.Pattern[str]:
    """One pattern for all of them: a large monorepo asks this for every folder above every file."""
    return re.compile("|".join(f"(?:{_glob(g.removeprefix('./').strip('/')).pattern})" for g in globs) or r"(?!)")


CONFIG_OVERRIDE: Path | None = None  # --config-file: read settings from here instead of the repository


def load_config(root: Path) -> Config:
    try:
        return _load_config(root)
    except UnicodeDecodeError as exc:
        raise ConfigError(f"the settings file isn't UTF-8 text ({exc.reason} at byte {exc.start}); save it as UTF-8") from None


def _load_config(root: Path) -> Config:
    data: dict = {}
    toml_path = root / ".grokmap.toml"
    pyproject = root / "pyproject.toml"
    if CONFIG_OVERRIDE is not None:
        # CI reads the base branch's settings, so a pull request can't loosen its own gate
        if CONFIG_OVERRIDE.is_file():
            raw = tomllib.loads(CONFIG_OVERRIDE.read_text(encoding="utf-8"))
            data = raw.get("grokmap", raw.get("tool", {}).get("grokmap", raw))
    elif toml_path.exists():
        raw = tomllib.loads(toml_path.read_text(encoding="utf-8"))
        data = raw.get("grokmap", raw)
    elif pyproject.exists():
        try:
            data = tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}).get("grokmap", {})
        except tomllib.TOMLDecodeError:
            data = {}
    if not isinstance(data, dict):
        raise ConfigError("[grokmap] must be a table")
    cfg = Config()
    for key in ("pass_score", "decay_days", "max_debt", "max_file_lines"):
        if key in data:
            setattr(cfg, key, check_value(key, data[key]))
    for key in ("include", "exclude", "critical", "packages", "ignore_commits", "skip"):
        if key in data:
            value = data[key]
            if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
                raise ConfigError(f'{key} must be a list of strings, for example {key} = ["docs/**"]')
            setattr(cfg, key, list(value))
    for s in cfg.skip:
        if s not in VALID_SKIP:
            raise ConfigError(f"skip entries must be in {VALID_SKIP}, not {s!r}")
    for g in cfg.packages:
        if re.search(r"(^|/)\*\*(/\*)*/*$", g):
            raise ConfigError(
                f"packages takes one glob for each level, such as 'packages/*': {g!r} makes every folder below a package"
            )
    for c in cfg.ignore_commits:
        if not re.fullmatch(r"[0-9a-fA-F]{7,40}", c):
            raise ConfigError(f"ignore_commits takes commit hashes (7 to 40 hex characters), not {c!r}")
    for key in ("ai_patterns", "ai_commits"):
        if key in data:
            value = data[key]
            if not isinstance(value, dict) or not all(isinstance(v, str) for v in value.values()):
                raise ConfigError(f"[grokmap.{key}] must map names to strings")
            setattr(cfg, key, {str(k): v for k, v in value.items()})
    for tool, pat in cfg.ai_patterns.items():
        try:
            re.compile(pat.removeprefix("author:"))
        except re.error as exc:
            raise ConfigError(f"ai_patterns.{tool} is not a valid regular expression: {exc}") from None
    if "owners" in data:
        value = data["owners"]
        if not isinstance(value, dict):
            raise ConfigError("[grokmap.owners] must map path globs to people")
        cfg.owners = {str(k): [str(x) for x in (v if isinstance(v, list) else [v])] for k, v in value.items()}
    if "people" in data:
        if data["people"] not in ("names", "pseudonymous"):
            raise ConfigError('people must be "names" or "pseudonymous"')
        cfg.people = data["people"]
        if cfg.people == "pseudonymous":
            from grokmap import gitutil

            # per repository, so the same person gets different pseudonyms in different repositories
            cfg.people_salt = gitutil.run_git(["rev-list", "--max-parents=0", "HEAD"], root, check=False).split("\n")[0]
    unknown = set(data) - KNOWN_KEYS
    for key in sorted(unknown):
        matches = difflib.get_close_matches(key, KNOWN_KEYS, n=1, cutoff=0.6)
        suggestion = f" (did you mean '{matches[0]}'?)" if matches else ""
        source = config_source(root) or "configuration"
        warnings.warn(
            f"unknown configuration key '{key}' in {source}{suggestion}",
            UserWarning,
            stacklevel=2,
        )
    return cfg


class ConfigError(ValueError):
    """A setting in .grokmap.toml (or [tool.grokmap]) has the wrong type or an impossible value."""


KNOWN_KEYS = {
    "pass_score", "decay_days", "max_debt", "max_file_lines", "include", "exclude", "critical", "packages",
    "ignore_commits", "skip", "ai_patterns", "ai_commits", "people", "owners",
}  # fmt: skip


def check_value(key: str, raw: object) -> float | int:
    """One scalar setting, validated with the same rules whether it comes from TOML or `config set`."""
    if isinstance(raw, bool):
        raise ConfigError(f"{key} must be a number, not {raw!r}")
    if key == "pass_score":
        try:
            value = parse_score(raw)
        except ValueError as exc:
            raise ConfigError(f"pass_score: {exc}") from None
        if value == 0:
            raise ConfigError("pass_score must be above 0, for example 0.7 or 70")
        return value
    kind = int if key in ("decay_days", "max_file_lines") else float
    try:
        value = kind(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ConfigError(f"{key} must be {'a whole number' if kind is int else 'a number'}, not {raw!r}") from None
    if kind is int and isinstance(raw, float) and not raw.is_integer():
        raise ConfigError(f"{key} must be a whole number, not {raw!r}")
    if key == "decay_days" and not 0 <= value <= 3650:
        raise ConfigError("decay_days must be between 0 (never fades) and 3650")
    if key == "max_debt" and not 0 <= value <= 100:
        raise ConfigError("max_debt must be a percentage between 0 and 100")
    if key == "max_file_lines" and not 1 <= value <= 10_000_000:
        raise ConfigError("max_file_lines must be a positive whole number")
    return value


DEFAULT_TOML = """\
# grokmap configuration — https://github.com/Aadithya-kl/grokmap
[grokmap]
# A quiz score at or above this counts as "understood" (0.0 - 1.0).
pass_score = 0.7
# Understanding older than this many days counts as "fading" (0 = never fades).
decay_days = 180
# `grokmap check` fails when comprehension debt (%) is above this.
max_debt = 40
# Extra globs to skip, on top of the built-in list (lock files, build output, media...).
exclude = []
# Paths where debt matters most; `grokmap check --critical` only looks at these.
critical = []
# The packages of a monorepo, for a row each in `grokmap status` and `grokmap check --per-package`.
# packages = ["packages/*", "apps/*"]

# Extra AI signatures: tool = "regex on the commit message", or "author:regex".
[grokmap.ai_patterns]
# internal-bot = "^co-authored-by:.*internal-bot"

# Who should understand each area (shown by `grokmap who`, the PR comment and the editor).
# The last matching rule wins. Leave empty to use the repository's CODEOWNERS file.
[grokmap.owners]
# "src/payments/**" = ["priya@example.com"]

# Mark specific commits as AI-written (sha prefix = tool), e.g. before trailers were used.
[grokmap.ai_commits]
# "3f2a9c1" = "claude"
"""


SETTABLE = {"pass_score": float, "decay_days": int, "max_debt": float}


def _editable_config(root: Path, what: str) -> Path:
    """The .grokmap.toml to edit, created from the template if missing. Refuses pyproject.toml."""
    path = root / ".grokmap.toml"
    if not path.exists():
        pyproject = root / "pyproject.toml"
        if pyproject.exists() and "grokmap" in tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}):
            raise ValueError(
                f"this repository keeps its Grok-map settings in pyproject.toml; change {what} in [tool.grokmap] there"
            )
        safe_write(path, DEFAULT_TOML, root)
    return path


def _write_key(path: Path, text: str, key: str, rendered: str, multiline_list: bool) -> None:
    check_target(path, path.parent)
    section = re.search(r"(?m)^\[grokmap\]\s*$", text)
    pattern = re.compile(rf"(?ms)^{key}\s*=\s*\[.*?\]" if multiline_list else rf"(?m)^{key}\s*=.*$")
    found = pattern.search(text, section.end() if section else 0)
    if found:
        text = text[: found.start()] + rendered + text[found.end() :]
    elif section:
        text = text[: section.end()] + "\n" + rendered + text[section.end() :]
    else:
        text = text.rstrip("\n") + "\n\n[grokmap]\n" + rendered + "\n"
    tomllib.loads(text)  # never write a file we can't read back
    safe_write(path, text, path.parent)


def edit_list(root: Path, key: str, globs: list[str], remove: bool = False) -> tuple[Path, list[str]]:
    """Add (or remove) globs in a list setting (`exclude` or `critical`) of `.grokmap.toml`.

    Creates the file from the template if needed and keeps the rest of it. Returns the config
    path and the resulting list. Raises ValueError when the settings live in pyproject.toml.
    """
    import json

    if key not in ("exclude", "critical", "include"):
        raise ValueError(f"not a list setting: {key}")
    path = _editable_config(root, key)
    text = path.read_text(encoding="utf-8")
    current = [str(g) for g in tomllib.loads(text).get("grokmap", {}).get(key, [])]
    updated = [g for g in current if g not in globs] if remove else current + [g for g in globs if g not in current]
    _write_key(path, text, key, f"{key} = [" + ", ".join(json.dumps(g) for g in updated) + "]", True)
    return path, updated


def add_excludes(root: Path, globs: list[str], remove: bool = False) -> tuple[Path, list[str]]:
    return edit_list(root, "exclude", globs, remove)


def parse_score(raw: object) -> float:
    """A score from 0 to 1. Whole numbers from 2 to 100 are read as percentages (85 means 0.85).

    Anything else (1.5, negatives, 250, NaN) is an error rather than a silent guess.
    """
    import math

    try:
        value = float(raw)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        raise ValueError(f"score must be a number from 0 to 1 (or a percentage), not {raw!r}") from None
    if not math.isfinite(value):
        raise ValueError(f"score must be a number from 0 to 1, not {raw!r}")
    if 0.0 <= value <= 1.0:
        return value
    if value.is_integer() and 2 <= value <= 100:
        return value / 100.0
    raise ValueError(f"score must be from 0 to 1, or a whole percentage from 2 to 100, not {raw!r}")


def set_value(root: Path, key: str, raw: str) -> tuple[Path, float | int]:
    """Set a scalar setting (pass_score, decay_days, max_debt) in `.grokmap.toml`, validated."""
    if key not in SETTABLE:
        raise ValueError(f"can't set {key}; settable: {', '.join(SETTABLE)}")
    value = check_value(key, raw)
    path = _editable_config(root, key)
    _write_key(path, path.read_text(encoding="utf-8"), key, f"{key} = {value}", False)
    return path, value


def reset_value(root: Path, key: str) -> tuple[Path, float | int]:
    """Restore a scalar setting (pass_score, decay_days, max_debt) in `.grokmap.toml` to its default."""
    if key not in SETTABLE:
        raise ValueError(f"can't reset {key}; resettable: {', '.join(SETTABLE)}")
    value = getattr(Config(), key)
    path = _editable_config(root, key)
    _write_key(path, path.read_text(encoding="utf-8"), key, f"{key} = {value}", False)
    return path, value


def config_source(root: Path) -> str | None:
    if (root / ".grokmap.toml").exists():
        return ".grokmap.toml"
    pyproject = root / "pyproject.toml"
    if pyproject.exists():
        try:
            if "grokmap" in tomllib.loads(pyproject.read_text(encoding="utf-8")).get("tool", {}):
                return "pyproject.toml"
        except tomllib.TOMLDecodeError:
            pass
    return None
