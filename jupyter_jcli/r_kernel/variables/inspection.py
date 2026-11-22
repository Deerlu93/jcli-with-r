"""R variable queries over j-cli's existing execution and timeout handling."""

import json
import math

from jupyter_jcli.kernel import execute_with_timeout
from jupyter_jcli.r_kernel.variables.snippets import QUERY


class RInspectionError(Exception):
    """A query failure with a CLI error category."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def _query(kernel, *, name=None, start=None, limit=None, children=False, path=(), timeout=5.0):
    if (children or path) and not name:
        raise RInspectionError("PARSE_ERROR", "--children/--path require --name")
    steps = []
    for step in path:
        kind, separator, value = step.partition(":")
        if not separator or kind not in {"slot", "name", "index"} or not value:
            raise RInspectionError("PARSE_ERROR", "Path steps must be slot:NAME, name:NAME or index:INTEGER")
        if kind == "index":
            if not value.isascii() or not value.isdigit() or int(value) < 1:
                raise RInspectionError("PARSE_ERROR", "Path index must be a positive 1-based integer")
            value = int(value)
        steps.append({"kind": kind, "value": value})
    if not math.isfinite(timeout) or timeout <= 0:
        raise RInspectionError(
            "PARSE_ERROR", "Query timeout must be finite and positive"
        )
    if children or start is not None or limit is not None:
        start = 1 if start is None else start
        limit = 100 if limit is None else limit
        if (
            not name
            or not isinstance(start, int)
            or not isinstance(limit, int)
            or start < 1
            or not 1 <= limit <= 1000
        ):
            raise RInspectionError(
                "PARSE_ERROR",
                "Paging requires a name, start >= 1 and limit between 1 and 1000",
            )
    params = json.dumps(
        {"name": name, "start": start, "limit": limit, "children": children, "path": steps}, ensure_ascii=False
    )
    code = QUERY.replace("PARAMETERS_JSON", json.dumps(params, ensure_ascii=False))
    result = execute_with_timeout(kernel, code, timeout=timeout, store_history=False)
    if result["status"] != "ok":
        errors = [o for o in result["outputs"] if o.get("output_type") == "error"]
        message = (
            errors[-1].get("evalue", "R query failed") if errors else "R query failed"
        )
        raise RInspectionError("EXECUTION_ERROR", message)
    for output in reversed(result["outputs"]):
        data = output.get("data", {})
        if "application/json" in data:
            value = data["application/json"]
            if isinstance(value, str):
                value = json.loads(value)
            if "error" in value:
                raise RInspectionError(
                    value["error"]["code"], value["error"]["message"]
                )
            return value
    raise RInspectionError("EXECUTION_ERROR", "R inspection returned no JSON result")


def list_variables(kernel, *, timeout=5.0):
    return _query(kernel, timeout=timeout)


def inspect_variable(kernel, name, *, start=None, limit=None, children=False, path=(), timeout=5.0):
    return _query(kernel, name=name, start=start, limit=limit, children=children, path=path, timeout=timeout)
