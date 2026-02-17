# HydroMiss 2.0 – Deploy no Streamlit Cloud

Pasta para publicar o **HydroMiss 2.0** (preenchimento de falhas em precipitação) no [Streamlit Cloud](https://share.streamlit.io).

## Arquivos

| Arquivo | Descrição |
|--------|------------|
| `hydromiss2_0.py` | App principal (defina como **Main file path** no Cloud) |

## Deploy

1. Crie um repositório no GitHub e envie o **conteúdo** desta pasta.
2. No [share.streamlit.io](https://share.streamlit.io): **New app** → repositório → **Main file path:** `hydromiss2_0.py`.
3. Use Python 3.9 ou superior.

## Execução local

```bash
pip install -r requirements.txt
streamlit run hydromiss2_0.py
```
