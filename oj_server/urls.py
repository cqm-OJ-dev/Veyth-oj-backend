"""
URL configuration for oj_server project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/5.2/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from search.views import SearchView


urlpatterns = [
    path('api/', include('user.urls')),
    path('api/system/', include('system.urls')),
    path('admin/', admin.site.urls),
    path('', include('judge.urls')),
    path('contest/', include('contest.urls')),
    path('notifications/', include('notifications.urls')),
    path('messages/', include('message.urls')),
    path('teams/', include('team.urls')),
    path('problems/', include('problems.urls')),
    path('tests/', include('test_connect.urls')),
    path('search', SearchView.as_view(), name='search'),
    path('search/', SearchView.as_view(), name='search-slash'),
]
