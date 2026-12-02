"""Modelo que estima quanto a usina deveria gerar com o clima do dia.

O treino (treinar.py) e a API (app.py) usam as funções deste arquivo.
"""
import numpy as np
import pandas as pd

USINA = ["eolica", "uf", "epoca_sen", "epoca_cos", "mw_disponibilidade_media", "media", "desvio"]
CLIMA = ["temperatura_c", "vento_ms", "radiacao_kj_m2", "chuva_mm",
         "vento_cubico_ms", "vento_max_ms", "vento_8h_16h_ms", "temperatura_max_c"]
# nestas medidas, o modelo também usa a diferença para o normal da usina
COM_NORMAL = ["temperatura_c", "vento_ms", "radiacao_kj_m2"]
ENTRADAS = USINA + CLIMA + [f"{c}_dif" for c in COM_NORMAL]
MENOR_FAIXA = 0.02  # evita dividir por quase zero (valor arbitrário)
MINIMO_DIAS = 30    # dias de treino por usina (valor arbitrário)


def aproveitamento(dias):
    """Parte da energia disponível que foi gerada ou cortada. O corte não conta como queda."""
    energia = dias["mwh_gerado"] + dias["mwh_perdido"]
    return (energia / (24 * dias["mw_disponibilidade_media"])).clip(0, 2)


def resumir_usinas(dias):
    """Calcula o normal de cada usina com os dias de treino."""
    grupos = dias.assign(real=aproveitamento(dias)).groupby("id_ons")
    usinas = grupos.agg(tipo_usina=("tipo_usina", "first"), id_estado=("id_estado", "first"),
                        dias=("dia", "size"), media=("real", "mean"), desvio=("real", "std"))
    usinas = usinas.join(grupos[COM_NORMAL].mean().add_suffix("_normal"))
    usinas["uf"] = usinas["id_estado"].astype("category").cat.codes
    usinas["eolica"] = (usinas["tipo_usina"] == "EOLIELETRICA").astype(int)
    return usinas[usinas["dias"] >= MINIMO_DIAS]


def montar_entradas(dias, usinas):
    x = dias[["dia", "mw_disponibilidade_media", *CLIMA]].reset_index(drop=True)
    x = x.join(usinas.loc[dias["id_ons"]].reset_index(drop=True))
    angulo = 2 * np.pi * pd.to_datetime(x["dia"]).dt.dayofyear / 365.25
    x["epoca_sen"], x["epoca_cos"] = np.sin(angulo), np.cos(angulo)
    for c in COM_NORMAL:
        x[f"{c}_dif"] = x[c] - x[f"{c}_normal"]
    return x


def pontuar(modelo, dias):
    """Quanto maior a pontuação, mais abaixo do esperado a usina ficou."""
    x = montar_entradas(dias, modelo["usinas"])[modelo["entradas"]].to_numpy(float)
    esperado = modelo["esperado"].predict(x)
    faixa = np.maximum(np.abs(esperado - modelo["minimo"].predict(x)), MENOR_FAIXA)
    return esperado, (esperado - aproveitamento(dias).to_numpy()) / faixa


def motivo_para_nao_avaliar(usinas, id_ons, dia, features, clima):
    if not id_ons or not dia:
        return "FALTA_USINA_OU_DIA"
    if id_ons not in usinas.index:
        return "USINA_SEM_TREINO"
    if usinas.loc[id_ons, "tipo_usina"] != features["tipo_usina"]:
        return "TIPO_DIFERENTE_DO_TREINO"
    if features["mw_disponibilidade_media"] <= 0:
        return "SEM_POTENCIA_DISPONIVEL"
    if clima is None:
        return "SEM_CLIMA"
    return None


def avaliar_dia(modelo, id_ons, dia, features, clima):
    motivo = motivo_para_nao_avaliar(modelo["usinas"], id_ons, dia, features, clima)
    if motivo:
        return {"status": motivo}
    linha = pd.DataFrame([{"id_ons": id_ons, "dia": dia, **features, **clima}]).astype(
        dict.fromkeys(CLIMA, float))
    esperado, pontos = pontuar(modelo, linha)
    return {
        "status": "AVALIADO",
        "alerta": bool(pontos[0] >= modelo["limite"]),
        "aproveitamento_real_pct": round(100 * float(aproveitamento(linha)[0]), 1),
        "aproveitamento_esperado_pct": round(100 * float(esperado[0]), 1),
        "pontuacao": round(float(pontos[0]), 3),
        "limite": round(modelo["limite"], 3),
    }
