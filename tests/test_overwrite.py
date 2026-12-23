"""Replacing or emptying a file that already has content needs a spoken yes."""
import pytest

from ivaren.tools.policy import classify_tool_call


@pytest.fixture
def pc(tmp_path):
    home = tmp_path / "home"
    work = home / "IvarenWorkspace"
    work.mkdir(parents=True)
    (home / "Documents").mkdir()
    (home / "Documents" / "thesis.txt").write_text("x" * 1000)
    (home / "Documents" / "empty.txt").write_text("")
    (home / "new.txt").write_text("new")
    (home / "thesis.txt").write_text("other")
    (work / "draft.txt").write_text("y" * 1000)

    def decide(tool, **args):
        return classify_tool_call(tool, args, home=home, cwd=work)
    return decide


def test_write(pc):
    d = pc("Write", file_path="~/Documents/thesis.txt", content="")
    assert d.action == "confirm" and "thesis.txt" in d.spoken
    assert pc("Write", file_path="~/Documents/new.txt", content="hi").action == "allow"
    assert pc("Write", file_path="~/Documents/empty.txt", content="hi").action == "allow"
    assert pc("Write", file_path="draft.txt", content="hi").action == "allow"  # Ivaren's own workspace


def test_edit(pc):
    f = "~/Documents/thesis.txt"
    assert pc("Edit", file_path=f, old_string="x" * 10, new_string="y" * 12).action == "allow"
    assert pc("Edit", file_path=f, old_string="x" * 1000, new_string="").action == "confirm"
    assert pc("Edit", file_path=f, old_string="x", new_string="", replace_all=True).action == "confirm"
    assert pc("MultiEdit", file_path=f, edits=[{"old_string": "x" * 150, "new_string": ""}] * 2).action == "confirm"
    assert pc("NotebookEdit", notebook_path=f, edit_mode="delete").action == "confirm"


@pytest.mark.parametrize("cmd,action", [
    ("Set-Content ~/Documents/thesis.txt ''", "confirm"),
    ("Set-Content -Value '' -Path ~/Documents/thesis.txt", "confirm"),
    ("Set-Content -Path:~/Documents/thesis.txt -Value ''", "confirm"),
    ("cd ~/Documents; Set-Content thesis.txt ''", "confirm"),
    ("cd ~/Documents; echo hi > thesis.txt", "confirm"),
    ("'' | Out-File ~/Documents/thesis.txt", "confirm"),
    ("'a' | Out-File ~/Documents/thesis.txt -Append", "allow"),
    ("'' | Set-Content $p", "confirm"),
    ("Set-Content ~/Documents/brand-new.txt $text", "allow"),
    ("Copy-Item ~/new.txt ~/Documents/thesis.txt", "confirm"),
    ("Copy-Item ~/thesis.txt ~/Documents", "confirm"),
    ("Copy-Item ~/new.txt ~/Documents", "allow"),
    ("Copy-Item ~/Documents/thesis.txt .", "allow"),
    ("Move-Item -Path ~/new.txt -Destination ~/Documents/thesis.txt -Force", "confirm"),
    ("Invoke-WebRequest https://example.com -OutFile ~/Documents/thesis.txt", "confirm"),
    ("[IO.File]::WriteAllText(\"$HOME/Documents/thesis.txt\", '')", "confirm"),
    ("Set-Content draft.txt ''", "allow"),
    ("Get-Content ~/Documents/thesis.txt", "allow"),
])
def test_shell(pc, cmd, action):
    d = pc("PowerShell", command=cmd)
    assert d.action == action, d
