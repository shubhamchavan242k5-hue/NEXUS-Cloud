"""
storage_servers/storage_node.py
================================
A multithreaded TCP storage server.

Each instance represents one "node" in the distributed cluster.
Start three instances on different ports to form the cluster.

Usage:
    python storage_node.py --node-id node1 --port 9001
    python storage_node.py --node-id node2 --port 9002
    python storage_node.py --node-id node3 --port 9003

Architecture:
  - Main thread:    listens for new TCP connections
  - Worker threads: one per connected client (thread-per-connection model)
  - Heartbeat thread: periodically POSTs to Django to announce liveness
  - Replication: performed in a background thread pool

Every file is stored as a regular file under:
    storage_servers/data/<node_id>/<username>/<filename>
"""

import argparse
import os
import sys
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor
import logging
import token
import requests

# Allow imports from the project root
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from shared.protocol import (
    recv_msg, send_msg, ok, error,
    CMD_LIST, CMD_CREATE, CMD_READ, CMD_WRITE,
    CMD_APPEND, CMD_DELETE, CMD_UPLOAD, CMD_DOWNLOAD, CMD_PING,
    SERVER_NODES, DJANGO_BASE_URL,
)
from shared.encryption import encrypt, decrypt
from shared.logger import setup_logging

# ── Configuration ──────────────────────────────────────────────────────────────
HEARTBEAT_INTERVAL = 30   # seconds between heartbeat POSTs to Django
NODE_SECRET        = "internal-node-secret-change-me"  # must match cluster/views.py


class StorageNode:
    """
    Multithreaded TCP storage server.

    Public interface (called from main):
        node = StorageNode(node_id, host, port, data_dir)
        node.start()          # blocks forever
    """

    def __init__(self, node_id: str, host: str, port: int, data_dir: str):
        self.node_id  = node_id
        self.host     = host
        self.port     = port
        self.data_dir = data_dir   # root directory for stored files
        self.executor = ThreadPoolExecutor(max_workers=100)

        # Per-file locks: key = absolute path, value = threading.RLock
        self._file_locks: dict[str, threading.RLock] = {}
        self._locks_mutex = threading.Lock()

        # Deduplication index: content_hash -> path to canonical file
        self._dedup_index: dict[str, str] = {}
        self._dedup_mutex = threading.Lock()
        self._dedup_file = os.path.join(data_dir, ".dedup_index.json")
        self._load_dedup_index()

        self.logger = logging.getLogger(f"node.{node_id}")
        os.makedirs(data_dir, exist_ok=True)

    # ── File-lock helper ───────────────────────────────────────────────────────

    def _get_lock(self, path: str) -> threading.RLock:
        """Return (creating if necessary) the reentrant lock for *path*."""
        with self._locks_mutex:
            if path not in self._file_locks:
                self._file_locks[path] = threading.RLock()
            return self._file_locks[path]

    # ── Deduplication helpers ─────────────────────────────────────────────────

    def _load_dedup_index(self):
        """Load dedup index from disk."""
        import json
        if os.path.exists(self._dedup_file):
            try:
                with open(self._dedup_file, 'r') as f:
                    self._dedup_index = json.load(f)
            except Exception:
                self._dedup_index = {}

    def _save_dedup_index(self):
        """Persist dedup index to disk."""
        import json
        try:
            with open(self._dedup_file, 'w') as f:
                json.dump(self._dedup_index, f)
        except Exception:
            pass

    def _compute_hash(self, data: bytes) -> str:
        """Compute SHA-256 hash of data."""
        import hashlib
        return hashlib.sha256(data).hexdigest()

    def _check_dedup(self, username: str, filename: str, content_bytes: bytes) -> str | None:
        """
        Check if identical content already exists. Returns path if dedup found.
        Uses hardlink to avoid duplicate storage.
        """
        content_hash = self._compute_hash(content_bytes)
        with self._dedup_mutex:
            if content_hash in self._dedup_index:
                canonical_path = self._dedup_index[content_hash]
                if os.path.exists(canonical_path):
                    target_path = self._file_path(username, filename)
                    if os.path.exists(target_path):
                        os.remove(target_path)
                    try:
                        os.link(canonical_path, target_path)
                        self.logger.info("DEDUP %s/%s -> %s (hash=%s)", username, filename, canonical_path, content_hash[:12])
                        return canonical_path
                    except OSError:
                        pass  # Fall through to normal write
        return None

    def _register_dedup(self, username: str, filename: str, content_bytes: bytes):
        """Register file in dedup index."""
        content_hash = self._compute_hash(content_bytes)
        path = self._file_path(username, filename)
        with self._dedup_mutex:
            if content_hash not in self._dedup_index:
                self._dedup_index[content_hash] = path
                self._save_dedup_index()

    def _get_dedup_stats(self) -> dict:
        """Return deduplication statistics."""
        import json
        total_files = 0
        deduped_files = 0
        total_size = 0
        unique_hashes = set()

        for username_dir in os.listdir(self.data_dir):
            user_path = os.path.join(self.data_dir, username_dir)
            if not os.path.isdir(user_path) or username_dir.startswith('.'):
                continue
            for fname in os.listdir(user_path):
                fpath = os.path.join(user_path, fname)
                if os.path.isfile(fpath):
                    total_files += 1
                    total_size += os.path.getsize(fpath)
                    # Check if this file is a hardlink (nlink > 1)
                    try:
                        if os.stat(fpath).st_nlink > 1:
                            deduped_files += 1
                    except Exception:
                        pass

        with self._dedup_mutex:
            unique_hashes = len(self._dedup_index)

        saved_bytes = 0
        try:
            import json as _json
            with open(self._dedup_file, 'r') as f:
                idx = _json.load(f)
            seen = set()
            for h, p in idx.items():
                if os.path.exists(p) and h not in seen:
                    seen.add(h)
                    # Approximate: each deduped file saves its size
                    saved_bytes += os.path.getsize(p)
        except Exception:
            pass

        return {
            "total_files": total_files,
            "deduped_files": deduped_files,
            "unique_content_hashes": unique_hashes,
            "total_size_bytes": total_size,
            "estimated_savings_bytes": saved_bytes,
        }

    # ── Path helpers ───────────────────────────────────────────────────────────

    def _user_dir(self, username: str) -> str:
        d = os.path.join(self.data_dir, username)
        os.makedirs(d, exist_ok=True)
        return d

    def _file_path(self, username: str, filename: str) -> str:
        # Prevent path traversal attacks
        safe_name = os.path.basename(filename)
        return os.path.join(self._user_dir(username), safe_name)

    # ── Command handlers ───────────────────────────────────────────────────────

    def handle_ping(self, _msg, _username):
        return ok(message=f"PONG from {self.node_id}")

    def handle_dedup_stats(self, _msg, _username):
        stats = self._get_dedup_stats()
        return ok(data=stats, message=f"Dedup stats for {self.node_id}")

    def handle_search(self, msg, username):
        """Search file contents for a query string."""
        query = msg.get('query', '').lower()
        if not query:
            return ok(data=[], message="Empty query")

        d = self._user_dir(username)
        results = []
        for fname in os.listdir(d):
            fpath = os.path.join(d, fname)
            if not os.path.isfile(fpath) or fname.startswith('.'):
                continue
            try:
                with open(fpath, 'rb') as f:
                    raw = f.read()
                try:
                    content = decrypt(raw).decode('utf-8')
                except Exception:
                    content = raw.decode('utf-8', errors='replace')
                if query in content.lower():
                    # Extract snippet around first match
                    idx = content.lower().find(query)
                    start = max(0, idx - 50)
                    end = min(len(content), idx + len(query) + 50)
                    snippet = '...' + content[start:end].replace(chr(10), ' ') + '...'
                    results.append({
                        'filename': fname,
                        'size': os.path.getsize(fpath),
                        'snippet': snippet,
                    })
            except Exception:
                continue
        return ok(data=results, message=f"Found {len(results)} matches")

    def handle_list(self, _msg, username):
        d = self._user_dir(username)
        files = []
        for name in os.listdir(d):
            path = os.path.join(d, name)
            if os.path.isfile(path):
                files.append({"name": name, "size": os.path.getsize(path)})
        return ok(data=files)

    def handle_create(self, msg, username):
        filename = msg.get("filename", "")
        if not filename:
            return error("filename required")
        path = self._file_path(username, filename)
        if os.path.exists(path):
            return error(f"File '{filename}' already exists.")
        with self._get_lock(path):
            with open(path, "wb") as f:
                f.write(b"")
        self.logger.info("CREATE %s/%s", username, filename)
        return ok(message=f"File '{filename}' created.")

    def handle_read(self, msg, username):
        filename = msg.get("filename", "")
        path     = self._file_path(username, filename)
        if not os.path.exists(path):
            return error(f"File '{filename}' not found.")
        with self._get_lock(path):
            with open(path, "rb") as f:
                raw = f.read()
        try:
            content = decrypt(raw).decode("utf-8")
        except Exception:
            content = raw.decode("utf-8", errors="replace")
        return ok(data=content)

    def _version_dir(self, username: str) -> str:
        d = os.path.join(self.data_dir, username, ".versions")
        os.makedirs(d, exist_ok=True)
        return d

    def _create_version_snapshot(self, username: str, filename: str, version_number: int):
        """Save a snapshot of the current file before overwriting."""
        path = self._file_path(username, filename)
        if not os.path.exists(path):
            return None
        vdir = self._version_dir(username)
        vpath = os.path.join(vdir, f"{filename}.v{version_number}")
        try:
            import shutil, hashlib
            shutil.copy2(path, vpath)
            # Compute content hash
            with open(path, 'rb') as f:
                content_hash = hashlib.sha256(f.read()).hexdigest()
            return {"path": vpath, "hash": content_hash}
        except Exception as e:
            self.logger.warning("Version snapshot failed: %s", e)
            return None

    def _register_version(self, username: str, filename: str, version_number: int, size: int, content_hash: str, stored_path: str):
        """Register version metadata in Django."""
        try:
            requests.post(
                f"{DJANGO_BASE_URL}/api/v1/files/register-version/",
                json={
                    "username": username,
                    "filename": filename,
                    "version_number": version_number,
                    "size_bytes": size,
                    "content_hash": content_hash,
                    "stored_path": stored_path,
                },
                timeout=3,
            )
        except Exception:
            pass

    def handle_write(self, msg, username):
        filename = msg.get("filename", "")
        content  = msg.get("data", "")
        path     = self._file_path(username, filename)

        # Create version snapshot before overwriting (if file exists)
        version_info = None
        if os.path.exists(path):
            # Get current version number from Django
            current_version = 1
            try:
                resp = requests.get(
                    f"{DJANGO_BASE_URL}/api/v1/files/{filename}/",
                    headers={"Authorization": "Bearer __INTERNAL_REPLICATION__"},
                    timeout=3,
                )
                if resp.status_code == 200:
                    current_version = resp.json().get("version", 1)
            except Exception:
                pass
            version_info = self._create_version_snapshot(username, filename, current_version)
            if version_info:
                self._register_version(username, filename, current_version, os.path.getsize(path), version_info["hash"], version_info["path"])

        # Check for deduplication before writing
        content_bytes = content.encode("utf-8")
        dedup_path = self._check_dedup(username, filename, content_bytes)

        if not dedup_path:
            raw = encrypt(content_bytes)
            with self._get_lock(path):
                with open(path, "wb") as f:
                    f.write(raw)
            self._register_dedup(username, filename, content_bytes)
            self.logger.info("WRITE %s/%s (%d bytes)", username, filename, len(raw))
        else:
            self.logger.info("WRITE %s/%s (DEDUP, linked to %s)", username, filename, dedup_path)
        threading.Thread(
            target=self._replicate,
            args=(username, filename, content),
            daemon=True,
        ).start()
        return ok(message=f"'{filename}' written ({len(content)} chars).")

    def handle_append(self, msg, username):
        filename = msg.get("filename", "")
        append_data = msg.get("data", "")
        path = self._file_path(username, filename)
        if not os.path.exists(path):
            return error(f"File '{filename}' not found. Use CREATE first.")
        with self._get_lock(path):
            with open(path, "rb") as f:
                existing_raw = f.read()
            try:
                existing = decrypt(existing_raw).decode("utf-8")
            except Exception:
                existing = existing_raw.decode("utf-8", errors="replace")
            new_content = existing + append_data
            with open(path, "wb") as f:
                f.write(encrypt(new_content.encode("utf-8")))
        self.logger.info("APPEND %s/%s", username, filename)
        threading.Thread(
            target=self._replicate,
            args=(username, filename, new_content),
            daemon=True,
        ).start()
        return ok(message=f"Appended to '{filename}'.")

    def handle_delete(self, msg, username):
        filename = msg.get("filename", "")
        path     = self._file_path(username, filename)
        if not os.path.exists(path):
            return error(f"File '{filename}' not found.")
        with self._get_lock(path):
            os.remove(path)
        self.logger.info("DELETE %s/%s", username, filename)
        return ok(message=f"'{filename}' deleted.")

    def handle_upload(self, msg, username):
        """Same as WRITE but the client provides base64-or-text content."""
        return self.handle_write(msg, username)

    def handle_download(self, msg, username):
        """READ alias that also logs the download via Django API."""
        result = self.handle_read(msg, username)
        if result["status"] == "OK":
            token = msg.get("token", "")
            threading.Thread(
                target=self._log_download,
                args=(token, msg.get("filename", ""), username),
                daemon=True,
            ).start()
        return result

    # ── Replication ────────────────────────────────────────────────────────────

    def _replicate(self, username: str, filename: str, content: str):
        """
        Push the updated file content to every other node in the cluster.
        Called in a background thread after any write operation.
        """
        for node_cfg in SERVER_NODES:
            if node_cfg["id"] == self.node_id:
                continue   # skip self
            try:
                self.logger.debug("Replicating %s/%s → %s", username, filename, node_cfg["id"])
                with socket.create_connection((node_cfg["host"], node_cfg["port"]), timeout=5) as s:
                    # Send an internal WRITE without a JWT (use special internal token)
                    send_msg(s, {
                        "cmd":      CMD_WRITE,
                        "token":    "__INTERNAL_REPLICATION__",
                        "username": username,
                        "filename": filename,
                        "data":     content,
                    })
                    resp = recv_msg(s)
                    if resp.get("status") != "OK":
                        self.logger.warning("Replication to %s failed: %s", node_cfg["id"], resp)
            except Exception as exc:
                self.logger.warning("Could not replicate to %s: %s", node_cfg["id"], exc)

    # ── Django API helpers ─────────────────────────────────────────────────────

    def _log_download(self, token: str, filename: str, username: str):
        """POST download event to Django (best-effort)."""
        try:
            requests.post(
                f"{DJANGO_BASE_URL}/api/v1/files/log-download/",
                json={"filename": filename, "node_used": self.node_id},
                headers={"Authorization": f"Bearer {token}"},
                timeout=5,
            )
        except Exception:
            pass  # non-critical

    def _heartbeat_loop(self):
        """Background thread: POST heartbeat to Django every HEARTBEAT_INTERVAL seconds."""
        while True:
            try:
                count = sum(
                    len(os.listdir(os.path.join(self.data_dir, u)))
                    for u in os.listdir(self.data_dir)
                    if os.path.isdir(os.path.join(self.data_dir, u))
                )
                requests.post(
                    f"{DJANGO_BASE_URL}/api/v1/cluster/heartbeat/",
                    json={
                        "node_id":    self.node_id,
                        "host":       self.host,
                        "port":       self.port,
                        "file_count": count,
                    },
                    headers={"X-Node-Secret": NODE_SECRET},
                    timeout=5,
                )
                self.logger.debug("Heartbeat sent (files=%d)", count)
            except Exception as exc:
                self.logger.warning("Heartbeat failed: %s", exc)
            time.sleep(HEARTBEAT_INTERVAL)

    # ── JWT validation ─────────────────────────────────────────────────────────

    def _validate_token(self, token: str) -> str | None:
        """
        Validate JWT token using Django backend.
        """
        if token == "__INTERNAL_REPLICATION__":
            return "__INTERNAL__"

        try:
            resp = requests.get(
                f"{DJANGO_BASE_URL}/api/v1/auth/me/",
                headers={"Authorization": f"Bearer {token}"},
                timeout=5,
            )

            if resp.status_code == 200:
                data = resp.json()
                return data.get("username")

            self.logger.warning(f"Token validation failed: HTTP {resp.status_code}")

        except Exception as exc:
            self.logger.warning(f"Token validation error: {exc}")

        return None

    # ── Client handler ─────────────────────────────────────────────────────────

    def handle_client(self, conn: socket.socket, addr):
        """Entry point for each client thread."""
        self.logger.info("New connection from %s", addr)
        try:
            while True:
                try:
                    msg = recv_msg(conn)
                except (ConnectionError, OSError):
                    break

                cmd      = msg.get("cmd", "").upper()
                token    = msg.get("token", "")
                filename = msg.get("filename", "")

                # ── Auth ──
                # Internal replication uses special token with pre-supplied username
                if cmd == CMD_PING:
                 username = "ping_user"

                elif token == "__INTERNAL_REPLICATION__":
                    username = msg.get("username", "")

                else:
                    username = self._validate_token(token)

                if not username:
                        send_msg(conn, error("Invalid or expired token."))
                        continue

                # ── Dispatch ──
                dispatch = {
                    CMD_PING:        self.handle_ping,
                    CMD_LIST:        self.handle_list,
                    CMD_CREATE:      self.handle_create,
                    CMD_READ:        self.handle_read,
                    CMD_WRITE:       self.handle_write,
                    CMD_APPEND:      self.handle_append,
                    CMD_DELETE:      self.handle_delete,
                    CMD_UPLOAD:      self.handle_upload,
                    CMD_DOWNLOAD:    self.handle_download,
                    CMD_DEDUP_STATS: self.handle_dedup_stats,
                    CMD_SEARCH:      self.handle_search,
                }

                handler = dispatch.get(cmd)
                if handler:
                    response = handler(msg, username)
                else:
                    response = error(f"Unknown command: '{cmd}'")

                send_msg(conn, response)

        except Exception as exc:
            self.logger.exception("Unhandled error for client %s: %s", addr, exc)
        finally:
            conn.close()
            self.logger.info("Connection closed: %s", addr)

    # ── Server start ───────────────────────────────────────────────────────────

    def start(self):
        """Bind, listen, and accept connections forever."""
        # Start heartbeat background thread
        hb = threading.Thread(target=self._heartbeat_loop, daemon=True)
        hb.start()

        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((self.host, self.port))
            server.listen(50)
            self.logger.info(
                "StorageNode %s listening on %s:%d  (data_dir=%s)",
                self.node_id, self.host, self.port, self.data_dir,
            )

            while True:
                conn, addr = server.accept()
            self.executor.submit(self.handle_client, conn, addr)


# ── Entry point ────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="DistFS Storage Node")
    parser.add_argument("--node-id", default="node1",     help="Unique node identifier")
    parser.add_argument("--host",    default="127.0.0.1", help="Bind host")
    parser.add_argument("--port",    type=int, default=9001, help="Bind port")
    parser.add_argument("--data-dir", default=None,        help="Directory to store files")
    args = parser.parse_args()

    data_dir = args.data_dir or os.path.join(
        os.path.dirname(__file__), "data", args.node_id
    )

    setup_logging(component=args.node_id)
    node = StorageNode(
        node_id  = args.node_id,
        host     = args.host,
        port     = args.port,
        data_dir = data_dir,
    )
    node.start()


if __name__ == "__main__":
    main()
