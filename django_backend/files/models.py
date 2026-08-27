import os
import uuid
from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

class FileMetadata(models.Model):
    filename = models.CharField(max_length=255)
    owner = models.ForeignKey(User, on_delete=models.CASCADE)
    size_bytes = models.BigIntegerField(default=0)
    primary_node = models.CharField(max_length=50, default="node1")
    replica_nodes = models.CharField(max_length=255, blank=True)
    is_encrypted = models.BooleanField(default=False)
    version = models.IntegerField(default=1)
    last_updated = models.DateTimeField(auto_now=True)
    ai_summary = models.TextField(null=True, blank=True)

    # TTL (Time-To-Live) fields
    expires_at = models.DateTimeField(null=True, blank=True, help_text="File will be auto-deleted after this time")
    tags = models.CharField(max_length=500, blank=True, help_text="Comma-separated tags for categorization")
    is_starred = models.BooleanField(default=False)
    content_hash = models.CharField(max_length=64, blank=True, help_text="SHA-256 hash for deduplication")

    # RBAC fields
    access_level = models.CharField(max_length=20, default='private', choices=[
        ('private', 'Private'), ('team', 'Team'), ('public', 'Public'),
    ])
    allowed_users = models.ManyToManyField(User, blank=True, related_name='shared_files')

    # Auto-tagging
    ai_tags = models.CharField(max_length=500, blank=True, help_text="AI-generated tags")
    suggested_folder = models.CharField(max_length=255, blank=True, help_text="AI-suggested folder path")

    # File preview cache
    thumbnail_path = models.CharField(max_length=500, blank=True)

    # Access tracking
    access_count = models.IntegerField(default=0)
    last_accessed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='last_accessed_files')
    last_accessed_at = models.DateTimeField(null=True, blank=True)

    # Signing
    signed_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='signed_files')
    signature_hash = models.CharField(max_length=128, blank=True)
    signed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('filename', 'owner')
        ordering = ['-last_updated']

    @property
    def is_expired(self):
        if self.expires_at is None:
            return False
        return timezone.now() > self.expires_at

    @property
    def tags_list(self):
        return [t.strip() for t in self.tags.split(',') if t.strip()] if self.tags else []

    @property
    def ai_tags_list(self):
        return [t.strip() for t in self.ai_tags.split(',') if t.strip()] if self.ai_tags else []

    @property
    def file_extension(self):
        return os.path.splitext(self.filename)[1].lower() if self.filename else ''

    def __str__(self):
        return f"{self.owner.username} - {self.filename}"

class DownloadLog(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    file_meta = models.ForeignKey('FileMetadata', on_delete=models.SET_NULL, null=True)
    filename = models.CharField(max_length=255)
    node_used = models.CharField(max_length=50)
    timestamp = models.DateTimeField(auto_now_add=True)

# django_backend/files/models.py (SharedLink wala part)

class SharedLink(models.Model):
    file_metadata = models.ForeignKey(FileMetadata, on_delete=models.CASCADE, related_name="shared_links")
    unique_code = models.UUIDField(default=uuid.uuid4, editable=False, unique=True)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    allow_download = models.BooleanField(default=False)
    password_hash = models.CharField(max_length=128, blank=True, null=True)
    max_views = models.PositiveIntegerField(default=10)
    current_views = models.PositiveIntegerField(default=0)

    @property
    def is_expired(self):
        from django.utils import timezone
        return timezone.now() > self.expires_at or self.current_views >= self.max_views

    def __str__(self):
        return f"Link for {self.file_metadata.filename}"


class FileVersion(models.Model):
    """Snapshot of a file at a specific point in time."""
    file_metadata = models.ForeignKey(FileMetadata, on_delete=models.CASCADE, related_name="versions")
    version_number = models.IntegerField()
    size_bytes = models.BigIntegerField(default=0)
    content_hash = models.CharField(max_length=64, blank=True)
    stored_path = models.CharField(max_length=500, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    created_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True)
    change_summary = models.CharField(max_length=255, blank=True)

    class Meta:
        ordering = ['-version_number']
        unique_together = ('file_metadata', 'version_number')

    def __str__(self):
        return f"{self.file_metadata.filename} v{self.version_number}"


class FileEvent(models.Model):
    """Audit log for all file operations."""
    EVENT_CHOICES = [
        ('upload', 'Upload'),
        ('download', 'Download'),
        ('delete', 'Delete'),
        ('share', 'Share'),
        ('version_create', 'Version Created'),
        ('version_restore', 'Version Restored'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    filename = models.CharField(max_length=255)
    event_type = models.CharField(max_length=20, choices=EVENT_CHOICES)
    details = models.JSONField(default=dict, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.event_type}: {self.filename} by {self.user.username}"


class Webhook(models.Model):
    """User-registered webhook URLs for file event notifications."""
    EVENT_CHOICES = [
        ('upload', 'Upload'),
        ('download', 'Download'),
        ('delete', 'Delete'),
        ('share', 'Share'),
        ('all', 'All Events'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='webhooks')
    url = models.URLField(help_text="POST requests will be sent to this URL")
    events = models.CharField(max_length=100, default='all', help_text="Comma-separated event types to listen for")
    secret = models.CharField(max_length=64, blank=True, help_text="HMAC secret for request signing")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    last_triggered = models.DateTimeField(null=True, blank=True)
    failure_count = models.IntegerField(default=0)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.user.username} -> {self.url}"

    @property
    def events_list(self):
        return [e.strip() for e in self.events.split(',')]

    def should_trigger(self, event_type: str) -> bool:
        return 'all' in self.events_list or event_type in self.events_list


class AnomalyAlert(models.Model):
    """Tracks detected anomalies in file access patterns."""
    ALERT_TYPES = [
        ('bulk_download', 'Bulk Download'),
        ('unusual_time', 'Unusual Access Time'),
        ('new_ip', 'New IP Address'),
        ('rapid_upload', 'Rapid Upload Burst'),
        ('unauthorized_attempt', 'Unauthorized Access Attempt'),
        ('geo_mismatch', 'Geographic Mismatch'),
    ]
    SEVERITY_CHOICES = [
        ('low', 'Low'),
        ('medium', 'Medium'),
        ('high', 'High'),
        ('critical', 'Critical'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='anomaly_alerts')
    alert_type = models.CharField(max_length=30, choices=ALERT_TYPES)
    severity = models.CharField(max_length=10, choices=SEVERITY_CHOICES, default='medium')
    description = models.TextField()
    details = models.JSONField(default=dict, blank=True)
    is_resolved = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"{self.alert_type} ({self.severity}) for {self.user.username}"


class FileAccessLog(models.Model):
    """Granular file access log for heatmap and analytics."""
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    file_metadata = models.ForeignKey(FileMetadata, on_delete=models.CASCADE, related_name='access_logs')
    action = models.CharField(max_length=20)  # view, download, edit, share
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    user_agent = models.CharField(max_length=255, blank=True)
    timestamp = models.DateTimeField(auto_now_add=True)
    duration_ms = models.IntegerField(default=0)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.action}: {self.file_metadata.filename} by {self.user.username}"


class DisasterRecoveryTest(models.Model):
    """Tracks disaster recovery simulation tests."""
    TEST_TYPES = [
        ('node_failure', 'Node Failure Simulation'),
        ('data_corruption', 'Data Corruption Test'),
        ('network_partition', 'Network Partition Test'),
        ('full_recovery', 'Full Cluster Recovery'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE)
    test_type = models.CharField(max_length=30, choices=TEST_TYPES)
    status = models.CharField(max_length=20, default='pending')  # pending, running, completed, failed
    nodes_affected = models.JSONField(default=list, blank=True)
    results = models.JSONField(default=dict, blank=True)
    started_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)
    duration_seconds = models.FloatField(default=0)
    files_recovered = models.IntegerField(default=0)
    files_lost = models.IntegerField(default=0)

    class Meta:
        ordering = ['-started_at']

    def __str__(self):
        return f"{self.test_type} ({self.status}) by {self.user.username}"


class RBACPolicy(models.Model):
    """Role-based access control policy."""
    ROLE_CHOICES = [
        ('admin', 'Administrator'),
        ('editor', 'Editor'),
        ('viewer', 'Viewer'),
        ('auditor', 'Auditor'),
    ]
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='rbac_policies')
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)
    resource_pattern = models.CharField(max_length=255, default='*', help_text="File/folder pattern, e.g. /Finance/*")
    can_upload = models.BooleanField(default=False)
    can_download = models.BooleanField(default=True)
    can_delete = models.BooleanField(default=False)
    can_share = models.BooleanField(default=False)
    can_admin = models.BooleanField(default=False)
    granted_by = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, related_name='granted_policies')
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = ('user', 'resource_pattern')

    def __str__(self):
        return f"{self.user.username} -> {self.role} on {self.resource_pattern}"