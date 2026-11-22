"""Offline R syntax summaries through the public notebook command."""

import json

from click.testing import CliRunner
import nbformat
import pytest

from jupyter_jcli.cli import main
from jupyter_jcli.r_kernel.summary.analysis import summarize_r


def test_r_summary_extracts_syntax_without_evaluating_code():
    data = summarize_r('''library(dplyr)
require(package = "tidyr")
library(dynamic_name, character.only = TRUE)
f <- function(x = 1) { local <- sum(x); local }
g = \\(x) x + 1
1 -> y
z <<- 2
2 ->> outer
df$value <- dplyr::mutate(df, renamed = 3)
items[[1]] = 4
for (i in 1:2) print(i)
结果 <- df |> head()
# fake <- library(ignored)
"fake <- require(ignored)"
''')
    assert data["ast_parsed"] is True
    assert data["imports"] == ["dplyr", "tidyr"]
    assert data["defines"] == ["f", "g"]
    assert data["writes"] == ["f", "local", "g", "y", "z", "outer", "df$value", "items[[1]]"]
    assert data["writes_truncated"] is True
    assert data["calls"] == ["library", "require", "sum", "dplyr::mutate", "print", "head"]
    assert summarize_r("结果 <- 1\nfor (i in 1:2) print(i)")["writes"] == ["结果", "i"]
    assert summarize_r("obj$run(); df %>% head()")["calls"] == ["obj$run", "head"]


@pytest.mark.parametrize("source", ["x <- function(", "x <-", "if (TRUE) {"])
def test_r_summary_invalid_syntax_uses_preview_fallback(source):
    data = summarize_r(source)
    assert data["ast_parsed"] is False
    assert all(data[field] == [] for field in ("imports", "defines", "writes", "calls"))


def test_r_summary_deduplicates_and_bounds_each_category():
    source = "\n".join(f"library(p{i}); f{i} <- function() call{i}()" for i in range(9))
    data = summarize_r(source + "\nlibrary(p0); f0()")
    for field in ("imports", "defines", "writes", "calls"):
        assert len(data[field]) == 8
        assert data[f"{field}_truncated"] is True
    assert summarize_r("x <- 1; x <- 2")["writes"] == ["x"]


def test_r_summary_plain_script_and_notebook_match_offline(tmp_path):
    source = 'library("stats")\nf <- function(x) mean(x)\nresult <- f(1:3)'
    script = tmp_path / "analysis.R"
    script.write_text(source, encoding="utf-8")
    notebook = tmp_path / "analysis.ipynb"
    nbformat.write(nbformat.v4.new_notebook(
        cells=[nbformat.v4.new_code_cell(source)],
        metadata={"kernelspec": {"name": "ir", "display_name": "R", "language": "R"}},
    ), notebook)
    cells = []
    for path in (script, notebook):
        result = CliRunner().invoke(main, ["--server-url", "http://127.0.0.1:1", "--json", "notebook", "summary", str(path)])
        assert result.exit_code == 0, result.output
        data = json.loads(result.output)
        assert data["cell_count"] == 1
        cells.append(data["cells"][0])
    for field in ("ast_parsed", "imports", "defines", "writes", "calls"):
        assert cells[0][field] == cells[1][field]
    assert cells[0]["ast_parsed"] is True
    assert cells[0]["imports"] == ["stats"]
    assert cells[0]["defines"] == ["f"]
    assert cells[0]["writes"] == ["f", "result"]
    assert cells[0]["calls"] == ["library", "mean", "f"]
