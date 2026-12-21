import streamlit as st

from app.core import analytics as a
from app.ui.componentes import barras_h, col_dinheiro, con, mi, regras

c = con()
st.title("Alçada de desconto")
st.caption("Contratos fechados com desconto acima da alçada e sem aprovação válida")
regras(a.REGRAS_ALCADA)

r = a.alcada_resumo(c)
m1, m2, m3 = st.columns(3)
m1.metric("Contratos fora da política", r["contratos"])
m2.metric("Desconto além da alçada", mi(r["valor_fora"]),
          help="Soma de (desconto − alçada) × preço de tabela")
m3.metric("Desconto total nesses contratos", mi(r["desconto_total"]))

st.info(f"**Política da época de cada venda:** cada contrato é avaliado pela política vigente na data em que foi "
        f"fechado. Aplicar a política atual (3% comercial, 8% gerente) a todo o histórico apontaria "
        f"{a.alcada_com_politica_atual(c)} contratos, e não {r['contratos']}.", icon=":material/info:")

st.subheader("Como cada contrato se enquadra")
st.dataframe(a.alcada_status(c), hide_index=True, width="stretch",
             column_config={"status": "Situação", "contratos": "Contratos",
                            "valor_fora_politica": col_dinheiro("Desconto acima da alçada de quem registrou")})
st.caption("Em \"aprovação válida\" o desconto passou da alçada de quem registrou, mas foi aprovado por quem podia.")

t1, t2, t3 = st.tabs(["Por projeto", "Por corretor", "Por quem registrou"])
for aba, chave, rotulo in [(t1, "projeto", "Projeto"), (t2, "corretor", "Corretor"),
                           (t3, "registrado_por", "Registrado por")]:
    with aba:
        g = a.alcada_agrupado(c, chave)
        barras_h(g, chave, "valor_fora_politica", "Desconto além da alçada", {"contratos": "Contratos"})
        st.dataframe(g, hide_index=True, width="stretch",
                     column_config={chave: rotulo, "contratos": "Contratos",
                                    "valor_fora_politica": col_dinheiro("Além da alçada"),
                                    "desconto_total": col_dinheiro("Desconto total")})

st.subheader("Os contratos")
irr = a.alcada_irregulares(c)
st.dataframe(irr, hide_index=True, width="stretch",
             column_config={"id_contrato": "Contrato", "dt_assinatura": "Assinatura", "projeto": "Projeto",
                            "corretor": "Corretor", "registrado_por": "Registrado por",
                            "perfil_registrador": "Perfil", "aprovado_por": "Aprovado por",
                            "desconto_pct": st.column_config.NumberColumn("Desconto", format="%.2f%%"),
                            "alcada_registrador": st.column_config.NumberColumn("Alçada de quem registrou", format="%.0f%%"),
                            "alcada_aprovador": st.column_config.NumberColumn("Alçada do aprovador", format="%.0f%%"),
                            "status_alcada": "Problema",
                            "valor_fora_politica": col_dinheiro("Além da alçada"),
                            "desconto_total_valor": col_dinheiro("Desconto total"),
                            "situacao_efetiva": "Situação"})
st.download_button("Baixar CSV", irr.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                   "alcada_fora_da_politica.csv", "text/csv")
