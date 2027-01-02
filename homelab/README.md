# Homelab reconcile (VPN + MCP tool tree)

The Muse VM is replaced every few hours; processes die but `$HOME`
persists. This directory holds the generic machinery that restores,
after each replacement:

1. the homelab tunnel (userspace WireGuard carried over WSS, see the
   `wg-wss-client` repo), exposed as a local SOCKS5 proxy, and
2. an mcpfs-style tool tree for each configured MCP server:
   `~/mcpfs/<server>/tools/<tool>` executable scripts (with cached
   `<tool>.help.json` schemas), composable in shell pipelines.

Nothing site-specific is committed. Hostnames, addresses, ports,
endpoint URLs and secret file locations live only in the local
config `~/.config/muse-homelab/config.json` (see
`config.example.json` for the schema; secret *values* stay in their
own 0600 files and are never printed or logged).

## Why a materialised tree instead of a FUSE mount

Real mcpfs (`mcpfs-fusefs`) needs `/dev/fuse` and `fusermount3`.
The Muse VM provides neither, and `mknod` is not permitted
(verified 2027-01-02), so a FUSE mount cannot be created here.
`muse_homelab.py` therefore materialises the same tree layout as
plain files: each tool script calls the MCP server over HTTP
(stateless `tools/call`, through the tunnel SOCKS proxy when
configured) and prints the JSON result.

The backend is pluggable: with `"backend": "auto"` (default) the
script uses a real mcpfs FUSE mount via `fuse_command` when
`/dev/fuse` and `fusermount3` are available, and falls back to the
materialised tree otherwise. `"backend": "tree"` or `"fuse"` forces
one side.

## Usage

```sh
./homelab/install.sh        # symlink ~/.local/bin/muse-homelab
cp homelab/config.example.json ~/.config/muse-homelab/config.json
# fill in local values, then:
muse-homelab reconcile      # vpn-up + mcp-sync + verify (idempotent)
muse-homelab status
~/mcpfs/primary/tools/<tool> --help
~/mcpfs/primary/tools/<tool> --query '["example"]' --count 5 | jq .
```

Tool arguments are `--key value` pairs (values are JSON-decoded when
possible) or a single `--json '{...}'`.

## VM-replacement hook

Hook `homelab-vm-watch` polls `/proc/sys/kernel/random/boot_id`
every 5 minutes. On change it wakes an agent whose instruction is
to run `muse-homelab reconcile` and verify the result; replacement
and successful recovery are recorded silently, and the user is
notified only on failure or when approval is needed. Desired state
(`transport.desired`, `notify.on_vm_change`) lives outside this
repo with the goal bookkeeping.

## Verification

```sh
python3 -m py_compile homelab/muse_homelab.py
python3 homelab/test_muse_homelab.py
muse-homelab reconcile && muse-homelab status
```
