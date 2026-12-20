import json
import sqlite3
from datetime import datetime

import pandas as pd

from app.core.auth import Usuario


def _json(d: dict | None) -> str | None:
    return None if d is None else json.dumps(d, ensure_ascii=False, default=str, sort_keys=True)


def registrar_evento(con: sqlite3.Connection, usuario: Usuario, acao: str, entidade: str,
                     id_entidade: int, descricao: str, antes: dict | None = None,
                     depois: dict | None = None, id_contrato: int | None = None) -> int:
    """Chamar dentro da transação da ação."""
    cur = con.execute(
        "INSERT INTO auditoria (dt_hora, id_usuario, acao, entidade, id_entidade, id_contrato,"
        " descricao, antes_json, depois_json) VALUES (?,?,?,?,?,?,?,?,?)",
        (datetime.now().isoformat(timespec="seconds"), usuario.id_usuario, acao, entidade,
         id_entidade, id_contrato, descricao, _json(antes), _json(depois)),
    )
    return cur.lastrowid


def consultar(con: sqlite3.Connection, acao: str | None = None, id_usuario: int | None = None,
              id_contrato: int | None = None, de: str | None = None, ate: str | None = None) -> pd.DataFrame:
    filtros, params = [], []
    if acao:
        filtros.append("a.acao = ?"); params.append(acao)
    if id_usuario:
        filtros.append("a.id_usuario = ?"); params.append(id_usuario)
    if id_contrato:
        filtros.append("a.id_contrato = ?"); params.append(id_contrato)
    if de:
        filtros.append("a.dt_hora >= ?"); params.append(de)
    if ate:
        filtros.append("a.dt_hora < date(?, '+1 day')"); params.append(ate)
    where = ("WHERE " + " AND ".join(filtros)) if filtros else ""
    return pd.read_sql_query(
        f"""SELECT a.id_evento, a.dt_hora, u.nome AS usuario, u.perfil, a.acao, a.entidade,
                   a.id_entidade, a.id_contrato, a.descricao, a.antes_json, a.depois_json
            FROM auditoria a JOIN usuario u USING (id_usuario) {where}
            ORDER BY a.id_evento DESC""",
        con, params=params,
    )
