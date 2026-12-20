import pytest

from app.core import auditoria, vendas
from app.core.auth import LoginInvalido, autenticar
from app.core.vendas import RegraNegocio

HOJE = vendas.hoje().isoformat()


def sit_unidade(con, id_unidade):
    return con.execute("SELECT situacao_efetiva FROM vw_unidade WHERE id_unidade = ?",
                       (id_unidade,)).fetchone()[0]


def vender(con, usuario, unidade, desconto, cliente, data=HOJE):
    id_u, preco = unidade
    return vendas.registrar_venda(con, usuario, id_u, preco * (1 - desconto / 100), "À vista",
                                  data, id_pessoa=cliente)


def test_login_ok(con):
    u = autenticar(con, "carla.menezes@muirapiranga-case.com.br", "muirapiranga2026")
    assert u.perfil == "comercial"


def test_login_senha_errada(con):
    with pytest.raises(LoginInvalido):
        autenticar(con, "carla.menezes@muirapiranga-case.com.br", "errada")


def test_usuario_inativo_nao_entra(con):
    with pytest.raises(LoginInvalido, match="inativo"):
        autenticar(con, "davi.lessa@muirapiranga-case.com.br", "muirapiranga2026")


def test_venda_dentro_da_alcada_fica_ativa(con, carla, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 2, cliente)
    assert r.situacao == vendas.SIT_ATIVO
    assert sit_unidade(con, unidade_livre[0]) == "vendida"
    assert con.execute("SELECT vigente FROM vw_contrato WHERE id_contrato = ?", (r.id_contrato,)).fetchone()[0] == 1


def test_venda_acima_da_alcada_fica_pendente_e_reserva(con, carla, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    assert r.situacao == vendas.SIT_PENDENTE
    assert sit_unidade(con, unidade_livre[0]) == "reservada"


def test_unidade_reservada_nao_pode_ser_vendida(con, carla, rui, unidade_livre, cliente):
    vender(con, carla, unidade_livre, 5, cliente)
    with pytest.raises(RegraNegocio, match="não está disponível"):
        vender(con, rui, unidade_livre, 1, cliente)


def test_unidade_vendida_nao_pode_ser_vendida_de_novo(con, carla, rui, unidade_livre, cliente):
    vender(con, carla, unidade_livre, 1, cliente)
    with pytest.raises(RegraNegocio, match="não está disponível"):
        vender(con, rui, unidade_livre, 1, cliente)


@pytest.mark.parametrize("filtro", [
    "situacao_norm = 'permuta'",
    "situacao_norm = 'reservada'",
    "situacao_norm = 'disponivel' AND situacao_efetiva = 'vendida'",  # contrato vigente na unidade
])
def test_unidades_bloqueadas(con, carla, cliente, filtro):
    r = con.execute(f"SELECT id_unidade, preco_tabela FROM vw_unidade WHERE {filtro} LIMIT 1").fetchone()
    with pytest.raises(RegraNegocio, match="não está disponível"):
        vender(con, carla, (r[0], r[1]), 0, cliente)


def test_alcada_e_a_da_data_da_venda(con, carla, unidade_livre, cliente):
    # 4%: acima dos 3% de hoje, dentro dos 5% vigentes em 2025-06-01.
    r = vender(con, carla, unidade_livre, 4, cliente, data="2025-06-01")
    assert r.situacao == vendas.SIT_ATIVO and r.alcada_pct == 5.0


def test_venda_no_futuro_e_recusada(con, carla, unidade_livre, cliente):
    with pytest.raises(RegraNegocio, match="futuro"):
        vender(con, carla, unidade_livre, 1, cliente, data="2099-01-01")


def test_financeiro_nao_registra_venda(con, bia, unidade_livre, cliente):
    with pytest.raises(RegraNegocio, match="não pode registrar"):
        vender(con, bia, unidade_livre, 0, cliente)


def test_quem_registrou_nao_aprova(con, carla, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    with pytest.raises(RegraNegocio, match="Quem registrou"):
        vendas.aprovar(con, carla, r.id_contrato)


def test_aprovador_sem_alcada_suficiente(con, carla, rui, bia, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    with pytest.raises(RegraNegocio, match="passa da sua alçada"):
        vendas.aprovar(con, rui, r.id_contrato)
    with pytest.raises(RegraNegocio, match="não tem alçada"):
        vendas.aprovar(con, bia, r.id_contrato)


def test_gerente_aprova_e_unidade_fica_vendida(con, carla, lia, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    vendas.aprovar(con, lia, r.id_contrato)
    k = con.execute("SELECT situacao, aprovado_por FROM contrato WHERE id_contrato = ?", (r.id_contrato,)).fetchone()
    assert tuple(k) == (vendas.SIT_ATIVO, lia.id_usuario)
    assert sit_unidade(con, unidade_livre[0]) == "vendida"
    st = con.execute("SELECT status_alcada FROM vw_alcada WHERE id_contrato = ?", (r.id_contrato,)).fetchone()[0]
    assert st == "aprovação válida"


def test_desconto_acima_da_gerente_so_diretoria_aprova(con, lia, carla, otavio, unidade_livre, cliente):
    r = vender(con, lia, unidade_livre, 9, cliente)
    assert r.situacao == vendas.SIT_PENDENTE
    assert not vendas.pode_aprovar(con, carla, dict(
        con.execute("SELECT * FROM contrato WHERE id_contrato = ?", (r.id_contrato,)).fetchone()))[0]
    vendas.aprovar(con, otavio, r.id_contrato)
    assert sit_unidade(con, unidade_livre[0]) == "vendida"


def test_fila_mostra_quem_pode_aprovar(con, carla, lia, unidade_livre, cliente):
    vender(con, carla, unidade_livre, 5, cliente)
    assert vendas.vendas_pendentes(con, lia)["pode_aprovar"].tolist() == [True]
    assert vendas.vendas_pendentes(con, carla)["pode_aprovar"].tolist() == [False]


def test_reprovacao_libera_unidade(con, carla, rui, lia, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    with pytest.raises(RegraNegocio, match="motivo"):
        vendas.reprovar(con, lia, r.id_contrato, "  ")
    vendas.reprovar(con, lia, r.id_contrato, "Desconto acima do praticado no projeto")
    assert sit_unidade(con, unidade_livre[0]) == "disponivel"
    vender(con, rui, unidade_livre, 1, cliente)


def test_nao_aprova_duas_vezes(con, carla, lia, otavio, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    vendas.aprovar(con, lia, r.id_contrato)
    with pytest.raises(RegraNegocio, match="não está aguardando"):
        vendas.aprovar(con, otavio, r.id_contrato)


def _contrato_ativo_com_parcelas_abertas(con):
    return con.execute(
        """SELECT c.id_contrato, c.id_unidade FROM vw_contrato c JOIN vw_unidade u USING (id_unidade)
           WHERE c.situacao_efetiva = 'ativo' AND NOT u.venda_dupla
             AND EXISTS (SELECT 1 FROM vw_parcela p WHERE p.id_contrato = c.id_contrato AND p.saldo > 0)
           ORDER BY c.id_contrato LIMIT 1""").fetchone()


def test_distrato_cancela_parcelas_e_libera_unidade(con, lia):
    id_c, id_u = _contrato_ativo_com_parcelas_abertas(con)
    abertas = con.execute("SELECT count(*) FROM vw_parcela WHERE id_contrato = ? AND saldo > 0", (id_c,)).fetchone()[0]
    total = con.execute("SELECT count(*) FROM parcela WHERE id_contrato = ?", (id_c,)).fetchone()[0]

    resumo = vendas.distratar(con, lia, id_c, HOJE, "Pedido do cliente")

    assert resumo["parcelas_canceladas"] >= abertas > 0
    assert con.execute("SELECT count(*) FROM vw_parcela WHERE id_contrato = ? AND saldo > 0", (id_c,)).fetchone()[0] == 0
    assert con.execute("SELECT count(*) FROM parcela WHERE id_contrato = ?", (id_c,)).fetchone()[0] == total
    assert sit_unidade(con, id_u) == "disponivel"


def test_distrato_so_de_contrato_ativo(con, lia):
    quitado = con.execute("SELECT id_contrato FROM vw_contrato WHERE situacao_efetiva = 'quitado' LIMIT 1").fetchone()[0]
    with pytest.raises(RegraNegocio, match="Só contrato ativo"):
        vendas.distratar(con, lia, quitado, HOJE)


def test_distrato_antes_da_assinatura_e_recusado(con, lia):
    id_c, _ = _contrato_ativo_com_parcelas_abertas(con)
    with pytest.raises(RegraNegocio, match="anterior à assinatura"):
        vendas.distratar(con, lia, id_c, "2000-01-01")


def test_comercial_nao_faz_distrato(con, carla):
    id_c, _ = _contrato_ativo_com_parcelas_abertas(con)
    with pytest.raises(RegraNegocio, match="não pode registrar distratos"):
        vendas.distratar(con, carla, id_c, HOJE)


def test_distrato_em_venda_dupla_mantem_unidade_vendida(con, lia):
    id_u = con.execute("SELECT id_unidade FROM vw_unidade WHERE venda_dupla LIMIT 1").fetchone()[0]
    id_c = con.execute("SELECT max(id_contrato) FROM vw_contrato WHERE id_unidade = ? AND vigente", (id_u,)).fetchone()[0]
    resumo = vendas.distratar(con, lia, id_c, HOJE)
    assert resumo["unidade_liberada"] is False
    assert sit_unidade(con, id_u) == "vendida"


def test_cliente_novo_com_cpf_existente_reaproveita_cadastro(con, carla, unidade_livre):
    id_canon, cpf = con.execute("SELECT id_canonico, cpf_norm FROM pessoa_canonica "
                                "WHERE regra_fusao = 'cpf' LIMIT 1").fetchone()
    antes = con.execute("SELECT count(*) FROM pessoa").fetchone()[0]
    r = vendas.registrar_venda(con, carla, unidade_livre[0], unidade_livre[1], "À vista", HOJE,
                               novo_cliente={"nome": "Outro Nome", "cpf": cpf, "telefone": "(91) 99999-0000"})
    assert r.id_pessoa == id_canon and not r.cliente_novo
    assert con.execute("SELECT count(*) FROM pessoa").fetchone()[0] == antes


def test_cliente_novo_entra_na_deduplicacao(con, carla, unidade_livre):
    r = vendas.registrar_venda(con, carla, unidade_livre[0], unidade_livre[1], "À vista", HOJE,
                               novo_cliente={"nome": "Maria Teste da Silva", "cpf": "123.456.789-00",
                                             "telefone": "(91) 98888-7777", "cidade": "Belém", "uf": "pa"})
    assert r.cliente_novo
    assert con.execute("SELECT id_cliente FROM vw_contrato WHERE id_contrato = ?",
                       (r.id_contrato,)).fetchone()[0] == r.id_pessoa


def test_cliente_duplicado_aponta_para_canonico(con, carla, unidade_livre):
    dup, canon = con.execute("SELECT id_pessoa, id_canonico FROM pessoa_canonica "
                             "WHERE id_pessoa <> id_canonico LIMIT 1").fetchone()
    r = vendas.registrar_venda(con, carla, unidade_livre[0], unidade_livre[1], "À vista", HOJE, id_pessoa=dup)
    assert r.id_pessoa == canon


def test_cada_acao_fica_no_historico(con, carla, lia, unidade_livre, cliente):
    r = vender(con, carla, unidade_livre, 5, cliente)
    vendas.aprovar(con, lia, r.id_contrato)
    vendas.distratar(con, lia, r.id_contrato, HOJE)
    h = auditoria.consultar(con, id_contrato=r.id_contrato)
    assert sorted(h["acao"]) == ["aprovacao", "distrato", "venda"]
    assert set(h["usuario"]) == {carla.nome, lia.nome}


def test_falha_nao_grava_nada(con, carla, unidade_livre):
    antes = [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("contrato", "pessoa", "auditoria")]
    with pytest.raises(RegraNegocio):  # telefone inválido, já dentro da transação
        vendas.registrar_venda(con, carla, unidade_livre[0], unidade_livre[1], "À vista", HOJE,
                               novo_cliente={"nome": "Fulano de Tal", "cpf": "987.654.321-00", "telefone": "123"})
    depois = [con.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("contrato", "pessoa", "auditoria")]
    assert antes == depois
    assert sit_unidade(con, unidade_livre[0]) == "disponivel"
