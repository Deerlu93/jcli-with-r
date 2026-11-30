"""Explicit namespace migration, checkpoint recovery, and memory authorization."""
import click

from jupyter_jcli.cli import pass_ctx
from jupyter_jcli.output import emit, emit_error
from jupyter_jcli.migration import lifecycle


def _options(function):
    function = click.option('--timeout', type=click.FloatRange(min=0, min_open=True), default=120, show_default=True)(function)
    function = click.option('--format', 'checkpoint_format', type=click.Choice(['auto', 'r-native', 'r-qs2']),
                            default='auto', show_default=True,
                            help='R checkpoint choice; auto prefers qs2 when both runtimes provide it.')(function)
    function = click.option('--type', 'types', multiple=True, help='Python selection: json/numpy/scipy_sparse/pandas/anndata.')(function)
    function = click.option('--object', 'names', multiple=True, help='Migrate selected named objects; default is the complete supported namespace.')(function)
    function = click.option('--to-env', default=None, help='Destination Pixi environment; default is the current binding.')(function)
    return click.argument('notebook', type=click.Path(dir_okay=False))(function)


def _invoke(ctx, function, notebook, **options):
    try:
        result = function(notebook, ctx.config, ctx.server, **options)
        if not ctx.use_json:
            rows = [('FIELD', 'VALUE')]
            for key in ('path', 'action', 'required', 'environment_changed', 'format', 'source_preserved', 'previous_path', 'checkpoint_removed'):
                if key in result:
                    rows.append((key, str(result[key])))
            for key in ('source', 'session'):
                if result.get(key):
                    rows.append((key + '_id', result[key]['session_id']))
            inventory = result.get('objects', {})
            rows.append(('objects', ', '.join(inventory.get('names', [])) or '(none)'))
            for item in inventory.get('unsupported', []):
                rows.append(('unsupported: ' + item['name'], item['reason']))
            if result.get('missing_target_types'):
                rows.append(('missing target types', ', '.join(result['missing_target_types'])))
            result['_human'] = '\n'.join(f'{key:<24} {value}' for key, value in rows)
        emit(result, ctx.use_json)
    except Exception as exc:
        emit_error(getattr(exc, 'code', 'MIGRATION_FAILED'), str(exc), ctx.use_json)


@click.group('migrate')
def migrate():
    """Plan, run, or resume an environment migration; source is preserved by default."""


@migrate.command('plan')
@_options
@pass_ctx
def plan(ctx, notebook, to_env, names, types, checkpoint_format, timeout):
    """Inspect selected objects and destination without exporting or shutting down kernels."""
    _invoke(ctx, lifecycle.plan, notebook, to_env=to_env, names=names or None, types=types or None,
            checkpoint_format=checkpoint_format, timeout=timeout)


@migrate.command('run')
@_options
@click.option('--release-source-after-save', is_flag=True, help='Explicitly authorize source shutdown after the checkpoint is saved and verified, before destination startup.')
@click.option('--resume', is_flag=True, help='Resume the recorded recovery checkpoint and its original selection.')
@pass_ctx
def run(ctx, notebook, to_env, names, types, checkpoint_format, timeout, release_source_after_save, resume):
    """Move memory to the destination; successful imports hand over only the notebook path."""
    _invoke(ctx, lifecycle.run, notebook, to_env=to_env, names=names or None, types=types or None,
            checkpoint_format=checkpoint_format, timeout=timeout,
            release_source_after_save=release_source_after_save, resume=resume)
