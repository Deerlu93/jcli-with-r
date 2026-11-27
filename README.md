# jcli-with-r

j-cli enables AI agents (and humans) to remotely control Jupyter servers — execute code in kernels, manage sessions, and write outputs back to notebooks, all from the command line.

## Installation

```bash
# install this local checkout
uv tool install .

# verify the installed CLI
j-cli --version
```

Requires Python 3.10+.

Note: the PyPI package name is `jupyter-jcli`, while the installed binary is `j-cli`.

See the [agent skill](skills/j-cli/SKILL.md) for the [Python workflow](skills/j-cli/references/python.md), [R workflow](skills/j-cli/references/r.md), and [setup instructions](skills/j-cli/references/setup.md).

## Recommended Workflow

### 1. Set up environment variables

Use [direnv](https://direnv.net/) so the env vars are loaded automatically whenever you enter the project directory:

```bash
# .envrc
export JCLI_JUPYTER_SERVER_URL=http://localhost:8888
export JCLI_JUPYTER_SERVER_TOKEN=your-token
```

```bash
direnv allow
```

### 2. Launch Jupyter

```bash
# stdout is pipe-safe — the hint line goes to stderr
$(j-cli serve-cmd --serve-backend lab)
```

This prints (and immediately executes) a command like:

```
jupyter lab --ServerApp.token="$JCLI_JUPYTER_SERVER_TOKEN" \
    --ServerApp.ip=localhost --ServerApp.port=8888 --no-browser
```

The token value is never inlined; it is always referenced as `$JCLI_JUPYTER_SERVER_TOKEN`.

### 3. Verify connectivity

```bash
j-cli healthcheck
```

### 4. Set up hooks (once per project)

Install hooks for your coding agent so it redirects notebook edits through j-cli:

```bash
j-cli setup claude
# or
j-cli setup codex
# or
j-cli setup dsh
# or
j-cli setup opencode
```

Install the git `pre-commit` hook to keep `.py` / `.ipynb` pairs in sync:

```bash
j-cli setup git
```

After a post-edit pair sync with a git baseline, the agent hook appends a cell
summary to its context. `~` marks edited cells, `+` marks inserted cells, and
`- old:N` records deleted baseline cells at their current insertion point.

If your notebooks live in a subdirectory, limit pair detection to that path
(avoids false positives elsewhere in the repo). `--include` can be repeated:

```bash
j-cli setup git --include "notebooks/*"
# or multiple directories
j-cli setup git --include "notebooks/*" --include "experiments/*"
```

## Commands

### Global Options

| Flag | Description |
|------|-------------|
| `-s`, `--server-url` | Jupyter server URL (env: `JCLI_JUPYTER_SERVER_URL`, default: `http://localhost:8888`) |
| `-t`, `--token` | Auth token (env: `JCLI_JUPYTER_SERVER_TOKEN`) |
| `-j`, `--json` | Output as JSON for programmatic use; `exec --file` streams JSON Lines |
| `--version` | Show version |

### `healthcheck`

Check server connectivity and running kernel count.

```bash
j-cli healthcheck
```

### `kernelspec list`

List available kernel specifications.

```bash
j-cli kernelspec list
```

### `kernelspec inspect-file`

Inspect kernel metadata declared by a py:percent file or notebook.

```bash
j-cli -j kernelspec inspect-file analysis.py
```

### `session`

| Concept | Meaning | Identity |
|---|---|---|
| Kernelspec | A registered launch configuration, such as `ir` or `python3` | Spec name |
| Kernel | A running process containing variables and execution state | Kernel ID |
| Session | A notebook/document association with a kernel | Session ID and notebook path |

Different notebook sessions may intentionally share one kernel and its memory.
A repeated kernel ID is not evidence of a duplicate session. VS Code may list
one candidate per session; clients that cache labels by kernel ID can show the
same notebook label for shared-kernel entries. Compare session IDs, paths and
kernel IDs before changing anything. This CLI does not deduplicate the VS Code
picker or automatically delete existing sessions.

```bash
j-cli session create --kernel python3 --name my-session
j-cli session create --kernel ir --path notebooks/plot.ipynb
j-cli session list
j-cli session kill <session_selector>
```

JSON output from `session create` and `session list` includes both the stable full
`session_id` and the shortest unique `session_selector` accepted by subsequent
commands. Human output uses the same short selector.

`--path` is a notebook path relative to the **server root**, not the CLI's
working directory. It defaults the session name to that path. Repeating the
command reuses the unique session with the same path and kernelspec; ambiguous
paths or a different existing kernel produce an error without restarting it.
An explicit `--name` labels a newly created session; reuse preserves its name.
JSON creation output includes `name`, `path`, and `reused`; session lists include
the notebook path and kernel ID. Without `--path`, existing creation behavior is
unchanged. `exec --file` still reads a local file and does not bind its path.

In VS Code, select the existing **Jupyter Session** for the notebook to share
state with j-cli. Selecting a startable **Jupyter Kernel** can create another
session. Matching filenames alone does not guarantee VS Code reuses a session;
verify the actual kernel ID. Keep user-owned sessions running for reconnection
or stability testing until shutdown is explicitly requested.

### `kernel`

```bash
j-cli kernel interrupt <session_selector>
j-cli kernel restart <session_selector>
```

### `notebook summary`, `notebook show`, and `notebook map`

Inspect Python or R source without running user code. Each code cell summary
includes a preview and bounded lists of imports, definitions, writes and calls.
For R these describe syntax, including calls inside function bodies. Use
`show` for the full source and `map` to inspect an existing notebook/text pair
relative to its latest sync baseline.

```bash
j-cli notebook summary analysis.py
j-cli notebook show analysis.py --cell 4
j-cli notebook show analysis.py --cell 3:7
j-cli -j notebook summary analysis.ipynb
j-cli -j notebook map analysis.py
```

`map` reports `alignment` as `id`, `content`, `position`, or `null` for an
unpaired cell. `change`, `python_change`, and `notebook_change` use `equal`,
`edited`, `inserted`, and `deleted`; baseline changes are `null` when no git or
sticky pair baseline exists.

Cell specs are 0-indexed and use the same half-open range syntax as `exec`.

### `setup claude`

Install Claude Code hooks (`PreToolUse` and `PostToolUse`) that intercept notebook-execution bypass tools and keep `.py` / `.ipynb` pairs in sync, redirecting Claude to use j-cli instead.

```bash
j-cli setup claude           # default: .claude/settings.local.json (gitignored)
j-cli setup claude --project # .claude/settings.json (committed, team-shared)
j-cli setup claude --user    # ~/.claude/settings.json (global, all projects)

# remove all j-cli managed hooks from the target file
j-cli setup claude --remove
j-cli setup claude --project --remove
```

The install command is idempotent — re-running updates hooks in place without duplicating them. `--remove` prunes only j-cli managed entries, preserving any unrelated user hooks. If the settings file becomes empty after removal it is deleted.

### `setup git`

Install a `pre-commit` hook shim that runs `j-cli _hooks pre-commit-pair-sync` and update `.gitignore` to exclude paired `.ipynb` files.

```bash
j-cli setup git              # default: .githooks/pre-commit + set core.hooksPath
j-cli setup git --local      # .git/hooks/pre-commit (this clone only)
j-cli setup git --include "src/*.py"  # only sync matching files

# remove the managed hook and gitignore block
j-cli setup git --remove
j-cli setup git --local --remove
```

`--remove` deletes the hook only if it was written by j-cli, leaves `core.hooksPath` alone if it points to a non-j-cli directory, and removes the managed `.gitignore` block. Unrecognised hooks are skipped with a warning.

### `setup codex`

Install Codex hooks (`PreToolUse` and `PostToolUse`) that intercept notebook-execution bypass tools and keep `.py` / `.ipynb` pairs in sync, redirecting Codex to use j-cli instead.

```bash
j-cli setup codex             # writes .codex/hooks.json (default)
j-cli setup codex --project   # same as default
j-cli setup codex --user      # writes ~/.codex/hooks.json (global, all projects)

# remove all j-cli managed hooks from the target file
j-cli setup codex --remove
j-cli setup codex --project --remove
```

Codex hooks are enabled by default; `[features] hooks = false` disables them (`codex_hooks` is a deprecated alias). Review new or changed project hooks with `/hooks` before they run. Setup installs hooks, not the skill; put the skill folder in `.agents/skills/j-cli/` for project discovery. See [Codex hooks docs](https://developers.openai.com/codex/hooks).

The install command is idempotent — re-running updates hooks in place without duplicating them. `--remove` prunes only j-cli managed entries, preserving any unrelated user hooks.

**What gets installed (4 hooks):**

| Hook | Event | Trigger | Action |
|------|-------|---------|--------|
| `notebook-exec-guard` | PreToolUse (Bash) | `jupyter nbconvert --execute`, `papermill`, `runipy`, `ipython <.ipynb>` | Hard deny, redirect to j-cli |
| `python-run-guard` | PreToolUse (Bash) | Bash command targeting a `.py` with a paired `.ipynb` | Soft deny, suggest j-cli session |
| `pair-drift-guard-pre` | PreToolUse (apply_patch) | `apply_patch` touching a paired `.py` / `.ipynb` | Detect drift, auto-merge, deny stale edits |
| `pair-drift-guard-post` | PostToolUse (apply_patch) | After `apply_patch` completes | Auto-sync the other side of the pair |

> `notebook-edit-guard` is not installed for Codex — Codex has no `NotebookEdit` tool; file edits go through `apply_patch` instead.

### `setup dsh`

Install the self-contained native TypeScript adapter for DeepSeek Harness (DSH).
The adapter is packaged inside `jupyter-jcli`, has no official DSH hook-bridge
dependency, and invokes the installed `j-cli` guards through DSH's native shell
injection. It does not require `tsc`, `tsx`, npm, or a separate Node project.
Workspace installation still requires `dsh-workspace-overlay` to mount
`.dsh/cordis.yml`.

```bash
j-cli setup dsh                 # default --local; native workspace adapter
j-cli setup dsh --project       # same workspace files, project spelling
j-cli setup dsh --proj          # alias for --project
j-cli setup dsh --global        # native adapter under $DSH_HOME/plugins
j-cli setup dsh --user          # alias for --global

# remove only j-cli-managed rows, adapters, and legacy entries
j-cli setup dsh --remove
j-cli setup dsh --global --remove
```

| Scope | Flags | Cordis file | Native adapter | Cordis module name |
|---|---|---|---|---|
| Workspace | `--local` (default), `--project`, `--proj` | `<cwd>/.dsh/cordis.yml` | `<cwd>/.dsh/plugins/jcli.ts` | `./plugins/jcli.ts` |
| Global | `--global`, `--user` | `$DSH_HOME/cordis.patch.yml` | `$DSH_HOME/plugins/jcli.ts` | absolute adapter path |

`$DSH_HOME` defaults to `~/.dsh`; workspace paths use the canonical current
working directory. The workspace module name is deliberately relative to the
`.dsh` composition file, so the whole workspace can be moved together. Global
and workspace scopes always use separate adapter paths.
The installer validates the packaged resource, every existing YAML/JSON input,
and TS ownership before writing. Adapter replacement is atomic and an existing
TS file without the j-cli managed header is never overwritten or removed.
Re-running is idempotent; YAML comments, `!!js` tags, explicit document markers,
empty sequences, unrelated rows, and unrelated legacy settings are preserved.
When both scopes are present, setup warns because DSH could run both adapters.
Ensure the DSH runtime uses a Node release that supports direct TypeScript
modules (Node 24.19 is the tested runtime), and ensure its `PATH` resolves the
updated `j-cli` installation. No compiler or package manager is needed at
runtime.

Re-running `setup dsh` migrates a managed legacy bridge row in place to the
native row. An old `.dsh/jcli-hooks.json` (or the global file with the same name)
is cleaned only of j-cli-managed entries; user entries remain in place. If custom
entries remain,
setup warns that the native adapter does not execute those legacy hooks and they
must be configured separately. `--remove` also understands this old layout and
never deletes user configuration. See [hook exit codes](docs/hook-exit-codes.md):
`0` means allow/success, `2` means an explicit pre-hook refusal, and `1` means
parse, I/O, Git, synchronization, or baseline failure. Post-hook failures keep
the tool result and add a diagnostic.

### `setup opencode`

Install a self-contained OpenCode plugin that intercepts notebook-execution bypass tools and keeps `.py` / `.ipynb` pairs in sync. OpenCode loads JavaScript files from its plugin directories at startup.

```bash
j-cli setup opencode             # writes .opencode/plugins/jcli.js (default)
j-cli setup opencode --project   # same as default
j-cli setup opencode --user      # writes ~/.config/opencode/plugins/jcli.js

# remove the j-cli managed plugin
j-cli setup opencode --remove
j-cli setup opencode --user --remove
```

The installer updates only files carrying the j-cli managed marker. It refuses to overwrite or remove an unrelated `jcli.js`. Avoid installing both project and user copies because OpenCode loads both plugin directories.

The plugin covers OpenCode's `bash`, `edit`, `write`, and `apply_patch` tools. It resolves `bash` paths against the tool's `workdir`, passes edits through the existing j-cli guards, converts deny decisions into tool errors, and appends post-edit sync notices to the tool output.

The plugin runs `j-cli` from `PATH`. Set `JCLI_BIN=/absolute/path/to/j-cli` before starting OpenCode when the executable is installed in another environment.

The internal `_hooks --platform` option selects the **hook input format**, not
all supported integrations. It accepts `claude` (default), `codex`, and `dsh`;
unknown values are rejected before reading the payload. OpenCode converts
`bash`, `edit`, and `write` events to the default Claude format and
`apply_patch` events to the Codex format, so it needs no separate `opencode` value.

`notebook-edit-guard` accepts all three input formats and checks `tool_name`
for `NotebookEdit` in each. Only Claude setup installs this guard. Codex, DSH,
and OpenCode integrations protect notebook file edits through
`pair-drift-guard-pre` instead.

### `serve-cmd`

Print a copy-pasteable Jupyter launch command that references the token via an environment variable rather than inlining it.

```bash
# set env vars (token is never echoed to the terminal)
export JCLI_JUPYTER_SERVER_URL=http://localhost:8888
export JCLI_JUPYTER_SERVER_TOKEN=your-token

j-cli serve-cmd --serve-backend lab
# → jupyter lab --ServerApp.token="$JCLI_JUPYTER_SERVER_TOKEN" \
#       --ServerApp.ip=localhost --ServerApp.port=8888 --no-browser

# override host / port / root dir
j-cli serve-cmd --serve-backend lab --ip 0.0.0.0 --port 9000 --root-dir /work

# remove --no-browser (useful for desktop Jupyter)
j-cli serve-cmd --serve-backend notebook --browser

# JSON output (for programmatic use)
j-cli -j serve-cmd --serve-backend server

# Display only these two registered environments; this starts no kernels.
j-cli serve-cmd --serve-backend server --allow-kernel ir --allow-kernel python3
```

The hint line (`# paste this into a shell …`) is written to **stderr** so the command itself can be used safely in `$()` substitution. The token reference `"$JCLI_JUPYTER_SERVER_TOKEN"` is always a literal shell variable reference — the actual token value is never inlined.

`--serve-backend` must be one of `lab`, `server`, or `notebook`.

`--allow-kernel NAME` is repeatable. Names are normalized to lowercase and
duplicates removed. With a nonempty list the generated command sets Jupyter's
`KernelSpecManager.allowed_kernelspecs` and disables automatic native Python
registration; without it, Jupyter's discovery behavior is unchanged. This filters
the server's candidate list, not existing sessions, and is not a security sandbox.
It does not install kernels or choose their interpreters. Before starting the
server, inspect `jupyter kernelspec list --json` using the **server's environment**
and check each allowed spec's `argv` path. A globally registered spec with the same
name can otherwise resolve to an unintended environment. Changing launch arguments
does not reconfigure an already running server.

### `vars`

Inspect variables in a kernel session.

```bash
# list all variables (NAME / TYPE / VALUE table)
j-cli vars <session_selector>

# inspect a single variable
j-cli vars <session_selector> --name x

# rich inspection (MIME-typed data, DAP kernels only)
j-cli vars <session_selector> --name x --rich

# JSON output for programmatic use
j-cli -j vars <session_selector>
j-cli -j vars <session_selector> --name x
```

**Source**: when the kernel advertises debugger support (`kernel_info_reply.supported_features` contains `"debugger"`), the DAP `inspectVariables` control-channel path is used (`source="dap"`). Otherwise a shell-channel code snippet is executed (`source="fallback"`).

**Ordering caveat**: ordering depends on the backend; R queries and the shell fallback sort names. Do not infer recency from position in the list.

**No mtime**: the Jupyter debug protocol does not expose per-variable last-modified timestamps. No `mtime` or `last_execution_count` field is available in the protocol.

### `session list` variable preview

By default, `session list` fetches a short variable preview for each idle kernel:

```bash
j-cli session list            # includes VARS column (default)
j-cli session list --no-vars  # faster, skips variable fetch
j-cli session list --vars     # force fetch even when >10 sessions
```

Human output shows the shortest unique session ID prefix, with at least three characters. Commands accept a session selector: a full ID, the displayed short ID, or an exact unique session name. If a selector matches multiple sessions, the command exits without choosing one. A hint line at the bottom points at `j-cli vars <SESSION_SELECTOR>` for the full variable list.

In JSON mode (`-j`), each session object includes the shortest unique
`session_selector` and gains a `vars_preview` key:
```json
{"session_id": "...", "session_selector": "abc", "vars_preview": {"names": ["x", "df"], "total": 2}}
```

### `exec`

Execute code in a kernel session. Supports inline code, py:percent files, and Jupyter notebooks.

```bash
# inline code
j-cli exec <session_selector> --code "import pandas as pd; df = pd.read_csv('data.csv'); df.head()"

# display every top-level expression in inline code
j-cli exec <session_selector> --code $'df.head()\ndf.describe()' --display-mode all

# execute from py:percent file
j-cli exec <session_selector> --file analysis.py

# display every top-level expression instead of only the last one
j-cli exec <session_selector> --file analysis.py --display-mode all

# execute specific cells from a notebook
j-cli exec <session_selector> --file notebook.ipynb --cell 0:3

# execute a single cell
j-cli exec <session_selector> --file notebook.ipynb --cell 5

```

**Cell spec formats** (0-indexed):

| Spec | Meaning |
|------|---------|
| `3` | Cell 3 only |
| `3:7` | Cells 3, 4, 5, 6 |
| `3:` | Cell 3 to end |
| `:5` | Cells 0 through 4 |

Inline code and file execution default to `--display-mode last_expr`, matching VS Code notebook behavior by displaying only the final expression. Use `--display-mode all` to display every top-level table or figure expression, or `--display-mode last_expr_or_assign` to also display a final assignment. For file execution, each selected cell runs sequentially; j-cli prints and writes back its outputs before starting the next cell. If a cell fails, j-cli writes back its error output and stops before executing later cells. j-cli restores the kernel's previous display mode after execution.

**Execution timeout**: Without `--timeout`, j-cli gives each cell a 10-second deadline. An explicit `--timeout` sets one total budget for all selected cells. When the deadline expires during a cell, j-cli interrupts the remote execution, waits for the kernel to report `idle`, and returns `TIMEOUT`. The kernel process, session, and variables created before the interrupted cell remain available. If the interrupt request fails, j-cli returns `INTERRUPT_FAILED`; check `session list --no-vars` before deciding whether to interrupt or restart the kernel.

Human mode is intended for direct reading by people and agents. Use `--json` when a script needs structured output; `j-cli --json exec --file ...` streams one JSON object per completed cell to stdout. A successful run ends with a summary object. A failed run omits the summary and writes its structured error to stderr.

**Notebook writeback**: When executing from a py:percent file (one with `# %%` cell markers or a `# ---` front matter block), each completed cell's outputs are automatically written back to the paired `.ipynb`. If `analysis.ipynb` does not yet exist, j-cli creates it automatically before the first cell executes. Plain Python scripts without markers are executed normally without creating a notebook.

**Convert baseline refresh**: When `j-cli convert` syncs a canonical managed pair (`foo.py` ↔ `foo.ipynb`, or `foo.dummy.py` ↔ `foo.ipynb`) inside a git repo, it also refreshes the sticky pair baseline under `refs/jcli/pair-sync/*`. This lets later drift checks compare against the last successful pair sync instead of falling back to an older `HEAD`.

If you convert to a non-canonical output path such as `foo.py -> custom.ipynb` or `nb.ipynb -> custom.py`, j-cli treats that as an export/conversion only and does **not** refresh the sticky baseline.

## Troubleshooting Hooks

If a hook appears to run but produces no visible effect (silent `exit 0` with no
sync, no deny message), enable the per-hook debug log to capture stdin/stdout/stderr.

Edit `.claude/settings.local.json` and append ` --debug` to the hook command you
want to inspect, e.g.:

    "command": "j-cli _hooks pair-drift-guard-post --debug"

Trigger the hook, then inspect the log:

    ls /tmp/jcli-$UID/
    cat /tmp/jcli-$UID/pair-drift-guard-post-*.log | jq .

Each invocation writes one JSON file containing the incoming payload, outgoing
decision (if any), stderr, exit code, and any exception. Remove `--debug` when
done — log files accumulate in `/tmp` and are not rotated.

Override the log directory with `JCLI_DEBUG_LOG_DIR=/path/to/dir` if `/tmp` is
not writable or you want the logs elsewhere.

For OpenCode, inspect the OpenCode application log for entries with service
`j-cli`. The plugin logs subprocess startup failures, non-zero exits, stderr,
and malformed guard output while allowing the tool call to continue.

If `refs/jcli/pair-sync/*` accumulates over time, clean stale entries with:

    j-cli _hooks gc-pair-sync-refs
    j-cli _hooks gc-pair-sync-refs --dry-run

## Py:Percent Format

j-cli supports the [py:percent](https://jupytext.readthedocs.io/en/latest/formats-scripts.html#the-percent-format) format — plain Python files with cell markers:

```python
# ---
# jupyter:
#   kernelspec:
#     name: python3
# ---

# %% id="imports"
import numpy as np

# %% id="summary"
x = np.random.randn(100)
print(x.mean())
```

j-cli stores nbformat cell IDs on markers as `id="..."`. Keep the ID when
editing an existing cell. Legacy markers without IDs remain supported; j-cli
uses content alignment for them.

Assign missing IDs in place before converting a mixed-ID file. When a paired
notebook exists, the command reuses its aligned cell IDs:

```bash
j-cli convert assign-ids analysis.py
```

j-cli comments IPython magic commands in py:percent files so Python tools can
parse them, then restores the commands when syncing to `.ipynb`. Python-body
cell magics such as `%%timeit` and `%%writefile` keep their body as Python code;
other cell magics are commented through the end of the cell.

## Development

### Project environment binding and migration

For a local Server, bind a notebook to an installed Pixi environment and reuse
the session by its path relative to the Server root:

```bash
j-cli bind NOTEBOOK --env ENV --runtime r
j-cli status NOTEBOOK
j-cli session ensure NOTEBOOK
j-cli env reconcile NOTEBOOK
j-cli migrate plan NOTEBOOK --to-env ENV
j-cli migrate run NOTEBOOK --to-env ENV
```

The kernelspec stays in the project; configure the Server with the returned
`JUPYTER_PATH`. Migration defaults to the complete user namespace and preserves
the source session. `--release-source-after-save` requires explicit permission
to release it after a validated save. A failed import retains one recovery
file; `migrate run NOTEBOOK --resume` continues that recovery. Successful
migration removes its own temporary files and keeps external user data intact.
See [workflow boundaries](docs/environment-workflow.md) and the
[migration skill reference](skills/j-cli/references/migration.md).

R execution uses the existing CLI and native IRkernel MIME notebook output.
R sessions support variable previews and JSON object inspection:

```bash
j-cli --json vars <session_selector>
j-cli --json vars <session_selector> --name df
j-cli --json vars <session_selector> --name df --start 101 --limit 100
```

R queries read `.GlobalEnv` without leaving helper variables. Lists exclude hidden
names and do not evaluate active bindings; explicit `--name` can inspect a hidden
object but refuses active bindings. Names are literal, not R expressions.
Single-object results retain `name/type/value/variables_reference/source` and add
`class`, `dim`, `length`, and `size_bytes` (an R `object.size()` estimate). `type`
means `typeof()`, so a data.frame has type `list` and class `["data.frame"]`.
Lists use short previews; full metadata and size are computed only on explicit
inspection. Custom methods or delayed promises can run R code during inspection.

Paging requires `--name` and an R data.frame. Specifying either `--start` or
`--limit` enables paging, defaulting the other to 1 or 100. Rows are 1-based,
with at most 1,000 per request. The `page` object contains `start`, `limit`,
`total_rows`, ordered `columns` (name/class/type), `row_names`, and positional
`rows`, preserving duplicate column names. Empty or out-of-range pages have no
rows. Without paging options, no full table data is transferred.

Supported columns: logical, integer, numeric, character, factor labels, Date
(`YYYY-MM-DD`), and POSIXct (UTC ISO text). NA is JSON null; numeric NaN/Inf/-Inf
are strings, interpreted using column type. Complex/list/custom columns are
rejected rather than silently coerced. R `--rich` retains ordinary-information
fallback; it adds no MIME or images. Python inspection is unchanged and Python
paging is not supported. R queries use the existing timeout/interrupt recovery;
they do not write notebook outputs or store query code in execution history.
R text conversion is included:

```bash
j-cli convert ipynb-to-r analysis.ipynb analysis.R
j-cli convert r-to-ipynb analysis.R
j-cli exec <session_selector> --file analysis.R
```

Run `pixi run --locked -e test bootstrap` followed by
`pixi run --locked -e test test --require-ir` to exercise both kernels.
Run `uv build` to build the local distributions.

## License

MIT
