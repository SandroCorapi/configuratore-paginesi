import streamlit as st
import pandas as pd
import numpy as np
import math
from fpdf import FPDF
from datetime import datetime
import locale

# --- CONFIGURAZIONE INIZIALE ---
st.set_page_config(page_title="Configuratore Pack PagineSì", layout="wide")

def format_italian(num):
    try:
        locale.setlocale(locale.LC_ALL, 'it_IT.UTF-8')
        return locale.format_string("%.0f", num, grouping=True)
    except (locale.Error, TypeError):
        return f"{int(num):,}".replace(",", ".")

# --- PARTE 1: PREPARAZIONE DEI DATI (NUOVA LOGICA) ---
@st.cache_data
def prepara_dati(file_listino, file_packs):
    try:
        # Funzione specifica per il LISTINO (gestisce correttamente i decimali con il punto)
        def clean_price_listino(price):
            if isinstance(price, str):
                price = price.replace('€', '').strip().replace(',', '.')
            return pd.to_numeric(price, errors='coerce')

        # Funzione specifica per i PACK (gestisce correttamente il punto come separatore migliaia)
        def clean_price_packs(price):
            if isinstance(price, str):
                price = price.replace('€', '').strip().replace('.', '')
            return pd.to_numeric(price, errors='coerce')

        df_listino = pd.read_csv(file_listino, delimiter=';')
        df_listino['Tariffa Anno 1'] = df_listino['Tariffa Anno 1'].apply(clean_price_listino)
        df_listino.rename(columns={'Famiglia': 'famiglia', 'Sigla': 'sigla', 'Prodotto': 'prodotto', 'Tariffa Anno 1': 'prezzo', 'Tipo Servizio': 'tipo_servizio', 'Descrizione e Note': 'descrizione'}, inplace=True)
        df_listino['is_secondary'] = df_listino['descrizione'].str.contains('sigla secondaria', case=False, na=False)
        df_listino = df_listino[['famiglia', 'sigla', 'prodotto', 'prezzo', 'tipo_servizio', 'is_secondary']]
        df_listino.dropna(subset=['prezzo', 'sigla'], inplace=True)
        df_listino.drop_duplicates(subset='sigla', keep='first', inplace=True)
        
        df_packs = pd.read_csv(file_packs, delimiter=';')
        df_packs.columns = df_packs.columns.str.strip()
        df_packs['PREZZO PACK'] = df_packs['PREZZO PACK'].apply(clean_price_packs)
        df_packs.rename(columns={'CODICE PACK': 'codice_pack', 'SERVIZIO 1 INCLUSO': 'servizio_1', 'SERVIZIO 2 INCLUSO': 'servizio_2', 'SERVIZIO 3 INCLUSO': 'servizio_3', 'PREZZO PACK': 'prezzo_pack'}, inplace=True)
        df_packs = df_packs[['codice_pack', 'servizio_1', 'servizio_2', 'servizio_3', 'prezzo_pack']]
        df_packs.dropna(subset=['codice_pack'], inplace=True)
        
        servizi_dict = df_listino.set_index('sigla').to_dict('index')
        return df_packs, df_listino, servizi_dict
    except Exception as e:
        st.error(f"ERRORE CRITICO DURANTE LA PREPARAZIONE DEI DATI: {e}")
        return None, None, None

# --- PARTE 2: MOTORE DI CALCOLO (LOGICA CONFERMATA) ---
def calcola_prezzi(pack_base, servizi_pack_finali, servizi_aggiunti, servizi_dict):
    prezzo_base_pack = pack_base['prezzo_pack']
    costo_aggiuntivo_sostituzioni = 0
    servizi_originali = {s for s in [pack_base['servizio_1'], pack_base['servizio_2'], pack_base['servizio_3']] if s and s in servizi_dict}
    
    servizi_sostituiti_map = {}
    temp_finali = list(servizi_pack_finali)
    for serv_orig in servizi_originali:
        if serv_orig not in temp_finali:
            famiglia_orig = servizi_dict[serv_orig]['famiglia']
            for serv_nuovo in temp_finali:
                if serv_nuovo not in servizi_originali and servizi_dict.get(serv_nuovo, {}).get('famiglia') == famiglia_orig:
                    servizi_sostituiti_map[serv_orig] = serv_nuovo
                    temp_finali.remove(serv_nuovo)
                    break
    
    for serv_vecchio, serv_nuovo in servizi_sostituiti_map.items():
        d_vecchio, d_nuovo = servizi_dict[serv_vecchio], servizi_dict[serv_nuovo]
        differenza = d_nuovo['prezzo'] - d_vecchio['prezzo']
        if d_vecchio['tipo_servizio'] == 'P' and d_nuovo['tipo_servizio'] == 'P' and d_nuovo['prezzo'] > d_vecchio['prezzo']:
            costo_aggiuntivo_sostituzioni += differenza * 0.8
        else:
            costo_aggiuntivo_sostituzioni += max(0, differenza)

    costo_aggiuntivo_aggiunte = sum(d['prezzo'] * 0.8 if d['tipo_servizio'] == 'P' else d['prezzo'] for s in servizi_aggiunti if (d := servizi_dict.get(s)))
    prezzo_finale = prezzo_base_pack + costo_aggiuntivo_sostituzioni + costo_aggiuntivo_aggiunte
    prezzo_listino = sum(servizi_dict[s]['prezzo'] for s in servizi_pack_finali + servizi_aggiunti)
    return {"prezzo_finale_scontato": np.ceil(prezzo_finale), "prezzo_listino_totale": np.ceil(prezzo_listino)}

# --- PARTE 3: PDF (NUOVA LOGICA A PROVA DI CRASH) ---
def crea_pdf(pack_info, cliente, agente, servizi_finali, servizi_aggiunti, prezzi, rate, listino_dict):
    def sanitize(text):
        return str(text).encode('latin-1', 'ignore').decode('latin-1')

    # NUOVA funzione per scrivere il testo con a capo manuale, a prova di crash
    def write_wrapped_text(pdf_obj, text, line_height=4):
        available_width = pdf_obj.w - pdf_obj.l_margin - pdf_obj.r_margin
        words = text.split(' ')
        
        current_line = ""
        for word in words:
            while pdf_obj.get_string_width(word) > available_width:
                char_index_break = 0
                for i in range(len(word)):
                    if pdf_obj.get_string_width(word[:i+1]) > available_width:
                        char_index_break = i
                        break
                pdf_obj.cell(0, line_height, word[:char_index_break], ln=1)
                word = word[char_index_break:]
            
            if pdf_obj.get_string_width(current_line + " " + word) <= available_width:
                current_line += " " + word
            else:
                pdf_obj.cell(0, line_height, current_line.strip(), ln=1)
                current_line = word
        
        if current_line.strip():
            pdf_obj.cell(0, line_height, current_line.strip(), ln=1)

    class PDF(FPDF):
        def footer(self):
            self.set_y(-15)
            self.set_font("Arial", "I", 8)
            self.cell(0, 5, "Tutti i prezzi sono al netto di IVA.", 0, 0, "C")

    pdf = PDF()
    pdf.add_page()
    pdf.image('logo-paginesi.png', x=10, y=10, w=35)
    pdf.set_y(30); pdf.set_font("Arial", "B", 16) 
    pdf.cell(0, 8, sanitize("Preventivo Progetto Digitale"), 0, 1, "C")
    pdf.set_font("Arial", "", 9)
    pdf.cell(0, 5, f"Data: {datetime.now().strftime('%d/%m/%Y')}", 0, 1, "C")
    pdf.ln(10)
    
    pdf.set_font("Arial", "B", 10)
    if cliente: pdf.cell(0, 5, sanitize(f"Preventivo per: {cliente}"), 0, 1)
    if agente: pdf.cell(0, 5, sanitize(f"Preparato da: {agente}"), 0, 1)
    pdf.ln(5)
    
    pdf.set_font("Arial", "B", 10)
    pdf.cell(0, 6, sanitize(f"Pack di Partenza: {pack_info['codice_pack']}"), 0, 1)
    pdf.set_font("Arial", "BU", 9)
    pdf.cell(0, 7, sanitize("Servizi Inclusi nel Progetto:"), 0, 1)
    pdf.set_font("Arial", "", 9)
    for serv in servizi_finali:
        line = f"- {serv}: {listino_dict.get(serv, {}).get('prodotto', 'N/D')}"
        write_wrapped_text(pdf, sanitize(line))

    if servizi_aggiunti:
        pdf.ln(2)
        pdf.set_font("Arial", "BU", 9)
        pdf.cell(0, 7, sanitize("Servizi Aggiuntivi:"), 0, 1)
        pdf.set_font("Arial", "", 9)
        for serv in servizi_aggiunti:
            line = f"- {serv}: {listino_dict.get(serv, {}).get('prodotto', 'N/D')}"
            write_wrapped_text(pdf, sanitize(line))

    pdf.set_y(-50)
    pdf.set_font("Arial", "B", 11)
    pdf.cell(0, 6, "Riepilogo Economico", 0, 1, "R")
    pdf.set_font("Arial", "", 10)
    pdf.cell(0, 6, f"Valore Totale di Listino: EUR {format_italian(prezzi['prezzo_listino_totale'])}", 0, 1, "R")
    pdf.set_font("Arial", "B", 13)
    pdf.cell(0, 7, f"Prezzo Finale Scontato: EUR {format_italian(prezzi['prezzo_finale_scontato'])}", 0, 1, "R")
    pdf.set_font("Arial", "", 10)
    if rate > 1:
        pdf.cell(0, 6, f"Pagabili in un massimo di {rate} rate mensili", 0, 1, "R")
    
    return bytes(pdf.output(dest='S'))

# --- PARTE 4: INTERFACCIA STREAMLIT ---
st.image('logo-paginesi.png', width=200)
st.title('Configuratore Pack PagineSì Spa')

df_packs, df_listino, servizi_dict = prepara_dati("listino_completo_organizzato.csv", "packs.csv")

if 'servizi_aggiunti' not in st.session_state:
    st.session_state.servizi_aggiunti = []

if df_packs is not None:
    with st.container(border=True):
        st.subheader("👤 Dati Preventivo")
        nome_cliente, nome_agente = st.columns(2)
        nome_cliente = nome_cliente.text_input("Nome Cliente:")
        nome_agente = nome_agente.text_input("Nome Agente:")

    st.subheader("1️⃣ Seleziona e Personalizza il Pack")
    pack_codice = st.selectbox('Pack di Partenza:', df_packs['codice_pack'], key="pack_selector")
    
    if pack_codice:
        pack_selezionato = df_packs.loc[df_packs['codice_pack'] == pack_codice].iloc[0]
        servizi_originali = [s for s in pack_selezionato.values[1:4] if s and s in servizi_dict]
        servizi_pack_finali = servizi_originali.copy()

        with st.expander("Sostituisci servizi (opzionale)"):
            cols = st.columns(len(servizi_originali))
            for i, serv_orig in enumerate(servizi_originali):
                dettagli = servizi_dict[serv_orig]
                if dettagli['tipo_servizio'] == 'P':
                    opzioni = df_listino[(df_listino['famiglia'] == dettagli['famiglia']) & (df_listino['is_secondary'] == False) & (df_listino['tipo_servizio'] == 'P')]['sigla'].tolist()
                    default_index = opzioni.index(serv_orig) if serv_orig in opzioni else 0
                    servizi_pack_finali[i] = cols[i].selectbox(f"Sostituisci {serv_orig}", opzioni, index=default_index, key=f"sost_{serv_orig}")
        
        st.subheader("2️⃣ Aggiungi Servizi Extra")
        with st.container(border=True):
            lista_famiglie = ["Tutte le famiglie"] + sorted(list(df_listino['famiglia'].unique()))
            famiglia_selezionata = st.selectbox("Filtra per famiglia:", lista_famiglie)
            
            listino_filtrato = df_listino[~df_listino['sigla'].isin(servizi_pack_finali) & ~df_listino['sigla'].isin(st.session_state.servizi_aggiunti)]
            if famiglia_selezionata != "Tutte le famiglie":
                listino_filtrato = listino_filtrato[listino_filtrato['famiglia'] == famiglia_selezionata]
            
            opzioni = [""] + listino_filtrato.apply(lambda row: f"{row['sigla']} - {row['prodotto']}", axis=1).tolist()
            selezione = st.selectbox("Seleziona un servizio da aggiungere:", opzioni, key="add_selector")
            
            if st.button("Aggiungi Servizio"):
                if selezione:
                    st.session_state.servizi_aggiunti.append(selezione.split(' - ')[0])
                    st.rerun()
            
            if st.session_state.servizi_aggiunti:
                st.write("**Servizi Aggiunti:**")
                for i, serv in enumerate(st.session_state.servizi_aggiunti):
                    c1, c2 = st.columns([4,1])
                    c1.info(f"{serv} - {servizi_dict[serv]['prodotto']}")
                    if c2.button("Rimuovi", key=f"rem_{serv}"):
                        st.session_state.servizi_aggiunti.remove(serv)
                        st.rerun()

        risultati = calcola_prezzi(pack_selezionato, servizi_pack_finali, st.session_state.servizi_aggiunti, servizi_dict)
        
        st.sidebar.title("Riepilogo")
        prezzo_finale = risultati['prezzo_finale_scontato']
        prezzo_listino = risultati['prezzo_listino_totale']
        st.sidebar.metric("**Prezzo Finale Scontato**", f"€ {format_italian(prezzo_finale)}")
        st.sidebar.metric("Valore di Listino Totale", f"€ {format_italian(prezzo_listino)}")
        
        rate_max = 0
        if prezzo_finale >= 180:
            rate_max = min(math.floor(prezzo_finale / 180), 12)
            if rate_max > 1: st.sidebar.metric("N. massimo rate mensili", f"{rate_max}")
                
        st.sidebar.download_button("📄 Scarica Preventivo PDF", data=crea_pdf(pack_selezionato, nome_cliente, nome_agente, servizi_pack_finali, st.session_state.servizi_aggiunti, risultati, rate_max, servizi_dict), file_name=f"preventivo_{pack_codice}.pdf")
        if st.sidebar.button("Azzera Configuratore"):
            st.session_state.servizi_aggiunti = []
            st.rerun()
        st.sidebar.info("Ideato e realizzato da Alessandro Corapi")