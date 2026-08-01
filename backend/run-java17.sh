#!/bin/sh
set -eu

if [ -n "${SERINDER_JAVA_HOME:-}" ]; then
  JAVA_HOME=$SERINDER_JAVA_HOME
else
  # Sejong Portal currently requires a legacy TLS_RSA cipher that newer
  # Java 17 security updates disable. Use the locally verified JDK release.
  JAVA_HOME=$(/usr/libexec/java_home -v 17.0.17)
fi
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"

exec ./mvnw spring-boot:run "$@"
