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
    with socket.socket() as server:
        server.bind(("127.0.0.1", 0))
        server.listen()
        port = server.getsockname()[1]
        opened = cli.open_when_ready(
            "http://x/", "127.0.0.1", port, platform="darwin"
        )
    assert opened
    assert calls == [["open", "http://x/"]]


def test_open_when_ready_without_command_does_nothing(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: None)
    assert not cli.open_when_ready("http://x/", "127.0.0.1", 1, "linux")


def test_open_when_ready_gives_up_without_server(
    monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shutil, "which", lambda name: f"/bin/{name}")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    assert not cli.open_when_ready(
        "http://x/", "127.0.0.1", port, "linux", timeout=0.5
    )
