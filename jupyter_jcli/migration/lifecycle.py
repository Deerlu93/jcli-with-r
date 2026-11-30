"""Checkpoint, import, and hand over notebook paths without changing old kernels."""
from __future__ import annotations

import hashlib
from pathlib import Path, PurePosixPath
import shutil
import tempfile
from uuid import uuid4

from jupyter_jcli.kernel import kernel_connection
from jupyter_jcli.project import (
    ProjectError, bound_environment, binding_anchor, notebook_display_name, environment, load_binding, path_session, write_json, write_spec, update_notebook_kernel,
)
from jupyter_jcli.migration import providers


def _connection(config, kernel_id):
    return kernel_connection(config.server_url, config.token, kernel_id)


def _checksum(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def _assert_source_identity(source, current):
    if current is None or current['kernel_id'] != source['kernel_id']:
        raise ProjectError('Source session kernel identity changed; refusing to release or rename it')


def _choose_format(runtime, source_probe, target_probe, requested):
    priority = ('r-qs2', 'r-native') if runtime == 'r' else ('python-archive',)
    if requested != 'auto' and requested not in priority:
        raise ProjectError(f'Format {requested!r} does not support runtime {runtime!r}')
    common = [value for value in priority
              if value in source_probe['formats'] and value in target_probe['formats']]
    if requested != 'auto':
        if requested not in common:
            raise ProjectError(f'Requested format {requested!r} is not available on both runtimes')
        return requested
    if not common:
        raise ProjectError('Source and destination have no compatible checkpoint format')
    return common[0]


def _target_environment(binding, name):
    if binding.get('manager', 'pixi') == 'pixi':
        target = environment(Path(binding['manifest']), name or binding['environment'])
        if binding.get('project_root') and target['name'] != binding['environment']:
            root = Path(binding['project_root'])
            notebook = Path(binding['server_root']) / binding['path']
            target.update(project_root=str(root), display_name=notebook_display_name(
                'pixi', target['name'], root, notebook, binding['runtime']))
            return target
        return {**target, **{k: binding[k] for k in ('project_root', 'display_name') if k in binding}}
    if name and name != binding['environment']:
        raise ProjectError('--to-env selects a named Pixi environment; cross-environment migration requires Pixi')
    return {**bound_environment(binding), 'name': binding['environment']}


def plan(notebook, config, server, *, to_env=None, names=None, types=None,
         checkpoint_format='auto', timeout=120):
    _, _, binding = load_binding(notebook, config.server_url)
    target = _target_environment(binding, to_env)
    source = path_session(server, binding['path'])
    if not source:
        return {'required': False, 'reason': 'no_live_session', 'path': binding['path'], 'target': target}
    if source.get('kernel_state') == 'busy':
        raise ProjectError('Source kernel is busy; wait for its current execution to finish')
    with _connection(config, source['kernel_id']) as kernel:
        source_probe = providers.probe(kernel, binding['runtime'], timeout=min(timeout, 30))
        inventory = providers.inspect_namespace(kernel, binding['runtime'], names=names, types=types, timeout=timeout)
    target_probe = providers.probe_environment(Path(target['prefix']), binding['runtime'], timeout=min(timeout, 30))
    selected_format = _choose_format(binding['runtime'], source_probe, target_probe, checkpoint_format)
    missing_types = sorted(set(inventory.get('required_types', [])) - set(target_probe.get('available_types', [])))
    snapshot = binding.get('session', {}).get('snapshot', binding['snapshot'])
    changed = target['name'] != binding['environment'] or snapshot != target['snapshot'] or source['kernel_name'] != binding['kernel']
    return {'required': bool(changed and inventory['count']), 'environment_changed': changed,
            'path': binding['path'], 'runtime': binding['runtime'], 'source': source,
            'target': target, 'objects': inventory, 'source_probe': source_probe,
            'target_probe': target_probe, 'missing_target_types': missing_types, 'format': selected_format,
            'source_preserved_by_default': True,
            'release_source_after_save_requires_explicit_flag': True}


def run(notebook, config, server, *, to_env=None, names=None, types=None,
        checkpoint_format='auto', release_source_after_save=False, resume=False, timeout=120):
    state_path, state, binding = load_binding(notebook, config.server_url)
    journal = binding.get('migration')
    if journal and not resume:
        raise ProjectError('Recovery checkpoint exists; use migrate run NOTEBOOK --resume')
    if resume and not journal:
        raise ProjectError('No recovery checkpoint is recorded for this notebook')
    if resume and (to_env or names or types or checkpoint_format != 'auto'):
        raise ProjectError('Resume uses the saved target, selection and format; do not pass --to-env/--object/--type/--format')
    if not resume:
        details = plan(notebook, config, server, to_env=to_env, names=names, types=types,
                       checkpoint_format=checkpoint_format, timeout=timeout)
        if not details['required']:
            return {**details, 'action': 'migration_not_required'}
        if details.get('objects', {}).get('unsupported'):
            raise ProjectError('Unsupported objects: ' + '; '.join(f'{x["name"]}: {x["reason"]}' for x in details['objects']['unsupported']))
        if details.get('missing_target_types'):
            raise ProjectError('Destination lacks required object types: ' + ', '.join(details['missing_target_types']))
        target = details['target']
        checkpoint_dir = Path(tempfile.mkdtemp(prefix='migration-', dir=state_path.parent))
        # Persist intent before any kernel creation or source shutdown.
        journal = {'directory': str(checkpoint_dir), 'source': details['source'],
                   'target': target, 'runtime': binding['runtime'], 'path': binding['path'],
                   'names': list(names) if names else None, 'types': list(types) if types else None,
                   'format_request': checkpoint_format,
                   'stage': 'planned', 'source_released': False,
                   'source_probe': details['source_probe']}
        binding['migration'] = journal
        write_json(state_path, state)
    else:
        target = _target_environment(binding, journal['target']['name'])
        if target['snapshot'] != journal['target']['snapshot']:
            raise ProjectError('Recovery target environment changed again; restore the recorded environment before resuming')
        if journal.get('stage') == 'committed':
            update_notebook_kernel(binding)
            if Path(journal['directory']).exists():
                shutil.rmtree(journal['directory'])
            binding.pop('migration')
            write_json(state_path, state)
            return {'action':'migration_cleanup_completed', 'checkpoint_removed':True}
        if 'checkpoint' in journal:
            checkpoint = Path(journal['checkpoint'])
            if not checkpoint.is_file() or _checksum(checkpoint) != journal['checksum']:
                raise ProjectError('Recovery checkpoint is missing or changed; source will not be released')
        active = {item['session_id']: item for item in server.list_sessions()}
        if journal['source']['session_id'] in active:
            _assert_source_identity(journal['source'], active[journal['source']['session_id']])
        previous_candidate = journal.get('candidate')
        if previous_candidate and previous_candidate['session_id'] in active:
            actual = active[previous_candidate['session_id']]
            if actual['kernel_id'] != previous_candidate['kernel_id'] or actual['session_id'] == journal['source']['session_id']:
                raise ProjectError('Recorded candidate identity changed; inspect sessions before resuming')
            server.delete_session(actual['session_id'])
        if journal['source']['session_id'] not in active:
            if 'checkpoint' not in journal:
                raise ProjectError('Source session disappeared before a checkpoint was saved')
            journal['source_released'] = True
            write_json(state_path, state)
    source = journal['source']
    original_binding = dict(binding)
    candidate = None
    switched_source = False
    committed = False
    try:
        spec = write_spec(binding_anchor(binding), target, binding['runtime'],
                          binding['kernel'] if binding.get('display_name') else None)
        candidate_path = str(PurePosixPath(binding['path']).with_name(f'.jcli-candidate-{uuid4()}.ipynb'))
        # Normal mode starts/probes the destination before exporting, keeping source live.
        # Low-memory mode probes the installed destination runtime without allocating a kernel.
        if release_source_after_save and not journal['source_released']:
            from jupyter_jcli.migration.providers import probe_environment
            target_probe = probe_environment(Path(target['prefix']), binding['runtime'], timeout=30)
        else:
            candidate = server.create_session(spec['name'], path=candidate_path)
            journal['candidate'] = candidate
            write_json(state_path, state)
            with _connection(config, candidate['kernel_id']) as kernel:
                target_probe = providers.probe(kernel, binding['runtime'], timeout=min(timeout, 30))
        if 'checkpoint' not in journal:
            checkpoint_format = _choose_format(binding['runtime'], journal['source_probe'], target_probe,
                                                journal.get('format_request', 'auto'))
            checkpoint = Path(journal['directory']) / {'r-qs2':'namespace.qs2', 'r-native':'namespace.rds', 'python-archive':'namespace.zip'}[checkpoint_format]
            with _connection(config, source['kernel_id']) as kernel:
                exported = providers.export_namespace(kernel, binding['runtime'], checkpoint,
                    format=checkpoint_format, names=journal['names'], types=journal['types'], timeout=timeout)
            if not checkpoint.is_file() or checkpoint.stat().st_size == 0:
                raise ProjectError('Export returned without a nonempty checkpoint; source is preserved')
            journal.update(checkpoint=str(checkpoint), format=checkpoint_format,
                           checksum=_checksum(checkpoint), exported=exported, stage='saved')
            write_json(state_path, state)
        if release_source_after_save and not journal['source_released']:
            if _checksum(Path(journal['checkpoint'])) != journal['checksum']:
                raise ProjectError('Checkpoint changed; source will not be released')
            _assert_source_identity(source, next((s for s in server.list_sessions()
                                    if s['session_id'] == source['session_id']), None))
            server.delete_session(source['session_id'])
            journal['source_released'] = True
            journal['stage'] = 'source_released'
            write_json(state_path, state)
        if candidate is None:
            candidate = server.create_session(spec['name'], path=candidate_path)
            journal['candidate'] = candidate
            write_json(state_path, state)
            with _connection(config, candidate['kernel_id']) as kernel:
                target_probe = providers.probe(kernel, binding['runtime'], timeout=min(timeout, 30))
        if journal['format'] not in target_probe['formats']:
            raise ProjectError('Destination cannot read the saved checkpoint format')
        with _connection(config, candidate['kernel_id']) as kernel:
            imported = providers.import_namespace(kernel, binding['runtime'], Path(journal['checkpoint']),
                format=journal['format'], timeout=timeout)
        if imported['count'] != journal['exported']['count'] or sorted(imported['names']) != sorted(journal['exported']['names']):
            raise ProjectError('Destination object names/count differ from the checkpoint')
        journal['stage'] = 'imported'
        write_json(state_path, state)
        # PATCHing a session's kernel shuts down the old kernel in Jupyter Server.
        # Rename session paths instead; preserve source memory unless explicitly released.
        if not journal['source_released']:
            _assert_source_identity(source, next((s for s in server.list_sessions()
                                    if s['session_id'] == source['session_id']), None))
            previous_path = f'.jcli/previous/{uuid4()}.ipynb'
            server.rename_session(source['session_id'], previous_path)
            switched_source = True
        server.rename_session(candidate['session_id'], binding['path'])
        binding.update(environment=target['name'], prefix=target['prefix'], kernel=spec['name'], snapshot=target['snapshot'],
                       session={'session_id':candidate['session_id'], 'kernel_id':candidate['kernel_id'], 'snapshot':target['snapshot']})
        if 'display_name' in target:
            binding['display_name'] = target['display_name']
        journal['stage'] = 'committed'
        write_json(state_path, state)
        committed = True
        update_notebook_kernel(binding)
        shutil.rmtree(journal['directory'])
        binding.pop('migration', None)
        write_json(state_path, state)
        return {'action':'migrated', 'path':binding['path'], 'source':source, 'format':journal['format'],
                'source_preserved':not journal['source_released'],
                'previous_path':previous_path if not journal['source_released'] else None,
                'session':{**candidate, 'path':binding['path']}, 'objects':imported,
                'checkpoint_removed':True}
    except Exception as exc:
        # The only durable recovery data is this checkpoint and its existing binding entry.
        if committed:
            raise ProjectError(f'Migration succeeded but checkpoint cleanup failed: {exc}; use migrate run NOTEBOOK --resume to finish cleanup') from exc
        if switched_source:
            try:
                server.rename_session(source['session_id'], binding['path'])
            except Exception as rollback:
                journal['rollback_error'] = str(rollback)
        if candidate:
            try:
                server.delete_session(candidate['session_id'])
            except Exception as cleanup:
                journal['candidate_cleanup_error'] = str(cleanup)
        journal['error'] = str(exc)
        binding.clear()
        binding.update(original_binding)
        binding['migration'] = journal
        write_json(state_path, state)
        raise ProjectError(f'Migration failed: {exc}. Source released: {journal["source_released"]}. Recovery: {journal.get("checkpoint", journal["directory"])}; use migrate run NOTEBOOK --resume') from exc
