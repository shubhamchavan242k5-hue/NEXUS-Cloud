from rest_framework import permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from .models import StorageNode
from django.conf import settings
import datetime

class ClusterStatusView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def get(self, request):
        nodes = StorageNode.objects.all()
        data = []
        for n in nodes:
            data.append({
                "node_id": n.node_id,
                "host": n.host,
                "port": n.port,
                "status": n.status, # Property call
                "last_seen": n.last_seen,
                "file_count": n.file_count,
            })
        return Response({"nodes": data})

class HeartbeatView(APIView):
    permission_classes = [permissions.AllowAny]
    NODE_SECRET = "internal-node-secret-change-me"

    def post(self, request):
        secret = request.headers.get("X-Node-Secret", "")
        if secret != self.NODE_SECRET:
            return Response({"detail": "Forbidden."}, status=status.HTTP_403_FORBIDDEN)

        node_id = request.data.get("node_id")
        if not node_id:
            return Response({"detail": "node_id required."}, status=400)

        # Update or Create node record
        node, _ = StorageNode.objects.update_or_create(
            node_id=node_id,
            defaults={
                "host": request.data.get("host", "127.0.0.1"),
                "port": request.data.get("port", 0),
                "file_count": request.data.get("file_count", 0),
                "last_seen": datetime.datetime.now() # Force update current time
            }
        )
        return Response({"detail": "heartbeat received", "status": node.status})

class SeedNodesView(APIView):
    permission_classes = [permissions.IsAdminUser]
    def post(self, request):
        created = 0
        for cfg in settings.STORAGE_NODES:
            _, is_new = StorageNode.objects.get_or_create(
                node_id=cfg["id"],
                defaults={"host": cfg["host"], "port": cfg["port"]},
            )
            if is_new: created += 1
        return Response({"detail": f"{created} node(s) seeded."})