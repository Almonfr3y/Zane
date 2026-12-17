"""
Envio de e-mails pelo Gmail (SMTP), com a mesma senha de app da leitura.

Só é chamado por acoes.confirmar, depois do clique da pessoa em "Enviar".
Nem a senha nem o conteúdo da mensagem vão para o log ou para os erros.
"""
import os
import smtplib
from email.message import EmailMessage
from email.utils import formataddr, formatdate, make_msgid

from app import config

HOST = "smtp.gmail.com"
PORTA = 465
TIMEOUT = 30


class ErroEnvio(Exception):
    """O e-mail com certeza não saiu: dá para tentar de novo."""


class CredenciaisInvalidas(ErroEnvio):
    """O Gmail recusou o endereço ou a senha de app."""


class SemConexao(ErroEnvio):
    """Não foi possível alcançar o servidor do Gmail."""


class DestinatarioRecusado(ErroEnvio):
    """O Gmail não aceitou o endereço do destinatário."""


class EnvioIncerto(Exception):
    """A conexão caiu durante o envio: o e-mail pode ter saído ou não."""


def _montar(dados: dict, remetente: str) -> EmailMessage:
    msg = EmailMessage()
    msg["From"] = formataddr((config.get_setting("nome_usuario", "") or "", remetente))
    msg["To"] = dados["para"]
    msg["Subject"] = dados["assunto"]
    msg["Date"] = formatdate(localtime=True)
    # Sem o domínio explícito, o Message-ID levaria o nome do computador.
    msg["Message-ID"] = make_msgid(domain="gmail.com")
    msg.set_content(dados["corpo"])
    return msg


def enviar(dados: dict) -> None:
    """Envia {"para", "assunto", "corpo"}. Levanta ErroEnvio ou EnvioIncerto."""
    remetente = os.environ.get("GMAIL_ENDERECO", "")
    msg = _montar(dados, remetente)
    try:
        conexao = smtplib.SMTP_SSL(HOST, PORTA, local_hostname="localhost", timeout=TIMEOUT)
    except (OSError, smtplib.SMTPException):
        raise SemConexao("sem conexão com o Gmail") from None
    try:
        try:
            conexao.login(remetente, os.environ.get("GMAIL_SENHA_APP", ""))
        except smtplib.SMTPAuthenticationError:
            raise CredenciaisInvalidas("credenciais recusadas") from None
        except (OSError, smtplib.SMTPException):
            raise SemConexao("sem conexão com o Gmail") from None
        try:
            conexao.send_message(msg)
        except smtplib.SMTPRecipientsRefused:
            raise DestinatarioRecusado("destinatário recusado") from None
        except smtplib.SMTPResponseException:  # o servidor respondeu que não aceitou
            raise ErroEnvio("o Gmail recusou a mensagem") from None
        except (OSError, smtplib.SMTPException):
            raise EnvioIncerto("a conexão caiu durante o envio") from None
    finally:
        try:
            conexao.quit()
        except Exception:
            conexao.close()
