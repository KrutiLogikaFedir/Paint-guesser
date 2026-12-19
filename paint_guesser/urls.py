"""
URL configuration for paint_guesser project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.1/topics/http/urls/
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
from django.urls import path
from website import views

urlpatterns = [
    path('admin/', admin.site.urls),
    path('', views.home, name='home'),
    path('lobby/create/', views.create_lobby, name='create_lobby'),
    path('lobby/join/', views.join_lobby, name='join_lobby'),
    path('lobby/<str:code>/', views.lobby, name='lobby'),
    path('lobby/<str:code>/start/', views.start_game, name='start_game'),
    path('lobby/<str:code>/modifier-vote/', views.vote_modifier, name='vote_modifier'),
    path('lobby/<str:code>/state/', views.lobby_state, name='lobby_state'),
    path('lobby/<str:code>/draw/', views.save_drawing_action, name='save_drawing_action'),
    path('lobby/<str:code>/guess/', views.submit_guess, name='submit_guess'),
]
