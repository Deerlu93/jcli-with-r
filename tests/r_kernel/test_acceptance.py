"""Retained acceptance: execution, lifecycle, editing, collaboration and variables."""
import base64
import json
import shutil
import subprocess
import time
from xml.etree import ElementTree

import nbformat
import pytest
from click.testing import CliRunner

from jupyter_jcli.cli import main


def notebook(path, *sources):
    nb = nbformat.v4.new_notebook(
        cells=[nbformat.v4.new_code_cell(s, id=f'cell-{i}') for i, s in enumerate(sources)],
        metadata={'kernelspec': {'name': 'ir', 'display_name': 'R', 'language': 'R'}})
    nbformat.write(nb, path)
    return path


def text_output(cell):
    return ''.join(o.get('text', o.get('data', {}).get('text/plain', '')) for o in cell.outputs)


def local_cli(*args, expected=0):
    result = CliRunner().invoke(main, list(map(str, args)))
    assert result.exit_code == expected, (result.output, result.exception)
    return result


def test_r_execution_and_outputs(work, artifacts, r_cli, r_session):
    """Execute, observe a real error, fix it, retain native MIME outputs."""
    assert '"ir"' in r_cli('kernelspec', 'list').stdout
    sid = r_session['session_id']
    path = notebook(work / 'native.ipynb',
        'value <- 40; value + 2',
        'df <- data.frame(value=1:3, label=c("甲", "乙", "丙")); df',
        'options(repr.plot.width=5, repr.plot.height=3, jupyter.plot_mimetypes="image/png"); plot(df$value, type="b", main="IRkernel PNG")',
        'options(jupyter.plot_mimetypes="image/svg+xml"); plot(df$value, type="b", main="IRkernel SVG")',
        'stop("repair this task")',
        'cat("first\\n"); print("second"); warning("real R warning")')
    r_cli('exec', sid, '--file', path, expected=1)
    nb = nbformat.read(path, 4)
    assert nb.cells[4].outputs[0].output_type == 'error'
    assert nb.cells[5].execution_count is None
    first_outputs = nb.cells[1].outputs
    nb.cells[4].source = 'value + 3'
    nbformat.write(nb, path)
    r_cli('exec', sid, '--file', path, '--cell', '4:')
    nb = nbformat.read(path, 4)
    nbformat.validate(nb)
    assert nb.cells[1].outputs == first_outputs
    assert '43' in text_output(nb.cells[4])
    data = [o.data for c in nb.cells for o in c.outputs if 'data' in o]
    table = next(d for d in data if '<table' in d.get('text/html', ''))
    assert '<table' in table['text/html'] and '甲' in table['text/html']
    png = next(d['image/png'] for d in data if 'image/png' in d)
    assert base64.b64decode(png).startswith(b'\x89PNG\r\n\x1a\n')
    svg = next(d['image/svg+xml'] for d in data if 'image/svg+xml' in d)
    assert ElementTree.fromstring(svg).tag.endswith('svg')
    streams = text_output(nb.cells[5])
    assert streams.index('first') < streams.index('second') and 'real R warning' in streams
    assert all(isinstance(c.execution_count, int) for c in nb.cells)
    error = r_cli('exec', sid, '--code', 'stop("inline error")', expected=1)
    assert json.loads(error.stderr)['code'] == 'EXECUTION_ERROR'
    shutil.copy2(path, artifacts / 'r-execution/r-native.ipynb')


def test_r_session_lifecycle(work, artifacts, r_cli, r_session):
    """Fresh CLI processes reconnect after idle periods; never restore state."""
    sid, kid = r_session['session_id'], r_session['kernel_id']
    server = r_session['server']
    setup = '''pid0 <- Sys.getpid()
sentinel <- 41
counter <- 0L
saved_df <- data.frame(x=1:3, label=c("a","b","c"))
add_saved <- function(x) x + sentinel
options(digits=7, jupyter.plot_mimetypes="image/svg+xml", repr.plot.width=5)
cat(jsonlite::toJSON(list(pid=pid0, counter=counter), auto_unbox=TRUE))'''
    check = '''stopifnot(Sys.getpid() == pid0, sentinel == 41,
 identical(saved_df, data.frame(x=1:3, label=c("a","b","c"))),
 add_saved(1) == 42, getOption("digits") == 7,
 getOption("jupyter.plot_mimetypes") == "image/svg+xml", getOption("repr.plot.width") == 5,
 counter == EXPECTED)
counter <- counter + 1L
cat(jsonlite::toJSON(list(pid=Sys.getpid(), counter=counter), auto_unbox=TRUE))'''
    path = notebook(work / 'reconnect.ipynb', setup,
        *(check.replace('EXPECTED', str(i)) for i in range(3)),
        'stopifnot(Sys.getpid() == pid0, counter == 3L, add_saved(1) == 42, getOption("digits") == 7); counter')
    r_cli('exec', sid, '--file', path, '--cell', '0')
    initial = json.loads(text_output(nbformat.read(path, 4).cells[0]))
    evidence = {'session_id': sid, 'kernel_id': kid, 'r_pid': initial['pid'], 'reconnections': []}
    for index, delay in enumerate((1, 5, 30), 1):
        # Each earlier subprocess has exited: no client is kept open here.
        started = time.monotonic()
        time.sleep(delay)
        elapsed = time.monotonic() - started
        assert server.get_kernel_id_for_session(sid) == kid
        r_cli('exec', sid, '--file', path, '--cell', str(index))
        state = json.loads(text_output(nbformat.read(path, 4).cells[index]))
        assert state == {'pid': initial['pid'], 'counter': index}
        evidence['reconnections'].append({'idle_seconds': elapsed, **state})
    timeout = r_cli('exec', sid, '--code', 'Sys.sleep(30)', '--timeout', '1', expected=1)
    assert json.loads(timeout.stderr)['code'] == 'TIMEOUT'
    r_cli('exec', sid, '--file', path, '--cell', '4')
    proc = subprocess.Popen(r_session['command'] + ['exec', sid, '--code', 'Sys.sleep(30)', '--timeout', '20'],
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            info = next(s for s in server.list_sessions() if s['session_id'] == sid)
            if info['kernel_state'] == 'busy':
                break
            time.sleep(0.1)
        else:
            pytest.fail('Kernel did not become busy')
        r_cli('kernel', 'interrupt', sid)
        out, err = proc.communicate(timeout=10)
        assert proc.returncode == 1, out + err
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.communicate()
    r_cli('exec', sid, '--file', path, '--cell', '4')
    assert server.get_kernel_id_for_session(sid) == kid
    assert next(s for s in server.list_sessions() if s['session_id'] == sid)['kernel_state'] == 'idle'
    evidence['timeout_recovered'] = evidence['interrupt_recovered'] = True
    (artifacts / 'r-execution/reconnect.json').write_text(json.dumps(evidence, indent=2) + '\n')
    shutil.copy2(path, artifacts / 'r-execution/reconnect.ipynb')


def test_r_editing_roundtrip(work, artifacts, r_formats, r_cli, r_session):
    """Convert real outputs, edit/reorder cells, synchronize, execute new results."""
    from jupyter_jcli.formats import ipynb
    from jupyter_jcli.r_kernel.formats import percent
    path = notebook(work / 'analysis.ipynb', 'x <- 10; x', 'data.frame(value=x + 1)', '"# %% 中文"')
    nb = nbformat.read(path, 4)
    nb.cells.append(nbformat.v4.new_markdown_cell('# 中文说明', id='description'))
    nbformat.write(nb, path)
    sid = r_session['session_id']
    r_cli('exec', sid, '--file', path)
    before = nbformat.read(path, 4)
    text = path.with_suffix('.R')
    local_cli('convert', 'ipynb-to-r', path, text)
    original_text = text.read_bytes()
    local_cli('convert', 'assign-ids', text)
    assert text.read_bytes() == original_text
    parsed = percent.load(text)
    parsed.notebook.cells[0].source = 'x <- 20; x'
    parsed.notebook.cells = [parsed.notebook.cells[-1], *parsed.notebook.cells[:-1]]
    percent.dump(parsed, text)
    local_cli('convert', 'r-to-ipynb', text)
    synced = nbformat.read(path, 4)
    assert synced.metadata.kernelspec.language == 'R'
    assert [c.id for c in synced.cells] == ['description', 'cell-0', 'cell-1', 'cell-2']
    assert synced.cells[2].outputs == before.cells[1].outputs
    assert synced.cells[2].execution_count == before.cells[1].execution_count
    r_cli('exec', sid, '--file', text)
    executed = nbformat.read(path, 4)
    assert '21' in text_output(executed.cells[2])
    assert not any(o.output_type == 'error' for c in executed.cells if c.cell_type == 'code' for o in c.outputs)
    unsafe = ipynb.from_node(nbformat.v4.new_notebook(cells=[nbformat.v4.new_code_cell('s <- "one\n# %%\ntwo"')]))
    with pytest.raises(ValueError, match='safely round-trip'):
        percent.dumps(unsafe)
    shutil.copy2(path, artifacts / 'r-formats/analysis.ipynb')
    shutil.copy2(text, artifacts / 'r-formats/analysis.R')


def test_r_pair_collaboration(work, r_formats, monkeypatch):
    """Actual pre/post hooks around a Git-backed two-sided edit."""
    from jupyter_jcli.diff import InSync, check_drift
    def git(*args):
        return subprocess.run(['git', *args], cwd=work, check=True, capture_output=True)
    git('init')
    git('config', 'user.name', 'R acceptance')
    git('config', 'user.email', 'r-acceptance@example.invalid')
    path = notebook(work / 'paired.ipynb', 'x <- 1', 'y <- 2')
    text = path.with_suffix('.R')
    local_cli('convert', 'ipynb-to-r', path, text)
    git('add', text.name)
    git('commit', '-m', 'baseline')
    patch = f'*** Begin Patch\n*** Update File: {text}\n@@\n- y <- 20\n+ y <- 30\n*** End Patch'
    payload = json.dumps({'tool_name': 'apply_patch', 'cwd': str(work), 'tool_input': {'command': ['apply_patch', patch]}})
    def hook(name, expected):
        result = CliRunner().invoke(main, ['_hooks', name, '--platform', 'codex'], input=payload)
        assert result.exit_code == expected, (result.output, result.exception)
        return result.output
    nb = nbformat.read(path, 4)
    nb.cells[0].source = 'x <- 10'
    nbformat.write(nb, path)
    text.write_text(text.read_text().replace('y <- 2', 'y <- 20'))
    assert 'Re-read' in hook('pair-drift-guard-pre', 2)
    assert isinstance(check_drift(text, path), InSync)
    hook('pair-drift-guard-pre', 0)
    text.write_text(text.read_text().replace('y <- 20', 'y <- 30'))
    hook('pair-drift-guard-post', 0)
    assert [c.source for c in nbformat.read(path, 4).cells] == ['x <- 10', 'y <- 30']
    text.write_text(text.read_text().replace('x <- 10', 'x <- 11'))
    nb = nbformat.read(path, 4)
    nb.cells[0].source = 'x <- 12'
    nbformat.write(nb, path)
    saved = text.read_bytes(), path.read_bytes()
    assert 'r-to-ipynb' in hook('pair-drift-guard-pre', 2)
    assert (text.read_bytes(), path.read_bytes()) == saved
    local_cli('convert', 'r-to-ipynb', text)
    monkeypatch.chdir(work)
    git('add', text.name)
    local_cli('_hooks', 'pre-commit-pair-sync')
    assert isinstance(check_drift(text, path), InSync)


def test_r_variables_workflow(artifacts, r_cli, r_session):
    """Inspect, page, reconnect and recover using one real R namespace."""
    sid = r_session['session_id']
    setup = r'''
scalar <- 42L
add <- function(x) x + scalar
mat <- matrix(1:6, nrow=2)
df <- data.frame(id=1:205, label=paste0("行", 1:205), flag=rep(c(TRUE,FALSE,NA), length.out=205))
empty <- df[FALSE, , drop=FALSE]
missing <- data.frame(number=c(NA_real_,NaN,Inf,-Inf,1),
                      label=c(NA_character_,"NA","NaN","Inf","甲"),
                      group=factor(c("a",NA,"b","a","b")),
                      day=as.Date(c(NA,"2026-01-01","2026-01-02","2026-01-03","2026-01-04")),
                      stamp=as.POSIXct(c(NA,0,1,2,3), origin="1970-01-01", tz="UTC"))
names(missing)[2] <- "number"
complex_df <- data.frame(id=1); complex_df$items <- list(list(a=1))
subclass <- df; class(subclass) <- c("custom_frame", "data.frame")
.hidden <- "private"
assign('strange"; stop("injected") # 名', 731L, envir=.GlobalEnv)
active_hits <- 0L
makeActiveBinding("active", function(value) { active_hits <<- active_hits + 1L; 10 }, .GlobalEnv)
options(digits=7)
original_pid <- Sys.getpid()
original_names <- sort(c(ls(all.names=TRUE), "original_names"))
'''
    r_cli('exec', sid, '--code', setup)

    def query(*args, expected=0):
        result = r_cli('vars', sid, *args, expected=expected)
        return json.loads(result.stdout if expected == 0 else result.stderr)

    listed = query()
    names = [v['name'] for v in listed['variables']]
    assert names == sorted(names)
    assert {'df', 'scalar', 'mat', 'add', 'active'} <= set(names)
    assert '.hidden' not in names
    assert next(v for v in listed['variables'] if v['name'] == 'active')['type'] == 'active_binding'
    assert all('size_bytes' not in v for v in listed['variables'])
    sessions = json.loads(r_cli('session', 'list').stdout)['sessions']
    preview = next(s for s in sessions if s['session_id'] == sid)['vars_preview']
    assert not preview.get('unavailable') and preview['total'] == len(names)
    info = query('--name', 'df')
    assert info['type'] == 'list' and info['class'] == ['data.frame']
    assert info['dim'] == [205, 3] and info['length'] == 3 and info['size_bytes'] > 0
    assert 'page' not in info
    assert query('--name', 'scalar')['dim'] is None
    assert query('--name', 'mat')['dim'] == [2, 3]
    assert query('--name', 'add')['value'] == '<function>'
    assert query('--name', '.hidden')['value'] == 'private'
    assert query('--name', 'strange"; stop("injected") # 名')['value'] == '731'
    assert 'data' not in query('--name', 'df', '--rich')

    pages = [query('--name', 'df', '--start', start)['page'] for start in (1, 101, 201)]
    assert [len(p['rows']) for p in pages] == [100, 100, 5]
    assert [r[0] for p in pages for r in p['rows']] == list(range(1, 206))
    assert pages[0]['rows'][2] == [3, '行3', None]
    assert pages[-1]['row_names'] == ['201', '202', '203', '204', '205']
    assert query('--name', 'df', '--limit', 1)['page']['rows'] == [[1, '行1', True]]
    assert query('--name', 'subclass', '--limit', 1)['page']['rows'] == [[1, '行1', True]]
    for name, start in [('empty', 1), ('df', 999)]:
        page = query('--name', name, '--start', start)['page']
        assert page['rows'] == [] and len(page['columns']) == 3
    special = query('--name', 'missing', '--limit', 5)['page']
    assert [c['name'] for c in special['columns']][:2] == ['number', 'number']
    assert [r[0] for r in special['rows']] == [None, 'NaN', 'Inf', '-Inf', 1]
    assert special['rows'][0] == [None, None, 'a', None, None]
    assert special['rows'][1][1:4] == ['NA', None, '2026-01-01']
    assert special['rows'][1][4].startswith('1970-01-01T00:00:00')
    assert special['rows'][1][4].endswith('Z')
    assert query('--name', 'absent', expected=1)['code'] == 'VARIABLE_NOT_FOUND'
    assert query('--name', 'active', expected=1)['code'] == 'VARS_UNSUPPORTED'
    assert query('--name', 'complex_df', '--limit', 1, expected=1)['code'] == 'VARS_UNSUPPORTED'
    assert query('--name', 'scalar', '--start', 1, expected=1)['code'] == 'VARS_UNSUPPORTED'
    assert query('--limit', 1, expected=1)['code'] == 'PARSE_ERROR'
    for args in [('--start', '0'), ('--limit', '1001')]:
        invalid = r_cli('vars', sid, '--name', 'df', *args, expected=2)
        assert 'Invalid value' in invalid.stderr
    human = subprocess.run(
        [*r_session['command'][:-1], 'vars', sid, '--name', 'df', '--limit', '1'],
        text=True, capture_output=True, timeout=45, check=True)
    assert 'size_bytes (R estimate)' in human.stdout and '行1' in human.stdout
    python = json.loads(r_cli('session', 'create', '--kernel', 'python3', '--name', 'paging-python').stdout)
    try:
        unsupported = r_cli('vars', python['session_id'], '--name', 'df', '--limit', 1, expected=1)
        assert json.loads(unsupported.stderr)['code'] == 'VARS_UNSUPPORTED'
        assert 'R data.frame' in unsupported.stderr
    finally:
        r_session['server'].delete_session(python['session_id'])

    pid = query('--name', 'original_pid')['value']
    # Every call is a fresh process; no client is held during the idle interval.
    started = time.monotonic()
    time.sleep(5)
    reconnect_wait = time.monotonic() - started
    assert r_session['server'].get_kernel_id_for_session(sid) == r_session['kernel_id']
    assert query('--name', 'original_pid')['value'] == pid
    assert query('--name', 'df', '--start', 101)['page'] == pages[1]
    r_cli('exec', sid, '--code', '''stopifnot(Sys.getpid() == original_pid,
        scalar == 42L, add(1) == 43L, identical(dim(df), c(205L,3L)),
        getOption("digits") == 7, active_hits == 0L,
        identical(sort(ls(all.names=TRUE)), original_names))''')
    # A delayed promise gives a real interruptible query, without mocking transport.
    r_cli('exec', sid, '--code', 'delayedAssign("slow", {Sys.sleep(10); 99})')
    timeout = query('--name', 'slow', '--timeout', 0.5, expected=1)
    assert timeout['code'] == 'TIMEOUT'
    r_cli('exec', sid, '--code', 'rm(slow); stopifnot(Sys.getpid() == original_pid, active_hits == 0L)')
    assert query('--name', 'scalar')['value'] == '42'
    assert query('--name', 'df', '--start', 201)['page'] == pages[-1]
    evidence = artifacts / 'r-variables'
    evidence.mkdir(exist_ok=True)
    (evidence / 'acceptance.json').write_text(json.dumps({
        'session_id': sid, 'kernel_id': r_session['kernel_id'], 'r_pid': pid,
        'reconnect_wait_seconds': reconnect_wait,
        'object': info, 'pages': pages, 'special_values': special,
        'timeout_code': timeout['code'], 'state_preserved': True,
    }, ensure_ascii=False, indent=2) + '\n')
