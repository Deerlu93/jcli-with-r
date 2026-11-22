"""Optional real SeuratObject smoke test using its bundled PBMC dataset."""

import json

import pytest


def test_seurat_object_and_metadata(r_cli, r_session):
    sid = r_session['session_id']
    available = r_cli('exec', sid, '--code',
                      'cat(requireNamespace("SeuratObject", quietly=TRUE))', '--timeout', '30')
    if 'TRUE' not in available.stdout:
        pytest.skip('SeuratObject is not installed in this R kernel')
    r_cli('exec', sid, '--code', '''
suppressPackageStartupMessages(library(SeuratObject))
pbmc <- local({data("pbmc_small", package="SeuratObject"); pbmc_small})
metadata <- pbmc[[]]
stopifnot(identical(rownames(metadata), colnames(pbmc)))
''', '--timeout', '30')
    info = json.loads(r_cli('vars', sid, '--name', 'pbmc').stdout)
    assert 'Seurat' in info['class']
    assert info['dim'] == [230, 80]
    page = json.loads(r_cli('vars', sid, '--name', 'metadata', '--limit', '3').stdout)['page']
    assert page['total_rows'] == 80
    assert len(page['rows']) == len(page['row_names']) == 3
    assert len(page['columns']) == 7
    children = json.loads(r_cli('vars', sid, '--name', 'pbmc', '--children').stdout)['children']
    assert 'slot:meta.data' in {item['path'] for item in children['items']}
    nested = json.loads(r_cli('vars', sid, '--name', 'pbmc', '--path', 'slot:meta.data', '--limit', '3').stdout)
    assert nested['page'] == page
    unsupported = r_cli('vars', sid, '--name', 'pbmc', '--limit', '1', expected=1)
    assert json.loads(unsupported.stderr)['code'] == 'VARS_UNSUPPORTED'
