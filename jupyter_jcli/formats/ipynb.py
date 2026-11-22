"""Serializer and deserializer for Jupyter notebook files."""

from copy import deepcopy
import json
from pathlib import Path

import nbformat

from jupyter_jcli.formats.model import ParsedFile


def from_node(
    nb: nbformat.NotebookNode,
    *,
    source_path: str = "",
    stable_cell_ids: set[str] | None = None,
) -> ParsedFile:
    """Wrap a NotebookNode in the shared document model."""
    return ParsedFile(
        notebook=nb,
        source_path=source_path,
        paired_ipynb=source_path or None,
        stable_cell_ids=stable_cell_ids,
    )


def _source_cell_ids(text: str) -> set[str]:
    document = json.loads(text)
    cells = document.get("cells", []) if isinstance(document, dict) else []
    return {
        str(cell["id"])
        for cell in cells
        if isinstance(cell, dict) and cell.get("id") is not None
    }


def load(path: str | Path) -> ParsedFile:
    """Read a Jupyter notebook into the shared document model."""
    source_path = str(path)
    text = Path(path).read_text(encoding="utf-8")
    return from_node(
        nbformat.reads(text, as_version=4),
        source_path=source_path,
        stable_cell_ids=_source_cell_ids(text),
    )


def loads(text: str) -> ParsedFile:
    """Parse Jupyter notebook JSON into the shared document model."""
    return from_node(
        nbformat.reads(text, as_version=4),
        stable_cell_ids=_source_cell_ids(text),
    )


def to_node(parsed: ParsedFile) -> nbformat.NotebookNode:
    """Return a writable NotebookNode without mutating the wrapped notebook."""
    notebook = deepcopy(parsed.notebook)
    if parsed.kernel_name:
        kernelspec = notebook.metadata.setdefault("kernelspec", {})
        kernelspec.setdefault("display_name", parsed.kernel_name)
        kernelspec.setdefault("language", "python")
    return notebook


def dump(parsed: ParsedFile, path: str | Path) -> None:
    """Serialize the shared document model to a Jupyter notebook file."""
    nbformat.write(to_node(parsed), str(path))
