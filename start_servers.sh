#!/bin/bash
# start_servers.sh
# ==================
# Starts all three storage nodes in the background.
# Logs go to logs/node{1,2,3}.log
#
# Usage:  bash start_servers.sh
# Stop:   bash stop_servers.sh  (or kill the PIDs printed below)

set -e
ROOT="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$ROOT/logs"

echo "Starting storage nodes..."

python "$ROOT/storage_servers/storage_node.py" \
    --node-id node1 --port 9001 \
    >> "$ROOT/logs/node1.log" 2>&1 &
echo "  node1 PID=$! (port 9001)"

python "$ROOT/storage_servers/storage_node.py" \
    --node-id node2 --port 9002 \
    >> "$ROOT/logs/node2.log" 2>&1 &
echo "  node2 PID=$! (port 9002)"

python "$ROOT/storage_servers/storage_node.py" \
    --node-id node3 --port 9003 \
    >> "$ROOT/logs/node3.log" 2>&1 &
echo "  node3 PID=$! (port 9003)"

echo ""
echo "All nodes started. Logs: logs/node*.log"
echo "Start Django: python manage.py runserver 8000"
echo "Start client: python client/client.py"
