#!/bin/sh
# Opt-in updater. Applies only a vX.Y.Z tag from the official repository,
# and only when the app has asked for it. A dirty work tree stops the run.
set -eu

valid_version() {
  printf '%s' "$1" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+$'
}

allowed_remote() {
  case "$1" in
    https://github.com/mkasjanowicz/luxmed-autobook|\
    https://github.com/mkasjanowicz/luxmed-autobook.git|\
    git@github.com:mkasjanowicz/luxmed-autobook.git|\
    ssh://git@github.com/mkasjanowicz/luxmed-autobook.git)
      return 0 ;;
    *)
      return 1 ;;
  esac
}

json_field() {
  tr -d ' \n\r' < "$1" | sed -n "s/.*\"$2\":\"\\([^\"]*\\)\".*/\\1/p" | head -n 1
}

repo() {
  git -C "$SRC" -c safe.directory="$SRC" "$@"
}

apply_update() {
  request="$DATA/update-request.json"
  [ -f "$request" ] || return 0
  version=$(json_field "$request" version)
  tag=$(json_field "$request" tag)
  valid_version "$version" || return 0
  [ "$tag" = "v$version" ] || return 0
  origin=$(repo remote get-url origin)
  allowed_remote "$origin" || { echo "updater: unexpected git remote" >&2; return 0; }
  if [ -n "$(repo status --porcelain)" ]; then
    echo "updater: local changes, not updating" >&2
    return 0
  fi
  GIT_TERMINAL_PROMPT=0 repo fetch --tags origin "refs/tags/$tag:refs/tags/$tag"
  repo rev-parse --verify --quiet "$tag^{commit}" >/dev/null
  target=$(repo rev-parse "$tag^{commit}")
  head_now=$(repo rev-parse HEAD)
  applied="$DATA/update-applied"
  if [ "$head_now" = "$target" ] && [ "$(cat "$applied" 2>/dev/null || true)" = "$tag" ]; then
    return 0
  fi
  if [ "$head_now" != "$target" ]; then
    repo checkout --detach "$tag"
  fi
  docker compose -p "$PROJECT" --project-directory "$HOST_DIR" --profile auto-update up -d --build
  printf '%s\n' "$tag" > "$applied"
}

main() {
  DATA="${APP_DATA_DIR:-/data}"
  SRC="${UPDATE_SRC:-/src}"
  cid=$(hostname)
  PROJECT=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project"}}' "$cid")
  HOST_DIR=$(docker inspect -f '{{index .Config.Labels "com.docker.compose.project.working_dir"}}' "$cid")
  if [ -z "$PROJECT" ] || [ -z "$HOST_DIR" ]; then
    echo "updater: this container is not part of a compose project" >&2
    exit 1
  fi
  while true; do
    if docker info >/dev/null 2>&1; then
      date -u +%Y-%m-%dT%H:%M:%SZ > "$DATA/updater-heartbeat"
    fi
    apply_update || echo "updater: update attempt failed" >&2
    sleep 30
  done
}

if [ -z "${SELF_UPDATE_TEST:-}" ]; then
  main
fi
