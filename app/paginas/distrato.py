import streamlit as st

from app.core import vendas
from app.core.vendas import RegraNegocio
from app.ui.componentes import aviso_pendente, avisar_e_recarregar, brl, con, exigir, regras, usuario

exigir("distrato")
u, c = usuario(), con()

st.title("Distrato")
aviso_pendente()
regras("""
- Só **contratos ativos** podem ser distratados (quitados, distratados e pendentes não aparecem).
- As **parcelas em aberto** (sem pagamento ou com pagamento parcial) deixam de ser cobradas: ficam marcadas
  como canceladas na data do distrato. Nenhuma parcela é apagada, e as pagas continuam no histórico.
- A unidade volta a ficar **disponível**, exceto quando há outro contrato vigente na mesma unidade
  (caso das vendas duplas herdadas da migração).
""")

ativos = vendas.contratos_ativos(c)
termo = st.text_input("Buscar contrato por número ou cliente")
if termo.strip():
    t = termo.strip()
    ativos = ativos[ativos["id_contrato"].astype(str).eq(t) | ativos["cliente"].str.contains(t, case=False)]
if ativos.empty:
    st.info("Nenhum contrato ativo encontrado.")
    st.stop()

op = {r.id_contrato: f"{r.id_contrato} · {r.cliente} · {r.projeto} {r.bloco} {r.numero}" for r in ativos.head(200).itertuples()}
id_contrato = st.selectbox("Contrato", list(op), format_func=op.get)
k = ativos[ativos["id_contrato"] == id_contrato].iloc[0]

a, b, d = st.columns(3)
a.metric("Valor do contrato", brl(k.valor_contrato))
b.metric("Saldo em aberto", brl(k.saldo_em_aberto))
d.metric("Parcelas em aberto", int(k.parcelas_em_aberto))
st.caption(f"Assinado em {k.dt_assinatura} · unidade id {k.id_unidade}")

x, y = st.columns([1, 2])
data = x.date_input("Data do distrato", value=vendas.hoje(), max_value=vendas.hoje(), format="DD/MM/YYYY")
motivo = y.text_input("Motivo (opcional)")
confirma = st.checkbox(f"Confirmo o distrato do contrato {id_contrato}. "
                       f"{int(k.parcelas_em_aberto)} parcela(s) em aberto deixarão de ser cobradas.")

if st.button("Registrar distrato", type="primary", disabled=not confirma):
    try:
        r = vendas.distratar(c, u, int(id_contrato), data, motivo)
    except RegraNegocio as e:
        st.error(str(e))
    else:
        unidade = "A unidade voltou a ficar disponível." if r["unidade_liberada"] else \
                  "A unidade segue vendida: há outro contrato vigente nela."
        avisar_e_recarregar("success", f"Distrato do contrato {id_contrato} registrado. "
                                       f"{r['parcelas_canceladas']} parcela(s) canceladas "
                                       f"({brl(r['valor_cancelado'])}). {unidade}")
