from __future__ import annotations

import os

import pytest

from jupyter_core.troubleshoot import main


def test_troubleshoot(capsys):
    """Smoke test the troubleshoot function"""
    main()
    out = capsys.readouterr().out
    assert "pip list" in out


@pytest.mark.parametrize(
    ("path", "expected"),
    [(None, "\t(not set)"), (os.pathsep.join(["first", "second"]), "\tfirst\n\tsecond")],
)
def test_troubleshoot_path(capsys, monkeypatch, path, expected):
    """Report PATH and continue with the other diagnostics."""
    if path is None:
        monkeypatch.delenv("PATH", raising=False)
    else:
        monkeypatch.setenv("PATH", path)
    monkeypatch.setattr("jupyter_core.troubleshoot.subs", lambda _command: None)

    main()

    assert f"$PATH:\n{expected}\n\nsys.path:\n" in capsys.readouterr().out
