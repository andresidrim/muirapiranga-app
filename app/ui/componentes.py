import streamlit as st

from app.core.auth import Usuario, pode
from app.core.db import conectar


def con():
    """Uma conexão por sessão, para as transações não se misturarem."""
    if "con" not in st.session_state:
        st.session_state.con = conectar()
    return st.session_state.con


def usuario() -> Usuario:
    return st.session_state["usuario"]


def exigir(acao: str) -> None:
    if not pode(usuario(), acao):
        st.error("Seu perfil não tem acesso a esta tela.")
        st.stop()


def brl(v: float | None) -> str:
    if v is None:
        return "–"
    return "R$ " + f"{v:,.2f}".replace(",", "§").replace(".", ",").replace("§", ".")


def pct(v: float | None, casas: int = 2) -> str:
    return "–" if v is None else f"{v:.{casas}f}%".replace(".", ",")


def regras(texto_md: str, aberto: bool = False) -> None:
    with st.expander("Regras aplicadas", expanded=aberto, icon=":material/rule:"):
        st.markdown(texto_md)


def aviso_pendente() -> None:
    """Mensagem da ação anterior, que sobrevive ao st.rerun."""
    msg = st.session_state.pop("_aviso", None)
    if msg:
        tipo, texto = msg
        getattr(st, tipo)(texto)


def avisar_e_recarregar(tipo: str, texto: str) -> None:
    st.session_state["_aviso"] = (tipo, texto)
    st.rerun()


COR_SERIE_1 = "#257de0"
COR_SERIE_2 = "#f47230"
COR_TEXTO_2 = "#666666"
COR_GRADE = "#e7e7e7"


def mi(v: float | None) -> str:
    """R$ 12,4 mi / R$ 533,6 mil."""
    if v is None:
        return "–"
    if abs(v) >= 1e6:
        return "R$ " + f"{v / 1e6:,.1f}".replace(".", ",") + " mi"
    if abs(v) >= 1e3:
        return "R$ " + f"{v / 1e3:,.1f}".replace(".", ",") + " mil"
    return brl(v)


def col_dinheiro(titulo: str):
    return st.column_config.NumberColumn(f"{titulo} (R$)", format="localized")


def col_pct(titulo: str):
    return st.column_config.NumberColumn(titulo, format="%.1f%%")


def barras_h(df, categoria: str, valor: str, titulo_valor: str, hover_extra: dict | None = None,
             altura: int | None = None):
    import plotly.graph_objects as go

    d = df.sort_values(valor)
    custom = [d[c] for c in (hover_extra or {})]
    linhas_extra = "".join(f"<br>{rot}: %{{customdata[{i}]}}" for i, rot in enumerate((hover_extra or {}).values()))
    fig = go.Figure(go.Bar(
        x=d[valor], y=d[categoria], orientation="h", marker=dict(color=COR_SERIE_1, cornerradius=4),
        text=[mi(v) for v in d[valor]], textposition="outside", cliponaxis=False,
        textfont=dict(color=COR_TEXTO_2, size=12),
        customdata=list(zip(*custom)) if custom else None,
        hovertemplate=f"<b>%{{y}}</b><br>{titulo_valor}: R$ %{{x:,.2f}}{linhas_extra}<extra></extra>",
    ))
    fig.update_layout(
        height=altura or max(260, 34 * len(d) + 60), margin=dict(l=8, r=90, t=8, b=8),
        plot_bgcolor="white", paper_bgcolor="white", bargap=0.35,
        xaxis=dict(title=dict(text=titulo_valor, font=dict(color=COR_TEXTO_2, size=12)),
                   gridcolor=COR_GRADE, zeroline=False, tickfont=dict(color=COR_TEXTO_2),
                   tickprefix="R$ ", separatethousands=True),
        yaxis=dict(tickfont=dict(color="#191919")),
        separators=",.", font=dict(size=13),
    )
    st.plotly_chart(fig, width="stretch", config={"displayModeBar": False})
