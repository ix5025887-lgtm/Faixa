# FAIXA — catálogo pessoal de discos

O **FAIXA** é uma aplicação web para quem gosta de música registrar os discos
que escuta. Cada usuário monta a própria coleção com nome, artista, ano,
gênero, capa, uma review e uma nota de 1 a 5 estrelas, e depois pode buscar e
filtrar os discos do catálogo.

**Problema que resolve:** a dificuldade de organizar e lembrar os discos que
uma pessoa ouve e o que ela achou de cada um.

## Integrantes

- Ícaro Rodrigues
- João Abreu
- Eduardo Barreto

---

## Sumário

1. [Funcionalidades](#funcionalidades)
2. [Tecnologias](#tecnologias)
3. [Estrutura do projeto](#estrutura-do-projeto)
4. [Como instalar](#como-instalar)
5. [Como executar](#como-executar)
6. [Como usar](#como-usar)
7. [API REST](#api-rest)
8. [Regras de validação](#regras-de-validação)
9. [Segurança](#segurança)
10. [Testes automatizados](#testes-automatizados)
11. [Requisitos atendidos](#requisitos-atendidos)
12. [Problemas comuns](#problemas-comuns)

---

## Funcionalidades

**Previstas nos requisitos**

- Cadastro de discos com nome, artista, ano de lançamento, gênero, review e nota de 1 a 5 estrelas
- Upload da capa (JPG, PNG ou WEBP de até 5 MB), recortada em quadrado no navegador
- Catálogo com os discos cadastrados e tela de detalhes de cada disco
- Edição e exclusão de discos (a exclusão sempre pede confirmação)
- Busca pelo nome do disco ou do artista, sem diferenciar acentos e maiúsculas
- Filtros por gênero e por nota mínima, e ordenação por data, nota, nome ou ano
- Validação dos campos no navegador e no servidor

**Extras (além dos requisitos oficiais)**

- Contas de usuário: cadastro, login, perfil com nome, bio e foto, e saída
- **Esqueci a senha:** envio de um código de 6 números por e-mail para criar uma nova senha
- **Preencher pelo Deezer:** na tela de adicionar disco, busca o álbum no Deezer e preenche nome, artista, ano e capa automaticamente
- **Amigos:** busca de pessoas pelo nome ou e-mail, convites de amizade (aceitar, recusar, cancelar, desfazer) e visualização da coleção de discos dos amigos
- **Capas em alta no login:** a tela de entrada mostra, num carrossel com transição gradual, as capas das músicas mais ouvidas no Deezer. Enquanto elas não carregam (ou se o Deezer estiver fora do ar), aparece a capa laranja padrão

---

## Tecnologias

| Camada | Tecnologia |
|---|---|
| Front-end | HTML, CSS e JavaScript puro (sem framework) |
| Back-end | Python 3, Django 5.2 LTS e Django REST Framework |
| Banco de dados | MySQL 8.0 (charset `utf8mb4`) |
| Imagens | Pillow (validação do formato real das capas) |
| Serviço externo | API pública do Deezer (opcional) |

O Django 5.2 foi escolhido por ser uma versão de suporte longo (até abril de
2028) e compatível com o MySQL 8.0. O Django 6 exige MySQL 8.4 ou mais novo.

---

## Estrutura do projeto

```
Faixa correto/
├── index.html              # estrutura de todas as telas
├── style.css               # estilos e layout responsivo
├── script.js               # comportamento da interface e chamadas à API
├── README.md
└── backend/
    ├── manage.py
    ├── requirements.txt    # dependências do Python
    ├── criar_banco.sql     # cria o banco faixa_db e todas as tabelas (modelo físico)
    ├── .env.example        # modelo das configurações (copie para .env)
    ├── media/capas/        # capas enviadas pelos usuários
    ├── media/fotos/        # fotos de perfil (criada no primeiro envio)
    ├── config/
    │   ├── settings.py     # banco, CORS, mídia, e-mail e API
    │   └── urls.py
    └── catalogo/           # app principal
        ├── models.py       # Usuario, Disco, CodigoRecuperacao e Amizade
        ├── serializers.py  # validações dos dados recebidos pela API
        ├── views.py        # rotas da API
        ├── views_amigos.py # rotas de amizades
        ├── urls.py
        ├── deezer.py       # integração com o Deezer
        ├── recuperacao.py  # lógica do "esqueci a senha"
        ├── admin.py        # painel /admin/
        ├── tests.py        # testes automatizados
        └── migrations/     # criação das tabelas
```

**Como as partes conversam:** o front-end chama a API do Django com `fetch`.
O Django valida os dados, grava no MySQL e salva as capas em
`backend/media/capas/`. No `script.js`, todo acesso aos dados passa por dois
objetos, `Repositorio` (discos) e `Autenticacao` (usuários), e o resto da
interface não precisa saber nada de HTTP.

---

## Como instalar

Faça isto **uma vez** em cada computador.

### Pré-requisitos

- [Python 3.12 ou mais novo](https://www.python.org/downloads/)
- [MySQL Server 8.0](https://dev.mysql.com/downloads/mysql/) com o serviço rodando
- Git

### Passo a passo

Todos os comandos abaixo são para o PowerShell, a partir da pasta do projeto.

**1. Crie o ambiente virtual e instale as dependências**
```powershell
python -m venv backend\.venv
```
```powershell
backend\.venv\Scripts\pip install -r backend\requirements.txt
```

**2. Crie o arquivo de configurações**
```powershell
Copy-Item backend\.env.example backend\.env
```
Abra o `backend\.env` e preencha:

| Variável | O que colocar |
|---|---|
| `DJANGO_SECRET_KEY` | uma chave aleatória (veja o comando abaixo) |
| `DB_USER` / `DB_PASSWORD` | usuário e senha do seu MySQL |
| `EMAIL_*` | opcional; veja [E-mail](#e-mail-esqueci-a-senha) |

Para gerar a `DJANGO_SECRET_KEY`:
```powershell
backend\.venv\Scripts\python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"
```

> O `.env` guarda senhas e **nunca** deve ir para o Git. Ele já está no `.gitignore`.

**3. Crie o banco e as tabelas** (vai pedir a senha do MySQL)
```powershell
& "C:\Program Files\MySQL\MySQL Server 8.0\bin\mysql.exe" -u root -p --default-character-set=utf8mb4 -e "source backend/criar_banco.sql"
```
O script cria o banco `faixa_db` com todas as tabelas, chaves e restrições.
Ele pode ser rodado mais de uma vez sem apagar dados. Também dá para abri-lo
no MySQL Workbench e executar por lá.

> Use o comando acima, com `source`. Passar o arquivo com `Get-Content ... |`
> no PowerShell pode estragar os acentos da lista de gêneros.

**4. Finalize com o Django**
```powershell
backend\.venv\Scripts\python backend\manage.py migrate
```
Como as tabelas já existem, o Django não recria nada: ele só completa as
permissões internas usadas pelo painel `/admin/`. (Se preferir não usar o
script, este comando sozinho também cria todas as tabelas, desde que o banco
`faixa_db` já exista.)

**5. (Opcional) Crie um administrador** para usar o painel `/admin/`
```powershell
backend\.venv\Scripts\python backend\manage.py createsuperuser
```

### E-mail (esqueci a senha)

- **Sem configurar nada:** o e-mail com o código é **impresso no terminal do Django**. Procure por "Seu código é". Isso basta para desenvolver e apresentar.
- **Para enviar de verdade pelo Gmail:** preencha no `.env`:
  ```
  EMAIL_HOST=smtp.gmail.com
  EMAIL_PORT=587
  EMAIL_HOST_USER=sua.conta@gmail.com
  EMAIL_HOST_PASSWORD=sua-senha-de-app
  EMAIL_REMETENTE=FAIXA <sua.conta@gmail.com>
  ```
  A senha precisa ser uma **senha de app** (Conta Google → Segurança → Senhas de app, com a verificação em duas etapas ativada). A senha normal da conta não funciona.

---

## Como executar

São **dois servidores ao mesmo tempo**, cada um em um terminal.

**Terminal 1 — back-end (porta 8000)**
```powershell
backend\.venv\Scripts\python backend\manage.py runserver 127.0.0.1:8000
```

**Terminal 2 — front-end (porta 8080)**
```powershell
backend\.venv\Scripts\python -m http.server 8080 --bind 127.0.0.1
```

Depois abra **http://127.0.0.1:8080/** no navegador.

> Abra sempre pelo endereço acima. Abrir o `index.html` com dois cliques não
> funciona, porque o back-end só aceita chamadas das portas 8080 e 5500
> (Live Server do VS Code).

Para parar, aperte `Ctrl+C` em cada terminal. Se mudar o `.env`, reinicie o back-end.

| Endereço | O que é |
|---|---|
| http://127.0.0.1:8080/ | aplicação |
| http://127.0.0.1:8000/api/ | API REST |
| http://127.0.0.1:8000/admin/ | painel administrativo |

---

## Como usar

1. **Crie uma conta** com nome, e-mail e senha (mínimo de 6 caracteres).
2. Clique em **Adicionar disco**. Preencha os campos à mão ou use **Preencher pelo Deezer**: busque o álbum, escolha um resultado e confira os dados.
3. Escolha o **gênero** e dê uma **nota** de 1 a 5 estrelas. Adicione a capa e a review, se quiser, e salve.
4. No **catálogo**, use a busca no topo e os filtros de gênero, nota e ordem.
5. Clique em um disco para ver os **detalhes**, **editar** ou **excluir**.
6. Em **Perfil**, veja os números da sua coleção e edite seu nome, bio e foto (JPG, PNG ou WEBP de até 5 MB; ela é recortada em quadrado automaticamente).
7. Esqueceu a senha? Na tela de login, clique em **Esqueci minha senha** e siga o código enviado ao e-mail.
8. Em **Amigos**, busque pessoas pelo nome (ou pelo e-mail completo) e envie convites. Os convites recebidos aparecem na mesma tela, com um número ao lado de "Amigos" no menu. Depois de aceitos, clique em **Ver coleção** para ver os discos do amigo.

> O ano trazido pelo Deezer às vezes é o de um relançamento digital (por
> exemplo, 2003 em vez de 1972). Confira antes de salvar.

---

## API REST

Todas as rotas começam com `http://127.0.0.1:8000/api/`. As rotas marcadas
com  exigem o cabeçalho:

```
Authorization: Token <token recebido no login ou no cadastro>
```

### Autenticação e perfil

| Método | Rota | Descrição |
|---|---|---|
| POST | `auth/cadastro/` | cria a conta (`nome`, `email`, `senha`) e devolve o token |
| POST | `auth/login/` | entra com `email` e `senha` e devolve o token |
| POST | `auth/logout/`  | invalida o token atual |
| GET | `auth/perfil/`  | dados do usuário logado |
| PATCH | `auth/perfil/`  | altera `nome` e/ou `bio`; a foto vai em `foto` (multipart), e `remover_foto=true` tira a foto |
| DELETE | `auth/perfil/excluir/`  | exclui a conta com todos os discos e capas; exige `senha` (a atual) no corpo e devolve 204 |
| POST | `auth/senha/esqueci/` | envia o código de 6 números para o `email` |
| POST | `auth/senha/redefinir/` | troca a senha com `email`, `codigo` e `nova_senha`, e devolve o token |

### Discos 

Cada usuário só vê e altera os próprios discos.

| Método | Rota | Descrição |
|---|---|---|
| GET | `discos/` | lista os discos (paginada, 24 por página) |
| POST | `discos/` | cadastra um disco |
| GET | `discos/<id>/` | detalhes de um disco |
| PUT / PATCH | `discos/<id>/` | altera o disco (todos os campos / só os enviados) |
| DELETE | `discos/<id>/` | exclui o disco e o arquivo da capa |

**Parâmetros da listagem** (opcionais e combináveis):

| Parâmetro | Exemplo | Efeito |
|---|---|---|
| `busca` | `?busca=milton` | procura no nome e no artista |
| `genero` | `?genero=MPB` | um gênero da lista oficial |
| `nota` | `?nota=5` | nota exata |
| `nota_min` | `?nota_min=4` | nota mínima |
| `ordem` | `?ordem=nome` | `recentes` (padrão), `nota`, `nome` ou `ano` |
| `page` | `?page=2` | página da listagem |

**Envio da capa:** para cadastrar ou editar com capa, envie os dados como
`multipart/form-data` com o arquivo no campo `capa`. Para tirar a capa de um
disco, envie `remover_capa=true`. Para usar uma capa do Deezer, envie o
endereço dela em `capa_url`; o servidor baixa e salva a imagem.

### Deezer 

| Método | Rota | Descrição |
|---|---|---|
| GET | `deezer/buscar/?q=<nome do álbum>` | até 5 álbuns com `nome`, `artista`, `ano` e `capa_url` |
| GET | `deezer/destaques/` | **pública** (sem login): até 10 capas das músicas mais ouvidas no Deezer, com `musica`, `artista` e `capa_url`; fica 6 horas em cache |

### Amigos 🔒

Cada pessoa devolvida traz `situacao`: `nenhuma`, `enviado` (você convidou),
`recebido` (convidaram você) ou `amigos`. O e-mail de outras pessoas nunca é
devolvido.

| Método | Rota | Descrição |
|---|---|---|
| GET | `usuarios/buscar/?q=<nome ou e-mail>` | até 20 pessoas; por e-mail, só o endereço completo |
| GET | `amigos/` | amigos confirmados |
| GET | `amigos/solicitacoes/` | convites pendentes: `recebidas` e `enviadas` |
| POST | `amigos/solicitacoes/` | envia convite (`usuario_id`); se a pessoa já tinha convidado você, vira amizade na hora |
| POST | `amigos/solicitacoes/<id>/aceitar/` | aceita um convite recebido |
| DELETE | `amigos/solicitacoes/<id>/` | recusa (recebido) ou cancela (enviado) um convite |
| GET / DELETE | `amigos/<usuario_id>/` | perfil do amigo / desfaz a amizade |
| GET | `amigos/<usuario_id>/discos/` | coleção do amigo, com os mesmos parâmetros da listagem de discos |
| GET | `amigos/<usuario_id>/discos/<disco_id>/` | detalhes de um disco do amigo |

Quem não é amigo confirmado recebe 404 nas rotas de perfil e coleção.

### Respostas de erro

| Código | Quando acontece |
|---|---|
| 400 | dados inválidos; o corpo traz a mensagem de cada campo, ex.: `{"nome": ["Informe o nome do disco."]}` |
| 401 | token ausente, inválido ou expirado |
| 404 | o disco não existe ou é de outro usuário |
| 429 | muitas tentativas seguidas; aguarde um minuto |
| 502 | o Deezer não respondeu |

---

## Regras de validação

As mesmas regras valem no front-end (para avisar o usuário na hora) e no
back-end (para garantir que nada inválido seja salvo).

| Campo | Regra |
|---|---|
| `nome` | obrigatório, até 150 caracteres |
| `artista` | opcional, até 150 caracteres |
| `ano` | obrigatório, de 1900 até o ano atual + 1 |
| `genero` | obrigatório, um da lista abaixo |
| `nota` | obrigatória, número inteiro de 1 a 5 |
| `review` | opcional, até 5000 caracteres |
| `capa` | opcional; JPG, PNG ou WEBP de até 5 MB, conferido pelo conteúdo real do arquivo |

**Gêneros:** Rock, Pop, MPB, Samba, Bossa Nova, Jazz, Blues, Hip-Hop,
R&B / Soul, Eletrônica, Funk, Reggae, Metal, Punk, Indie, Folk, Clássica,
Forró, Sertanejo, Pagode, Axé, Outro.

Além disso, o próprio MySQL tem restrições `CHECK` para nome vazio, ano,
gênero, nota e tamanho da review. Assim, mesmo um erro no código não
consegue gravar dados fora das regras.

---

## Segurança

- **Senhas** guardadas só como hash (padrão do Django), nunca em texto puro.
- **Login por token**: o navegador guarda apenas o token, e o "Sair" o invalida no servidor.
- **Segredos no `.env`**: senha do banco, chave do Django e senha do e-mail ficam fora do código e do Git.
- **Capas conferidas de verdade**: a extensão sozinha não basta; o Pillow abre a imagem e confere o formato real.
- **Limite de tentativas**: 20 por minuto em cadastro, login, recuperação de senha e exclusão de conta; 30 por minuto nas buscas do Deezer.
- **Exclusão de conta**: exige a senha atual, mesmo com o usuário logado. As capas dos discos são apagadas da pasta `media/capas/` só depois que a exclusão no banco é confirmada, e o token deixa de valer.
- **Cascata no banco**: todas as chaves que apontam para o usuário usam `ON DELETE CASCADE`. Mesmo apagando um usuário direto no MySQL, discos, amizades, códigos e token saem junto. (Nesse caso as capas ficam na pasta; use a exclusão de conta do sistema.)
- **Amigos**: a busca por e-mail só acha o endereço completo e nunca mostra o e-mail de ninguém; só amigos confirmados veem a coleção um do outro, e só para leitura. A busca de pessoas tem limite de 60 por minuto.
- **Esqueci a senha**:
  - o código vale por 15 minutos, uma única vez, com no máximo 5 tentativas;
  - o banco guarda só o hash do código;
  - a resposta é a mesma exista ou não a conta, para não revelar quem é cadastrado;
  - ao trocar a senha, todos os aparelhos logados são desconectados.
- **Deezer**: o servidor só baixa imagens dos servidores de capas do Deezer, para não poder ser usado para acessar outros endereços.

---

## Testes automatizados

São 67 testes que cobrem autenticação, CRUD de discos, validações, capas,
discos repetidos, busca e filtros, Deezer (com respostas simuladas, sem usar
a internet), recuperação de senha, exclusão de conta, amizades (inclusive a
exclusão em cascata feita direto no banco) e foto de perfil.

```powershell
backend\.venv\Scripts\python backend\manage.py test catalogo
```

O Django cria um banco temporário (`test_faixa_db`) e o apaga no final. O
banco `faixa_db` não é alterado.

---

## Requisitos atendidos

### Funcionais

| Código | Requisito | Onde |
|---|---|---|
| RF01 | Cadastrar disco | tela Adicionar; `POST /api/discos/` |
| RF02 | Informar nome, ano e gênero | formulário e model `Disco` |
| RF03 | Adicionar review | campo review (até 5000 caracteres) |
| RF04 | Avaliar de 1 a 5 estrelas | estrelas do formulário; campo `nota` |
| RF05 | Adicionar capa | upload com recorte no navegador; `media/capas/` |
| RF06 | Exibir discos | tela Catálogo; `GET /api/discos/` |
| RF07 | Visualizar detalhes | tela de detalhes; `GET /api/discos/<id>/` |
| RF08 | Editar disco | tela Editar; `PATCH /api/discos/<id>/` |
| RF09 | Excluir disco | botão Excluir com confirmação; `DELETE /api/discos/<id>/` |
| RF10 | Pesquisar pelo nome | busca no topo; `?busca=` |
| RF11 | Filtrar por gênero e nota | filtros do catálogo; `?genero=` e `?nota_min=` |
| RF12 | Validar cadastro | validação no front-end e no back-end |
| RF13 | Armazenar informações | MySQL (`faixa_db`) |

### Não funcionais

| Código | Requisito | Como foi atendido |
|---|---|---|
| RNF01 | Usabilidade | mensagens claras de erro, sucesso e estado vazio; botões travados durante o envio |
| RNF02 | Responsividade | layout adaptado para computador, tablet e celular |
| RNF03 | Desempenho | paginação, filtros feitos no servidor e espera de 300 ms na busca |
| RNF04 | Compatibilidade | HTML, CSS e JavaScript padrão, sem framework |
| RNF05 | Segurança | validação no servidor, hash de senhas, token e limite de tentativas |
| RNF06 | Integridade dos dados | transações, modo estrito e restrições `CHECK` no MySQL |
| RNF07 | Armazenamento de imagens | capas em `media/capas/` com o id do disco; arquivos antigos apagados ao trocar ou excluir |
| RNF08 | Manutenibilidade | código separado em camadas, nomes em português e comentários |
| RNF09 | Acessibilidade | rótulos em todos os campos, navegação por teclado e textos para leitores de tela |
| RNF10 | Validação de imagens | só JPG, PNG ou WEBP de até 5 MB, conferidos pelo conteúdo |

---

## Problemas comuns

| Sintoma | Causa e solução |
|---|---|
| "Não foi possível conectar ao servidor" | o back-end não está rodando; inicie o Terminal 1 |
| Erro de acesso ao MySQL ao iniciar o Django | serviço MySQL80 parado ou senha errada no `.env` |
| "MySQL 8.4 or later is required" | foi instalado o Django 6; reinstale com `pip install -r backend\requirements.txt` |
| Página sem estilo ou dados que não carregam | abra por http://127.0.0.1:8080/, não pelo arquivo |
| O código do "esqueci a senha" não chega | sem SMTP no `.env`, ele aparece no terminal do Django; com Gmail, confira o spam |
| "Preencher pelo Deezer" não encontra nada | o Deezer pode estar fora do ar; preencha à mão |
