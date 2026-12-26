import azure.functions as func
import logging
import os
import requests
import json
import base64
import re
import time

app = func.FunctionApp()

# Variabili di ambiente
VISION_ENDPOINT = os.environ.get("AzureVisionEndpoint")
VISION_KEY = os.environ.get("AzureVisionKey")
TRANSLATOR_ENDPOINT = os.environ.get("AzureTranslatorEndpoint")
TRANSLATOR_KEY = os.environ.get("AzureTranslatorKey")
TRANSLATOR_REGION = os.environ.get("AzureTranslatorRegion", "westeurope")

# =====================================================================
# 1. DEFINIZIONE DELLE FUNZIONI HELPER
# =====================================================================

def esegui_ocr_vision(image_bytes):
    """Chiama l'API Azure Computer Vision chiedendo l'ordine di lettura naturale (colonne)"""
    if not VISION_ENDPOINT or not VISION_KEY:
        logging.error("Variabili di ambiente per Azure Vision mancanti.")
        return None

    endpoint = VISION_ENDPOINT.rstrip('/')
    # Aggiungiamo il parametro readingOrder=natural per gestire le due colonne
    url = f"{endpoint}/vision/v3.2/read/analyze?readingOrder=natural"
    
    headers = {
        'Ocp-Apim-Subscription-Key': VISION_KEY,
        'Content-Type': 'application/octet-stream'
    }

    try:
        response = requests.post(url, headers=headers, data=image_bytes, timeout=15)
        response.raise_for_status()

        operation_url = response.headers.get("Operation-Location")
        if not operation_url:
            return None

        for _ in range(10):
            time.sleep(1)
            result_resp = requests.get(operation_url, headers={'Ocp-Apim-Subscription-Key': VISION_KEY}, timeout=10)
            result = result_resp.json()
            
            status = result.get("status")
            if status == "succeeded":
                lines = []
                for read_res in result.get("analyzeResult", {}).get("readResults", []):
                    for line in read_res.get("lines", []):
                        text = line.get("text", "").strip()
                        if text:
                            lines.append(text)
                return lines
            elif status == "failed":
                logging.error("L'analisi OCR su Azure Vision è fallita.")
                return None

    except Exception as e:
        logging.error(f"Errore durante l'esecuzione OCR: {e}")
        return None

    return None


def costruisci_html_da_righe(righe):
    """
    Unisce in modo intelligente le righe che appartengono allo stesso paragrafo
    mantenendo separati Titoli e Punti Elenco.
    """
    if not righe:
        return ""
    
    paragrafi = []
    paragrafo_corrente = []

    for line in righe:
        line_str = line.strip()
        if not line_str:
            continue

        # 1. Identifica se la riga è un Titolo/Intestazione
        # Un titolo è in gran parte maiuscolo, oppure corto e senza punto finale
        is_header = (line_str.isupper() and len(line_str) < 70) or (len(line_str) < 40 and not line_str.endswith('.'))
        
        # 2. Identifica se è un Punto Elenco (es. "-", "*", "1.", "•")
        is_bullet = bool(re.match(r'^(\d+[\.\)]|[\-\•\*])\s+', line_str))

        if is_header or is_bullet:
            # Se avevamo un paragrafo in corso, lo chiudiamo prima del nuovo titolo/bullet
            if paragrafo_corrente:
                paragrafi.append("<p style='margin-bottom: 12px; line-height: 1.5; text-align: justify;'>" + " ".join(paragrafo_corrente) + "</p>")
                paragrafo_corrente = []
            
            if is_header:
                paragrafi.append(f"<h3 style='color: #1a1a1a; margin-top: 18px; margin-bottom: 6px; font-weight: bold;'>{line_str}</h3>")
            elif is_bullet:
                paragrafi.append(f"<li style='margin-left: 20px; margin-bottom: 6px;'>{line_str}</li>")
        else:
            # Aggiunge la riga al paragrafo corrente
            paragrafo_corrente.append(line_str)
            
            # Se la riga finisce con un punto, due punti o punto esclamativo/interrogativo,
            # consideriamo concluso il paragrafo/frase
            if line_str.endswith(('.', ':', '!', '?')):
                paragrafi.append("<p style='margin-bottom: 12px; line-height: 1.5; text-align: justify;'>" + " ".join(paragrafo_corrente) + "</p>")
                paragrafo_corrente = []

    # Se rimane un ultimo paragrafo senza punto finale, lo salviamo
    if paragrafo_corrente:
        paragrafi.append("<p style='margin-bottom: 12px; line-height: 1.5; text-align: justify;'>" + " ".join(paragrafo_corrente) + "</p>")

    return "<div style='font-family: Arial, sans-serif; color: #222222; font-size: 15px;'>" + "".join(paragrafi) + "</div>"


def traduci_testo_html(testo_html, target_language="it"):
    """Chiama l'API Azure Translator per tradurre testo mantenendo i tag HTML"""
    if not TRANSLATOR_ENDPOINT or not TRANSLATOR_KEY:
        logging.error("Variabili di ambiente per Azure Translator mancanti.")
        return testo_html

    endpoint = TRANSLATOR_ENDPOINT.rstrip('/')
    # Usa textType=html per istruire il Translator a preservare la struttura dei tag HTML
    url = f"{endpoint}/translate?api-version=3.0&to={target_language}&textType=html"

    headers = {
        'Ocp-Apim-Subscription-Key': TRANSLATOR_KEY,
        'Ocp-Apim-Subscription-Region': TRANSLATOR_REGION,
        'Content-Type': 'application/json'
    }

    body = [{'text': testo_html}]

    try:
        response = requests.post(url, headers=headers, json=body, timeout=10)
        response.raise_for_status()
        data = response.json()
        return data[0]['translations'][0]['text']
    except Exception as e:
        logging.error(f"Errore durante la traduzione HTML: {e}")
        return testo_html


# =====================================================================
# 2. DEFINIZIONE DELLA ROTTA HTTP AZURE FUNCTION
# =====================================================================

@app.route(route="process_image", auth_level=func.AuthLevel.ANONYMOUS)
def process_image(req: func.HttpRequest) -> func.HttpResponse:
    logging.info("--- Ricevuta richiesta HTTP per elaborazione ---")

    try:
        json_body = None
        try:
            json_body = req.get_json()
        except Exception:
            pass

        # CASO 1: Testo manuale inviato da Power Apps
        if json_body and isinstance(json_body, dict):
            testo_manuale = json_body.get("testo_manuale", "").strip()
            if testo_manuale:
                logging.info(f"Ricevuto testo manuale per la traduzione: {testo_manuale}")
                
                # Se il testo manuale non contiene già tag HTML, lo converte
                if "<p>" not in testo_manuale and "<br>" not in testo_manuale:
                    righe = testo_manuale.split("\n")
                    html_input = costruisci_html_da_righe(righe)
                else:
                    html_input = testo_manuale

                testo_tradotto = traduci_testo_html(html_input, target_language="it")
                
                return func.HttpResponse(
                    json.dumps({
                        "testo_originale": testo_manuale,
                        "testo_tradotto": testo_tradotto
                    }, ensure_ascii=False),
                    mimetype="application/json",
                    status_code=200
                )

        # CASO 2: Elaborazione Immagine (OCR + Traduzione)
        image_bytes = None

        if json_body and isinstance(json_body, dict) and json_body.get("immagine"):
            body_str = json_body.get("immagine", "")
        else:
            raw_body = req.get_body()
            body_str = raw_body.decode('utf-8', errors='ignore') if raw_body else ""

        if not body_str:
            return func.HttpResponse("Nessun dato immagine o testo valido inviato.", status_code=400)

        if "data:image" in body_str and "," in body_str:
            body_str = body_str.split(",", 1)[1]
        elif "base64," in body_str:
            body_str = body_str.split("base64,", 1)[1]

        body_str = re.sub(r'["\)\s;].*', '', body_str).strip()

        try:
            image_bytes = base64.b64decode(body_str)
        except Exception as dec_err:
            logging.error(f"Errore decodifica Base64: {dec_err}")
            return func.HttpResponse("Formato immagine non valido.", status_code=400)

        # Esecuzione OCR
        righe_estratte = esegui_ocr_vision(image_bytes)
        if not righe_estratte:
            return func.HttpResponse("Impossibile estrarre testo dall'immagine.", status_code=422)

        # Filtraggio rumore OCR
        righe_pulite = []
        for line in righe_estratte:
            if len(line) == 1 and not line.isalpha():
                continue
            righe_pulite.append(line)

        # Costruzione dell'HTML sorgente e traduzione con textType=html
        html_originale = costruisci_html_da_righe(righe_pulite)
        testo_tradotto_html = traduci_testo_html(html_originale, target_language="it")

        return func.HttpResponse(
            json.dumps({
                "testo_originale": "\n".join(righe_pulite),
                "testo_tradotto": testo_tradotto_html
            }, ensure_ascii=False),
            mimetype="application/json",
            status_code=200
        )

    except Exception as e:
        logging.error(f"Errore interno: {e}")
        return func.HttpResponse(f"Errore interno: {str(e)}", status_code=500)