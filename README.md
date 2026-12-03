# Kalipso skill and MCP

Skill para Codex e servidor MCP para desenvolver e testar projetos Kalipso.
Inclui ferramentas de texto/SQLite, testes Android, cenários de leitura de
códigos e scripts para criar um laboratório Android local.

## Instalação

Requisitos: Windows, Python 3.12+ e Kalipso Designer para editar ou compilar
projetos binários. Execute na raiz deste repositório:

```powershell
python -m venv tools/kalipso-mcp/.venv
$python = (Resolve-Path tools/kalipso-mcp/.venv/Scripts/python.exe).Path
& $python -m pip install -r tools/kalipso-mcp/requirements.txt
& $python -m unittest discover -s tools/kalipso-mcp -p 'test_*.py'
$server = (Resolve-Path tools/kalipso-mcp/server.py).Path
codex mcp add kalipso-project `
  --env KALIPSO_PROJECT_ROOT=C:/Projects/LogisticaPDT `
  -- $python $server
```

Substitua `C:/Projects/LogisticaPDT` pelo projeto que pretende controlar.
Sem `KALIPSO_PROJECT_ROOT`, o servidor usa a raiz deste repositório.
Copie `skills/kalipso-project`, incluindo `references`, para a pasta
`skills` do seu Codex home. Reinicie a ligação MCP após a instalação.

## Laboratório Android

```powershell
& $python tools/kalipso-mcp/setup_emulator.py --api 30
& $python tools/kalipso-mcp/build_probe.py
```

Os scripts descarregam as ferramentas e criam `tools/android-lab`.
O emulador requer vários GB de disco e um hipervisor funcional.
Downloads, dispositivos virtuais, chaves de teste, APKs gerados e registos
ficam locais e excluídos do Git. O leitor físico exige testes no terminal.

## Conteúdo e limites

- [Ferramentas e configuração](tools/kalipso-mcp/README.md).
- [Skill](skills/kalipso-project/SKILL.md).
- [Testes Android](skills/kalipso-project/references/testing.md).
- [Verificação histórica](tools/kalipso-mcp/VERIFICATION.md).

Os cenários LogisticaPDT e os resultados históricos são exemplos específicos
desse projeto; não comprovam o funcionamento de outra aplicação.
Este repositório não inclui o projeto comercial, bases de dados, licenças,
APKs da aplicação, backups ou capturas dos dispositivos.
Edições de formulários e builds Kalipso continuam a exigir o Designer.
