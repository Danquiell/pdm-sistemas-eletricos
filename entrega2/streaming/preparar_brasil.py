"""Extrai o replay nacional do ZIP oficial; usa o vínculo calculado no BigQuery."""
import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import pathlib
import re
import unicodedata
import zipfile
from collections import Counter

from contrato_referencia import METRICAS, limpar_valor

HERE = pathlib.Path(__file__).resolve().parent
P = 'pdm-sistema-eletrico-2026'
RUN_PADRAO = 'brasil_20260301_20260819_v1'
CFG = json.loads((HERE / 'config_projeto.json').read_text(encoding='utf-8'))['replay']
INICIO = CFG['instante_utc_inicio_inclusivo']
FIM = CFG['instante_utc_fim_exclusivo']
DIA_INI = CFG['dia_local_inicio']
DIA_FIM = CFG['dia_local_fim_inclusivo']
RUN_VALIDO = re.compile(r'[a-z0-9][a-z0-9_-]{2,63}')  # mesma regra do produtor.py
PREFIXOS = {
    'temperatura_c': 'TEMPERATURA DO AR - BULBO SECO',
    'vento_velocidade_ms': 'VENTO, VELOCIDADE HORARIA',
    'radiacao_global_kj_m2': 'RADIACAO GLOBAL',
    'precipitacao_mm': 'PRECIPITACAO TOTAL',
}
ARQUIVO = re.compile(
    r'^INMET_[A-Z]+_[A-Z]{2}_([A-Z]\d{3})_.+_\d{2}-\d{2}-\d{4}_A_(\d{2}-\d{2}-\d{4})\.CSV$',
    re.IGNORECASE,
)


def validar_run(run):
    # O run entra em nomes de arquivo, de view e no SQL; só aceita caracteres seguros.
    if not RUN_VALIDO.fullmatch(run):
        raise ValueError(f'run inválido: {run!r} (3 a 64 caracteres: minúsculas, dígitos, _ ou -)')
    return run


def nome_view(run):
    return 'v_energia_inmet_' + validar_run(run).replace('-', '_')


def sha256(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def arquivos_por_estacao(pacote):
    """Usa a última edição de cada série quando o ZIP agrupa vários cortes."""
    series = {}
    for item in pacote.infolist():
        match = ARQUIVO.fullmatch(pathlib.PurePosixPath(item.filename).name)
        if not match:
            continue
        codigo = match[1].upper()
        corte = dt.datetime.strptime(match[2], '%d-%m-%Y').date()
        if codigo in series and corte == series[codigo][0] and item.CRC != series[codigo][1].CRC:
            raise ValueError(f'Duas versões conflitantes de {codigo} com corte em {corte}')
        if codigo not in series or corte > series[codigo][0]:
            series[codigo] = corte, item
    if not series:
        raise ValueError('O ZIP não contém séries horárias automáticas no formato do INMET')
    return series


def normalizar(texto):
    return unicodedata.normalize('NFKD', texto).encode('ascii', 'ignore').decode().strip().upper()


def observacoes(pacote, arquivo, codigo):
    with pacote.open(arquivo) as raw:
        linhas = csv.reader(io.TextIOWrapper(raw, encoding='latin-1', newline=''), delimiter=';')
        for cabecalho in linhas:
            if len(cabecalho) > 2 and normalizar(cabecalho[0]) == 'DATA':
                break
        else:
            raise ValueError(f'Cabeçalho de medições ausente: {arquivo.filename}')
        nomes = [normalizar(nome) for nome in cabecalho]
        colunas = {}
        for campo, prefixo in PREFIXOS.items():
            posicoes = [i for i, nome in enumerate(nomes) if nome.startswith(prefixo)]
            if len(posicoes) != 1:
                raise ValueError(f'Coluna {campo} ausente ou ambígua: {arquivo.filename}')
            colunas[campo] = posicoes[0]
        for linha in linhas:
            if not linha or not linha[0].strip():
                continue
            dia = dt.date.fromisoformat(linha[0].strip().replace('/', '-'))
            if not (INICIO[:10] <= dia.isoformat() <= FIM[:10]):
                continue
            hora = dt.datetime.strptime(linha[1].strip().split()[0].zfill(4), '%H%M').time()
            instante = f'{dia}T{hora.isoformat()}Z'
            if INICIO <= instante < FIM:
                medicoes = {
                    campo: linha[i].strip() or None if i < len(linha) else None
                    for campo, i in colunas.items()
                }
                yield {'codigo_estacao': codigo, 'instante_utc': instante, 'medicoes': medicoes,
                       'arquivo_historico': arquivo.filename}


def gerar_snapshot(archive, estacoes, destino, run):
    validar_run(run)
    destino.mkdir(parents=True, exist_ok=True)
    estacoes = set(estacoes)
    chaves = {}
    cortes = {}
    with zipfile.ZipFile(archive) as pacote:
        series = arquivos_por_estacao(pacote)
        for codigo in sorted(estacoes & series.keys()):
            corte, arquivo = series[codigo]
            cortes[codigo] = corte.isoformat()
            for row in observacoes(pacote, arquivo, codigo):
                chave = row['instante_utc'], codigo
                if chave in chaves:
                    raise ValueError(f'Mais de uma observação horária para {chave}')
                chaves[chave] = row
    if not chaves:
        raise ValueError('Nenhuma estação selecionada tem observações no recorte')
    snapshot = destino / f'snapshot_inmet_{run}.jsonl'
    with snapshot.open('wb') as out:
        for chave in sorted(chaves):
            out.write((json.dumps(chaves[chave], ensure_ascii=False, separators=(',', ':')) + '\n').encode())
    por_estacao = Counter(codigo for _, codigo in chaves)
    uteis = Counter(
        row['codigo_estacao'] for row in chaves.values()
        if any(limpar_valor(c, row['medicoes'][c])[0] is not None for c in METRICAS)
    )
    manifesto = {
        'schema_version': '1.0.0', 'project_id': P, 'replay_run_id': run,
        'snapshot': snapshot.name, 'sha256_arquivo': sha256(snapshot),
        'estacoes': sorted(estacoes), 'n_estacoes': len(estacoes), 'n_eventos': len(chaves),
        'estagio': 'CSV_ORIGINAL',
        'inicio_inclusivo': INICIO, 'fim_exclusivo': FIM,
        'dia_local_inicio': DIA_INI, 'dia_local_fim_inclusivo': DIA_FIM,
        'sha256_zip_inmet': sha256(archive), 'cortes_por_estacao': cortes,
        'eventos_por_estacao': dict(sorted(por_estacao.items())),
        'estacoes_sem_eventos': sorted(estacoes - por_estacao.keys()),
        'estacoes_sem_medicoes_validas': sorted(estacoes - uteis.keys()),
    }
    (destino / f'manifesto_{run}.json').write_text(
        json.dumps(manifesto, ensure_ascii=False, indent=2) + '\n', encoding='utf-8'
    )
    return manifesto


def sql_contexto(run):
    """Preenche o molde do 05 com o run, a view e a janela do config."""
    sql = (HERE / '05_contexto_brasil.sql').read_text(encoding='utf-8')
    for marca, valor in (('@@VIEW@@', nome_view(run)), ('@@RUN@@', run),
                         ('@@DIA_INI@@', DIA_INI), ('@@DIA_FIM@@', DIA_FIM)):
        sql = sql.replace(marca, valor)
    if '@@' in sql:
        raise ValueError('05_contexto_brasil.sql tem marcador sem preencher')
    return sql


def estacoes_bigquery(run):
    from google.cloud import bigquery

    client = bigquery.Client(project=P)
    client.query((HERE / '04_vinculos_brasil.sql').read_text(encoding='utf-8'), location='US').result()
    client.query(sql_contexto(run), location='US').result()
    sql = f"""SELECT DISTINCT codigo_estacao
        FROM `{P}.sistema_eletrico_gold.{nome_view(run)}`
        WHERE codigo_estacao IS NOT NULL ORDER BY 1"""
    return [row.codigo_estacao for row in client.query(sql, location='US').result()]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('zip_inmet', type=pathlib.Path)
    parser.add_argument('--diretorio', type=pathlib.Path, default=HERE)
    parser.add_argument('--estacoes', type=pathlib.Path, help='Lista JSON para geração local sem GCP')
    parser.add_argument('--run-id', default=RUN_PADRAO,
                        help=f'ID do replay (padrão: {RUN_PADRAO}); nomeia snapshot, manifesto e view')
    args = parser.parse_args()
    try:
        validar_run(args.run_id)
    except ValueError as erro:
        parser.error(str(erro))
    estacoes = (json.loads(args.estacoes.read_text(encoding='utf-8'))
                if args.estacoes else estacoes_bigquery(args.run_id))
    manifesto = gerar_snapshot(args.zip_inmet, estacoes, args.diretorio, args.run_id)
    print(json.dumps(manifesto, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
