import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

RAIZ = Path(__file__).resolve().parents[2]
DB_PADRAO = RAIZ / "data" / "app.db"


def caminho_db() -> Path:
    return Path(os.environ.get("MUIRA_DB", DB_PADRAO))


def conectar(caminho: Path | str | None = None) -> sqlite3.Connection:
    con = sqlite3.connect(caminho or caminho_db(), isolation_level=None, timeout=10,
                          check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA foreign_keys = ON")
    return con


def conectar_leitura(caminho: Path | str | None = None) -> sqlite3.Connection:
    """Somente leitura (modo ro + query_only). Usada pelo assistente."""
    uri = f"file:{Path(caminho or caminho_db()).as_posix()}?mode=ro"
    con = sqlite3.connect(uri, uri=True, timeout=10, check_same_thread=False)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA query_only = ON")
    return con


@contextmanager
def transacao(con: sqlite3.Connection):
    # IMMEDIATE trava a escrita já no início: evita vender a mesma unidade duas vezes.
    con.execute("BEGIN IMMEDIATE")
    try:
        yield con
    except BaseException:
        con.execute("ROLLBACK")
        raise
    else:
        con.execute("COMMIT")
