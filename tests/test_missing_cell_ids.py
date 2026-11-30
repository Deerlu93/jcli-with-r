"""Fallback identity for nbformat notebooks whose source JSON has no cell IDs."""

import json

import nbformat
import pytest
from click.testing import CliRunner

from jupyter_jcli.cli import main
from jupyter_jcli.notebook_writer import NotebookWriteConflict, write_outputs_to_notebook
from jupyter_jcli.parser import parse_file


def _write_no_id_notebook(path, *, minor: int, source: str = "40 + 2") -> None:
    document = {
        "cells": [
            {
                "cell_type": "code",
                "execution_count": None,
                "metadata": {},
                "outputs": [],
                "source": source,
            },
            {
                "cell_type": "markdown",
                "metadata": {"preserve": True},
                "source": "keep this cell",
            },
        ],
        "metadata": {
            "kernelspec": {
                "display_name": "Python 3",
                "language": "python",
                "name": "python3",
            }
        },
        "nbformat": 4,
        "nbformat_minor": minor,
    }
    path.write_text(json.dumps(document), encoding="utf-8")


@pytest.mark.parametrize("minor", [4, 5])
def test_parse_marks_only_source_ids_as_persistent(tmp_path, minor):
    path = tmp_path / f"no-id-v4-{minor}.ipynb"
    _write_no_id_notebook(path, minor=minor)

    parsed = parse_file(str(path))

    assert parsed.cells[0].source == "40 + 2"
    assert parsed.cells[0].cell_id is None
    assert parsed.cells[1].cell_id is None


@pytest.mark.parametrize("minor", [4, 5])
def test_no_id_writer_falls_back_to_index_and_source(tmp_path, minor):
    path = tmp_path / f"write-v4-{minor}.ipynb"
    _write_no_id_notebook(path, minor=minor)
    cell = parse_file(str(path)).cells[0]

    mode = path.stat().st_mode & 0o777
    write_outputs_to_notebook(
        str(path),
        [{
            "cell_index": cell.index,
            "cell_id": cell.cell_id,
            "source": cell.source,
            "raw_outputs": [
                {"output_type": "stream", "name": "stdout", "text": "saved\n"}
            ],
            "execution_count": 7,
        }],
    )

    assert path.stat().st_mode & 0o777 == mode
    saved = nbformat.read(path, as_version=4)
    assert saved.cells[0].source == "40 + 2"
    assert saved.cells[0].outputs[0].text == "saved\n"
    assert saved.cells[0].execution_count == 7
    assert saved.cells[1].source == "keep this cell"
    assert saved.cells[1].metadata["preserve"] is True


def test_no_id_writer_rejects_stale_source(tmp_path):
    path = tmp_path / "stale.ipynb"
    _write_no_id_notebook(path, minor=4)
    cell = parse_file(str(path)).cells[0]
    _write_no_id_notebook(path, minor=4, source="externally changed")

    with pytest.raises(NotebookWriteConflict, match="source changed"):
        write_outputs_to_notebook(
            str(path),
            [{
                "cell_index": cell.index,
                "cell_id": cell.cell_id,
                "source": cell.source,
                "raw_outputs": [],
            }],
        )


@pytest.mark.parametrize("minor", [4, 5])
def test_real_file_execution_uses_no_id_fallback(
    live_session, mock_kernel_connection, tmp_path, minor
):
    path = tmp_path / f"execute-v4-{minor}.ipynb"
    _write_no_id_notebook(path, minor=minor)

    result = CliRunner().invoke(
        main,
        [
            "-s",
            live_session["url"],
            "-t",
            live_session["token"],
            "--json",
            "exec",
            live_session["session_id"],
            "--file",
            str(path),
            "--cell",
            "0",
        ],
    )

    assert result.exit_code == 0, (result.output, result.exception)
    saved = nbformat.read(path, as_version=4)
    assert any("42" in str(output) for output in saved.cells[0].outputs)
    assert saved.cells[1].source == "keep this cell"
    assert saved.cells[1].metadata["preserve"] is True
