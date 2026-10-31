#!/usr/bin/env bash
# Workaround for microsoft/wslg#1456, scoped to this Linux distribution.
set -euo pipefail
if [[ ${EUID} != 0 ]]; then
  echo 'Run the WSLg repair as root.' >&2
  exit 1
fi
mkdir -p /mnt/shared_memory
if ! mountpoint -q /mnt/shared_memory; then
  mount -t tmpfs -o mode=1777,nosuid,nodev tmpfs /mnt/shared_memory
fi
if ! awk '$1 !~ /^#/ && $2 == "/mnt/shared_memory" {found=1} END {exit !found}' /etc/fstab; then
  printf '\n# WSLg shared-memory display workaround (microsoft/wslg#1456)\ntmpfs /mnt/shared_memory tmpfs mode=1777,nosuid,nodev 0 0\n' >> /etc/fstab
fi
