"""Namespace snapshots over the existing kernel execution transport."""

import json
import math
from pathlib import Path
import subprocess

from jupyter_jcli.kernel import execute_with_timeout

from .python_snippets import PYTHON
from .r_snippets import R

PYTHON_TYPES = ("json", "numpy", "scipy_sparse", "pandas", "anndata")
_FORMATS = {"r": {"r-qs2", "r-native"}, "python": {"python-archive"}}


class MigrationError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _request(kernel, language: str, params: dict, timeout: float) -> dict:
    language = language.lower()
    if language not in _FORMATS:
        raise MigrationError("MIGRATION_UNSUPPORTED", f"Unsupported language: {language}")
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("Migration timeout must be finite and positive")
    encoded = json.dumps(params, ensure_ascii=False)
    if language == "r":
        code = R.replace("PARAMETERS_JSON", json.dumps(encoded, ensure_ascii=False))
    else:
        # exec's globals are private. Even helper imports stay outside user_ns.
        code = (
            f"exec({PYTHON!r}, {{'__builtins__': __builtins__, "
            f"'_parameters_json': {encoded!r}, "
            "'_namespace': get_ipython().user_ns, "
            "'_hidden': get_ipython().user_ns_hidden})"
        )
    result = execute_with_timeout(kernel, code, timeout=timeout, store_history=False)
    if result["status"] != "ok":
        errors = [item for item in result["outputs"] if item.get("output_type") == "error"]
        message = errors[-1].get("evalue", "Kernel migration failed") if errors else "Kernel migration failed"
        raise MigrationError("MIGRATION_FAILED", message)
    for output in reversed(result["outputs"]):
        value = output.get("data", {}).get("application/json")
        if value is not None:
            value = json.loads(value) if isinstance(value, str) else value
            if "error" in value:
                raise MigrationError(value["error"]["code"], value["error"]["message"])
            return value
    raise MigrationError("MIGRATION_FAILED", "Kernel returned no migration result")


def probe(kernel, language: str, *, timeout: float = 30) -> dict:
    """Inspect runtimes and serializer availability, without touching user objects."""
    return _request(kernel, language, {"operation": "probe"}, timeout)


def probe_environment(prefix: Path, language: str, *, timeout: float = 30) -> dict:
    """Probe an environment before a low-memory switch starts its new kernel."""
    if language.lower() == "r":
        command = [str(Path(prefix) / "bin" / "Rscript"), "--vanilla", "-e",
            'cat(jsonlite::toJSON(list(language="r", formats=as.list(if '
            '(requireNamespace("qs2", quietly=TRUE)) c("r-qs2","r-native") else "r-native"), '
            'runtime=list(version=as.character(getRversion()), executable=file.path(R.home("bin"),"R"))), auto_unbox=TRUE))']
    elif language.lower() == "python":
        command = [str(Path(prefix) / "bin" / "python"), "-c",
            'import inspect,json,sys\navailable=["json"]\n'
            'for kind,package in (("numpy","numpy"),("scipy_sparse","scipy"),("pandas","pandas"),("anndata","anndata")):\n'
            ' try:\n  __import__(package)\n  if kind=="pandas": __import__("pyarrow")\n'
            '  if kind=="anndata" and "convert_strings_to_categoricals" not in inspect.signature(sys.modules[package].AnnData.write_h5ad).parameters: continue\n'
            '  available.append(kind)\n'
            ' except ImportError: pass\n'
            'print(json.dumps({"language":"python", "formats":["python-archive"], "available_types":available, '
            '"runtime":{"version":sys.version.split()[0],"executable":sys.executable}}))']
    else:
        raise MigrationError("MIGRATION_UNSUPPORTED", f"Unsupported language: {language}")
    try:
        result = subprocess.run(command, capture_output=True, text=True, timeout=timeout, check=True)
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError) as error:
        raise MigrationError("MIGRATION_UNSUPPORTED", f"Cannot probe target {language} environment: {error}") from error


def inspect_namespace(kernel, language: str, *, names=None, types=None,
                      timeout: float = 120) -> dict:
    """Report selected bindings and nonportable resources without serializing."""
    format = "r-native" if language.lower() == "r" else "python-archive"
    _validate(language, format, names, types)
    return _request(kernel, language, {"operation": "inspect", "names": names,
                    "types": types}, timeout)


def export_namespace(kernel, language: str, path: str, *, format: str,
                     names=None, types=None, timeout: float = 120) -> dict:
    """Export all user bindings unless an explicit selection was requested."""
    _validate(language, format, names, types)
    return _request(kernel, language, {"operation": "export", "path": str(path),
                    "format": format, "names": names, "types": types}, timeout)


def import_namespace(kernel, language: str, path: str, *, format: str,
                     timeout: float = 120) -> dict:
    """Restore one trusted checkpoint into a fresh same-language kernel."""
    _validate(language, format, None, None)
    return _request(kernel, language, {"operation": "import", "path": str(path),
                    "format": format}, timeout)


def _validate(language, format, names, types):
    if format not in _FORMATS.get(language.lower(), set()):
        raise MigrationError("MIGRATION_UNSUPPORTED", f"Format {format!r} does not support {language!r}")
    if names is not None and (not isinstance(names, (list, tuple)) or not names or
                              any(not isinstance(n, str) or not n for n in names)):
        raise ValueError("Object selection must contain nonempty variable names")
    if types is not None:
        if language.lower() != "python" or not types or set(types) - set(PYTHON_TYPES):
            raise MigrationError("MIGRATION_UNSUPPORTED", "Python types: " + ", ".join(PYTHON_TYPES))
