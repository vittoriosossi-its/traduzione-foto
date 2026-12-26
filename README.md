# Traduzione da foto

App Power Apps che fotografa la pagina di un libro, ne estrae il testo (OCR) e lo traduce in italiano. Le pagine tradotte si salvano in una libreria di libri.

Progetto personale di Vittorio Sossi, studente ITS ICT Piemonte.

## Come funziona

1. L'app (Power Apps) invia la foto, o un testo scritto a mano, al flusso `ElaboraImmagineOCR`.
2. Il flusso (Power Automate) chiama via HTTP una Azure Function in Python.
3. La Function legge il testo con Azure Computer Vision, lo ordina in titoli, elenchi e paragrafi e lo traduce con Azure Translator.
4. L'app mostra originale e traduzione e li salva in liste SharePoint. Il flusso `SalvaFileSharePoint` esporta i file.

## Struttura

| Cartella | Contenuto |
|---|---|
| `azure-function/` | Codice Python della Function |
| `solution/` | Soluzione Power Platform non gestita: app e flussi |
| `src/` | Formule dell'app in formato leggibile (`.pa.yaml`) |

## Per provarla

- Ricreare le connessioni SharePoint e Office 365 Utenti e le liste `L001Libri`, `L002Pagine`, `L099Objects`.
- Nel flusso `ElaboraImmagineOCR`, sostituire `INDIRIZZO-FUNCTION` con quello della propria Function. Il connettore HTTP è premium.
- Impostare nella Function: `AzureVisionEndpoint`, `AzureVisionKey`, `AzureTranslatorEndpoint`, `AzureTranslatorKey`, `AzureTranslatorRegion`.
- Per la lettura vocale, inserire una propria chiave VoiceRSS nella schermata `scrPageDetail`.

Chiavi e indirizzi reali non sono nel repository.

## Uso dell'AI

La Azure Function è stata scritta in buona parte con il supporto dell'AI.

## Limiti noti

- La Function accetta richieste anonime: va protetta con una chiave (`AuthLevel.FUNCTION`).
- La chiave della lettura vocale andrebbe spostata dall'app alla Function.
- La lingua di arrivo è fissa: italiano.
