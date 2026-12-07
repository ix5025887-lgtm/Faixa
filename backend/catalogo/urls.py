"""Rotas da API do catálogo. A lista completa está no topo de views.py."""

from django.urls import path
from rest_framework.routers import DefaultRouter

from . import views, views_amigos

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
    path('deezer/destaques/', views.destaques_deezer, name='deezer-destaques'),

    # Amizades (extra). A lista completa está no topo de views_amigos.py.
    path('usuarios/buscar/', views_amigos.buscar_usuarios, name='buscar-usuarios'),
    path('amigos/', views_amigos.listar_amigos, name='amigos'),
    path('amigos/solicitacoes/', views_amigos.solicitacoes, name='solicitacoes'),
    path('amigos/solicitacoes/<int:pk>/', views_amigos.apagar_solicitacao, name='apagar-solicitacao'),
    path('amigos/solicitacoes/<int:pk>/aceitar/', views_amigos.aceitar_solicitacao, name='aceitar-solicitacao'),
    path('amigos/<uuid:usuario_id>/', views_amigos.amigo, name='amigo'),
    path('amigos/<uuid:usuario_id>/discos/', views_amigos.discos_do_amigo, name='discos-do-amigo'),
    path('amigos/<uuid:usuario_id>/discos/<uuid:disco_id>/', views_amigos.disco_do_amigo, name='disco-do-amigo'),
] + router.urls
