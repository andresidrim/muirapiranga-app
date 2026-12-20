import streamlit as st

from app.core import analytics as a
from app.ui.componentes import col_dinheiro, col_pct, con, regras

c = con()
st.title("Clientes")
st.caption("Compradores distintos, quem comprou mais de uma unidade e o efeito dos cadastros duplicados")
regras(a.REGRAS_CLIENTES)

comp = a.clientes_comparativo(c).set_index("metrica")
m1, m2, m3 = st.columns(3)


def cartao(col, rotulo, metrica, ajuda):
    linha = comp.loc[metrica]
    col.metric(rotulo, f"{int(linha.com_tratamento):,}".replace(",", "."),
               f"{int(linha.diferenca):+d} vs. sem deduplicar", delta_color="off", help=ajuda)


cartao(m1, "Clientes compradores distintos", "Clientes compradores distintos",
       "Clientes com ao menos um contrato vigente")
cartao(m2, "Compraram mais de uma unidade", "Compraram mais de uma unidade",
       "Unidades distintas em contratos vigentes")
cartao(m3, "Pessoas cadastradas", "Pessoas cadastradas", "Cadastros únicos depois da deduplicação")

multi = comp.loc["Compraram mais de uma unidade"]
st.info(f"**Sem tratar os duplicados**, a Muirapiranga enxergaria só **{int(multi.sem_tratamento)}** clientes com mais "
        f"de uma unidade, em vez de **{int(multi.com_tratamento)}**: quase metade da base de clientes recorrentes "
        "fica escondida porque a mesma pessoa comprou cada unidade com um cadastro diferente. "
        "O número de compradores, ao contrário, fica inflado.")

st.subheader("Com e sem tratamento")
st.dataframe(comp.reset_index(), hide_index=True, width="stretch",
             column_config={"metrica": "Métrica", "sem_tratamento": "Sem deduplicar",
                            "com_tratamento": "Com deduplicação", "diferenca": "Diferença",
                            "variacao_pct": col_pct("Variação")})

dups, multis, homs = a.clientes_duplicados(c), a.clientes_multi(c), a.homonimos(c)
t1, t2, t3 = st.tabs([f"Cadastros duplicados ({len(dups)})", f"Mais de uma unidade ({len(multis)})",
                      f"Homônimos não fundidos ({len(homs)})"])
with t1:
    st.caption("Cada linha é um cadastro que foi ligado a outro mais antigo. Nada foi apagado.")
    st.dataframe(dups, hide_index=True, width="stretch",
                 column_config={"id_canonico": "Id canônico", "nome_canonico": "Nome (canônico)",
                                "cpf_canonico": "CPF (canônico)", "id_duplicado": "Id duplicado",
                                "nome_duplicado": "Nome (duplicado)", "cpf_duplicado": "CPF (duplicado)",
                                "telefone": "Telefone", "regra": "Regra",
                                "contratos_no_duplicado": "Contratos no duplicado",
                                "contratos_no_canonico": "Contratos no canônico"})
with t2:
    st.caption(f"{int((multis.cadastros_usados > 1).sum())} destes clientes só aparecem como compradores de mais de "
               "uma unidade depois da deduplicação (compraram com cadastros diferentes).")
    st.dataframe(multis, hide_index=True, width="stretch",
                 column_config={"id_cliente": "Id", "cliente": "Cliente", "cpf": "CPF", "unidades": "Unidades",
                                "cadastros_usados": "Cadastros usados", "projetos": "Projetos",
                                "valor_total": col_dinheiro("Valor total")})
with t3:
    st.caption("Mesmo nome, CPFs diferentes: tratados como pessoas diferentes. "
               "Uma regra só por nome fundiria estes clientes por engano.")
    st.dataframe(homs, hide_index=True, width="stretch",
                 column_config={"nome": "Nome", "cpfs_distintos": "CPFs distintos", "cpfs": "CPFs"})
