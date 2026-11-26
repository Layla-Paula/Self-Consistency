# Avaliação da Técnica Self-Consistency em Modelos de Linguagem Compactos para Tarefas de Raciocínio em Português

Repositório do Trabalho de Conclusão de Curso (TCC) de Engenharia de Software do UniAcademia – Centro Universitário, desenvolvido em 2026.

Autora: Layla de Paula Silva
Orientador: Evaldo de Oliveira da Silva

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
│   ├── agente_censo.py
│   ├── consulta_censo.py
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
│   └── metricas/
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
python -m pip install requests tqdm psutil datasets deep-translator argostranslate python-docx openpyxl matplotlib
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

Os scripts baixam os conjuntos, traduzem o GSM8K e o AQuA-RAT para o português e geram um JSON final para cada conjunto. Os microdados do Censo são baixados do INEP e preparados com o dicionário de variáveis.

```bash
python baixar_e_traduzir_gsm8k.py
python baixar_e_traduzir_aqua_rat_argos.py
python baixar_preparar_censo.py
python gerar_dicionario.py
```

Os arquivos finais ficam em `dados/`, nos caminhos definidos em `codigo/utils.py`:

```
dados/gsm8k/final/gsm8k_ptbr.json
dados/aqua_rat/final/aqua_rat_ptbr_argos.json
dados/censo_escolar/final/censo_escolar_2025.json
```

Os dados não são versionados no repositório.

### 3. Ingestão dos dados no modelo local

Os JSONs são lidos e as questões são enviadas ao Llama 3.2 3B pela API local do Ollama (`http://localhost:11434/api/generate`). Os parâmetros fixos do modelo ficam em `codigo/utils.py`: `num_ctx` 8192, `top_k` 40, `top_p` 0,9 e semente 42.

Os exemplos do *prompt* vêm sempre da partição de treino, e a questão avaliada nunca é enviada com o gabarito. No Censo, os exemplos usados nas demonstrações saem do cálculo da acurácia.

### 4. Execução das técnicas

Cada técnica roda os três conjuntos em sequência. Se um conjunto falha, os outros continuam e os que terminaram já ficam salvos.

```bash
python -m codigo.few_shot.executar_few_shot
python -m codigo.chain_of_thought.executar_cot
python -m codigo.self_consistency.executar_self_consistency
```

Os parâmetros ficam como constantes no início de cada script e em `codigo/protocolo_experimentos.py`:

| Parâmetro | Onde | Valores usados no trabalho |
|---|---|---|
| `TEMPERATURE` | cada `executar_*.py` | 0 no Few-Shot e no CoT. 0,3, 0,5 e 0,7 na SC |
| `NUM_PREDICT` | cada `executar_*.py` | 1.200 e 2.400 tokens por resposta |
| `N_AMOSTRAS` | `executar_self_consistency.py` | 5 respostas por questão na SC |
| `LIMITES_PADRAO` | `protocolo_experimentos.py` | Quantidade de questões por conjunto (`None` usa todas) |
| `N_EXEMPLOS_PADRAO` | `protocolo_experimentos.py` | 10 exemplos no GSM8K e no AQuA-RAT, 6 no Censo |
| `SEMENTE_EXEMPLOS` | `protocolo_experimentos.py` | 42 |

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

A acurácia do Censo só é calculada depois que todas as pendências são revisadas.

### 7. Registro dos resultados

Cada execução salva um JSON em:

```
resultados/<tecnica>/<conjunto>/limite_<N>_exemplos_<K>/<tecnica>_<conjunto>_<data_hora>.json
```

O arquivo guarda as respostas, a acurácia, os tokens usados e o ambiente em que rodou. Durante a execução também é gravado um arquivo `.progresso.json`, que permite retomar uma execução interrompida.

Falhas técnicas (por exemplo, o Ollama sem resposta) não são respostas erradas. Para refazer só as questões com falha da SC, sem sobrescrever o arquivo original:

```bash
python recuperar_falhas.py resultados/self_consistency             # lista as falhas, sem consultar o Ollama
python recuperar_falhas.py resultados/self_consistency --executar  # refaz as falhas e grava _recuperacao.json
```

### 8. Análise dos resultados

Os comandos abaixo só leem os JSONs de resultados. Não executam o Ollama e não alteram nenhum resultado.

```bash
python -m codigo.avaliacao.comparar_configuracoes --revisor layla
python -m codigo.avaliacao.comparar_configuracoes --recortar 200 --exemplos 10 --revisor layla
python -m codigo.avaliacao.relatorio_tcc
```

O relatório traz o resumo por configuração, os tokens por técnica e as comparações entre técnicas nas mesmas questões, feitas com o **teste de McNemar exato**. Não foi aplicada correção para comparações múltiplas (Bonferroni ou Holm). Os gráficos (`.png`) e a planilha (`tabelas.xlsx`) ficam em `resultados/metricas/graficos_e_tabelas/`.

Teste exploratório, fora do método principal: `codigo/avaliacao/usc_censo.py` aplica às gerações já salvas da SC no Censo um juiz inspirado na Universal Self-Consistency (Chen et al., 2023).

## Testes

Os testes não precisam do Ollama (o modelo é substituído por versões falsas):

```bash
python -m unittest discover -s testes -t .
```

## Autoria

Layla Paula, com orientação do Prof. Evaldo de Oliveira da Silva, UniAcademia – Centro Universitário (Juiz de Fora, MG).

O uso de inteligência artificial no trabalho está declarado no artigo.