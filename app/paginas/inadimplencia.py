import streamlit as st

from app.core import analytics as a
from app.ui.componentes import barras_h, col_dinheiro, col_pct, con, mi, regras

c = con()
st.title("Inadimplência")
st.caption(f"Posição em {a.DATA_REF} · parcelas em atraso há mais de 30 dias, por projeto")
regras(a.REGRAS_INADIMPLENCIA)

r = a.inadimplencia_resumo(c)
cru = a.inadimplencia_sem_tratamento(c)
m1, m2, m3, m4 = st.columns(4)
m1.metric("Em atraso > 30 dias", mi(r["atraso_30"]))
m2.metric("% da carteira em aberto", f"{r['atraso_30'] / r['carteira'] * 100:.1f}%".replace(".", ","))
m3.metric("Clientes nessa situação", f"{r['clientes']}", help=f"{r['contratos']} contratos")
m4.metric("Carteira em aberto", mi(r["carteira"]), help="Saldo de todas as parcelas, vencidas e a vencer, dos contratos vigentes")

st.info(f"**Base original × dados corrigidos:** lida sem correções, a base mostraria **{mi(cru['atraso_30'])}** em atraso "
        f"e **{cru['clientes']} clientes**. A diferença vem de parcelas de contratos já distratados que continuavam em "
        "aberto, de parcelas lançadas em duplicidade e de pagamentos registrados sem data.", icon=":material/info:")

st.subheader("Por projeto")
proj = a.inadimplencia_por_projeto(c)
proj["pct_txt"] = proj["pct_carteira"].map(lambda v: f"{v:.1f}%".replace(".", ","))
barras_h(proj, "projeto", "atraso_30", "Em atraso > 30 dias",
         {"clientes": "Clientes com atraso", "pct_txt": "% da carteira do projeto"})
st.dataframe(
    proj, hide_index=True, width="stretch",
    column_order=["projeto", "fase", "atraso_30", "pct_carteira", "clientes", "carteira"],
    column_config={"projeto": "Projeto", "fase": "Fase", "atraso_30": col_dinheiro("Atraso > 30 dias"),
                   "pct_carteira": col_pct("% da carteira do projeto"), "clientes": "Clientes",
                   "carteira": col_dinheiro("Carteira em aberto")},
)
st.caption("Somando por projeto pode dar mais clientes que o total: um mesmo cliente pode estar atrasado em dois projetos.")

e, d = st.columns(2)
with e:
    st.subheader("Por tempo de atraso")
    st.dataframe(a.inadimplencia_por_faixa(c), hide_index=True, width="stretch",
                 column_config={"faixa": "Faixa", "valor": col_dinheiro("Valor"), "parcelas": "Parcelas"})
with d:
    st.subheader("Por tipo de parcela")
    st.dataframe(a.inadimplencia_por_tipo(c), hide_index=True, width="stretch",
                 column_config={"tipo": "Tipo", "valor": col_dinheiro("Valor"), "parcelas": "Parcelas",
                                "contratos": "Contratos"})

sem = a.contratos_sem_pagamento(c)
st.subheader("Contratos vigentes que nunca receberam nenhum pagamento")
st.warning(f"**{len(sem)} contratos** estão como vendidos, com o primeiro vencimento há mais de 30 dias e "
           f"nenhum pagamento registrado. Somam **{mi(sem['valor_atraso'].sum())}**, ou "
           f"**{sem['valor_atraso'].sum() / r['atraso_30'] * 100:.0f}%** de todo o atraso. "
           "Ou a venda não se concretizou e a unidade está travada, ou há pagamentos que não foram lançados.",
           icon=":material/warning:")
st.dataframe(sem, hide_index=True, width="stretch",
             column_config={"id_contrato": "Contrato", "projeto": "Projeto", "id_unidade": "Unidade",
                            "cliente": "Cliente", "dt_assinatura": "Assinatura", "forma_pagamento": "Pagamento",
                            "registrado_por": "Registrado por", "valor_contrato": col_dinheiro("Valor do contrato"),
                            "valor_atraso": col_dinheiro("Em atraso")})

st.subheader("Contratos em atraso")
filtro = st.selectbox("Projeto", ["Todos"] + proj["projeto"].tolist())
det = a.inadimplencia_detalhe(c, None if filtro == "Todos" else filtro)
st.dataframe(det, hide_index=True, width="stretch",
             column_config={"id_contrato": "Contrato", "projeto": "Projeto", "cliente": "Cliente",
                            "telefone": "Telefone", "forma_pagamento": "Pagamento",
                            "parcelas_atrasadas": "Parcelas atrasadas", "valor_atraso": col_dinheiro("Em atraso"),
                            "maior_atraso_dias": "Maior atraso (dias)", "parcelas_pagas": "Parcelas já pagas"})
st.download_button("Baixar CSV", det.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                   "inadimplencia.csv", "text/csv")
