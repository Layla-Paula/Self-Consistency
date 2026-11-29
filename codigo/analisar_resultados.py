"""Auditoria offline dos resultados; não consulta o Ollama nem altera originais"""
# Uso deepcopy para separar inclusive listas e dicionários internos
import copy
import json
import sys
from codigo.self_consistency.votacao import voto_majoritario
from codigo.self_consistency.votacao import normalizar_voto_gsm8k
from pathlib import Path

# Reutilizo os mesmos extratores e critérios de avaliação do projeto.
from codigo.utils import extrair_letra_resposta, extrair_resposta_numerica, comparar_numeros
from codigo.avaliacao.avaliacao_censo import _criterios_censo


# CONFIGURAÇÕES E CAMINHOS

# Localizo a raiz do projeto a partir deste arquivo, não do terminal.
RAIZ = Path(__file__).resolve().parents[1]
PASTA_RESULTADOS = RAIZ / 'resultados'
# Separo os arquivos auditados dos resultados originais.
PASTA_METRICAS = PASTA_RESULTADOS / 'metricas' / 'auditorias'
TECNICAS = ('few_shot', 'chain_of_thought', 'self_consistency')
DATASETS = ('gsm8k', 'aqua_rat', 'censo')



# LOCALIZAÇÃO DOS RESULTADOS

def encontrar_arquivos():
    arquivos = []
    # Percorro as nove combinações de técnica e conjunto de dados.
    for tecnica in TECNICAS:
        for dataset in DATASETS:
            pasta = PASTA_RESULTADOS / tecnica / dataset
            if pasta.is_dir():
                # Busco JSON também nas subpastas, excluindo arquivos auditados.
                arquivos.extend(p for p in pasta.rglob('*.json')
                                if not p.name.endswith('.auditado.json'))
    # Elimino caminhos duplicados e organizo a lista.
    return sorted(set(arquivos))



# REAVALIAÇÃO OBJETIVA DO CENSO

def reavaliar_censo(questao):
    """Veredito sempre booleano; sem juiz, não simula uma avaliação semântica."""
    # Recupero a resposta já armazenada, sem consultar o modelo.
    resposta = str(questao.get('resposta') or '').strip()
    if not resposta:
        # Distingo o acerto (False) da possibilidade de validação (True).
        return False, 'Resposta ausente.', 'resposta_vazia', True
    # Forneço apenas os dados necessários à rubrica objetiva.
    dados_questao = {
        'id': questao.get('id'),
        'gabarito': questao.get('gabarito', ''),
    }
    resultado = _criterios_censo(dados_questao, resposta)
    if resultado is not None:
        return bool(resultado['acertou']), resultado.get('motivo', ''), 'rubrica_objetiva_censo', True
    # Se a rubrica não se aplica, preservo o veredito anterior, sem confirmá-lo.
    anterior = questao.get('acertou')
    if isinstance(anterior, bool):
        return anterior, questao.get('motivo') or 'Veredito original preservado.', 'veredito_original_nao_revalidado', False
    # Registro erro conservador quando não existe veredito anterior.
    return False, 'Sem rubrica aplicável e sem veredito anterior: erro conservador.', 'sem_veredito_anterior', False



# AUDITORIA DE UM ARQUIVO

def analisar(caminho):
    # Leio o JSON e crio uma cópia profunda para preservar o objeto original.
    caminho = Path(caminho).resolve()
    original = json.loads(caminho.read_text(encoding='utf-8'))
    dados = copy.deepcopy(original)
    dataset = dados.get('dataset')
    tecnica = dados.get('tecnica')
    if dataset not in DATASETS or tecnica not in TECNICAS:
        raise ValueError(f'Dataset ou técnica desconhecidos: {dataset!r}, {tecnica!r}')
    # Escolho o extrator matemático; o Censo tem tratamento separado.
    extrator = extrair_letra_resposta if dataset == 'aqua_rat' else extrair_resposta_numerica
    alteracoes = []
    nao_revalidados = []

    # ------------------------------------------------------------
    # Reextração e votação dos conjuntos matemáticos
    # ------------------------------------------------------------
    for questao in dados.get('resultados', []):
        identificador = questao.get('id')
        amostras = questao.get('amostras') or []
        if dataset != 'censo':
            if amostras:
                # Reextraio cada geração armazenada, sem repetir a inferência.
                for amostra in amostras:
                    antigo = amostra.get('resposta_extraida', '')
                    novo = extrator(amostra.get('resposta_completa') or '') if not amostra.get('falha_tecnica') else ''
                    if novo != antigo:
                        # Registro a diferença para permitir rastrear a alteração.
                        alteracoes.append({'id': identificador, 'amostra': amostra.get('amostra'), 'antes': antigo, 'depois': novo})
                    amostra['resposta_extraida'] = novo
                respostas = [a.get('resposta_extraida', '') for a in amostras]
                # Refaço a votação; normalizo números somente no GSM8K.
                votacao = voto_majoritario(
                    respostas,
                    normalizar_voto=normalizar_voto_gsm8k if dataset == 'gsm8k' else None,
                )
                resposta = votacao['vencedora']
                # Atualizo os campos da votação na cópia auditada.
                questao.update({
                    'respostas_extraidas': respostas,
                    'distribuicao_votos': votacao['distribuicao'],
                    'resposta_modelo': resposta,
                    'resposta': resposta,
                    'votos_resposta_modelo': votacao['votos'],
                    'houve_empate': votacao['houve_empate'],
                    'total_respostas_validas': votacao['total_respostas_validas'],
                    'metodo_votacao': votacao['metodo_votacao'],
                })
            else:
                # Nas gerações únicas, utilizo diretamente o texto bruto salvo.
                texto = questao.get('texto_modelo')
                if texto is None:
                    # Sem texto bruto não é possível refazer a extração.
                    nao_revalidados.append(identificador)
                else:
                    novo = extrator(texto)
                    antigo = questao.get('resposta', '')
                    if novo != antigo:
                        alteracoes.append({'id': identificador, 'antes': antigo, 'depois': novo})
                    questao['resposta'] = novo
            # Comparo com o gabarito apenas quando não há falha técnica.
            resposta = questao.get('resposta') or ''
            questao['resposta_valida'] = bool(resposta)
            if not questao.get('falha_tecnica'):
                gabarito = questao.get('gabarito', '')
                questao['acertou'] = (resposta == gabarito) if dataset == 'aqua_rat' else (bool(resposta) and comparar_numeros(resposta, gabarito))
        else:
            # Preservo a seleção original do Censo, sem refazer sua votação.
            questao['resposta_valida'] = bool(questao.get('resposta'))
            acertou, motivo, metodo, validado = reavaliar_censo(questao)
            questao['acertou'] = acertou
            questao['motivo'] = motivo
            questao['metodo_avaliacao'] = metodo
            questao['revisao_necessaria'] = not validado
            if not validado:
                nao_revalidados.append(identificador)
            # Distingo falha de avaliação de falha de geração pela descrição.
            if questao.get('falha_tecnica') and 'veredito' in str(questao.get('motivo_falha_tecnica', '')).lower():
                questao['falha_tecnica'] = False
                questao['motivo_falha_tecnica'] = None

    # ------------------------------------------------------------
    # Recálculo das métricas e registro da auditoria
    # ------------------------------------------------------------
    resultados = dados.get('resultados', [])
    falhas = [q for q in resultados if q.get('falha_tecnica')]
    # Nesta versão, incluo todas as questões sem falha técnica, mesmo pendentes.
    avaliadas = [q for q in resultados if not q.get('falha_tecnica')]
    acertos = sum(q.get('acertou') is True for q in avaliadas)
    erros = len(avaliadas) - acertos
    # Preservo as métricas anteriores e registro as diferenças de extração.
    dados['auditoria'] = {
        'tipo': 'reanálise_offline', 'arquivo_origem': str(caminho),
        'metricas_originais': original.get('metricas', {}),
        'alteracoes_extracao': alteracoes,
        'ids_nao_revalidados_offline': nao_revalidados,
        'observacao': ('Censo sem rubrica objetiva mantém veredito anterior; não houve nova avaliação semântica. '
                       'Resultados históricos do Censo preservam a seleção original: não é possível refazer '
                       'agrupamentos semânticos somente a partir do vencedor armazenado.'),
    }
    # Copio os campos antigos e substituo apenas as métricas abaixo.
    dados['metricas'] = {
        **original.get('metricas', {}),
        'questoes_executadas': len(resultados),
        'questoes_avaliadas': len(avaliadas),
        'acertos': acertos, 'erros': erros,
        'falhas_tecnicas': len(falhas),
        'acuracia_percentual': round(100 * acertos / len(avaliadas), 2) if avaliadas else None,
        'revisoes_necessarias': len(nao_revalidados),
    }
    # ------------------------------------------------------------
    # Salvamento da cópia auditada
    # ------------------------------------------------------------
    destino_dir = PASTA_METRICAS / tecnica / dataset
    destino_dir.mkdir(parents=True, exist_ok=True)
    # Preservo as subpastas das configurações para reduzir colisões de nomes.
    try:
        relativo = caminho.relative_to(PASTA_RESULTADOS / tecnica / dataset)
        destino = destino_dir / relativo.parent / (caminho.stem + '.auditado.json')
    except ValueError:
        # Se o arquivo veio de fora da pasta esperada, uso apenas seu nome.
        destino = destino_dir / (caminho.stem + '.auditado.json')
    destino.parent.mkdir(parents=True, exist_ok=True)
    # Salvo em outro caminho; uma auditoria anterior no mesmo destino pode ser substituída.
    destino.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding='utf-8')
    print(f'{tecnica}/{dataset}: {acertos}/{len(avaliadas)} = {dados["metricas"]["acuracia_percentual"]}%')
    print(f'Extrações alteradas: {len(alteracoes)} | Sem revalidação offline: {len(nao_revalidados)}')
    print(f'Salvo em: {destino}\n')
    return destino



# EXECUÇÃO PELO TERMINAL

def main():
    # Aceito um arquivo específico ou busco todos os resultados automaticamente.
    arquivos = [Path(sys.argv[1])] if len(sys.argv) == 2 else encontrar_arquivos()
    if not arquivos:
        print('Nenhum JSON de resultados encontrado.')
        return
    falhas = []
    for arquivo in arquivos:
        try:
            analisar(arquivo)
        except (OSError, ValueError, KeyError, TypeError) as erro:
            # Registro o erro de um arquivo e continuo com os demais.
            falhas.append((str(arquivo), str(erro)))
            print(f'ERRO em {arquivo}: {erro}')
    print(f'Arquivos: {len(arquivos)} | Falhas de análise: {len(falhas)}')
    if falhas:
        # Informo ao sistema operacional que houve falha no processamento.
        raise SystemExit(1)


if __name__ == '__main__':
    # Valido a quantidade de argumentos antes de iniciar a auditoria.
    if len(sys.argv) > 2:
        raise SystemExit('Uso: python -m codigo.analisar_resultados [arquivo.json]')
    main()
