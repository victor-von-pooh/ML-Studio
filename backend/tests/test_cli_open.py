import shutil
import socket
import subprocess
from typing import Any

import pytest

from ml_studio import cli


def test_opener_by_platform(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    assert cli.opener("darwin") == "open"
    assert cli.opener("linux") == "xdg-open"
    assert cli.opener("win32") is None
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert cli.opener("darwin") is None


def test_open_when_ready_runs_command(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []

    def popen(args: list[str], **kwargs: Any) -> None:
        calls.append(args)

    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(subprocess, "Popen", popen)
    assert cli.open_when_ready("http://x/", lambda: True, "darwin")
    assert calls == [["open", "http://x/"]]


def test_open_when_ready_without_command_does_nothing(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert not cli.open_when_ready("http://x/", lambda: True, "linux")


def test_open_waits_for_own_server_not_for_a_busy_port(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    # 他のプロセスがポートを持っていても, 自分のサーバーが起動しなければ開かない
    calls: list[list[str]] = []
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(
        subprocess, "Popen", lambda args, **kwargs: calls.append(args)
    )
    with socket.socket() as other:
        other.bind(("127.0.0.1", 0))
        other.listen()
        assert not cli.open_when_ready(
            "http://x/", lambda: False, "linux", timeout=0.3
        )
    assert calls == []


def test_open_after_started_flag_turns_true(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    calls: list[list[str]] = []
    states = iter([False, False, True])
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    monkeypatch.setattr(
        subprocess, "Popen", lambda args, **kwargs: calls.append(args)
    )
    assert cli.open_when_ready(
        "http://x/", lambda: next(states), "linux", timeout=5
    )
    assert calls == [["xdg-open", "http://x/"]]
