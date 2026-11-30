"""Shared document model and file format codecs."""

from jupyter_jcli.formats.model import Cell, ParsedFile, SourceSpan

__all__ = ["Cell", "ParsedFile", "SourceSpan"]


def text_codec(path):
    """Select a supported text codec without importing optional dependencies."""
    from pathlib import Path

    if Path(path).suffix.lower() == ".r":
        from jupyter_jcli.r_kernel.formats import percent
    else:
        from jupyter_jcli.formats import percent
    return percent
