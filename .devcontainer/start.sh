#!/usr/bin/env bash
set -eu

key=${OPENAI_API_KEY:-}
if [[ -z "${key//[[:space:]]/}" ]]; then
  echo "Try Fern in your browser at https://p01--fern-invoice-desk--gjxql9d9vc4s.code.run/"
  echo "To run Fern here, add OPENAI_API_KEY as a Codespaces secret and restart the codespace."
  exit 0
fi

mkdir -p .demo
export DESK_ROUTER=openai
export DESK_DEMO_STORAGE="${DESK_DEMO_STORAGE:-.demo/agent-rounds}"
nohup python -m phase10.release > .demo/demo-service.log 2>&1 < /dev/null &
