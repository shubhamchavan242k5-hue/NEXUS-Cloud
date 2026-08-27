# DistFS – Distributed File System

A fully functional distributed file system simulation built with Python 3, Django, Django REST Framework, TCP sockets, and multithreading. Designed as a **Final Year Project** / portfolio piece that demonstrates real distributed systems concepts.

---

## 📐 Architecture

```
┌──────────────────────────────────────────────────────────┐
│                     CLIENT (CLI)                         │
│   Authenticates via Django REST API (JWT)                │
│   Sends file commands over TCP to storage nodes          │
└────────────┬──────────────────────────────────┬──────────┘
             │ HTTP (auth / metadata / logs)     │ TCP (file ops)
             ▼                                   ▼
┌─────────────────────────┐   ┌────────────────────────────────────┐
│   DJANGO BACKEND        │   │       STORAGE CLUSTER              │
│                         │   │                                    │
│  • User registration    │   │  ┌──────────┐  ┌──────────┐       │
│  • JWT authentication   │◄──┤  │  Node 1  │  │  Node 2  │  ...  │
│  • File metadata store  │   │  │  :9001   │  │  :9002   │       │
│  • Cluster heartbeats   │   │  └──────────┘  └──────────┘       │
│  • Download audit log   │   │       ▲  replication  ▲           │
│  • HTML Dashboard       │   │       └──────────────-─┘           │
└─────────────────────────┘   └────────────────────────────────────┘
         │
         ▼ SQLite / PostgreSQL
    [ File Metadata DB ]
    [ User Accounts    ]
    [ Download History ]
```

### Key Design Decisions

| Component | Technology | Why |
|-----------|-----------|-----|
| Backend API | Django + DRF | Rapid auth, admin, ORM |
| Authentication | JWT (simplejwt) | Stateless, works with sockets |
| File storage | Raw TCP sockets | Demonstrates networking fundamentals |
| Concurrency | `threading` | Thread-per-client model, simple to understand |
| File locking | `threading.RLock` | Prevents concurrent write corruption |
| Replication | Background threads | Non-blocking writes |
| Encryption | AES-256-GCM | Industry-standard authenticated encryption |
| Metadata store | SQLite | Zero-config, portable |

---

## 📁 Project Structure

```
distributed_fs/
├── manage.py                        # Django entry point
├── setup.py                         # One-time project setup
├── requirements.txt
├── start_servers.sh                 # Start all 3 nodes (Linux/Mac)
│
├── django_backend/                  # Django project
│   ├── settings.py
│   ├── urls.py
│   ├── wsgi.py
│   ├── core/                        # Auth app (register, login, JWT)
│   │   ├── serializers.py
│   │   ├── views.py
│   │   └── urls.py
│   ├── files/                       # File metadata app
│   │   ├── models.py                # FileMetadata, DownloadLog
│   │   ├── serializers.py
│   │   ├── views.py
│   │   └── urls.py
│   ├── cluster/                     # Storage node management
│   │   ├── models.py                # StorageNode (heartbeat tracking)
│   │   ├── views.py
│   │   └── urls.py
│   └── dashboard/                   # HTML dashboard
│       ├── views.py
│       ├── urls.py
│       └── templates/dashboard/index.html
│
├── storage_servers/                 # Storage node servers
│   ├── storage_node.py              # TCP server (the main storage engine)
│   └── data/                        # File storage (auto-created)
│       ├── node1/
│       ├── node2/
│       └── node3/
│
├── client/                          # CLI client
│   └── client.py
│
├── shared/                          # Shared utilities
│   ├── protocol.py                  # JSON message protocol, constants
│   ├── encryption.py                # AES-256-GCM encrypt/decrypt
│   └── logger.py                    # Centralised logging setup
│
├── logs/                            # Auto-created log files
└── docs/
    └── architecture.md
```

---

## 🚀 Quick Start

### Prerequisites
- Python 3.11+
- pip

### 1. Clone & Install

```bash
git clone https://github.com/yourname/distributed-fs.git
cd distributed_fs
python setup.py
```

`setup.py` will install dependencies, run migrations, and create a superuser.

### 2. Start the Django Backend

```bash
# Terminal 1
python manage.py runserver 8000
```

Visit `http://127.0.0.1:8000/` for the dashboard.

### 3. Start the 3 Storage Nodes

```bash
# Terminal 2
python storage_servers/storage_node.py --node-id node1 --port 9001

# Terminal 3
python storage_servers/storage_node.py --node-id node2 --port 9002

# Terminal 4
python storage_servers/storage_node.py --node-id node3 --port 9003
```

Or use the convenience script:
```bash
bash start_servers.sh
```

### 4. Seed Cluster Nodes (once)

After Django starts, register the node records:

```bash
# Get admin token first
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login/ \
  -H "Content-Type: application/json" \
  -d '{"username":"admin","password":"yourpassword"}' | python3 -c "import sys,json; print(json.load(sys.stdin)['tokens']['access'])")

curl -X POST http://127.0.0.1:8000/api/v1/cluster/seed/ \
  -H "Authorization: Bearer $TOKEN"
```

### 5. Start a Client

```bash
# Terminal 5 (or more)
python client/client.py
```

---

## 💻 CLI Commands

Once logged in:

```
LIST                        List all your files
CREATE hello.txt            Create an empty file
READ hello.txt              Display file content
WRITE hello.txt             Overwrite (prompts for content)
APPEND hello.txt            Append to file (prompts for content)
DELETE hello.txt            Delete a file
UPLOAD /path/to/file.py     Upload a local file
DOWNLOAD hello.txt /tmp/    Download to local path
STATUS                      Show cluster node status
SWITCH node2                Connect to a specific node
HELP                        Show all commands
EXIT                        Quit
```

---

## 🔌 REST API Reference

### Authentication

| Method | Endpoint | Description |
|--------|----------|-------------|
| POST | `/api/v1/auth/register/` | Register new user |
| POST | `/api/v1/auth/login/` | Login, get JWT tokens |
| GET | `/api/v1/auth/me/` | Get current user profile |
| POST | `/api/v1/auth/token/refresh/` | Refresh access token |

### Files

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/files/` | List user's file metadata |
| GET | `/api/v1/files/<filename>/` | Get one file's metadata |
| POST | `/api/v1/files/register/` | Register file (called by nodes) |
| DELETE | `/api/v1/files/<filename>/` | Delete metadata |
| POST | `/api/v1/files/log-download/` | Log a download event |
| GET | `/api/v1/files/downloads/` | Download audit history |

### Cluster

| Method | Endpoint | Description |
|--------|----------|-------------|
| GET | `/api/v1/cluster/status/` | Get all node statuses |
| POST | `/api/v1/cluster/heartbeat/` | Node heartbeat (internal) |
| POST | `/api/v1/cluster/seed/` | Seed node records (admin) |

---

## 🔒 Security Features

### JWT Authentication
- All API endpoints require a Bearer token
- Tokens expire in 8 hours (configurable in `settings.py`)
- Refresh tokens valid for 7 days
- Storage nodes validate every command by calling Django's `/api/v1/auth/me/`

### AES-256-GCM Encryption (optional)
Generate an encryption key and set it as an environment variable:

```bash
python3 -c "from shared.encryption import generate_key_b64; print(generate_key_b64())"
# → outputs something like: abc123...

export STORAGE_ENCRYPTION_KEY="abc123..."
```

All files will now be encrypted at rest. The same key must be set on all nodes.

### Path Traversal Prevention
The server uses `os.path.basename()` on all filenames before constructing paths, preventing `../../etc/passwd`-style attacks.

---

## ⚙️ Distributed Systems Concepts Demonstrated

| Concept | Where |
|---------|-------|
| Replication | `storage_node.py` → `_replicate()` – copies file to all other nodes after every write |
| Fault tolerance | `client.py` → `_ensure_connected()` – auto-reconnects to any available node |
| Heartbeat monitoring | `storage_node.py` → `_heartbeat_loop()` + `cluster/views.py` |
| Thread-safe access | `storage_node.py` → `_get_lock()` – per-file `RLock` |
| Metadata separation | Django stores metadata; nodes store actual file bytes |
| Transparent routing | Client doesn't need to know which node holds a file (all nodes have all files via replication) |
| Audit logging | `DownloadLog` model + `log-download` API |
| Versioning | `FileMetadata.version` incremented on each write |

---

## 🐳 Docker Support (Optional)

Create a `docker-compose.yml`:

```yaml
version: "3.9"
services:
  django:
    build: .
    command: python manage.py runserver 0.0.0.0:8000
    ports: ["8000:8000"]
    volumes: [".:/app"]

  node1:
    build: .
    command: python storage_servers/storage_node.py --node-id node1 --host 0.0.0.0 --port 9001
    ports: ["9001:9001"]
    volumes: ["./storage_servers/data:/app/storage_servers/data"]
    environment:
      - DJANGO_BASE_URL=http://django:8000

  node2:
    build: .
    command: python storage_servers/storage_node.py --node-id node2 --host 0.0.0.0 --port 9002
    ports: ["9002:9002"]
    volumes: ["./storage_servers/data:/app/storage_servers/data"]
    environment:
      - DJANGO_BASE_URL=http://django:8000

  node3:
    build: .
    command: python storage_servers/storage_node.py --node-id node3 --host 0.0.0.0 --port 9003
    ports: ["9003:9003"]
    volumes: ["./storage_servers/data:/app/storage_servers/data"]
    environment:
      - DJANGO_BASE_URL=http://django:8000
```

---

## 🌐 Running on Multiple Machines

Edit `shared/protocol.py`:

```python
SERVER_NODES = [
    {"id": "node1", "host": "192.168.1.10", "port": 9001},
    {"id": "node2", "host": "192.168.1.11", "port": 9002},
    {"id": "node3", "host": "192.168.1.12", "port": 9003},
]
DJANGO_BASE_URL = "http://192.168.1.5:8000"
```

Update `django_backend/settings.py`:
```python
ALLOWED_HOSTS = ["192.168.1.5", "localhost"]
```

Make sure firewall rules allow TCP on ports 8000, 9001, 9002, 9003.

---

## 📊 Dashboard

Visit `http://127.0.0.1:8000/` to see:
- All registered users and their file counts
- Storage node status (online/offline + last heartbeat)
- Complete file registry with replication status
- Download audit history

Django admin at `http://127.0.0.1:8000/admin/` for full database access.

---

## 🧪 Testing

```bash
# Create a test user via API
curl -X POST http://127.0.0.1:8000/api/v1/auth/register/ \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","email":"alice@example.com","password":"pass1234","password2":"pass1234"}'

# Check cluster status
curl http://127.0.0.1:8000/api/v1/cluster/status/ \
  -H "Authorization: Bearer <token>"
```

---

## 📚 Learning Resources

- [Python socket programming](https://docs.python.org/3/library/socket.html)
- [Python threading](https://docs.python.org/3/library/threading.html)
- [Django REST Framework](https://www.django-rest-framework.org/)
- [JWT](https://jwt.io/introduction)
- [AES-GCM encryption](https://pycryptodome.readthedocs.io/)
- [Distributed Systems – Kleppmann](https://dataintensive.net/)

---

## 📝 License

MIT – free to use for educational and portfolio purposes.
