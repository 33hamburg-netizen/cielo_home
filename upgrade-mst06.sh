#!/usr/bin/env bash
# Run with bash from this checkout in Studio Code Server.
set -eu
src="$(cd "$(dirname "$0")" && pwd)/custom_components/cielo_home"
cd /config
dir=custom_components/cielo_home
[[ -d "$dir" && ! -L "$dir" && ! -L "$dir/wired.py" && ! -e "$dir/mst06_control.py" ]] ||
    { echo "Expected the read-only preview. No files changed."; exit 1; }
verify() {
    echo "$1  $2" | sha256sum -c -
}
verify de96d88306efde2fbf3d391058044cd837f3910f0f14bb2488d2e82e66ba5bf6 "$dir/wired.py"
backup=$(mktemp -d /config/cielo-controls-backup.XXXXXX)
cp -a "$dir" "$backup/original"
echo "Backup: $backup/original"
cp "$src/wired.py" "$src/mst06_control.py" "$backup/"
verify 1c7fd6cf16cafef0020ae7b4675b95bcc3f272c88a990ed3a341176ac28f4879 "$backup/wired.py"
verify 023272aa015c05214d949826c8de595f5f2eab174af1e25ee1420ec735d5827f "$backup/mst06_control.py"
mv "$backup/mst06_control.py" "$dir/"
mv "$backup/wired.py" "$dir/"
echo "Files installed. Checking Home Assistant configuration. Core has not restarted."
ha core check
