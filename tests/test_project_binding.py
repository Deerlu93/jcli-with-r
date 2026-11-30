"""Project scope, server-relative paths, and selected-environment drift."""
import json
from pathlib import Path
from unittest.mock import Mock

import nbformat
import pytest
from jupyter_jcli import project


def test_selected_environment_and_server_relative_binding(tmp_path, monkeypatch):
    manifest=tmp_path/'pixi.toml'; manifest.touch()
    prefixes={name:tmp_path/'.pixi/envs'/name for name in ('one','two')}
    for prefix in prefixes.values():
        (prefix/'conda-meta').mkdir(parents=True); (prefix/'bin').mkdir()
        (prefix/'bin/R').touch()
        (prefix/'conda-meta/r.json').write_text('{"name":"r-base","version":"4.4","build":"0"}')
    def pixi(manifest,*args):
        if args[0]=='shell-hook':
            assert '--as-is' in args
            return {'environment_variables':{}}
        return {'environments_info':[{'name':n,'prefix':str(p)} for n,p in prefixes.items()]}
    monkeypatch.setattr(project,'_pixi',pixi)
    original=project.environment(manifest,'one')['snapshot']
    (prefixes['two']/'conda-meta/extra.json').write_text('{"name":"extra","version":"2"}')
    (tmp_path/'pixi.lock').write_text('unrelated env lock change')
    assert project.environment(manifest,'one')['snapshot']==original
    (prefixes['one']/'conda-meta/extra.json').write_text('{"name":"extra","version":"2"}')
    assert project.environment(manifest,'one')['snapshot']!=original
    root=tmp_path/'notebooks'; root.mkdir()
    nbformat.write(nbformat.v4.new_notebook(),root/'a.ipynb')
    monkeypatch.chdir(tmp_path)
    binding=project.bind('a.ipynb','one','r','http://localhost:8888',server_root=str(root))
    assert binding['path']=='a.ipynb' and binding['jupyter_path']==str(tmp_path/'.jcli')
    assert project.load_binding('a.ipynb','http://127.0.0.1:8888')[2]['server_root']==str(root)
    spec_path = tmp_path / '.jcli/kernels' / binding['kernel'] / 'kernel.json'
    expected = f'pixi_one_r-{tmp_path.name}/notebooks/a.ipynb'
    assert json.loads(spec_path.read_text())['display_name'] == expected
    assert nbformat.read(root / 'a.ipynb', 4).metadata.kernelspec.display_name == expected
    server = Mock()
    server.list_sessions.return_value = []
    assert project.status('a.ipynb', 'http://localhost:8888', server)['display_name'] == expected
    with pytest.raises(project.ProjectError,match='local Jupyter'):
        project.bind('a.ipynb','one','r','http://remote.example',server_root=str(root))
    with pytest.raises(project.ProjectError,match='traversal'):
        project.bind('../a.ipynb','one','r','http://localhost:8888',server_root=str(root))


def test_explicit_kernel_language(tmp_path, monkeypatch):
    (tmp_path/'pixi.toml').touch()
    nbformat.write(nbformat.v4.new_notebook(metadata={'kernelspec':{'name':'ir','display_name':'R','language':'R'}}),tmp_path/'a.ipynb')
    monkeypatch.setattr(project,'environment',lambda *a:{'name':'target','prefix':str(tmp_path),'snapshot':'new'})
    monkeypatch.setattr(project,'write_spec',lambda *a:{'name':'ir','jupyter_path':str(tmp_path/'.jcli')})
    class Server:
        def list_kernelspecs(self): return [{'name':'ir','language':'R'}]
    binding=project.bind('a.ipynb','target',None,'http://localhost:8888',server_root=str(tmp_path),kernel='ir',server=Server())
    assert binding['runtime']=='r'
    with pytest.raises(project.ProjectError,match='exactly one'):
        project.bind('a.ipynb','target','r','http://localhost:8888',server_root=str(tmp_path),kernel='ir',server=Server())
    class Conflict:
        def list_kernelspecs(self): return [{'name':'ir','language':'python'}]
    with pytest.raises(project.ProjectError,match='infer'):
        project.bind('a.ipynb','target',None,'http://localhost:8888',server_root=str(tmp_path),kernel='ir',server=Conflict())


def test_pending_recovery_rejects_bind_without_rewriting_spec(tmp_path, monkeypatch):
    (tmp_path / 'pixi.toml').touch()
    notebook = tmp_path / 'a.ipynb'
    nbformat.write(nbformat.v4.new_notebook(), notebook)
    state_path = tmp_path / '.jcli/bindings.json'
    project.write_json(state_path, {'a.ipynb': {'migration': {'checkpoint': 'keep'}}})
    before = notebook.read_bytes(), state_path.read_bytes()
    def unexpected(*args, **kwargs):
        pytest.fail('A rejected bind must not rewrite kernelspecs')
    monkeypatch.setattr(project, 'write_spec', unexpected)
    with pytest.raises(project.ProjectError, match='recoverable migration'):
        project.bind(str(notebook), 'target', 'r', 'http://localhost:8888', server_root=str(tmp_path))
    assert (notebook.read_bytes(), state_path.read_bytes()) == before


@pytest.mark.parametrize('owner,relative,env,runtime,expected', [
    ('test', 'qc/qc.ipynb', 'default', 'r', 'pixi_default_r-test/qc/qc.ipynb'),
    ('test', 'qc/qc.ipynb', 'test', 'r', 'pixi_test_r-test/qc/qc.ipynb'),
    ('qc', 'qc.ipynb', 'scrna', 'r', 'pixi_scrna_r-qc/qc.ipynb'),
    ('test', 'qc2/qc.v2.ipynb', 'analysis', 'python', 'pixi_analysis_python-test/qc2/qc.v2.ipynb'),
])
def test_notebook_display_name(tmp_path, owner, relative, env, runtime, expected):
    root = tmp_path / owner
    assert project.notebook_display_name('pixi', env, root, root / relative, runtime) == expected
