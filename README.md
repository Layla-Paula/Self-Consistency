# Avaliação da Técnica Self-Consistency em Modelos de Linguagem Compactos para Tarefas de Raciocínio em Português

Repositório do Trabalho de Conclusão de Curso (TCC) de Engenharia de Software do UniAcademia – Centro Universitário, desenvolvido em 2026.

**Autora:** Layla de Paula Silva<br>
**Orientador:** Evaldo de Oliveira da Silva

O trabalho compara três técnicas de *prompting* no modelo **Llama 3.2 3B**, executado localmente com o [Ollama](https://ollama.com):

- **Few-Shot**: exemplos com pergunta e resposta, sem raciocínio.
- **Chain-of-Thought (CoT)**: exemplos com o raciocínio passo a passo.
- **Self-Consistency (SC)**: várias respostas por questão (com temperatura maior que zero) e escolha da resposta mais frequente por votação.

A pergunta central é se o ganho de acurácia da SC compensa o custo de gerar várias respostas por questão.

## Estrutura do projeto

```
Self-Consistency/
├── codigo/
│   ├── few_shot/
│   ├── chain_of_thought/
│   ├── self_consistency/
│   │   ├── executar_self_consistency.py
│   │   ├── experimentos.py
│   │   ├── prompts.py
│   │   └── votacao.py
│   ├── avaliacao/
│   ├── preparacao/
│   ├── agente_censo.py
│   ├── ambiente.py
│   ├── revisao_humana.py
│   ├── consulta_censo.py
│   ├── gerar_dicionario.py
│   ├── protocolo_experimentos.py
│   ├── monitor_ollama.py
│   ├── analisar_resultados.py
│   └── utils.py
├── dados/
│   ├── gsm8k/
│   ├── aqua_rat/
│   └── censo_escolar/
├── resultados/
│   ├── few_shot/
│   ├── chain_of_thought/
│   ├── self_consistency/
│   ├── metricas/
│   └── usc_exploratorio/
├── testes/
├── recuperar_falhas.py
├── requirements.txt
└── README.md
```

## Instalação

1. Obtenha o projeto:

```bash
git clone https://github.com/Layla-Paula/Self-Consistency.git
cd Self-Consistency
```

2. Crie o ambiente Python e instale as bibliotecas. Exemplo para Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

No Linux ou no macOS, ative o ambiente com `source .venv/bin/activate`.

3. Instale o [Ollama](https://ollama.com) e baixe o modelo:

```bash
ollama pull llama3.2:3b
ollama list
```

Mantenha o Ollama em execução durante os experimentos. Se necessário, inicie-o com `ollama serve` em outro terminal.

## Como executar

Todos os comandos partem da raiz do projeto.

### 1. Seleção dos conjuntos de dados

| Conjunto | Tipo | Origem |
|---|---|---|
| GSM8K | Problemas matemáticos, resposta numérica | [openai/gsm8k](https://huggingface.co/datasets/openai/gsm8k) (Hugging Face) |
| AQuA-RAT | Problemas matemáticos, múltipla escolha (A a E) | [deepmind/aqua_rat](https://huggingface.co/datasets/deepmind/aqua_rat) (Hugging Face) |
| Censo Escolar 2025 | 50 questões elaboradas pelo orientador, respondidas com consulta SQL aos microdados | [Microdados do Censo Escolar 2025](https://download.inep.gov.br/dados_abertos/microdados_censo_escolar_2025_.zip) (INEP) |

### 2. Preparação dos dados e conversão em JSON

Os scripts de `codigo/preparacao/` baixam os conjuntos, traduzem o GSM8K e o AQuA-RAT para o português com o Argos Translate (tradução local, sem internet depois de baixar o modelo de tradução) e geram um JSON final para cada conjunto. Os microdados do Censo são baixados do INEP e preparados com o dicionário de variáveis.

```bash
python -m codigo.preparacao.baixar_e_traduzir_gsm8k_argos
python -m codigo.preparacao.baixar_e_traduzir_aqua_rat_argos
python -m codigo.preparacao.baixar_preparar_censo
python -m codigo.gerar_dicionario
```

O `baixar_preparar_censo` lê as 50 questões do arquivo `dados/censo_escolar/originais/Censo_Escolar_2025_50_Questoes.docx`. Para usar outro arquivo, passe `--docx CAMINHO`. Se o ZIP do INEP já estiver na pasta, use `--sem-download`.

Os arquivos finais ficam em `dados/`, nos caminhos definidos em `codigo/utils.py`:

```
dados/gsm8k/final/gsm8k_ptbr.json
dados/aqua_rat/final/aqua_rat_ptbr_argos.json
dados/censo_escolar/final/censo_escolar_2025.json
```

Os dados estão versionados no repositório (originais, JSONs finais, revisões do AQuA-RAT, microdados do Censo e o cache SQL). Por isso, não é preciso refazer a preparação para reproduzir os experimentos. Os scripts acima servem para gerar os arquivos de novo.

### 3. Ingestão dos dados no modelo local

Os JSONs são lidos e as questões são enviadas ao Llama 3.2 3B pela API local do Ollama (`http://localhost:11434/api/generate`). Os parâmetros fixos do modelo ficam em `codigo/utils.py`: `num_ctx` 8192, `top_k` 40, `top_p` 0,9 e semente 42.

Os exemplos utilizados nos *prompts* são selecionados a partir dos respectivos conjuntos de dados e excluídos das questões utilizadas na avaliação. A questão avaliada é enviada ao modelo sem o gabarito, que é utilizado posteriormente para verificar se a resposta está correta.

### 4. Execução das técnicas

Cada técnica roda os três conjuntos em sequência. Se um conjunto falha, os outros continuam e os que terminaram já ficam salvos.

```bash
python -m codigo.few_shot.executar_few_shot
python -m codigo.chain_of_thought.executar_cot
python -m codigo.self_consistency.executar_self_consistency
```

Os parâmetros ficam como constantes no início de cada script (`TEMPERATURE`, `NUM_PREDICT` e, na SC, `N_AMOSTRAS`) e em `codigo/protocolo_experimentos.py` (`LIMITES_PADRAO`, `N_EXEMPLOS_PADRAO` e `SEMENTE_EXEMPLOS`). Para rodar outra configuração, altere as constantes e execute de novo.

| Parâmetro | Experimento principal | Testes complementares |
|---|---|---|
| Modelo | Llama 3.2 3B | Mesmo modelo |
| `temperature`, Few-Shot e CoT | 0 | - |
| `temperature`, SC | 0,7 | 0,3 e 0,5 |
| `num_predict` | 1.200 e 2.400 | - |
| `num_ctx` | 8.192 | - |
| Amostras da SC | 5 | 3 |
| Exemplos, GSM8K e AQuA-RAT | 10 | 100 |
| Exemplos, Censo Escolar | 6 | 12 |
| Questões, GSM8K e AQuA-RAT | 200 | Outros recortes |
| Questões, Censo Escolar | 44 | 38, com 12 exemplos |
| Semente | 42 | - |

### 5. Extração da resposta final

- **GSM8K**: o número da linha `Resposta final` (ou `Resposta`) é extraído e normalizado.
- **AQuA-RAT**: extrai-se a letra da alternativa, de A a E.
- **Censo Escolar**: o modelo consulta os microdados por SQL (até 5 consultas por questão) e a resposta é extraída ao final.

Na **Self-Consistency**, as respostas extraídas das amostras passam pela votação (`codigo/self_consistency/votacao.py`):

- Vence a resposta mais frequente entre as respostas válidas.
- Respostas vazias são ignoradas.
- Em caso de empate, vale a resposta gerada primeiro entre as empatadas.
- No Censo, números são normalizados e textos são comparados sem diferenças de maiúsculas, acentos e espaços.

### 6. Comparação com o gabarito

- GSM8K e AQuA-RAT são corrigidos automaticamente, comparando a resposta extraída com o gabarito.
- No Censo, as regras objetivas corrigem o que for possível. O restante fica pendente para revisão humana:

```bash
python -m codigo.revisao_humana pendentes ARQUIVO.json
python -m codigo.revisao_humana revisar   ARQUIVO.json --revisor layla
python -m codigo.revisao_humana kappa     ARQUIVO.json layla prof
```

Nos experimentos principais do Censo Escolar, a acurácia definitiva só é calculada após a revisão de todas as respostas pendentes. No teste exploratório do juiz de consenso, os resultados com avaliações pendentes são identificados como provisórios.

### 7. Registro dos resultados

Cada execução salva um JSON em:

```
resultados/<tecnica>/<conjunto>/limite_<N>_exemplos_<K>/<tecnica>_<conjunto>_<data_hora>.json
```

O arquivo guarda as respostas, a acurácia, os tokens usados e o ambiente em que rodou. Durante a execução também é gravado um arquivo `.progresso.json`, que permite retomar uma execução interrompida.

Falhas técnicas (por exemplo, o Ollama sem resposta) não são respostas erradas. Para refazer só as questões com falha da SC, sem sobrescrever o arquivo original:

```bash
python recuperar_falhas.py resultados/self_consistency --simular   # lista as falhas, sem consultar o Ollama
python recuperar_falhas.py resultados/self_consistency             # refaz as falhas e grava _recuperacao.json
```

### 8. Análise dos resultados

Os comandos abaixo utilizam os JSONs dos experimentos já realizados para gerar análises e relatórios, sem consultar o Ollama ou modificar os arquivos originais das execuções.

```bash
python -m codigo.avaliacao.comparar_configuracoes --revisor layla
python -m codigo.avaliacao.comparar_configuracoes --recortar 200 --exemplos 10 --revisor layla
python -m codigo.avaliacao.relatorio_tcc
```

O relatório traz o resumo por configuração, os tokens por técnica e as comparações entre técnicas nas mesmas questões, feitas com o **teste de McNemar exato**. Não foi aplicada correção para comparações múltiplas (Bonferroni ou Holm). Os gráficos (`.png`) e a planilha (`tabelas.xlsx`) ficam em `resultados/metricas/graficos_e_tabelas/`.

Teste exploratório, fora do método principal: `codigo/avaliacao/usc_censo.py` aplica às gerações já salvas da SC no Censo um juiz inspirado na Universal Self-Consistency (Chen et al., 2023).

## Resultados principais

A tabela apresenta a acurácia agregada das três técnicas nas configurações do experimento principal.

| Conjunto | Limite de tokens | Few-Shot | CoT | SC |
|---|---|---|---|---|
| GSM8K | 1.200 | 10,3% | 63,1% | 71,3% |
| GSM8K | 2.400 | 10,0% | 63,2% | 72,5% |
| AQuA-RAT | 1.200 | 31,5% | 38,2% | 47,5% |
| AQuA-RAT | 2.400 | 31,0% | 41,5% | 44,5% |
| Censo Escolar | 1.200 | 17,0% | 13,6% | 10,2% |
| Censo Escolar | 2.400 | 21,6% | 13,6% | 6,8% |

Os resultados indicam que a Self-Consistency pode melhorar a acurácia em tarefas de raciocínio matemático, especialmente no GSM8K, mas apresenta um custo computacional superior (de 4,8 a 6,8 vezes os tokens da CoT por questão). No Censo Escolar, a técnica não apresentou ganhos de acurácia nas configurações principais.

Dessa forma, o custo-benefício da Self-Consistency depende do tipo de tarefa e dos recursos computacionais disponíveis.

## Referências científicas

- Brown et al. (2020). [Language Models are Few-Shot Learners](https://arxiv.org/abs/2005.14165).
- Wei et al. (2022). [Chain-of-Thought Prompting Elicits Reasoning in Large Language Models](https://arxiv.org/abs/2201.11903).
- Wang et al. (2022). [Self-Consistency Improves Chain of Thought Reasoning in Language Models](https://arxiv.org/abs/2203.11171).
- Chen et al. (2023). [Universal Self-Consistency for Large Language Model Generation](https://arxiv.org/abs/2311.17311).

## Testes

Os testes não precisam do Ollama (o modelo é substituído por versões falsas):

```bash
python -m unittest discover -s testes -t .
```

## Autoria

Layla de Paula Silva, com orientação do Prof. Evaldo de Oliveira da Silva, UniAcademia – Centro Universitário (Juiz de Fora, MG).

O uso de inteligência artificial no trabalho está declarado no artigo.