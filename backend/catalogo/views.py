"""
Views da API do FAIXA.

Rotas (todas começam com /api/):

Autenticação e perfil
- POST   auth/cadastro/   cria a conta e já devolve o token
- POST   auth/login/      confere e-mail e senha e devolve o token
- POST   auth/logout/     invalida o token atual
- GET    auth/perfil/     dados do usuário logado
- PATCH  auth/perfil/     altera nome e/ou bio
- DELETE auth/perfil/excluir/   exclui a conta, os discos e as capas (exige a senha atual)
- POST   auth/senha/esqueci/    envia um código de 6 dígitos ao e-mail (extra)
- POST   auth/senha/redefinir/  troca a senha usando o código e já devolve o token (extra)

Discos (só os do usuário logado)
- GET    discos/          lista com busca, filtros, ordem e paginação (RF06, RF10, RF11)
- POST   discos/          cadastra um disco (RF01 a RF05, RF12)
- GET    discos/<id>/     detalhes de um disco (RF07)
- PUT    discos/<id>/     altera todos os campos (RF08)
- PATCH  discos/<id>/     altera só os campos enviados (RF08)
- DELETE discos/<id>/     exclui o disco e a capa (RF09)

Deezer (melhoria opcional, fora dos RFs)
- GET    deezer/buscar/?q=<nome do álbum>   sugestões para preencher o formulário
- GET    deezer/destaques/   capas das músicas mais ouvidas (pública, para o login)

Para chamar as rotas protegidas, envie o cabeçalho:
    Authorization: Token <token recebido no login>
"""

from django.db.models import Q
from rest_framework import status, viewsets
from rest_framework.authtoken.models import Token
from rest_framework.decorators import (
    api_view,
    authentication_classes,
    permission_classes,
    throttle_classes,
)
from rest_framework.exceptions import ValidationError
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle, UserRateThrottle

from .deezer import ErroDeezer, buscar_albuns, capas_em_destaque
from .models import GENEROS, NOTA_MAXIMA, NOTA_MINIMA
from .recuperacao import enviar_codigo, redefinir_senha
from .serializers import (
    CadastroSerializer,
    DiscoSerializer,
    EsqueciSenhaSerializer,
    ExcluirContaSerializer,
    LoginSerializer,
    RedefinirSenhaSerializer,
    UsuarioSerializer,
    apagar_arquivo_depois_de_salvar,
)


class LimiteAutenticacao(SimpleRateThrottle):
    """Limita tentativas de cadastro e login por endereço IP (RNF05).

    A taxa fica em DEFAULT_THROTTLE_RATES["autenticacao"] no settings.
    """

    scope = 'autenticacao'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


class LimiteDeezer(UserRateThrottle):
    """Limita buscas no Deezer por usuário, para não abusar da API pública.

    A taxa fica em DEFAULT_THROTTLE_RATES["deezer"] no settings.
    """

    scope = 'deezer'


def resposta_com_token(request, usuario, codigo=status.HTTP_200_OK):
    """Monta a resposta padrão de login/cadastro: token + dados do usuário."""
    token, _ = Token.objects.get_or_create(user=usuario)
    dados_usuario = UsuarioSerializer(usuario, context={'request': request}).data
    return Response(
        {'token': token.key, 'usuario': dados_usuario},
        status=codigo,
    )


# ---------------------------------------------------------------------------
# Autenticação e perfil
# ---------------------------------------------------------------------------

@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([LimiteAutenticacao])
def cadastro(request):
    serializer = CadastroSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)  # devolve 400 com os erros por campo
    usuario = serializer.save()
    return resposta_com_token(request, usuario, status.HTTP_201_CREATED)


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([LimiteAutenticacao])
def login(request):
    serializer = LoginSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    return resposta_com_token(request, serializer.validated_data['usuario'])


@api_view(['POST'])
@permission_classes([IsAuthenticated])
def logout(request):
    # Apagar o token faz qualquer cópia dele parar de funcionar.
    Token.objects.filter(user=request.user).delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@api_view(['GET', 'PATCH'])
@permission_classes([IsAuthenticated])
def perfil(request):
    if request.method == 'GET':
        return Response(UsuarioSerializer(request.user, context={'request': request}).data)

    serializer = UsuarioSerializer(
        request.user, data=request.data, partial=True, context={'request': request},
    )
    serializer.is_valid(raise_exception=True)
    serializer.save()
    return Response(serializer.data)


@api_view(['DELETE'])
@permission_classes([IsAuthenticated])
@throttle_classes([LimiteAutenticacao])  # dificulta tentar várias senhas seguidas
def excluir_conta(request):
    """Exclui a conta do usuário logado, com todos os discos e capas.

    Corpo da requisição (JSON): {"senha": "<senha atual>"}
    Resposta: 204 sem conteúdo. Senha errada ou ausente: 400.
    """
    serializer = ExcluirContaSerializer(data=request.data, context={'request': request})
    serializer.is_valid(raise_exception=True)
    usuario = request.user

    # 1. Agenda a remoção dos arquivos das capas em media/capas/ (RNF07).
    #    Os arquivos só são apagados depois que a exclusão no banco for
    #    confirmada: se algo falhar no meio, nenhuma capa se perde (RNF06).
    for disco in usuario.discos.exclude(capa=''):
        apagar_arquivo_depois_de_salvar(disco.capa.storage, disco.capa.name)
    if usuario.foto:  # e a foto de perfil, em media/fotos/
        apagar_arquivo_depois_de_salvar(usuario.foto.storage, usuario.foto.name)

    # 2. Invalida o token de login.
    Token.objects.filter(user=usuario).delete()

    # 3. Exclui o usuário. Os discos e os códigos de recuperação saem junto
    #    (on_delete=CASCADE nos models).
    usuario.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


# ---------------------------------------------------------------------------
# Esqueci a senha (extra, fora dos RFs oficiais)
# ---------------------------------------------------------------------------

@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([LimiteAutenticacao])
def esqueci_senha(request):
    serializer = EsqueciSenhaSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    enviar_codigo(serializer.validated_data['email'])
    # Mesma resposta exista ou não a conta, para não revelar quem é cadastrado
    return Response({
        'detail': 'Se houver uma conta com este e-mail, enviamos um código de 6 números. '
                  'Confira também a caixa de spam.',
    })


@api_view(['POST'])
@permission_classes([AllowAny])
@throttle_classes([LimiteAutenticacao])
def redefinir_senha_com_codigo(request):
    serializer = RedefinirSenhaSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    dados = serializer.validated_data

    usuario = redefinir_senha(dados['email'], dados['codigo'], dados['nova_senha'])
    if usuario is None:
        # Aqui devolvemos a resposta em vez de lançar um erro: com
        # ATOMIC_REQUESTS, um erro desfaria a contagem de tentativas erradas.
        return Response(
            {'codigo': ['Código inválido ou expirado. Confira o número ou peça um novo código.']},
            status=status.HTTP_400_BAD_REQUEST,
        )
    # Senha trocada: entra direto, com um token novo
    return resposta_com_token(request, usuario)


# ---------------------------------------------------------------------------
# Deezer (melhoria opcional)
# ---------------------------------------------------------------------------

@api_view(['GET'])
@permission_classes([IsAuthenticated])
@throttle_classes([LimiteDeezer])
def buscar_deezer(request):
    """Busca álbuns no Deezer pelo nome para preencher o formulário.

    Resposta: {"resultados": [{"deezer_id", "nome", "artista", "ano", "capa_url"}]}
    O "ano" pode vir vazio (null) e às vezes é o ano de um relançamento, por
    isso o usuário sempre pode corrigi-lo no formulário antes de salvar.
    Nada é salvo aqui: a capa só é baixada quando o disco for salvo com o
    campo capa_url.
    """
    termo = request.query_params.get('q', '').strip()
    if len(termo) < 2:
        raise ValidationError({'q': 'Digite pelo menos 2 letras do nome do álbum.'})
    if len(termo) > 100:
        raise ValidationError({'q': 'Use no máximo 100 caracteres na busca.'})

    try:
        resultados = buscar_albuns(termo)
    except ErroDeezer as erro:
        # 502 = o servidor do FAIXA está bem, mas o serviço externo falhou
        return Response({'detail': str(erro)}, status=status.HTTP_502_BAD_GATEWAY)
    return Response({'resultados': resultados})


class LimiteDestaques(SimpleRateThrottle):
    """Limita, por endereço IP, os pedidos das capas da tela de login.

    A taxa fica em DEFAULT_THROTTLE_RATES["destaques"] no settings.
    """

    scope = 'destaques'

    def get_cache_key(self, request, view):
        return self.cache_format % {'scope': self.scope, 'ident': self.get_ident(request)}


@api_view(['GET'])
@authentication_classes([])  # rota pública: ignora até um token antigo guardado no navegador
@permission_classes([AllowAny])
@throttle_classes([LimiteDestaques])
def destaques_deezer(request):
    """Capas das músicas mais ouvidas no Deezer, para o carrossel do login.

    Resposta: {"capas": [{"musica", "artista", "capa_url"}]} (até 10).
    Se o Deezer falhar, responde 502 e a tela mantém a arte padrão.
    """
    try:
        capas = capas_em_destaque()
    except ErroDeezer as erro:
        return Response({'detail': str(erro)}, status=status.HTTP_502_BAD_GATEWAY)
    return Response({'capas': capas})


# ---------------------------------------------------------------------------
# Discos
# ---------------------------------------------------------------------------

# Ordenações aceitas em ?ordem=, iguais às do front-end.
ORDENACOES = {
    'recentes': ['-criado_em'],
    'nota': ['-nota', 'nome'],
    'nome': ['nome'],
    'ano': ['-ano', 'nome'],
}


def ler_nota(parametros, nome):
    """Lê ?nota= ou ?nota_min= e confere se é um inteiro de 1 a 5."""
    valor = parametros.get(nome, '').strip()
    if not valor:
        return None
    if not valor.isdigit() or not NOTA_MINIMA <= int(valor) <= NOTA_MAXIMA:
        raise ValidationError({nome: 'Use um número inteiro de 1 a 5.'})
    return int(valor)


class DiscoViewSet(viewsets.ModelViewSet):
    """CRUD completo de discos do usuário logado.

    O ModelViewSet já cria as rotas de listar, criar, detalhar, editar e
    excluir. Só precisamos dizer quais discos o usuário pode ver e como
    filtrar.

    Parâmetros da listagem (todos opcionais e combináveis):
    - busca:    texto no nome ou no artista, sem diferenciar maiúsculas
                nem acentos (RF10)
    - genero:   um gênero exato da lista oficial (RF11)
    - nota:     nota exata, de 1 a 5 (RF11)
    - nota_min: nota mínima, de 1 a 5, como o filtro do front-end (RF11)
    - ordem:    recentes (padrão), nota, nome ou ano
    - page:     número da página (24 discos por página)
    """

    serializer_class = DiscoSerializer
    parser_classes = [JSONParser, MultiPartParser, FormParser]

    def get_queryset(self):
        # Cada usuário só enxerga os próprios discos. Disco de outra pessoa
        # responde 404, como se não existisse.
        discos = self.request.user.discos.all()

        # Os filtros só valem para a listagem.
        if self.action != 'list':
            return discos
        return filtrar_discos(discos, self.request.query_params)

    def perform_create(self, serializer):
        # O dono do disco é sempre quem está logado, nunca um valor enviado.
        serializer.save(usuario=self.request.user)

    def perform_destroy(self, disco):
        # Exclui o disco e, depois de confirmado, o arquivo da capa (RF09, RNF07).
        if disco.capa:
            apagar_arquivo_depois_de_salvar(disco.capa.storage, disco.capa.name)
        disco.delete()


def filtrar_discos(discos, parametros):
    """Aplica busca, filtros e ordem da listagem (RF10, RF11).

    Usada no catálogo do próprio usuário e na coleção de um amigo.
    """
    busca = parametros.get('busca', '').strip()
    if busca:
        # O collation utf8mb4_unicode_ci do MySQL já ignora acentos e
        # maiúsculas, então "acao" encontra "Ação".
        discos = discos.filter(Q(nome__icontains=busca) | Q(artista__icontains=busca))

    genero = parametros.get('genero', '').strip()
    if genero:
        if genero not in GENEROS:
            raise ValidationError({'genero': 'Escolha um gênero da lista.'})
        discos = discos.filter(genero=genero)

    nota = ler_nota(parametros, 'nota')
    if nota is not None:
        discos = discos.filter(nota=nota)

    nota_min = ler_nota(parametros, 'nota_min')
    if nota_min is not None:
        discos = discos.filter(nota__gte=nota_min)

    ordem = parametros.get('ordem', 'recentes').strip() or 'recentes'
    if ordem not in ORDENACOES:
        raise ValidationError({'ordem': 'Use recentes, nota, nome ou ano.'})
    return discos.order_by(*ORDENACOES[ordem])
