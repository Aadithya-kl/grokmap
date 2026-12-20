"""Decide whether a commit was written (or co-written) by an AI coding agent.

Detection is evidence-based: we only flag a commit when its metadata carries a
marker the tools themselves leave behind (co-author trailers, bot authors,
"Generated with" footers). Teams can add their own patterns in config.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from grokmap.gitutil import CommitInfo

# (tool, where, pattern). where: "message" | "author".
# Co-authors are matched on an agent's own identity (its noreply email or bot account), never on a
# first name alone: "Co-authored-by: Claude Dupont" or "Jules Verne" are people. The one name-only
# form accepted is Claude Code's own "Co-authored-by: Claude[ <model>] <…>".
_CO = r"^co-authored-by:.*"
_NOT_NO = r"(?!\s*(no|none|false|0)\s*$)"  # "AI-Assisted: no" is a statement that it wasn't
BUILTIN_SIGNATURES: list[tuple[str, str, str]] = [
    # Anthropic Claude / Claude Code
    ("claude", "message", _CO + r"<noreply@anthropic\.com>"),
    ("claude", "message", r"^co-authored-by:\s*claude(\s+(opus|sonnet|haiku|fable|mythos|code|instant)\b[\w .-]*)?\s*<"),
    ("claude", "message", _CO + r"\bclaude\[bot\]"),
    ("claude", "message", r"(generated|created|written) (with|by) \[?claude code"),
    ("claude", "message", r"^claude-session:"),
    ("claude", "message", r"^assisted-by:\s*claude\b"),
    ("claude", "author", r"\bclaude\[bot\]|noreply@anthropic\.com"),
    # GitHub Copilot (coding agent, agent mode, co-author trailer)
    ("copilot", "message", _CO + r"<(\d+\+)?copilot@users\.noreply\.github\.com>|" + _CO + r"<copilot@github\.com>"),
    ("copilot", "message", r"^copilot-session:"),
    ("copilot", "message", r"^\(written by copilot\)"),
    ("copilot", "message", r"^assisted-by:\s*(github )?copilot\b"),
    (
        "copilot",
        "author",
        r"copilot-swe-agent|<(\d+\+)?copilot@users\.noreply\.github\.com>|copilot@github\.com|\bcopilot\[bot\]",
    ),
    # Cursor
    ("cursor", "message", _CO + r"<cursoragent@cursor\.com>"),
    ("cursor", "author", r"cursoragent@cursor\.com"),
    # OpenAI Codex
    ("codex", "message", _CO + r"<(noreply|codex)@openai\.com>|" + _CO + r"\bchatgpt-codex-connector\[bot\]"),
    ("codex", "author", r"chatgpt-codex|codex\[bot\]|codex@openai\.com"),
    ("codex", "message", r"^assisted-by:\s*(openai )?(codex|chatgpt|gpt-\d)"),
    # opencode
    ("opencode", "message", _CO + r"(opencode-agent\[bot\]|opencodejr\[bot\]|<opencode@sst\.dev>)"),
    ("opencode", "author", r"opencode-agent\[bot\]|opencodejr\[bot\]|opencode@sst\.dev"),
    # Amp
    ("amp", "message", _CO + r"<amp@ampcode\.com>"),
    ("amp", "author", r"amp@ampcode\.com"),
    # OpenHands
    ("openhands", "message", _CO + r"(openhands\[bot\]|openhands-agent\[bot\]|<openhands@all-hands\.dev>)"),
    ("openhands", "author", r"openhands\[bot\]|openhands-agent\[bot\]|openhands@all-hands\.dev"),
    # Cline
    ("cline", "message", _CO + r"<cline-agent@users\.noreply\.github\.com>"),
    ("cline", "message", r"generated (with|by) \[?cline\b"),
    ("cline", "author", r"cline-agent@users\.noreply\.github\.com"),
    # Roo Code
    ("roo", "message", _CO + r"<(roo-code|roo-clinic|roo)@users\.noreply\.github\.com>"),
    ("roo", "message", r"generated (with|by) \[?roo (code|clinic)\b"),
    ("roo", "author", r"(roo-code|roo-clinic|roo)@users\.noreply\.github\.com"),
    # Zed
    ("zed", "message", _CO + r"<zed-agent@users\.noreply\.github\.com>"),
    ("zed", "author", r"zed-agent@users\.noreply\.github\.com"),

    # Charm Crush
    ("crush", "message", _CO + r"<crush@charm\.land>"),
    ("crush", "author", r"crush@charm\.land"),
    # Aider
    ("aider", "message", r"^aider:"),
    ("aider", "message", _CO + r"<noreply@aider\.chat>"),
    ("aider", "author", r"\(aider\)"),
    # Devin
    ("devin", "author", r"devin-ai-integration"),
    ("devin", "message", _CO + r"devin-ai-integration\[bot\]"),
    # Google Gemini / Jules
    ("gemini", "message", _CO + r"(google-labs-jules|gemini-code-assist)\[bot\]"),
    ("gemini", "message", r"^co-authored-by:\s*gemini( code assist| cli)?\s*<"),  # name form: co-author trailer only
    ("gemini", "author", r"gemini-code-assist|google-labs-jules|\bjules\[bot\]"),
    # Amazon Q Developer
    ("amazon-q", "author", r"amazon-q-developer\[bot\]"),
    ("amazon-q", "message", _CO + r"(amazon-q-developer\[bot\]|\bamazon q\b)"),  # name form: co-author trailer only
    # Windsurf / Codeium
    ("windsurf", "author", r"windsurf\[bot\]"),
    ("windsurf", "message", _CO + r"(windsurf\[bot\]|\b(windsurf|codeium)\b)"),  # name form: co-author trailer only
    # "Assisted-by: <agent>" (written by `grokmap hook install --trailer`)
    ("cursor", "message", r"^assisted-by:\s*cursor\b"),
    ("gemini", "message", r"^assisted-by:\s*(gemini|jules)\b"),
    ("windsurf", "message", r"^assisted-by:\s*(windsurf|codeium|cascade)\b"),
    ("aider", "message", r"^assisted-by:\s*aider\b"),
    ("devin", "message", r"^assisted-by:\s*devin\b"),
    ("amazon-q", "message", r"^assisted-by:\s*(amazon q|kiro)\b"),
    ("opencode", "message", r"^assisted-by:\s*opencode\b"),
    ("amp", "message", r"^assisted-by:\s*amp\b"),
    ("cline", "message", r"^assisted-by:\s*cline\b"),
    # Generic markers many teams adopt (but "AI-Assisted: no" means no)
    ("ai", "message", r"^(ai-assisted|ai-generated):" + _NOT_NO),
    ("ai", "message", r"^assisted-by:" + _NOT_NO + r".*\b(ai|llm|gpt|gemini|agent|model)\b"),
]


@dataclass
class Detector:
    signatures: list[tuple[str, str, re.Pattern[str]]]
    forced: dict[str, str]  # sha prefix -> tool, from config

    @classmethod
    def build(cls, extra: dict[str, str] | None = None, forced: dict[str, str] | None = None) -> Detector:
        sigs = [(tool, where, re.compile(pat, re.IGNORECASE | re.MULTILINE)) for tool, where, pat in BUILTIN_SIGNATURES]
        for tool, pat in (extra or {}).items():
            where = "message"
            if pat.startswith("author:"):
                where, pat = "author", pat[len("author:") :]
            sigs.append((tool, where, re.compile(pat, re.IGNORECASE | re.MULTILINE)))
        return cls(sigs, {k.lower(): v for k, v in (forced or {}).items()})

    def tool_for(self, info: CommitInfo) -> str | None:
        for prefix, tool in self.forced.items():
            if info.sha.lower().startswith(prefix):
                return tool or None
        author = f"{info.author_name} <{info.author_email}>"
        for tool, where, rx in self.signatures:
            text = info.message if where == "message" else author
            if rx.search(text):
                return tool
        return None


def ai_identity(who: str, extra: dict[str, str] | None = None) -> str | None:
    """The AI agent `who` names (an agent's commit identity such as noreply@anthropic.com), or None.

    The ledger records people. When git's user is an agent's identity (a sandbox, a CI bot), the
    default `who` would otherwise credit the agent with understanding the code it wrote.
    """
    text = who.strip()
    if not text:
        return None
    for tool, where, rx in Detector.build(extra).signatures:
        if where == "author" and rx.search(text):
            return tool
    return None


def check_person(who: str, extra: dict[str, str] | None = None) -> str:
    tool = ai_identity(who, extra)
    if tool:
        raise ValueError(
            f"who resolves to an AI agent identity ({who}, {tool}). Understanding is recorded for people: "
            "ask the person for their email and pass it as who=… (or --who)."
        )
    return who
