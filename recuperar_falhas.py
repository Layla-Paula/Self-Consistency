"""Recupera falhas técnicas da SC ou reavalia respostas salvas do Censo.

"""

# Utilizo argparse para interpretar os argumentos do terminal.
import argparse
# Reutilizo o mecanismo de recuperação implementado no executor da SC.
from codigo.self_consistency.executar_self_consistency import recuperar


# INTERFACE DE LINHA DE COMANDO

# Executo esta interface somente quando o arquivo é chamado diretamente.
if __name__ == '__main__':
    # Aproveito a primeira linha da documentação como descrição do comando.
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    # Exijo um caminho posicional: pasta ou arquivo de execução.
    p.add_argument('caminho', help='pasta (recursiva) ou arquivo .json de uma execução')
    # Uso store_true para ativar a opção quando ela aparece no terminal.
    p.add_argument('--simular', action='store_true', help='só mostra o que seria recuperado')
    # Converto o argumento em inteiro; por padrão permito três rodadas de recuperação em lote.
    p.add_argument('--rodadas', type=int, default=3)
    # Permito incluir execuções inteiramente malsucedidas na recuperação em lote.
    p.add_argument('--incluir-totais', action='store_true',
                   help='também refaz execuções em que TODAS as questões falharam')
    # Seleciono o mecanismo de reavaliação do Censo em vez da recuperação da SC.
    p.add_argument('--avaliador', action='store_true',
                   help='Censo CoT/Few-shot: reavalia falhas do avaliador sem gerar novamente as respostas')
    # Reúno os valores interpretados em um objeto Namespace.
    a = p.parse_args()

    # ------------------------------------------------------------
    # Reavaliação das respostas armazenadas do Censo
    # ------------------------------------------------------------
    if a.avaliador:
        # Importo a função específica apenas quando escolho este modo.
        from codigo.avaliacao.reavaliar_censo import reavaliar_pasta
        # Encaminho o caminho e a opção de simulação; o juiz pode consultar o Ollama.
        reavaliar_pasta(a.caminho, simular=a.simular)
        # Encerro com sucesso se a função retornar normalmente, evitando executar também a SC.
        raise SystemExit(0)

    # ------------------------------------------------------------
    # Recuperação das falhas técnicas da Self-Consistency
    # ------------------------------------------------------------
    # Agrupo as opções de recuperação em um dicionário de argumentos nomeados.
    opcoes = dict(simular=a.simular, rodadas=a.rodadas, incluir_totais=a.incluir_totais)
    # Uso Path para distinguir uma pasta existente de outros caminhos.
    from pathlib import Path
    # Expando as opções com ** somente para pastas. Para arquivos envio um dicionário vazio.
    # Atenção: nesse comportamento original, --simular não é encaminhado para um arquivo individual.
    recuperar(a.caminho, **(opcoes if Path(a.caminho).is_dir() else {}))
