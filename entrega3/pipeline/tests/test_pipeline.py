"""Testa a chamada à API e a linha gravada. Não acessa o GCP."""
import json
import re
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import apache_beam as beam
import pytest
from apache_beam.testing.test_pipeline import TestPipeline
from apache_beam.testing.util import assert_that

from pipeline import ChamarApi
from publicar import escolher

PASTA = Path(__file__).resolve().parents[1]
COLUNAS = set(re.findall(r"^  (\w+) [A-Z0-9]+", (PASTA / "tabela.sql").read_text().split("PARTITION")[0], re.M))
EVENTO = {"id_ons": "USINA", "dia": "2026-08-05", "features": {}, "clima": {"vento_ms": 4.3}}
RESPOSTA = {
    "predicao": {"is_anomaly": False, "normalized_distance": 1.06},
    "geracao": {"status": "AVALIADO", "alerta": True, "aproveitamento_real_pct": 9.2,
                "aproveitamento_esperado_pct": 80.1, "pontuacao": 2.0, "limite": 1.4},
}


@pytest.fixture
def api():
    """API de mentira. Cada pedido recebe o próximo código da lista, e o último se repete."""
    class Servidor(BaseHTTPRequestHandler):
        codigos = [200]
        pedidos = []

        def do_POST(self):
            self.pedidos.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            self.send_response(self.codigos.pop(0) if len(self.codigos) > 1 else self.codigos[0])
            self.end_headers()
            self.wfile.write(json.dumps(RESPOSTA).encode())

        def log_message(self, *args):
            pass

    servidor = HTTPServer(("localhost", 0), Servidor)
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    Servidor.url = f"http://localhost:{servidor.server_port}"
    yield Servidor
    servidor.shutdown()


def rodar(url, mensagem, conferir):
    def conferir_linha(linhas):
        assert len(linhas) == 1
        assert set(linhas[0]) <= COLUNAS
        conferir(linhas[0])

    with TestPipeline() as p:
        linhas = (p | beam.Create([mensagem])
                  | beam.Map(lambda m: beam.window.TimestampedValue(m, 1785900000))
                  | beam.ParDo(ChamarApi(url)))
        assert_that(linhas, conferir_linha)


def test_junta_a_resposta_ao_evento(api):
    def conferir(linha):
        assert json.loads(linha["evento"]) == EVENTO
        assert linha["geracao_alerta"] is True
        assert linha["vento_ms"] == 4.3
        assert "erro" not in linha

    rodar(api.url, json.dumps(EVENTO).encode(), conferir)
    assert api.pedidos == [EVENTO]


def test_tenta_de_novo_quando_a_api_falha(api):
    api.codigos = [503, 200]
    rodar(api.url, json.dumps(EVENTO).encode(), lambda linha: linha["geracao_alerta"] or pytest.fail())
    assert len(api.pedidos) == 2


@pytest.mark.parametrize("codigo, mensagem", [(422, json.dumps(EVENTO).encode()), (200, b"isto nao e json")])
def test_guarda_o_erro_e_continua(api, codigo, mensagem):
    api.codigos = [codigo]

    def conferir(linha):
        assert linha["erro"]
        assert linha["evento"] == mensagem.decode()

    rodar(api.url, mensagem, conferir)


def test_escolhe_os_eventos_por_dia_e_usina():
    assert len(list(escolher(["2026-08-01"]))) == 234
    uma_usina = [json.loads(e) for e in escolher(["2026-08-08", "2026-08-16"], "CJU_BACAN")]
    assert [e["dia"] for e in uma_usina] == ["2026-08-08", "2026-08-16"]
    assert not list(escolher(["2026-09-01"]))
