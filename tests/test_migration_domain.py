"""Optional real Seurat/ArchR cross-environment checkpoint acceptance."""

import json
import os
from pathlib import Path
import subprocess

import pytest

from jupyter_jcli.migration.r_snippets import R


def provider_code(operation, **parameters):
    params = {"operation": operation, "names": None, "types": None, **parameters}
    return R.replace("PARAMETERS_JSON", json.dumps(json.dumps(params))).replace("IRdisplay::display_json(", "cat(")


def run_r(executable, code, path):
    path.write_text(code, encoding="utf-8")
    result = subprocess.run([str(executable), "--vanilla", str(path)], capture_output=True, text=True, timeout=180)
    assert result.returncode == 0, result.stdout + result.stderr
    json_lines = [line for line in result.stdout.splitlines() if line.startswith("{")]
    assert json_lines, result.stdout + result.stderr
    parsed = [json.loads(line) for line in json_lines]
    assert all("error" not in item for item in parsed), parsed
    return parsed


@pytest.mark.parametrize("format", ["r-native", "r-qs2"])
def test_seurat_archr_cross_environment_checkpoint(tmp_path, format):
    root = os.environ.get("JCLI_TEST_DOMAIN_R")
    if not root:
        pytest.skip("Set JCLI_TEST_DOMAIN_R to the source/target Pixi envs directory")
    source = Path(root) / "source/bin/Rscript"
    target = Path(root) / "target/bin/Rscript"
    snapshot = tmp_path / "namespace.snapshot"
    setup = f'''
base::local({{
    suppressPackageStartupMessages(library(ArchR))
    utils::unzip(system.file("testdata", "PBSmall.zip", package="ArchR"), exdir={json.dumps(str(tmp_path))})
    archr <- ArchR::loadArchRProject({json.dumps(str(tmp_path / 'PBSmall'))}, showLogo=FALSE)
    data("pbmc_small", package="SeuratObject", envir=environment())
    seurat <- Seurat::RunUMAP(pbmc_small, dims=1:10, n.neighbors=10, seed.use=42, verbose=FALSE)
    assign("archr", archr, .GlobalEnv)
    assign("seurat", seurat, .GlobalEnv)
    assign("arrow_paths", ArchR::getArrowFiles(archr), .GlobalEnv)
    assign("arrow_hashes", unname(tools::md5sum(ArchR::getArrowFiles(archr))), .GlobalEnv)
    assign("umap_before", SeuratObject::Embeddings(seurat, "umap"), .GlobalEnv)
    assign("cells_before", ArchR::getCellNames(archr), .GlobalEnv)
    assign("read_log", {json.dumps(str(tmp_path / 'matrix-read.log'))}, .GlobalEnv)
    assign("gene_before", sum(SummarizedExperiment::assay(ArchR::getMatrixFromProject(archr, useMatrix="GeneScoreMatrix", threads=1, verbose=FALSE, logFile={json.dumps(str(tmp_path / 'matrix-before.log'))}))), .GlobalEnv)
    set.seed(42); assign("dense", matrix(rnorm(1000000), ncol=100), .GlobalEnv)
}})
'''
    timed_export = '\nbase::local({ start <- proc.time()[[3L]];\n' + provider_code("export", path=str(snapshot), format=format) + '\ncat("\\n"); cat(jsonlite::toJSON(list(export_seconds=proc.time()[[3L]]-start), auto_unbox=TRUE)); cat("\\n") })\n'
    exported = run_r(source, setup + timed_export, tmp_path / "export.R")
    verify = '''
stopifnot(methods::validObject(seurat), methods::validObject(archr),
    identical(SeuratObject::Embeddings(seurat, "umap"), umap_before),
    identical(ArchR::getCellNames(archr), cells_before),
    identical(ArchR::getArrowFiles(archr), arrow_paths),
    identical(unname(tools::md5sum(arrow_paths)), arrow_hashes),
    sum(SummarizedExperiment::assay(ArchR::getMatrixFromProject(archr, useMatrix="GeneScoreMatrix", threads=1, verbose=FALSE, logFile=read_log))) == gene_before,
    identical(dim(dense), c(10000L,100L)))
stopifnot(!any(c("params", "objects", "run", "inspect_graph") %in% ls(all.names=TRUE)))
'''
    timed_import = 'base::local({ start <- proc.time()[[3L]];\n' + provider_code("import", path=str(snapshot), format=format) + '\ncat("\\n"); cat(jsonlite::toJSON(list(import_seconds=proc.time()[[3L]]-start), auto_unbox=TRUE)); cat("\\n") })\n'
    imported = run_r(target, timed_import + verify, tmp_path / "import.R")
    assert imported[0]["count"] == exported[0]["count"]
    # A second restore must not introduce helpers or invalidate external paths.
    run_r(target, timed_import + timed_import + verify, tmp_path / "repeat.R")
    metrics = {"format": format, "bytes": snapshot.stat().st_size,
               **exported[1], **imported[1], "source": str(source), "target": str(target)}
    metrics["verified"] = ["Seurat UMAP embeddings", "ArchR cells", "GeneScoreMatrix read",
                           "Arrow paths and MD5", "repeated import", "no helper bindings"]
    if format == "r-qs2":
        benchmark = f'''
base::local({{
    objects <- qs2::qs_read({json.dumps(str(snapshot))})
    output <- list()
    path <- {json.dumps(str(tmp_path / 'benchmark.snapshot'))}
    for (iteration in seq_len(3L)) for (format in c("r-native", "r-qs2")) {{
        gc()
        start <- proc.time()[[3L]]
        if (format == "r-qs2") qs2::qs_save(objects, path)
        else saveRDS(objects, path, compress=FALSE, version=3L)
        saved <- proc.time()[[3L]] - start
        size <- unname(file.info(path)$size)
        start <- proc.time()[[3L]]
        restored <- if (format == "r-qs2") qs2::qs_read(path) else readRDS(path)
        loaded <- proc.time()[[3L]] - start
        stopifnot(identical(names(restored), names(objects)),
            identical(SeuratObject::Embeddings(restored$seurat, "umap"), umap_before),
            identical(ArchR::getArrowFiles(restored$archr), arrow_paths))
        output[[length(output)+1L]] <- list(format=format, iteration=iteration,
            save_seconds=saved, read_seconds=loaded, bytes=size)
        unlink(path)
        rm(restored)
    }}
    stopifnot(identical(unname(tools::md5sum(arrow_paths)), arrow_hashes))
    cat(jsonlite::toJSON(list(samples=output, qs2=as.character(packageVersion("qs2")),
        threads=qs2::qopt("nthreads"), R=as.character(getRversion())),auto_unbox=TRUE));cat("\\n")
}})
'''
        raw = run_r(target, timed_import + verify + benchmark, tmp_path / "benchmark.R")[-1]
        from statistics import median
        raw["medians"] = {kind: {field: median(item[field] for item in raw["samples"] if item["format"] == kind)
            for field in ("save_seconds", "read_seconds", "bytes")} for kind in ("r-native", "r-qs2")}
        raw["timing_scope"] = "Serializer calls only; same restored named object collection, alternating formats, warm filesystem; process startup and provider preflight excluded"
        raw["workload"] = "PBSmall ArchR project, pbmc_small Seurat with UMAP, 1,000,000 normal numeric values and verification arrays"
        metrics["serializer_benchmark"] = raw
    (tmp_path / "benchmark.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    if evidence := os.environ.get("JCLI_MIGRATION_EVIDENCE"):
        directory = Path(evidence)
        directory.mkdir(parents=True, exist_ok=True)
        (directory / f"{format}.json").write_text(json.dumps(metrics, indent=2), encoding="utf-8")
    print(json.dumps(metrics))
