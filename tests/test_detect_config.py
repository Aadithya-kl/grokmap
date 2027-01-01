import pytest

from grokmap.config import Config, load_config, match
from grokmap.detect import Detector
from grokmap.gitutil import CommitInfo


def info(message="fix", name="Dev", email="dev@example.com", sha="a" * 40):
    return CommitInfo(sha, name, email, 0, message)


@pytest.mark.parametrize(
    "message,name,email,tool",
    [
        ("feat: x\n\nCo-Authored-By: Claude <noreply@anthropic.com>", "Dev", "d@x.io", "claude"),
        ("feat: x\n\n🤖 Generated with [Claude Code](https://claude.com/claude-code)", "Dev", "d@x.io", "claude"),
        ("feat: x\n\nClaude-Session: https://claude.ai/code/session_1", "Dev", "d@x.io", "claude"),
        ("feat: x", "claude[bot]", "209825114+claude[bot]@users.noreply.github.com", "claude"),
        ("fix", "Copilot", "198982749+Copilot@users.noreply.github.com", "copilot"),
        ("fix\n\nCo-authored-by: Copilot <175728472+Copilot@users.noreply.github.com>", "Dev", "d@x.io", "copilot"),
        ("fix\n\nCo-authored-by: Cursor Agent <cursoragent@cursor.com>", "Dev", "d@x.io", "cursor"),
        ("aider: add retry to client", "Dev", "d@x.io", "aider"),
        ("fix", "Dev (aider)", "d@x.io", "aider"),
        ("fix", "devin-ai-integration[bot]", "158243242+devin-ai-integration[bot]@users.noreply.github.com", "devin"),
        ("fix\n\nCo-authored-by: Gemini <gemini@google.com>", "Dev", "d@x.io", "gemini"),
        ("fix\n\nCo-authored-by: Codex <codex@openai.com>", "Dev", "d@x.io", "codex"),
        ("fix\n\nAI-Assisted: yes", "Dev", "d@x.io", "ai"),
        ("fix\n\nAssisted-by: Claude Fable 5", "Dev", "d@x.io", "claude"),
        ("fix\n\nCo-Authored-By: Charm Crush <crush@charm.land>", "Dev", "d@x.io", "crush"),
        ("fix\n\n(Written by Copilot)", "Dev", "d@x.io", "copilot"),
        (
            "fix\n\nCo-authored-by: Copilot Autofix powered by AI <175728472+Copilot@users.noreply.github.com>",
            "Dev",
            "d@x.io",
            "copilot",
        ),
        ("fix\n\nCo-authored-by: Amp <amp@ampcode.com>", "Dev", "d@x.io", "amp"),
        ("fix", "OpenHands Bot", "openhands@all-hands.dev", "openhands"),
        ("fix\n\nCo-authored-by: OpenHands <openhands@all-hands.dev>", "Dev", "d@x.io", "openhands"),
        ("fix\n\nCo-authored-by: Roo Code <roo-code@users.noreply.github.com>", "Dev", "d@x.io", "roo"),
        ("fix", "Zed Agent", "zed-agent@users.noreply.github.com", "zed"),
    ],
)
def test_builtin_signatures(message, name, email, tool):
    assert Detector.build().tool_for(info(message, name, email)) == tool


@pytest.mark.parametrize(
    "message,name,email",
    [
        ("Refactor claude integration module", "Dev", "d@x.io"),  # mentions claude, but not as co-author
        ("fix copilot settings page", "Dev", "d@x.io"),
        ("normal commit\n\nCo-authored-by: Jane Doe <jane@example.com>", "Dev", "d@x.io"),
        ("fix", "Sam", "sam@openai.com"),  # people who work at AI labs are not bots
        ("fix", "Sam", "sam@anthropic.com"),
        ("I have a crush on this API", "Dev", "d@x.io"),
        ("normal\n\nAssisted-by: Jane Doe <jane@example.com>", "Dev", "d@x.io"),
    ],
)
def test_human_commits_stay_human(message, name, email):
    assert Detector.build().tool_for(info(message, name, email)) is None


def test_custom_patterns_and_forced_commits():
    d = Detector.build({"internal": "^co-authored-by:.*helperbot", "farm": "author:render-farm"}, {"abc123": "claude"})
    assert d.tool_for(info("x\n\nCo-authored-by: HelperBot <b@x.io>")) == "internal"
    assert d.tool_for(info("x", name="render-farm")) == "farm"
    assert d.tool_for(info("plain", sha="abc123" + "0" * 34)) == "claude"


@pytest.mark.parametrize(
    "path,pattern,expected",
    [
        ("node_modules/a/b.js", "node_modules/**", True),
        ("web/node_modules/a/b.js", "node_modules/**", False),  # anchored at the root, like .gitignore
        ("web/node_modules/a/b.js", "**/node_modules/**", True),
        ("node_modules/a.js", "**/node_modules/**", True),
        ("src/app/build/compiler.py", "build/**", False),
        ("src/app.min.js", "*.min.js", True),
        ("src/app.js", "*.min.js", False),
        ("docs/guide.md", "docs/*.md", True),
        ("docs/deep/guide.md", "docs/*.md", False),
        ("src/core/x.py", "src/core/**", True),
        ("src/corex/x.py", "src/core/**", False),
    ],
)
def test_glob_matching(path, pattern, expected):
    assert match(path, pattern) is expected


def test_default_excludes_and_include_list():
    cfg = Config()
    assert not cfg.is_included("package-lock.json")
    assert not cfg.is_included("dist/bundle.js")
    assert cfg.is_included("src/main.py")
    cfg.include = ["src/**"]
    assert not cfg.is_included("scripts/x.py")


def test_load_config_from_toml_and_pyproject(tmp_path):
    (tmp_path / "pyproject.toml").write_text('[tool.grokmap]\nmax_debt = 12\ncritical = ["src/pay/**"]\n')
    cfg = load_config(tmp_path)
    assert cfg.max_debt == 12 and cfg.is_critical("src/pay/a.py")
    (tmp_path / ".grokmap.toml").write_text('[grokmap]\npass_score = 0.9\n[grokmap.ai_patterns]\nbot = "x"\n')
    cfg = load_config(tmp_path)
    assert cfg.pass_score == 0.9 and cfg.max_debt == 40 and cfg.ai_patterns == {"bot": "x"}


def _tool(message="fix", name="Dev", email="d@x.io"):
    from grokmap.gitutil import CommitInfo

    return Detector.build().tool_for(CommitInfo("a" * 40, name, email, 0, message))


@pytest.mark.parametrize(
    "trailer",
    [
        "Co-authored-by: Claude Monet <monet@example.com>",
        "Co-authored-by: Claude Dupont <claude.dupont@example.fr>",
        "Co-authored-by: Jules Verne <jules@example.com>",
        "Co-authored-by: Devin Patel <devin@example.com>",
        "Co-authored-by: Kiro Tanaka <kiro@example.jp>",
        "Co-authored-by: Jane Doe <jane@anthropic.com>",
        "Co-authored-by: Sam Smith <sam@openai.com>",
        "Co-authored-by: Adam Jones <adamj@anthropic.com>",
        "Co-authored-by: Cursor Smith <cursor@example.com>",
        "AI-Assisted: no",
        "AI-Generated: false",
        "Assisted-by: none",
    ],
)
def test_people_who_share_a_name_with_an_agent_are_people(trailer):
    assert _tool(f"fix\n\n{trailer}") is None


@pytest.mark.parametrize("name,email", [("Copilot Jones", "cj@example.com"), ("Claude Martin", "cm@example.com")])
def test_authors_named_like_agents_are_people(name, email):
    assert _tool(name=name, email=email) is None


@pytest.mark.parametrize(
    "message,name,email,tool",
    [
        ("fix\n\nCo-Authored-By: Claude <noreply@anthropic.com>", "Dev", "d@x.io", "claude"),
        ("fix\n\nCo-authored-by: Claude Opus 5.5 <noreply@anthropic.com>", "Dev", "d@x.io", "claude"),
        ("fix\n\nCo-authored-by: Claude Sonnet 4 <someone@example.com>", "Dev", "d@x.io", "claude"),
        ("fix\n\n_Generated by [Claude Code](https://claude.ai/code)_", "Dev", "d@x.io", "claude"),
        ("fix\n\nCo-authored-by: Copilot <198982749+Copilot@users.noreply.github.com>", "Dev", "d@x.io", "copilot"),
        ("fix\n\nCopilot-Session: 1234", "Dev", "d@x.io", "copilot"),
        ("fix", "Copilot", "198982749+Copilot@users.noreply.github.com", "copilot"),
        ("fix\n\nCo-authored-by: opencode <opencode@sst.dev>", "Dev", "d@x.io", "opencode"),
        ("fix", "opencode-agent[bot]", "opencode-agent[bot]@users.noreply.github.com", "opencode"),
        ("fix\n\nCo-authored-by: Amp <amp@ampcode.com>", "Dev", "d@x.io", "amp"),
        ("fix\n\nCo-authored-by: Cline Agent <cline-agent@users.noreply.github.com>", "Dev", "d@x.io", "cline"),
        ("fix\n\nGenerated with [Cline](https://cline.bot)", "Dev", "d@x.io", "cline"),
        ("fix", "amazon-q-developer[bot]", "208079219+amazon-q-developer[bot]@users.noreply.github.com", "amazon-q"),
        ("fix", "windsurf[bot]", "windsurf[bot]@users.noreply.github.com", "windsurf"),
        ("fix\n\nAI-Assisted: yes", "Dev", "d@x.io", "ai"),
    ],
)
def test_agent_identities_and_new_signatures(message, name, email, tool):
    assert _tool(message, name, email) == tool


def test_is_included_answers_follow_the_settings():
    default = Config()
    no_src = Config(exclude=["src/**"])
    assert default.is_included("src/a.py") is True
    assert no_src.is_included("src/a.py") is False
    # asking again after the answer was cached: still per-settings
    assert default.is_included("src/a.py") is True
    assert no_src.is_included("src/a.py") is False
    only_lib = Config(include=["lib/**"])
    assert only_lib.is_included("src/a.py") is False
    only_lib.include = ["src/**"]
    assert only_lib.is_included("src/a.py") is True
