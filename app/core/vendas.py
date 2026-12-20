import re
import sqlite3
from dataclasses import dataclass
from datetime import date

import pandas as pd

from app.core import auditoria
from app.core.auth import Usuario, pode
from app.core.db import transacao

SIT_ATIVO = "ativo"
SIT_PENDENTE = "aguardando_aprovacao"
SIT_REPROVADO = "reprovado"
SIT_DISTRATADO = "distratado"

UNID_VENDIDA = "Vendida"
UNID_RESERVADA = "Reservada"
UNID_DISPONIVEL = "Disponível"

FORMAS_PAGAMENTO = ("À vista", "Financiamento bancário", "Direto com a incorporadora")
TOLERANCIA = 1e-9


class RegraNegocio(Exception):
    pass


def hoje() -> date:
    return date.today()


def _data(valor: str | date, campo: str) -> str:
    try:
        d = valor if isinstance(valor, date) else date.fromisoformat(str(valor))
    except ValueError:
        raise RegraNegocio(f"{campo}: data inválida ({valor}).")
    if d > hoje():
        raise RegraNegocio(f"{campo} não pode ser no futuro.")
    return d.isoformat()


def alcada_pct(con: sqlite3.Connection, perfil: str, data_ref: str) -> float | None:
    """None quando o perfil não tem alçada."""
    row = con.execute(
        "SELECT desconto_max_pct FROM politica_desconto WHERE perfil = ? "
        "AND ? BETWEEN vigencia_inicio AND coalesce(vigencia_fim, '9999-12-31') "
        "ORDER BY vigencia_inicio DESC LIMIT 1",
        (perfil, data_ref),
    ).fetchone()
    return None if row is None else row[0]


def desconto_pct(preco_tabela: float, valor: float) -> float:
    return round((preco_tabela - valor) / preco_tabela * 100, 4)


def cabe_na_alcada(desconto: float, alcada: float | None) -> bool:
    return desconto <= (alcada or 0.0) + TOLERANCIA


def formatar_cpf(cpf: str) -> str:
    d = re.sub(r"\D", "", cpf or "")
    if len(d) != 11:
        raise RegraNegocio("CPF deve ter 11 dígitos.")
    # Sem dígito verificador: os CPFs da base são inválidos de propósito.
    return f"{d[:3]}.{d[3:6]}.{d[6:9]}-{d[9:]}"


def _linha(con, sql, params) -> dict | None:
    r = con.execute(sql, params).fetchone()
    return None if r is None else dict(r)


def unidades_disponiveis(con: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT u.id_unidade, p.nome AS projeto, u.bloco, u.numero, u.tipologia,
                  u.area_m2, u.preco_tabela
           FROM vw_unidade u JOIN projeto p USING (id_projeto)
           WHERE u.situacao_efetiva = 'disponivel'
           ORDER BY p.nome, u.bloco, u.numero, u.id_unidade""",
        con,
    )


def buscar_clientes(con: sqlite3.Connection, termo: str, limite: int = 20) -> pd.DataFrame:
    """Só cadastros canônicos."""
    termo = termo.strip()
    digitos = re.sub(r"\D", "", termo)
    return pd.read_sql_query(
        """SELECT p.id_pessoa, p.nome, p.cpf, p.telefone, p.cidade, p.uf
           FROM pessoa p JOIN pessoa_canonica pc USING (id_pessoa)
           WHERE pc.id_pessoa = pc.id_canonico
             AND (p.nome LIKE ? OR (? <> '' AND pc.cpf_norm LIKE ?))
           ORDER BY p.nome LIMIT ?""",
        con, params=(f"%{termo}%", digitos, f"{digitos}%", limite),
    )


def corretores_ativos(con: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        "SELECT id_corretor, nome, imobiliaria FROM corretor WHERE ativo = 1 ORDER BY nome", con)


@dataclass
class Simulacao:
    preco_tabela: float
    valor: float
    desconto_pct: float
    desconto_valor: float
    alcada_pct: float | None
    precisa_aprovacao: bool


def simular(con: sqlite3.Connection, usuario: Usuario, id_unidade: int, valor: float,
            data_venda: str | date) -> Simulacao:
    u = _linha(con, "SELECT preco_tabela FROM unidade WHERE id_unidade = ?", (id_unidade,))
    if u is None:
        raise RegraNegocio(f"Unidade {id_unidade} não existe.")
    if valor <= 0:
        raise RegraNegocio("O valor do contrato deve ser maior que zero.")
    dv = _data(data_venda, "Data da venda")
    desc = desconto_pct(u["preco_tabela"], valor)
    alc = alcada_pct(con, usuario.perfil, dv)
    return Simulacao(u["preco_tabela"], valor, desc, round(u["preco_tabela"] - valor, 2), alc,
                     not cabe_na_alcada(desc, alc))


def _resolver_cliente(con: sqlite3.Connection, usuario: Usuario, id_pessoa: int | None,
                      novo_cliente: dict | None, data_ref: str) -> tuple[int, bool]:
    """Devolve (id canônico, criado_agora)."""
    if (id_pessoa is None) == (novo_cliente is None):
        raise RegraNegocio("Informe um cliente existente OU os dados de um cliente novo.")

    if id_pessoa is not None:
        r = _linha(con, "SELECT coalesce(pc.id_canonico, p.id_pessoa) AS id FROM pessoa p "
                        "LEFT JOIN pessoa_canonica pc USING (id_pessoa) WHERE p.id_pessoa = ?",
                   (id_pessoa,))
        if r is None:
            raise RegraNegocio(f"Cliente {id_pessoa} não existe.")
        return r["id"], False

    nome = (novo_cliente.get("nome") or "").strip()
    if len(nome) < 3:
        raise RegraNegocio("Informe o nome completo do cliente.")
    cpf = formatar_cpf(novo_cliente.get("cpf", ""))
    cpf_norm = re.sub(r"\D", "", cpf)

    # CPF já cadastrado: reaproveita o cadastro.
    existente = _linha(con, "SELECT id_canonico FROM pessoa_canonica WHERE cpf_norm = ? LIMIT 1",
                       (cpf_norm,))
    if existente:
        return existente["id_canonico"], False

    tel = (novo_cliente.get("telefone") or "").strip()
    if len(re.sub(r"\D", "", tel)) < 10:
        raise RegraNegocio("Informe um telefone com DDD.")
    dados = {
        "nome": nome, "cpf": cpf, "telefone": tel,
        "cidade": (novo_cliente.get("cidade") or "").strip() or None,
        "uf": (novo_cliente.get("uf") or "").strip().upper() or None,
        "origem": novo_cliente.get("origem") or "Plantão",
        "dt_cadastro": data_ref,
    }
    cur = con.execute(
        "INSERT INTO pessoa (nome, cpf, telefone, cidade, uf, origem, dt_cadastro) "
        "VALUES (:nome, :cpf, :telefone, :cidade, :uf, :origem, :dt_cadastro)", dados)
    novo_id = cur.lastrowid
    con.execute("INSERT INTO pessoa_canonica VALUES (?, ?, ?, NULL)", (novo_id, novo_id, cpf_norm))
    auditoria.registrar_evento(con, usuario, "cadastro_cliente", "pessoa", novo_id,
                               f"Cadastro do cliente {nome} (CPF {cpf})", None, dados)
    return novo_id, True


@dataclass
class ResultadoVenda:
    id_contrato: int
    situacao: str
    desconto_pct: float
    alcada_pct: float | None
    id_pessoa: int
    cliente_novo: bool

    @property
    def precisa_aprovacao(self) -> bool:
        return self.situacao == SIT_PENDENTE


def registrar_venda(con: sqlite3.Connection, usuario: Usuario, id_unidade: int, valor: float,
                    forma_pagamento: str, data_venda: str | date, id_pessoa: int | None = None,
                    novo_cliente: dict | None = None, id_corretor: int | None = None) -> ResultadoVenda:
    if not pode(usuario, "registrar_venda"):
        raise RegraNegocio("Seu perfil não pode registrar vendas.")
    if forma_pagamento not in FORMAS_PAGAMENTO:
        raise RegraNegocio(f"Forma de pagamento inválida: {forma_pagamento}.")
    if valor is None or valor <= 0:
        raise RegraNegocio("O valor do contrato deve ser maior que zero.")
    dv = _data(data_venda, "Data da venda")

    with transacao(con):
        un = _linha(con, "SELECT * FROM vw_unidade WHERE id_unidade = ?", (id_unidade,))
        if un is None:
            raise RegraNegocio(f"Unidade {id_unidade} não existe.")
        if un["situacao_efetiva"] != "disponivel":
            raise RegraNegocio(f"Unidade {id_unidade} não está disponível "
                               f"(situação: {un['situacao_efetiva']}).")

        if id_corretor is not None:
            c = _linha(con, "SELECT ativo FROM corretor WHERE id_corretor = ?", (id_corretor,))
            if c is None or not c["ativo"]:
                raise RegraNegocio("Corretor inexistente ou inativo.")

        pessoa, novo = _resolver_cliente(con, usuario, id_pessoa, novo_cliente, dv)

        desc = desconto_pct(un["preco_tabela"], valor)
        alc = alcada_pct(con, usuario.perfil, dv)
        dentro = cabe_na_alcada(desc, alc)
        situacao = SIT_ATIVO if dentro else SIT_PENDENTE
        nova_sit_unidade = UNID_VENDIDA if dentro else UNID_RESERVADA

        cur = con.execute(
            """INSERT INTO contrato (id_unidade, id_pessoa, id_corretor, registrado_por, dt_assinatura,
                   valor_contrato, forma_pagamento, situacao, desconto_pct, alcada_aplicada_pct)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (id_unidade, pessoa, id_corretor, usuario.id_usuario, dv, round(valor, 2),
             forma_pagamento, situacao, desc, alc))
        id_contrato = cur.lastrowid
        con.execute("UPDATE unidade SET situacao = ? WHERE id_unidade = ?", (nova_sit_unidade, id_unidade))

        alc_txt = "sem alçada" if alc is None else f"alçada {alc:g}%"
        auditoria.registrar_evento(
            con, usuario, "venda", "contrato", id_contrato,
            f"Venda da unidade {id_unidade} por R$ {valor:,.2f} com desconto de {desc:.2f}% "
            f"({alc_txt}): {'contrato ativo' if dentro else 'aguardando aprovação'}",
            antes={"unidade.situacao": un["situacao"]},
            depois={"contrato.situacao": situacao, "contrato.valor": round(valor, 2),
                    "contrato.desconto_pct": desc, "contrato.alcada_pct": alc,
                    "unidade.situacao": nova_sit_unidade, "id_pessoa": pessoa},
            id_contrato=id_contrato)

    return ResultadoVenda(id_contrato, situacao, desc, alc, pessoa, novo)


def pode_aprovar(con: sqlite3.Connection, usuario: Usuario, contrato: dict) -> tuple[bool, str]:
    if contrato["situacao"] != SIT_PENDENTE:
        return False, "O contrato não está aguardando aprovação."
    if contrato["registrado_por"] == usuario.id_usuario:
        return False, "Quem registrou a venda não pode aprová-la nem reprová-la."
    alc = alcada_pct(con, usuario.perfil, contrato["dt_assinatura"])
    if alc is None:
        return False, "Seu perfil não tem alçada de desconto."
    if not cabe_na_alcada(contrato["desconto_pct"], alc):
        return False, f"Desconto de {contrato['desconto_pct']:.2f}% passa da sua alçada ({alc:g}%)."
    return True, f"Desconto de {contrato['desconto_pct']:.2f}% dentro da sua alçada ({alc:g}%)."


def vendas_pendentes(con: sqlite3.Connection, usuario: Usuario) -> pd.DataFrame:
    df = pd.read_sql_query(
        """SELECT k.id_contrato, k.dt_assinatura, k.registrado_por, ur.nome AS registrado_por_nome,
                  pr.nome AS projeto, k.id_unidade, u.bloco, u.numero, pe.nome AS cliente,
                  u.preco_tabela, k.valor_contrato, k.desconto_pct, k.alcada_aplicada_pct,
                  k.forma_pagamento, k.situacao
           FROM contrato k
           JOIN unidade u USING (id_unidade) JOIN projeto pr USING (id_projeto)
           JOIN pessoa pe USING (id_pessoa) JOIN usuario ur ON ur.id_usuario = k.registrado_por
           WHERE k.situacao = ? ORDER BY k.id_contrato""",
        con, params=(SIT_PENDENTE,))
    if df.empty:
        return df.assign(pode_aprovar=pd.Series(dtype=bool), motivo=pd.Series(dtype=str))
    avaliacao = [pode_aprovar(con, usuario, r) for r in df.to_dict("records")]
    df["pode_aprovar"] = [a[0] for a in avaliacao]
    df["motivo"] = [a[1] for a in avaliacao]
    return df


def _contrato_pendente(con, usuario, id_contrato) -> dict:
    k = _linha(con, "SELECT * FROM contrato WHERE id_contrato = ?", (id_contrato,))
    if k is None:
        raise RegraNegocio(f"Contrato {id_contrato} não existe.")
    ok, motivo = pode_aprovar(con, usuario, k)
    if not ok:
        raise RegraNegocio(motivo)
    return k


def aprovar(con: sqlite3.Connection, usuario: Usuario, id_contrato: int) -> None:
    with transacao(con):
        k = _contrato_pendente(con, usuario, id_contrato)
        dt = hoje().isoformat()
        con.execute("UPDATE contrato SET situacao = ?, aprovado_por = ?, dt_aprovacao = ? "
                    "WHERE id_contrato = ?", (SIT_ATIVO, usuario.id_usuario, dt, id_contrato))
        con.execute("UPDATE unidade SET situacao = ? WHERE id_unidade = ?", (UNID_VENDIDA, k["id_unidade"]))
        auditoria.registrar_evento(
            con, usuario, "aprovacao", "contrato", id_contrato,
            f"Aprovação do contrato {id_contrato} (desconto {k['desconto_pct']:.2f}%)",
            antes={"contrato.situacao": k["situacao"], "unidade.situacao": UNID_RESERVADA},
            depois={"contrato.situacao": SIT_ATIVO, "contrato.aprovado_por": usuario.id_usuario,
                    "contrato.dt_aprovacao": dt, "unidade.situacao": UNID_VENDIDA},
            id_contrato=id_contrato)


def reprovar(con: sqlite3.Connection, usuario: Usuario, id_contrato: int, motivo: str) -> None:
    motivo = (motivo or "").strip()
    if not motivo:
        raise RegraNegocio("Informe o motivo da reprovação.")
    with transacao(con):
        k = _contrato_pendente(con, usuario, id_contrato)
        dt = hoje().isoformat()
        con.execute("UPDATE contrato SET situacao = ?, reprovado_por = ?, dt_reprovacao = ?, "
                    "motivo_reprovacao = ? WHERE id_contrato = ?",
                    (SIT_REPROVADO, usuario.id_usuario, dt, motivo, id_contrato))
        con.execute("UPDATE unidade SET situacao = ? WHERE id_unidade = ?", (UNID_DISPONIVEL, k["id_unidade"]))
        auditoria.registrar_evento(
            con, usuario, "reprovacao", "contrato", id_contrato,
            f"Reprovação do contrato {id_contrato}: {motivo}",
            antes={"contrato.situacao": k["situacao"], "unidade.situacao": UNID_RESERVADA},
            depois={"contrato.situacao": SIT_REPROVADO, "contrato.reprovado_por": usuario.id_usuario,
                    "contrato.dt_reprovacao": dt, "unidade.situacao": UNID_DISPONIVEL},
            id_contrato=id_contrato)


PARCELA_EM_ABERTO = """
    cancelada_em IS NULL AND
    CASE WHEN valor_pago IS NOT NULL THEN valor_pago
         WHEN dt_pagamento IS NOT NULL THEN valor_parcela ELSE 0 END < valor_parcela - 0.005
"""


def contratos_ativos(con: sqlite3.Connection) -> pd.DataFrame:
    return pd.read_sql_query(
        """SELECT c.id_contrato, c.dt_assinatura, pr.nome AS projeto, c.id_unidade, u.bloco, u.numero,
                  pe.nome AS cliente, c.valor_corrigido AS valor_contrato,
                  coalesce(sum(p.saldo), 0) AS saldo_em_aberto,
                  count(CASE WHEN p.saldo > 0 THEN 1 END) AS parcelas_em_aberto
           FROM vw_contrato c
           JOIN unidade u USING (id_unidade) JOIN projeto pr ON pr.id_projeto = c.id_projeto
           JOIN pessoa pe ON pe.id_pessoa = c.id_pessoa
           LEFT JOIN vw_parcela p ON p.id_contrato = c.id_contrato
           WHERE c.situacao_efetiva = 'ativo'
           GROUP BY c.id_contrato ORDER BY c.id_contrato DESC""",
        con)


def distratar(con: sqlite3.Connection, usuario: Usuario, id_contrato: int, data_distrato: str | date,
              motivo: str | None = None) -> dict:
    if not pode(usuario, "distrato"):
        raise RegraNegocio("Seu perfil não pode registrar distratos.")
    dd = _data(data_distrato, "Data do distrato")

    with transacao(con):
        k = _linha(con, "SELECT * FROM vw_contrato WHERE id_contrato = ?", (id_contrato,))
        if k is None:
            raise RegraNegocio(f"Contrato {id_contrato} não existe.")
        if k["situacao_efetiva"] != SIT_ATIVO:
            raise RegraNegocio(f"Só contrato ativo pode ser distratado (situação: {k['situacao_efetiva']}).")
        if dd < k["dt_assinatura"]:
            raise RegraNegocio("A data do distrato não pode ser anterior à assinatura.")

        abertas = con.execute(
            f"SELECT id_parcela, valor_parcela FROM parcela WHERE id_contrato = ? AND {PARCELA_EM_ABERTO}",
            (id_contrato,)).fetchall()
        con.execute(f"UPDATE parcela SET cancelada_em = ? WHERE id_contrato = ? AND {PARCELA_EM_ABERTO}",
                    (dd, id_contrato))
        con.execute("UPDATE contrato SET situacao = ?, dt_distrato = ?, motivo_distrato = ? "
                    "WHERE id_contrato = ?", (SIT_DISTRATADO, dd, (motivo or "").strip() or None, id_contrato))

        # Venda dupla: com outro contrato vigente, a unidade continua vendida.
        restantes = con.execute("SELECT count(*) FROM vw_contrato WHERE id_unidade = ? AND vigente",
                                (k["id_unidade"],)).fetchone()[0]
        sit_unid_antes = con.execute("SELECT situacao FROM unidade WHERE id_unidade = ?",
                                     (k["id_unidade"],)).fetchone()[0]
        sit_unid_depois = UNID_DISPONIVEL if restantes == 0 else sit_unid_antes
        con.execute("UPDATE unidade SET situacao = ? WHERE id_unidade = ?", (sit_unid_depois, k["id_unidade"]))

        resumo = {"parcelas_canceladas": len(abertas),
                  "valor_cancelado": round(sum(r[1] for r in abertas), 2),
                  "unidade_liberada": restantes == 0}
        auditoria.registrar_evento(
            con, usuario, "distrato", "contrato", id_contrato,
            f"Distrato do contrato {id_contrato} em {dd}: {len(abertas)} parcelas em aberto canceladas"
            + ("" if restantes == 0 else "; unidade segue vendida (há outro contrato vigente)"),
            antes={"contrato.situacao": k["situacao"], "contrato.dt_distrato": None,
                   "unidade.situacao": sit_unid_antes},
            depois={"contrato.situacao": SIT_DISTRATADO, "contrato.dt_distrato": dd,
                    "unidade.situacao": sit_unid_depois, **resumo},
            id_contrato=id_contrato)
    return resumo

