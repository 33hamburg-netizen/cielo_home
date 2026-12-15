#!/usr/bin/env bash
# Bind one locally verified historical test record, without changing Cielo.
set -eu
src="$(cd "$(dirname "$0")" && pwd)/custom_components/cielo_home"
cd /config
dir=custom_components/cielo_home
file=mst06_control.py
[[ -d "$dir" && ! -L "$dir" && -f "$dir/$file" && ! -L "$dir/$file" ]] || exit 1
[[ ${1:-} =~ ^[a-f0-9]{64}$ ]] || { echo "Expected a device/test record digest."; exit 1; }
verify() { echo "$1  $2" | sha256sum -c -; }
verify 1c7fd6cf16cafef0020ae7b4675b95bcc3f272c88a990ed3a341176ac28f4879 "$dir/wired.py"
verify cd83e0c77cf6bf003e88d7b5fe25f016ff490455a7c8cfd6da27d282c594eaa2 "$dir/$file"
verify 023272aa015c05214d949826c8de595f5f2eab174af1e25ee1420ec735d5827f "$src/$file"
echo "Only proceed after confirming that this record is historical and no test or servicing is active."
read -r -p "Type CONFIRM to acknowledge this specific test record: " reply
[[ "$reply" == CONFIRM ]] || { echo "No files changed."; exit 1; }
backup=$(mktemp -d /config/cielo-controls-backup.XXXXXX)
cp -a "$dir" "$backup/original"
echo "Backup: $backup/original"
sed "s/^CONFIRMED_HISTORY = \"\"$/CONFIRMED_HISTORY = \"$1\"/" "$src/$file" > "$backup/$file"
grep -q "^CONFIRMED_HISTORY = \"$1\"$" "$backup/$file"
mv "$backup/$file" "$dir/$file"
if ! ha core check; then
    cp -p "$backup/original/$file" "$dir/$file"
    echo "Check failed. Original control file restored."
    exit 1
fi
echo "Configuration check passed. Core has not restarted."
