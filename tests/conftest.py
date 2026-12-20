import shutil

import pytest

from app.core.auth import Usuario
from app.core.db import conectar
from db.setup import preparar


@pytest.fixture(scope="session")
def base_preparada(tmp_path_factory):
    return preparar(tmp_path_factory.mktemp("base") / "app.db", reset=True)


@pytest.fixture
def con(base_preparada, tmp_path):
    destino = tmp_path / "app.db"
    shutil.copyfile(base_preparada, destino)
    c = conectar(destino)
    yield c
    c.close()


def _usuario(con, id_usuario):
    r = con.execute("SELECT id_usuario, nome, email, perfil FROM usuario WHERE id_usuario = ?",
                    (id_usuario,)).fetchone()
    return Usuario(*r)


@pytest.fixture
def carla(con):      # comercial, alçada atual 3% (5% até 30/06/2025)
    return _usuario(con, 1)


@pytest.fixture
def rui(con):        # comercial
    return _usuario(con, 2)


@pytest.fixture
def lia(con):        # gerente_comercial, alçada atual 8% (10% até 30/06/2025)
    return _usuario(con, 3)


@pytest.fixture
def otavio(con):     # diretoria, 100%
    return _usuario(con, 4)


@pytest.fixture
def bia(con):        # financeiro, sem alçada
    return _usuario(con, 5)


@pytest.fixture
def unidade_livre(con):
    r = con.execute("SELECT id_unidade, preco_tabela FROM vw_unidade "
                    "WHERE situacao_efetiva = 'disponivel' ORDER BY id_unidade LIMIT 1").fetchone()
    return r["id_unidade"], r["preco_tabela"]


@pytest.fixture
def cliente(con):
    return con.execute("SELECT id_pessoa FROM pessoa_canonica WHERE id_pessoa = id_canonico "
                       "ORDER BY id_pessoa LIMIT 1").fetchone()[0]
