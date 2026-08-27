from django.contrib import admin
from .models import (
    FileMetadata, DownloadLog, SharedLink, FileVersion, FileEvent, Webhook,
    AnomalyAlert, FileAccessLog, DisasterRecoveryTest, RBACPolicy
)

admin.site.register(FileMetadata)
admin.site.register(DownloadLog)
admin.site.register(SharedLink)
admin.site.register(FileVersion)
admin.site.register(FileEvent)
admin.site.register(Webhook)
admin.site.register(AnomalyAlert)
admin.site.register(FileAccessLog)
admin.site.register(DisasterRecoveryTest)
admin.site.register(RBACPolicy)
