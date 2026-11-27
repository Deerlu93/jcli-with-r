"""Initialize project-local shell configuration without executing existing files."""

import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import subprocess
import tempfile
from urllib.parse import urlparse

import click

from jupyter_jcli.cli import pass_ctx
from jupyter_jcli.output import emit
from jupyter_jcli.project import manifest_for

_START = "# >>> j-cli project >>>"
_END = "# <<< j-cli project <<<"


def initialize(root, *, server_url=None, token=None, jupyter_bin=None):
    root = Path(root).resolve()
    path = root / ".envrc"
    if path.is_symlink():
        raise ValueError("Resolve the existing .envrc symlink before managing this file")
    git_available = shutil.which("git") is not None
    tracked = subprocess.run(["git", "-C", str(root), "ls-files", "--error-unmatch", "--", ".envrc"],
                             capture_output=True, text=True) if git_available else None
    if tracked is not None and tracked.returncode == 0:
        raise ValueError(".envrc is tracked by Git; untrack it before writing private connection settings")
    original = path.read_text() if path.exists() else ""
    if original.count(_START) != original.count(_END) or original.count(_START) > 1:
        raise ValueError("Malformed j-cli block in .envrc")
    match = re.search(re.escape(_START) + r".*?" + re.escape(_END), original, re.S)
    if _START in original and match is None:
        raise ValueError("Malformed j-cli block in .envrc")
    outside = original[:match.start()] + original[match.end():] if match else original
    keys = ("JCLI_JUPYTER_SERVER_URL", "JCLI_JUPYTER_SERVER_TOKEN", "JCLI_JUPYTER_BIN")
    for key in keys:
        if re.search(r"(?m)^\s*(?:export\s+)?" + key + r"\s*=", outside):
            raise ValueError(f"{key} is already configured outside the j-cli block in {path}; reconcile that setting before setup")

    previous = {}
    if match:
        for line in match.group().splitlines():
            if line.startswith("export JCLI_"):
                fields = shlex.split(line)
                if len(fields) == 2:
                    key, value = fields[1].split("=", 1)
                    previous[key] = value
    url = server_url or previous.get(keys[0]) or os.environ.get(keys[0]) or "http://localhost:8888"
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError("Server URL must be an HTTP(S) URL without credentials, query, or fragment")
    try:
        port = parsed.port
    except ValueError as error:
        raise ValueError("Invalid server URL port") from error
    if port is not None and port == 0:
        raise ValueError("Invalid server URL port")
    selected_token = token or previous.get(keys[1]) or os.environ.get(keys[1]) or secrets.token_urlsafe(32)
    binary = jupyter_bin or previous.get(keys[2]) or os.environ.get(keys[2])
    if binary:
        resolved = shutil.which(binary) or str(Path(binary).expanduser())
        if not Path(resolved).is_file() or not os.access(resolved, os.X_OK):
            raise ValueError("Jupyter executable does not exist or is not executable")
        binary = str(Path(resolved).resolve())
    values = {keys[0]: url, keys[1]: selected_token}
    if binary:
        values[keys[2]] = binary
    lines = [_START, *(f"export {key}={shlex.quote(value)}" for key, value in values.items())]
    lines.append('export JUPYTER_PATH=' + shlex.quote(str(root / ".jcli")) + '${JUPYTER_PATH:+:$JUPYTER_PATH}')
    lines += [_END]
    block = "\n".join(lines)
    updated = original[:match.start()] + block + original[match.end():] if match else original + ("\n" if original and not original.endswith("\n") else "") + block + "\n"
    git = subprocess.run(["git", "-C", str(root), "rev-parse", "--git-path", "info/exclude"],
                         capture_output=True, text=True) if git_available else None
    if git is not None and git.returncode == 0:
        exclude = Path(git.stdout.strip())
        if not exclude.is_absolute():
            exclude = root / exclude
        relative = subprocess.run(["git", "-C", str(root), "rev-parse", "--show-prefix"],
                                  capture_output=True, text=True, check=True).stdout.strip()
        rule = "/" + relative + ".envrc"
        content = exclude.read_text() if exclude.exists() else ""
        if rule not in content.splitlines():
            exclude.parent.mkdir(parents=True, exist_ok=True)
            exclude.write_text(content + ("\n" if content and not content.endswith("\n") else "") + rule + "\n")
    if updated != original:
        fd, name = tempfile.mkstemp(dir=root, prefix=".envrc-")
        try:
            with os.fdopen(fd, "w") as handle:
                handle.write(updated)
            os.chmod(name, 0o600)
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)
    return {"status": "ok", "path": str(path), "server_url": url,
            "jupyter_path": str(root / ".jcli"), "next": "direnv allow",
            "changed": updated != original}


@click.command("project")
@click.option("--server-url", default=None)
@click.option("--jupyter-bin", default=None, type=click.Path(dir_okay=False))
@pass_ctx
def project_setup(ctx, server_url, jupyter_bin):
    """Initialize .envrc in the nearest Pixi project; existing unrelated lines are preserved."""
    try:
        root = manifest_for(Path.cwd() / "notebook.ipynb").parent
        result = initialize(root, server_url=server_url or click.get_current_context().find_root().params.get("server_url"), token=click.get_current_context().find_root().params.get("token"), jupyter_bin=jupyter_bin)
    except (OSError, ValueError) as error:
        raise click.ClickException(str(error)) from error
    result["_human"] = f"Configured {result['path']}\nRun direnv allow, then j-cli healthcheck or j-cli serve-cmd --serve-backend server"
    emit(result, ctx.use_json)
