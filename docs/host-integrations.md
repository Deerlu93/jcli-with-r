# Agent integrations and Git hooks

## `setup claude`

Install Claude Code hooks (`PreToolUse` and `PostToolUse`) that intercept notebook-execution bypass tools and keep notebook/text pairs in sync, redirecting Claude to use j-cli instead.

```bash
j-cli setup claude           # default: .claude/settings.local.json (gitignored)
j-cli setup claude --project # .claude/settings.json (committed, team-shared)
j-cli setup claude --user    # ~/.claude/settings.json (global, all projects)

# remove all j-cli managed hooks from the target file
j-cli setup claude --remove
j-cli setup claude --project --remove
```

The install command is idempotent — re-running updates hooks in place without duplicating them. `--remove` prunes only j-cli managed entries, preserving any unrelated user hooks. If the settings file becomes empty after removal it is deleted.

## `setup git`

Check your current `core.hooksPath` and pre-commit hook first. Project setup changes the hooks path and can overwrite an existing hook at the destination. Local setup can also replace the existing pre-commit file. Back up custom hooks before installing.

Install a `pre-commit` hook shim that runs `j-cli _hooks pre-commit-pair-sync` and update `.gitignore` to ignore `*.ipynb`. The hook blocks all staged notebooks; `--include` filters only which text pairs to synchronize.

```bash
j-cli setup git              # default: .githooks/pre-commit + set core.hooksPath
j-cli setup git --local      # .git/hooks/pre-commit (this clone only)
j-cli setup git --include "src/*.py"  # only sync matching files

# remove the managed hook and gitignore block
j-cli setup git --remove
j-cli setup git --local --remove
```

`--remove` deletes the hook only if it was written by j-cli, leaves `core.hooksPath` alone if it points to a non-j-cli directory, and removes the managed `.gitignore` block. During removal, unrecognised hooks are skipped with a warning.

## `setup codex`

Install Codex hooks (`PreToolUse` and `PostToolUse`) that intercept notebook-execution bypass tools and keep notebook/text pairs in sync, redirecting Codex to use j-cli instead.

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
For an existing installation, rerun `setup codex` at the original scope to
enable model-visible synchronization diagnostics, then review the updated
post hook with `/hooks`. See [hook exit codes](hook-exit-codes.md).

**What gets installed (4 hooks):**

| Hook | Event | Trigger | Action |
|------|-------|---------|--------|
| `notebook-exec-guard` | PreToolUse (Bash) | `jupyter nbconvert --execute`, `papermill`, `runipy`, `ipython <.ipynb>` | Hard deny, redirect to j-cli |
| `python-run-guard` | PreToolUse (Bash) | Bash command targeting a paired Python or R script | Soft deny, suggest j-cli session |
| `pair-drift-guard-pre` | PreToolUse (apply_patch) | `apply_patch` touching a notebook/text pair | Detect drift, auto-merge, deny stale edits |
| `pair-drift-guard-post` | PostToolUse (apply_patch) | After `apply_patch` completes | Auto-sync the other side of the pair |

> `notebook-edit-guard` is not installed for Codex — Codex has no `NotebookEdit` tool; file edits go through `apply_patch` instead.

## `setup dsh`

Install the self-contained native TypeScript adapter for DeepSeek Harness (DSH).
The adapter is packaged inside `jupyter-jcli`, has no official DSH hook-bridge
dependency, and invokes the installed `j-cli` guards through DSH's native shell
service (`resolve`, `execute`, and the execution handle's `result`). The
post-edit guard runs when `edit` or `write` succeeds. It does not require `tsc`,
`tsx`, npm, or a separate Node project.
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
modules, and ensure its `PATH` resolves the
updated `j-cli` installation. No compiler or package manager is needed at
runtime.

Re-running `setup dsh` migrates a managed legacy bridge row in place to the
native row. An old `.dsh/jcli-hooks.json` (or the global file with the same name)
is cleaned only of j-cli-managed entries; user entries remain in place. If custom
entries remain,
setup warns that the native adapter does not execute those legacy hooks and they
must be configured separately. `--remove` also understands this old layout and
never deletes user configuration. See [hook exit codes](hook-exit-codes.md):
`0` means allow/success, `2` means an explicit pre-hook refusal, and `1` means
parse, I/O, Git, synchronization, or baseline failure. Post-hook failures keep
the tool result and add a diagnostic.

## `setup opencode`

Install a self-contained OpenCode plugin that intercepts notebook-execution bypass tools and keeps notebook/text pairs in sync. OpenCode loads JavaScript files from its plugin directories at startup.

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
