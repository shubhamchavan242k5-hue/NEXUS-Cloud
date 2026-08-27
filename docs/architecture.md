# DistFS Architecture Explanation

## Overview

DistFS implements a simplified version of a distributed file system — the kind of system
that powers Google Drive, Dropbox, and HDFS. The design separates concerns into three layers:

```
┌─────────────┐     HTTP/JSON      ┌──────────────────┐
│   CLIENT    │◄──────────────────►│  DJANGO BACKEND  │
│  (client.py)│                    │  (metadata, auth) │
│             │     TCP/JSON       └──────────────────┘
│             │◄──────────────────►┌──────────────────┐
│             │                    │   STORAGE NODE 1  │
│             │                    │  (port 9001)       │
│             │                    └──────────────────┘
│             │                    ┌──────────────────┐
│             │                    │   STORAGE NODE 2  │
│             │                    │  (port 9002)       │
│             │                    └──────────────────┘
│             │                    ┌──────────────────┐
│             │                    │   STORAGE NODE 3  │
│             │                    │  (port 9003)       │
└─────────────┘                    └──────────────────┘
                                          ▲ ▲ ▲
                                    replication (TCP)
```

---

## Layer 1 – Django Backend (Port 8000)

**Responsibility:** Identity, metadata, monitoring. Does NOT store file content.

### What it stores
- User accounts (Django's built-in `User` model)
- `FileMetadata` – which node holds each file, its size, version, encryption flag
- `StorageNode` – last-known status and heartbeat timestamp for each node
- `DownloadLog` – audit trail of every download

### Why Django?
Django gives us authentication, an ORM, admin UI, and REST framework with minimal
boilerplate. For a real-world system, this metadata layer would be a distributed
key-value store (like etcd or ZooKeeper), but Django is perfect for a project.

---

## Layer 2 – Storage Nodes (Ports 9001–9003)

**Responsibility:** Store and serve actual file bytes. Replicate to peers.

### Protocol
All communication uses newline-delimited JSON over TCP:

```
Client → Node:  {"cmd": "READ", "token": "eyJ...", "filename": "hello.txt"}\n
Node → Client:  {"status": "OK", "data": "Hello World!", "message": "Success"}\n
```

### Thread Model (thread-per-connection)
```
Main thread
    └── accept() → new thread for each client
            └── handle_client()
                    └── recv_msg() → dispatch → send_msg()
```

Each client gets its own thread. This is simple and works well for <1000 concurrent
clients. For massive scale, you'd use async I/O (asyncio).

### File Locking
Each file path has an associated `threading.RLock`. Before any read or write, the
thread acquires the lock:

```python
with self._get_lock(path):
    # safe to read/write
```

This prevents the classic "last-write-wins" race condition where two concurrent writers
corrupt a file.

### Replication
After every WRITE or APPEND, a background thread connects to every other node and
sends the updated content via an internal WRITE command (with a special internal token
that bypasses JWT validation). Replication is:
- **Asynchronous** – the client gets a response immediately
- **Best-effort** – if a node is offline, replication is skipped (not retried in this
  version; production systems would use a message queue)
- **Full-content** – the entire file is replicated (not just the diff)

### Heartbeat
Every 30 seconds, each node POSTs to `/api/v1/cluster/heartbeat/` with its node_id
and current file count. Django updates the `StorageNode` record. The dashboard uses
this to show which nodes are online.

---

## Layer 3 – Client (CLI)

**Responsibility:** User interaction. Routes commands to the right layer.

### Authentication Flow
```
1. User types username/password
2. Client POSTs to Django /api/v1/auth/login/
3. Django returns { access_token, refresh_token }
4. All subsequent socket messages include { token: access_token }
5. Storage node calls Django /api/v1/auth/me/ to validate token
6. If token expired, client uses refresh_token to get a new access_token
```

### Transparent Node Selection
The client doesn't need to know which node holds a specific file. Because all nodes
replicate to each other, any node can serve any file. The client picks the first
available node and sticks with it until disconnection.

### Fault Tolerance
```python
def _ensure_connected(self):
    # 1. Try a PING on current socket
    # 2. If it fails, try current node again
    # 3. If still fails, try other nodes in order
    # 4. Update self.current_node to whoever responds
```

---

## Data Flow: File Upload

```
Client                    Node 1                Django             Node 2, 3
  │                         │                     │                    │
  │──UPLOAD hello.txt──────►│                     │                    │
  │                         │── validate token ──►│                    │
  │                         │◄── { username }─────│                    │
  │                         │                     │                    │
  │                         │ write encrypted bytes to disk            │
  │                         │                     │                    │
  │                         │─────────────────────────── WRITE ───────►│
  │                         │  (background thread, don't wait)         │
  │                         │                     │                    │
  │◄── OK ─────────────────│                     │                    │
```

---

## File Storage Layout

```
storage_servers/data/
├── node1/
│   ├── alice/
│   │   ├── hello.txt      (possibly AES-GCM encrypted bytes)
│   │   └── code.py
│   └── bob/
│       └── notes.txt
├── node2/                  (mirrors node1 via replication)
└── node3/
```

Files are stored per-user to provide basic namespace isolation. In a real system,
there would be a block-level storage format (like HDFS blocks).

---

## Security Model

### Token Validation
Every command sent to a storage node includes the user's JWT. The node validates
it by calling Django's `/api/v1/auth/me/` endpoint. This means:
- No session state on storage nodes
- Token revocation works immediately (next command will fail)

### Encryption
If `STORAGE_ENCRYPTION_KEY` is set:
- Content is encrypted with AES-256-GCM before writing to disk
- A random 12-byte nonce is prepended to each encrypted blob
- Without the key, the file bytes are meaningless

### Internal Replication Secret
Node-to-node replication uses a shared secret token (`__INTERNAL_REPLICATION__`)
that bypasses JWT validation. In production, use mutual TLS or a separate auth
mechanism for inter-node communication.

---

## Limitations vs Real Systems

| Feature | DistFS | Real Systems (HDFS, GFS) |
|---------|--------|--------------------------|
| Replication | Full file copy | Block-level chunked replication |
| Fault tolerance | Client reconnects | Automatic leader election |
| Consistency | Eventual | Configurable (strong/eventual) |
| Scale | ~100s of clients | Millions of files/clients |
| Metadata | Django DB | Dedicated namenode / etcd |
| Concurrency model | thread-per-client | Async I/O / event loop |

These limitations are intentional – the goal is clarity and learnability.
