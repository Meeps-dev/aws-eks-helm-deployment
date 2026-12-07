# Archived EC2 commands

These scripts preserve the earlier systemd/EC2 workflow. They are disabled unless
`MEEPS_ALLOW_LEGACY_EC2=1` is explicitly set. That flag does not make the old
workflow usable: its `deploy/users-posts-api.service` artifact and original
release-bundle layout are unavailable in this project. The archived ZIP packager
also expects the old Git tree layout. Do not use these scripts with the current
EKS source tree or its deploy/rollback wrappers.

The normal scripts one directory above use the tracked EKS target and the
`users-posts-app` container repository. `health-check.sh` remains shared in that
directory.
