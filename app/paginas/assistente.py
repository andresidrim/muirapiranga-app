import streamlit as st

from app.core import assistente as ass
from app.core.db import conectar_leitura
from app.ui.componentes import con, usuario

u = usuario()
st.title("Assistente")
st.caption("Pergunte sobre vendas, carteira e clientes em português. Cada resposta traz os dados que a sustentam. "
           "O assistente apenas consulta: não altera nenhuma informação.")

with st.expander("Como o assistente funciona", icon=":material/help:"):
    st.markdown("""
- A pergunta é transformada em uma consulta aos **mesmos dados corrigidos** que as outras telas usam
  (venda vigente, cliente sem duplicidade, parcelas sem lançamentos repetidos). Os números batem com as telas.
- O assistente **só consulta**: não consegue alterar, incluir ou apagar dados, nem ver senhas.
- A resposta é escrita **a partir dos registros encontrados**, que ficam disponíveis logo abaixo dela para conferência.
- Toda pergunta fica registrada, com quem perguntou e quando.
""")

if "llm" not in st.session_state:
    try:
        st.session_state.llm = ass.GeminiLLM()
    except ass.AssistenteErro as e:
        st.error(str(e))
        st.stop()
if "con_ro" not in st.session_state:
    st.session_state.con_ro = conectar_leitura()
historico: list[ass.Resposta] = st.session_state.setdefault("historico_assistente", [])


def seg(t: float) -> str:
    return f"{t:.1f} s".replace(".", ",")


def mostrar(r: ass.Resposta) -> None:
    with st.chat_message("user"):
        st.markdown(r.pergunta)
    with st.chat_message("assistant"):
        (st.error if r.erro else st.markdown)(r.texto)
        if r.sql:
            with st.expander(f"Ver dados e consulta · {len(r.dados)}{'+' if r.truncado else ''} registro(s)",
                             expanded=bool(r.erro), icon=":material/table_view:"):
                if r.observacao:
                    st.caption(f"Premissa: {r.observacao}")
                st.code(r.sql, language="sql")
                if r.etapas:
                    detalhe = " · ".join(f"{nome.lower()} {seg(t)}" for nome, t in r.etapas)
                    st.caption(f"Tempo: {seg(r.tempo_total)} ({detalhe}) · modelo {r.modelo}")
                for aviso in r.avisos:
                    st.caption(aviso)
                if not r.dados.empty:
                    st.dataframe(r.dados, hide_index=True, width="stretch")
                    st.download_button("Baixar CSV", r.dados.to_csv(index=False, sep=";", decimal=",").encode("utf-8-sig"),
                                       f"assistente_{id(r)}.csv", "text/csv", key=f"dl_{id(r)}")
                if r.truncado:
                    st.caption(f"Resultado cortado em {ass.MAX_LINHAS} linhas.")


for r in historico:
    mostrar(r)

SUGESTOES = [
    "Qual o VGV vendido por projeto, considerando só contratos vigentes?",
    "Quais os 10 clientes com maior valor em atraso há mais de 30 dias?",
    "Quantas unidades estão disponíveis por projeto e tipologia?",
    "Qual corretor vendeu mais em 2026?",
]
escolhida = None
if not historico:
    st.caption("Sugestões:")
    cols = st.columns(2)
    for i, s in enumerate(SUGESTOES):
        if cols[i % 2].button(s, key=f"sug_{i}", width="stretch"):
            escolhida = s

pergunta = st.chat_input("Ex.: quanto a Torre Jatobá tem em atraso?") or escolhida
if pergunta:
    with st.chat_message("user"):
        st.markdown(pergunta)
    with st.status("Consultando os dados…", expanded=False) as status:
        def progresso(passo: str) -> None:
            status.update(label=passo)
            st.write(passo)

        r = ass.perguntar(pergunta, u, st.session_state.llm, st.session_state.con_ro, historico, con(),
                          progresso=progresso)
    historico.append(r)
    st.rerun()

if historico and st.button("Limpar conversa"):
    historico.clear()
    st.rerun()
