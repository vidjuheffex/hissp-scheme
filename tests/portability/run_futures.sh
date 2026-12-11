#!/usr/bin/env bash
# Exercise the actual bundled library with another R7RS/SRFI 18 implementation.
set -euo pipefail
root="$(cd "$(dirname "$0")/../.." && pwd)"
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
mkdir -p "$tmp/concurrency"
cp "$root/ocotillo/concurrency/concurrency_futures.sld" "$tmp/concurrency/futures.sld"
cmp "$root/ocotillo/concurrency/concurrency_futures.sld" "$tmp/concurrency/futures.sld"
sha256sum "$tmp/concurrency/futures.sld"
# Keep the test expressions unchanged. The outer group and explicit runner
# ensure that implementations of SRFI 64 propagate failures to the shell.
suite="$root/tests/test_futures.scm"
expected="$(grep -Ec '\(test-(assert|equal|eq|eqv|error|approximate) ' "$suite")"
{
  printf '%s\n' '(import (scheme process-context) (scheme write))'
  sed '/^$/q' "$suite"
  printf '%s\n' '(define portability-runner (test-runner-simple))' \
    '(test-runner-current! portability-runner)' \
    '(test-begin "portable futures")'
  sed '1,/^$/d' "$suite"
  printf '%s\n' '(test-end "portable futures")' \
    '(display "PORTABILITY PASS: ")' \
    '(display (test-runner-pass-count portability-runner))' '(newline)' \
    '(display "PORTABILITY FAIL: ")' \
    '(display (test-runner-fail-count portability-runner))' '(newline)'
  printf '(exit (and (= (test-runner-pass-count portability-runner) %s) (= (test-runner-fail-count portability-runner) 0)))\n' "$expected"
} > "$tmp/test.scm"
echo "Expected assertions: $expected"
case "$1" in
  gauche)
    gosh -V
    timeout 120 gosh -r7 -I "$tmp" "$tmp/test.scm"
    ;;
  chibi)
    timeout 120 chibi-scheme -I "$tmp" "$tmp/test.scm"
    ;;
  *) echo "usage: $0 gauche|chibi" >&2; exit 2 ;;
esac
