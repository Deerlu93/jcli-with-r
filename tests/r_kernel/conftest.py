"""Shared R workflows; temporary resources are always removed."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest
from jupyter_jcli.server import ServerClient


@pytest.fixture(scope='session')
def artifacts():
    with tempfile.TemporaryDirectory(prefix='jcli-r-acceptance-') as directory:
        root = Path(directory)
        for name in ('.tmp', 'r-execution', 'r-formats'):
            (root / name).mkdir()
        yield root


@pytest.fixture
def work(artifacts, request):
    with tempfile.TemporaryDirectory(prefix=request.node.name + '-', dir=artifacts / '.tmp') as directory:
        yield Path(directory)


@pytest.fixture
def r_session(jupyter_server, request):
    server = ServerClient(jupyter_server['url'], jupyter_server['token'])
    if 'ir' not in {s['name'] for s in server.list_kernelspecs()}:
        if request.config.getoption('--require-ir'):
            pytest.fail('IRkernel missing; run pixi bootstrap')
        pytest.skip('IRkernel unavailable; required in the Pixi R job')
    command = [sys.executable, '-m', 'jupyter_jcli', '-s', jupyter_server['url'], '-t', jupyter_server['token'], '--json']
    created = subprocess.run(command + ['session', 'create', '--kernel', 'ir', '--name', request.node.name],
                             capture_output=True, text=True, timeout=30, check=True)
    session = json.loads(created.stdout)
    try:
        yield {**jupyter_server, **session, 'command': command, 'server': server}
    finally:
        server.delete_session(session['session_id'])


@pytest.fixture
def r_cli(r_session):
    def run(*args, expected=0):
        result = subprocess.run(r_session['command'] + list(map(str, args)), text=True, capture_output=True, timeout=45)
        assert result.returncode == expected, result.stdout + result.stderr
        return result
    return run


@pytest.fixture
def r_formats(request):
    try:
        import jupytext  # noqa: F401
    except ImportError:
        if request.config.getoption('--require-ir'):
            pytest.fail('jupytext is required for R text acceptance')
        pytest.skip('Install project dependencies for R text acceptance')
