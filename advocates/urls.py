from django.urls import path
from . import views

urlpatterns = [
    path('', views.home, name='home'),
    path('advocates/<int:pk>/', views.advocate_detail, name='advocate_detail'),
]
