#!/usr/bin/env python3
"""Install local EKS kubeconfig aliases and an idempotent zsh shell hook.

This installer makes no AWS calls. It never prints kubeconfig or shell contents.
"""

import argparse
import importlib.util
import json
import os
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

BEGIN = "# >>> meeps EKS automatic access >>>"
END = "# <<< meeps EKS automatic access <<<"
LEGACY_CANONICAL_RELATIVE = Path("infrastructure/terraform/environments/dev/kubeconfig-eks-helm")

_target_spec = importlib.util.spec_from_file_location("meeps_eks_target", Path(__file__).with_name("eks_target.py"))
_target_module = importlib.util.module_from_spec(_target_spec)
_target_spec.loader.exec_module(_target_module)
load_target = _target_module.load_target
TargetConfigurationError = _target_module.TargetConfigurationError


class InstallationError(Exception):
    pass


def validate_context(path, expected_context=None):
    if expected_context is None:
        expected_context = load_target()["context"]
    result = subprocess.run(
        ["kubectl", "--kubeconfig", str(path), "config", "current-context"],
        capture_output=True, text=True, timeout=15, check=False,
    )
    if result.returncode or result.stdout.strip() != expected_context:
        raise InstallationError(
            f"The canonical kubeconfig must select {expected_context}; "
            "repair that local config before installing."
        )


def hook_block(hook_path):
    quoted = shlex.quote(str(hook_path))
    return (
        f"{BEGIN}\n"
        f"if [ -r {quoted} ]; then\n"
        f"  . {quoted}\n"
        "fi\n"
        f"{END}\n"
    )


def updated_shell_text(original, block):
    begin_count = original.count(BEGIN)
    end_count = original.count(END)
    if not begin_count and not end_count:
        separator = "\n" if original.endswith("\n") else "\n\n"
        return (original + separator if original else "") + block
    if begin_count != 1 or end_count != 1:
        raise InstallationError("The existing EKS hook markers are incomplete or duplicated.")
    start = original.index(BEGIN)
    end_start = original.index(END)
    finish = end_start + len(END)
    if start >= end_start:
        raise InstallationError("The existing EKS hook markers are out of order.")
    if original[finish:finish + 1] == "\n":
        finish += 1
    return original[:start] + block + original[finish:]


def alias_change(path, canonical, legacy):
    if path.is_symlink():
        if path.resolve() == canonical:
            return None
        if legacy is not None and path.resolve() == legacy:
            return {"path": path, "previous_target": os.readlink(path)}
        raise InstallationError(f"Refusing to replace a conflicting kubeconfig alias: {path}")
    if path.exists():
        raise InstallationError(
            f"Refusing to overwrite an existing kubeconfig: {path}. "
            "It may contain other cluster contexts; merge it explicitly first."
        )
    return {"path": path, "previous_target": None}


def write_alias(path, target, previous_target=None):
    """Create a link, or atomically replace the exact project-owned old link."""
    if previous_target is None:
        path.symlink_to(target)
        return
    if not path.is_symlink() or os.readlink(path) != previous_target:
        raise InstallationError(f"Kubeconfig alias changed during installation: {path}")
    descriptor, temporary = tempfile.mkstemp(prefix=".eks-alias-", dir=path.parent)
    os.close(descriptor)
    temporary = Path(temporary)
    try:
        temporary.unlink()
        temporary.symlink_to(target)
        if not path.is_symlink() or os.readlink(path) != previous_target:
            raise InstallationError(f"Kubeconfig alias changed during installation: {path}")
        os.replace(temporary, path)
    finally:
        if temporary.is_symlink() or temporary.exists():
            temporary.unlink()


def atomic_write(path, content, mode):
    descriptor, temporary = tempfile.mkstemp(prefix=".eks-access-", dir=path.parent)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            os.fchmod(stream.fileno(), mode)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


def install(project_root, home, *, validate_context_fn=None):
    project_root = Path(project_root).resolve()
    home = Path(home).resolve()
    try:
        target = load_target(project_root, require_files=True)
    except TargetConfigurationError as exc:
        raise InstallationError(str(exc)) from exc
    canonical = target["kubeconfig"]
    hook = project_root / "scripts/eks-shell.sh"
    access_script = project_root / "scripts/eks-access.py"
    if not canonical.is_file() or canonical.stat().st_size == 0:
        raise InstallationError(f"Working kubeconfig not found: {canonical}")
    if not canonical.resolve().is_relative_to(project_root):
        raise InstallationError("The canonical kubeconfig must remain inside this project.")
    canonical = canonical.resolve()
    launcher = project_root / "scripts/eks-client.py"
    shims = [project_root / "scripts/bin" / name for name in ("kubectl", "helm")]
    if not all(path.is_file() for path in (hook, access_script, launcher, *shims)):
        raise InstallationError("The shell hook, access helper, and client shims must exist before installation.")
    if not all(os.access(path, os.X_OK) for path in shims):
        raise InstallationError("The client shims must be executable before installation.")
    if validate_context_fn is None:
        validate_context(canonical, target["context"])
    else:
        validate_context_fn(canonical)

    root_alias = project_root / "kubeconfig-eks-helm"
    default_alias = home / ".kube/config"
    legacy = (project_root / LEGACY_CANONICAL_RELATIVE).resolve()
    if not legacy.is_relative_to(project_root):
        legacy = None
    aliases = [change for path in (root_alias, default_alias)
               if (change := alias_change(path, canonical, legacy)) is not None]
    shell_rc = home / ".zshrc"
    if shell_rc.is_symlink():
        raise InstallationError("Refusing to replace a symlinked .zshrc; add the documented hook to its target explicitly.")
    if shell_rc.exists() and not shell_rc.is_file():
        raise InstallationError("The .zshrc path is not a regular file.")
    original = shell_rc.read_text(encoding="utf-8") if shell_rc.exists() else None
    old_rc_mode = stat.S_IMODE(shell_rc.stat().st_mode) if original is not None else None
    replacement = updated_shell_text(original or "", hook_block(hook))
    shell_changed = replacement != (original or "")
    old_config_mode = stat.S_IMODE(canonical.stat().st_mode)
    mode_changed = old_config_mode != 0o600
    if not aliases and not shell_changed and not mode_changed:
        return {"changed": False, "canonical": str(canonical), "backup": None}

    backup_parent = target["terraform_root"] / ".terraform/eks-access/install-backup"
    backup_parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    backup = backup_parent / (datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S.%fZ") + f"-{os.getpid()}")
    backup.mkdir(mode=0o700)
    if original is not None and shell_changed:
        shutil.copy2(shell_rc, backup / "zshrc.before")
        (backup / "zshrc.before").chmod(0o600)
    manifest = {
        "canonical": str(canonical),
        "canonical_previous_mode": oct(old_config_mode),
        "created_aliases": [str(change["path"]) for change in aliases if change["previous_target"] is None],
        "replaced_aliases": [
            {"path": str(change["path"]), "previous_target": change["previous_target"]}
            for change in aliases if change["previous_target"] is not None
        ],
        "shell_rc": str(shell_rc),
        "shell_rc_existed": original is not None,
        "shell_rc_previous_mode": oct(old_rc_mode) if old_rc_mode is not None else None,
    }
    (backup / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    (backup / "manifest.json").chmod(0o600)

    for index, change in enumerate(aliases):
        if change["previous_target"] is not None:
            (backup / f"alias-{index}.before").symlink_to(change["previous_target"])

    changed_aliases = []
    wrote_rc = False
    try:
        canonical.chmod(0o600)
        for change in aliases:
            alias = change["path"]
            alias.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
            # The project alias remains usable if the repository is moved together.
            alias_target = os.path.relpath(canonical, alias.parent) if alias == root_alias else str(canonical)
            write_alias(alias, alias_target, change["previous_target"])
            changed_aliases.append({**change, "target": alias_target})
        if shell_changed:
            atomic_write(shell_rc, replacement, old_rc_mode or 0o600)
            wrote_rc = True
    except (OSError, ValueError, InstallationError):
        for change in reversed(changed_aliases):
            alias = change["path"]
            if alias.is_symlink() and os.readlink(alias) == change["target"]:
                if change["previous_target"] is None:
                    alias.unlink()
                else:
                    write_alias(alias, change["previous_target"], change["target"])
        if wrote_rc and shell_rc.read_text(encoding="utf-8") == replacement:
            if original is None:
                shell_rc.unlink()
            else:
                atomic_write(shell_rc, original, old_rc_mode)
        canonical.chmod(old_config_mode)
        raise
    return {"changed": True, "canonical": str(canonical), "backup": str(backup)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--home", type=Path, default=Path.home())
    args = parser.parse_args()
    try:
        result = install(args.project_root, args.home)
    except (InstallationError, OSError, UnicodeError, subprocess.SubprocessError) as exc:
        print(f"EKS local setup failed: {exc}", file=sys.stderr)
        return 1
    print("EKS local access setup installed." if result["changed"] else "EKS local access setup is already installed.")
    print(f"Working kubeconfig: {result['canonical']}")
    if result["backup"]:
        print(f"Local setup backup: {result['backup']}")
    print("Open a new zsh terminal, or source scripts/eks-shell.sh in this terminal.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
