"""Checks on files around the package: the Dockerfile, the Action, the plugin, the README."""

import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def _read(rel: str) -> str:
    path = ROOT / rel
    if not path.exists():
        pytest.skip(f"not a full checkout ({rel} is missing)")
    return path.read_text(encoding="utf-8")


def test_dockerfile_base_is_pinned_by_digest():
    froms = [line for line in _read("Dockerfile").splitlines() if line.startswith("FROM ")]
    assert froms
    for line in froms:
        assert re.search(r"@sha256:[0-9a-f]{64}\b", line), line


def test_plugin_icon_is_a_file_inside_the_plugin():
    import json

    manifest = json.loads(_read("plugins/grokmap/.claude-plugin/plugin.json"))
    icon = manifest["icon"]
    assert icon.startswith("./") and ".." not in icon
    path = ROOT / "plugins/grokmap" / icon[2:]
    assert path.is_file() and path.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"


def test_action_installs_a_hash_locked_build_backend():
    action = _read("action.yml")
    lock = _read("scripts/action-build-requirements.txt")
    assert "--require-hashes" in action and "scripts/action-build-requirements.txt" in action
    pins = [line for line in lock.splitlines() if line and not line.startswith((" ", "#"))]
    assert any(p.startswith("hatchling==") for p in pins)
    for pin in pins:
        assert "==" in pin and pin.endswith("\\"), pin  # every pin is followed by its --hash lines
    assert action.count(" status ") == 1, "the Action should scan once for JSON and summary"


def test_one_word_for_the_unverified_state():
    """User-facing text says "not verified" / "unverified", never checked/unread variants."""
    old = re.compile(
        r"\bnobody (has )?checked\b|\bnot checked\b|\bunchecked\b|\bnever checked\b|\bunread (AI )?lines\b|\"unread\", \"debt\"",
        re.I,
    )
    src = ROOT / "src/grokmap"
    files = [*src.glob("*.py"), src / "report_template.html", *(ROOT / "editors/vscode/src").glob("*.ts")]
    hits = [
        f"{f.name}:{n}" for f in files for n, line in enumerate(f.read_text(encoding="utf-8").splitlines(), 1) if old.search(line)
    ]
    assert not hits, hits


def test_report_has_live_file_filter():
    """The riskiest-files table has a live, case-insensitive filter with a friendly empty message."""
    html = _read("src/grokmap/report_template.html")
    assert 'placeholder="Filter files..."' in html
    assert '$("q").addEventListener("input", drawFiles)' in html
    assert "f.p.toLowerCase().includes(q)" in html
    assert '"No matching files"' in html


def test_site_uses_video_and_pages_copies_files_that_exist():
    site = _read("site/index.html")
    assert "demo.gif" not in site and 'src="demo.mp4"' in site and 'poster="demo-poster.webp"' in site
    assert "prefers-reduced-motion" in site and " autoplay" not in site.split("<video", 1)[1].split(">", 1)[0]
    pages = _read(".github/workflows/pages.yml")
    copied = [w for line in pages.splitlines() if "cp docs/" in line for w in line.split() if w.startswith("docs/")]
    assert copied and all((ROOT / w).is_file() for w in copied), copied


def test_ci_runs_the_vscode_smoke_test():
    ci = _read(".github/workflows/ci.yml")
    pkg = _read("editors/vscode/package.json")
    assert "xvfb-run -a npm run test:smoke" in ci and '"test:smoke"' in pkg and "@vscode/test-electron" in pkg


def test_extension_release_waits_with_pip_not_the_json_api():
    wf = _read(".github/workflows/extension.yml")
    wait = wf.split("Wait until PyPI serves", 1)[1].split("- run:", 1)[0]
    assert "pip install" in wait and "/json" not in wait


def test_types_vscode_matches_the_engine():
    import json

    pkg = json.loads(_read("editors/vscode/package.json"))
    engine = pkg["engines"]["vscode"].lstrip("^~>=")
    types = pkg["devDependencies"]["@types/vscode"].lstrip("^~>=")
    assert types.split(".")[:2] == engine.split(".")[:2], (types, engine)
    assert '"@types/vscode"' in _read(".github/dependabot.yml")


def test_action_metadata_fits_the_marketplace():
    import yaml

    meta = yaml.safe_load(_read("action.yml"))
    assert len(meta["description"]) < 125  # GitHub refuses to list a longer one
    assert meta["branding"]["icon"] and meta["branding"]["color"]
