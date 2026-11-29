"""Análise complementar das amostras da Self-Consistency, sem inferência, investigar como a quantidade de amostras influencia a acurácia da Self-Consistency, sem realizar novas consultas ao modelo
"""

# Reutilizo a normalização e a votação do projeto para manter o critério de consenso
from codigo.self_consistency.votacao import normalizar_voto_gsm8k, voto_majoritario
# Reutilizo a comparação numérica com o gabarito.
from codigo.utils import comparar_numeros


# VOTAÇÃO E AVALIAÇÃO INDIVIDUAL

def votar(respostas, dataset):
    """Usa a MESMA votação dos experimentos (votacao.voto_majoritario); empate = primeira geração."""
    # Escolho a normalização numérica no GSM8K e padronizo letras no AQuA-RAT.
    normalizador = normalizar_voto_gsm8k if dataset == 'gsm8k' else (lambda x: str(x).strip().upper())
    # Materializo as respostas em uma lista e conto os votos sem consultar o gabarito.
    v = voto_majoritario(list(respostas), normalizador)
    # Retorno apenas os indicadores necessários para esta análise.
    # Converto uma vencedora vazia em None para identificar ausência de voto.
    return {'resposta': v['vencedora'] or None, 'votos': v['votos'], 'empate': v['houve_empate'],
            'validas': v['total_respostas_validas']}


def _certa(resposta, gabarito, dataset):
    # Considero respostas ausentes ou compostas apenas por espaços como erros.
    if not resposta or not str(resposta).strip():
        return False
    # Comparo as alternativas após padronizar caixa e espaços.
    if dataset == 'aqua_rat':
        return str(resposta).strip().upper() == str(gabarito).strip().upper()
    # Nos problemas numéricos, utilizo a comparação já implementada em utils.
    return bool(comparar_numeros(str(resposta), str(gabarito)))


# ANÁLISE DAS AMOSTRAS ARMAZENADAS

def analisar(execucao):
    """Avalia as primeiras k amostras nas mesmas questões completas para cada k."""
    # Restrinjo a análise à técnica que possui múltiplas gerações.
    if execucao['tecnica'] != 'self_consistency':
        return None
    dataset = execucao['dataset']
    # Não aplico comparação matemática às respostas abertas do Censo.
    if dataset not in ('gsm8k', 'aqua_rat'):
        return {'disponivel': False, 'motivo': 'Censo exige avaliação semântica e revisão humana.'}
    # Excluo questões com falha técnica e mantenho apenas listas não vazias de amostras.
    questoes = [q for q in execucao['questoes'] if not q.get('falha_tecnica')]
    com_amostras = [q for q in questoes if isinstance(q.get('amostras'), list) and q['amostras']]
    if not com_amostras:
        return {'disponivel': False, 'motivo': 'Nenhuma amostra registrada.'}
    # Descubro o maior número observado de amostras, não necessariamente o planejado.
    maximo = max(len(q['amostras']) for q in com_amostras)

    # ------------------------------------------------------------
    # Curva com quantidade variável de questões
    # ------------------------------------------------------------
    linhas = []
    # Avalio cada prefixo de tamanho k, começando pela primeira geração.
    for k in range(1, maximo + 1):
        # Incluo somente questões que possuem pelo menos k registros.
        elegiveis = [q for q in com_amostras if len(q['amostras']) >= k]
        acertos = empates = sem_voto = 0
        for q in elegiveis:
            # Uso o fatiamento [:k] para recuperar as primeiras k amostras na ordem armazenada.
            respostas = [a.get('resposta_extraida') for a in q['amostras'][:k]]
            voto = votar(respostas, dataset)
            # Comparo a vencedora com o gabarito somente depois da votação.
            # Somo booleanos: True equivale a 1 e False a 0.
            acertos += _certa(voto['resposta'], q.get('gabarito'), dataset)
            empates += voto['empate']
            sem_voto += voto['resposta'] is None
        n = len(elegiveis)
        # Registro a acurácia como proporção entre 0 e 1, não como percentual.
        linhas.append({'k': k, 'questoes': n, 'acertos': acertos,
                       'acuracia': acertos / n if n else None,
                       'empates': empates, 'sem_voto': sem_voto})

    # ------------------------------------------------------------
    # Acurácia individual e potencial de acerto
    # ------------------------------------------------------------
    # Avalio cada amostra separadamente, inclusive respostas vazias.
    unicas = [_certa(a.get('resposta_extraida'), q.get('gabarito'), dataset)
              for q in com_amostras for a in q['amostras']]
    # Conto questões com pelo menos uma amostra correta; uso o gabarito apenas
    # para medir esse potencial retrospectivo, não para selecionar a vencedora.
    teto = sum(any(_certa(a.get('resposta_extraida'), q.get('gabarito'), dataset) for a in q['amostras'])
               for q in com_amostras)
    # Uso id() para identificar os objetos Python incluídos, não os IDs do dataset.
    usadas = {id(q) for q in com_amostras}
    # Registro os identificadores do dataset das questões que ficaram de fora.
    excluidas = [q['id'] for q in execucao['questoes'] if id(q) not in usadas]
    # Identifico os diferentes tamanhos das listas de amostras.
    tamanhos = sorted({len(q['amostras']) for q in com_amostras})

    # ------------------------------------------------------------
    # Curva com o mesmo conjunto de questões
    # ------------------------------------------------------------
    # Seleciono as questões com o maior número observado de amostras.
    completas = [q for q in com_amostras if len(q['amostras']) == maximo]
    curva_fixa = []
    for k in range(1, maximo + 1):
        acertos = empates = 0
        # Mantenho o denominador fixo para comparar os prefixos de votação.
        for q in completas:
            voto = votar([a.get('resposta_extraida') for a in q['amostras'][:k]], dataset)
            acertos += _certa(voto['resposta'], q.get('gabarito'), dataset)
            empates += voto['empate']
        curva_fixa.append({'k': k, 'questoes': len(completas), 'acertos': acertos,
                           'acuracia': acertos / len(completas) if completas else None,
                           'empates': empates})

    # ------------------------------------------------------------
    # Consolidação dos indicadores
    # ------------------------------------------------------------
    # Informo cobertura, exclusões e uniformidade dos tamanhos observados.
    # A média individual usa amostras como denominador; o teto usa questões.
    # Devolvo as duas curvas para que o módulo chamador possa analisá-las.
    return {'disponivel': True, 'questoes_sem_falha': len(questoes),
            'questoes_planejadas': len(execucao['questoes']),
            'questoes_excluidas': excluidas, 'amostras_por_questao': tamanhos,
            'completo': not excluidas and len(tamanhos) == 1,
            'acuracia_amostra_unica_media': sum(unicas) / len(unicas),
            'acuracia_qualquer_amostra_certa': teto / len(com_amostras),
            'questoes_com_amostras': len(com_amostras), 'por_k': linhas,
             'por_k_mesmas_questoes': curva_fixa, 'n_curva_fixa': len(completas),
            'observacao': 'Cada k usa questões com pelo menos k amostras; N pode variar.'}
