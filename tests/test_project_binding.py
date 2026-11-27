"""Project scope, server-relative paths, and selected-environment drift."""
import json
from pathlib import Path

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
    assert (tmp_path/'.jcli/kernels'/binding['kernel']/'kernel.json').is_file()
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
