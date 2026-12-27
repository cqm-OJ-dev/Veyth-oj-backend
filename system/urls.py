from django.urls import path
from . import views

urlpatterns = [
    path('site-settings', views.site_settings, name='site-settings'),
    path('desktop/icons', views.desktop_icons, name='desktop-icons'),
    path('desktop/files', views.desktop_files, name='desktop-files'),
    path('desktop/preference', views.desktop_preference, name='desktop-preference'),
    path('desktop/files/<int:file_id>', views.desktop_file_detail, name='desktop-file-detail'),
]
