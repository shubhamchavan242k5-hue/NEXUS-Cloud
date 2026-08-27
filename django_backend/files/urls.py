from django.urls import path
from . import views

urlpatterns = [
    path('upload/', views.upload_file, name='upload_file'),
    path('register/', views.RegisterFileView.as_view(), name='register_file'),
    path('list/', views.FileListView.as_view(), name='file_list'),
    path('events/', views.FileEventListView.as_view(), name='file_events'),
    path('search/', views.FileSearchView.as_view(), name='file_search'),
    path('log-download/', views.LogDownloadView.as_view(), name='log_download'),
    path('register-version/', views.RegisterVersionView.as_view(), name='register_version'),
    path('<str:filename>/versions/', views.VersionListView.as_view(), name='version_list'),
    path('<str:filename>/versions/<int:version_number>/restore/', views.VersionRestoreView.as_view(), name='version_restore'),
    path('<str:filename>/', views.FileDetailView.as_view(), name='file_detail'),
]