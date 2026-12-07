import subprocess
import sys

import pytest
from conftest import CLAUDE_TRAILER

from grokmap.cli import main


def _push_input(repo, base):
    head = repo.git("rev-parse", "HEAD").strip()
    return f"refs/heads/feature {head} refs/heads/feature {base}\n"


def test_install_writes_hook_and_respects_foreign_hooks(repo, capsys):
    repo.write("a.py", "x = 1\n")
    repo.commit("init")
    root = str(repo.root)
    hook = repo.root / ".git" / "hooks" / "pre-push"
    hook.write_text("#!/bin/sh\necho mine\n")
    assert main(["-C", root, "hook", "install"]) == 1
    assert "not written by grokmap" in capsys.readouterr().err
    assert main(["-C", root, "hook", "install", "--force"]) == 0
    text = hook.read_text()
    assert "grokmap pre-push hook" in text and "-m grokmap hook run" in text.replace("--block ", "")
    assert main(["-C", root, "hook", "uninstall"]) == 0
    assert not hook.exists()


def test_run_reminds_then_blocks(repo, capsys, monkeypatch):
    repo.write("a.py", "x = 1\n")
    base = repo.commit("init")
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("b.py", "def f(a):\n    return a * 2\n\n\ndef g(b):\n    return b + 1\n")
    repo.commit("feat: helpers" + CLAUDE_TRAILER)
    root = str(repo.root)

    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(_push_input(repo, base)))
    assert main(["-C", root, "hook", "run", "origin", "url"]) == 0
    err = capsys.readouterr().err
    assert "AI-written line" in err and "b.py" in err and f"--diff {base[:10]}" in err and "--no-verify" not in err

    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(_push_input(repo, base)))
    assert main(["-C", root, "hook", "--block", "run", "origin", "url"]) == 1

    # once the lines are understood, the push is quiet
    assert main(["-C", root, "mark", "b.py", "--who", "dev@example.com", "--score", "1"]) == 0
    capsys.readouterr()
    monkeypatch.setattr("sys.stdin", __import__("io").StringIO(_push_input(repo, base)))
    assert main(["-C", root, "hook", "--block", "run", "origin", "url"]) == 0
    assert capsys.readouterr().err == ""


def test_real_git_push_runs_the_hook(repo, tmp_path):
    remote = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", str(remote)], check=True)
    repo.write("a.py", "x = 1\n")
    repo.commit("init")
    repo.git("remote", "add", "origin", str(remote))
    repo.git("push", "-q", "origin", "main")
    assert main(["-C", str(repo.root), "hook", "install", "--block"]) == 0
    repo.git("checkout", "-q", "-b", "feature")
    repo.write("b.py", "def f(a):\n    return a * 2\n")
    repo.commit("feat" + CLAUDE_TRAILER)
    pushed = subprocess.run(["git", "push", "-q", "origin", "feature"], cwd=repo.root, capture_output=True, text=True)
    assert pushed.returncode != 0 and "push blocked" in pushed.stderr
    ok = subprocess.run(["git", "push", "-q", "--no-verify", "origin", "feature"], cwd=repo.root, capture_output=True, text=True)
    assert ok.returncode == 0


def test_install_refuses_a_global_hooks_path_without_global_hooks(mixed_repo, tmp_path):
    import os

    from grokmap import hook

    shared = tmp_path / "global-hooks"
    cfg = os.environ["GIT_CONFIG_GLOBAL"]
    with open(cfg, "a") as f:
        f.write(f"[core]\n\thooksPath = {shared.as_posix()}\n")
    ok, msg = hook.install(mixed_repo.root)
    assert not ok and "every repository" in msg and not (shared / "pre-push").exists()
    ok, _ = hook.install(mixed_repo.root, global_hooks=True)
    assert ok and (shared / "pre-push").exists()


def test_the_hook_falls_back_when_its_python_is_gone(monkeypatch):
    from grokmap import hook

    monkeypatch.setattr(hook, "_python", lambda: "/nowhere/python")
    reminder, block = hook.script(False), hook.script(True)
    assert '[ -x "$PY" ]' in reminder and "command -v grokmap" in reminder
    assert reminder.rstrip().endswith("exit 0") and block.rstrip().endswith("exit 1")


@pytest.mark.skipif(sys.platform == "win32", reason="runs the hook with sh")
def test_a_reminder_hook_without_grokmap_never_blocks_the_push(mixed_repo, monkeypatch, tmp_path):
    import subprocess

    from grokmap import hook

    monkeypatch.setattr(hook, "_python", lambda: "/nowhere/python")
    script = tmp_path / "pre-push"
    script.write_text(hook.script(False))
    script.chmod(0o755)
    env = {"PATH": "/usr/bin:/bin"}  # no grokmap on PATH
    out = subprocess.run([str(script), "origin", "url"], input="", capture_output=True, text=True, env=env)
    assert out.returncode == 0 and "not installed" in out.stderr


def test_pick_base_for_a_new_branch_falls_back_to_main(mixed_repo):
    from grokmap import hook

    mixed_repo.git("checkout", "-q", "-b", "feature")
    mixed_repo.write("src/new.py", "x = 1\n")
    mixed_repo.commit("feat")
    assert hook.pick_base(mixed_repo.root, "origin", hook.ZERO) == "main"


def test_install_trailer_respects_foreign_hooks_and_uninstalls(repo):
    from grokmap import hook

    repo.write("a.py", "x = 1\n")
    repo.commit("init")
    p = repo.root / ".git" / "hooks" / "prepare-commit-msg"
    p.write_text("#!/bin/sh\necho custom\n")

    ok, msg = hook.install_trailer(repo.root)
    assert not ok and "not written by grokmap" in msg
    assert p.read_text() == "#!/bin/sh\necho custom\n"

    ok, _ = hook.install_trailer(repo.root, force=True)
    assert ok and hook.TRAILER_MARKER in p.read_text()

    ok, _ = hook.uninstall_trailer(repo.root)
    assert ok and not p.exists()
