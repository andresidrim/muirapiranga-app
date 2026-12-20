import pytest


def um(con, sql):
    return tuple(con.execute(sql).fetchone())


def test_clientes(con):
    assert um(con, "SELECT count(DISTINCT id_canonico), count(*) FROM pessoa_canonica") == (1522, 1587)
    com = um(con, "SELECT count(*), sum(n > 1) FROM (SELECT id_cliente, count(DISTINCT id_unidade) n "
                  "FROM vw_contrato WHERE vigente GROUP BY id_cliente)")
    sem = um(con, "SELECT count(*), sum(n > 1) FROM (SELECT id_pessoa, count(DISTINCT id_unidade) n "
                  "FROM vw_contrato WHERE vigente GROUP BY id_pessoa)")
    assert com == (1314, 79)
    assert sem == (1362, 41)


def test_inadimplencia(con):
    carteira, atraso, clientes = um(con, """
        SELECT sum(saldo), sum(CASE WHEN dias_desde_vencimento > 30 THEN saldo END),
               count(DISTINCT CASE WHEN dias_desde_vencimento > 30 AND saldo > 0 THEN id_cliente END)
        FROM vw_parcela WHERE vigente""")
    assert carteira == pytest.approx(399_935_644.20, abs=0.01)
    assert atraso == pytest.approx(12_373_031.36, abs=0.01)
    assert clientes == 139


def test_alcada(con):
    n, valor = um(con, "SELECT count(*), sum(valor_fora_politica) FROM vw_alcada "
                       "WHERE status_alcada NOT IN ('dentro da alçada', 'aprovação válida')")
    assert n == 31
    assert valor == pytest.approx(533_626.58, abs=0.01)


def test_contratos_vigentes_e_vendas_duplas(con):
    assert um(con, "SELECT sum(vigente) FROM vw_contrato") == (1405,)
    assert um(con, "SELECT sum(venda_dupla) FROM vw_unidade") == (6,)
