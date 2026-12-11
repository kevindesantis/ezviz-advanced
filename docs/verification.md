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

## Evidenze successive su LB1 Color

La ricerca pubblica ha individuato due integrazioni MIT indipendenti. Dewsmen pubblica acquisizioni reali già anonimizzate e documenta riscontri end-to-end su una LB1 Color. Akuachi identifica il modello CS-HAL-LB1-LWAW e usa le stesse chiavi per RGB e temperatura. EZVIZ Advanced v0.2 usa queste evidenze per RGB e temperatura dietro un'opzione per lampadina. [Catture di Dewsmen](https://github.com/Dewsmen/ha-ezviz-light/blob/d9b19b01a78aad1f90686a7c650cc53d97e7ef55/examples/README.md) · [Implementazione di Akuachi](https://github.com/akuachi/ha-ezviz-lb1/blob/d56655066695a765d7fb0ad0619bd59a49fe6059/custom_components/ezviz_lb1/light.py)

| Funzione | Evidenza sullo stesso endpoint di scrittura delle funzioni |
| --- | --- |
| RGB | Scrivere `color_rgb` come stringa esadecimale `#RRGGBB` e selezionare `light_mode=color` quando necessario. La cattura in modalità colore corrisponde alla terna RGB riportata da Home Assistant. |
| Bianco | Scrivere `color_temperature` come Kelvin interi e selezionare `light_mode=white` quando necessario. Per l'unità osservata, `dataDesc` annuncia 2700–6500 K a passi di 10 K. Leggere questi limiti dal dispositivo prima di applicarli ad altri firmware. |
| Tonalità e saturazione | La conversione HS → RGB può alimentare la scrittura `color_rgb`. Le fonti consultate non confermano un comando autonomo per tonalità o saturazione. Verificare su hardware la relazione tra colore e luminosità. |
| Effetti | `light_mode` dichiara `white`, `color`, `scene` e `music`. Una cattura mostra la modalità `scene` e i campi JSON `scene` e `scene_conf` contrassegnati come leggibili e scrivibili, con passi, transizione e velocità. Manca una prova pubblica della scrittura di un preset e della sua attivazione, inclusi ordine, persistenza e readback. |
| LAN e transizioni | Le fonti consultate non dimostrano un trasporto LAN per LB1 o un comando di transizione Home Assistant generico. I metodi LAN e saturazione video di pyEzvizApi riguardano le videocamere. |

RGB e temperatura usano lo stesso trasporto cloud di accensione e luminosità. In pyEzvizApi 2.6.0 il client invia un PUT a `/v3/iot-feature/feature/{seriale}/0` con i campi JSON `itemKey`, `productId` e `value`. La modalità e il relativo valore sono scritture distinte. La beta abilita le scritture sulle lampadine selezionate con descrittori compatibili. Per il bianco usa l'intervallo e il passo in Kelvin dichiarati dal dispositivo e arrotonda al passo più vicino. La diagnostica distingue un comando incompleto da uno accettato, e riporta l'ultimo stato osservato. Gli esempi pubblici documentano readback temporaneamente obsoleto dopo una scrittura e un rifiuto su valori di temperatura fuori griglia. Un test sul firmware del proprietario resta necessario. [Riscontri sul dispositivo e sul readback](https://github.com/Dewsmen/ha-ezviz-light/blob/d9b19b01a78aad1f90686a7c650cc53d97e7ef55/README.md)

## Collaudo progressivo su una LB1 Color

Usa un'istanza Home Assistant di prova o una finestra di test senza automazioni concorrenti. Annota modello, versione firmware, regione account, versione Home Assistant e versione integrazione.

1. **Rilevamento e disponibilità.** Configura l'account, verifica che compaia la lampadina e confronta l'inventario con l'app. Spegni l'alimentazione della sola lampadina, attendi l'aggiornamento cloud e verifica l'indisponibilità. Ripristina l'alimentazione e verifica il recupero.
2. **Comandi individuali.** Prova accensione, spegnimento e luminosità al 10, 50 e 100%. Registra lo stato fisico, il valore restituito da Home Assistant e il valore mostrato dall'app EZVIZ. Verifica che le altre lampadine siano rimaste nello stato iniziale.
3. **Direzione esterna.** Invia un comando dall'app EZVIZ e uno da Alexa. Attendi due cicli di polling e annota il tempo effettivo fino all'aggiornamento in Home Assistant. Ripeti dopo un riavvio di Home Assistant e verifica che le tre sessioni continuino a rispondere.
4. **Gruppi e scene.** Crea un gruppo di due lampadine e una scena con luminosità diverse. Verifica ogni lampadina separatamente dopo la richiamata della scena, compreso il caso in cui una lampadina sia offline.
5. **Sessione ed errori.** Disconnetti temporaneamente il solo ambiente di test dalla rete e ripristinala. Verifica la disponibilità e la diagnostica. Se una sessione di test viene revocata nei controlli account EZVIZ, verifica che Home Assistant richieda la riautenticazione.
6. **Temperatura e colore.** Per un collaudo mirato, disabilita il colore sulle altre lampadine nelle opzioni. Parti dal bianco a 50% di luminosità, seleziona un RGB riconoscibile e torna a un bianco caldo. Ripeti il percorso con HS tramite `light.turn_on`. Verifica che il solo comando colore lasci invariata la luminosità visualizzata e prova un valore Kelvin tra due passi. Confronta lampadina, app e Home Assistant dopo due cicli di polling. Ripeti dall'app verso Home Assistant e controlla che una seconda lampadina non abilitata resti inalterata.
7. **Effetti, transizioni, LAN.** Seleziona un effetto nell'app e scarica la diagnostica del singolo dispositivo. Il report mostra la modalità osservata e la presenza dei campi `scene` e `scene_conf`, omettendo preset e payload grezzi. In modalità scena o musica, la modalità colore HA è sconosciuta perché le proprietà RGB e Kelvin memorizzate potrebbero non descrivere la luce effettiva. Per gli effetti restano da accertare la sequenza di attivazione, il significato dei passi e la persistenza. Le scene Home Assistant richiamano stati statici e sono indipendenti dai preset del produttore.

I test CI eseguono il runtime Home Assistant con una configurazione temporanea, l'API sintetica e una verifica della serializzazione delle richieste con il client reale fino al confine del trasporto. Le connessioni Internet sono disabilitate durante i test.

## Collaudo registrato e verifica della v0.3

Il proprietario ha confermato 11 esiti positivi sulla v0.2.0-beta.1 con una LB1 Color, firmware V1.1.0 build 200814. Sono stati provati accensione, spegnimento, luminosità al 20% e al 100%, rosso, verde, blu, bianco caldo, bianco freddo, passaggio da RGB a bianco e sincronizzazione dall'app EZVIZ. Il risultato riguarda quel modello e firmware. La v0.3 mantiene i payload già collaudati.

Nella v0.2 un errore temporaneo della lettura dell'account causava indisponibilità fino alla lettura successiva. Questo meccanismo è compatibile con gli intervalli di circa 31 secondi riportati, senza identificare la risposta o la causa originaria. In v0.3 verifica separatamente una breve interruzione di rete, l'assenza prolungata del cloud e una singola lampadina realmente offline. Confronta gli orari con il conteggio degli errori transitori e con l'attesa cloud nella diagnostica.

Per gli effetti, le catture pubbliche mostrano `scene` e `scene_conf` e riportano `light_mode=scene`. Una seconda integrazione offre una scrittura generica di `light_mode` ma le fonti non mostrano un collaudo che selezioni un preset, lo modifichi o avvii la riproduzione musicale, né definiscono il trasporto dell'audio. La v0.3 mantiene l'osservazione diagnostica. Per il controllo IP locale LB1, i repository consultati usano il client cloud. Il supporto LAN di pyEzvizApi documentato per le videocamere non dimostra lo stesso protocollo sulle lampadine. [Modalità esposte nel codice di Akuachi](https://github.com/akuachi/ha-ezviz-lb1/blob/d56655066695a765d7fb0ad0619bd59a49fe6059/custom_components/ezviz_lb1/light.py) · [Catture pubbliche Dewsmen](https://github.com/Dewsmen/ha-ezviz-light/blob/d9b19b01a78aad1f90686a7c650cc53d97e7ef55/examples/README.md)
