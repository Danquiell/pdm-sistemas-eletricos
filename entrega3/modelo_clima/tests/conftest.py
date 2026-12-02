import pytest

import app as api
from contexto import ContextoInmet


@pytest.fixture(autouse=True)
def sem_bigquery(monkeypatch):
    monkeypatch.setattr(api, "contexto", ContextoInmet(consultar=lambda execucao: {}))
