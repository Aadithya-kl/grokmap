# Changelog

## Unreleased

### Fixed

- In pseudonymous mode, mask code owners and the reviewers and commit authors listed in self-reported PR changes.
- A record whose note contains a Unicode line break (U+2028, U+2029 or U+0085) is no longer skipped as malformed.

### Added

- `grokmap diff --max-new-debt PCT` exits 1 when the lines a branch adds carry more comprehension debt than that, without counting the debt already in the repository. `diff --json` has `debt_pct`, and with the flag `ok` and `limit`.
- `grokmap quiz --stale-only` targets only lines where the selected person’s understanding is fading.
- `grokmap progress --format {text,md,csv,json}` exports the weekly progress table as Markdown or CSV; the existing text and `--json` output are unchanged.
- MCP: `grokmap_diff` compares a branch with a local base and optionally checks total and critical-path unverified AI line limits.
- `grokmap status --critical-only` limits file lists and summary totals to the configured critical paths.
- `grokmap trend --until YYYY-MM-DD` sets an inclusive UTC end date, optionally paired with `--since`.
- Docs: add minimal copy-pasteable PR-only GitHub Actions workflow under `## In CI` in `README.md`.
- `ci/gitlab-ci.yml`: a GitLab CI job with the summary, the HTML report as an artifact and, on merge requests, the AI-written lines the change adds, also as a note when a token is set. The README's CI section describes it.

### Added

- Monorepos: `packages = ["packages/*"]` in the settings gives `grokmap status` a row for each package, and the report a "By package" table and a treemap that starts at the packages. `grokmap check --per-package` fails if any package is above the limit.
- `grokmap verify-ledger [--json]` checks the ledger for damaged lines, prints the number and the problem of each, and exits 1 if there are any.
- `grokmap tour --json` prints the tour's totals and the files to start with as JSON, including `schema_version`. It still writes nothing.
- `grokmap config reset KEY` restores a scalar setting (`pass_score`, `decay_days`, or `max_debt`) to its default value.
- `grokmap status --sort {debt,lines,ai,name}` sorts the file list by debt (default), lines, AI lines, or path name.
- `grokmap status --author NAME_OR_EMAIL` filters file lists by recorded understanding.
- `Report:` add clickable column sorting to the HTML report file table
- `Report:` add a 'Copy Markdown summary' button to the HTML report
- `Report:` press `/` to focus the file filter and Escape to clear it.
- `Report:` filter the HTML report file table to critical paths only.
- `grokmap badge` accepts `-o FILE` / `--out FILE` to write the SVG badge or JSON endpoint to a chosen path.
- `grokmap critical --json` and `grokmap ignore --json` report the updated paths, schema version and whether `--remove` was used.
- `grokmap badge --style flat-square` draws square corners. The default stays rounded. Custom labels containing double quotes now produce valid SVG.
- `grokmap check --quiet` (or `-q`) suppresses stdout, including JSON, while keeping exit codes and stderr diagnostics.
- `--json` flag for `grokmap check` and `grokmap who`, emitting structured JSON with `schema_version` while preserving `check` exit codes.
- **CLI:** `grokmap --no-color` and the `NO_COLOR` environment variable disable ANSI color codes in terminal output (JSON output is unchanged).
- **VS Code extension:** Vietnamese (`vi`) translation.
- **VS Code extension:** Turkish (`tr`) translation.
- **VS Code extension:** Polish (`pl`) translation.
- **VS Code extension:** Dutch (`nl`) translation.
- **VS Code extension:** Italian (`it`) translation.

### Changed

- `grokmap status --top 0` now lists all files with comprehension debt (in both plain and `--markdown` output) instead of returning an empty table, and negative `--top` values exit with code 2.
- Cold scans read Git blame metadata once per commit per file instead of once per line.

## [0.8.3] - 2026-12-05

### Changed

- **JetBrains plugin:** no deprecated or experimental IntelliJ API usages left (the Plugin Verifier reported 5 and 6 for 0.8.2). The tool window factory is a Java class, and the gutter reads the editor text without the deprecated `ReadAction.compute`.
- **Wording:** `grokmap check`, the `status` file table and one MCP field description said "unread"; they now say "unverified" like the rest. JSON keys are unchanged.

## [0.8.2] - 2026-12-05

### Added

- **JetBrains plugin** (`editors/jetbrains`, IntelliJ-based IDEs 2025.3 and newer): gutter colours for AI-written lines that follow unsaved edits, with a tooltip naming the agent, the commit and who understands the code; a Grok-map tool window with the repository's debt and riskiest files; and *Quiz Me on This File*, which writes the quiz brief for your coding agent. CI runs its tests and the JetBrains Plugin Verifier; each release attaches the zip, and publishes it to the JetBrains Marketplace once a token is configured.
- Python 3.15 is tested in CI and listed as supported. The Docker image runs on `python:3.15-slim`.
- A Gemini CLI quiz transcript in `docs/agents/` (thanks @jonhsmi).

### Changed

- The Action's description is shorter, so it can be listed on the GitHub Marketplace.
- The extension's release workflow waits for PyPI by retrying `pip install` itself.
- The extension is published to Open VSX with Trusted Publishing (no token); the old token is only a fallback.
- ESLint 10 for the VS Code extension. Dependabot no longer proposes updates that can't work (`@types/vscode` past the engine, `@types/node` past Node 20, TypeScript 7).

## [0.8.1] - 2026-12-05

Loose ends from the 0.8.0 review: one word for unverified code, a report that doesn't rank people by default, a reproducible Action install, and lighter media.

### Changed

- **Wording:** code nobody has shown they understand is now "not verified" / "unverified" everywhere (CLI, PR comment, report, digest, hook, MCP descriptions, VS Code, Neovim, skills). JSON keys and flags (`unread`, `--max-unread`) are unchanged.
- **Report:** the per-person table is off by default; `grokmap report --by-person` adds it back. Who understands each file is still shown per file.
- **Action:** one `status` scan feeds both the job summary and the outputs, and the build backend is installed from a hash-locked file (`--require-hashes`).
- **Site:** the demo is a 250 KB video with a poster (it stays still under reduced motion) instead of a 760 KB GIF, and the VS Code screenshot is served as WebP.
- **Docker:** the base image is pinned by digest.
- **Packaging:** README images on PyPI and the VS Code Marketplace point at the release tag instead of `main`.

### Added

- `grokmap status --json-out FILE` writes the `--json` document from the same scan as the summary.
- The Claude Code plugin has an icon and documentation/support links.
- A smoke test that starts a real VS Code with the extension (CI, under xvfb).

## [0.8.0] - 2026-12-05

The ledger now means what it says: a result can only be recorded for code someone was actually quizzed on, by a person, for the lines they saw. Scans follow history, detection matches agents rather than first names, CI gates use the base branch's ledger, and there are new team features.

### Added

- **`grokmap tour`**: a one-command look at a repository you don't know: how much is AI-written, by which agents, where the unchecked code is, and what to read first. It writes nothing.
- **`grokmap digest`**: what changed this week (new AI-written code, what the team checked, the understood share, what's still unchecked and who owns it), as Markdown for a team update.
- **Owners**: `[grokmap.owners]` maps paths to people; `who`, `status --json`, the digest and the MCP tools say whether a path's owners have checked its AI code.
- **`diff --max-unread-critical N`** gates pull requests on unchecked AI lines in critical paths only (also an Action input).
- **`grokmap hook install --trailer`** adds an `Assisted-by: <agent>` trailer to commits made by Claude Code (or with `GROKMAP_AGENT` set), so agent commits are detected even when the agent doesn't add a trailer itself.
- **`quiz --level hard`** asks about failure modes, trust boundaries and interactions, and grades strictly.
- **`grokmap init --ci`** also adds a GitHub workflow (PR comments, badge, weekly digest). **`badge --json`** writes a shields.io endpoint.
- **`trend --commits [--first-parent]`** counts AI-marked commits, or merged changes, instead of lines.
- **Neovim plugin** (`editors/nvim`): sign-column colours, hover, quiz, statusline and a health check.

### Changed

- **Ledger format v2.** Each recorded line is keyed by the line together with its neighbours, so understanding no longer spreads to identical lines elsewhere in the file, including copies an agent adds later. Editing a line now also asks for its two neighbours to be checked again. Whitespace-only edits still keep understanding. Older (v1) records still count, but only for lines committed no later than the record.
- **MCP quizzes are tied to their brief.** `quiz_brief` returns a `quiz_id`. `record_understanding` with method `quiz` or `explain` needs it, and records only that brief's lines (paths default to the whole brief). `review` needs no brief and counts as skimmed; `pair` needs `who`, someone other than the git user.
- **`record_understanding` takes files, not the whole repository:** no folders, `.git/` or untracked files, at most 200 paths and 2,000 lines, duplicates once. Clients that support elicitation ask the person to confirm first.
- **Every new record says where it came from** (`"source": "cli"` or `"mcp:<client>"`, and `"confirmed"` for MCP).
- **`grokmap mark` asks before recording more than 20 files or the whole repository.** `--yes` skips the question; without a terminal it refuses.
- **CLI paths are relative to the current folder**, as in git, unless you pass `-C` (then they're relative to the repository root). Absolute paths must be inside the repository. `grokmap who` defaults to the current folder.
- **Understanding follows renamed files** (`git mv`), as blame does.
- `--method wrote` is gone: it turned any score into a pass. Old `wrote` records count as `review`. `pair` is documented.

- **Scan correctness.**
  - The blame cache is checked against history: an amend, a rebase, a squash merge or `git fetch --unshallow` re-blames what it touched instead of keeping the old answer. `--no-cache` ignores the cache but writes a fresh one, an unchanged repository doesn't rewrite it, and it's about half the size (each commit id stored once).
  - **Shallow clones** say so: a warning on stderr, `"shallow": true` with a `warning` in JSON and MCP results, and lines older than the clone count as unknown instead of belonging to the commit at the cut. `check`, `badge` and `diff --max-unread` exit 2 there unless `--allow-shallow`.
  - **Big first scans finish across runs:** work is saved every 200 files or 10 seconds and when the scan is stopped (Ctrl-C, SIGTERM, a timeout). `GROKMAP_JOBS` sets how many files are blamed at once (default: the usable CPUs, 2 to 16).
  - Quiz briefs on files with uncommitted edits show the right lines, and an MCP result is recorded for exactly the lines the brief showed.
  - `.git-blame-ignore-revs` and a new `ignore_commits` setting let blame look past formatting commits. The README now says attribution is last-touch.
- **Excludes work like `.gitignore`:** `build/**` is the top-level `build` folder only, so `src/app/build/compiler.py` is scanned again; `**/node_modules/**` matches at any depth. `.gitmodules`, `.gitattributes` and minified files are skipped, and `status` says how many files were left out.
- **Every setting is validated when it's read.** A wrong type, an impossible value, an unknown key or a bad regex is a clear error. `decay_days = 0` (never fades) is allowed in `config set`.
- **`trend`** counts lines in the week or month of their author date (UTC), handles non-ASCII and renamed paths, and caches its history so later runs only read new commits.

- **AI detection matches agents, not first names.** Co-authors count as AI only by an agent's own identity (its noreply email or bot account), so Claude Monet, Jules Verne, Devin Patel or a person with an @anthropic.com address are people again. The only name-only forms left are `Co-authored-by: Claude[ <model>] <…>` and, marked as such in the README, Gemini, Amazon Q and Windsurf co-author names. Numbers on some repositories will go down.
- **New signatures:** opencode, Amp, Cline, `_Generated by [Claude Code]_`, `Copilot-Session:`, `amazon-q-developer[bot]`, `windsurf[bot]`. `AI-Assisted: no` (or `none`, `false`, `0`) no longer counts as AI.
- The README lists the exact formats recognised for each agent, and says that a squash merge with one agent trailer counts the whole pull request as AI-written.

- **MCP server.**
  - Outside a git repository (Claude Desktop starts servers in `/`) it uses the folder the client shares as a root, and otherwise says to pass `repo=`. `repo` may also point inside a client root.
  - **One scan per repository:** a client that times out and retries waits on the running scan instead of starting another. Tools report scan progress, a call that runs past 45 seconds (`GROKMAP_MCP_BUDGET`) ends with "still scanning, call again in about 15 seconds" while the scan carries on and saves its work, and the server starts scanning in the background when it starts. Every git call has a timeout (`GROKMAP_GIT_TIMEOUT`, default 120 s).
  - Results leave out fields that don't apply instead of sending nulls. Errors such as a folder that isn't one, a base that isn't a branch, or `uncommitted` together with `diff_base` say what's wrong.
  - `grokmap-mcp --help` explains how to configure it, and without the MCP SDK installed it prints one line on how to get it. CI tests the oldest MCP SDK allowed and runs the server over stdio end to end.

- **CI and releases.**
  - A release runs the whole test suite first, checks and install-tests both wheels, and checks every version file against the tag. The VS Code extension ships only once that Python release is on PyPI and its own tests pass against it.
  - **The GitHub Action gates pull requests on the base branch's `.grokmap.toml` and ledger** (new `--config-file` and `--ledger-file` flags), and lists ledger records a PR adds under "Self-reported in this PR". It caches blame results between runs and pins its build backend.
  - The pre-push hook keeps working after a uv or pipx cache is cleaned (it falls back to `grokmap` on `PATH`), and a reminder hook never blocks a push because the tool is missing. `hook install` refuses a global `core.hooksPath` unless you pass `--global-hooks`.
- **Packaging.** Images and links in the PyPI description point at GitHub, `grokmap-mcp` has its licence file and full metadata, Python 3.14 is tested, the Docker image runs as a non-root user, and the Claude Code plugin lives in `plugins/grokmap/` (installs no longer copy the whole repository) and pins its MCP server to the same version.
- `scripts/apply-bundle.bat N` replaces the numbered push scripts (maintainers only).

- **VS Code extension.**
  - The quiz result shows the ledger's own verdict, using your repository's pass score (it assumed 0.7). `grokmap mark --json` reports it, and every `--json` output carries a `schema_version`.
  - The gutter and panel refresh after commits, checkouts and pulls, not only when the ledger changes.
  - Less background work: it activates in workspaces with a git repository, leaves files outside a repository alone (no "install the CLI" toast there), waits 1.5 s after typing, stops an outdated `grokmap lines` call when you type again, ignores results for an older version of the file, and doesn't reload twice after its own quiz. A slow repository's dashboard can't overwrite a newer one.
  - `grokmap.command` accepts quoted paths with spaces, or a path that exists as typed.
  - The panel installs a compatible CLI (`grokmap>=0.8,<0.9`) and needs 0.8.0 or newer.
  - The remaining English strings are translated; German uses "Sie" throughout; "Partly there" no longer reads as "almost done"; the Spanish install button says "Instalarlo automáticamente". Listed in the Marketplace's AI category.

### Fixed

- Understanding is never recorded for an AI agent's identity. When git's user is, say, `noreply@anthropic.com`, `mark`, `quiz_brief` and `record_understanding` ask for the person's email instead.
- `--score 1.5` recorded 0.015. Scores are 0 to 1, or whole percentages from 2 to 100; anything else, NaN included, is an error. `config set pass_score 80` now works too.
- A typo in a quiz path, an empty staging area, or a file with no AI-written code said "already understands every AI-written line". Each now says what actually happened, and an unknown path is an error. `who_understands` returns `found`.
- One malformed ledger line (a time without a zone, a number, `null`) crashed every command, and a NaN score counted as understood. Bad lines are skipped with one warning naming them, and records duplicated by merges count once.
- `trend --since` and `ai_trend(since=…)` reject anything that isn't an ISO date or "N units ago".

## [0.7.4] - 2026-12-04

Security fixes from an independent review. Upgrade now if you run Grok-map, its MCP server, the VS Code extension, the GitHub Action or the Docker image on repositories you didn't write.

### Security

- **Critical: a cloned repository could overwrite files outside itself.** A repository could commit `.grokmap/cache.tmp` (or `.grokmap/`, `.grokmap.toml`, the ledger, or a default report or badge path) as a symbolic link. Any Grok-map run, including read-only MCP tools and the VS Code extension's automatic status, then wrote through the link, for example into a git hook, keeping its execute bit. Every write now goes through one helper that refuses links and paths outside the repository, writes whole files through a randomly named temporary file, and appends to the ledger with `O_NOFOLLOW`. Grok-map stops with an error naming the link.
- **The blame cache moved into git's own directory** (`.git/grokmap/cache.json`), where a clone can't plant files. A `.grokmap/cache.json` committed to a repository is never read, so a forged cache can't change the numbers. The old file can be deleted.
- **A clean filter named in a repository's attributes could run programs.** Working-tree diffs and blames ran `filter.<name>.clean` commands. Every git call now neutralises each configured filter and ignores global and system attribute files (`core.attributesFile`, `GIT_ATTR_NOSYSTEM=1`).
- **Agents can't aim the MCP server at other folders.** A tool's `repo` argument must be inside the server's working directory or a folder allowed with `grokmap mcp --allow-repo PATH` (or `GROKMAP_ALLOW_REPO`).
- **`status --markdown` escapes repository names.** File names, the repository name and agent names go in code spans, so a crafted file name can't add links or @mentions to a pull request comment.
- **`record_understanding` cleans its text.** Control characters are removed from `who` and `note`, which are capped at 200 and 500 characters.
- **The VS Code extension's git calls** turn off fsmonitor and external diff tools and ignore system attributes, as the CLI does. **Commit to git** still runs your own commit hooks.
- **The Docker image** trusts only `/repo` instead of every folder (`safe.directory`).
- `grokmap-mcp --version` and `--help` now work instead of starting the server.

### Fixed

- **A global `color.ui=always` reported 0% AI-written code.** Git's colour codes reached the parser. Grok-map now turns off colour, signature display, diff prefix changes and path quoting on its own git calls, so your git settings can't change the numbers.

### Changed

- `SECURITY.md` now lists exactly what Grok-map writes, which git commands it runs, and the flags that harden them.
- The tests run with an empty global and system git config.

## 0.7.3

- **The VS Code extension speaks your language.** The panel, its messages, the gutter hover, the commands and the walkthrough are translated into Chinese (simplified and traditional), Japanese, Korean, Spanish, Portuguese (Brazil), German, French, Russian, Hindi and Tamil. It follows VS Code's display language, or pick one with the new **Language** setting (also in the panel's ⚙ Settings). Quiz questions, feedback and model answers are written in the same language.
- **READMEs in the same eleven languages**, linked from the top of the README.
- Numbers, dates and "updated 5 minutes ago" are formatted for your language, and plurals follow its rules.
- The panel no longer lets long text, such as error messages and paths, run outside its cards.
- When the `grokmap` tool is older than the extension needs, the panel says so and offers **Update now**.

## 0.7.2

- **Progress.** `grokmap progress` (and a card in the VS Code panel):
  - how many lines you and the team checked this week, last week, and your streak
  - a 12-week line of how much of today's AI-written code had been understood at the end of each week. It's computed from the ledger as it stood then, so it has history from day one.
- **Critical paths first.**
  - `grokmap critical PATH` marks a file or folder as critical (`--remove` undoes it).
  - `grokmap quiz --critical` quizzes only those paths, and `status --json` lists the critical files.
  - In the panel, critical code gets its own card with **Quiz me on critical code first**, is listed first under Needs attention, and any row can be marked critical.
- **Settings.**
  - `grokmap config` shows the settings, and `grokmap config set pass_score 0.8` (or `decay_days`, `max_debt`) changes one in `.grokmap.toml`, validated.
  - The panel has a settings screen (⚙). For the repository: pass score, fading time, critical and ignored paths. Just for you: quiz length, code only, gutter colours, AI model.
- **Instant loading.** The panel shows the last numbers for a repository right away, marked as refreshing, while new ones load. It helps most on large repositories.

## 0.7.1

Security fixes from a full checkup. Upgrading is recommended, especially if you use the MCP server.

- **Revisions are validated before git sees them.** A base branch from `--base`, `--diff` or the MCP tool `pr_comprehension` is resolved to a commit hash, and one starting with `-` is refused. Before, a value like `--output=FILE` reached `git diff` as an option and overwrote that file, which a prompt-injected agent could trigger through the MCP server.
- **Git no longer runs programs named in a repository's config.** Every git call turns off the fsmonitor hook and external diff and textconv tools. Before, a repository with a planted `.git/config` could get code execution when Grok-map ran `git diff`.
- **Symlinks are never followed.** Quizzes and `grokmap mark` read only regular files inside the repository, so a branch can't add a symlink that leaks `~/.ssh` or `~/.aws` into a quiz brief sent to an agent.
- **PR comments can't be hijacked by file names.** File and agent names are put in code spans nothing can close, so a crafted file name can't inject links, markdown or @mentions into the bot's comment.
- **The HTML report** encodes `<`, `>` and `&` in its embedded data (it already blocked `</script>`).
- **VS Code extension:**
  - `grokmap.command` can only be set in user settings, never by a repository's `.vscode/settings.json`.
  - The extension declares that it only runs in trusted workspaces.
  - Commit authors in hovers are escaped.
  - The panel only opens `https://` links, and its script nonce is cryptographically random.
- **GitHub Action:** inputs reach shell steps through environment variables, and the Action only updates a previous comment written by a bot.
- SECURITY.md now describes the hardening and the trust model.

## 0.7.0

- **A Grok-map panel in VS Code.** Click the Grok-map icon in the sidebar (or open it as an editor tab, like a chat):
  - **No folder to open first.** Pick any git repository from the panel; it remembers your recent ones.
  - **Dashboard:** how much of the AI-written code anyone understands, the files that need attention (click to open, one click to quiz), who understands what, and which agents wrote it. It follows the file you have open.
  - **Quizzes right in the panel.** One question at a time, then a score, per-question feedback and a good answer for each. The result is saved to the ledger for exactly the quizzed lines, and the gutter updates. Questions are written and graded by the AI model you already have in VS Code (for example GitHub Copilot), with no API keys. A score of 0 isn't recorded, so failed code stays unchecked rather than counting as skimmed.
  - **A start screen before every quiz** shows exactly which files and lines it covers, with **Quick** (3 questions) or **Thorough** (4 to 6), and **Pick another file**. Nothing is sent to a model until you press Start.
  - **Finish now** grades what you've answered; unanswered questions count as "I don't know". **Retake with new questions** from the result.
  - **Explain it instead**: describe the code in a paragraph and get it graded, recorded as `--method explain`.
  - **Commit to git** on the result commits only `.grokmap/ledger.jsonl` (never your other changes, and never pushes), so your team sees it.
  - **New code by week**: a small chart of lines added by AI and by people, from `grokmap trend`.
  - **Install for me**: no `grokmap` command yet? One click installs it with uv or pip and finds a command that runs it.
  - **A welcome guide** (VS Code's Get started page) walks new users through install, picking a repository, a first quiz and sharing the result.
  - **This branch**: the AI-written lines your branch adds compared with `main` (or, on `main`, what you haven't pushed), how many you've checked, and **Quiz me before I push**.
  - **Code only**, on by default: tests, test data, docs, config and generated files are left out of the numbers and the lists. One switch turns it off.
  - **Files or Folders**: "Needs attention" groups by folder at a depth that splits the repository usefully, so a large codebase shows which areas nobody understands. Quiz a whole folder.
  - **Mark as reviewed** (counts as skimmed, never as understood) and **Ignore** on every row, both with a confirmation first.
  - **Switch or close the repository** from the repository chip (recent ones, another folder, or back to the start screen).
  - **No model? One-click hand-off** to Claude Code, Copilot Chat, Kilo Code, Cline, Roo Code or Cursor's chat: the quiz is copied (or filled in) and the assistant records your score through the MCP server.
  - Follows your light or dark theme, keyboard friendly, respects reduced motion.
- **`grokmap ignore PATH…`**: leave files or folders out of Grok-map. Adds them to `exclude` in `.grokmap.toml` (creating it if needed) without touching the rest of the file; `--remove` undoes it. Refuses to rewrite settings kept in `pyproject.toml`.
- "Quiz me" in hovers and menus now opens the panel quiz. The old copy-a-brief command is still there as **Grok-map: Copy a quiz brief for my AI assistant**.

## 0.6.2

- **The project is now called Grok-map** everywhere people read the name: README, website, VS Code extension, MCP server title, HTML report and PR comments. Install names and commands don't change: `pip install grokmap`, `uvx grokmap-mcp`, the `grokmap` command and the `aadithya-kl.grokmap` extension ID all stay the same, so nothing breaks.

## 0.6.1

- **New logo**: the orbit-ring G and M, in silver and mint. It is the VS Code extension's icon and appears in the README, on the website (with a favicon), and on the social preview card. Source files are in `docs/` (`logo.svg`, `logo-mark.svg`, and `logo-mark-light.svg` for light backgrounds).

## 0.6.0

- **`grokmap hook install`**: a git pre-push hook that tells you when you're pushing AI-written lines nobody has shown they understand, and how to fix it (`grokmap quiz --diff <base>`). Reminds by default; `--block` stops the push (`--no-verify` still skips it). Leaves existing hooks alone unless you pass `--force`. Closes #5.
- The VS Code extension is on the Marketplace: search **grokmap** in Extensions. The README links it.
- The VS Code extension ships from its own workflow (`extension.yml`): it is attached to each release, published to the VS Code Marketplace with Trusted Publishing (no token), and to Open VSX (token for the first versions, then Trusted Publishing).

## 0.5.0

- **VS Code extension** (`editors/vscode`): colours AI-written lines in the gutter by whether anyone understands them, with hovers naming the agent, commit and who understands it, the file's debt in the status bar, and a "Quiz me on this file" command. Follows unsaved edits. Works in VS Code, Cursor, Windsurf and VSCodium; the `.vsix` is attached to each GitHub release.
- **`grokmap lines FILE`**: per-line states for one file as an editor sees it (`--json`; `--stdin` blames unsaved text), with uncommitted lines marked as such.
- An animated demo at the top of the README and on the website.
- CONTRIBUTING: where to start on each good first issue.

## 0.4.0

- **Structured output.** Every MCP tool declares an output schema and returns `structuredContent`, with a description on each field, so agents can read results without parsing text. The JSON text is still sent for older clients.
- CI builds both packages, hands them to a second job and installs them there, the same way the release does.
- GitHub Actions updated to their latest majors, pinned to commit SHAs.

## 0.3.1

- Clearer MCP tool descriptions: when to use each tool, which sibling to use instead, and what it returns.
- Listed on Glama and cursor.directory; OpenSSF Scorecard, CodeQL and a SECURITY.md describing what grokmap can touch.

## 0.3.0

- **MCP server.** `uvx grokmap-mcp` (or `grokmap mcp` with `pip install "grokmap[mcp]"`) gives coding agents seven tools: `comprehension_risk`, `repo_status`, `who_understands`, `quiz_brief`, `record_understanding`, `pr_comprehension` and `ai_trend`, plus a `quiz_me` prompt. Agents can check how well a file is understood before they change it.
- Published to the official MCP Registry as `io.github.Aadithya-kl/grokmap`; the Claude Code plugin now wires up the server too.
- The core package still has zero dependencies; the MCP SDK is only pulled in by the `mcp` extra.

## 0.2.1

- Detect Charm Crush commits, `Assisted-by: Claude` / Copilot / Codex trailers, Copilot Autofix and "(Written by Copilot)".
- A generic `Assisted-by:` trailer only counts as AI when it names an AI (it can name a person).
- New website: landing page, "What is comprehension debt?" explainer and a study of 18 open-source repositories; the demo moved to `/demo/`.

## 0.2.0

- `grokmap diff`: the AI-written lines a branch adds and how many are understood, as text, JSON or a PR comment. `--max-unread` gates merges.
- GitHub Action posts one PR comment and keeps it updated; new `comment`, `max-unread` and `github-token` inputs.
- `grokmap trend`: AI-written vs human-written lines added per week or month, by agent; also a chart in the report.
- `grokmap report --note` adds a line under the title.
- Live demo on GitHub Pages, built from `scripts/make_demo.py --with-ledger`.
- Partial scans keep the rest of the blame cache.
- Fixed the release workflow's YAML.

## 0.1.0

- First release: blame-based attribution, AI-agent detection, understanding ledger, quiz briefs, HTML heatmap, badge, `check`, GitHub Action and agent skill.
