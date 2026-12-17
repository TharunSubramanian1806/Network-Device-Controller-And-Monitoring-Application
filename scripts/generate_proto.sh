#!/usr/bin/env sh
set -eu

PYTHON_BIN="${PYTHON_BIN:-python3}"
"$PYTHON_BIN" -m grpc_tools.protoc -I. --python_out=. --grpc_python_out=. proto/wlc.proto
