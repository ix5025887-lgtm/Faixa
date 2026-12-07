"""
Integração com a API pública do Deezer (melhoria opcional, fora dos RFs).

Serve para o usuário preencher o formulário de disco automaticamente:
1. buscar_albuns() consulta o Deezer pelo nome e devolve nome, artista, ano
   e endereço da capa em alta resolução (1000×1000).
2. baixar_capa() baixa a capa escolhida para o back-end salvar em
   media/capas/, como se o usuário tivesse feito o upload (RF05, RNF07).

As consultas à API do Deezer passam pelo Django, que faz o papel de
intermediário ("proxy"). Assim evitamos problemas de CORS no front e
controlamos o que é baixado e salvo (RNF05). Só as miniaturas da lista de
resultados são carregadas pelo navegador direto do servidor de imagens do
Deezer, como qualquer <img> da web.

Documentação da API: https://developers.deezer.com/api
"""

import hashlib
from urllib.parse import urlparse

import requests
from django.conf import settings
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.utils import timezone

URL_API = 'https://api.deezer.com'
TEMPO_LIMITE = 6          # segundos de espera por resposta do Deezer
MAX_RESULTADOS = 5        # o ano exige uma consulta extra por álbum
CACHE_SEGUNDOS = 60 * 60  # buscas iguais em menos de 1 hora não vão ao Deezer

# Capas em destaque na tela de login: músicas mais ouvidas no Deezer.
MAX_DESTAQUES = 10
CACHE_DESTAQUES = 6 * 60 * 60  # o ranking muda pouco; consulta o Deezer no máximo a cada 6 horas
CHAVE_CACHE_DESTAQUES = 'deezer:destaques'

# Só baixamos imagens dos servidores de capas do Deezer. Isso impede que
# alguém use o campo capa_url para fazer o servidor baixar qualquer endereço
# (ataque conhecido como SSRF).
HOSTS_DE_CAPA = ('.dzcdn.net',)


class ErroDeezer(Exception):
    """Falha ao falar com o Deezer. A mensagem pode ser mostrada ao usuário."""


def _pedir_json(caminho, params=None):
    """Faz um GET na API do Deezer e devolve o JSON, ou lança ErroDeezer."""
    try:
        resposta = requests.get(f'{URL_API}{caminho}', params=params, timeout=TEMPO_LIMITE)
        resposta.raise_for_status()
        dados = resposta.json()
    except (requests.RequestException, ValueError):
        raise ErroDeezer('Não foi possível consultar o Deezer agora. Tente novamente em instantes.')

    # O Deezer responde 200 mesmo com erro, trazendo {"error": {...}} no corpo.
    if isinstance(dados, dict) and 'error' in dados:
        raise ErroDeezer('O Deezer recusou a consulta. Tente novamente em instantes.')
    return dados


def _ler_ano(data_lancamento):
    """Converte '1972-03-01' em 1972. Devolve None se a data for inválida
    ou estiver fora da regra do FAIXA (1900 até o ano atual + 1)."""
    try:
        ano = int(str(data_lancamento)[:4])
    except (TypeError, ValueError):
        return None
    return ano if 1900 <= ano <= timezone.now().year + 1 else None


def _buscar_ano(album_id):
    """A busca do Deezer não traz a data; ela vem só nos detalhes do álbum."""
    try:
        detalhes = _pedir_json(f'/album/{album_id}')
    except ErroDeezer:
        return None  # sem o ano, o resultado continua útil
    return _ler_ano(detalhes.get('release_date'))


def buscar_albuns(termo):
    """Busca álbuns pelo nome e devolve uma lista de dicionários com
    deezer_id, nome, artista, ano (pode ser None) e capa_url."""
    termo = termo.strip()
    # A chave do cache não pode ter espaços nem acentos, então usamos um
    # "resumo" (hash) do texto buscado.
    resumo = hashlib.sha256(termo.lower().encode('utf-8')).hexdigest()
    chave_cache = f'deezer:busca:{resumo}'
    em_cache = cache.get(chave_cache)
    if em_cache is not None:
        return em_cache

    dados = _pedir_json('/search/album', {'q': termo, 'limit': MAX_RESULTADOS})

    resultados = []
    for album in dados.get('data', [])[:MAX_RESULTADOS]:
        resultados.append({
            'deezer_id': album.get('id'),
            'nome': (album.get('title') or '')[:150],
            'artista': ((album.get('artist') or {}).get('name') or '')[:150],
            'ano': _buscar_ano(album.get('id')),
            # cover_xl é a maior versão (1000×1000); as outras são reserva
            'capa_url': album.get('cover_xl') or album.get('cover_big') or '',
        })

    cache.set(chave_cache, resultados, CACHE_SEGUNDOS)
    return resultados


def url_de_capa_permitida(url):
    """Aceita só endereços https dos servidores de capas do Deezer."""
    partes = urlparse(url or '')
    host = (partes.hostname or '').lower()
    return partes.scheme == 'https' and host.endswith(HOSTS_DE_CAPA)


def baixar_capa(url):
    """Baixa a capa do Deezer e devolve um arquivo pronto para o ImageField.

    O download é feito em partes e interrompido se passar do limite de 5 MB,
    para não ocupar memória à toa. A checagem de formato real da imagem
    (JPG, PNG ou WEBP) acontece depois, no serializer, igual ao upload.
    """
    if not url_de_capa_permitida(url):
        raise ErroDeezer('Endereço de capa inválido. Use uma capa encontrada pela busca do Deezer.')

    limite = settings.TAMANHO_MAXIMO_CAPA
    try:
        # allow_redirects=False: um redirecionamento poderia levar a outro servidor
        with requests.get(url, timeout=TEMPO_LIMITE, stream=True, allow_redirects=False) as resposta:
            resposta.raise_for_status()
            if resposta.status_code != 200:
                raise ErroDeezer('Não foi possível baixar a capa do Deezer.')
            conteudo = bytearray()
            for pedaco in resposta.iter_content(chunk_size=64 * 1024):
                conteudo.extend(pedaco)
                if len(conteudo) > limite:
                    raise ErroDeezer('A capa do Deezer passa de 5 MB e não pode ser usada.')
            tipo = resposta.headers.get('Content-Type', 'image/jpeg')
    except requests.RequestException:
        raise ErroDeezer('Não foi possível baixar a capa do Deezer. Tente novamente.')

    extensao = {'image/png': 'png', 'image/webp': 'webp'}.get(tipo.split(';')[0].strip(), 'jpg')
    return SimpleUploadedFile(f'capa-deezer.{extensao}', bytes(conteudo), content_type=tipo)


def capas_em_destaque():
    """Capas dos álbuns das músicas mais ouvidas no Deezer agora (ranking).

    Usadas no carrossel da tela de login. Cada item traz a música, o artista
    e o endereço da capa (1000×1000). Álbuns repetidos (duas músicas do mesmo
    disco) aparecem só uma vez. O resultado fica 6 horas no cache.
    """
    em_cache = cache.get(CHAVE_CACHE_DESTAQUES)
    if em_cache is not None:
        return em_cache

    dados = _pedir_json('/chart/0/tracks', {'limit': 30})

    capas = []
    albuns_vistos = set()
    for faixa in dados.get('data', []):
        album = faixa.get('album') or {}
        capa_url = album.get('cover_xl') or album.get('cover_big') or ''
        # Só endereços dos servidores de capas do Deezer, sem repetir álbum
        if not url_de_capa_permitida(capa_url) or album.get('id') in albuns_vistos:
            continue
        albuns_vistos.add(album.get('id'))
        capas.append({
            'musica': (faixa.get('title_short') or faixa.get('title') or '')[:150],
            'artista': ((faixa.get('artist') or {}).get('name') or '')[:150],
            'capa_url': capa_url,
        })
        if len(capas) == MAX_DESTAQUES:
            break

    cache.set(CHAVE_CACHE_DESTAQUES, capas, CACHE_DESTAQUES)
    return capas
