#!/usr/bin/env bash
# (Re)creates and starts the Pennyroyal container (Qwen3.8-27B FP8 + DFlash2) on port 8001, in the background.
# After this, use Docker Desktop's Start/Stop buttons (or `docker start|stop pennyroyal`) to switch between
# Pennyroyal and LM Studio. Run this script again only after changing settings: it replaces the container.
# Logs: `docker logs -f pennyroyal`. Ready when http://localhost:8001/v1/models answers (~2 min).
# Changes from the shipped profile (see start-27b-dflash2.wsl.patch), all needed or chosen for WSL2:
#   - HiCache (host-RAM KV tier) and the NIXL disk tier off: WSL2 caps CUDA pinned host memory at ~0.5-1 GB.
#   - expandable_segments off (CUDA "unknown error" on WSL2), mem-fraction-static 0.92 -> 0.88.
#   - max-mamba-cache-size 24 -> 64 (more cached conversation states for several agents).
#   - run.sh: `run --detach` instead of `run --rm`, so the stopped container stays in Docker Desktop.
cd "$(dirname "$0")"
docker rm -f pennyroyal >/dev/null 2>&1 || true
./run.sh --startup config/start-27b-dflash2.sh --no-nixl \
  --models "$HOME/pennyroyal/models" --cache "$HOME/pennyroyal/cache" --user "$(id -u):$(id -g)" "$@"
