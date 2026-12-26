#!/bin/sh
# crontab: */5 * * * * OPENAI_API_KEY=... /path/to/cron.sh
# Log only failures, with a timestamp.
set -u
OUT=$(llm-gateway-doctor --base-url "${LLM_GATEWAY_BASE_URL:?set LLM_GATEWAY_BASE_URL}" \
        --model auto --retries 2 --json 2>&1) || {
  echo "$(date -Is) GATEWAY UNHEALTHY"
  echo "$OUT"
} >> "${HOME}/llm-gateway-doctor.log"
