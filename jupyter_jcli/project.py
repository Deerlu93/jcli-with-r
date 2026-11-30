"""Local Pixi bindings; only project files and the selected environment matter."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
from urllib.parse import urlparse


class ProjectError(ValueError):
    pass


def _identity(server_url: str) -> str:
    parsed = urlparse(server_url)
    return f'{parsed.scheme}://local:{parsed.port or (443 if parsed.scheme == "https" else 80)}{parsed.path.rstrip("/")}'


def _notebook_path(notebook: str | Path, root: Path) -> Path:
    raw = Path(notebook)
    if not raw.is_absolute():
        parsed = PurePosixPath(str(notebook))
        if '..' in parsed.parts or '\\' in str(notebook):
            raise ProjectError('Notebook path must not contain traversal or Windows separators')
        raw = root / raw
    path = raw.resolve()
    if not path.is_file() or path.suffix != '.ipynb':
        raise ProjectError('An existing .ipynb notebook is required')
    if not path.is_relative_to(root):
        raise ProjectError('Notebook is outside the server root')
    return path


def write_json(path: Path, value: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + '.tmp')
    temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n')
    temporary.chmod(0o600)
    os.replace(temporary, path)


def update_notebook_kernel(binding: dict) -> None:
    """Update only the explicit binding, preserving current cells and outputs."""
    import nbformat
    from jupyter_jcli.notebook_writer import _atomic_replace_notebook, notebook_fingerprint
    path = Path(binding['server_root']) / binding['path']
    fingerprint = notebook_fingerprint(path)
    notebook = nbformat.read(path, as_version=4)
    notebook.metadata.kernelspec = {
        'name': binding['kernel'],
        'display_name': binding.get('display_name') or f'{Path(binding["manifest"]).parent.name} / {binding["environment"]} / {binding["runtime"]}',
        'language': 'R' if binding['runtime'] == 'r' else 'python',
    }
    _atomic_replace_notebook(notebook, path, expected_fingerprint=fingerprint)


def manifest_for(notebook: str | Path) -> Path:
    path = Path(notebook).resolve()
    for directory in (path.parent, *path.parents):
        if (directory / 'pixi.toml').is_file():
            return directory / 'pixi.toml'
        pyproject = directory / 'pyproject.toml'
        if pyproject.is_file() and '[tool.pixi.' in pyproject.read_text():
            return pyproject
    raise ProjectError('No Pixi project found above the notebook')


def _pixi(manifest: Path, *args: str) -> dict:
    result = subprocess.run(['pixi', *args, '--manifest-path', str(manifest)],
                            text=True, capture_output=True, timeout=60)
    if result.returncode:
        raise ProjectError(result.stderr.strip() or 'Pixi command failed')
    return json.loads(result.stdout)


def environment(manifest: Path, name: str) -> dict:
    info = _pixi(manifest, 'info', '--json')
    selected = next((e for e in info['environments_info'] if e['name'] == name), None)
    if selected is None:
        raise ProjectError(f'Unknown Pixi environment: {name}')
    prefix = Path(selected['prefix']).resolve()
    if not prefix.is_dir():
        raise ProjectError(f'Environment is not installed: {prefix}; run pixi install -e {name}')
    return prefix_environment(prefix, name)


def prefix_environment(prefix: Path, name: str) -> dict:
    packages = []
    for file in sorted((prefix / 'conda-meta').glob('*.json')):
        record = json.loads(file.read_text())
        packages.append(('conda', record['name'], record['version'], record.get('build', '')))
    for file in sorted(prefix.glob('lib/python*/site-packages/*.dist-info/METADATA')):
        metadata = file.read_text(errors='replace')
        values = dict(re.findall(r'^(Name|Version): (.+)$', metadata, re.MULTILINE))
        packages.append(('python', values.get('Name', file.parent.name), values.get('Version', '')))
    for file in sorted((prefix / 'lib/R/library').glob('*/DESCRIPTION')):
        metadata = file.read_text(errors='replace')
        values = dict(re.findall(r'^(Package|Version): (.+)$', metadata, re.MULTILINE))
        packages.append(('r', values.get('Package', file.parent.name), values.get('Version', '')))
    snapshot = hashlib.sha256(json.dumps([str(prefix), packages], sort_keys=True).encode()).hexdigest()
    return {'name': name, 'prefix': str(prefix), 'snapshot': snapshot}


def local_server_root(server_url: str, explicit: str | None = None) -> Path:
    parsed = urlparse(server_url)
    if parsed.hostname not in {'localhost', '127.0.0.1', '::1'}:
        raise ProjectError('Project bindings support a local Jupyter Server only')
    if explicit:
        root = Path(explicit).resolve()
        if not root.is_dir():
            raise ProjectError(f'Server root does not exist: {root}')
        return root
    from jupyter_core.paths import jupyter_runtime_dir
    roots = set()
    for file in Path(jupyter_runtime_dir()).glob('jpserver-*.json'):
        try:
            record = json.loads(file.read_text())
            other = urlparse(record['url'])
            if (other.port or 80) == (parsed.port or 80) and other.path.rstrip('/') == parsed.path.rstrip('/'):
                roots.add(Path(record['root_dir']).resolve())
        except (ValueError, KeyError, OSError):
            continue
    if len(roots) != 1:
        raise ProjectError('Cannot determine the local server root; pass --server-root to bind')
    return roots.pop()


def load_binding(notebook: str | Path, server_url: str) -> tuple[Path, dict, dict]:
    path = Path(notebook).resolve()
    def locate(path):
        for parent in path.parents:
            candidate = parent / '.jcli/bindings.json'
            if candidate.is_file():
                state = json.loads(candidate.read_text())
                if any(Path(item['server_root']) / item['path'] == path or
                       item['path'] == str(notebook) for item in state.values()):
                    return candidate
        return None

    state_path = locate(path)
    if state_path is None:
        path = _notebook_path(notebook, local_server_root(server_url))
        state_path = locate(path)
    if state_path is None:
        raise ProjectError('Notebook is not bound; run j-cli bind first')
    state = json.loads(state_path.read_text())
    matches = [b for b in state.values()
               if b['server'] == _identity(server_url)
               and (Path(b['server_root']) / b['path'] == path
                    or b['path'] == str(PurePosixPath(str(notebook))))]
    binding = matches[0] if len(matches) == 1 else None
    if binding is None:
        raise ProjectError('Notebook is not bound; run j-cli bind first')
    local_server_root(server_url, binding['server_root'])
    if _identity(server_url) != binding['server']:
        raise ProjectError('Binding belongs to another server URL; bind explicitly for this server')
    return state_path, state, binding


def write_spec(manifest: Path, env: dict, runtime: str, name: str | None = None) -> dict:
    if runtime not in {'r', 'python'}:
        raise ProjectError('Runtime must be r or python')
    name = name or f'jcli-{manifest.parent.name}-{env["name"]}-{runtime}'.lower()
    name = re.sub('[^a-z0-9._-]+', '-', name.lower()).strip('-')
    if not name:
        raise ProjectError('Empty kernelspec name')
    prefix = Path(env['prefix'])
    executable = prefix / ('bin/R' if runtime == 'r' else 'bin/python')
    if not executable.is_file():
        raise ProjectError(f'Runtime executable not found: {executable}')
    manager = env.get('manager', 'pixi')
    activation = {}
    argv = [str(executable), '--slave', '-e', 'IRkernel::main()', '--args', '{connection_file}'] if runtime == 'r' else [str(executable), '-m', 'ipykernel_launcher', '-f', '{connection_file}']
    if manager == 'pixi':
        variables = _pixi(manifest, 'shell-hook', '-e', env['name'], '--as-is', '--json')['environment_variables']
        activation = {key: value for key, value in variables.items() if value is not None}
    elif manager == 'uv':
        activation = {'VIRTUAL_ENV': str(prefix), 'PATH': str(prefix / 'bin') + os.pathsep + os.environ.get('PATH', os.defpath)}
    else:
        argv = [env['launcher'], 'run', '-p', str(prefix), *argv]
    root = Path(env.get('project_root', manifest.parent))
    display = env.get('display_name') or f'{root.name} / {env["name"]} / {runtime}'
    spec_path = root / '.jcli/kernels' / name / 'kernel.json'
    write_json(spec_path, {'argv': argv, 'display_name': display,
                          'language': 'R' if runtime == 'r' else 'python', 'env': activation})
    return {'name': name, 'jupyter_path': str(root / '.jcli'), 'path': str(spec_path)}


def external_environment(manager, selector, by_name):
    launcher = shutil.which(manager) if manager != 'uv' else None
    if manager != 'uv' and not launcher:
        raise ProjectError(f'{manager} executable not found')
    prefix = Path(selector).expanduser().resolve()
    if by_name:
        # Resolve with the selected manager, including its configured root prefix.
        result = subprocess.run([launcher, 'run', '-n', selector, '/usr/bin/printenv', 'CONDA_PREFIX'],
                                capture_output=True, text=True, timeout=60)
        if result.returncode or not Path(result.stdout.strip()).is_absolute():
            raise ProjectError(f'Cannot resolve {manager} environment {selector}: {result.stderr.strip()}')
        prefix = Path(result.stdout.strip()).resolve()
    marker = 'pyvenv.cfg' if manager == 'uv' else 'conda-meta'
    if not (prefix / marker).exists():
        raise ProjectError(f'Invalid {manager} environment at {prefix}: missing {marker}')
    name = selector if by_name else prefix.name
    if not by_name and name.strip('.') in {'venv', 'env'}:
        name = f'{prefix.parent.name}-{name.strip(".")}'
    return {**prefix_environment(prefix, name), 'manager': manager, 'launcher': launcher}


def bound_environment(binding):
    if binding.get('manager', 'pixi') == 'pixi':
        env = environment(Path(binding['manifest']), binding['environment'])
    else:
        env = external_environment(binding['manager'], binding['prefix'], False)
    return {**env, **{k: binding[k] for k in ('project_root', 'display_name') if k in binding}}


def binding_anchor(binding):
    return Path(binding['manifest']) if binding.get('manifest') else Path(binding['project_root'])


def notebook_display_name(manager, environment_name, root, notebook, runtime):
    relative = notebook.relative_to(root)
    return f'{manager}_{environment_name}_{runtime}-{root.name}/{relative.as_posix()}'


def bind(notebook: str, env_name: str, runtime: str | None, server_url: str,
         *, server_root: str | None = None, kernel: str | None = None, server=None, manager='pixi', by_name=False, manifest_path=None, project_root=None) -> dict:
    root = local_server_root(server_url, server_root)
    path = _notebook_path(notebook, root)
    manifest = None
    if manager == 'pixi':
        manifest = Path(manifest_path).resolve() if manifest_path else manifest_for(path)
        if not manifest.is_file():
            raise ProjectError(f'Manifest not found: {manifest}')
    if project_root:
        owner = Path(project_root).resolve()
    elif manager == 'pixi' and not manifest_path:
        owner = manifest.parent
    else:
        markers = ('pixi.toml', 'pyproject.toml', 'uv.lock', 'environment.yml', '.git')
        owner = next((d for d in path.parents if any((d / m).exists() for m in markers)), None)
    if owner is None or owner not in path.parents:
        raise ProjectError('Specify a --project-root containing the notebook')
    if bool(runtime) == bool(kernel):
        raise ProjectError('Choose exactly one of --runtime or --kernel')
    if kernel:
        languages = set()
        if server is not None:
            for item in server.list_kernelspecs():
                if item['name'].lower() == kernel.lower():
                    languages.add(item['language'].lower())
        metadata = json.loads(path.read_text()).get('metadata', {})
        declared = metadata.get('kernelspec', {}).get('language') or metadata.get('language_info', {}).get('name')
        if declared:
            languages.add(declared.lower())
        if len(languages) != 1 or not languages <= {'r', 'python'}:
            raise ProjectError('Cannot infer one supported language from --kernel and notebook metadata; use --runtime')
        runtime = languages.pop()
    try:
        relative = path.relative_to(root).as_posix()
    except ValueError as exc:
        raise ProjectError('Notebook is outside the server root') from exc
    state_path = owner / '.jcli/bindings.json'
    state = json.loads(state_path.read_text()) if state_path.exists() else {}
    previous = state.get(relative, {})
    if previous.get('migration'):
        raise ProjectError('A recoverable migration exists; resume it before rebinding')
    if previous.get('server_root') and previous['server_root'] != str(root):
        raise ProjectError('This notebook path is already bound to another Server root in this project')
    env = environment(manifest, env_name) if manifest else external_environment(manager, env_name, by_name)
    if manager == 'uv' and runtime != 'python':
        raise ProjectError('uv environments require Python')
    display = notebook_display_name(manager, env['name'], owner, path, runtime)
    digest = hashlib.sha256(os.fsencode(path) + b'\0' + runtime.encode()).hexdigest()[:16]
    env.update(project_root=str(owner), display_name=display)
    spec = write_spec(manifest or owner, env, runtime, f'jcli-{digest}')
    binding = {'manifest': str(manifest) if manifest else None, 'environment': env['name'],
               'project_root': str(owner), 'display_name': display, 'prefix': env['prefix'], 'manager': manager, 'runtime': runtime,
               'kernel': spec['name'], 'server_root': str(root), 'server': _identity(server_url),
               'path': relative, 'snapshot': env['snapshot']}
    if previous.get('session'):
        binding['session'] = previous['session']
    state[relative] = binding
    write_json(state_path, state)
    update_notebook_kernel(binding)
    return {**binding, 'jupyter_path': spec['jupyter_path'],
            'server_instruction': f'Start Jupyter with JUPYTER_PATH={spec["jupyter_path"]} (append any existing JUPYTER_PATH)'}


def path_session(server, path: str) -> dict | None:
    matches = [session for session in server.list_sessions() if session.get('path') == path]
    if len(matches) > 1:
        raise ProjectError(f'Multiple sessions use {path}; choose an explicit session ID')
    return matches[0] if matches else None


def status(notebook: str, server_url: str, server, *, token=None) -> dict:
    _, _, binding = load_binding(notebook, server_url)
    current = bound_environment(binding)
    session = path_session(server, binding['path'])
    tracked = binding.get('session', {})
    snapshot = tracked.get('snapshot', binding['snapshot']) if session else binding['snapshot']
    changed = snapshot != current['snapshot'] or bool(session and session['kernel_name'] != binding['kernel'])
    memory_count = None
    if changed and session and session.get('kernel_state') != 'busy':
        from jupyter_jcli.kernel import kernel_connection
        from jupyter_jcli.migration.providers import inspect_namespace
        with kernel_connection(server_url, token, session['kernel_id']) as kernel:
            memory_count = inspect_namespace(kernel, binding['runtime'], timeout=30)['count']
    return {'path': binding['path'], 'prefix': current['prefix'], 'display_name': binding.get('display_name'), 'environment': binding['environment'], 'runtime': binding['runtime'],
            'kernel': binding['kernel'], 'environment_changed': changed,
            'live_memory_count': memory_count,
            'migration_required': bool(changed and session and memory_count),
            'inspection_deferred': bool(changed and session and memory_count is None),
            'session': session, 'recovery': binding.get('migration'), 'snapshot': current['snapshot']}


def ensure(notebook: str, server_url: str, server, *, token=None) -> dict:
    state_path, state, binding = load_binding(notebook, server_url)
    info = status(notebook, server_url, server, token=token)
    if binding.get('migration'):
        raise ProjectError('A recoverable migration exists; use migrate run NOTEBOOK --resume')
    if info['inspection_deferred']:
        raise ProjectError('Source kernel is busy; wait before reconciling its changed environment')
    if info['migration_required']:
        raise ProjectError('Environment changed while a session is alive; run migrate plan, then migrate run')
    if info['session']:
        if info['environment_changed']:
            raise ProjectError('Environment changed but the session is empty; run env reconcile to replace it')
        return {**info['session'], 'reused': True}
    write_spec(binding_anchor(binding), bound_environment(binding), binding['runtime'], binding['kernel'])
    created = server.create_session(binding['kernel'], path=binding['path'])
    binding['snapshot'] = info['snapshot']
    binding['session'] = {'session_id': created['session_id'], 'kernel_id': created['kernel_id'], 'snapshot': info['snapshot']}
    write_json(state_path, state)
    return {**created, 'reused': False}


def reconcile(notebook: str, server_url: str, server, *, token=None) -> dict:
    state_path, state, binding = load_binding(notebook, server_url)
    result = status(notebook, server_url, server, token=token)
    if binding.get('migration'):
        raise ProjectError('A recoverable migration exists; use migrate run NOTEBOOK --resume')
    if result['inspection_deferred']:
        raise ProjectError('Source kernel is busy; wait before reconciling its changed environment')
    if result['migration_required']:
        return {**result, 'action': 'migration_required', 'message': 'Live memory is preserved; run migrate plan'}
    env = bound_environment(binding)
    write_spec(binding_anchor(binding), env, binding['runtime'], binding['kernel'])
    binding['snapshot'] = env['snapshot']
    write_json(state_path, state)
    if result['environment_changed'] and result['session']:
        server.delete_session(result['session']['session_id'])
        created = server.create_session(binding['kernel'], path=binding['path'])
        binding['session'] = {'session_id':created['session_id'], 'kernel_id':created['kernel_id'], 'snapshot':env['snapshot']}
        write_json(state_path, state)
        return {**result, 'action':'empty_session_replaced', 'session':created}
    return {**result, 'action': 'reconciled'}
