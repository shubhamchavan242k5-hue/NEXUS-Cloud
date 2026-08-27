"""
storage_servers/storage_node.py
================================
A multithreaded TCP storage server.
"""

import argparse
import os
import sys
import socket
import threading
import time
import logging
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
HEARTBEAT_INTERVAL = 30   
NODE_SECRET        = "internal-node-secret-change-me"  


class StorageNode:
    def __init__(self, node_id: str, host: str, port: int, data_dir: str):
        self.node_id  = node_id
        self.host     = host
        self.port     = port
        self.data_dir = data_dir   

        self._file_locks: dict[str, threading.RLock] = {}
        self._locks_mutex = threading.Lock()

        self.logger = logging.getLogger(f"node.{node_id}")
        os.makedirs(data_dir, exist_ok=True)

    # ── Database Metadata Sync ────────────────────────────────────────────────
    def _update_db_metadata(self, username, filename, size, action="write"):
        """Django Registry ko inform karo taaki dashboard par data dikhe."""
        try:
            payload = {
                "username": username,
                "filename": filename,
                "size": size,
                "action": action,
                "primary_node": self.node_id
            }
            requests.post(f"{DJANGO_BASE_URL}/api/v1/files/register/", json=payload, timeout=2)
            self.logger.debug(f"DB Metadata updated for {filename} ({action})")
        except Exception as e:
            self.logger.warning(f"Database update failed for {filename}: {e}")

    # ── File-lock helper ───────────────────────────────────────────────────────
    def _get_lock(self, path: str) -> threading.RLock:
        with self._locks_mutex:
            if path not in self._file_locks:
                self._file_locks[path] = threading.RLock()
            return self._file_locks[path]

    # ── Path helpers ───────────────────────────────────────────────────────────
    def _user_dir(self, username: str) -> str:
        d = os.path.join(self.data_dir, username)
        os.makedirs(d, exist_ok=True)
        return d

    def _file_path(self, username: str, filename: str) -> str:
        safe_name = os.path.basename(filename)
        return os.path.join(self._user_dir(username), safe_name)

    # ── Command handlers ───────────────────────────────────────────────────────
    def handle_ping(self, _msg, _username):
        return ok(message=f"PONG from {self.node_id}")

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
        if not filename: return error("filename required")
        path = self._file_path(username, filename)
        if os.path.exists(path): return error(f"File '{filename}' already exists.")
        
        with self._get_lock(path):
            with open(path, "wb") as f:
                f.write(b"")
        
        self._update_db_metadata(username, filename, 0, action="write")
        self.logger.info("CREATE %s/%s", username, filename)
        return ok(message=f"File '{filename}' created.")

    def handle_read(self, msg, username):
        filename = msg.get("filename", "")
        path     = self._file_path(username, filename)
        if not os.path.exists(path): return error(f"File '{filename}' not found.")
        
        with self._get_lock(path):
            with open(path, "rb") as f:
                raw = f.read()
        try:
            content = decrypt(raw).decode("utf-8")
        except Exception:
            content = raw.decode("utf-8", errors="replace")
        return ok(data=content)

    def handle_write(self, msg, username):
        filename = msg.get("filename", "")
        content  = msg.get("data", "")
        path     = self._file_path(username, filename)
        
        raw      = encrypt(content.encode("utf-8"))
        with self._get_lock(path):
            with open(path, "wb") as f:
                f.write(raw)
        
        # 1. Update Registry DB
        self._update_db_metadata(username, filename, len(raw), action="write")
        
        # 2. Replicate asynchronously
        threading.Thread(target=self._replicate, args=(username, filename, content), daemon=True).start()
        
        self.logger.info("WRITE %s/%s (%d bytes)", username, filename, len(raw))
        return ok(message=f"'{filename}' written successfully.")

    def handle_append(self, msg, username):
        filename = msg.get("filename", "")
        append_data = msg.get("data", "")
        path = self._file_path(username, filename)
        if not os.path.exists(path): return error("File not found.")
        
        with self._get_lock(path):
            with open(path, "rb") as f:
                existing_raw = f.read()
            try:
                existing = decrypt(existing_raw).decode("utf-8")
            except Exception:
                existing = existing_raw.decode("utf-8", errors="replace")
            
            new_content = existing + append_data
            new_raw = encrypt(new_content.encode("utf-8"))
            with open(path, "wb") as f:
                f.write(new_raw)
        
        self._update_db_metadata(username, filename, len(new_raw), action="write")
        threading.Thread(target=self._replicate, args=(username, filename, new_content), daemon=True).start()
        return ok(message=f"Appended to '{filename}'.")

    def handle_delete(self, msg, username):
        filename = msg.get("filename", "")
        path     = self._file_path(username, filename)
        if not os.path.exists(path): return error("File not found.")
        
        with self._get_lock(path):
            if os.path.exists(path):
                os.remove(path)
        
        self._update_db_metadata(username, filename, 0, action="delete")
        self.logger.info("DELETE %s/%s", username, filename)
        return ok(message=f"'{filename}' deleted.")

    def handle_upload(self, msg, username):
        return self.handle_write(msg, username)

    def handle_download(self, msg, username):
        result = self.handle_read(msg, username)
        if result["status"] == "OK":
            token = msg.get("token", "")
            threading.Thread(target=self._log_download, args=(token, msg.get("filename", ""), username), daemon=True).start()
        return result

    # ── Replication ────────────────────────────────────────────────────────────
    def _replicate(self, username: str, filename: str, content: str):
        for node_cfg in SERVER_NODES:
            if node_cfg["id"] == self.node_id: continue
            try:
                with socket.create_connection((node_cfg["host"], node_cfg["port"]), timeout=5) as s:
                    send_msg(s, {
                        "cmd":      CMD_WRITE,
                        "token":    "__INTERNAL_REPLICATION__",
                        "username": username,
                        "filename": filename,
                        "data":     content,
                    })
                    recv_msg(s)
            except Exception as exc:
                self.logger.warning("Could not replicate to %s: %s", node_cfg["id"], exc)

    # ── Django API helpers ─────────────────────────────────────────────────────
    def _log_download(self, token: str, filename: str, username: str):
        try:
            requests.post(
                f"{DJANGO_BASE_URL}/api/v1/files/log-download/",
                json={"filename": filename, "node_used": self.node_id},
                headers={"Authorization": f"Bearer {token}"},
                timeout=5,
            )
        except Exception: pass

    # storage_servers/storage_node.py ke andar is function ko replace karein

def _heartbeat_loop(self):
    while True:
        try:
            # Files gino
            count = 0
            if os.path.exists(self.data_dir):
                for u in os.listdir(self.data_dir):
                    u_path = os.path.join(self.data_dir, u)
                    if os.path.isdir(u_path):
                        count += len(os.listdir(u_path))

            # Django ko POST request bhejo
            url = f"{DJANGO_BASE_URL}/api/v1/cluster/heartbeat/"
            payload = {
                "node_id": self.node_id,
                "host": self.host,
                "port": self.port,
                "file_count": count,
            }
            headers = {"X-Node-Secret": NODE_SECRET}
            
            resp = requests.post(url, json=payload, headers=headers, timeout=5)
            
            if resp.status_code == 200:
                print(f"[SUCCESS] Heartbeat sent to Django. Node: {self.node_id}")
            else:
                print(f"[ERROR] Heartbeat failed! Status: {resp.status_code}, Response: {resp.text}")

        except Exception as exc:
            print(f"[CRITICAL] Cannot connect to Django at {DJANGO_BASE_URL}. Error: {exc}")
            
        time.sleep(HEARTBEAT_INTERVAL)

    def _validate_token(self, token: str) -> str | None:
        if token == "__INTERNAL_REPLICATION__": return "__INTERNAL__"
        try:
            resp = requests.get(f"{DJANGO_BASE_URL}/api/v1/auth/me/", headers={"Authorization": f"Bearer {token}"}, timeout=5)
            if resp.status_code == 200: return resp.json().get("username")
        except Exception: pass
        return None

    def handle_client(self, conn: socket.socket, addr):
        self.logger.info("New connection from %s", addr)
        try:
            while True:
                try:
                    msg = recv_msg(conn)
                except: break

                cmd = msg.get("cmd", "").upper()
                token = msg.get("token", "")
                
                if token == "__INTERNAL_REPLICATION__":
                    username = msg.get("username", "")
                else:
                    username = self._validate_token(token)
                    if not username:
                        send_msg(conn, error("Invalid or expired token."))
                        continue

                dispatch = {
                    CMD_PING:     self.handle_ping,
                    CMD_LIST:     self.handle_list,
                    CMD_CREATE:   self.handle_create,
                    CMD_READ:     self.handle_read,
                    CMD_WRITE:    self.handle_write,
                    CMD_APPEND:   self.handle_append,
                    CMD_DELETE:   self.handle_delete,
                    CMD_UPLOAD:   self.handle_upload,
                    CMD_DOWNLOAD: self.handle_download,
                }
                handler = dispatch.get(cmd)
                response = handler(msg, username) if handler else error(f"Unknown: {cmd}")
                send_msg(conn, response)
        finally:
            conn.close()

    def start(self):
        threading.Thread(target=self._heartbeat_loop, daemon=True).start()
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as server:
            server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            server.bind((self.host, self.port))
            server.listen(50)
            self.logger.info("Node %s online on %d", self.node_id, self.port)
            while True:
                conn, addr = server.accept()
                threading.Thread(target=self.handle_client, args=(conn, addr), daemon=True).start()

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--node-id", default="node1")
    parser.add_argument("--port", type=int, default=9001)
    args = parser.parse_args()
    
    setup_logging(component=args.node_id)
    node = StorageNode(node_id=args.node_id, host="127.0.0.1", port=args.port, 
                       data_dir=os.path.join(os.path.dirname(__file__), "data", args.node_id))
    node.start()

if __name__ == "__main__":
    main()