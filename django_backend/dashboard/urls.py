# django_backend/dashboard/urls.py
from django.urls import path
from . import views

urlpatterns = [
    path('dashboard/', views.dashboard_index, name='dashboard'),
    path('dashboard/delete-file/<int:file_id>/', views.delete_file_view, name='delete_file'),
    path('dashboard/download-file/<int:file_id>/', views.download_file_view, name='download_file'),
    path('dashboard/ai-analyze/<int:file_id>/', views.ai_analyze_file, name='ai_analyze'),
    path('dashboard/repair-cluster/', views.repair_cluster_view, name='repair_cluster'),
    path('generate-link/<int:file_id>/', views.generate_share_link, name='generate_link'),
    path('view/s/<str:code>/', views.public_viewer_view, name='public_viewer'),
    path('pdf-stream/<str:code>/', views.serve_pdf_stream, name='pdf_stream'),
    path('analytics/', views.storage_analytics_api, name='storage_analytics'),
    path('preview/<int:file_id>/', views.file_preview_view, name='file_preview'),
    path('preview-stream/<int:file_id>/', views.preview_stream_view, name='preview_stream'),
    path('anomaly-detect/', views.anomaly_detection_view, name='anomaly_detection'),
    path('anomaly-resolve/<int:alert_id>/', views.resolve_anomaly_view, name='resolve_anomaly'),
    path('auto-tag/<int:file_id>/', views.auto_tag_file, name='auto_tag'),
    path('access-heatmap/', views.file_access_heatmap, name='access_heatmap'),
    path('rbac/policies/', views.rbac_policies_view, name='rbac_policies'),
    path('rbac/create/', views.create_rbac_policy, name='rbac_create'),
    path('smart-organize/', views.smart_organize_view, name='smart_organize'),
    path('disaster-recovery/', views.disaster_recovery_view, name='disaster_recovery'),
    path('sign-file/<int:file_id>/', views.sign_file_view, name='sign_file'),
    path('ai-search/', views.ai_nl_search_view, name='ai_nl_search'),
    path('ai-qa/', views.ai_content_qa_view, name='ai_content_qa'),
]