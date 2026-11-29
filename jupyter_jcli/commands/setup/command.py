"""jcli setup — install integrations (e.g. Claude Code hooks)."""

import click

from .dsh import dsh
from .git import git_setup
from .hooks import claude, codex
from .opencode import opencode
from .skill import skill
from .project import project_setup


@click.group()
def setup():
    """Initialize project settings and install skills or host integrations."""


setup.add_command(claude)
setup.add_command(codex)
setup.add_command(dsh)
setup.add_command(opencode)
setup.add_command(git_setup)
setup.add_command(skill)

setup.add_command(project_setup)
