"""Exercise real Python/R kernels without j-cli's IPython display-mode setup."""

from __future__ import annotations

from contextlib import contextmanager
import http.client
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
import sys
import tempfile
import time

from bootstrap_environment import check_environment
from jupyter_jcli.kernel import execute_with_timeout, kernel_connection
from jupyter_jcli.server import ServerClient


@contextmanager
def temporary_server():
    with tempfile.TemporaryDirectory(prefix="jcli-smoke-") as directory:
        base = Path(directory)
        for name in ("root", "data", "runtime", "config"):
            (base / name).mkdir()
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            port = listener.getsockname()[1]
        token = secrets.token_urlsafe(24)
        env = {
            **os.environ,
            "JUPYTER_DATA_DIR": str(base / "data"),
            "JUPYTER_RUNTIME_DIR": str(base / "runtime"),
            "JUPYTER_CONFIG_DIR": str(base / "config"),
            "JUPYTER_PATH": os.environ.get("JUPYTER_PATH", str(Path(sys.prefix) / "share" / "jupyter")),
            "IPYTHONDIR": str(base / "ipython"),
            "R_ENVIRON_USER": os.devnull,
            "R_PROFILE_USER": os.devnull,
            "R_LIBS_USER": str(base / "unused-r-library"),
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
        }
        with (base / "server.log").open("w+") as log:
            proc = subprocess.Popen(
                [
                    sys.executable, "-m", "jupyter_server",
                    f"--port={port}", "--ServerApp.port_retries=0",
                    f"--IdentityProvider.token={token}",
                    f"--ServerApp.root_dir={base / 'root'}",
                    "--ip=127.0.0.1", "--no-browser",
                ],
                env=env,
                stdout=log,
                stderr=subprocess.STDOUT,
            )
            try:
                deadline = time.monotonic() + 45
                while time.monotonic() < deadline:
                    if proc.poll() is not None:
                        raise RuntimeError("Temporary Jupyter Server exited early")
                    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=1)
                    try:
                        conn.request(
                            "GET", "/api/status",
                            headers={"Authorization": f"token {token}"},
                        )
                        if conn.getresponse().status == 200:
                            break
                    except (OSError, http.client.HTTPException):
                        pass
                    finally:
                        conn.close()
                    time.sleep(0.2)
                else:
                    raise TimeoutError("Temporary Jupyter Server did not become ready")
                yield f"http://127.0.0.1:{port}", token
            except BaseException:
                log.flush()
                log.seek(0)
                print(log.read().replace(token, "<redacted>"), file=sys.stderr)
                raise
            finally:
                proc.terminate()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(timeout=5)


def run_code(kernel, code: str, expected: str) -> None:
    result = execute_with_timeout(kernel, code, timeout=15)
    if result.get("status") != "ok":
        raise RuntimeError(f"Kernel execution failed: {result}")
    outputs = json.dumps(result.get("outputs", []), ensure_ascii=False)
    if expected not in outputs:
        raise AssertionError(f"Missing {expected!r} in kernel output: {outputs}")


def main() -> None:
    prefix = check_environment()
    # Fail explicitly rather than silently falling back to a global kernelspec.
    for name in ("python3", "ir"):
        path = prefix / "share" / "jupyter" / "kernels" / name / "kernel.json"
        if not path.is_file():
            raise RuntimeError(f"Missing {path}; run bootstrap first")
    with temporary_server() as (url, token):
        server = ServerClient(url, token)
        available = {spec["name"] for spec in server.list_kernelspecs()}
        if not {"python3", "ir"} <= available:
            raise RuntimeError(f"Required kernels are missing: {available}")
        cases = {
            "python3": [
                ("print('scalar:', 1 + 1)", "scalar: 2"),
                ("smoke_value = 40\nprint('assigned')", "assigned"),
                ("print('state:', smoke_value + 2)", "state: 42"),
            ],
            "ir": [
                ('cat("scalar:", 1 + 1, "\\n")', "scalar: 2"),
                ('smoke_value <- 40; cat("assigned\\n")', "assigned"),
                ('cat("state:", smoke_value + 2, "\\n")', "state: 42"),
                ('df <- data.frame(x=1:3, y=c("a", "b", "c")); df', "data.frame"),
            ],
        }
        for name, snippets in cases.items():
            session = server.create_session(name, f"smoke-{name}.ipynb")
            try:
                with kernel_connection(url, token, session["kernel_id"]) as kernel:
                    for code, expected in snippets:
                        run_code(kernel, code, expected)
                print(f"PASS {name}: execution and state persistence")
            finally:
                server.delete_session(session["session_id"])
        if server.list_sessions():
            raise AssertionError("Smoke sessions were not cleaned up")
    print(f"PASS {prefix.name}: temporary server and sessions cleaned up")


if __name__ == "__main__":
    main()
