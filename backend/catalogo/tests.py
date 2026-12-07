"""
Testes da API do FAIXA.

Rodar com:  python manage.py test catalogo
O Django cria um banco temporário (test_faixa_db), roda os testes e o apaga
no final; o faixa_db de verdade não é tocado. As capas de teste vão para
uma pasta temporária.
"""

import io
import uuid
import shutil
import tempfile

from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.utils import timezone
from PIL import Image
from rest_framework import status
from rest_framework.authtoken.models import Token
from rest_framework.test import APITestCase

from .models import Disco, Usuario

PASTA_MEDIA_TESTE = tempfile.mkdtemp()


def criar_imagem(nome='capa.jpg', formato='JPEG', tamanho=(50, 50)):
    """Gera uma imagem pequena em memória para simular o upload."""
    buffer = io.BytesIO()
    Image.new('RGB', tamanho, 'teal').save(buffer, formato)
    return SimpleUploadedFile(nome, buffer.getvalue(), content_type=f'image/{formato.lower()}')


def dados_disco(**alteracoes):
    dados = {'nome': 'Clube da Esquina', 'artista': 'Milton Nascimento',
             'ano': 1972, 'genero': 'MPB', 'nota': 5, 'review': 'Obra-prima.'}
    dados.update(alteracoes)
    return dados


@override_settings(MEDIA_ROOT=PASTA_MEDIA_TESTE)
class BaseTeste(APITestCase):
    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        shutil.rmtree(PASTA_MEDIA_TESTE, ignore_errors=True)

    def setUp(self):
        cache.clear()  # zera o limite de tentativas de login entre os testes

    def entrar_como(self, email='ana@exemplo.com', nome='Ana'):
        usuario = Usuario.objects.create_user(email, 'senha-boa-123', nome=nome)
        resposta = self.client.post('/api/auth/login/', {'email': email, 'senha': 'senha-boa-123'})
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {resposta.data['token']}")
        return usuario


class AutenticacaoTeste(BaseTeste):
    def test_cadastro_devolve_token_e_guarda_hash(self):
        resposta = self.client.post('/api/auth/cadastro/', {
            'nome': 'Ana', 'email': '  Ana@Exemplo.com ', 'senha': 'senha-boa-123'})
        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED)
        self.assertIn('token', resposta.data)
        self.assertEqual(resposta.data['usuario']['email'], 'ana@exemplo.com')
        self.assertNotIn('senha', resposta.data['usuario'])
        usuario = Usuario.objects.get()
        self.assertNotEqual(usuario.password, 'senha-boa-123')

    def test_cadastro_recusa_campos_vazios(self):
        resposta = self.client.post('/api/auth/cadastro/', {'nome': ' ', 'email': '', 'senha': ''})
        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(set(resposta.data), {'nome', 'email', 'senha'})

    def test_cadastro_recusa_email_repetido_e_senha_curta(self):
        Usuario.objects.create_user('ana@exemplo.com', 'senha-boa-123', nome='Ana')
        resposta = self.client.post('/api/auth/cadastro/', {
            'nome': 'Outra', 'email': 'ANA@exemplo.com', 'senha': 'senha-boa-123'})
        self.assertIn('email', resposta.data)
        resposta = self.client.post('/api/auth/cadastro/', {
            'nome': 'Bia', 'email': 'bia@exemplo.com', 'senha': 'x9z'})
        self.assertIn('senha', resposta.data)

    def test_login_errado_nao_revela_se_email_existe(self):
        Usuario.objects.create_user('ana@exemplo.com', 'senha-boa-123', nome='Ana')
        r1 = self.client.post('/api/auth/login/', {'email': 'ana@exemplo.com', 'senha': 'errada'})
        r2 = self.client.post('/api/auth/login/', {'email': 'nao@existe.com', 'senha': 'errada'})
        self.assertEqual(r1.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(r1.data, r2.data)

    def test_perfil_edita_nome_e_bio_mas_nao_email(self):
        self.entrar_como()
        resposta = self.client.patch('/api/auth/perfil/', {
            'nome': 'Ana Clara', 'bio': 'Fã de MPB', 'email': 'outro@exemplo.com'})
        self.assertEqual(resposta.status_code, status.HTTP_200_OK)
        self.assertEqual(resposta.data['bio'], 'Fã de MPB')
        self.assertEqual(resposta.data['email'], 'ana@exemplo.com')
        self.assertEqual(self.client.patch('/api/auth/perfil/', {'nome': ''}).status_code, 400)
        self.assertEqual(self.client.patch('/api/auth/perfil/', {'bio': 'a' * 301}).status_code, 400)

    def test_logout_invalida_token(self):
        self.entrar_como()
        self.assertEqual(self.client.post('/api/auth/logout/').status_code, 204)
        self.assertEqual(self.client.get('/api/auth/perfil/').status_code, 401)

    def test_rotas_protegidas_exigem_login(self):
        self.assertEqual(self.client.get('/api/discos/').status_code, 401)
        self.assertEqual(self.client.get('/api/auth/perfil/').status_code, 401)


class DiscoCrudTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        self.usuario = self.entrar_como()

    def test_crud_completo(self):
        # Criar com capa (RF01, RF02, RF03, RF04, RF05)
        dados = dados_disco(capa=criar_imagem())
        resposta = self.client.post('/api/discos/', dados, format='multipart')
        self.assertEqual(resposta.status_code, status.HTTP_201_CREATED, resposta.data)
        disco_id = resposta.data['id']
        self.assertTrue(resposta.data['capa'].startswith('http://testserver/media/capas/'))

        # Detalhar (RF07)
        resposta = self.client.get(f'/api/discos/{disco_id}/')
        self.assertEqual(resposta.data['review'], 'Obra-prima.')

        # Editar (RF08)
        resposta = self.client.patch(f'/api/discos/{disco_id}/', {'nota': 4}, format='json')
        self.assertEqual(resposta.data['nota'], 4)

        # Excluir (RF09) também apaga a capa
        disco = Disco.objects.get(pk=disco_id)
        armazenamento, nome = disco.capa.storage, disco.capa.name
        with self.captureOnCommitCallbacks(execute=True):
            self.assertEqual(self.client.delete(f'/api/discos/{disco_id}/').status_code, 204)
        self.assertFalse(Disco.objects.exists())
        self.assertFalse(armazenamento.exists(nome))

    def test_trocar_e_remover_capa_apaga_arquivo_antigo(self):
        resposta = self.client.post('/api/discos/', dados_disco(capa=criar_imagem()), format='multipart')
        disco = Disco.objects.get(pk=resposta.data['id'])
        antiga = disco.capa.name
        with self.captureOnCommitCallbacks(execute=True):
            self.client.patch(f'/api/discos/{disco.id}/',
                              {'capa': criar_imagem('nova.png', 'PNG')}, format='multipart')
        disco.refresh_from_db()
        self.assertNotEqual(disco.capa.name, antiga)
        self.assertFalse(disco.capa.storage.exists(antiga))

        atual = disco.capa.name
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.patch(f'/api/discos/{disco.id}/', {'remover_capa': True}, format='json')
        self.assertIsNone(resposta.data['capa'])
        self.assertFalse(disco.capa.storage.exists(atual))

    def test_campos_obrigatorios_vazios_sao_recusados(self):
        resposta = self.client.post('/api/discos/', {'nome': '   ', 'artista': 'X'}, format='json')
        self.assertEqual(resposta.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(set(resposta.data), {'nome', 'ano', 'genero', 'nota'})
        self.assertEqual(resposta.data['nome'][0], 'Informe o nome do disco.')

    def test_regras_dos_campos(self):
        invalidos = {
            'nome': 'a' * 151,
            'artista': 'a' * 151,
            'ano': 1899,
            'genero': 'Kpop',
            'nota': 6,
            'review': 'a' * 5001,
        }
        for campo, valor in invalidos.items():
            with self.subTest(campo=campo):
                resposta = self.client.post('/api/discos/', dados_disco(**{campo: valor}), format='json')
                self.assertEqual(resposta.status_code, 400)
                self.assertIn(campo, resposta.data)
        resposta = self.client.post('/api/discos/', dados_disco(ano=timezone.now().year + 2), format='json')
        self.assertIn('ano', resposta.data)
        resposta = self.client.post('/api/discos/', dados_disco(nota=0), format='json')
        self.assertIn('nota', resposta.data)
        resposta = self.client.post('/api/discos/', dados_disco(ano=timezone.now().year + 1), format='json')
        self.assertEqual(resposta.status_code, 201)

    def test_capa_aceita_jpg_png_webp(self):
        for nome, formato in [('a.jpg', 'JPEG'), ('b.png', 'PNG'), ('c.webp', 'WEBP')]:
            with self.subTest(formato=formato):
                # Nome diferente em cada um, porque discos repetidos são recusados
                resposta = self.client.post(
                    '/api/discos/', dados_disco(nome=f'Disco {formato}', capa=criar_imagem(nome, formato)),
                    format='multipart')
                self.assertEqual(resposta.status_code, 201, resposta.data)

    def test_capa_recusa_formato_invalido_disfarcado_e_grande(self):
        # GIF de verdade
        r = self.client.post('/api/discos/', dados_disco(capa=criar_imagem('a.gif', 'GIF')), format='multipart')
        self.assertIn('capa', r.data)
        # GIF renomeado para .jpg (a extensão engana, o conteúdo não)
        r = self.client.post('/api/discos/', dados_disco(capa=criar_imagem('falso.jpg', 'GIF')), format='multipart')
        self.assertIn('capa', r.data)
        # Arquivo de texto com nome de imagem
        texto = SimpleUploadedFile('virus.png', b'nao sou imagem', content_type='image/png')
        r = self.client.post('/api/discos/', dados_disco(capa=texto), format='multipart')
        self.assertIn('capa', r.data)
        # Mais de 5 MB
        grande = SimpleUploadedFile('grande.jpg', b'0' * (5 * 1024 * 1024 + 1), content_type='image/jpeg')
        r = self.client.post('/api/discos/', dados_disco(capa=grande), format='multipart')
        self.assertIn('capa', r.data)
        self.assertFalse(Disco.objects.exists())

    def test_usuario_nao_ve_nem_altera_disco_de_outro(self):
        resposta = self.client.post('/api/discos/', dados_disco(), format='json')
        disco_id = resposta.data['id']
        self.client.credentials()
        self.entrar_como('bia@exemplo.com', 'Bia')
        self.assertEqual(self.client.get('/api/discos/').data['count'], 0)
        self.assertEqual(self.client.get(f'/api/discos/{disco_id}/').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/discos/{disco_id}/').status_code, 404)
        self.assertTrue(Disco.objects.filter(pk=disco_id).exists())


class ListagemFiltrosTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        usuario = self.entrar_como()
        for nome, artista, genero, nota, ano in [
            ('Ação e Reação', 'Banda A', 'Rock', 5, 1990),
            ('Tropicália', 'Vários', 'MPB', 4, 1968),
            ('Samba Esquema Novo', 'Jorge Ben', 'Samba', 3, 1963),
            ('Kind of Blue', 'Miles Davis', 'Jazz', 5, 1959),
        ]:
            Disco.objects.create(usuario=usuario, nome=nome, artista=artista,
                                 genero=genero, nota=nota, ano=ano)

    def nomes(self, consulta):
        resposta = self.client.get(f'/api/discos/{consulta}')
        self.assertEqual(resposta.status_code, 200, resposta.data)
        return [d['nome'] for d in resposta.data['results']]

    def test_busca_por_nome_ignora_acentos_e_maiusculas(self):
        self.assertEqual(self.nomes('?busca=acao'), ['Ação e Reação'])
        self.assertEqual(self.nomes('?busca=TROPICALIA'), ['Tropicália'])

    def test_busca_por_artista(self):
        self.assertEqual(self.nomes('?busca=miles'), ['Kind of Blue'])

    def test_filtros_de_genero_e_nota(self):
        self.assertEqual(self.nomes('?genero=Samba'), ['Samba Esquema Novo'])
        self.assertEqual(sorted(self.nomes('?nota=5')), ['Ação e Reação', 'Kind of Blue'])
        self.assertEqual(len(self.nomes('?nota_min=4')), 3)
        self.assertEqual(self.nomes('?genero=Jazz&nota=5&busca=blue'), ['Kind of Blue'])

    def test_ordenacao(self):
        self.assertEqual(self.nomes('?ordem=ano')[0], 'Ação e Reação')
        self.assertEqual(self.nomes('?ordem=nome')[0], 'Ação e Reação')

    def test_parametros_invalidos_devolvem_400(self):
        for consulta in ['?genero=Kpop', '?nota=6', '?nota=abc', '?nota_min=0', '?ordem=preco']:
            with self.subTest(consulta=consulta):
                self.assertEqual(self.client.get(f'/api/discos/{consulta}').status_code, 400)


# ---------------------------------------------------------------------------
# Deezer (melhoria opcional). O Deezer é simulado: os testes não usam a
# internet e não dependem do serviço estar no ar.
# ---------------------------------------------------------------------------

from unittest import mock  # noqa: E402

import requests  # noqa: E402

CAPA_DEEZER = 'https://cdn-images.dzcdn.net/images/cover/abc/1000x1000-000000-80-0-0.jpg'


class RespostaFalsa:
    """Imita o objeto de resposta da biblioteca requests."""

    def __init__(self, json=None, conteudo=b'', status_code=200, tipo='application/json'):
        self._json, self.content, self.status_code = json, conteudo, status_code
        self.headers = {'Content-Type': tipo}

    def json(self):
        return self._json

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(str(self.status_code))

    def iter_content(self, chunk_size=1):
        for i in range(0, len(self.content), chunk_size):
            yield self.content[i:i + chunk_size]

    def __enter__(self):
        return self

    def __exit__(self, *erro):
        return False


def deezer_falso(url, params=None, **kwargs):
    """Responde como o Deezer conforme o endereço pedido."""
    if url.endswith('/search/album'):
        return RespostaFalsa({'data': [{
            'id': 10, 'title': 'Clube Da Esquina', 'artist': {'name': 'Milton Nascimento'},
            'cover_xl': CAPA_DEEZER,
        }]})
    if url.endswith('/album/10'):
        return RespostaFalsa({'release_date': '1972-03-01'})
    if url == CAPA_DEEZER:
        buffer = io.BytesIO()
        Image.new('RGB', (100, 100), 'navy').save(buffer, 'JPEG')
        return RespostaFalsa(conteudo=buffer.getvalue(), tipo='image/jpeg')
    raise AssertionError(f'Endereço inesperado: {url}')


@mock.patch('catalogo.deezer.requests.get', side_effect=deezer_falso)
class DeezerTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        self.entrar_como()

    def test_busca_devolve_dados_para_o_formulario(self, _get):
        resposta = self.client.get('/api/deezer/buscar/', {'q': 'clube da esquina'})
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertEqual(resposta.data['resultados'], [{
            'deezer_id': 10, 'nome': 'Clube Da Esquina', 'artista': 'Milton Nascimento',
            'ano': 1972, 'capa_url': CAPA_DEEZER,
        }])

    def test_busca_repetida_usa_cache(self, get):
        self.client.get('/api/deezer/buscar/', {'q': 'clube'})
        chamadas = get.call_count
        self.client.get('/api/deezer/buscar/', {'q': 'CLUBE'})
        self.assertEqual(get.call_count, chamadas)

    def test_busca_exige_login_e_termo(self, _get):
        self.assertEqual(self.client.get('/api/deezer/buscar/', {'q': 'a'}).status_code, 400)
        self.assertEqual(self.client.get('/api/deezer/buscar/').status_code, 400)
        self.client.credentials()
        self.assertEqual(self.client.get('/api/deezer/buscar/', {'q': 'clube'}).status_code, 401)

    def test_deezer_fora_do_ar_devolve_502(self, get):
        get.side_effect = requests.ConnectionError()
        resposta = self.client.get('/api/deezer/buscar/', {'q': 'clube'})
        self.assertEqual(resposta.status_code, 502)
        self.assertIn('Deezer', resposta.data['detail'])

    def test_salvar_disco_com_capa_do_deezer(self, _get):
        resposta = self.client.post('/api/discos/', dados_disco(capa_url=CAPA_DEEZER), format='json')
        self.assertEqual(resposta.status_code, 201, resposta.data)
        disco = Disco.objects.get()
        self.assertTrue(disco.capa.name.startswith('capas/'))
        self.assertTrue(disco.capa.storage.exists(disco.capa.name))
        self.assertNotIn('capa_url', resposta.data)

    def test_capa_url_de_outro_servidor_e_recusada(self, get):
        for url in ['https://exemplo.com/capa.jpg', 'http://cdn-images.dzcdn.net/x.jpg',
                    'https://dzcdn.net.ataque.com/x.jpg', 'https://127.0.0.1/x.jpg']:
            with self.subTest(url=url):
                resposta = self.client.post('/api/discos/', dados_disco(capa_url=url), format='json')
                self.assertEqual(resposta.status_code, 400)
                self.assertIn('capa', resposta.data)
        get.assert_not_called()  # nenhum download foi tentado
        self.assertFalse(Disco.objects.exists())

    def test_capa_do_deezer_que_nao_e_imagem_e_recusada(self, get):
        get.side_effect = lambda url, **kw: RespostaFalsa(conteudo=b'<html>', tipo='text/html')
        resposta = self.client.post('/api/discos/', dados_disco(capa_url=CAPA_DEEZER), format='json')
        self.assertEqual(resposta.status_code, 400)
        self.assertIn('capa', resposta.data)

    def test_nada_e_baixado_se_o_formulario_tiver_erro(self, get):
        resposta = self.client.post('/api/discos/', dados_disco(nome='', capa_url=CAPA_DEEZER), format='json')
        self.assertEqual(resposta.status_code, 400)
        get.assert_not_called()


# ---------------------------------------------------------------------------
# Esqueci a senha (extra). Durante os testes o Django não envia e-mails de
# verdade: eles ficam guardados em mail.outbox para conferirmos.
# ---------------------------------------------------------------------------

import re  # noqa: E402
from datetime import timedelta  # noqa: E402

from django.core import mail  # noqa: E402

from .models import CodigoRecuperacao  # noqa: E402


class RecuperarSenhaTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        self.usuario = Usuario.objects.create_user('ana@exemplo.com', 'senha-antiga-123', nome='Ana')

    def pedir_codigo(self, email='ana@exemplo.com'):
        resposta = self.client.post('/api/auth/senha/esqueci/', {'email': email})
        self.assertEqual(resposta.status_code, 200)
        return resposta

    def codigo_do_ultimo_email(self):
        return re.search(r'Seu código é: (\d{6})', mail.outbox[-1].body).group(1)

    def redefinir(self, codigo, senha='senha-nova-456', email='ana@exemplo.com'):
        return self.client.post('/api/auth/senha/redefinir/',
                                {'email': email, 'codigo': codigo, 'nova_senha': senha})

    def test_fluxo_completo(self):
        self.pedir_codigo()
        self.assertEqual(len(mail.outbox), 1)
        self.assertEqual(mail.outbox[0].to, ['ana@exemplo.com'])
        codigo = self.codigo_do_ultimo_email()
        # O banco guarda só o hash, nunca o código
        self.assertNotIn(codigo, CodigoRecuperacao.objects.get().codigo_hash)

        resposta = self.redefinir(codigo)
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertIn('token', resposta.data)
        self.usuario.refresh_from_db()
        self.assertTrue(self.usuario.check_password('senha-nova-456'))
        login = self.client.post('/api/auth/login/', {'email': 'ana@exemplo.com', 'senha': 'senha-nova-456'})
        self.assertEqual(login.status_code, 200)

    def test_resposta_igual_para_email_inexistente(self):
        r1 = self.pedir_codigo('ana@exemplo.com')
        r2 = self.pedir_codigo('ninguem@exemplo.com')
        self.assertEqual(r1.data, r2.data)
        self.assertEqual(len(mail.outbox), 1)  # só a conta real recebe

    def test_codigo_so_funciona_uma_vez(self):
        self.pedir_codigo()
        codigo = self.codigo_do_ultimo_email()
        self.assertEqual(self.redefinir(codigo).status_code, 200)
        self.assertEqual(self.redefinir(codigo, 'outra-senha-789').status_code, 400)

    def test_codigo_novo_invalida_o_anterior(self):
        self.pedir_codigo()
        antigo = self.codigo_do_ultimo_email()
        self.pedir_codigo()
        novo = self.codigo_do_ultimo_email()
        if antigo != novo:
            self.assertEqual(self.redefinir(antigo).status_code, 400)
        self.assertEqual(self.redefinir(novo).status_code, 200)

    def test_codigo_expirado(self):
        self.pedir_codigo()
        codigo = self.codigo_do_ultimo_email()
        CodigoRecuperacao.objects.update(expira_em=timezone.now() - timedelta(minutes=1))
        self.assertEqual(self.redefinir(codigo).status_code, 400)

    def test_cinco_tentativas_erradas_bloqueiam_o_codigo(self):
        self.pedir_codigo()
        codigo = self.codigo_do_ultimo_email()
        errado = '000000' if codigo != '000000' else '111111'
        for _ in range(5):
            self.assertEqual(self.redefinir(errado).status_code, 400)
        self.assertEqual(CodigoRecuperacao.objects.get().tentativas, 5)
        # Nem o código certo funciona mais
        self.assertEqual(self.redefinir(codigo).status_code, 400)

    def test_validacoes_dos_campos(self):
        self.pedir_codigo()
        codigo = self.codigo_do_ultimo_email()
        self.assertIn('codigo', self.redefinir('12ab').data)
        self.assertIn('nova_senha', self.redefinir(codigo, senha='123').data)
        self.assertIn('email', self.client.post('/api/auth/senha/esqueci/', {'email': 'x'}).data)

    def test_troca_de_senha_desconecta_outros_aparelhos(self):
        login = self.client.post('/api/auth/login/', {'email': 'ana@exemplo.com', 'senha': 'senha-antiga-123'})
        token_antigo = login.data['token']
        self.pedir_codigo()
        self.redefinir(self.codigo_do_ultimo_email())
        self.client.credentials(HTTP_AUTHORIZATION=f'Token {token_antigo}')
        self.assertEqual(self.client.get('/api/auth/perfil/').status_code, 401)


# ---------------------------------------------------------------------------
# Discos repetidos: o mesmo usuário não pode ter dois discos com o mesmo
# nome e artista (ignorando maiúsculas e acentos).
# ---------------------------------------------------------------------------

class DiscoRepetidoTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        self.usuario = self.entrar_como()
        resposta = self.client.post('/api/discos/', dados_disco(), format='json')
        self.disco_id = resposta.data['id']

    def test_recusa_disco_repetido(self):
        resposta = self.client.post('/api/discos/', dados_disco(nota=2, ano=1990), format='json')
        self.assertEqual(resposta.status_code, 400)
        self.assertIn('já tem este disco', resposta.data['nome'][0])
        self.assertEqual(Disco.objects.count(), 1)

    def test_ignora_maiusculas_acentos_e_espacos(self):
        resposta = self.client.post('/api/discos/', dados_disco(
            nome='  CLUBE DA ESQUINA ', artista='milton nascimento'), format='json')
        self.assertEqual(resposta.status_code, 400)
        Disco.objects.create(usuario=self.usuario, nome='Ação', artista='Banda', ano=2000, genero='Rock', nota=3)
        resposta = self.client.post('/api/discos/', dados_disco(nome='acao', artista='banda'), format='json')
        self.assertEqual(resposta.status_code, 400)

    def test_mesmo_nome_com_outro_artista_e_permitido(self):
        resposta = self.client.post('/api/discos/', dados_disco(artista='Outro Artista'), format='json')
        self.assertEqual(resposta.status_code, 201)

    def test_outro_usuario_pode_ter_o_mesmo_disco(self):
        self.client.credentials()
        self.entrar_como('bia@exemplo.com', 'Bia')
        resposta = self.client.post('/api/discos/', dados_disco(), format='json')
        self.assertEqual(resposta.status_code, 201)

    def test_edicao_nao_pode_virar_repetido(self):
        outro = self.client.post('/api/discos/', dados_disco(nome='Outro Disco'), format='json').data['id']
        resposta = self.client.patch(f'/api/discos/{outro}/', {'nome': 'Clube da Esquina'}, format='json')
        self.assertEqual(resposta.status_code, 400)
        # Editar o próprio disco sem mudar o nome continua funcionando
        resposta = self.client.patch(f'/api/discos/{self.disco_id}/', {'nota': 3}, format='json')
        self.assertEqual(resposta.status_code, 200)

    def test_banco_tambem_bloqueia(self):
        from django.db import IntegrityError, transaction
        with self.assertRaises(IntegrityError), transaction.atomic():
            Disco.objects.create(usuario=self.usuario, nome='Clube da Esquina',
                                 artista='Milton Nascimento', ano=1972, genero='MPB', nota=5)


# ---------------------------------------------------------------------------
# Exclusão de conta: exige a senha atual, apaga as capas da pasta media/,
# invalida o token e devolve 204.
# ---------------------------------------------------------------------------

class ExcluirContaTeste(BaseTeste):
    URL = '/api/auth/perfil/excluir/'

    def setUp(self):
        super().setUp()
        self.usuario = self.entrar_como()  # senha: senha-boa-123
        self.token = Token.objects.get(user=self.usuario).key
        for i, (nome, formato) in enumerate([('a.jpg', 'JPEG'), ('b.png', 'PNG')]):
            self.client.post('/api/discos/', dados_disco(nome=f'Disco {i}', capa=criar_imagem(nome, formato)),
                             format='multipart')
        self.client.post('/api/discos/', dados_disco(nome='Sem capa'), format='json')
        self.capas = [d.capa.name for d in Disco.objects.exclude(capa='')]

    def excluir(self, corpo):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.delete(self.URL, corpo, format='json')

    def test_exclui_conta_discos_capas_e_token(self):
        armazenamento = Disco.objects.first().capa.storage
        self.assertEqual(len(self.capas), 2)
        self.assertTrue(all(armazenamento.exists(c) for c in self.capas))

        resposta = self.excluir({'senha': 'senha-boa-123'})

        self.assertEqual(resposta.status_code, 204)
        self.assertEqual(resposta.content, b'')
        self.assertFalse(Usuario.objects.filter(pk=self.usuario.pk).exists())
        self.assertFalse(Disco.objects.exists())
        self.assertFalse(Token.objects.filter(key=self.token).exists())
        self.assertFalse(any(armazenamento.exists(c) for c in self.capas))
        # O token antigo não funciona mais
        self.assertEqual(self.client.get('/api/auth/perfil/').status_code, 401)

    def test_senha_errada_nao_apaga_nada(self):
        resposta = self.excluir({'senha': 'errada'})
        self.assertEqual(resposta.status_code, 400)
        self.assertEqual(resposta.data['senha'][0], 'Senha incorreta.')
        self.assertTrue(Usuario.objects.filter(pk=self.usuario.pk).exists())
        self.assertEqual(Disco.objects.count(), 3)
        armazenamento = Disco.objects.first().capa.storage
        self.assertTrue(all(armazenamento.exists(c) for c in self.capas))

    def test_senha_obrigatoria(self):
        self.assertIn('senha', self.excluir({}).data)
        self.assertIn('senha', self.excluir({'senha': ''}).data)
        self.assertTrue(Usuario.objects.filter(pk=self.usuario.pk).exists())

    def test_exige_login(self):
        self.client.credentials()
        self.assertEqual(self.excluir({'senha': 'senha-boa-123'}).status_code, 401)
        self.assertTrue(Usuario.objects.filter(pk=self.usuario.pk).exists())

    def test_outros_usuarios_nao_sao_afetados(self):
        bia = Usuario.objects.create_user('bia@exemplo.com', 'senha-bia-123', nome='Bia')
        Disco.objects.create(usuario=bia, nome='Disco da Bia', ano=2000, genero='Rock', nota=4)
        self.assertEqual(self.excluir({'senha': 'senha-boa-123'}).status_code, 204)
        self.assertTrue(Usuario.objects.filter(pk=bia.pk).exists())
        self.assertEqual(Disco.objects.filter(usuario=bia).count(), 1)

    def test_outros_metodos_nao_sao_aceitos(self):
        self.assertEqual(self.client.post(self.URL, {'senha': 'senha-boa-123'}, format='json').status_code, 405)
        self.assertTrue(Usuario.objects.filter(pk=self.usuario.pk).exists())


# ---------------------------------------------------------------------------
# Amizades (extra)
# ---------------------------------------------------------------------------

from .models import Amizade  # noqa: E402


class AmizadeTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        self.bia = Usuario.objects.create_user('bia@exemplo.com', 'senha-bia-123', nome='Bia Souza')
        self.caio = Usuario.objects.create_user('caio@exemplo.com', 'senha-caio-123', nome='Caio')
        self.ana = self.entrar_como()  # Ana, logada

    def como(self, usuario, senha):
        self.client.credentials()
        resposta = self.client.post('/api/auth/login/', {'email': usuario.email, 'senha': senha})
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {resposta.data['token']}")

    def convidar(self, usuario):
        return self.client.post('/api/amigos/solicitacoes/', {'usuario_id': str(usuario.pk)}, format='json')

    def tornar_amigos(self, a, b):
        Amizade.objects.create(remetente=a, destinatario=b, status=Amizade.ACEITA, aceito_em=timezone.now())

    # --- busca ---
    def test_busca_por_nome_e_por_email_completo(self):
        r = self.client.get('/api/usuarios/buscar/', {'q': 'bia'})
        self.assertEqual([p['nome'] for p in r.data['resultados']], ['Bia Souza'])
        self.assertNotIn('email', r.data['resultados'][0])  # e-mail nunca aparece
        self.assertEqual(r.data['resultados'][0]['situacao'], 'nenhuma')
        r = self.client.get('/api/usuarios/buscar/', {'q': 'CAIO@exemplo.com'})
        self.assertEqual([p['nome'] for p in r.data['resultados']], ['Caio'])
        # pedaço de e-mail não encontra ninguém
        r = self.client.get('/api/usuarios/buscar/', {'q': '@exemplo.com'})
        self.assertEqual(r.data['resultados'], [])

    def test_busca_nao_mostra_a_propria_conta_e_exige_termo(self):
        r = self.client.get('/api/usuarios/buscar/', {'q': 'ana'})
        self.assertEqual(r.data['resultados'], [])
        self.assertEqual(self.client.get('/api/usuarios/buscar/', {'q': 'a'}).status_code, 400)

    # --- convites ---
    def test_enviar_aceitar_e_listar_amigos(self):
        r = self.convidar(self.bia)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.data['situacao'], 'enviado')
        convite = Amizade.objects.get()
        self.assertEqual((convite.remetente, convite.destinatario, convite.status), (self.ana, self.bia, 'pendente'))

        self.como(self.bia, 'senha-bia-123')
        r = self.client.get('/api/amigos/solicitacoes/')
        self.assertEqual(len(r.data['recebidas']), 1)
        self.assertEqual(r.data['recebidas'][0]['pessoa']['nome'], 'Ana')
        r = self.client.post(f'/api/amigos/solicitacoes/{convite.pk}/aceitar/')
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['situacao'], 'amigos')

        r = self.client.get('/api/amigos/')
        self.assertEqual([p['nome'] for p in r.data['amigos']], ['Ana'])
        convite.refresh_from_db()
        self.assertEqual(convite.status, 'aceita')
        self.assertIsNotNone(convite.aceito_em)

    def test_regras_do_convite(self):
        self.assertEqual(self.client.post('/api/amigos/solicitacoes/', {'usuario_id': str(self.ana.pk)},
                                          format='json').status_code, 400)  # a si mesmo
        self.assertEqual(self.convidar(self.bia).status_code, 201)
        self.assertEqual(self.convidar(self.bia).status_code, 400)  # repetido
        self.assertEqual(self.client.post('/api/amigos/solicitacoes/', {'usuario_id': str(uuid.uuid4())},
                                          format='json').status_code, 404)
        self.assertEqual(Amizade.objects.count(), 1)

    def test_convite_cruzado_vira_amizade(self):
        Amizade.objects.create(remetente=self.bia, destinatario=self.ana)
        r = self.convidar(self.bia)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.data['situacao'], 'amigos')
        self.assertEqual(Amizade.objects.get().status, 'aceita')

    def test_so_quem_recebeu_pode_aceitar(self):
        self.convidar(self.bia)
        convite = Amizade.objects.get()
        self.assertEqual(self.client.post(f'/api/amigos/solicitacoes/{convite.pk}/aceitar/').status_code, 404)
        self.como(self.caio, 'senha-caio-123')
        self.assertEqual(self.client.post(f'/api/amigos/solicitacoes/{convite.pk}/aceitar/').status_code, 404)

    def test_recusar_e_cancelar(self):
        self.convidar(self.bia)
        convite = Amizade.objects.get()
        self.como(self.caio, 'senha-caio-123')  # terceiro não consegue apagar
        self.assertEqual(self.client.delete(f'/api/amigos/solicitacoes/{convite.pk}/').status_code, 404)
        self.como(self.bia, 'senha-bia-123')  # quem recebeu recusa
        self.assertEqual(self.client.delete(f'/api/amigos/solicitacoes/{convite.pk}/').status_code, 204)
        self.assertFalse(Amizade.objects.exists())

        self.como(self.ana, 'senha-boa-123')  # quem enviou cancela
        self.convidar(self.bia)
        self.assertEqual(self.client.delete(f'/api/amigos/solicitacoes/{Amizade.objects.get().pk}/').status_code, 204)

    def test_desfazer_amizade(self):
        self.tornar_amigos(self.bia, self.ana)
        self.assertEqual(self.client.delete(f'/api/amigos/{self.bia.pk}/').status_code, 204)
        self.assertFalse(Amizade.objects.exists())
        self.assertEqual(self.client.delete(f'/api/amigos/{self.bia.pk}/').status_code, 404)

    # --- coleção do amigo ---
    def test_ver_colecao_e_disco_de_amigo(self):
        Disco.objects.create(usuario=self.bia, nome='Clube da Esquina', artista='Milton', ano=1972, genero='MPB', nota=5)
        Disco.objects.create(usuario=self.bia, nome='Kind of Blue', artista='Miles', ano=1959, genero='Jazz', nota=4)
        self.tornar_amigos(self.ana, self.bia)

        r = self.client.get(f'/api/amigos/{self.bia.pk}/')
        self.assertEqual((r.data['nome'], r.data['total_discos']), ('Bia Souza', 2))
        r = self.client.get(f'/api/amigos/{self.bia.pk}/discos/')
        self.assertEqual(r.data['count'], 2)
        r = self.client.get(f'/api/amigos/{self.bia.pk}/discos/', {'genero': 'Jazz'})
        self.assertEqual([d['nome'] for d in r.data['results']], ['Kind of Blue'])
        disco = Disco.objects.get(nome='Kind of Blue')
        r = self.client.get(f'/api/amigos/{self.bia.pk}/discos/{disco.pk}/')
        self.assertEqual(r.data['nome'], 'Kind of Blue')

    def test_quem_nao_e_amigo_nao_ve_a_colecao(self):
        disco = Disco.objects.create(usuario=self.bia, nome='X', ano=2000, genero='Rock', nota=3)
        Amizade.objects.create(remetente=self.ana, destinatario=self.bia)  # só pendente
        for url in [f'/api/amigos/{self.bia.pk}/', f'/api/amigos/{self.bia.pk}/discos/',
                    f'/api/amigos/{self.bia.pk}/discos/{disco.pk}/']:
            with self.subTest(url=url):
                self.assertEqual(self.client.get(url).status_code, 404)

    def test_amigo_nao_pode_alterar_disco_do_outro(self):
        disco = Disco.objects.create(usuario=self.bia, nome='X', ano=2000, genero='Rock', nota=3)
        self.tornar_amigos(self.ana, self.bia)
        self.assertEqual(self.client.patch(f'/api/discos/{disco.pk}/', {'nota': 1}, format='json').status_code, 404)
        self.assertEqual(self.client.delete(f'/api/discos/{disco.pk}/').status_code, 404)

    # --- exclusão de conta ---
    def test_excluir_conta_apaga_amizades_e_discos(self):
        self.tornar_amigos(self.ana, self.bia)
        Amizade.objects.create(remetente=self.caio, destinatario=self.ana)
        Disco.objects.create(usuario=self.ana, nome='X', ano=2000, genero='Rock', nota=3)
        r = self.client.delete('/api/auth/perfil/excluir/', {'senha': 'senha-boa-123'}, format='json')
        self.assertEqual(r.status_code, 204)
        self.assertFalse(Amizade.objects.exists())
        self.assertFalse(Disco.objects.exists())
        self.assertTrue(Usuario.objects.filter(pk=self.bia.pk).exists())

    def test_banco_apaga_em_cascata_mesmo_fora_do_django(self):
        """Apaga o usuário direto com SQL, como no MySQL Workbench."""
        from django.db import connection
        self.tornar_amigos(self.ana, self.bia)
        Disco.objects.create(usuario=self.ana, nome='X', ano=2000, genero='Rock', nota=3)
        with connection.cursor() as cursor:
            cursor.execute('DELETE FROM catalogo_usuario WHERE id = %s', [self.ana.pk.hex])
        self.assertFalse(Amizade.objects.exists())
        self.assertFalse(Disco.objects.exists())
        self.assertFalse(Token.objects.filter(user_id=self.ana.pk).exists())

    def test_banco_impede_par_repetido_nos_dois_sentidos(self):
        from django.db import IntegrityError, transaction
        Amizade.objects.create(remetente=self.ana, destinatario=self.bia)
        with self.assertRaises(IntegrityError), transaction.atomic():
            Amizade.objects.create(remetente=self.bia, destinatario=self.ana)


# ---------------------------------------------------------------------------
# Foto de perfil (extra)
# ---------------------------------------------------------------------------

class FotoDePerfilTeste(BaseTeste):
    def setUp(self):
        super().setUp()
        self.usuario = self.entrar_como()

    def enviar_foto(self, arquivo, **outros):
        with self.captureOnCommitCallbacks(execute=True):
            return self.client.patch('/api/auth/perfil/', {'foto': arquivo, **outros}, format='multipart')

    def test_envia_foto_e_devolve_endereco_completo(self):
        resposta = self.enviar_foto(criar_imagem('eu.jpg', 'JPEG'))
        self.assertEqual(resposta.status_code, 200, resposta.data)
        self.assertTrue(resposta.data['foto'].startswith('http://testserver/media/fotos/'))
        self.usuario.refresh_from_db()
        self.assertEqual(self.usuario.foto.name, f'fotos/{self.usuario.pk}.jpg')
        # Aparece também no GET do perfil e no login
        self.assertEqual(self.client.get('/api/auth/perfil/').data['foto'], resposta.data['foto'])
        login = self.client.post('/api/auth/login/', {'email': 'ana@exemplo.com', 'senha': 'senha-boa-123'})
        self.assertEqual(login.data['usuario']['foto'], resposta.data['foto'])

    def test_trocar_e_remover_apaga_arquivo_antigo(self):
        self.enviar_foto(criar_imagem('a.jpg', 'JPEG'))
        self.usuario.refresh_from_db()
        antiga = self.usuario.foto.name
        self.enviar_foto(criar_imagem('b.png', 'PNG'))
        self.usuario.refresh_from_db()
        self.assertNotEqual(self.usuario.foto.name, antiga)
        self.assertFalse(self.usuario.foto.storage.exists(antiga))

        atual = self.usuario.foto.name
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.patch('/api/auth/perfil/', {'remover_foto': True}, format='json')
        self.assertIsNone(resposta.data['foto'])
        self.assertFalse(self.usuario.foto.storage.exists(atual))

    def test_editar_nome_nao_mexe_na_foto(self):
        self.enviar_foto(criar_imagem('a.jpg', 'JPEG'))
        resposta = self.client.patch('/api/auth/perfil/', {'nome': 'Ana Clara'}, format='json')
        self.assertIsNotNone(resposta.data['foto'])

    def test_recusa_arquivos_invalidos(self):
        casos = {
            'gif': criar_imagem('a.gif', 'GIF'),
            'gif disfarçado': criar_imagem('falso.jpg', 'GIF'),
            'texto': SimpleUploadedFile('x.png', b'nao sou imagem', content_type='image/png'),
            'grande': SimpleUploadedFile('g.jpg', b'0' * (5 * 1024 * 1024 + 1), content_type='image/jpeg'),
        }
        for nome, arquivo in casos.items():
            with self.subTest(caso=nome):
                resposta = self.enviar_foto(arquivo)
                self.assertEqual(resposta.status_code, 400)
                self.assertIn('foto', resposta.data)
        self.usuario.refresh_from_db()
        self.assertFalse(self.usuario.foto)

    def test_amigos_veem_a_foto(self):
        self.enviar_foto(criar_imagem('a.jpg', 'JPEG'))
        bia = Usuario.objects.create_user('bia@exemplo.com', 'senha-bia-123', nome='Bia')
        Amizade.objects.create(remetente=self.usuario, destinatario=bia, status=Amizade.ACEITA)
        self.client.credentials()
        login = self.client.post('/api/auth/login/', {'email': 'bia@exemplo.com', 'senha': 'senha-bia-123'})
        self.client.credentials(HTTP_AUTHORIZATION=f"Token {login.data['token']}")
        foto = self.client.get('/api/amigos/').data['amigos'][0]['foto']
        self.assertTrue(foto.startswith('http://testserver/media/fotos/'))
        self.assertEqual(self.client.get(f'/api/amigos/{self.usuario.pk}/').data['foto'], foto)

    def test_excluir_conta_apaga_a_foto(self):
        self.enviar_foto(criar_imagem('a.jpg', 'JPEG'))
        self.usuario.refresh_from_db()
        nome, armazenamento = self.usuario.foto.name, self.usuario.foto.storage
        with self.captureOnCommitCallbacks(execute=True):
            resposta = self.client.delete('/api/auth/perfil/excluir/', {'senha': 'senha-boa-123'}, format='json')
        self.assertEqual(resposta.status_code, 204)
        self.assertFalse(armazenamento.exists(nome))


# ---------------------------------------------------------------------------
# Capas em destaque na tela de login (Deezer simulado)
# ---------------------------------------------------------------------------

def ranking_falso(url, params=None, **kwargs):
    """Imita /chart/0/tracks: duas músicas do mesmo álbum e uma capa de outro site."""
    assert url.endswith('/chart/0/tracks'), url
    faixa = lambda id_album, capa, titulo: {  # noqa: E731
        'title': titulo, 'title_short': titulo, 'artist': {'name': 'Artista'},
        'album': {'id': id_album, 'cover_xl': capa},
    }
    return RespostaFalsa({'data': [
        faixa(1, 'https://cdn-images.dzcdn.net/images/cover/a/1000x1000.jpg', 'Música A'),
        faixa(1, 'https://cdn-images.dzcdn.net/images/cover/a/1000x1000.jpg', 'Música A2'),  # mesmo álbum
        faixa(2, 'https://exemplo.com/capa.jpg', 'Música B'),                                 # outro site
        faixa(3, 'https://cdn-images.dzcdn.net/images/cover/c/1000x1000.jpg', 'Música C'),
    ]})


@mock.patch('catalogo.deezer.requests.get', side_effect=ranking_falso)
class DestaquesTeste(BaseTeste):
    URL = '/api/deezer/destaques/'

    def test_publica_sem_repetir_album_e_so_capas_do_deezer(self, _get):
        resposta = self.client.get(self.URL)  # sem login
        self.assertEqual(resposta.status_code, 200)
        self.assertEqual([c['musica'] for c in resposta.data['capas']], ['Música A', 'Música C'])
        self.assertTrue(all('dzcdn.net' in c['capa_url'] for c in resposta.data['capas']))

    def test_token_antigo_nao_atrapalha(self, _get):
        self.client.credentials(HTTP_AUTHORIZATION='Token token-que-nao-existe')
        self.assertEqual(self.client.get(self.URL).status_code, 200)

    def test_usa_cache(self, get):
        self.client.get(self.URL)
        self.client.get(self.URL)
        self.assertEqual(get.call_count, 1)

    def test_deezer_fora_do_ar_devolve_502(self, get):
        get.side_effect = requests.ConnectionError()
        self.assertEqual(self.client.get(self.URL).status_code, 502)
