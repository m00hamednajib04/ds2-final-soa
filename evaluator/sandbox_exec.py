"""Sandbox launcher: apply resource limits to *this* process, then exec the target.

Run as ``python -I sandbox_exec.py <limits-json> -- <argv...>``. Using a separate launcher
(instead of ``preexec_fn``) is safe with the multi-threaded gRPC server. Linux only.
"""

import json
import os
import resource
import sys


def main() -> None:
    sep = sys.argv.index("--")
    limits = json.loads(sys.argv[1])
    argv = sys.argv[sep + 1 :]
    cpu = int(limits["cpu_seconds"])
    resource.setrlimit(resource.RLIMIT_CPU, (cpu, cpu + 1))
    resource.setrlimit(resource.RLIMIT_AS, (limits["memory_bytes"], limits["memory_bytes"]))
    resource.setrlimit(resource.RLIMIT_FSIZE, (limits["file_bytes"], limits["file_bytes"]))
    resource.setrlimit(resource.RLIMIT_NOFILE, (limits["open_files"], limits["open_files"]))
    resource.setrlimit(resource.RLIMIT_NPROC, (limits["processes"], limits["processes"]))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    os.umask(0o077)
    os.execv(argv[0], argv)  # noqa: S606 - fixed argv built by evaluator.sandbox, never a shell


if __name__ == "__main__":
    main()
