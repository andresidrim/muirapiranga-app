import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(Path(__file__).resolve().parents[1] / ".env")

from app.core.auth import ROTULO_PERFIL, LoginInvalido, autenticar, pode  # noqa: E402
from app.ui.componentes import con  # noqa: E402

st.set_page_config(page_title="Muirapiranga · Vendas", page_icon=":material/apartment:", layout="wide")


def tela_login():
    _, meio, _ = st.columns([1, 1.2, 1])
    with meio:
        st.title("Muirapiranga")
        st.caption("Sistema de vendas e carteira")
        with st.form("login"):
            email = st.text_input("E-mail")
            senha = st.text_input("Senha", type="password")
            if st.form_submit_button("Entrar", type="primary", width="stretch"):
                try:
                    st.session_state.usuario = autenticar(con(), email, senha)
                    st.rerun()
                except LoginInvalido as e:
                    st.error(str(e))


def sair():
    st.session_state.clear()
    st.rerun()


if "usuario" not in st.session_state:
    st.navigation([st.Page(tela_login, title="Entrar")], position="hidden").run()
    st.stop()

u = st.session_state.usuario
with st.sidebar:
    st.markdown(f"**{u.nome}**  \n{ROTULO_PERFIL.get(u.perfil, u.perfil)}")
    st.button("Sair", on_click=sair, width="stretch")

operacao = []
if pode(u, "registrar_venda"):
    operacao.append(st.Page("paginas/registrar_venda.py", title="Registrar venda", icon=":material/add_business:"))
operacao.append(st.Page("paginas/aprovacoes.py", title="Aprovações", icon=":material/task_alt:"))
if pode(u, "distrato"):
    operacao.append(st.Page("paginas/distrato.py", title="Distrato", icon=":material/undo:"))
operacao.append(st.Page("paginas/historico.py", title="Histórico", icon=":material/history:"))

menu = {
    "Operação": operacao,
    "Análises": [
        st.Page("paginas/inadimplencia.py", title="Inadimplência", icon=":material/trending_down:"),
        st.Page("paginas/clientes.py", title="Clientes", icon=":material/group:"),
        st.Page("paginas/alcada.py", title="Alçada de desconto", icon=":material/percent:"),
        st.Page("paginas/qualidade_dados.py", title="Qualidade dos dados", icon=":material/fact_check:"),
    ],
    "Assistente": [st.Page("paginas/assistente.py", title="Pergunte aos dados", icon=":material/forum:")],
}

st.navigation(menu).run()
