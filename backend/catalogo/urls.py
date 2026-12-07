"""Rotas da API do catálogo. A lista completa está no topo de views.py."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views

# O router cria sozinho as rotas discos/ e discos/<id>/ do ViewSet.
router = DefaultRouter()
router.register('discos', views.DiscoViewSet, basename='disco')

urlpatterns = [
    path('auth/cadastro/', views.cadastro, name='cadastro'),
    path('auth/login/', views.login, name='login'),
    path('auth/logout/', views.logout, name='logout'),
    path('auth/perfil/', views.perfil, name='perfil'),
    path('auth/perfil/excluir/', views.excluir_conta, name='excluir-conta'),
    path('auth/senha/esqueci/', views.esqueci_senha, name='esqueci-senha'),
    path('auth/senha/redefinir/', views.redefinir_senha_com_codigo, name='redefinir-senha'),
    path('deezer/buscar/', views.buscar_deezer, name='deezer-buscar'),
] + router.urls
