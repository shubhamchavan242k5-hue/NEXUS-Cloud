"""
client/client.py
=================
Interactive command-line client for the Distributed File System.

Usage:
    python client.py

The client:
  1. Authenticates via Django REST API (gets JWT)
  2. Connects to a storage node via TCP
  3. Sends commands and displays results
  4. Auto-reconnects if the current node goes offline

Supported commands (case-insensitive):
    LIST
    CREATE  <filename>
    READ    <filename>
    WRITE   <filename>  (prompts for content)
    APPEND  <filename>  (prompts for content)
    DELETE  <filename>
    UPLOAD  <local_path>  [remote_name]
    DOWNLOAD <filename>   [local_path]
    STATUS
    SWITCH  <node_id>
    LOGOUT
    HELP
    EXIT / QUIT
"""

import os
import sys
import socket
import getpass
import json
import requests

# Allow importing from the project root (shared package)
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared.protocol import (
    recv_msg, send_msg, ok, error,
    CMD_LIST, CMD_CREATE, CMD_READ, CMD_WRITE,
    CMD_APPEND, CMD_DELETE, CMD_UPLOAD, CMD_DOWNLOAD, CMD_PING,
    SERVER_NODES, DJANGO_BASE_URL,
)
from shared.logger import setup_logging

# ── Colour helpers (ANSI) ──────────────────────────────────────────────────────
GREEN  = "\033[92m"
RED    = "\033[91m"
YELLOW = "\033[93m"
CYAN   = "\033[96m"
RESET  = "\033[0m"
BOLD   = "\033[1m"


def green(s):  return f"{GREEN}{s}{RESET}"
def red(s):    return f"{RED}{s}{RESET}"
def yellow(s): return f"{YELLOW}{s}{RESET}"
def cyan(s):   return f"{CYAN}{s}{RESET}"
def bold(s):   return f"{BOLD}{s}{RESET}"


# ── Django auth helpers ────────────────────────────────────────────────────────

def api_register(username: str, email: str, password: str) -> dict | None:
    """Register a new account."""
    try:
        resp = requests.post(
            f"{DJANGO_BASE_URL}/api/v1/auth/register/",
            # password2 bhi bhejna zaruri hai
            json={
                "username": username, 
                "email": email,
                "password": password, 
                "password2": password
            },
            timeout=10,
        )
        if resp.status_code == 201:
            return resp.json()["tokens"]
        
        # Error handling fix: check if response is JSON
        try:
            print(red(f"Registration failed: {resp.json()}"))
        except:
            print(red(f"Registration failed: Server returned error {resp.status_code}"))
            
    except requests.exceptions.ConnectionError:
        print(red(f"Cannot reach Django backend at {DJANGO_BASE_URL}"))
    return None


def api_login(username: str, password: str) -> dict | None:
    """Login. Returns {'access': ..., 'refresh': ...} or None."""
    try:
        resp = requests.post(
            f"{DJANGO_BASE_URL}/api/v1/auth/login/",
            json={"username": username, "password": password},
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json()["tokens"]
        print(red("Login failed: invalid credentials."))
    except requests.exceptions.ConnectionError:
        print(red(f"Cannot reach Django backend at {DJANGO_BASE_URL}. Is it running?"))
    return None


def api_refresh_token(refresh: str) -> str | None:
    """Use the refresh token to get a new access token."""
    try:
        resp = requests.post(
            f"{DJANGO_BASE_URL}/api/v1/auth/token/refresh/",
            json={"refresh": refresh},
            timeout=10,
        )
        if resp.status_code == 200:
            return resp.json()["access"]
    except Exception:
        pass
    return None


# ── Node connection helpers ────────────────────────────────────────────────────

def connect_to_node(node_cfg: dict) -> socket.socket | None:
    """Open a TCP connection to a storage node. Returns socket or None."""
    try:
        s = socket.create_connection((node_cfg["host"], node_cfg["port"]), timeout=5)
        return s
    except (ConnectionRefusedError, TimeoutError, OSError):
        return None


def find_online_node(preferred_id: str | None = None) -> tuple[dict, socket.socket] | tuple[None, None]:
    """
    Try to connect to nodes in order (preferred first).
    Returns (node_cfg, socket) or (None, None).
    """
    ordered = sorted(SERVER_NODES, key=lambda n: (n["id"] != preferred_id))
    for cfg in ordered:
        s = connect_to_node(cfg)
        if s:
            return cfg, s
    return None, None


# ── Main client class ──────────────────────────────────────────────────────────

class DFSClient:
    """
    Interactive distributed file system client.

    State:
        self.access_token  – current JWT access token
        self.refresh_token – JWT refresh token
        self.username      – logged-in username
        self.current_node  – node_cfg dict of connected node
        self.sock          – active socket connection
    """

    def __init__(self):
        self.access_token  = None
        self.refresh_token = None
        self.username      = None
        self.current_node  = None
        self.sock          = None
        self.logger        = setup_logging("client")

    # ── Connection management ──────────────────────────────────────────────────

    def _ensure_connected(self) -> bool:
        """Make sure we have a live socket. Reconnect if needed."""
        if self.sock:
            # Test with a ping
            try:
                send_msg(self.sock, {"cmd": CMD_PING, "token": self.access_token})
                resp = recv_msg(self.sock)
                if resp.get("status") == "OK":
                    return True
            except Exception:
                pass
            # Socket dead – clean up
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None

        # Try to reconnect
        node_id = self.current_node["id"] if self.current_node else None
        cfg, s  = find_online_node(preferred_id=node_id)
        if s:
            self.sock         = s
            self.current_node = cfg
            print(yellow(f"[Reconnected to {cfg['id']} ({cfg['host']}:{cfg['port']})]"))
            return True

        print(red("No storage nodes available. Try again later."))
        return False

    def _send_command(self, payload: dict) -> dict:
        """Send a command, auto-reconnecting and refreshing token as needed."""
        payload["token"] = self.access_token

        for attempt in range(3):
            if not self._ensure_connected():
                return error("No nodes available.")
            try:
                send_msg(self.sock, payload)
                resp = recv_msg(self.sock)
                # If token expired, try refresh once
                if resp.get("message") == "Invalid or expired token." and attempt == 0:
                    new_token = api_refresh_token(self.refresh_token)
                    if new_token:
                        self.access_token = new_token
                        payload["token"]  = new_token
                        continue
                return resp
            except (ConnectionError, OSError):
                self.sock = None
                print(yellow(f"[Connection lost, retrying ({attempt+1}/3)…]"))

        return error("Command failed after retries.")

    # ── Auth flow ──────────────────────────────────────────────────────────────

    def login_prompt(self):
        """Interactive login / register prompt."""
        print(bold(cyan("\n╔══════════════════════════════╗")))
        print(bold(cyan("║    DISTFS – Distributed FS   ║")))
        print(bold(cyan("╚══════════════════════════════╝\n")))

        while True:
            choice = input("  [1] Login  [2] Register  [q] Quit → ").strip()
            if choice == "q":
                sys.exit(0)

            username = input("  Username: ").strip()
            password = getpass.getpass("  Password: ")

            if choice == "2":
                email  = input("  Email (optional): ").strip()
                tokens = api_register(username, email, password)
            else:
                tokens = api_login(username, password)

            if tokens:
                self.access_token  = tokens["access"]
                self.refresh_token = tokens["refresh"]
                self.username      = username
                print(green(f"\n  ✓ Logged in as '{username}'\n"))
                return

    # ── Command handlers ───────────────────────────────────────────────────────

    def cmd_list(self, _args):
        resp = self._send_command({"cmd": CMD_LIST})
        if resp["status"] == "OK":
            files = resp.get("data") or []
            if not files:
                print("  (no files)")
                return
            print(f"  {'NAME':<40} {'SIZE':>10}")
            print("  " + "─" * 52)
            for f in files:
                print(f"  {f['name']:<40} {f['size']:>8} B")
        else:
            print(red(f"  Error: {resp['message']}"))

    def cmd_create(self, args):
        if not args:
            print(yellow("  Usage: CREATE <filename>"))
            return
        resp = self._send_command({"cmd": CMD_CREATE, "filename": args[0]})
        self._print_result(resp)

    def cmd_read(self, args):
        if not args:
            print(yellow("  Usage: READ <filename>"))
            return
        resp = self._send_command({"cmd": CMD_READ, "filename": args[0]})
        if resp["status"] == "OK":
            print(f"\n{cyan('─── ' + args[0] + ' ───')}")
            print(resp.get("data") or "(empty file)")
            print(cyan("─── end ───\n"))
        else:
            print(red(f"  Error: {resp['message']}"))

    def cmd_write(self, args):
        if not args:
            print(yellow("  Usage: WRITE <filename>"))
            return
        print(f"  Enter content for '{args[0]}' (type END on a blank line to finish):")
        lines = []
        while True:
            line = input()
            if line.strip() == "END":
                break
            lines.append(line)
        content = "\n".join(lines)
        resp = self._send_command({"cmd": CMD_WRITE, "filename": args[0], "data": content})
        self._print_result(resp)

    def cmd_append(self, args):
        if not args:
            print(yellow("  Usage: APPEND <filename>"))
            return
        print(f"  Enter text to append to '{args[0]}' (type END on a blank line):")
        lines = []
        while True:
            line = input()
            if line.strip() == "END":
                break
            lines.append(line)
        content = "\n".join(lines)
        resp = self._send_command({"cmd": CMD_APPEND, "filename": args[0], "data": content})
        self._print_result(resp)

    def cmd_delete(self, args):
        if not args:
            print(yellow("  Usage: DELETE <filename>"))
            return
        confirm = input(f"  Delete '{args[0]}'? (yes/no) → ")
        if confirm.lower() != "yes":
            print("  Cancelled.")
            return
        resp = self._send_command({"cmd": CMD_DELETE, "filename": args[0]})
        self._print_result(resp)

    def cmd_upload(self, args):
        """UPLOAD <local_path> [remote_name]"""
        if not args:
            print(yellow("  Usage: UPLOAD <local_path> [remote_name]"))
            return
        local_path  = args[0]
        remote_name = args[1] if len(args) > 1 else os.path.basename(local_path)
        if not os.path.exists(local_path):
            print(red(f"  File not found: {local_path}"))
            return
        with open(local_path, "r", encoding="utf-8", errors="replace") as f:
            content = f.read()
        resp = self._send_command({"cmd": CMD_UPLOAD, "filename": remote_name, "data": content})
        self._print_result(resp)

    def cmd_download(self, args):
        """DOWNLOAD <filename> [local_path]"""
        if not args:
            print(yellow("  Usage: DOWNLOAD <filename> [local_path]"))
            return
        filename   = args[0]
        local_path = args[1] if len(args) > 1 else filename
        resp = self._send_command({"cmd": CMD_DOWNLOAD, "filename": filename})
        if resp["status"] == "OK":
            with open(local_path, "w", encoding="utf-8") as f:
                f.write(resp.get("data") or "")
            print(green(f"  ✓ Downloaded '{filename}' → '{local_path}'"))
        else:
            print(red(f"  Error: {resp['message']}"))

    def cmd_status(self, _args):
        """Show cluster status via Django API."""
        try:
            resp = requests.get(
                f"{DJANGO_BASE_URL}/api/v1/cluster/status/",
                headers={"Authorization": f"Bearer {self.access_token}"},
                timeout=5,
            )
            if resp.status_code == 200:
                nodes = resp.json()["nodes"]
                print(f"\n  {'NODE':<8} {'HOST:PORT':<22} {'STATUS':<10} {'FILES'}")
                print("  " + "─" * 55)
                for n in nodes:
                    status_col = green("ONLINE") if n["status"] == "online" else red("OFFLINE")
                    print(f"  {n['node_id']:<8} {n['host']}:{n['port']:<16} {status_col:<20} {n['file_count']}")
                node_id = self.current_node["id"] if self.current_node else "?"
                print(f"\n  Connected to: {cyan(node_id)}\n")
            else:
                print(red(f"  Cluster status unavailable (HTTP {resp.status_code})"))
        except Exception as exc:
            print(red(f"  Could not reach Django: {exc}"))

    def cmd_switch(self, args):
        """SWITCH <node_id> – switch to a specific node."""
        if not args:
            print(yellow("  Usage: SWITCH <node_id>  (e.g. SWITCH node2)"))
            return
        target = args[0]
        cfg = next((n for n in SERVER_NODES if n["id"] == target), None)
        if not cfg:
            print(red(f"  Unknown node '{target}'. Available: {[n['id'] for n in SERVER_NODES]}"))
            return
        s = connect_to_node(cfg)
        if s:
            if self.sock:
                self.sock.close()
            self.sock         = s
            self.current_node = cfg
            print(green(f"  ✓ Switched to {target} ({cfg['host']}:{cfg['port']})"))
        else:
            print(red(f"  Node '{target}' is not reachable."))

    def cmd_help(self, _args):
        cmds = [
            ("LIST",               "List all your files"),
            ("CREATE <file>",      "Create an empty file"),
            ("READ <file>",        "Display file content"),
            ("WRITE <file>",       "Overwrite file content"),
            ("APPEND <file>",      "Append text to a file"),
            ("DELETE <file>",      "Delete a file"),
            ("UPLOAD <path> [name]","Upload a local file"),
            ("DOWNLOAD <file> [path]","Download a file"),
            ("STATUS",             "Show cluster node status"),
            ("SWITCH <node_id>",   "Connect to a specific node"),
            ("LOGOUT",             "Log out and exit"),
            ("HELP",               "Show this help"),
            ("EXIT",               "Quit the client"),
        ]
        print(f"\n  {bold('DISTFS Commands:')}")
        print("  " + "─" * 50)
        for cmd, desc in cmds:
            print(f"  {cyan(cmd):<30} {desc}")
        print()

    # ── Utilities ──────────────────────────────────────────────────────────────

    def _print_result(self, resp: dict):
        if resp["status"] == "OK":
            print(green(f"  ✓ {resp['message']}"))
        else:
            print(red(f"  ✗ {resp['message']}"))

    # ── Main REPL ──────────────────────────────────────────────────────────────

    def run(self):
        """Main interactive loop."""
        self.login_prompt()

        # Connect to first available node
        cfg, s = find_online_node()
        if cfg:
            self.sock         = s
            self.current_node = cfg
            print(green(f"  Connected to storage node: {cfg['id']} ({cfg['host']}:{cfg['port']})\n"))
        else:
            print(yellow("  Warning: No storage nodes available right now."))
            print(yellow("  Commands will retry when nodes come online.\n"))

        command_map = {
            "list":     self.cmd_list,
            "create":   self.cmd_create,
            "read":     self.cmd_read,
            "write":    self.cmd_write,
            "append":   self.cmd_append,
            "delete":   self.cmd_delete,
            "upload":   self.cmd_upload,
            "download": self.cmd_download,
            "status":   self.cmd_status,
            "switch":   self.cmd_switch,
            "help":     self.cmd_help,
        }

        while True:
            try:
                node_label = self.current_node["id"] if self.current_node else "?"
                raw = input(f"{cyan(self.username)}@{yellow(node_label)} > ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\n  Goodbye!")
                break

            if not raw:
                continue

            parts = raw.split()
            cmd   = parts[0].lower()
            args  = parts[1:]

            if cmd in ("exit", "quit"):
                print("  Goodbye!")
                break
            elif cmd == "logout":
                print("  Logged out.")
                break
            elif cmd in command_map:
                command_map[cmd](args)
            else:
                print(red(f"  Unknown command '{cmd}'. Type HELP for available commands."))

        if self.sock:
            self.sock.close()


# ── Entry point ────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    client = DFSClient()
    client.run()
