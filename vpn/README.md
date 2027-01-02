# Homelab VPN auto-recovery on VM replacement

The Muse VM is replaced every few hours; processes die but `$HOME` persists.
The homelab WireGuard connection (userspace wireguard-go + netstack client
carried over WSS, see the `wg-wss-client` repo) is restored automatically:

- Hook `homelab-vm-watch` polls `/proc/sys/kernel/random/boot_id` every
  5 minutes. On change it wakes an agent with the reconcile procedure.
- Desired state lives in
  `~/workspace/goals/ai/hidden_files/homelab/desired-state.yaml`
  (`transport.desired: joined`, `notify.on_vm_change: false`) and the
  procedure in `reconcile.md` next to it.
- Recovery is `~/.local/bin/muse-vpn-up` (idempotent): starts the wstunnel
  client and the netstack client, exposes SOCKS5/HTTP CONNECT on
  `127.0.0.1:1080`, and verifies reachability through the tunnel before
  reporting success.
- VM replacement and successful recovery are recorded silently
  (`state.json`); the user is notified only on recovery failure or when
  approval is needed.
- Secrets live only under `~/.config/muse-vpn/` (0600 in a 0700 directory)
  and are never inspected, copied into this repo, or logged. Binaries live
  under `~/.local/opt/muse-vpn/`.

Verified 2027-01-02: killing both processes and re-running `muse-vpn-up`
restores the tunnel and in-tunnel name resolution; the hook dry-run stays
silent when the boot id is unchanged.
