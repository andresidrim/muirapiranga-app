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


def test_escolhe_flash_mais_novo():
    nomes = ["models/gemini-2.5-flash", "models/gemini-3.6-flash", "models/gemini-3.5-flash-lite",
             "models/gemini-3.1-pro-preview", "models/gemini-3.6-flash-image", "models/gemini-3.5-flash"]
    assert ass.ordenar_modelos(nomes) == ["gemini-3.6-flash", "gemini-3.5-flash", "gemini-2.5-flash",
                                          "gemini-3.5-flash-lite"]


def _gemini_falso(generate_content, candidatos):
    class Modelos:
        def __init__(self):
            self.chamados, self.configs = [], []

        def generate_content(self, model, contents, config):
            self.chamados.append(model)
            self.configs.append(config)
            return generate_content(model, config)

    llm = ass.GeminiLLM.__new__(ass.GeminiLLM)
    llm.cliente = type("C", (), {"models": Modelos()})()
    llm.candidatos, llm.modelo, llm.controla_pensamento = candidatos, candidatos[0], True
    return llm


def _resposta(texto):
    return type("R", (), {"text": texto})()


def test_pula_modelo_inexistente_ou_sem_cota():
    from google.genai import errors

    def gerar(model, config):
        if model == "gemini-9-flash":
            raise errors.ClientError(404, {"error": {"code": 404, "message": "not found", "status": "NOT_FOUND"}})
        if model == "gemini-8-flash":
            raise errors.ClientError(429, {"error": {"code": 429, "message": "quota exceeded, limit: 0",
                                                     "status": "RESOURCE_EXHAUSTED"}})
        return _resposta('{"sql": "SELECT 1"}')

    avisos = []
    llm = _gemini_falso(gerar, ["gemini-9-flash", "gemini-8-flash", "gemini-7-flash"])
    llm.avisar = avisos.append
    assert llm.gerar_json("s", "p") == {"sql": "SELECT 1"}
    assert llm.cliente.models.chamados == llm.candidatos
    assert llm.modelo == "gemini-7-flash"
    assert len(avisos) == 2


def test_servidor_sobrecarregado_ou_lento_tenta_de_novo_e_troca_de_modelo(monkeypatch):
    from google.genai import errors

    class ReadTimeout(Exception):
        pass

    monkeypatch.setattr(ass, "ESPERA_SERVIDOR_S", 0)
    falhas = iter([errors.ServerError(503, {"error": {"code": 503, "message": "overloaded", "status": "UNAVAILABLE"}}),
                   ReadTimeout("lento")])

    def gerar(model, config):
        if model == "gemini-9-flash":
            raise next(falhas)
        return _resposta("ok")

    llm = _gemini_falso(gerar, ["gemini-9-flash", "gemini-8-flash"])
    assert llm.gerar_texto("s", "p") == "ok"
    assert llm.cliente.models.chamados == ["gemini-9-flash", "gemini-9-flash", "gemini-8-flash"]


def test_pensamento_reduzido_e_desligado_se_o_modelo_nao_aceitar():
    from google.genai import errors

    def gerar(model, config):
        if config.thinking_config is not None:
            raise errors.ClientError(400, {"error": {"code": 400, "message": "thinking_level is not supported",
                                                     "status": "INVALID_ARGUMENT"}})
        return _resposta("ok")

    llm = _gemini_falso(gerar, ["gemini-2-flash"])
    assert llm.gerar_texto("s", "p") == "ok"
    configs = llm.cliente.models.configs
    assert configs[0].thinking_config.thinking_level.value == "MINIMAL"
    assert configs[1].thinking_config is None and not llm.controla_pensamento


def test_mede_etapas_e_informa_progresso(con, ro, carla):
    passos = []
    llm = LLMFalso(["SELECT count(*) FROM vw_contrato WHERE vigente"])
    r = ass.perguntar("Quantos contratos vigentes?", carla, llm, ro, con_log=con, progresso=passos.append)
    assert [n for n, _ in r.etapas] == ["Interpretando a pergunta", "Consultando os dados", "Escrevendo a resposta"]
    assert passos == ["Interpretando a pergunta…", "Consultando os dados…", "Escrevendo a resposta…"]
    assert r.tempo_total >= 0 and r.modelo == "-"
