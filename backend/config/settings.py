"""
Configurações do back-end do FAIXA (Django + Django REST Framework).

Decisões principais:
- Dados sensíveis (SECRET_KEY, senha do MySQL) ficam no arquivo .env, nunca no
  código nem no Git (RNF05). Copie .env.example para .env e preencha.
- Banco MySQL `faixa_db` com charset utf8mb4, para guardar acentos e emojis
  das reviews sem perda (RF13, RNF06).
- STRICT_TRANS_TABLES faz o MySQL recusar dados inválidos em vez de cortá-los
  em silêncio (RNF06).
- ATOMIC_REQUESTS: cada requisição roda numa transação; se algo falhar no
  meio, nada fica salvo pela metade (RNF06).
- As capas ficam em media/capas/, vinculadas ao disco pelo campo de imagem
  (RF05, RNF07).
- Configurações agrupadas por assunto para facilitar alterações (RNF08).
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# Pasta backend/ (onde fica o manage.py).
BASE_DIR = Path(__file__).resolve().parent.parent

# Lê as variáveis do arquivo backend/.env.
load_dotenv(BASE_DIR / '.env')


def ler_lista(nome, padrao=''):
    """Lê uma variável de ambiente com valores separados por vírgula."""
    valor = os.getenv(nome, padrao)
    return [item.strip() for item in valor.split(',') if item.strip()]


# ---------------------------------------------------------------------------
# Segurança básica
# ---------------------------------------------------------------------------

SECRET_KEY = os.getenv('DJANGO_SECRET_KEY')
if not SECRET_KEY:
    raise RuntimeError('Defina DJANGO_SECRET_KEY no arquivo backend/.env.')

DEBUG = os.getenv('DJANGO_DEBUG', 'True') == 'True'

ALLOWED_HOSTS = ler_lista('DJANGO_ALLOWED_HOSTS', 'localhost,127.0.0.1')


# ---------------------------------------------------------------------------
# Aplicações
# ---------------------------------------------------------------------------

INSTALLED_APPS = [
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
    # Terceiros
    'rest_framework',
    'rest_framework.authtoken',  # tabela de tokens de login da API
    'corsheaders',
    # Do projeto
    'catalogo',
]

MIDDLEWARE = [
    # O CorsMiddleware precisa vir antes de qualquer middleware que gere
    # respostas, por isso fica no topo da lista.
    'corsheaders.middleware.CorsMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'config.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'config.wsgi.application'


# ---------------------------------------------------------------------------
# Banco de dados: MySQL (RF13, RNF06)
# ---------------------------------------------------------------------------

DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.mysql',
        'NAME': os.getenv('DB_NAME', 'faixa_db'),
        'USER': os.getenv('DB_USER', 'root'),
        'PASSWORD': os.getenv('DB_PASSWORD', ''),
        'HOST': os.getenv('DB_HOST', '127.0.0.1'),
        'PORT': os.getenv('DB_PORT', '3306'),
        'ATOMIC_REQUESTS': True,
        'OPTIONS': {
            'charset': 'utf8mb4',
            'init_command': "SET sql_mode='STRICT_TRANS_TABLES'",
        },
    }
}

DEFAULT_AUTO_FIELD = 'django.db.models.BigAutoField'

# Usuário próprio do FAIXA (login por e-mail, id UUID e bio). Precisa ser
# definido antes da primeira migração, porque o Django não permite trocar o
# modelo de usuário depois que as tabelas já existem.
AUTH_USER_MODEL = 'catalogo.Usuario'


# ---------------------------------------------------------------------------
# Validação de senhas no cadastro (RNF05)
# ---------------------------------------------------------------------------

AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator'},
    # Mínimo de 6 caracteres, igual ao SENHA_MIN do front-end.
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
        'OPTIONS': {'min_length': 6},
    },
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator'},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator'},
]


# ---------------------------------------------------------------------------
# Idioma e fuso horário
# ---------------------------------------------------------------------------

LANGUAGE_CODE = 'pt-br'
TIME_ZONE = 'America/Bahia'
USE_I18N = True
USE_TZ = True


# ---------------------------------------------------------------------------
# Arquivos estáticos e mídia (capas dos discos — RF05, RNF07, RNF10)
# ---------------------------------------------------------------------------

STATIC_URL = 'static/'

# Os arquivos enviados ficam em backend/media/. As capas vão para a
# subpasta media/capas/ (definida no upload_to do model).
MEDIA_URL = '/media/'
MEDIA_ROOT = BASE_DIR / 'media'

# Limite de tamanho das capas (RNF10): 5 MB, igual ao front-end.
TAMANHO_MAXIMO_CAPA = 5 * 1024 * 1024
FORMATOS_CAPA = ['jpg', 'jpeg', 'png', 'webp']

# Limite do corpo da requisição um pouco acima do tamanho da capa, para
# caber a imagem mais os outros campos do formulário.
DATA_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 6 * 1024 * 1024


# ---------------------------------------------------------------------------
# CORS: libera o front-end local a chamar a API
# ---------------------------------------------------------------------------

# Por padrão, aceita o Live Server do VS Code (porta 5500) e o
# "python -m http.server" (porta 8080). Outras origens podem ser
# adicionadas em CORS_ORIGENS no .env, separadas por vírgula.
CORS_ALLOWED_ORIGINS = ler_lista(
    'CORS_ORIGENS',
    'http://127.0.0.1:5500,http://localhost:5500,'
    'http://127.0.0.1:8080,http://localhost:8080',
)


# ---------------------------------------------------------------------------
# E-mail (código de "esqueci a senha")
# ---------------------------------------------------------------------------

# Sem EMAIL_HOST no .env, os e-mails são só impressos no terminal do Django
# (bom para desenvolver e apresentar). Preenchendo EMAIL_HOST e os demais
# dados de um servidor SMTP (ex.: Gmail com "senha de app"), o envio é real.
EMAIL_HOST = os.getenv('EMAIL_HOST', '')
if EMAIL_HOST:
    EMAIL_BACKEND = 'django.core.mail.backends.smtp.EmailBackend'
    EMAIL_PORT = int(os.getenv('EMAIL_PORT', '587'))
    EMAIL_HOST_USER = os.getenv('EMAIL_HOST_USER', '')
    EMAIL_HOST_PASSWORD = os.getenv('EMAIL_HOST_PASSWORD', '')
    EMAIL_USE_TLS = os.getenv('EMAIL_USE_TLS', 'True') == 'True'
    EMAIL_TIMEOUT = 10
else:
    EMAIL_BACKEND = 'django.core.mail.backends.console.EmailBackend'

DEFAULT_FROM_EMAIL = os.getenv('EMAIL_REMETENTE', 'FAIXA <nao-responda@faixa.local>')


# ---------------------------------------------------------------------------
# Django REST Framework
# ---------------------------------------------------------------------------

REST_FRAMEWORK = {
    # A API responde sempre em JSON.
    'DEFAULT_RENDERER_CLASSES': [
        'rest_framework.renderers.JSONRenderer',
        'rest_framework.renderers.BrowsableAPIRenderer',
    ],
    # JSON para dados comuns; multipart para o envio da capa.
    'DEFAULT_PARSER_CLASSES': [
        'rest_framework.parsers.JSONParser',
        'rest_framework.parsers.MultiPartParser',
        'rest_framework.parsers.FormParser',
    ],
    # Paginação do catálogo, para não carregar tudo de uma vez (RNF03).
    'DEFAULT_PAGINATION_CLASS': 'rest_framework.pagination.PageNumberPagination',
    'PAGE_SIZE': 24,
    # Login por token: o front-end guarda o token e o envia no cabeçalho
    # "Authorization: Token <token>". Não usa cookies, então não precisa de
    # CSRF, o que simplifica a chamada a partir de outra porta.
    'DEFAULT_AUTHENTICATION_CLASSES': [
        'rest_framework.authentication.TokenAuthentication',
    ],
    # Por padrão, toda rota exige login. As rotas de cadastro e login
    # liberam o acesso explicitamente.
    'DEFAULT_PERMISSION_CLASSES': [
        'rest_framework.permissions.IsAuthenticated',
    ],
    # Limita tentativas de cadastro e login para dificultar ataques de
    # força bruta contra senhas (RNF05).
    'DEFAULT_THROTTLE_RATES': {
        'autenticacao': '20/minute',
        # Buscas no Deezer por usuário (a API pública tem limite de uso)
        'deezer': '30/minute',
        # Buscas de outros usuários (dificulta varrer todos os cadastros)
        'busca_pessoas': '60/minute',
        # Capas do carrossel da tela de login (rota pública, por IP)
        'destaques': '60/minute',
    },
}
