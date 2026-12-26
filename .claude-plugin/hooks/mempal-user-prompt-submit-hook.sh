#!/bin/bash
# MemPalace Graphify UserPromptSubmit hook.
# The shared Python dispatcher handles both Claude Code and Codex.
run_mempalace_hook() {
  if command -v mempalace >/dev/null 2>&1; then
    mempalace hook run --hook user-prompt-submit --harness claude-code
    return $?
  fi

  if command -v python3 >/dev/null 2>&1 && python3 -c "import mempalace" >/dev/null 2>&1; then
    python3 -m mempalace hook run --hook user-prompt-submit --harness claude-code
    return $?
  fi

  if command -v python >/dev/null 2>&1 && python -c "import mempalace" >/dev/null 2>&1; then
    python -m mempalace hook run --hook user-prompt-submit --harness claude-code
    return $?
  fi

  # Fail open: a missing local installation must never block a prompt.
  printf '{}\n'
  return 0
}

run_mempalace_hook
