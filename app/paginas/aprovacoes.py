import streamlit as st

from app.core import vendas
from app.core.vendas import RegraNegocio
from app.ui.componentes import aviso_pendente, avisar_e_recarregar, brl, con, pct, regras, usuario

u, c = usuario(), con()

st.title("Aprovações")
aviso_pendente()
regras("""
- Aqui ficam as vendas registradas **acima da alçada** de quem registrou. A unidade fica reservada enquanto isso.
- Pode aprovar ou reprovar quem tem alçada (na política vigente **na data da venda**) que cubra o desconto,
  **desde que não tenha registrado a venda**.
- Aprovada: contrato ativo e unidade vendida. Reprovada: a unidade volta a ficar disponível (o motivo é obrigatório).
""")

fila = vendas.vendas_pendentes(c, u)
if fila.empty:
    st.info("Nenhuma venda aguardando aprovação.")
    st.stop()

minhas = fila[fila["pode_aprovar"]]
st.caption(f"{len(fila)} venda(s) aguardando aprovação · {len(minhas)} dentro da sua alçada")

for r in fila.itertuples():
    with st.container(border=True):
        a, b, d = st.columns([2.2, 1.6, 1.4])
        a.markdown(f"**Contrato {r.id_contrato}** · {r.projeto} · {r.bloco} {r.numero} (id {r.id_unidade})  \n"
                   f"Cliente: {r.cliente}  \nRegistrado por {r.registrado_por_nome} em {r.dt_assinatura} · {r.forma_pagamento}")
        b.markdown(f"Tabela: {brl(r.preco_tabela)}  \nContrato: **{brl(r.valor_contrato)}**  \n"
                   f"Desconto: **{pct(r.desconto_pct)}** (alçada de quem registrou: {pct(r.alcada_aplicada_pct, 0)})")
        if not r.pode_aprovar:
            d.caption(r.motivo)
            continue
        motivo = d.text_input("Motivo (obrigatório para reprovar)", key=f"mot_{r.id_contrato}")
        x, y = d.columns(2)
        if x.button("Aprovar", key=f"ap_{r.id_contrato}", type="primary", width="stretch"):
            try:
                vendas.aprovar(c, u, r.id_contrato)
                avisar_e_recarregar("success", f"Contrato {r.id_contrato} aprovado. Unidade {r.id_unidade} vendida.")
            except RegraNegocio as e:
                st.error(str(e))
        if y.button("Reprovar", key=f"rp_{r.id_contrato}", width="stretch"):
            try:
                vendas.reprovar(c, u, r.id_contrato, motivo)
                avisar_e_recarregar("info", f"Contrato {r.id_contrato} reprovado. Unidade {r.id_unidade} disponível.")
            except RegraNegocio as e:
                st.error(str(e))
