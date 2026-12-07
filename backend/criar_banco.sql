-- ==========================================================================
-- FAIXA — script de criação do banco de dados (MySQL 8.0)
--
-- Cria o banco faixa_db e todas as tabelas, iguais às que o Django cria com
-- "python manage.py migrate". Serve como modelo físico do banco (RF13, RNF06).
--
-- Como usar (escolha UM dos caminhos):
--
--   A) Pelo script (na pasta do projeto):
--        mysql -u root -p --default-character-set=utf8mb4 -e "source backend/criar_banco.sql"
--      ou abra este arquivo no MySQL Workbench e execute tudo.
--      Depois, uma vez:
--        python manage.py migrate
--      (não recria nada: só completa as permissões internas do Django)
--
--   B) Só pelo Django: crie apenas o banco (seção 1) e rode
--        python manage.py migrate
--
-- Exclusão em cascata: todas as chaves que apontam para catalogo_usuario usam
-- ON DELETE CASCADE. Ao apagar um usuário, o banco apaga junto os discos,
-- amizades, códigos, token e registros do admin dele. (As capas em
-- media/capas/ só são apagadas pela exclusão de conta do sistema.)
--
-- O script pode ser rodado mais de uma vez: ele não apaga tabelas nem dados
-- (usa CREATE ... IF NOT EXISTS).
--
-- Gerado a partir da estrutura real do banco. Se os models mudarem, gere de
-- novo para manter os dois iguais.
-- ==========================================================================

SET NAMES utf8mb4;


-- --------------------------------------------------------------------------
-- 1. Banco de dados
--    utf8mb4 guarda qualquer caractere, inclusive acentos e emojis das reviews.
-- --------------------------------------------------------------------------
CREATE DATABASE IF NOT EXISTS faixa_db
    CHARACTER SET utf8mb4
    COLLATE utf8mb4_unicode_ci;

USE faixa_db;

-- As tabelas se referenciam entre si; as chaves estrangeiras são conferidas
-- de novo no fim do script.
SET FOREIGN_KEY_CHECKS = 0;


-- --------------------------------------------------------------------------
-- 2. Tabelas do FAIXA
-- --------------------------------------------------------------------------

-- catalogo_usuario: Usuários do FAIXA. Login pelo e-mail (único). A senha fica só como hash.
-- Herda os campos do usuário padrão do Django (is_staff, is_superuser etc.).
-- foto guarda o caminho da foto de perfil em media/fotos/ (vazio = sem foto).
CREATE TABLE IF NOT EXISTS `catalogo_usuario` (
  `password` varchar(128) NOT NULL,
  `last_login` datetime(6) DEFAULT NULL,
  `is_superuser` tinyint(1) NOT NULL,
  `is_staff` tinyint(1) NOT NULL,
  `is_active` tinyint(1) NOT NULL,
  `date_joined` datetime(6) NOT NULL,
  `id` char(32) NOT NULL,
  `email` varchar(254) NOT NULL,
  `nome` varchar(80) NOT NULL,
  `bio` varchar(300) NOT NULL,
  `foto` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `email` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- catalogo_disco: Discos do catálogo. Cada disco pertence a um usuário (RF01 a RF05, RF13).
-- As restrições CHECK repetem no banco as regras do sistema (RNF06).
-- disco_unico_por_usuario impede o mesmo disco (nome + artista) duas vezes
-- na mesma conta; o collation ignora maiúsculas e acentos.
-- Se o usuário for apagado, os discos dele saem junto (ON DELETE CASCADE).
CREATE TABLE IF NOT EXISTS `catalogo_disco` (
  `id` char(32) NOT NULL,
  `nome` varchar(150) NOT NULL,
  `artista` varchar(150) NOT NULL,
  `ano` smallint unsigned NOT NULL,
  `genero` varchar(20) NOT NULL,
  `nota` smallint unsigned NOT NULL,
  `review` longtext NOT NULL,
  `capa` varchar(100) NOT NULL,
  `criado_em` datetime(6) NOT NULL,
  `atualizado_em` datetime(6) NOT NULL,
  `usuario_id` char(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `disco_unico_por_usuario` (`usuario_id`,`nome`,`artista`),
  KEY `disco_usuario_recentes` (`usuario_id`,`criado_em` DESC),
  CONSTRAINT `catalogo_disco_usuario_id_d7ca7a28_fk_catalogo_usuario_id` FOREIGN KEY (`usuario_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE,
  CONSTRAINT `catalogo_disco_chk_1` CHECK ((`ano` >= 0)),
  CONSTRAINT `catalogo_disco_chk_2` CHECK ((`nota` >= 0)),
  CONSTRAINT `disco_ano_minimo` CHECK ((`ano` >= 1900)),
  CONSTRAINT `disco_genero_valido` CHECK ((`genero` in (
      'Rock',
      'Pop',
      'MPB',
      'Samba',
      'Bossa Nova',
      'Jazz',
      'Blues',
      'Hip-Hop',
      'R&B / Soul',
      'Eletrônica',
      'Funk',
      'Reggae',
      'Metal',
      'Punk',
      'Indie',
      'Folk',
      'Clássica',
      'Forró',
      'Sertanejo',
      'Pagode',
      'Axé',
      'Outro'
    ))),
  CONSTRAINT `disco_nome_obrigatorio` CHECK ((`nome` <> '')),
  CONSTRAINT `disco_nota_1_a_5` CHECK (((`nota` >= 1) and (`nota` <= 5))),
  CONSTRAINT `disco_review_ate_5000` CHECK ((char_length(`review`) <= 5000))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- catalogo_codigorecuperacao: Códigos de "esqueci a senha" (extra). Guarda só o hash do código,
-- a validade de 15 minutos, as tentativas erradas e se já foi usado.
CREATE TABLE IF NOT EXISTS `catalogo_codigorecuperacao` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `codigo_hash` varchar(128) NOT NULL,
  `criado_em` datetime(6) NOT NULL,
  `expira_em` datetime(6) NOT NULL,
  `tentativas` smallint unsigned NOT NULL,
  `usado` tinyint(1) NOT NULL,
  `usuario_id` char(32) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `catalogo_codigorecup_usuario_id_c3652dbf_fk_catalogo_` (`usuario_id`),
  CONSTRAINT `catalogo_codigorecup_usuario_id_c3652dbf_fk_catalogo_` FOREIGN KEY (`usuario_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE,
  CONSTRAINT `catalogo_codigorecuperacao_chk_1` CHECK ((`tentativas` >= 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- catalogo_amizade: Amizades (extra). Quem enviou o convite (remetente), quem recebeu
-- (destinatario) e a situação: pendente ou aceita. Recusar apaga o registro.
-- amizade_unica_por_par usa LEAST/GREATEST para impedir A->B e B->A ao mesmo tempo.
CREATE TABLE IF NOT EXISTS `catalogo_amizade` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `status` varchar(10) NOT NULL,
  `criado_em` datetime(6) NOT NULL,
  `aceito_em` datetime(6) DEFAULT NULL,
  `destinatario_id` char(32) NOT NULL,
  `remetente_id` char(32) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `amizade_unica_por_par` ((least(`remetente_id`,`destinatario_id`)),(greatest(`remetente_id`,`destinatario_id`))),
  KEY `catalogo_amizade_destinatario_id_b78c355b_fk_catalogo_usuario_id` (`destinatario_id`),
  KEY `catalogo_amizade_remetente_id_581e4fa2_fk_catalogo_usuario_id` (`remetente_id`),
  CONSTRAINT `catalogo_amizade_destinatario_id_b78c355b_fk_catalogo_usuario_id` FOREIGN KEY (`destinatario_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE,
  CONSTRAINT `catalogo_amizade_remetente_id_581e4fa2_fk_catalogo_usuario_id` FOREIGN KEY (`remetente_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE,
  CONSTRAINT `amizade_status_valido` CHECK ((`status` in ('pendente','aceita')))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- authtoken_token: Token de login de cada usuário (Django REST Framework).
-- O front-end envia esse token no cabeçalho "Authorization".
CREATE TABLE IF NOT EXISTS `authtoken_token` (
  `key` varchar(40) NOT NULL,
  `created` datetime(6) NOT NULL,
  `user_id` char(32) NOT NULL,
  PRIMARY KEY (`key`),
  UNIQUE KEY `user_id` (`user_id`),
  CONSTRAINT `authtoken_token_user_id_35299eff_fk_catalogo_usuario_id` FOREIGN KEY (`user_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- catalogo_usuario_groups: Ligação usuário <-> grupos de permissão do painel /admin/.
CREATE TABLE IF NOT EXISTS `catalogo_usuario_groups` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `usuario_id` char(32) NOT NULL,
  `group_id` int NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `catalogo_usuario_groups_usuario_id_group_id_c652ee89_uniq` (`usuario_id`,`group_id`),
  KEY `catalogo_usuario_groups_group_id_7cafbcae_fk_auth_group_id` (`group_id`),
  CONSTRAINT `catalogo_usuario_gro_usuario_id_889da9da_fk_catalogo_` FOREIGN KEY (`usuario_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE,
  CONSTRAINT `catalogo_usuario_groups_group_id_7cafbcae_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- catalogo_usuario_user_permissions: Ligação usuário <-> permissões individuais do painel /admin/.
CREATE TABLE IF NOT EXISTS `catalogo_usuario_user_permissions` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `usuario_id` char(32) NOT NULL,
  `permission_id` int NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `catalogo_usuario_user_pe_usuario_id_permission_id_9b6b5abc_uniq` (`usuario_id`,`permission_id`),
  KEY `catalogo_usuario_use_permission_id_49290a54_fk_auth_perm` (`permission_id`),
  CONSTRAINT `catalogo_usuario_use_permission_id_49290a54_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`),
  CONSTRAINT `catalogo_usuario_use_usuario_id_95e50317_fk_catalogo_` FOREIGN KEY (`usuario_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- --------------------------------------------------------------------------
-- 3. Tabelas internas do Django
--    Usadas pelo login, pelo painel /admin/ e pelo controle de migrações.
-- --------------------------------------------------------------------------

-- auth_group: Grupos de permissão do painel /admin/.
CREATE TABLE IF NOT EXISTS `auth_group` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(150) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `name` (`name`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- auth_group_permissions: Ligação grupo <-> permissão.
CREATE TABLE IF NOT EXISTS `auth_group_permissions` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `group_id` int NOT NULL,
  `permission_id` int NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `auth_group_permissions_group_id_permission_id_0cd325b0_uniq` (`group_id`,`permission_id`),
  KEY `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` (`permission_id`),
  CONSTRAINT `auth_group_permissio_permission_id_84c5c92e_fk_auth_perm` FOREIGN KEY (`permission_id`) REFERENCES `auth_permission` (`id`),
  CONSTRAINT `auth_group_permissions_group_id_b120cbf9_fk_auth_group_id` FOREIGN KEY (`group_id`) REFERENCES `auth_group` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- auth_permission: Permissões (criar, alterar, excluir, ver) de cada tabela.
CREATE TABLE IF NOT EXISTS `auth_permission` (
  `id` int NOT NULL AUTO_INCREMENT,
  `name` varchar(255) NOT NULL,
  `content_type_id` int NOT NULL,
  `codename` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `auth_permission_content_type_id_codename_01ab375a_uniq` (`content_type_id`,`codename`),
  CONSTRAINT `auth_permission_content_type_id_2f476e4b_fk_django_co` FOREIGN KEY (`content_type_id`) REFERENCES `django_content_type` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- django_admin_log: Histórico de ações feitas no painel /admin/.
CREATE TABLE IF NOT EXISTS `django_admin_log` (
  `id` int NOT NULL AUTO_INCREMENT,
  `action_time` datetime(6) NOT NULL,
  `object_id` longtext,
  `object_repr` varchar(200) NOT NULL,
  `action_flag` smallint unsigned NOT NULL,
  `change_message` longtext NOT NULL,
  `content_type_id` int DEFAULT NULL,
  `user_id` char(32) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `django_admin_log_content_type_id_c4bce8eb_fk_django_co` (`content_type_id`),
  KEY `django_admin_log_user_id_c564eba6_fk_catalogo_usuario_id` (`user_id`),
  CONSTRAINT `django_admin_log_content_type_id_c4bce8eb_fk_django_co` FOREIGN KEY (`content_type_id`) REFERENCES `django_content_type` (`id`),
  CONSTRAINT `django_admin_log_user_id_c564eba6_fk_catalogo_usuario_id` FOREIGN KEY (`user_id`) REFERENCES `catalogo_usuario` (`id`) ON DELETE CASCADE,
  CONSTRAINT `django_admin_log_chk_1` CHECK ((`action_flag` >= 0))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- django_content_type: Catálogo interno dos modelos do sistema.
CREATE TABLE IF NOT EXISTS `django_content_type` (
  `id` int NOT NULL AUTO_INCREMENT,
  `app_label` varchar(100) NOT NULL,
  `model` varchar(100) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `django_content_type_app_label_model_76bd3d3b_uniq` (`app_label`,`model`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- django_migrations: Registro das migrações já aplicadas.
CREATE TABLE IF NOT EXISTS `django_migrations` (
  `id` bigint NOT NULL AUTO_INCREMENT,
  `app` varchar(255) NOT NULL,
  `name` varchar(255) NOT NULL,
  `applied` datetime(6) NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;

-- django_session: Sessões do painel /admin/.
CREATE TABLE IF NOT EXISTS `django_session` (
  `session_key` varchar(40) NOT NULL,
  `session_data` longtext NOT NULL,
  `expire_date` datetime(6) NOT NULL,
  PRIMARY KEY (`session_key`),
  KEY `django_session_expire_date_a5c62663` (`expire_date`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci;


-- --------------------------------------------------------------------------
-- 4. Registro das migrações
--    Avisa o Django que estas tabelas já existem, para o "migrate" não tentar
--    criá-las de novo. Só insere as que ainda não estão registradas.
-- --------------------------------------------------------------------------
INSERT INTO django_migrations (app, name, applied)
SELECT lista.app, lista.name, NOW(6)
FROM (
    SELECT 'contenttypes' AS app, '0001_initial' AS name
    UNION ALL SELECT 'contenttypes', '0002_remove_content_type_name'
    UNION ALL SELECT 'auth', '0001_initial'
    UNION ALL SELECT 'auth', '0002_alter_permission_name_max_length'
    UNION ALL SELECT 'auth', '0003_alter_user_email_max_length'
    UNION ALL SELECT 'auth', '0004_alter_user_username_opts'
    UNION ALL SELECT 'auth', '0005_alter_user_last_login_null'
    UNION ALL SELECT 'auth', '0006_require_contenttypes_0002'
    UNION ALL SELECT 'auth', '0007_alter_validators_add_error_messages'
    UNION ALL SELECT 'auth', '0008_alter_user_username_max_length'
    UNION ALL SELECT 'auth', '0009_alter_user_last_name_max_length'
    UNION ALL SELECT 'auth', '0010_alter_group_name_max_length'
    UNION ALL SELECT 'auth', '0011_update_proxy_permissions'
    UNION ALL SELECT 'auth', '0012_alter_user_first_name_max_length'
    UNION ALL SELECT 'catalogo', '0001_initial'
    UNION ALL SELECT 'admin', '0001_initial'
    UNION ALL SELECT 'admin', '0002_logentry_remove_auto_add'
    UNION ALL SELECT 'admin', '0003_logentry_add_action_flag_choices'
    UNION ALL SELECT 'sessions', '0001_initial'
    UNION ALL SELECT 'authtoken', '0001_initial'
    UNION ALL SELECT 'authtoken', '0002_auto_20160226_1747'
    UNION ALL SELECT 'authtoken', '0003_tokenproxy'
    UNION ALL SELECT 'authtoken', '0004_alter_tokenproxy_options'
    UNION ALL SELECT 'catalogo', '0002_codigorecuperacao'
    UNION ALL SELECT 'catalogo', '0003_disco_unico_por_usuario'
    UNION ALL SELECT 'catalogo', '0004_amizade'
    UNION ALL SELECT 'catalogo', '0005_cascata_no_banco'
    UNION ALL SELECT 'catalogo', '0006_usuario_foto'
) AS lista
WHERE NOT EXISTS (
    SELECT 1 FROM django_migrations m WHERE m.app = lista.app AND m.name = lista.name
);

SET FOREIGN_KEY_CHECKS = 1;
