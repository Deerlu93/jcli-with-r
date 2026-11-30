"""R:percent via Jupytext, with nbformat cell IDs shared with j-cli."""

from copy import deepcopy
from pathlib import Path
import re
from uuid import uuid4

import jupytext

from jupyter_jcli.formats.model import ParsedFile, SourceSpan


def _validate_r(nb):
    for language in (nb.metadata.get("kernelspec", {}).get("language"),
                     nb.metadata.get("language_info", {}).get("name")):
        if language and language.lower() != "r":
            raise ValueError(f"Expected an R notebook, found language {language!r}")
    for cell in nb.cells:
        language = cell.metadata.get("language")
        if language and language.lower() != "r":
            raise ValueError("Mixed-language cells are not supported in R:percent")
        if cell.cell_type == "code" and cell.source.lstrip().startswith("%%"):
            raise ValueError("Cell magics are not supported in R:percent")


def _kernel_metadata(nb):
    spec = nb.metadata.setdefault("kernelspec", {})
    spec.setdefault("name", "ir")
    spec.setdefault("display_name", "R")
    spec.setdefault("language", "R")


def loads(text: str, *, source_path: str = "") -> ParsedFile:
    nb = jupytext.reads(text, fmt="R:percent")
    _validate_r(nb)
    _kernel_metadata(nb)
    stable_ids = set()
    spans = {}
    lines = text.splitlines()
    cursor = 0
    for cell in nb.cells:
        cell_id = cell.metadata.pop("id", None)
        if cell_id is not None:
            if not isinstance(cell_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cell_id):
                raise ValueError(f"Invalid cell id: {cell_id!r}")
            if cell_id in stable_ids:
                raise ValueError(f"Duplicate cell id: {cell_id}")
            cell.id = cell_id
            stable_ids.add(cell_id)
        # Locate exact source lines only; Jupytext remains the parser. Omit a
        # span rather than inventing locations for an escaped representation.
        source = cell.source.splitlines()
        if source:
            for start in range(cursor, len(lines) - len(source) + 1):
                candidate = lines[start:start + len(source)]
                if cell.cell_type != "code":
                    candidate = [re.sub(r"^# ?", "", line) for line in candidate]
                if candidate == source:
                    spans[cell.id] = SourceSpan(start + 1, start + len(source))
                    cursor = start + len(source)
                    break
    return ParsedFile(notebook=nb, source_path=source_path,
                      stable_cell_ids=stable_ids, cell_spans=spans, text_format="r:percent")


def load(path: str | Path) -> ParsedFile:
    return loads(Path(path).read_text(encoding="utf-8"), source_path=str(path))


def dumps(parsed: ParsedFile, *, include_cell_ids: bool = True,
          assign_missing_ids: bool = True) -> str:
    _validate_r(parsed.notebook)
    seen = set()
    for cell in parsed.cells:
        cell_id = cell.cell_id
        if cell_id is not None:
            if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", cell_id) or cell_id in seen:
                raise ValueError(f"Invalid or duplicate cell id: {cell_id!r}")
            seen.add(cell_id)
        elif include_cell_ids and assign_missing_ids:
            cell_id = uuid4().hex[:8]
            while cell_id in parsed.stable_cell_ids | seen:
                cell_id = uuid4().hex[:8]
            cell.node.id = cell_id
            parsed.stable_cell_ids.add(cell_id)
            seen.add(cell_id)
    nb = deepcopy(parsed.notebook)
    _kernel_metadata(nb)
    for cell in nb.cells:
        cell.metadata.pop("id", None)
        if include_cell_ids and cell.id in parsed.stable_cell_ids:
            cell.metadata["id"] = cell.id
    # Explicitly preserve metadata, including IDs, even when a notebook carries
    # a restrictive user Jupytext filter. Never mutate the input metadata.
    text = jupytext.writes(nb, fmt={"extension": ".R", "format_name": "percent",
                                      "cell_metadata_filter": "all", "notebook_metadata_filter": "all"})
    restored = jupytext.reads(text, fmt="R:percent")
    # Jupytext normalizes final blank lines at cell boundaries. They are not
    # lost R content; retain the guard for changed cell types/counts or text.
    original_sources = [(c.cell_type, c.source.rstrip("\n")) for c in nb.cells]
    restored_sources = [(c.cell_type, c.source.rstrip("\n")) for c in restored.cells]
    if restored_sources != original_sources:
        raise ValueError("Jupytext cannot safely round-trip these R cells (for example, a cell marker inside a multiline string); keep the .ipynb or rewrite that string")
    return text


def dump(parsed: ParsedFile, path: str | Path) -> None:
    Path(path).write_text(dumps(parsed), encoding="utf-8")


def canonicalize(text: str, *, include_cell_ids: bool | None = None) -> str:
    parsed = loads(text)
    name = parsed.kernel_name
    parsed.notebook.metadata.clear()
    parsed.notebook.metadata.kernelspec = {"name": name, "language": "R", "display_name": name}
    for cell in parsed.notebook.cells:
        for key in ("lines_to_next_cell", "lines_to_end_of_cell_marker"):
            cell.metadata.pop(key, None)
    return dumps(parsed, include_cell_ids=include_cell_ids is not False,
                 assign_missing_ids=include_cell_ids is True)
