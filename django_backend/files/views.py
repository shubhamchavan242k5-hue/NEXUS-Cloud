import os, socket
from django.shortcuts import render
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from django.contrib.auth.models import User

from rest_framework import generics, permissions, status
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated, AllowAny
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import FileMetadata, DownloadLog, FileVersion, FileEvent
from .serializers import FileMetadataSerializer, DownloadLogSerializer
from shared.protocol import send_msg, recv_msg, CMD_WRITE

# =========================================================
# 1. Web Upload View (With Quota Check)
# =========================================================
# django_backend/files/views.py (upload_file function update)

import os, socket
from django.shortcuts import render
from django.conf import settings
from django.core.files.storage import FileSystemStorage
from rest_framework.response import Response
from rest_framework.decorators import api_view, permission_classes, authentication_classes
from rest_framework.permissions import IsAuthenticated
from rest_framework.authentication import SessionAuthentication
from rest_framework_simplejwt.authentication import JWTAuthentication

from .models import FileMetadata
from shared.protocol import send_msg, CMD_WRITE

@api_view(['GET', 'POST'])
@authentication_classes([SessionAuthentication, JWTAuthentication])
@permission_classes([IsAuthenticated])
def upload_file(request):
    if request.method == "GET":
        return render(request, "upload.html")

    files = request.FILES.getlist('files')
    if not files:
        files = [request.FILES.get('file')] if request.FILES.get('file') else []

    for f in files:
        # 1. Local Backup
        path = os.path.join(settings.MEDIA_ROOT, 'backups', request.user.username)
        os.makedirs(path, exist_ok=True)
        fs = FileSystemStorage(location=path)
        filename = fs.save(f.name, f)

        # 2. Smart Node Discovery: Konsa node online hai?
        f.seek(0)
        content = f.read().decode('utf-8', errors='ignore')
        assigned_node = "local_only"

        for node_cfg in settings.STORAGE_NODES:
            try:
                # Sirf Online Node se connect karo (e.g. Node 3)
                with socket.create_connection((node_cfg['host'], node_cfg['port']), timeout=0.5) as s:
                    send_msg(s, {
                        "cmd": CMD_WRITE, "token": "__INTERNAL_REPLICATION__",
                        "username": request.user.username, "filename": f.name, "data": content
                    })
                    assigned_node = node_cfg['id'] # Agar Node 3 online hai, toh ye Node 3 ho jayega
                    break # Ek node mil gaya, ab aage check ki zarurat nahi
            except:
                continue

        # 3. Database Update with Node Info
        FileMetadata.objects.update_or_create(
            owner=request.user, filename=filename,
            defaults={"size_bytes": f.size, "primary_node": assigned_node, "version": 1}
        )

    return Response({"status": "success", "message": f"Stored on {assigned_node}"})

# =========================================================
# 2. Register File View (Nodes ke liye - YE MISSING THA)
# =========================================================
class RegisterFileView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        data = request.data
        username = data.get("username")
        filename = data.get("filename")
        if not filename or not username:
            return Response({"detail": "Missing data"}, status=400)

        try:
            user = User.objects.get(username=username)
            obj, created = FileMetadata.objects.update_or_create(
                owner=user, filename=filename,
                defaults={"size_bytes": data.get("size", 0), "primary_node": "node1"}
            )
            if not created:
                obj.version += 1
                obj.save()
            return Response({"status": "ok"})
        except:
            return Response({"status": "error"}, status=404)

# =========================================================
# 3. Baaki API Views
# =========================================================
class FileListView(generics.ListAPIView):
    serializer_class = FileMetadataSerializer
    permission_classes = [IsAuthenticated]
    def get_queryset(self):
        return FileMetadata.objects.filter(owner=self.request.user)

class FileDetailView(generics.RetrieveUpdateDestroyAPIView):
    serializer_class = FileMetadataSerializer
    permission_classes = [IsAuthenticated]
    lookup_field = "filename"
    def get_queryset(self):
        return FileMetadata.objects.filter(owner=self.request.user)

class LogDownloadView(APIView):
    permission_classes = [IsAuthenticated]
    def post(self, request):
        return Response({"detail": "logged"})


# =========================================================
# 6. Full-Text Content Search
# =========================================================
class FileSearchView(APIView):
    """Search files by name and content across storage nodes."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        query = request.query_params.get('q', '').strip()
        if not query:
            return Response({"detail": "Provide a search query (?q=...)."}, status=400)

        # Search by filename first
        filename_matches = FileMetadata.objects.filter(
            owner=request.user,
            filename__icontains=query
        ).values('filename', 'size_bytes', 'primary_node', 'version', 'last_updated')

        results = []
        for f in filename_matches:
            results.append({
                "filename": f['filename'],
                "size_bytes": f['size_bytes'],
                "primary_node": f['primary_node'],
                "version": f['version'],
                "last_updated": f['last_updated'],
                "match_type": "filename",
                "snippet": None,
            })

        # Also search file contents by connecting to a storage node
        for node_cfg in settings.STORAGE_NODES:
            try:
                with socket.create_connection((node_cfg['host'], node_cfg['port']), timeout=2) as s:
                    send_msg(s, {
                        "cmd": "SEARCH",
                        "token": "__INTERNAL_REPLICATION__",
                        "username": request.user.username,
                        "query": query,
                    })
                    resp = recv_msg(s)
                    if resp.get('status') == 'OK' and resp.get('data'):
                        for item in resp['data']:
                            # Avoid duplicates from filename search
                            if not any(r['filename'] == item['filename'] for r in results):
                                results.append({
                                    "filename": item['filename'],
                                    "size_bytes": item.get('size', 0),
                                    "primary_node": node_cfg['id'],
                                    "version": 1,
                                    "last_updated": None,
                                    "match_type": "content",
                                    "snippet": item.get('snippet', ''),
                                })
                break  # Only need one node for content search
            except Exception:
                continue

        return Response({
            "query": query,
            "total_results": len(results),
            "results": results,
        })


class RegisterVersionView(APIView):
    """Called by storage nodes to register a version snapshot."""
    permission_classes = [AllowAny]

    def post(self, request):
        data = request.data
        username = data.get('username')
        filename = data.get('filename')
        version_number = data.get('version_number')
        if not all([username, filename, version_number]):
            return Response({"detail": "Missing required fields."}, status=400)

        try:
            user = User.objects.get(username=username)
            file_meta = FileMetadata.objects.get(owner=user, filename=filename)
            FileVersion.objects.create(
                file_metadata=file_meta,
                version_number=version_number,
                size_bytes=data.get('size_bytes', 0),
                content_hash=data.get('content_hash', ''),
                stored_path=data.get('stored_path', ''),
                change_summary=data.get('change_summary', ''),
            )
            return Response({"status": "ok"})
        except (User.DoesNotExist, FileMetadata.DoesNotExist):
            return Response({"status": "error"}, status=404)


# =========================================================
# 4. File Versioning Views
# =========================================================
class VersionListView(APIView):
    """List all versions of a file."""
    permission_classes = [IsAuthenticated]

    def get(self, request, filename):
        try:
            file_meta = FileMetadata.objects.get(owner=request.user, filename=filename)
        except FileMetadata.DoesNotExist:
            return Response({"detail": "File not found."}, status=404)

        versions = file_meta.versions.all().values(
            'version_number', 'size_bytes', 'content_hash', 'created_at', 'change_summary'
        )
        return Response({
            "filename": filename,
            "current_version": file_meta.version,
            "versions": list(versions)
        })


class VersionRestoreView(APIView):
    """Restore a file to a previous version."""
    permission_classes = [IsAuthenticated]

    def post(self, request, filename, version_number):
        try:
            file_meta = FileMetadata.objects.get(owner=request.user, filename=filename)
        except FileMetadata.DoesNotExist:
            return Response({"detail": "File not found."}, status=404)

        try:
            version = file_meta.versions.get(version_number=version_number)
        except FileVersion.DoesNotExist:
            return Response({"detail": f"Version {version_number} not found."}, status=404)

        # Read the old version content from stored path
        if not version.stored_path or not os.path.exists(version.stored_path):
            return Response({"detail": "Version content no longer available."}, status=404)

        try:
            with open(version.stored_path, 'rb') as f:
                raw = f.read()
            try:
                from shared.encryption import decrypt
                content = decrypt(raw).decode('utf-8')
            except Exception:
                content = raw.decode('utf-8', errors='replace')
        except Exception as e:
            return Response({"detail": f"Failed to read version: {e}"}, status=500)

        # Create a version entry for the current state before restoring
        file_meta.version += 1
        file_meta.save()

        # Write restored content to all storage nodes
        import socket
        from shared.protocol import send_msg as proto_send, CMD_WRITE
        for node_cfg in settings.STORAGE_NODES:
            try:
                with socket.create_connection((node_cfg['host'], node_cfg['port']), timeout=2) as s:
                    proto_send(s, {
                        "cmd": CMD_WRITE,
                        "token": "__INTERNAL_REPLICATION__",
                        "username": request.user.username,
                        "filename": filename,
                        "data": content
                    })
            except Exception:
                continue

        # Log the restore event
        FileEvent.objects.create(
            user=request.user,
            filename=filename,
            event_type='version_restore',
            details={"restored_from": version_number, "new_version": file_meta.version}
        )

        return Response({
            "detail": f"Restored to version {version_number}.",
            "new_version": file_meta.version
        })


# =========================================================
# 5. File Events / Activity Log
# =========================================================
class FileEventListView(APIView):
    """List recent file events for the current user."""
    permission_classes = [IsAuthenticated]

    def get(self, request):
        limit = int(request.query_params.get('limit', 50))
        events = FileEvent.objects.filter(user=request.user)[:limit]
        data = [{
            "event_type": e.event_type,
            "filename": e.filename,
            "details": e.details,
            "timestamp": e.timestamp
        } for e in events]
        return Response({"events": data})