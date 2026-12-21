"""Assistente texto-para-SQL, somente leitura."""
import json
import os
import re
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

import pandas as pd

from app.core.auth import Usuario
from app.core.db import conectar_leitura

MAX_LINHAS = 1000
TEMPO_MAX_S = 5.0
ESPERA_SERVIDOR_S = 2.0
TIMEOUT_CHAMADA_S = 45

ESQUEMA = """
Banco SQLite de uma incorporadora. Data de referência: 2026-11-30. Datas em texto ISO (YYYY-MM-DD). Valores em R$.
USE SEMPRE AS VIEWS vw_* para vendas, parcelas e unidades: elas já aplicam as regras de tratamento de dados.

vw_contrato  (um registro por contrato)
  id_contrato, id_unidade, id_projeto, id_pessoa (cadastro usado no contrato),
  id_cliente (cliente DEDUPLICADO: use este para contar clientes), id_corretor, registrado_por (id_usuario),
  aprovado_por (id_usuario), dt_assinatura, dt_aprovacao, dt_distrato, forma_pagamento
  ('À vista' | 'Financiamento bancário' | 'Direto com a incorporadora'), preco_tabela,
  valor_contrato (bruto), valor_corrigido (USE ESTE para valores), situacao_efetiva
  ('ativo'|'quitado'|'distratado'|'aguardando_aprovacao'|'reprovado'),
  vigente (1 = venda vigente: ativo ou quitado, sem distrato. USE vigente = 1 para "vendas", "contratos vigentes")
vw_parcela  (parcelas sem duplicatas e sem as canceladas por distrato)
  id_parcela, id_contrato, id_projeto, id_cliente, tipo ('Entrada'|'Mensal'|'Chaves'), numero, dt_vencimento,
  valor_parcela, dt_pagamento, valor_pago, pago_efetivo, saldo (valor ainda devido),
  dias_desde_vencimento (em relação a 2026-11-30; negativo = a vencer), vigente (do contrato)
  -> carteira em aberto = sum(saldo) WHERE vigente; atraso > 30 dias = saldo com dias_desde_vencimento > 30
vw_unidade
  id_unidade, id_projeto, bloco, numero, tipologia, area_m2, preco_tabela,
  situacao_efetiva ('disponivel'|'vendida'|'reservada'|'permuta')  <- USE ESTA; venda_dupla (1 = dois contratos vigentes)
vw_alcada  (desconto de cada contrato x política vigente na data da venda)
  id_contrato, id_projeto, id_corretor, registrado_por, aprovado_por, dt_assinatura, preco_tabela, valor_corrigido,
  desconto_pct, perfil_registrador, alcada_registrador, perfil_aprovador, alcada_aprovador, status_alcada
  ('dentro da alçada'|'aprovação válida'|'sem aprovação'|'autoaprovação'|'aprovador sem alçada'|
   'aprovador com alçada insuficiente'), valor_fora_politica, desconto_total_valor
  -> fora da política = status_alcada NOT IN ('dentro da alçada','aprovação válida')
projeto     id_projeto, nome, cidade, uf, segmento, regime, dt_lancamento, dt_entrega_prevista, fase, vgv_previsto
pessoa      id_pessoa, nome, cpf, telefone, cidade, uf, origem, dt_cadastro
pessoa_canonica  id_pessoa, id_canonico, cpf_norm, regra_fusao   (cadastros duplicados: id_pessoa <> id_canonico)
corretor    id_corretor, nome, imobiliaria, ativo
usuario     id_usuario, nome, email, perfil ('comercial'|'gerente_comercial'|'diretoria'|'financeiro'), ativo
politica_desconto  perfil, desconto_max_pct, vigencia_inicio, vigencia_fim (NULL = vigente)
auditoria   id_evento, dt_hora, id_usuario, acao ('venda'|'aprovacao'|'reprovacao'|'distrato'|'cadastro_cliente'),
            id_contrato, descricao   (ações feitas pela aplicação)
"""

EXEMPLOS = """
Pergunta: Quanto da carteira está em atraso há mais de 30 dias, por projeto?
SQL: SELECT pr.nome AS projeto, round(sum(CASE WHEN p.dias_desde_vencimento > 30 THEN p.saldo END), 2) AS atraso_30,
       round(sum(p.saldo), 2) AS carteira_aberta
     FROM vw_parcela p JOIN projeto pr USING (id_projeto) WHERE p.vigente GROUP BY pr.nome ORDER BY atraso_30 DESC

Pergunta: Quantos clientes compraram mais de uma unidade?
SQL: SELECT count(*) AS clientes FROM (SELECT id_cliente FROM vw_contrato WHERE vigente
       GROUP BY id_cliente HAVING count(DISTINCT id_unidade) > 1)

Pergunta: Quais corretores têm contratos fora da alçada?
SQL: SELECT coalesce(co.nome, '(sem corretor)') AS corretor, count(*) AS contratos,
       round(sum(a.valor_fora_politica), 2) AS valor_fora_politica
     FROM vw_alcada a LEFT JOIN corretor co USING (id_corretor)
     WHERE a.status_alcada NOT IN ('dentro da alçada','aprovação válida') GROUP BY 1 ORDER BY 3 DESC
"""

INSTRUCOES_SQL = f"""Você converte perguntas de negócio em UMA consulta SQLite somente leitura.
Regras:
- Gere apenas um SELECT (pode começar com WITH). Nunca INSERT, UPDATE, DELETE, PRAGMA, ATTACH ou DDL.
- Use as views vw_* e as colunas descritas; não invente colunas.
- Para contar clientes use id_cliente (deduplicado). Para valores use valor_corrigido e saldo.
- Arredonde valores em R$ com round(x, 2). Traga nomes (projeto, cliente, corretor) em vez de só ids.
- Limite listagens longas a 50 linhas, ordenadas pelo que mais importa.
- Se a pergunta não puder ser respondida com estes dados, devolva sql vazio e explique em "observacao".
Responda em JSON: {{"sql": "...", "observacao": "premissas usadas, em uma frase"}}

ESQUEMA:
{ESQUEMA}
EXEMPLOS:
{EXEMPLOS}"""

INSTRUCOES_RESPOSTA = """Você responde perguntas de negócio de uma incorporadora em português do Brasil.
Use SOMENTE os números da tabela de resultado fornecida; nunca invente nem extrapole.
Seja direto: comece pela resposta, em 1 a 4 frases. Valores no formato R$ 1.234,56 (ou R$ 1,2 mi).
Se a tabela estiver vazia, diga que não há registros para o critério. Se o resultado foi truncado, diga isso.
Mencione a premissa relevante quando ela muda a leitura do número (ex.: "considerando só contratos vigentes")."""


class AssistenteErro(Exception):
    pass


class LLM:
    modelo = "-"
    avisar: Callable[[str], None] | None = None

    def gerar_json(self, sistema: str, prompt: str) -> dict:
        raise NotImplementedError

    def gerar_texto(self, sistema: str, prompt: str) -> str:
        raise NotImplementedError


_FLASH = re.compile(r"^(?:models/)?gemini-(\d+(?:\.\d+)?)-flash(-lite)?$")


def ordenar_modelos(nomes: list[str]) -> list[str]:
    """Modelos Flash estáveis, do mais novo para o mais antigo; Lite por último."""
    achados = []
    for n in nomes:
        m = _FLASH.match(n)
        if m:
            achados.append((bool(m.group(2)), -float(m.group(1)), n.removeprefix("models/")))
    return [n for *_, n in sorted(achados)]


def _eh_timeout(e: Exception) -> bool:
    # A biblioteca muda de cliente HTTP entre versões (httpx, httpx2, aiohttp): reconhece pelo nome.
    return any("Timeout" in c.__name__ for c in type(e).__mro__)


class GeminiLLM(LLM):
    def __init__(self, api_key: str | None = None, modelo: str | None = None):
        from google import genai
        from google.genai import types

        chave = api_key or os.environ.get("GEMINI_API_KEY", "").strip()
        if not chave:
            raise AssistenteErro("Chave do Gemini não configurada. Crie o arquivo .env com GEMINI_API_KEY=... "
                                 "(veja .env.example) e reinicie o app.")
        # Sem as novas tentativas automáticas da biblioteca: as nossas aparecem na tela.
        self.cliente = genai.Client(api_key=chave, http_options=types.HttpOptions(
            timeout=TIMEOUT_CHAMADA_S * 1000, retry_options=types.HttpRetryOptions(attempts=1)))
        fixo = modelo or os.environ.get("GEMINI_MODEL", "").strip()
        self.candidatos = [fixo] if fixo else self._modelos_disponiveis()
        self.modelo = self.candidatos[0]
        self.controla_pensamento = True

    def _modelos_disponiveis(self) -> list[str]:
        from google.genai import errors

        try:
            nomes = [m.name for m in self.cliente.models.list()
                     if "generateContent" in (m.supported_actions or [])]
        except errors.APIError as e:
            raise AssistenteErro(f"Não consegui listar os modelos do Gemini: {e}") from e
        candidatos = ordenar_modelos(nomes)
        if not candidatos:
            raise AssistenteErro("Nenhum modelo Gemini Flash disponível para esta chave. Defina GEMINI_MODEL no .env.")
        return candidatos

    def _aviso(self, texto: str) -> None:
        if self.avisar:
            self.avisar(texto)

    def _config(self, sistema: str, json_mode: bool, pensamento: str):
        from google.genai import types

        cfg = {"system_instruction": sistema, "temperature": 0,
               "response_mime_type": "application/json" if json_mode else None}
        if self.controla_pensamento:
            cfg["thinking_config"] = types.ThinkingConfig(thinking_level=pensamento)
        return types.GenerateContentConfig(**cfg)

    def _chamar(self, sistema: str, prompt: str, json_mode: bool, pensamento: str) -> str:
        from google.genai import errors

        falhas = 0
        while True:
            try:
                resp = self.cliente.models.generate_content(
                    model=self.modelo, contents=prompt, config=self._config(sistema, json_mode, pensamento))
                return resp.text or ""
            except errors.ClientError as e:
                if e.code == 400 and self.controla_pensamento and "thinking" in str(e).lower():
                    self.controla_pensamento = False  # modelo sem nível de raciocínio configurável
                    continue
                sem_cota = e.code == 429 and "limit: 0" in str(e)
                if (e.code == 404 or sem_cota) and self._proximo_modelo(
                        "não disponível" if e.code == 404 else "sem cota gratuita"):
                    continue
                if e.code == 429:
                    raise AssistenteErro("Limite gratuito do Gemini atingido. Aguarde um minuto e tente de novo.") from e
                if e.code == 404:
                    raise AssistenteErro(f"Modelo '{self.modelo}' não encontrado. Ajuste GEMINI_MODEL no .env.") from e
                raise AssistenteErro(f"O Gemini recusou a chamada ({self.modelo}): {e.message}") from e
            except Exception as e:
                if not (isinstance(e, errors.ServerError) or _eh_timeout(e)):
                    raise
                motivo = (f"sobrecarregado ({e.code})" if isinstance(e, errors.ServerError)
                          else f"sem resposta em {TIMEOUT_CHAMADA_S} s")
                falhas += 1
                if falhas < 2:
                    self._aviso(f"{self.modelo} {motivo}; tentando de novo…")
                    time.sleep(ESPERA_SERVIDOR_S)
                    continue
                if self._proximo_modelo(motivo):
                    falhas = 0
                    continue
                raise AssistenteErro(f"O Gemini está indisponível no momento ({self.modelo} {motivo}). "
                                     "Tente de novo em instantes.") from e

    def _proximo_modelo(self, motivo: str) -> bool:
        i = self.candidatos.index(self.modelo)
        if i + 1 >= len(self.candidatos):
            return False
        anterior, self.modelo = self.modelo, self.candidatos[i + 1]
        self._aviso(f"{anterior} {motivo}; usando {self.modelo}.")
        return True

    def gerar_json(self, sistema: str, prompt: str) -> dict:
        texto = self._chamar(sistema, prompt, json_mode=True, pensamento="LOW")
        try:
            return json.loads(texto)
        except json.JSONDecodeError:
            m = re.search(r"\{.*\}", texto, re.S)
            if not m:
                raise AssistenteErro("O modelo não devolveu uma consulta válida. Reformule a pergunta.")
            return json.loads(m.group(0))

    def gerar_texto(self, sistema: str, prompt: str) -> str:
        # Resumir uma tabela não pede raciocínio: o mínimo deixa esta etapa bem mais rápida.
        return self._chamar(sistema, prompt, json_mode=False, pensamento="MINIMAL").strip()


_PERMITIDO = {sqlite3.SQLITE_SELECT, sqlite3.SQLITE_READ, sqlite3.SQLITE_FUNCTION}
_RECURSIVE = getattr(sqlite3, "SQLITE_RECURSIVE", 33)
_PROIBIDO_INICIO = re.compile(r"^\s*(?!select\b|with\b)", re.I)


def _autorizador(acao, arg1, arg2, banco, origem):
    if acao == sqlite3.SQLITE_READ and arg2 == "senha_hash":
        return sqlite3.SQLITE_IGNORE  # volta como NULL
    if acao in _PERMITIDO or acao == _RECURSIVE:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def limpar_sql(sql: str) -> str:
    sql = re.sub(r"^```(?:sql)?|```$", "", (sql or "").strip(), flags=re.I | re.M).strip()
    sql = sql.rstrip().rstrip(";").strip()
    if not sql:
        raise AssistenteErro("Nenhuma consulta foi gerada.")
    if _PROIBIDO_INICIO.match(sql):
        raise AssistenteErro("Só consultas SELECT são permitidas.")
    if ";" in re.sub(r"'[^']*'", "", sql):
        raise AssistenteErro("Só uma consulta por vez é permitida.")
    return sql


def executar(con: sqlite3.Connection, sql: str) -> tuple[pd.DataFrame, bool]:
    """Roda o SELECT com autorizador e tempo-limite. Devolve (resultado, truncado)."""
    sql = limpar_sql(sql)
    limite = time.monotonic() + TEMPO_MAX_S
    con.set_authorizer(_autorizador)
    con.set_progress_handler(lambda: int(time.monotonic() > limite), 10_000)
    try:
        cur = con.execute(sql)
        linhas = cur.fetchmany(MAX_LINHAS + 1)
        colunas = [d[0] for d in cur.description]
    except sqlite3.DatabaseError as e:
        msg = str(e)
        if "interrupted" in msg:
            msg = f"a consulta passou de {TEMPO_MAX_S:g} s"
        elif "not authorized" in msg:
            msg = "a consulta tentou acessar algo não permitido"
        raise sqlite3.DatabaseError(msg) from e
    finally:
        con.set_authorizer(None)
        con.set_progress_handler(None, 0)
    truncado = len(linhas) > MAX_LINHAS
    return pd.DataFrame([tuple(r) for r in linhas[:MAX_LINHAS]], columns=colunas), truncado


@dataclass
class Resposta:
    pergunta: str
    texto: str = ""
    sql: str | None = None
    observacao: str | None = None
    dados: pd.DataFrame = field(default_factory=pd.DataFrame)
    truncado: bool = False
    erro: str | None = None
    tentativas: int = 0
    modelo: str = "-"
    etapas: list[tuple[str, float]] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)

    @property
    def tempo_total(self) -> float:
        return sum(t for _, t in self.etapas)


def _contexto(historico: list[Resposta]) -> str:
    """Últimas 2 perguntas, para continuações como "e por corretor?"."""
    partes = [f"Pergunta anterior: {h.pergunta}\nSQL anterior: {h.sql}" for h in historico[-2:] if h.sql]
    return ("\n\n".join(partes) + "\n\n") if partes else ""


def _tabela_para_llm(df: pd.DataFrame, truncado: bool, max_linhas: int = 40) -> str:
    if df.empty:
        return "(nenhuma linha)"
    txt = df.head(max_linhas).to_csv(index=False)
    extra = len(df) - max_linhas
    if extra > 0 or truncado:
        txt += f"\n(... resultado com {len(df)}{'+' if truncado else ''} linhas; só as primeiras {max_linhas} mostradas)"
    return txt


def perguntar(pergunta: str, usuario: Usuario, llm: LLM, con_leitura: sqlite3.Connection | None = None,
              historico: list[Resposta] | None = None, con_log: sqlite3.Connection | None = None,
              progresso: Callable[[str], None] | None = None) -> Resposta:
    pergunta = pergunta.strip()
    r = Resposta(pergunta=pergunta)
    con = con_leitura or conectar_leitura()
    prompt = f"{_contexto(historico or [])}Pergunta: {pergunta}"

    def avisar(texto: str) -> None:
        r.avisos.append(texto)
        if progresso:
            progresso(texto)

    def etapa(nome: str, fn):
        if progresso:
            progresso(f"{nome}…")
        inicio = time.monotonic()
        try:
            return fn()
        finally:
            r.etapas.append((nome, time.monotonic() - inicio))

    llm.avisar = avisar
    try:
        gerado = etapa("Interpretando a pergunta", lambda: llm.gerar_json(INSTRUCOES_SQL, prompt))
        r.sql, r.observacao = (gerado.get("sql") or "").strip(), gerado.get("observacao")
        r.tentativas = 1
        if not r.sql:
            r.texto = r.observacao or "Não encontrei nos dados como responder a essa pergunta."
            return r
        try:
            r.dados, r.truncado = etapa("Consultando os dados", lambda: executar(con, r.sql))
        except (sqlite3.DatabaseError, AssistenteErro) as e:
            erro = e
            gerado = etapa("Ajustando a consulta", lambda: llm.gerar_json(
                INSTRUCOES_SQL, f"{prompt}\n\nSua consulta anterior:\n{r.sql}\nfalhou com o erro: {erro}\nCorrija-a."))
            r.sql, r.observacao = (gerado.get("sql") or "").strip(), gerado.get("observacao") or r.observacao
            r.tentativas = 2
            r.dados, r.truncado = etapa("Consultando os dados novamente", lambda: executar(con, r.sql))
        r.sql = limpar_sql(r.sql)
        r.texto = etapa("Escrevendo a resposta", lambda: llm.gerar_texto(
            INSTRUCOES_RESPOSTA,
            f"Pergunta: {pergunta}\nPremissa da consulta: {r.observacao or '-'}\nSQL executado:\n{r.sql}\n\n"
            f"Resultado:\n{_tabela_para_llm(r.dados, r.truncado)}"))
    except (AssistenteErro, sqlite3.DatabaseError) as e:
        r.erro = str(e)
        r.texto = f"Não consegui responder: {e}"
    finally:
        llm.avisar = None
        r.modelo = llm.modelo
        _registrar(con_log, usuario, r)
    return r


def _registrar(con_log: sqlite3.Connection | None, usuario: Usuario, r: Resposta) -> None:
    if con_log is None:
        return
    try:
        con_log.execute(
            "INSERT INTO assistente_log (dt_hora, id_usuario, pergunta, sql_gerado, linhas, erro) VALUES (?,?,?,?,?,?)",
            (datetime.now().isoformat(timespec="seconds"), usuario.id_usuario, r.pergunta, r.sql,
             None if r.erro else len(r.dados), r.erro))
    except sqlite3.Error:
        pass
