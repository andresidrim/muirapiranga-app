import streamlit as st

from app.core import vendas
from app.core.vendas import RegraNegocio
from app.ui.componentes import aviso_pendente, avisar_e_recarregar, brl, con, exigir, pct, regras, usuario

exigir("registrar_venda")
u, c = usuario(), con()

st.title("Registrar venda")
aviso_pendente()
regras("""
- Só aparecem unidades **disponíveis de fato**: a situação considera os contratos, não só o campo da unidade
  (unidade marcada como disponível mas com contrato vigente não pode ser vendida).
- **Desconto** = (preço de tabela − valor do contrato) ÷ preço de tabela.
- A **alçada** é a do seu perfil na política de desconto **vigente na data da venda**.
- Dentro da alçada: contrato **ativo** e unidade **vendida**. Acima: contrato **aguardando aprovação**
  e unidade **reservada** até alguém com alçada suficiente decidir. Você não pode aprovar a própria venda.
- Cliente novo com CPF já cadastrado: o sistema usa o cadastro existente em vez de criar um duplicado.
""")

disp = vendas.unidades_disponiveis(c)
if disp.empty:
    st.info("Nenhuma unidade disponível.")
    st.stop()

st.subheader("1. Unidade")
col1, col2 = st.columns([1, 2])
projeto = col1.selectbox("Projeto", sorted(disp["projeto"].unique()))
do_projeto = disp[disp["projeto"] == projeto]
rotulos = {
    r.id_unidade: f"{r.bloco} · {r.numero} · {r.tipologia} · {r.area_m2:g} m² · {brl(r.preco_tabela)}  (id {r.id_unidade})"
    for r in do_projeto.itertuples()
}
id_unidade = col2.selectbox("Unidade", list(rotulos), format_func=rotulos.get)
preco = float(do_projeto.loc[do_projeto["id_unidade"] == id_unidade, "preco_tabela"].iloc[0])

st.subheader("2. Cliente")
modo = st.radio("Cliente", ["Cliente existente", "Cliente novo"], horizontal=True, label_visibility="collapsed")
id_pessoa, novo_cliente = None, None
if modo == "Cliente existente":
    termo = st.text_input("Buscar por nome ou CPF", placeholder="Ex.: Maria Silva ou 001.599")
    if termo.strip():
        achados = vendas.buscar_clientes(c, termo)
        if achados.empty:
            st.warning("Nenhum cliente encontrado. Use a opção **Cliente novo**.")
        else:
            opcoes = {r.id_pessoa: f"{r.nome} · CPF {r.cpf or 'não informado'} · {r.cidade or ''}/{r.uf or ''}"
                      for r in achados.itertuples()}
            id_pessoa = st.selectbox("Cliente encontrado", list(opcoes), format_func=opcoes.get)
else:
    a, b = st.columns(2)
    novo_cliente = {
        "nome": a.text_input("Nome completo"),
        "cpf": b.text_input("CPF"),
        "telefone": a.text_input("Telefone", placeholder="(91) 98888-7777"),
        "origem": b.selectbox("Origem", ["Plantão", "Site", "Instagram", "Indicação", "Feirão",
                                         "Imobiliária parceira"]),
        "cidade": a.text_input("Cidade"),
        "uf": b.text_input("UF", max_chars=2),
    }

st.subheader("3. Condições")
a, b, d = st.columns(3)
valor = a.number_input("Valor do contrato (R$)", min_value=0.0, value=round(preco, 2), step=1000.0, format="%.2f")
data_venda = b.date_input("Data da venda", value=vendas.hoje(), max_value=vendas.hoje(), format="DD/MM/YYYY")
forma = d.selectbox("Forma de pagamento", vendas.FORMAS_PAGAMENTO)
corretores = vendas.corretores_ativos(c)
op_corr = {None: "Sem corretor"} | {r.id_corretor: f"{r.nome} ({r.imobiliaria})" for r in corretores.itertuples()}
id_corretor = st.selectbox("Corretor", list(op_corr), format_func=op_corr.get)

try:
    sim = vendas.simular(c, u, id_unidade, valor, data_venda)
except RegraNegocio as e:
    st.error(str(e))
    st.stop()

m1, m2, m3, m4 = st.columns(4)
m1.metric("Preço de tabela", brl(sim.preco_tabela))
m2.metric("Desconto", pct(sim.desconto_pct), brl(sim.desconto_valor), delta_color="off")
m3.metric("Sua alçada nesta data", "sem alçada" if sim.alcada_pct is None else pct(sim.alcada_pct, 0))
if sim.precisa_aprovacao:
    m4.warning("Acima da alçada: a venda vai para **aprovação** e a unidade fica **reservada**.")
else:
    m4.success("Dentro da alçada: o contrato nasce **ativo**.")

cliente_ok = id_pessoa is not None or (novo_cliente and novo_cliente["nome"].strip())
if st.button("Confirmar venda", type="primary", disabled=not cliente_ok):
    try:
        r = vendas.registrar_venda(c, u, id_unidade, valor, forma, data_venda,
                                   id_pessoa=id_pessoa, novo_cliente=novo_cliente, id_corretor=id_corretor)
    except RegraNegocio as e:
        st.error(str(e))
    else:
        extra = " (o CPF já existia: usamos o cadastro existente)" if novo_cliente and not r.cliente_novo else ""
        if r.precisa_aprovacao:
            avisar_e_recarregar("warning", f"Contrato {r.id_contrato} registrado e **aguardando aprovação**. "
                                           f"A unidade {id_unidade} está reservada.{extra}")
        avisar_e_recarregar("success", f"Contrato {r.id_contrato} registrado e **ativo**. "
                                       f"A unidade {id_unidade} está vendida.{extra}")
