#!/bin/bash
# Point cyndilib's macOS modules at the NDI runtime installed on the Mac, and leave out the copy
# its wheel carries (MagicLumenSynth#619). Run on macOS:
#
#   tools/link_ndi_runtime_mac.sh "dist/Magic LumenSynth.app"     (build_lumensynth_mac.sh)
#   tools/link_ndi_runtime_mac.sh <a copy of cyndilib's package>   (host-release.yml's check)
#
# NDI's SDK licence can't be combined with the GPL in one distributed build (lumensynth/ndi_runtime.py),
# so the runtime is the one the NDI 6 Runtime or NDI Tools installs: /usr/local/lib/libndi.dylib,
# as NDI's SDK docs say (ndi_runtime.MAC_LIBRARY). cyndilib's modules link their own copy by a path
# of their own (@loader_path/.dylibs/libndi.dylib, ../.dylibs in wrapper/, or as PyInstaller rewrote
# it): each reference to a libndi is changed to that path, and each changed module is signed again
# (ad hoc), as Apple Silicon won't load a changed binary whose signature no longer matches. Then
# every file named libndi* (the copy and its licence text) is deleted. Where no runtime is installed,
# importing cyndilib then fails, and NDI In and NDI Out say where to get one.
set -euo pipefail
ROOT="$1"
NDI_LIB="/usr/local/lib/libndi.dylib"
changed=0
while IFS= read -r -d '' so; do
  refs="$(otool -L "$so" | awk 'NR > 1 {print $1}' | { grep libndi || true; })"
  [ -n "$refs" ] || continue
  while read -r ref; do
    [ "$ref" = "$NDI_LIB" ] || install_name_tool -change "$ref" "$NDI_LIB" "$so"
  done <<< "$refs"
  codesign --force --sign - "$so"
  changed=$((changed + 1))
done < <(find "$ROOT" -type f -name '*.so' -path '*cyndilib*' -print0)
[ "$changed" -gt 0 ] || { echo "no cyndilib module links a libndi under $ROOT" >&2; exit 1; }
find "$ROOT" -name 'libndi*' -exec rm -rf {} +
echo "$changed cyndilib modules link $NDI_LIB; their own copy is left out"
