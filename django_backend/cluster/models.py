from django.db import models
import datetime

class StorageNode(models.Model):
    """Represents a physical storage node in the distributed cluster."""
    node_id = models.CharField(max_length=50, unique=True)
    host = models.GenericIPAddressField()
    port = models.IntegerField()
    file_count = models.IntegerField(default=0)
    
    # Ye field heartbeat receive hote hi update hogi
    last_seen = models.DateTimeField(null=True, blank=True)

    @property
    def status(self):
        """
        Calculates if the node is online.
        Threshold: 60 seconds (Grace period for network lag).
        """
        if not self.last_seen:
            return "offline"
        
        now = datetime.datetime.now()
        diff = (now - self.last_seen).total_seconds()
        
        # Agar 60 seconds ke andar message aaya hai toh ONLINE
        if diff < 60:
            return "online"
        return "offline"

    class Meta:
        ordering = ['node_id']

    def __str__(self):
        return f"{self.node_id} - {self.status.upper()}"