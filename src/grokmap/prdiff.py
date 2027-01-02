"""Summarize the AI-written code a branch or pull request adds, and how much of it is understood."""

from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from grokmap import gitutil, owners
from grokmap.config import Config
from grokmap.ledger import load_ledger
from grokmap.scan import scan_repo
from grokmap.score import DEBT_WEIGHT, HUMAN, UNDERSTOOD, UNREAD, evaluate

MARKER = "<!-- grokmap:pr-summary -->"


@dataclass
class FileDelta:
    path: str
    ai: int = 0
    human: int = 0
    understood: int = 0
    unread: int = 0
    partial: int = 0  # skimmed or fading
    debt: float = 0.0
    critical: bool = False  # on a critical path from .grokmap.toml
    owners: list[str] = field(default_factory=list)
    tools: Counter = field(default_factory=Counter)


@dataclass
class PrDelta:
    base: str
    merge_base: str
    commits: int
    files: list[FileDelta]

    @property
    def ai(self) -> int:
        return sum(f.ai for f in self.files)

    @property
    def human(self) -> int:
        return sum(f.human for f in self.files)

    @property
    def understood(self) -> int:
        return sum(f.understood for f in self.files)

    @property
    def unread(self) -> int:
        return sum(f.unread for f in self.files)

    @property
    def critical_unread(self) -> int:
        """Unverified AI lines the change adds on critical paths."""
        return sum(f.unread for f in self.files if f.critical)

    @property
    def debt_pct(self) -> float:
        """Comprehension debt of the added lines, weighted like the repository's (Stats.debt_pct)."""
        lines = self.ai + self.human
        return 100.0 * sum(f.debt for f in self.files) / lines if lines else 0.0

    @property
    def tools(self) -> Counter:
        c: Counter = Counter()
        for f in self.files:
            c.update(f.tools)
        return c


def compute(root: Path, cfg: Config, base: str) -> PrDelta:
    merge_base = gitutil.run_git(["merge-base", gitutil.resolve_commit(root, base), "HEAD"], root).strip()
    branch_commits = set(gitutil.run_git(["rev-list", f"{merge_base}..HEAD"], root).split())
    changed = set(
        gitutil.run_git(
            ["diff", "--no-ext-diff", "--no-textconv", "--name-only", "--diff-filter=AMR", "-z", f"{merge_base}..HEAD"], root
        ).split("\0")
    ) - {""}
    changed = {p for p in changed if cfg.is_included(p)}
    scan = scan_repo(root, cfg, only=changed)
    result = evaluate(scan, load_ledger(root), cfg)
    owner_rules = owners.rules(root, cfg)
    files = []
    for path in sorted(changed):
        fd = FileDelta(path, critical=cfg.is_critical(path), owners=owners.owners_for(path, owner_rules))
        for ls in result.line_states.get(path, []):
            if ls.sha not in branch_commits:
                continue  # line predates the branch
            if ls.state == HUMAN:
                fd.human += 1
                continue
            fd.ai += 1
            fd.debt += DEBT_WEIGHT[ls.state]
            fd.tools[ls.tool] += 1
            if ls.state == UNDERSTOOD:
                fd.understood += 1
            elif ls.state == UNREAD:
                fd.unread += 1
            else:
                fd.partial += 1
        if fd.ai or fd.human:
            files.append(fd)
    return PrDelta(base, merge_base, len(branch_commits), files)


def _s(n: int) -> str:
    return "" if n == 1 else "s"


def md_code(text: str) -> str:
    """Text as an inline code span that nothing in it can break out of, safe inside a table cell.

    File and tool names come from the pull request, so a crafted one could otherwise close the
    code span or the table and inject markdown, links or @mentions into the bot's comment.
    """
    text = "".join(c if c.isprintable() else "?" for c in text).replace("|", "\\|")
    longest = max((len(r) for r in re.findall(r"`+", text)), default=0)
    fence = "`" * (longest + 1)
    pad = " " if text.startswith("`") or text.endswith("`") else ""
    return f"{fence}{pad}{text}{pad}{fence}"


def self_reported(root: Path, base: str, cfg: Config) -> dict | None:
    """Ledger records this branch adds, compared with the ledger CI trusts (--ledger-file).

    They are listed separately in the PR comment: anyone can add a line to the ledger, so reviewers
    should see who claimed what in the change itself.
    """
    from grokmap.ledger import LEDGER_OVERRIDE, ledger_path, load_ledger, record_key

    if LEDGER_OVERRIDE is None:
        return None
    trusted = {record_key(r) for r in load_ledger(root, warn=False)}
    added = [r for r in load_ledger(root, warn=False, path=ledger_path(root)) if record_key(r) not in trusted]
    if not added:
        return {"records": [], "committers": []}
    try:
        sha = gitutil.resolve_commit(root, base)
        fmt = "%ae" if cfg.people == "pseudonymous" else "%an <%ae>"
        log = gitutil.run_git(["log", f"--format={fmt}", f"{sha}..HEAD", "--", ".grokmap/ledger.jsonl"], root, check=False)
    except gitutil.GitError:
        log = ""
    return {
        "records": [
            {"who": cfg.person(r.who), "path": r.path, "lines": r.size, "method": r.method, "score": round(r.score, 2)}
            for r in added
        ],
        "committers": sorted({cfg.person(author) for author in log.splitlines() if author}),
    }


def render_self_reported(info: dict | None) -> list[str]:
    if not info or not info["records"]:
        return []
    out = ["", "**Self-reported in this PR**", ""]
    out.append(
        f"This change adds {len(info['records'])} ledger record{_s(len(info['records']))}, committed by "
        f"{', '.join(md_code(c) for c in info['committers']) or 'unknown'}. They are not counted above: they count once merged."
    )
    out += ["", "| Who | File | Lines | How |", "|---|---|---:|---|"]
    for r in info["records"][:20]:
        out.append(f"| {md_code(r['who'])} | {md_code(r['path'])} | {r['lines']:,} | {md_code(r['method'])} {r['score']} |")
    if len(info["records"]) > 20:
        out.append(f"| _…and {len(info['records']) - 20} more_ | | | |")
    return out


def render_markdown(d: PrDelta, top: int = 15) -> str:
    out = [MARKER, "### Grok-map: comprehension check", ""]
    if not d.files:
        out.append("This change adds no code lines that grokmap tracks.")
        return "\n".join(out)
    if not d.ai:
        out.append(f"This change adds **{d.human:,}** line{_s(d.human)}, all written by people. No new comprehension debt.")
        return "\n".join(out)
    pct = 100 * d.understood / d.ai
    tools = ", ".join(f"{md_code(k)} {v:,}" for k, v in d.tools.most_common())
    out.append(
        f"This change adds **{d.ai:,} AI-written line{_s(d.ai)}** ({tools}) and {d.human:,} human-written line{_s(d.human)}. "
        f"**{d.understood:,} of the AI lines ({pct:.0f}%)** have been understood by someone on the team."
    )
    out += ["", "| File | AI lines | Understood | Not verified |", "|---|---:|---:|---:|"]
    ranked = sorted((f for f in d.files if f.ai), key=lambda f: (-f.unread, -f.ai))
    for f in ranked[:top]:
        flag = " 🔥" if f.critical else ""
        out.append(f"| {md_code(f.path)}{flag} | {f.ai:,} | {f.understood:,} | {f.unread:,} |")
    if len(ranked) > top:
        out.append(f"| _…and {len(ranked) - top} more files_ | | | |")
    out += [""]
    ask = []
    for f in sorted(d.files, key=lambda f: -f.unread):
        for o in f.owners if f.unread else []:
            if o not in ask:
                ask.append(o)
    if ask:
        names = ", ".join(md_code(o) for o in ask[:5])
        out.append(f"Owners of the unverified code: {names}. A quick review or quiz from one of them settles it.")
        out.append("")
    if d.critical_unread:
        out.append(f"🔥 **{d.critical_unread:,} of the unverified line{_s(d.critical_unread)} are on critical paths.**")
        out.append("")
    if d.unread:
        out.append(
            f"Before merging, the author can ask their coding agent to run {md_code('grokmap quiz --diff ' + d.base)} "
            "for a 2-minute quiz on the unverified lines."
        )
    else:
        out.append("Every AI-written line in this change has been understood by someone. 🎉")
    out.append("")
    out.append(
        "<sub>Measured by [grokmap](https://github.com/Aadithya-kl/grokmap) from commit trailers and the team's understanding ledger.</sub>"
    )
    return "\n".join(out)


def to_json(d: PrDelta) -> dict:
    return {
        "base": d.base,
        "merge_base": d.merge_base,
        "commits": d.commits,
        "ai": d.ai,
        "human": d.human,
        "understood": d.understood,
        "unread": d.unread,
        "critical_unread": d.critical_unread,
        "debt_pct": round(d.debt_pct, 1),
        "tools": dict(d.tools.most_common()),
        "files": [
            {
                "path": f.path,
                "ai": f.ai,
                "human": f.human,
                "understood": f.understood,
                "unread": f.unread,
                "partial": f.partial,
                "critical": f.critical,
                "owners": f.owners,
            }
            for f in d.files
        ],
    }
