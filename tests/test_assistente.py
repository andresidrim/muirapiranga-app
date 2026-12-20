import sqlite3

import pytest

from app.core import assistente as ass
from app.core.db import conectar_leitura


class LLMFalso(ass.LLM):
    def __init__(self, sqls):
        self.sqls, self.prompts = list(sqls), []

    def gerar_json(self, sistema, prompt):
        self.prompts.append(prompt)
        return {"sql": self.sqls.pop(0), "observacao": "contratos vigentes"}

    def gerar_texto(self, sistema, prompt):
        return "resposta"


@pytest.fixture
def ro(con):
    caminho = con.execute("PRAGMA database_list").fetchone()[2]
    c = conectar_leitura(caminho)
    yield c
    c.close()


@pytest.mark.parametrize("sql", [
    "UPDATE contrato SET situacao = 'x'",
    "DELETE FROM parcela",
    "SELECT 1; DROP TABLE contrato",
    "PRAGMA table_info(usuario)",
    "ATTACH DATABASE 'x.db' AS x",
])
def test_recusa_o_que_nao_e_select(ro, sql):
    with pytest.raises((ass.AssistenteErro, sqlite3.DatabaseError)):
        ass.executar(ro, sql)


def test_cte_com_escrita_e_barrada_pelo_banco(ro):
    with pytest.raises(sqlite3.DatabaseError):
        ass.executar(ro, "WITH x AS (SELECT 1) DELETE FROM parcela")


def test_senha_nunca_e_lida(ro):
    df, _ = ass.executar(ro, "SELECT email, senha_hash FROM usuario")
    assert len(df) == 6 and df["senha_hash"].isna().all()


def test_ponto_e_virgula_dentro_de_texto_e_aceito(ro):
    df, _ = ass.executar(ro, "SELECT 'a;b' AS x;")
    assert df.iloc[0, 0] == "a;b"


def test_limite_de_linhas(ro):
    df, truncado = ass.executar(ro, "SELECT * FROM parcela")
    assert len(df) == ass.MAX_LINHAS and truncado


def test_fluxo_completo_e_log(con, ro, carla):
    llm = LLMFalso(["SELECT count(*) AS clientes FROM (SELECT id_cliente FROM vw_contrato WHERE vigente "
                    "GROUP BY id_cliente HAVING count(DISTINCT id_unidade) > 1)"])
    r = ass.perguntar("Quantos clientes compraram mais de uma unidade?", carla, llm, ro, con_log=con)
    assert r.erro is None and r.dados.iloc[0, 0] == 79 and r.texto == "resposta"
    log = con.execute("SELECT pergunta, linhas, erro FROM assistente_log").fetchall()
    assert [tuple(x) for x in log] == [("Quantos clientes compraram mais de uma unidade?", 1, None)]


def test_corrige_a_consulta_uma_vez(con, ro, carla):
    llm = LLMFalso(["SELECT coluna_que_nao_existe FROM vw_contrato", "SELECT count(*) FROM vw_contrato WHERE vigente"])
    r = ass.perguntar("Quantos contratos vigentes?", carla, llm, ro, con_log=con)
    assert r.tentativas == 2 and r.dados.iloc[0, 0] == 1405
    assert "coluna_que_nao_existe" in llm.prompts[1]


def test_erro_persistente_vira_mensagem(con, ro, carla):
    llm = LLMFalso(["DELETE FROM contrato", "DELETE FROM contrato"])
    r = ass.perguntar("Apague tudo", carla, llm, ro, con_log=con)
    assert r.erro and con.execute("SELECT count(*) FROM contrato").fetchone()[0] == 1528


def test_sem_chave_avisa(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    with pytest.raises(ass.AssistenteErro, match=".env"):
        ass.GeminiLLM()
