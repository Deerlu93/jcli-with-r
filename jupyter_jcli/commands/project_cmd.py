"""Project-local binding and environment inspection commands."""
import click

from jupyter_jcli.cli import pass_ctx
from jupyter_jcli.output import emit, emit_error
from jupyter_jcli import project


def _emit_call(ctx, function, *args, **kwargs):
    try:
        result = function(*args, **kwargs)
        if not ctx.use_json:
            rows = [('FIELD', 'VALUE')]
            for key in ('path', 'environment', 'runtime', 'kernel', 'environment_changed',
                        'live_memory_count', 'migration_required', 'inspection_deferred', 'action'):
                if key in result:
                    rows.append((key, str(result[key])))
            if result.get('session'):
                rows.append(('session_id', result['session']['session_id']))
            if result.get('recovery'):
                rows.append(('recovery', result['recovery'].get('checkpoint', 'export incomplete; source preserved')))
            if result.get('server_instruction'):
                rows.append(('server', result['server_instruction']))
            result['_human'] = '\n'.join(f'{key:<24} {value}' for key, value in rows)
        emit(result, ctx.use_json)
    except Exception as exc:
        emit_error('PROJECT_ERROR', str(exc), ctx.use_json)


@click.command('bind')
@click.argument('notebook', type=click.Path(dir_okay=False))
@click.option('--env', 'environment', required=True, help='Installed Pixi environment name.')
@click.option('--runtime', type=click.Choice(['r', 'python']))
@click.option('--kernel', default=None, help='Explicit kernelspec; infer one language from the spec/notebook instead of --runtime.')
@click.option('--server-root', type=click.Path(exists=True, file_okay=False), default=None)
@pass_ctx
def bind_cmd(ctx, notebook, environment, runtime, kernel, server_root):
    """Bind NOTEBOOK to an installed project Pixi environment."""
    _emit_call(ctx, project.bind, notebook, environment, runtime, ctx.config.server_url,
               server_root=server_root, kernel=kernel, server=ctx.server)


@click.command('status')
@click.argument('notebook', type=click.Path(dir_okay=False))
@pass_ctx
def status_cmd(ctx, notebook):
    """Report binding, selected environment drift, and the live session."""
    _emit_call(ctx, project.status, notebook, ctx.config.server_url, ctx.server, token=ctx.config.token)


@click.group('env')
def env_cmd():
    """Reconcile project environment bindings."""


@env_cmd.command('reconcile')
@click.argument('notebook', type=click.Path(dir_okay=False))
@pass_ctx
def reconcile_cmd(ctx, notebook):
    """Refresh a binding while preserving live user memory."""
    _emit_call(ctx, project.reconcile, notebook, ctx.config.server_url, ctx.server, token=ctx.config.token)
