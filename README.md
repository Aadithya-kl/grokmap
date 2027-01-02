<div align="center">

<img src="docs/logo.svg" alt="Grok-map logo" width="112">

# Grok-map

**Find the AI-written code nobody on your team understands, and pay it down one short quiz at a time.**

[![ci](https://github.com/Aadithya-kl/grokmap/actions/workflows/ci.yml/badge.svg)](https://github.com/Aadithya-kl/grokmap/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/grokmap-mcp?label=pypi&color=blue)](https://pypi.org/project/grokmap-mcp/)
[![VS Code](https://vsmarketplacebadges.dev/version-short/aadithya-kl.grokmap.svg?label=VS%20Code&color=0098FF)](https://marketplace.visualstudio.com/items?itemName=aadithya-kl.grokmap)
[![Open VSX](https://img.shields.io/open-vsx/v/aadithya-kl/grokmap?label=Open%20VSX&color=a60ee5)](https://open-vsx.org/extension/aadithya-kl/grokmap)
[![MCP Registry](https://img.shields.io/badge/MCP_Registry-io.github.Aadithya--kl%2Fgrokmap-6e56cf)](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.Aadithya-kl/grokmap)
[![Glama](https://glama.ai/mcp/servers/Aadithya-kl/grokmap/badges/score.svg)](https://glama.ai/mcp/servers/Aadithya-kl/grokmap)
[![Listed on mcpservers.org](https://mcpservers.org/badge.svg)](https://mcpservers.org/servers/aadithya-kl/grokmap)
[![OpenSSF Scorecard](https://api.scorecard.dev/projects/github.com/Aadithya-kl/grokmap/badge)](https://scorecard.dev/viewer/?uri=github.com/Aadithya-kl/grokmap)
![python](https://img.shields.io/badge/python-3.11%2B-blue)
![dependencies](https://img.shields.io/badge/dependencies-0-brightgreen)
![license](https://img.shields.io/badge/license-MIT-lightgrey)

**[▶ Live demo](https://aadithya-kl.github.io/grokmap/demo/)** · [Website](https://aadithya-kl.github.io/grokmap/) · [Study: how much of open source is AI-written?](https://aadithya-kl.github.io/grokmap/study/) · [Install](#install) · [Agent skill](#add-the-skill-to-your-coding-agent) · [MCP server](#mcp-server) · [VS Code](#vs-code-extension-a-dashboard-quizzes-and-the-gutter) · [CI and PR comments](#in-ci)

🌐 **English** · [简体中文](docs/i18n/README.zh-CN.md) · [繁體中文](docs/i18n/README.zh-TW.md) · [日本語](docs/i18n/README.ja.md) · [한국어](docs/i18n/README.ko.md) · [Español](docs/i18n/README.es.md) · [Português (Brasil)](docs/i18n/README.pt-BR.md) · [Deutsch](docs/i18n/README.de.md) · [Français](docs/i18n/README.fr.md) · [Русский](docs/i18n/README.ru.md) · [हिन्दी](docs/i18n/README.hi.md) · [தமிழ்](docs/i18n/README.ta.md) · [Tiếng Việt](docs/i18n/README.vi.md)

<img src="docs/demo.gif" alt="A coding agent calls Grok-map before editing a payments module, sees risk: very high because 35 AI-written lines were never verified, keeps the change small, quizzes the developer and records the result; in the editor the gutter turns from red to green" width="900">

</div>

---

Coding agents now write a large share of the code we ship. The tests pass, the diff looks clean, it gets merged. A month later something breaks at 2am, and nobody on the team can explain how that module works.

That gap has a name: **comprehension debt**, the difference between how much code is in your system and how much of it any person actually understands. It doesn't show up in linters, coverage or code review dashboards.

**Grok-map measures it.** It traces every line in your repo to the commit that wrote it, recognises commits made by AI agents (Claude Code, Copilot, Cursor, Codex, Aider, Devin, Gemini…), and checks them against a shared ledger of who has *shown* they understand that code. Then it draws you a map.

<p align="center">
<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/report-dark.png">
  <img src="docs/report-light.png" alt="Grok-map report: 39% comprehension debt, a bar of every line by who understands it, a weekly chart of who wrote the code, and a treemap of files colored by debt" width="820">
</picture>
</p>

```
$ grokmap status
Grok-map · shopcart @ c3088b29ff

  Comprehension debt   34.5%
  Lines scanned        255 in 12 files
  Written by AI        218 lines (85.5%)  — claude 141, copilot 56, cursor 21
    understood         83  (38%)
    fading             21
    skimmed            73
    nobody verified     41
  Critical paths       40.7% debt over 86 lines
  Understood by        alex@example.com (53), priya@example.com (51)

Riskiest files                                         lines      AI  unread    debt
src/shopcart/payments/client.py                           64      64      33     52%
src/shopcart/api/routes.py                                33      33       0     50%
src/shopcart/api/auth.py                                  23      23       0     50%

Pay it down: ask your coding agent to run `grokmap quiz <file>` and quiz you.
```

## How much of your code is AI-written?

Grok-map is built with Claude. Here is our own number: ![Grok-map's own comprehension debt](docs/grokmap-self-badge.svg) (from `grokmap badge` on this repository; every commit is listed as Claude's in [`.grokmap.toml`](.grokmap.toml) or carries a Claude trailer).

`grokmap status` answers that in seconds, and `grokmap trend` shows how it changed month by month. We ran it on 18 well-known open-source projects. In VS Code, 74% of commits from August to October 2026 carry a Copilot co-author trailer (73% of merged changes). Most recent commits in the [MCP reference servers](https://github.com/modelcontextprotocol/servers) carry a Claude trailer, but largely from one maintainer's unsquashed rewrite branch: per merged change it is about 41%. Read the [full study](https://aadithya-kl.github.io/grokmap/study/), including its limitations.

New to the idea? [What is comprehension debt, and how do you measure it?](https://aadithya-kl.github.io/grokmap/comprehension-debt/)

## How you pay it down: your agent quizzes you

Grok-map ships an **agent skill**. After your coding agent writes something substantial, it offers a two-minute quiz on exactly the lines you haven't shown you understand, grades you honestly, and records the result:

```text
you    > yes, quiz me before I commit
agent  > (runs: grokmap quiz --uncommitted)
         Q1 of 3. A charge request times out after the provider already took the money.
         What stops the retry from charging the customer twice?
you    > the idempotency key — it's a hash of order id and amount, so the retry reuses it
agent  > Correct (1/1). The provider sees the same Idempotency-Key and returns the first charge.
         Q2 of 3. A card is declined with HTTP 402. How many times do we call the API, and why?
you    > three times? because of the retry decorator
agent  > Not quite (0/1). 4xx errors are raised with retryable=False, and the decorator re-raises
         those immediately, so it's one call. Only 5xx and network errors are retried.
         ...
agent  > Score 0.67. Recorded (grokmap mark … --score 0.67 --method quiz).
         Worth rereading the error handling in charge() — that's where the retry rules live.
```

Understanding is tracked **per line**. If the agent later rewrites a line you were quizzed on, that line counts as new, not-yet-understood code again. Understanding older than 180 days shows as *fading*. Run `grokmap quiz --stale-only` to refresh only your fading lines, skipping unread, skimmed and recently verified code. With `decay_days = 0`, nothing fades.

## Install

```bash
pipx install grokmap        # or: pip install grokmap
```

Or try it on any repository without installing anything. `tour` reads git history only and writes nothing:

```bash
cd some-repo && uvx grokmap tour
```

Python 3.11+ and git. No other dependencies, no network calls, nothing leaves your machine.

### Add the skill to your coding agent

**Claude Code:**

```text
/plugin install grokmap --marketplace Aadithya-kl/grokmap
```

(or `/plugin marketplace add Aadithya-kl/grokmap`, then `/plugin install grokmap@grokmap`). The plugin starts the MCP server with `uvx`, so it needs [uv](https://docs.astral.sh/uv/).

**Any agent that reads `SKILL.md` files** (Codex, Cursor, Gemini CLI, OpenCode…):

```bash
npx skills add Aadithya-kl/grokmap
```

or copy [`skills/grokmap/`](skills/grokmap/SKILL.md) into your agent's skills folder.

Then just say **"quiz me on the payments module"**, or let the agent offer after it finishes a change.

See a [real quiz transcript from Gemini CLI using gemini-3-pro-preview (in Spanish)](docs/agents/gemini-cli.md).

<a id="mcp-server"></a>
### MCP server: let your agent check before it edits

The skill teaches the agent to quiz you. The MCP server goes further: before the agent changes code, it can ask **"does anyone on this team actually understand this?"** and be more careful when the answer is no.

```json
{
  "mcpServers": {
    "grokmap": { "command": "uvx", "args": ["grokmap-mcp"] }
  }
}
```

[![Install in VS Code](https://img.shields.io/badge/VS_Code-Install_grokmap-0098FF?logo=visualstudiocode&logoColor=white)](https://insiders.vscode.dev/redirect/mcp/install?name=grokmap&config=%7B%22command%22%3A%22uvx%22%2C%22args%22%3A%5B%22grokmap-mcp%22%5D%7D)
[![Add to Cursor](https://cursor.com/deeplink/mcp-install-dark.svg)](https://cursor.com/en/install-mcp?name=grokmap&config=eyJjb21tYW5kIjogInV2eCIsICJhcmdzIjogWyJncm9rbWFwLW1jcCJdfQ==)

New to these editors? Follow the [60-second copy-paste setup guide for Cursor and Windsurf](docs/agents/cursor-windsurf.md).

That block works in Cursor (`.cursor/mcp.json`), Windsurf, VS Code and most clients that start the server in your project folder. **Which repository it reads:** the folder the server starts in; if that isn't a git repository, the folder your client shares as a root (Cursor, VS Code and Claude Code do); or a `repo` path the agent passes, which must be inside one of those (add more with `--allow-repo PATH`). Claude Desktop can start servers in `/` without sharing a project folder, so give it one there: `"args": ["--directory", "/path/to/project", "grokmap-mcp"]` with `uvx`, or `"cwd": "/path/to/project"` where your client supports it. The first scan of a large repository can take a minute or more: the server starts it in the background, reports progress, and a tool that runs out of time says it is still scanning; asking again picks up where it left off. Elsewhere:

```bash
claude mcp add grokmap -- uvx grokmap-mcp                  # Claude Code (the plugin above already includes it)
codex mcp add grokmap -- uvx grokmap-mcp                   # Codex CLI
code --add-mcp '{"name":"grokmap","command":"uvx","args":["grokmap-mcp"]}'   # VS Code
```

Already installed Grok-map? `pip install "grokmap[mcp]"` and use `grokmap mcp` as the command instead. `grokmap-mcp --help` shows these options.

Prefer Docker? `docker build -t grokmap-mcp .` in this repo, then use `docker run -i --rm --user "$(id -u):$(id -g)" -v "$PWD:/repo" grokmap-mcp` as the command (`--user` runs it as you, so its cache in `.git/grokmap` stays yours).

| Tool | What the agent gets |
|---|---|
| `comprehension_risk` | For the files it's about to change: a risk level from *none* to *very high*, who understands them, and how to act (explain the change, keep the diff small, offer a quiz). |
| `repo_status` | Debt, AI share and the riskiest files. |
| `who_understands` | Who has shown they understand a file or folder, so it knows whom to ask. |
| `quiz_brief` | The exact lines you haven't shown you understand, plus grading rules. |
| `record_understanding` | Records a quiz, explanation, review or pairing result in the shared ledger. A quiz or explanation needs the `quiz_id` from `quiz_brief` and covers only that brief's lines; clients that support it ask the person to confirm. The only tool that writes. |
| `pr_comprehension` | The AI-written lines a branch adds and how many are understood. |
| `grokmap_diff` | Compare HEAD with `main` or another local base and optionally check unverified AI line limits before opening a PR. |
| `ai_trend` | How much of the code added each week or month each agent wrote. |

For example, call `grokmap_diff` with `{"base":"main","max_unread":20,"max_unread_critical":0}`.
The result includes `passed: true` if the branch adds at most 20 unverified AI lines and none on critical paths.
Without limits, `passed` is omitted. A shallow clone can report counts but cannot check limits.

[![Grok-map MCP server – quality and maintenance score on Glama](https://glama.ai/mcp/servers/Aadithya-kl/grokmap/badges/card.svg)](https://glama.ai/mcp/servers/Aadithya-kl/grokmap)

Plus a `quiz_me` prompt. Every tool returns structured results with a published output schema, so agents read fields instead of parsing text. Everything runs locally on your git history: no network calls, no API keys. Find it in the [official MCP Registry](https://registry.modelcontextprotocol.io/v0/servers?search=io.github.Aadithya-kl/grokmap) (`io.github.Aadithya-kl/grokmap`), on [Glama](https://glama.ai/mcp/servers/Aadithya-kl/grokmap) and [mcpservers.org](https://mcpservers.org/servers/aadithya-kl/grokmap).

<a id="vs-code-extension"></a>
### VS Code extension: a dashboard, quizzes and the gutter

The [Grok-map extension](editors/vscode) adds a **Grok-map panel** to the sidebar, which can also open as an editor tab:
- **Repositories:** pick any repository without opening it as a folder.
- **Dashboard:** how much of the AI-written code anyone understands, and the files that need attention.
- **Quizzes:** take one right there. Questions are written and graded by the AI model you already have in VS Code (such as Copilot), and the result goes straight into the ledger.
- **This branch:** the AI-written lines your branch adds that you haven't checked, with **Quiz me before I push**.
- **Files or folders, code only:** see which areas nobody understands, with tests, docs and data left out by default. Hover a row to quiz, mark as reviewed, or ignore it.
- **Progress and critical paths:** what you and the team checked this week, the understood-% trend, and critical folders shown and quizzed first.
- **Hand-off:** with no model, one click passes the quiz to Claude Code, Copilot Chat, Kilo Code, Cline, Roo Code or Cursor.
- **Your language:** the panel, the gutter and the quiz questions come in English, Chinese (simplified and traditional), Japanese, Korean, Spanish, Portuguese, German, French, Russian, Hindi or Tamil. It follows VS Code, or pick one in ⚙ Settings.

![The Grok-map panel in VS Code](docs/vscode-panel.png)

In the editor margin, every AI-written line is coloured: **red** where nobody has verified it, **orange** where it was only skimmed, **yellow** where understanding is fading, **green** where someone has shown they understand it. Hover a block to see which agent wrote it, in which commit, and who understands it. The status bar shows the file's debt. It follows your edits as you type, and works in VS Code, Cursor, Windsurf and VSCodium.

[![VS Code Marketplace](https://vsmarketplacebadges.dev/version-short/aadithya-kl.grokmap.svg?label=VS%20Code%20Marketplace&color=0098FF)](https://marketplace.visualstudio.com/items?itemName=aadithya-kl.grokmap)
[![Installs](https://vsmarketplacebadges.dev/installs-short/aadithya-kl.grokmap.svg?label=installs&color=0098FF)](https://marketplace.visualstudio.com/items?itemName=aadithya-kl.grokmap)

Search **Grok-map** in the Extensions panel and click **Install**, or run `code --install-extension aadithya-kl.grokmap`. It needs the CLI on your PATH (`pip install grokmap`), or set `grokmap.command` to `uvx grokmap`. **Cursor, Windsurf and VSCodium** install it the same way, from [Open VSX](https://open-vsx.org/extension/aadithya-kl/grokmap).

[![Open VSX](https://img.shields.io/open-vsx/v/aadithya-kl/grokmap?label=Open%20VSX&color=a60ee5)](https://open-vsx.org/extension/aadithya-kl/grokmap)
[![Open VSX downloads](https://img.shields.io/open-vsx/dt/aadithya-kl/grokmap?label=downloads&color=a60ee5)](https://open-vsx.org/extension/aadithya-kl/grokmap)

#### VS Code commands

All commands live under the **Grok-map** category in the Command Palette:

| Command | Title |
|---|---|
| grokmap.openPanel | Open panel |
| grokmap.openPanelInEditor | Open in editor tab |
| grokmap.chooseRepo | Switch repository… |
| grokmap.closeRepo | Close repository |
| grokmap.refreshPanel | Refresh panel |
| grokmap.quizNobodyChecked | Quiz me on code nobody verified |
| grokmap.installCli | Install the Grok-map command-line tool |
| grokmap.welcome | Get started |
| grokmap.quiz | Quiz me on this file |
| grokmap.quizBrief | Copy a quiz brief for my AI assistant |
| grokmap.who | Who understands this file? |
| grokmap.toggle | Toggle gutter colours |
| grokmap.refresh | Refresh gutter |

#### VS Code settings

| Setting | Default | Description |
|---|---|---|
| grokmap.enabled | 	rue | Show Grok-map colours in the gutter. |
| grokmap.command | grokmap | Command that runs Grok-map (e.g. uvx grokmap or a full path). Set in user settings (machine scope). |
| grokmap.tintLines | alse | Also tint the background of AI-written lines, not just the gutter. |
| grokmap.statusBar | 	rue | Show the file's comprehension debt in the status bar. |
| grokmap.language | uto | Language for the panel, quizzes and gutter (uto follows VS Code). Supports en, zh-cn, zh-tw, ja, ko, es, pt-br, de, r, 
u, hi, 	a, i, 	r, pl, 
l, it. |

### Neovim

[grokmap.nvim](editors/nvim) colours the sign column the same way, with `:GrokmapHover` (who wrote this line, who understands it), `:GrokmapQuiz`, and a statusline component. See [its README](editors/nvim/README.md) for lazy.nvim setup.

### JetBrains IDEs

The [Grok-map plugin](editors/jetbrains) for IntelliJ IDEA, PyCharm, WebStorm, GoLand and the other JetBrains IDEs (2025.3 or newer) colours the gutter by who understands each AI-written line, follows unsaved edits, adds a **Grok-map** tool window with the riskiest files, and **Tools > Grok-map > Quiz Me on This File** writes the quiz brief for your coding agent. It needs the CLI (`pipx install grokmap`). Until it is on the JetBrains Marketplace, install the zip from the [latest release](https://github.com/Aadithya-kl/grokmap/releases/latest) with *Settings > Plugins > ⚙ > Install Plugin from Disk*.

## Quick start

```bash
cd your-repo
grokmap tour              # a first look: no setup, writes nothing
grokmap init --ci         # .grokmap.toml + ledger + a merge rule + a GitHub workflow
grokmap status            # the numbers
grokmap report --open     # the interactive heatmap
grokmap hook install --trailer   # tag commits your coding agent makes, so none are missed
```

Commit `.grokmap/ledger.jsonl` so your whole team shares one map. It's one JSON object per line with a `merge=union` git rule, so merges don't conflict.

## Commands

| Command | What it does |
|---|---|
| `grokmap tour` | A first look at any repository in one command: how much AI wrote, how much anyone understands, where to start, and a quiz to try. Writes nothing. `--json` for scripts. |
| `grokmap status [--critical-only] [--author NAME_OR_EMAIL]` | Debt, AI share, who understands what, riskiest files. `--critical-only` scopes the report to critical paths. `--author` filters the file list by who understands the code. `--json` and `--markdown` for scripts and PR comments. |
| `grokmap report [-o file] [--open]` | Self-contained HTML heatmap: a zoomable treemap, hover details, filterable file table, light and dark themes. |
| `grokmap quiz [paths] [--stale-only] [--uncommitted \| --staged \| --diff main]` | A quiz brief for your agent: the exact lines you haven't shown you understand, plus grading rules. `--level hard` for tougher questions and stricter grading. |
| `grokmap mark <files…> --score 0.8 [--method quiz\|explain\|review\|pair]` | Record understanding. `quiz` and `explain` are graded; `review` (they read it) always counts as skimmed; `pair` means you worked through the code together. `path:10-40` or `--lines` for line ranges, folders expand to their files. |
| `grokmap diff [--base origin/main]` | The AI-written lines a branch adds and how many are understood. `--markdown` for a PR comment, `--max-unread N` (or `--max-unread-critical N`, for critical paths only) to gate merges. `--max-new-debt 20` exits 1 when the added lines carry more than 20% comprehension debt, whatever the rest of the repository looks like; `--json` then includes `ok` and `limit`. |
| `grokmap trend [--since DATE] [--until DATE] [--by week\|month] [--commits [--first-parent]]` | How much of the code added over time was written by each agent; `--commits` counts commits instead of lines, `--first-parent` each merged change once. |
| `grokmap who <path>` | Who understands the AI-written code in a file or folder, and whether its owners have checked it. |
| `grokmap digest [--days 7]` | What changed this week: new AI-written code, what the team checked, the understood-% trend, and what's still unverified (with owners). Markdown for a team update. |
| `grokmap check [--max-debt 40] [--critical \| --per-package]` | Exits 1 above the limit. For CI. `--per-package` checks each package of a monorepo and names those above it. On a shallow clone it exits 2 instead of guessing (`--allow-shallow` to check anyway; `diff --max-unread`, `diff --max-new-debt` and `badge` do the same). |
| `grokmap verify-ledger` | Exits 1 if `.grokmap/ledger.jsonl` has damaged lines, such as merge leftovers or cut-off records, and names each one. For CI. `--json` for scripts. |
| `grokmap badge` | An SVG badge for your README: ![comprehension debt badge](docs/badge-example.svg) (`--json` for a shields.io endpoint). |
| `grokmap init [--ci]` | Adds config, ledger and `.gitattributes`; `--ci` also adds a GitHub workflow (PR comments, badge, weekly digest). |
| `grokmap lines FILE` | Per-line states for one file, as an editor sees it (`--json`, `--stdin` for unsaved text). Used by the VS Code extension. |
| `grokmap hook install` | Pre-push reminder when you push AI-written lines nobody has verified (`--block` to stop the push instead). |
| `grokmap hook install --trailer` | Adds `Assisted-by: <agent>` to commits your coding agent makes (Claude Code is detected automatically; for others set `GROKMAP_AGENT`), so detection never misses them. Never blocks a commit. |
| `grokmap ignore PATH…` | Leave files or folders out of Grok-map (adds them to `exclude` in `.grokmap.toml`; `--remove` undoes it). |
| `grokmap critical PATH…` | Mark files or folders as critical paths: listed first, with their own quiz (`quiz --critical`). `--remove` undoes it. |
| `grokmap progress` | Lines you and the team checked this week, your streak, and how much of today's AI code was understood at the end of each past week. `--json` for scripts. |
| `grokmap config` | Show the settings; `grokmap config set pass_score 0.8` (or `decay_days`, `max_debt`) changes one in `.grokmap.toml`. |
| `grokmap mcp` | Runs the MCP server over stdio (needs `grokmap[mcp]`). |

For example, `grokmap status --author dana@example.com` lists files where Dana has shown understanding of at least one current AI-written line. The filter matches the recorded name or email case-insensitively. In pseudonymous mode, it uses the same lowercase spelling as the ledger’s pseudonym generator. Summary totals still describe the whole repository.

Use `grokmap status --critical-only` to limit the file list and totals to paths marked critical. Add `--author` to narrow the list further while keeping totals for all critical files. When no paths match, JSON and CSV remain usable and the explanation goes to stderr.

## In CI

`grokmap init --ci` writes this workflow for you (`.github/workflows/grokmap.yml`):

```yaml
name: grokmap
on:
  pull_request:
  push:
    branches: [main]
  schedule:
    - cron: "23 6 * * 1"     # Monday digest
permissions:
  contents: read
jobs:
  grokmap:
    runs-on: ubuntu-latest
    permissions:
      contents: write        # the badge branch (pushes to main only)
      pull-requests: write   # the PR comment
      issues: write          # the weekly digest issue
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0          # blame needs full history
          persist-credentials: false
      - uses: Aadithya-kl/grokmap@v0   # or pin a commit SHA
        with:
          badge: ${{ github.event_name == 'push' }}
          digest: ${{ github.event_name == 'schedule' }}
          # max-unread-critical: 0   # fail a PR that adds unverified AI code on a critical path
          # max-unread: 200          # fail a PR that adds more than 200 unverified AI lines
          # max-debt: 40             # fail when the repository is above 40% debt
```

- **Pull requests:** one comment, kept up to date, with the AI-written lines the PR adds, how many anyone understands, which are on critical paths, and the owners to ask.
- **Pushes to main:** refreshes a README badge on the `grokmap-badge` branch. Add it to your README with
  `[![comprehension debt](https://raw.githubusercontent.com/OWNER/REPO/grokmap-badge/grokmap-badge.svg)](https://github.com/Aadithya-kl/grokmap)`
- **Mondays:** a digest comment on a "Grok-map weekly digest" issue: new AI code, what the team checked, the trend, and what's still unverified. Close the issue to stop it.

### PR-only workflow

If you only want pull-request diff comments (without the badge branch or weekly digest issue), save this as `.github/workflows/grokmap.yml`:

```yaml
name: grokmap

on:
  pull_request:

permissions:
  contents: read
  pull-requests: write

jobs:
  grokmap:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 0          # git blame needs full history
          persist-credentials: false

      - id: grokmap
        uses: Aadithya-kl/grokmap@v0   # or pin a commit SHA
        with:
          comment: true           # post and update one PR summary comment (default)
          report: true            # upload HTML heatmap artifact (default)
          # max-unread-critical: 0   # fail if the PR adds unverified AI lines on critical paths
          # max-unread: 200          # fail if the PR adds more than 200 unverified AI lines
          # max-debt: 40             # fail if total comprehension debt exceeds 40%
          # critical: true           # apply max-debt only to critical paths in .grokmap.toml
          # working-directory: "."   # subfolder if actions/checkout used path:
```

The action also exposes `steps.grokmap.outputs.debt` (comprehension debt %) and `steps.grokmap.outputs.ai-lines` (AI-written lines at `HEAD`) for later steps in the same job.

### GitLab CI

Copy the job in [`ci/gitlab-ci.yml`](ci/gitlab-ci.yml) into your `.gitlab-ci.yml`. It runs on merge requests and on your default branch, prints the summary in the job log and keeps the HTML heatmap as an artifact. On merge requests it also prints the AI-written lines the change adds, compared with the target branch.

- **Full history:** the job sets `GIT_DEPTH: "0"`. GitLab clones only the latest commits by default, and blame needs all of them.
- **A note on the merge request:** add a masked CI/CD variable `GROKMAP_GITLAB_TOKEN` with a project access token (Reporter role, `api` scope). The job then posts one note and keeps it up to date. Don't mark the variable as protected, or merge requests from unprotected branches don't get it. Anyone who can push a branch can use the token in a job.
- **Limits:** everything is report-only until you uncomment one of the last lines of the script. Settings and ledger come from the target branch, as in the Action. The job itself comes from the merge request's own `.gitlab-ci.yml`, so a change to that file needs a review.
- **Merge requests from forks** run in the fork, without your token, so they get no note. The job fetches the target branch from your project, which works when your project is public.

### Troubleshooting FAQ

- **Why does `grokmap` warn about a shallow clone in CI?**
  GitHub Actions defaults to `fetch-depth: 1`, which stops `git blame` at the latest commit so authorship is incomplete. Use full history in `actions/checkout`:
  ```yaml
  - uses: actions/checkout@v7
    with:
      fetch-depth: 0
  ```
- **How are git submodules and binary files handled?**
  Grok-map only scans tracked text source files in the repository itself; binary files and git submodule contents are not blamed line-by-line. Run `grokmap` inside a submodule directory if you want to measure it separately.
- **How do I exclude vendor or generated folders?**
  Add ignore patterns in `.grokmap.toml` with the CLI:
  ```bash
  grokmap ignore "vendor/**" "dist/**" "*.generated.*"
  ```

## Pre-commit hook

Add `grokmap` to your `.pre-commit-config.yaml` to run `grokmap check` automatically:

```yaml
repos:
  - repo: https://github.com/Aadithya-kl/grokmap
    rev: v0.1.0  # or a specific tag / commit SHA
    hooks:
      - id: grokmap-check
```


Everything is report-only until you set a limit.

On every pull request it posts **one comment** (and keeps it up to date) like this:

> ### Grok-map: comprehension check
>
> This change adds **5 AI-written lines** (claude 5) and 1 human-written line. **4 of the AI lines (80%)** have been understood by someone on the team.
>
> | File | AI lines | Understood | Not verified |
> |---|---:|---:|---:|
> | `src/shopcart/pricing.py` | 1 | 0 | 1 |
> | `src/shopcart/loyalty.py` | 4 | 4 | 0 |
>
> Before merging, the author can ask their coding agent to run `grokmap quiz --diff origin/main` for a 2-minute quiz on the unverified lines.

It also writes the repo summary to the job page, uploads the heatmap as an artifact, caches blame results between runs, and exposes `debt` and `ai-lines` as outputs. Everything is report-only unless you set a limit. Other inputs: `critical: true` makes `max-debt` apply only to the critical paths in `.grokmap.toml`; `working-directory` runs it in a folder of the workspace (for example when `actions/checkout` used `path:`); `comment: false` turns the comment off.

- **What a pull request can't change:** on pull requests the Action reads `.grokmap.toml` and the ledger from the **base branch**, so a PR can't pass its own gate by adding ledger lines or excluding files. Ledger records the PR adds are listed separately in the comment, under "Self-reported in this PR", with who committed them; they count once merged.
- **The gate is advisory unless you protect the ledger.** Anyone who can merge to the base branch can write any ledger record. To make `max-debt` / `max-unread` a real gate, require reviews for `.grokmap/` with a CODEOWNERS entry and a branch rule.
- **Pull requests from forks** get no comment (their token is read-only); the table is in the job summary instead.
- **Shallow clones:** use `fetch-depth: 0`. On a shallow clone the limits refuse to decide instead of passing on partial numbers.

## How it works

1. **Attribution.** For every tracked text file, `git blame -w` maps each line at `HEAD` to the commit that last changed it. Blank lines and lone brackets are ignored. Attribution is last-touch: whoever changed a line last, as git blame sees it. A person's formatting commit over AI code makes those lines theirs, and an agent's rename in human code makes them AI-written. List such commits in `.git-blame-ignore-revs` (Grok-map reads it, as GitHub does) or in `ignore_commits = ["3f2a9c1"]` in `.grokmap.toml`. In a shallow clone, lines older than the clone's history count as unknown, and Grok-map warns that the numbers are incomplete.
2. **AI detection.** A commit counts as AI-written only when it carries evidence the tools themselves leave behind:

   Co-authors are matched on an agent's own identity (its noreply email or bot account), never on a first name, so `Co-authored-by: Claude Dupont <claude@example.fr>` or `Jules Verne` count as people.

   | Agent | Exact formats recognised (example) |
   |---|---|
   | Claude / Claude Code | `Co-Authored-By: Claude <noreply@anthropic.com>` (also `Claude Opus 5.5 <…>` and other model names), `🤖 Generated with [Claude Code]` / `_Generated by [Claude Code]_`, `Claude-Session:`, `Assisted-by: Claude`, `claude[bot]` as author |
   | GitHub Copilot | author or co-author `Copilot <198982749+Copilot@users.noreply.github.com>`, `copilot-swe-agent`, `copilot@github.com`, `Copilot-Session:`, `(Written by Copilot)`, `Assisted-by: Copilot` |
   | Cursor | `cursoragent@cursor.com` as author or co-author |
   | OpenAI Codex | `chatgpt-codex-connector[bot]`, `codex[bot]`, co-author `<noreply@openai.com>` or `<codex@openai.com>`, `Assisted-by: Codex` |
   | opencode | `opencode-agent[bot]`, `opencodejr[bot]`, `opencode <opencode@sst.dev>` |
   | Amp | `Co-authored-by: Amp <amp@ampcode.com>` |
   | OpenHands | `openhands[bot]`, `openhands-agent[bot]`, `openhands <openhands@all-hands.dev>` |
   | Cline | `Co-authored-by: Cline Agent <cline-agent@users.noreply.github.com>`, `Generated with [Cline]` |
   | Roo Code | `Co-authored-by: Roo Code <roo-code@users.noreply.github.com>`, `Generated with [Roo Code]` |
   | Zed | `zed-agent@users.noreply.github.com` as author or co-author |
   | Aider | `aider:` message prefix, `(aider)` author suffix, co-author `<noreply@aider.chat>` |
   | Charm Crush | `crush@charm.land` as author or co-author |
   | Devin | `devin-ai-integration[bot]` as author or co-author |
   | Gemini / Jules | `google-labs-jules[bot]`, `gemini-code-assist[bot]`; `Co-authored-by: Gemini <…>` (co-author trailer only) |
   | Amazon Q | `amazon-q-developer[bot]`; `Co-authored-by: Amazon Q` (co-author trailer only) |
   | Windsurf | `windsurf[bot]`; `Co-authored-by: Windsurf` or `Codeium` (co-author trailer only) |
   | Any | `AI-Assisted:` / `AI-Generated:` with any value except `no`, `none`, `false` or `0` |
   | Your own | any regex in `[grokmap.ai_patterns]`, or specific commits in `[grokmap.ai_commits]` |

   **Squash merges:** a squash commit keeps the co-author trailers of the commits in it, so one agent trailer anywhere in a pull request makes the whole squashed pull request count as AI-written, including lines a person wrote. For accurate numbers, rebase-merge (or merge) instead, or analyse the branch before it's squashed.
3. **Understanding.** Each ledger record stores a short key for every line a person was quizzed on, made from the line and the lines around it. A line is *understood* when someone passed a quiz on it and neither it nor its neighbours have changed since (whitespace aside), so an edit, or an identical line added somewhere else later, needs checking again. It is *skimmed* for a low score or a `review`, *fading* when the pass is older than `decay_days`.
4. **Debt** = unread AI lines + ½ × (skimmed + fading) AI lines, divided by all meaningful lines. Human-written code counts as zero debt, so a repository that's mostly human has low debt even if nobody has verified its AI code; `status` also shows the plainer number, the share of AI-written lines someone has understood.

`grokmap trend` uses `git log --numstat` with the same detection, so you can see when AI started writing most of your code. Lines count in the week or month (UTC) of their author date, so rebased work keeps its original date. Results are cached in git's directory, and later runs read only the new commits.

For a sprint or release window, run `grokmap trend --since 2026-10-01 --until 2026-12-31`.
Either bound can be omitted. Both dates are inclusive (UTC), so a partial week or month counts
only changes inside the range. With `--commits --first-parent`, a merged branch counts on the
merge's author date. Relative starts such as `--since "6 months ago"` still work.

Blame results are cached per file in git's own directory (`.git/grokmap/`), checked against history on every run. Measured on [fastapi](https://github.com/fastapi/fastapi) (2,855 scanned files, 236,000 lines, 8,187 commits) on a 2-core Xeon cloud VM: the first `grokmap status` took 65 s, later runs about 1 s. First scans scale with cores (`GROKMAP_JOBS`), are saved as they go, and `report` and `trend` take longer.

## Configuration

`.grokmap.toml` (or `[tool.grokmap]` in `pyproject.toml`):

```toml
[grokmap]
pass_score = 0.7        # quiz score that counts as understood
decay_days = 180        # 0 = understanding never fades
max_debt = 40           # default limit for `grokmap check`
exclude = ["docs/**", "examples/**"]
critical = ["src/payments/**", "src/auth/**"]
packages = ["packages/*", "apps/*"]   # the packages of a monorepo, see below
ignore_commits = ["3f2a9c1"]   # formatting commits blame should look past
people = "pseudonymous"        # show person-1a2b3c instead of emails (the ledger keeps emails)

[grokmap.ai_patterns]
internal-bot = "^co-authored-by:.*internal-bot"
render-farm = "author:render-farm"

[grokmap.ai_commits]
"3f2a9c1" = "claude"    # before your team added trailers

[grokmap.owners]        # who should understand each area; without it, CODEOWNERS is used
"src/payments/**" = ["priya@example.com"]
```

Lock files, build output, vendored code, minified files, media and binaries are skipped by default. Globs work like `.gitignore` paths with a slash: `docs/**` is the top-level `docs` folder, `**/docs/**` is a `docs` folder at any depth, and a pattern with no slash (`*.lock`) matches file names anywhere. `grokmap status` says how many files were left out. Every setting is checked when it's read: a typo or an impossible value is an error, not silently ignored.

### Monorepos

`packages` lists the folders that are packages. A glob names a folder from the top of the repository, so `packages/*` is each folder in `packages` and `backend` is the top-level `backend`. A file counts in the innermost package it is in. `packages/**` is an error, since every folder below would be a package: list each level, such as `packages/*` and `packages/*/plugins/*`.

- `grokmap status` prints a row for each package (lines, AI share, debt, riskiest file) and one for the code outside every package. `--json` has them under `packages`.
- The report has a "By package" table, and its treemap starts at the packages.
- `grokmap check --per-package` fails if any package is above the limit. It doesn't check the code outside every package; plain `grokmap check` covers the whole repository. It exits 2 if no file is in a package.

## FAQ

**Is this surveillance?** No. Grok-map measures *code*, not people. Nobody is quizzed unless they ask, the ledger only holds what people chose to record, and the main number is about the codebase. If your team would use it to rank people, don't adopt it.

**What does it store about people?** The ledger holds, per record, who answered (an email by default), the score, the method, the time and which lines. Status, `who` and the MCP tools show per-person counts; the report names who understands each file but only adds a per-person table with `grokmap report --by-person`; the panel shows your own weekly streak, and low scores are recorded too (they count as skimmed). With `people = "pseudonymous"` every result shows a stable pseudonym per repository instead of emails; the ledger itself is unchanged. **To erase someone:** remove their lines from `.grokmap/ledger.jsonl` and commit that. Git history, and union merges from branches made before the removal, still hold the old lines; rewriting history is the only way to remove those.

**What about AI code pasted from a chat window?** Grok-map can't see it, so it counts as human-written. Detection is deliberately conservative: it only flags commits with real evidence and never guesses from code style. Adding an `AI-Assisted:` trailer (or your own pattern) fixes this going forward.

**Can I game it?** You can mark code as understood without a quiz, the same way you can approve a PR without reading it. The point is an honest map for your own team, and the skill is written to never record a score the person didn't earn.

**Does the quiz send my code anywhere?** Grok-map itself makes no network calls. Your coding agent reads the brief like any other file it already works with.

## Why "Grok-map"?

To *grok* is to understand something so thoroughly it becomes part of you. This is a map of what your team groks.

## Roadmap

Ideas the project wants help with are tracked as [issues](https://github.com/Aadithya-kl/grokmap/issues). The [good first issues](https://github.com/Aadithya-kl/grokmap/issues?q=is%3Aissue+is%3Aopen+label%3A%22good+first+issue%22) are small and well scoped. The biggest ones: detection for more agents, and following understanding through files that are split or merged (renames already work).

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). The short version:

```bash
git clone https://github.com/Aadithya-kl/grokmap && cd grokmap
python -m venv .venv && . .venv/bin/activate && pip install -e ".[dev]"
pytest && ruff check src tests
python scripts/make_demo.py /tmp/grokmap-demo && grokmap -C /tmp/grokmap-demo report --open
```

Most useful contributions: detection signatures for more agents (with a real example commit), and reports of false positives.

## License

MIT
