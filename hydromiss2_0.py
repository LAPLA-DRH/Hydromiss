#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
HydroMiss 2.0 - Sistema de Preenchimento de Falhas em Precipitação
Versão com processamento em massa de múltiplas estações

Funcionalidades:
- Upload múltiplo de estações de precipitação
- Processamento em lote (batch processing)
- Tratamento automático de dados em massa
- Relatórios consolidados
"""

import streamlit as st
import pandas as pd
import numpy as np
import plotly.express as px
import plotly.graph_objects as go
from datetime import datetime
import io
import re
from typing import Dict, List, Optional, Tuple
from pathlib import Path
import os
import zipfile

# Configuração da página
st.set_page_config(
    page_title="HydroMiss 2.0 - Processamento em Massa",
    page_icon="🌊",
    layout="wide",
    initial_sidebar_state="expanded"
)

# CSS customizado
st.markdown("""
<style>
    .main-header {
        font-size: 2.5rem;
        color: #1f77b4;
        text-align: center;
        margin-bottom: 2rem;
    }
    .station-card {
        background-color: #f0f2f6;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #1f77b4;
        margin-bottom: 1rem;
    }
    .metric-card {
        background-color: #f0f2f6;
        padding: 1rem;
        border-radius: 0.5rem;
        border-left: 4px solid #1f77b4;
    }
</style>
""", unsafe_allow_html=True)

# ============================================================================
# FUNÇÕES DE CARREGAMENTO E PROCESSAMENTO
# ============================================================================

def extrair_id_estacao(nome_arquivo: str) -> str:
    """Extrai ID da estação do nome do arquivo."""
    match = re.search(r"(\d{4,8})", nome_arquivo)
    if match:
        return match.group(1).zfill(8)
    base = re.sub(r"[^0-9a-zA-Z]", "", nome_arquivo.split(".")[0])
    if base.isdigit():
        return base.zfill(8)
    return base[:8].upper()


def load_data(uploaded_file) -> Optional[pd.DataFrame]:
    """Carrega dados de precipitação de um arquivo."""
    try:
        uploaded_file.seek(0)
        df = None
        
        if uploaded_file.name.endswith('.csv'):
            try:
                df = pd.read_csv(uploaded_file, encoding='utf-8')
            except:
                try:
                    df = pd.read_csv(uploaded_file, encoding='latin-1', sep=';')
                except:
                    df = pd.read_csv(uploaded_file, encoding='utf-8', sep='\t')
        elif uploaded_file.name.endswith('.xlsx'):
            df = pd.read_excel(uploaded_file)
        elif uploaded_file.name.endswith('.txt'):
            # Para arquivos TXT, assumir formato padrão: DIA,MES,ANO,VALOR (sem cabeçalho)
            uploaded_file.seek(0)
            content = uploaded_file.read().decode('utf-8', errors='ignore')
            uploaded_file.seek(0)
            lines = content.strip().split('\n')
            
            # Tentar diferentes separadores
            separadores = [',', r'\s+', ';', '\t']
            
            for sep in separadores:
                try:
                    uploaded_file.seek(0)
                    df_tentativa = pd.read_csv(
                        uploaded_file,
                        sep=sep,
                        encoding='utf-8',
                        header=None,
                        engine='python'
                    )
                    if df_tentativa.shape[1] >= 4:
                        df = df_tentativa
                        break
                except Exception:
                    continue
            
            # Parsing manual se necessário
            if df is None or (df.shape[1] < 4 and len(lines) > 0):
                data_rows = []
                for line in lines:
                    if not line.strip():
                        continue
                    # Tentar diferentes separadores
                    parts = None
                    for sep_char in [',', ';', '\t']:
                        if sep_char in line:
                            parts = [p.strip() for p in line.split(sep_char) if p.strip()]
                            if len(parts) >= 4:
                                break
                    
                    # Se não encontrou separador, tentar espaços
                    if parts is None or len(parts) < 4:
                        parts = [p for p in re.split(r'\s+', line.strip()) if p]
                    
                    if len(parts) >= 4:
                        try:
                            dia = int(float(parts[0]))  # Converter para float primeiro para lidar com "1.0"
                            mes = int(float(parts[1]))
                            ano = int(float(parts[2]))
                            # Tentar converter precipitação
                            precip_str = parts[3].replace(',', '.')
                            precip = float(precip_str) if precip_str else np.nan
                            data_rows.append([dia, mes, ano, precip])
                        except (ValueError, IndexError):
                            continue
                
                if data_rows:
                    df = pd.DataFrame(data_rows, columns=['dia', 'mes', 'ano', 'precipitacao'])
        
        if df is None or df.empty:
            return None
        
        # Normalizar colunas
        # Se são colunas numéricas (sem cabeçalho), assumir formato padrão DIA,MES,ANO,VALOR
        try:
            # Tentar verificar se primeira coluna é numérica (índice 0, 1, 2, 3...)
            primeira_col = df.columns[0]
            if isinstance(primeira_col, (int, np.integer)) or (isinstance(primeira_col, str) and primeira_col.isdigit()):
                # Colunas numéricas - assumir formato padrão
                if df.shape[1] >= 4:
                    df.columns = ['dia', 'mes', 'ano', 'precipitacao'] + [f'col_{i}' for i in range(4, df.shape[1])]
                    df = df[['dia', 'mes', 'ano', 'precipitacao']]
            else:
                # Colunas nomeadas - normalizar
                df.columns = [str(col).lower().strip() for col in df.columns]
        except:
            # Se der erro, assumir que são colunas numéricas
            if df.shape[1] >= 4:
                df.columns = ['dia', 'mes', 'ano', 'precipitacao'] + [f'col_{i}' for i in range(4, df.shape[1])]
                df = df[['dia', 'mes', 'ano', 'precipitacao']]
        
        # Identificar colunas de data e valor
        if 'dia' in df.columns and 'mes' in df.columns and 'ano' in df.columns:
            # Converter para numérico primeiro
            df['dia'] = pd.to_numeric(df['dia'], errors='coerce')
            df['mes'] = pd.to_numeric(df['mes'], errors='coerce')
            df['ano'] = pd.to_numeric(df['ano'], errors='coerce')
            
            # Remover linhas com valores inválidos
            df = df.dropna(subset=['dia', 'mes', 'ano'])
            
            if df.empty:
                return None
            
            df['data'] = pd.to_datetime({
                'year': df['ano'].astype(int),
                'month': df['mes'].astype(int),
                'day': df['dia'].astype(int)
            }, errors='coerce')
        elif 'data' in df.columns:
            df['data'] = pd.to_datetime(df['data'], errors='coerce')
        else:
            return None
        
        # Identificar coluna de precipitação
        if 'precipitacao' in df.columns:
            df['precipitacao'] = pd.to_numeric(df['precipitacao'], errors='coerce')
        else:
            # Procurar coluna de valor
            value_cols = [c for c in df.columns if any(x in str(c).lower() for x in ['precip', 'chuva', 'valor', 'value', 'vazao'])]
            if value_cols:
                df['precipitacao'] = pd.to_numeric(df[value_cols[0]], errors='coerce')
            else:
                # Se não encontrou, tentar a última coluna numérica
                numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
                if numeric_cols:
                    df['precipitacao'] = pd.to_numeric(df[numeric_cols[-1]], errors='coerce')
                else:
                    return None
        
        # Tratar valores ausentes (códigos de falha)
        df['precipitacao'] = df['precipitacao'].replace([-1, -1.0, -9999, -9999.0, np.nan], np.nan)
        
        # Remover linhas sem data válida
        df = df.dropna(subset=['data']).sort_values('data').reset_index(drop=True)
        
        if df.empty:
            return None
        
        return df[['data', 'precipitacao']].copy()
        
    except Exception as e:
        # Não mostrar erro para cada arquivo individualmente (muito poluído)
        # Apenas retornar None
        return None


def analisar_falhas(df: pd.DataFrame) -> Dict:
    """Analisa falhas em uma série de precipitação."""
    total_dias = len(df)
    dias_ausentes = df['precipitacao'].isna().sum()
    pct_ausentes = (dias_ausentes / total_dias) * 100 if total_dias > 0 else 0
    
    # Análise por ano
    df['ano'] = df['data'].dt.year
    analise_anual = df.groupby('ano').agg({
        'precipitacao': ['count', lambda x: x.isna().sum()]
    }).reset_index()
    analise_anual.columns = ['ano', 'dias_totais', 'dias_ausentes']
    analise_anual['pct_ausentes'] = (analise_anual['dias_ausentes'] / analise_anual['dias_totais']) * 100
    
    # Duração das falhas
    df['is_missing'] = df['precipitacao'].isna()
    df['gap_group'] = (df['is_missing'] != df['is_missing'].shift()).cumsum()
    gaps = df[df['is_missing']].groupby('gap_group').size()
    
    return {
        'total_dias': total_dias,
        'dias_ausentes': dias_ausentes,
        'pct_ausentes': pct_ausentes,
        'analise_anual': analise_anual,
        'duracao_falhas': gaps.tolist() if len(gaps) > 0 else [],
        'periodo': (df['data'].min(), df['data'].max())
    }


def preencher_falhas(df: pd.DataFrame, metodo: str = 'interpolacao') -> pd.DataFrame:
    """Preenche falhas em uma série de precipitação."""
    df_filled = df.copy()
    
    if metodo == 'interpolacao':
        # Interpolação linear
        df_filled['precipitacao'] = df_filled['precipitacao'].interpolate(method='linear', limit_direction='both')
    elif metodo == 'forward_fill':
        # Preenchimento com último valor válido
        df_filled['precipitacao'] = df_filled['precipitacao'].fillna(method='ffill')
    elif metodo == 'zero':
        # Preencher com zero
        df_filled['precipitacao'] = df_filled['precipitacao'].fillna(0)
    
    return df_filled


# ============================================================================
# INTERFACE PRINCIPAL
# ============================================================================

def main():
    st.markdown('<h1 class="main-header">🌊 HydroMiss 2.0 - Processamento em Massa</h1>', unsafe_allow_html=True)
    st.markdown("**Sistema de tratamento de dados de precipitação para múltiplas estações simultaneamente**")
    
    # Inicializar session state
    if 'estacoes_carregadas' not in st.session_state:
        st.session_state['estacoes_carregadas'] = {}
    if 'resultados_processamento' not in st.session_state:
        st.session_state['resultados_processamento'] = {}
    
    # Sidebar
    with st.sidebar:
        st.header("⚙️ Configurações")
        
        st.subheader("Método de Preenchimento")
        metodo_preenchimento = st.selectbox(
            "Escolha o método:",
            ['interpolacao', 'forward_fill', 'zero'],
            format_func=lambda x: {
                'interpolacao': 'Interpolação Linear',
                'forward_fill': 'Último Valor Válido',
                'zero': 'Preencher com Zero'
            }[x]
        )
        
        st.subheader("Filtros de Qualidade")
        min_dias_validos = st.slider("Mínimo de dias válidos (%)", 0, 100, 70, 
                                     help="Anos com menos que este percentual de dias válidos serão excluídos")
        excluir_anos_ruins = st.checkbox("Excluir anos com >30% de falhas", value=True,
                                         help="Anos com mais de 30% de falhas serão completamente removidos da série")
        
        st.subheader("Período Úmido (Análise Prioritária)")
        usar_periodo_umido = st.checkbox("Priorizar qualidade do período úmido", value=True,
                                         help="Se ativado, mantém anos com período úmido de boa qualidade, mesmo que o período seco tenha muitas falhas")
        st.session_state['usar_periodo_umido'] = usar_periodo_umido
        if usar_periodo_umido:
            col1, col2 = st.columns(2)
            with col1:
                mes_inicio_umido = st.selectbox(
                    "Mês início período úmido",
                    range(1, 13),
                    index=9,  # Outubro (10)
                    format_func=lambda x: ["", "Jan", "Fev", "Mar", "Abr", "Mai", "Jun", 
                                          "Jul", "Ago", "Set", "Out", "Nov", "Dez"][x]
                )
            with col2:
                mes_fim_umido = st.selectbox(
                    "Mês fim período úmido",
                    range(1, 13),
                    index=2,  # Março (3)
                    format_func=lambda x: ["", "Jan", "Fev", "Mar", "Abr", "Mai", "Jun", 
                                          "Jul", "Ago", "Set", "Out", "Nov", "Dez"][x]
                )
            min_dias_umido = st.slider("Mínimo de dias válidos no período úmido (%)", 0, 100, 70,
                                       help="Se o período úmido tiver esta % de dias válidos, o ano é mantido mesmo com falhas no período seco")
            st.session_state['mes_inicio_umido'] = mes_inicio_umido
            st.session_state['mes_fim_umido'] = mes_fim_umido
            st.session_state['min_dias_umido'] = min_dias_umido
        
        st.subheader("Exportação")
        formato_exportacao = st.selectbox("Formato de exportação:", ['CSV', 'XLSX', 'TXT'])
    
    # Tabs principais
    tab1, tab2, tab3, tab4 = st.tabs([
        "📁 Upload Múltiplo", 
        "📊 Análise em Massa", 
        "🔧 Processamento em Lote",
        "📈 Resultados Consolidados"
    ])
    
    with tab1:
        upload_multiplo_section()
    
    with tab2:
        if st.session_state['estacoes_carregadas']:
            analise_massa_section()
        else:
            st.info("📁 Faça upload das estações na aba 'Upload Múltiplo' primeiro!")
    
    with tab3:
        if st.session_state['estacoes_carregadas']:
            # Obter valores da sidebar (já salvos no session_state)
            usar_periodo_umido_val = st.session_state.get('usar_periodo_umido', False)
            mes_inicio_umido_val = st.session_state.get('mes_inicio_umido', 10)
            mes_fim_umido_val = st.session_state.get('mes_fim_umido', 3)
            min_dias_umido_val = st.session_state.get('min_dias_umido', 70)
            
            processamento_lote_section(
                metodo_preenchimento, 
                min_dias_validos, 
                excluir_anos_ruins,
                usar_periodo_umido_val,
                mes_inicio_umido_val,
                mes_fim_umido_val,
                min_dias_umido_val
            )
        else:
            st.info("📁 Faça upload das estações na aba 'Upload Múltiplo' primeiro!")
    
    with tab4:
        if st.session_state['resultados_processamento']:
            resultados_consolidados_section(formato_exportacao)
        else:
            st.info("🔧 Execute o processamento em lote na aba 'Processamento em Lote' primeiro!")


def upload_multiplo_section():
    st.header("📁 Upload Múltiplo de Estações")
    
    st.markdown("""
    **Instruções:**
    - Selecione múltiplos arquivos de precipitação (CSV, TXT, XLSX)
    - Cada arquivo será tratado como uma estação independente
    - O ID da estação será extraído automaticamente do nome do arquivo
    """)
    
    uploaded_files = st.file_uploader(
        "Selecione os arquivos de precipitação (múltiplos permitidos)",
        type=['csv', 'txt', 'xlsx'],
        accept_multiple_files=True,
        key="upload_multiplo"
    )
    
    if uploaded_files:
        if st.button("🔄 Carregar Todas as Estações", type="primary"):
            progress_bar = st.progress(0)
            status_text = st.empty()
            
            estacoes_carregadas = {}
            total = len(uploaded_files)
            
            erros = []
            sucessos = 0
            for i, file in enumerate(uploaded_files):
                status_text.text(f"Carregando {file.name} ({i+1}/{total})...")
                progress_bar.progress((i + 1) / total)
                
                try:
                    df = load_data(file)
                    if df is not None and not df.empty:
                        est_id = extrair_id_estacao(file.name)
                        # Verificar se já existe estação com mesmo ID
                        if est_id in estacoes_carregadas:
                            est_id = f"{est_id}_{sucessos}"  # Adicionar sufixo se duplicado
                        estacoes_carregadas[est_id] = {
                            'nome_arquivo': file.name,
                            'dataframe': df,
                            'id': est_id
                        }
                        sucessos += 1
                    else:
                        erros.append(f"{file.name}: Arquivo vazio ou formato não reconhecido")
                except Exception as e:
                    erros.append(f"{file.name}: {str(e)[:100]}")
            
            st.session_state['estacoes_carregadas'] = estacoes_carregadas
            status_text.empty()
            progress_bar.empty()
            
            if len(estacoes_carregadas) > 0:
                st.success(f"✅ {len(estacoes_carregadas)} estações carregadas com sucesso!")
            else:
                st.error(f"❌ Nenhuma estação foi carregada. Verifique o formato dos arquivos.")
                if erros:
                    with st.expander("🔍 Ver detalhes dos erros"):
                        st.write("**Arquivos com problemas:**")
                        for erro in erros[:20]:  # Mostrar apenas os primeiros 20
                            st.write(f"- {erro}")
                        if len(erros) > 20:
                            st.write(f"... e mais {len(erros) - 20} arquivos com problemas")
            
            # Mostrar resumo
            st.subheader("📋 Resumo das Estações Carregadas")
            resumo_data = []
            for est_id, info in estacoes_carregadas.items():
                df = info['dataframe']
                resumo_data.append({
                    'ID Estação': est_id,
                    'Arquivo': info['nome_arquivo'],
                    'Total de Registros': len(df),
                    'Período': f"{df['data'].min().strftime('%Y-%m-%d')} a {df['data'].max().strftime('%Y-%m-%d')}",
                    'Dias Ausentes': df['precipitacao'].isna().sum(),
                    '% Ausentes': f"{(df['precipitacao'].isna().sum() / len(df) * 100):.1f}%"
                })
            
            df_resumo = pd.DataFrame(resumo_data)
            st.dataframe(df_resumo, use_container_width=True, hide_index=True)
    
    # Mostrar estações já carregadas
    if st.session_state['estacoes_carregadas']:
        st.subheader("📊 Estações Já Carregadas")
        col1, col2 = st.columns(2)
        
        with col1:
            st.metric("Total de Estações", len(st.session_state['estacoes_carregadas']))
        
        with col2:
            if st.button("🗑️ Limpar Todas as Estações"):
                st.session_state['estacoes_carregadas'] = {}
                st.session_state['resultados_processamento'] = {}
                st.rerun()


def analise_massa_section():
    st.header("📊 Análise em Massa")
    
    estacoes = st.session_state['estacoes_carregadas']
    
    if st.button("🔍 Executar Análise em Massa", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        resultados_analise = {}
        total = len(estacoes)
        
        for i, (est_id, info) in enumerate(estacoes.items()):
            status_text.text(f"Analisando {est_id} ({i+1}/{total})...")
            progress_bar.progress((i + 1) / total)
            
            df = info['dataframe']
            analise = analisar_falhas(df)
            resultados_analise[est_id] = analise
        
        st.session_state['resultados_analise'] = resultados_analise
        status_text.empty()
        progress_bar.empty()
        st.success("✅ Análise concluída!")
    
    if 'resultados_analise' in st.session_state:
        resultados = st.session_state['resultados_analise']
        
        # Tabela consolidada
        st.subheader("📋 Tabela Consolidada de Análise")
        dados_tabela = []
        for est_id, analise in resultados.items():
            dados_tabela.append({
                'ID Estação': est_id,
                'Total de Dias': analise['total_dias'],
                'Dias Ausentes': analise['dias_ausentes'],
                '% Ausentes': f"{analise['pct_ausentes']:.2f}%",
                'Período Início': analise['periodo'][0].strftime('%Y-%m-%d'),
                'Período Fim': analise['periodo'][1].strftime('%Y-%m-%d'),
                'Nº Falhas': len(analise['duracao_falhas']),
                'Falha Máxima (dias)': max(analise['duracao_falhas']) if analise['duracao_falhas'] else 0
            })
        
        df_tabela = pd.DataFrame(dados_tabela)
        st.dataframe(df_tabela, use_container_width=True, hide_index=True)
        
        # Gráficos
        col1, col2 = st.columns(2)
        
        with col1:
            st.subheader("📊 % de Falhas por Estação")
            fig1 = px.bar(
                df_tabela,
                x='ID Estação',
                y='% Ausentes',
                title='Percentual de Falhas por Estação'
            )
            st.plotly_chart(fig1, use_container_width=True)
        
        with col2:
            st.subheader("📈 Distribuição de Falhas")
            fig2 = px.histogram(
                df_tabela,
                x='% Ausentes',
                nbins=20,
                title='Distribuição do Percentual de Falhas'
            )
            st.plotly_chart(fig2, use_container_width=True)


def processamento_lote_section(metodo: str, min_dias: int, excluir_anos: bool, 
                               usar_periodo_umido: bool = False, mes_inicio_umido: int = 10, 
                               mes_fim_umido: int = 3, min_dias_umido: int = 70):
    st.header("🔧 Processamento em Lote")
    
    estacoes = st.session_state['estacoes_carregadas']
    
    info_text = f"""
    **Configurações atuais:**
    - Método: {metodo}
    - Mínimo de dias válidos: {min_dias}%
    - Excluir anos ruins: {'Sim' if excluir_anos else 'Não'}
    """
    if usar_periodo_umido:
        meses = ["", "Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"]
        info_text += f"""
    - **Priorizar período úmido: Sim**
    - Período úmido: {meses[mes_inicio_umido]} a {meses[mes_fim_umido]}
    - Mínimo de dias válidos no período úmido: {min_dias_umido}%
    - **Lógica:** Anos com período úmido de boa qualidade são mantidos, mesmo com falhas no período seco
    """
    st.info(info_text)
    
    if st.button("🚀 Executar Processamento em Lote", type="primary"):
        progress_bar = st.progress(0)
        status_text = st.empty()
        
        resultados = {}
        total = len(estacoes)
        
        for i, (est_id, info) in enumerate(estacoes.items()):
            status_text.text(f"Processando {est_id} ({i+1}/{total})...")
            progress_bar.progress((i + 1) / total)
            
            df_original = info['dataframe'].copy()
            
            # Filtrar por qualidade se necessário
            if excluir_anos:
                df_original['ano'] = df_original['data'].dt.year
                df_original['mes'] = df_original['data'].dt.month
                
                if usar_periodo_umido:
                    # Lógica com priorização do período úmido
                    anos_validos = []
                    
                    for ano in df_original['ano'].unique():
                        df_ano = df_original[df_original['ano'] == ano].copy()
                        
                        # Identificar período úmido (pode cruzar o ano)
                        if mes_inicio_umido > mes_fim_umido:
                            # Período úmido cruza o ano (ex: outubro a março)
                            # Período 1: outubro a dezembro do ano atual
                            periodo_umido_1 = df_ano[df_ano['mes'] >= mes_inicio_umido]
                            # Período 2: janeiro a março do ano atual
                            periodo_umido_2 = df_ano[df_ano['mes'] <= mes_fim_umido]
                            periodo_umido = pd.concat([periodo_umido_1, periodo_umido_2])
                        else:
                            # Período úmido dentro do mesmo ano (ex: janeiro a março)
                            periodo_umido = df_ano[
                                (df_ano['mes'] >= mes_inicio_umido) & 
                                (df_ano['mes'] <= mes_fim_umido)
                            ]
                        
                        # Calcular qualidade do período úmido
                        if len(periodo_umido) > 0:
                            pct_validos_umido = (periodo_umido['precipitacao'].notna().sum() / len(periodo_umido) * 100)
                            
                            # Se período úmido tem qualidade suficiente, manter o ano
                            if pct_validos_umido >= min_dias_umido:
                                anos_validos.append(ano)
                                continue
                        
                        # Se período úmido não tem qualidade, aplicar critério geral
                        total_ano = len(df_ano)
                        validos_ano = df_ano['precipitacao'].notna().sum()
                        pct_falhas_ano = ((total_ano - validos_ano) / total_ano * 100) if total_ano > 0 else 100
                        pct_validos_ano = (validos_ano / total_ano * 100) if total_ano > 0 else 0
                        
                        # Manter se: <30% de falhas E >= min_dias% de válidos
                        if pct_falhas_ano <= 30 and pct_validos_ano >= min_dias:
                            anos_validos.append(ano)
                    
                    df_original = df_original[df_original['ano'].isin(anos_validos)]
                else:
                    # Lógica original: excluir anos com >30% de falhas OU com menos que min_dias% de dias válidos
                    analise_anual = df_original.groupby('ano')['precipitacao'].agg([
                        ('total', 'count'),
                        ('validos', lambda x: x.notna().sum())
                    ])
                    analise_anual['pct_falhas'] = ((analise_anual['total'] - analise_anual['validos']) / analise_anual['total'] * 100)
                    anos_validos = analise_anual[
                        (analise_anual['pct_falhas'] <= 30) & 
                        (analise_anual['validos'] / analise_anual['total'] * 100 >= min_dias)
                    ].index.tolist()
                    df_original = df_original[df_original['ano'].isin(anos_validos)]
                
                df_original = df_original.drop(['ano', 'mes'], axis=1, errors='ignore')
            
            # Preencher falhas
            df_filled = preencher_falhas(df_original, metodo=metodo)
            
            # Calcular estatísticas
            falhas_antes = df_original['precipitacao'].isna().sum()
            falhas_depois = df_filled['precipitacao'].isna().sum()
            
            resultados[est_id] = {
                'df_original': df_original,
                'df_filled': df_filled,
                'falhas_antes': falhas_antes,
                'falhas_depois': falhas_depois,
                'falhas_preenchidas': falhas_antes - falhas_depois,
                'nome_arquivo': info['nome_arquivo']
            }
        
        st.session_state['resultados_processamento'] = resultados
        status_text.empty()
        progress_bar.empty()
        st.success(f"✅ Processamento concluído para {len(resultados)} estações!")
        
        # Resumo
        st.subheader("📊 Resumo do Processamento")
        resumo_data = []
        for est_id, res in resultados.items():
            resumo_data.append({
                'ID Estação': est_id,
                'Falhas Antes': res['falhas_antes'],
                'Falhas Depois': res['falhas_depois'],
                'Falhas Preenchidas': res['falhas_preenchidas'],
                '% Preenchido': f"{(res['falhas_preenchidas'] / res['falhas_antes'] * 100):.1f}%" if res['falhas_antes'] > 0 else "0%"
            })
        
        df_resumo = pd.DataFrame(resumo_data)
        st.dataframe(df_resumo, use_container_width=True, hide_index=True)


def resultados_consolidados_section(formato: str):
    st.header("📈 Resultados Consolidados")
    
    resultados = st.session_state['resultados_processamento']
    
    # Estatísticas gerais
    col1, col2, col3, col4 = st.columns(4)
    
    total_estacoes = len(resultados)
    total_falhas_antes = sum(r['falhas_antes'] for r in resultados.values())
    total_falhas_depois = sum(r['falhas_depois'] for r in resultados.values())
    total_preenchidas = total_falhas_antes - total_falhas_depois
    
    with col1:
        st.metric("Total de Estações", total_estacoes)
    with col2:
        st.metric("Falhas Totais (Antes)", total_falhas_antes)
    with col3:
        st.metric("Falhas Totais (Depois)", total_falhas_depois)
    with col4:
        st.metric("Falhas Preenchidas", total_preenchidas)
    
    # Gráfico comparativo
    st.subheader("📊 Comparação Antes vs Depois")
    dados_grafico = []
    for est_id, res in resultados.items():
        dados_grafico.append({
            'Estação': est_id,
            'Falhas Antes': res['falhas_antes'],
            'Falhas Depois': res['falhas_depois']
        })
    
    df_grafico = pd.DataFrame(dados_grafico)
    fig = go.Figure()
    fig.add_trace(go.Bar(name='Falhas Antes', x=df_grafico['Estação'], y=df_grafico['Falhas Antes']))
    fig.add_trace(go.Bar(name='Falhas Depois', x=df_grafico['Estação'], y=df_grafico['Falhas Depois']))
    fig.update_layout(barmode='group', title='Falhas Antes vs Depois por Estação')
    st.plotly_chart(fig, use_container_width=True)
    
    # Download individual
    st.subheader("📥 Download Individual")
    estacao_selecionada = st.selectbox(
        "Selecione a estação para download:",
        list(resultados.keys())
    )
    
    if estacao_selecionada:
        res = resultados[estacao_selecionada]
        df_export = res['df_filled'].copy()
        df_export['dia'] = df_export['data'].dt.day
        df_export['mes'] = df_export['data'].dt.month
        df_export['ano'] = df_export['data'].dt.year
        df_export = df_export[['dia', 'mes', 'ano', 'precipitacao']]
        
        if formato == 'CSV':
            csv = df_export.to_csv(index=False, encoding='utf-8-sig')
            st.download_button(
                f"📥 Baixar {estacao_selecionada} (CSV)",
                csv,
                f"{estacao_selecionada}_preenchido.csv",
                "text/csv"
            )
        elif formato == 'XLSX':
            # Para XLSX, precisaria de openpyxl
            st.info("Exportação XLSX requer openpyxl. Use CSV por enquanto.")
        else:  # TXT
            txt = df_export.to_csv(index=False, header=False, sep=',')
            st.download_button(
                f"📥 Baixar {estacao_selecionada} (TXT)",
                txt,
                f"{estacao_selecionada}_preenchido.txt",
                "text/plain"
            )
    
    # Download em massa
    st.subheader("📦 Download em Massa")
    
    col1, col2 = st.columns(2)
    with col1:
        formato_massa = st.selectbox(
            "Formato para download em massa:",
            ['CSV', 'TXT'],
            key="formato_massa"
        )
    
    # Criar ZIP em session_state para evitar recriar a cada renderização
    if 'zip_buffer_massa' not in st.session_state or st.button("📥 Preparar Download de Todas as Estações (ZIP)", type="primary"):
        with st.spinner("Preparando arquivo ZIP com todas as estações..."):
            # Criar arquivo ZIP em memória
            zip_buffer = io.BytesIO()
            arquivos_adicionados = 0
            
            with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zip_file:
                for est_id, res in resultados.items():
                    try:
                        df_export = res['df_filled'].copy()
                        
                        # Verificar se o DataFrame não está vazio
                        if df_export.empty:
                            continue
                        
                        # Criar colunas dia, mes, ano
                        df_export['dia'] = df_export['data'].dt.day.astype(int)
                        df_export['mes'] = df_export['data'].dt.month.astype(int)
                        df_export['ano'] = df_export['data'].dt.year.astype(int)
                        
                        # Selecionar apenas as colunas necessárias
                        df_export = df_export[['dia', 'mes', 'ano', 'precipitacao']].copy()
                        
                        # Garantir que precipitação seja numérica
                        df_export['precipitacao'] = pd.to_numeric(df_export['precipitacao'], errors='coerce')
                        
                        # Converter NaN para -1 (código de falha padrão) se necessário
                        df_export['precipitacao'] = df_export['precipitacao'].fillna(-1.0)
                        
                        # Converter para formato escolhido
                        if formato_massa == 'CSV':
                            # CSV com cabeçalho
                            csv_data = df_export.to_csv(index=False, encoding='utf-8-sig')
                            zip_file.writestr(f"{est_id}_preenchido.csv", csv_data.encode('utf-8-sig'))
                        else:  # TXT
                            # TXT sem cabeçalho, formato: dia,mes,ano,precipitacao
                            txt_data = df_export.to_csv(index=False, header=False, sep=',', float_format='%.2f')
                            zip_file.writestr(f"{est_id}_preenchido.txt", txt_data.encode('utf-8'))
                        
                        arquivos_adicionados += 1
                    except Exception as e:
                        st.warning(f"Erro ao processar estação {est_id}: {str(e)}")
                        continue
            
            zip_buffer.seek(0)
            st.session_state['zip_buffer_massa'] = zip_buffer.getvalue()
            st.session_state['nome_zip_massa'] = f"hydromiss2_estacoes_{datetime.now().strftime('%Y%m%d_%H%M%S')}.zip"
            st.session_state['arquivos_zip'] = arquivos_adicionados
            
            st.success(f"✅ Arquivo ZIP preparado com {arquivos_adicionados} estações!")
    
    # Mostrar botão de download se ZIP foi preparado
    if 'zip_buffer_massa' in st.session_state:
        st.download_button(
            f"📥 Baixar ZIP com todas as estações ({st.session_state.get('arquivos_zip', len(resultados))} arquivos)",
            st.session_state['zip_buffer_massa'],
            st.session_state.get('nome_zip_massa', 'hydromiss2_estacoes.zip'),
            "application/zip",
            key="download_zip"
        )
        
        # Estatísticas do ZIP
        tamanho_mb = len(st.session_state['zip_buffer_massa']) / 1024 / 1024
        st.info(f"""
        **Conteúdo do ZIP:**
        - {st.session_state.get('arquivos_zip', len(resultados))} arquivos de estações processadas
        - Formato: {formato_massa}
        - Total de falhas preenchidas: {total_preenchidas:,}
        - Tamanho aproximado: {tamanho_mb:.2f} MB
        """)


if __name__ == "__main__":
    main()

