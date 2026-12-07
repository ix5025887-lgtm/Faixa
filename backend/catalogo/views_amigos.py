"""
Views de amizades (extra, fora dos RFs oficiais).

Rotas (todas começam com /api/ e exigem login):

- GET    usuarios/buscar/?q=<nome ou e-mail>       procura outros usuários
- GET    amigos/                                   lista os amigos confirmados
- GET    amigos/solicitacoes/                      convites recebidos e enviados
- POST   amigos/solicitacoes/                      envia convite {"usuario_id": "..."}
- POST   amigos/solicitacoes/<id>/aceitar/         aceita um convite recebido
- DELETE amigos/solicitacoes/<id>/                 recusa (recebido) ou cancela (enviado)
- GET    amigos/<usuario_id>/                      perfil de um amigo
- DELETE amigos/<usuario_id>/                      desfaz a amizade
- GET    amigos/<usuario_id>/discos/               coleção do amigo (mesmos filtros do catálogo)
- GET    amigos/<usuario_id>/discos/<disco_id>/    detalhes de um disco do amigo

Privacidade:
- a busca por e-mail só encontra o endereço completo, e o e-mail dos outros
  usuários nunca é devolvido;
- só amigos confirmados veem a coleção um do outro; para os demais, a
  resposta é 404, como se a pessoa não existisse.
"""

from django.db import IntegrityError, transaction
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.exceptions import NotFound, ValidationError
from rest_framework.pagination import PageNumberPagination
from rest_framework.permissions import IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import UserRateThrottle

from .models import Amizade, Usuario
from .serializers import ConviteSerializer, DiscoSerializer, EnviarConviteSerializer, PessoaSerializer
from .views import filtrar_discos

MAX_RESULTADOS_BUSCA = 20


class LimiteBuscaPessoas(UserRateThrottle):
    """Limita buscas de usuários, para dificultar varrer todos os cadastros.

    A taxa fica em DEFAULT_THROTTLE_RATES["busca_pessoas"] no settings.
    """

    scope = 'busca_pessoas'


# ---------------------------------------------------------------------------
# Funções auxiliares
# ---------------------------------------------------------------------------

def amizades_de(eu):
    """Todas as amizades (pendentes ou aceitas) em que "eu" participa."""
    return Amizade.objects.filter(Q(remetente=eu) | Q(destinatario=eu))


def mapa_de_amizades(eu):
    """Dicionário {id da outra pessoa: Amizade}, para montar a "situação"."""
    return {a.outro_usuario(eu).pk: a for a in amizades_de(eu).select_related('remetente', 'destinatario')}


def amizade_entre(eu, outro):
    return amizades_de(eu).filter(Q(remetente=outro) | Q(destinatario=outro)).first()


def pessoas_com_total(consulta):
    """Acrescenta o número de discos de cada pessoa."""
    return consulta.annotate(total_discos=Count('discos'))


def amigo_ou_404(eu, usuario_id):
    """Devolve o amigo confirmado ou responde 404 (não revela quem existe)."""
    amizade = amizades_de(eu).filter(status=Amizade.ACEITA).filter(
        Q(remetente_id=usuario_id) | Q(destinatario_id=usuario_id)
    ).first()
    if amizade is None or str(amizade.outro_usuario(eu).pk) != str(usuario_id):
        raise NotFound('Amigo não encontrado.')
    return pessoas_com_total(Usuario.objects.filter(pk=usuario_id)).get()


def resposta_pessoa(request, pessoa, codigo=status.HTTP_200_OK):
    contexto = {'eu': request.user, 'request': request, 'amizades': mapa_de_amizades(request.user)}
    pessoa = pessoas_com_total(Usuario.objects.filter(pk=pessoa.pk)).get()
    return Response(PessoaSerializer(pessoa, context=contexto).data, status=codigo)


# ---------------------------------------------------------------------------
# Busca de usuários
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
@throttle_classes([LimiteBuscaPessoas])
def buscar_usuarios(request):
    termo = request.query_params.get('q', '').strip()
    if len(termo) < 2:
        raise ValidationError({'q': 'Digite pelo menos 2 letras do nome ou o e-mail completo.'})
    if len(termo) > 100:
        raise ValidationError({'q': 'Use no máximo 100 caracteres na busca.'})

    pessoas = (
        Usuario.objects
        .filter(is_active=True)
        .filter(Q(nome__icontains=termo) | Q(email__iexact=termo))  # e-mail só completo
        .exclude(pk=request.user.pk)
        .order_by('nome')
    )
    pessoas = pessoas_com_total(pessoas)[:MAX_RESULTADOS_BUSCA]
    contexto = {'eu': request.user, 'request': request, 'amizades': mapa_de_amizades(request.user)}
    return Response({'resultados': PessoaSerializer(pessoas, many=True, context=contexto).data})


# ---------------------------------------------------------------------------
# Amigos confirmados
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def listar_amigos(request):
    eu = request.user
    mapa = {pk: a for pk, a in mapa_de_amizades(eu).items() if a.status == Amizade.ACEITA}
    amigos = pessoas_com_total(Usuario.objects.filter(pk__in=mapa.keys())).order_by('nome')
    contexto = {'eu': eu, 'request': request, 'amizades': mapa}
    return Response({'amigos': PessoaSerializer(amigos, many=True, context=contexto).data})


@api_view(['GET', 'DELETE'])
@permission_classes([IsAuthenticated])
def amigo(request, usuario_id):
    """GET: perfil do amigo. DELETE: desfaz a amizade."""
    pessoa = amigo_ou_404(request.user, usuario_id)
    if request.method == 'GET':
        return resposta_pessoa(request, pessoa)

    amizade_entre(request.user, pessoa).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Convites (solicitações de amizade)
# ---------------------------------------------------------------------------

@api_view(['GET', 'POST'])
@permission_classes([IsAuthenticated])
def solicitacoes(request):
    eu = request.user
    if request.method == 'GET':
        pendentes = amizades_de(eu).filter(status=Amizade.PENDENTE).select_related('remetente', 'destinatario')
        contexto = {'eu': eu, 'request': request}
        return Response({
            'recebidas': ConviteSerializer(pendentes.filter(destinatario=eu), many=True, context=contexto).data,
            'enviadas': ConviteSerializer(pendentes.filter(remetente=eu), many=True, context=contexto).data,
        })

    # POST: enviar convite
    serializer = EnviarConviteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    usuario_id = serializer.validated_data['usuario_id']

    if usuario_id == eu.pk:
        raise ValidationError({'usuario_id': 'Você não pode enviar um convite para si mesmo.'})
    outro = get_object_or_404(Usuario, pk=usuario_id, is_active=True)

    existente = amizade_entre(eu, outro)
    if existente is not None:
        if existente.status == Amizade.ACEITA:
            raise ValidationError({'usuario_id': f'Você e {outro.nome} já são amigos.'})
        if existente.remetente_id == eu.pk:
            raise ValidationError({'usuario_id': f'Você já enviou um convite para {outro.nome}.'})
        # A outra pessoa já tinha me convidado: enviar de volta aceita o convite.
        existente.status = Amizade.ACEITA
        existente.aceito_em = timezone.now()
        existente.save(update_fields=['status', 'aceito_em'])
        return resposta_pessoa(request, outro)

    try:
        # Ponto de salvamento: se dois convites chegarem ao mesmo tempo, o
        # índice único do banco recusa o segundo sem quebrar a requisição.
        with transaction.atomic():
            Amizade.objects.create(remetente=eu, destinatario=outro)
    except IntegrityError:
        raise ValidationError({'usuario_id': 'Já existe um convite ou amizade entre vocês.'})
    return resposta_pessoa(request, outro, status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def aceitar_solicitacao(request, pk):
    # Só quem recebeu pode aceitar
    convite = get_object_or_404(Amizade, pk=pk, destinatario=request.user, status=Amizade.PENDENTE)
    convite.status = Amizade.ACEITA
    convite.aceito_em = timezone.now()
    convite.save(update_fields=['status', 'aceito_em'])
    return resposta_pessoa(request, convite.remetente)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
def apagar_solicitacao(request, pk):
    """Recusa um convite recebido ou cancela um convite enviado."""
    convite = get_object_or_404(
        amizades_de(request.user).filter(status=Amizade.PENDENTE), pk=pk,
    )
    convite.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Coleção de um amigo (somente leitura)
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
def discos_do_amigo(request, usuario_id):
    """Mesma busca, filtros, ordem e paginação do catálogo próprio."""
    pessoa = amigo_ou_404(request.user, usuario_id)
    discos = filtrar_discos(pessoa.discos.all(), request.query_params)

    paginacao = PageNumberPagination()
    pagina = paginacao.paginate_queryset(discos, request)
    dados = DiscoSerializer(pagina, many=True, context={'request': request}).data
    return paginacao.get_paginated_response(dados)


@api_view(['GET'])
@permission_classes([IsAuthenticated])
def disco_do_amigo(request, usuario_id, disco_id):
    pessoa = amigo_ou_404(request.user, usuario_id)
    disco = get_object_or_404(pessoa.discos.all(), pk=disco_id)
    return Response(DiscoSerializer(disco, context={'request': request}).data)
