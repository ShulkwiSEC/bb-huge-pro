#!/usr/bin/env bash
# hermes-glm.sh — delegate a task to a headless Hermes Agent run on z.ai GLM.
#
# Claude Code (orchestrator) dispatches work here through the `hermes-glm`
# subagent (.claude/agents/hermes-glm.md). Hermes runs the task autonomously
# with its own tool loop (shell, files, browser) on GLM models via the `zai`
# provider, then prints its final answer on stdout.
#
# Usage:
#   hermes-glm.sh [options] <task-file>     # task text from a file
#   hermes-glm.sh [options] -               # task text from stdin
#
# Options:
#   -m MODEL    GLM model slug (default: glm-5.3; glm-5.3-flash for cheap/fast)
#   -C DIR      working directory for the run (default: $PWD; Hermes sees DIR
#               as its workspace and its file tools operate there)
#   -r SESSION  resume a previous Hermes session by id/name
#   -o FILE     write the full run transcript to FILE as well as stdout
#   -n          dry run: print the command that would run, then exit
#   --          everything after this passes through to `hermes` verbatim
#               (e.g. -- -t shell,web --reasoning high)
#
# Environment:
#   HERMES_GLM_MODEL   default model when -m is absent
#   HERMES_GLM_YOLO    set to 0 to drop --yolo (tool approvals will fail
#                      headless; only useful for read-only probes)
#
# Credentials come from ~/.hermes/.env (GLM_API_KEY). Never echo them.
# Exit status: hermes' own exit status; 2 on usage errors.

set -euo pipefail

MODEL="${HERMES_GLM_MODEL:-glm-5.3}"
DIR="$PWD"
RESUME=""
OUTFILE=""
DRYRUN=0
YOLO=1
[[ "${HERMES_GLM_YOLO:-1}" == "0" ]] && YOLO=0

while getopts ":m:C:r:o:n" opt; do
  case "$opt" in
    m) MODEL="$OPTARG" ;;
    C) DIR="$OPTARG" ;;
    r) RESUME="$OPTARG" ;;
    o) OUTFILE="$OPTARG" ;;
    n) DRYRUN=1 ;;
    *) echo "usage: $0 [-m model] [-C dir] [-r session] [-o outfile] [-n] <task-file|->" >&2; exit 2 ;;
  esac
done
shift $((OPTIND - 1))

TASK_FILE="${1:-}"
if [[ -z "$TASK_FILE" ]]; then
  echo "usage: $0 [-m model] [-C dir] [-r session] [-o outfile] [-n] <task-file|->" >&2
  exit 2
fi

if [[ "$TASK_FILE" == "-" ]]; then
  TASK="$(cat)"
else
  if [[ ! -f "$TASK_FILE" ]]; then
    echo "hermes-glm.sh: task file not found: $TASK_FILE" >&2
    exit 2
  fi
  TASK="$(cat "$TASK_FILE")"
fi
if [[ -z "$TASK" ]]; then
  echo "hermes-glm.sh: empty task" >&2
  exit 2
fi

mkdir -p "$DIR"

CMD=(hermes -z "$TASK" --provider zai -m "$MODEL" --in "$DIR")
[[ -n "$RESUME" ]] && CMD+=(--resume "$RESUME")
[[ "$YOLO" == "1" ]] && CMD+=(--yolo)

if [[ "$DRYRUN" == "1" ]]; then
  printf '%q ' "${CMD[@]}" >&2
  printf '\n'
  exit 0
fi

if [[ -n "$OUTFILE" ]]; then
  "${CMD[@]}" 2> >(tee -a "$OUTFILE" >&2) | tee -a "$OUTFILE"
else
  "${CMD[@]}"
fi
