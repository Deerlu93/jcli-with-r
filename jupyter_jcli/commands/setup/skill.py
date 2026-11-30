"""Link the discovered skill location to this installation's packaged skill."""

from datetime import datetime, timezone
from pathlib import Path
import os
import sys

import click

from jupyter_jcli.cli import pass_ctx
from jupyter_jcli.output import emit


def packaged_skill() -> Path:
    installed = Path(sys.prefix) / 'share/jupyter-jcli/skills/j-cli'
    source = Path(__file__).resolve().parents[3] / 'skills/j-cli'
    for path in (installed, source):
        if (path / 'SKILL.md').is_file():
            return path.resolve()
    raise click.ClickException('This installation does not contain the j-cli skill')


def discover_skill() -> Path:
    def choose(candidates):
        existing = [path for path in candidates if path.exists() or path.is_symlink()]
        if len(existing) > 1:
            raise click.ClickException('Multiple j-cli skills found; choose the existing location with --path: '
                                       + ', '.join(map(str, existing)))
        return existing[0] if existing else None

    cwd = Path.cwd()
    for parent in (cwd, *cwd.parents):
        found = choose([parent / '.agents/skills/j-cli', parent / '.codex/skills/j-cli'])
        if found:
            return found
    codex = Path(os.environ.get('CODEX_HOME', Path.home() / '.codex'))
    found = choose([codex / 'skills/j-cli', Path.home() / '.agents/skills/j-cli'])
    return found or cwd / '.agents/skills/j-cli'


@click.command('skill')
@click.option('--path', type=click.Path(path_type=Path, file_okay=False),
              help='Existing skill location; otherwise discover it or use the current project.')
@pass_ctx
def skill(ctx, path: Path | None):
    """Back up an existing skill and link it to the installed package."""
    source = packaged_skill()
    target = (path or discover_skill()).expanduser().absolute()
    if target == source:
        raise click.ClickException('The discovery path must differ from the packaged skill directory')
    if source.is_relative_to(target):
        raise click.ClickException('The skill path cannot contain the package installation')
    if target.is_symlink() and target.resolve() == source:
        emit({'path': str(target), 'source': str(source), 'backup': None,
              'changed': False, '_human': f'Skill already linked: {target}'}, use_json=ctx.use_json)
        return
    if target.is_dir() and not (target / 'SKILL.md').is_file():
        raise click.ClickException('The existing directory is not a skill; choose its j-cli subdirectory')
    target.parent.mkdir(parents=True, exist_ok=True)
    backup = None
    if target.exists() or target.is_symlink():
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
        backup = target.with_name(f'{target.name}.backup-{stamp}')
        target.rename(backup)
    try:
        target.symlink_to(source, target_is_directory=True)
    except OSError:
        if backup:
            backup.rename(target)
        raise
    emit({'path': str(target), 'source': str(source), 'backup': str(backup) if backup else None,
          'changed': True, '_human': f'Linked skill: {target} -> {source}'
          + (f'\nPrevious skill retained: {backup}' if backup else '')}, use_json=ctx.use_json)
