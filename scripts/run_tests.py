"""Prepare an isolated font cache before starting timed kernel tests."""

from __future__ import annotations

import os
import subprocess
import sys

from bootstrap_environment import ROOT, check_environment


def main() -> int:
    prefix = check_environment()
    cache = ROOT / ".pixi" / "matplotlib" / prefix.name
    env = {**os.environ, "MPLCONFIGDIR": str(cache)}
    # Set the same absolute directory explicitly for both processes. The kernel
    # inherits it from pytest's Jupyter Server even when fixtures isolate HOME.
    subprocess.run(
        [sys.executable, "-c", "import matplotlib.font_manager"],
        env=env,
        check=True,
        timeout=180,
    )
    if not any(cache.glob("fontlist-*.json")):
        raise RuntimeError(f"Matplotlib did not initialize its font cache: {cache}")
    print(f"Matplotlib cache ready: {cache}", flush=True)
    return subprocess.call(
        [
            sys.executable, "-m", "pytest", "-n", "4",
            "--dist", "loadscope", "-ra", *sys.argv[1:],
        ],
        env=env,
    )


if __name__ == "__main__":
    raise SystemExit(main())
