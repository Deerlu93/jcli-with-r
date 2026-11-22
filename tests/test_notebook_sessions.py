"""Notebook identity checks and real project kernel/session isolation."""

import json
import os
import subprocess
import sys
from unittest.mock import Mock

import pytest
from click.testing import CliRunner

from jupyter_jcli.cli import main
from jupyter_jcli.server import ServerClient
from tests.conftest import _find_free_port, _wait_for_server


@pytest.mark.parametrize(
    "path",
    ["", ".", "/tmp/a.ipynb", "../a.ipynb", "a/../b.ipynb", "C:/a.ipynb", "a\\b.ipynb"],
)
def test_notebook_path_invalid_before_network(path):
    server = ServerClient("http://localhost:1")
    server._client = Mock()
    with pytest.raises(ValueError, match="relative to the server root"):
        server.create_session("ir", path=path)
    assert not server._client.mock_calls


@pytest.mark.parametrize("ambiguous", [False, True])
def test_path_conflict_never_creates_or_restarts(monkeypatch, ambiguous):
    server = ServerClient("http://localhost:1")
    server._client = Mock()
    session = {"session_id": "one", "kernel_name": "python3", "path": "a.ipynb"}
    monkeypatch.setattr(
        server, "list_sessions", lambda: [session] * (2 if ambiguous else 1)
    )
    with pytest.raises(
        ValueError, match="Multiple sessions" if ambiguous else "already uses kernel"
    ):
        server.create_session("ir", path="./a.ipynb")
    assert not server._client.mock_calls


def test_project_server_filters_and_reuses_notebook_sessions(tmp_path, request):
    from jupyter_client.kernelspec import KernelSpecManager

    specs = KernelSpecManager().get_all_specs()
    if "ir" not in specs:
        if request.config.getoption("--require-ir"):
            pytest.fail("IRkernel required")
        pytest.skip("IRkernel unavailable")
    # An unrelated registered environment must disappear from the server picker.
    foreign = tmp_path / "data/kernels/unrelated"
    foreign.mkdir(parents=True)
    (foreign / "kernel.json").write_text(json.dumps(specs["python3"]["spec"]))
    for directory in ("config", "runtime", "root"):
        (tmp_path / directory).mkdir()
    port, token = _find_free_port(), "project-session-test"
    url = f"http://127.0.0.1:{port}"
    env = {
        **os.environ,
        "JCLI_JUPYTER_SERVER_URL": url,
        "JCLI_JUPYTER_SERVER_TOKEN": token,
        "JUPYTER_DATA_DIR": str(tmp_path / "data"),
        "JUPYTER_CONFIG_DIR": str(tmp_path / "config"),
        "JUPYTER_RUNTIME_DIR": str(tmp_path / "runtime"),
        "JUPYTER_PATH": os.environ.get("JUPYTER_PATH", ""),
        "JUPYTER_PREFER_ENV_PATH": "1",
    }
    runner = CliRunner()
    generated = runner.invoke(
        main,
        [
            "-j",
            "serve-cmd",
            "--serve-backend",
            "server",
            "--root-dir",
            str(tmp_path / "root"),
            "--allow-kernel",
            "ir",
            "--allow-kernel",
            "python3",
        ],
        env=env,
    )
    assert generated.exit_code == 0, generated.output
    argv = json.loads(generated.output)["argv_template"]
    argv = [arg.replace("$JCLI_JUPYTER_SERVER_TOKEN", token) for arg in argv]
    # Use this test interpreter, not a different jupyter found on PATH.
    proc = subprocess.Popen(
        [sys.executable, "-m", "jupyter_server", *argv[2:]],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    command = [sys.executable, "-m", "jupyter_jcli", "-s", url, "-t", token, "-j"]

    def cli(*args, expected=0):
        result = subprocess.run(
            [*command, *args],
            capture_output=True,
            text=True,
            timeout=40,
            env=env,
            check=False,
        )
        assert result.returncode == expected, result.stdout + result.stderr
        return json.loads(result.stdout if expected == 0 else result.stderr)

    try:
        _wait_for_server(url, token)
        assert {s["name"] for s in cli("kernelspec", "list")["kernelspecs"]} == {
            "ir",
            "python3",
        }
        server = ServerClient(url, token)
        actual = server._client.kernelspecs.list_kernelspecs().kernelspecs
        for name in ("ir", "python3"):
            assert actual[name].spec.argv[0] == specs[name]["spec"]["argv"][0]
        first = cli("session", "create", "--kernel", "ir", "--path", "./plot.ipynb")
        assert first["name"] == first["path"] == "plot.ipynb"
        cli(
            "exec",
            first["session_id"],
            "--code",
            "marker <- 731L; original_pid <- Sys.getpid()",
        )
        again = cli("session", "create", "--kernel", "ir", "--path", "plot.ipynb")
        assert again["reused"] is True
        assert again["session_id"] == first["session_id"]
        assert again["kernel_id"] == first["kernel_id"]
        assert again["session_selector"] == first["session_selector"]
        assert cli("healthcheck")["kernels_running"] == 1
        cli(
            "exec",
            first["session_id"],
            "--code",
            "stopifnot(marker == 731L, Sys.getpid() == original_pid)",
        )
        error = cli(
            "session",
            "create",
            "--kernel",
            "python3",
            "--path",
            "plot.ipynb",
            expected=1,
        )
        assert "already uses kernel" in error["message"]
        second = cli(
            "session",
            "create",
            "--kernel",
            "python3",
            "--path",
            "train.ipynb",
            "--name",
            "training",
        )
        assert second["name"] == "training" and second["path"] == "train.ipynb"
        cli(
            "exec",
            second["session_id"],
            "--code",
            'assert "marker" not in globals(); marker = 99',
        )
        cli(
            "exec",
            first["session_id"],
            "--code",
            "stopifnot(marker == 731L, Sys.getpid() == original_pid)",
        )
        sessions = cli("session", "list", "--no-vars")["sessions"]
        assert {s["path"] for s in sessions} == {"plot.ipynb", "train.ipynb"}
        assert len({s["kernel_id"] for s in sessions}) == 2
        human = subprocess.run(
            [*command[:-1], "session", "list", "--no-vars"],
            capture_output=True,
            text=True,
            env=env,
            timeout=20,
            check=False,
        )
        assert human.returncode == 0
        assert all(
            s in human.stdout
            for s in (
                "PATH",
                "plot.ipynb",
                "training",
                "train.ipynb",
                first["kernel_id"],
            )
        )
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
