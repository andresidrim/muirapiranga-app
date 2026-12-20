"""Cria data/app.db a partir da base original e aplica migrações e views. Uso: python db/setup.py [--reset]"""
import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ))

from db import tratamento  # noqa: E402

ORIGINAL = RAIZ / "data" / "muirapiranga_case.db"
DESTINO_PADRAO = RAIZ / "data" / "app.db"
MIGRACOES = RAIZ / "db" / "migrations"


def aplicar_migracoes(con: sqlite3.Connection) -> list[str]:
    con.execute(
        "CREATE TABLE IF NOT EXISTS schema_migrations (nome TEXT PRIMARY KEY, aplicada_em TEXT NOT NULL)"
    )
    feitas = {r[0] for r in con.execute("SELECT nome FROM schema_migrations")}
    aplicadas = []
    for arq in sorted(MIGRACOES.glob("*.sql")):
        if arq.name in feitas:
            continue
        con.executescript(arq.read_text(encoding="utf-8"))
        con.execute(
            "INSERT INTO schema_migrations VALUES (?, ?)",
            (arq.name, datetime.now().isoformat(timespec="seconds")),
        )
        con.commit()
        aplicadas.append(arq.name)
    return aplicadas


def preparar(destino: Path = DESTINO_PADRAO, reset: bool = False) -> Path:
    if not ORIGINAL.exists():
        sys.exit(f"Base original não encontrada em {ORIGINAL}")
    if reset and destino.exists():
        destino.unlink()
    if not destino.exists():
        shutil.copyfile(ORIGINAL, destino)
        print(f"Cópia de trabalho criada: {destino}")

    con = sqlite3.connect(destino)
    try:
        novas = aplicar_migracoes(con)
        if novas:
            print("Migrações aplicadas:", ", ".join(novas))
        tratamento.aplicar(con)
        print("Views de tratamento atualizadas.")
    finally:
        con.close()
    return destino


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--reset", action="store_true", help="recria o banco de trabalho do zero")
    p.add_argument("--destino", type=Path, default=DESTINO_PADRAO)
    a = p.parse_args()
    preparar(a.destino, a.reset)
