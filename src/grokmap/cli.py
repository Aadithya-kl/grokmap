"""grokmap command line."""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import signal
import sys
import tomllib
import webbrowser
from dataclasses import replace
from pathlib import Path

from grokmap import __version__, gitutil, prdiff, trend
from grokmap.badge import render_badge, render_endpoint
from grokmap.config import DEFAULT_TOML, ConfigError, load_config
from grokmap.fsutil import UnsafePathError, safe_append, safe_write
from grokmap.ledger import METHODS, ledger_path, load_ledger, verify_ledger
from grokmap.quiz import BulkMark, build_targets, check_paths, empty_reason, mark, render_json, render_markdown, truncate
from grokmap.report import render_report, write_report
from grokmap.scan import STATE_GITIGNORE, scan_repo
from grokmap.score import evaluate

ROW = "{:<52} {:>7} {:>7} {:>10} {:>7}"
PACKAGE_ROW = "{:<36} {:>7} {:>6} {:>6}  {}"
NO_PACKAGE = "outside every package"


_NO_COLOR = False


def _use_color() -> bool:
    return not _NO_COLOR and not os.environ.get("NO_COLOR") and sys.stdout.isatty()


def _c(text: str, code: str) -> str:
    return f"\033[{code}m{text}\033[0m" if _use_color() else text


def _progress(done: int, total: int) -> None:
    if sys.stderr.isatty() and total > 50:
        sys.stderr.write(f"\rgrokmap: blaming files {done}/{total}")
        if done == total:
            sys.stderr.write("\r" + " " * 40 + "\r")
        sys.stderr.flush()


def _context(args):
    root = gitutil.repo_root(Path(args.repo or ".").resolve())
    cfg = load_config(root)
    return root, cfg


def _user_path(root: Path, args, raw: str) -> str:
    """A path the user typed, as a repository-relative path ("" for the whole repository).

    Without -C, relative paths are relative to the current folder, as in git; with -C they are
    relative to the repository root. Absolute paths must be inside the repository.
    """
    text = raw.replace("\\", "/")
    base = root if args.repo else Path.cwd()
    target = Path(text) if Path(text).is_absolute() or re.match(r"^[A-Za-z]:/", text) else base / text
    full = Path(os.path.realpath(target))  # /tmp vs /private/tmp, symlinked home folders
    try:
        rel = os.path.relpath(full, root.resolve())
    except ValueError:  # another drive on Windows
        rel = ".."
    if rel == ".." or rel.startswith("../") or rel.startswith("..\\"):
        raise ValueError(f"{raw} is outside the repository at {root}")
    rel = rel.replace("\\", "/")
    return "" if rel == "." else rel


def _user_spec(root: Path, args, raw: str) -> str:
    """Like _user_path, keeping a trailing :10-40 line range."""
    if ":" in raw:
        path, r = raw.rsplit(":", 1)
        if r and r.replace("-", "").replace(",", "").isdigit():
            return f"{_user_path(root, args, path) or '.'}:{r}"
    return _user_path(root, args, raw) or "."


SHALLOW_WARNING = (
    "this is a shallow clone, so git can't see who wrote the older lines and the numbers are incomplete. "
    "Run `git fetch --unshallow` (in CI: fetch-depth: 0)."
)
_warned_shallow = False


def _warn_shallow(shallow: bool) -> None:
    global _warned_shallow
    if shallow and not _warned_shallow:
        _warned_shallow = True
        print(f"grokmap: warning: {SHALLOW_WARNING}", file=sys.stderr)


def _refuse_shallow(args, root, what: str) -> bool:
    """Gates (check, badge, diff --max-unread / --max-new-debt) don't decide on a shallow clone unless told to."""
    if gitutil.is_shallow(root) and not getattr(args, "allow_shallow", False):
        print(f"grokmap {what}: {SHALLOW_WARNING} Pass --allow-shallow to {what} anyway.", file=sys.stderr)
        return True
    return False


def _analyze(root, cfg, no_cache=False):
    scan = scan_repo(root, cfg, use_cache=not no_cache, progress=_progress)
    _warn_shallow(scan.shallow)
    result = evaluate(scan, load_ledger(root), cfg)
    return scan, result


def _debt_label(pct: float, ai: int) -> str:
    if ai == 0:
        return _c("no AI code", "2")
    code = "32" if pct < 10 else "33" if pct < 35 else "31"
    return _c(f"{pct:.1f}%", code)


_STATUS_SORT_KEYS = {
    "debt": lambda x: (-x[1].debt, x[0]),
    "lines": lambda x: (-x[1].lines, x[0]),
    "ai": lambda x: (-x[1].ai, x[0]),
    "name": lambda x: (x[0],),
}


def cmd_status(args) -> int:
    root, cfg = _context(args)
    scan, res = _analyze(root, cfg, args.no_cache)
    if args.critical_only:
        if not cfg.critical:
            print("grokmap status: no critical paths configured (grokmap critical PATH adds one)", file=sys.stderr)
        elif not res.critical_files:
            print("grokmap status: no files match the configured critical paths", file=sys.stderr)
        # Scope the totals before --author narrows just the displayed rows.
        res = replace(res, files={p: res.files[p] for p in res.critical_files}, total=res.critical)
    files = res.files
    filtered = args.author is not None
    if filtered:
        author = args.author.strip()
        identities = {author.casefold(), cfg.person(author).casefold()}
        files = {p: stats for p, stats in files.items() if any(person.casefold() in identities for person in stats.people)}

    if args.json or args.json_out:
        from grokmap import owners

        owner_rules = owners.rules(root, cfg)
        out = {
            "repo": root.name,
            "head": scan.head,
            "total": res.total.to_dict(),
            "critical": res.critical.to_dict() if res.critical_files else None,
            "critical_files": sorted(p for p in res.critical_files if p in files),
            **({"packages": [p.to_dict() for p in res.packages]} if cfg.packages else {}),
            **({"shallow": True, "warning": SHALLOW_WARNING} if scan.shallow else {}),
            "excluded_files": scan.excluded,
            "skipped_files": len(scan.skipped),
            "files": {
                p: {**s.to_dict(), **({"owners": owners.owners_for(p, owner_rules)} if owner_rules else {})}
                for p, s in sorted(files.items())
            },
        }
        text = json.dumps({"schema_version": SCHEMA_VERSION, **out}, indent=2)
        if args.json_out:
            # one scan for both the JSON and the summary (the Action reads both)
            safe_write(Path(args.json_out), text + "\n")
        if args.json:
            print(text)
            return 0
    if args.top < 0:
        print("grokmap status: --top must be 0 or greater", file=sys.stderr)
        return 2
    limit = None if args.top == 0 else args.top
    if args.format == "csv":
        writer = csv.writer(sys.stdout)
        writer.writerow(["path", "lines", "ai_lines", "unread", "debt_pct"])
        for p, s in sorted(files.items()):
            writer.writerow([p, s.lines, s.ai, s.unread, round(s.debt_pct, 1)])
        return 0
    sort_key = _STATUS_SORT_KEYS[args.sort]
    rows = sorted(((p, s) for p, s in files.items() if filtered or s.debt > 0), key=sort_key)[:limit]
    if args.markdown:
        print(_markdown_summary(root.name, scan.head, res, rows, filtered))
        return 0
    t = res.total
    if scan.head is None:
        print("grokmap: this repository has no commits yet.")
        return 0
    print(f"{_c('Grok-map', '1')} · {root.name} @ {scan.head[:10]}")
    print()
    print(f"  Comprehension debt   {_debt_label(t.debt_pct, t.ai)}")
    unit = "file" if len(res.files) == 1 else "files"
    print(f"  Lines scanned        {t.lines:,} in {len(res.files):,} {unit}")
    if scan.excluded or scan.skipped:
        print(f"  Not scanned          {scan.excluded:,} excluded by config, {len(scan.skipped):,} binary, minified or too long")
    print(
        f"  Written by AI        {t.ai:,} lines ({t.ai_pct:.1f}%)"
        + (f"  — {', '.join(f'{k} {v:,}' for k, v in t.tools.most_common())}" if t.tools else "")
    )
    if t.ai:
        print(f"    understood         {t.understood:,}  ({100 * t.understood / t.ai:.0f}%)")
        print(f"    fading             {t.fading:,}")
        print(f"    skimmed            {t.skimmed:,}")
        print(f"    not verified       {t.unread:,}")
        if not ledger_path(root).exists() or not load_ledger(root, warn=False):
            print(
                "  No understanding recorded yet: Grok-map only counts quizzes and reviews in .grokmap/ledger.jsonl "
                "(`grokmap quiz <file>` with your coding agent)."
            )
    if res.critical_files:
        c = res.critical
        print(f"  Critical paths       {_debt_label(c.debt_pct, c.ai)} debt over {c.lines:,} lines")
    if t.people:
        print(f"  Understood by        {', '.join(f'{p} ({n:,})' for p, n in t.people.most_common(5))}")
    if res.packages:
        print()
        print(_c(PACKAGE_ROW.format("Packages", "lines", "AI", "debt", "riskiest file"), "1"))
        for p in res.packages:
            name, s = p.path or NO_PACKAGE, p.stats
            name = name if len(name) <= 36 else "…" + name[-35:]
            print(PACKAGE_ROW.format(name, s.lines, f"{s.ai_pct:.0f}%", f"{s.debt_pct:.0f}%", p.riskiest or "-"))
    if rows:
        print()
        print(_c(ROW.format("Matching files" if filtered else "Riskiest files", "lines", "AI", "unverified", "debt"), "1"))
        for p, s in rows:
            name = p if len(p) <= 52 else "…" + p[-51:]
            print(ROW.format(name, s.lines, s.ai, s.unread, f"{s.debt_pct:.0f}%"))
        print()
        if not filtered:
            print("Pay it down: ask your coding agent to run `grokmap quiz <file>` and quiz you.")
    elif filtered:
        print("\nNo files match the author filter.")
    elif t.ai:
        print()
        print("Every AI-written line has been understood by someone. Nice.")
    return 0


def _markdown_summary(name, head, res, rows, filtered: bool) -> str:
    t = res.total
    from grokmap.prdiff import md_code

    # every name here comes from the repository, so each goes through md_code: a crafted file or
    # tool name can't break out into links, @mentions or table markup
    lines = [f"### Grok-map · {md_code(name)} @ {md_code((head or '')[:10])}", ""]
    if not t.ai:
        lines.append("No AI-written code detected. Comprehension debt: **0%**.")
        if filtered:
            lines += ["", "No files match the author filter."]
        return "\n".join(lines)
    lines += [
        "| | |",
        "|---|---|",
        f"| Comprehension debt | **{t.debt_pct:.1f}%** |",
        f"| Written by AI | {t.ai:,} of {t.lines:,} lines ({t.ai_pct:.1f}%) |",
        f"| AI code understood | {t.understood:,} lines ({t.understood_pct_of_ai:.0f}%) |",
        f"| Nobody has verified | {t.unread:,} lines |",
    ]
    if res.critical_files:
        lines.append(f"| Debt on critical paths | {res.critical.debt_pct:.1f}% |")
    if t.tools:
        lines.append(f"| Agents | {', '.join(f'{md_code(k)} ({v:,})' for k, v in t.tools.most_common())} |")
    if res.packages:
        lines += [
            "",
            "**Packages**",
            "",
            "| Package | Lines | Written by AI | Debt | Riskiest file |",
            "|---|---:|---:|---:|---|",
        ]
        lines += [
            f"| {md_code(p.path) if p.path else NO_PACKAGE} | {p.stats.lines:,} | {p.stats.ai_pct:.0f}% | {p.stats.debt_pct:.0f}% "
            f"| {md_code(p.riskiest) if p.riskiest else '-'} |"
            for p in res.packages
        ]
    if rows:
        title = "Matching files" if filtered else "Riskiest files"
        lines += ["", f"**{title}**", "", "| File | AI lines | Not verified | Debt |", "|---|---:|---:|---:|"]
        lines += [f"| {md_code(p)} | {s.ai:,} | {s.unread:,} | {s.debt_pct:.0f}% |" for p, s in rows]
    elif filtered:
        lines += ["", "No files match the author filter."]
    return "\n".join(lines)


def cmd_report(args) -> int:
    root, cfg = _context(args)
    scan, res = _analyze(root, cfg, args.no_cache)
    out = Path(args.output) if args.output else root / "grokmap-report.html"
    by, buckets = trend.collect(root, cfg)
    html = render_report(scan, res, args.name or root.name, trend.to_json(by, buckets), args.note, args.home_url, args.by_person)
    write_report(out, html, None if args.output else root)
    print(f"grokmap: wrote {out}")
    if args.open:
        webbrowser.open(out.resolve().as_uri())
    return 0


def cmd_trend(args) -> int:
    root, cfg = _context(args)
    try:
        if args.first_parent and not args.commits:
            raise ValueError("--first-parent goes with --commits")
        by, buckets = trend.collect(
            root, cfg, args.by, args.since, commits=args.commits, first_parent=args.first_parent, until=args.until
        )
    except ValueError as exc:
        print(f"grokmap trend: {exc}", file=sys.stderr)
        return 2
    shallow = gitutil.is_shallow(root)
    _warn_shallow(shallow)
    if args.json:
        data = trend.to_json(by, buckets)
        if shallow:
            data.update(shallow=True, warning=SHALLOW_WARNING)
        print(json.dumps({"schema_version": SCHEMA_VERSION, **data}, indent=2))
    else:
        unit = ("merged changes" if args.first_parent else "commits") if args.commits else "lines"
        print(trend.render_text(by, buckets, unit=unit))
    return 0


def cmd_diff(args) -> int:
    root, cfg = _context(args)
    if (args.max_unread is not None or args.max_new_debt is not None) and _refuse_shallow(args, root, "diff"):
        return 2
    _warn_shallow(gitutil.is_shallow(root))
    try:
        delta = prdiff.compute(root, cfg, args.base)
    except gitutil.GitError:
        print(f"grokmap diff: can't compare with '{args.base}'. Fetch it first (e.g. git fetch origin main).", file=sys.stderr)
        return 2
    claimed = prdiff.self_reported(root, args.base, cfg)
    over_unread = args.max_unread is not None and delta.unread > args.max_unread
    over_critical = args.max_unread_critical is not None and delta.critical_unread > args.max_unread_critical
    over_debt = args.max_new_debt is not None and not delta.debt_pct <= args.max_new_debt
    ok = not (over_unread or over_critical or over_debt)
    if args.json:
        print(
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    **({"ok": ok, "limit": args.max_new_debt} if args.max_new_debt is not None else {}),
                    **prdiff.to_json(delta),
                    **({"self_reported": claimed} if claimed else {}),
                },
                indent=2,
            )
        )
    elif args.markdown:
        md = prdiff.render_markdown(delta)
        extra = prdiff.render_self_reported(claimed)
        if extra:
            footer = md.rfind("\n<sub>")
            md = md[:footer] + "\n" + "\n".join(extra) + "\n" + md[footer:] if footer > 0 else md + "\n".join(extra)
        print(md)
    else:
        if not delta.ai:
            print(f"grokmap diff vs {args.base}: {delta.human:,} lines added, none by AI.")
        else:
            print(
                f"grokmap diff vs {args.base}: {delta.ai:,} AI-written lines added "
                f"({', '.join(f'{k} {v:,}' for k, v in delta.tools.most_common())}), "
                f"{delta.understood:,} understood, {delta.unread:,} nobody has verified."
            )
            for f in sorted(delta.files, key=lambda f: -f.unread):
                if f.ai:
                    print(f"  {f.path}: {f.ai} AI lines, {f.unread} unverified")
            if delta.unread:
                print(f"Quiz yourself: grokmap quiz --diff {args.base}")
        if over_critical:
            print(
                f"grokmap diff: {delta.critical_unread:,} unverified AI-written line{prdiff._s(delta.critical_unread)} on critical paths "
                f"(limit {args.max_unread_critical})."
            )
        if args.max_new_debt is not None:
            verdict = _c("FAIL", "31") if over_debt else _c("PASS", "32")
            print(f"grokmap diff {verdict}: new code comprehension debt {delta.debt_pct:.1f}% (limit {args.max_new_debt:g}%)")
    return 0 if ok else 1


def cmd_badge(args) -> int:
    root, cfg = _context(args)
    if _refuse_shallow(args, root, "badge"):
        return 2
    _, res = _analyze(root, cfg, args.no_cache)
    if args.json:
        text = render_endpoint(res.total.debt_pct, res.total.ai, args.label) + "\n"
        out = Path(args.output) if args.output else root / "grokmap-badge.json"
    else:
        text = render_badge(res.total.debt_pct, res.total.ai, args.label, style=args.style)
        out = Path(args.output) if args.output else root / "grokmap-badge.svg"
    safe_write(out, text, None if args.output else root)
    print(f"grokmap: wrote {out} ({res.total.debt_pct:.0f}% comprehension debt)")
    return 0


def cmd_check(args) -> int:
    root, cfg = _context(args)
    if args.per_package and not cfg.packages:
        print('grokmap check: no packages configured (set `packages = ["packages/*"]` in .grokmap.toml).', file=sys.stderr)
        return 2
    if _refuse_shallow(args, root, "check"):
        return 2
    _, res = _analyze(root, cfg, args.no_cache)
    limit = args.max_debt if args.max_debt is not None else cfg.max_debt
    stats = res.critical if args.critical else res.total
    scope = "critical paths" if args.critical else "repository"
    packages = sorted((p for p in res.packages if p.path), key=lambda p: -p.stats.debt_pct)
    if args.per_package:
        if not packages:
            print(f"grokmap check: no scanned file is in a package ({', '.join(cfg.packages)}).", file=sys.stderr)
            return 2
        stats, scope = packages[0].stats, "packages"
    over = [p for p in packages if p.stats.debt_pct > limit]
    if args.critical and not res.critical_files:
        if args.quiet:
            return 0
        if args.json:
            print(
                json.dumps(
                    {
                        "schema_version": SCHEMA_VERSION,
                        "ok": True,
                        "scope": scope,
                        "debt_pct": 0.0,
                        "limit": limit,
                        "skipped": True,
                        "reason": "no critical paths configured",
                        "worst_files": [],
                    },
                    indent=2,
                )
            )
            return 0
        print("grokmap check: no critical paths configured (set `critical = [...]` in .grokmap.toml); skipping.")
        return 0
    ok = stats.debt_pct <= limit
    if args.quiet:
        return 0 if ok else 1
    worst_files = []
    if not ok:
        files = res.critical_files if args.critical else list(res.files)
        if args.per_package:
            files = [f for p in over for f in p.files]
        worst = sorted(files, key=lambda p: -res.files[p].debt)[:5]
        for p in worst:
            s = res.files[p]
            if s.debt > 0:
                worst_files.append({"path": p, "unread": s.unread, "debt_pct": round(s.debt_pct, 1)})
    if args.json:
        print(
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    "ok": ok,
                    "scope": scope,
                    "debt_pct": round(stats.debt_pct, 1),
                    "limit": limit,
                    **({"packages_over_limit": [p.to_dict() for p in over]} if args.per_package else {}),
                    "worst_files": worst_files,
                },
                indent=2,
            )
        )
        return 0 if ok else 1
    verdict = _c("PASS", "32") if ok else _c("FAIL", "31")
    if args.per_package:
        print(
            f"grokmap check {verdict}: {len(over)} of {len(packages)} package{prdiff._s(len(packages))} over the limit of {limit:.0f}%"
        )
        for p in over or packages[:1]:
            print(f"  {p.path}: {p.stats.debt_pct:.1f}% comprehension debt")
    else:
        print(f"grokmap check {verdict}: {scope} comprehension debt {stats.debt_pct:.1f}% (limit {limit:.0f}%)")
    if not ok:
        print("Biggest contributors:")
        for item in worst_files:
            print(f"  {item['path']}: {item['unread']} unverified AI lines, {item['debt_pct']:.0f}% debt")
        print("Run `grokmap quiz <file>` with your coding agent to bring it down.")
    return 0 if ok else 1


def cmd_quiz(args) -> int:
    root, cfg = _context(args)
    who = args.who or gitutil.current_user(root)
    diff_mode = bool(args.diff or args.staged or args.uncommitted)
    scan = None if diff_mode else scan_repo(root, cfg, progress=_progress)
    base = args.diff if args.diff and args.diff != "WORKTREE" else None
    try:
        paths = [_user_path(root, args, p) for p in args.paths]
    except ValueError as exc:
        print(f"grokmap quiz: {exc}", file=sys.stderr)
        return 2
    if getattr(args, "critical", False):
        if not cfg.critical:
            print("grokmap quiz: no critical paths configured (grokmap critical PATH adds one)", file=sys.stderr)
            return 1
        crit = [p for p in scan.files if cfg.is_critical(p)]
        paths = [p for p in crit if not paths or any(p == q or p.startswith(q.rstrip("/") + "/") for q in paths)]
        if not paths:
            print(render_json([], who, False) if args.format == "json" else "Nothing on the critical paths to quiz you on.")
            return 0
    try:
        check_paths(root, paths, diff_mode, base, args.staged)
    except LookupError as exc:
        print(f"grokmap quiz: {exc}", file=sys.stderr)
        return 2
    targets = build_targets(
        root, cfg, who, scan, paths, base, args.staged, diff_mode, include_human=args.include_human, stale_only=args.stale_only
    )
    targets, cut = truncate(targets, args.max_lines)
    empty = None
    if not targets:
        if args.stale_only:
            empty = f"No fading lines for {who} in scope."
        else:
            empty = empty_reason(root, cfg, who, scan, paths, base, args.staged, diff_mode)
    if args.format == "json":
        print(render_json(targets, who, cut, empty))
    else:
        print(render_markdown(targets, who, cut, args.questions, empty, args.level, stale_only=args.stale_only))
    return 0


# bumped when a --json output changes incompatibly; editors check it
SCHEMA_VERSION = 1
BULK_FILES = 20  # mark asks before recording more files than this at once


def cmd_mark(args) -> int:
    root, cfg = _context(args)
    who = args.who or gitutil.current_user(root)
    try:
        specs = [_user_spec(root, args, p) for p in args.paths]

        def record(limit):
            return mark(root, cfg, specs, args.score, args.method, who, args.lines, args.note or "", (("source", "cli"),), limit)

        try:
            recs = record(None if args.yes else BULK_FILES)
        except BulkMark as bulk:
            if not sys.stdin.isatty():
                print(
                    f"grokmap mark: {bulk}. Understanding is meant to be shown file by file; "
                    "if that's really what you mean, run it again with --yes.",
                    file=sys.stderr,
                )
                return 2
            answer = input(f"grokmap: {bulk} for {who}. Record it? [y/N] ").strip().lower()
            if answer not in ("y", "yes"):
                print("grokmap mark: nothing recorded.")
                return 1
            recs = record(None)
    except (ValueError, FileNotFoundError) as exc:
        print(f"grokmap mark: {exc}", file=sys.stderr)
        return 2
    if not recs:
        print("grokmap mark: nothing to record (no meaningful lines in those files).")
        return 1
    n = sum(r.size for r in recs)
    state = "understood" if args.method != "review" and recs[0].score >= cfg.pass_score else "skimmed"
    if args.json:
        print(
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    "recorded": len(recs),
                    "who": who,
                    "method": args.method,
                    "score": round(recs[0].score, 3),
                    "state": state,
                    "pass_score": cfg.pass_score,
                    "lines": n,
                    "files": [r.path for r in recs],
                }
            )
        )
        return 0
    print(f"grokmap: recorded {who} — {args.method}, score {recs[0].score:.2f} ({state}) — {n} lines in {len(recs)} file(s)")
    print(f"         ledger: {ledger_path(root).relative_to(root)} (commit it so your team shares it)")
    return 0


def cmd_who(args) -> int:
    root, cfg = _context(args)
    try:
        path = _user_path(root, args, args.path or ".")
    except ValueError as exc:
        print(f"grokmap who: {exc}", file=sys.stderr)
        return 2
    scan, res = _analyze(root, cfg)
    matches = [p for p in res.files if not path or p == path or p.startswith(path + "/")]
    if not matches:
        print(f"grokmap who: no scanned files under {path or 'the repository'}")
        return 1
    from grokmap.score import Stats

    agg = Stats()
    for p in matches:
        agg.add(res.files[p])
    from grokmap import owners

    owned_by = owners.owners_of(matches, owners.rules(root, cfg))
    if args.json:
        print(
            json.dumps(
                {
                    "schema_version": SCHEMA_VERSION,
                    "path": path,
                    "lines": agg.lines,
                    "ai_lines": agg.ai,
                    "debt_pct": round(agg.debt_pct, 1),
                    "people": [
                        {
                            "person": person,
                            "lines": n,
                            "pct": round(100 * n / max(agg.ai, 1), 1),
                        }
                        for person, n in agg.people.most_common()
                    ],
                    "owners": [
                        {
                            "owner": o,
                            "checked": owners.checked(o, dict(agg.people)),
                        }
                        for o in owned_by
                    ],
                },
                indent=2,
            )
        )
        return 0
    print(f"{path}: {agg.lines:,} lines, {agg.ai:,} written by AI, debt {agg.debt_pct:.1f}%")
    if agg.people:
        for person, n in agg.people.most_common():
            print(f"  {person}: understands {n:,} of {agg.ai:,} AI lines ({100 * n / max(agg.ai, 1):.0f}%)")
    else:
        print("  Nobody has shown they understand the AI-written code here yet.")
    if owned_by:
        marks = [f"{o} ({'checked' if owners.checked(o, dict(agg.people)) else 'not verified yet'})" for o in owned_by]
        print(f"  Owners: {', '.join(marks)}")
    return 0


def cmd_critical(args) -> int:
    from grokmap.config import edit_list

    root = gitutil.repo_root(Path(args.repo or ".").resolve())
    globs = []
    for raw in args.paths:
        glob = raw.endswith("/**")
        try:
            p = _user_path(root, args, raw.removesuffix("/**")) if not any(c in raw for c in "*?[") or glob else raw
        except ValueError as exc:
            print(f"grokmap: {exc}", file=sys.stderr)
            return 2
        if not p:
            print("grokmap: that's the whole repository; name the files or folders to change", file=sys.stderr)
            return 2
        globs.append(f"{p}/**" if glob or (root / p).is_dir() else p)
    try:
        path, updated = edit_list(root, "critical", globs, remove=args.remove)
    except ValueError as exc:
        print(f"grokmap critical: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "paths": updated, "remove": args.remove}, indent=2))
        return 0
    verb = "no longer critical" if args.remove else "marked critical"
    print(
        f"grokmap: {verb}: {', '.join(globs)} ({path.name} lists {len(updated)} critical pattern{'s' if len(updated) != 1 else ''})"
    )
    print(f"         commit {path.name} so your team sees it too")
    return 0


def cmd_config(args) -> int:
    from grokmap.config import SETTABLE, config_source, reset_value, set_value

    root = gitutil.repo_root(Path(args.repo or ".").resolve())
    if args.action == "set":
        if len(args.values) != 2:
            print(f"usage: grokmap config set KEY VALUE   (KEY: {', '.join(SETTABLE)})", file=sys.stderr)
            return 2
        try:
            path, value = set_value(root, args.values[0], args.values[1])
        except ValueError as exc:
            print(f"grokmap config: {exc}", file=sys.stderr)
            return 2
        print(f"grokmap: {args.values[0]} = {value} in {path.name}; commit it so your team uses it too")
        return 0
    if args.action == "reset":
        if len(args.values) != 1:
            print(f"usage: grokmap config reset KEY   (KEY: {', '.join(SETTABLE)})", file=sys.stderr)
            return 2
        try:
            path, value = reset_value(root, args.values[0])
        except ValueError as exc:
            print(f"grokmap config: {exc}", file=sys.stderr)
            return 2
        print(f"grokmap: {args.values[0]} = {value} (default) in {path.name}; commit it so your team uses it too")
        return 0
    cfg = load_config(root)
    data = {
        "source": config_source(root),
        "pass_score": cfg.pass_score,
        "decay_days": cfg.decay_days,
        "max_debt": cfg.max_debt,
        "include": cfg.include,
        "exclude": cfg.exclude,
        "critical": cfg.critical,
        "packages": cfg.packages,
        "ai_patterns": cfg.ai_patterns,
    }
    if args.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, **data}, indent=2))
        return 0
    print(f"Grok-map settings for {root.name} (from {data['source'] or 'defaults'})")
    for k in ("pass_score", "decay_days", "max_debt"):
        print(f"  {k:<11} {data[k]}")
    for k in ("critical", "packages", "exclude", "include"):
        print(f"  {k:<11} {', '.join(data[k]) or '-'}")
    return 0


def cmd_progress(args) -> int:
    from grokmap.progress import progress

    if args.json and args.format not in (None, "json"):
        print("grokmap progress: --json conflicts with --format " + args.format, file=sys.stderr)
        return 2
    output_format = args.format or ("json" if args.json else "text")
    root, cfg = _context(args)
    scan = scan_repo(root, cfg, use_cache=not args.no_cache, progress=_progress)
    me = args.who or gitutil.current_user(root)
    data = progress(scan, load_ledger(root), cfg, me, weeks=args.weeks)
    if output_format == "json":
        print(json.dumps({"schema_version": SCHEMA_VERSION, **data}, indent=2))
        return 0
    columns = ("start", "checked", "understood_lines", "me", "ai", "understood", "understood_pct")
    if output_format == "csv":
        writer = csv.writer(sys.stdout, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows([week[key] for key in columns] for week in data["weeks"])
        return 0
    if output_format == "md":
        headers = (
            "Week starting",
            "Team checked this week",
            "Team understood this week",
            "You checked this week",
            "AI lines",
            "Understood at week end",
            "Understood % at week end",
        )
        print("| " + " | ".join(headers) + " |")
        print("| " + " | ".join(("---",) + ("---:",) * (len(headers) - 1)) + " |")
        for week in data["weeks"]:
            cells = [str(week[key]) for key in columns[:-1]] + [f"{week['understood_pct']:.1f}%"]
            print("| " + " | ".join(cells) + " |")
        return 0
    tw, lw = data["this_week"], data["last_week"]
    print(f"Grok-map progress · {root.name} · {me}")
    print(
        f"  this week   you checked {tw['me']['lines']:,} lines ({tw['me']['understood']:,} understood); the team {tw['lines']:,}"
    )
    print(f"  last week   you checked {lw['me']['lines']:,} lines; the team {lw['lines']:,}")
    if data["streak_weeks"]:
        print(f"  streak      {data['streak_weeks']} week{'s' if data['streak_weeks'] != 1 else ''} in a row")
    print("  understood  " + "  ".join(f"{w['start'][5:]} {w['understood_pct']:.0f}%" for w in data["weeks"][-6:]))
    return 0


def cmd_ignore(args) -> int:
    from grokmap.config import add_excludes

    root = gitutil.repo_root(Path(args.repo or ".").resolve())
    globs = []
    for raw in args.paths:
        glob = raw.endswith("/**")
        try:
            p = _user_path(root, args, raw.removesuffix("/**")) if not any(c in raw for c in "*?[") or glob else raw
        except ValueError as exc:
            print(f"grokmap: {exc}", file=sys.stderr)
            return 2
        if not p:
            print("grokmap: that's the whole repository; name the files or folders to change", file=sys.stderr)
            return 2
        globs.append(f"{p}/**" if glob or (root / p).is_dir() else p)
    try:
        path, updated = add_excludes(root, globs, remove=args.remove)
    except ValueError as exc:
        print(f"grokmap ignore: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, "paths": updated, "remove": args.remove}, indent=2))
        return 0
    verb = "no longer ignoring" if args.remove else "ignoring"
    print(
        f"grokmap: {verb} {', '.join(globs)} ({path.name} now excludes {len(updated)} pattern{'s' if len(updated) != 1 else ''})"
    )
    print(f"         commit {path.name} so your team skips {'them' if len(globs) > 1 else 'it'} too")
    return 0


def cmd_lines(args) -> int:
    from grokmap.lines import file_lines
    from grokmap.score import ranges

    root, cfg = _context(args)
    contents = sys.stdin.read() if args.stdin else None
    try:
        data = file_lines(root, cfg, _user_path(root, args, args.path), contents)
    except ValueError as exc:
        print(f"grokmap lines: {exc}", file=sys.stderr)
        return 2
    if args.json:
        print(json.dumps({"schema_version": SCHEMA_VERSION, **data}))
        return 0
    if not data["tracked"]:
        print(f"{data['path']}: {data['note']}")
        return 0
    s = data["summary"]
    print(f"{data['path']}: {s['lines']} lines, {s['ai']} written by AI, debt {s['debt_pct']}%")
    by_state: dict[str, list[int]] = {}
    for ln in data["lines"]:
        by_state.setdefault(ln["state"], []).append(ln["line"])
    for state in ("unread", "skimmed", "fading", "understood", "uncommitted"):
        if state in by_state:
            spans = ", ".join(f"{a}" if a == b else f"{a}-{b}" for a, b in ranges(by_state[state]))
            print(f"  {state:<11} {spans}")
    return 0


def cmd_hook(args) -> int:
    from grokmap import hook

    if args.action == "trailer":  # called by git: prepare-commit-msg <file> [<source>]
        import os

        try:
            hook.add_trailer(Path(args.remote), args.url or "", dict(os.environ))
        except OSError as exc:  # never break a commit because of grokmap itself
            print(f"grokmap hook: skipped ({exc})", file=sys.stderr)
        return 0
    root, cfg = _context(args)
    if args.action == "install":
        if args.trailer:
            ok, msg = hook.install_trailer(root, args.force, global_hooks=args.global_hooks)
        else:
            ok, msg = hook.install(root, block=args.block, force=args.force, global_hooks=args.global_hooks)
    elif args.action == "uninstall":
        ok, msg = hook.uninstall_trailer(root) if args.trailer else hook.uninstall(root)
    else:  # run: called by git with <remote-name> <remote-url> and ref updates on stdin
        return hook.run(root, cfg, args.remote, sys.stdin.read(), args.block)
    print(msg, file=sys.stdout if ok else sys.stderr)
    return 0 if ok else 1


def cmd_init(args) -> int:
    root = gitutil.repo_root(Path(args.repo or ".").resolve())
    cfg_path = root / ".grokmap.toml"
    if not cfg_path.exists():
        safe_write(cfg_path, DEFAULT_TOML, root)
        print(f"grokmap: wrote {cfg_path.name}")
    else:
        print(f"grokmap: {cfg_path.name} already exists, left it alone")
    state = root / ".grokmap"
    safe_write(state / ".gitignore", STATE_GITIGNORE, root)
    ledger = ledger_path(root)
    if not ledger.exists():
        safe_append(ledger, "", root)
    ga = root / ".gitattributes"
    line = ".grokmap/ledger.jsonl merge=union"
    existing = ga.read_text(encoding="utf-8") if ga.exists() else ""
    if line not in existing:
        safe_write(ga, existing + ("" if existing.endswith("\n") or not existing else "\n") + line + "\n", root)
        print("grokmap: added union merge for the ledger to .gitattributes")
    if args.ci:
        from grokmap.workflow import write_workflow

        path, wrote = write_workflow(root, force=args.force)
        if wrote:
            print(f"grokmap: wrote {path.relative_to(root).as_posix()} (PR comments, a README badge and a weekly digest)")
        else:
            print(f"grokmap: {path.relative_to(root).as_posix()} already exists, left it alone (--force replaces it)")
    print("grokmap: ready. Next: `grokmap status`, then install the agent skill (see README).")
    return 0


def cmd_tour(args) -> int:
    from grokmap import tour

    root, cfg = _context(args)
    if args.json:
        data = tour.run_json(root, cfg, progress=_progress)
        print(json.dumps({"schema_version": SCHEMA_VERSION, **data}, indent=2))
    else:
        print(tour.run(root, cfg, progress=_progress, color=_c))
    return 0


def cmd_digest(args) -> int:
    from grokmap import digest

    root, cfg = _context(args)
    data = digest.compute(root, cfg, args.days)
    print(json.dumps(data, indent=2) if args.json else digest.render_markdown(data))
    return 0


def cmd_mcp(args) -> int:
    try:
        from grokmap.mcp_server import main as serve
    except ImportError as exc:
        print(f"grokmap mcp: {exc}", file=sys.stderr)
        return 2
    import os

    if args.repo and args.repo != ".":
        os.chdir(args.repo)
    serve([f"--allow-repo={a}" for a in args.allow_repo])
    return 0


def _completion_words() -> tuple[list[str], list[str]]:
    """Return (subcommands, top-level flags), read from the parser so they never drift."""
    commands: list[str] = []
    flags: list[str] = []
    for action in build_parser()._actions:
        if isinstance(action, argparse._SubParsersAction):
            commands.extend(action.choices)
        elif action.option_strings:
            flags.extend(action.option_strings)
    return commands, flags


def cmd_verify_ledger(args) -> int:
    root, _ = _context(args)
    records, errors = verify_ledger(root)
    if args.json:
        out = {
            "schema_version": SCHEMA_VERSION,
            "ok": not errors,
            "records": records,
            "errors": [{"line": n, "error": error} for n, error in errors],
        }
        print(json.dumps(out, indent=2))
        return 1 if errors else 0
    verdict = _c("FAIL", "31") if errors else _c("PASS", "32")
    print(f"grokmap verify-ledger {verdict}: {records} good record(s), {len(errors)} damaged line(s)")
    for n, error in errors:
        print(f"  line {n}: {error}")
    return 1 if errors else 0


def cmd_doctor(args) -> int:
    import shutil

    from grokmap.config import config_source

    python_version = sys.version.split()[0]
    git_exec = shutil.which("git")
    git_available = git_exec is not None
    git_ver = ""
    if git_available:
        try:
            git_ver = gitutil.run_git(["--version"], Path.cwd(), check=False).strip()
        except Exception:
            git_ver = "unknown"

    target_dir = Path(args.repo or ".").resolve()
    is_repo = False
    repo_root_str = None
    is_shallow = False
    try:
        root = gitutil.repo_root(target_dir)
        is_repo = True
        repo_root_str = str(root)
        is_shallow = gitutil.is_shallow(root)
    except Exception:
        root = target_dir

    cfg_src = config_source(root) if is_repo else None
    cfg_valid = False
    cfg_err = None
    if cfg_src:
        try:
            _ = load_config(root)
            cfg_valid = True
        except Exception as exc:
            cfg_err = str(exc)

    mcp_installed = False
    try:
        import mcp  # noqa: F401

        mcp_installed = True
    except ImportError:
        pass

    healthy = git_available and is_repo

    if getattr(args, "json", False):
        res = {
            "python": python_version,
            "git_available": git_available,
            "git_version": git_ver,
            "is_git_repo": is_repo,
            "repo_root": repo_root_str,
            "is_shallow": is_shallow,
            "config_source": cfg_src,
            "config_valid": cfg_valid,
            "mcp_installed": mcp_installed,
            "healthy": healthy,
        }
        if cfg_err:
            res["config_error"] = cfg_err
        print(json.dumps(res, indent=2))
        return 0 if healthy else 1

    print("grokmap doctor:")
    print(f"  python        {python_version} (OK)")
    if git_available:
        print(f"  git           {git_ver} (OK)")
    else:
        print("  git           not found in PATH (FAIL)")

    if is_repo:
        print(f"  git repo      {repo_root_str} (OK)")
        if is_shallow:
            print("  shallow       yes (WARN: blame numbers may be incomplete)")
        else:
            print("  shallow       no (OK)")
    else:
        print("  git repo      not a git repository (FAIL)")

    if cfg_src:
        if cfg_valid:
            print(f"  config        {cfg_src} (OK)")
        else:
            print(f"  config        {cfg_src} invalid: {cfg_err} (FAIL)")
    else:
        print("  config        none found (using default settings)")

    if mcp_installed:
        print("  mcp extra     installed (OK)")
    else:
        print("  mcp extra     not installed (optional)")

    return 0 if healthy else 1


def cmd_completion(args) -> int:
    commands, flags = _completion_words()
    cmds = " ".join(commands)
    opts = " ".join(flags)
    if args.shell == "bash":
        script = (
            "_grokmap_completion() {\n"
            '    local cur="${COMP_WORDS[COMP_CWORD]}"\n'
            f'    local commands="{cmds}"\n'
            f'    local flags="{opts}"\n'
            "    if (( COMP_CWORD == 1 )); then\n"
            '        COMPREPLY=( $(compgen -W "${commands} ${flags}" -- "$cur") )\n'
            "    else\n"
            '        COMPREPLY=( $(compgen -W "${flags}" -- "$cur") )\n'
            "    fi\n"
            "}\n"
            "complete -F _grokmap_completion grokmap\n"
        )
    elif args.shell == "zsh":
        script = (
            "#compdef grokmap\n"
            "_grokmap_completion() {\n"
            "    local -a commands flags\n"
            f"    commands=({cmds})\n"
            f"    flags=({opts})\n"
            "    if (( CURRENT == 2 )); then\n"
            "        _describe 'command' commands\n"
            "    else\n"
            "        _describe 'option' flags\n"
            "    fi\n"
            "}\n"
            "compdef _grokmap_completion grokmap\n"
        )
    else:  # fish
        script = (
            "complete -c grokmap -f\n"
            f"complete -c grokmap -n '__fish_use_subcommand' -a '{cmds}' -d 'grokmap subcommands'\n"
            f"complete -c grokmap -a '{opts}' -d 'grokmap options'\n"
        )
    print(script, end="")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="grokmap",
        description="Measure comprehension debt: AI-written code that nobody on the team has shown they understand.",
    )
    p.add_argument("--version", action="version", version=f"grokmap {__version__}")
    p.add_argument("--no-color", action="store_true", help="disable ANSI color codes (same as setting NO_COLOR)")
    p.add_argument(
        "-C",
        "--repo",
        default=None,
        help="path inside the git repository (default: .); paths are then relative to the repository root",
    )
    p.add_argument(
        "--config-file",
        metavar="PATH",
        help="read settings from this file instead of the repository's (CI: the base branch's .grokmap.toml)",
    )
    p.add_argument(
        "--ledger-file",
        metavar="PATH",
        help="read understanding from this ledger instead of the repository's (CI: the base branch's ledger)",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    s = sub.add_parser("tour", help="a first look at any repository: no setup, writes nothing")
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.set_defaults(func=cmd_tour)

    s = sub.add_parser("status", help="summary of comprehension debt and the riskiest files")
    s.add_argument("--top", type=int, default=10, help="max files to show in text or Markdown (0 for all, default: 10)")
    s.add_argument(
        "--sort",
        choices=("debt", "lines", "ai", "name"),
        default="debt",
        help="sort order for the file list (default: debt)",
    )
    s.add_argument("--author", metavar="NAME_OR_EMAIL", help="only list files this person understands")
    s.add_argument("--critical-only", action="store_true", help="limit files and totals to configured critical paths")
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument("--markdown", action="store_true", help="markdown summary (for PR comments and CI job summaries)")
    s.add_argument("--format", choices=("text", "csv"), default="text", help="output format (default: text)")
    s.add_argument("--json-out", metavar="FILE", help="also write the --json output to FILE, from the same scan")
    s.add_argument("--no-cache", action="store_true")
    s.set_defaults(func=cmd_status)

    s = sub.add_parser("report", help="write the interactive HTML heatmap")
    s.add_argument("--home-url", help="link the report's footer to this page (for a published demo)")
    s.add_argument("-o", "--output")
    s.add_argument("--name", help="project name shown in the report")
    s.add_argument("--open", action="store_true", help="open it in a browser")
    s.add_argument("--note", help="a line of text shown under the title (e.g. 'Demo data')")
    s.add_argument("--by-person", action="store_true", help="add a table of how many AI lines each person understands")
    s.add_argument("--no-cache", action="store_true")
    s.set_defaults(func=cmd_report)

    s = sub.add_parser("trend", help="AI-written vs human-written lines added over time")
    s.add_argument("--by", choices=("auto", "week", "month"), default="auto")
    s.add_argument("--since", help="include commits on or after this UTC date, e.g. 2026-01-01 or '6 months ago'")
    s.add_argument("--until", help="include commits on or before this UTC date (YYYY-MM-DD)")
    s.add_argument("--commits", action="store_true", help="count commits marked as AI instead of lines added")
    s.add_argument(
        "--first-parent", action="store_true", help="with --commits: count each merged change once (git log --first-parent)"
    )
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_trend)

    s = sub.add_parser("diff", help="AI-written lines a branch adds, and how many are understood (for PRs)")
    s.add_argument("--base", default="origin/main", help="branch to compare with (default: origin/main)")
    s.add_argument("--markdown", action="store_true", help="markdown for a PR comment")
    s.add_argument("--json", action="store_true")
    s.add_argument("--max-unread", type=int, help="exit 1 when more AI lines than this are unverified")
    s.add_argument("--allow-shallow", action="store_true", help="decide even on a shallow clone (numbers will be incomplete)")
    s.add_argument("--max-unread-critical", type=int, help="exit 1 when more AI lines than this are unverified on critical paths")
    s.add_argument(
        "--max-new-debt",
        type=float,
        metavar="PCT",
        help="exit 1 when the added lines carry more comprehension debt than this percent",
    )
    s.set_defaults(func=cmd_diff)

    s = sub.add_parser("badge", help="write an SVG README badge")
    s.add_argument("-o", "--out", dest="output", metavar="FILE", help="write badge to FILE")
    s.add_argument("--label", default="comprehension debt", help="badge label for SVG and JSON output")
    s.add_argument("--style", choices=("flat", "flat-square"), default="flat", help="SVG badge style (default: flat)")
    s.add_argument("--json", action="store_true", help="write a shields.io endpoint JSON instead of an SVG")
    s.add_argument("--no-cache", action="store_true")
    s.add_argument("--allow-shallow", action="store_true", help="decide even on a shallow clone (numbers will be incomplete)")
    s.set_defaults(func=cmd_badge)

    s = sub.add_parser("digest", help="what changed this week: new AI code, what the team checked, what's still unverified")
    s.add_argument("--days", type=int, default=7, help="length of the period (default: 7)")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_digest)

    s = sub.add_parser("check", help="exit 1 when debt is above the limit (for CI)")
    s.add_argument("--max-debt", type=float, help="limit in percent (default: max_debt from config, 40)")
    scope = s.add_mutually_exclusive_group()
    scope.add_argument("--critical", action="store_true", help="only check paths listed as critical in config")
    scope.add_argument(
        "--per-package", action="store_true", help="check each of the packages in config, instead of the whole repository"
    )
    s.add_argument("--no-cache", action="store_true")
    s.add_argument("--allow-shallow", action="store_true", help="decide even on a shallow clone (numbers will be incomplete)")
    s.add_argument("--json", action="store_true", help="print the check result as JSON")
    s.add_argument("-q", "--quiet", action="store_true", help="suppress stdout, including JSON, and use the exit code")
    s.set_defaults(func=cmd_check)

    s = sub.add_parser("verify-ledger", help="exit 1 if the ledger has damaged lines (for CI)")
    s.add_argument("--json", action="store_true", help="machine-readable JSON output")
    s.set_defaults(func=cmd_verify_ledger)

    s = sub.add_parser("doctor", help="check repo and environment setup")
    s.add_argument("--json", action="store_true", help="machine-readable JSON output")
    s.set_defaults(func=cmd_doctor)

    s = sub.add_parser("quiz", help="print a quiz brief for your coding agent")
    s.add_argument("paths", nargs="*", help="files or folders (default: whole repo)")
    s.add_argument("--uncommitted", action="store_true", help="quiz on changes not yet committed (incl. new files)")
    s.add_argument("--staged", action="store_true", help="quiz on staged changes")
    s.add_argument("--diff", metavar="REV", help="quiz on what changed since REV (e.g. main, HEAD~3)")
    s.add_argument("--max-lines", type=int, default=200, help="cap the brief at this many lines (0 = no cap)")
    s.add_argument("--questions", type=int, default=3, help="minimum number of questions")
    s.add_argument(
        "--level",
        choices=("normal", "hard"),
        default="normal",
        help="hard: tougher questions (failure modes, concurrency, security) and stricter grading",
    )
    s.add_argument("--stale-only", action="store_true", help="only quiz on lines where your understanding is fading")
    s.add_argument("--include-human", action="store_true", help="also quiz on human-written code")
    s.add_argument("--critical", action="store_true", help="only the critical paths from .grokmap.toml")
    s.add_argument("--who", help="person being quizzed (default: git user.email)")
    s.add_argument("--format", choices=("md", "json"), default="md")
    s.set_defaults(func=cmd_quiz)

    s = sub.add_parser("mark", help="record that someone understands files or lines")
    s.add_argument("paths", nargs="+", help="files or folders; use path:10-40,55-60 for line ranges")
    s.add_argument("--score", required=True, help="quiz score from 0 to 1, or a whole percentage (85)")
    s.add_argument(
        "--method",
        choices=METHODS,
        default="quiz",
        help="quiz or explain: graded by your agent; review: they read it (counts as skimmed); pair: you worked through it together",
    )
    s.add_argument("--lines", help="line ranges for a single file, e.g. 10-40,55-60")
    s.add_argument("--who", help="person (default: git user.email)")
    s.add_argument("--note", help="optional note stored with the record")
    s.add_argument("--yes", action="store_true", help="don't ask before recording more than 20 files or the whole repository")
    s.add_argument("--json", action="store_true", help="print what was recorded, and whether it counts as understood, as JSON")
    s.set_defaults(func=cmd_mark)

    s = sub.add_parser("who", help="who understands the AI-written code in a file or folder")
    s.add_argument("path", nargs="?", default=".", help="file or folder (default: the current folder)")
    s.add_argument("--json", action="store_true", help="print the ownership breakdown as JSON")
    s.set_defaults(func=cmd_who)

    s = sub.add_parser("critical", help="mark files or folders as critical paths (adds them to critical in .grokmap.toml)")
    s.add_argument("paths", nargs="+", help="files or folders, relative to the repository root, or globs")
    s.add_argument("--remove", action="store_true", help="stop treating them as critical")
    s.add_argument("--json", action="store_true", help="print the updated critical paths as JSON")
    s.set_defaults(func=cmd_critical)

    s = sub.add_parser("config", help="show the Grok-map settings, or change one: config set pass_score 0.8")
    s.add_argument("action", nargs="?", choices=["show", "set", "reset"], default="show")
    s.add_argument("values", nargs="*", help="for set: KEY VALUE; for reset: KEY")
    s.add_argument("--json", action="store_true")
    s.set_defaults(func=cmd_config)

    s = sub.add_parser("progress", help="understanding recorded per week, yours and the team's, and the understood %% over time")
    s.add_argument("--weeks", type=int, default=12)
    s.add_argument("--who", help="whose progress (default: your git email)")
    s.add_argument("--format", choices=("text", "md", "csv", "json"), help="output format (default: text)")
    s.add_argument("--json", action="store_true", help="alias for --format json")
    s.add_argument("--no-cache", action="store_true")
    s.set_defaults(func=cmd_progress)

    s = sub.add_parser("ignore", help="leave files or folders out of Grok-map (adds them to exclude in .grokmap.toml)")
    s.add_argument("paths", nargs="+", help="files or folders, relative to the repository root, or globs")
    s.add_argument("--remove", action="store_true", help="stop ignoring them")
    s.add_argument("--json", action="store_true", help="print the updated ignore patterns as JSON")
    s.set_defaults(func=cmd_ignore)

    s = sub.add_parser("lines", help="per-line states for one file, as an editor sees it (used by the VS Code extension)")
    s.add_argument("path")
    s.add_argument("--json", action="store_true", help="machine-readable output")
    s.add_argument("--stdin", action="store_true", help="read the file's current text from stdin (an unsaved editor buffer)")
    s.set_defaults(func=cmd_lines)

    s = sub.add_parser(
        "hook",
        help="install a pre-push reminder for AI-written code nobody has verified (or, with --trailer, tag agent commits)",
    )
    s.add_argument("action", choices=("install", "uninstall", "run", "trailer"))
    s.add_argument(
        "--trailer",
        action="store_true",
        help="instead: a prepare-commit-msg hook that adds 'Assisted-by: <agent>' to commits made by a coding agent",
    )
    s.add_argument("--block", action="store_true", help="block the push instead of only reminding (bypass with --no-verify)")
    s.add_argument("--force", action="store_true", help="replace an existing pre-push hook not written by grokmap")
    s.add_argument(
        "--global-hooks", action="store_true", help="install even though core.hooksPath (global) points every repository there"
    )
    s.add_argument("remote", nargs="?", help=argparse.SUPPRESS)
    s.add_argument("url", nargs="?", help=argparse.SUPPRESS)
    s.set_defaults(func=cmd_hook)

    s = sub.add_parser("mcp", help='run the MCP server over stdio for coding agents (needs: pip install "grokmap[mcp]")')
    s.add_argument(
        "--allow-repo", action="append", default=[], metavar="PATH", help="also let agents read repositories under PATH"
    )
    s.set_defaults(func=cmd_mcp)

    s = sub.add_parser("init", help="add config, ledger and .gitattributes to this repo")
    s.add_argument("--ci", action="store_true", help="also add .github/workflows/grokmap.yml")
    s.add_argument("--force", action="store_true", help="with --ci: replace an existing grokmap workflow")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("completion", help="print a shell completion script (bash, zsh or fish)")
    s.add_argument("shell", choices=("bash", "zsh", "fish"), help="shell to generate a completion script for")
    s.set_defaults(func=cmd_completion)
    return p


def _interrupt(signum, frame):
    raise KeyboardInterrupt  # so a scan saves what it has (editors and timeouts send SIGTERM)


def main(argv: list[str] | None = None) -> int:
    global _NO_COLOR
    args = build_parser().parse_args(argv)
    _NO_COLOR = args.no_color
    from grokmap import config as config_mod
    from grokmap import ledger as ledger_mod

    config_mod.CONFIG_OVERRIDE = Path(args.config_file) if args.config_file else None
    ledger_mod.LEDGER_OVERRIDE = Path(args.ledger_file) if args.ledger_file else None
    if argv is None and hasattr(signal, "SIGTERM"):
        try:
            signal.signal(signal.SIGTERM, _interrupt)
        except ValueError:  # not the main thread
            pass
    try:
        return args.func(args)
    except gitutil.GitError as exc:
        print(f"grokmap: {exc}", file=sys.stderr)
        return 2
    except (ConfigError, tomllib.TOMLDecodeError) as exc:
        print(f"grokmap: bad configuration: {exc}", file=sys.stderr)
        return 2
    except UnsafePathError as exc:
        print(f"grokmap: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
    except BrokenPipeError:
        # output piped into `head` or similar: stop quietly
        import os

        devnull = os.open(os.devnull, os.O_WRONLY)
        os.dup2(devnull, sys.stdout.fileno())
        return 0


if __name__ == "__main__":
    raise SystemExit(main())
