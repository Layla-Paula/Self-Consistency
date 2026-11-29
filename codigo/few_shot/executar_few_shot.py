from codigo.agente_censo import consultar_censo_agente, executar_consultas_demonstracao
"""Execução Few-shot: GSM8K, AQuA-RAT e Censo Escolar.
"""

import json
# Uso operações do sistema para substituir arquivos
import os
# Uso a média aritmética para consolidar medições
import statistics
# Uso um relógio monotônico para medir durações
import time
from datetime import datetime
from pathlib import Path
from tqdm import tqdm
from codigo.protocolo_experimentos import (
    selecionar_exemplos_comuns, pasta_configuracao, novo_nome, resumo_protocolo,
    N_EXEMPLOS_PADRAO,
    USAR_LIMITE_PADRAO, resolver_limite
)
from codigo.utils import (
    carregar_gsm8k, carregar_aqua_rat, carregar_censo, consultar_ollama,
    extrair_gabarito_gsm8k, extrair_gabarito_aqua_rat,
    extrair_gabarito_censo, extrair_resposta_numerica,
    extrair_letra_resposta, comparar_numeros,
)
from codigo.few_shot.prompts import (
    prompt_few_shot_gsm8k, prompt_few_shot_aqua_rat,
    prompt_few_shot_censo,
)
try:
    # Consulto recursos globais quando a biblioteca está disponível.
    import psutil
except ImportError:
    psutil = None
from codigo.utils import MODELO_OLLAMA, SEMENTE_OLLAMA
# Reutilizo o modelo definido no módulo de comunicação.
MODELO = MODELO_OLLAMA
# Configuro temperatura zero para favorecer consistência na geração.
TEMPERATURE = 0.0
# Limito a saída a 1200 tokens nesta configuração atual.
NUM_PREDICT = 1200
# Defino a frequência de salvamento em dez registros.
SALVAR_CADA = 10
# Faixas temáticas das 50 questões do Censo (posições no JSON).
# A seleção é automática, determinística e alterna entre os seis blocos.
# Avaliação do Censo incorporada: este arquivo não depende de revisao_censo.py.
from codigo.avaliacao.avaliacao_censo import avaliar_censo
from codigo.ambiente import ambiente_atual

# Registro a data e hora local com precisão de segundos.


# REGISTRO TEMPORAL

def agora():
    return datetime.now().isoformat(timespec="seconds")
# Gravo primeiro em um arquivo temporário e substituo o destino para evitar um JSON parcialmente escrito.


# PERSISTÊNCIA EM JSON

def salvar(caminho, dados):
    caminho = Path(caminho)
    caminho.parent.mkdir(parents=True, exist_ok=True)
    temporario = caminho.with_suffix(".tmp")
    with temporario.open("w", encoding="utf-8") as arquivo:
        json.dump(dados, arquivo, ensure_ascii=False, indent=2)
    # Substituo o destino pelo temporário no mesmo diretório.
    os.replace(temporario, caminho)
# Delego a seleção ao protocolo compartilhado pelas técnicas.


# SELEÇÃO COMPARTILHADA DE DEMONSTRAÇÕES

def selecionar_exemplos(dataset, registros, quantidade):
    return selecionar_exemplos_comuns(dataset, registros, quantidade)

# Separo falhas técnicas e avaliações pendentes antes de calcular os indicadores.


# CONSOLIDAÇÃO DOS INDICADORES

def metricas(resultados, tempo_total, quantidade, dataset):
    # Excluo falhas técnicas dos indicadores de respostas válidas para análise.
    validos = [r for r in resultados if not r.get("falha_tecnica", False)]
    # Considero avaliadas apenas respostas com decisão booleana.
    avaliadas = [r for r in validos if isinstance(r.get("acertou"), bool)]
    # Reúno os tempos das questões sem falha técnica.
    tempos = [r["tempo_segundos"] for r in validos]

    # Divido os acertos pela quantidade de respostas com veredito.
    def acuracia(itens):
        return round(100 * sum(r["acertou"] for r in itens) / len(itens), 2) if itens else None

    # Calculo a média somente dos valores numéricos disponíveis.
    def media(chave):
        valores = [r[chave] for r in validos if isinstance(r.get(chave), (int, float))]
        return round(statistics.mean(valores), 2) if valores else None

    # Organizo os indicadores de um subconjunto avaliado.
    def resumo(itens):
        return {
            "questoes": len(itens),
            "acertos": sum(r["acertou"] for r in itens),
            "erros": sum(not r["acertou"] for r in itens),
            "acuracia_percentual": acuracia(itens),
        }

    # Separo os resultados pelas divisões originais, quando existem.
    por_split = {}
    if dataset != "censo":
        for split in ("train", "validation", "test"):
            itens = [r for r in avaliadas if r.get("split") == split]
            if itens:
                por_split[split] = resumo(itens)

    return {
        "exemplos_utilizados": quantidade,
        "questoes_executadas": len(resultados),
        "questoes_avaliadas": len(avaliadas),
        "acertos": sum(r["acertou"] for r in avaliadas),
        "erros": sum(not r["acertou"] for r in avaliadas),
        "falhas_tecnicas": sum(bool(r.get("falha_tecnica", False)) for r in resultados),
        "detalhes_falhas_tecnicas": [
            {
                # Identifico a questão pelo ID, sem depender da posição na lista.
                "id": r["id"],
                # Documento a razão da classificação.
                "motivo": r.get("motivo"),
                "tentativas": r.get("tentativas_consulta"),
            }
            for r in resultados if r.get("falha_tecnica", False)
        ],
        "acuracia_percentual": acuracia(avaliadas),
        "acuracia_por_split": por_split,
        "respostas_sem_extracao": sum(not r["resposta_valida"] for r in validos),
        "revisoes_necessarias": sum(r["revisao_necessaria"] for r in validos),
        "tempo_total_segundos": round(tempo_total, 2),
        "tempo_medio_segundos": round(statistics.mean(tempos), 2) if tempos else None,
        # Registro tokens de entrada informados pela geração.
        "tokens_entrada": sum(r.get("tokens_entrada") or 0 for r in validos),
        # Registro tokens de saída informados pela geração.
        "tokens_saida": sum(r.get("tokens_saida") or 0 for r in validos),
        "cpu_ollama_media_percentual": media("cpu_ollama_percentual"),
        "ram_ollama_pico_mib": max((r["ram_ollama_pico_mib"] for r in avaliadas if r.get("ram_ollama_pico_mib") is not None), default=None),
        "ram_ollama_media_mib": media("ram_ollama_media_mib"),
    }


# Consulto o uso global do sistema; esta função não é chamada neste arquivo.


# CONSULTA OPCIONAL DE RECURSOS GLOBAIS

def recursos():
    if psutil is None:
        return {"cpu_percentual": None, "ram_percentual": None}
    return {
        "cpu_percentual": psutil.cpu_percent(interval=None),
        "ram_percentual": psutil.virtual_memory().percent,
    }
# Uso o protocolo para criar um nome de execução sem colisões conhecidas.


# IDENTIFICAÇÃO DA EXECUÇÃO

def identificador_novo(dataset, limite, quantidade):

    # ------------------------------------------------------------
    # Organização dos arquivos de execução
    # ------------------------------------------------------------
    pasta = pasta_configuracao("few_shot", dataset, limite, quantidade)
    return novo_nome("few_shot", dataset, pasta)

# Converto segundos em horas, minutos e segundos para exibição.


# FORMATAÇÃO DO TEMPO

def tempo_legivel(segundos):
    # Separo horas inteiras e segundos restantes.
    horas, resto = divmod(round(segundos), 3600)
    # Separo minutos inteiros e segundos restantes.
    minutos, segundos = divmod(resto, 60)
    return f"{horas}h {minutos}min {segundos}s" if horas else f"{minutos}min {segundos}s"
# Mostro os indicadores e o caminho do resultado no terminal.


# APRESENTAÇÃO DOS RESULTADOS

def mostrar_resumo(dataset, dados, caminho):
    m = dados["metricas"]
    acuracia = m["acuracia_percentual"]
    print(f"\n{dataset.upper()} | Few-shot")
    print(f"Questões executadas: {m['questoes_executadas']}")
    print(f"Questões avaliadas: {m['questoes_avaliadas']}")
    print(f"Exemplos utilizados: {m['exemplos_utilizados']}")
    print(f"Acertos: {m['acertos']}")
    print(f"Erros: {m['erros']}")
    print(f"Falhas técnicas: {m['falhas_tecnicas']}")
    print(f"Acurácia: {acuracia:.2f}%" if acuracia is not None else "Acurácia: indisponível")
    print(f"Tempo de execução: {tempo_legivel(m['tempo_total_segundos'])}")
    print(f"Resultados salvos em: {caminho}")


# Centralizo o fluxo experimental para os três conjuntos.


# ORQUESTRAÇÃO DO EXPERIMENTO

def executar_dataset(dataset, limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):

    # ------------------------------------------------------------
    # Carregamento e validação do conjunto
    # ------------------------------------------------------------
    carregadores = {
        "gsm8k": carregar_gsm8k,
        "aqua_rat": carregar_aqua_rat,
        "censo": carregar_censo,
    }
    if dataset not in carregadores:
        raise ValueError(f"Dataset desconhecido: {dataset}")
    # Resolvo a diferença entre limite padrão e None explícito.

    # ------------------------------------------------------------
    # Resolução dos parâmetros e seleção
    # ------------------------------------------------------------
    limite = resolver_limite(dataset, limite)
    # Uso a quantidade padrão apenas quando não recebo outra.
    quantidade = N_EXEMPLOS_PADRAO[dataset] if n_exemplos is None else n_exemplos
    # Carrego todos os splits; não restrinjo a avaliação ao test.
    registros = carregadores[dataset](split=None)
    # Confiro os identificadores para impedir duplicações.
    ids = [str(q.get("id", "")) for q in registros]
    if not all(ids) or len(ids) != len(set(ids)):
        raise ValueError("Há IDs ausentes ou duplicados no dataset.")
    # Seleciono as demonstrações pelo protocolo comum.
    exemplos = selecionar_exemplos(dataset, registros, quantidade)
    # Crio um conjunto para localizar rapidamente IDs de demonstração.

    # ------------------------------------------------------------
    # Separação entre demonstrações e avaliação
    # ------------------------------------------------------------
    ids_exemplos = {str(e["id"]) for e in exemplos}
    # Exclui automaticamente as questões utilizadas como exemplos, pelos IDs.
    # Preserva a ordem original e aplica o limite somente após a exclusão.
    questoes_disponiveis = [
        questao for questao in registros
        if str(questao["id"]) not in ids_exemplos
    ]
    # Aplico o limite depois de excluir as demonstrações.
    questoes = (questoes_disponiveis[:limite]
               if limite is not None else questoes_disponiveis)
    if not questoes:
        raise ValueError("Nenhuma questão disponível para avaliação após excluir os exemplos.")

    # ------------------------------------------------------------
    # Preparação das ferramentas do Censo
    # ------------------------------------------------------------
    sessao = None
    contextos_exemplos = None
    consultas_exemplos = None
    if dataset == "censo":
        try:
            from codigo.consulta_censo import SessaoCenso, verificar_consultas
        except ImportError as erro:
            raise ImportError(
                "O Censo exige SessaoCenso e verificar_consultas em codigo/consulta_censo.py."
            ) from erro
        # Valido o planejamento das questões do Censo.
        verificar_consultas(exemplos + questoes)
        # Crio a sessão que fornece acesso aos microdados.
        sessao = SessaoCenso()
        contextos_exemplos = {str(e["id"]): "Consulte a tabela matriculas por SQL." for e in exemplos}
        # Executo as consultas das demonstrações antes da geração.
        consultas_exemplos = executar_consultas_demonstracao(sessao, exemplos)

    # ------------------------------------------------------------
    # Organização dos arquivos de execução
    # ------------------------------------------------------------
    pasta = pasta_configuracao("few_shot", dataset, limite, quantidade)
    nome = (Path(retomar).name.removesuffix(".progresso.json") if retomar
            else identificador_novo(dataset, limite, quantidade))
    caminho = pasta / f"{nome}.json"
    progresso = pasta / f"{nome}.progresso.json"
    # Registro a configuração e os IDs para rastreabilidade.

    # ------------------------------------------------------------
    # Registro da configuração experimental
    # ------------------------------------------------------------
    parametros = {
        "modelo": MODELO,
        "seed": SEMENTE_OLLAMA,
        "temperatura": TEMPERATURE,
        "limite": limite,
        "maximo_tokens_resposta": NUM_PREDICT,
        "quantidade_exemplos": quantidade,
        "ids_exemplos": [str(e["id"]) for e in exemplos],
        "ids_questoes": [str(q["id"]) for q in questoes],
        "criterio_avaliacao": "todos_splits_sem_demonstracoes" if dataset != "censo" else "fora_das_demonstracoes",
    }
    if dataset == 'censo':
        parametros['arquitetura_censo'] = 'agente_sql_direto_v1_max_5_consultas'
        parametros['demonstracoes_censo'] = 'consultas_sql_executadas_v1'
    parametros['protocolo'] = resumo_protocolo(dataset, exemplos, questoes, limite, quantidade)
    parametros['top_k'] = 40
    parametros['top_p'] = 0.9
    parametros['num_ctx'] = 8192

    # ------------------------------------------------------------
    # Retomada ou criação de uma execução
    # ------------------------------------------------------------
    if retomar:
        with progresso.open("r", encoding="utf-8") as arquivo:
            dados = json.load(arquivo)
        # Impeço a retomada com configuração diferente.
        if dados["parametros"] != parametros:
            raise ValueError("Os parâmetros atuais diferem do checkpoint.")
        resultados = dados["resultados"]
    else:
        resultados = []
        dados = {
            "id_execucao": nome,
            "tecnica": "few_shot",
            "dataset": dataset,
            "data_inicio": agora(),
            # Registro as características do equipamento.
            "ambiente": ambiente_atual(),
            # Preservo a configuração para comparação e retomada.
            "parametros": parametros,
            # Armazeno os registros individuais da execução.
            "resultados": resultados,
            # Identifico o estado da execução.
            "status": "em_andamento",
        }
    # Identifico questões já registradas no checkpoint.

    # ------------------------------------------------------------
    # Identificação das questões restantes
    # ------------------------------------------------------------
    concluidos = {str(r["id"]) for r in resultados}
    if len(concluidos) != len(resultados):
        raise ValueError("Checkpoint contém questões duplicadas.")
    # Evito executar novamente os IDs registrados.
    questoes_para_executar = [q for q in questoes if str(q["id"]) not in concluidos]
    # Recupero o tempo das etapas anteriores.
    tempo_anterior = dados.get("tempo_acumulado_segundos", 0.0)
    # Inicio a medição desta etapa da execução.
    inicio = time.perf_counter()
    print(f"\n{dataset.upper()} | {len(questoes)} questões | {quantidade} exemplos ")
    # Salvo o tempo acumulado, as métricas parciais e os resultados já obtidos.

    # ------------------------------------------------------------
    # Salvamento periódico do progresso
    # ------------------------------------------------------------
    def checkpoint():
        total = tempo_anterior + time.perf_counter() - inicio
        dados["tempo_acumulado_segundos"] = total
        dados["metricas_parciais"] = metricas(resultados, total, quantidade, dataset)
        salvar(progresso, dados)
    try:
        # Exibo o progresso das questões restantes.

        # ------------------------------------------------------------
        # Barra de progresso e iteração
        # ------------------------------------------------------------
        barra = tqdm(questoes_para_executar, desc=f"Few-shot {dataset}", bar_format="{desc}: {percentage:3.0f}%|{bar:16}| {n_fmt}/{total_fmt} [{elapsed}<{remaining}]", ascii=" #", mininterval=1.0, leave=True)
        for questao in barra:
            # Registro se o ID pertence aos exemplos; após a exclusão, deve ser falso.

            # ------------------------------------------------------------
            # Construção do prompt e recuperação separada do gabarito
            # ------------------------------------------------------------
            demonstracao = str(questao["id"]) in ids_exemplos

            # ------------------------------------------------------------
            # Seleção do tratamento específico do conjunto
            # ------------------------------------------------------------
            if dataset == "gsm8k":
                # Reforço a exclusão da questão atual das demonstrações.
                exemplos_prompt = [e for e in exemplos if str(e["id"]) != str(questao["id"])]
                if not exemplos_prompt:
                    raise ValueError("É necessário ter outra demonstração para avaliar esta questão.")
                prompt = prompt_few_shot_gsm8k(questao, exemplos_prompt)
                # Recupero o gabarito separadamente para avaliar a resposta.
                gabarito = extrair_gabarito_gsm8k(questao)
            elif dataset == "aqua_rat":
                # Reforço a exclusão da questão atual das demonstrações.
                exemplos_prompt = [e for e in exemplos if str(e["id"]) != str(questao["id"])]
                if not exemplos_prompt:
                    raise ValueError("É necessário ter outra demonstração para avaliar esta questão.")
                prompt = prompt_few_shot_aqua_rat(questao, exemplos_prompt)
                # Recupero o gabarito separadamente para avaliar a resposta.
                gabarito = extrair_gabarito_aqua_rat(questao)
            else:
                contexto = sessao.consultar(questao)
                # Para questões de demonstração, exclui a própria questão do prompt.
                # Reforço a exclusão da questão atual das demonstrações.
                exemplos_prompt = [e for e in exemplos if str(e["id"]) != str(questao["id"])]
                if not exemplos_prompt:
                    raise ValueError("Censo precisa de pelo menos dois exemplos para executar demonstrações.")
                prompt = prompt_few_shot_censo(questao, contexto, exemplos_prompt, contextos_exemplos, consultas_exemplos)
                # Recupero o gabarito separadamente para avaliar a resposta.
                gabarito = extrair_gabarito_censo(questao)
            # Inicio o cronômetro da consulta ao modelo.

            # ------------------------------------------------------------
            # Consulta ao modelo e medição individual
            # ------------------------------------------------------------
            inicio_questao = time.perf_counter()
            # Uso o agente para Censo e a consulta direta para os outros conjuntos.
            info = (consultar_censo_agente(
                prompt, sessao, temperature=TEMPERATURE,
                num_predict=NUM_PREDICT, retornar_metricas=True,
            ) if dataset == "censo" else consultar_ollama(
                prompt, temperature=TEMPERATURE,
                num_predict=NUM_PREDICT, retornar_metricas=True,
            ))
            # Meço a duração da geração, antes da avaliação.
            duracao = round(time.perf_counter() - inicio_questao, 3)
            # Protejo o acesso aos campos caso a consulta não retorne um dicionário.
            if not isinstance(info, dict):
                info = {"resposta": None}
            texto = info.get("resposta")
            # Distingo ausência de geração de uma resposta incorreta.
            erro_consulta = texto is None

            # ------------------------------------------------------------
            # Tratamento de falha na geração
            # ------------------------------------------------------------
            if erro_consulta:
                motivo = info.get("erro_detalhado") or info.get("erro") or "Falha na consulta ao Ollama"
                resultados.append({
                    # Identifico a questão pelo ID, sem depender da posição na lista.
                    "id": str(questao["id"]), "split": questao.get("split"),
                    # Registro se o ID pertence às demonstrações; a seleção anterior já o exclui.
                    "usada_como_exemplo": False,
                    # Guardo a referência para correção, separada do prompt avaliado.
                    "gabarito": gabarito, "resposta": None, "texto_modelo": None,
                    # Indico se consegui identificar uma resposta.
                    "resposta_valida": False, "acertou": None,
                    # Distingo problemas técnicos de erros de resposta.
                    "falha_tecnica": True, "motivo": motivo,
                    # Registro a quantidade de tentativas informada ou o padrão deste ramo.
                    "tentativas_consulta": info.get("tentativas", 3),
                    # Sinalizo a necessidade de avaliação humana.
                    "revisao_necessaria": False, "metodo_avaliacao": "falha_tecnica_consulta",
                    # Registro a duração da consulta, antes da correção.
                    "tempo_segundos": duracao, "tokens_entrada": None,
                    # Registro tokens de saída informados pela geração.
                    "tokens_saida": None,
                    # Preservo as consultas do agente para rastreabilidade.
                    "consultas_censo": info.get("consultas_censo", []) if dataset == "censo" else [],
                    # Registro texto descartado pelo agente.
                    "texto_descartado": info.get("texto_descartado", ""),
                    # Preservo o histórico das interações com as ferramentas.
                    "transcricoes_censo": info.get("transcricoes_censo", []),
                    # Registro a razão de encerramento do agente.
                    "motivo_encerramento_censo": info.get("motivo_encerramento_censo"),
                    # Contabilizo consultas repetidas impedidas pelo agente.
                    "consultas_repetidas_bloqueadas": info.get("consultas_repetidas_bloqueadas", 0),
                    **{k: info.get(k) for k in ("cpu_ollama_percentual", "ram_ollama_pico_mib", "ram_ollama_media_mib", "amostras_monitoramento")},
                })
                print(f"\n[FALHA TÉCNICA] {dataset}/{questao['id']}: {motivo}. Avançando.")
                checkpoint()
                # Passo à próxima questão sem executar os demais passos deste ramo.
                continue


            # ------------------------------------------------------------
            # Seleção do tratamento específico do conjunto
            # ------------------------------------------------------------
            if dataset == "gsm8k":
                # Extraio o número final para comparação.
                resposta = extrair_resposta_numerica(texto)
                valida = bool(resposta)
                acertou = comparar_numeros(resposta, gabarito) if valida else False
            elif dataset == "aqua_rat":
                # Extraio a letra escolhida pelo modelo.
                resposta = extrair_letra_resposta(texto)
                valida = bool(resposta)
                acertou = resposta == gabarito if valida else False
            else:
                resposta = str(texto).strip() if texto is not None else ""
                valida = bool(resposta)
                # Avalia automaticamente com o gabarito, sem usá-lo no prompt da questão.
                # Respostas inconclusivas ou sem resultado identificável são erros.
                # Delego a avaliação textual ao módulo específico.
                avaliacao_censo = avaliar_censo(questao, resposta, consultar_ollama)
                acertou = avaliacao_censo["acertou"]
                # Avaliação indecisa NÃO é falha técnica: fica pendente para revisão humana (igual à Self-Consistency).
                if acertou is None and not avaliacao_censo.get("revisao_necessaria"):
                    motivo = "Falha na avaliação do Censo: " + avaliacao_censo["motivo"]
                    resultados.append({
                        # Identifico a questão pelo ID, sem depender da posição na lista.
                        "id": str(questao["id"]), "split": questao.get("split"),
                        # Registro se o ID pertence às demonstrações; a seleção anterior já o exclui.
                        "usada_como_exemplo": False,
                        # Guardo a referência para correção, separada do prompt avaliado.
                        "gabarito": gabarito, "resposta": resposta, "texto_modelo": texto,
                        # Indico se consegui identificar uma resposta.
                        "resposta_valida": valida, "acertou": None,
                        # Distingo problemas técnicos de erros de resposta.
                        "falha_tecnica": True, "motivo": motivo,
                        # Registro a quantidade de tentativas informada ou o padrão deste ramo.
                        "tentativas_consulta": 3,
                        # Sinalizo a necessidade de avaliação humana.
                        "revisao_necessaria": False,
                        # Identifico a regra utilizada para classificar a resposta.
                        "metodo_avaliacao": "falha_tecnica_avaliador",
                        # Registro a duração da consulta, antes da correção.
                        "tempo_segundos": duracao,
                        # Registro tokens de entrada informados pela geração.
                        "tokens_entrada": info.get("prompt_eval_count"),
                        # Registro tokens de saída informados pela geração.
                        "tokens_saida": info.get("eval_count"),
                # Preservo as consultas do agente para rastreabilidade.
                "consultas_censo": info.get("consultas_censo", []) if dataset == "censo" else [],
                # Registro texto descartado pelo agente.
                "texto_descartado": info.get("texto_descartado", ""),
                # Preservo o histórico das interações com as ferramentas.
                "transcricoes_censo": info.get("transcricoes_censo", []),
                # Registro a razão de encerramento do agente.
                "motivo_encerramento_censo": info.get("motivo_encerramento_censo"),
                # Contabilizo consultas repetidas impedidas pelo agente.
                "consultas_repetidas_bloqueadas": info.get("consultas_repetidas_bloqueadas", 0),
                # Registro a quantidade de rodadas informada pelo agente.
                "rodadas_censo": info.get("rodadas_censo", 0) if dataset == "censo" else 0,
                **{k: info.get(k) for k in ("cpu_ollama_percentual", "ram_ollama_pico_mib", "ram_ollama_media_mib", "amostras_monitoramento")},
                    })
                    print(f"\n[FALHA TÉCNICA] {dataset}/{questao['id']}: {motivo}. Avançando.")
                    checkpoint()
                    # Passo à próxima questão sem executar os demais passos deste ramo.
                    continue

            # Marco decisões inconclusivas para revisão humana.

            # ------------------------------------------------------------
            # Classificação final e registro individual
            # ------------------------------------------------------------
            revisao = bool(dataset == "censo" and acertou is None)  # pendente de revisão humana

            # ------------------------------------------------------------
            # Tratamento de falha na geração
            # ------------------------------------------------------------
            if erro_consulta:
                motivo = "Falha na consulta ao modelo"
            elif not valida:
                motivo = "Resposta não identificada"
            elif acertou is False:
                motivo = "Resposta incorreta"
            elif acertou is None:
                motivo = "Avaliação inconclusiva"
            else:
                motivo = None
            if dataset == "censo" and not erro_consulta:
                motivo = avaliacao_censo["motivo"]
            resultados.append({
                # Identifico a questão pelo ID, sem depender da posição na lista.
                "id": str(questao["id"]),
                # Preservo a divisão original do conjunto, quando existente.
                "split": questao.get("split"),
                # Registro se o ID pertence às demonstrações; a seleção anterior já o exclui.
                "usada_como_exemplo": demonstracao,
                # Guardo a referência para correção, separada do prompt avaliado.
                "gabarito": gabarito,
                # Registro a resposta extraída ou o texto final.
                "resposta": resposta,
                # Preservo o texto retornado para inspeção posterior.
                "texto_modelo": texto,
                # Indico se consegui identificar uma resposta.
                "resposta_valida": valida,
                # Registro True, False ou None quando não há veredito.
                "acertou": acertou,
                # Distingo problemas técnicos de erros de resposta.
                "falha_tecnica": False,
                # Registro a quantidade de tentativas informada ou o padrão deste ramo.
                "tentativas_consulta": info.get("tentativas", 1),
                # Documento a razão da classificação.
                "motivo": motivo,
                # Sinalizo a necessidade de avaliação humana.
                "revisao_necessaria": revisao,
                # Identifico a regra utilizada para classificar a resposta.
                "metodo_avaliacao": (avaliacao_censo["metodo_avaliacao"] if dataset == "censo" else "comparacao_exata"),
                # Registro a duração da consulta, antes da correção.
                "tempo_segundos": duracao,
                # Registro tokens de entrada informados pela geração.
                "tokens_entrada": info.get("prompt_eval_count"),
                # Registro tokens de saída informados pela geração.
                "tokens_saida": info.get("eval_count"),
                # Preservo as consultas do agente para rastreabilidade.
                "consultas_censo": info.get("consultas_censo", []) if dataset == "censo" else [],
                # Registro texto descartado pelo agente.
                "texto_descartado": info.get("texto_descartado", ""),
                # Preservo o histórico das interações com as ferramentas.
                "transcricoes_censo": info.get("transcricoes_censo", []),
                # Registro a razão de encerramento do agente.
                "motivo_encerramento_censo": info.get("motivo_encerramento_censo"),
                # Contabilizo consultas repetidas impedidas pelo agente.
                "consultas_repetidas_bloqueadas": info.get("consultas_repetidas_bloqueadas", 0),
                # Registro a quantidade de rodadas informada pelo agente.
                "rodadas_censo": info.get("rodadas_censo", 0) if dataset == "censo" else 0,
                **{k: info.get(k) for k in ("cpu_ollama_percentual", "ram_ollama_pico_mib", "ram_ollama_media_mib", "amostras_monitoramento")},
            })
            # Salvo periodicamente a cada dez registros.

            # ------------------------------------------------------------
            # Persistência periódica
            # ------------------------------------------------------------
            if len(resultados) % SALVAR_CADA == 0:
                checkpoint()
    # Preservo o progresso inclusive em interrupções e propago a exceção.

    # ------------------------------------------------------------
    # Proteção contra interrupções
    # ------------------------------------------------------------
    except BaseException:
        checkpoint()
        # Propago a exceção original após tentar salvar o progresso.
        raise

    # ------------------------------------------------------------
    # Finalização e armazenamento definitivo
    # ------------------------------------------------------------
    dados["data_fim"] = agora()
    # Distingo conclusão com ou sem falhas técnicas.
    dados["status"] = ("concluido_com_falhas" if any(r.get("falha_tecnica") for r in resultados)
                       else "concluido")
    dados["tempo_acumulado_segundos"] = tempo_anterior + time.perf_counter() - inicio
    dados["metricas"] = metricas(resultados, dados["tempo_acumulado_segundos"], quantidade, dataset)
    # Removo métricas parciais do resultado final.
    dados.pop("metricas_parciais", None)
    salvar(caminho, dados)
    if progresso.exists():
        # Apago o checkpoint somente depois de salvar o resultado final.
        progresso.unlink()
    mostrar_resumo(dataset, dados, caminho)
    return dados
# Encaminho a execução para o conjunto GSM8K.


# INTERFACES DE EXECUÇÃO POR CONJUNTO

def executar_gsm8k(limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    return executar_dataset("gsm8k", limite, n_exemplos, retomar)
# Encaminho a execução para o conjunto AQuA-RAT.
def executar_aqua_rat(limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    return executar_dataset("aqua_rat", limite, n_exemplos, retomar)
# Encaminho a execução para o Censo.
def executar_censo(limite=USAR_LIMITE_PADRAO, n_exemplos=None, retomar=None):
    return executar_dataset("censo", limite, n_exemplos, retomar)



if __name__ == "__main__":
    # Um dataset que cai não impede os outros; os que terminaram já estão salvos.
    erros = []
    for nome_dataset, executar in (("gsm8k", executar_gsm8k), ("aqua_rat", executar_aqua_rat),
                                   ("censo", executar_censo)):
        try:
            executar()
        except Exception as erro:
            erros.append(f"{nome_dataset}: {type(erro).__name__}: {erro}")
            print(f"\n[ERRO] {erros[-1]}\nSegue para o próximo dataset.")
    if erros:
        print("\nDatasets com erro (os demais foram salvos normalmente):\n  " + "\n  ".join(erros))
