-- Só acrescenta tabelas, colunas e índices; nenhum registro antigo é alterado.

CREATE TABLE auditoria (
    id_evento     INTEGER PRIMARY KEY,
    dt_hora       TEXT    NOT NULL,
    id_usuario    INTEGER NOT NULL REFERENCES usuario(id_usuario),
    acao          TEXT    NOT NULL CHECK (acao IN
                    ('venda','aprovacao','reprovacao','distrato','cadastro_cliente')),
    entidade      TEXT    NOT NULL,
    id_entidade   INTEGER NOT NULL,
    id_contrato   INTEGER,
    descricao     TEXT    NOT NULL,
    antes_json    TEXT,
    depois_json   TEXT
);
CREATE INDEX ix_auditoria_contrato ON auditoria(id_contrato);
CREATE INDEX ix_auditoria_dt       ON auditoria(dt_hora);

-- Preenchidas só nos contratos criados pela aplicação.
ALTER TABLE contrato ADD COLUMN desconto_pct        REAL;
ALTER TABLE contrato ADD COLUMN alcada_aplicada_pct REAL;
ALTER TABLE contrato ADD COLUMN reprovado_por       INTEGER REFERENCES usuario(id_usuario);
ALTER TABLE contrato ADD COLUMN dt_reprovacao       TEXT;
ALTER TABLE contrato ADD COLUMN motivo_reprovacao   TEXT;
ALTER TABLE contrato ADD COLUMN motivo_distrato     TEXT;

-- Distrato marca a parcela em vez de apagá-la.
ALTER TABLE parcela ADD COLUMN cancelada_em TEXT;

CREATE TABLE assistente_log (
    id_pergunta   INTEGER PRIMARY KEY,
    dt_hora       TEXT    NOT NULL,
    id_usuario    INTEGER NOT NULL REFERENCES usuario(id_usuario),
    pergunta      TEXT    NOT NULL,
    sql_gerado    TEXT,
    linhas        INTEGER,
    erro          TEXT
);

CREATE INDEX ix_contrato_unidade ON contrato(id_unidade);
CREATE INDEX ix_contrato_pessoa  ON contrato(id_pessoa);
CREATE INDEX ix_parcela_chave    ON parcela(id_contrato, tipo, numero, id_parcela);
CREATE INDEX ix_unidade_projeto  ON unidade(id_projeto);
