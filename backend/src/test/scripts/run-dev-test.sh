#!/bin/sh
set -eu

PROJECT_DIR=$(CDPATH= cd -- "$(dirname "$0")/../../.." && pwd)
SCRIPT="$PROJECT_DIR/run-dev.sh"
TEMP_DIR=$(mktemp -d)
trap 'rm -rf "$TEMP_DIR"' EXIT

cp "$SCRIPT" "$TEMP_DIR/run-dev.sh"
printf '%s\n' \
  '#!/bin/sh' \
  'printf "SPRING_PROFILES_ACTIVE=%s\n" "$SPRING_PROFILES_ACTIVE"' \
  'printf "SERINDER_DEV_AUTO_LOGIN=%s\n" "$SERINDER_DEV_AUTO_LOGIN"' \
  'printf "ARGS=%s\n" "$*"' \
  > "$TEMP_DIR/run-java17.sh"
chmod +x "$TEMP_DIR/run-dev.sh" "$TEMP_DIR/run-java17.sh"

OUTPUT=$(cd "$TEMP_DIR" && ./run-dev.sh verify)
printf '%s\n' "$OUTPUT" | grep -F 'SPRING_PROFILES_ACTIVE=dev' >/dev/null
printf '%s\n' "$OUTPUT" | grep -F 'SERINDER_DEV_AUTO_LOGIN=true' >/dev/null
printf '%s\n' "$OUTPUT" | grep -F 'ARGS=verify' >/dev/null
