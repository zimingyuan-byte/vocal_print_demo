from django.urls import path

from . import views

urlpatterns = [
    path('', views.index, name='index'),
    path('api/check_user', views.check_user, name='check_user'),
    path('api/register', views.register, name='register'),
    path('api/test', views.test, name='test'),
]
