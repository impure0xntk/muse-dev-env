# muse-dev-env

General development environment setup for the Muse VM: Git identity,
SSH-over-egress-proxy configuration for GitHub deploy keys, and related
tooling. The NixOS/home-manager build environment lives in
[muse-nix-env](https://github.com/impure0xntk/muse-nix-env); this repo
covers the rest of the VM setup so it can be reproduced after VM
replacement.

## What it sets up

- Git identity: `Muse <muse@muse.ai>` (user/author/committer), plus
  `init.defaultBranch=main`, `pull.rebase`, `fetch.prune`, `push.default=simple`
- `core.sshCommand` pointing at the SSH config below
- Per-repository GitHub deploy keys (`~/.ssh/deploy/<repo>`, generated
  locally, never committed) reached via `ssh.github.com:443` through the
  egress proxy (`ProxyCommand nc -X connect -x 198.19.0.1:3128`)
- Homelab reconcile (`homelab/`): generic, config-driven restoration of
  the WSS/WireGuard tunnel and the MCP tool tree after VM replacement.
  Site-specific values live only in `~/.config/muse-homelab/config.json`.

## Prerequisites (user actions)

1. Muse Settings > Permissions > Direct network protocols:
   enable **Outbound SSH**.
2. Register each generated public key as a write-enabled deploy key on
   its repository.

## Usage

```sh
make setup    # or: ./scripts/setup.sh <repo ...>
make verify   # git ls-remote each repository
make keys     # print public keys to register
```

The script is idempotent. It generates missing deploy keys, writes
`~/.ssh/config`, sets the global Git config, and prints the public keys
to register. Verify with:

```sh
git ls-remote git@github-<repo>:impure0xntk/<repo>.git HEAD
```

## Push policy

- Always ask the user before pushing. Never push automatically.
- Never push to `main`. Push only to a new branch for a PR, or to an
  existing PR branch.
