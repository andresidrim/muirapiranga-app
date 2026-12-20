import hashlib
import sqlite3
from dataclasses import dataclass


class LoginInvalido(Exception):
    pass


@dataclass(frozen=True)
class Usuario:
    id_usuario: int
    nome: str
    email: str
    perfil: str


# Aprovar não está aqui: depende da alçada (vendas.pode_aprovar).
PERMISSOES: dict[str, set[str]] = {
    "comercial":         {"registrar_venda", "consultar"},
    "gerente_comercial": {"registrar_venda", "distrato", "consultar"},
    "diretoria":         {"registrar_venda", "distrato", "consultar"},
    "financeiro":        {"distrato", "consultar"},
}

ROTULO_PERFIL = {
    "comercial": "Comercial",
    "gerente_comercial": "Gerente comercial",
    "diretoria": "Diretoria",
    "financeiro": "Financeiro",
}


def hash_senha(senha: str) -> str:
    return hashlib.sha256(senha.encode("utf-8")).hexdigest()


def autenticar(con: sqlite3.Connection, email: str, senha: str) -> Usuario:
    row = con.execute(
        "SELECT id_usuario, nome, email, perfil, ativo, senha_hash FROM usuario "
        "WHERE lower(email) = lower(?)",
        (email.strip(),),
    ).fetchone()
    # Mesma mensagem nos dois casos para não revelar quais e-mails existem.
    if row is None or row["senha_hash"] != hash_senha(senha):
        raise LoginInvalido("E-mail ou senha incorretos.")
    if not row["ativo"]:
        raise LoginInvalido("Usuário inativo. Procure o administrador do sistema.")
    return Usuario(row["id_usuario"], row["nome"], row["email"], row["perfil"])


def pode(usuario: Usuario, acao: str) -> bool:
    return acao in PERMISSOES.get(usuario.perfil, set())
