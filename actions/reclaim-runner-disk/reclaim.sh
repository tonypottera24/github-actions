#!/usr/bin/env bash
set -euo pipefail
reclaim_directory() {
  local tool=$1 directory=$2 allocated_bytes=0
  if [[ -e "$directory" || -L "$directory" ]]; then
    if [[ ! -d "$directory" || -L "$directory" ]]; then
      printf 'Expected a directory at %s\n' "$directory" >&2
      return 1
    fi
    allocated_bytes=$(sudo -n du -sx -B1 -- "$directory" | cut -f1)
    sudo -n rm -rf --one-file-system -- "$directory"
  fi
  printf '%s_allocated_bytes=%s\n' "$tool" "$allocated_bytes"
}

# Limit cleanup to the installed toolchain directories on disposable runners.
before_bytes=$(df -B1 --output=avail / | tail -n 1)
reclaim_directory dotnet /usr/share/dotnet
reclaim_directory android /usr/local/lib/android/sdk
reclaim_directory haskell /usr/local/.ghcup
after_bytes=$(df -B1 --output=avail / | tail -n 1)
printf 'runner_disk_before_bytes=%s\n' "$before_bytes"
printf 'runner_disk_after_bytes=%s\n' "$after_bytes"
printf 'runner_disk_available_delta_bytes=%s\n' "$((after_bytes - before_bytes))"
