# jcli-with-r

Run Python and R code in persistent Jupyter kernels, edit notebooks through paired text files, and save real cell outputs. The CLI is called `j-cli` and the Python distribution is `jupyter-jcli`.

Based on [TTTPOB/jcli](https://github.com/TTTPOB/jcli). Modified and maintained by [Deerlu93](https://github.com/Deerlu93). Distributed under the [MIT License](LICENSE).

OpenAI GPT assisted with development.

The [jcli-jupyter branch](https://github.com/Deerlu93/jcli-with-r/tree/jcli-jupyter) preserves the original upstream code at `6d98495`, the starting point for the R changes.

## Install or upgrade

Install the stable version with uv and Python 3.10+:

```sh
uv tool install 'git+https://github.com/Deerlu93/jcli-with-r.git@v0.11.3'
j-cli --version
```

To replace an existing uv tool, add `--force`. Installing by package name alone from PyPI selects the upstream distribution. Use `type -a j-cli` to check which executable your shell uses.

For an agent, run `j-cli setup skill` in the intended project. It backs up a copied skill and links its discovery path to the installed package. Set up host hooks separately if you want automatic synchronization. [Installation and project setup](skills/j-cli/references/setup.md) · [Host integrations](docs/host-integrations.md)

## Connect and select a session

For an existing server, set `JCLI_JUPYTER_SERVER_URL` and `JCLI_JUPYTER_SERVER_TOKEN` or pass `-s` and `-t`. In a new Pixi project, `j-cli setup project` prepares its private `.envrc`. Review it and run `direnv allow`. To start your own server, run `j-cli serve-cmd --serve-backend server --root-dir "$PWD"`, then execute the printed command in the configured shell.

```sh
j-cli healthcheck
j-cli kernelspec list
j-cli session list --no-vars
j-cli kernelspec inspect-file analysis.ipynb
```

Use the actual kernelspec for the notebook language. For example, if the server lists an R spec named `ir`, run `j-cli session create --kernel ir --path notebooks/analysis.ipynb`. The path is relative to the **server root**. Repeating it reuses the matching session; different paths can use the same spec with separate kernels. Use the returned session selector for execution and inspection. File commands such as `exec --file` read a **client-side path**.

For a local server, bind an existing notebook to one installed environment. Select a Conda or Mamba environment by name (`--conda-env scrna` or `--mamba-env scrna`) or installation directory (`--conda-prefix PATH` or `--mamba-prefix PATH`). Select a Python virtual environment with `--uv-env .venv`. Set `--project-root DIR` to choose the notebook project explicitly. For Pixi, optionally select a manifest with `--manifest-path PATH` and bind with `j-cli bind NOTEBOOK --env ENV --runtime r` or `--runtime python`. Use `j-cli status NOTEBOOK` to inspect the binding and `j-cli session ensure NOTEBOOK` to obtain its session. A notebook at `test/qc/qc.ipynb` under project `test` bound to Pixi environment `scrna` displays as `pixi_scrna_r-test/qc/qc.ipynb` for R. The default environment displays as `pixi_default_r-test/qc/qc.ipynb`. Rebind existing notebooks to refresh their labels. Project kernelspecs live under `.jcli`; the server needs that project's Jupyter search path. Use `j-cli status NOTEBOOK` to inspect changes. Run `j-cli env reconcile NOTEBOOK` to apply them; reconciliation can replace an idle, empty session. If live objects need to move, follow the [migration guide](skills/j-cli/references/environment.md).

## Percent format for Python and R

A percent script is editable text with notebook cell markers. Use `# %%` for code and `# %% [markdown]` for Markdown. Keep existing cell IDs when editing or moving cells. Here are equivalent two-cell examples.

**Python** · `analysis.py`

```python
# %% [markdown] id="intro"
# Compute the mean.

# %% id="mean"
from statistics import mean
mean([2, 4, 6])
```

**R** · `analysis.R`

```r
# %% [markdown] id="intro"
# Compute the mean.

# %% id="mean"
mean(c(2, 4, 6))
```

| Task | Python | R |
|---|---|---|
| Export the notebook to editable text | `j-cli convert ipynb-to-py analysis.ipynb analysis.py` | `j-cli convert ipynb-to-r analysis.ipynb analysis.R` |
| Sync edited text to the notebook | `j-cli convert py-to-ipynb analysis.py` | `j-cli convert r-to-ipynb analysis.R` |
| Run the second cell from the script | `j-cli exec SESSION --file analysis.py --cell 1` | `j-cli exec SESSION --file analysis.R --cell 1` |
| Run the second cell from the notebook | `j-cli exec SESSION --file analysis.ipynb --cell 1` | Same command, using the R session |

Choose the example for your language. Edit the text pair and sync source changes via hooks or explicit conversion. Execution reads code from the exact file passed to `--file`. Both percent-script and notebook execution save outputs and execution counts in the corresponding notebook. Execution from a percent script creates its same-stem notebook if needed. A standalone, unpaired Python script without percent markers runs without creating one.

Converting source preserves existing outputs by default; rerun changed cells when you need fresh results. Use `j-cli notebook map TEXT` to inspect alignment and drift. `j-cli convert assign-ids TEXT` can repair missing cell IDs. R uses Jupytext R:percent and checks the source round trip. Mixed-language cells and R cell magics are unsupported. The Python codec handles IPython magic syntax separately. [Python codec details](docs/py-percent-design.md) · [Conversion guide](skills/j-cli/references/convert.md)

## Daily workflows

| Goal | Commands and behavior |
|---|---|
| Read or search files offline | `notebook summary FILE` shows structure and Python/R syntax summaries; `notebook show FILE --cell N` reads full source. Search saved sources and outputs with the bundled ripgrep preprocessor. [View saved results](skills/j-cli/references/view.md) |
| Run code | `exec SESSION --code EXPR` runs a temporary expression. `exec SESSION --file FILE --cell 1:4` runs cells 1 through 3. Default timeout is 10 seconds per cell; explicit `--timeout` is shared across the selection. Use `--json` before the command for machine-readable results (JSONL for file execution). [Execute](skills/j-cli/references/exec.md) |
| Display results | IPython supports display modes including `all` and `last_expr_or_assign`. R uses IRkernel's native text, tables, plots and warnings. Saved notebook results can be read offline. |
| Inspect live variables | `vars SESSION` lists variables; `vars SESSION --name NAME` inspects one. Python supports debugger-backed rich inspection where available. R supports `--children`, repeated `--path` steps and data.frame row paging with `--start` and `--limit`. [Sessions and queries](skills/j-cli/references/session.md) |
| Control a kernel | `kernel interrupt SESSION` interrupts computation. Restart clears memory; closing a session may shut down its kernel. Reuse persistent user sessions and clean up disposable ones. |
| Configure editing hooks | `setup codex`, `setup claude`, `setup dsh`, `setup opencode` and `setup git` configure the selected integration. [Hook behavior](docs/hook-exit-codes.md) |

Prefix commands in the table with `j-cli`. For creation, editing, installation and environment changes, see the [complete skill index](skills/j-cli/SKILL.md).
