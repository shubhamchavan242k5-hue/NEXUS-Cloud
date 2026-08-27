"""
shared/protocol.py
==================
Defines the JSON-based communication protocol used between clients and storage servers.
All messages are newline-delimited JSON strings sent over TCP sockets.

Message format:
  Request:  {"cmd": "COMMAND", "token": "jwt...", "filename": "...", "data": "..."}
  Response: {"status": "OK"|"ERROR", "data": "...", "message": "..."}
"""

import json

# ── Command names ──────────────────────────────────────────────────────────────
CMD_LIST     = "LIST"      # List all files visible to this user
CMD_CREATE   = "CREATE"    # Create a new empty file
CMD_READ     = "READ"      # Read file contents
CMD_WRITE    = "WRITE"     # Overwrite file contents
CMD_APPEND   = "APPEND"    # Append text to a file
CMD_DELETE   = "DELETE"    # Delete a file
CMD_UPLOAD   = "UPLOAD"    # Upload binary/text file content
CMD_DOWNLOAD = "DOWNLOAD"  # Download file content
CMD_PING     = "PING"      # Heartbeat check
CMD_DEDUP_STATS = "DEDUP_STATS"  # Get deduplication statistics
CMD_SEARCH = "SEARCH"  # Full-text content search

# ── Status codes ───────────────────────────────────────────────────────────────
STATUS_OK    = "OK"
STATUS_ERROR = "ERROR"

# ── Network defaults ───────────────────────────────────────────────────────────
DEFAULT_HOST    = "127.0.0.1"
BUFFER_SIZE     = 4096        # Socket read chunk size (bytes)
MAX_MSG_SIZE    = 10_485_760  # 10 MB max message size

# Storage server port assignments (change to real IPs for multi-machine setup)
SERVER_NODES = [
    {"id": "node1", "host": "127.0.0.1", "port": 9001},
    {"id": "node2", "host": "127.0.0.1", "port": 9002},
    {"id": "node3", "host": "127.0.0.1", "port": 9003},
]

# Django backend URL (used by clients for auth and metadata)
DJANGO_BASE_URL = "http://127.0.0.1:8000"


# ── Serialisation helpers ──────────────────────────────────────────────────────

def encode_message(payload: dict) -> bytes:
    """Serialise a dict to UTF-8 JSON terminated with a newline."""
    return (json.dumps(payload) + "\n").encode("utf-8")


def decode_message(raw: bytes) -> dict:
    """Deserialise a UTF-8 JSON byte string (strips trailing newline)."""
    return json.loads(raw.decode("utf-8").strip())


def send_msg(sock, payload: dict):
    """Send a complete JSON message over *sock*."""
    sock.sendall(encode_message(payload))


def recv_msg(sock) -> dict:
    """
    Receive a complete newline-terminated JSON message from *sock*.
    Accumulates chunks until a newline is found, then decodes.
    """
    data = b""
    while True:
        chunk = sock.recv(BUFFER_SIZE)
        if not chunk:
            raise ConnectionError("Socket closed before message complete.")
        data += chunk
        if b"\n" in data:
            break
        if len(data) > MAX_MSG_SIZE:
            raise OverflowError("Incoming message exceeded MAX_MSG_SIZE.")
    return decode_message(data.split(b"\n")[0])


def ok(data=None, message="Success") -> dict:
    """Build a success response dict."""
    return {"status": STATUS_OK, "data": data, "message": message}


def error(message="An error occurred") -> dict:
    """Build an error response dict."""
    return {"status": STATUS_ERROR, "data": None, "message": message}
