"""Cell-ending newlines are cosmetic; interior source changes remain guarded."""
import nbformat
import pytest
from jupyter_jcli.formats import ipynb
from jupyter_jcli.r_kernel.formats import percent


@pytest.mark.parametrize('ending', ['\n', '\n\n'])
def test_notebook_with_final_newlines_exports_without_losing_content(ending):
    source='x <- 1  \n\ny <- "two"'+ending
    notebook=nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(source,id='code')])
    parsed=ipynb.from_node(notebook,stable_cell_ids={'code'})
    restored=percent.loads(percent.dumps(parsed))
    assert len(restored.cells)==1
    assert restored.cells[0].source==source.rstrip('\n')
    assert restored.cells[0].cell_id=='code'
    assert notebook.cells[0].source==source


def test_cell_marker_inside_multiline_string_still_rejected():
    source='s <- "one\n# %%\ntwo"\n'
    parsed=ipynb.from_node(nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell(source)]))
    with pytest.raises(ValueError,match='safely round-trip'):
        percent.dumps(parsed)
