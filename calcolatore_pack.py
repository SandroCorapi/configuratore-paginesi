import pandas as pd
import numpy as np

def prepara_dati(file_listino='listino_completo_organizzato.csv', file_packs='packs.csv'):
    """
    Carica, pulisce e prepara i dati dai file CSV.
    Gestisce i duplicati nel listino per prevenire errori.
    """
    try:
        # --- 1. Caricamento e Pulizia Listino Servizi ---
        df_listino = pd.read_csv(file_listino, delimiter=';')
        
        def clean_price(price):
            if isinstance(price, str):
                price = price.replace('€', '').strip().replace('.', '').replace(',', '.')
            return pd.to_numeric(price, errors='coerce')

        df_listino['Tariffa Anno 1'] = df_listino['Tariffa Anno 1'].apply(clean_price)
        df_listino.rename(columns={
            'Famiglia': 'famiglia', 'Sigla': 'sigla', 'Prodotto': 'prodotto',
            'Tariffa Anno 1': 'prezzo', 'Tipo Servizio': 'tipo_servizio'
        }, inplace=True)
        df_listino = df_listino[['famiglia', 'sigla', 'prodotto', 'prezzo', 'tipo_servizio']]
        df_listino.dropna(subset=['prezzo', 'sigla'], inplace=True)
        
        # Correzione per eliminare le sigle duplicate
        df_listino.drop_duplicates(subset='sigla', keep='first', inplace=True)
        
        # --- 2. Caricamento e Pulizia Packs ---
        df_packs = pd.read_csv(file_packs, delimiter=';')
        df_packs.columns = df_packs.columns.str.strip()
        df_packs['PREZZO PACK'] = df_packs['PREZZO PACK'].apply(clean_price)
        df_packs['TARIFFA SERVIZIO'] = df_packs['TARIFFA SERVIZIO'].apply(clean_price)
        df_packs.rename(columns={
            'CODICE PACK': 'codice_pack', 'SERVIZIO 1 INCLUSO': 'servizio_1',
            'SERVIZIO 2 INCLUSO': 'servizio_2', 'SERVIZIO 3 INCLUSO': 'servizio_3',
            'PREZZO PACK': 'prezzo_pack', 'TARIFFA SERVIZIO': 'prezzo_listino'
        }, inplace=True)
        df_packs = df_packs[['codice_pack', 'servizio_1', 'servizio_2', 'servizio_3', 'prezzo_pack', 'prezzo_listino']]
        df_packs.dropna(subset=['codice_pack'], inplace=True)
        for col in ['servizio_1', 'servizio_2', 'servizio_3']:
            df_packs[col] = df_packs[col].fillna('').str.strip()
        
        servizi_dict = df_listino.set_index('sigla').to_dict('index')
        return df_packs, servizi_dict

    except FileNotFoundError as e:
        print(f"ERRORE: File non trovato -> {e}. Assicurati che i file CSV siano nella stessa cartella.")
        return None, None
    except Exception as e:
        print(f"Si è verificato un errore inatteso: {e}")
        return None, None

def calcola_prezzo_pack(df_packs, servizi_dict, codice_pack, sostituzioni, aggiunte):
    """
    Calcola il prezzo finale di un pack personalizzato.
    """
    try:
        pack_info = df_packs.loc[df_packs['codice_pack'] == codice_pack].iloc[0]
    except IndexError:
        return {"errore": f"Pack '{codice_pack}' non trovato."}

    prezzo_base_pack = pack_info['prezzo_pack']
    costo_aggiuntivo_totale = 0
    prezzo_listino_totale = pack_info['prezzo_listino']

    for vecchio_serv, nuovo_serv in sostituzioni:
        dettagli_vecchio = servizi_dict.get(vecchio_serv)
        dettagli_nuovo = servizi_dict.get(nuovo_serv)
        if not dettagli_vecchio or not dettagli_nuovo: continue
        
        prezzo_listino_totale += (dettagli_nuovo['prezzo'] - dettagli_vecchio['prezzo'])
        
        is_property = dettagli_vecchio['tipo_servizio'] == 'P' and dettagli_nuovo['tipo_servizio'] == 'P'
        is_stessa_famiglia = dettagli_vecchio['famiglia'] == dettagli_nuovo['famiglia']
        is_piu_costoso = dettagli_nuovo['prezzo'] > dettagli_vecchio['prezzo']
        differenza = dettagli_nuovo['prezzo'] - dettagli_vecchio['prezzo']

        if is_property and is_stessa_famiglia and is_piu_costoso:
            costo_aggiuntivo = differenza * 0.8
        else:
            costo_aggiuntivo = max(0, differenza)
        costo_aggiuntivo_totale += costo_aggiuntivo

    for servizio in aggiunte:
        dettagli_servizio = servizi_dict.get(servizio)
        if not dettagli_servizio: continue
        
        prezzo_listino_totale += dettagli_servizio['prezzo']
        costo_servizio = dettagli_servizio['prezzo']

        if dettagli_servizio['tipo_servizio'] == 'P':
            costo_aggiuntivo = costo_servizio * 0.8
        else:
            costo_aggiuntivo = costo_servizio
        costo_aggiuntivo_totale += costo_aggiuntivo

    prezzo_finale = prezzo_base_pack + costo_aggiuntivo_totale
    return {
        "prezzo_finale_scontato": np.ceil(prezzo_finale),
        "prezzo_listino_totale": np.ceil(prezzo_listino_totale)
    }

# --- ESECUZIONE DELLA SIMULAZIONE ---
if __name__ == "__main__":
    df_packs_pronti, servizi_dictionary = prepara_dati()

    if df_packs_pronti is not None and servizi_dictionary is not None:
        pack_scelto = 'PKW7G'
        sostituzioni_esempio = [('SI2A-PM', 'SI2RE-PM'), ('GBP', 'GBPP')]
        aggiunte_esempio = ['VE', 'VSDR']

        risultato = calcola_prezzo_pack(df_packs_pronti, servizi_dictionary, pack_scelto, sostituzioni_esempio, aggiunte_esempio)
        
        print("--- RISULTATO SIMULAZIONE ---")
        print(f"Preventivo per il Pack: {pack_scelto}")
        print(f"Prezzo Finale Calcolato: {risultato.get('prezzo_finale_scontato', 'N/A'):.2f} €")
        print(f"Valore Totale di Listino: {risultato.get('prezzo_listino_totale', 'N/A'):.2f} €")