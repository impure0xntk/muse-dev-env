#!/usr/bin/env python3
"""Generic homelab reconcile for the Muse VM.

Everything site-specific (hostnames, addresses, ports, secret file
locations, MCP endpoints) lives in a local JSON config, by default
``~/.config/muse-homelab/config.json``. This script and the example
config in the repository contain no real values.

Subcommands:
  vpn-up     Idempotently start the WSS + userspace WireGuard tunnel.
  mcp-sync   Materialise an mcpfs-style tool tree for each configured
             MCP server (or mount it with mcpfs-fusefs when FUSE is
             actually available and configured).
  reconcile  vpn-up, then mcp-sync, then verify. This is what the
             VM-replacement hook runs.
  mcp-call   Call one MCP tool (used by the generated tool scripts).
  status     Report tunnel / tree state without changing anything.

Secret values are never printed or logged. The wstunnel path secret
is read from its file only to build the wstunnel argv at exec time
(same as the previous shell launcher). WireGuard keys stay inside
the wg config file, which only the client binary reads.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

DEFAULT_CONFIG = Path.home() / ".config/muse-homelab/config.json"
STATE_DIR = Path.home() / ".local/state/muse-homelab"


def load_config(path: Path) -> dict:
    if not path.exists():
        sys.exit(f"muse-homelab: config not found: {path}")
    cfg = json.loads(path.read_text())
    return cfg


def expand(p: str) -> Path:
    return Path(os.path.expandvars(os.path.expanduser(p)))


# ---------------------------------------------------------------- vpn

def proxy_ok(vpn: dict) -> bool:
    url = vpn.get("healthcheck_url")
    if not url:
        return False
    r = subprocess.run(
        ["curl", "-s", "-o", "/dev/null", "-m", "8",
         "--proxy", f"socks5h://{vpn['socks_listen']}", url],
        capture_output=True,
    )
    return r.returncode == 0


def _spawn(name: str, argv: list[str], env: dict | None = None) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    log = open(STATE_DIR / f"{name}.log", "ab")
    if log.tell() > 5 * 1024 * 1024:
        log.truncate(0)
    proc = subprocess.Popen(
        argv, stdout=log, stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL, start_new_session=True, env=env,
    )
    (STATE_DIR / f"{name}.pid").write_text(str(proc.pid))


def _kill_stale(name: str) -> None:
    pid_file = STATE_DIR / f"{name}.pid"
    if pid_file.exists():
        try:
            os.kill(int(pid_file.read_text()), 15)
        except (ValueError, ProcessLookupError, PermissionError):
            pass


def vpn_up(cfg: dict) -> bool:
    vpn = cfg.get("vpn") or {}
    if not vpn.get("enabled", False):
        print("muse-homelab: vpn disabled in config, skipping")
        return True
    if proxy_ok(vpn):
        print("muse-homelab: vpn already up")
        return True

    for name in ("wstunnel", "wg-client"):
        _kill_stale(name)
    time.sleep(1)

    path_file = expand(vpn["wstunnel_path_file"])
    if not path_file.exists():
        print(f"muse-homelab: wstunnel path file missing: {path_file}",
              file=sys.stderr)
        return False

    proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("https_proxy") or ""
    for prefix in ("http://", "https://"):
        if proxy.startswith(prefix):
            proxy = proxy[len(prefix):]

    wstunnel_argv = [
        str(expand(vpn["wstunnel_bin"])), "client",
        "-L", f"tcp://{vpn['bridge_listen']}:{vpn['bridge_target']}",
        "-P", path_file.read_text().strip(),
    ]
    if proxy:
        wstunnel_argv += ["-p", proxy]
    wstunnel_argv.append(vpn["wss_url"])
    _spawn("wstunnel", wstunnel_argv)

    client_argv = [
        str(expand(vpn["client_bin"])),
        "-config", str(expand(vpn["wg_config"])),
        "-bridge", vpn["bridge_listen"],
        "-socks", vpn["socks_listen"],
    ]
    if vpn.get("allow_ports"):
        client_argv += ["-allow-ports",
                        ",".join(str(p) for p in vpn["allow_ports"])]
    _spawn("wg-client", client_argv)

    for _ in range(30):
        if proxy_ok(vpn):
            print("muse-homelab: vpn up")
            return True
        time.sleep(2)
    print(f"muse-homelab: vpn failed; see {STATE_DIR}/*.log", file=sys.stderr)
    return False


# ---------------------------------------------------------------- mcp

def mcp_request(server: dict, method: str, params: dict,
                timeout: int = 120) -> dict:
    payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    argv = ["curl", "-s", "-m", str(timeout), "-X", "POST", server["url"],
            "-H", "Content-Type: application/json",
            "-H", "Accept: application/json, text/event-stream",
            "-d", json.dumps(payload)]
    if server.get("proxy"):
        argv[2:2] = ["--proxy", server["proxy"]]
    r = subprocess.run(argv, capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f"curl failed ({r.returncode}): {r.stderr.strip()}")
    for line in r.stdout.splitlines():
        if line.startswith("data:"):
            return json.loads(line[5:])
    # Plain JSON response (non-SSE servers).
    return json.loads(r.stdout)


def list_tools(server: dict) -> list[dict]:
    resp = mcp_request(server, "tools/list", {}, timeout=60)
    if "error" in resp:
        raise RuntimeError(f"tools/list error: {resp['error']}")
    return resp["result"]["tools"]


TOOL_SCRIPT = """#!/usr/bin/env bash
# Generated by muse-homelab mcp-sync. Do not edit; regenerated on sync.
exec {python} {script} --config {config} mcp-call {server} {tool} "$@"
"""


def sync_tree(cfg: dict, config_path: Path) -> bool:
    mcp = cfg.get("mcp") or {}
    root = expand(mcp.get("tree_root", "~/mcpfs"))
    ok = True
    for server in mcp.get("servers", []):
        name = server["name"]
        try:
            tools = list_tools(server)
        except Exception as e:  # noqa: BLE001 - report and continue
            print(f"muse-homelab: {name}: tools/list failed: {e}",
                  file=sys.stderr)
            ok = False
            continue
        tools_dir = root / name / "tools"
        if tools_dir.exists():
            shutil.rmtree(tools_dir)
        tools_dir.mkdir(parents=True)
        for tool in tools:
            script = tools_dir / tool["name"]
            script.write_text(TOOL_SCRIPT.format(
                python=sys.executable,
                script=Path(__file__).resolve(),
                config=config_path,
                server=name,
                tool=tool["name"],
            ))
            script.chmod(0o755)
            help_file = tools_dir / f"{tool['name']}.help.json"
            help_file.write_text(json.dumps(tool, indent=2))
        (root / name / "server.json").write_text(json.dumps(
            {"name": name, "url": server["url"],
             "tools": [t["name"] for t in tools]}, indent=2))
        print(f"muse-homelab: {name}: {len(tools)} tools -> {tools_dir}")
    return ok


def fuse_available() -> bool:
    return Path("/dev/fuse").exists() and shutil.which("fusermount3") is not None


def mcp_sync(cfg: dict, config_path: Path) -> bool:
    mcp = cfg.get("mcp") or {}
    backend = mcp.get("backend", "auto")
    if backend == "fuse" or (backend == "auto" and fuse_available()
                             and mcp.get("fuse_command")):
        # Real mcpfs mount. fuse_command is a list template; {name},
        # {url} and {mountpoint} are substituted per server. The
        # command is expected to daemonise / stay resident under its
        # own supervision; we only start it when not mounted.
        root = expand(mcp.get("tree_root", "~/mcpfs"))
        ok = True
        for server in mcp.get("servers", []):
            mountpoint = root / server["name"]
            mountpoint.mkdir(parents=True, exist_ok=True)
            if os.path.ismount(mountpoint):
                print(f"muse-homelab: {server['name']}: already mounted")
                continue
            argv = [a.format(name=server["name"], url=server["url"],
                             mountpoint=str(mountpoint))
                    for a in mcp["fuse_command"]]
            _spawn(f"mcpfs-{server['name']}", argv)
            print(f"muse-homelab: {server['name']}: mount started")
        return ok
    if backend == "fuse":
        print("muse-homelab: FUSE unavailable (/dev/fuse or fusermount3 "
              "missing); falling back to materialised tree", file=sys.stderr)
    return sync_tree(cfg, config_path)


def parse_tool_args(argv: list[str]) -> dict:
    """--key value pairs (JSON-decoded when possible) or --json '{...}'."""
    args: dict = {}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--json":
            args.update(json.loads(argv[i + 1]))
            i += 2
        elif a.startswith("--"):
            key = a[2:].replace("-", "_")
            raw = argv[i + 1]
            try:
                args[key] = json.loads(raw)
            except json.JSONDecodeError:
                args[key] = raw
            i += 2
        else:
            raise SystemExit(f"muse-homelab: unexpected argument: {a}")
    return args


def mcp_call(cfg: dict, server_name: str, tool: str, argv: list[str]) -> int:
    servers = {s["name"]: s for s in (cfg.get("mcp") or {}).get("servers", [])}
    if server_name not in servers:
        sys.exit(f"muse-homelab: unknown server: {server_name}")
    if argv and argv[0] in ("--help", "-h"):
        root = expand((cfg.get("mcp") or {}).get("tree_root", "~/mcpfs"))
        help_file = root / server_name / "tools" / f"{tool}.help.json"
        if help_file.exists():
            print(help_file.read_text())
            return 0
        sys.exit("muse-homelab: no cached help; run mcp-sync first")
    resp = mcp_request(servers[server_name], "tools/call",
                       {"name": tool, "arguments": parse_tool_args(argv)})
    print(json.dumps(resp.get("result", resp), indent=2, ensure_ascii=False))
    return 1 if "error" in resp else 0


# ---------------------------------------------------------------- main

def main() -> int:
    ap = argparse.ArgumentParser(prog="muse-homelab")
    ap.add_argument("--config", type=Path, default=DEFAULT_CONFIG)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("vpn-up")
    sub.add_parser("mcp-sync")
    sub.add_parser("reconcile")
    sub.add_parser("status")
    call = sub.add_parser("mcp-call")
    call.add_argument("server")
    call.add_argument("tool")
    call.add_argument("args", nargs=argparse.REMAINDER)
    ns = ap.parse_args()

    cfg = load_config(ns.config)
    if ns.cmd == "vpn-up":
        return 0 if vpn_up(cfg) else 1
    if ns.cmd == "mcp-sync":
        return 0 if mcp_sync(cfg, ns.config) else 1
    if ns.cmd == "reconcile":
        ok = vpn_up(cfg)
        ok = mcp_sync(cfg, ns.config) and ok
        print("muse-homelab: reconcile " + ("ok" if ok else "FAILED"))
        return 0 if ok else 1
    if ns.cmd == "status":
        vpn = cfg.get("vpn") or {}
        print(f"vpn: {'up' if vpn and proxy_ok(vpn) else 'down/disabled'}")
        print(f"fuse: {'available' if fuse_available() else 'unavailable'}")
        root = expand((cfg.get("mcp") or {}).get("tree_root", "~/mcpfs"))
        for server in (cfg.get("mcp") or {}).get("servers", []):
            meta = root / server["name"] / "server.json"
            n = len(json.loads(meta.read_text())["tools"]) if meta.exists() else 0
            print(f"mcp {server['name']}: {n} tools at {root / server['name']}")
        return 0
    if ns.cmd == "mcp-call":
        return mcp_call(cfg, ns.server, ns.tool, ns.args)
    return 2


if __name__ == "__main__":
    sys.exit(main())
