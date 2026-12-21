import sqlite3

import pandas as pd

DATA_REF = "30/11/2026"


def _df(con: sqlite3.Connection, sql: str, params=()) -> pd.DataFrame:
    return pd.read_sql_query(sql, con, params=params).round(2)


def _um(con: sqlite3.Connection, sql: str, params=()) -> dict:
    return dict(con.execute(sql, params).fetchone())


REGRAS_INADIMPLENCIA = f"""
- **Data de referência:** {DATA_REF}. **Em atraso há mais de 30 dias** = parcela com vencimento até 30/10/2026 e saldo em aberto.
- **Carteira em aberto** = soma dos saldos de todas as parcelas (vencidas e a vencer) dos contratos **vigentes**.
- **Contrato vigente** = ativo ou quitado e sem data de distrato. Contrato marcado como "Ativo" mas com data de
  distrato preenchida conta como distratado: nos 12 casos os pagamentos param nessa data.
- **Pagamento parcial:** a diferença continua em aberto. Parcela com data de pagamento mas sem valor, ou com valor
  mas sem data, conta como paga.
- **Parcelas duplicadas** (15, mesmo contrato, tipo e número) contam uma vez só. Parcelas canceladas por distrato saem da carteira.
- **Clientes** contados depois da deduplicação de cadastros.
"""


def inadimplencia_resumo(con) -> dict:
    return _um(con, """
        SELECT sum(saldo) AS carteira,
               sum(CASE WHEN dias_desde_vencimento > 30 THEN saldo END) AS atraso_30,
               sum(CASE WHEN dias_desde_vencimento > 0 THEN saldo END) AS vencido,
               count(DISTINCT CASE WHEN dias_desde_vencimento > 30 AND saldo > 0 THEN id_cliente END) AS clientes,
               count(DISTINCT CASE WHEN dias_desde_vencimento > 30 AND saldo > 0 THEN id_contrato END) AS contratos
        FROM vw_parcela WHERE vigente""")


def inadimplencia_por_projeto(con) -> pd.DataFrame:
    df = _df(con, """
        SELECT pr.nome AS projeto, pr.fase,
               sum(p.saldo) AS carteira,
               coalesce(sum(CASE WHEN p.dias_desde_vencimento > 30 THEN p.saldo END), 0) AS atraso_30,
               count(DISTINCT CASE WHEN p.dias_desde_vencimento > 30 AND p.saldo > 0 THEN p.id_cliente END) AS clientes
        FROM vw_parcela p JOIN projeto pr USING (id_projeto)
        WHERE p.vigente GROUP BY pr.id_projeto ORDER BY atraso_30 DESC""")
    df["pct_carteira"] = df["atraso_30"] / df["carteira"] * 100
    return df


def inadimplencia_por_faixa(con) -> pd.DataFrame:
    return _df(con, """
        SELECT CASE WHEN dias_desde_vencimento <= 60 THEN '31 a 60 dias'
                    WHEN dias_desde_vencimento <= 90 THEN '61 a 90 dias'
                    WHEN dias_desde_vencimento <= 180 THEN '91 a 180 dias'
                    WHEN dias_desde_vencimento <= 365 THEN '181 a 365 dias'
                    ELSE 'Mais de 1 ano' END AS faixa,
               min(dias_desde_vencimento) AS ordem, sum(saldo) AS valor, count(*) AS parcelas
        FROM vw_parcela WHERE vigente AND dias_desde_vencimento > 30 AND saldo > 0
        GROUP BY 1 ORDER BY ordem""").drop(columns="ordem")


def inadimplencia_por_tipo(con) -> pd.DataFrame:
    return _df(con, """
        SELECT tipo, sum(saldo) AS valor, count(*) AS parcelas, count(DISTINCT id_contrato) AS contratos
        FROM vw_parcela WHERE vigente AND dias_desde_vencimento > 30 AND saldo > 0
        GROUP BY tipo ORDER BY valor DESC""")


def inadimplencia_sem_tratamento(con) -> dict:
    """Base crua: todos os contratos, parcela sem data de pagamento, duplicadas incluídas."""
    return _um(con, """
        SELECT sum(p.valor_parcela) AS atraso_30, count(DISTINCT k.id_pessoa) AS clientes
        FROM parcela p JOIN contrato k USING (id_contrato)
        WHERE p.dt_pagamento IS NULL AND p.dt_vencimento < '2026-10-31' AND p.cancelada_em IS NULL""")


def inadimplencia_detalhe(con, projeto: str | None = None) -> pd.DataFrame:
    filtro, params = ("AND pr.nome = ?", (projeto,)) if projeto else ("", ())
    return _df(con, f"""
        SELECT c.id_contrato, pr.nome AS projeto, pe.nome AS cliente, pe.telefone, c.forma_pagamento,
               count(*) AS parcelas_atrasadas, sum(p.saldo) AS valor_atraso,
               max(p.dias_desde_vencimento) AS maior_atraso_dias,
               (SELECT count(*) FROM vw_parcela x WHERE x.id_contrato = c.id_contrato AND x.pago_efetivo > 0) AS parcelas_pagas
        FROM vw_parcela p
        JOIN vw_contrato c USING (id_contrato)
        JOIN projeto pr ON pr.id_projeto = c.id_projeto
        JOIN pessoa pe ON pe.id_pessoa = c.id_cliente
        WHERE p.vigente AND p.dias_desde_vencimento > 30 AND p.saldo > 0 {filtro}
        GROUP BY c.id_contrato ORDER BY valor_atraso DESC""", params)


def contratos_sem_pagamento(con) -> pd.DataFrame:
    return _df(con, """
        SELECT c.id_contrato, pr.nome AS projeto, c.id_unidade, pe.nome AS cliente, c.dt_assinatura,
               c.forma_pagamento, u.nome AS registrado_por, c.valor_corrigido AS valor_contrato,
               sum(CASE WHEN p.dias_desde_vencimento > 30 THEN p.saldo END) AS valor_atraso
        FROM vw_contrato c
        JOIN vw_parcela p USING (id_contrato)
        JOIN projeto pr ON pr.id_projeto = c.id_projeto
        JOIN pessoa pe ON pe.id_pessoa = c.id_cliente
        JOIN usuario u ON u.id_usuario = c.registrado_por
        WHERE c.vigente
        GROUP BY c.id_contrato
        HAVING sum(p.pago_efetivo) = 0 AND max(p.dias_desde_vencimento) > 30
        ORDER BY valor_atraso DESC""")


REGRAS_CLIENTES = """
- **Comprador** = cliente com pelo menos um contrato **vigente** (ativo ou quitado, sem distrato).
  "Mais de uma unidade" = unidades distintas em contratos vigentes.
- **Mesma pessoa** quando: (1) o CPF é igual comparando só os dígitos (`001.599.991-70` = `00159999170`); ou
  (2) o cadastro não tem CPF e o nome (sem acento e sem diferença de maiúsculas) e o telefone são iguais aos de outro cadastro.
- **Homônimos não são fundidos:** mesmo nome com CPFs diferentes são pessoas diferentes.
- O cadastro mais antigo vira o **cadastro principal**. Nenhum cadastro é apagado: os duplicados ficam ligados ao principal.
"""


def clientes_comparativo(con) -> pd.DataFrame:
    def contagem(col: str) -> dict:
        return _um(con, f"""SELECT count(*) AS compradores, sum(n > 1) AS multi
                            FROM (SELECT {col}, count(DISTINCT id_unidade) n FROM vw_contrato
                                  WHERE vigente GROUP BY {col})""")
    sem, com = contagem("id_pessoa"), contagem("id_cliente")
    cad = _um(con, "SELECT count(*) AS sem, count(DISTINCT id_canonico) AS com FROM pessoa_canonica")
    df = pd.DataFrame({
        "metrica": ["Pessoas cadastradas", "Clientes compradores distintos", "Compraram mais de uma unidade"],
        "sem_tratamento": [cad["sem"], sem["compradores"], sem["multi"]],
        "com_tratamento": [cad["com"], com["compradores"], com["multi"]],
    })
    df["diferenca"] = df["com_tratamento"] - df["sem_tratamento"]
    df["variacao_pct"] = df["diferenca"] / df["sem_tratamento"] * 100
    return df


def clientes_duplicados(con) -> pd.DataFrame:
    return _df(con, """
        SELECT pc.id_canonico, can.nome AS nome_canonico, can.cpf AS cpf_canonico,
               pc.id_pessoa AS id_duplicado, dup.nome AS nome_duplicado, dup.cpf AS cpf_duplicado,
               dup.telefone, pc.regra_fusao AS regra,
               (SELECT count(*) FROM contrato k WHERE k.id_pessoa = pc.id_pessoa) AS contratos_no_duplicado,
               (SELECT count(*) FROM contrato k WHERE k.id_pessoa = pc.id_canonico) AS contratos_no_canonico
        FROM pessoa_canonica pc
        JOIN pessoa dup ON dup.id_pessoa = pc.id_pessoa
        JOIN pessoa can ON can.id_pessoa = pc.id_canonico
        WHERE pc.id_pessoa <> pc.id_canonico
        ORDER BY can.nome""")


def clientes_multi(con) -> pd.DataFrame:
    return _df(con, """
        SELECT c.id_cliente, pe.nome AS cliente, pe.cpf,
               count(DISTINCT c.id_unidade) AS unidades,
               count(DISTINCT c.id_pessoa) AS cadastros_usados,
               group_concat(DISTINCT pr.nome) AS projetos,
               sum(c.valor_corrigido) AS valor_total
        FROM vw_contrato c JOIN pessoa pe ON pe.id_pessoa = c.id_cliente
        JOIN projeto pr ON pr.id_projeto = c.id_projeto
        WHERE c.vigente GROUP BY c.id_cliente HAVING unidades > 1
        ORDER BY unidades DESC, valor_total DESC""")


def homonimos(con) -> pd.DataFrame:
    return _df(con, """
        SELECT p.nome, count(DISTINCT pc.cpf_norm) AS cpfs_distintos, group_concat(p.cpf, ' | ') AS cpfs
        FROM pessoa p JOIN pessoa_canonica pc USING (id_pessoa)
        WHERE pc.cpf_norm IS NOT NULL
        GROUP BY lower(p.nome) HAVING cpfs_distintos > 1 ORDER BY p.nome""")


IRREGULAR = "status_alcada NOT IN ('dentro da alçada', 'aprovação válida')"

REGRAS_ALCADA = """
- **Desconto** = (preço de tabela da unidade − valor do contrato) ÷ preço de tabela. Em 3 contratos com valor digitado
  10× maior, usamos a soma das parcelas.
- **Alçada de quem registrou:** política vigente **na data da venda** para o perfil do usuário que registrou
  (comercial 5% até 30/06/2025 e 3% depois; gerente 10% e depois 8%; diretoria 100%).
- **Aprovação válida** = existe aprovador, ele **não** é quem registrou, e a alçada do perfil dele, na data da venda,
  cobre o desconto. O financeiro não tem política de alçada, então não aprova.
- **Fora da política** = desconto acima da alçada de quem registrou e sem aprovação válida.
- **Valor fora da política** = a parte do desconto que passou da alçada (desconto − alçada) × preço de tabela.
  O desconto total concedido nesses contratos também é mostrado.
- Entram todos os contratos assinados, inclusive os depois distratados. Vendas pendentes ou reprovadas não entram.
"""


def alcada_status(con) -> pd.DataFrame:
    return _df(con, """
        SELECT status_alcada AS status, count(*) AS contratos, sum(valor_fora_politica) AS valor_fora_politica
        FROM vw_alcada GROUP BY 1 ORDER BY contratos DESC""")


def alcada_irregulares(con) -> pd.DataFrame:
    return _df(con, f"""
        SELECT a.id_contrato, a.dt_assinatura, pr.nome AS projeto, coalesce(co.nome, '(sem corretor)') AS corretor,
               ur.nome AS registrado_por, a.perfil_registrador, coalesce(ua.nome, '–') AS aprovado_por,
               a.desconto_pct, a.alcada_registrador, a.alcada_aprovador, a.status_alcada,
               a.valor_fora_politica, a.desconto_total_valor, a.situacao_efetiva
        FROM vw_alcada a JOIN projeto pr USING (id_projeto)
        LEFT JOIN corretor co USING (id_corretor)
        JOIN usuario ur ON ur.id_usuario = a.registrado_por
        LEFT JOIN usuario ua ON ua.id_usuario = a.aprovado_por
        WHERE {IRREGULAR} ORDER BY a.valor_fora_politica DESC""")


def alcada_resumo(con) -> dict:
    return _um(con, f"""SELECT count(*) AS contratos, sum(valor_fora_politica) AS valor_fora,
                               sum(desconto_total_valor) AS desconto_total
                        FROM vw_alcada WHERE {IRREGULAR}""")


def alcada_agrupado(con, por: str) -> pd.DataFrame:
    coluna = {"projeto": "pr.nome", "corretor": "coalesce(co.nome, '(sem corretor)')",
              "registrado_por": "ur.nome"}[por]
    return _df(con, f"""
        SELECT {coluna} AS {por}, count(*) AS contratos, sum(a.valor_fora_politica) AS valor_fora_politica,
               sum(a.desconto_total_valor) AS desconto_total
        FROM vw_alcada a JOIN projeto pr USING (id_projeto)
        LEFT JOIN corretor co USING (id_corretor)
        JOIN usuario ur ON ur.id_usuario = a.registrado_por
        WHERE {IRREGULAR} GROUP BY 1 ORDER BY valor_fora_politica DESC""")


def alcada_com_politica_atual(con) -> int:
    """Quantos seriam irregulares usando, por engano, a política de hoje."""
    return con.execute("""
        SELECT count(*) FROM (
          SELECT a.*,
            (SELECT desconto_max_pct FROM politica_desconto pd
              WHERE pd.perfil = a.perfil_registrador AND pd.vigencia_fim IS NULL) AS alc_hoje,
            (SELECT desconto_max_pct FROM politica_desconto pd
              WHERE pd.perfil = a.perfil_aprovador AND pd.vigencia_fim IS NULL) AS alc_apr_hoje
          FROM vw_alcada a)
        WHERE desconto_pct > alc_hoje + 1e-9
          AND NOT (aprovado_por IS NOT NULL AND aprovado_por <> registrado_por
                   AND alc_apr_hoje IS NOT NULL AND alc_apr_hoje + 1e-9 >= desconto_pct)""").fetchone()[0]
