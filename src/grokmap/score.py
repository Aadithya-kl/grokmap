"""Combine the blame scan with the ledger into per-line states and debt scores."""

from __future__ import annotations

from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from grokmap import gitutil
from grokmap.config import Config
from grokmap.ledger import Record
from grokmap.scan import Scan

HUMAN, UNDERSTOOD, FADING, SKIMMED, UNREAD = "human", "understood", "fading", "skimmed", "unread"
AI_STATES = (UNDERSTOOD, FADING, SKIMMED, UNREAD)
# how much each state of AI-written code counts toward comprehension debt
DEBT_WEIGHT = {HUMAN: 0.0, UNDERSTOOD: 0.0, FADING: 0.5, SKIMMED: 0.5, UNREAD: 1.0}
_RANK = {UNREAD: 0, SKIMMED: 1, FADING: 2, UNDERSTOOD: 3}


@dataclass
class Stats:
    lines: int = 0
    human: int = 0
    understood: int = 0
    fading: int = 0
    skimmed: int = 0
    unread: int = 0
    debt: float = 0.0
    tools: Counter = field(default_factory=Counter)
    people: Counter = field(default_factory=Counter)

    @property
    def ai(self) -> int:
        return self.understood + self.fading + self.skimmed + self.unread

    @property
    def debt_pct(self) -> float:
        return 100.0 * self.debt / self.lines if self.lines else 0.0

    @property
    def ai_pct(self) -> float:
        return 100.0 * self.ai / self.lines if self.lines else 0.0

    @property
    def understood_pct_of_ai(self) -> float:
        return 100.0 * self.understood / self.ai if self.ai else 100.0

    def add(self, other: Stats) -> None:
        for k in ("lines", "human", "understood", "fading", "skimmed", "unread"):
            setattr(self, k, getattr(self, k) + getattr(other, k))
        self.debt += other.debt
        self.tools.update(other.tools)
        self.people.update(other.people)

    def to_dict(self) -> dict:
        return {
            "lines": self.lines,
            "human": self.human,
            "ai": self.ai,
            "understood": self.understood,
            "fading": self.fading,
            "skimmed": self.skimmed,
            "unread": self.unread,
            "debt_lines": round(self.debt, 1),
            "debt_pct": round(self.debt_pct, 1),
            "ai_pct": round(self.ai_pct, 1),
            "tools": dict(self.tools.most_common()),
            "people": dict(self.people.most_common()),
        }


@dataclass
class LineState:
    lineno: int
    state: str
    tool: str | None
    sha: str


@dataclass
class Package:
    """One package of a monorepo, or (with no path) the files outside every package."""

    path: str | None
    stats: Stats = field(default_factory=Stats)
    files: list[str] = field(default_factory=list)
    riskiest: str | None = None  # the file with the most debt, if any has some

    def to_dict(self) -> dict:
        return {"path": self.path, **self.stats.to_dict(), "files": len(self.files), "riskiest_file": self.riskiest}


@dataclass
class Result:
    files: dict[str, Stats]
    line_states: dict[str, list[LineState]]
    total: Stats
    by_dir: dict[str, Stats]
    critical: Stats
    critical_files: list[str]
    packages: list[Package] = field(default_factory=list)  # empty unless the settings list packages; most debt first


def _record_state(rec: Record, cfg: Config, now: datetime) -> str:
    if rec.method == "review" or rec.score < cfg.pass_score:
        return SKIMMED
    if cfg.decay_days > 0 and now - rec.at > timedelta(days=cfg.decay_days):
        return FADING
    return UNDERSTOOD


class Matcher:
    """Which ledger records cover each line of one file, in file order.

    v2 records match on context keys, each recorded key covering one line (a multiset), so a
    record of 3 lines never covers more than 3. Legacy v1 records match a bare line hash, and only
    for lines committed no later than the record (`line_time`, a Unix time; None means not
    committed), so they can't cover a copy of a line that an agent adds afterwards.

    Records are looked up by the key (or hash) of the line being matched instead of scanning every
    record for every line: a file's ledger grows with each quiz, and this keeps matching linear in
    the lines actually covered rather than in lines times records.
    """

    def __init__(self, recs: list[tuple[str, Record]]):
        self.recs = recs
        self.left = [Counter(rec.keys) for _, rec in recs]
        self.at = [rec.at.timestamp() for _, rec in recs]
        # v2 records by the context keys they cover; v1 records by the line hashes they cover.
        # A record is listed once per distinct key/hash, so a key repeated inside one record is
        # still counted, and decremented, only once per matched line.
        self.by_key: dict[str, list[int]] = defaultdict(list)
        self.by_hash: dict[str, list[int]] = defaultdict(list)
        for i, (_, rec) in enumerate(recs):
            if rec.keys:
                for key in set(rec.keys):
                    self.by_key[key].append(i)
            else:
                for h in rec.hashes:
                    self.by_hash[h].append(i)

    def match(self, h: str, k: str, line_time: float | None) -> tuple[str, set[str]]:
        state, best, knowers = UNREAD, -1, set()
        for i in self.by_key.get(k, ()):
            if self.left[i][k] <= 0:
                continue
            self.left[i][k] -= 1
            rstate, rec = self.recs[i]
            if rstate in (UNDERSTOOD, FADING):
                knowers.add(rec.who)
            if _RANK[rstate] > best:
                best, state = _RANK[rstate], rstate
        for i in self.by_hash.get(h, ()):
            if line_time is None or line_time > self.at[i]:
                continue
            rstate, rec = self.recs[i]
            if rstate in (UNDERSTOOD, FADING):
                knowers.add(rec.who)
            if _RANK[rstate] > best:
                best, state = _RANK[rstate], rstate
        return state, knowers


def evaluate(scan: Scan, records: list[Record], cfg: Config, now: datetime | None = None) -> Result:
    now = now or datetime.now(UTC)
    by_path: dict[str, list[tuple[str, Record]]] = defaultdict(list)
    for rec in records:
        by_path[rec.path].append((_record_state(rec, cfg, now), rec))

    # understanding follows a file through renames, as blame does
    renamed = gitutil.former_paths(scan.root, scan.head) if by_path else {}
    files: dict[str, Stats] = {}
    line_states: dict[str, list[LineState]] = {}
    for path, fs in scan.files.items():
        st = Stats()
        states: list[LineState] = []
        matcher = Matcher(by_path.get(path, []) + [r for old in renamed.get(path, []) for r in by_path.get(old, [])])
        for ln in fs.lines:
            meta = scan.commits.get(ln.sha)
            tool = meta.tool if meta else None
            st.lines += 1
            if tool is None:
                state = HUMAN
                st.human += 1
            else:
                st.tools[tool] += 1
                state, knowers = matcher.match(ln.h, ln.k, meta.time if meta else None)
                st.people.update(cfg.person(k) for k in knowers)
                setattr(st, state, getattr(st, state) + 1)
            st.debt += DEBT_WEIGHT[state]
            states.append(LineState(ln.lineno, state, tool, ln.sha))
        files[path] = st
        line_states[path] = states

    total = Stats()
    by_dir: dict[str, Stats] = defaultdict(Stats)
    critical = Stats()
    critical_files = []
    for path, st in files.items():
        total.add(st)
        parts = path.split("/")
        for i in range(1, len(parts)):
            by_dir["/".join(parts[:i])].add(st)
        if cfg.is_critical(path):
            critical.add(st)
            critical_files.append(path)
    return Result(files, line_states, total, dict(by_dir), critical, sorted(critical_files), _packages(files, cfg))


def _packages(files: dict[str, Stats], cfg: Config) -> list[Package]:
    if not cfg.packages:
        return []
    found: dict[str | None, Package] = {}
    for path, st in files.items():
        name = cfg.package_of(path)
        package = found.setdefault(name, Package(name))
        package.stats.add(st)
        package.files.append(path)
        if st.debt > (files[package.riskiest].debt if package.riskiest else 0):
            package.riskiest = path
    return sorted(found.values(), key=lambda p: (p.path is None, -p.stats.debt, p.path))


def ranges(numbers: list[int], *, bridge_gaps: bool = True) -> list[tuple[int, int]]:
    """Collapse sorted line numbers into inclusive ranges, optionally bridging gaps of up to 2 lines."""
    out: list[tuple[int, int]] = []
    max_step = 3 if bridge_gaps else 1
    for n in sorted(numbers):
        if out and n - out[-1][1] <= max_step:
            out[-1] = (out[-1][0], n)
        else:
            out.append((n, n))
    return out
