-- Nova execução. A janela e o relógio BRT são os mesmos do contrato de replay.
-- Esta view deve ser integrada à view pública somente após o aceite do replay.
-- Molde: o preparar_brasil.py troca @@VIEW@@, @@RUN@@, @@DIA_INI@@ e @@DIA_FIM@@ antes de rodar.
CREATE OR REPLACE VIEW `pdm-sistema-eletrico-2026.sistema_eletrico_gold.@@VIEW@@` AS
SELECT '@@RUN@@' AS replay_run_id, g.*, v.codigo_estacao, v.distancia_km,
 CASE g.tipo_usina WHEN 'EOLIELETRICA' THEN 'EOLICA' WHEN 'FOTOVOLTAICA' THEN 'FOTOVOLTAICA' END AS fonte_cadastro,
 v.congelado_em_utc AS vinculo_congelado_em_utc,
 d.* EXCEPT(replay_run_id,codigo_estacao,dia), FALSE AS clima_usado_no_modelo,
 CASE
   WHEN v.codigo_estacao IS NULL THEN 'SEM_VINCULO'
   WHEN d.replay_run_id IS NULL THEN 'AGUARDANDO_STREAM'
   WHEN (g.tipo_usina='EOLIELETRICA' AND d.fracao_validas_vento>=0.8)
     OR (g.tipo_usina='FOTOVOLTAICA' AND d.fracao_validas_radiacao_08_16>=0.8 AND d.fracao_validas_temperatura>=0.8)
   THEN 'APTO_PARA_CONTEXTO' ELSE 'PARCIAL'
 END AS status_contexto
FROM `pdm-sistema-eletrico-2026.sistema_eletrico_gold.perda_diaria_usina` g
LEFT JOIN `pdm-sistema-eletrico-2026.sistema_eletrico_silver.usina_estacao_brasil_v1` v
 ON g.id_ons=v.id_ons AND g.dia BETWEEN v.inicio AND v.fim
LEFT JOIN `pdm-sistema-eletrico-2026.sistema_eletrico_gold.v_inmet_stream_diario` d
 ON d.replay_run_id='@@RUN@@' AND v.codigo_estacao=d.codigo_estacao AND g.dia=d.dia
WHERE g.dia BETWEEN DATE '@@DIA_INI@@' AND DATE '@@DIA_FIM@@';
