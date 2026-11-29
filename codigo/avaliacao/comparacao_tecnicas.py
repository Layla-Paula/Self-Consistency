"""Avaliação experimental do TCC, trabalha com os arquivos JSON produzidos pelos experimentos, recupera os resultados registrados e realiza as comparações entre Few-Shot, Chain-of-Thought e Self-Consistency.
"""
# Uso argparse para receber opções do PowerShell sem editar o código.
import argparse
# Uso JSON para ler as execuções e exportar o relatório estruturado.
import json
# Uso math.isfinite para rejeitar infinito e NaN nas medidas.
import math
# Uso expressões regulares para reconhecer datas e separar caminhos históricos.
import re
# Uso datetime para comparar datas como objetos temporais, não como texto.
from datetime import datetime
# Uso Path para construir caminhos independentes do separador do sistema.
from pathlib import Path

# Reutilizo as decisões humanas, o intervalo de Wilson e o teste exato de McNemar.
from codigo.revisao_humana import acertos_finais, carregar_revisoes, intervalo_wilson, mcnemar_exato
# Reutilizo a análise das primeiras k amostras sem gerar novas respostas.
from codigo.avaliacao.analise_self_consistency import analisar

# Localizo a raiz do projeto a partir da posição deste módulo.
RAIZ = Path(__file__).resolve().parents[2]
# Defino as técnicas e os pares que serão comparados.
TECNICAS = ('few_shot', 'chain_of_thought', 'self_consistency')
# Separo os identificadores internos dos nomes exibidos nas tabelas.
ROTULO = {'few_shot': 'Few-shot', 'chain_of_thought': 'CoT', 'self_consistency': 'SC'}
# Defino A e B de cada comparação; a diferença será sempre B menos A.
PARES = (('few_shot', 'chain_of_thought'), ('chain_of_thought', 'self_consistency'),
         ('few_shot', 'self_consistency'))


# ============================================================
# IDENTIFICAÇÃO TEMPORAL DAS EXECUÇÕES
# ============================================================
# Identifico a data da execução pelo nome do arquivo; se não conseguir, uso a data de modificação.
def _momento(caminho):
    # Capturo separadamente oito dígitos da data e seis do horário.
    m = re.search(r'(\d{8})_(\d{6})', Path(caminho).name)
    if m:
        # Tento os dois formatos de data presentes nos nomes históricos.
        for formato in ('%d%m%Y%H%M%S', '%Y%m%d%H%M%S'):
            try:
                return datetime.strptime(m.group(1) + m.group(2), formato)
            # Se o formato não corresponder à data, tento o próximo.
            except ValueError:
                pass
    # Se não encontrar uma data válida, uso o horário de modificação do arquivo.
    return datetime.fromtimestamp(Path(caminho).stat().st_mtime)


# ============================================================
# LEITURA E VALIDAÇÃO DOS ARQUIVOS JSON
# ============================================================
# Carrego o JSON e verifico se contém uma lista de resultados.
def _ler(arquivo):
    # Leio o texto UTF-8 e converto o JSON em objetos Python.
    dados = json.loads(Path(arquivo).read_text(encoding='utf-8'))
    # Exijo um dicionário com a lista resultados; não valido aqui todos os campos internos.
    if not isinstance(dados, dict) or not isinstance(dados.get('resultados'), list):
        raise ValueError(f'JSON de execução inválido: {arquivo}')
    return dados


# ============================================================
# EXCLUSÃO DE EXECUÇÕES SUBSTITUÍDAS
# ============================================================
# Evito contar a execução original e sua recuperação como experimentos distintos.
def sem_substituidas(arquivos):
    """Tira da lista a execução original quando existe a sua recuperação (_recuperacao).

    A recuperação refaz só as falhas técnicas e guarda o resto, então ela substitui a original."""
    # Uso um conjunto de nomes para identificar originais substituídas.
    substituidas = set()
    for arquivo in arquivos:
        try:
            # Recupero o caminho da execução que deu origem à recuperação.
            origem = _ler(arquivo).get('recuperacao_de')
        except (OSError, ValueError, json.JSONDecodeError):
            continue
        if origem:
            # Separo tanto barras do Windows quanto do Linux e guardo somente o nome do arquivo.
            substituidas.add(re.split(r'[\\/]', str(origem))[-1])
    # Retiro os nomes substituídos da lista, sem apagar arquivos do disco.
    return [a for a in arquivos if Path(a).name not in substituidas]


# ============================================================
# SELEÇÃO DAS EXECUÇÕES EXPERIMENTAIS
# ============================================================
# Seleciono a execução concluída mais recente de cada técnica após aplicar os filtros.
def escolher_execucoes(dataset, limite='qualquer', exemplos=None, pasta=None):
    # ------------------------------------------------------------
    # Definição da pasta de busca
    # ------------------------------------------------------------
    # Uso a pasta informada ou, na ausência dela, a pasta resultados do projeto.
    pasta = Path(pasta) if pasta else RAIZ / 'resultados'
    # Mantenho um mapa técnica → arquivo e uma lista de ressalvas.
    escolhidas, avisos = {}, []
    for tecnica in TECNICAS:
        # Construo o caminho específico da técnica e do conjunto de dados.
        base = pasta / tecnica / dataset
        candidatas = []
        if base.exists():
            # Percorro também as subpastas de configurações.
            for arquivo in base.rglob('*.json'):
                # Ignoro checkpoints e arquivos derivados.
                if arquivo.name.endswith(('.progresso.json', '.auditado.json', '.revisoes.json', '.final.json')):
                    continue
                try:
                    d = _ler(arquivo)
                except (OSError, ValueError, json.JSONDecodeError):
                    continue
                # Uso um dicionário vazio quando os parâmetros não estão disponíveis.
                p = d.get('parametros') or {}
                # Aceito somente resultados concluídos da técnica e do conjunto solicitados.
                if d.get('status') not in ('concluido', 'concluido_com_falhas') or d.get('dataset') != dataset or d.get('tecnica') != tecnica:
                    continue
                # Só aplico o filtro de limite quando ele foi solicitado; None representa todos.
                if limite != 'qualquer' and p.get('limite') != limite:
                    continue
                # Filtro a quantidade de demonstrações somente quando informada.
                if exemplos is not None and p.get('quantidade_exemplos') != exemplos:
                    continue
                # Guardo o caminho da execução que passou pelos filtros.
                candidatas.append(arquivo)
        # Registro quantas candidatas existiam antes de eliminar originais.
        # ------------------------------------------------------------
        # Tratamento das recuperações
        # ------------------------------------------------------------
        antes = len(candidatas)
        candidatas = sem_substituidas(candidatas)
        # Comparo as quantidades para registrar quantos originais foram descartados.
        if antes != len(candidatas):
            avisos.append(f'{ROTULO[tecnica]}: {antes - len(candidatas)} execução(ões) original(is) '
                          'ignorada(s) porque existe uma recuperação de falhas técnicas.')
        if candidatas:
            # Escolho pela data interpretada e, em caso de empate, pela modificação.
            escolhidas[tecnica] = max(candidatas, key=lambda a: (_momento(a), a.stat().st_mtime))
            # Aviso que havia alternativas; a data mais recente não garante menos falhas.
            if len(candidatas) > 1:
                avisos.append(f'{ROTULO[tecnica]}: {len(candidatas)} candidatas; selecionada a mais recente. '
                              'Verifique se pertence à condição experimental pretendida.')
        else:
            avisos.append(f'{ROTULO[tecnica]}: nenhuma execução concluída encontrada.')
    return escolhidas, avisos


# ============================================================
# CARREGAMENTO E REVISÃO DOS VEREDITOS
# ============================================================
# Padronizo IDs, incorporo revisões humanas quando solicitadas e separo falhas técnicas.
def carregar_execucao(arquivo, revisor=None):
    dados = _ler(arquivo)
    questoes = dados['resultados']
    # Converto IDs para texto antes de verificar duplicidade.
    # ------------------------------------------------------------
    # Padronização dos identificadores
    # ------------------------------------------------------------
    ids = [str(q['id']) for q in questoes]
    if len(ids) != len(set(ids)):
        raise ValueError(f'IDs duplicados em {arquivo}')
    # Padronizar IDs ANTES de associar os vereditos e comparar execuções.
    # Guardar o original apenas para rastreabilidade.
    for q in questoes:
        # Preservo o identificador anterior para rastreabilidade, apenas em memória.
        q['id_original'] = q['id']
        # Uniformizo IDs para que 15 e '15' possam ser associados.
        q['id'] = str(q['id'])
    # Só incorporo revisões do Censo quando recebo um revisor.
    # ------------------------------------------------------------
    # Incorporação da revisão humana
    # ------------------------------------------------------------
    if dados.get('dataset') == 'censo' and revisor:
        # Carrego as decisões armazenadas separadamente do resultado original.
        revisoes = carregar_revisoes(arquivo)
        # Compatibilidade com revisões antigas que guardam IDs numéricos.
        for revisao in revisoes:
            if isinstance(revisao, dict) and 'id' in revisao:
                revisao['id'] = str(revisao['id'])
        # Aplico as decisões finais da revisão selecionada.
        decisoes = acertos_finais(questoes, revisoes, revisor)
        # Uniformizo também as chaves do mapa de decisões finais.
        veredito = {str(k): v for k, v in decisoes.items()}
    else:
        # Sem revisão selecionada, aceito apenas True ou False; os demais ficam pendentes.
        veredito = {q['id']: q.get('acertou') if isinstance(q.get('acertou'), bool) else None
                    for q in questoes}
    # Uma falha técnica nunca deve ser contabilizada como acerto ou erro de conteúdo.
    for q in questoes:
        if q.get('falha_tecnica'):
            # Impeço que uma falha explícita seja contabilizada como acerto ou erro de conteúdo.
            veredito[q['id']] = None
    return {'arquivo': Path(arquivo), 'dados': dados, 'questoes': questoes,
            'tecnica': dados['tecnica'], 'dataset': dados['dataset'], 'veredito': veredito}


# ============================================================
# IDENTIFICAÇÃO DE FALHAS TÉCNICAS
# ============================================================
# Reconheço falhas explícitas e registros antigos pelo texto do motivo.
def _falha(q):
    if q.get('falha_tecnica'):
        return True
    # Reconheço também o prefixo usado em registros antigos de falha.
    return str(q.get('motivo') or '').lower().startswith('falha na consulta ao modelo')


# ============================================================
# CÁLCULO DA ACURÁCIA
# ============================================================
# Calculo acertos, pendências, limites possíveis e acurácia final somente sem pendências.
def resumo_acuracia(e):
    # Excluo exemplos da população de avaliação.
    qs = [q for q in e['questoes'] if not q.get('usada_como_exemplo')]
    # Retiro falhas técnicas do denominador de acurácia.
    validas = [q for q in qs if not _falha(q)]
    # Conto somente vereditos booleanos verdadeiros como acertos.
    # ------------------------------------------------------------
    # Contagem dos vereditos
    # ------------------------------------------------------------
    acertos = sum(e['veredito'].get(q['id']) is True for q in validas)
    # Conto vereditos None separadamente; não os trato como erros definitivos.
    pendentes = sum(e['veredito'].get(q['id']) is None for q in validas)
    # Uso o número de questões sem falha, inclusive pendentes, como denominador.
    n = len(validas)
    # Registro também os limites possíveis enquanto houver pendências.
    resultado = {'questoes': len(qs), 'avaliadas': n, 'falhas_tecnicas': len(qs) - n,
                 'pendentes': pendentes, 'acertos': acertos,
                 'acuracia': None, 'ic95': None,
                 'minimo': acertos / n if n else None,
                 'maximo': (acertos + pendentes) / n if n else None,
                 'acertos_por_questao_planejada': acertos / len(qs) if qs else None}
    # Não divulgo acurácia final se ainda houver revisão pendente.
    if n and not pendentes:
        resultado['acuracia'] = acertos / n
        # Calculo Wilson somente quando todos os vereditos válidos estão definidos.
        resultado['ic95'] = intervalo_wilson(acertos, n)
    return resultado


# ============================================================
# COMPARAÇÃO PAREADA E TESTE DE MCNEMAR
# ============================================================
# Comparo os vereditos das mesmas questões e calculo McNemar sobre os pares discordantes.
def comparar_pareado(a, b):
    # Construo conjuntos de IDs elegíveis em cada técnica.
    qa = {q['id'] for q in a['questoes'] if not _falha(q) and not q.get('usada_como_exemplo')}
    qb = {q['id'] for q in b['questoes'] if not _falha(q) and not q.get('usada_como_exemplo')}
    # Uso a interseção para comparar exatamente as mesmas questões.
    pares = [(a['veredito'].get(i), b['veredito'].get(i)) for i in sorted(qa & qb)]
    # Excluo pares sem dois vereditos definitivos.
    pares = [(x, y) for x, y in pares if isinstance(x, bool) and isinstance(y, bool)]
    n = len(pares)
    # Conto os casos em que somente A ou somente B acertou.
    # ------------------------------------------------------------
    # Pares discordantes e acurácias
    # ------------------------------------------------------------
    so_a = sum(x and not y for x, y in pares)
    so_b = sum(y and not x for x, y in pares)
    # Calculo a acurácia de A exclusivamente nos pares elegíveis.
    aa = sum(x for x, _ in pares) / n if n else None
    # Calculo a acurácia de B sobre exatamente os mesmos pares.
    ab = sum(y for _, y in pares) / n if n else None
    # Registro IDs, contingência, diferença em pontos percentuais e p-valor.
    return {'ids_pareados': [i for i in sorted(qa & qb) if isinstance(a['veredito'].get(i), bool) and isinstance(b['veredito'].get(i), bool)],
            'n_pareado': n, 'so_a': so_a, 'so_b': so_b,
            'ambos_certos': sum(x and y for x, y in pares),
            'ambos_errados': sum(not x and not y for x, y in pares),
            'acuracia_a': aa, 'acuracia_b': ab,
            'diferenca_pp': 100 * (ab - aa) if n else None,
            'p_mcnemar': mcnemar_exato(so_a, so_b) if n else None,
            'questoes_fora_do_par': len(qa ^ qb),
            'questoes_sem_veredito_em_ambas': len(qa & qb) - n}


# ============================================================
# MÉDIA DAS MEDIDAS DISPONÍVEIS
# ============================================================
# Calculo a média apenas de valores numéricos finitos e registro o denominador.
def _media_presente(qs, campo):
    # Acumulo somente medidas utilizáveis, sem substituir ausências por zero.
    valores = []
    for q in qs:
        # Recupero a medida pelo nome do campo; get retorna None se estiver ausente.
        valor = q.get(campo)
        # Excluo booleanos (subclasse de int), NaN e infinito.
        if isinstance(valor, (int, float)) and not isinstance(valor, bool) and math.isfinite(valor):
            valores.append(float(valor))
    # Retorno a média e seu denominador; sem medidas, retorno None e zero.
    return sum(valores) / len(valores) if valores else None, len(valores)


# ============================================================
# VALIDAÇÃO NUMÉRICA
# ============================================================
# Valido números finitos sem aceitar booleanos como números.
def _numero(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


# ============================================================
# VERIFICAÇÃO DA COMPLETUDE DOS TOKENS
# ============================================================
# Confiro a presença dos tokens e a soma das gerações previstas.
def _tokens_completos(q, n_previsto=None):
    """A questão só entra na média de tokens se entrada e saída existem e, quando há gerações
    (Self-Consistency), todas as n previstas foram registradas com seus tokens."""
    # Exijo tokens de entrada e saída na questão.
    if not (_numero(q.get('tokens_entrada')) and _numero(q.get('tokens_saida'))):
        return False
    # Verifico as amostras quando a execução registra gerações individuais.
    amostras = q.get('amostras')
    # Se existe quantidade prevista, exijo que as gerações estejam registradas.
    if n_previsto and not amostras:
        return False                      # SC sem as gerações salvas: o total não é comprovável
    if amostras:
        # Rejeito registros cuja quantidade de amostras difere da prevista.
        if n_previsto and len(amostras) != n_previsto:
            return False
        # Exijo os dois valores de tokens em cada amostra.
        if not all(_numero(a.get('tokens_entrada')) and _numero(a.get('tokens_saida')) for a in amostras):
            return False
        # o total da questão tem de ser a soma das gerações
        return (sum(a['tokens_entrada'] for a in amostras) == q['tokens_entrada']
                and sum(a['tokens_saida'] for a in amostras) == q['tokens_saida'])
    return True


# ============================================================
# CONSOLIDAÇÃO DO CUSTO COMPUTACIONAL
# ============================================================
# Consolido tempo e tokens registrados, sem realizar novas inferências.
def custo(e):
    # Retiro exemplos, mas não filtro explicitamente falhas nesta função.
    qs = [q for q in e['questoes'] if not q.get('usada_como_exemplo')]
    resultado = {'questoes': len(qs)}
    # Associo os nomes dos campos originais aos nomes das médias no relatório.
    for campo, nome in [('tempo_segundos', 'tempo_medio_s'),
                        ('tokens_entrada', 'tokens_entrada_medio'),
                        ('tokens_saida', 'tokens_saida_medio')]:
        media, n = _media_presente(qs, campo)
        resultado[nome] = media
        # Registro quantas medidas sustentam cada média.
        resultado[nome + '_n'] = n
    # Tokens: entrada e saída são medidas SOBRE AS MESMAS questões. Só entra a questão com os dois valores
    # e, na Self-Consistency, com todas as gerações previstas registradas (soma das n amostras).
    # Recupero o número de amostras previsto nos parâmetros.
    # ------------------------------------------------------------
    # Validação conjunta dos tokens
    # ------------------------------------------------------------
    n_prev = (e['dados'].get('parametros') or {}).get('n_amostras')
    # Uso o mesmo conjunto de questões para as duas médias de tokens.
    validas = [q for q in qs if _tokens_completos(q, n_prev)]
    # Converto os tokens de entrada das questões completas para números reais.
    ent = [float(q['tokens_entrada']) for q in validas]
    # Uso as mesmas questões para os tokens de saída.
    sai = [float(q['tokens_saida']) for q in validas]
    resultado['tokens_entrada_medio'] = sum(ent) / len(ent) if ent else None
    resultado['tokens_saida_medio'] = sum(sai) / len(sai) if sai else None
    # Somando entrada e saída e dividindo pelo mesmo N, obtenho o custo médio total por questão.
    resultado['tokens_total_medio'] = (sum(ent) + sum(sai)) / len(ent) if ent else None
    resultado['tokens_entrada_medio_n'] = resultado['tokens_saida_medio_n'] = len(validas)
    # Somo tempos registrados; isso não equivale necessariamente ao tempo de relógio do experimento.
    resultado['tempo_total_registrado_s'] = sum(q['tempo_segundos'] for q in qs
        if isinstance(q.get('tempo_segundos'), (int, float)) and not isinstance(q.get('tempo_segundos'), bool))
    return resultado


# ============================================================
# CONTABILIZAÇÃO DAS FALHAS E LIMITES
# ============================================================
# Contabilizo falhas, respostas vazias, limites de geração e amostras sem extração.
def falhas(e):
    qs = [q for q in e['questoes'] if not q.get('usada_como_exemplo')]
    n = len(qs)
    # Reúno todas as amostras registradas em uma lista.
    # Achato as listas de amostras de todas as questões em uma única lista.
    amostras = [a for q in qs for a in (q.get('amostras') or [])]
    return {'questoes': n,
            'falhas_tecnicas': sum(_falha(q) for q in qs),
            'respostas_vazias': sum(not str(q.get('resposta') or '').strip() for q in qs),
            'limite_tokens': sum(bool(q.get('amostras_limite_tokens') or q.get('limite_tokens_atingido')) for q in qs),
            'amostras_sem_extracao': sum(not str(a.get('resposta_extraida') or '').strip() for a in amostras),
            'total_amostras': len(amostras)}


# ============================================================
# CRITÉRIOS DE COMPARABILIDADE
# ============================================================
# Identifico diferenças que impedem uma comparação estrita.
def motivos_nao_comparavel(execucoes):
    """Motivos que tornam a comparação inadequada (lista vazia = comparável)."""
    # Acumulo razões de incompatibilidade; uma lista vazia significa aprovação pelos critérios implementados.
    motivos = []
    if len(execucoes) < 3:
        motivos.append('faltam técnicas: ' + ', '.join(ROTULO[t] for t in TECNICAS if t not in execucoes))
    # Comparo conjuntos de IDs, não apenas suas quantidades.
    ids = {t: {q['id'] for q in e['questoes'] if not q.get('usada_como_exemplo')} for t, e in execucoes.items()}
    # Transformo cada conjunto em frozenset para comparar conjuntos dentro de outro conjunto.
    if len({frozenset(x) for x in ids.values()}) > 1:
        motivos.append('questões diferentes: ' + ', '.join(f'{ROTULO[t]}={len(v)}' for t, v in ids.items()))
    par = {t: e['dados'].get('parametros') or {} for t, e in execucoes.items()}
    # Verifico os parâmetros que devem coincidir.
    for campo in ('modelo', 'quantidade_exemplos', 'ids_exemplos', 'maximo_tokens_resposta',
                  'num_ctx', 'top_k', 'top_p'):
        # Serializo os parâmetros para comparar inclusive listas de IDs, preservando sua ordem.
        if len({json.dumps(p.get(campo), sort_keys=True) for p in par.values()}) > 1:
            motivos.append(f'parâmetro "{campo}" difere')
    # Ausência de metadados não demonstra igualdade de condições.
    for campo in ('modelo', 'quantidade_exemplos'):
        # Não considero ausência de modelo ou quantidade de exemplos uma prova de igualdade.
        if any(p.get(campo) is None for p in par.values()):
            motivos.append(f'parâmetro obrigatório \"{campo}\" ausente')
    if len(execucoes) > 1 and any(p.get('ids_exemplos') is None for p in par.values()):
        motivos.append('identidade dos exemplos não documentada (ids_exemplos ausente)')
    return motivos


# ============================================================
# AVISOS SOBRE AS CONDIÇÕES EXPERIMENTAIS
# ============================================================
# Registro diferenças de parâmetros e ressalvas sobre hardware e temperatura.
def avisos_de_comparabilidade(execucoes):
    avisos = []
    if len(execucoes) < 3:
        avisos.append('Comparação incompleta: nem todas as três técnicas foram encontradas.')
    ids = {t: {q['id'] for q in e['questoes'] if not q.get('usada_como_exemplo')}
           for t, e in execucoes.items()}
    # Transformo cada conjunto em frozenset para comparar conjuntos dentro de outro conjunto.
    if len({frozenset(x) for x in ids.values()}) > 1:
        avisos.append('As técnicas não usaram exatamente as mesmas questões. Comparações pareadas usam a interseção.')
    # Recupero parâmetros para registrar também diferenças esperadas entre técnicas.
    parametros = {t: e['dados'].get('parametros') or {} for t, e in execucoes.items()}
    for campo in ('modelo', 'quantidade_exemplos', 'ids_exemplos', 'maximo_tokens_resposta',
                  'num_ctx', 'top_k', 'top_p', 'temperatura', 'n_amostras'):
        # Reúno valores distintos; diferenças de temperatura e número de amostras também geram avisos.
        valores = {json.dumps(p.get(campo), sort_keys=True, ensure_ascii=False) for p in parametros.values()}
        if len(valores) > 1:
            avisos.append(f'Parâmetro diferente: {campo} — ' + '; '.join(
                f'{ROTULO[t]}={p.get(campo)}' for t, p in parametros.items()))
    avisos.append('Tempo é comparável apenas com hardware e carga de máquina equivalentes; '
                  'diferenças de temperatura podem confundir o efeito da técnica.')
    return avisos


# ============================================================
# GERAÇÃO DO RELATÓRIO E CUSTO-BENEFÍCIO
# ============================================================
# Reúno as análises e comparo custo e benefício nas questões pareadas.
def gerar(dataset, limite='qualquer', exemplos=None, revisor=None, pasta=None, arquivos=None,
          estrito=False):
    """estrito=True: sem comparação pareada quando as execuções não são comparáveis."""
    # Permito selecionar arquivos explicitamente ou por busca automática.
    # ------------------------------------------------------------
    # Seleção manual ou automática
    # ------------------------------------------------------------
    if arquivos:
        selecionados = {t: Path(p) for t, p in arquivos.items() if p}
        avisos = []
    else:
        selecionados, avisos = escolher_execucoes(dataset, limite, exemplos, pasta)
    # Carrego os resultados e verifico sua compatibilidade com o pedido.
    execucoes = {t: carregar_execucao(p, revisor) for t, p in selecionados.items()}
    for t, e in execucoes.items():
        if e['dataset'] != dataset or e['tecnica'] != t:
            raise ValueError(f'Execução incompatível: {e["arquivo"]}')
        if e['dados'].get('status') not in ('concluido', 'concluido_com_falhas'):
            raise ValueError(f'Execução ainda não concluída: {e["arquivo"]}')
    # Acrescento as ressalvas ao relatório sem interromper automaticamente a análise.
    avisos.extend(avisos_de_comparabilidade(execucoes))
    # Inicializo a estrutura do relatório com rastreabilidade dos arquivos.
    # ------------------------------------------------------------
    # Estrutura do relatório
    # ------------------------------------------------------------
    rel = {'dataset': dataset, 'execucoes': {t: str(e['arquivo']) for t, e in execucoes.items()},
           'parametros': {t: e['dados'].get('parametros', {}) for t, e in execucoes.items()},
           'comparavel': not motivos_nao_comparavel(execucoes),
           'motivos_nao_comparavel': motivos_nao_comparavel(execucoes), 'estrito': estrito,
           'avisos': avisos, 'acuracia': {}, 'comparacoes': {}, 'custo': {}, 'falhas': {},
           'self_consistency_amostras': None, 'custo_beneficio': {}}
    # Calculo os resumos individuais antes das comparações.
    for t, e in execucoes.items():
        rel['acuracia'][t] = resumo_acuracia(e)
        rel['custo'][t] = custo(e)
        rel['falhas'][t] = falhas(e)
    # Bloqueio os pares no modo estrito quando existem motivos de incompatibilidade.
    # ------------------------------------------------------------
    # Comparações pareadas
    # ------------------------------------------------------------
    # Bloqueio os pares apenas quando o modo estrito está ativo e existem incompatibilidades.
    bloquear = estrito and rel['motivos_nao_comparavel']
    if bloquear:
        avisos.append('Comparação pareada NÃO feita (modo estrito): ' + '; '.join(rel['motivos_nao_comparavel']))
    # Percorro os pares definidos, ou uma lista vazia quando a comparação está bloqueada.
    for a, b in ([] if bloquear else PARES):
        if a in execucoes and b in execucoes:
            rel['comparacoes'][f'{a}__vs__{b}'] = comparar_pareado(execucoes[a], execucoes[b])
    # Reutilizo a análise complementar das amostras já salvas.
    # Analiso as amostras armazenadas independentemente do bloqueio das comparações pareadas.
    if 'self_consistency' in execucoes:
        rel['self_consistency_amostras'] = analisar(execucoes['self_consistency'])
    # ------------------------------------------------------------
    # Análise de custo-benefício
    # ------------------------------------------------------------
    # Uso Few-Shot e CoT como referências separadas para medir o ganho da SC.
    for base in ('few_shot', 'chain_of_thought'):
        chave = f'{base}__vs__self_consistency'
        if chave not in rel['comparacoes']:
            continue
        # Recupero o ganho e os IDs da comparação pareada.
        diferenca = rel['comparacoes'][chave]['diferenca_pp']
        # Recupero os IDs com vereditos definitivos nas duas técnicas.
        ids = set(rel['comparacoes'][chave]['ids_pareados'])
        # Registro médias individuais de custo (estrutura local não utilizada depois).
        # Calculo médias por técnica neste mapa auxiliar; ele não é exportado nem usado depois nesta versão.
        custos_pareados = {}
        for tecnica in (base, 'self_consistency'):
            qs = [q for q in execucoes[tecnica]['questoes'] if q['id'] in ids]
            custos_pareados[tecnica] = {}
            for campo in ('tempo_segundos', 'tokens_entrada', 'tokens_saida'):
                media, quantidade = _media_presente(qs, campo)
                custos_pareados[tecnica][campo] = {'media': media, 'n': quantidade}
        # Comparação de custos somente nas questões com medidas presentes em AMBAS as técnicas.
        # Defino uma função local para calcular médias sobre registros presentes nos dois lados.
        # ------------------------------------------------------------
        # Medidas comuns aos pares
        # ------------------------------------------------------------
        # Defino uma função local que usa os IDs e a técnica base da comparação atual.
        def custo_comum(campo):
            # Guardo pares de medidas presentes simultaneamente nas duas técnicas.
            registros = []
            qa = {q['id']: q for q in execucoes[base]['questoes']}
            qb = {q['id']: q for q in execucoes['self_consistency']['questoes']}
            for i in ids:
                # Recupero a mesma medida da mesma questão nas duas técnicas.
                x, y = qa[i].get(campo), qb[i].get(campo)
                if all(isinstance(v, (int, float)) and not isinstance(v, bool)
                       and math.isfinite(v) and v >= 0 for v in (x, y)):
                    registros.append((float(x), float(y)))
            # Sem pares de medidas válidas, não calculo médias nem diferenças.
            if not registros:
                return None, None, 0
            return (sum(x for x, _ in registros) / len(registros),
                    sum(y for _, y in registros) / len(registros), len(registros))
        # Calculo custos comuns por campo; os denominadores podem diferir.
        # Recebo tempo médio da base, tempo médio da SC e quantidade de pares com tempo.
        tb, ts, n_tempo = custo_comum('tempo_segundos')
        # Recupero as médias de entrada e o N comum; nesta versão apenas o N é usado depois.
        entrada_b, entrada_s, n_entrada = custo_comum('tokens_entrada')
        # Recupero as médias de saída e o N comum; nesta versão apenas o N é usado depois.
        saida_b, saida_s, n_saida = custo_comum('tokens_saida')
        # Subtraio o tempo da base do tempo da SC; um valor negativo indica redução.
        adicional = ts - tb if tb is not None else None
        # Indexo questões por ID para acessar os dois registros correspondentes.
        qa = {q['id']: q for q in execucoes[base]['questoes']}
        qb = {q['id']: q for q in execucoes['self_consistency']['questoes']}
        # ------------------------------------------------------------
        # Diferença de tokens totais
        # ------------------------------------------------------------
        # Exijo entrada e saída nas duas técnicas para comparar o custo total.
        pares_tokens = []
        for identificador in ids:
            x, y = qa[identificador], qb[identificador]
            # Exijo os quatro valores de tokens para comparar o total de cada par.
            valores = [x.get('tokens_entrada'), x.get('tokens_saida'),
                       y.get('tokens_entrada'), y.get('tokens_saida')]
            if all(isinstance(v, (int, float)) and not isinstance(v, bool)
                   and math.isfinite(v) and v >= 0 for v in valores):
                # Guardo o total entrada + saída da base e da SC para a mesma questão.
                pares_tokens.append((valores[0] + valores[1], valores[2] + valores[3]))
        # Calculo a diferença média de tokens entre SC e a técnica base.
        tokens_adicionais = (sum(y - x for x, y in pares_tokens) / len(pares_tokens)
                             if pares_tokens else None)
        # Relaciono ganho em pontos percentuais ao custo adicional positivo.
        # ------------------------------------------------------------
        # Indicadores de eficiência
        # ------------------------------------------------------------
        rel['custo_beneficio'][chave] = {
            'ganho_pp_pareado': diferenca, 'tempo_adicional_s': adicional,
            'n_tempo_pareado': n_tempo, 'n_tokens_entrada_pareado': n_entrada,
            'n_tokens_saida_pareado': n_saida, 'n_tokens_totais_pareados': len(pares_tokens),
            'tokens_adicionais_medios': tokens_adicionais,
            'ganho_pp_por_1000_tokens_adicionais': (1000 * diferenca / tokens_adicionais
                if diferenca is not None and tokens_adicionais is not None and tokens_adicionais > 0 else None),
            'ganho_pp_por_segundo_adicional': (diferenca / adicional if diferenca is not None
                and adicional is not None and adicional > 0 else None),
            'multiplicador_tempo': ts / tb if tb and ts is not None else None}
    return rel


# ============================================================
# FORMATAÇÃO DE PERCENTUAIS
# ============================================================
# Formato proporções como percentuais para leitura humana.
def _pct(valor):
    return '—' if valor is None else f'{100 * valor:.2f}%'


# ============================================================
# FORMATAÇÃO DE VALORES NUMÉRICOS
# ============================================================
# Formato números com casas decimais e represento ausência por travessão.
def _num(valor, casas=2):
    return '—' if valor is None else f'{valor:.{casas}f}'


# ============================================================
# CONSTRUÇÃO DE TABELAS MARKDOWN
# ============================================================
# Construo uma tabela Markdown a partir de cabeçalhos e linhas.
def _tabela(cabecalho, linhas):
    return '\n'.join(['| ' + ' | '.join(cabecalho) + ' |',
                      '| ' + ' | '.join('---' for _ in cabecalho) + ' |'] +
                     ['| ' + ' | '.join(map(str, linha)) + ' |' for linha in linhas])


# ============================================================
# MONTAGEM DO RELATÓRIO MARKDOWN
# ============================================================
# Transformo o relatório estruturado em texto legível.
def para_markdown(rel):
    # Inicio o relatório com o conjunto de dados e os arquivos analisados.
    out = [f'# Avaliação experimental — {rel["dataset"]}', '', '## Arquivos analisados', '']
    out.extend(f'- {ROTULO[t]}: `{p}`' for t, p in rel['execucoes'].items())
    if not rel.get('comparavel', True):
        out += ['', '**ATENÇÃO — execuções NÃO comparáveis:** ' + '; '.join(rel['motivos_nao_comparavel'])]
    out += ['', '## Avisos de comparabilidade', '']
    out.extend(f'- {a}' for a in rel['avisos'])
    # Apresento acurácia ou faixa de resultados possíveis.
    out += ['', '## Acurácia', '']
    out.append(_tabela(('Técnica', 'Planejadas', 'N sem falha', 'Acertos', 'Pendentes', 'Acurácia',
                        'IC Wilson 95%', 'Acertos / planejadas', 'Falhas técnicas'), [
        (ROTULO[t], r['questoes'], r['avaliadas'], r['acertos'], r['pendentes'],
         _pct(r['acuracia']) if r['acuracia'] is not None
         else f'faixa {_pct(r["minimo"])} a {_pct(r["maximo"])}',
         f'{_pct(r["ic95"][0])} a {_pct(r["ic95"][1])}' if r['ic95'] else 'não se aplica',
         _pct(r['acertos_por_questao_planejada']), r['falhas_tecnicas'])
        for t, r in rel['acuracia'].items()]))
    out.append('\n"Faixa" = mínimo e máximo enquanto há revisão humana pendente; NÃO é intervalo de '
               'confiança. "Acertos / planejadas" conta falha técnica e pendência como não acerto.')
    # Apresento os pares discordantes e o p-valor bicaudal.
    out += ['', '## Comparações pareadas — McNemar exato', '']
    out.append(_tabela(('Par', 'N comum', 'Diferença (pp)', 'Só A', 'Só B', 'p bicaudal'), [
        (f'{ROTULO[a]} × {ROTULO[b]}', r['n_pareado'], _num(r['diferenca_pp']),
         r['so_a'], r['so_b'], _num(r['p_mcnemar'], 5))
        for chave, r in rel['comparacoes'].items() for a, b in [chave.split('__vs__')]]))
    # Apresento as medidas de custo disponíveis.
    out += ['', '## Custo computacional', '']
    out.append(_tabela(('Técnica', 'Tempo médio (s)', 'N tempo', 'Tokens entrada', 'Tokens saída'), [
        (ROTULO[t], _num(r['tempo_medio_s']), r['tempo_medio_s_n'],
         _num(r['tokens_entrada_medio']), _num(r['tokens_saida_medio']))
        for t, r in rel['custo'].items()]))
    # Apresento ganhos e custos adicionais; ausência de medida aparece como travessão.
    out += ['', '## Custo-benefício (ganho pareado)', '']
    out.append(_tabela(('Comparação', 'Ganho (pp)', 'Tempo adicional (s)', 'N tempo pareado', 'Multiplicador tempo', 'pp/s adicional', 'Tokens adicionais', 'pp/1000 tokens'), [
        (chave.replace('__vs__', ' → '), _num(r['ganho_pp_pareado']),
         _num(r['tempo_adicional_s']), r.get('n_tempo_pareado', 0),
         _num(r['multiplicador_tempo']), _num(r['ganho_pp_por_segundo_adicional'], 4),
         _num(r.get('tokens_adicionais_medios'), 0),
         _num(r.get('ganho_pp_por_1000_tokens_adicionais'), 4))
        for chave, r in rel['custo_beneficio'].items()]))
    # Apresento contagens diagnósticas, que podem se sobrepor.
    out += ['', '## Falhas', '']
    out.append(_tabela(('Técnica', 'Falhas técnicas', 'Respostas vazias', 'Limite de tokens', 'Amostras sem extração / total'), [
        (ROTULO[t], r['falhas_tecnicas'], r['respostas_vazias'], r['limite_tokens'],
         f'{r["amostras_sem_extracao"]}/{r["total_amostras"]}') for t, r in rel['falhas'].items()]))
    # Incluo as curvas de amostras quando a análise está disponível.
    sc = rel['self_consistency_amostras']
    if sc:
        out += ['', '## Self-Consistency — primeiras k amostras', '']
        # Só apresento curvas quando o módulo de amostras conseguiu analisá-las.
        if sc['disponivel']:
            # Priorizo a curva com as mesmas questões em todos os valores de k.
            if sc.get('por_k_mesmas_questoes'):
                out += ['', '### Curva principal: mesmas questões em todos os k', '']
                out.append(_tabela(('k', 'Questões', 'Acertos', 'Acurácia', 'Empates'), [
                    (r['k'], r['questoes'], r['acertos'], _pct(r['acuracia']), r['empates'])
                    for r in sc['por_k_mesmas_questoes']]))
            # Apresento também a curva cujo denominador pode mudar conforme k.
            out += ['', '### Curva exploratória: N variável', '']
            out.append(_tabela(('k', 'Questões', 'Acertos', 'Acurácia', 'Empates'), [
                (r['k'], r['questoes'], r['acertos'], _pct(r['acuracia']), r['empates'])
                for r in sc['por_k']]))
            out.append('\n' + sc['observacao'])
            out.append(f'\nAnálise {"COMPLETA" if sc["completo"] else "PARCIAL"}: '
                       f'{sc["questoes_com_amostras"]} de {sc["questoes_planejadas"]} questões com amostras'
                       + (f'; fora: {", ".join(map(str, sc["questoes_excluidas"][:10]))}'
                          if sc['questoes_excluidas'] else '') + '.')
            out.append(f'\nAcurácia média de UMA amostra: {_pct(sc["acuracia_amostra_unica_media"])}; '
                       f'alguma amostra acerta (teto): {_pct(sc["acuracia_qualquer_amostra_certa"])}.')
        else:
            # Quando a análise não é possível, apresento o motivo registrado.
            out.append(sc['motivo'])
    out += ['', 'Nota: significância estatística não implica benefício prático. '
           'Comparações com configurações diferentes exigem interpretação cautelosa.']
    # Uno as linhas com quebras de linha e acrescento uma quebra final.
    return '\n'.join(out) + '\n'


# ============================================================
# INTERFACE DE LINHA DE COMANDO E EXPORTAÇÃO
# ============================================================
# Recebo argumentos da linha de comando e salvo os dois formatos de relatório.
def main(argv=None):
    # Configuro a interface de linha de comando.
    # ------------------------------------------------------------
    # Argumentos disponíveis
    # ------------------------------------------------------------
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Exijo um dos três conjuntos de dados como argumento posicional.
    p.add_argument('dataset', choices=('gsm8k', 'aqua_rat', 'censo'))
    # Aceito qualquer limite por padrão, todos ou um número convertido posteriormente.
    p.add_argument('--limite', default='qualquer')
    # Recebo a quantidade de demonstrações como inteiro.
    p.add_argument('--exemplos', type=int)
    # Permito selecionar as decisões de um revisor humano do Censo.
    p.add_argument('--revisor')
    # Permito alterar a pasta de busca dos resultados.
    p.add_argument('--pasta')
    # Permito escolher onde salvar os relatórios.
    p.add_argument('--saida')
    # Permito indicar explicitamente o JSON Few-Shot.
    p.add_argument('--few')
    # Permito indicar explicitamente o JSON CoT.
    p.add_argument('--cot')
    # Permito indicar explicitamente o JSON Self-Consistency.
    p.add_argument('--sc')
    # Uso store_true para ativar o bloqueio por uma opção sem valor adicional.
    p.add_argument('--estrito', action='store_true',
                   help='não faz comparação pareada se as execuções não forem comparáveis')
    # ------------------------------------------------------------
    # Interpretação dos argumentos
    # ------------------------------------------------------------
    # Interpreto os argumentos recebidos; argv permite fornecer uma lista em testes.
    args = p.parse_args(argv)
    # Distingo qualquer limite, todos os registros e um limite inteiro.
    limite = args.limite if args.limite == 'qualquer' else (None if args.limite == 'todos' else int(args.limite))
    arquivos = {'few_shot': args.few, 'chain_of_thought': args.cot, 'self_consistency': args.sc}
    # Retiro opções de arquivos que não foram preenchidas.
    arquivos = {t: caminho for t, caminho in arquivos.items() if caminho}
    # Gero o relatório usando as opções informadas.
    rel = gerar(args.dataset, limite, args.exemplos, args.revisor, args.pasta, arquivos or None,
                estrito=args.estrito)
    # Encerro com código 1 quando nenhuma execução foi localizada.
    if not rel['execucoes']:
        print('Nenhuma execução concluída encontrada.\n' + '\n'.join(rel['avisos']))
        return 1
    # Defino e crio a pasta de saída.
    # ------------------------------------------------------------
    # Exportação dos relatórios
    # ------------------------------------------------------------
    destino = Path(args.saida) if args.saida else RAIZ / 'resultados' / 'metricas' / 'relatorios' / args.dataset
    # Crio também os diretórios pais, sem erro se já existirem.
    destino.mkdir(parents=True, exist_ok=True)
    # Salvo a estrutura JSON para processamento posterior.
    (destino / f'comparacao_{args.dataset}.json').write_text(
        json.dumps(rel, ensure_ascii=False, indent=2, default=str), encoding='utf-8')
    # Salvo também a versão Markdown para leitura.
    # Transformo o mesmo relatório estruturado em uma versão de leitura humana.
    markdown = para_markdown(rel)
    (destino / f'comparacao_{args.dataset}.md').write_text(markdown, encoding='utf-8')
    print(markdown)
    print('Salvo em:', destino)
    # Retorno zero para indicar encerramento bem-sucedido.
    return 0


# Executo main somente quando este módulo é iniciado diretamente, não quando importado.
if __name__ == '__main__':
    raise SystemExit(main())
