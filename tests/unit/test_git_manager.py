"""Private checkout names stay local to the workspace."""

import hashlib
import runpy
from pathlib import Path


def test_status_uses_checkout_path_and_prints_alias(tmp_path, monkeypatch, capsys):
    script = Path(__file__).resolve().parents[2] / ".git-commands/git_manager.py"
    module = runpy.run_path(str(script))
    checkout = tmp_path / "private-checkout"
    checkout.mkdir()
    public = tmp_path / "worldenergydata"
    public.mkdir()
    key = hashlib.sha256(checkout.name.encode()).hexdigest()
    monkeypatch.setitem(module["CHECKOUT_ALIASES"], key, "client-b")
    commands = module["SlashCommands"]()
    commands.manager = module["GitManager"](tmp_path)
    assert commands.manager.repos == ["client-b", "worldenergydata"]
    visited = set()

    def record(command, path):
        visited.add(path)
        return True, ""

    monkeypatch.setattr(commands.manager, "run_command", record)
    commands.git_status_all([])
    assert visited == {checkout, public}
    output = capsys.readouterr().out
    assert "client-b" in output and checkout.name not in output
