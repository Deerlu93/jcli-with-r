"""jcli vars — inspect kernel variables."""

import click

from jupyter_jcli.cli import CliContext, pass_ctx
from jupyter_jcli.kernel import ExecutionTimeout, KernelInterruptFailed
from jupyter_jcli.output import emit, emit_error
from jupyter_jcli.r_kernel.variables.inspection import RInspectionError
from jupyter_jcli.session_selector import SessionSelectorError

_ORDERING_NOTE = (
    "NOTE: ordering depends on the backend; R and shell fallback sort names. "
    "Do not infer recency from position in the list."
)
_MTIME_NOTE = (
    "NOTE: the Jupyter debug protocol does not expose per-variable last-modified "
    "timestamps. No 'mtime' or 'last_execution_count' field is available."
)


@click.command("vars")
@click.argument("session_selector", metavar="SESSION_SELECTOR")
@click.option(
    "--name",
    "-n",
    default=None,
    help="Inspect a single named variable instead of listing all.",
)
@click.option(
    "--rich",
    is_flag=True,
    default=False,
    help=(
        "Use richInspectVariables (DAP) to get MIME-typed data for a single variable. "
        "Requires --name. Falls back silently if the kernel does not support it."
    ),
)
@click.option(
    "--start",
    type=click.IntRange(min=1),
    default=None,
    help="First row or child (1-based; default 1 when paging). R only; requires --name.",
)
@click.option(
    "--limit",
    type=click.IntRange(min=1, max=1000),
    default=None,
    help="Rows or children per page (default 100, maximum 1000). R only; requires --name.",
)
@click.option("--children", is_flag=True, help="List direct R slots or list elements; --start/--limit page children.")
@click.option("--path", multiple=True, help="Repeat slot:NAME, name:NAME or index:INTEGER to select a nested R object.")
@click.option(
    "--timeout",
    default=10,
    type=float,
    help="Per-request timeout in seconds (default: 10).",
)
@pass_ctx
def vars_cmd(
    ctx: CliContext,
    session_selector: str,
    name: str | None,
    rich: bool,
    timeout: float,
    start: int | None = None,
    limit: int | None = None,
    children: bool = False,
    path: tuple[str, ...] = (),
):
    """Inspect variables in a session selected by ID, short ID, or name.

    Lists all global variables in the kernel namespace as a NAME / TYPE / VALUE
    table, or inspects a single variable with --name.

    \b
    Ordering caveat
    ---------------
    Ordering depends on the backend; R and shell fallback sort names.
    Do not infer recency from position.

    \b
    No mtime
    --------
    The Jupyter debug protocol does not expose per-variable last-modified
    timestamps.  No "mtime" or "last_execution_count" field is available in
    the protocol.

    \b
    Source
    ------
    When the kernel advertises debugger support the DAP inspectVariables
    command is used (source=VariableSource.DAP).  Otherwise a shell-channel
    code snippet is executed as a fallback (source=VariableSource.FALLBACK).
    """
    if (children or path) and not name:
        emit_error("PARSE_ERROR", "--children/--path require --name", ctx.use_json)
        return
    if rich and not name:
        emit_error("PARSE_ERROR", "--rich requires --name", ctx.use_json)
        return
    if (start is not None or limit is not None) and not name:
        emit_error("PARSE_ERROR", "--start/--limit require --name", ctx.use_json)

    # Resolve kernel
    try:
        session_id, kernel_id = ctx.server.resolve_kernel(session_selector)
        resolved_selector = (
            ctx.server.get_session_selector(session_id)
            if ctx.use_json
            else session_selector
        )
    except SessionSelectorError as e:
        emit_error(e.code, str(e), ctx.use_json)
        return
    except Exception as e:  # noqa: BLE001 - normalize command failures for CLI output
        emit_error("SESSION_NOT_FOUND", str(e), ctx.use_json)
        return

    # Open connection and inspect
    try:
        from jupyter_jcli.kernel import kernel_connection
        from jupyter_jcli.variables import (
            VariablesUnavailable,
            inspect_variable,
            list_variables,
        )

        with kernel_connection(
            ctx.config.server_url, ctx.config.token, kernel_id
        ) as kernel:
            if name:
                paging = (
                    {}
                    if start is None and limit is None
                    else {"start": start, "limit": limit}
                )
                if children or path:
                    paging.update(children=children, path=path)
                result = inspect_variable(
                    kernel, name, rich=rich, timeout=timeout, **paging
                )
            else:
                result = list_variables(kernel, timeout=timeout)

    except RInspectionError as e:
        emit_error(e.code, str(e), ctx.use_json)
    except ExecutionTimeout as e:
        emit_error("TIMEOUT", str(e), ctx.use_json)
    except KernelInterruptFailed as e:
        emit_error("INTERRUPT_FAILED", str(e), ctx.use_json)
    except VariablesUnavailable as e:
        emit_error("VARS_UNSUPPORTED", str(e), ctx.use_json)
        return
    except Exception as e:  # noqa: BLE001 - normalize kernel failures for CLI output
        emit_error("CONNECTION_FAILED", str(e), ctx.use_json)
        return

    try:
        if name:
            _emit_single(ctx, result, session_id, resolved_selector)
        else:
            _emit_list(ctx, result, session_id, resolved_selector)
    except Exception as e:  # noqa: BLE001 - normalize rendering failures for CLI output
        emit_error("INTERNAL_ERROR", str(e), ctx.use_json)


def _emit_list(
    ctx: CliContext, result: dict, session_id: str, session_selector: str
) -> None:
    variables = result["variables"]
    source = result["source"]

    if ctx.use_json:
        emit(
            {
                "session_id": session_id,
                "session_selector": session_selector,
                "source": source,
                "variables": variables,
            },
            use_json=True,
        )
        return

    if not variables:
        emit({"_human": f"No variables found (source: {source.value})"}, use_json=False)
        return

    lines = [f"{'NAME':<24} {'TYPE':<20} {'VALUE':<40}"]
    lines.append("-" * 86)
    for v in variables:
        name = str(v["name"])[:24]
        typ = str(v["type"])[:20]
        value = str(v["value"])
        # Truncate long values for display
        if len(value) > 40:
            value = value[:37] + "..."
        lines.append(f"{name:<24} {typ:<20} {value:<40}")

    lines.append("")
    lines.append(f"source: {source.value}  |  {len(variables)} variable(s)")
    lines.append(f"hint: {_ORDERING_NOTE}")
    emit({"_human": "\n".join(lines)}, use_json=False)


def _emit_single(
    ctx: CliContext, result: dict, session_id: str, session_selector: str
) -> None:
    if ctx.use_json:
        emit(
            {
                **result,
                "session_id": session_id,
                "session_selector": session_selector,
            },
            use_json=True,
        )
        return

    lines = [
        f"name:  {result['name']!s}",
        f"type:  {result['type']!s}",
        f"value: {result['value']!s}",
        f"source: {result['source'].value}",
    ]
    for key in ("class", "dim", "length", "size_bytes"):
        if key in result:
            label = "size_bytes (R estimate)" if key == "size_bytes" else key
            lines.append(f"{label}: {result[key]}")
    if "path" in result:
        lines.append("path: " + " / ".join(result["path"]))
    if "children" in result:
        page = result["children"]
        lines.append(f"children: start={page['start']}, returned={len(page['items'])}, total={page['total']}")
        lines.append("PATH\tTYPE\tCLASS\tVALUE")
        for item in page["items"]:
            cells = [item["path"], item["type"], ", ".join(item["class"]), item["value"]]
            lines.append("\t".join(str(value).replace("\n", "\\n").replace("\t", "\\t") for value in cells))
    if "page" in result:
        page = result["page"]
        lines.append(
            f"page: start={page['start']}, returned={len(page['rows'])}, total={page['total_rows']}"
        )
        lines.append("ROW\t" + "\t".join(column["name"] for column in page["columns"]))
        for row_name, row in zip(page["row_names"], page["rows"]):
            lines.append(
                str(row_name)
                + "\t"
                + "\t".join(
                    "NA"
                    if v is None
                    else str(v).replace("\n", "\\n").replace("\t", "\\t")[:80]
                    for v in row
                )
            )
    if "data" in result:
        mimetypes = list(result["data"].keys())
        lines.append(f"mimetypes: {', '.join(mimetypes)}")
    emit({"_human": "\n".join(lines)}, use_json=False)
