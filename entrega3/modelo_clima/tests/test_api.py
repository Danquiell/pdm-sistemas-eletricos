"""Testes da API com os dois modelos. Não acessam o GCP."""
import json
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

import app as api
from geracao import aproveitamento, pontuar

PASTA = Path(__file__).resolve().parents[1]
CASOS = json.loads((PASTA / "tests" / "casos_conhecidos.json").read_text())
EVENTOS = {(e["id_ons"], e["dia"]): e for e in map(json.loads, (PASTA / "eventos.jsonl").open())}
POUCO_VENTO = EVENTOS["CJU_BACAN", "2026-08-08"]
VENTO_BOM = EVENTOS["CJU_BACAN", "2026-08-16"]
cliente = TestClient(api.app)


def geracao(evento):
    resposta = cliente.post("/v2/predict", json=evento)
    assert resposta.status_code == 200, resposta.text
    return resposta.json()["geracao"]


def test_o_clima_muda_a_resposta():
    com_pouco_vento, com_vento_bom = geracao(POUCO_VENTO), geracao(VENTO_BOM)
    diferenca = com_pouco_vento["aproveitamento_real_pct"] - com_vento_bom["aproveitamento_real_pct"]
    assert abs(diferenca) < 2
    assert com_pouco_vento["alerta"] is False
    assert com_vento_bom["alerta"] is True
    # o mesmo dia, com o clima do dia de pouco vento, deixa de ser alerta
    assert geracao({**VENTO_BOM, "clima": POUCO_VENTO["clima"]})["alerta"] is False


def test_corte_registrado_nao_conta_como_queda():
    dias = pd.DataFrame({"mwh_gerado": [100.0, 40.0], "mwh_perdido": [0.0, 60.0],
                         "mw_disponibilidade_media": [10.0, 10.0]})
    assert aproveitamento(dias).nunique() == 1


def test_api_e_treino_fazem_a_mesma_conta():
    amostra = list(EVENTOS.items())[::20]
    avaliados = {chave: g for chave, e in amostra if (g := geracao(e))["status"] == "AVALIADO"}
    assert avaliados
    dias = pd.DataFrame([{**EVENTOS[c], **EVENTOS[c]["features"], **EVENTOS[c]["clima"]} for c in avaliados])
    esperado, pontos = pontuar(api.modelo_geracao, dias)
    respostas = pd.DataFrame(avaliados.values())
    assert respostas["aproveitamento_esperado_pct"].to_numpy() == pytest.approx(100 * esperado, abs=0.051)
    assert (respostas["alerta"] == (pontos >= api.modelo_geracao["limite"])).all()


@pytest.mark.parametrize("mudanca, status", [
    ({"dia": None}, "FALTA_USINA_OU_DIA"),
    ({"id_ons": "NAO_EXISTE"}, "USINA_SEM_TREINO"),
    ({"features": {**VENTO_BOM["features"], "tipo_usina": "FOTOVOLTAICA"}}, "TIPO_DIFERENTE_DO_TREINO"),
    ({"features": {**VENTO_BOM["features"], "mw_disponibilidade_media": 0}}, "SEM_POTENCIA_DISPONIVEL"),
    ({"clima": None}, "SEM_CLIMA"),
])
def test_explica_quando_nao_da_para_avaliar(mudanca, status):
    assert geracao({**VENTO_BOM, **mudanca}) == {"status": status}


@pytest.mark.parametrize("campo, valor", [("mwh_gerado", -1), ("mwh_gerado", "10"), ("outro", 1)])
def test_recusa_dado_errado(campo, valor):
    evento = {**VENTO_BOM, "features": {**VENTO_BOM["features"], campo: valor}}
    assert cliente.post("/v2/predict", json=evento).status_code == 422


def test_v1_continua_no_formato_da_entrega_2():
    evento = {k: v for k, v in VENTO_BOM.items() if k != "clima"}
    assert set(cliente.post("/v1/predict", json=evento).json()) == {
        "schema_version", "request_id", "id_ons", "dia", "replay_run_id", "modelo",
        "predicao", "contexto_inmet", "respondido_em_utc"}


@pytest.mark.parametrize("rota", ["/v1/predict", "/v2/predict"])
def test_kmeans_igual_ao_bigquery(rota):
    for caso in CASOS:
        predicao = cliente.post(rota, json={"features": caso["features"]}).json()["predicao"]
        esperado = caso["esperado"]
        assert predicao["is_anomaly"] == esperado["is_anomaly"]
        assert predicao["centroid_id"] == esperado["centroid_id"]
        assert predicao["normalized_distance"] == pytest.approx(esperado["normalized_distance"], abs=1e-6)
