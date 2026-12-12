# Set up Grok-map MCP in Cursor or Windsurf

A 60-second copy-paste guide. The MCP server lets your editor's agent ask which AI-written code nobody on the team has shown they understand, before it edits. It adds the tools `comprehension_risk`, `repo_status`, `who_understands`, `quiz_brief`, `record_understanding`, `pr_comprehension` and `ai_trend`, plus the `quiz_me` prompt. Everything runs locally on git history: no network calls, no API keys.

## 1. Have uv ready (once)

The snippets below use `uvx`, which downloads and runs `grokmap-mcp` on demand. Install [uv](https://docs.astral.sh/uv/) if you do not have it:

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
```

On Windows: `powershell -ExecutionPolicy ByPass -c "irm https://astral.sh/uv/install.ps1 | iex"`

If you already installed Grok-map with `pip install "grokmap[mcp]"`, skip uv and use the `grokmap mcp` variant in [step 5](#5-already-installed-grok-map).

## 2. Cursor

Open **Cursor Settings > MCP > Add new global MCP server**. That opens `~/.cursor/mcp.json`. For a project-only server, create `.cursor/mcp.json` in the repository root instead. Paste this and save:

```json
{
  "mcpServers": {
    "grokmap": {
      "command": "uvx",
      "args": ["grokmap-mcp"]
    }
  }
}
```

You can also use the one-click [Add to Cursor](https://cursor.com/en/install-mcp?name=grokmap&config=eyJjb21tYW5kIjogInV2eCIsICJhcmdzIjogWyJncm9rbWFwLW1jcCJdfQ==) button in the README.

## 3. Windsurf

Open **Windsurf Settings > MCP > View config** (or edit `~/.codeium/windsurf/mcp_config.json` directly). Paste the same block and save:

```json
{
  "mcpServers": {
    "grokmap": {
      "command": "uvx",
      "args": ["grokmap-mcp"]
    }
  }
}
```

## 4. Confirm the tools

Reload the window if the editor does not pick up the change.

- **Cursor:** Settings > MCP lists `grokmap` as connected, with its tools below it.
- **Windsurf:** open Cascade, open the MCP tools panel, and find `grokmap` in the list.

Then ask the agent: "use grokmap `repo_status` on this repository". A debt summary means the server is working. The first scan of a large repository can take a minute; the server scans in the background, so if a tool says it is still scanning, ask again in a moment.

The server reads the folder it starts in, normally the project you have open, which must be a git repository. If your client starts servers outside the project, point it at the repository:

```json
{
  "mcpServers": {
    "grokmap": {
      "command": "uvx",
      "args": ["--directory", "/path/to/project", "grokmap-mcp"]
    }
  }
}
```

## 5. Already installed Grok-map

Skip uv and run the installed CLI instead. This is the `command: "grokmap"`, `args: ["mcp"]` form:

```json
{
  "mcpServers": {
    "grokmap": {
      "command": "grokmap",
      "args": ["mcp"]
    }
  }
}
```

If the editor starts the server outside the repository, put the global `--repo` option before the subcommand: `"args": ["--repo", "/path/to/project", "mcp"]`. `grokmap-mcp --help` lists the server options; `grokmap mcp` needs `pip install "grokmap[mcp]"`.

To also have the agent offer quizzes, install the skill with `npx skills add Aadithya-kl/grokmap`. See the [README](../../README.md) for the full tool list and [the Gemini CLI quiz transcript](gemini-cli.md) for an example run.
