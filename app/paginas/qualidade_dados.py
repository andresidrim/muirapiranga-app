import streamlit as st

from app.core import qualidade
from app.ui.componentes import con

c = con()
st.title("Qualidade dos dados")
st.caption("O que a migração deixou para trás, o que a aplicação já trata sozinha e o que precisa de alguém para resolver")

resultados = qualidade.executar(c)
acao = [(v, df) for v, df in resultados if v.grupo == "Ação necessária"]
auto = [(v, df) for v, df in resultados if v.grupo != "Ação necessária"]

st.subheader("Precisa de ação")
cols = st.columns(len(acao))
for col, (v, df) in zip(cols, acao):
    col.metric(v.curto or v.titulo, v.contagem(df), help=f"Responsável: {v.responsavel}")

for v, df in acao:
    with st.expander(f"**{v.titulo}** · {v.contagem(df)} · responsável: {v.responsavel}", expanded=False):
        st.markdown(v.regra)
        st.dataframe(df, hide_index=True, width="stretch")
        st.download_button("Baixar lista (CSV)", df.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                           f"{v.codigo}.csv", "text/csv", key=f"dl_{v.codigo}")

st.subheader("Tratado automaticamente")
st.caption("A aplicação lê a base original através de views que aplicam estas regras. Nenhum registro antigo foi alterado.")
linhas = ["| Problema | Registros | O que a aplicação faz |", "|---|--:|---|"]
linhas += [f"| {v.titulo} | {v.contagem(df)} | {v.regra} |" for v, df in auto]
st.markdown("\n".join(linhas))

escolha = st.selectbox("Ver os registros de", [v.titulo for v, _ in auto])
v, df = next((v, df) for v, df in auto if v.titulo == escolha)
st.dataframe(df, hide_index=True, width="stretch")
