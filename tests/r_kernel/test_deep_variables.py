"""Direct nested R inspection against a real IRkernel, without object copies."""
import json
import subprocess


def test_nested_paths_children_and_pages(r_cli, r_session):
    sid = r_session['session_id']
    r_cli('exec', sid, '--code', '''
methods::setClass("JcliNested", slots=c(items="list", label="character"))
weird <- 'strange"; stop("injected") # 名'
parts <- list(data.frame(id=1:3, label=c("a", "b", "c")), NULL, list(42L))
names(parts) <- c(weird, "duplicate", "duplicate")
root <- methods::new("JcliNested", items=parts, label="sample")
root_pid <- Sys.getpid()
root_names <- sort(c(ls(all.names=TRUE), "root_names"))
''')

    def query(*args, expected=0):
        out = r_cli('vars', sid, '--name', 'root', *args, expected=expected)
        return json.loads(out.stdout if expected == 0 else out.stderr)

    slots = query('--children', '--limit', 1)['children']
    assert slots['total'] == 2 and len(slots['items']) == 1
    assert slots['items'][0]['path'] == 'slot:items'
    path = ('--path', 'slot:items')
    elements = query(*path, '--children', '--start', 2, '--limit', 2)['children']
    assert [item['path'] for item in elements['items']] == ['index:2', 'index:3']
    assert elements['items'][0]['type'] == 'NULL'
    assert query(*path, '--children', '--start', 99)['children']['items'] == []
    target = (*path, '--path', 'name:strange"; stop("injected") # 名')
    page = query(*target, '--start', 2, '--limit', 1)
    assert page['path'] == ['slot:items', 'name:strange"; stop("injected") # 名']
    assert page['page']['rows'] == [[2, 'b']]
    assert query(*path, '--path', 'index:3', '--path', 'index:1')['value'] == '42'
    assert query(*path, '--path', 'index:2')['type'] == 'NULL'
    human = subprocess.run(
        [*r_session['command'][:-1], 'vars', sid, '--name', 'root', *path, '--children', '--limit', '1'],
        capture_output=True, text=True, timeout=45, check=True,
    )
    assert 'PATH\tTYPE\tCLASS\tVALUE' in human.stdout
    assert 'index:1' in human.stdout and 'path: slot:items' in human.stdout
    human_page = subprocess.run(
        [*r_session['command'][:-1], 'vars', sid, '--name', 'root', *target, '--limit', '1'],
        capture_output=True, text=True, timeout=45, check=True,
    )
    assert 'ROW\tid\tlabel' in human_page.stdout and '1\t1\ta' in human_page.stdout
    for steps in [('--path', 'slot:missing'), (*path, '--path', 'name:duplicate'),
                  (*path, '--path', 'index:4'), ('--path', 'name:items')]:
        assert query(*steps, expected=1)['code'] == 'VARS_UNSUPPORTED'
    for step in ['index:0', 'index:-1', 'index:1.2', 'bad:x', 'slot:']:
        assert query('--path', step, expected=1)['code'] == 'PARSE_ERROR'
    # The query must leave the existing kernel and global namespace unchanged.
    r_cli('exec', sid, '--code', '''stopifnot(Sys.getpid() == root_pid,
identical(sort(ls(all.names=TRUE)), root_names),
identical(methods::slot(root, "items")[[1]]$id, 1:3))''')
