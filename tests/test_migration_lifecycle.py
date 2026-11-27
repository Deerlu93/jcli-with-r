"""Source safety, explicit release, and recovery after an import failure."""
from contextlib import contextmanager
import json
from pathlib import Path
from types import SimpleNamespace
import pytest
from jupyter_jcli.migration import lifecycle as migration
from jupyter_jcli.project import ProjectError, write_json


@pytest.fixture
def setup(tmp_path,monkeypatch):
    source={'session_id':'source','kernel_id':'old','kernel_name':'old-spec','path':'a.ipynb','kernel_state':'idle'}
    events=[]
    class Server:
        def __init__(self): self.sessions={'source':dict(source)}; self.sequence=0
        def list_sessions(self): return list(self.sessions.values())
        def create_session(self,spec,path):
            events.append('create'); self.sequence+=1
            session={'session_id':f'candidate{self.sequence}','kernel_id':f'new{self.sequence}','kernel_name':spec,'path':path}
            self.sessions[session['session_id']]=session
            return dict(session)
        def delete_session(self,sid): events.append('delete:'+sid); del self.sessions[sid]
        def rename_session(self,sid,path): self.sessions[sid]['path']=path
    server=Server()
    state_path=tmp_path/'.jcli/bindings.json'
    write_json(state_path,{'a.ipynb':{'manifest':str(tmp_path/'pixi.toml'),'environment':'source','runtime':'r','kernel':'old-spec','path':'a.ipynb','snapshot':'old'}})
    def load(*args):
        state=json.loads(state_path.read_text()); return state_path,state,state['a.ipynb']
    @contextmanager
    def connection(config,kernel_id): yield kernel_id
    monkeypatch.setattr(migration,'load_binding',load)
    monkeypatch.setattr(migration,'environment',lambda *a:{'name':'target','prefix':str(tmp_path),'snapshot':'new'})
    monkeypatch.setattr(migration,'write_spec',lambda *a:{'name':'new-spec'})
    monkeypatch.setattr(migration,'update_notebook_kernel',lambda *a:None)
    monkeypatch.setattr(migration,'_connection',connection)
    monkeypatch.setattr(migration.providers,'probe',lambda *a,**k:{'formats':['r-native']})
    monkeypatch.setattr(migration.providers,'probe_environment',lambda *a,**k:{'formats':['r-native']})
    monkeypatch.setattr(migration.providers,'inspect_namespace',lambda *a,**k:{'names':['obj'],'count':1,'unsupported':[]})
    def export(kernel,runtime,path,**kwargs):
        events.append('export'); Path(path).write_bytes(b'valid checkpoint')
        return {'names':['obj'],'count':1}
    monkeypatch.setattr(migration.providers,'export_namespace',export)
    monkeypatch.setattr(migration.providers,'import_namespace',lambda *a,**k:{'names':['obj'],'count':1})
    return state_path,server,events,SimpleNamespace(server_url='http://localhost:8888',token=None)


def test_failed_import_preserves_source_and_resumes_one_checkpoint(setup,monkeypatch):
    state_path,server,events,config=setup
    def fail(*a,**k): raise ValueError('missing target package')
    monkeypatch.setattr(migration.providers,'import_namespace',fail)
    with pytest.raises(ProjectError,match='missing target package'):
        migration.run('a.ipynb',config,server,to_env='target')
    assert list(server.sessions)==['source'] and server.sessions['source']['path']=='a.ipynb'
    journal=json.loads(state_path.read_text())['a.ipynb']['migration']
    assert list(Path(journal['directory']).iterdir())==[Path(journal['checkpoint'])]
    monkeypatch.setattr(migration.providers,'import_namespace',lambda *a,**k:{'names':['obj'],'count':1})
    result=migration.run('a.ipynb',config,server,resume=True)
    assert result['source_preserved'] and result['checkpoint_removed']
    assert server.sessions['source']['path'].startswith('.jcli/previous/')
    assert not Path(journal['directory']).exists()
    assert 'migration' not in json.loads(state_path.read_text())['a.ipynb']


def test_low_memory_release_occurs_after_export(setup):
    _,server,events,config=setup
    result=migration.run('a.ipynb',config,server,to_env='target',release_source_after_save=True)
    assert events.index('export') < events.index('delete:source') < events.index('create')
    assert not result['source_preserved'] and 'source' not in server.sessions


def test_failed_export_never_releases_source(setup,monkeypatch):
    _,server,events,config=setup
    def fail(*a,**k): raise OSError('disk full')
    monkeypatch.setattr(migration.providers,'export_namespace',fail)
    with pytest.raises(ProjectError,match='disk full'):
        migration.run('a.ipynb',config,server,to_env='target',release_source_after_save=True)
    assert 'source' in server.sessions and 'delete:source' not in events and 'create' not in events


def test_path_handoff_failure_restores_source_and_keeps_checkpoint(setup,monkeypatch):
    state_path,server,events,config=setup
    rename=server.rename_session
    def fail_candidate(sid,path):
        if sid!='source' and path=='a.ipynb': raise OSError('rename rejected')
        rename(sid,path)
    monkeypatch.setattr(server,'rename_session',fail_candidate)
    with pytest.raises(ProjectError,match='rename rejected'):
        migration.run('a.ipynb',config,server,to_env='target')
    assert list(server.sessions)==['source'] and server.sessions['source']['path']=='a.ipynb'
    binding=json.loads(state_path.read_text())['a.ipynb']
    assert binding['environment']=='source'
    assert Path(binding['migration']['checkpoint']).is_file()


def test_changed_checkpoint_cannot_release_source_on_resume(setup,monkeypatch):
    state_path,server,events,config=setup
    def fail(*a,**k): raise OSError('import failed')
    monkeypatch.setattr(migration.providers,'import_namespace',fail)
    with pytest.raises(ProjectError): migration.run('a.ipynb',config,server,to_env='target')
    saved=json.loads(state_path.read_text())['a.ipynb']['migration']
    Path(saved['checkpoint']).write_bytes(b'changed')
    with pytest.raises(ProjectError,match='missing or changed'):
        migration.run('a.ipynb',config,server,resume=True,release_source_after_save=True)
    assert 'source' in server.sessions and 'delete:source' not in events


def test_committed_handoff_cleanup_can_resume_without_deleting_kernels(setup,monkeypatch):
    state_path,server,events,config=setup
    remove=migration.shutil.rmtree
    def fail(*a,**k): raise OSError('checkpoint busy')
    monkeypatch.setattr(migration.shutil,'rmtree',fail)
    with pytest.raises(ProjectError,match='succeeded but checkpoint cleanup'):
        migration.run('a.ipynb',config,server,to_env='target')
    assert len(server.sessions)==2
    assert json.loads(state_path.read_text())['a.ipynb']['migration']['stage']=='committed'
    monkeypatch.setattr(migration.shutil,'rmtree',remove)
    result=migration.run('a.ipynb',config,server,resume=True)
    assert result['checkpoint_removed'] and len(server.sessions)==2
    assert 'migration' not in json.loads(state_path.read_text())['a.ipynb']


def test_missing_destination_type_fails_before_checkpoint_or_candidate(setup,monkeypatch):
    state_path,server,events,config=setup
    monkeypatch.setattr(migration.providers,'inspect_namespace',lambda *a,**k:{'names':['obj'],'count':1,'unsupported':[],'required_types':['numpy']})
    monkeypatch.setattr(migration.providers,'probe_environment',lambda *a,**k:{'formats':['r-native'],'available_types':['json']})
    assert migration.plan('a.ipynb',config,server,to_env='target')['missing_target_types']==['numpy']
    with pytest.raises(ProjectError,match='lacks required object types'):
        migration.run('a.ipynb',config,server,to_env='target')
    assert events==[] and list(server.sessions)==['source']
    assert 'migration' not in json.loads(state_path.read_text())['a.ipynb']


def test_resume_cannot_release_replaced_source_kernel(setup, monkeypatch):
    state_path, server, events, config = setup
    def fail(*a, **k):
        raise OSError('import failed')
    monkeypatch.setattr(migration.providers, 'import_namespace', fail)
    with pytest.raises(ProjectError):
        migration.run('a.ipynb', config, server, to_env='target')
    saved = json.loads(state_path.read_text())['a.ipynb']['migration']
    server.sessions['source']['kernel_id'] = 'new-user-kernel'
    before = list(events)
    with pytest.raises(ProjectError, match='identity changed'):
        migration.run('a.ipynb', config, server, resume=True, release_source_after_save=True)
    assert events == before
    assert server.sessions['source']['kernel_id'] == 'new-user-kernel'
    assert Path(saved['checkpoint']).is_file()


def test_explicit_native_choice_overrides_qs2_and_missing_choice_is_safe(setup, monkeypatch):
    state_path, server, events, config = setup
    both = {'formats': ['r-qs2', 'r-native']}
    monkeypatch.setattr(migration.providers, 'probe', lambda *a, **k: both)
    monkeypatch.setattr(migration.providers, 'probe_environment', lambda *a, **k: both)
    assert migration.plan('a.ipynb', config, server, to_env='target')['format'] == 'r-qs2'
    assert migration.plan('a.ipynb', config, server, to_env='target', checkpoint_format='r-native')['format'] == 'r-native'
    export = migration.providers.export_namespace
    used = []
    def capture(*args, **kwargs):
        used.append(kwargs['format'])
        return export(*args, **kwargs)
    monkeypatch.setattr(migration.providers, 'export_namespace', capture)
    result = migration.run('a.ipynb', config, server, to_env='target', checkpoint_format='r-native')
    assert result['format'] == 'r-native' and used == ['r-native']
    assert result['checkpoint_removed']


def test_unavailable_requested_format_does_not_create_checkpoint(setup):
    state_path, server, events, config = setup
    with pytest.raises(ProjectError, match='not available on both'):
        migration.run('a.ipynb', config, server, to_env='target', checkpoint_format='r-qs2')
    assert events == []
    assert 'migration' not in json.loads(state_path.read_text())['a.ipynb']


def test_cli_passes_explicit_checkpoint_format(monkeypatch):
    from click.testing import CliRunner
    from jupyter_jcli.cli import main
    seen = []
    def plan(*args, **kwargs):
        seen.append(kwargs['checkpoint_format'])
        return {'format': kwargs['checkpoint_format'], 'objects': {'names': []}}
    monkeypatch.setattr(migration, 'plan', plan)
    result = CliRunner().invoke(main, ['--json', 'migrate', 'plan', 'a.ipynb', '--format', 'r-native'])
    assert result.exit_code == 0, result.output
    assert seen == ['r-native'] and json.loads(result.output)['format'] == 'r-native'


def test_candidate_starts_in_the_notebook_parent_directory(setup,monkeypatch):
    state_path,server,events,config=setup
    state=json.loads(state_path.read_text())
    state['a.ipynb']['path']='nested/a.ipynb'
    write_json(state_path,state)
    server.sessions['source']['path']='nested/a.ipynb'
    created_paths=[]
    create=server.create_session
    def record(spec,path):
        created_paths.append(path)
        return create(spec,path)
    monkeypatch.setattr(server,'create_session',record)
    result=migration.run('a.ipynb',config,server,to_env='target')
    assert Path(created_paths[0]).parent==Path('nested')
    assert Path(created_paths[0]).name.startswith('.jcli-candidate-')
    assert result['session']['path']=='nested/a.ipynb'
