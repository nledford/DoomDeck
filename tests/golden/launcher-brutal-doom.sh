#!/usr/bin/env bash
set -euo pipefail
DOOMDECK_WINDOWS_PROTON_PRESET='Brutal Doom'
if [[ ! -f '/DOOMDECK_ROOT/iwads/DOOM2.WAD' ]]; then
  echo 'Missing IWAD: ''/DOOMDECK_ROOT/iwads/DOOM2.WAD' >&2
  exit 1
fi
if [[ ! -f '/DOOMDECK_ROOT/mods/brutal-doom/brutal-doom.pk3' ]]; then
  echo 'Missing required mod file: ''/DOOMDECK_ROOT/mods/brutal-doom/brutal-doom.pk3' >&2
  echo 'Rerun install to check ModDB, or use --brutal-doom-file/--brutal-doom-url.' >&2
  exit 2
fi
echo "Open the Steam shortcut 'Doom Runner' and select preset '$DOOMDECK_WINDOWS_PROTON_PRESET'." >&2
exit 2
