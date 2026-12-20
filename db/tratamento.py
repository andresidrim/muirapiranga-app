"""Deduplicação de clientes (pessoa_canonica) e views vw_* com as regras de tratamento."""
import re
import sqlite3
import sys
import unicodedata

DATA_REF = "2026-11-30"


def norm_cpf(cpf: str | None) -> str | None:
    return re.sub(r"\D", "", cpf or "") or None


def norm_nome(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"\s+", " ", re.sub(r"[^a-z ]", "", s)).strip()


def norm_tel(tel: str | None) -> str:
    return re.sub(r"\D", "", tel or "")


def criar_pessoa_canonica(con: sqlite3.Connection) -> None:
    rows = con.execute("SELECT id_pessoa, nome, cpf, telefone FROM pessoa").fetchall()
    pai = {r[0]: r[0] for r in rows}
    regras: dict[int, str] = {}

    def raiz(x):
        while pai[x] != x:
            pai[x] = pai[pai[x]]
            x = pai[x]
        return x

    def unir(a, b, regra):
        ra, rb = raiz(a), raiz(b)
        if ra != rb:
            pai[max(ra, rb)] = min(ra, rb)  # o mais antigo vira canônico
            regras[a] = regras.get(a, regra)
            regras[b] = regras.get(b, regra)

    info, por_cpf, por_nome_tel = {}, {}, {}
    for id_, nome, cpf, tel in rows:
        info[id_] = (norm_cpf(cpf), norm_nome(nome), norm_tel(tel))
        if info[id_][0]:
            por_cpf.setdefault(info[id_][0], []).append(id_)
        por_nome_tel.setdefault(info[id_][1:], []).append(id_)

    # Mesmo CPF (só dígitos).
    for ids in por_cpf.values():
        for i in ids[1:]:
            unir(ids[0], i, "cpf")
    # Mesmo nome e telefone, se não houver CPFs diferentes no grupo (homônimos não se fundem).
    for ids in por_nome_tel.values():
        cpfs = {info[i][0] for i in ids if info[i][0]}
        if len(ids) > 1 and len(cpfs) <= 1:
            for i in ids[1:]:
                unir(ids[0], i, "nome+telefone")

    con.execute("DROP TABLE IF EXISTS pessoa_canonica")
    con.execute(
        """CREATE TABLE pessoa_canonica (
             id_pessoa   INTEGER PRIMARY KEY REFERENCES pessoa(id_pessoa),
             id_canonico INTEGER NOT NULL REFERENCES pessoa(id_pessoa),
             cpf_norm    TEXT,
             regra_fusao TEXT)"""
    )
    con.execute("CREATE INDEX ix_pessoa_canonica_cpf ON pessoa_canonica(cpf_norm)")
    con.executemany(
        "INSERT INTO pessoa_canonica VALUES (?,?,?,?)",
        [(i, raiz(i), info[i][0], regras.get(i)) for i in pai],
    )


VIEWS = f"""
DROP VIEW IF EXISTS vw_alcada;
DROP VIEW IF EXISTS vw_parcela;
DROP VIEW IF EXISTS vw_unidade;
DROP VIEW IF EXISTS vw_contrato;
DROP VIEW IF EXISTS vw_parcela_unica;

-- Duplicadas (mesmo contrato, tipo e número): fica a de menor id.
CREATE VIEW vw_parcela_unica AS
SELECT p.* FROM parcela p
WHERE p.id_parcela IN (SELECT min(id_parcela) FROM parcela GROUP BY id_contrato, tipo, numero);

-- Vigente = ativo/quitado sem data de distrato (a data prevalece sobre o texto da situação).
CREATE VIEW vw_contrato AS
WITH somas AS (
  SELECT id_contrato, sum(valor_parcela) AS soma_parcelas FROM vw_parcela_unica GROUP BY id_contrato
), base AS (
  SELECT k.*,
    CASE lower(trim(k.situacao))
      WHEN 'distrato' THEN 'distratado'
      ELSE lower(trim(k.situacao)) END AS situacao_norm,
    u.id_projeto, u.preco_tabela, s.soma_parcelas
  FROM contrato k
  JOIN unidade u USING (id_unidade)
  LEFT JOIN somas s USING (id_contrato)
)
SELECT b.*,
  CASE WHEN b.dt_distrato IS NOT NULL THEN 'distratado' ELSE b.situacao_norm END AS situacao_efetiva,
  (b.situacao_norm IN ('ativo','quitado') AND b.dt_distrato IS NULL) AS vigente,
  -- valor digitado 10x maior: usa a soma das parcelas
  CASE WHEN b.valor_contrato > 3 * b.preco_tabela AND b.soma_parcelas IS NOT NULL
       THEN b.soma_parcelas ELSE b.valor_contrato END AS valor_corrigido,
  coalesce(pc.id_canonico, b.id_pessoa) AS id_cliente
FROM base b LEFT JOIN pessoa_canonica pc ON pc.id_pessoa = b.id_pessoa;

-- situacao_efetiva vem dos contratos, não do campo da unidade.
CREATE VIEW vw_unidade AS
WITH k AS (
  SELECT id_unidade,
         sum(vigente) AS n_contratos_vigentes,
         sum(situacao_norm = 'aguardando_aprovacao') AS n_pendentes
  FROM vw_contrato GROUP BY id_unidade
), n AS (
  SELECT u.*,
    CASE
      WHEN lower(u.situacao) LIKE 'vend%'    THEN 'vendida'
      WHEN lower(u.situacao) LIKE 'reserv%'  THEN 'reservada'
      WHEN lower(u.situacao) LIKE 'permut%'  THEN 'permuta'
      WHEN lower(u.situacao) LIKE 'distrat%' THEN 'distratada'
      ELSE 'disponivel' END AS situacao_norm,
    coalesce(k.n_contratos_vigentes, 0) AS n_contratos_vigentes,
    coalesce(k.n_pendentes, 0) AS n_pendentes
  FROM unidade u LEFT JOIN k USING (id_unidade)
)
SELECT n.*,
  CASE
    WHEN n_contratos_vigentes > 0 THEN 'vendida'
    WHEN n_pendentes > 0 THEN 'reservada'
    WHEN situacao_norm IN ('permuta','reservada') THEN situacao_norm
    ELSE 'disponivel' END AS situacao_efetiva,
  (n_contratos_vigentes > 1) AS venda_dupla
FROM n;

CREATE VIEW vw_parcela AS
WITH p AS (
  SELECT pu.*,
    CASE WHEN pu.valor_pago IS NOT NULL THEN pu.valor_pago
         WHEN pu.dt_pagamento IS NOT NULL THEN pu.valor_parcela   -- data sem valor: considerado pago
         ELSE 0 END AS pago_efetivo
  FROM vw_parcela_unica pu
  WHERE pu.cancelada_em IS NULL
)
SELECT p.*,
  c.vigente, c.id_cliente, c.id_projeto,
  max(0, round(p.valor_parcela - p.pago_efetivo, 2)) AS saldo,
  CAST(julianday('{DATA_REF}') - julianday(p.dt_vencimento) AS INTEGER) AS dias_desde_vencimento
FROM p JOIN vw_contrato c USING (id_contrato);

-- Alçada pela política vigente na data da venda.
CREATE VIEW vw_alcada AS
WITH d AS (
  SELECT c.id_contrato, c.id_projeto, c.id_corretor, c.registrado_por, c.aprovado_por,
         c.dt_assinatura, c.preco_tabela, c.valor_corrigido, c.situacao_efetiva,
         (c.preco_tabela - c.valor_corrigido) / c.preco_tabela * 100 AS desconto_pct,
         ur.perfil AS perfil_registrador, ua.perfil AS perfil_aprovador,
         (SELECT desconto_max_pct FROM politica_desconto pd WHERE pd.perfil = ur.perfil
            AND c.dt_assinatura BETWEEN pd.vigencia_inicio AND coalesce(pd.vigencia_fim,'9999-12-31')) AS alcada_registrador,
         (SELECT desconto_max_pct FROM politica_desconto pd WHERE pd.perfil = ua.perfil
            AND c.dt_assinatura BETWEEN pd.vigencia_inicio AND coalesce(pd.vigencia_fim,'9999-12-31')) AS alcada_aprovador
  FROM vw_contrato c
  JOIN usuario ur ON ur.id_usuario = c.registrado_por
  LEFT JOIN usuario ua ON ua.id_usuario = c.aprovado_por
  WHERE c.situacao_norm NOT IN ('aguardando_aprovacao', 'reprovado')
)
SELECT d.*,
  CASE
    WHEN desconto_pct <= coalesce(alcada_registrador, 0) + 1e-9 THEN 'dentro da alçada'
    WHEN aprovado_por IS NULL THEN 'sem aprovação'
    WHEN aprovado_por = registrado_por THEN 'autoaprovação'
    WHEN alcada_aprovador IS NULL THEN 'aprovador sem alçada'
    WHEN alcada_aprovador + 1e-9 < desconto_pct THEN 'aprovador com alçada insuficiente'
    ELSE 'aprovação válida' END AS status_alcada,
  max(0, (desconto_pct - coalesce(alcada_registrador, 0)) / 100 * preco_tabela) AS valor_fora_politica,
  preco_tabela - valor_corrigido AS desconto_total_valor
FROM d;
"""


def aplicar(con: sqlite3.Connection) -> None:
    criar_pessoa_canonica(con)
    con.executescript(VIEWS)
    con.commit()


if __name__ == "__main__":
    c = sqlite3.connect(sys.argv[1] if len(sys.argv) > 1 else "data/app.db")
    aplicar(c)
    c.close()
    print("Tratamento aplicado.")
