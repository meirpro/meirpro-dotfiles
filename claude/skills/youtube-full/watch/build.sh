#!/usr/bin/env bash
# Builds yt-watch into ~/.local/bin. The hardened runtime stops other programs from loading code into
# it or attaching a debugger, which would be ways round the Keychain's rule that only it reads the key.
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
out="${1:-$HOME/.local/bin/yt-watch}"
xcrun swiftc -O "$here/main.swift" -o "$out"
codesign --force --sign - --identifier pro.meir.yt-watch --options runtime "$out"
chmod 755 "$out"
echo "built $out"
