"""
django_backend/files/serializers.py
"""

from rest_framework import serializers
from .models import FileMetadata, DownloadLog


class FileMetadataSerializer(serializers.ModelSerializer):
    owner_username = serializers.CharField(source="owner.username", read_only=True)
    replica_list   = serializers.SerializerMethodField()

    class Meta:
        model  = FileMetadata
        fields = (
            "id", "owner_username", "filename", "size_bytes",
            "primary_node", "replica_nodes", "replica_list",
            "version", "is_encrypted", "created_at", "updated_at",
        )

    def get_replica_list(self, obj):
        return obj.replica_list()


class DownloadLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True)

    class Meta:
        model  = DownloadLog
        fields = ("id", "username", "filename", "node_used", "downloaded_at")
