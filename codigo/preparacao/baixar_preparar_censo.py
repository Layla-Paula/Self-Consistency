# Uso argparse para receber opções pelo terminal, sem precisar editar o código
import argparse
# Uso csv, da biblioteca padrão do Python, para ler a tabela de matrículas linha por linha
import csv

import json
# Uso re para reconhecer padrões de numeração e títulos no Word com expressões regulares
import re
# Uso shutil para copiar dados entre arquivos em blocos, economizando memória
import shutil
# Uso tempfile para criar arquivos temporários antes de substituir os definitivos
import tempfile
# Uso urllib.request, da biblioteca padrão, para baixar o ZIP por HTTP
import urllib.request
# Uso zipfile para verificar, abrir e extrair arquivos compactados
import zipfile
# Uso Path para montar caminhos e manipular arquivos de forma independente do sistema operacional
from pathlib import Path
# Importo Document da biblioteca externa python-docx para abrir o Word do professor
from docx import Document
# Uso qn para resolver nomes XML com namespace, como w:p e w:tbl
from docx.oxml.ns import qn
# Uso Table para transformar um elemento XML em uma tabela manipulável pelo python-docx
from docx.table import Table
# Uso Paragraph para acessar o texto de um elemento XML de parágrafo
from docx.text.paragraph import Paragraph

# Endereço do pacote oficial
URL_CENSO = "https://download.inep.gov.br/dados_abertos/microdados_censo_escolar_2025_.zip"

PASTA_CENSO = Path("dados/censo_escolar")
# Uso / do Path para acrescentar a subpasta originais ao caminho principal
PASTA_ORIGINAL = PASTA_CENSO / "originais"
PASTA_EXTRAIDA = PASTA_ORIGINAL / "microdados_2025"
ARQUIVO_ZIP = PASTA_ORIGINAL / "microdados_censo_escolar_2025_.zip"
ARQUIVO_QUESTOES = PASTA_CENSO / "final" / "censo_escolar_2025.json"
ARQUIVO_DOCX_PADRAO = PASTA_ORIGINAL / "Censo_Escolar_2025_50_Questoes.docx"
# Reconhece "1. Pergunta" e "Bloco 1 — Título" no DOCX.
# ^ e $ delimitam o texto; \s* aceita espaços; \d{1,2} captura 1 ou 2 dígitos; \. exige ponto; (.+) captura o texto. re.S permite que o ponto inclua quebras de linha
PADRAO_QUESTAO = re.compile(r"^\s*(\d{1,2})\s*\.\s*(.+)$", re.S)
# Capturo o número após Bloco e um título opcional após um traço; re.I ignora diferenças de maiúsculas
PADRAO_BLOCO = re.compile(r"^Bloco\s+(\d+)(?:\s*[—–-]\s*(.*))?$", re.I)
# Defino a quantidade esperada de perguntas e respostas para validar o documento.
TOTAL_QUESTOES = 50
# Guardo a quantidade de escolas usada como referência pelo professor; não é calculada nesta linha.
TOTAL_ESCOLAS_REFERENCIA = 178766

# Resoluções elaboradas para as demonstrações CoT, associadas aos números do DOCX
# Não são respostas originais do professor; foram conferidas contra a mesma versão dos microdados.
RACIOCINIOS_CENSO = {1: '1. Consultar a tabela SQL matriculas, criada a partir da Tabela_Matricula_2025_V2.csv. 2. '
    'Identificar CO_ENTIDADE como código da escola. 3. Contar os códigos distintos com COUNT(DISTINCT '
    'CO_ENTIDADE), evitando contar duas vezes a mesma escola. 4. A contagem resulta em 178.766 '
    'escolas.',
 # Questão 2: guardo a resolução textual associada a este número, sem executar os cálculos aqui
 2: '1. Identificar QT_MAT_BAS, quantidade de matrículas da Educação Básica por escola. 2. Converter '
    'os valores para inteiros e somar QT_MAT_BAS em todas as linhas, sem agrupar por escola ou região. '
    '3. A soma é 46.018.380 matrículas; não confundir soma de matrículas com contagem de escolas.',
 # Questão 3
 3: '1. Consultar a definição de QT_MAT_BAS no Dicionário de Variáveis da Educação Básica, pois a '
    'exclusão de modalidades não pode ser deduzida apenas de somas do CSV. 2. Identificar as duas '
    'exclusões descritas: turmas exclusivas de atividade complementar e turmas exclusivas de '
    'Atendimento Educacional Especializado (AEE). 3. Informar ambas, sem subtrair valores da tabela.',
 # Questão 4
 4: '1. Localizar SG_UF (sigla) ou CO_UF (código da Unidade da Federação). 2. Obter valores distintos '
    'não vazios com COUNT(DISTINCT SG_UF). 3. A contagem é 27 UFs. 4. Interpretar corretamente: 26 '
    'estados e o Distrito Federal. 5. Listar as 27 UFs: AC, AL, AP, AM, BA, CE, DF, ES, GO, MA, MT, '
    'MS, MG, PA, PB, PR, PE, PI, RJ, RN, RS, RO, RR, SC, SP, SE e TO.',
 # Questão 5
 5: '1. Identificar CO_MUNICIPIO, código do município em que a escola está localizada. 2. Considerar '
    'todas as escolas registradas e contar os códigos municipais distintos, ignorando duplicatas. 3. '
    'COUNT(DISTINCT CO_MUNICIPIO) resulta em 5.571 municípios com pelo menos uma escola.',
 # Questão 6
 6: '1. Consultar a definição de NU_ANO_CENSO no dicionário: ano de referência do levantamento. 2. '
    'Obter os valores distintos dessa coluna no CSV. 3. Verificar que todas as linhas apresentam o '
    'único valor 2025. 4. Informar significado e valor, sem confundir com ano de fundação da escola.',
 # Questão 7
 7: '1. Ler QT_MAT_BAS como número em cada registro. 2. Filtrar os registros em que QT_MAT_BAS = 0 e '
    'contá-los. 3. O filtro retorna zero escolas. 4. Concluir apenas que nenhuma escola desta tabela '
    'apresenta zero matrículas nessa variável; a causa exata do recorte depende da documentação da '
    'base.',
 # Questão 8
 8: '1. Consultar as definições de TP_DEPENDENCIA e CO_REDE no dicionário. 2. TP_DEPENDENCIA distingue '
    'Federal (1), Estadual (2), Municipal (3) e Privada (4). 3. CO_REDE agrega as três primeiras na '
    'rede Pública (1) e a última na Privada (2). 4. Explicar que uma variável detalha a administração '
    'e a outra resume a rede.',
 # Questão 9
 9: '1. Usar CO_REDE para separar as escolas em Pública (código 1) e Privada (código 2). 2. Contar '
    'CO_ENTIDADE distinta em cada grupo. 3. Encontrar 137.020 escolas públicas e 41.746 privadas. 4. '
    'Conferir: 137.020 + 41.746 = 178.766 escolas.',
 # Questão 10
 10: '1. Agrupar os registros por TP_DEPENDENCIA: 1 Federal, 2 Estadual, 3 Municipal e 4 Privada. 2. '
     'Somar QT_MAT_BAS em cada grupo: 383.526; 13.330.302; 23.059.168; 9.245.384. 3. Conferir que a '
     'soma dos quatro grupos é 46.018.380. 4. Comparar os totais e identificar Municipal como maior, '
     'com cerca de 50,11% do total.',
 # Questão 11
 11: '1. Agrupar as escolas por TP_DEPENDENCIA e contar CO_ENTIDADE em cada grupo. 2. Comparar Federal '
     '716, Estadual 29.732, Municipal 106.572 e Privada 41.746 escolas. 3. Identificar Federal como '
     'menor quantidade. 4. Somar QT_MAT_BAS apenas no grupo Federal: 383.526 matrículas. 5. Relacionar '
     'o volume de matrículas ao porte médio das instituições, sem afirmar que todas são grandes.',
 # Questão 12
 12: '1. Agrupar por TP_DEPENDENCIA. 2. Para cada grupo, contar escolas distintas e somar QT_MAT_BAS. '
     '3. Dividir matrículas por escolas: Federal 383.526/716 ≈ 535,7; Estadual 13.330.302/29.732 ≈ '
     '448,3; Privada 9.245.384/41.746 ≈ 221,5; Municipal 23.059.168/106.572 ≈ 216,4. 4. Identificar a '
     'maior média, Federal, e explicar que a média sugere maior porte típico, sem provar o tamanho de '
     'cada escola.',
 # Questão 13
 13: '1. Filtrar TP_DEPENDENCIA = 3 (Municipal) e = 2 (Estadual). 2. Calcular média = '
     'SUM(QT_MAT_BAS)/COUNT(DISTINCT CO_ENTIDADE). 3. Municipal: 23.059.168/106.572 ≈ 216,4; Estadual: '
     '13.330.302/29.732 ≈ 448,3. 4. Comparar: a média estadual é aproximadamente 2,07 vezes a '
     'municipal. 5. Interpretar como indício de unidades municipais menores em média, sem inferir a '
     'distribuição individual apenas dessas médias.',
 # Questão 14
 14: '1. Consultar o dicionário de variáveis para identificar a classificação das escolas privadas. 2. '
     'Localizar TP_CATEGORIA_ESCOLA_PRIVADA no CSV. 3. Conferir os códigos: 1 Particular, 2 '
     'Comunitária, 3 Confessional, 4 Filantrópica. 4. Responder com o nome da variável e as quatro '
     'categorias; CO_REDE sozinho só separa pública de privada.',
 # Questão 15
 15: '1. Filtrar escolas privadas (TP_DEPENDENCIA = 4). 2. Agrupar por TP_CATEGORIA_ESCOLA_PRIVADA e '
     'somar QT_MAT_BAS. 3. Particular (1): 7.085.034; Filantrópica (4): 1.711.268; Comunitária (2): '
     '299.736; Confessional (3): 149.346. 4. Comparar Particular e Filantrópica: Particular é maior. '
     '5. Calcular 7.085.034/9.245.384 × 100 ≈ 76,6% das matrículas privadas.',
 # Questão 16
 16: '1. Identificar IN_PODER_PUBLICO_PARCERIA como indicador de parceria com o poder público. 2. '
     'Consultar o dicionário para interpretar o valor 1 como presença de parceria/convênio. 3. '
     'Explicar que a parceria pode envolver financiamento do atendimento educacional ou oferta de '
     'itinerário técnico-profissional. 4. Não concluir que a escola é pública: parceria e dependência '
     'administrativa são características diferentes.',
 # Questão 17
 17: '1. Identificar TP_LOCALIZACAO no CSV: 1 Urbana, 2 Rural. 2. Agrupar os registros por esses '
     'códigos e contar CO_ENTIDADE distinta. 3. Encontrar 128.037 escolas urbanas e 50.729 rurais. 4. '
     'Conferir que a soma é 178.766.',
 # Questão 18
 18: '1. Agrupar por TP_LOCALIZACAO: 1 Urbana e 2 Rural. 2. Somar QT_MAT_BAS em cada grupo, sem contar '
     'somente escolas. 3. Obter 40.871.166 matrículas em escolas urbanas e 5.147.214 em escolas '
     'rurais. 4. Conferir a soma de 46.018.380 matrículas.',
 # Questão 19
 19: '1. Agrupar por TP_LOCALIZACAO. 2. Contar escolas e somar QT_MAT_BAS: Urbana 128.037 escolas e '
     '40.871.166 matrículas; Rural 50.729 escolas e 5.147.214 matrículas. 3. Calcular médias: Urbana '
     '40.871.166/128.037 ≈ 319,2; Rural 5.147.214/50.729 ≈ 101,5. 4. Comparar: a média urbana supera a '
     'rural em mais de três vezes. 5. Interpretar como diferença de porte médio, não como medida do '
     'tamanho de cada escola.',
 # Questão 20
 20: '1. Desconsiderar a escola sem região informada (NO_REGIAO vazio): ela formaria um grupo NULL, '
     'com percentual próprio, e distorceria a comparação. 2. Agrupar as matrículas por NO_REGIAO e '
     'TP_LOCALIZACAO. 3. Para cada região, calcular 100 × SUM(QT_MAT_BAS das escolas rurais, '
     'TP_LOCALIZACAO=2) / SUM(QT_MAT_BAS de todas as escolas da região). 4. Obter Norte 24,42%; '
     'Nordeste 21,34%; Centro-Oeste 5,90%; Sul 5,77%; Sudeste 3,30%. 5. Comparar os cinco percentuais '
     'e identificar Norte como maior. 6. O denominador é o total regional, não o total nacional.',
 # Questão 21
 21: '1. Desconsiderar a escola sem região informada (NO_REGIAO vazio): ela formaria um grupo NULL, '
     'com percentual próprio, e distorceria a comparação. 2. Calcular para cada NO_REGIAO o percentual '
     'de matrículas em escolas rurais: 100 × matrículas com TP_LOCALIZACAO=2 / matrículas totais da '
     'região. 3. Comparar os cinco resultados; o Sudeste tem o menor, cerca de 3,30%. 4. Associar como '
     'hipótese à elevada urbanização e concentração metropolitana da região. 5. Ressaltar que o CSV '
     'descreve matrículas e não comprova sozinho a causa socioeconômica.',
 # Questão 22
 22: '1. Desconsiderar a escola sem UF informada (SG_UF vazio): ela formaria um grupo NULL e '
     'distorceria o ranking; ela só entra em totais nacionais. 2. Agrupar os registros por SG_UF. 3. '
     'Somar QT_MAT_BAS de todas as escolas em cada UF. 4. Ordenar os totais em ordem decrescente e '
     'selecionar as cinco primeiras: SP 9.600.318; MG 4.220.829; BA 3.345.058; RJ 3.319.771; PR '
     '2.438.428. 5. Informar os nomes correspondentes: São Paulo, Minas Gerais, Bahia, Rio de Janeiro '
     'e Paraná.',
 # Questão 23
 23: '1. Desconsiderar a escola sem UF informada (SG_UF vazio): ela formaria um grupo NULL e '
     'distorceria o ranking; ela só entra em totais nacionais. 2. Agrupar os registros por SG_UF e '
     'somar QT_MAT_BAS em cada UF. 3. Ordenar os 27 totais em ordem crescente. 4. Selecionar as cinco '
     'primeiras: RR 186.395; AP 212.026; AC 242.727; RO 376.264; TO 380.768. 5. Informar Roraima, '
     'Amapá, Acre, Rondônia e Tocantins. 6. A posição no ranking resulta da soma, não do número de '
     'escolas.',
 # Questão 24
 24: '1. Agrupar as linhas pelo código CO_MUNICIPIO (e usar NO_MUNICIPIO e SG_UF para apresentar o '
     'nome). 2. Somar QT_MAT_BAS para cada município. 3. Ordenar em ordem decrescente. 4. Identificar '
     'São Paulo/SP com 2.512.355 matrículas; o segundo é Rio de Janeiro/RJ com 1.208.798. 5. Não '
     'confundir município com estado de São Paulo.',
 # Questão 25
 25: '1. Consultar o dicionário de TP_LOCALIZACAO_DIFERENCIADA: código 2 corresponde a Terra Indígena '
     'e 3 a Comunidade Quilombola. 2. Filtrar cada código separadamente e somar QT_MAT_BAS. 3. Obter '
     'Terra Indígena 280.634 e Comunidade Quilombola 288.673. 4. Comparar os totais: Quilombola supera '
     'Indígena em 8.039 matrículas.',
 # Questão 26
 26: '1. Identificar as variáveis de grandes etapas QT_MAT_INF, QT_MAT_FUND, QT_MAT_MED, QT_MAT_PROF e '
     'QT_MAT_EJA. 2. Somar cada coluna em todas as escolas: Infantil 9.286.182; Fundamental '
     '25.806.767; Médio 7.370.879; Profissional 3.187.976; EJA 2.252.069. 3. Comparar os cinco totais '
     'e identificar Ensino Fundamental como maior. 4. Não somar esses totais para obter o total geral '
     'sem verificar sobreposições de modalidades.',
 # Questão 27
 27: '1. Somar QT_MAT_INF_CRE em todas as escolas: 4.182.646 matrículas. 2. Somar QT_MAT_INF_PRE: '
     '5.103.536 matrículas. 3. Comparar e encontrar 920.890 matrículas a mais na Pré-Escola. 4. '
     'Relacionar a diferença à obrigatoriedade de matrícula a partir dos 4 anos, prevista na '
     'legislação; essa relação é contextual, não causalidade demonstrada pela tabela.',
 # Questão 28
 28: '1. Somar QT_MAT_FUND_AI (Anos Iniciais): 14.514.244. 2. Somar QT_MAT_FUND_AF (Anos Finais): '
     '11.292.523. 3. Subtrair: diferença de 3.221.721 matrículas. 4. Discutir possíveis fatores de '
     'fluxo escolar, como evasão, retenção e variação entre coortes, sem tratar a comparação '
     'transversal de 2025 como prova de abandono dos mesmos alunos.',
 # Questão 29
 29: '1. Somar separadamente QT_MAT_FUND_AI_1 a QT_MAT_FUND_AI_5 e QT_MAT_FUND_AF_6 a '
     'QT_MAT_FUND_AF_9. 2. Obter, do 1º ao 9º ano: 2.890.337; 2.874.392; 2.850.775; 2.984.869; '
     '2.913.871; 2.919.014; 2.870.115; 2.840.218; 2.663.176. 3. Organizar em tabela com ano e '
     'matrículas. 4. Comparar as nove somas e identificar o 4º ano, com 2.984.869, como maior.',
 # Questão 30
 30: '1. Somar as variáveis QT_MAT_MED_1, QT_MAT_MED_2 e QT_MAT_MED_3, correspondentes às três séries. '
     '2. Encontrar 1ª 2.746.470; 2ª 2.438.380; 3ª 2.109.116. 3. Verificar a redução entre as séries. '
     '4. Calcular (2.746.470 − 2.109.116)/2.746.470 × 100 ≈ 23,2%. 5. Apontar evasão ou retenção como '
     'hipóteses, não como causas comprovadas por um único retrato anual.',
 # Questão 31
 31: '1. Somar QT_MAT_PROF_TEC em todas as escolas: 2.490.145 matrículas técnicas. 2. Somar '
     'QT_MAT_PROF: 3.187.976 matrículas na Educação Profissional. 3. Calcular 100 × '
     '2.490.145/3.187.976 ≈ 78,1%. 4. Informar numerador, denominador e percentual.',
 # Questão 32
 32: '1. Somar QT_MAT_PROF_TEC_CONC: 348.446 matrículas em cursos técnicos concomitantes. 2. Somar '
     'QT_MAT_PROF_TEC_SUBS: 832.032 matrículas em cursos subsequentes. 3. Comparar: Subsequente é '
     'maior. 4. Como a pergunta pede a diferença segundo o dicionário de dados, consultar a variável '
     'que reúne as duas formas (DICIONARIO: QT_MAT_PROF_TEC), pois QT_MAT_PROF_TEC_CONC e '
     'QT_MAT_PROF_TEC_SUBS só trazem o nome. 5. Usar a nota do dicionário: cursos técnicos de nível '
     'médio nas formas articuladas (integrada ou concomitante), ou subsequente ao ensino médio. 6. '
     'Concluir: o Concomitante é articulado ao Ensino Médio, cursado junto com ele; o Subsequente é '
     'posterior ao Ensino Médio. 7. Não confundir as duas formas com curso técnico integrado.',
 # Questão 33
 33: '1. Somar QT_MAT_EJA: 2.252.069 matrículas. 2. Somar QT_MAT_BAS: 46.018.380 matrículas. 3. '
     'Calcular 100 × 2.252.069/46.018.380 ≈ 4,89%. 4. Informar o total de EJA e sua proporção no total '
     'geral.',
 # Questão 34
 34: '1. Somar QT_MAT_EJA_FUND: 1.406.442 matrículas. 2. Somar QT_MAT_EJA_MED: 845.627 matrículas. 3. '
     'Comparar os valores: EJA Fundamental é maior por 560.815 matrículas. 4. Interpretar a '
     'predominância como perfil da modalidade, sem inferir trajetórias individuais.',
 # Questão 35
 35: '1. Localizar QT_MAT_BAS_LIBRAS no CSV e somar seus valores: 3.637 matrículas. 2. Comparar com o '
     'total QT_MAT_BAS de 46.018.380, reconhecendo sua pequena participação. 3. Consultar o dicionário '
     'para delimitar o indicador às classes bilíngues de surdos. 4. Explicar que não equivale ao total '
     'de estudantes surdos nem a todos os estudantes com atendimento em Libras.',
 # Questão 36
 36: '1. Somar QT_MAT_BAS_FEM: 22.735.128. 2. Somar QT_MAT_BAS_MASC: 23.283.252. 3. Calcular razão '
     'Masculino/Feminino = 23.283.252/22.735.128 ≈ 1,0241. 4. Interpretar como aproximadamente 102,4 '
     'matrículas masculinas para cada 100 femininas.',
 # Questão 37
 37: '1. Somar QT_MAT_BAS_FEM (22.735.128), QT_MAT_BAS_MASC (23.283.252) e QT_MAT_BAS (46.018.380). 2. '
     'Calcular 100 × feminino/total ≈ 49,4% e 100 × masculino/total ≈ 50,6%. 3. Comparar os '
     'percentuais: diferença de aproximadamente 1,2 ponto percentual, pequena.',
 # Questão 38
 38: '1. Somar QT_MAT_BAS_PRETA = 2.301.626 e QT_MAT_BAS_PARDA = 20.847.435; juntos 23.149.061. 2. '
     'Calcular o total de cor/raça declarada subtraindo QT_MAT_BAS_ND do total: 46.018.380 − 6.275.577 '
     '= 39.742.803. 3. Dividir 23.149.061 por 39.742.803 e multiplicar por 100: aproximadamente '
     '58,25%. 4. Usar apenas declarados como denominador, conforme o enunciado.',
 # Questão 39
 39: '1. Somar as colunas de cor/raça declarada: QT_MAT_BAS_BRANCA, PRETA, PARDA, AMARELA e INDIGENA. '
     '2. Excluir QT_MAT_BAS_ND (não declarada) da comparação. 3. Comparar as somas: Amarela tem '
     '167.379, abaixo de Indígena (381.498) e dos demais grupos. 4. Identificar Amarela como menor '
     'grupo declarado.',
 # Questão 40
 40: '1. Somar QT_MAT_BAS_ND: 6.275.577 matrículas sem declaração de cor/raça. 2. Calcular 100 × '
     '6.275.577/46.018.380 ≈ 13,6%. 3. Explicar que a ausência de declaração pode afetar proporções e '
     'comparações entre grupos. 4. Não presumir que os não declarados se distribuem igualmente entre '
     'categorias.',
 # Questão 41
 41: '1. Somar QT_MAT_BAS_6_10: 14.111.254 matrículas. 2. Somar QT_MAT_BAS_11_14: 11.194.106. 3. '
     'Comparar: 6 a 10 anos apresenta maior total. 4. Relacionar, em termos de idade usual, 6–10 anos '
     'aos Anos Iniciais e 11–14 aos Anos Finais do Ensino Fundamental, admitindo distorção '
     'idade-série.',
 # Questão 42
 42: '1. Somar QT_MAT_BAS_18_MAIS: 3.974.803 matrículas. 2. Identificar no dicionário que a coluna '
     'corresponde a estudantes de 18 anos ou mais. 3. Associar esse contingente, como interpretação '
     'provável, à EJA, à Educação Profissional e a estudantes com distorção idade-série. 4. Não '
     'afirmar que a coluna isoladamente distribui esse total por modalidade.',
 # Questão 43
 43: '1. Somar QT_MAT_BAS_0_3: 3.874.541. 2. Somar QT_MAT_BAS_4_5: 4.968.651. 3. Comparar: a faixa 4–5 '
     'anos tem 1.094.110 matrículas a mais. 4. Relacionar o resultado à matrícula obrigatória na '
     'Pré-Escola a partir dos 4 anos, diferentemente da Creche; não atribuir toda a diferença apenas à '
     'legislação.',
 # Questão 44
 44: '1. Somar QT_MAT_BAS_D (Diurno): 42.131.013. 2. Somar QT_MAT_BAS_N (Noturno): 3.240.654. 3. Somar '
     'QT_MAT_BAS_EAD: 646.713. 4. Comparar os três totais: Diurno é muito maior. 5. Calcular '
     '42.131.013/46.018.380 × 100 ≈ 91,55% das matrículas.',
 # Questão 45
 45: '1. Somar QT_MAT_BAS_DM (Diurno Matutino): 24.171.117. 2. Somar QT_MAT_BAS_DV (Diurno '
     'Vespertino): 17.959.896. 3. Comparar: Matutino é maior. 4. Conferir 24.171.117 + 17.959.896 = '
     '42.131.013 matrículas diurnas. 5. Calcular 24.171.117/42.131.013 × 100 ≈ 57,4%.',
 # Questão 46
 46: '1. Somar QT_MAT_BAS_INT: 10.143.262 matrículas em tempo integral. 2. Somar QT_MAT_BAS: '
     '46.018.380. 3. Calcular 100 × 10.143.262/46.018.380 ≈ 22,04%. 4. Apresentar total e percentual, '
     'sem confundir tempo integral com turno diurno.',
 # Questão 47
 47: '1. Somar QT_MAT_ESP: 2.458.159 matrículas de Educação Especial. 2. Somar QT_MAT_BAS: 46.018.380. '
     '3. Calcular 100 × 2.458.159/46.018.380 ≈ 5,34%. 4. Informar o total e a participação percentual.',
 # Questão 48
 48: '1. Somar QT_MAT_ESP_CC (Classes Comuns): 2.298.005. 2. Somar QT_MAT_ESP_CE (Classes Exclusivas): '
     '160.154. 3. Conferir que ambas totalizam 2.458.159 matrículas de Educação Especial. 4. Calcular '
     '100 × 2.298.005/2.458.159 ≈ 93,48%. 5. Identificar Classes Comuns como predominantes e '
     'relacionar o resultado à política de inclusão, sem concluir que o indicador sozinho mede '
     'qualidade da inclusão.',
 # Questão 49
 49: '1. Somar QT_TRANSP_PUBLICO: 9.078.809 matrículas com transporte escolar público. 2. Somar '
     'QT_TRANSP_RESP_EST: 1.431.234 e QT_TRANSP_RESP_MUN: 7.647.575. 3. Conferir que as duas '
     'responsabilidades somam 9.078.809. 4. Comparar os totais: Municipal é maior. 5. Calcular 100 × '
     '7.647.575/9.078.809 ≈ 84,2%.',
 # Questão 50
 50: '1. Somar QT_MAT_ZR_URB: 38.397.441 matrículas de residentes urbanos. 2. Somar QT_MAT_ZR_RUR: '
     '7.618.155 de residentes rurais. 3. Separadamente, agrupar QT_MAT_BAS por TP_LOCALIZACAO da '
     'escola: Urbana 40.871.166; Rural 5.147.214. 4. Observar que residentes rurais são mais numerosos '
     'que matrículas em escolas rurais, o que é compatível com deslocamentos para escolas urbanas. 5. '
     'Ressaltar que totais marginais não identificam individualmente os trajetos nem provam quantos '
     'alunos rurais estudam em escolas urbanas; além disso, as duas somas de residência não cobrem '
     'exatamente o total geral, exigindo atenção a dados ausentes.'}

# Consultas das demonstrações (Few-shot, CoT e Self-Consistency). SQL roda na tabela "matriculas";
# "DICIONARIO: VARIAVEL" consulta o dicionário. Os RESULTADOS não ficam aqui: o programa executa
# as consultas na base e no dicionário atuais antes de montar o prompt.
# Rankings por UF/região excluem a escola sem UF/região informada (grupo NULL).
CONSULTAS_CENSO = {1: ['SELECT COUNT(DISTINCT CO_ENTIDADE) AS escolas FROM matriculas'],
 # Questão 2: somo valores
 2: ['SELECT SUM(QT_MAT_BAS) AS matriculas FROM matriculas'],
 # Questão 3: consulto a definição da variável
 3: ['DICIONARIO: QT_MAT_BAS'],
 # Questão 4: conto linhas; filtro registros; ordeno resultados
 4: ["SELECT COUNT(*) AS total_ufs, GROUP_CONCAT(SG_UF, ', ') AS siglas FROM (SELECT DISTINCT SG_UF "
     "FROM matriculas WHERE SG_UF IS NOT NULL AND TRIM(SG_UF) <> '' ORDER BY SG_UF)"],
 # Questão 5: conto valores distintos
 5: ['SELECT COUNT(DISTINCT CO_MUNICIPIO) AS municipios FROM matriculas'],
 # Questão 6: consulto a definição da variável; conto linhas; agrupo registros
 6: ['DICIONARIO: NU_ANO_CENSO',
     'SELECT NU_ANO_CENSO, COUNT(*) AS linhas FROM matriculas GROUP BY NU_ANO_CENSO'],
 # Questão 7: conto linhas; filtro registros
 7: ['SELECT COUNT(*) AS escolas_com_zero FROM matriculas WHERE QT_MAT_BAS = 0'],
 # Questão 8: consulto a definição da variável
 8: ['DICIONARIO: CO_REDE', 'DICIONARIO: TP_DEPENDENCIA'],
 # Questão 9: conto valores distintos; agrupo registros; ordeno resultados
 9: ['SELECT CO_REDE, COUNT(DISTINCT CO_ENTIDADE) AS escolas FROM matriculas GROUP BY CO_REDE ORDER BY '
     'CO_REDE'],
 # Questão 10: somo valores; agrupo registros; ordeno resultados
 10: ['SELECT TP_DEPENDENCIA, SUM(QT_MAT_BAS) AS matriculas FROM matriculas GROUP BY TP_DEPENDENCIA '
      'ORDER BY matriculas DESC'],
 # Questão 11: conto valores distintos; somo valores; agrupo registros; ordeno resultados
 11: ['SELECT TP_DEPENDENCIA, COUNT(DISTINCT CO_ENTIDADE) AS escolas, SUM(QT_MAT_BAS) AS matriculas '
      'FROM matriculas GROUP BY TP_DEPENDENCIA ORDER BY escolas'],
 # Questão 12: conto valores distintos; somo valores; agrupo registros; arredondo o resultado; ordeno resultados
 12: ['SELECT TP_DEPENDENCIA, COUNT(DISTINCT CO_ENTIDADE) AS escolas, SUM(QT_MAT_BAS) AS matriculas, '
      'ROUND(1.0 * SUM(QT_MAT_BAS) / COUNT(DISTINCT CO_ENTIDADE), 1) AS media FROM matriculas GROUP BY '
      'TP_DEPENDENCIA ORDER BY media DESC'],
 # Questão 13: conto valores distintos; somo valores; agrupo registros; filtro registros; arredondo o resultado
 13: ['SELECT TP_DEPENDENCIA, COUNT(DISTINCT CO_ENTIDADE) AS escolas, SUM(QT_MAT_BAS) AS matriculas, '
      'ROUND(1.0 * SUM(QT_MAT_BAS) / COUNT(DISTINCT CO_ENTIDADE), 1) AS media FROM matriculas WHERE '
      "TP_DEPENDENCIA IN ('2', '3') GROUP BY TP_DEPENDENCIA"],
 # Questão 14: consulto a definição da variável
 14: ['DICIONARIO: TP_CATEGORIA_ESCOLA_PRIVADA'],
 # Questão 15: somo valores; agrupo registros; filtro registros; ordeno resultados
 15: ['SELECT TP_CATEGORIA_ESCOLA_PRIVADA, SUM(QT_MAT_BAS) AS matriculas FROM matriculas WHERE '
      "TP_DEPENDENCIA = '4' GROUP BY TP_CATEGORIA_ESCOLA_PRIVADA ORDER BY matriculas DESC"],
 # Questão 16: consulto a definição da variável
 16: ['DICIONARIO: IN_PODER_PUBLICO_PARCERIA'],
 # Questão 17: conto valores distintos; agrupo registros; ordeno resultados
 17: ['SELECT TP_LOCALIZACAO, COUNT(DISTINCT CO_ENTIDADE) AS escolas FROM matriculas GROUP BY '
      'TP_LOCALIZACAO ORDER BY TP_LOCALIZACAO'],
 # Questão 18: somo valores; agrupo registros; ordeno resultados
 18: ['SELECT TP_LOCALIZACAO, SUM(QT_MAT_BAS) AS matriculas FROM matriculas GROUP BY TP_LOCALIZACAO '
      'ORDER BY TP_LOCALIZACAO'],
 # Questão 19: conto valores distintos; somo valores; agrupo registros; arredondo o resultado; ordeno resultados
 19: ['SELECT TP_LOCALIZACAO, COUNT(DISTINCT CO_ENTIDADE) AS escolas, SUM(QT_MAT_BAS) AS matriculas, '
      'ROUND(1.0 * SUM(QT_MAT_BAS) / COUNT(DISTINCT CO_ENTIDADE), 1) AS media FROM matriculas GROUP BY '
      'TP_LOCALIZACAO ORDER BY TP_LOCALIZACAO'],
 # Questão 20: somo valores; agrupo registros; filtro registros; arredondo o resultado; ordeno resultados; aplico condição na soma
 20: ["SELECT NO_REGIAO, ROUND(100.0 * SUM(CASE WHEN TP_LOCALIZACAO = '2' THEN QT_MAT_BAS ELSE 0 END) "
      '/ SUM(QT_MAT_BAS), 2) AS pct_rural FROM matriculas WHERE NO_REGIAO IS NOT NULL AND '
      "TRIM(NO_REGIAO) <> '' GROUP BY NO_REGIAO ORDER BY pct_rural DESC"],
 # Questão 21: somo valores; agrupo registros; filtro registros; arredondo o resultado; ordeno resultados; aplico condição na soma
 21: ["SELECT NO_REGIAO, ROUND(100.0 * SUM(CASE WHEN TP_LOCALIZACAO = '2' THEN QT_MAT_BAS ELSE 0 END) "
      '/ SUM(QT_MAT_BAS), 2) AS pct_rural FROM matriculas WHERE NO_REGIAO IS NOT NULL AND '
      "TRIM(NO_REGIAO) <> '' GROUP BY NO_REGIAO ORDER BY pct_rural ASC"],
 # Questão 22: somo valores; agrupo registros; filtro registros; ordeno resultados; limito o ranking
 22: ['SELECT SG_UF, SUM(QT_MAT_BAS) AS matriculas FROM matriculas WHERE SG_UF IS NOT NULL AND '
      "TRIM(SG_UF) <> '' GROUP BY SG_UF ORDER BY matriculas DESC LIMIT 5"],
 # Questão 23: somo valores; agrupo registros; filtro registros; ordeno resultados; limito o ranking
 23: ['SELECT SG_UF, SUM(QT_MAT_BAS) AS matriculas FROM matriculas WHERE SG_UF IS NOT NULL AND '
      "TRIM(SG_UF) <> '' GROUP BY SG_UF ORDER BY matriculas ASC LIMIT 5"],
 # Questão 24: somo valores; agrupo registros; filtro registros; ordeno resultados; limito o ranking
 24: ['SELECT CO_MUNICIPIO, NO_MUNICIPIO, SG_UF, SUM(QT_MAT_BAS) AS matriculas FROM matriculas WHERE '
      'CO_MUNICIPIO IS NOT NULL GROUP BY CO_MUNICIPIO, NO_MUNICIPIO, SG_UF ORDER BY matriculas DESC '
      'LIMIT 2'],
 # Questão 25: somo valores; agrupo registros; filtro registros
 25: ['SELECT TP_LOCALIZACAO_DIFERENCIADA, SUM(QT_MAT_BAS) AS matriculas FROM matriculas WHERE '
      "TP_LOCALIZACAO_DIFERENCIADA IN ('2', '3') GROUP BY TP_LOCALIZACAO_DIFERENCIADA"],
 # Questão 26: somo valores
 26: ['SELECT SUM(QT_MAT_INF) AS qt_mat_inf, SUM(QT_MAT_FUND) AS qt_mat_fund, SUM(QT_MAT_MED) AS '
      'qt_mat_med, SUM(QT_MAT_PROF) AS qt_mat_prof, SUM(QT_MAT_EJA) AS qt_mat_eja FROM matriculas'],
 # Questão 27: somo valores
 27: ['SELECT SUM(QT_MAT_INF_CRE) AS qt_mat_inf_cre, SUM(QT_MAT_INF_PRE) AS qt_mat_inf_pre FROM '
      'matriculas'],
 # Questão 28: somo valores
 28: ['SELECT SUM(QT_MAT_FUND_AI) AS qt_mat_fund_ai, SUM(QT_MAT_FUND_AF) AS qt_mat_fund_af FROM '
      'matriculas'],
 # Questão 29: somo valores
 29: ['SELECT SUM(QT_MAT_FUND_AI_1) AS qt_mat_fund_ai_1, SUM(QT_MAT_FUND_AI_2) AS qt_mat_fund_ai_2, '
      'SUM(QT_MAT_FUND_AI_3) AS qt_mat_fund_ai_3, SUM(QT_MAT_FUND_AI_4) AS qt_mat_fund_ai_4, '
      'SUM(QT_MAT_FUND_AI_5) AS qt_mat_fund_ai_5, SUM(QT_MAT_FUND_AF_6) AS qt_mat_fund_af_6, '
      'SUM(QT_MAT_FUND_AF_7) AS qt_mat_fund_af_7, SUM(QT_MAT_FUND_AF_8) AS qt_mat_fund_af_8, '
      'SUM(QT_MAT_FUND_AF_9) AS qt_mat_fund_af_9 FROM matriculas'],
 # Questão 30: somo valores
 30: ['SELECT SUM(QT_MAT_MED_1) AS qt_mat_med_1, SUM(QT_MAT_MED_2) AS qt_mat_med_2, SUM(QT_MAT_MED_3) '
      'AS qt_mat_med_3 FROM matriculas'],
 # Questão 31: somo valores; arredondo o resultado
 31: ['SELECT SUM(QT_MAT_PROF_TEC) AS tecnica, SUM(QT_MAT_PROF) AS profissional, ROUND(100.0 * '
      'SUM(QT_MAT_PROF_TEC) / SUM(QT_MAT_PROF), 1) AS pct FROM matriculas'],
 # Questão 32: consulto a definição da variável; somo valores
 32: ['SELECT SUM(QT_MAT_PROF_TEC_CONC) AS qt_mat_prof_tec_conc, SUM(QT_MAT_PROF_TEC_SUBS) AS '
      'qt_mat_prof_tec_subs FROM matriculas',
      'DICIONARIO: QT_MAT_PROF_TEC'],
 # Questão 33: somo valores; arredondo o resultado
 33: ['SELECT SUM(QT_MAT_EJA) AS eja, SUM(QT_MAT_BAS) AS total, ROUND(100.0 * SUM(QT_MAT_EJA) / '
      'SUM(QT_MAT_BAS), 2) AS pct FROM matriculas'],
 # Questão 34: somo valores
 34: ['SELECT SUM(QT_MAT_EJA_FUND) AS qt_mat_eja_fund, SUM(QT_MAT_EJA_MED) AS qt_mat_eja_med FROM '
      'matriculas'],
 # Questão 35: consulto a definição da variável; somo valores
 35: ['SELECT SUM(QT_MAT_BAS_LIBRAS) AS qt_mat_bas_libras FROM matriculas',
      'DICIONARIO: QT_MAT_BAS_LIBRAS'],
 # Questão 36: somo valores; arredondo o resultado
 36: ['SELECT SUM(QT_MAT_BAS_FEM) AS feminino, SUM(QT_MAT_BAS_MASC) AS masculino, ROUND(1.0 * '
      'SUM(QT_MAT_BAS_MASC) / SUM(QT_MAT_BAS_FEM), 4) AS razao FROM matriculas'],
 # Questão 37: somo valores; arredondo o resultado
 37: ['SELECT ROUND(100.0 * SUM(QT_MAT_BAS_FEM) / SUM(QT_MAT_BAS), 1) AS pct_fem, ROUND(100.0 * '
      'SUM(QT_MAT_BAS_MASC) / SUM(QT_MAT_BAS), 1) AS pct_masc FROM matriculas'],
 # Questão 38: somo valores; arredondo o resultado
 38: ['SELECT SUM(QT_MAT_BAS_PRETA) + SUM(QT_MAT_BAS_PARDA) AS pretos_pardos, SUM(QT_MAT_BAS) - '
      'SUM(QT_MAT_BAS_ND) AS declarados, ROUND(100.0 * (SUM(QT_MAT_BAS_PRETA) + SUM(QT_MAT_BAS_PARDA)) '
      '/ (SUM(QT_MAT_BAS) - SUM(QT_MAT_BAS_ND)), 2) AS pct FROM matriculas'],
 # Questão 39: somo valores
 39: ['SELECT SUM(QT_MAT_BAS_BRANCA) AS qt_mat_bas_branca, SUM(QT_MAT_BAS_PRETA) AS qt_mat_bas_preta, '
      'SUM(QT_MAT_BAS_PARDA) AS qt_mat_bas_parda, SUM(QT_MAT_BAS_AMARELA) AS qt_mat_bas_amarela, '
      'SUM(QT_MAT_BAS_INDIGENA) AS qt_mat_bas_indigena FROM matriculas'],
 # Questão 40: somo valores; arredondo o resultado
 40: ['SELECT SUM(QT_MAT_BAS_ND) AS nao_declarada, ROUND(100.0 * SUM(QT_MAT_BAS_ND) / SUM(QT_MAT_BAS), '
      '1) AS pct FROM matriculas'],
 # Questão 41: somo valores
 41: ['SELECT SUM(QT_MAT_BAS_6_10) AS qt_mat_bas_6_10, SUM(QT_MAT_BAS_11_14) AS qt_mat_bas_11_14 FROM '
      'matriculas'],
 # Questão 42: somo valores
 42: ['SELECT SUM(QT_MAT_BAS_18_MAIS) AS qt_mat_bas_18_mais FROM matriculas'],
 # Questão 43: somo valores
 43: ['SELECT SUM(QT_MAT_BAS_0_3) AS qt_mat_bas_0_3, SUM(QT_MAT_BAS_4_5) AS qt_mat_bas_4_5 FROM '
      'matriculas'],
 # Questão 44: somo valores
 44: ['SELECT SUM(QT_MAT_BAS_D) AS qt_mat_bas_d, SUM(QT_MAT_BAS_N) AS qt_mat_bas_n, '
      'SUM(QT_MAT_BAS_EAD) AS qt_mat_bas_ead FROM matriculas'],
 # Questão 45: somo valores
 45: ['SELECT SUM(QT_MAT_BAS_DM) AS qt_mat_bas_dm, SUM(QT_MAT_BAS_DV) AS qt_mat_bas_dv FROM '
      'matriculas'],
 # Questão 46: somo valores; arredondo o resultado
 46: ['SELECT SUM(QT_MAT_BAS_INT) AS integral, SUM(QT_MAT_BAS) AS total, ROUND(100.0 * '
      'SUM(QT_MAT_BAS_INT) / SUM(QT_MAT_BAS), 2) AS pct FROM matriculas'],
 # Questão 47: somo valores; arredondo o resultado
 47: ['SELECT SUM(QT_MAT_ESP) AS especial, SUM(QT_MAT_BAS) AS total, ROUND(100.0 * SUM(QT_MAT_ESP) / '
      'SUM(QT_MAT_BAS), 2) AS pct FROM matriculas'],
 # Questão 48: somo valores; arredondo o resultado
 48: ['SELECT SUM(QT_MAT_ESP_CC) AS classes_comuns, SUM(QT_MAT_ESP_CE) AS classes_exclusivas, '
      'ROUND(100.0 * SUM(QT_MAT_ESP_CC) / SUM(QT_MAT_ESP), 2) AS pct_comuns FROM matriculas'],
 # Questão 49: somo valores
 49: ['SELECT SUM(QT_TRANSP_PUBLICO) AS qt_transp_publico, SUM(QT_TRANSP_RESP_EST) AS '
      'qt_transp_resp_est, SUM(QT_TRANSP_RESP_MUN) AS qt_transp_resp_mun FROM matriculas'],
 # Questão 50: somo valores; agrupo registros; ordeno resultados
 50: ['SELECT SUM(QT_MAT_ZR_URB) AS qt_mat_zr_urb, SUM(QT_MAT_ZR_RUR) AS qt_mat_zr_rur FROM matriculas',
      'SELECT TP_LOCALIZACAO, SUM(QT_MAT_BAS) AS matriculas FROM matriculas GROUP BY TP_LOCALIZACAO '
      'ORDER BY TP_LOCALIZACAO']}

# Centralizo a gravação em JSON: preparo um temporário antes de substituir o destino.
def salvar_json(caminho, dados):
    """Grava o JSON com segurança, substituindo o destino somente ao terminar."""
    # Crio a pasta do arquivo e as intermediárias; exist_ok=True aceita pastas existentes.
    caminho.parent.mkdir(parents=True, exist_ok=True)
    # Inicializo o caminho como None para saber se já existe um temporário a limpar.
    arquivo_temporario = None
    # Inicio uma operação que pode falhar; a limpeza ou tratamento está nos blocos seguintes.
    try:
        # Crio um temporário na mesma pasta, em UTF-8; delete=False permite renomeá-lo após fechar.
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", suffix=".tmp",
            dir=caminho.parent, delete=False
        ) as arquivo:
            # Guardo o caminho do temporário para publicar ou limpar depois.
            arquivo_temporario = Path(arquivo.name)
            # Gravo o objeto Python como JSON, preservando acentos e usando dois espaços de indentação.
            json.dump(dados, arquivo, ensure_ascii=False, indent=2)
        # Substituo o destino somente depois de fechar o temporário.
        arquivo_temporario.replace(caminho)
    # Executo a limpeza mesmo se ocorrer uma exceção.
    finally:
        # Só tento apagar o temporário se seu caminho chegou a ser definido.
        if arquivo_temporario is not None:
            # Removo o temporário se ainda existir, inclusive em caso de erro.
            arquivo_temporario.unlink(missing_ok=True)
# Baixo o pacote oficial apenas quando não existe um ZIP reconhecido.
def baixar_zip(url):
    """Baixa o ZIP, reutilizando um arquivo válido já existente."""
    # Crio a pasta do ZIP e seus diretórios intermediários, sem erro se já existirem.
    ARQUIVO_ZIP.parent.mkdir(parents=True, exist_ok=True)
    # Verifico se é arquivo e se possui formato ZIP reconhecido; não é uma verificação de hash.
    if ARQUIVO_ZIP.is_file() and zipfile.is_zipfile(ARQUIVO_ZIP):
        print(f"ZIP já baixado: {ARQUIVO_ZIP}")
        # Encerro a função sem precisar executar as etapas seguintes.
        return
    # Uso a extensão .part para distinguir um download incompleto.
    arquivo_parcial = ARQUIVO_ZIP.with_suffix(".zip.part")
    print("Baixando microdados oficiais do Inep...")
    # Inicio uma operação que pode falhar; a limpeza ou tratamento está nos blocos seguintes.
    try:
        # Monto a requisição HTTP com identificação de navegador.
        pedido = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        # Abro a resposta com timeout de 120 segundos e o destino em modo binário de escrita.
        with urllib.request.urlopen(pedido, timeout=120) as resposta, arquivo_parcial.open("wb") as saida:
            # Copio em blocos de 1 MiB (1.048.576 bytes), sem carregar o ZIP inteiro na memória.
            shutil.copyfileobj(resposta, saida, length=1024 * 1024)
        # Confiro o formato antes de publicar o arquivo.
        if not zipfile.is_zipfile(arquivo_parcial):
            raise ValueError("O download não resultou em um ZIP válido.")
        # Renomeio o parcial para o caminho definitivo.
        arquivo_parcial.replace(ARQUIVO_ZIP)
    # Executo a limpeza mesmo se ocorrer uma exceção.
    finally:
        # Limpo o parcial mesmo se houver falha.
        arquivo_parcial.unlink(missing_ok=True)
# Seleciono a tabela de matrículas e documentos auxiliares pelo nome e extensão.
def escolher_arquivos_do_zip(pacote):
    """Seleciona uma tabela de matrícula e os dicionários/arquivos explicativos."""
    # Ignoro entradas que representam diretórios dentro do ZIP.
    arquivos = [arquivo for arquivo in pacote.infolist() if not arquivo.is_dir()]
    # Filtro arquivos CSV cujo nome contém matricula, aceitando também matrícula.
    tabelas = [
        arquivo for arquivo in arquivos
        if Path(arquivo.filename).suffix.lower() == ".csv"
        and "matricula" in arquivo.filename.lower().replace("í", "i")
    ]
    # Se a lista estiver vazia, interrompo porque não há tabela candidata.
    if not tabelas:
        raise FileNotFoundError("Não encontrei um CSV de matrícula no ZIP. Confira a versão do pacote.")

    # Ordeno priorizando o nome da versão V2; entre candidatos equivalentes, prefiro o maior arquivo.
    tabelas.sort(key=lambda arquivo: (
        Path(arquivo.filename).name.casefold() != "tabela_matricula_2025_v2.csv",
        -arquivo.file_size,
    ))
    # Escolho o primeiro candidato após ordenar.
    tabela_escolhida = tabelas[0]
    # Filtro documentos auxiliares pelos termos e extensões aceitos.
    auxiliares = [
        arquivo for arquivo in arquivos
        if arquivo != tabela_escolhida
        and any(palavra in arquivo.filename.casefold() for palavra in
                ("dicion", "layout", "leia-me", "leia_me", "instru", "nota_tecnica"))
        and Path(arquivo.filename).suffix.lower() in
        {".xlsx", ".xls", ".csv", ".pdf", ".txt", ".ods", ".docx"}
    ]
    # Devolvo dois valores: a tabela principal e a lista de documentos auxiliares.
    return tabela_escolhida, auxiliares
# Extraio somente os arquivos selecionados, sem recriar os caminhos internos do ZIP.
def extrair_arquivos():
    """Extrai apenas os arquivos úteis; impede sobrescrever nomes repetidos no ZIP."""
    # Crio a pasta de extração e as intermediárias, aceitando as existentes.
    PASTA_EXTRAIDA.mkdir(parents=True, exist_ok=True)
    # Abro o ZIP com fechamento automático ao sair do bloco.
    with zipfile.ZipFile(ARQUIVO_ZIP) as pacote:
        tabela, auxiliares = escolher_arquivos_do_zip(pacote)
        # Desempacoto a lista de auxiliares junto da tabela principal.
        selecionados = [tabela, *auxiliares]
        # Comparo nomes sem distinção de maiúsculas para evitar colisões.
        nomes = [Path(arquivo.filename).name.casefold() for arquivo in selecionados]
        # Uso set para detectar nomes repetidos.
        if len(nomes) != len(set(nomes)):
            raise ValueError("O ZIP possui arquivos selecionados com nomes repetidos. Extração interrompida.")
        # Percorro cada arquivo selecionado para extraí-lo separadamente.
        for arquivo in selecionados:
            # Uso apenas o nome final do arquivo, sem os diretórios internos do ZIP.
            destino = PASTA_EXTRAIDA / Path(arquivo.filename).name
      
            # Escrevo primeiro em um arquivo parcial.
            arquivo_parcial = destino.with_name(destino.name + ".part")
            # Inicio uma operação que pode falhar; a limpeza ou tratamento está nos blocos seguintes.
            try:
                # Abro o membro compactado para leitura e o parcial para escrita binária.
                with pacote.open(arquivo) as origem, arquivo_parcial.open("wb") as saida:
                    shutil.copyfileobj(origem, saida, length=1024 * 1024)
                # Comparo o tamanho extraído em bytes com o tamanho informado pelo ZIP.
                if arquivo_parcial.stat().st_size != arquivo.file_size:
                    raise ValueError(f"Extração incompleta: {destino.name}")
                # Publico o arquivo somente após a conferência de tamanho.
                arquivo_parcial.replace(destino)
            # Executo a limpeza mesmo se ocorrer uma exceção.
            finally:
                arquivo_parcial.unlink(missing_ok=True)
            print(f"Extraído: {destino.name}")
    # Retorno o caminho do CSV escolhido.
    return PASTA_EXTRAIDA / Path(tabela.filename).name
# Confiro estrutura e quantidade de linhas do CSV sem guardar toda a tabela em RAM.
def conferir_csv(caminho_csv):
    """Confere cabeçalho e número de registros sem carregar a tabela na memória."""
    # Tento UTF-8 com suporte à marca BOM no início do arquivo.
    codificacao = "utf-8-sig"
    # Inicio uma operação que pode falhar; a limpeza ou tratamento está nos blocos seguintes.
    try:
        with caminho_csv.open(encoding=codificacao) as arquivo:
            # Leio uma amostra de até 8192 caracteres para testar codificação e separador.
            amostra = arquivo.read(8192)
    except UnicodeDecodeError:
        # Se a amostra não decodificar em UTF-8, tento Latin-1.
        codificacao = "latin-1"
        with caminho_csv.open(encoding=codificacao) as arquivo:
            amostra = arquivo.read(8192)
    # O CSV do Inep costuma usar ponto e vírgula.
    # Escolho o separador pela frequência na amostra; é uma heurística.
    delimitador = ";" if amostra.count(";") > amostra.count(",") else ","
    # newline vazio permite ao módulo csv tratar as quebras de linha.
    with caminho_csv.open(encoding=codificacao, newline="") as arquivo:
        # Crio um leitor que separa as colunas pelo delimitador escolhido.
        leitor = csv.reader(arquivo, delimiter=delimitador)
        # Retiro o cabeçalho; se não houver linha, uso lista vazia.
        colunas = next(leitor, [])
        # Conto linhas não vazias uma a uma; não conto escolas distintas aqui.
        total_registros = sum(1 for linha in leitor if linha)
    # Exijo a coluna usada para total de matrículas.
    if "QT_MAT_BAS" not in colunas:
        raise ValueError("A tabela selecionada não possui a coluna QT_MAT_BAS.")
    print(f"Tabela: {caminho_csv.name}")
    print(f"Escolas/registros: {total_registros:,} | Colunas: {len(colunas)}")
    # Aviso se o nome divergir da versão usada como referência.
    if caminho_csv.name.casefold() != "tabela_matricula_2025_v2.csv":
        print("AVISO: nome diferente da Tabela_Matricula_2025_V2.csv usada pelo professor.")
    # Aviso se a quantidade de registros divergir; não interrompo a execução.
    if total_registros != TOTAL_ESCOLAS_REFERENCIA:
        print(f"AVISO: o professor utilizou {TOTAL_ESCOLAS_REFERENCIA:,} escolas. "
              "A equivalência da base não foi confirmada.")
    # Devolvo a contagem de linhas de dados, excluindo o cabeçalho.
    return total_registros
# Leio parágrafos e tabelas do Word na ordem em que aparecem.
def ler_elementos_docx(documento):
    """Percorre parágrafos e tabelas na mesma ordem em que aparecem no Word."""
    # Percorro os elementos XML filhos do corpo do documento.
    for elemento in documento.element.body.iterchildren():
        # qn resolve o nome XML qualificado de um parágrafo Word.
        if elemento.tag == qn("w:p"):
            # yield entrega o tipo e o texto de um elemento por vez.
            yield "paragrafo", Paragraph(elemento, documento).text.strip()
        # Identifico uma tabela pelo nome XML w:tbl.
        elif elemento.tag == qn("w:tbl"):
            # Transformo o elemento XML em objeto Table do python-docx.
            tabela = Table(elemento, documento)
            # Crio uma lista vazia para reunir as linhas textuais da tabela.
            linhas = []
            # Percorro as linhas da tabela do Word na ordem original.
            for linha in tabela.rows:
                # Limpo espaços das células e represento quebras internas com barras.
                celulas = [celula.text.strip().replace("\n", " / ") for celula in linha.cells]
                # Uno células com separador vertical para preservar a estrutura textual.
                linhas.append(" | ".join(celulas))
            # Entrego a tabela com uma linha de texto por linha original.
            yield "tabela", "\n".join(linhas)
# Converto o documento de questões e respostas em registros estruturados.
def converter_questoes_docx(caminho_docx):
    """Transforma as 50 perguntas e respostas em JSON, validando numeração e blocos."""
    # Confiro se o caminho aponta para um arquivo existente antes de abrir o Word.
    if not caminho_docx.is_file():
        raise FileNotFoundError(f"DOCX não encontrado: {caminho_docx}")
    # Inicializo o estado da leitura: seção, bloco e número ainda desconhecidos.
    # Ainda não identifiquei se estou lendo perguntas ou respostas.
    secao_atual = None
    # Ainda não identifiquei o bloco temático atual.
    bloco_atual = None
    # Limpo o número atual para não anexar texto à questão anterior.
    numero_atual = None
    # Uso dicionários indexados pelo número para associar perguntas e respostas.
    # Crio um dicionário para guardar perguntas pelo número.
    perguntas = {}
    # Crio outro dicionário para guardar respostas pelo mesmo número.
    respostas = {}
    # Abro o DOCX e percorro seus elementos na ordem original.
    for tipo, texto in ler_elementos_docx(Document(caminho_docx)):
        # Ignoro elementos vazios do Word.
        if not texto:
            # Passo ao próximo item do laço sem executar o restante desta iteração.
            continue
        # Reconheço o início da seção de perguntas e reinicio o estado.
        if tipo == "paragrafo" and "PARTE I" in texto and "QUESTÕES" in texto:
            secao_atual, bloco_atual, numero_atual = "perguntas", None, None
            # Passo ao próximo item do laço sem executar o restante desta iteração.
            continue
        # Reconheço o início da seção de respostas e reinicio o estado.
        if tipo == "paragrafo" and "PARTE II" in texto and "RESPOSTAS" in texto:
            secao_atual, bloco_atual, numero_atual = "respostas", None, None
            # Passo ao próximo item do laço sem executar o restante desta iteração.
            continue
        # Paro ao chegar ao título Fontes.
        if tipo == "paragrafo" and texto.casefold() == "fontes":
            # Encerro o laço neste ponto.
            break
        # Ignoro conteúdo anterior às seções reconhecidas.
        if secao_atual is None:
            # Passo ao próximo item do laço sem executar o restante desta iteração.
            continue
        # Procuro cabeçalhos de bloco apenas nos parágrafos.
        bloco_encontrado = PADRAO_BLOCO.fullmatch(texto) if tipo == "paragrafo" else None
        # Só extraio os grupos da expressão regular quando houve correspondência.
        if bloco_encontrado:
            # Converto o número capturado pela regex em inteiro.
            bloco_atual = int(bloco_encontrado.group(1))
            # Limpo o número atual para não anexar texto à questão anterior.
            numero_atual = None
            # Passo ao próximo item do laço sem executar o restante desta iteração.
            continue
        # Reconheço uma questão numerada apenas em parágrafos.
        numero_encontrado = PADRAO_QUESTAO.match(texto) if tipo == "paragrafo" else None
        # Escolho o dicionário correspondente à seção atual.
        itens = perguntas if secao_atual == "perguntas" else respostas
        # Se encontrei uma questão numerada, inicio um novo registro.
        if numero_encontrado:
            # Extraio o número e verifico duplicidade dentro da seção.
            numero_atual = int(numero_encontrado.group(1))
            # Verifico se o número já foi cadastrado nesta seção para evitar sobrescrita.
            if numero_atual in itens:
                raise ValueError(f"Questão repetida em {secao_atual}: {numero_atual}")
            # Guardo o texto e o bloco associados ao número.
            itens[numero_atual] = {
                "texto": numero_encontrado.group(2).strip(), "bloco": bloco_atual
            }
        # Acrescento conteúdo de continuação à questão atual.
        elif numero_atual is not None:
    
            # Uso quebra de linha para tabelas e espaço para parágrafos.
            separador = "\n" if tipo == "tabela" else " "
            # Acrescento o texto complementar ao registro existente sem apagar o conteúdo anterior.
            itens[numero_atual]["texto"] += separador + texto
    # Crio o conjunto de números esperados de 1 a 50.
    numeros_esperados = set(range(1, TOTAL_QUESTOES + 1))
    # Exijo exatamente os mesmos 50 números nas perguntas e respostas.
    if set(perguntas) != numeros_esperados or set(respostas) != numeros_esperados:
        raise ValueError("DOCX incompleto: não foram encontradas as 50 perguntas e respostas. "
                         f"Perguntas: {sorted(perguntas)}; respostas: {sorted(respostas)}")

    # Confiro se cada questão possui uma lista não vazia de consultas textuais.
    if set(CONSULTAS_CENSO) != numeros_esperados or any(
        not isinstance(lista, list) or not lista or not all(isinstance(c, str) and c.strip() for c in lista)
        for lista in CONSULTAS_CENSO.values()
    ):
        raise ValueError("Consultas do Censo incompletas: são necessárias as 50 listas de consultas.")
    # Confiro se cada questão possui um raciocínio textual não vazio.
    if set(RACIOCINIOS_CENSO) != numeros_esperados or any(
        not isinstance(texto, str) or not texto.strip()
        for texto in RACIOCINIOS_CENSO.values()
    ):
        raise ValueError("Raciocínios do Censo incompletos: são necessárias as 50 resoluções.")

    # Monto a lista final em ordem numérica.
    # Crio a lista que receberá os 50 registros finais.
    questoes = []
    # Percorro de 1 a 50; o limite final do range não é incluído.
    for numero in range(1, TOTAL_QUESTOES + 1):
        # Recupero a pergunta pela chave numérica.
        pergunta = perguntas[numero]
        # Recupero o gabarito pela mesma chave, mantendo a associação correta.
        resposta = respostas[numero]
        # Exijo que pergunta e resposta pertençam ao mesmo bloco.
        if pergunta["bloco"] is None or pergunta["bloco"] != resposta["bloco"]:
            raise ValueError(f"Bloco ausente ou divergente na questão {numero}")
        # Crio um registro com ID, pergunta, gabarito, raciocínio e consultas.
        questoes.append({
            # Gero um identificador com dois dígitos, por exemplo censo_2025_01.
            "id": f"censo_2025_{numero:02d}",
            # Preservo o enunciado extraído do Word.
            "pergunta": pergunta["texto"],
            # Guardo o gabarito para avaliação posterior; este script não monta o prompt.
            "resposta_esperada": resposta["texto"],
            # Associo a resolução que elaborei para as demonstrações CoT.
            "raciocinio": RACIOCINIOS_CENSO[numero],
            # Associo as instruções de consulta; ainda não executo SQL aqui.
            "consultas_sql": CONSULTAS_CENSO[numero],
        })
    # Retorno os metadados e a lista de questões.
    return {
        "dataset_info": {
            "nome": "Censo Escolar 2025 — 50 questões do professor",
            # Registro a quantidade efetiva de questões montadas.
            "total": len(questoes),
        },
        "questoes": questoes,
    }
# Coordeno a preparação completa do Censo.
def executar():
    """Coordena download, extração, validação e conversão, preservando o ZIP."""
    # Crio o interpretador de opções do terminal.
    argumentos = argparse.ArgumentParser(description=__doc__)
    # Permito indicar outro DOCX; Path converte o argumento em caminho.
    argumentos.add_argument(
        "--docx",
        type=Path,
        default=ARQUIVO_DOCX_PADRAO,
        help="Caminho do DOCX com as 50 questões (opcional).",
    )
    # Permito substituir a URL padrão pelo terminal.
    argumentos.add_argument("--url", default=URL_CENSO, help="URL do ZIP oficial do Inep")
    # store_true ativa a opção quando a flag é informada.
    argumentos.add_argument("--sem-download", action="store_true",
                            help="Usa ZIP já existente, sem baixar novamente")
    # Leio os argumentos fornecidos pelo usuário.
    opcoes = argumentos.parse_args()
   
    # Verifico o DOCX antes de iniciar o download.
    if not opcoes.docx.is_file():
        raise FileNotFoundError(f"DOCX não encontrado: {opcoes.docx}")
    # Baixo somente se a opção sem-download não foi ativada.
    if not opcoes.sem_download:
        baixar_zip(opcoes.url)
    # Exijo um ZIP existente e reconhecido mesmo no modo sem download.
    if not ARQUIVO_ZIP.is_file() or not zipfile.is_zipfile(ARQUIVO_ZIP):
        raise FileNotFoundError(f"ZIP não encontrado ou inválido: {ARQUIVO_ZIP}")
    # Extraio os arquivos necessários.
    caminho_csv = extrair_arquivos()
    # Confiro a tabela selecionada.
    conferir_csv(caminho_csv)
    # Converto as questões e associo as resoluções e consultas.
    dados_questoes = converter_questoes_docx(opcoes.docx)
    # Gravo o JSON final.
    salvar_json(ARQUIVO_QUESTOES, dados_questoes)
    print(f"50 questões salvas em: {ARQUIVO_QUESTOES}")
  
    print(f"ZIP original preservado em: {ARQUIVO_ZIP}")

if __name__ == "__main__":
    executar()
