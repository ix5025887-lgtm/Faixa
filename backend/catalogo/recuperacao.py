"""
Recuperação de senha por código enviado ao e-mail (extra, fora dos RFs).

Fluxo:
1. O usuário informa o e-mail. Se existir uma conta, geramos um código de
   6 dígitos, guardamos só o hash dele e enviamos o código por e-mail.
2. O usuário digita o código e a nova senha. Conferimos o código (validade
   de 15 minutos, no máximo 5 tentativas) e trocamos a senha.

Regras de segurança (RNF05):
- A resposta do passo 1 é sempre a mesma, exista ou não a conta, para não
  revelar quais e-mails estão cadastrados.
- Um código novo invalida os anteriores, e cada código só funciona uma vez.
- Ao trocar a senha, todos os tokens de login antigos são apagados.
"""

import logging
import secrets
from datetime import timedelta

from django.contrib.auth.hashers import check_password, make_password
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.authtoken.models import Token

from .models import CodigoRecuperacao, Usuario

logger = logging.getLogger(__name__)


def gerar_codigo():
    """Seis dígitos aleatórios (000000 a 999999), com gerador seguro."""
    return f'{secrets.randbelow(1_000_000):06d}'


def enviar_codigo(email):
    """Cria um código para a conta do e-mail (se existir) e o envia.

    Não informa se a conta existe. Falhas de envio são registradas no log
    do servidor, mas não mudam a resposta ao usuário.
    """
    usuario = Usuario.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if usuario is None:
        return

    codigo = gerar_codigo()
    with transaction.atomic():
        # Só o código mais recente vale
        usuario.codigos_recuperacao.filter(usado=False).update(usado=True)
        CodigoRecuperacao.objects.create(
            usuario=usuario,
            codigo_hash=make_password(codigo),
            expira_em=timezone.now() + timedelta(minutes=CodigoRecuperacao.MINUTOS_VALIDADE),
        )

    minutos = CodigoRecuperacao.MINUTOS_VALIDADE
    mensagem = (
        f'Olá, {usuario.nome}!\n\n'
        f'Recebemos um pedido para redefinir a senha da sua conta no FAIXA.\n\n'
        f'Seu código é: {codigo}\n\n'
        f'Ele vale por {minutos} minutos e só pode ser usado uma vez.\n'
        f'Se não foi você que pediu, ignore este e-mail: sua senha continua a mesma.\n\n'
        f'— Equipe FAIXA'
    )
    try:
        send_mail(
            subject=f'Seu código do FAIXA: {codigo}',
            message=mensagem,
            from_email=None,  # usa DEFAULT_FROM_EMAIL do settings
            recipient_list=[usuario.email],
        )
    except Exception:
        logger.exception('Falha ao enviar o código de recuperação para %s', usuario.email)


def redefinir_senha(email, codigo, nova_senha):
    """Confere o código e troca a senha. Devolve o usuário ou None se o
    código estiver errado, expirado, já usado ou com tentativas esgotadas."""
    usuario = Usuario.objects.filter(email__iexact=email.strip(), is_active=True).first()
    if usuario is None:
        return None

    with transaction.atomic():
        registro = (
            usuario.codigos_recuperacao
            .select_for_update()  # evita que duas tentativas simultâneas usem o mesmo código
            .filter(usado=False)
            .first()
        )
        if registro is None or not registro.esta_valido():
            return None

        if not check_password(codigo, registro.codigo_hash):
            registro.tentativas += 1
            registro.save(update_fields=['tentativas'])
            return None

        registro.usado = True
        registro.save(update_fields=['usado'])
        usuario.set_password(nova_senha)
        usuario.save(update_fields=['password'])
        # Desconecta todos os aparelhos que estavam logados com a senha antiga
        Token.objects.filter(user=usuario).delete()

    return usuario
