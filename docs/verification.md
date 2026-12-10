# Ricerca e verifica

## Fonti e licenze

| Progetto | Evidenza usata |
| --- | --- |
| [Gaubiche/hacs-ezviz-integration](https://github.com/Gaubiche/hacs-ezviz-integration/tree/f6a7627aa4b6c2b10012fa383b3889d56e67486d) | A quella revisione l'integrazione gestisce lampadine e prese, e la UI luci dichiara solo luminosità. Nel checkout consultato manca un file di licenza. Il progetto è stato usato come riferimento funzionale, senza riutilizzarne il codice. |
| [RenierM26/pyEzvizApi v2.6.0](https://github.com/RenierM26/pyEzvizApi/tree/v2.6.0) | La libreria Apache-2.0 è una dipendenza pubblicata su PyPI. La classe [EzvizLightBulb](https://github.com/RenierM26/pyEzvizApi/blob/v2.6.0/pyezvizapi/devices/light_bulb.py) documenta la lettura di temperatura e la scrittura di accensione e luminosità. Il [client](https://github.com/RenierM26/pyEzvizApi/blob/v2.6.0/pyezvizapi/client.py) espone login, aggiornamento della sessione, inventario e scrittura delle funzioni. L'implementazione locale richiama i suoi metodi pubblici. |
| [home-assistant/core 2026.12.1](https://github.com/home-assistant/core/tree/2026.12.1) | Il progetto Apache-2.0 fornisce i contratti per config flow, reauth, coordinatore, entità luce e diagnostica. La piattaforma [EZVIZ ufficiale](https://github.com/home-assistant/core/blob/2026.12.1/homeassistant/components/ezviz/light.py) gestisce soprattutto luci di allarme delle videocamere e il suo [manifest](https://github.com/home-assistant/core/blob/2026.12.1/homeassistant/components/ezviz/manifest.json) dichiara lo stesso pin di pyEzvizApi. |

Sono state consultate anche le revisioni di sviluppo b52d4c7 di pyEzvizApi e cf205e1 di Core. La beta si basa sul contratto delle versioni rilasciate sopra.

## Contratto della beta

L'inventario usa una chiamata al metodo pubblico `get_device_infos()` per account. Il parser seleziona la categoria `lighting` e richiede il campo `light_switch` e un ID prodotto. Le scritture passano per `set_device_feature_by_key()` usando il seriale, l'ID prodotto e le chiavi documentate. La beta lascia al client la costruzione delle richieste HTTPS, la verifica TLS e il refresh della sessione.

`light_switch` usa booleani. `brightness` usa interi 1–100 in scrittura. La lettura accetta anche percentuali numeriche in formato stringa e conserva lo stato sconosciuto quando i valori sono illegibili. Un comando con luminosità invia accensione e luminosità in sequenza. Sono due scritture distinte e la prima può riuscire mentre la seconda fallisce. In quel caso si segnala il guasto e si richiede una nuova lettura. L'entità espone gli stati osservati dal cloud senza aggiornare in modo ottimistico.

La funzionalità generica di scrittura del client da sola lascia aperta la scrivibilità di una chiave o un valore letto. Per temperatura, RGB e modalità dinamiche servono la semantica del tipo di dato, l'unità o codifica, l'intervallo, la selezione della modalità e una risposta di stato coerente. Le tre fonti documentano funzioni LAN per videocamere. Per le LB1 resta da identificare un contratto LAN verificabile.

## Collaudo progressivo su una LB1 Color

Usa un'istanza Home Assistant di prova o una finestra di test senza automazioni concorrenti. Annota modello, versione firmware, regione account, versione Home Assistant e versione integrazione.

1. **Rilevamento e disponibilità.** Configura l'account, verifica che compaia la lampadina e confronta l'inventario con l'app. Spegni l'alimentazione della sola lampadina, attendi l'aggiornamento cloud e verifica l'indisponibilità. Ripristina l'alimentazione e verifica il recupero.
2. **Comandi individuali.** Prova accensione, spegnimento e luminosità al 10, 50 e 100%. Registra lo stato fisico, il valore restituito da Home Assistant e il valore mostrato dall'app EZVIZ. Verifica che le altre lampadine siano rimaste nello stato iniziale.
3. **Direzione esterna.** Invia un comando dall'app EZVIZ e uno da Alexa. Attendi due cicli di polling e annota il tempo effettivo fino all'aggiornamento in Home Assistant. Ripeti dopo un riavvio di Home Assistant e verifica che le tre sessioni continuino a rispondere.
4. **Gruppi e scene.** Crea un gruppo di due lampadine e una scena con luminosità diverse. Verifica ogni lampadina separatamente dopo la richiamata della scena, compreso il caso in cui una lampadina sia offline.
5. **Sessione ed errori.** Disconnetti temporaneamente il solo ambiente di test dalla rete e ripristinala. Verifica la disponibilità e la diagnostica. Se una sessione di test viene revocata nei controlli account EZVIZ, verifica che Home Assistant richieda la riautenticazione.
6. **Temperatura e colore.** Agisci dall'app sulle impostazioni di bianco e RGB. Confronta gli attributi osservati attraverso il client autorizzato nel tuo account, senza pubblicare credenziali, seriali o dump grezzi. Un'eventuale implementazione richiede evidenza della scrittura, dell'unità, del readback e dei limiti per modello e firmware.
7. **Effetti, transizioni, LAN.** Verifica le modalità dell'app e la disponibilità di documentazione del produttore per il modello. Implementa un percorso dopo aver confermato il contratto, il comportamento con una lampadina reale e la gestione degli errori. Le scene Home Assistant sono indipendenti dai preset del produttore.

I test CI eseguono il runtime Home Assistant con una configurazione temporanea, l'API sintetica e una verifica della serializzazione delle richieste con il client reale fino al confine del trasporto. Le connessioni Internet sono disabilitate durante i test.
