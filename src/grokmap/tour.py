"""`grokmap tour`: a first look at any repository in one command, with no setup.

It reads git history only. Unless the repository already uses grokmap, it writes nothing,
not even the local cache, so trying it on someone else's project leaves no trace.
"""

from __future__ import annotations

import shlex
from pathlib import Path

from grokmap import gitutil, owners
from grokmap.config import Config
from grokmap.ledger import load_ledger
from grokmap.scan import STATE_DIR, scan_repo
from grokmap.score import Result, evaluate

DOCS = "https://github.com/Aadithya-kl/grokmap"


def _pct(n: int, d: int) -> str:
    return f"{100 * n / d:.0f}%" if d else "0%"


def riskiest(res: Result, top: int = 3) -> list[str]:
    """Files with the most unverified AI lines, critical paths first."""
    files = [p for p, s in res.files.items() if s.unread]
    return sorted(files, key=lambda p: (p not in res.critical_files, -res.files[p].unread, p))[:top]


def render(root: Path, cfg: Config, res: Result, head: str | None, shallow: bool, color=lambda t, c: t) -> str:
    bold = lambda t: color(t, "1")  # noqa: E731
    dim = lambda t: color(t, "2")  # noqa: E731
    t = res.total
    out = [f"{bold('Grok-map tour')} · {root.name}" + (f" @ {head[:10]}" if head else ""), ""]
    if head is None:
        return "\n".join(out + ["This repository has no commits yet, so there's no history to read."])
    if shallow:
        out += [
            color("Note: this is a shallow clone, so history stops early and AI authorship is undercounted.", "33"),
            dim("      Run `git fetch --unshallow` for the full picture."),
            "",
        ]

    out.append(bold("1. How much of this code AI wrote"))
    if not t.ai:
        out += [
            f"   None of the {t.lines:,} lines Grok-map tracks carry an AI marker in their commits.",
            "   Grok-map only counts commits with evidence the tools leave behind (for example a",
            "   'Co-Authored-By: Claude' trailer), so code pasted from a chat window looks human.",
            "",
            bold("Next"),
            "   - Have your agent's commits say so: grokmap hook install --trailer",
            "   - Or tell Grok-map about older commits: [grokmap.ai_commits] in .grokmap.toml",
            f"   - How detection works: {DOCS}#how-it-works",
        ]
        return "\n".join(out)
    agents = ", ".join(f"{k} {v:,}" for k, v in t.tools.most_common())
    out.append(f"   {t.ai:,} of {t.lines:,} lines ({_pct(t.ai, t.lines)}), by {agents}")
    out.append("")

    out.append(bold("2. How much of it someone has shown they understand"))
    out.append(f"   {t.understood:,} lines understood ({_pct(t.understood, t.ai)} of the AI code)")
    if t.skimmed or t.fading:
        out.append(f"   {t.skimmed + t.fading:,} only skimmed or fading")
    out.append(f"   {color(f'{t.unread:,} lines nobody has verified', '31' if t.unread else '32')}")
    out.append(f"   Comprehension debt: {bold(f'{t.debt_pct:.1f}%')}")
    out.append("")

    risky = riskiest(res)
    if not risky:
        out += [bold("3. Nothing left to check"), "   Every AI-written line here has been understood by someone. Nice."]
        return "\n".join(out)
    owner_rules = owners.rules(root, cfg)
    out.append(bold("3. Where to start"))
    width = max(len(p) for p in risky)
    for p in risky:
        s = res.files[p]
        notes = [f"{s.unread:,} unverified"]
        if p in res.critical_files:
            notes.append("critical path")
        who = owners.owners_for(p, owner_rules)
        if who:
            notes.append("owner " + ", ".join(who[:2]))
        out.append(f"   {p:<{width}}  {dim(' · '.join(notes))}")
    out.append("")

    first = risky[0]
    out += [
        bold("4. Try it now (about 2 minutes)"),
        "   Ask your coding agent (Claude Code, Copilot, Cursor...):",
        f'     "Run grokmap quiz {shlex.quote(first)} and quiz me on it"',
        "   or print the quiz brief and paste it into any AI chat:",
        f"     grokmap quiz {shlex.quote(first)}",
        "",
        bold("Keep going"),
        "   grokmap init             share results with your team (adds .grokmap.toml and the ledger)",
        "   grokmap init --ci        also add a GitHub workflow that comments on pull requests",
        "   grokmap report --open    a heatmap of the whole repository",
        f"   Agent skill, MCP server and VS Code extension: {DOCS}#install",
    ]
    return "\n".join(out)


def to_json(root: Path, cfg: Config, res: Result, head: str | None, shallow: bool) -> dict:
    """The same facts as `render`, with the shape `grokmap status --json` uses for totals."""
    owner_rules = owners.rules(root, cfg)
    return {
        "repo": root.name,
        "head": head,
        "shallow": shallow,
        "total": res.total.to_dict(),
        "start_with": [
            {
                "path": p,
                "unread": res.files[p].unread,
                "critical": p in res.critical_files,
                "owners": owners.owners_for(p, owner_rules),
            }
            for p in riskiest(res)
        ],
    }


def _load(root: Path, cfg: Config, progress) -> tuple[Result, str | None, bool]:
    uses_grokmap = (root / STATE_DIR).is_dir()
    scan = scan_repo(root, cfg, use_cache=uses_grokmap, progress=progress)
    res = evaluate(scan, load_ledger(root), cfg)
    shallow = gitutil.run_git(["rev-parse", "--is-shallow-repository"], root, check=False).strip() == "true"
    return res, scan.head, shallow


def run(root: Path, cfg: Config, progress=None, color=lambda t, c: t) -> str:
    return render(root, cfg, *_load(root, cfg, progress), color)


def run_json(root: Path, cfg: Config, progress=None) -> dict:
    return to_json(root, cfg, *_load(root, cfg, progress))
