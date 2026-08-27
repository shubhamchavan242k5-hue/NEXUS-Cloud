from django.urls import path
from .views import ClusterStatusView, HeartbeatView, SeedNodesView

urlpatterns = [
    path('status/', ClusterStatusView.as_view(), name='cluster_status'),
    path('heartbeat/', HeartbeatView.as_view(), name='cluster_heartbeat'),
    path('seed/', SeedNodesView.as_view(), name='cluster_seed'),
]