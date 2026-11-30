"""Private, typed namespace archive. No pickle or executable deserialization."""

PYTHON = r'''
import importlib.util
import inspect
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile
from IPython.display import display

params = json.loads(_parameters_json)

class Unsupported(Exception):
    pass

def available_types():
    available = ["json"]
    for kind, package in (("numpy", "numpy"), ("scipy_sparse", "scipy"), ("pandas", "pandas"), ("anndata", "anndata")):
        try:
            __import__(package)
            if kind == "pandas":
                __import__("pyarrow")
            if kind == "anndata" and "convert_strings_to_categoricals" not in inspect.signature(sys.modules[package].AnnData.write_h5ad).parameters:
                continue
            available.append(kind)
        except ImportError:
            pass
    return available

def category(value):
    cls = type(value)
    modules = {base.__module__.split(".")[0] for base in cls.__mro__}
    if "numpy" in modules:
        import numpy
        if isinstance(value, (numpy.ndarray, numpy.generic)):
            return "numpy"
    if "scipy" in modules:
        from scipy import sparse
        if sparse.issparse(value):
            return "scipy_sparse"
    if "pandas" in modules:
        import pandas
        if isinstance(value, (pandas.DataFrame, pandas.Series, pandas.Index)):
            return "pandas"
    if "anndata" in modules:
        import anndata
        if isinstance(value, anndata.AnnData):
            return "anndata"
    if cls in (type(None), bool, int, float, str, list, dict):
        return "json"
    raise Unsupported("Unsupported Python object: " + cls.__module__ + "." + cls.__qualname__)

def json_value(value, ancestors=None):
    ancestors = set() if ancestors is None else ancestors
    if type(value) not in (type(None), bool, int, float, str, list, dict):
        raise Unsupported("JSON values must contain only null/bool/number/string/list/dict")
    if type(value) in (dict, list):
        if id(value) in ancestors:
            raise Unsupported("JSON cycles are not supported")
        ancestors.add(id(value))
        if type(value) is dict and any(type(key) is not str for key in value):
            raise Unsupported("JSON dictionaries require string keys")
        for child in value.values() if type(value) is dict else value:
            json_value(child, ancestors)
        ancestors.remove(id(value))
    elif type(value) is float and not __import__("math").isfinite(value):
        raise Unsupported("JSON numbers must be finite")

def validate(value, seen=None):
    seen = set() if seen is None else seen
    if id(value) in seen:
        return
    seen.add(id(value))
    kind = category(value)
    if kind == "json":
        json_value(value)
    elif kind == "numpy":
        import numpy
        if type(value) is not numpy.ndarray and not (isinstance(value, numpy.generic) and type(value) is value.dtype.type):
            raise Unsupported("NumPy array subclasses are not preserved by NPY; convert explicitly to ndarray")
        if value.dtype.hasobject:
            raise Unsupported("NumPy object dtype requires pickle and is not supported")
        if value.dtype.metadata is not None or value.dtype.fields is not None:
            raise Unsupported("Structured or metadata-bearing NumPy dtypes are not supported")
    elif kind == "scipy_sparse":
        from scipy import sparse
        supported = tuple(getattr(sparse, prefix + suffix, None) for prefix in ("csr", "csc", "bsr", "dia", "coo")
                          for suffix in ("_matrix", "_array"))
        if type(value) not in supported:
            raise Unsupported("Sparse NPZ supports concrete CSR/CSC/BSR/DIA/COO matrices and arrays only")
    elif kind == "pandas":
        import pandas
        if importlib.util.find_spec("pyarrow") is None:
            raise Unsupported("Pandas migration requires pyarrow for Parquet IO")
        if type(value) not in (pandas.DataFrame, pandas.Series):
            raise Unsupported("Pandas migration supports concrete DataFrame/Series only; Index objects and subclasses are not preserved")
        if not value.flags.allows_duplicate_labels:
            raise Unsupported("Nondefault pandas duplicate-label flags are not preserved")
        json_value(value.attrs)
        axes = [value.index] + ([value.columns] if type(value) is pandas.DataFrame else [])
        for axis in axes:
            if type(axis) not in (pandas.RangeIndex, pandas.Index):
                raise Unsupported("Pandas axes must be plain Index or RangeIndex; specialized indexes are not preserved")
            if axis.name is not None and type(axis.name) is not str:
                raise Unsupported("Pandas axis names must be strings or None")
            if axis.dtype == object and any(type(label) is not str for label in axis):
                raise Unsupported("Object-dtype pandas index labels must be strings")
        if type(value) is pandas.DataFrame:
            if not value.columns.is_unique or any(type(label) is not str for label in value.columns):
                raise Unsupported("Pandas column labels must be unique strings")
        else:
            if type(value.name) not in (type(None), bool, int, float, str):
                raise Unsupported("Pandas Series.name must be a JSON scalar; tuple names are not preserved")
            json_value(value.name)
        columns = (value.iloc[:, i] for i in range(value.shape[1])) if type(value) is pandas.DataFrame else [value]
        for column in columns:
            if column.dtype == object:
                if any(type(child) is not str for child in column):
                    raise Unsupported("Pandas object columns must contain strings only; nested or mixed Python objects are not preserved")
            elif isinstance(column.dtype, pandas.CategoricalDtype):
                for label in column.cat.categories:
                    json_value(label)
                    if type(label) in (list, dict):
                        raise Unsupported("Pandas categorical labels must be JSON scalars")
            elif not isinstance(column.dtype, (pandas.StringDtype, pandas.DatetimeTZDtype)) and (
                    column.dtype.kind not in "biufMm" or type(column.dtype).__module__.split(".")[0] not in {"numpy", "pandas"}):
                raise Unsupported("Pandas dtype is not supported by the lossless Parquet subset: " + str(column.dtype))
    elif kind == "anndata":
        import anndata
        if type(value) is not anndata.AnnData or value.is_view:
            raise Unsupported("AnnData subclasses and views are not preserved; materialize an explicit AnnData copy")
        if value.isbacked:
            raise Unsupported("Backed AnnData requires an open file; load it into memory first")
        if "convert_strings_to_categoricals" not in inspect.signature(value.write_h5ad).parameters:
            raise Unsupported("AnnData.write_h5ad must support convert_strings_to_categoricals=False to avoid modifying source annotations")
        containers = set()
        def nested(child):
            if type(child) is dict:
                if id(child) in containers:
                    raise Unsupported("AnnData nested mapping cycles are not supported")
                containers.add(id(child))
                for key, item in child.items():
                    if type(key) is not str or "/" in key:
                        raise Unsupported("AnnData mapping keys must be strings without '/' to preserve their paths")
                    nested(item)
                containers.remove(id(child))
            elif type(child) in (list, tuple):
                raise Unsupported("AnnData nested list/tuple values are converted to arrays by H5AD; convert explicitly before migrating")
            else:
                validate(child, seen)
        if value.X is not None:
            validate(value.X, seen)
        validate(value.obs, seen)
        validate(value.var, seen)
        for mapping_name, mapping in (("uns", value.uns), ("obsm", value.obsm), ("varm", value.varm),
                                      ("layers", value.layers), ("obsp", value.obsp), ("varp", value.varp)):
            for key, child in mapping.items():
                # AnnData >=0.13 exposes X as layers[None]; X was checked above.
                if mapping_name == "layers" and key is None:
                    continue
                if type(key) is not str or "/" in key:
                    raise Unsupported("AnnData mapping keys must be strings without '/' to preserve their paths")
                nested(child)
        if value.raw is not None:
            validate(value.raw.X, seen)
            validate(value.raw.var, seen)

def select():
    available = sorted(name for name in _namespace
        if name not in _hidden and name not in {"__builtins__", "get_ipython", "exit", "quit", "open", "_", "__", "___"}
        and not re.fullmatch(r"_i\d*|_ii|_iii", name))
    names = list(dict.fromkeys(params["names"] if params["names"] is not None else available))
    selected = {}
    unsupported = []
    required = set()
    for name in names:
        if name not in _namespace:
            unsupported.append({"name": name, "reason": "Variable not found"})
            continue
        value = _namespace[name]
        try:
            kind = category(value)
        except Unsupported as error:
            if params["types"] is None or params["names"] is not None:
                unsupported.append({"name": name, "reason": str(error)})
            continue
        if params["types"] is not None and kind not in params["types"]:
            if params["names"] is not None:
                unsupported.append({"name": name, "reason": "Object does not match requested types"})
            continue
        selected[name] = value
        required.add(kind)
        try:
            validate(value)
        except Unsupported as error:
            unsupported.append({"name": name, "reason": str(error)})
    reported = list(selected) + [item["name"] for item in unsupported if item["name"] not in selected]
    return selected, {"names": reported, "count": len(reported), "unsupported": unsupported, "required_types": sorted(required)}

def write_object(value, kind, path, entry):
    if kind == "json":
        path.write_text(json.dumps(value, ensure_ascii=False, allow_nan=False), encoding="utf-8")
    elif kind == "numpy":
        import numpy
        numpy.save(path, value, allow_pickle=False)
        entry["scalar"] = isinstance(value, numpy.generic)
    elif kind == "scipy_sparse":
        from scipy import sparse
        sparse.save_npz(path, value, compressed=False)
    elif kind == "pandas":
        import pandas
        if isinstance(value, pandas.DataFrame):
            frame = value
            entry["pandas_kind"] = "dataframe"
        elif isinstance(value, pandas.Series):
            frame = value.to_frame(name="value")
            entry.update(pandas_kind="series", name_value=value.name)
        # pandas 3 infers StringDtype on Parquet reads. Record only the object
        # dtype distinctions that would otherwise be silently lost.
        entry["object_columns"] = [name for name in frame.columns if frame[name].dtype == object]
        entry["object_index"] = frame.index.dtype == object
        entry["object_column_index"] = frame.columns.dtype == object
        frame.to_parquet(path, engine="pyarrow", compression=None)
    else:
        frames = {"obs": value.obs, "var": value.var}
        if value.raw is not None:
            frames["raw_var"] = value.raw.var
        entry["frames"] = {name: {"object_columns": [key for key in frame.columns if frame[key].dtype == object],
            "object_index": frame.index.dtype == object, "object_column_index": frame.columns.dtype == object,
            "column_name": frame.columns.name, "attrs": frame.attrs} for name, frame in frames.items()}
        value.write_h5ad(path, compression=None, convert_strings_to_categoricals=False)

def read_object(path, entry):
    kind = entry["type"]
    if kind == "json":
        return json.loads(path.read_text(encoding="utf-8"))
    if kind == "numpy":
        import numpy
        value = numpy.load(path, allow_pickle=False)
        return value[()] if entry.get("scalar") else value
    if kind == "scipy_sparse":
        from scipy import sparse
        return sparse.load_npz(path)
    if kind == "pandas":
        import pandas
        frame = pandas.read_parquet(path, engine="pyarrow")
        for name in entry.get("object_columns", []):
            frame[name] = frame[name].astype(object)
        if entry.get("object_index"):
            frame.index = frame.index.astype(object)
        if entry.get("object_column_index"):
            frame.columns = frame.columns.astype(object)
        if entry["pandas_kind"] == "series":
            value = frame.iloc[:, 0]
            value.name = entry["name_value"]
            return value
        if entry["pandas_kind"] == "dataframe":
            return frame
        raise Unsupported("Unknown pandas checkpoint subtype")
    if kind == "anndata":
        import anndata
        value = anndata.read_h5ad(path)
        frames = {"obs": value.obs, "var": value.var}
        if value.raw is not None:
            frames["raw_var"] = value.raw.var
        for name, metadata in entry.get("frames", {}).items():
            frame = frames[name]
            for key in metadata["object_columns"]:
                frame[key] = frame[key].astype(object)
            if metadata["object_index"]:
                frame.index = frame.index.astype(object)
            if metadata["object_column_index"]:
                frame.columns = frame.columns.astype(object)
            frame.columns.name = metadata["column_name"]
            frame.attrs = metadata["attrs"]
        return value
    raise Unsupported("Unknown checkpoint object type: " + str(kind))

def run():
    operation = params["operation"]
    if operation == "probe":
        return {"language": "python", "formats": ["python-archive"], "available_types": available_types(),
                "runtime": {"version": sys.version.split()[0], "executable": sys.executable}}
    if operation in {"inspect", "export"}:
        selected, inspection = select()
        if operation == "inspect":
            return inspection
        if inspection["unsupported"]:
            raise Unsupported("; ".join(item["name"] + ": " + item["reason"] for item in inspection["unsupported"]))
        path = params["path"]
        created = False
        try:
            with tempfile.TemporaryDirectory(prefix="jcli-migrate-") as directory:
                with zipfile.ZipFile(path, "x", compression=zipfile.ZIP_STORED) as archive:
                    created = True
                    manifest = {"version": 1, "objects": []}
                    shared = {}
                    extensions = {"json": ".json", "numpy": ".npy", "scipy_sparse": ".npz", "pandas": ".parquet", "anndata": ".h5ad"}
                    for name, value in selected.items():
                        if id(value) in shared:
                            manifest["objects"].append({"name": name, "alias": shared[id(value)]})
                            continue
                        kind = category(value)
                        key = str(len(manifest["objects"])) + extensions[kind]
                        entry = {"name": name, "type": kind, "file": key}
                        local = Path(directory) / key
                        write_object(value, kind, local, entry)
                        archive.write(local, key)
                        shared[id(value)] = name
                        manifest["objects"].append(entry)
                        local.unlink()
                    archive.writestr("manifest.json", json.dumps(manifest, ensure_ascii=False))
        except BaseException:
            if created:
                os.unlink(path)
            raise
        return {"format": "python-archive", "names": list(selected), "count": len(selected), "bytes": os.path.getsize(path)}
    selected = {}
    with tempfile.TemporaryDirectory(prefix="jcli-migrate-") as directory:
        with zipfile.ZipFile(params["path"], "r") as archive:
            manifest = json.loads(archive.read("manifest.json"))
            if manifest.get("version") != 1:
                raise Unsupported("Unknown checkpoint manifest version")
            for entry in manifest["objects"]:
                name = entry["name"]
                if type(name) is not str or name in selected:
                    raise Unsupported("Checkpoint object names must be unique strings")
                if "alias" in entry:
                    selected[name] = selected[entry["alias"]]
                    continue
                key = entry["file"]
                if Path(key).name != key:
                    raise Unsupported("Checkpoint payload path must be a filename")
                local = Path(directory) / key
                with archive.open(key) as source, local.open("wb") as target:
                    import shutil
                    shutil.copyfileobj(source, target)
                selected[name] = read_object(local, entry)
                local.unlink()
    _namespace.update(selected)
    return {"names": list(selected), "count": len(selected)}

try:
    result = run()
except Exception as error:
    result = {"error": {"code": "MIGRATION_UNSUPPORTED" if isinstance(error, Unsupported) else
             ("EXPORT_FAILED" if params["operation"] == "export" else "IMPORT_FAILED"),
             "message": str(error)}}
display({"application/json": result}, raw=True)
'''
