#!/bin/sh
set -eu

JAVA_HOME=$(/usr/libexec/java_home -v 17)
export JAVA_HOME
export PATH="$JAVA_HOME/bin:$PATH"

exec ./mvnw spring-boot:run "$@"
