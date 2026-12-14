#!/usr/bin/env bash
# Executa os testes do projeto (pytest) a partir da raiz, de qualquer pasta.
#
# Uso:
#   scripts/testar.sh                       # todos os testes
#   scripts/testar.sh tests/test_esquema.py # só um arquivo
#   scripts/testar.sh -k uma_ativa          # só testes com esse nome
#   scripts/testar.sh -x                    # para no primeiro erro
#
# Qualquer argumento é repassado direto ao pytest.

set -euo pipefail

# scripts/testar.sh -> raiz do projeto (uma pasta acima)
RAIZ="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$RAIZ"

# Ativa o venv do projeto, se ainda não estiver ativo
if [[ -z "${VIRTUAL_ENV:-}" ]]; then
    if [[ -f "venv/bin/activate" ]]; then
        # shellcheck disable=SC1091
        source venv/bin/activate
    else
        echo "ERRO: venv não encontrado em $RAIZ/venv." >&2
        echo "Crie com: python3 -m venv venv && pip install -r requirements.txt" >&2
        exit 1
    fi
fi

if ! python -c "import pytest" 2>/dev/null; then
    echo "ERRO: pytest não instalado. Rode: pip install pytest" >&2
    exit 1
fi

if [[ ! -f ".env" ]]; then
    echo "AVISO: .env não encontrado; serão usados os valores-padrão do config.py." >&2
    echo "       (copie .env.example para .env se quiser configurar)" >&2
fi

echo ">> Raiz:   $RAIZ"
echo ">> Python: $(python --version) | SQLite: $(python -c 'import sqlite3; print(sqlite3.sqlite_version)')"
echo

# Sem argumentos, roda tudo em modo detalhado; com argumentos, repassa ao pytest
if [[ $# -eq 0 ]]; then
    exec python -m pytest tests/ -v
else
    exec python -m pytest "$@"
fi