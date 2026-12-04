"""tabelas do artigo 
"""

import json
# Uso sys.argv para receber o caminho dos resultados pelo terminal.
import sys
# Uso statistics (apelidado de st) para calcular médias aritméticas.
import statistics as st
# Uso Path para caminhos locais e PurePosixPath para interpretar nomes dentro do ZIP.
from pathlib import Path, PurePosixPath
# Uso comb(n, i) para calcular combinações no teste binomial exato de McNemar.
from math import comb
# Uso Decimal e ROUND_HALF_UP para arredondar a apresentação como no artigo (por
# exemplo, 9,25 vira 9,3).
from decimal import Decimal, ROUND_HALF_UP
# Uso ZipFile para ler resultados compactados sem precisar extraí-los.
from zipfile import ZipFile

# Relaciono os nomes internos das técnicas às abreviações usadas nas tabelas.
T = {'few_shot': 'FS', 'chain_of_thought': 'CoT', 'self_consistency': 'SC'}
# Relaciono os identificadores dos datasets aos nomes apresentados no artigo.
NOMES = {'gsm8k': 'GSM8K', 'aqua_rat': 'AQuA-RAT', 'censo': 'Censo Escolar'}

# Formato os números apenas para exibição; mantenho os valores originais no JSON.
def fmt(x, casas=1):
    # Quando não existe ICER, apresento uma indicação textual em vez de um número.
    if x is None:
        return 'não se aplica'
    # Converto o número em Decimal usando sua representação textual e arredondo para
    # a quantidade de casas solicitada. scaleb(-casas) define a unidade de
    # arredondamento.
    v = Decimal(str(x)).quantize(Decimal(1).scaleb(-casas), rounding=ROUND_HALF_UP)
    # Troco os separadores ingleses pelos brasileiros usando X como marcador
    # temporário.
    return f'{v:,.{casas}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')


# Acrescento o sinal positivo às diferenças de acurácia; fmt já mantém o sinal
# negativo.
def sinal(x):
    return ('+' if x > 0 else '') + fmt(x)


# Apresento p com três casas decimais; valores inferiores a 0,001 recebem a indicação
# de desigualdade.
def p_fmt(p):
    return '< 0,001' if p < 0.001 else fmt(p, 3)


# Formato os extremos dos valores de p; se a apresentação for igual, mostro apenas
# uma vez.
def intervalo_p(c):
    a, b = p_fmt(c['p_min']), p_fmt(c['p_max'])
    return a if a == b else f'{a} a {b}'


# Uso o teste exato bicaudal de McNemar nos resultados discordantes.
def mcnemar(b, c):
    # Somente os casos discordantes entram no teste: b é acerto exclusivo da SC e c é
    # acerto exclusivo da outra técnica.
    n = b + c
    # Somatório das combinações de 0 até o menor número de discordâncias, inclusive.
    # Sob a hipótese nula, cada direção tem probabilidade 0,5.
    soma = sum(comb(n, i) for i in range(min(b, c) + 1))
    # Divido por 2 elevado a n e multiplico por dois para o teste bicaudal. Limito p
    # a 1; também obtenho p=1 quando n=0.
    return min(1.0, 2 * soma / 2**n), soma


# Leio os arquivos sem modificar os resultados originais.
def carregar(origem):
    # Se a origem for um arquivo, tento abri-lo como ZIP; se for pasta, uso os
    # arquivos diretamente.
    z = ZipFile(origem) if origem.is_file() else None
    try:
        # Verifico se estou trabalhando com um ZIP aberto.
        if z:
            # Listo os membros do ZIP, ignorando entradas que representam pastas.
            caminhos = [n for n in z.namelist() if not n.endswith('/')]
            # Defino uma função curta (lambda) que lê e interpreta o JSON dentro do
            # ZIP.
            ler = lambda p: json.loads(z.read(p))
        else:
            # Localizo recursivamente os JSONs e converto os caminhos para relativos
            # à pasta de origem, usando barras padronizadas.
            caminhos = [str(p.relative_to(origem)).replace('\\', '/') for p in origem.rglob('*.json')]
            # Defino a leitura dos JSONs locais; utf-8-sig aceita arquivos com ou sem
            # BOM.
            ler = lambda p: json.loads((origem / p).read_text(encoding='utf-8-sig'))
        # Crio dois índices: identificador da execução -> caminho do JSON original ou
        # final.
        originais, finais = {}, {}
        # Percorro os caminhos encontrados para montar os índices.
        for p in caminhos:
            # Extraio somente o nome do arquivo, sem as pastas.
            b = PurePosixPath(p).name
            # Ignoro arquivos que não são JSON e arquivos intermediários de progresso
            # e revisão.
            if not b.endswith('.json') or b.endswith(('.progresso.json', '.revisoes.json')):
                continue
            # Identifico a versão final, que tem prioridade sobre a original.
            if b.endswith('.final.json'):
                # Retiro os 11 caracteres de .final.json para obter o identificador.
                finais[b[:-11]] = p
            else:
                # Retiro os cinco caracteres de .json para obter o identificador.
                originais[b[:-5]] = p
        # Crio um dicionário para agrupar por dataset, limite de geração e técnica.
        grupos = {}
        # Percorro os três conjuntos de dados.
        for ds in NOMES:
            # Monto o caminho esperado do relatório consolidado do dataset.
            sufixo = f'metricas/relatorios/{ds}/metricas_gerais.json'
            # Encontro o primeiro caminho com esse sufixo; se não existir, a busca
            # falha.
            rel = next(p for p in caminhos if p.endswith(sufixo))
            # Percorro as métricas consolidadas de cada execução.
            for e in ler(rel)['execucoes']:
                # Seleciono apenas as configurações principais descritas no artigo.
                # Seleciono 6 exemplos no Censo e 10 nos demais, com num_predict de
                # 1200 ou 2400.
                if e['exemplos'] != (6 if ds == 'censo' else 10) or e['tokens'] not in (1200, 2400):
                    continue
                # Aplico à SC o filtro adicional de temperatura e quantidade de
                # amostras.
                if e['tecnica'] == 'self_consistency':
                    # Mantenho somente temperatura 0,7 e cinco gerações por questão.
                    if (e['temperatura'], e['n_amostras']) != (0.7, 5):
                        continue
                # Para Few-Shot e CoT, mantenho temperatura zero; ignoro técnicas
                # desconhecidas.
                elif e['tecnica'] not in T or e['temperatura'] != 0:
                    continue
                # Interrompo se o relatório indicar pendências ou falhas técnicas,
                # para não tratá-las silenciosamente como erros.
                if e.get('pendentes') or e.get('falhas_tecnicas'):
                    raise ValueError(f"Execução com pendências ou falhas: {e['id_execucao']}")
                # Recupero o identificador usado para localizar o JSON individual.
                id_exec = e['id_execucao']
                # Procuro primeiro o arquivo final; se não existir, uso o original.
                p = finais.get(id_exec) or originais.get(id_exec)
                # Interrompo se o arquivo correspondente não for encontrado.
                if not p:
                    raise ValueError(f'JSON não encontrado: {id_exec}')
                # Carrego a lista de resultados individuais das questões.
                registros = ler(p)['resultados']
                # Uso todos os registros do Censo e os primeiros 200 nos demais
                # datasets.
                registros = registros if ds == 'censo' else registros[:200]
                # Crio um mapa de ID da questão para resultado booleano (True ou
                # False).
                res = {}
                # Percorro as questões selecionadas.
                for r in registros:
                    # Prioritizo o veredito final, quando presente; caso contrário,
                    # uso acertou.
                    v = r.get('veredito_final', r.get('acertou'))
                    # Não transformo falhas, pendências ou IDs ausentes em erros.
                    # Exijo um booleano verdadeiro ou falso, ausência de falha
                    # técnica e ID não repetido.
                    if type(v) is not bool or r.get('falha_tecnica') or r['id'] in res:
                        raise ValueError(f'Registro inválido: {id_exec}, {r["id"]}')
                    # Registro o resultado pelo ID para permitir comparação da mesma
                    # questão entre técnicas.
                    res[r['id']] = v
                # Defino o total esperado de questões conforme o experimento
                # principal.
                esperado = 44 if ds == 'censo' else 200
                # Confiro quantidade de questões e acertos contra o relatório
                # consolidado. sum soma True como 1 e False como 0.
                if len(res) != esperado or sum(res.values()) != e['acertos'] or len(res) != e['avaliadas']:
                    raise ValueError(f'Divergência entre JSON e relatório: {id_exec}')
                # Exijo cobertura completa de registros de tokens para as questões
                # avaliadas.
                if e.get('tokens_validas_n') != esperado:
                    raise ValueError(f'Cobertura de tokens incompleta: {id_exec}')
                # Crio a lista do grupo se necessário e adiciono métricas, caminho e
                # resultados individuais.
                grupos.setdefault((ds, e['tokens'], T[e['tecnica']]), []).append(dict(e=e, arquivo=p, res=res))
        # Retorno os grupos, incluindo a execução suspeita para permitir a análise de
        # sensibilidade.
        return grupos
    # Garanto que o ZIP seja fechado mesmo se ocorrer um erro durante a leitura.
    finally:
        # Verifico se estou trabalhando com um ZIP aberto.
        if z:
            # Libero o arquivo compactado.
            z.close()


# Calculo acurácia agregada, dispersão e custo, guardando cada execução.
def resumir(rs):
    # Não calculo métricas de um grupo vazio.
    if not rs:
        raise ValueError('Grupo sem execuções')
    # Guardo os dados individuais de cada execução para a memória de cálculo.
    detalhes = []
    # Percorro as execuções da técnica naquele cenário.
    for r in rs:
        # Recupero as métricas consolidadas da execução.
        e = r['e']
        # Calculo o número de questões e a quantidade de acertos usando os booleanos.
        n, a = len(r['res']), sum(r['res'].values())
        # Recupero as médias de tokens de entrada e saída já calculadas no relatório
        # geral.
        entrada, saida = e['tokens_entrada_medio'], e['tokens_saida_medio']
        # Registro ID, caminho, suspeita, acertos, erros, acurácia e custo. Acurácia
        # = 100 × acertos / questões; custo = entrada + saída.
        detalhes.append(dict(id=e['id_execucao'], arquivo=r['arquivo'], suspeita=e['suspeita'],
                             questoes=n, acertos=a, erros=n-a, acuracia=100*a/n,
                             entrada=entrada, saida=saida, tokens=entrada+saida))
    # Somo os acertos de todas as execuções.
    a = sum(r['acertos'] for r in detalhes)
    # Somo as questões avaliadas em todas as execuções, contando cada repetição.
    n = sum(r['questoes'] for r in detalhes)
    # Calculo acurácia agregada, mínimo e máximo das acurácias individuais e média
    # dos tokens por execução. Como os tamanhos são iguais, a média simples de tokens
    # equivale à ponderada.
    return dict(n=len(rs), acertos=a, questoes=n, mean=100*a/n,
                mn=min(r['acuracia'] for r in detalhes), mx=max(r['acuracia'] for r in detalhes),
                tok=st.mean(r['tokens'] for r in detalhes), execucoes=detalhes)


# Comparo todas as execuções da SC com todas as da outra técnica.
def comparar(sc, outras, custo_sc, custo_c):
    # Guardo os dados de cada comparação pareada.
    pares = []
    # Percorro cada execução da Self-Consistency.
    for s in sc:
        # Comparo com cada execução da outra técnica; 5 por 5 gera 25 pares.
        for c in outras:
            # Confiro se os conjuntos de IDs são idênticos, independentemente da
            # ordem.
            if s['res'].keys() != c['res'].keys():
                raise ValueError(f"Questões diferentes: {s['arquivo']} e {c['arquivo']}")
            # Ordeno os IDs para comparar as mesmas questões.
            ids = sorted(s['res'])
            # Conto questões que somente a SC acertou (True na SC e False na outra).
            b = sum(s['res'][i] and not c['res'][i] for i in ids)
            # Conto questões que somente a técnica comparada acertou.
            cc = sum(c['res'][i] and not s['res'][i] for i in ids)
            # Recebo o valor de p e o somatório binomial calculado pela função
            # mcnemar.
            p, soma = mcnemar(b, cc)
            # Registro os dois IDs, as quatro categorias de acerto/erro, a diferença
            # em pp (100 × (b-c)/questões) e os elementos do teste exato.
            pares.append(dict(sc=s['e']['id_execucao'], comparada=c['e']['id_execucao'],
                              questoes=len(ids), b=b, c=cc, ambas_acertaram=sum(s['res'][i] and c['res'][i] for i in ids),
                              ambas_erraram=sum(not s['res'][i] and not c['res'][i] for i in ids),
                              diferenca=100*(b-cc)/len(ids), discordantes=b+cc, k=min(b,cc), soma_binomial=soma, p=p))
    # Calculo a média das diferenças de acurácia de todos os pares, sem arredondar.
    d = st.mean(r['diferenca'] for r in pares)
    # Subtraio o custo médio da outra técnica do custo médio da SC.
    dt = custo_sc-custo_c
    # Calculo tokens adicionais por ponto percentual ganho apenas quando a SC tem
    # ganho de acurácia.
    ic = dt/d if d>0 else None
    # Verifico se todos os testes individuais têm p menor que 0,05; isso não é um
    # teste global.
    todos = all(r['p']<0.05 for r in pares)
    # Guardo extremos de p, número de pares e significativos, custo, ICER e razão de
    # tokens. Os cenários exigem ICER dentro do limite e todos os p menores que 0,05.
    return dict(mean=d, p_min=min(r['p'] for r in pares), p_max=max(r['p'] for r in pares),
                m=len(pares), k=sum(r['p']<0.05 for r in pares), dt=dt, icer=ic,
                razao_tokens=custo_sc/custo_c, atende_1000=ic is not None and ic<=1000 and todos,
                atende_2000=ic is not None and ic<=2000 and todos, pares=pares)


# Calculo um cenário; incluir=False exclui suspeitas, e incluir=True permite avaliar
# seu impacto.
def calcular(grupos, ds, limite, incluir=False):
    # Filtro os grupos das três técnicas antes de calcular qualquer métrica.
    g = {t:[r for r in grupos[(ds,limite,t)] if incluir or not r['e']['suspeita']] for t in ('FS','CoT','SC')}
    # Confiro os IDs também dentro de cada técnica.
    # Uso os IDs da primeira execução da SC como referência.
    referencia = g['SC'][0]['res'].keys()
    # Interrompo se qualquer execução tiver IDs diferentes da referência.
    if any(r['res'].keys()!=referencia for rs in g.values() for r in rs):
        raise ValueError(f'IDs diferentes em {ds}, {limite}')
    # Calculo o resumo de cada técnica e guardo em um dicionário.
    cell = {t:resumir(rs) for t,rs in g.items()}
    # Comparo a SC separadamente com Few-Shot e CoT.
    for t in ('FS','CoT'):
        # Guardo a comparação na chave d_FS ou d_CoT, passando os custos médios já
        # calculados.
        cell['d_'+t] = comparar(g['SC'],g[t],cell['SC']['tok'],cell[t]['tok'])
    # Retorno todas as métricas do cenário.
    return cell


# Formato tabelas de texto que podem ser lidas no terminal e no arquivo TXT.
def tabela(cab, linhas):
    # Converto todas as células para texto para poder medir sua largura.
    linhas = [[str(v) for v in r] for r in linhas]
    # Calculo a largura de cada coluna pelo maior texto entre cabeçalho e células. O
    # asterisco expande os comprimentos como argumentos de max.
    larg = [max(len(str(c)), *(len(r[i]) for r in linhas)) for i,c in enumerate(cab)]
    # Alinho cada célula à esquerda com ljust e separo as colunas com barras
    # verticais.
    def linha(r): return ' | '.join(str(v).ljust(w) for v,w in zip(r,larg))
    # Uno cabeçalho, separador e linhas usando quebras de linha.
    return '\n'.join([linha(cab), '-+-'.join('-'*w for w in larg), *(linha(r) for r in linhas)])


# Monto o relatório detalhado de um cenário, sem recalcular os experimentos.
def memoria(c):
    # Crio uma lista de trechos de texto que serão unidos ao final.
    texto=[]
    # Apresento primeiro as execuções individuais de cada técnica.
    for t in ('FS','CoT','SC'):
        # Recupero o resumo da técnica e a lista de execuções que o compõem.
        v=c[t]; rs=v['execucoes']
        # Monto a tabela individual e escrevo as contas de acurácia, dispersão e
        # média de tokens com os números de origem.
        texto += [f'\n{t} — execuções', tabela(['JSON (ID)','Acertos','Erros','Questões','Acurácia','Entrada média','Saída média','Total médio'],
            [[r['id'],r['acertos'],r['erros'],r['questoes'],fmt(r['acuracia'],4),fmt(r['entrada'],6),fmt(r['saida'],6),fmt(r['tokens'],6)] for r in rs]),
            f"Acurácia = ({' + '.join(str(r['acertos']) for r in rs)}) / {v['questoes']} × 100 = {fmt(v['mean'],8)}%",
            f"Dispersão: {fmt(v['mn'],8)} a {fmt(v['mx'],8)}%; n={v['n']}",
            f"Tokens = ({' + '.join(fmt(r['tokens'],8) for r in rs)}) / {v['n']} = {fmt(v['tok'],8)}"]
        # Acrescento os caminhos dos JSONs para rastrear a origem de cada execução.
        texto.extend('Arquivo: '+r['arquivo'] for r in rs)
    # Detalho as comparações SC versus CoT e SC versus Few-Shot.
    for t in ('CoT','FS'):
        # Recupero as métricas da comparação.
        v=c['d_'+t]
        # Escrevo o título e a quantidade de pares.
        texto.append(f'\nSC × {t} — {v["m"]} comparações')
        # Mostro cada par de execuções, suas discordâncias, diferença de acurácia e
        # substituição numérica na fórmula de McNemar.
        for r in v['pares']:
            texto += [f"{r['sc']} × {r['comparada']}",
                f"b={r['b']}; c={r['c']}; ambas acertaram={r['ambas_acertaram']}; ambas erraram={r['ambas_erraram']}",
                f"Diferença = ({r['b']} - {r['c']}) / {r['questoes']} × 100 = {fmt(r['diferenca'],8)} pp",
                f"p = min(1, 2 × {r['soma_binomial']} / 2^{r['discordantes']}) = {r['p']:.12g}"]
        # Mostro a média das diferenças, extremos de p, significância, diferença de
        # tokens, ICER e critérios de custo-benefício.
        texto += [f"Média das diferenças = ({' + '.join(fmt(r['diferenca'],8) for r in v['pares'])}) / {v['m']} = {fmt(v['mean'],8)} pp",
                  f"p mínimo={v['p_min']:.12g}; p máximo={v['p_max']:.12g}; significativas={v['k']}/{v['m']}",
                  f"Tokens adicionais = {fmt(c['SC']['tok'],8)} - {fmt(c[t]['tok'],8)} = {fmt(v['dt'],8)}",
                  f"ICER = {fmt(v['dt'],8)} / ({fmt(v['mean'],8)}) = {fmt(v['icer'],8)}" if v['icer'] is not None else 'ICER não se aplica: sem ganho de acurácia.',
                  f"Razão de tokens SC/{t} = {fmt(v['razao_tokens'],8)}; atende 1000: {v['atende_1000']}; atende 2000: {v['atende_2000']}"]
    # Uno todos os trechos em um único texto.
    return '\n'.join(texto)


# Organizo a execução completa do script: leitura, cálculos, tabelas, sensibilidade e
# salvamento.
def main():
    # Recebo o caminho pelo terminal; se não for informado, uso a pasta resultados.
    origem=Path(sys.argv[1] if len(sys.argv)>1 else 'resultados')
    # Carrego e valido as execuções antes dos cálculos.
    grupos=carregar(origem)
    # Crio o dicionário de resultados e listas para as três tabelas e memória de
    # cálculo.
    out={}; l1=[]; l2=[]; l3=[]; detalhes=[]
    # Percorro os identificadores e nomes dos datasets.
    for ds,nome in NOMES.items():
        # Repito a análise para os dois limites de geração.
        for limite in (1200,2400):
            # Calculo o cenário principal sem suspeitas e guardo os resultados
            # numéricos.
            c=calcular(grupos,ds,limite); out[f'{ds}|{limite}']=c
            # Formato cada célula da Tabela 1 com acurácia, quantidade de execuções e
            # intervalo mínimo-máximo.
            def acc(t):
                v=c[t]; return f"{fmt(v['mean'])}% ({v['n']} exec.: {fmt(v['mn'])} a {fmt(v['mx'])})"
            # Adiciono a linha da Tabela 1 para as três técnicas.
            l1.append([nome,limite,*[acc(t) for t in ('FS','CoT','SC')]])
            # Adiciono à Tabela 2 as diferenças em pp e os extremos de p.
            l2.append([nome,limite,sinal(c['d_CoT']['mean']),intervalo_p(c['d_CoT']),sinal(c['d_FS']['mean']),intervalo_p(c['d_FS'])])
            # Adiciono à Tabela 3 os custos médios e ICERs, arredondados apenas para
            # exibição.
            l3.append([nome,limite,*[fmt(c[t]['tok'],0) for t in ('FS','CoT','SC')],fmt(c['d_FS']['icer'],0),fmt(c['d_CoT']['icer'],0)])
            # Registro ID, caminho, suspeita, acertos, erros, acurácia e custo.
            # Acurácia = 100 × acertos / questões; custo = entrada + saída.
            detalhes.append(f'\n{nome} | {limite}\n'+memoria(c))
    # Uno as três tabelas em um texto para exibição e salvamento.
    principal='\n\n'.join(['Tabela 1 — Acurácia (%)\n'+tabela(['Conjunto','Limite','Few-Shot','CoT','SC'],l1),
        'Tabela 2 — Diferenças (pp) e McNemar\n'+tabela(['Conjunto','Limite','SC-CoT','p CoT','SC-FS','p FS'],l2),
        'Tabela 3 — Tokens e ICER\n'+tabela(['Conjunto','Limite','Few-Shot','CoT','SC','ICER FS','ICER CoT'],l3)])
    # Recalculo Censo com 1200 tokens incluindo a suspeita e recupero o cenário
    # principal sem ela.
    com=calcular(grupos,'censo',1200,True); sem=out['censo|1200']
    # Crio as linhas da tabela de sensibilidade.
    linhas=[]
    # Percorro as métricas selecionadas para comparar os dois cenários lado a lado.
    for chave,rotulo in [('n','Execuções'),('questoes','Avaliações'),('acertos','Acertos'),('mean','Acurácia (%)'),('mn','Mínimo (%)'),('mx','Máximo (%)'),('tok','Tokens')]:
        # Adiciono os valores dos dois cenários, formatando contagens como inteiros e
        # demais métricas conforme o código.
        linhas.append([rotulo,fmt(sem['SC'][chave],0 if chave in ('n','questoes','acertos','tok') else 1),fmt(com['SC'][chave],0 if chave in ('n','questoes','acertos','tok') else 1)])
    # Detalho as comparações SC versus CoT e SC versus Few-Shot.
    for t in ('CoT','FS'):
        # Percorro as métricas selecionadas para comparar os dois cenários lado a
        # lado.
        for chave,rotulo in [('mean','Diferença (pp)'),('m','Comparações'),('razao_tokens','Razão tokens')]:
            # Adiciono os valores dos dois cenários, formatando contagens como
            # inteiros e demais métricas conforme o código.
            linhas.append([f'{rotulo} SC/{t}',fmt(sem['d_'+t][chave],0 if chave=='m' else 1),fmt(com['d_'+t][chave],0 if chave=='m' else 1)])
        # Adiciono os valores dos dois cenários, formatando contagens como inteiros e
        # demais métricas conforme o código.
        linhas.append([f'p SC/{t}',intervalo_p(sem['d_'+t]),intervalo_p(com['d_'+t])])
    # Monto a tabela de sensibilidade com os resultados com e sem a suspeita.
    sens='Análise de sensibilidade — Censo 1200\n'+tabela(['Métrica','Sem suspeita','Com suspeita'],linhas)
    # Defino a pasta de saída dentro de metricas/tabelas_artigo; para ZIP uso
    # resultados como pasta de destino.
    pasta=(origem if origem.is_dir() else Path('resultados'))/'metricas'/'tabelas_artigo'
    # Crio a pasta e seus diretórios pais se necessário; exist_ok evita erro se já
    # existir.
    pasta.mkdir(parents=True,exist_ok=True)
    # Salvo as tabelas resumidas e a análise de sensibilidade em TXT.
    (pasta/'tabelas_artigo.txt').write_text(principal+'\n\n'+sens,encoding='utf-8')
    # Salvo o relatório completo com as contas dos cenários principais e do cenário
    # com a suspeita.
    (pasta/'memoria_calculo.txt').write_text(principal+'\n\n'+'\n'.join(detalhes)+'\n\n'+sens+'\n'+memoria(com),encoding='utf-8')
    # Salvo os dados numéricos e detalhes dos pares em JSON; ensure_ascii=False
    # preserva caracteres acentuados e indent=2 organiza a leitura.
    (pasta/'tabelas_artigo.json').write_text(json.dumps(out,ensure_ascii=False,indent=2),encoding='utf-8')
    # Salvo separadamente os dois cenários de sensibilidade para consulta posterior.
    (pasta/'analise_sensibilidade_censo.json').write_text(json.dumps({'sem_suspeita':sem,'com_suspeita':com},ensure_ascii=False,indent=2),encoding='utf-8')
    # Exibo as tabelas e a sensibilidade no terminal.
    print(principal+'\n\n'+sens)
    # Informo o caminho dos arquivos gerados.
    print('\nArquivos salvos em:',pasta)



if __name__=='__main__':
    main()
