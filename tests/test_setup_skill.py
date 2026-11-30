"""Skill upgrade preserves the old content and follows the installed package."""

import json
from pathlib import Path

from click.testing import CliRunner

from jupyter_jcli.cli import main


def test_skill_link_backs_up_existing_content_and_is_idempotent(tmp_path, monkeypatch):
    from jupyter_jcli.commands.setup import skill as module

    source = tmp_path / 'packaged'
    source.mkdir()
    (source / 'SKILL.md').write_text('new installed skill')
    monkeypatch.setattr(module, 'packaged_skill', lambda: source)
    project = tmp_path / 'project'
    target = project / '.agents/skills/j-cli'
    target.mkdir(parents=True)
    (target / 'SKILL.md').write_text('user customized skill')
    monkeypatch.chdir(project)
    runner = CliRunner()

    result = runner.invoke(main, ['--json', 'setup', 'skill'])
    assert result.exit_code == 0, result.output
    data = json.loads(result.output)
    assert target.is_symlink() and target.resolve() == source
    assert (Path(data['backup']) / 'SKILL.md').read_text() == 'user customized skill'
    assert (target / 'SKILL.md').read_text() == 'new installed skill'

    again = runner.invoke(main, ['--json', 'setup', 'skill'])
    assert again.exit_code == 0, again.output
    assert json.loads(again.output)['changed'] is False
    assert len(list(target.parent.glob('j-cli.backup-*'))) == 1


def test_skill_refuses_ambiguous_discovery_and_unrelated_directory(tmp_path, monkeypatch):
    from jupyter_jcli.commands.setup import skill as module

    source = tmp_path / 'packaged'
    source.mkdir()
    (source / 'SKILL.md').write_text('installed skill')
    monkeypatch.setattr(module, 'packaged_skill', lambda: source)
    project = tmp_path / 'project'
    for name in ('.agents', '.codex'):
        path = project / name / 'skills/j-cli'
        path.mkdir(parents=True)
        (path / 'SKILL.md').write_text(name)
    monkeypatch.chdir(project)
    runner = CliRunner()
    ambiguous = runner.invoke(main, ['setup', 'skill'])
    assert ambiguous.exit_code != 0 and '--path' in ambiguous.output
    assert not (project / '.agents/skills/j-cli').is_symlink()

    unrelated = tmp_path / 'unrelated'
    unrelated.mkdir()
    (unrelated / 'user-data').write_text('keep')
    rejected = runner.invoke(main, ['setup', 'skill', '--path', str(unrelated)])
    assert rejected.exit_code != 0
    assert (unrelated / 'user-data').read_text() == 'keep'


def test_skill_link_failure_restores_previous_directory(tmp_path, monkeypatch):
    from jupyter_jcli.commands.setup import skill as module

    source = tmp_path / 'packaged'
    source.mkdir()
    (source / 'SKILL.md').write_text('installed skill')
    target = tmp_path / 'existing'
    target.mkdir()
    (target / 'SKILL.md').write_text('keep the old skill')
    monkeypatch.setattr(module, 'packaged_skill', lambda: source)

    def fail(*args, **kwargs):
        raise OSError('link unavailable')

    monkeypatch.setattr(Path, 'symlink_to', fail)
    result = CliRunner().invoke(main, ['setup', 'skill', '--path', str(target)])
    assert result.exit_code != 0
    assert (target / 'SKILL.md').read_text() == 'keep the old skill'
    assert not list(tmp_path.glob('existing.backup-*'))
