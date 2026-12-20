import streamlit as st

from app.core import assistente as ass
from app.core.db import conectar_leitura
from app.ui.componentes import con, usuario

u = usuario()
st.title("Assistente")
st.caption("Pergunte sobre os dados em português. Cada resposta mostra a consulta SQL e os registros que a sustentam. "
           "O assistente só lê: não altera nada.")

with st.expander("📏 Como o assistente funciona"):
    st.markdown("""
- O Gemini transforma a pergunta em **uma consulta SQL** sobre as mesmas views tratadas que as telas usam
  (contrato vigente, cliente deduplicado, parcelas sem duplicatas), então os números batem com as telas.
- A consulta roda numa **conexão somente leitura**: só `SELECT`, um comando por vez, no máximo 1.000 linhas e 5 segundos.
  A senha dos usuários nunca é lida.
- Se a consulta der erro, o modelo recebe a mensagem e tem **uma** chance de corrigir.
- A resposta em texto é escrita **a partir da tabela retornada**; confira sempre a consulta e os registros abaixo dela.
- Toda pergunta fica registrada (quem, quando, SQL gerado).
""")

if "llm" not in st.session_state:
    try:
        st.session_state.llm = ass.GeminiLLM()
    except ass.AssistenteErro as e:
        st.error(str(e))
        st.stop()
st.caption(f"Modelo: {st.session_state.llm.modelo}")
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
        if r.etapas:
            detalhe = " · ".join(f"{nome.lower()} {seg(t)}" for nome, t in r.etapas)
            st.caption(f"⏱ {seg(r.tempo_total)} ({detalhe}) · modelo {r.modelo}")
        for aviso in r.avisos:
            st.caption(f"↻ {aviso}")
        if r.sql:
            with st.expander(f"Consulta e registros · {len(r.dados)}{'+' if r.truncado else ''} linha(s)",
                             expanded=bool(r.erro)):
                if r.observacao:
                    st.caption(f"Premissa: {r.observacao}")
                st.code(r.sql, language="sql")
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
    with st.status("Consultando os dados…", expanded=True) as status:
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
