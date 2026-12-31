#!/usr/bin/env bash
# Idempotent setup of the Muse VM development environment.
# Usage: setup.sh [repo ...]   (default: the impure0xntk repos)
set -euo pipefail

REPOS=("$@")
if [ ${#REPOS[@]} -eq 0 ]; then
  REPOS=(nixos-base home-manager-base nix-lib nix-pkgs muse-nix-env muse-dev-env)
fi

SSH_DIR="$HOME/.ssh"
DEPLOY_DIR="$SSH_DIR/deploy"
mkdir -p "$DEPLOY_DIR"
chmod 700 "$SSH_DIR" "$DEPLOY_DIR"

# Per-repository deploy keys (generated locally, never committed)
for repo in "${REPOS[@]}"; do
  if [ ! -f "$DEPLOY_DIR/$repo" ]; then
    ssh-keygen -t ed25519 -N '' -C "muse-deploy-$repo" -f "$DEPLOY_DIR/$repo" -q
    echo "generated key for $repo"
  fi
done
chmod 600 "$DEPLOY_DIR"/*

# SSH config: GitHub over ssh.github.com:443 through the egress proxy.
# Direct SSH is reset by the proxy; an explicit CONNECT is required.
# Requires "Outbound SSH" enabled in Muse Settings > Permissions >
# Direct network protocols.
{
  for repo in "${REPOS[@]}"; do
    cat <<EOC
Host github-$repo
  HostName ssh.github.com
  Port 443
  User git
  IdentityFile $DEPLOY_DIR/$repo
  IdentitiesOnly yes
EOC
  done
  cat <<'EOC'
Host github-*
  ProxyCommand nc -X connect -x 198.19.0.1:3128 %h %p
  StrictHostKeyChecking accept-new
EOC
} > "$SSH_DIR/config"
chmod 600 "$SSH_DIR/config"

# Git identity and SSH command (absolute path: ssh expands ~ to the
# passwd home, which differs from $HOME in this VM)
git config --global user.name Muse
git config --global user.email muse@muse.ai
git config --global author.name Muse
git config --global author.email muse@muse.ai
git config --global committer.name Muse
git config --global committer.email muse@muse.ai
git config --global init.defaultBranch main
git config --global pull.rebase true
git config --global fetch.prune true
git config --global push.default simple
git config --global core.sshCommand "ssh -F $SSH_DIR/config"

echo
echo "Public keys to register as write-enabled deploy keys:"
for repo in "${REPOS[@]}"; do
  echo "== $repo"
  cat "$DEPLOY_DIR/$repo.pub"
done
