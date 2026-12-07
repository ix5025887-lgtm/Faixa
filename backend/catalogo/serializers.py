"""
Serializers da API do FAIXA.

Um serializer converte os dados recebidos em JSON/formulário para objetos do
Django (validando tudo no caminho) e converte os objetos de volta para JSON.
É aqui que ficam as validações do back-end (RF12, RNF05, RNF10). Elas repetem
as regras do front-end: o front avisa o usuário rápido, e o back garante que
nada inválido chegue ao banco mesmo que alguém chame a API direto.
"""

from django.conf import settings
from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as ErroDjango
from django.db import transaction
from PIL import Image
from rest_framework import serializers

from .deezer import ErroDeezer, baixar_capa
from .models import GENEROS, Amizade, Disco, Usuario

# Formatos reais de imagem aceitos para a capa, como o Pillow os identifica.
FORMATOS_IMAGEM_ACEITOS = {'JPEG', 'PNG', 'WEBP'}


def apagar_arquivo_depois_de_salvar(armazenamento, nome):
    """Apaga um arquivo do disco só depois que a transação for confirmada.

    Assim, se algo der errado ao salvar no banco, a capa antiga não é perdida
    (RNF06, RNF07).
    """
    if nome:
        transaction.on_commit(lambda: armazenamento.delete(nome))


def validar_imagem_enviada(arquivo, rotulo):
    """Confere tamanho, extensão e conteúdo real de uma imagem (RNF10).

    Usada na capa dos discos e na foto de perfil. A extensão sozinha não
    basta: alguém pode renomear um GIF ou um arquivo qualquer para .jpg.
    Por isso abrimos a imagem com o Pillow e verificamos o formato verdadeiro.
    "rotulo" entra nas mensagens: "A capa" ou "A foto".
    """
    if arquivo is None:
        return arquivo

    if arquivo.size > settings.TAMANHO_MAXIMO_CAPA:
        raise serializers.ValidationError(f'{rotulo} deve ter no máximo 5 MB.')

    extensao = arquivo.name.rsplit('.', 1)[-1].lower() if '.' in arquivo.name else ''
    if extensao not in settings.FORMATOS_CAPA:
        raise serializers.ValidationError(f'{rotulo} deve ser um arquivo JPG, PNG ou WEBP.')

    try:
        arquivo.seek(0)
        with Image.open(arquivo) as imagem:
            formato = imagem.format
            imagem.verify()  # detecta arquivos corrompidos
    except Exception:
        raise serializers.ValidationError('Envie uma imagem JPG, PNG ou WEBP válida.')
    finally:
        arquivo.seek(0)

    if formato not in FORMATOS_IMAGEM_ACEITOS:
        raise serializers.ValidationError(f'{rotulo} deve ser um arquivo JPG, PNG ou WEBP.')
    return arquivo


def url_da_imagem(campo, request):
    """Endereço completo de uma imagem salva (ou None), para o front-end
    em outra porta conseguir carregá-la."""
    if not campo:
        return None
    return request.build_absolute_uri(campo.url) if request else campo.url


# ---------------------------------------------------------------------------
# Autenticação e perfil
# ---------------------------------------------------------------------------

class UsuarioSerializer(serializers.ModelSerializer):
    """Dados do usuário logado e edição do perfil (nome, bio e foto).

    O e-mail aparece, mas não pode ser alterado por aqui, igual ao front-end.
    A foto é enviada como arquivo (multipart). Para tirá-la, envie
    remover_foto=true. Para o endereço da foto vir completo, passe o
    request no contexto.
    """

    criado_em = serializers.DateTimeField(source='date_joined', read_only=True)
    remover_foto = serializers.BooleanField(write_only=True, required=False, default=False)

    class Meta:
        model = Usuario
        fields = ['id', 'nome', 'email', 'bio', 'foto', 'remover_foto', 'criado_em']
        read_only_fields = ['id', 'email']
        extra_kwargs = {
            'nome': {'error_messages': {
                'required': 'Informe seu nome.',
                'blank': 'Informe seu nome.',
            }},
            'foto': {'error_messages': {
                'invalid_image': 'Envie uma imagem JPG, PNG ou WEBP válida.',
                'invalid': 'Envie a foto como arquivo de imagem.',
                'empty': 'O arquivo da foto está vazio.',
            }},
        }

    def validate_foto(self, foto):
        return validar_imagem_enviada(foto, 'A foto')

    def update(self, usuario, dados):
        remover_foto = dados.pop('remover_foto', False)
        nova_foto = dados.get('foto')
        # Guarda o arquivo antigo antes de salvar a alteração
        nome_foto_antiga = usuario.foto.name if usuario.foto else ''
        armazenamento = usuario.foto.storage

        if remover_foto and not nova_foto:
            dados['foto'] = None

        usuario = super().update(usuario, dados)

        # Trocou ou removeu a foto: apaga o arquivo antigo de media/fotos/ (RNF07)
        nome_foto_atual = usuario.foto.name if usuario.foto else ''
        if nome_foto_antiga and nome_foto_antiga != nome_foto_atual:
            apagar_arquivo_depois_de_salvar(armazenamento, nome_foto_antiga)
        return usuario


class CadastroSerializer(serializers.Serializer):
    """Criação de conta com nome, e-mail e senha."""

    nome = serializers.CharField(
        max_length=80,
        error_messages={'required': 'Informe seu nome.', 'blank': 'Informe seu nome.'},
    )
    email = serializers.EmailField(
        max_length=254,
        error_messages={
            'required': 'Informe seu e-mail.',
            'blank': 'Informe seu e-mail.',
            'invalid': 'Informe um e-mail válido.',
        },
    )
    senha = serializers.CharField(
        write_only=True,
        trim_whitespace=False,  # espaços fazem parte da senha
        error_messages={'required': 'Crie uma senha.', 'blank': 'Crie uma senha.'},
    )

    def validate_email(self, email):
        email = email.strip().lower()
        if Usuario.objects.filter(email__iexact=email).exists():
            raise serializers.ValidationError('Já existe uma conta com este e-mail.')
        return email

    def validate(self, dados):
        # Usa as regras de senha do settings (mínimo de 6 caracteres, senhas
        # comuns demais, senha parecida com o e-mail etc.).
        usuario_provisorio = Usuario(email=dados['email'], nome=dados['nome'])
        try:
            validate_password(dados['senha'], user=usuario_provisorio)
        except ErroDjango as erro:
            raise serializers.ValidationError({'senha': list(erro.messages)})
        return dados

    def create(self, dados):
        return Usuario.objects.create_user(
            email=dados['email'],
            password=dados['senha'],
            nome=dados['nome'],
        )


class LoginSerializer(serializers.Serializer):
    """Confere e-mail e senha e devolve o usuário encontrado."""

    email = serializers.EmailField(error_messages={
        'required': 'Informe seu e-mail.',
        'blank': 'Informe seu e-mail.',
        'invalid': 'Informe um e-mail válido.',
    })
    senha = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        error_messages={'required': 'Informe sua senha.', 'blank': 'Informe sua senha.'},
    )

    def validate(self, dados):
        usuario = authenticate(
            request=self.context.get('request'),
            username=dados['email'].strip().lower(),
            password=dados['senha'],
        )
        if usuario is None:
            # Mensagem única de propósito: não revela se o e-mail existe.
            raise serializers.ValidationError('E-mail ou senha incorretos.')
        dados['usuario'] = usuario
        return dados


class ExcluirContaSerializer(serializers.Serializer):
    """Confirma a senha atual antes de excluir a conta (RNF05).

    Mesmo com o token, a senha é exigida: assim, alguém que pegue o
    computador com a sessão aberta não consegue apagar a conta.
    """

    senha = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        error_messages={
            'required': 'Digite sua senha atual para confirmar.',
            'blank': 'Digite sua senha atual para confirmar.',
        },
    )

    def validate_senha(self, senha):
        usuario = self.context['request'].user
        if not usuario.check_password(senha):
            raise serializers.ValidationError('Senha incorreta.')
        return senha


# ---------------------------------------------------------------------------
# Discos
# ---------------------------------------------------------------------------

class DiscoSerializer(serializers.ModelSerializer):
    """Leitura e gravação de um disco (RF01 a RF05, RF07, RF08, RF12).

    As regras de cada campo (tamanho, ano, gênero, nota, extensão e tamanho
    da capa) vêm dos validadores do model. Aqui só acrescentamos o que o
    model não consegue checar sozinho, como o formato real da imagem.
    """

    # Campo só de escrita: envie remover_capa=true na edição para tirar a capa.
    remover_capa = serializers.BooleanField(write_only=True, required=False, default=False)

    # Campo só de escrita (melhoria opcional): endereço de uma capa encontrada
    # em /api/deezer/buscar/. O back-end baixa a imagem e a salva em
    # media/capas/, como se fosse um upload. Ignorado se um arquivo for enviado.
    capa_url = serializers.URLField(
        write_only=True,
        required=False,
        allow_blank=True,
        max_length=500,
        error_messages={'invalid': 'Endereço de capa inválido.'},
    )

    class Meta:
        model = Disco
        fields = [
            'id', 'nome', 'artista', 'ano', 'genero', 'nota', 'review', 'capa',
            'remover_capa', 'capa_url', 'criado_em', 'atualizado_em',
        ]
        read_only_fields = ['id', 'criado_em', 'atualizado_em']
        extra_kwargs = {
            'nome': {'error_messages': {
                'required': 'Informe o nome do disco.',
                'blank': 'Informe o nome do disco.',
                'null': 'Informe o nome do disco.',
                'max_length': 'O nome pode ter no máximo 150 caracteres.',
            }},
            'artista': {'error_messages': {
                'max_length': 'O artista pode ter no máximo 150 caracteres.',
            }},
            'ano': {'error_messages': {
                'required': 'Informe o ano de lançamento.',
                'null': 'Informe o ano de lançamento.',
                'invalid': 'O ano precisa ser um número inteiro.',
            }},
            'genero': {'error_messages': {
                'required': 'Escolha um gênero.',
                'null': 'Escolha um gênero.',
                'invalid_choice': 'Escolha um gênero da lista.',
            }},
            'nota': {'error_messages': {
                'required': 'Dê uma nota de 1 a 5 estrelas.',
                'null': 'Dê uma nota de 1 a 5 estrelas.',
                'invalid': 'Dê uma nota de 1 a 5 estrelas.',
                'min_value': 'Dê uma nota de 1 a 5 estrelas.',
                'max_value': 'Dê uma nota de 1 a 5 estrelas.',
            }},
            'review': {'error_messages': {
                'max_length': 'A review pode ter no máximo 5000 caracteres.',
            }},
            'capa': {'error_messages': {
                'invalid_image': 'Envie uma imagem JPG, PNG ou WEBP válida.',
                'invalid': 'Envie a capa como arquivo de imagem.',
                'empty': 'O arquivo da capa está vazio.',
            }},
        }

    def validate_nota(self, nota):
        # Garante a mensagem amigável também para os validadores do model.
        if not 1 <= nota <= 5:
            raise serializers.ValidationError('Dê uma nota de 1 a 5 estrelas.')
        return nota

    def validate_genero(self, genero):
        if genero not in GENEROS:
            raise serializers.ValidationError('Escolha um gênero da lista.')
        return genero

    def validate_capa(self, capa):
        """Confere tamanho, extensão e conteúdo real da imagem (RNF10)."""
        return validar_imagem_enviada(capa, 'A capa')

    def validar_disco_repetido(self, dados):
        """Impede o mesmo disco duas vezes na conta: mesmo nome e artista.

        Na edição, se o campo não foi enviado, usa o valor atual do disco.
        A comparação ignora maiúsculas e acentos por causa do collation do
        MySQL. O banco também tem uma restrição única como garantia (RNF06).
        """
        request = self.context.get('request')
        if request is None:
            return
        nome = dados.get('nome', self.instance.nome if self.instance else '')
        artista = dados.get('artista', self.instance.artista if self.instance else '')

        repetidos = Disco.objects.filter(usuario=request.user, nome=nome, artista=artista)
        if self.instance is not None:
            repetidos = repetidos.exclude(pk=self.instance.pk)
        if repetidos.exists():
            raise serializers.ValidationError({
                'nome': 'Você já tem este disco no catálogo (mesmo nome e artista).',
            })

    def validate(self, dados):
        """Se veio capa_url (e nenhum arquivo), baixa a capa do Deezer.

        Este método roda só depois que todos os outros campos foram
        validados, então nada é baixado se o formulário tiver erros.
        """
        self.validar_disco_repetido(dados)

        capa_url = dados.pop('capa_url', '')
        if capa_url and not dados.get('capa'):
            try:
                arquivo = baixar_capa(capa_url)
            except ErroDeezer as erro:
                raise serializers.ValidationError({'capa': str(erro)})
            # Mesmas regras do upload: tamanho, extensão e formato real (RNF10)
            try:
                dados['capa'] = self.validate_capa(arquivo)
            except serializers.ValidationError as erro:
                raise serializers.ValidationError({'capa': erro.detail})
            dados['remover_capa'] = False
        return dados

    def create(self, dados):
        dados.pop('remover_capa', None)
        return super().create(dados)

    def update(self, disco, dados):
        remover_capa = dados.pop('remover_capa', False)
        nova_capa = dados.get('capa')
        # Guarda o nome do arquivo antigo antes de salvar a alteração.
        nome_capa_antiga = disco.capa.name if disco.capa else ''
        armazenamento = disco.capa.storage

        if remover_capa and not nova_capa:
            dados['capa'] = None

        disco = super().update(disco, dados)

        # Trocou ou removeu a capa: apaga o arquivo antigo para não deixar
        # imagens órfãs na pasta media/capas/ (RNF07).
        nome_capa_atual = disco.capa.name if disco.capa else ''
        if nome_capa_antiga and nome_capa_antiga != nome_capa_atual:
            apagar_arquivo_depois_de_salvar(armazenamento, nome_capa_antiga)
        return disco


# ---------------------------------------------------------------------------
# Recuperação de senha (extra, fora dos RFs oficiais)
# ---------------------------------------------------------------------------

class EsqueciSenhaSerializer(serializers.Serializer):
    email = serializers.EmailField(error_messages={
        'required': 'Informe seu e-mail.',
        'blank': 'Informe seu e-mail.',
        'invalid': 'Informe um e-mail válido.',
    })


class RedefinirSenhaSerializer(serializers.Serializer):
    email = serializers.EmailField(error_messages={
        'required': 'Informe seu e-mail.',
        'blank': 'Informe seu e-mail.',
        'invalid': 'Informe um e-mail válido.',
    })
    codigo = serializers.RegexField(
        r'^\d{6}$',
        error_messages={
            'required': 'Informe o código recebido por e-mail.',
            'blank': 'Informe o código recebido por e-mail.',
            'invalid': 'O código tem 6 números.',
        },
    )
    nova_senha = serializers.CharField(
        write_only=True,
        trim_whitespace=False,
        error_messages={'required': 'Crie uma nova senha.', 'blank': 'Crie uma nova senha.'},
    )

    def validate(self, dados):
        # Mesmas regras de senha do cadastro (mínimo de 6, senhas comuns etc.)
        usuario = Usuario.objects.filter(email__iexact=dados['email'].strip()).first()
        try:
            validate_password(dados['nova_senha'], user=usuario)
        except ErroDjango as erro:
            raise serializers.ValidationError({'nova_senha': list(erro.messages)})
        return dados


# ---------------------------------------------------------------------------
# Amizades (extra, fora dos RFs oficiais)
# ---------------------------------------------------------------------------

def situacao_da_amizade(amizade, eu):
    """Resume a relação com outra pessoa, do ponto de vista de "eu":
    nenhuma, enviado (eu convidei), recebido (me convidaram) ou amigos."""
    if amizade is None:
        return 'nenhuma'
    if amizade.status == Amizade.ACEITA:
        return 'amigos'
    return 'enviado' if amizade.remetente_id == eu.pk else 'recebido'


class PessoaSerializer(serializers.ModelSerializer):
    """Dados públicos de outro usuário: nunca mostra o e-mail.

    Espera no contexto:
    - "eu": o usuário logado;
    - "amizades": dicionário {id da outra pessoa: Amizade} com as relações de "eu";
    - "request": para o endereço da foto vir completo.
    A consulta deve trazer total_discos (annotate com Count).
    """

    total_discos = serializers.IntegerField(read_only=True)
    situacao = serializers.SerializerMethodField()
    amizade_id = serializers.SerializerMethodField()
    foto = serializers.SerializerMethodField()

    class Meta:
        model = Usuario
        fields = ['id', 'nome', 'bio', 'foto', 'total_discos', 'situacao', 'amizade_id']

    def get_foto(self, pessoa):
        return url_da_imagem(pessoa.foto, self.context.get('request'))

    def _amizade(self, pessoa):
        return self.context.get('amizades', {}).get(pessoa.pk)

    def get_situacao(self, pessoa):
        return situacao_da_amizade(self._amizade(pessoa), self.context['eu'])

    def get_amizade_id(self, pessoa):
        amizade = self._amizade(pessoa)
        return amizade.pk if amizade else None


class ConviteSerializer(serializers.ModelSerializer):
    """Um convite pendente, mostrando a outra pessoa envolvida."""

    pessoa = serializers.SerializerMethodField()

    class Meta:
        model = Amizade
        fields = ['id', 'criado_em', 'pessoa']

    def get_pessoa(self, amizade):
        outro = amizade.outro_usuario(self.context['eu'])
        return {
            'id': outro.pk,
            'nome': outro.nome,
            'bio': outro.bio,
            'foto': url_da_imagem(outro.foto, self.context.get('request')),
        }


class EnviarConviteSerializer(serializers.Serializer):
    usuario_id = serializers.UUIDField(error_messages={
        'required': 'Informe para quem é o convite.',
        'invalid': 'Usuário inválido.',
    })
