#!/bin/sh
set -eu

PROJECT_DIR=$(CDPATH= cd -- "$(dirname "$0")/../../.." && pwd)
SCRIPT="$PROJECT_DIR/run-java17.sh"
TEMP_DIR=$(mktemp -d)
trap 'rm -rf "$TEMP_DIR"' EXIT

assert_contains() {
  haystack=$1
  needle=$2
  if ! printf '%s\n' "$haystack" | grep -F "$needle" >/dev/null; then
    printf 'Expected output to contain: %s\nActual output:\n%s\n' "$needle" "$haystack" >&2
    exit 1
  fi
}

cp "$SCRIPT" "$TEMP_DIR/run-java17.sh"
printf '%s\n' \
  '#!/bin/sh' \
  'printf "JAVA_HOME=%s\\n" "$JAVA_HOME"' \
  'printf "ARGS=%s\\n" "$*"' \
  > "$TEMP_DIR/mvnw"
chmod +x "$TEMP_DIR/run-java17.sh" "$TEMP_DIR/mvnw"

EXPECTED_COMPATIBLE_JAVA_HOME=$(/usr/libexec/java_home -v 17.0.17)
DEFAULT_OUTPUT=$(cd "$TEMP_DIR" && ./run-java17.sh)
assert_contains "$DEFAULT_OUTPUT" "JAVA_HOME=$EXPECTED_COMPATIBLE_JAVA_HOME"
assert_contains "$DEFAULT_OUTPUT" 'ARGS=spring-boot:run'

CUSTOM_JAVA_HOME="$TEMP_DIR/custom-jdk"
mkdir -p "$CUSTOM_JAVA_HOME/bin"
CUSTOM_OUTPUT=$(cd "$TEMP_DIR" && SERINDER_JAVA_HOME="$CUSTOM_JAVA_HOME" ./run-java17.sh verify)
assert_contains "$CUSTOM_OUTPUT" "JAVA_HOME=$CUSTOM_JAVA_HOME"
assert_contains "$CUSTOM_OUTPUT" 'ARGS=spring-boot:run verify'
