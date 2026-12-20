import pytest

from app.core import analytics as a
from app.core import qualidade


def test_inadimplencia(con):
    r = a.inadimplencia_resumo(con)
    assert r["atraso_30"] == pytest.approx(12_373_031.36, abs=0.01)
    assert r["clientes"] == 139
    proj = a.inadimplencia_por_projeto(con)
    assert len(proj) == 14
    assert proj["atraso_30"].sum() == pytest.approx(r["atraso_30"], abs=0.01)
    assert proj.iloc[0]["projeto"] == "Residencial Mirabel"
    assert a.inadimplencia_por_faixa(con)["valor"].sum() == pytest.approx(r["atraso_30"], abs=0.01)
    assert a.inadimplencia_sem_tratamento(con)["clientes"] == 207


def test_contratos_sem_pagamento(con):
    s = a.contratos_sem_pagamento(con)
    assert len(s) == 34
    assert s["valor_atraso"].sum() == pytest.approx(8_417_188.84, abs=0.01)


def test_clientes(con):
    comp = a.clientes_comparativo(con).set_index("metrica")
    assert comp.loc["Clientes compradores distintos"].tolist()[:2] == [1362, 1314]
    assert comp.loc["Compraram mais de uma unidade"].tolist()[:2] == [41, 79]
    assert len(a.clientes_duplicados(con)) == 65
    assert len(a.homonimos(con)) == 22


def test_alcada(con):
    r = a.alcada_resumo(con)
    assert r["contratos"] == 31
    assert r["valor_fora"] == pytest.approx(533_626.58, abs=0.01)
    assert a.alcada_agrupado(con, "projeto")["contratos"].sum() == 31
    assert a.alcada_com_politica_atual(con) > 31


def test_painel_qualidade(con):
    contagem = {v.codigo: v.contagem(df) for v, df in qualidade.executar(con)}
    assert contagem["sem_pagamento"] == 34
    assert contagem["venda_dupla"] == 6
    assert contagem["reservada_sem_contrato"] == 55
    assert contagem["ativo_com_distrato"] == 12
    assert contagem["distrato_sem_data"] == 7
    assert contagem["valor_10x"] == 3
    assert contagem["parcela_duplicada"] == 15
    assert contagem["cadastro_duplicado"] == 65
