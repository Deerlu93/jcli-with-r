"""Project initialization preserves shell configuration and uses exported settings."""
import json
import os
from pathlib import Path
import subprocess

from click.testing import CliRunner
import pytest

from jupyter_jcli.cli import main
from jupyter_jcli.commands.setup.project import initialize


def test_initialize_preserves_content_token_and_search_path(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    path = tmp_path / ".envrc"
    path.write_text("export CUSTOM=kept\n")
    first = initialize(tmp_path, token="secret $quoted' token")
    assert first["changed"]
    saved = path.read_text()
    assert initialize(tmp_path)["changed"] is False
    assert path.read_text() == saved
    assert path.stat().st_mode & 0o777 == 0o600
    output = subprocess.run(["bash", "-c",
        'source "$1"; test "$CUSTOM" = kept; test "$JCLI_JUPYTER_SERVER_TOKEN" = "$2"; printf "%s" "$JUPYTER_PATH"',
        "check", str(path), "secret $quoted' token"],
        env={**os.environ, "JUPYTER_PATH": "/other"}, capture_output=True, text=True, check=True)
    assert output.stdout == str(tmp_path / ".jcli") + ":/other"
    assert ".envrc" in subprocess.run(["git", "-C", str(tmp_path), "check-ignore", ".envrc"],
                                    capture_output=True, text=True, check=True).stdout


def test_conflict_and_invalid_input_leave_file_unchanged(tmp_path):
    path = tmp_path / ".envrc"
    original = "export JCLI_JUPYTER_SERVER_URL=http://other:9999\n"
    path.write_text(original)
    with pytest.raises(ValueError, match="outside"):
        initialize(tmp_path)
    assert path.read_text() == original
    path.write_text("export CUSTOM=kept\n")
    with pytest.raises(ValueError, match="credentials"):
        initialize(tmp_path, server_url="http://user:password@localhost")
    assert path.read_text() == "export CUSTOM=kept\n"


def test_cli_project_root_and_serve_binary(tmp_path, monkeypatch):
    (tmp_path / "pixi.toml").write_text('[workspace]\nname="sample"\n')
    nested = tmp_path / "sub"
    nested.mkdir()
    monkeypatch.chdir(nested)
    runner = CliRunner()
    result = runner.invoke(main, ["--json", "setup", "project", "--jupyter-bin", "/bin/echo"])
    assert result.exit_code == 0, result.output
    assert json.loads(result.output)["path"] == str(tmp_path / ".envrc")
    assert "JCLI_JUPYTER_SERVER_TOKEN=" not in result.output
    monkeypatch.setenv("JCLI_JUPYTER_BIN", "/some dir/jupyter")
    monkeypatch.setenv("JCLI_JUPYTER_SERVER_TOKEN", "secret")
    command = runner.invoke(main, ["--json", "serve-cmd", "--serve-backend", "server"])
    assert command.exit_code == 0, command.output
    assert json.loads(command.output)["argv_template"][0] == "/some dir/jupyter"
    assert "secret" not in command.output


def test_tracked_envrc_is_rejected_before_writing(tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    path = tmp_path / ".envrc"
    path.write_text("export CUSTOM=kept")
    subprocess.run(["git", "-C", str(tmp_path), "add", ".envrc"], check=True)
    with pytest.raises(ValueError, match="tracked"):
        initialize(tmp_path)
    assert path.read_text() == "export CUSTOM=kept"


def test_cli_keeps_project_token_over_inherited_environment(tmp_path, monkeypatch):
    (tmp_path / "pixi.toml").write_text('[workspace]\nname="sample"\n')
    initialize(tmp_path, token="project-token")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("JCLI_JUPYTER_SERVER_TOKEN", "other-project-token")
    result = CliRunner().invoke(main, ["setup", "project"])
    assert result.exit_code == 0, result.output
    assert "project-token" in (tmp_path / ".envrc").read_text()
    assert "other-project-token" not in (tmp_path / ".envrc").read_text()


@pytest.mark.parametrize("url", ["http://localhost:bad", "http://localhost:0", "http://localhost/?token=secret"])
def test_bad_server_url_is_not_written(tmp_path, url):
    with pytest.raises(ValueError):
        initialize(tmp_path, server_url=url)
    assert not (tmp_path / ".envrc").exists()


def test_global_server_url_is_respected(tmp_path, monkeypatch):
    (tmp_path / "pixi.toml").write_text('[workspace]\nname="sample"\n')
    monkeypatch.chdir(tmp_path)
    result = CliRunner().invoke(main, ["-s", "http://localhost:9991", "setup", "project"])
    assert result.exit_code == 0, result.output
    assert "http://localhost:9991" in (tmp_path / ".envrc").read_text()
