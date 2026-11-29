"""Execução Self-Consistency: GSM8K, AQuA-RAT e Censo Escolar
"""
from codigo.agente_censo import consultar_censo_agente
import json
import os
import re
import statistics
import time
import unicodedata
from datetime import datetime
from pathlib import Path
from tqdm import tqdm
from codigo.protocolo_experimentos import (
    selecionar_exemplos_comuns, pasta_configuracao, novo_nome, resumo_protocolo,
    N_EXEMPLOS_PADRAO, ordem_exemplos_censo,
    USAR_LIMITE_PADRAO, resolver_limite
)
from codigo.utils import (
    carregar_gsm8k, carregar_aqua_rat, carregar_censo, consultar_ollama,
    extrair_gabarito_gsm8k, extrair_gabarito_aqua_rat,
    extrair_gabarito_censo, extrair_resposta_numerica,
    extrair_letra_resposta, comparar_numeros,
    montar_questao_gsm8k, montar_questao_aqua_rat,
    normalizar_numero,
)
from codigo.self_consistency.prompts import (
    prompt_self_consistency_gsm8k, prompt_self_consistency_aqua_rat,
    prompt_self_consistency_censo,
)
from codigo.self_consistency.experimentos import executar_experimento_self_consistency
from codigo.self_consistency.votacao import voto_censo_semantico
try:
    import psutil
except ImportError:
    psutil = None

from codigo.utils import MODELO_OLLAMA, SEMENTE_OLLAMA
from codigo.ambiente import ambiente_atual
MODELO = MODELO_OLLAMA
TEMPERATURE = 0.7
NUM_PREDICT = 1200
N_AMOSTRAS = 5
SALVAR_CADA = 10
PASTA_BASE = Path("resultados/self_consistency")

from codigo.avaliacao.avaliacao_censo import avaliar_censo

# PERSISTÊNCIA 
def agora():
    # Registro a data e hora em formato ISO.
    return datetime.now().isoformat(timespec='seconds')


def salvar(caminho, dados):
    # Gravo primeiro em arquivo temporário e substituo o destino após a escrita.
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix('.tmp')
    with temporario.open('w', encoding='utf-8') as arquivo:
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    os.replace(temporario, caminho)


def recursos():
    # Consulto os recursos globais da máquina; esta função não é chamada neste módulo.
    if psutil is None:
        return {'cpu_percentual': None, 'ram_percentual': None}
    return {'cpu_percentual': psutil.cpu_percent(interval=None),
            'ram_percentual': psutil.virtual_memory().percent}


def selecionar_exemplos(dataset, registros, quantidade):
    # Delego a seleção ao protocolo comum das técnicas.
    return selecionar_exemplos_comuns(dataset, registros, quantidade)

# MÉTRICAS DE EXECUÇÃO E VOTAÇÃO
def metricas(resultados, tempo_total, quantidade, dataset):
    # Separo questões avaliadas, falhas técnicas e pendências antes de calcular indicadores.
    avaliadas = [r for r in resultados if not r.get('falha_tecnica', False)
                 and isinstance(r.get('acertou'), bool)]
    falhas = [r for r in resultados if r.get('falha_tecnica', False)]
    pendentes_avaliacao = [r for r in resultados if not r.get('falha_tecnica', False) and r.get('acertou') is None]
    def acuracia(itens):
        return round(100 * sum(r['acertou'] for r in itens) / len(itens), 2) if itens else None
    def media(chave):
        valores = [r[chave] for r in avaliadas
                   if isinstance(r.get(chave), (int, float))]
        return round(statistics.mean(valores), 2) if valores else None
    por_split = {}
    if dataset != 'censo':
        for split in ('train', 'validation', 'test'):
            itens = [r for r in avaliadas if r.get('split') == split]
            if itens:
                por_split[split] = {
                    'questoes': len(itens),
                    'acertos': sum(r['acertou'] for r in itens),
                    'erros': sum(not r['acertou'] for r in itens),
                    'acuracia_percentual': acuracia(itens),
                }
    votos = [r for r in avaliadas if 'votos_resposta_modelo' in r]
    return {
        'exemplos_utilizados': quantidade,
        'amostras_por_questao': N_AMOSTRAS,
        'votacao_censo': 'equivalencia_deterministica_ou_selecao_semantica_cega',
        'questoes_executadas': len(resultados),
        'questoes_avaliadas': len(avaliadas),
        'acertos': sum(r['acertou'] for r in avaliadas),
        'erros': sum(not r['acertou'] for r in avaliadas),
        'falhas_tecnicas': len(falhas),
        'avaliacoes_pendentes': len(pendentes_avaliacao),
        'detalhes_falhas_tecnicas': [
            {'id': r['id'], 'motivo': r.get('motivo'),
             'amostras_realizadas': len(r.get('amostras', [])),
             'tentativas': [a.get('tentativas_consulta') for a in r.get('amostras', [])]}
            for r in falhas
        ],
        'acuracia_percentual': acuracia(avaliadas),
        'acuracia_por_split': por_split,
        'respostas_sem_extracao': sum(r.get('total_respostas_validas', 0) < N_AMOSTRAS
                                     for r in avaliadas),
        'questoes_com_amostras_invalidas': sum(any(not a.get('resposta_extraida') and not a.get('falha_tecnica')
                                                   for a in r.get('amostras', [])) for r in avaliadas),
        'amostras_sem_extracao': sum(sum(not a.get('resposta_extraida') and not a.get('falha_tecnica')
                                        for a in r.get('amostras', [])) for r in avaliadas),
        'amostras_limite_tokens': sum(sum(a.get('limite_tokens_atingido', False)
                                       for a in r.get('amostras', [])) for r in avaliadas),
        'questoes_com_limite_tokens': sum(any(a.get('limite_tokens_atingido', False)
                                              for a in r.get('amostras', [])) for r in avaliadas),
        'questoes_sem_vencedor': sum(not r.get('resposta_modelo') for r in avaliadas),
        'questoes_maioria_incorreta': sum(bool(r.get('resposta_modelo')) and not r['acertou']
                                         for r in avaliadas),
        'questoes_empate': sum(bool(r.get('houve_empate')) for r in avaliadas),
        'ids_questoes_sem_vencedor': [r['id'] for r in avaliadas if not r.get('resposta_modelo')],
        'ids_questoes_maioria_incorreta': [r['id'] for r in avaliadas
                                          if r.get('resposta_modelo') and not r['acertou']],
        'ids_questoes_com_limite_tokens': [r['id'] for r in avaliadas
                                           if any(a.get('limite_tokens_atingido', False)
                                                  for a in r.get('amostras', []))],
        'revisoes_necessarias': sum(bool(r.get('revisao_necessaria')) for r in resultados),
        'tempo_total_segundos': round(tempo_total, 2),
        'tempo_medio_segundos': media('tempo_segundos'),
        'tokens_entrada': sum(r.get('tokens_entrada') or 0 for r in avaliadas),
        'tokens_saida': sum(r.get('tokens_saida') or 0 for r in avaliadas),
        'cpu_ollama_media_percentual': media('cpu_ollama_percentual'),
        'ram_ollama_pico_mib': max((r['ram_ollama_pico_mib'] for r in avaliadas if r.get('ram_ollama_pico_mib') is not None), default=None),
        'ram_ollama_media_mib': media('ram_ollama_media_mib'),
        'metricas_votacao': {
            'unanimidades': sum(r['votos_resposta_modelo'] == N_AMOSTRAS for r in votos),
            'empates': sum(r['houve_empate'] for r in votos),
            'sem_resposta_valida': sum(r['total_respostas_validas'] == 0 for r in votos),
            'media_votos_vencedor': (round(statistics.mean(
                r['votos_resposta_modelo'] for r in votos if isinstance(r['votos_resposta_modelo'], int)), 2)
                if any(isinstance(r['votos_resposta_modelo'], int) for r in votos) else None),
        },
    }


# IDENTIFICAÇÃO E RESUMO
def identificador_novo(dataset, limite, quantidade):
    # Gero um nome de execução dentro da pasta da configuração.
    pasta = pasta_configuracao("self_consistency", dataset, limite, quantidade)
    return novo_nome("self_consistency", dataset, pasta)

def tempo_legivel(segundos):
    # Converto segundos em horas, minutos e segundos para exibição.
    horas, resto = divmod(round(segundos), 3600)
    minutos, segundos = divmod(resto, 60)
    return (f'{horas}h {minutos}min {segundos}s' if horas
            else f'{minutos}min {segundos}s')


def mostrar_resumo(dataset, dados, caminho):
    # Apresento os indicadores e o caminho do resultado no terminal.
    m = dados['metricas']
    print(f'\n{dataset.upper()} | Self-Consistency')
    print(f"Questões executadas: {m['questoes_executadas']}")
    print(f"Questões avaliadas: {m['questoes_avaliadas']}")
    print(f"Exemplos utilizados: {m['exemplos_utilizados']}")
    print(f"Acertos: {m['acertos']}")
    print(f"Erros: {m['erros']}")
    print(f"Falhas técnicas: {m['falhas_tecnicas']}")
    print(f"Amostras sem extração: {m['amostras_sem_extracao']}")
    print(f"Amostras interrompidas pelo limite de tokens: {m['amostras_limite_tokens']}")
    print(f"Questões com empate: {m['questoes_empate']}")
    print(f"Questões sem resposta vencedora: {m['questoes_sem_vencedor']}")
    print(f"Questões com vencedora incorreta: {m['questoes_maioria_incorreta']}")
    print(f"Avaliações pendentes: {m.get('avaliacoes_pendentes', 0)}")
    a = m['acuracia_percentual']
    print(f'Acurácia: {a:.2f}%' if a is not None else 'Acurácia: indisponível')
    print(f"Tempo de execução: {tempo_legivel(m['tempo_total_segundos'])}")
    print(f'Resultados salvos em: {caminho}')


# VALIDAÇÃO DE CHECKPOINT
def diferencas_parametros(do_arquivo, atuais):
    """Lista, em texto, os parâmetros que diferem (vazio = iguais)."""
    # Comparo as configurações atuais e salvas para bloquear retomadas incompatíveis.
    chaves = sorted(set(do_arquivo) | set(atuais))
    return [f'{c}: arquivo={do_arquivo.get(c)!r} atual={atuais.get(c)!r}'
            for c in chaves if c not in ('protocolo',) and do_arquivo.get(c) != atuais.get(c)] + (
        ['protocolo: difere (questões, exemplos ou versão do protocolo)']
        if do_arquivo.get('protocolo') != atuais.get('protocolo') else [])


# COORDENAÇÃO DO EXPERIMENTO
def executar_dataset(dataset, limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    # Coordeno seleção, geração, votação, avaliação e persistência para um dataset.
    # Seleciono o carregador adequado e valido o nome do dataset.
    carregadores = {'gsm8k': carregar_gsm8k,
                    'aqua_rat': carregar_aqua_rat, 'censo': carregar_censo}
    if dataset not in carregadores:
        raise ValueError(f'Dataset desconhecido: {dataset}')
    limite = resolver_limite(dataset, limite)
    quantidade = N_EXEMPLOS_PADRAO[dataset] if n_exemplos is None else n_exemplos
    # Carrego todos os splits e verifico a unicidade dos identificadores.
    registros = carregadores[dataset](split=None)
    ids = [str(q.get('id', '')) for q in registros]
    if not all(ids) or len(ids) != len(set(ids)):
        raise ValueError('Há IDs ausentes ou duplicados no dataset.')
    # Excluo as demonstrações antes de aplicar o limite de avaliação.
    exemplos = selecionar_exemplos(dataset, registros, quantidade)
    ids_exemplos = {str(q['id']) for q in exemplos}
    questoes_disponiveis = [q for q in registros if str(q['id']) not in ids_exemplos]
    questoes = (questoes_disponiveis[:limite]
               if limite is not None else questoes_disponiveis)
    if not questoes:
        raise ValueError('Nenhuma questão disponível após excluir demonstrações.')
    # Preparo a sessão SQL e os contextos específicos do Censo.
    sessao, contextos_exemplos, raciocinios_exemplos = None, None, None
    if dataset == 'censo':
        from codigo.consulta_censo import SessaoCenso, verificar_consultas
        verificar_consultas(exemplos + questoes)
        sessao = SessaoCenso()
        contextos_exemplos = {str(q['id']): "Consulte a tabela matriculas por SQL." for q in exemplos}
        raciocinios_exemplos = {str(q['id']): str(q['raciocinio']).strip()
                                for q in exemplos}
    # Defino os caminhos do resultado final e do progresso.
    pasta = pasta_configuracao("self_consistency", dataset, limite, quantidade)
    nome = (Path(retomar).name.removesuffix('.progresso.json') if retomar
            else identificador_novo(dataset, limite, quantidade))
    caminho = pasta / f'{nome}.json'
    progresso = pasta / f'{nome}.progresso.json'
    # Registro as condições experimentais para auditoria e retomada.
    parametros = {
        'modelo': MODELO, 'seed': SEMENTE_OLLAMA, 'temperatura': TEMPERATURE,
        'limite': limite, 'maximo_tokens_resposta': NUM_PREDICT,
        'quantidade_exemplos': quantidade, 'n_amostras': N_AMOSTRAS,
        'ids_exemplos': [str(q['id']) for q in exemplos],
        'ids_questoes': [str(q['id']) for q in questoes],
        'criterio_avaliacao': 'todos_splits_sem_demonstracoes',
        'tipo_demonstracao': 'questao_raciocinio_resposta',
        'votacao_censo': 'pluralidade_deterministica_sem_gabarito_v2' if dataset == 'censo' else 'frequencia_simples',
        'origem_raciocinios_censo': 'json_preparado' if dataset == 'censo' else None,
        'versao_prompt_aqua_rat': 'curto_com_resposta_prioritaria_v4' if dataset == 'aqua_rat' else None,
    }
    if dataset == 'censo':
        parametros['arquitetura_censo'] = 'agente_sql_resposta_textual_v2_max_5_consultas'
        parametros['avaliacao_censo'] = 'rubricas_objetivas_juiz_apenas_triagem_v2'
    parametros['protocolo'] = resumo_protocolo(dataset, exemplos, questoes, limite, quantidade)
    parametros['top_k'] = 40
    parametros['top_p'] = 0.9
    parametros['num_ctx'] = 8192
    # Recupero o checkpoint somente quando os parâmetros coincidem.
    if retomar:
        with progresso.open('r', encoding='utf-8') as arquivo:
            dados = json.load(arquivo)
        diferentes = diferencas_parametros(dados['parametros'], parametros)
        if diferentes:
            raise ValueError('Os parâmetros atuais diferem do checkpoint: ' + '; '.join(diferentes))
        resultados = dados['resultados']
    else:
        resultados = []
        dados = {
            'id_execucao': nome, 'tecnica': 'self_consistency',
            'dataset': dataset, 'data_inicio': agora(),
            'parametros': parametros, 'resultados': resultados,
            'status': 'em_andamento', 'ambiente': ambiente_atual(),
        }
    # Falhas anteriores não são tratadas como concluídas numa retomada.
    # A entrada é substituída quando a questão é executada novamente.
    # Identifico questões concluídas sem falha técnica.
    concluidos = {str(r['id']) for r in resultados if not r.get('falha_tecnica')}
    if len({str(r['id']) for r in resultados}) != len(resultados):
        raise ValueError('Checkpoint contém questões duplicadas.')
    pendentes = [q for q in questoes if str(q['id']) not in concluidos]
    # Recupero amostras individuais e o tempo acumulado.
    amostras_em_andamento = dados.setdefault('amostras_em_andamento', {})
    tempo_anterior = dados.get('tempo_acumulado_segundos', 0.0)
    inicio = time.perf_counter()
    print(f'\n{dataset.upper()} | {len(questoes)} questões | '
          f'{quantidade} exemplos | {N_AMOSTRAS} amostras/questão')

    def checkpoint():
        # Atualizo o tempo acumulado e salvo os resultados parciais.
        total = tempo_anterior + time.perf_counter() - inicio
        dados['tempo_acumulado_segundos'] = total
        dados['metricas_parciais'] = metricas(resultados, total, quantidade, dataset)
        salvar(progresso, dados)

    try:
        # Percorro apenas as questões pendentes.
        for questao in tqdm(pendentes, desc=f'Self-Consistency {dataset}', bar_format="{desc}: {percentage:3.0f}%|{bar:16}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]", ascii=" #", mininterval=1.0, leave=True):
            # Escolho o prompt, gabarito e extrator específicos do dataset.
            if dataset == 'gsm8k':
                prompt = prompt_self_consistency_gsm8k(questao, exemplos)
                gabarito = extrair_gabarito_gsm8k(questao)
                extrair = extrair_resposta_numerica
            elif dataset == 'aqua_rat':
                prompt = prompt_self_consistency_aqua_rat(questao, exemplos)
                gabarito = extrair_gabarito_aqua_rat(questao)
                extrair = extrair_letra_resposta
            else:
                contexto = sessao.consultar(questao)
                prompt = prompt_self_consistency_censo(
                    questao, contexto, exemplos, contextos_exemplos,
                    raciocinios_exemplos,
                )
                gabarito = extrair_gabarito_censo(questao)
                extrair = extrair_resposta_final_censo
            id_atual = str(questao['id'])
            # Salva cada amostra imediatamente: uma interrupção não perde as já válidas.
            def salvar_amostra(amostras):
                # Preservo cada amostra no checkpoint antes de prosseguir.
                amostras_em_andamento[id_atual] = amostras
                checkpoint()

            # Executo as gerações e forneço funções opcionais de normalização, agente e votação.
            sc = executar_experimento_self_consistency(
                prompt, extrair, n_amostras=N_AMOSTRAS,
                temperature=TEMPERATURE, num_predict=NUM_PREDICT,
                normalizar_voto=(normalizar_voto_gsm8k if dataset == 'gsm8k' else None),
                consultar_modelo=((lambda **kwargs: consultar_censo_agente(
                    sessao=sessao, **kwargs)) if dataset == 'censo' else None),
                semente_base=SEMENTE_OLLAMA,
                amostras_anteriores=amostras_em_andamento.get(id_atual, []),
                ao_concluir_amostra=salvar_amostra,
                selecionar_votacao=(
                    (lambda respostas: voto_censo_semantico(
                        str(questao.get('pergunta') or questao.get('enunciado') or ''),
                        respostas, consultar_ollama)) if dataset == 'censo' else None),
            )
            # Avalio a vencedora somente depois do consenso.
            if sc['falha_tecnica']:
                acertou = None
                motivo = sc['motivo_falha_tecnica']
                metodo = 'falha_tecnica_consulta'
                revisao = False
            elif dataset == 'gsm8k':
                acertou = (comparar_numeros(sc['resposta_modelo'], gabarito)
                           if sc['resposta_modelo'] else False)
                motivo = None if acertou else 'Resposta incorreta ou ausência de resposta válida.'
                metodo = 'comparacao_exata'
                revisao = False
            elif dataset == 'aqua_rat':
                acertou = (sc['resposta_modelo'] == gabarito
                           if sc['resposta_modelo'] else False)
                motivo = None if acertou else 'Resposta incorreta ou ausência de resposta válida.'
                metodo = 'comparacao_exata'
                revisao = False
            else:
                # Avalia a resposta vencedora; empate ou ausência de voto é erro,
                # não falha de transporte. A avaliação semântica é automática.
                if not sc['resposta_modelo']:
                    acertou = False
                    motivo = 'Nenhuma resposta final extraída.'
                    metodo = 'votacao_sem_vencedor'
                    revisao = False
                else:
                    avaliacao = avaliar_censo(questao, sc['resposta_modelo'], consultar_ollama)
                    acertou = avaliacao['acertou']
                    motivo = avaliacao['motivo']
                    metodo = avaliacao['metodo_avaliacao']
                    revisao = bool(avaliacao.get('revisao_necessaria', acertou is None))
            # Reúno avaliação, metadados e amostras em um registro.
            resultado = {
                'id': str(questao['id']), 'split': questao.get('split'),
                'usada_como_exemplo': False, 'gabarito': gabarito,
                'resposta': sc['resposta_modelo'],
                'resposta_valida': bool(sc['resposta_modelo']),
                'acertou': acertou, 'falha_tecnica': sc['falha_tecnica'],
                'motivo': motivo, 'metodo_avaliacao': metodo,
                'revisao_necessaria': revisao, **sc,
                'tipo_resultado': ('falha_tecnica' if sc['falha_tecnica'] else
                                   'sem_vencedor' if not sc['resposta_modelo'] else
                                   'avaliacao_pendente' if acertou is None else
                                   'acerto' if acertou else 'vencedora_incorreta'),
            }
            # Os campos finais de avaliação prevalecem sobre metadados de sc.
            resultado.update(acertou=acertou, motivo=motivo,
                             metodo_avaliacao=metodo, falha_tecnica=sc['falha_tecnica'])
            # Substituo o registro anterior da mesma questão e limpo o progresso individual.
            resultados[:] = [r for r in resultados if str(r['id']) != id_atual]
            resultados.append(resultado)
            amostras_em_andamento.pop(id_atual, None)
            if sc['falha_tecnica']:
                print(f"\n[FALHA TÉCNICA] {dataset}/{questao['id']}: {motivo}. Avançando.")
                checkpoint()
            elif revisao:
                print(f"\n[AVALIAÇÃO PENDENTE] {dataset}/{questao['id']}: {motivo}. Resposta preservada.")
                checkpoint()
            elif len(resultados) % SALVAR_CADA == 0:
                checkpoint()
    except BaseException:
        checkpoint()
        raise
    # Finalizo a execução e salvo o JSON definitivo.
    dados['data_fim'] = agora()
    dados['status'] = ('concluido_com_falhas' if any(r.get('falha_tecnica') for r in resultados)
                       else 'concluido')
    dados['tempo_acumulado_segundos'] = tempo_anterior + time.perf_counter() - inicio
    dados['metricas'] = metricas(resultados, dados['tempo_acumulado_segundos'], quantidade, dataset)
    dados.pop('metricas_parciais', None)
    salvar(caminho, dados)
    if progresso.exists():
        progresso.unlink()
    mostrar_resumo(dataset, dados, caminho)
    return dados


# EXTRAÇÃO E NORMALIZAÇÃO
def normalizar_voto_gsm8k(texto):
    # Delego a normalização ao módulo de votação.
    from codigo.self_consistency.votacao import normalizar_voto_gsm8k as normalizador
    return normalizador(texto)


def normalizar_voto_censo(texto):
    """Padroniza espaços/caixa, sem tratar respostas semanticamente diferentes como iguais."""
    # Mantenho este auxiliar textual; não é chamado neste executor.
    return ' '.join(str(texto).casefold().split()).strip(' .;')


def extrair_resposta_final_censo(texto):
    """O agente do Censo já devolve só o texto depois de "Resposta final:".
    Não procurar o rótulo de novo: isso zerava todas as amostras."""
    # Uso o texto final já extraído pelo agente, sem procurar o rótulo novamente.
    return str(texto).strip() if texto else ''


# ENTRADAS POR CONJUNTO DE DADOS
def executar_gsm8k(limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    return executar_dataset('gsm8k', limite, n_exemplos, retomar)


def executar_aqua_rat(limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    return executar_dataset('aqua_rat', limite, n_exemplos, retomar)


def executar_censo(limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    return executar_dataset('censo', limite, n_exemplos, retomar)


# ENTRADA PRINCIPAL — EXECUÇÃO DOS DATASETS
if __name__ == '__main__':
    # Um dataset que cai não impede os outros; os que terminaram já estão salvos.
    erros = []
    for nome_dataset, executar in (('gsm8k', executar_gsm8k), ('aqua_rat', executar_aqua_rat),
                                   ('censo', executar_censo)):
        try:
            executar()
        except Exception as erro:
            erros.append(f'{nome_dataset}: {type(erro).__name__}: {erro}')
            print(f'\n[ERRO] {erros[-1]}\nSegue para o próximo dataset.')
    if erros:
        print('\nDatasets com erro (os demais foram salvos normalmente):\n  ' + '\n  '.join(erros))

SUFIXOS_DERIVADOS = ('.progresso.json', '.auditado.json', '.revisoes.json', '.final.json')


# RECUPERAÇÃO DE FALHAS TÉCNICAS
def _caminhos_recuperacao(origem, dataset, params):
    """(nome, progresso, final) da recuperação de uma execução."""
    # Defino caminhos separados para preservar o arquivo original.
    nome = Path(origem).stem + '_recuperacao'
    pasta = pasta_configuracao('self_consistency', dataset, params['limite'], params['quantidade_exemplos'])
    return nome, pasta / (nome + '.progresso.json'), pasta / (nome + '.json')


def _executar_com_parametros(dataset, params, progresso):
    """Roda a retomada com a temperatura, os tokens e o nº de amostras da execução original
    (e não com as constantes que estão no código hoje), restaurando as constantes depois."""
    # Uso temporariamente as configurações históricas e restauro as atuais no finally.
    global TEMPERATURE, NUM_PREDICT, N_AMOSTRAS
    guardados = (TEMPERATURE, NUM_PREDICT, N_AMOSTRAS)
    TEMPERATURE, NUM_PREDICT, N_AMOSTRAS = (
        params['temperatura'], params['maximo_tokens_resposta'], params['n_amostras'])
    try:
        return executar_dataset(dataset, params['limite'], params['quantidade_exemplos'],
                                retomar=str(progresso))
    finally:
        TEMPERATURE, NUM_PREDICT, N_AMOSTRAS = guardados


def recuperar_falhas(arquivo):
    """Cria nova execução de recuperação, sem sobrescrever o JSON original.

    Reaproveita questões concluídas e suas amostras; refaz apenas falhas técnicas.
    Usa a temperatura, os tokens e o nº de amostras gravados no arquivo original.
    Se a recuperação foi interrompida, retoma de onde parou; se já terminou, só avisa.
    """
    # Reaproveito questões e amostras concluídas e recupero falhas técnicas.
    # Leio o arquivo original sem alterá-lo.
    origem = Path(arquivo)
    with origem.open('r', encoding='utf-8') as f:
        anterior = json.load(f)
    if anterior.get('tecnica') != 'self_consistency':
        raise ValueError('Arquivo não pertence ao Self-Consistency.')
    falhas = [r for r in anterior.get('resultados', []) if r.get('falha_tecnica')]
    if not falhas:
        print('Não há falhas técnicas para recuperar.')
        return anterior
    dataset = anterior['dataset']
    params = anterior['parametros']
    for chave in ('temperatura', 'maximo_tokens_resposta', 'n_amostras'):
        if params.get(chave) is None:
            raise ValueError(f'O arquivo não registra "{chave}"; não dá para refazer nas mesmas condições.')
    nome, progresso, final = _caminhos_recuperacao(origem, dataset, params)
    if final.exists():
        print(f'Já existe a recuperação concluída: {final}')
        return json.loads(final.read_text(encoding='utf-8'))
    if progresso.exists():
        print(f'Retomando a recuperação interrompida: {progresso}')
        return _executar_com_parametros(dataset, params, progresso)
    # Crio uma cópia de recuperação com metadados próprios.
    copia = dict(anterior)
    copia['id_execucao'] = nome
    copia['status'] = 'em_andamento'
    copia['recuperacao_de'] = str(origem)
    copia['ambiente_recuperacao'] = ambiente_atual()   # 'ambiente' continua sendo o da execução original
    copia.pop('data_fim', None)
    copia.pop('metricas', None)
    # Preservo amostras concluídas das questões com falha.
    copia['amostras_em_andamento'] = {
        str(r['id']): [a for a in r.get('amostras', [])
                       if not a.get('falha_tecnica') and a.get('resposta_completa') is not None]
        for r in falhas
    }
    salvar(progresso, copia)
    return _executar_com_parametros(dataset, params, progresso)


# RECUPERAÇÃO EM LOTE
def listar_para_recuperar(pasta, incluir_totais=False):
    """Execuções de Self-Consistency com falhas técnicas ainda não recuperadas.

    Devolve (plano, ignorados). Ignora originais que já têm recuperação, e execuções em que
    TODAS as questões falharam (isso é uma execução perdida, não uma falha pontual)."""
    # Localizo execuções elegíveis, ignorando arquivos derivados e substituídos.
    from codigo.avaliacao.comparacao_tecnicas import sem_substituidas
    candidatos = []
    for arquivo in sorted(Path(pasta).rglob('*.json')):
        if arquivo.name.endswith(SUFIXOS_DERIVADOS):
            continue
        try:
            dados = json.loads(arquivo.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue
        if (isinstance(dados, dict) and dados.get('tecnica') == 'self_consistency'
                and dados.get('status') in ('concluido', 'concluido_com_falhas')
                and isinstance(dados.get('resultados'), list)):
            candidatos.append(arquivo)
    plano, ignorados = [], []
    for arquivo in sem_substituidas(candidatos):
        dados = json.loads(arquivo.read_text(encoding='utf-8'))
        resultados = dados['resultados']
        falhas = sum(bool(r.get('falha_tecnica')) for r in resultados)
        if not falhas:
            continue
        item = {'arquivo': arquivo, 'dataset': dados.get('dataset'), 'falhas': falhas, 'total': len(resultados)}
        if falhas == len(resultados) and not incluir_totais:
            item['motivo'] = 'todas as questões falharam (use --incluir-totais para refazer tudo)'
            ignorados.append(item)
        else:
            plano.append(item)
    return plano, ignorados


def recuperar_pasta(pasta, simular=False, rodadas=3, incluir_totais=False):
    """Recupera as falhas técnicas de TODAS as execuções SC encontradas na pasta.

    Cada execução gera um arquivo _recuperacao; se ainda restarem falhas, repete (até `rodadas`).
    Um erro numa execução não impede as outras. Pode ser interrompida (Ctrl+C) e rodada de novo."""
    # Organizo a recuperação em lote e permito simular sem executar.
    plano, ignorados = listar_para_recuperar(pasta, incluir_totais)
    print(f'\n{len(plano)} execução(ões) com falhas técnicas para recuperar em {pasta}:')
    for item in plano:
        print(f"  - {item['arquivo'].name}: {item['falhas']} falha(s) em {item['total']} questões ({item['dataset']})")
    for item in ignorados:
        print(f"  (ignorada) {item['arquivo'].name}: {item['motivo']}")
    resumo = {'plano': plano, 'ignorados': ignorados, 'resultado': []}
    # No modo simulação, retorno o plano sem chamar o modelo.
    if simular:
        print('\nModo simulação: nada foi executado.')
        return resumo
    for item in plano:
        atual, restantes, erro = item['arquivo'], item['falhas'], None
        for _ in range(max(1, rodadas)):
            try:
                dados = recuperar_falhas(atual)
            except Exception as e:                     # segue para a próxima execução
                erro = f'{type(e).__name__}: {e}'
                print(f"[ERRO] {atual.name}: {erro}")
                break
            restantes = sum(bool(r.get('falha_tecnica')) for r in dados.get('resultados', []))
            if restantes == 0:
                break
            _, _, atual = _caminhos_recuperacao(atual, dados['dataset'], dados['parametros'])
        resumo['resultado'].append({'arquivo': item['arquivo'].name, 'falhas_restantes': restantes, 'erro': erro})
    print('\nResumo da recuperação:')
    for r in resumo['resultado']:
        situacao = f"ERRO ({r['erro']})" if r['erro'] else ('sem falhas' if r['falhas_restantes'] == 0
                                                          else f"{r['falhas_restantes']} falha(s) restante(s)")
        print(f"  {r['arquivo']}: {situacao}")
    return resumo


def recuperar(caminho, **opcoes):
    """Arquivo ou pasta: o que for informado."""
    # Escolho recuperação individual ou em lote conforme o caminho
    caminho = Path(caminho)
    if caminho.is_dir():
        return recuperar_pasta(caminho, **opcoes)
    return recuperar_falhas(caminho)
