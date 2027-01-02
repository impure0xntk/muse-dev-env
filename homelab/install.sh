#!/usr/bin/env bash
# Install muse-homelab into ~/.local/bin as a symlink to this checkout,
# so the VM-replacement hook has a stable path regardless of where the
# repository lives. Idempotent.
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "$HOME/.local/bin"
ln -sfn "$here/muse_homelab.py" "$HOME/.local/bin/muse-homelab"
chmod +x "$here/muse_homelab.py"
echo "installed: ~/.local/bin/muse-homelab -> $here/muse_homelab.py"
if [ ! -f "$HOME/.config/muse-homelab/config.json" ]; then
  echo "next: copy $here/config.example.json to ~/.config/muse-homelab/config.json and fill in local values"
fi
