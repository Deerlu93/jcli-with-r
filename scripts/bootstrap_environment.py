"""Validate a Pixi/uv environment and register kernels only in its prefix."""

from __future__ import annotations

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def check_environment() -> Path:
    name = os.environ.get("PIXI_ENVIRONMENT_NAME")
    if name not in {"dev", "test"}:
        raise RuntimeError("Run through pixi run -e dev/test bootstrap")
    expected = ROOT / ".venv" / name
    if Path(sys.prefix).resolve() != expected.resolve():
        raise RuntimeError(f"Expected Python environment {expected}, got {sys.prefix}")
    conda_prefix = Path(os.environ["CONDA_PREFIX"]).resolve()
    if Path(sys.base_prefix).resolve() != conda_prefix:
        raise RuntimeError(f"Python must come from Pixi: {sys.base_prefix}")
    if sys.version_info[:2] != (3, 12):
        raise RuntimeError("The development/test baseline requires Python 3.12")
    for command in ("Rscript", "node", "uv"):
        executable = shutil.which(command)
        if executable is None or not Path(executable).resolve().is_relative_to(
            conda_prefix
        ):
            raise RuntimeError(f"{command} must come from {conda_prefix}")
    return expected


def main() -> None:
    prefix = check_environment()
    subprocess.run(
        [
            sys.executable, "-m", "ipykernel", "install",
            "--prefix", str(prefix), "--name", "python3",
            "--display-name", f"Python (jcli {prefix.name})",
        ],
        check=True,
        timeout=60,
    )
    # IRkernel 1.3.2's installspec() returns the kernelspec command's exit code.
    r_code = r'''
    stopifnot(getRversion() >= "4.5", getRversion() < "4.6")
    root <- paste0(normalizePath(Sys.getenv("CONDA_PREFIX")), "/")
    for (pkg in c("IRkernel", "IRdisplay", "repr", "pbdZMQ", "jsonlite")) {
        location <- normalizePath(find.package(pkg))
        if (!startsWith(location, root)) stop(pkg, " is outside Pixi: ", location)
        cat(pkg, as.character(packageVersion(pkg)), "\n")
    }
    status <- IRkernel::installspec(
        user = FALSE,
        prefix = shQuote(commandArgs(trailingOnly = TRUE)[[1]]),
        name = "ir",
        displayname = "R (jcli development/test)"
    )
    if (status != 0L) stop("IRkernel registration failed: ", status)
    '''
    subprocess.run(
        ["Rscript", "--vanilla", "-e", r_code, str(prefix)],
        check=True,
        timeout=60,
    )
    conda_prefix = Path(os.environ["CONDA_PREFIX"]).resolve()
    kernels = prefix / "share" / "jupyter" / "kernels"
    for name in ("python3", "ir"):
        spec = json.loads((kernels / name / "kernel.json").read_text())
        executable = Path(spec["argv"][0])
        if name == "python3":
            if executable.parent != prefix / "bin":
                raise RuntimeError(f"Python kernelspec points outside {prefix}: {spec}")
        elif not executable.resolve().is_relative_to(conda_prefix):
            raise RuntimeError(f"R kernelspec points outside Pixi: {spec}")
        print(f"{name}: {executable}")
    print(f"Ready: {prefix.name}; Python {sys.version.split()[0]}; prefix={prefix}")


if __name__ == "__main__":
    main()
