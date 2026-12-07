"""Telas do painel /admin/ para conferir usuários e discos durante o desenvolvimento."""

from django.contrib import admin
from django.contrib.auth.admin import UserAdmin

from .models import Amizade, CodigoRecuperacao, Disco, Usuario


@admin.register(Usuario)
class UsuarioAdmin(UserAdmin):
    # O UserAdmin padrão espera "username"; aqui o login é pelo e-mail.
    ordering = ['email']
    list_display = ['email', 'nome', 'is_staff', 'date_joined']
    search_fields = ['email', 'nome']
    fieldsets = [
        (None, {'fields': ['email', 'password']}),
        ('Perfil', {'fields': ['nome', 'bio', 'foto']}),
        ('Permissões', {'fields': ['is_active', 'is_staff', 'is_superuser']}),
        ('Datas', {'fields': ['last_login', 'date_joined']}),
    ]
    add_fieldsets = [
        (None, {'classes': ['wide'], 'fields': ['email', 'nome', 'password1', 'password2']}),
    ]


@admin.register(Disco)
class DiscoAdmin(admin.ModelAdmin):
    list_display = ['nome', 'artista', 'ano', 'genero', 'nota', 'usuario', 'criado_em']
    list_filter = ['genero', 'nota']
    search_fields = ['nome', 'artista']
    readonly_fields = ['id', 'criado_em', 'atualizado_em']


@admin.register(CodigoRecuperacao)
class CodigoRecuperacaoAdmin(admin.ModelAdmin):
    # Só leitura: o código em si nunca aparece, apenas se foi usado e quando expira
    list_display = ['usuario', 'criado_em', 'expira_em', 'tentativas', 'usado']
    readonly_fields = ['usuario', 'codigo_hash', 'criado_em', 'expira_em', 'tentativas', 'usado']

    def has_add_permission(self, request):
        return False


@admin.register(Amizade)
class AmizadeAdmin(admin.ModelAdmin):
    list_display = ['remetente', 'destinatario', 'status', 'criado_em', 'aceito_em']
    list_filter = ['status']
    search_fields = ['remetente__nome', 'destinatario__nome']
    readonly_fields = ['criado_em', 'aceito_em']
