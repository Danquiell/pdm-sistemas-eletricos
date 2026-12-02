"""Treina o modelo de geração com clima e compara com as versões sem clima.

Treino até 28/02/2026 e teste de 01/03 a 19/08/2026.
Grava modelo_geracao.joblib, usado pela API, e base/resultados.csv.
"""
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor

from geracao import CLIMA, ENTRADAS, USINA, aproveitamento, montar_entradas, pontuar, resumir_usinas

PASTA = Path(__file__).resolve().parent
TESTE = ("2026-03-01", "2026-08-19")


def ler_base():
    base = pd.read_parquet(PASTA / "base" / "base_treino.parquet")
    return base[base["mw_disponibilidade_media"] > 0]


def embaralhar_clima(base):
    """Dá a cada dia o clima de outro dia da mesma usina e do mesmo mês.

    A base está em ordem de usina e dia, então as linhas sorteadas mantêm a ordem dos grupos.
    """
    sorteadas = base.groupby(["id_ons", base["dia"].dt.to_period("M")]).sample(frac=1, random_state=0)
    return base.assign(**{c: sorteadas[c].to_numpy() for c in CLIMA})


def com_treino(dias, usinas):
    return dias[dias["id_ons"].isin(usinas.index)]


def treinar(dias, entradas):
    usinas = resumir_usinas(dias)
    dias = com_treino(dias, usinas)
    x = montar_entradas(dias, usinas)[entradas].to_numpy(float)
    y = aproveitamento(dias).to_numpy()

    def ajustar(quantil):
        return HistGradientBoostingRegressor(
            loss="quantile", quantile=quantil, max_iter=150, min_samples_leaf=50,
            early_stopping=False, random_state=0).fit(x, y)

    # esperado é o valor do meio; só 5% dos dias parecidos devem ficar abaixo do mínimo
    return {"usinas": usinas, "entradas": entradas, "esperado": ajustar(0.5), "minimo": ajustar(0.05)}


def treinar_com_limite(base, entradas, inicio_teste):
    """O limite deixa 2% dos dias dos 3 meses antes do teste acima dele, como no K-Means."""
    inicio_teste = pd.Timestamp(inicio_teste)
    inicio_limite = inicio_teste - pd.DateOffset(months=3)
    anterior = treinar(base[base["dia"] < inicio_limite], entradas)
    dias = base[(base["dia"] >= inicio_limite) & (base["dia"] < inicio_teste)]
    _, pontos = pontuar(anterior, com_treino(dias, anterior["usinas"]))

    modelo = treinar(base[base["dia"] < inicio_teste], entradas)
    modelo["limite"] = float(np.quantile(pontos, 0.98))
    return modelo


def testar(modelo, base, inicio, fim):
    dias = com_treino(base[base["dia"].between(inicio, fim)], modelo["usinas"])
    esperado, pontos = pontuar(modelo, dias)
    # queda simulada: a usina gera metade, sem corte registrado
    _, pontos_queda = pontuar(modelo, dias.assign(mwh_gerado=dias["mwh_gerado"] / 2))
    return {
        "dias": len(dias),
        "erro": round(100 * float(np.abs(aproveitamento(dias) - esperado).mean()), 2),
        "alertas": int((pontos >= modelo["limite"]).sum()),
        "quedas_pct": round(100 * float((pontos_queda >= modelo["limite"]).mean()), 2),
        # comparação justa: o limite muda para todas as versões darem 2% de alertas
        "quedas_com_2pct_alertas": round(100 * float((pontos_queda >= np.quantile(pontos, 0.98)).mean()), 2),
    }


def montar_versoes(base):
    return {"sem clima": (base, USINA),
            "clima embaralhado": (embaralhar_clima(base), ENTRADAS),
            "com clima": (base, ENTRADAS)}


def comparar(base, inicio, fim):
    """Testa as três versões no mesmo período. Devolve a tabela e o modelo com clima."""
    modelos, resultados = {}, {}
    for nome, (dados, entradas) in montar_versoes(base).items():
        modelos[nome] = treinar_com_limite(dados, entradas, inicio)
        resultados[nome] = testar(modelos[nome], dados, inicio, fim)
    tabela = pd.DataFrame.from_dict(resultados, orient="index").rename_axis("versao")
    return tabela, modelos["com clima"]


if __name__ == "__main__":
    tabela, modelo = comparar(ler_base(), *TESTE)
    joblib.dump(modelo, PASTA / "modelo_geracao.joblib", compress=3)
    tabela.to_csv(PASTA / "base" / "resultados.csv")
    print(tabela.to_string())
