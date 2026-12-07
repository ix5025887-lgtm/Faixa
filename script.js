/* ==========================================================================
   FAIXA — comportamento da aplicação (JavaScript puro)

   Organização:
     1. Configuração e constantes
     2. Comunicação com a API, Repositório (discos) e Autenticação (usuários)
     3. Utilitários
     4. Estado e referências aos elementos
     5. Navegação (rotas por hash: #/, #/adicionar, #/disco/ID, #/editar/ID, #/sobre)
     6. Catálogo: listagem, busca e filtros
     7. Formulário: cadastro, edição, validação e upload de capa
     8. Detalhes
     9. Exclusão (modal de confirmação)
    10. Sobre
    10b. Perfil
    10c. Amigos (busca de pessoas, convites e coleção do amigo)
    11. Avisos (toasts)
    12. Acesso: login, criar conta e sair
    12b. Carrossel de capas na tela de acesso
    13. Inicialização
   ========================================================================== */
'use strict';

/* 1. Configuração e constantes ----------------------------------------------
   Mantidas iguais às regras do back-end (backend/catalogo/models.py e serializers.py). */

// Endereço da API Django. Se o back-end rodar em outra porta, mude só aqui.
const API_URL = 'http://127.0.0.1:8000/api';

// Onde o token de login fica guardado: localStorage em "Manter conectado",
// sessionStorage (só esta aba) caso contrário.
const CHAVE_TOKEN = 'faixa:token:v1';

const SENHA_MIN = 6;
const LIMITES_PERFIL = { nome: 80, bio: 300 };

const GENEROS = [
  'Rock', 'Pop', 'MPB', 'Samba', 'Bossa Nova', 'Jazz', 'Blues', 'Hip-Hop',
  'R&B / Soul', 'Eletrônica', 'Funk', 'Reggae', 'Metal', 'Punk', 'Indie',
  'Folk', 'Clássica', 'Forró', 'Sertanejo', 'Pagode', 'Axé', 'Outro',
];

const ANO_MIN = 1900;
const ANO_MAX = new Date().getFullYear() + 1;
const LIMITES = { nome: 150, artista: 150, review: 5000 };

const ROTULOS_NOTA = { 1: 'Ruim', 2: 'Fraco', 3: 'Bom', 4: 'Muito bom', 5: 'Obra-prima' };

// Capas: formatos aceitos, tamanho máximo do arquivo original e tamanho final salvo
const TIPOS_CAPA = ['image/jpeg', 'image/png', 'image/webp'];
const MAX_CAPA_BYTES = 5 * 1024 * 1024;
const LADO_MAX_CAPA = 480;      // px — a capa é redimensionada para caber em 480×480
const LADO_MAX_FOTO = 256;      // px — a foto de perfil é salva em 256×256
const QUALIDADE_CAPA = 0.82;    // qualidade JPEG da capa enviada (≈ 30–70 KB por capa)

// Tempo de espera após a última tecla antes de buscar no servidor (ms)
const ESPERA_BUSCA = 300;


/* 2. Comunicação com a API -------------------------------------------------
   Todo acesso aos dados passa pela função requisitar(), que:
   - monta o endereço completo da API;
   - envia o token de login no cabeçalho "Authorization";
   - converte a resposta de JSON para objeto;
   - transforma qualquer falha num ErroApi com uma mensagem amigável.
   Assim, Repositorio e Autenticacao ficam curtos e o resto da interface não
   precisa saber nada sobre HTTP. */

/** Erro vindo da API. "campos" traz os erros por campo devolvidos pelo Django. */
class ErroApi extends Error {
  constructor(status, mensagem, campos = {}) {
    super(mensagem);
    this.name = 'ErroApi';
    this.status = status;   // 0 = servidor fora do ar / sem internet
    this.campos = campos;   // ex.: { nome: 'Informe o nome do disco.' }
  }
}

const MENSAGENS_STATUS = {
  0: 'Não foi possível conectar ao servidor. Verifique se o back-end está rodando e tente novamente.',
  401: 'Sua sessão expirou. Entre novamente.',
  403: 'Você não tem permissão para fazer isso.',
  404: 'O item procurado não foi encontrado.',
  413: 'O arquivo enviado é grande demais.',
  429: 'Muitas tentativas seguidas. Aguarde um minuto e tente de novo.',
};

/**
 * O Django devolve erros como { campo: ['mensagem', ...] } ou
 * { non_field_errors: [...] } ou { detail: '...' }. Esta função separa
 * os erros por campo (primeira mensagem de cada) da mensagem geral.
 */
function lerErrosDaApi(corpo) {
  const campos = {};
  let geral = '';
  if (corpo && typeof corpo === 'object') {
    Object.entries(corpo).forEach(([campo, valor]) => {
      const mensagem = Array.isArray(valor) ? String(valor[0]) : String(valor);
      if (campo === 'detail' || campo === 'non_field_errors') geral = mensagem;
      else campos[campo] = mensagem;
    });
  }
  return { campos, geral };
}

/**
 * Faz uma requisição à API e devolve o corpo da resposta já convertido.
 * @param {string} caminho  ex.: '/discos/' (sem o API_URL)
 * @param {object} opcoes   method, corpo (objeto → JSON, FormData → multipart) e params (query string)
 */
async function requisitar(caminho, { method = 'GET', corpo, params } = {}) {
  const url = new URL(API_URL + caminho);
  Object.entries(params || {}).forEach(([chave, valor]) => {
    if (valor !== '' && valor !== null && valor !== undefined) url.searchParams.set(chave, valor);
  });

  const cabecalhos = { Accept: 'application/json' };
  const token = Autenticacao.token();
  if (token) cabecalhos.Authorization = `Token ${token}`;

  // Com FormData o navegador define sozinho o Content-Type (multipart) e a
  // "fronteira" entre os campos. Por isso só definimos JSON quando não é FormData.
  let body;
  if (corpo instanceof FormData) body = corpo;
  else if (corpo !== undefined) {
    cabecalhos['Content-Type'] = 'application/json';
    body = JSON.stringify(corpo);
  }

  let resposta;
  try {
    resposta = await fetch(url, { method, headers: cabecalhos, body });
  } catch {
    throw new ErroApi(0, MENSAGENS_STATUS[0]); // servidor desligado, CORS ou sem rede
  }

  if (resposta.status === 204) return null; // exclusão/logout: sem conteúdo
  const dados = await resposta.json().catch(() => null);
  if (resposta.ok) return dados;

  // Token inválido ou expirado: encerra a sessão local e volta ao login.
  if (resposta.status === 401 && token) sessaoExpirou();

  const { campos, geral } = lerErrosDaApi(dados);
  const mensagem = geral || MENSAGENS_STATUS[resposta.status] || 'Algo deu errado no servidor. Tente novamente.';
  throw new ErroApi(resposta.status, mensagem, campos);
}


/* 2a. Repositório de discos --------------------------------------------------
   Mesmas funções da versão com localStorage (listar, obter, criar, atualizar,
   remover), agora chamando os endpoints /api/discos/ do Django. */

/** Converte os dados do formulário para FormData (necessário para enviar a capa). */
function montarFormDataDoDisco(dados) {
  const formData = new FormData();
  formData.append('nome', dados.nome);
  formData.append('artista', dados.artista || '');
  formData.append('ano', String(dados.ano));
  formData.append('genero', dados.genero);
  formData.append('nota', String(dados.nota));
  formData.append('review', dados.review || '');

  if (dados.capaArquivo) {
    // A capa já foi recortada e reduzida no navegador; vai como arquivo JPEG.
    formData.append('capa', dados.capaArquivo, 'capa.jpg');
  } else if (dados.capaDeezer) {
    // Capa escolhida no Deezer: o back-end baixa e salva em media/capas/
    formData.append('capa_url', dados.capaDeezer);
  } else if (dados.removerCapa) {
    formData.append('remover_capa', 'true');
  }
  return formData;
}

/** Converte os filtros da tela nos parâmetros que a API entende. */
function paramsDosFiltros(filtros = {}) {
  return {
    busca: (filtros.busca || '').trim(),
    genero: filtros.genero,
    nota_min: filtros.notaMin || '',
    ordem: filtros.ordem,
  };
}

/** Busca uma listagem paginada inteira, seguindo as páginas de 24 em 24. */
async function listarTodasAsPaginas(caminho, params = {}) {
  const itens = [];
  let pagina = 1;
  let temMais = true;
  while (temMais) {
    const resposta = await requisitar(caminho, { params: { ...params, page: pagina } });
    itens.push(...resposta.results);
    temMais = Boolean(resposta.next);
    pagina += 1;
  }
  return itens;
}

const Repositorio = {
  /**
   * Lista discos do usuário logado. Sem filtros, traz o catálogo inteiro
   * (seguindo as páginas de 24 em 24). Com filtros, o próprio servidor faz a
   * busca por nome/artista (RF10) e o filtro por gênero e nota (RF11).
   * @param {object} filtros { busca, genero, notaMin, ordem }
   */
  async listar(filtros = {}) {
    return listarTodasAsPaginas('/discos/', paramsDosFiltros(filtros));
  },

  /** Devolve o disco ou null se ele não existir (ou for de outro usuário). */
  async obter(id) {
    try {
      return await requisitar(`/discos/${encodeURIComponent(id)}/`);
    } catch (erro) {
      if (erro.status === 404) return null;
      throw erro;
    }
  },

  async criar(dados) {
    return requisitar('/discos/', { method: 'POST', corpo: montarFormDataDoDisco(dados) });
  },

  // PATCH altera só o que foi enviado. Se nenhuma capa nova for escolhida,
  // a capa atual continua como está.
  async atualizar(id, dados) {
    return requisitar(`/discos/${encodeURIComponent(id)}/`, {
      method: 'PATCH',
      corpo: montarFormDataDoDisco(dados),
    });
  },

  async remover(id) {
    await requisitar(`/discos/${encodeURIComponent(id)}/`, { method: 'DELETE' });
  },

  /** Sugestões do Deezer para preencher o formulário (melhoria opcional). */
  async buscarNoDeezer(termo) {
    const resposta = await requisitar('/deezer/buscar/', { params: { q: termo.trim() } });
    return resposta.resultados;
  },
};


/* 2c. Amigos (extra, fora dos RFs oficiais) ------------------------------------
   Busca de pessoas, convites e coleção dos amigos. Cada pessoa vem com
   "situacao": nenhuma, enviado (eu convidei), recebido (me convidaram) ou
   amigos. O e-mail de outras pessoas nunca vem da API. */
const Amigos = {
  async buscarPessoas(termo) {
    const resposta = await requisitar('/usuarios/buscar/', { params: { q: termo.trim() } });
    return resposta.resultados;
  },

  async listar() {
    return (await requisitar('/amigos/')).amigos;
  },

  /** { recebidas: [...], enviadas: [...] } — só convites pendentes. */
  async convites() {
    return requisitar('/amigos/solicitacoes/');
  },

  /** Envia convite. Se a pessoa já tinha me convidado, vira amizade na hora. */
  async convidar(usuarioId) {
    return requisitar('/amigos/solicitacoes/', { method: 'POST', corpo: { usuario_id: usuarioId } });
  },

  async aceitar(conviteId) {
    return requisitar(`/amigos/solicitacoes/${conviteId}/aceitar/`, { method: 'POST' });
  },

  /** Recusa um convite recebido ou cancela um convite enviado. */
  async apagarConvite(conviteId) {
    await requisitar(`/amigos/solicitacoes/${conviteId}/`, { method: 'DELETE' });
  },

  async desfazer(usuarioId) {
    await requisitar(`/amigos/${encodeURIComponent(usuarioId)}/`, { method: 'DELETE' });
  },

  /** Perfil de um amigo, ou null se não for amigo (ou não existir). */
  async perfil(usuarioId) {
    try {
      return await requisitar(`/amigos/${encodeURIComponent(usuarioId)}/`);
    } catch (erro) {
      if (erro.status === 404) return null;
      throw erro;
    }
  },

  async discos(usuarioId, filtros = {}) {
    return listarTodasAsPaginas(`/amigos/${encodeURIComponent(usuarioId)}/discos/`, paramsDosFiltros(filtros));
  },

  async disco(usuarioId, discoId) {
    try {
      return await requisitar(`/amigos/${encodeURIComponent(usuarioId)}/discos/${encodeURIComponent(discoId)}/`);
    } catch (erro) {
      if (erro.status === 404) return null;
      throw erro;
    }
  },
};


/* 2b. Autenticação -----------------------------------------------------------
   Contas e senhas ficam no servidor (a senha é guardada com hash pelo Django).
   O navegador guarda apenas o token devolvido no login, que é enviado em
   todas as requisições para dizer "sou eu". */
const Autenticacao = {
  _usuario: null,
  _token: null,

  token() {
    return this._token;
  },

  usuarioAtual() {
    return this._usuario;
  },

  /** Recupera a sessão salva e confirma com o servidor se o token ainda vale. */
  async restaurarSessao() {
    this._token = lerTokenSalvo();
    if (!this._token) return null;
    try {
      this._usuario = await requisitar('/auth/perfil/');
    } catch (erro) {
      // Token recusado: apaga. Servidor fora do ar: mantém o token para tentar depois.
      if (erro.status === 401) this._limpar();
      else throw erro;
    }
    return this._usuario;
  },

  async entrar(email, senha, lembrar) {
    const resposta = await requisitar('/auth/login/', {
      method: 'POST',
      corpo: { email: normalizarEmail(email), senha },
    });
    this._iniciarSessao(resposta, lembrar);
    return this._usuario;
  },

  async cadastrar({ nome, email, senha }) {
    const resposta = await requisitar('/auth/cadastro/', {
      method: 'POST',
      corpo: { nome: nome.trim(), email: normalizarEmail(email), senha },
    });
    this._iniciarSessao(resposta, true);
    return this._usuario;
  },

  /** Pede o código de recuperação. A resposta é igual exista ou não a conta. */
  async pedirCodigo(email) {
    return requisitar('/auth/senha/esqueci/', {
      method: 'POST',
      corpo: { email: normalizarEmail(email) },
    });
  },

  /** Troca a senha com o código e já entra na conta (sessão de "Manter conectado"). */
  async redefinirSenha({ email, codigo, novaSenha }) {
    const resposta = await requisitar('/auth/senha/redefinir/', {
      method: 'POST',
      corpo: { email: normalizarEmail(email), codigo, nova_senha: novaSenha },
    });
    this._iniciarSessao(resposta, true);
    return this._usuario;
  },

  /**
   * Atualiza nome, bio e foto do usuário logado (o e-mail não muda).
   * Sem foto nova, envia JSON. Com foto nova (ou para remover), envia
   * FormData, porque arquivos não cabem em JSON.
   */
  async atualizarPerfil({ nome, bio, fotoArquivo = null, removerFoto = false }) {
    let corpo = { nome, bio: bio || '' };
    if (fotoArquivo || removerFoto) {
      corpo = new FormData();
      corpo.append('nome', nome);
      corpo.append('bio', bio || '');
      if (fotoArquivo) corpo.append('foto', fotoArquivo, 'foto.jpg');
      else corpo.append('remover_foto', 'true');
    }
    this._usuario = await requisitar('/auth/perfil/', { method: 'PATCH', corpo });
    return this._usuario;
  },

  /**
   * Exclui a conta de vez (discos, capas e amizades saem junto).
   * O servidor exige a senha atual: se ela estiver errada, lança ErroApi
   * com status 400 e nada é apagado.
   */
  async excluirConta(senha) {
    await requisitar('/auth/perfil/excluir/', { method: 'DELETE', corpo: { senha } });
    this._limpar(); // o token já não vale no servidor; apaga a cópia local
  },

  /** Sai da conta: invalida o token no servidor e apaga a cópia local. */
  sair() {
    if (this._token) {
      // Não precisa esperar a resposta: localmente a sessão já termina agora.
      requisitar('/auth/logout/', { method: 'POST' }).catch(() => {});
    }
    this._limpar();
  },

  _iniciarSessao({ token, usuario }, lembrar) {
    this._limpar();
    this._token = token;
    this._usuario = usuario;
    try {
      (lembrar ? localStorage : sessionStorage).setItem(CHAVE_TOKEN, token);
    } catch { /* armazenamento bloqueado: a sessão vale só enquanto a página estiver aberta */ }
  },

  _limpar() {
    this._token = null;
    this._usuario = null;
    try {
      localStorage.removeItem(CHAVE_TOKEN);
      sessionStorage.removeItem(CHAVE_TOKEN);
    } catch { /* armazenamento indisponível */ }
  },
};

function lerTokenSalvo() {
  try {
    return localStorage.getItem(CHAVE_TOKEN) || sessionStorage.getItem(CHAVE_TOKEN);
  } catch {
    return null;
  }
}

function normalizarEmail(email) {
  return (email || '').trim().toLowerCase();
}

function emailEhValido(email) {
  return /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/.test(email);
}


/* 3. Utilitários --------------------------------------------------------- */
function pluralizar(qtd, singular, plural) {
  return `${qtd} ${qtd === 1 ? singular : plural}`;
}

function formatarData(iso) {
  const data = new Date(iso);
  if (Number.isNaN(data.getTime())) return '';
  return data.toLocaleDateString('pt-BR', { day: '2-digit', month: 'short', year: 'numeric' });
}

function formatarBytes(bytes) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace('.', ',')} MB`;
}

function iniciais(nome) {
  const palavras = (nome || '').replace(/[^\p{L}\p{N}\s]/gu, ' ').trim().split(/\s+/).filter(Boolean);
  if (!palavras.length) return '?';
  return palavras.slice(0, 2).map((p) => p[0]).join('');
}

// Cor estável a partir do nome, para a capa gerada quando não há imagem
function corDoNome(nome) {
  let hash = 0;
  for (const letra of nome || '') hash = (hash * 31 + letra.charCodeAt(0)) >>> 0;
  const matiz = hash % 360;
  return `linear-gradient(140deg, hsl(${matiz} 45% 34%), hsl(${(matiz + 40) % 360} 35% 14%))`;
}

function criarElemento(tag, classe, texto) {
  const elemento = document.createElement(tag);
  if (classe) elemento.className = classe;
  if (texto !== undefined) elemento.textContent = texto;
  return elemento;
}

/** Preenche um elemento .capa com a imagem do disco ou com uma capa gerada. */
function preencherCapa(elemento, disco) {
  elemento.replaceChildren();
  elemento.classList.remove('capa--gerada', 'capa--vazia');
  elemento.style.removeProperty('--capa-fundo');
  elemento.removeAttribute('role');
  elemento.removeAttribute('aria-label');

  if (disco.capa) {
    const img = document.createElement('img');
    img.src = disco.capa;
    img.alt = `Capa do disco ${disco.nome}`;
    img.loading = 'lazy';
    img.decoding = 'async';
    elemento.append(img);
  } else {
    elemento.classList.add('capa--gerada');
    elemento.style.setProperty('--capa-fundo', corDoNome(disco.nome));
    elemento.setAttribute('role', 'img');
    elemento.setAttribute('aria-label', `Disco ${disco.nome} (sem capa)`);
    elemento.append(criarElemento('span', 'capa__iniciais', iniciais(disco.nome)));
  }
}

/** Cria a exibição de estrelas (somente leitura). */
function criarEstrelas(nota, grande = false) {
  const caixa = criarElemento('span', grande ? 'estrelas estrelas--grande' : 'estrelas');
  caixa.setAttribute('role', 'img');
  caixa.setAttribute('aria-label', `Nota ${nota} de 5`);
  for (let i = 1; i <= 5; i++) {
    const estrela = criarElemento('span', i <= nota ? 'cheia' : '', '★');
    estrela.setAttribute('aria-hidden', 'true');
    caixa.append(estrela);
  }
  return caixa;
}


/* 4. Estado e referências aos elementos --------------------------------- */
const estado = {
  discos: [],
  filtros: { busca: '', genero: '', notaMin: 0, ordem: 'recentes' },
  // capa: endereço da imagem mostrada na prévia (URL do servidor ou da imagem recém-escolhida)
  // capaArquivo: nova capa recortada, ainda não enviada (Blob JPEG)
  // capaDeezer: endereço de uma capa escolhida no Deezer (o back-end baixa ao salvar)
  // removerCapa: true quando o usuário tirou a capa de um disco que já tinha uma
  form: { modo: 'novo', id: null, capa: null, capaArquivo: null, capaDeezer: null, removerCapa: false, nota: 0, processando: false, enviando: false },
  idParaExcluir: null,
  nomeParaExcluir: '',
};

const $ = (id) => document.getElementById(id);

const el = {
  views: document.querySelectorAll('.view'),
  linksMenu: document.querySelectorAll('.menu a'),
  menu: $('menu-principal'),
  botaoMenu: $('botao-menu'),
  botaoBuscar: $('botao-buscar'),
  busca: $('busca'),

  // catálogo
  filtroGenero: $('filtro-genero'),
  filtroNota: $('filtro-nota'),
  filtroOrdem: $('filtro-ordem'),
  limparFiltros: $('limpar-filtros'),
  limparFiltrosVazio: $('limpar-filtros-vazio'),
  lista: $('lista-discos'),
  contagem: $('contagem'),
  vazioCatalogo: $('vazio-catalogo'),
  vazioBusca: $('vazio-busca'),
  tplCard: $('tpl-card'),

  // formulário
  form: $('form-disco'),
  tituloForm: $('titulo-form'),
  formVoltar: $('form-voltar'),
  formCancelar: $('form-cancelar'),
  formSalvar: $('form-salvar'),
  nome: $('nome'),
  artista: $('artista'),
  ano: $('ano'),
  genero: $('genero'),
  review: $('review'),
  reviewContador: $('review-contador'),
  avaliacao: $('avaliacao'),
  notaRotulo: $('nota-rotulo'),
  capaUpload: $('capa-upload'),
  capaPrevia: $('capa-previa'),
  capaInput: $('capa-input'),
  capaRotulo: $('capa-rotulo'),
  capaRemover: $('capa-remover'),
  capaErro: $('capa-erro'),
  capaProcessando: $('capa-processando'),

  // preencher pelo Deezer
  deezer: $('deezer'),
  formDeezer: $('form-deezer'),
  deezerTermo: $('deezer-termo'),
  deezerBuscar: $('deezer-buscar'),
  deezerStatus: $('deezer-status'),
  deezerResultados: $('deezer-resultados'),

  // detalhes
  detCapa: $('det-capa'),
  detGenero: $('det-genero'),
  detNome: $('det-nome'),
  detArtista: $('det-artista'),
  detAno: $('det-ano'),
  detNota: $('det-nota'),
  detReview: $('det-review'),
  detDatas: $('det-datas'),
  detEditar: $('det-editar'),
  detExcluir: $('det-excluir'),
  detAcoes: $('det-acoes'),
  detDono: $('det-dono'),
  detVoltar: $('det-voltar'),
  detVoltarTexto: $('det-voltar-texto'),

  // amigos (extra)
  menuConvites: $('menu-convites'),
  formBuscaPessoas: $('form-busca-pessoas'),
  buscaPessoas: $('busca-pessoas'),
  botaoBuscaPessoas: $('botao-busca-pessoas'),
  pessoasStatus: $('pessoas-status'),
  listaPessoas: $('lista-pessoas'),
  listaRecebidos: $('lista-recebidos'),
  recebidosVazio: $('recebidos-vazio'),
  listaEnviados: $('lista-enviados'),
  enviadosVazio: $('enviados-vazio'),
  listaAmigos: $('lista-amigos'),
  amigosVazio: $('amigos-vazio'),
  amigosTotal: $('amigos-total'),
  amigoAvatar: $('amigo-avatar'),
  amigoNome: $('amigo-nome'),
  amigoBio: $('amigo-bio'),
  amigoContagem: $('amigo-contagem'),
  amigoBusca: $('amigo-busca'),
  amigoDiscos: $('amigo-discos'),
  amigoVazio: $('amigo-vazio'),

  // modal, avisos
  modal: $('modal-excluir'),
  modalTexto: $('modal-texto'),
  avisos: $('avisos'),

  // acesso (login / criar conta) e usuário logado
  telaAcesso: $('tela-acesso'),
  acessoArte: $('acesso-arte'),
  acessoSlides: $('acesso-slides'),
  acessoLegenda: $('acesso-legenda'),
  acessoLegendaMusica: $('acesso-legenda-musica'),
  acessoTitulo: $('acesso-titulo'),
  acessoSub: $('acesso-sub'),
  formLogin: $('form-login'),
  formCadastro: $('form-cadastro'),
  loginEmail: $('login-email'),
  loginSenha: $('login-senha'),
  loginLembrar: $('login-lembrar'),
  cadNome: $('cad-nome'),
  cadEmail: $('cad-email'),
  cadSenha: $('cad-senha'),
  cadConfirmar: $('cad-confirmar'),
  formEsqueci: $('form-esqueci'),
  esqEmail: $('esq-email'),
  formRedefinir: $('form-redefinir'),
  redefAviso: $('redef-aviso'),
  redefCodigo: $('redef-codigo'),
  redefSenha: $('redef-senha'),
  redefConfirmar: $('redef-confirmar'),
  redefReenviar: $('redef-reenviar'),
  usuarioAvatar: $('usuario-avatar'),
  usuarioLink: $('usuario-link'),

  // perfil
  perfilVer: $('perfil-ver'),
  perfilAvatar: $('perfil-avatar'),
  perfilNome: $('perfil-nome'),
  perfilEmail: $('perfil-email'),
  perfilDesde: $('perfil-desde'),
  perfilBio: $('perfil-bio'),
  perfilTotal: $('perfil-total'),
  perfilMedia: $('perfil-media'),
  perfilGenero: $('perfil-genero'),
  perfilDestaques: $('perfil-destaques'),
  perfilDestaquesVazio: $('perfil-destaques-vazio'),
  formPerfil: $('form-perfil'),
  perfilFotoPrevia: $('perfil-foto-previa'),
  perfilFotoInput: $('perfil-foto-input'),
  perfilFotoRotulo: $('perfil-foto-rotulo'),
  perfilFotoRemover: $('perfil-foto-remover'),
  perfilNomeCampo: $('perfil-nome-campo'),
  perfilEmailCampo: $('perfil-email-campo'),
  perfilBioCampo: $('perfil-bio-campo'),
  perfilBioContador: $('perfil-bio-contador'),
  perfilSalvar: $('perfil-salvar'),
  botaoExcluirConta: $('botao-excluir-conta'),
  modalExcluirConta: $('modal-excluir-conta'),
  formExcluirConta: $('form-excluir-conta'),
  excluirContaTotal: $('excluir-conta-total'),
  excluirContaSenha: $('excluir-conta-senha'),
  erroExcluirContaSenha: $('erro-excluir-conta-senha'),
  confirmarExcluirConta: $('confirmar-excluir-conta'),
  usuarioNome: $('usuario-nome'),
  botaoSair: $('botao-sair'),
  menuSair: $('menu-sair'),
};


/* 5. Navegação ------------------------------------------------------------ */
function lerRota() {
  const partes = location.hash.replace(/^#\/?/, '').split('/');
  return {
    rota: partes[0] || '',
    id: partes[1] ? decodeURIComponent(partes[1]) : null,
    // Ex.: em #/amigo/ID/disco/DISCO_ID, sub = 'disco' e subId = DISCO_ID
    sub: partes[2] || null,
    subId: partes[3] ? decodeURIComponent(partes[3]) : null,
  };
}

function irPara(hash) {
  if (location.hash === hash) tratarRota();
  else location.hash = hash;
}

async function tratarRota() {
  if (!Autenticacao.usuarioAtual()) return mostrarAcesso('login');
  const { rota, id, sub, subId } = lerRota();
  fecharMenu();

  switch (rota) {
    case '':
    case 'inicio':
      mostrarView('catalogo', '');
      renderizarCatalogo();
      break;
    case 'adicionar':
      mostrarView('form', 'adicionar');
      prepararFormulario(null);
      break;
    case 'editar': {
      const disco = await buscarDiscoDaRota(id);
      if (disco === undefined) return; // o usuário já foi para outra tela
      if (!disco) return discoNaoEncontrado();
      mostrarView('form', '');
      prepararFormulario(disco);
      break;
    }
    case 'disco': {
      const disco = await buscarDiscoDaRota(id);
      if (disco === undefined) return;
      if (!disco) return discoNaoEncontrado();
      mostrarView('detalhes', '');
      renderizarDetalhes(disco);
      break;
    }
    case 'sobre':
      mostrarView('sobre', 'sobre');
      renderizarSobre();
      break;
    case 'amigos':
      mostrarView('amigos', 'amigos');
      renderizarAmigos();
      break;
    case 'amigo':
      // #/amigo/ID → coleção; #/amigo/ID/disco/DISCO_ID → detalhes (só leitura)
      if (sub === 'disco' && subId) await abrirDiscoDoAmigo(id, subId);
      else await abrirColecaoDoAmigo(id);
      break;
    case 'perfil':
      if (id === 'editar') {
        mostrarView('perfil', 'perfil', 'titulo-perfil-editar');
        abrirEdicaoPerfil();
      } else {
        mostrarView('perfil', 'perfil', 'perfil-nome');
        renderizarPerfil();
      }
      break;
    default:
      irPara('#/');
  }
}

/**
 * Busca no servidor o disco aberto pela rota (#/disco/ID ou #/editar/ID).
 * Devolve o disco, null se não existir, ou undefined se a busca deve ser
 * ignorada (falhou ou o usuário mudou de tela enquanto esperava).
 */
async function buscarDiscoDaRota(id) {
  const hashDoPedido = location.hash;
  try {
    const disco = await Repositorio.obter(id);
    return location.hash === hashDoPedido ? disco : undefined;
  } catch (erro) {
    if (location.hash === hashDoPedido) {
      tratarErroGeral(erro, 'Não foi possível abrir o disco.');
      if (erro.status !== 401) irPara('#/');
    }
    return undefined;
  }
}

function mostrarView(nome, rotaMenu, idTitulo) {
  el.views.forEach((view) => { view.hidden = view.dataset.view !== nome; });
  [...el.linksMenu, el.usuarioLink].forEach((link) => {
    const rotaLink = link === el.usuarioLink ? 'perfil' : link.dataset.rota;
    if (rotaLink === rotaMenu) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  window.scrollTo(0, 0);

  // Leva o foco ao título da tela (ajuda quem navega por teclado/leitor de tela),
  // exceto no catálogo quando o usuário está digitando na busca.
  if (document.activeElement !== el.busca) {
    const titulo = idTitulo ? $(idTitulo) : document.querySelector(`.view[data-view="${nome}"] [tabindex="-1"]`);
    if (titulo) titulo.focus({ preventScroll: true });
  }
}

function discoNaoEncontrado() {
  avisar('Esse disco não foi encontrado. Ele pode ter sido excluído.', 'erro');
  irPara('#/');
}

function alternarMenu() {
  const aberto = el.menu.classList.toggle('aberto');
  el.botaoMenu.setAttribute('aria-expanded', String(aberto));
  el.botaoMenu.setAttribute('aria-label', aberto ? 'Fechar menu' : 'Abrir menu');
}

function fecharMenu() {
  el.menu.classList.remove('aberto');
  el.botaoMenu.setAttribute('aria-expanded', 'false');
  el.botaoMenu.setAttribute('aria-label', 'Abrir menu');
}


/* 6. Catálogo: listagem, busca e filtros --------------------------------- */
/*
  Como o catálogo usa a API:
  - estado.discos guarda o catálogo COMPLETO do usuário. Ele alimenta o total,
    as opções de gênero com contagem e os números do perfil.
  - Quando há busca, filtro ou ordem diferente de "recentes", a lista exibida
    vem do servidor já filtrada (RF10, RF11). Sem nada disso, usamos
    estado.discos direto, sem nova requisição (RNF03).
*/
async function recarregarDiscos() {
  estado.discos = await Repositorio.listar();
}

// Cada pedido ao servidor ganha um número. Se o usuário digitar rápido, só a
// resposta do pedido mais recente é desenhada; as antigas são ignoradas.
let ultimoPedidoCatalogo = 0;
let temporizadorBusca = null;

function precisaConsultarServidor() {
  return filtrosAtivos() || estado.filtros.ordem !== 'recentes';
}

function filtrosAtivos() {
  const f = estado.filtros;
  return Boolean(f.busca.trim() || f.genero || f.notaMin);
}

/** Mostra no filtro apenas os gêneros que existem no catálogo, com a quantidade. */
function atualizarOpcoesDeGenero() {
  const contagem = {};
  estado.discos.forEach((disco) => { contagem[disco.genero] = (contagem[disco.genero] || 0) + 1; });

  // Se o gênero filtrado deixou de existir (ex.: disco excluído), volta para "Todos"
  if (estado.filtros.genero && !contagem[estado.filtros.genero]) estado.filtros.genero = '';

  const opcoes = [new Option('Todos', '')];
  GENEROS.filter((g) => contagem[g]).forEach((g) => opcoes.push(new Option(`${g} (${contagem[g]})`, g)));
  el.filtroGenero.replaceChildren(...opcoes);
  el.filtroGenero.value = estado.filtros.genero;
}

/** Monta o card de um disco. "endereco" muda o link (ex.: disco de um amigo). */
function criarCard(disco, endereco = `#/disco/${encodeURIComponent(disco.id)}`) {
  const card = el.tplCard.content.firstElementChild.cloneNode(true);
  const link = card.querySelector('.card__link');
  link.href = endereco;
  link.setAttribute('aria-label', `${disco.nome}${disco.artista ? `, de ${disco.artista}` : ''} — nota ${disco.nota} de 5. Ver detalhes`);

  preencherCapa(card.querySelector('.card__capa'), disco);
  card.querySelector('.card__nome').textContent = disco.nome;
  card.querySelector('.card__meta').textContent = [disco.artista, disco.ano].filter(Boolean).join(' · ');
  card.querySelector('.card__genero').textContent = disco.genero;
  card.querySelector('.card__estrelas').replaceWith(criarEstrelas(disco.nota));
  return card;
}

async function renderizarCatalogo() {
  atualizarOpcoesDeGenero();
  el.filtroNota.value = String(estado.filtros.notaMin);
  el.filtroOrdem.value = estado.filtros.ordem;

  if (!precisaConsultarServidor()) {
    desenharCatalogo(estado.discos);
    return;
  }

  const pedido = ++ultimoPedidoCatalogo;
  el.contagem.textContent = 'Buscando…';
  el.lista.setAttribute('aria-busy', 'true');
  try {
    const resultado = await Repositorio.listar(estado.filtros);
    if (pedido !== ultimoPedidoCatalogo) return; // chegou uma resposta mais nova
    desenharCatalogo(resultado);
  } catch (erro) {
    if (pedido !== ultimoPedidoCatalogo) return;
    tratarErroGeral(erro, 'Não foi possível carregar o catálogo.');
    desenharCatalogo([]);
  } finally {
    if (pedido === ultimoPedidoCatalogo) el.lista.removeAttribute('aria-busy');
  }
}

/** Desenha os cards, os estados vazios e a contagem do catálogo. */
function desenharCatalogo(resultado) {
  const total = estado.discos.length;
  const ativos = filtrosAtivos();

  el.lista.replaceChildren(...resultado.map((disco, i) => {
    const card = criarCard(disco);
    card.style.animationDelay = `${Math.min(i, 12) * 30}ms`;
    return card;
  }));

  el.vazioCatalogo.hidden = total > 0;
  el.vazioBusca.hidden = total === 0 || resultado.length > 0;
  el.lista.hidden = resultado.length === 0;
  el.limparFiltros.hidden = !ativos;

  if (total === 0) el.contagem.textContent = 'Nenhum disco cadastrado ainda';
  else if (ativos) el.contagem.textContent = `${pluralizar(resultado.length, 'resultado', 'resultados')} de ${pluralizar(total, 'disco', 'discos')}`;
  else el.contagem.textContent = pluralizar(total, 'disco no catálogo', 'discos no catálogo');
}

function limparFiltros() {
  estado.filtros = { ...estado.filtros, busca: '', genero: '', notaMin: 0 };
  el.busca.value = '';
  renderizarCatalogo();
}

function aoBuscar() {
  estado.filtros.busca = el.busca.value;
  // Espera o usuário parar de digitar antes de consultar o servidor,
  // para não fazer uma requisição a cada letra (RNF03).
  clearTimeout(temporizadorBusca);
  temporizadorBusca = setTimeout(() => {
    // Buscar a partir de outra tela leva ao catálogo com os resultados
    if (lerRota().rota !== '' && lerRota().rota !== 'inicio') irPara('#/');
    else renderizarCatalogo();
  }, ESPERA_BUSCA);
}


/* 7. Formulário: cadastro, edição, validação e upload de capa ------------ */
const CAMPOS_TEXTO = ['nome', 'artista', 'ano', 'genero', 'review'];

function montarControlesDoFormulario() {
  // Gêneros
  GENEROS.forEach((g) => el.genero.append(new Option(g, g)));

  // Ano
  el.ano.min = ANO_MIN;
  el.ano.max = ANO_MAX;
  el.ano.placeholder = `Ex.: ${ANO_MAX - 1}`;

  // Estrelas (radio buttons: funcionam com teclado — setas esquerda/direita)
  for (let i = 1; i <= 5; i++) {
    const input = document.createElement('input');
    Object.assign(input, { type: 'radio', name: 'nota', id: `nota-${i}`, value: String(i), className: 'sr-only' });
    const label = criarElemento('label');
    label.htmlFor = input.id;
    label.title = `${i} — ${ROTULOS_NOTA[i]}`;
    label.innerHTML = `<span aria-hidden="true">★</span><span class="sr-only">${pluralizar(i, 'estrela', 'estrelas')} (${ROTULOS_NOTA[i]})</span>`;
    label.dataset.valor = String(i);
    el.avaliacao.append(input, label);
  }
}

function destacarEstrelas(valor) {
  el.avaliacao.querySelectorAll('label').forEach((label) => {
    label.classList.toggle('ativa', Number(label.dataset.valor) <= valor);
  });
}

function definirNota(valor) {
  estado.form.nota = valor;
  el.avaliacao.querySelectorAll('input').forEach((input) => { input.checked = Number(input.value) === valor; });
  destacarEstrelas(valor);
  el.notaRotulo.textContent = valor ? `${valor} de 5 — ${ROTULOS_NOTA[valor]}` : 'Selecione uma nota';
}

function atualizarContadorReview() {
  const qtd = el.review.value.length;
  el.reviewContador.textContent = `${qtd} / ${LIMITES.review}`;
  el.reviewContador.classList.toggle('perto', qtd > LIMITES.review * 0.9);
}

function renderizarPreviaCapa() {
  const temCapa = Boolean(estado.form.capa);
  if (temCapa) {
    preencherCapa(el.capaPrevia, { capa: estado.form.capa, nome: el.nome.value.trim() || 'novo disco' });
  } else {
    preencherCapa(el.capaPrevia, { nome: '' });
    el.capaPrevia.classList.remove('capa--gerada');
    el.capaPrevia.removeAttribute('role');
    el.capaPrevia.removeAttribute('aria-label');
    el.capaPrevia.classList.add('capa--vazia');
    el.capaPrevia.innerHTML = '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="3" width="18" height="18" rx="2"/><circle cx="9" cy="9" r="2"/><path d="m21 15-5-5L5 21"/></svg>';
  }
  el.capaRotulo.textContent = temCapa ? 'Trocar capa' : 'Selecionar imagem';
  el.capaRemover.hidden = !temCapa;
}

/** Abre o formulário vazio (novo) ou preenchido com um disco (edição). */
function prepararFormulario(disco) {
  el.form.reset();
  limparErros();
  liberarPreviaLocal();
  estado.form = {
    modo: disco ? 'editar' : 'novo',
    id: disco ? disco.id : null,
    capa: disco ? disco.capa || null : null,
    capaArquivo: null,
    capaDeezer: null,
    removerCapa: false,
    nota: 0,
    processando: false,
    enviando: false,
  };
  prepararDeezer(!disco); // a busca no Deezer só aparece ao adicionar

  el.tituloForm.textContent = disco ? 'Editar disco' : 'Adicionar novo disco';
  el.formSalvar.textContent = disco ? 'Salvar alterações' : 'Salvar';
  const voltarPara = disco ? `#/disco/${encodeURIComponent(disco.id)}` : '#/';
  el.formVoltar.href = voltarPara;
  el.formCancelar.href = voltarPara;

  if (disco) {
    el.nome.value = disco.nome;
    el.artista.value = disco.artista || '';
    el.ano.value = disco.ano;
    el.genero.value = disco.genero;
    el.review.value = disco.review || '';
  }
  definirNota(disco ? Number(disco.nota) : 0);
  atualizarContadorReview();
  renderizarPreviaCapa();
  definirProcessando(false);
}

function lerFormulario() {
  const texto = (campo) => el[campo].value.trim();
  return {
    nome: texto('nome'),
    artista: texto('artista') || null,
    ano: texto('ano'),
    genero: el.genero.value,
    nota: estado.form.nota,
    review: texto('review') || null,
    capaArquivo: estado.form.capaArquivo,
    capaDeezer: estado.form.capaDeezer,
    removerCapa: estado.form.removerCapa,
  };
}

/** Valida os dados. Retorna { dados (limpos), erros: { campo: mensagem } }. */
function validarDisco(entrada) {
  const erros = {};

  if (!entrada.nome) erros.nome = 'Este campo é obrigatório.';
  else if (entrada.nome.length > LIMITES.nome) erros.nome = `Use no máximo ${LIMITES.nome} caracteres.`;

  if (entrada.artista && entrada.artista.length > LIMITES.artista) erros.artista = `Use no máximo ${LIMITES.artista} caracteres.`;

  const ano = Number(entrada.ano);
  if (!entrada.ano) erros.ano = 'Este campo é obrigatório.';
  else if (!/^\d{4}$/.test(entrada.ano) || ano < ANO_MIN || ano > ANO_MAX) erros.ano = `Informe um ano entre ${ANO_MIN} e ${ANO_MAX}.`;

  if (!entrada.genero) erros.genero = 'Selecione um gênero.';
  else if (!GENEROS.includes(entrada.genero)) erros.genero = 'Gênero inválido.';

  if (![1, 2, 3, 4, 5].includes(entrada.nota)) erros.nota = 'Dê uma nota de 1 a 5 estrelas.';

  if (entrada.review && entrada.review.length > LIMITES.review) erros.review = `Use no máximo ${LIMITES.review} caracteres.`;

  return { dados: { ...entrada, ano }, erros };
}

/** Mostra os erros ao lado de cada campo. Serve para os erros do front e da API. */
function mostrarErros(erros) {
  limparErros();
  Object.entries(erros).forEach(([campo, mensagem]) => {
    if (campo === 'capa') {
      el.capaErro.textContent = mensagem;
      return;
    }
    const caixaErro = $(`erro-${campo}`);
    if (!caixaErro) return; // campo sem lugar na tela: aparece no aviso geral
    caixaErro.textContent = mensagem;
    if (campo === 'nota') el.avaliacao.classList.add('invalida');
    else el[campo].setAttribute('aria-invalid', 'true');
  });
}

function limparErros() {
  CAMPOS_TEXTO.forEach((campo) => {
    el[campo].removeAttribute('aria-invalid');
    $(`erro-${campo}`).textContent = '';
  });
  $('erro-nota').textContent = '';
  el.avaliacao.classList.remove('invalida');
  el.capaErro.textContent = '';
}

function limparErroDoCampo(campo) {
  const erro = $(`erro-${campo}`);
  if (!erro || !erro.textContent) return;
  erro.textContent = '';
  if (campo === 'nota') el.avaliacao.classList.remove('invalida');
  else el[campo].removeAttribute('aria-invalid');
}

function focarPrimeiroErro(erros) {
  const ordem = ['nome', 'artista', 'ano', 'genero', 'nota', 'review'];
  const primeiro = ordem.find((campo) => erros[campo]);
  if (primeiro === 'nota') el.avaliacao.querySelector('input').focus();
  else if (primeiro) el[primeiro].focus();
}

async function salvarFormulario(evento) {
  evento.preventDefault();
  if (estado.form.processando || estado.form.enviando) return;

  // 1ª validação: no navegador, para dar retorno imediato (RF12)
  const { dados, erros } = validarDisco(lerFormulario());
  if (Object.keys(erros).length) {
    mostrarErros(erros);
    focarPrimeiroErro(erros);
    avisar('Revise os campos destacados antes de salvar.', 'erro');
    return;
  }

  const editando = estado.form.modo === 'editar';
  definirEnviando(true);
  try {
    // 2ª validação: no servidor, que tem a palavra final (RNF05)
    const disco = editando
      ? await Repositorio.atualizar(estado.form.id, dados)
      : await Repositorio.criar(dados);

    await recarregarDiscos();
    avisar(editando ? 'Alterações salvas.' : `“${disco.nome}” foi adicionado ao catálogo.`);
    irPara(`#/disco/${encodeURIComponent(disco.id)}`);
  } catch (erro) {
    definirEnviando(false);
    if (erro.status === 400 && Object.keys(erro.campos).length) {
      // O servidor recusou algum campo: mostra a mensagem dele ao lado do campo
      mostrarErros(erro.campos);
      focarPrimeiroErro(erro.campos);
      avisar('Revise os campos destacados antes de salvar.', 'erro');
    } else if (erro.status === 404) {
      discoNaoEncontrado();
    } else {
      tratarErroGeral(erro, 'Não foi possível salvar o disco. Tente novamente.');
    }
  }
}

/** Trava o botão enquanto o disco é enviado, para evitar cliques duplos. */
function definirEnviando(ativo) {
  estado.form.enviando = ativo;
  el.formSalvar.disabled = ativo || estado.form.processando;
  el.formSalvar.setAttribute('aria-busy', String(ativo));
  if (ativo) el.formSalvar.textContent = 'Salvando…';
  else el.formSalvar.textContent = estado.form.modo === 'editar' ? 'Salvar alterações' : 'Salvar';
}

/* --- Upload de capa --- */
function definirProcessando(ativo) {
  estado.form.processando = ativo;
  el.capaProcessando.hidden = !ativo;
  el.formSalvar.disabled = ativo || estado.form.enviando;
  el.capaInput.disabled = ativo;
}

async function receberArquivoDeCapa(arquivo) {
  el.capaErro.textContent = '';
  if (!arquivo) return;

  if (!TIPOS_CAPA.includes(arquivo.type)) {
    el.capaErro.textContent = 'Formato não suportado. Use uma imagem JPG, PNG ou WEBP.';
    return;
  }
  if (arquivo.size > MAX_CAPA_BYTES) {
    el.capaErro.textContent = `A imagem tem ${formatarBytes(arquivo.size)}. O limite é 5 MB.`;
    return;
  }

  definirProcessando(true);
  try {
    const capaRecortada = await reduzirImagem(arquivo);
    liberarPreviaLocal();
    estado.form.capaArquivo = capaRecortada;               // vai no FormData ao salvar
    estado.form.capa = URL.createObjectURL(capaRecortada); // só para a prévia
    estado.form.capaDeezer = null;                          // o arquivo escolhido tem prioridade
    estado.form.removerCapa = false;
    renderizarPreviaCapa();
  } catch (erro) {
    console.error(erro);
    el.capaErro.textContent = 'Não foi possível ler esta imagem. Tente outro arquivo.';
  } finally {
    definirProcessando(false);
    el.capaInput.value = ''; // permite escolher o mesmo arquivo de novo
  }
}

/** Libera da memória a prévia de uma capa escolhida e ainda não enviada. */
function liberarPreviaLocal() {
  if (estado.form.capaArquivo && estado.form.capa) URL.revokeObjectURL(estado.form.capa);
}

/**
 * Recorta a imagem no centro em formato quadrado, reduz para LADO_MAX_CAPA
 * e converte para JPEG. Assim o envio é rápido e cada capa ocupa poucos KB
 * no servidor. Devolve um Blob (um "arquivo" em memória) pronto para o FormData.
 */
function reduzirImagem(arquivo, ladoMax = LADO_MAX_CAPA) {
  return new Promise((resolver, rejeitar) => {
    const url = URL.createObjectURL(arquivo);
    const img = new Image();

    img.onload = () => {
      URL.revokeObjectURL(url);
      const lado = Math.min(img.naturalWidth, img.naturalHeight);
      if (!lado) return rejeitar(new Error('Imagem vazia'));

      const destino = Math.min(ladoMax, lado);
      const canvas = document.createElement('canvas');
      canvas.width = destino;
      canvas.height = destino;
      const ctx = canvas.getContext('2d');
      ctx.fillStyle = '#ffffff'; // fundo branco para PNGs com transparência
      ctx.fillRect(0, 0, destino, destino);
      ctx.imageSmoothingQuality = 'high';
      const sx = (img.naturalWidth - lado) / 2;
      const sy = (img.naturalHeight - lado) / 2;
      ctx.drawImage(img, sx, sy, lado, lado, 0, 0, destino, destino);

      canvas.toBlob((blob) => {
        if (blob) resolver(blob);
        else rejeitar(new Error('Falha ao converter a imagem'));
      }, 'image/jpeg', QUALIDADE_CAPA);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      rejeitar(new Error('Falha ao carregar a imagem'));
    };
    img.src = url;
  });
}

function removerCapa() {
  liberarPreviaLocal();
  // Só precisa avisar o servidor se o disco já estava salvo com uma capa
  estado.form.removerCapa = estado.form.modo === 'editar';
  estado.form.capaArquivo = null;
  estado.form.capaDeezer = null;
  estado.form.capa = null;
  el.capaErro.textContent = '';
  renderizarPreviaCapa();
  el.capaRotulo.focus();
}

/* --- Preencher pelo Deezer (melhoria opcional, fora dos RFs) --- */
function prepararDeezer(visivel) {
  el.deezer.hidden = !visivel;
  el.deezerTermo.value = '';
  el.deezerStatus.textContent = '';
  el.deezerResultados.replaceChildren();
}

async function buscarNoDeezer(evento) {
  evento.preventDefault();
  const termo = el.deezerTermo.value.trim();
  if (termo.length < 2) {
    el.deezerStatus.textContent = 'Digite pelo menos 2 letras do nome do álbum.';
    el.deezerTermo.focus();
    return;
  }

  el.deezerBuscar.disabled = true;
  el.deezerStatus.textContent = 'Buscando no Deezer…';
  el.deezerResultados.replaceChildren();
  try {
    const resultados = await Repositorio.buscarNoDeezer(termo);
    el.deezerStatus.textContent = resultados.length
      ? `${pluralizar(resultados.length, 'resultado encontrado', 'resultados encontrados')}. Escolha um para preencher o formulário.`
      : 'Nenhum álbum encontrado. Tente outro nome ou preencha manualmente.';
    el.deezerResultados.replaceChildren(...resultados.map(criarItemDeezer));
  } catch (erro) {
    // Falha no Deezer não impede o cadastro: o usuário pode preencher à mão
    el.deezerStatus.textContent = erro.campos?.q || erro.message;
  } finally {
    el.deezerBuscar.disabled = false;
  }
}

function criarItemDeezer(album) {
  const botao = criarElemento('button', 'deezer__item');
  botao.type = 'button';

  const capa = document.createElement('img');
  capa.src = album.capa_url;
  capa.alt = '';
  capa.loading = 'lazy';

  const texto = criarElemento('span', 'deezer__texto');
  texto.append(
    criarElemento('span', 'deezer__nome', album.nome),
    criarElemento('span', 'deezer__meta', [album.artista, album.ano].filter(Boolean).join(' · ')),
  );
  botao.append(capa, texto, criarElemento('span', 'deezer__usar', 'Usar este'));
  botao.setAttribute('aria-label', `Usar ${album.nome}${album.artista ? `, de ${album.artista}` : ''}${album.ano ? `, ${album.ano}` : ''}`);
  botao.addEventListener('click', () => usarAlbumDoDeezer(album));

  const item = document.createElement('li');
  item.append(botao);
  return item;
}

/** Preenche o formulário com o álbum escolhido. Nada é salvo ainda. */
function usarAlbumDoDeezer(album) {
  el.nome.value = album.nome;
  el.artista.value = album.artista || '';
  if (album.ano) el.ano.value = album.ano;
  ['nome', 'artista', 'ano'].forEach(limparErroDoCampo);

  if (album.capa_url) {
    liberarPreviaLocal();
    estado.form.capaArquivo = null;
    estado.form.capaDeezer = album.capa_url; // o back-end baixa ao salvar
    estado.form.capa = album.capa_url;       // a prévia mostra a imagem do Deezer
    estado.form.removerCapa = false;
    el.capaErro.textContent = '';
    renderizarPreviaCapa();
  }

  el.deezerResultados.replaceChildren();
  el.deezerStatus.textContent = `Formulário preenchido com “${album.nome}”. Confira o ano (pode ser de um relançamento) e escolha gênero e nota.`;
  el.genero.focus();
}

function configurarArrastarCapa() {
  const alvo = el.capaUpload.parentElement; // toda a coluna da capa
  ['dragenter', 'dragover'].forEach((tipo) => alvo.addEventListener(tipo, (e) => {
    e.preventDefault();
    el.capaUpload.classList.add('arrastando');
  }));
  ['dragleave', 'drop'].forEach((tipo) => alvo.addEventListener(tipo, (e) => {
    e.preventDefault();
    if (tipo === 'dragleave' && alvo.contains(e.relatedTarget)) return;
    el.capaUpload.classList.remove('arrastando');
  }));
  alvo.addEventListener('drop', (e) => {
    if (!estado.form.processando) receberArquivoDeCapa(e.dataTransfer.files[0]);
  });
}


/* 8. Detalhes --------------------------------------------------------------- */
/**
 * Mostra os detalhes de um disco. Com "dono" (um amigo), a tela fica só de
 * leitura: some editar/excluir e o "voltar" leva à coleção do amigo.
 */
function renderizarDetalhes(disco, dono = null) {
  document.title = `${disco.nome} — FAIXA`;
  el.detAcoes.hidden = Boolean(dono);
  el.detDono.hidden = !dono;
  if (dono) {
    const colecao = `#/amigo/${encodeURIComponent(dono.id)}`;
    el.detVoltar.href = colecao;
    el.detVoltarTexto.textContent = `Voltar à coleção de ${primeiroNome(dono.nome)}`;
    const link = criarElemento('a', '', dono.nome);
    link.href = colecao;
    el.detDono.replaceChildren('Disco da coleção de ', link, '.');
  } else {
    el.detVoltar.href = '#/';
    el.detVoltarTexto.textContent = 'Voltar ao catálogo';
  }
  preencherCapa(el.detCapa, disco);
  el.detCapa.querySelector('img')?.removeAttribute('loading');
  el.detGenero.textContent = disco.genero;
  el.detNome.textContent = disco.nome;
  el.detArtista.textContent = disco.artista || '';
  el.detAno.textContent = disco.ano;

  const nota = criarEstrelas(disco.nota, true);
  const rotulo = criarElemento('span', 'sr-only', ` — ${ROTULOS_NOTA[disco.nota]}`);
  el.detNota.replaceChildren(nota, rotulo);
  el.detNota.title = ROTULOS_NOTA[disco.nota] || '';

  const temReview = Boolean(disco.review);
  el.detReview.textContent = temReview ? disco.review : 'Nenhuma review escrita para este disco.';
  el.detReview.classList.toggle('sem-review', !temReview);

  const criado = formatarData(disco.criado_em);
  // O servidor grava as duas datas com microssegundos de diferença na criação,
  // então só conta como "editado" se a diferença passar de 1 segundo.
  const foiEditado = new Date(disco.atualizado_em) - new Date(disco.criado_em) > 1000;
  const editado = foiEditado ? formatarData(disco.atualizado_em) : '';
  el.detDatas.textContent = `Adicionado em ${criado}${editado ? ` · editado em ${editado}` : ''}`;

  el.detEditar.href = `#/editar/${encodeURIComponent(disco.id)}`;
  el.detExcluir.dataset.id = disco.id;
}


/* 9. Exclusão --------------------------------------------------------------- */
async function pedirExclusao(id) {
  // Usa o disco já carregado; só consulta o servidor se ele não estiver na lista
  let disco = estado.discos.find((d) => d.id === id);
  try {
    if (!disco) disco = await Repositorio.obter(id);
  } catch (erro) {
    return tratarErroGeral(erro, 'Não foi possível carregar o disco.');
  }
  if (!disco) return discoNaoEncontrado();
  estado.idParaExcluir = id;
  estado.nomeParaExcluir = disco.nome;

  // Navegadores sem <dialog> usam a confirmação nativa
  if (typeof el.modal.showModal !== 'function') {
    if (window.confirm(`Excluir “${disco.nome}”? Esta ação não pode ser desfeita.`)) confirmarExclusao();
    return;
  }
  el.modalTexto.textContent = `Tem certeza que deseja excluir “${disco.nome}”? Esta ação não pode ser desfeita.`;
  el.modal.returnValue = '';
  el.modal.showModal();
}

async function confirmarExclusao() {
  const id = estado.idParaExcluir;
  estado.idParaExcluir = null;
  if (!id) return;
  const nome = estado.nomeParaExcluir || 'Disco';
  el.detExcluir.disabled = true;
  try {
    await Repositorio.remover(id);
    await recarregarDiscos();
    avisar(`“${nome}” foi excluído.`);
    irPara('#/');
  } catch (erro) {
    if (erro.status === 404) discoNaoEncontrado();
    else tratarErroGeral(erro, 'Não foi possível excluir o disco.');
  } finally {
    el.detExcluir.disabled = false;
  }
}


/* 10. Sobre -------------------------------------------------------------- */
function renderizarSobre() {
  document.title = 'Sobre — FAIXA';
}


/* 10b. Perfil ------------------------------------------------------------- */
/** Mostra a foto do usuário ou as iniciais do nome dentro de um .avatar */
function preencherAvatar(elemento, nome, foto) {
  elemento.replaceChildren();
  if (foto) {
    const img = document.createElement('img');
    img.src = foto;
    img.alt = elemento.getAttribute('aria-hidden') === 'true' ? '' : `Foto de ${nome}`;
    elemento.append(img);
  } else {
    elemento.textContent = iniciais(nome);
  }
}

function renderizarPerfil() {
  const usuario = Autenticacao.usuarioAtual();
  document.title = `${usuario.nome} — FAIXA`;
  el.formPerfil.hidden = true;
  el.perfilVer.hidden = false;

  preencherAvatar(el.perfilAvatar, usuario.nome, usuario.foto);
  el.perfilNome.textContent = usuario.nome;
  el.perfilEmail.textContent = usuario.email;
  const desde = usuario.criado_em ? new Date(usuario.criado_em) : null;
  el.perfilDesde.textContent = desde && !Number.isNaN(desde.getTime())
    ? `No FAIXA desde ${desde.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' })}`
    : '';

  el.perfilBio.textContent = usuario.bio || 'Você ainda não escreveu uma bio. Clique em “Editar perfil” para contar um pouco sobre você.';
  el.perfilBio.classList.toggle('vazia', !usuario.bio);

  // Números do catálogo
  const discos = estado.discos;
  el.perfilTotal.textContent = discos.length;
  if (discos.length) {
    const media = discos.reduce((soma, d) => soma + Number(d.nota), 0) / discos.length;
    el.perfilMedia.innerHTML = '';
    el.perfilMedia.append(media.toFixed(1).replace('.', ','), ' ', criarElemento('span', 'estrela-media', '★'));
    el.perfilMedia.setAttribute('aria-label', `${media.toFixed(1).replace('.', ',')} de 5`);
  } else {
    el.perfilMedia.textContent = '—';
    el.perfilMedia.removeAttribute('aria-label');
  }
  el.perfilGenero.textContent = generoFavorito(discos) || '—';

  // Até 4 discos com as maiores notas (empate: os mais recentes)
  const destaques = [...discos]
    .sort((a, b) => b.nota - a.nota || (b.criado_em || '').localeCompare(a.criado_em || ''))
    .slice(0, 4);
  el.perfilDestaques.replaceChildren(...destaques.map(criarCard));
  el.perfilDestaques.hidden = destaques.length === 0;
  el.perfilDestaquesVazio.hidden = destaques.length > 0;
}

function generoFavorito(discos) {
  const contagem = {};
  discos.forEach((d) => { contagem[d.genero] = (contagem[d.genero] || 0) + 1; });
  return Object.keys(contagem).sort((a, b) => contagem[b] - contagem[a])[0] || '';
}

// O perfil guarda nome, bio e foto no servidor. A foto é recortada em
// quadrado e reduzida no navegador (como a capa) e só é enviada ao salvar.
const estadoPerfil = {
  enviando: false,
  processando: false, // lendo/recortando a imagem escolhida
  foto: null,         // endereço mostrado na prévia (do servidor ou da imagem nova)
  fotoArquivo: null,  // foto nova recortada, ainda não enviada (Blob JPEG)
  removerFoto: false, // true quando o usuário tirou a foto que já existia
};

function abrirEdicaoPerfil() {
  const usuario = Autenticacao.usuarioAtual();
  document.title = 'Editar perfil — FAIXA';
  el.perfilVer.hidden = true;
  el.formPerfil.hidden = false;

  el.perfilNomeCampo.value = usuario.nome;
  el.perfilEmailCampo.value = usuario.email;
  el.perfilBioCampo.value = usuario.bio || '';
  ['perfil-nome-campo', 'perfil-bio-campo', 'perfil-foto'].forEach((id) => { $(`erro-${id}`).textContent = ''; });
  el.perfilNomeCampo.removeAttribute('aria-invalid');
  el.perfilBioCampo.removeAttribute('aria-invalid');

  liberarPreviaDaFoto();
  Object.assign(estadoPerfil, { foto: usuario.foto || null, fotoArquivo: null, removerFoto: false, processando: false });
  atualizarContadorBio();
  renderizarFotoPerfil();
}

function renderizarFotoPerfil() {
  preencherAvatar(el.perfilFotoPrevia, el.perfilNomeCampo.value.trim() || '?', estadoPerfil.foto);
  el.perfilFotoRotulo.textContent = estadoPerfil.foto ? 'Trocar foto' : 'Escolher foto';
  el.perfilFotoRemover.hidden = !estadoPerfil.foto;
}

/** Libera da memória a prévia de uma foto escolhida e ainda não enviada. */
function liberarPreviaDaFoto() {
  if (estadoPerfil.fotoArquivo && estadoPerfil.foto) URL.revokeObjectURL(estadoPerfil.foto);
}

async function receberFotoDePerfil(arquivo) {
  const erro = $('erro-perfil-foto');
  erro.textContent = '';
  if (!arquivo) return;
  if (!TIPOS_CAPA.includes(arquivo.type)) {
    erro.textContent = 'Formato não suportado. Use uma imagem JPG, PNG ou WEBP.';
    return;
  }
  if (arquivo.size > MAX_CAPA_BYTES) {
    erro.textContent = `A imagem tem ${formatarBytes(arquivo.size)}. O limite é 5 MB.`;
    return;
  }

  estadoPerfil.processando = true;
  el.perfilSalvar.disabled = true;
  try {
    const fotoRecortada = await reduzirImagem(arquivo, LADO_MAX_FOTO);
    liberarPreviaDaFoto();
    estadoPerfil.fotoArquivo = fotoRecortada;               // vai no FormData ao salvar
    estadoPerfil.foto = URL.createObjectURL(fotoRecortada); // só para a prévia
    estadoPerfil.removerFoto = false;
    renderizarFotoPerfil();
  } catch (falha) {
    console.error(falha);
    erro.textContent = 'Não foi possível ler esta imagem. Tente outro arquivo.';
  } finally {
    estadoPerfil.processando = false;
    el.perfilSalvar.disabled = false;
    el.perfilFotoInput.value = ''; // permite escolher o mesmo arquivo de novo
  }
}

function removerFotoDePerfil() {
  liberarPreviaDaFoto();
  // Só avisa o servidor se a conta já tinha uma foto salva
  estadoPerfil.removerFoto = Boolean(Autenticacao.usuarioAtual()?.foto);
  estadoPerfil.fotoArquivo = null;
  estadoPerfil.foto = null;
  $('erro-perfil-foto').textContent = '';
  renderizarFotoPerfil();
  el.perfilFotoRotulo.focus();
}

function atualizarContadorBio() {
  const qtd = el.perfilBioCampo.value.length;
  el.perfilBioContador.textContent = `${qtd} / ${LIMITES_PERFIL.bio}`;
  el.perfilBioContador.classList.toggle('perto', qtd > LIMITES_PERFIL.bio * 0.9);
}

// Nomes dos campos na API → ids dos campos no formulário de perfil
const CAMPOS_PERFIL = { nome: 'perfil-nome-campo', bio: 'perfil-bio-campo' };

function mostrarErrosPerfil(erros) {
  Object.values(CAMPOS_PERFIL).forEach((id) => {
    $(`erro-${id}`).textContent = erros[id] || '';
    if (erros[id]) $(id).setAttribute('aria-invalid', 'true');
    else $(id).removeAttribute('aria-invalid');
  });
  const primeiro = Object.keys(erros)[0];
  if (primeiro) $(primeiro).focus();
  return Boolean(primeiro);
}

async function salvarPerfil(evento) {
  evento.preventDefault();
  if (estadoPerfil.enviando || estadoPerfil.processando) return;

  const nome = el.perfilNomeCampo.value.trim();
  const bio = el.perfilBioCampo.value.trim();
  const erros = {};
  if (!nome) erros['perfil-nome-campo'] = 'Informe o seu nome.';
  else if (nome.length > LIMITES_PERFIL.nome) erros['perfil-nome-campo'] = `Use no máximo ${LIMITES_PERFIL.nome} caracteres.`;
  if (bio.length > LIMITES_PERFIL.bio) erros['perfil-bio-campo'] = `Use no máximo ${LIMITES_PERFIL.bio} caracteres.`;
  if (mostrarErrosPerfil(erros)) return;

  estadoPerfil.enviando = true;
  el.perfilSalvar.disabled = true;
  try {
    await Autenticacao.atualizarPerfil({
      nome,
      bio,
      fotoArquivo: estadoPerfil.fotoArquivo,
      removerFoto: estadoPerfil.removerFoto,
    });
    liberarPreviaDaFoto();
    estadoPerfil.fotoArquivo = null;
    atualizarUsuarioNoTopo();
    avisar('Perfil atualizado.');
    irPara('#/perfil');
  } catch (falha) {
    if (falha.status === 400 && Object.keys(falha.campos).length) {
      const errosServidor = {};
      Object.entries(falha.campos).forEach(([campo, msg]) => {
        if (CAMPOS_PERFIL[campo]) errosServidor[CAMPOS_PERFIL[campo]] = msg;
      });
      if (falha.campos.foto) $('erro-perfil-foto').textContent = falha.campos.foto;
      mostrarErrosPerfil(errosServidor);
    } else {
      tratarErroGeral(falha, 'Não foi possível salvar o perfil. Tente novamente.');
    }
  } finally {
    estadoPerfil.enviando = false;
    el.perfilSalvar.disabled = false;
  }
}

/* --- Excluir conta (confirmação com a senha atual) --- */
function abrirExclusaoDeConta() {
  const total = estado.discos.length;
  if (total === 0) el.excluirContaTotal.textContent = 'sua coleção';
  else if (total === 1) el.excluirContaTotal.textContent = 'seu disco cadastrado';
  else el.excluirContaTotal.textContent = `todos os seus ${total} discos`;
  el.formExcluirConta.reset();
  limparErroExclusaoDeConta();
  definirExcluindoConta(false);
  if (typeof el.modalExcluirConta.showModal === 'function') el.modalExcluirConta.showModal();
  else el.modalExcluirConta.setAttribute('open', ''); // navegadores antigos
  el.excluirContaSenha.focus();
}

function fecharExclusaoDeConta() {
  if (el.modalExcluirConta.open) el.modalExcluirConta.close();
  el.formExcluirConta.reset(); // não deixa a senha guardada no campo
}

function limparErroExclusaoDeConta() {
  el.erroExcluirContaSenha.textContent = '';
  el.excluirContaSenha.removeAttribute('aria-invalid');
}

function mostrarErroExclusaoDeConta(mensagem) {
  el.erroExcluirContaSenha.textContent = mensagem;
  el.excluirContaSenha.setAttribute('aria-invalid', 'true');
  el.excluirContaSenha.focus();
}

function definirExcluindoConta(ativo) {
  el.confirmarExcluirConta.disabled = ativo;
  el.confirmarExcluirConta.textContent = ativo ? 'Excluindo…' : 'Excluir minha conta';
}

async function aoExcluirConta(evento) {
  evento.preventDefault();
  const senha = el.excluirContaSenha.value;
  if (!senha) return mostrarErroExclusaoDeConta('Digite sua senha atual para confirmar.');

  definirExcluindoConta(true);
  try {
    await Autenticacao.excluirConta(senha);
    fecharExclusaoDeConta();
    voltarAoLogin();
    avisar('Sua conta foi excluída. Sentiremos sua falta!', 'info', 6000);
  } catch (erro) {
    definirExcluindoConta(false);
    if (erro.status === 401) return fecharExclusaoDeConta(); // sessão expirou: já foi para o login
    // Senha errada (400), muitas tentativas (429) ou servidor fora do ar
    mostrarErroExclusaoDeConta(erro.campos?.senha || erro.message);
    el.excluirContaSenha.value = '';
  }
}


/* 10c. Amigos (extra, fora dos RFs oficiais) ------------------------------- */
const estadoAmigos = {
  termo: '',             // última busca de pessoas feita
  colecaoDe: null,       // id do amigo cuja coleção está aberta
  pedidoColecao: 0,      // descarta respostas antigas da busca na coleção
  temporizadorColecao: null,
};

/** Atualiza o número de convites recebidos ao lado de "Amigos" no menu. */
async function atualizarBadgeConvites(convites = null) {
  try {
    const dados = convites || await Amigos.convites();
    const total = dados.recebidas.length;
    el.menuConvites.textContent = total;
    el.menuConvites.hidden = total === 0;
    el.menuConvites.setAttribute('aria-label', pluralizar(total, 'convite novo', 'convites novos'));
  } catch {
    el.menuConvites.hidden = true; // o contador é só um aviso; sem ele a tela continua funcionando
  }
}

async function renderizarAmigos() {
  document.title = 'Amigos — FAIXA';
  el.buscaPessoas.value = estadoAmigos.termo;
  await carregarListasDeAmigos();
  if (estadoAmigos.termo) await buscarPessoas();
}

/** Busca convites e amigos no servidor e desenha as três listas. */
async function carregarListasDeAmigos() {
  try {
    const [convites, amigos] = await Promise.all([Amigos.convites(), Amigos.listar()]);
    desenharListaDePessoas(el.listaRecebidos, el.recebidosVazio, convites.recebidas.map((c) =>
      criarItemPessoa(c.pessoa, `Quer ser seu amigo · ${formatarData(c.criado_em)}`, [
        botaoAmizade('Aceitar', 'primario', () => Amigos.aceitar(c.id), `Agora você e ${c.pessoa.nome} são amigos.`),
        botaoAmizade('Recusar', 'secundario', () => Amigos.apagarConvite(c.id), 'Convite recusado.'),
      ])));
    desenharListaDePessoas(el.listaEnviados, el.enviadosVazio, convites.enviadas.map((c) =>
      criarItemPessoa(c.pessoa, `Aguardando resposta · enviado em ${formatarData(c.criado_em)}`, [
        botaoAmizade('Cancelar', 'secundario', () => Amigos.apagarConvite(c.id), 'Convite cancelado.'),
      ])));
    desenharListaDePessoas(el.listaAmigos, el.amigosVazio, amigos.map((amigo) =>
      criarItemPessoa(amigo, pluralizar(amigo.total_discos, 'disco', 'discos'), [
        linkColecao(amigo),
        botaoAmizade('Desfazer', 'texto', () => Amigos.desfazer(amigo.id), `Você e ${amigo.nome} não são mais amigos.`,
          `Desfazer a amizade com ${amigo.nome}? Vocês deixam de ver a coleção um do outro.`),
      ], true)));
    el.amigosTotal.textContent = amigos.length ? `(${amigos.length})` : '';
    atualizarBadgeConvites(convites);
  } catch (erro) {
    tratarErroGeral(erro, 'Não foi possível carregar seus amigos.');
  }
}

function desenharListaDePessoas(lista, vazio, itens) {
  lista.replaceChildren(...itens);
  vazio.hidden = itens.length > 0;
}

/**
 * Monta uma linha de pessoa: avatar com iniciais, nome, uma linha de
 * informação e os botões. Com "comLink", o nome leva à coleção do amigo.
 */
function criarItemPessoa(pessoa, meta, acoes, comLink = false) {
  const item = criarElemento('li', 'pessoa');
  const avatar = criarElemento('span', 'avatar');
  avatar.setAttribute('aria-hidden', 'true');
  preencherAvatar(avatar, pessoa.nome, pessoa.foto);

  const texto = criarElemento('div', 'pessoa__texto');
  const nome = criarElemento(comLink ? 'a' : 'span', 'pessoa__nome', pessoa.nome);
  if (comLink) nome.href = `#/amigo/${encodeURIComponent(pessoa.id)}`;
  texto.append(nome, criarElemento('span', 'pessoa__meta', meta));

  const caixaAcoes = criarElemento('div', 'pessoa__acoes');
  caixaAcoes.append(...acoes);
  item.append(avatar, texto, caixaAcoes);
  return item;
}

function linkColecao(pessoa) {
  const link = criarElemento('a', 'botao botao--secundario', 'Ver coleção');
  link.href = `#/amigo/${encodeURIComponent(pessoa.id)}`;
  link.setAttribute('aria-label', `Ver a coleção de ${pessoa.nome}`);
  return link;
}

/**
 * Botão que faz uma ação de amizade na API, mostra o aviso e redesenha as
 * listas. Com "pergunta", pede confirmação antes (ações que desfazem algo).
 */
function botaoAmizade(texto, estilo, acao, mensagem, pergunta = null) {
  const botao = criarElemento('button', `botao botao--${estilo}`, texto);
  botao.type = 'button';
  botao.addEventListener('click', async () => {
    if (pergunta && !window.confirm(pergunta)) return;
    botao.disabled = true;
    try {
      await acao();
      avisar(mensagem);
      await carregarListasDeAmigos();
      if (estadoAmigos.termo) await buscarPessoas();
    } catch (erro) {
      const mensagemCampo = erro.campos && Object.values(erro.campos)[0];
      if (mensagemCampo) avisar(mensagemCampo, 'erro');
      else tratarErroGeral(erro, 'Não foi possível concluir a ação.');
      botao.disabled = false;
    }
  });
  return botao;
}

/** Botões de cada resultado da busca, conforme a situação com a pessoa. */
function acoesDoResultado(pessoa) {
  switch (pessoa.situacao) {
    case 'amigos':
      return [linkColecao(pessoa)];
    case 'enviado':
      return [
        criarElemento('span', 'pessoa__etiqueta', 'Convite enviado'),
        botaoAmizade('Cancelar', 'texto', () => Amigos.apagarConvite(pessoa.amizade_id), 'Convite cancelado.'),
      ];
    case 'recebido':
      return [
        botaoAmizade('Aceitar', 'primario', () => Amigos.aceitar(pessoa.amizade_id), `Agora você e ${pessoa.nome} são amigos.`),
        botaoAmizade('Recusar', 'secundario', () => Amigos.apagarConvite(pessoa.amizade_id), 'Convite recusado.'),
      ];
    default:
      return [botaoAmizade('Adicionar', 'primario', () => Amigos.convidar(pessoa.id), `Convite enviado para ${pessoa.nome}.`)];
  }
}

async function aoBuscarPessoas(evento) {
  evento.preventDefault();
  const termo = el.buscaPessoas.value.trim();
  if (termo.length < 2) {
    el.pessoasStatus.textContent = 'Digite pelo menos 2 letras do nome ou o e-mail completo.';
    el.listaPessoas.replaceChildren();
    el.buscaPessoas.focus();
    return;
  }
  estadoAmigos.termo = termo;
  await buscarPessoas();
}

async function buscarPessoas() {
  el.botaoBuscaPessoas.disabled = true;
  el.pessoasStatus.textContent = 'Buscando…';
  try {
    const pessoas = await Amigos.buscarPessoas(estadoAmigos.termo);
    el.pessoasStatus.textContent = pessoas.length
      ? pluralizar(pessoas.length, 'pessoa encontrada', 'pessoas encontradas')
      : 'Ninguém encontrado. Confira o nome ou digite o e-mail completo.';
    el.listaPessoas.replaceChildren(...pessoas.map((p) =>
      criarItemPessoa(p, p.bio || pluralizar(p.total_discos, 'disco', 'discos'), acoesDoResultado(p), p.situacao === 'amigos')));
  } catch (erro) {
    el.pessoasStatus.textContent = erro.campos?.q || erro.message;
    el.listaPessoas.replaceChildren();
  } finally {
    el.botaoBuscaPessoas.disabled = false;
  }
}

/* --- Coleção de um amigo (somente leitura) --- */
async function abrirColecaoDoAmigo(id) {
  const hashDoPedido = location.hash;
  let amigo;
  try {
    amigo = await Amigos.perfil(id);
  } catch (erro) {
    if (location.hash === hashDoPedido) tratarErroGeral(erro, 'Não foi possível abrir a coleção.');
    return;
  }
  if (location.hash !== hashDoPedido) return; // o usuário já foi para outra tela
  if (!amigo) return amigoNaoEncontrado();

  mostrarView('amigo', 'amigos', 'amigo-nome');
  document.title = `Coleção de ${amigo.nome} — FAIXA`;
  preencherAvatar(el.amigoAvatar, amigo.nome, amigo.foto);
  el.amigoNome.textContent = amigo.nome;
  el.amigoBio.textContent = amigo.bio || '';
  if (estadoAmigos.colecaoDe !== amigo.id) el.amigoBusca.value = ''; // outra pessoa: limpa a busca
  estadoAmigos.colecaoDe = amigo.id;
  await carregarColecaoDoAmigo();
}

async function carregarColecaoDoAmigo() {
  const id = estadoAmigos.colecaoDe;
  const busca = el.amigoBusca.value.trim();
  const pedido = ++estadoAmigos.pedidoColecao;
  el.amigoContagem.textContent = 'Carregando…';
  try {
    const discos = await Amigos.discos(id, { busca });
    if (pedido !== estadoAmigos.pedidoColecao) return; // chegou uma resposta mais nova
    el.amigoDiscos.replaceChildren(...discos.map((disco, i) => {
      const card = criarCard(disco, `#/amigo/${encodeURIComponent(id)}/disco/${encodeURIComponent(disco.id)}`);
      card.style.animationDelay = `${Math.min(i, 12) * 30}ms`;
      return card;
    }));
    el.amigoDiscos.hidden = discos.length === 0;
    el.amigoVazio.hidden = discos.length > 0;
    el.amigoVazio.textContent = busca ? 'Nenhum disco encontrado nesta coleção.' : 'Este amigo ainda não cadastrou discos.';
    el.amigoContagem.textContent = busca
      ? pluralizar(discos.length, 'resultado', 'resultados')
      : pluralizar(discos.length, 'disco na coleção', 'discos na coleção');
  } catch (erro) {
    if (pedido !== estadoAmigos.pedidoColecao) return;
    if (erro.status === 404) return amigoNaoEncontrado();
    tratarErroGeral(erro, 'Não foi possível carregar a coleção.');
  }
}

async function abrirDiscoDoAmigo(amigoId, discoId) {
  const hashDoPedido = location.hash;
  let amigo;
  let disco;
  try {
    [amigo, disco] = await Promise.all([Amigos.perfil(amigoId), Amigos.disco(amigoId, discoId)]);
  } catch (erro) {
    if (location.hash === hashDoPedido) tratarErroGeral(erro, 'Não foi possível abrir o disco.');
    return;
  }
  if (location.hash !== hashDoPedido) return;
  if (!amigo) return amigoNaoEncontrado();
  if (!disco) {
    avisar('Esse disco não foi encontrado. Ele pode ter sido excluído.', 'erro');
    return irPara(`#/amigo/${encodeURIComponent(amigoId)}`);
  }
  mostrarView('detalhes', 'amigos');
  renderizarDetalhes(disco, amigo);
}

function amigoNaoEncontrado() {
  avisar('Essa pessoa não está na sua lista de amigos.', 'erro');
  irPara('#/amigos');
}


/* 11. Avisos (toasts) ------------------------------------------------------- */
const ICONES_AVISO = {
  sucesso: '<path d="M5 12.5 10 17l9-10"/>',
  erro: '<circle cx="12" cy="12" r="9"/><path d="M12 7.5v5.5M12 16.5v.01"/>',
  info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5.5M12 7.5v.01"/>',
};

function avisar(mensagem, tipo = 'sucesso', duracao = 4000) {
  const aviso = criarElemento('div', `aviso aviso--${tipo}`);
  aviso.setAttribute('role', tipo === 'erro' ? 'alert' : 'status');
  aviso.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true">${ICONES_AVISO[tipo]}</svg>`;
  aviso.append(criarElemento('span', '', mensagem));
  el.avisos.append(aviso);
  while (el.avisos.children.length > 3) el.avisos.firstElementChild.remove();

  setTimeout(() => {
    aviso.classList.add('saindo');
    aviso.addEventListener('transitionend', () => aviso.remove(), { once: true });
    setTimeout(() => aviso.remove(), 400); // garantia caso a transição não dispare
  }, duracao);
}


/* 12. Acesso: login, criar conta e sair ------------------------------------ */
const TEXTOS_ACESSO = {
  login: { titulo: 'Entrar', sub: 'Bem-vindo de volta! Entre para ver seus discos.' },
  cadastro: { titulo: 'Criar conta', sub: 'Comece o seu catálogo de discos em poucos segundos.' },
  esqueci: { titulo: 'Esqueci a senha', sub: 'Informe o e-mail da sua conta. Vamos enviar um código de 6 números.' },
  redefinir: { titulo: 'Nova senha', sub: 'Digite o código que chegou no seu e-mail e escolha uma nova senha.' },
};

// Cada modo da tela de acesso: qual formulário mostrar e qual campo focar
function formulariosDeAcesso() {
  return {
    login: { form: el.formLogin, foco: el.loginEmail },
    cadastro: { form: el.formCadastro, foco: el.cadNome },
    esqueci: { form: el.formEsqueci, foco: el.esqEmail },
    redefinir: { form: el.formRedefinir, foco: el.redefCodigo },
  };
}

function mostrarAcesso(modo) {
  document.body.classList.add('deslogado');
  el.telaAcesso.hidden = false;
  document.title = `${TEXTOS_ACESSO[modo].titulo} — FAIXA`;
  alternarModoAcesso(modo);
  CarrosselLogin.iniciar();
}

function alternarModoAcesso(modo) {
  const formularios = formulariosDeAcesso();
  Object.entries(formularios).forEach(([nome, { form }]) => { form.hidden = nome !== modo; });
  el.acessoTitulo.textContent = TEXTOS_ACESSO[modo].titulo;
  el.acessoSub.textContent = TEXTOS_ACESSO[modo].sub;
  document.title = `${TEXTOS_ACESSO[modo].titulo} — FAIXA`;
  limparErrosAcesso();

  // Ao ir para "Esqueci a senha", aproveita o e-mail já digitado no login
  if (modo === 'esqueci' && !el.esqEmail.value) el.esqEmail.value = el.loginEmail.value.trim();
  formularios[modo].foco.focus();
}

function limparErrosAcesso() {
  el.telaAcesso.querySelectorAll('.erro').forEach((erro) => { erro.textContent = ''; });
  el.telaAcesso.querySelectorAll('[aria-invalid]').forEach((campo) => campo.removeAttribute('aria-invalid'));
}

function mostrarErrosAcesso(erros) {
  limparErrosAcesso();
  const campos = Object.keys(erros);
  campos.forEach((id) => {
    $(`erro-${id}`).textContent = erros[id];
    $(id).setAttribute('aria-invalid', 'true');
  });
  if (campos.length) $(campos[0]).focus();
  return campos.length > 0;
}

/** Desativa o botão de envio de um formulário enquanto a API responde. */
function travarFormulario(form, travado) {
  const botao = form.querySelector('[type="submit"]');
  botao.disabled = travado;
  botao.setAttribute('aria-busy', String(travado));
}

async function aoEntrar(evento) {
  evento.preventDefault();
  const email = el.loginEmail.value;
  const senha = el.loginSenha.value;

  const erros = {};
  if (!email.trim()) erros['login-email'] = 'Informe o seu e-mail.';
  else if (!emailEhValido(normalizarEmail(email))) erros['login-email'] = 'Informe um e-mail válido.';
  if (!senha) erros['login-senha'] = 'Informe a sua senha.';
  if (mostrarErrosAcesso(erros)) return;

  travarFormulario(el.formLogin, true);
  try {
    const usuario = await Autenticacao.entrar(email, senha, el.loginLembrar.checked);
    await concluirAcesso(`Olá, ${primeiroNome(usuario.nome)}!`);
  } catch (erro) {
    // 400 = e-mail ou senha errados; outros casos (servidor fora, muitas
    // tentativas) mostram a mensagem específica do erro.
    $('erro-login').textContent = erro.status === 400 ? 'E-mail ou senha incorretos.' : erro.message;
    el.loginSenha.value = '';
    el.loginSenha.focus();
  } finally {
    travarFormulario(el.formLogin, false);
  }
}

// Nomes dos campos na API → ids dos campos no formulário de cadastro
const CAMPOS_CADASTRO = { nome: 'cad-nome', email: 'cad-email', senha: 'cad-senha' };

async function aoCadastrar(evento) {
  evento.preventDefault();
  const dados = {
    nome: el.cadNome.value.trim(),
    email: el.cadEmail.value.trim(),
    senha: el.cadSenha.value,
  };

  const erros = {};
  if (!dados.nome) erros['cad-nome'] = 'Informe o seu nome.';
  else if (dados.nome.length > LIMITES_PERFIL.nome) erros['cad-nome'] = `Use no máximo ${LIMITES_PERFIL.nome} caracteres.`;
  if (!dados.email) erros['cad-email'] = 'Informe o seu e-mail.';
  else if (!emailEhValido(normalizarEmail(dados.email))) erros['cad-email'] = 'Informe um e-mail válido.';
  if (dados.senha.length < SENHA_MIN) erros['cad-senha'] = `A senha precisa ter pelo menos ${SENHA_MIN} caracteres.`;
  if (!el.cadConfirmar.value) erros['cad-confirmar'] = 'Repita a senha.';
  else if (el.cadConfirmar.value !== dados.senha) erros['cad-confirmar'] = 'As senhas não conferem.';
  if (mostrarErrosAcesso(erros)) return;

  travarFormulario(el.formCadastro, true);
  try {
    const usuario = await Autenticacao.cadastrar(dados);
    await concluirAcesso(`Conta criada. Bem-vindo, ${primeiroNome(usuario.nome)}!`);
  } catch (erro) {
    // Erros por campo vindos do servidor (ex.: e-mail já usado, senha comum demais)
    const errosServidor = {};
    Object.entries(erro.campos || {}).forEach(([campo, mensagem]) => {
      if (CAMPOS_CADASTRO[campo]) errosServidor[CAMPOS_CADASTRO[campo]] = mensagem;
    });
    if (!mostrarErrosAcesso(errosServidor)) {
      $('erro-cadastro').textContent = erro.status === 400
        ? 'Não foi possível criar a conta. Revise os dados.'
        : erro.message;
    }
  } finally {
    travarFormulario(el.formCadastro, false);
  }
}

/* --- Esqueci a senha (extra, fora dos RFs oficiais) --- */
let emailRecuperacao = ''; // e-mail usado no passo 1, reaproveitado no passo 2

async function pedirCodigo(email, form) {
  travarFormulario(form, true);
  try {
    const resposta = await Autenticacao.pedirCodigo(email);
    emailRecuperacao = normalizarEmail(email);
    el.formRedefinir.reset();
    alternarModoAcesso('redefinir');
    el.redefAviso.textContent = `${resposta.detail} (${emailRecuperacao})`;
    return true;
  } catch (erro) {
    return erro;
  } finally {
    travarFormulario(form, false);
  }
}

async function aoPedirCodigo(evento) {
  evento.preventDefault();
  const email = el.esqEmail.value;
  if (!email.trim()) return mostrarErrosAcesso({ 'esq-email': 'Informe o seu e-mail.' });
  if (!emailEhValido(normalizarEmail(email))) return mostrarErrosAcesso({ 'esq-email': 'Informe um e-mail válido.' });

  const resultado = await pedirCodigo(email, el.formEsqueci);
  if (resultado !== true) {
    if (resultado.campos?.email) mostrarErrosAcesso({ 'esq-email': resultado.campos.email });
    else $('erro-esqueci').textContent = resultado.message;
  }
}

async function aoReenviarCodigo() {
  const resultado = await pedirCodigo(emailRecuperacao, el.formRedefinir);
  if (resultado === true) avisar('Enviamos um novo código. O anterior deixou de valer.', 'info');
  else $('erro-redefinir').textContent = resultado.message;
}

// Nomes dos campos na API → ids dos campos no formulário de nova senha
const CAMPOS_REDEFINIR = { codigo: 'redef-codigo', nova_senha: 'redef-senha' };

async function aoRedefinirSenha(evento) {
  evento.preventDefault();
  const codigo = el.redefCodigo.value.trim();
  const senha = el.redefSenha.value;

  const erros = {};
  if (!/^\d{6}$/.test(codigo)) erros['redef-codigo'] = 'Digite os 6 números do código.';
  if (senha.length < SENHA_MIN) erros['redef-senha'] = `A senha precisa ter pelo menos ${SENHA_MIN} caracteres.`;
  if (!el.redefConfirmar.value) erros['redef-confirmar'] = 'Repita a nova senha.';
  else if (el.redefConfirmar.value !== senha) erros['redef-confirmar'] = 'As senhas não conferem.';
  if (mostrarErrosAcesso(erros)) return;

  travarFormulario(el.formRedefinir, true);
  try {
    const usuario = await Autenticacao.redefinirSenha({ email: emailRecuperacao, codigo, novaSenha: senha });
    el.formEsqueci.reset();
    el.formRedefinir.reset();
    el.redefAviso.textContent = '';
    await concluirAcesso(`Senha alterada. Bem-vindo de volta, ${primeiroNome(usuario.nome)}!`);
  } catch (erro) {
    const errosServidor = {};
    Object.entries(erro.campos || {}).forEach(([campo, mensagem]) => {
      if (CAMPOS_REDEFINIR[campo]) errosServidor[CAMPOS_REDEFINIR[campo]] = mensagem;
    });
    if (!mostrarErrosAcesso(errosServidor)) $('erro-redefinir').textContent = erro.message;
  } finally {
    travarFormulario(el.formRedefinir, false);
  }
}

async function concluirAcesso(mensagem) {
  el.formLogin.reset();
  el.formCadastro.reset();
  el.loginLembrar.checked = true;
  el.telaAcesso.querySelectorAll('.senha input').forEach((campo) => { campo.type = 'password'; });
  el.telaAcesso.querySelectorAll('.senha__ver').forEach((botao) => { botao.textContent = 'Mostrar'; botao.setAttribute('aria-pressed', 'false'); });

  el.telaAcesso.hidden = true;
  document.body.classList.remove('deslogado');
  atualizarUsuarioNoTopo();
  estado.filtros = { busca: '', genero: '', notaMin: 0, ordem: 'recentes' };
  el.busca.value = '';
  try {
    await recarregarDiscos();
  } catch (erro) {
    tratarErroGeral(erro, 'Não foi possível carregar seus discos.');
  }
  document.title = 'FAIXA — Catálogo de discos';
  atualizarBadgeConvites();
  tratarRota();
  avisar(mensagem);
}

/** Volta para a tela de login, limpando os dados da conta anterior da tela. */
function voltarAoLogin() {
  estado.discos = [];
  estadoAmigos.termo = '';
  estadoAmigos.colecaoDe = null;
  el.buscaPessoas.value = '';
  el.listaPessoas.replaceChildren();
  el.pessoasStatus.textContent = '';
  el.menuConvites.hidden = true;
  if (el.modal.open) el.modal.close('cancelar');
  if (el.modalExcluirConta.open) fecharExclusaoDeConta();
  fecharMenu();
  history.replaceState(null, '', location.pathname + location.search + '#/');
  mostrarAcesso('login');
}

function sair() {
  Autenticacao.sair();
  voltarAoLogin();
  avisar('Você saiu da sua conta.', 'info');
}

/** Chamado pela função requisitar() quando o servidor recusa o token (401). */
function sessaoExpirou() {
  Autenticacao._limpar();
  voltarAoLogin();
}

/**
 * Mostra um aviso para erros que não são de um campo específico.
 * Sessão expirada já leva ao login; servidor fora do ar, muitas
 * tentativas etc. usam a mensagem do próprio ErroApi.
 */
function tratarErroGeral(erro, mensagemPadrao) {
  if (erro.status === 401) {
    avisar(MENSAGENS_STATUS[401], 'info', 6000);
  } else if (erro instanceof ErroApi && erro.status !== 400) {
    avisar(erro.message, 'erro', 7000);
  } else {
    console.error(erro);
    avisar(mensagemPadrao, 'erro');
  }
}

function atualizarUsuarioNoTopo() {
  const usuario = Autenticacao.usuarioAtual();
  if (!usuario) return;
  preencherAvatar(el.usuarioAvatar, usuario.nome, usuario.foto);
  el.usuarioNome.textContent = primeiroNome(usuario.nome);
  el.usuarioNome.title = `${usuario.nome} (${usuario.email})`;
  el.menuSair.textContent = `Sair (${primeiroNome(usuario.nome)})`;
}

function primeiroNome(nome) {
  return (nome || '').trim().split(/\s+/)[0] || '';
}

function alternarVisibilidadeSenha(botao) {
  const campo = $(botao.getAttribute('aria-controls'));
  const mostrar = campo.type === 'password';
  campo.type = mostrar ? 'text' : 'password';
  botao.textContent = mostrar ? 'Ocultar' : 'Mostrar';
  botao.setAttribute('aria-pressed', String(mostrar));
}


/* 12b. Carrossel de capas na tela de acesso (extra) ------------------------
   Mostra as capas das músicas mais ouvidas no Deezer por cima da capa
   laranja. Enquanto nenhuma carrega (ou se o Deezer estiver fora do ar), a
   capa laranja continua aparecendo. Cada capa só entra no carrossel depois
   de baixada por completo, para nunca aparecer uma imagem pela metade. */
const TEMPO_POR_CAPA = 5000;  // ms que cada capa fica na tela
const ESPERA_MAX_CAPA = 8000; // ms para desistir de uma capa que não carrega

const CarrosselLogin = {
  slides: [],          // <img> já carregados, na ordem do ranking
  atual: -1,           // índice da capa visível (-1 = só a capa laranja)
  temporizador: null,
  iniciado: false,

  /** Começa uma única vez; nas próximas idas ao login, só continua girando. */
  iniciar() {
    if (this.iniciado) return;
    // No celular a arte fica escondida: não gasta internet baixando capas.
    if (getComputedStyle(el.acessoArte).display === 'none') return;
    this.iniciado = true;
    this.carregar();
  },

  async carregar() {
    let capas;
    try {
      capas = (await requisitar('/deezer/destaques/')).capas;
    } catch {
      return; // sem capas do Deezer: a capa laranja continua
    }
    // Baixa todas ao mesmo tempo; cada uma entra no carrossel quando fica pronta
    capas.forEach((capa) => this.prepararCapa(capa));
  },

  async prepararCapa(capa) {
    const img = new Image();
    img.alt = '';
    img.decoding = 'async';
    img.src = capa.capa_url;
    try {
      // decode() só termina quando a imagem está pronta para aparecer inteira
      await Promise.race([
        img.decode(),
        new Promise((_, rejeitar) => setTimeout(rejeitar, ESPERA_MAX_CAPA)),
      ]);
    } catch {
      return; // capa que falhou ou demorou demais fica de fora
    }
    img.dataset.legenda = [capa.musica, capa.artista].filter(Boolean).join(' — ');
    el.acessoSlides.append(img);
    this.slides.push(img);

    if (this.slides.length === 1) this.mostrar(0); // primeira capa: sai a laranja
    if (this.slides.length === 2) this.comecarRotacao();
  },

  mostrar(indice) {
    this.slides[this.atual]?.classList.remove('ativa');
    this.atual = indice;
    const img = this.slides[indice];
    // Força o navegador a "ver" o estado inicial antes de animar
    void img.offsetWidth;
    img.classList.add('ativa');
    el.acessoLegendaMusica.textContent = img.dataset.legenda;
    el.acessoLegenda.classList.add('visivel');
  },

  comecarRotacao() {
    clearInterval(this.temporizador);
    this.temporizador = setInterval(() => {
      // Não troca com a tela de acesso escondida ou a aba em segundo plano
      if (el.telaAcesso.hidden || document.hidden) return;
      this.mostrar((this.atual + 1) % this.slides.length);
    }, TEMPO_POR_CAPA);
  },
};


/* 13. Inicialização ---------------------------------------------------------- */
function registrarEventos() {
  // Navegação
  window.addEventListener('hashchange', () => {
    document.title = 'FAIXA — Catálogo de discos';
    tratarRota();
  });
  el.botaoMenu.addEventListener('click', alternarMenu);
  el.botaoBuscar.addEventListener('click', () => el.busca.focus());
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape' && el.menu.classList.contains('aberto')) fecharMenu();
  });

  // Busca e filtros
  el.busca.addEventListener('input', aoBuscar);
  el.filtroGenero.addEventListener('change', () => { estado.filtros.genero = el.filtroGenero.value; renderizarCatalogo(); });
  el.filtroNota.addEventListener('change', () => { estado.filtros.notaMin = Number(el.filtroNota.value); renderizarCatalogo(); });
  el.filtroOrdem.addEventListener('change', () => { estado.filtros.ordem = el.filtroOrdem.value; renderizarCatalogo(); });
  el.limparFiltros.addEventListener('click', limparFiltros);
  el.limparFiltrosVazio.addEventListener('click', limparFiltros);

  // Formulário
  el.form.addEventListener('submit', salvarFormulario);
  CAMPOS_TEXTO.forEach((campo) => el[campo].addEventListener('input', () => limparErroDoCampo(campo)));
  el.genero.addEventListener('change', () => limparErroDoCampo('genero'));
  el.review.addEventListener('input', atualizarContadorReview);

  el.avaliacao.addEventListener('change', (e) => {
    definirNota(Number(e.target.value));
    limparErroDoCampo('nota');
  });
  el.avaliacao.addEventListener('mouseover', (e) => {
    const label = e.target.closest('label');
    if (label) destacarEstrelas(Number(label.dataset.valor));
  });
  el.avaliacao.addEventListener('mouseleave', () => destacarEstrelas(estado.form.nota));

  el.capaInput.addEventListener('change', () => receberArquivoDeCapa(el.capaInput.files[0]));
  el.capaRemover.addEventListener('click', removerCapa);
  // O rótulo "Selecionar imagem" também abre o seletor pelo teclado
  el.capaRotulo.tabIndex = 0;
  el.capaInput.tabIndex = -1;
  el.capaRotulo.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.capaInput.click(); }
  });
  configurarArrastarCapa();
  el.formDeezer.addEventListener('submit', buscarNoDeezer);

  // Exclusão
  el.detExcluir.addEventListener('click', () => pedirExclusao(el.detExcluir.dataset.id));
  el.modal.addEventListener('close', () => {
    if (el.modal.returnValue === 'confirmar') confirmarExclusao();
    else estado.idParaExcluir = null;
  });
  el.modal.addEventListener('click', (e) => { if (e.target === el.modal) el.modal.close('cancelar'); });

  // Acesso
  el.formLogin.addEventListener('submit', aoEntrar);
  el.formCadastro.addEventListener('submit', aoCadastrar);
  el.formEsqueci.addEventListener('submit', aoPedirCodigo);
  el.formRedefinir.addEventListener('submit', aoRedefinirSenha);
  el.redefReenviar.addEventListener('click', aoReenviarCodigo);
  // O campo do código aceita só números
  el.redefCodigo.addEventListener('input', () => {
    el.redefCodigo.value = el.redefCodigo.value.replace(/\D/g, '').slice(0, 6);
  });
  el.telaAcesso.querySelectorAll('[data-modo]').forEach((botao) => {
    botao.addEventListener('click', () => alternarModoAcesso(botao.dataset.modo));
  });
  el.telaAcesso.querySelectorAll('.senha__ver').forEach((botao) => {
    botao.addEventListener('click', () => alternarVisibilidadeSenha(botao));
  });
  el.telaAcesso.addEventListener('input', (e) => {
    const erro = e.target.id && $(`erro-${e.target.id}`);
    if (erro) erro.textContent = '';
    e.target.removeAttribute('aria-invalid');
    ['erro-login', 'erro-cadastro', 'erro-esqueci', 'erro-redefinir'].forEach((id) => { $(id).textContent = ''; });
  });
  el.botaoSair.addEventListener('click', sair);

  // Perfil
  el.formPerfil.addEventListener('submit', salvarPerfil);

  // Excluir conta
  el.botaoExcluirConta.addEventListener('click', abrirExclusaoDeConta);
  el.formExcluirConta.addEventListener('submit', aoExcluirConta);
  el.excluirContaSenha.addEventListener('input', limparErroExclusaoDeConta);
  el.modalExcluirConta.querySelectorAll('[data-fechar]').forEach((botao) => {
    botao.addEventListener('click', fecharExclusaoDeConta);
  });
  el.modalExcluirConta.addEventListener('click', (e) => {
    if (e.target === el.modalExcluirConta) fecharExclusaoDeConta(); // clique fora da caixa
  });
  el.modalExcluirConta.addEventListener('close', () => el.formExcluirConta.reset());
  el.perfilBioCampo.addEventListener('input', atualizarContadorBio);
  el.perfilNomeCampo.addEventListener('input', () => {
    $('erro-perfil-nome-campo').textContent = '';
    el.perfilNomeCampo.removeAttribute('aria-invalid');
    if (!estadoPerfil.foto) renderizarFotoPerfil(); // sem foto, as iniciais acompanham o nome digitado
  });
  el.perfilFotoInput.addEventListener('change', () => receberFotoDePerfil(el.perfilFotoInput.files[0]));
  el.perfilFotoRotulo.addEventListener('keydown', (e) => {
    // O rótulo "Escolher foto" também abre o seletor pelo teclado
    if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); el.perfilFotoInput.click(); }
  });
  el.perfilFotoRemover.addEventListener('click', removerFotoDePerfil);
  el.menuSair.addEventListener('click', sair);

  // Amigos (extra)
  el.formBuscaPessoas.addEventListener('submit', aoBuscarPessoas);
  el.amigoBusca.addEventListener('input', () => {
    // Espera parar de digitar antes de buscar na coleção do amigo (RNF03)
    clearTimeout(estadoAmigos.temporizadorColecao);
    estadoAmigos.temporizadorColecao = setTimeout(carregarColecaoDoAmigo, ESPERA_BUSCA);
  });

  // Se a pessoa sair da conta em outra aba, esta aba também volta ao login
  window.addEventListener('storage', (e) => {
    if (e.key === CHAVE_TOKEN && !e.newValue && Autenticacao.usuarioAtual()) sessaoExpirou();
  });
}

async function iniciar() {
  montarControlesDoFormulario();
  registrarEventos();

  try {
    if (await Autenticacao.restaurarSessao()) {
      atualizarUsuarioNoTopo();
      await recarregarDiscos();
      atualizarBadgeConvites();
    }
  } catch (erro) {
    // Servidor fora do ar: mostra o aviso e deixa a tela de login disponível
    tratarErroGeral(erro, 'Não foi possível carregar seus dados.');
  }
  tratarRota();
}

iniciar();
