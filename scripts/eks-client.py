#!/usr/bin/env python3
"""Run an EKS access preflight, then replace this process with the real client."""

import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys


def without_shim(path, shim_directory):
    """Preserve PATH order, excluding every spelling of our shim directory."""
    shim_directory = Path(shim_directory).resolve()
    return os.pathsep.join(
        entry for entry in path.split(os.pathsep)
        if Path(entry or os.curdir).resolve() != shim_directory
    )


def preflight(command, environment):
    """Forward interruptions while allowing the access helper to clean up."""
    child = None
    interrupted = None

    def forward(signum, frame):
        nonlocal interrupted
        interrupted = signum
        if child is not None and child.poll() is None:
            try:
                child.send_signal(signum)
            except ProcessLookupError:
                pass

    previous = {signum: signal.signal(signum, forward)
                for signum in (signal.SIGINT, signal.SIGTERM)}
    try:
        child = subprocess.Popen(command, env=environment)
        if interrupted is not None:
            forward(interrupted, None)
        status = child.wait()
        if interrupted is not None:
            return 128 + interrupted
        return status if status >= 0 else 128 - status
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if not argv or argv[0] not in {"kubectl", "helm"}:
        print("EKS client launcher requires kubectl or helm.", file=sys.stderr)
        return 2
    client, *arguments = argv
    scripts = Path(__file__).resolve().parent
    original_environment = os.environ.copy()
    environment = original_environment.copy()
    environment["PATH"] = without_shim(environment.get("PATH", os.defpath), scripts / "bin")
    executable = shutil.which(client, path=environment["PATH"])
    if executable is None:
        print(f"EKS access: {client} is not installed outside the project shims.", file=sys.stderr)
        return 127
    try:
        status = preflight(
            [sys.executable, str(scripts / "eks-access.py"), "preflight",
             "--client", client, "--", *arguments],
            environment,
        )
        if status:
            return status
        os.execvpe(os.path.abspath(executable), [client, *arguments], original_environment)
    except OSError as error:
        print(f"EKS access: unable to launch {client}: {error.strerror or 'operating system error'}.", file=sys.stderr)
        return 126


if __name__ == "__main__":
    sys.exit(main())
