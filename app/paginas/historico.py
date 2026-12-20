import json

import pandas as pd
import streamlit as st

from app.core import auditoria
from app.ui.componentes import con

c = con()

st.title("Histórico")
st.caption("Cada venda, aprovação, reprovação, distrato e cadastro de cliente feito pelo sistema, "
           "com quem fez, quando e o que mudou.")

ACOES = {"Todas": None, "Venda": "venda", "Aprovação": "aprovacao", "Reprovação": "reprovacao",
         "Distrato": "distrato", "Cadastro de cliente": "cadastro_cliente"}
usuarios = pd.read_sql_query("SELECT id_usuario, nome FROM usuario ORDER BY nome", c)
op_us = {None: "Todos"} | dict(zip(usuarios.id_usuario, usuarios.nome))

a, b, d, e = st.columns([1, 1, 0.8, 1.4])
acao = a.selectbox("Ação", list(ACOES))
id_usuario = b.selectbox("Usuário", list(op_us), format_func=op_us.get)
contrato = d.number_input("Contrato", min_value=0, step=1, value=0, help="0 = todos")
periodo = e.date_input("Período", value=(), format="DD/MM/YYYY")

de = ate = None
if len(periodo) == 2:
    de, ate = periodo[0].isoformat(), periodo[1].isoformat()

h = auditoria.consultar(c, ACOES[acao], id_usuario, int(contrato) or None, de, ate)
if h.empty:
    st.info("Nenhum evento encontrado com esses filtros.")
    st.stop()

sel = st.dataframe(
    h[["id_evento", "dt_hora", "usuario", "acao", "id_contrato", "descricao"]],
    hide_index=True, width="stretch", on_select="rerun", selection_mode="single-row",
    column_config={"id_evento": "Evento", "dt_hora": "Quando", "usuario": "Quem", "acao": "Ação",
                   "id_contrato": st.column_config.NumberColumn("Contrato", format="%d"),
                   "descricao": "O que aconteceu"},
)

linhas = sel.selection.rows
if linhas:
    ev = h.iloc[linhas[0]]
    antes = json.loads(ev.antes_json) if ev.antes_json else {}
    depois = json.loads(ev.depois_json) if ev.depois_json else {}
    campos = sorted(set(antes) | set(depois))
    st.subheader(f"Evento {ev.id_evento}: o que mudou")
    st.dataframe(pd.DataFrame({"Campo": campos,
                               "Antes": [str(antes.get(k, "–")) for k in campos],
                               "Depois": [str(depois.get(k, "–")) for k in campos]}),
                 hide_index=True, width="stretch")
else:
    st.caption("Selecione uma linha para ver o antes e o depois.")
