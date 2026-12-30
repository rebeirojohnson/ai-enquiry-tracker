from django.contrib import admin
from django.urls import path

from inbox import views

urlpatterns = [
    path('api/health/', views.health),
    path('api/csrf/', views.csrf_token),
    path('api/enquiries/', views.submit),
    path('admin/', admin.site.urls),
]
