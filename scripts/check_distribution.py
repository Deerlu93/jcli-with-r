"""Validate a built wheel outside the source tree; no installed R on the client."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib

import nbformat
from smoke_kernels import temporary_server


def main():
    repo = Path(__file__).resolve().parents[1]
    version = tomllib.loads((repo / 'pyproject.toml').read_text())['project']['version']
    wheels = sorted((repo / 'dist').glob(f'jupyter_jcli-{version}-*.whl'))
    if len(wheels) != 1:
        raise RuntimeError('Build exactly one wheel for the current version before installation acceptance')
    uv = shutil.which('uv')
    with tempfile.TemporaryDirectory(prefix='jcli-wheel-') as directory:
        work = Path(directory)
        prefix = work / 'client'
        subprocess.run([uv, 'venv', '--python', sys.executable, str(prefix)], check=True)
        python = prefix / 'bin/python'
        cli = prefix / 'bin/j-cli'
        subprocess.run([uv, 'pip', 'install', '--python', str(python), str(wheels[0])], check=True)
        env = {k: v for k, v in os.environ.items() if k not in {'PYTHONPATH', 'R_HOME', 'R_LIBS', 'R_LIBS_USER'}}
        # Do not inherit host R (some Linux runners have /usr/bin/R).
        env['PATH'] = str(prefix / 'bin')
        assert shutil.which('R', path=env['PATH']) is None
        check = subprocess.run([str(python), '-c', 'import jupyter_jcli, jupytext; from tree_sitter_language_pack import get_parser; print(jupyter_jcli.__file__); assert get_parser("r").parse(b"x <- 1").root_node.has_error is False'],
                               cwd=work, env=env, check=True, capture_output=True, text=True)
        assert str(prefix) in check.stdout and 'site-packages' in check.stdout
        with temporary_server() as (url, token):
            def call(*args, expected=0):
                result = subprocess.run([str(cli), '-s', url, '-t', token, '--json', *map(str, args)],
                    cwd=work, env=env, capture_output=True, text=True, timeout=45)
                if result.returncode != expected:
                    raise RuntimeError(result.stdout + result.stderr)
                return result
            session = json.loads(call('session', 'create', '--kernel', 'ir', '--name', 'wheel-acceptance').stdout)
            sid = session['session_id']
            try:
                path = work / 'installed.ipynb'
                nbformat.write(nbformat.v4.new_notebook(
                    cells=[nbformat.v4.new_code_cell('x <- 41; data.frame(result=x + 1)')],
                    metadata={'kernelspec': {'name': 'ir', 'display_name': 'R', 'language': 'R'}}), path)
                call('exec', sid, '--file', path)
                nb = nbformat.read(path, 4)
                assert nb.cells[0].execution_count is not None
                assert '42' in json.dumps(nb.cells[0].outputs)
                call('convert', 'ipynb-to-r', path)
                text = path.with_suffix('.R')
                text.write_text(text.read_text().replace('x <- 41', 'x <- 42'))
                call('convert', 'r-to-ipynb', text)
                call('exec', sid, '--file', text)
                assert '43' in json.dumps(nbformat.read(path, 4).cells[0].outputs)
            finally:
                call('session', 'kill', sid)
        result = {'default_wheel': 'passed', 'client_has_R': False,
                  'source': 'isolated site-packages', 'r_dependencies': 'included by default',
                  'r_formats_roundtrip_execution': 'passed', 'temporary_resources': 'removed on exit'}
    print(json.dumps(result))


if __name__ == '__main__':
    main()
