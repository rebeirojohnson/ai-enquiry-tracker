from django.urls import path

from inbox import views

urlpatterns = [
    path('api/health/', views.health),
    path('api/csrf/', views.csrf_token),
    path('api/enquiries/', views.submit),
    path('api/admin/login/', views.staff_login),
    path('api/admin/logout/', views.staff_logout),
    path('api/admin/enquiries/', views.staff_enquiries),
    path('api/admin/enquiries/<int:enquiry_id>/reply/', views.staff_update_reply),
]
