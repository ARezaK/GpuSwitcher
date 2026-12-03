#!/usr/bin/env bash
# Starts Pennyroyal (Qwen3.8-27B FP8 + DFlash2) on port 8001. Ctrl-C or `docker stop pennyroyal` to stop.
# Changes from the shipped profile (see start-27b-dflash2.wsl.patch), all needed or chosen for WSL2:
#   - HiCache (host-RAM KV tier) and the NIXL disk tier off: WSL2 caps CUDA pinned host memory at ~0.5-1 GB.
#   - expandable_segments off (CUDA "unknown error" on WSL2), mem-fraction-static 0.92 -> 0.88.
#   - max-mamba-cache-size 24 -> 64 (more cached conversation states for several agents).
cd "$(dirname "$0")"
exec ./run.sh --startup config/start-27b-dflash2.sh --no-nixl \
  --models "$HOME/pennyroyal/models" --cache "$HOME/pennyroyal/cache" --user "$(id -u):$(id -g)" "$@"
