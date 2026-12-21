import sqlite3
from dataclasses import dataclass

import pandas as pd


@dataclass(frozen=True)
class Verificacao:
    codigo: str
    titulo: str
    grupo: str
    responsavel: str
    regra: str
    sql: str
    curto: str = ""
    contar: str | None = None  # conta valores distintos desta coluna em vez de linhas

    def contagem(self, df: pd.DataFrame) -> int:
        return int(df[self.contar].nunique()) if self.contar else len(df)


VERIFICACOES: list[Verificacao] = [
    Verificacao(
        "sem_pagamento", "Contratos vigentes que nunca receberam nenhum pagamento", "Ação necessária", "Financeiro",
        "Continuam contando como venda vigente (não há distrato registrado), mas concentram a maior parte do atraso. "
        "Confirmar com o cliente: cobrar, ou registrar o distrato e liberar a unidade.",
        """SELECT c.id_contrato, pr.nome AS projeto, c.id_unidade, pe.nome AS cliente, c.dt_assinatura,
                  c.forma_pagamento, round(sum(p.saldo), 2) AS saldo_em_aberto
           FROM vw_contrato c JOIN vw_parcela p USING (id_contrato)
           JOIN projeto pr ON pr.id_projeto = c.id_projeto JOIN pessoa pe ON pe.id_pessoa = c.id_cliente
           WHERE c.vigente GROUP BY c.id_contrato
           HAVING sum(p.pago_efetivo) = 0 AND max(p.dias_desde_vencimento) > 30
           ORDER BY saldo_em_aberto DESC""", "Sem nenhum pagamento"),
    Verificacao(
        "venda_dupla", "Unidades vendidas duas vezes (dois contratos vigentes)", "Ação necessária", "Jurídico / Comercial",
        "Os dois contratos são mantidos vigentes, porque os dois clientes estão pagando. A unidade fica vendida "
        "e um distrato em um deles não a libera. Precisa de decisão jurídica.",
        """SELECT u.id_unidade, pr.nome AS projeto, u.bloco, u.numero, c.id_contrato, pe.nome AS cliente,
                  c.dt_assinatura, c.valor_corrigido AS valor
           FROM vw_unidade u JOIN projeto pr USING (id_projeto)
           JOIN vw_contrato c ON c.id_unidade = u.id_unidade AND c.vigente
           JOIN pessoa pe ON pe.id_pessoa = c.id_cliente
           WHERE u.venda_dupla ORDER BY u.id_unidade, c.id_contrato""", "Unidades vendidas 2 vezes", "id_unidade"),
    Verificacao(
        "reservada_sem_contrato", "Unidades reservadas sem nenhum contrato", "Ação necessária", "Comercial",
        "Ficam bloqueadas para venda, como estão. O comercial precisa confirmar se a reserva ainda vale ou liberar a unidade.",
        """SELECT u.id_unidade, pr.nome AS projeto, u.bloco, u.numero, u.tipologia, u.preco_tabela
           FROM vw_unidade u JOIN projeto pr USING (id_projeto)
           WHERE u.situacao_norm = 'reservada' AND NOT EXISTS (SELECT 1 FROM contrato k WHERE k.id_unidade = u.id_unidade)
           ORDER BY pr.nome, u.id_unidade""", "Reservas sem contrato"),
    Verificacao(
        "alcada", "Contratos com desconto fora da política sem aprovação válida", "Ação necessária", "Diretoria",
        "Ver a tela Alçada. Desde a nova aplicação, uma venda acima da alçada não fica ativa sem aprovação.",
        """SELECT id_contrato, dt_assinatura, round(desconto_pct, 2) AS desconto_pct, alcada_registrador, status_alcada,
                  round(valor_fora_politica, 2) AS valor_fora_politica
           FROM vw_alcada WHERE status_alcada NOT IN ('dentro da alçada', 'aprovação válida')
           ORDER BY valor_fora_politica DESC""", "Descontos fora da política"),
    Verificacao(
        "ativo_com_distrato", "Contrato marcado como ativo, mas com data de distrato", "Tratado automaticamente", "–",
        "Considerado distratado: nesses contratos os pagamentos param na data do distrato.",
        """SELECT id_contrato, situacao, dt_assinatura, dt_distrato,
                  (SELECT max(dt_pagamento) FROM parcela p WHERE p.id_contrato = k.id_contrato) AS ultimo_pagamento
           FROM contrato k WHERE lower(trim(situacao)) = 'ativo' AND dt_distrato IS NOT NULL ORDER BY id_contrato"""),
    Verificacao(
        "distrato_sem_data", "Contrato distratado sem data de distrato", "Tratado automaticamente", "–",
        "Considerado distratado, com data desconhecida.",
        """SELECT id_contrato, situacao, dt_assinatura,
                  (SELECT max(dt_pagamento) FROM parcela p WHERE p.id_contrato = k.id_contrato) AS ultimo_pagamento
           FROM contrato k WHERE lower(trim(situacao)) IN ('distratado', 'distrato') AND dt_distrato IS NULL
           ORDER BY id_contrato"""),
    Verificacao(
        "disponivel_com_contrato", "Unidade \"disponível\" com contrato vigente", "Tratado automaticamente", "–",
        "Considerada vendida: o contrato vale mais que o campo da unidade. Não pode ser vendida de novo.",
        """SELECT u.id_unidade, pr.nome AS projeto, u.situacao AS situacao_na_base, u.situacao_efetiva
           FROM vw_unidade u JOIN projeto pr USING (id_projeto)
           WHERE u.situacao_norm = 'disponivel' AND u.situacao_efetiva = 'vendida' ORDER BY u.id_unidade"""),
    Verificacao(
        "vendida_sem_contrato", "Unidade \"vendida\" sem contrato vigente", "Tratado automaticamente", "–",
        "Considerada disponível: o único contrato foi distratado.",
        """SELECT u.id_unidade, pr.nome AS projeto, u.situacao AS situacao_na_base, u.situacao_efetiva
           FROM vw_unidade u JOIN projeto pr USING (id_projeto)
           WHERE u.situacao_norm = 'vendida' AND u.situacao_efetiva = 'disponivel' ORDER BY u.id_unidade"""),
    Verificacao(
        "valor_10x", "Valor do contrato digitado 10 vezes maior", "Tratado automaticamente", "–",
        "Usada a soma das parcelas, compatível com o preço de tabela.",
        """SELECT id_contrato, preco_tabela, valor_contrato AS valor_na_base, valor_corrigido
           FROM vw_contrato WHERE valor_corrigido <> valor_contrato ORDER BY id_contrato"""),
    Verificacao(
        "parcela_duplicada", "Parcelas duplicadas (mesmo contrato, tipo e número)", "Tratado automaticamente", "–",
        "Conta só a de menor id. Sem as duplicatas, a soma das parcelas bate com o valor de todos os contratos.",
        """SELECT p.id_parcela, p.id_contrato, p.tipo, p.numero, p.dt_vencimento, p.valor_parcela
           FROM parcela p WHERE p.id_parcela NOT IN (SELECT id_parcela FROM vw_parcela_unica) ORDER BY p.id_contrato"""),
    Verificacao(
        "pagamento_parcial", "Parcelas pagas parcialmente", "Tratado automaticamente", "–",
        "A diferença continua em aberto e entra no atraso pelo vencimento original.",
        """SELECT id_parcela, id_contrato, dt_vencimento, valor_parcela, valor_pago,
                  round(valor_parcela - valor_pago, 2) AS diferenca
           FROM parcela WHERE valor_pago < valor_parcela - 0.005 ORDER BY id_contrato"""),
    Verificacao(
        "pagamento_incompleto", "Pagamento com data e sem valor, ou com valor e sem data", "Tratado automaticamente", "–",
        "Considerada paga: há registro do pagamento, só faltou um dos campos na migração.",
        """SELECT id_parcela, id_contrato, dt_vencimento, valor_parcela, dt_pagamento, valor_pago
           FROM parcela WHERE (dt_pagamento IS NULL) <> (valor_pago IS NULL) ORDER BY id_contrato"""),
    Verificacao(
        "cadastro_duplicado", "Cadastros de clientes duplicados", "Tratado automaticamente", "–",
        "Ligados ao cadastro mais antigo (mesmo CPF, ou sem CPF com mesmo nome e telefone). Nada é apagado.",
        """SELECT pc.id_pessoa, p.nome, p.cpf, pc.id_canonico, pc.regra_fusao
           FROM pessoa_canonica pc JOIN pessoa p USING (id_pessoa) WHERE pc.id_pessoa <> pc.id_canonico ORDER BY p.nome"""),
    Verificacao(
        "status_grafias", "Mesma situação escrita de formas diferentes", "Tratado automaticamente", "–",
        "Padronizada na leitura dos dados (ex.: 'Ativo', 'Ativo ', 'ATIVO' e 'ativo' viram ativo).",
        """SELECT 'unidade' AS tabela, situacao AS valor_na_base, count(*) AS registros FROM unidade GROUP BY situacao
           UNION ALL
           SELECT 'contrato', situacao, count(*) FROM contrato GROUP BY situacao ORDER BY 1, 2"""),
    Verificacao(
        "sem_corretor", "Contratos sem corretor", "Tratado automaticamente", "–",
        "Aparecem como \"(sem corretor)\" nas análises por corretor.",
        """SELECT id_contrato, dt_assinatura, situacao FROM contrato WHERE id_corretor IS NULL ORDER BY id_contrato"""),
]


def executar(con: sqlite3.Connection) -> list[tuple[Verificacao, pd.DataFrame]]:
    return [(v, pd.read_sql_query(v.sql, con)) for v in VERIFICACOES]
