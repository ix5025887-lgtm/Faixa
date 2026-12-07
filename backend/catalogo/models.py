"""
Modelos do FAIXA: Usuario e Disco.

As regras seguem a seção 5 do CLAUDE.md e são as mesmas do front-end
(script.js). Elas são garantidas em duas camadas:

1. Validadores do Django: rodam no formulário do admin e no serializer da API
   e devolvem mensagens de erro claras ao usuário (RF12, RNF05).
2. Restrições (CHECK) no próprio MySQL: mesmo que algum código esqueça de
   validar, o banco recusa dados fora das regras (RNF06).
"""

import uuid
from pathlib import Path

from django.conf import settings
from django.contrib.auth.models import AbstractUser, BaseUserManager
from django.core.exceptions import ValidationError
from django.core.validators import (
    FileExtensionValidator,
    MaxLengthValidator,
    MaxValueValidator,
    MinLengthValidator,
    MinValueValidator,
)
from django.db import models
from django.db.models import Q
from django.db.models.functions import Greatest, Least, Length
from django.db.models.lookups import LessThanOrEqual
from django.utils import timezone


# ---------------------------------------------------------------------------
# Constantes compartilhadas com o front-end
# ---------------------------------------------------------------------------

ANO_MINIMO = 1900
NOTA_MINIMA = 1
NOTA_MAXIMA = 5
LIMITE_NOME = 150
LIMITE_ARTISTA = 150
LIMITE_REVIEW = 5000

# Lista oficial de gêneros. O valor salvo no banco é o próprio nome do
# gênero, exatamente como o front-end já usa.
GENEROS = [
    'Rock', 'Pop', 'MPB', 'Samba', 'Bossa Nova', 'Jazz', 'Blues', 'Hip-Hop',
    'R&B / Soul', 'Eletrônica', 'Funk', 'Reggae', 'Metal', 'Punk', 'Indie',
    'Folk', 'Clássica', 'Forró', 'Sertanejo', 'Pagode', 'Axé', 'Outro',
]
OPCOES_GENERO = [(genero, genero) for genero in GENEROS]


# ---------------------------------------------------------------------------
# Validadores
# ---------------------------------------------------------------------------

def validar_ano(valor):
    """Aceita anos de 1900 até o ano atual + 1 (lançamentos anunciados).

    O limite superior muda a cada ano, por isso é verificado aqui e não
    numa restrição fixa do banco.
    """
    ano_maximo = timezone.now().year + 1
    if valor < ANO_MINIMO or valor > ano_maximo:
        raise ValidationError(
            f'Informe um ano entre {ANO_MINIMO} e {ano_maximo}.',
            code='ano_invalido',
        )


def validar_tamanho_capa(arquivo):
    """Recusa capas maiores que o limite definido no settings (RNF10)."""
    limite = settings.TAMANHO_MAXIMO_CAPA
    if arquivo.size > limite:
        raise ValidationError(
            f'A capa deve ter no máximo {limite // (1024 * 1024)} MB.',
            code='capa_grande_demais',
        )


def caminho_da_capa(disco, nome_arquivo):
    """Salva a capa como media/capas/<id do disco>.<extensão>.

    Usar o id do disco no nome evita conflito entre arquivos com o mesmo
    nome e deixa claro a qual disco cada capa pertence (RNF07).
    """
    extensao = Path(nome_arquivo).suffix.lower()
    return f'capas/{disco.id}{extensao}'


def caminho_da_foto(usuario, nome_arquivo):
    """Salva a foto de perfil como media/fotos/<id do usuário>.<extensão>."""
    extensao = Path(nome_arquivo).suffix.lower()
    return f'fotos/{usuario.id}{extensao}'


# ---------------------------------------------------------------------------
# Usuário
# ---------------------------------------------------------------------------

class GerenciadorUsuario(BaseUserManager):
    """Cria usuários usando o e-mail no lugar do nome de usuário."""

    use_in_migrations = True

    def _criar(self, email, senha, **campos):
        if not email:
            raise ValueError('O e-mail é obrigatório.')
        usuario = self.model(email=self.normalize_email(email).lower(), **campos)
        usuario.set_password(senha)  # guarda só o hash da senha, nunca o texto
        usuario.save(using=self._db)
        return usuario

    def create_user(self, email, password=None, **campos):
        campos.setdefault('is_staff', False)
        campos.setdefault('is_superuser', False)
        return self._criar(email, password, **campos)

    def create_superuser(self, email, password=None, **campos):
        campos['is_staff'] = True
        campos['is_superuser'] = True
        return self._criar(email, password, **campos)


class Usuario(AbstractUser):
    """Conta de quem cataloga os discos.

    Herda do usuário padrão do Django (senha com hash, permissões do admin),
    mas troca o login por e-mail e acrescenta o nome de exibição e a bio
    usados na tela de perfil.
    """

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    email = models.EmailField('e-mail', unique=True)
    nome = models.CharField('nome', max_length=80)
    bio = models.CharField('bio', max_length=300, blank=True, default='')
    # Foto de perfil (extra, fora dos RFs): mesmas regras da capa dos discos.
    # O navegador já envia a foto recortada em quadrado e reduzida.
    foto = models.ImageField(
        'foto de perfil',
        upload_to=caminho_da_foto,
        blank=True,
        validators=[
            FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp']),
            validar_tamanho_capa,
        ],
    )

    # Campos do usuário padrão que o FAIXA não usa.
    username = None
    first_name = None
    last_name = None

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['nome']

    objects = GerenciadorUsuario()

    class Meta:
        verbose_name = 'usuário'
        verbose_name_plural = 'usuários'

    def __str__(self):
        return f'{self.nome} <{self.email}>'


# ---------------------------------------------------------------------------
# Disco
# ---------------------------------------------------------------------------

class Disco(models.Model):
    """Um disco do catálogo pessoal de um usuário (RF01 a RF05, RF13)."""

    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    usuario = models.ForeignKey(
        Usuario,
        on_delete=models.CASCADE,  # ao excluir a conta, os discos dela também saem
        related_name='discos',
        verbose_name='usuário',
    )
    nome = models.CharField(
        'nome',
        max_length=LIMITE_NOME,
        validators=[MinLengthValidator(1)],
    )
    artista = models.CharField(
        'artista',
        max_length=LIMITE_ARTISTA,
        blank=True,
        default='',
    )
    ano = models.PositiveSmallIntegerField(
        'ano de lançamento',
        validators=[validar_ano],
    )
    genero = models.CharField(
        'gênero',
        max_length=20,
        choices=OPCOES_GENERO,
    )
    nota = models.PositiveSmallIntegerField(
        'nota',
        validators=[MinValueValidator(NOTA_MINIMA), MaxValueValidator(NOTA_MAXIMA)],
    )
    review = models.TextField(
        'review',
        blank=True,
        default='',
        validators=[MaxLengthValidator(LIMITE_REVIEW)],
    )
    capa = models.ImageField(
        'capa',
        upload_to=caminho_da_capa,
        blank=True,
        validators=[
            FileExtensionValidator(['jpg', 'jpeg', 'png', 'webp']),
            validar_tamanho_capa,
        ],
    )
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    atualizado_em = models.DateTimeField('atualizado em', auto_now=True)

    class Meta:
        verbose_name = 'disco'
        verbose_name_plural = 'discos'
        ordering = ['-criado_em']  # catálogo mostra os mais recentes primeiro
        indexes = [
            # Acelera a listagem do catálogo de cada usuário (RNF03).
            models.Index(fields=['usuario', '-criado_em'], name='disco_usuario_recentes'),
        ]
        constraints = [
            models.CheckConstraint(
                condition=~Q(nome=''),
                name='disco_nome_obrigatorio',
            ),
            models.CheckConstraint(
                condition=Q(ano__gte=ANO_MINIMO),
                name='disco_ano_minimo',
            ),
            models.CheckConstraint(
                condition=Q(genero__in=GENEROS),
                name='disco_genero_valido',
            ),
            models.CheckConstraint(
                condition=Q(nota__gte=NOTA_MINIMA, nota__lte=NOTA_MAXIMA),
                name='disco_nota_1_a_5',
            ),
            models.CheckConstraint(
                # CHAR_LENGTH(review) <= 5000
                condition=LessThanOrEqual(Length('review'), LIMITE_REVIEW),
                name='disco_review_ate_5000',
            ),
            # Um usuário não pode ter o mesmo disco duas vezes: mesmo nome e
            # mesmo artista. Como o collation do banco é utf8mb4_unicode_ci,
            # a comparação já ignora maiúsculas e acentos ("Ação" = "acao").
            models.UniqueConstraint(
                fields=['usuario', 'nome', 'artista'],
                name='disco_unico_por_usuario',
                violation_error_message='Você já tem este disco no catálogo.',
            ),
        ]

    def __str__(self):
        return f'{self.nome} ({self.ano})'

    def clean(self):
        # Remove espaços nas pontas para "   " não contar como nome válido.
        self.nome = (self.nome or '').strip()
        self.artista = (self.artista or '').strip()
        if not self.nome:
            raise ValidationError({'nome': 'Informe o nome do disco.'})


# ---------------------------------------------------------------------------
# Recuperação de senha (extra, fora dos RFs oficiais)
# ---------------------------------------------------------------------------

class CodigoRecuperacao(models.Model):
    """Código de 6 dígitos enviado por e-mail para redefinir a senha.

    O código nunca é guardado em texto puro: salvamos só o hash, como uma
    senha. Assim, quem tiver acesso ao banco não consegue usar os códigos.
    """

    MINUTOS_VALIDADE = 15
    MAX_TENTATIVAS = 5

    usuario = models.ForeignKey(
        Usuario,
        on_delete=models.CASCADE,
        related_name='codigos_recuperacao',
        verbose_name='usuário',
    )
    codigo_hash = models.CharField('hash do código', max_length=128)
    criado_em = models.DateTimeField('criado em', auto_now_add=True)
    expira_em = models.DateTimeField('expira em')
    tentativas = models.PositiveSmallIntegerField('tentativas erradas', default=0)
    usado = models.BooleanField('já usado', default=False)

    class Meta:
        verbose_name = 'código de recuperação'
        verbose_name_plural = 'códigos de recuperação'
        ordering = ['-criado_em']

    def __str__(self):
        return f'Código de {self.usuario.email} ({self.criado_em:%d/%m/%Y %H:%M})'

    def esta_valido(self):
        """Ainda pode ser usado: não expirou, não foi usado e não esgotou as tentativas."""
        return (
            not self.usado
            and self.tentativas < self.MAX_TENTATIVAS
            and timezone.now() < self.expira_em
        )


# ---------------------------------------------------------------------------
# Amizades (extra, fora dos RFs oficiais)
# ---------------------------------------------------------------------------

class Amizade(models.Model):
    """Convite de amizade entre dois usuários.

    - remetente: quem enviou o convite; destinatario: quem recebeu.
    - status "pendente" até o destinatário aceitar; depois, "aceita".
    - Recusar ou cancelar um convite apaga o registro.
    - Se uma das contas for excluída, a amizade é apagada junto (CASCADE).

    Regras que ficam na API, e não no banco:
    - ninguém pode convidar a si mesmo. O MySQL não aceita uma restrição
      CHECK em colunas que têm ON DELETE CASCADE, e a cascata é mais
      importante aqui.
    """

    PENDENTE = 'pendente'
    ACEITA = 'aceita'
    OPCOES_STATUS = [(PENDENTE, 'Pendente'), (ACEITA, 'Aceita')]

    remetente = models.ForeignKey(
        Usuario,
        on_delete=models.CASCADE,
        related_name='convites_enviados',
        verbose_name='quem enviou',
    )
    destinatario = models.ForeignKey(
        Usuario,
        on_delete=models.CASCADE,
        related_name='convites_recebidos',
        verbose_name='quem recebeu',
    )
    status = models.CharField('situação', max_length=10, choices=OPCOES_STATUS, default=PENDENTE)
    criado_em = models.DateTimeField('enviado em', auto_now_add=True)
    aceito_em = models.DateTimeField('aceito em', null=True, blank=True)

    class Meta:
        verbose_name = 'amizade'
        verbose_name_plural = 'amizades'
        ordering = ['-criado_em']
        constraints = [
            # Um único registro por par de usuários, nos dois sentidos:
            # se A já convidou B, B não pode criar outro convite para A.
            # LEAST/GREATEST colocam o par sempre na mesma ordem.
            models.UniqueConstraint(
                Least('remetente', 'destinatario'),
                Greatest('remetente', 'destinatario'),
                name='amizade_unica_por_par',
                violation_error_message='Já existe um convite ou amizade entre vocês.',
            ),
            models.CheckConstraint(
                condition=Q(status__in=['pendente', 'aceita']),
                name='amizade_status_valido',
            ),
        ]

    def __str__(self):
        return f'{self.remetente.nome} → {self.destinatario.nome} ({self.status})'

    def outro_usuario(self, usuario):
        """Devolve a outra pessoa da amizade, do ponto de vista de "usuario"."""
        return self.destinatario if self.remetente_id == usuario.pk else self.remetente
