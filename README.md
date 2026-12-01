# Plano B POD — Motor de leitura de comprovantes

## 1. O que este primeiro bloco faz

- Abre imagens JPG, JPEG e PNG e valida se não estão corrompidas.
- Abre PDFs e tenta extrair texto selecionável diretamente.
- Considera o PDF escaneado quando praticamente não há texto extraível.
- Renderiza cada página de um PDF escaneado em PNG para o OCR do próximo bloco.
- Calcula SHA-256 para permitir reconhecer arquivos idênticos.
- Inclui testes automatizados para os cenários principais.

> Neste bloco ainda não existe OCR, extração dos campos do comprovante, classificação de ocorrência nem gravação no Excel.

## 2. Criar o ambiente virtual (Windows / PowerShell)

Abra o terminal do VS Code na pasta `05. Plano B POD` e execute:

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Se o PowerShell bloquear a ativação, execute uma vez no terminal atual:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
```

Depois tente novamente:

```powershell
.\.venv\Scripts\Activate.ps1
```

No VS Code, selecione o interpretador `.venv` em `Python: Select Interpreter`.

## 3. Executar o motor

Coloque cópias de documentos de teste na pasta `input/` e execute:

```powershell
python app.py
```

As páginas renderizadas de PDFs escaneados serão salvas em `output/rendered/`.

## 4. Executar os testes

```powershell
python -m pytest -v
```

## 5. O que cada arquivo faz

- `app.py`: ponto de entrada; percorre os documentos de `input/` e mostra o resultado da leitura.
- `config.py`: concentra caminhos e parâmetros básicos.
- `services/document_reader.py`: valida, identifica e lê os formatos; extrai texto de PDFs digitais e renderiza PDFs escaneados.
- `tests/test_document_reader.py`: verifica imagens, PDFs, arquivos inválidos e hash.
- `requirements.txt`: bibliotecas necessárias para este bloco.
- `input/`: documentos de entrada.
- `output/`: arquivos gerados pelo processamento.
- `logs/`: reservada para logs futuros.
- `models/`, `repositories/` e `api/`: serão preenchidas nos próximos blocos.

## 6. Sobre duplicidade

O hash SHA-256 identifica conteúdo idêntico, mesmo quando os arquivos têm nomes diferentes. Por enquanto o motor calcula e retorna o hash; o controle persistente de documentos já processados será implementado com o repositório/SQLite em um próximo bloco.
