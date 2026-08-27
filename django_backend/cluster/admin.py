from django.contrib import admin
from .models import StorageNode

@admin.register(StorageNode)
class StorageNodeAdmin(admin.ModelAdmin):
    # 'status' field ki jagah property ko display karne ke liye
    list_display = ("node_id", "host", "port", "get_status", "file_count", "last_seen")

    def get_status(self, obj):
        return obj.status.upper()
    get_status.short_description = 'Status'