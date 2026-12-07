"""
Exclusão em cascata também no MySQL.

O Django já apaga os dados ligados a um usuário quando a conta é excluída
pelo sistema (on_delete=CASCADE nos models). Mas o Django cria as chaves
estrangeiras SEM "ON DELETE CASCADE" no banco. Então, se alguém apagar um
usuário direto no MySQL (pelo Workbench, por exemplo), o banco recusaria.

Esta migração recria todas as chaves que apontam para catalogo_usuario com
ON DELETE CASCADE: discos, códigos de recuperação, amizades, token de login,
grupos/permissões e histórico do admin. As tabelas são encontradas
automaticamente, então novas tabelas ligadas ao usuário entram se esta
migração for rodada de novo (python manage.py migrate catalogo 0004 e depois
migrate).

Atenção: apagar direto no banco não remove os arquivos das capas em
media/capas/. Para isso, use a exclusão de conta do sistema.
"""

from django.db import migrations

TABELA_USUARIO = 'catalogo_usuario'


def chaves_para_usuario(cursor):
    """Lista (tabela, nome da chave, coluna, regra atual) das chaves que
    apontam para catalogo_usuario neste banco."""
    cursor.execute(
        """
        SELECT k.TABLE_NAME, k.CONSTRAINT_NAME, k.COLUMN_NAME, r.DELETE_RULE
        FROM information_schema.KEY_COLUMN_USAGE k
        JOIN information_schema.REFERENTIAL_CONSTRAINTS r
          ON r.CONSTRAINT_SCHEMA = k.CONSTRAINT_SCHEMA AND r.CONSTRAINT_NAME = k.CONSTRAINT_NAME
        WHERE k.CONSTRAINT_SCHEMA = DATABASE() AND k.REFERENCED_TABLE_NAME = %s
        ORDER BY k.TABLE_NAME, k.CONSTRAINT_NAME
        """,
        [TABELA_USUARIO],
    )
    return cursor.fetchall()


def recriar_chaves(schema_editor, regra):
    if schema_editor.connection.vendor != 'mysql':
        return  # só faz sentido no MySQL
    with schema_editor.connection.cursor() as cursor:
        for tabela, chave, coluna, regra_atual in chaves_para_usuario(cursor):
            if regra_atual == regra:
                continue
            clausula = ' ON DELETE CASCADE' if regra == 'CASCADE' else ''
            # O MySQL não deixa apagar e recriar a chave com o mesmo nome num
            # único ALTER TABLE, por isso são dois comandos.
            cursor.execute(f'ALTER TABLE `{tabela}` DROP FOREIGN KEY `{chave}`')
            cursor.execute(
                f'ALTER TABLE `{tabela}` ADD CONSTRAINT `{chave}` FOREIGN KEY (`{coluna}`) '
                f'REFERENCES `{TABELA_USUARIO}` (`id`){clausula}'
            )


def ligar_cascata(apps, schema_editor):
    recriar_chaves(schema_editor, 'CASCADE')


def desligar_cascata(apps, schema_editor):
    # Volta ao padrão do Django (sem ação no banco), caso a migração seja desfeita
    recriar_chaves(schema_editor, 'NO ACTION')


class Migration(migrations.Migration):

    dependencies = [
        ('catalogo', '0004_amizade'),
        ('authtoken', '0004_alter_tokenproxy_options'),
        ('admin', '0003_logentry_add_action_flag_choices'),
    ]

    operations = [
        migrations.RunPython(ligar_cascata, desligar_cascata),
    ]
