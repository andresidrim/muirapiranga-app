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
               f"{int(linha.diferenca):+d} vs. base original", delta_color="off", help=ajuda)


cartao(m1, "Clientes compradores distintos", "Clientes compradores distintos",
       "Clientes com ao menos um contrato vigente")
cartao(m2, "Compraram mais de uma unidade", "Compraram mais de uma unidade",
       "Unidades distintas em contratos vigentes")
cartao(m3, "Pessoas cadastradas", "Pessoas cadastradas", "Cadastros únicos depois da deduplicação")

multi = comp.loc["Compraram mais de uma unidade"]
st.info(f"**Base original × dados corrigidos:** com os cadastros duplicados, apareceriam só "
        f"**{int(multi.sem_tratamento)}** clientes com mais de uma unidade, em vez de **{int(multi.com_tratamento)}**. "
        "Muitos clientes recorrentes compraram cada unidade com um cadastro diferente. Já o total de compradores "
        "ficaria inflado.", icon=":material/info:")

st.subheader("Base original × dados corrigidos")
st.dataframe(comp.reset_index(), hide_index=True, width="stretch",
             column_config={"metrica": "Métrica", "sem_tratamento": "Base original",
                            "com_tratamento": "Dados corrigidos", "diferenca": "Diferença",
                            "variacao_pct": col_pct("Variação")})

dups, multis, homs = a.clientes_duplicados(c), a.clientes_multi(c), a.homonimos(c)
t1, t2, t3 = st.tabs([f"Cadastros duplicados ({len(dups)})", f"Mais de uma unidade ({len(multis)})",
                      f"Homônimos não fundidos ({len(homs)})"])
with t1:
    st.caption("Cada linha é um cadastro duplicado ligado ao cadastro principal da mesma pessoa. Nada foi apagado.")
    st.dataframe(dups, hide_index=True, width="stretch",
                 column_config={"id_canonico": "Id principal", "nome_canonico": "Cadastro principal",
                                "cpf_canonico": "CPF (principal)", "id_duplicado": "Id duplicado",
                                "nome_duplicado": "Nome (duplicado)", "cpf_duplicado": "CPF (duplicado)",
                                "telefone": "Telefone", "regra": "Regra",
                                "contratos_no_duplicado": "Contratos no duplicado",
                                "contratos_no_canonico": "Contratos no principal"})
with t2:
    st.caption(f"{int((multis.cadastros_usados > 1).sum())} destes clientes compraram com cadastros diferentes "
               "e só aparecem aqui depois da correção.")
    st.dataframe(multis, hide_index=True, width="stretch",
                 column_config={"id_cliente": "Id", "cliente": "Cliente", "cpf": "CPF", "unidades": "Unidades",
                                "cadastros_usados": "Cadastros usados", "projetos": "Projetos",
                                "valor_total": col_dinheiro("Valor total")})
with t3:
    st.caption("Mesmo nome, CPFs diferentes: são pessoas diferentes e continuam separadas.")
    st.dataframe(homs, hide_index=True, width="stretch",
                 column_config={"nome": "Nome", "cpfs_distintos": "CPFs distintos", "cpfs": "CPFs"})
