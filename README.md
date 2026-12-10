# EZVIZ Advanced

Integrazione personalizzata sperimentale per lampadine EZVIZ, sviluppata per **LB1 Color**. Home Assistant comunica con il cloud EZVIZ tramite pyEzvizApi. Alexa può continuare a essere usata separatamente.

**Versione 0.2.0-beta.1.** I test automatici usano risposte simulate. Il collaudo su una LB1 Color fisica resta da completare.

## Funzioni

| Funzione | Stato della beta |
| --- | --- |
| Rilevamento automatico | Cerca le lampadine dell'account e rileva i nuovi dispositivi durante gli aggiornamenti. |
| Accensione e spegnimento | Implementati tramite le scritture booleane documentate dal client. |
| Luminosità | Disponibile quando il dispositivo espone la funzione. La scala Home Assistant 1–255 viene convertita nella scala EZVIZ 1–100. |
| Sincronizzazione | Lettura dopo i comandi e polling ogni 30 secondi. Le modifiche esterne compaiono dopo la pubblicazione dello stato nel cloud e il successivo aggiornamento. |
| Gruppi e scene Home Assistant | Le entità luce possono essere usate con gruppi, aree, scene e automazioni per accensione e luminosità e, sulle lampadine abilitate, RGB e temperatura del bianco. |
| App EZVIZ e Alexa | La beta usa una sessione propria. Coesistenza e tempi di aggiornamento vanno verificati sull'account e sul firmware reali. |
| RGB, tonalità e saturazione | Sperimentali e abilitabili per lampadina. Home Assistant converte fra RGB e HS. |
| Temperatura del bianco | Sperimentale per lampadina. L'intervallo in Kelvin e il passo vengono letti dalla lampadina. |
| Effetti EZVIZ | Le modalità e la presenza dei campi delle scene sono osservabili nella diagnostica. I comandi per gli effetti restano da verificare. |
| Transizioni e Wi-Fi locale | Contratto ancora da verificare. |

## Installazione dal Marketplace

Le versioni verificate sono **Home Assistant 2026.12.0 e 2026.12.1**. Entrambe condividono la dipendenza pyEzvizApi 2.6.0 con l'integrazione EZVIZ ufficiale. Controlla la compatibilità delle dipendenze in caso di aggiornamento di Home Assistant o di altre integrazioni EZVIZ.

1. Apri **Marketplace** in Home Assistant e usa la funzione per aggiungere un repository personalizzato.
2. Inserisci https://github.com/kevindesantis/ezviz-advanced e scegli la categoria **Integrazione**. Per la prima registrazione, il Marketplace deve trovare il manifest su `main`. Per provare una revisione ancora in pull request, scarica il sorgente della revisione e usa l'installazione manuale.
3. Apri **EZVIZ Advanced**, abilita la visualizzazione delle versioni beta dalle opzioni del repository e scegli **v0.2.0-beta.1** nel selettore della versione quando sarà pubblicata. Installa e riavvia Home Assistant.
4. Vai in **Impostazioni → Dispositivi e servizi → Aggiungi integrazione → EZVIZ Advanced**.
5. Inserisci l'account, la password e la regione cloud associata. Scegli il server europeo o russo in base alla regione dell'account. Completa la verifica con codice se EZVIZ ne conferma l'invio.

Il repository include anche il manifest convenzionale di HACS. Nelle installazioni che usano ancora HACS, la procedura equivalente parte da **⋮ → Repository personalizzati**. Rispetta comunque il requisito minimo di Home Assistant e la compatibilità del client EZVIZ.

### Installazione manuale della beta

Scarica il sorgente della revisione da provare e copia l'intera cartella `custom_components/ezviz_advanced` nella directory `custom_components` della configurazione Home Assistant. Verifica che il manifest sia in `<config>/custom_components/ezviz_advanced/manifest.json`. Riavvia e completa la configurazione grafica. Home Assistant installa la dipendenza dichiarata nel manifest.

Se compare la riparazione di accesso, selezionala e accedi nuovamente con lo stesso account. In caso di CAPTCHA o limite dei terminali, controlla il profilo nell'app EZVIZ prima di riprovare. Per questa beta rimangono in sospeso il flusso CAPTCHA e la scelta di un canale alternativo per il codice.

### Abilitare RGB e bianco su una lampadina

1. Vai in **Impostazioni → Dispositivi e servizi → EZVIZ Advanced → Configura**.
2. In **Lampadine da collaudare** seleziona un solo dispositivo e salva. Home Assistant ricarica l'integrazione e l'entità luce mantiene il proprio ID.
3. Apri la scheda della lampadina. Le modalità mostrate dipendono dai descrittori di scrittura del dispositivo. Per tornare ai soli controlli base, rimuovi la selezione e salva.
4. Usa le azioni native `light.turn_on` e `light.turn_off` nelle automazioni e negli script. Per il colore passa `rgb_color` oppure `hs_color`. Per il bianco passa `color_temp_kelvin`. Aggiungi `brightness_pct` solo se vuoi cambiare anche la luminosità.

Le modifiche vengono mostrate in base allo stato riportato dal cloud. Dopo un comando l'integrazione richiede una nuova lettura. Il valore visibile può aggiornarsi al polling successivo se il cloud restituisce temporaneamente il valore precedente.

### Gruppi, scene e coesistenza

Per controllare più lampadine, crea un **Gruppo di luci** negli Helper e aggiungi le entità di EZVIZ Advanced. Per una scena crea una scena Home Assistant con le entità desiderate, quindi imposta accensione, luminosità o colore secondo le capacità delle lampadine. Per provare il colore di gruppo, usa un gruppo di lampadine abilitate. Home Assistant applica lo stato alle singole lampadine tramite l'integrazione.

Durante la prova scegli una sola lampadina, assegna un nome riconoscibile alla relativa entità Advanced e aggiorna le automazioni dopo il collaudo. Prova anche un comando dall'app EZVIZ e uno da Alexa e controlla che Home Assistant rilevi le variazioni. Evita automazioni concorrenti sulla stessa lampadina.

## Dati e diagnostica

La password serve per il login grafico. Durante una verifica a due fattori il client è temporaneamente in memoria. Nell'archivio di configurazione di Home Assistant restano le credenziali di sessione e l'identità di installazione necessaria per il refresh. Proteggi la directory di configurazione e i backup. Le credenziali di sessione vanno trattate come segreti.

Da **Dispositivi e servizi → EZVIZ Advanced → ⋮ → Scarica diagnostica** ottieni l'esito del polling e report anonimi delle lampadine. Puoi scaricare anche la diagnostica dalla scheda del singolo dispositivo. Il report include modalità osservata, capacità, limiti Kelvin, luminosità e risultato dell'ultimo comando. Un esito di accettazione attesta la risposta del cloud. Lo stato osservato rimane un dato separato. La diagnostica omette credenziali, indirizzi, nomi, seriali e risposte cloud. In un ticket indica il modello esatto, il firmware, le versioni di Home Assistant e della beta e i passaggi per riprodurre il problema. Tieni i dump dell'account e le credenziali fuori dai ticket.

Per un problema di rete il coordinatore torna a interrogare il cloud. Durante il guasto le entità risultano indisponibili. Il client tenta il refresh di sessione quando il cloud lo richiede. Se il refresh viene rifiutato, Home Assistant apre la riautenticazione.

## Aggiornamenti e ripristino

Prima di aggiornare salva un backup di Home Assistant. Dal Marketplace o da HACS aggiorna la versione e poi riavvia. Per un'installazione manuale, sostituisci per intero la cartella dell'integrazione con quella della nuova revisione e riavvia. Mantieni la stessa voce di configurazione per conservare le associazioni e gli ID delle entità.

Per tornare indietro seleziona la versione precedente nel Marketplace o in HACS o ripristina la cartella dal backup, quindi riavvia. Se l'aggiornamento ha modificato anche Home Assistant o le dipendenze, ripristina una combinazione di versioni compatibili. Per rimuovere l'integrazione elimina prima l'account da **Dispositivi e servizi**, quindi rimuovi i file con il gestore usato per l'installazione o manualmente e riavvia.

## Sviluppo

Usa Python 3.14.2 o successivo della serie 3.14 e un ambiente virtuale.

```sh
python3.14 -m venv .venv
. .venv/bin/activate
python -m pip install -r requirements-test.txt
ruff check .
ruff format --check .
python -m pytest --disable-socket --allow-unix-socket
```

Per le fonti e il collaudo su hardware, consulta la [nota tecnica](docs/verification.md).

## English quick start

Install as an **Integration** from the Home Assistant Marketplace using the custom repository URL, or copy `custom_components/ezviz_advanced` into your Home Assistant configuration. Restart, add **EZVIZ Advanced** in Devices & services, and choose your account region. This beta implements cloud discovery, power, brightness and polling. Enable experimental RGB and white temperature separately for each bulb in integration options. Home Assistant light groups and scenes work with those attributes. Automated tests use simulated responses. Physical LB1 Color testing and coexistence checks remain pending.

Distribuito con licenza [Apache-2.0](LICENSE).
