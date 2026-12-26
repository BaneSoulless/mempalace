#!/usr/bin/env bash
# Graphify recall hook for Codex.
# Pass the original hook payload directly to MemPalace; never persist prompts.
if command -v mempalace >/dev/null 2>&1; then
  exec mempalace hook run --hook user-prompt-submit --harness codex
fi

if command -v python3 >/dev/null 2>&1 && python3 -c "import mempalace" >/dev/null 2>&1; then
  exec python3 -m mempalace hook run --hook user-prompt-submit --harness codex
fi

# Fail open if MemPalace is not installed.
printf '{}\n'
exit 0
