#!/usr/bin/env python3
"""
setup.py
=========
One-time project initialisation script.

Run this ONCE after cloning/installing:
    python setup.py

What it does:
  1. Creates required directories
  2. Installs Python dependencies
  3. Runs Django migrations
  4. Creates a Django superuser (interactive)
  5. Seeds the cluster node records in the database
  6. Prints next-steps instructions
"""

import os
import sys
import subprocess


def run(cmd, **kwargs):
    print(f"\n>>> {cmd}")
    result = subprocess.run(cmd, shell=True, **kwargs)
    if result.returncode != 0:
        print(f"ERROR: command failed (exit {result.returncode})")
        sys.exit(result.returncode)


def main():
    root = os.path.dirname(os.path.abspath(__file__))
    os.chdir(root)

    print("=" * 60)
    print("  DistFS – Distributed File System Setup")
    print("=" * 60)

    # 1. Directories
    for d in ["logs", "storage_servers/data/node1",
              "storage_servers/data/node2", "storage_servers/data/node3"]:
        os.makedirs(d, exist_ok=True)
    print("\n✓ Directories created")

    # 2. Install dependencies
    run(f"{sys.executable} -m pip install -r requirements.txt -q")
    print("✓ Dependencies installed")

    # 3. Django migrations
    run(f"{sys.executable} manage.py makemigrations core files cluster dashboard --settings=django_backend.settings", cwd=root)
    run(f"{sys.executable} manage.py migrate --settings=django_backend.settings", cwd=root)
    print("✓ Database migrated")

    # 4. Superuser
    print("\nCreate a Django superuser (for admin panel access):")
    subprocess.run(
        f"{sys.executable} manage.py createsuperuser --settings=django_backend.settings",
        shell=True,
    )

    print("\n" + "=" * 60)
    print("  SETUP COMPLETE")
    print("=" * 60)
    print("""
Next steps – open 4 terminals:

  Terminal 1 – Django backend:
    python manage.py runserver 8000

  Terminal 2 – Storage Node 1:
    python storage_servers/storage_node.py --node-id node1 --port 9001

  Terminal 3 – Storage Node 2:
    python storage_servers/storage_node.py --node-id node2 --port 9002

  Terminal 4 – Storage Node 3:
    python storage_servers/storage_node.py --node-id node3 --port 9003

  Then start a client:
    python client/client.py

  Dashboard: http://127.0.0.1:8000/
  Admin:     http://127.0.0.1:8000/admin/

  Seed node records (run once after Django starts):
    curl -X POST http://127.0.0.1:8000/api/v1/cluster/seed/ \\
         -H "Authorization: Bearer <admin_token>"
""")


if __name__ == "__main__":
    main()
