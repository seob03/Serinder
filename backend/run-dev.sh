#!/bin/sh
set -eu

SCRIPT_DIR=$(CDPATH= cd -- "$(dirname "$0")" && pwd)
export SPRING_PROFILES_ACTIVE=dev
export SERINDER_DEV_AUTO_LOGIN=true

cd "$SCRIPT_DIR"
exec ./run-java17.sh "$@"
