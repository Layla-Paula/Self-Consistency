
"""Convenções compartilhadas pelas três técnicas"""

from datetime import datetime  # Uso a data e hora para nomear cada execução
from pathlib import Path  # Construo caminhos de arquivos e pastas
import hashlib  # Gero a assinatura SHA-256 dos IDs avaliados
import json  # Transformo a lista de IDs em texto antes de calcular o hash
import random  # Realizo sorteios pseudoaleatórios reproduzíveis

SEMENTE_EXEMPLOS = 42  # Fixo a semente para repetir a seleção dos exemplos
VERSAO_PROTOCOLO = '2.2'  # Identifico a versão das regras experimentais

# Crio um marcador exclusivo para distinguir argumento omitido de None explícito
USAR_LIMITE_PADRAO = object()

# None significa avaliar todas as questões elegíveis
LIMITES_PADRAO = {'gsm8k': 200, 'aqua_rat': 200, 'censo': None}


def resolver_limite(dataset, limite=USAR_LIMITE_PADRAO):
    # Verifico se o conjunto está cadastrado nas configurações
    if dataset not in LIMITES_PADRAO:
        raise ValueError(f'Dataset desconhecido: {dataset}')
    # Uso is para identificar exatamente o objeto sentinela.
    if limite is USAR_LIMITE_PADRAO:
        limite = LIMITES_PADRAO[dataset]
    # Aceito None ou inteiro positivo; rejeito bool porque True também é um int em Python.
    if limite is not None and (isinstance(limite, bool) or not isinstance(limite, int) or limite < 1):
        raise ValueError('O limite deve ser None ou inteiro positivo.')
    return limite  # Devolvo o limite resolvido ao código que chamou a função.


N_EXEMPLOS_PADRAO = {'gsm8k': 100, 'aqua_rat': 100, 'censo': 12}

# Represento os seis blocos temáticos pela numeração original das questões.
BLOCOS_CENSO = [(1, 8), (9, 16), (17, 25), (26, 35), (36, 43), (44, 50)]


def ordem_exemplos_censo(registros):
    # Organizo os índices de cada bloco por proximidade do centro.
    blocos = []
    for inicio, fim in BLOCOS_CENSO:
        # Subtraio 1 do início porque os índices começam em zero; range exclui o fim.
        # min impede que eu acesse posições além da lista disponível.
        posicoes = list(range(inicio - 1, min(fim, len(registros))))
        centro = (inicio + fim - 2) / 2  # Centro na escala de índices, não de números das questões.
        # Ordeno pela distância absoluta ao centro; em empate, escolho o menor índice.
        posicoes.sort(key=lambda i: (abs(i - centro), i))
        blocos.append(posicoes)  # Guardo a lista ordenada deste bloco.
    ordem = []
    # Percorro tantas rodadas quanto o tamanho do maior bloco (zero se não houver blocos).
    for rodada in range(max(map(len, blocos), default=0)):
        for bloco in blocos:
            # Retiro uma posição de cada bloco por rodada, se ainda houver posição disponível.
            if rodada < len(bloco):
                ordem.append(bloco[rodada])
    # Acrescento eventuais registros além dos 50 originais, na ordem em que aparecem.
    ordem.extend(range(min(50, len(registros)), len(registros)))
    return ordem  # Devolvo índices, não os registros completos.


def selecionar_exemplos_comuns(dataset, registros, quantidade):
    # Importo as funções auxiliares quando preciso selecionar exemplos.
    from codigo.utils import (montar_questao_gsm8k, montar_questao_aqua_rat,
                              extrair_gabarito_gsm8k, extrair_gabarito_aqua_rat)
    # Exijo quantidade inteira positiva, sem aceitar booleanos.
    if not isinstance(quantidade, int) or isinstance(quantidade, bool) or quantidade < 1:
        raise ValueError('Quantidade de exemplos inválida.')
    if dataset == 'censo':
        # Reservo pelo menos uma questão fora das demonstrações.
        if quantidade >= len(registros):
            raise ValueError('O Censo precisa ter questões fora das demonstrações.')
        # Seleciono os primeiros índices da ordem temática e recupero os registros.
        exemplos = [registros[i] for i in ordem_exemplos_censo(registros)[:quantidade]]
        # any verifica se pelo menos um exemplo não possui o campo necessário.
        if any(not str(e.get('resposta_esperada') or '').strip() for e in exemplos):
            raise ValueError('Exemplo Censo sem resposta_esperada.')
        # Exijo raciocínio para poder reutilizar os mesmos exemplos na CoT e na SC.
        if any(not str(e.get('raciocinio') or '').strip() for e in exemplos):
            raise ValueError('Exemplo Censo sem raciocinio; necessário para CoT e SC.')
        # Exijo as instruções de consulta usadas nas demonstrações do agente.
        if any(not e.get('consultas_sql') for e in exemplos):
            raise ValueError('Exemplo Censo sem consultas_sql; execute baixar_preparar_censo.py.')
        return exemplos
    # Uso lista para os exemplos elegíveis e conjunto para detectar IDs repetidos.
    exemplos, vistos = [], set()
    for q in registros:
        # Uso apenas o split train como fonte de demonstrações.
        if q.get('split') != 'train':
            continue
        identificador = str(q.get('id') or '')
        # Ignoro registros sem ID ou cujo ID já foi aceito.
        if not identificador or identificador in vistos:
            continue
        try:
            if dataset == 'gsm8k':
                # Tento montar o enunciado; a função auxiliar pode rejeitar registros inválidos.
                montar_questao_gsm8k(q)
                if not extrair_gabarito_gsm8k(q):
                    continue
                # Exijo uma solução não vazia, priorizando a tradução quando disponível.
                if not str(q.get('answer_pt') or q.get('answer_en') or q.get('answer') or '').strip():
                    continue
            elif dataset == 'aqua_rat':
                # Verifico se consigo montar a questão e recuperar seu gabarito.
                montar_questao_aqua_rat(q)
                if not extrair_gabarito_aqua_rat(q):
                    continue
                # Exijo raciocínio traduzido e descarto registros sinalizados para revisão.
                if not str(q.get('rationale_pt') or '').strip() or q.get('revisao_necessaria') is True:
                    continue
            else:
                raise ValueError(f'Dataset desconhecido: {dataset}')
        except (ValueError, KeyError, TypeError):
            # Pulo registros inválidos. Este bloco também captura o erro de dataset desconhecido acima.
            continue
        exemplos.append(q)  # Guardo o registro aprovado.
        vistos.add(identificador)  # Marco seu ID para não aceitá-lo novamente.
    # Interrompo se não houver exemplos elegíveis suficientes.
    if len(exemplos) < quantidade:
        raise ValueError(f'Apenas {len(exemplos)} exemplos elegíveis de {quantidade}.')
    # Ordeno por ID para estabilizar a lista inicial antes do sorteio.
    exemplos.sort(key=lambda q: str(q['id']))
    gerador = random.Random(SEMENTE_EXEMPLOS)  # Crio um gerador independente com seed fixa.
    return gerador.sample(exemplos, quantidade)  # Sorteio sem reposição.


def pasta_configuracao(tecnica, dataset, limite, quantidade):
    # Organizo os resultados por técnica, dataset, limite e número de exemplos.
    pasta = Path('resultados') / tecnica / dataset / f"limite_{'todos' if limite is None else limite}_exemplos_{quantidade}"
    # Crio a pasta e seus diretórios pais, sem erro se já existirem.
    pasta.mkdir(parents=True, exist_ok=True)
    return pasta


def novo_nome(tecnica, dataset, pasta):
    # Uso dia, mês, ano, hora, minuto, segundo e milissegundos no nome.
    base = f'{tecnica}_{dataset}_{datetime.now().strftime("%d%m%Y_%H%M%S_%f")[:-3]}'
    candidato, indice = base, 2  # Começo com o nome original e preparo o sufixo de colisão.
    # Verifico tanto o resultado final quanto o arquivo de progresso.
    while (pasta / f'{candidato}.json').exists() or (pasta / f'{candidato}.progresso.json').exists():
        candidato = f'{base}_{indice}'  # Tento outro nome se já existir.
        indice += 1
    return candidato


def resumo_protocolo(dataset, exemplos, questoes, limite, quantidade):
    # Registro os IDs como strings, mantendo a ordem das listas recebidas.
    ids_exemplos = [str(q['id']) for q in exemplos]
    ids_questoes = [str(q['id']) for q in questoes]
    # Serializo os IDs em JSON, converto para bytes UTF-8 e calculo o hash em hexadecimal.
    # A assinatura identifica a sequência dos IDs, não o conteúdo integral das questões.
    assinatura = hashlib.sha256(json.dumps(ids_questoes, ensure_ascii=False).encode()).hexdigest()
    # Registro as regras e os identificadores para conferir as condições de cada execução.
    return {'versao': VERSAO_PROTOCOLO, 'dataset': dataset,
            'split_censo': None if dataset == 'censo' else 'splits_originais',
            'criterio_censo': 'avaliacao_propria_sem_split' if dataset == 'censo' else None,
            'limite': limite, 'quantidade_exemplos': quantidade,
            'ids_exemplos': ids_exemplos, 'ids_questoes': ids_questoes,
            'sha256_ids_questoes': assinatura,
            'selecao': ('blocos_tematicos_censo' if dataset == 'censo'
                        else 'pseudoaleatoria_treino_sem_reposicao'),
            'semente_exemplos': None if dataset == 'censo' else SEMENTE_EXEMPLOS,
            'ordem_avaliacao': 'ordem_original_apos_excluir_demonstracoes'}
