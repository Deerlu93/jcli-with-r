"""Direct serializer checks: real objects, independent R processes, no mocks of IO."""

import json
import os
from pathlib import Path
import shutil
import subprocess
from types import SimpleNamespace
import zipfile

import pytest

from jupyter_jcli.migration import providers
from jupyter_jcli.migration.python_snippets import PYTHON
from jupyter_jcli.migration.r_snippets import R


def python_request(monkeypatch, namespace, operation, **kwargs):
    messages = []
    monkeypatch.setattr("IPython.display.display", lambda data, **_: messages.append(data["application/json"]))
    before = set(namespace)
    exec(PYTHON, {"_namespace": namespace, "_hidden": {"In": []},
                  "_parameters_json": json.dumps({"operation": operation, "names": None,
                     "types": None, "format": "python-archive", **kwargs})})
    assert not {name for name in namespace if name not in before} - set(messages[-1].get("names", []))
    return messages[-1]


def test_python_default_is_complete_and_preserves_aliases(tmp_path, monkeypatch):
    shared = [1, {"answer": 42}]
    namespace = {"first": shared, "second": shared, "_private": "retained", "In": []}
    path = tmp_path / "namespace.zip"
    report = python_request(monkeypatch, namespace, "export", path=str(path))
    assert report["names"] == ["_private", "first", "second"]
    assert report["count"] == 3 and report["bytes"] == path.stat().st_size
    restored = {}
    assert python_request(monkeypatch, restored, "import", path=str(path))["count"] == 3
    assert restored["first"] == shared
    assert restored["first"] is restored["second"]
    assert set(namespace) == {"first", "second", "_private", "In"}


def test_python_unsupported_is_named_and_never_silently_skipped(tmp_path, monkeypatch):
    with (tmp_path / "open.txt").open("w") as handle:
        namespace = {"data": [1], "handle": handle, "module": os}
        report = python_request(monkeypatch, namespace, "inspect")
        assert report["count"] == 3
        assert {item["name"] for item in report["unsupported"]} == {"handle", "module"}
        checkpoint = tmp_path / "namespace.zip"
        result = python_request(monkeypatch, namespace, "export", path=str(checkpoint))
        assert result["error"]["code"] == "MIGRATION_UNSUPPORTED"
        assert "handle" in result["error"]["message"] and "module" in result["error"]["message"]
        assert not checkpoint.exists()
        result = python_request(monkeypatch, namespace, "export", path=str(checkpoint), types=["json"])
        assert result["names"] == ["data"]


def test_python_explicit_names_and_numpy_type(tmp_path, monkeypatch):
    numpy = pytest.importorskip("numpy")
    namespace = {"array": numpy.arange(6).reshape(2, 3), "other": 5}
    checkpoint = tmp_path / "namespace.zip"
    result = python_request(monkeypatch, namespace, "export", path=str(checkpoint), types=["numpy"])
    assert result["names"] == ["array"]
    with zipfile.ZipFile(checkpoint) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["objects"][0]["type"] == "numpy"
        assert archive.read(manifest["objects"][0]["file"]).startswith(b"\x93NUMPY")
    restored = {}
    python_request(monkeypatch, restored, "import", path=str(checkpoint))
    numpy.testing.assert_array_equal(restored["array"], namespace["array"])
    error = python_request(monkeypatch, namespace, "inspect", names=["missing"])
    assert error["unsupported"] == [{"name": "missing", "reason": "Variable not found"}]
    report = python_request(monkeypatch, {"unsafe": numpy.array([object()], dtype=object)}, "inspect", types=["numpy"])
    assert report["count"] == 1
    assert report["unsupported"][0]["name"] == "unsafe"


def test_python_failed_import_keeps_namespace_unchanged(tmp_path, monkeypatch):
    checkpoint = tmp_path / "broken.zip"
    with zipfile.ZipFile(checkpoint, "w") as archive:
        archive.writestr("0.json", "42")
        archive.writestr("manifest.json", json.dumps({"version": 1, "objects": [
            {"name": "valid", "type": "json", "file": "0.json"},
            {"name": "invalid", "type": "json", "file": "../escape.json"},
        ]}))
    namespace = {"original": 1}
    result = python_request(monkeypatch, namespace, "import", path=str(checkpoint))
    assert "error" in result
    assert namespace == {"original": 1}


def test_python_inspection_rejects_lossy_numpy_and_pandas_variants(monkeypatch):
    numpy = pytest.importorskip("numpy")
    pandas = pytest.importorskip("pandas")
    variants = {
        "matrix": numpy.matrix([[1, 2]]),
        "records": numpy.array([(1,)], dtype=[("x", "i4")]).view(numpy.recarray),
        "masked": numpy.ma.array([1, 2], mask=[False, True]),
        "dtype_metadata": numpy.array([1], dtype=numpy.dtype("i4", metadata={"unit": "m"})),
        "index": pandas.RangeIndex(3),
        "tuple_name": pandas.Series([1, 2], name=("a", "b")),
        "nested_objects": pandas.DataFrame({"x": [[1, 2], [3]]}),
        "multiindex": pandas.DataFrame({"x": [1, 2]}, index=pandas.MultiIndex.from_tuples([("a", 1), ("b", 2)])),
    }
    report = python_request(monkeypatch, variants, "inspect", types=["numpy", "pandas"])
    assert report["count"] == len(variants)
    assert {item["name"] for item in report["unsupported"]} == set(variants)


def test_python_pandas_preserves_supported_metadata(tmp_path, monkeypatch):
    pandas = pytest.importorskip("pandas")
    frame = pandas.DataFrame({"text": pandas.Series(["a", "b"], dtype=object),
                              "nullable": pandas.Series([1, None], dtype="Int64")})
    frame.index = pandas.Index(["r0", "r1"], dtype=object, name="row")
    frame.columns = pandas.Index(["text", "nullable"], dtype=object, name="field")
    frame.attrs = {"source": "example", "config": {"bins": [1, 2]}}
    series = pandas.Series([3.0, 4.0], name="scores")
    series.attrs = {"unit": "m"}
    checkpoint = tmp_path / "tables.zip"
    result = python_request(monkeypatch, {"frame": frame, "series": series}, "export", path=str(checkpoint))
    assert "error" not in result, result
    restored = {}
    python_request(monkeypatch, restored, "import", path=str(checkpoint))
    pandas.testing.assert_frame_equal(restored["frame"], frame)
    pandas.testing.assert_series_equal(restored["series"], series)
    assert restored["frame"].attrs == frame.attrs
    assert restored["series"].attrs == series.attrs


def test_python_scientific_types_and_nested_resources(tmp_path, monkeypatch):
    numpy = pytest.importorskip("numpy")
    pandas = pytest.importorskip("pandas")
    sparse = pytest.importorskip("scipy.sparse")
    anndata = pytest.importorskip("anndata")
    frame = pandas.DataFrame({"group": pandas.Categorical(["a", "b"]), "x": [1, 2]})
    matrix = sparse.csr_matrix(numpy.eye(2))
    adata = anndata.AnnData(matrix, obs=frame.copy())
    adata.uns["array"] = numpy.arange(3)
    namespace = {"frame": frame, "matrix": matrix, "adata": adata}
    checkpoint = tmp_path / "namespace.zip"
    result = python_request(monkeypatch, namespace, "export", path=str(checkpoint), types=["pandas", "scipy_sparse", "anndata"])
    assert result["count"] == 3, result
    restored = {}
    python_request(monkeypatch, restored, "import", path=str(checkpoint))
    pandas.testing.assert_frame_equal(restored["frame"], frame)
    assert (restored["matrix"] != matrix).nnz == 0
    numpy.testing.assert_array_equal(restored["adata"].uns["array"], adata.uns["array"])
    with (tmp_path / "resource.txt").open("w") as handle:
        adata.uns["resource"] = handle
        report = python_request(monkeypatch, {"adata": adata}, "inspect")
        assert report["unsupported"][0]["name"] == "adata"


def test_anndata_export_preserves_source_and_annotation_types(tmp_path, monkeypatch):
    numpy = pytest.importorskip("numpy")
    pandas = pytest.importorskip("pandas")
    anndata = pytest.importorskip("anndata")
    obs = pandas.DataFrame({"label": pandas.Series(["a", "a", "b", "b"], dtype=object)})
    var = pandas.DataFrame({"feature": pandas.Series(["g", "g"], dtype=object)})
    adata = anndata.AnnData(numpy.arange(8).reshape(4, 2), obs=obs, var=var)
    adata.raw = adata
    adata.obs.attrs = {"source": "original"}
    adata.obs.columns.name = "annotation"
    before = {"obs": adata.obs.copy(deep=True), "var": adata.var.copy(deep=True), "raw_var": adata.raw.var.copy(deep=True)}
    matrix = adata.X
    checkpoint = tmp_path / "annotations.zip"
    result = python_request(monkeypatch, {"adata": adata}, "export", path=str(checkpoint))
    assert "error" not in result, result
    assert adata.X is matrix
    for name, frame in (("obs", adata.obs), ("var", adata.var), ("raw_var", adata.raw.var)):
        pandas.testing.assert_frame_equal(frame, before[name])
        assert frame.attrs == before[name].attrs
    restored = {}
    result = python_request(monkeypatch, restored, "import", path=str(checkpoint))
    assert "error" not in result, result
    for name, frame in (("obs", restored["adata"].obs), ("var", restored["adata"].var), ("raw_var", restored["adata"].raw.var)):
        pandas.testing.assert_frame_equal(frame, before[name])
        assert frame.attrs == before[name].attrs
    monkeypatch.setattr(anndata.AnnData, "write_h5ad", lambda self, path, compression=None: None)
    report = python_request(monkeypatch, {"adata": adata}, "inspect")
    assert "convert_strings_to_categoricals=False" in report["unsupported"][0]["reason"]


@pytest.mark.parametrize("container", [[1, 2], (1, 2)])
def test_anndata_inspection_rejects_nested_container_type_changes(monkeypatch, container):
    numpy = pytest.importorskip("numpy")
    anndata = pytest.importorskip("anndata")
    adata = anndata.AnnData(numpy.eye(2))
    adata.uns["nested"] = {"container": container}
    report = python_request(monkeypatch, {"adata": adata}, "inspect", types=["anndata"])
    assert report["count"] == 1
    assert report["unsupported"][0]["name"] == "adata"
    assert "list/tuple" in report["unsupported"][0]["reason"]


@pytest.fixture
def rscript():
    executable = os.environ.get("JCLI_TEST_RSCRIPT") or shutil.which("Rscript")
    if not executable:
        pytest.skip("Rscript not available")
    return executable


def r_request(rscript, setup, operation, **kwargs):
    params = {"operation": operation, "format": "r-native", "names": None, "types": None, **kwargs}
    code = R.replace("PARAMETERS_JSON", json.dumps(json.dumps(params)))
    # Publish the exact provider JSON as stdout outside an IRkernel process.
    code = code.replace("IRdisplay::display_json(", "cat(")
    result = subprocess.run([rscript, "--vanilla", "-"], input=setup + "\n" + code,
                            capture_output=True, text=True, timeout=60, check=True)
    lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
    assert lines, result.stdout + result.stderr
    return json.loads(lines[-1])


@pytest.mark.parametrize("format", ["r-native", "r-qs2"])
def test_r_full_namespace_preserves_references_classes_closures(tmp_path, rscript, format):
    if format == "r-qs2":
        probe = r_request(rscript, "", "probe")
        if "r-qs2" not in probe["formats"]:
            pytest.skip("qs2 not installed")
    path = str(tmp_path / "namespace.snapshot")
    setup = '''
methods::setClass("JcliExample", slots = c(value = "numeric"))
e <- new.env(parent = baseenv()); e$value <- 42; e$self <- e
a <- e; b <- e
fun <- evalq(function(x = 1) value + x, e)
s4 <- methods::new("JcliExample", value = 3)
custom <- structure(list(answer = 7), class = "JcliCustom")
.hidden <- "included"
version <- package_version("1.2.3")
'''
    report = r_request(rscript, setup, "export", path=path, format=format)
    assert "error" not in report, report
    assert {"a", "b", "e", "fun", "s4", "custom", ".hidden"} <= set(report["names"])
    assert report["bytes"] == Path(path).stat().st_size
    verify = '''
stopifnot(identical(a, b), identical(a$self, a), fun() == 43,
    methods::is(s4, "JcliExample"), methods::slot(s4, "value") == 3,
    methods::slot(methods::new("JcliExample", value=4), "value") == 4,
    inherits(custom, "JcliCustom"), .hidden == "included", version == "1.2.3")
stopifnot(!any(c("params", "objects", "inspection", "run", "inspect_graph") %in% ls(all.names=TRUE)))
'''
    params = {"operation": "import", "format": format, "path": path}
    code = R.replace("PARAMETERS_JSON", json.dumps(json.dumps(params))).replace("IRdisplay::display_json(", "cat(")
    result = subprocess.run([rscript, "--vanilla", "-"], input=code + "\n" + verify, capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert json.loads(result.stdout)["count"] == report["count"]


def test_r_resources_and_active_bindings_rejected_without_evaluation(tmp_path, rscript):
    setup = '''
handle <- file(tempfile(), "w")
state <- new.env(); state$handle <- handle
makeActiveBinding("active", function() stop("MUST NOT EXECUTE"), .GlobalEnv)
'''
    report = r_request(rscript, setup, "inspect")
    assert {item["name"] for item in report["unsupported"]} == {"handle", "state", "active"}
    path = tmp_path / "namespace.rds"
    result = r_request(rscript, setup, "export", path=str(path))
    assert result["error"]["code"] == "MIGRATION_UNSUPPORTED"
    assert "MUST NOT EXECUTE" not in result["error"]["message"]
    assert not path.exists()


def test_r_kernel_runtime_is_not_user_memory_or_overwritten(tmp_path, rscript):
    runtime = 'suppressPackageStartupMessages(library(IRkernel))\n'
    empty = r_request(rscript, runtime, "inspect")
    assert empty["count"] == 0 and empty["names"] == []
    checkpoint = tmp_path / 'user-hidden.rds'
    report = r_request(rscript, runtime + '.hidden <- 42L\n', "export", path=str(checkpoint))
    assert report["names"] == [".hidden"] and report["count"] == 1
    conflict = r_request(rscript, runtime + '.pbd_env <- list(user_data=42L)\n.hidden <- 7L\n', "inspect")
    assert conflict["count"] == 2
    assert [item['name'] for item in conflict['unsupported']] == ['.pbd_env']

    # A legacy/custom snapshot must not replace the target kernel's runtime,
    # and a rejection must not partially assign another user binding.
    unsafe = tmp_path / 'runtime-conflict.rds'
    saved = r_request(rscript, '.pbd_env <- list(user_data=42L)\n.hidden <- 7L\n',
                      'export', path=str(unsafe))
    assert saved['count'] == 2
    parameters = {"operation": "import", "format": "r-native", "path": str(unsafe)}
    code = R.replace('PARAMETERS_JSON', json.dumps(json.dumps(parameters))).replace('IRdisplay::display_json(', 'cat(')
    verify = '''
stopifnot(identical(runtime_before, .pbd_env), !exists(".hidden", .GlobalEnv, inherits=FALSE))
'''
    result = subprocess.run([rscript, '--vanilla', '-'],
        input=runtime + 'runtime_before <- .pbd_env\n' + code + '\n' + verify,
        capture_output=True, text=True, timeout=60)
    assert result.returncode == 0, result.stdout + result.stderr
    assert 'Cannot overwrite destination kernel runtime binding' in result.stdout


def test_provider_wrapper_uses_private_helpers_and_exposes_kernel_errors(monkeypatch):
    def execute(kernel, code, *, timeout, store_history):
        assert store_history is False
        assert code.startswith("exec(")
        return {"status": "error", "outputs": [{"output_type": "error", "evalue": "snapshot failed"}]}
    monkeypatch.setattr(providers, "execute_with_timeout", execute)
    with pytest.raises(providers.MigrationError, match="snapshot failed"):
        providers.probe(SimpleNamespace(), "python")
