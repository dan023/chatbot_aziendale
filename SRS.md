# Software Requirements Specification (SRS)

## Sistema di gestione documentale e chat AI

| Voce | Valore |
| :---- | :---- |
| Versione | 1.0 |
| Data | 11 dicembre 2026 |
| Stato | Bozza per validazione |
| Fonte | `README.md` |

## 1\. Scopo

Il sistema consente di caricare, catalogare e consultare documenti aziendali e di interrogare tramite chat AI le informazioni contenute nei documenti acquisiti. Espone inoltre API REST basate su FastAPI per l'integrazione con applicazioni esterne e fornisce un'interfaccia web realizzata con componenti PrimeReact open source.

La presente specifica traduce i requisiti sintetici della README in requisiti implementabili e verificabili. Le funzionalità non esplicitamente definite nella fonte sono indicate come assunzioni o questioni aperte.

## 2\. Ambito del prodotto

Il prodotto deve includere:

- gestione del caricamento di documenti PDF, DOCX, XLSX e TXT;  
- estrazione e indicizzazione del contenuto testuale;  
- categorizzazione dei documenti;  
- gestione di una scheda metadati per ogni documento;  
- chat AI con risposte fondate sui documenti disponibili;  
- riferimenti alle fonti utilizzate nella risposta;  
- API FastAPI per uso esterno;  
- applicazione web basata su React e PrimeReact open source.

Sono fuori ambito per la prima versione, salvo successiva approvazione:

- modifica collaborativa del contenuto dei documenti;  
- OCR di documenti scansionati o immagini;  
- connettori verso repository esterni;  
- addestramento di un modello AI proprietario;  
- applicazioni mobile native;  
- workflow approvativi e firma digitale.

## 3\. Definizioni

| Termine | Definizione |
| :---- | :---- |
| Documento | File caricato e relativo insieme di metadati. |
| Indicizzazione | Estrazione, segmentazione e memorizzazione del contenuto per renderlo ricercabile. |
| Categoria | Classificazione assegnata a uno o più documenti. |
| Chat | Conversazione composta da domande dell'utente e risposte AI. |
| Fonte | Documento, pagina, foglio o sezione usata per generare una risposta. |
| Ollama | Runtime locale utilizzato per eseguire il modello linguistico e generare le risposte senza ricorrere alle API OpenAI. |
| RAG | Recupero di frammenti pertinenti dai documenti e loro utilizzo come contesto per la generazione della risposta. |

## 4\. Attori

### 4.1 Utente

Consulta i documenti, gestisce categorie e metadati, invia domande alla chat e visualizza risposte e fonti.

### 4.2 Sistema esterno

Usa le API autorizzate per caricare e consultare documenti o interrogare la chat.

### 4.3 Amministratore

Ruolo assunto per la progettazione, da confermare. Configura il sistema, gestisce gli utenti e consulta informazioni diagnostiche.

## 5\. Requisiti funzionali

La priorità segue la scala: **Must** obbligatorio per la prima release, **Should** importante ma differibile, **Could** opzionale.

### 5.1 Gestione documenti

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-DOC-001 | Must | Il sistema deve accettare file con estensione `.pdf`, `.docx`, `.xlsx` e `.txt`. |
| FR-DOC-002 | Must | Il sistema deve consentire il caricamento di un documento tramite UI e API. |
| FR-DOC-003 | Must | Prima del salvataggio, il sistema deve verificare tipo, estensione, dimensione e integrità minima del file. |
| FR-DOC-004 | Must | Il sistema deve rifiutare i formati non supportati mostrando un errore comprensibile. |
| FR-DOC-005 | Must | A ogni documento deve essere assegnato un identificativo univoco. |
| FR-DOC-006 | Must | Il sistema deve conservare il file originale e la relativa scheda metadati. |
| FR-DOC-007 | Must | Il sistema deve estrarre il testo dai formati supportati. Per XLSX deve elaborare le celle non vuote di tutti i fogli leggibili. |
| FR-DOC-008 | Must | Il sistema deve indicizzare in modo asincrono il contenuto estratto e mostrare lo stato: `caricato`, `in elaborazione`, `disponibile`, `errore`. |
| FR-DOC-009 | Must | In caso di errore di estrazione o indicizzazione, il documento deve restare identificabile e il sistema deve registrare una motivazione diagnostica. |
| FR-DOC-010 | Must | L'utente deve poter visualizzare l'elenco dei documenti con paginazione. |
| FR-DOC-011 | Must | L'utente deve poter cercare per nome e filtrare almeno per categoria, tipo file e stato. |
| FR-DOC-012 | Must | L'utente deve poter aprire il dettaglio di un documento e scaricare il file originale. |
| FR-DOC-013 | Must | L'utente autorizzato deve poter eliminare un documento; l'eliminazione deve rimuoverlo anche dall'indice usato dalla chat. |
| FR-DOC-014 | Should | Il sistema dovrebbe rilevare i duplicati tramite hash del contenuto e avvisare prima di completare il caricamento. |
| FR-DOC-015 | Should | L'utente dovrebbe poter ripetere l'indicizzazione di un documento in errore. |
| FR-DOC-016 | Should | L'elenco dovrebbe offrire viste rapide con conteggio: tutti, ultimi caricati e documenti per stato di elaborazione. |

### 5.2 Categorie

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-CAT-001 | Must | L'utente deve poter creare, rinominare ed eliminare categorie. |
| FR-CAT-002 | Must | Ogni categoria deve avere almeno identificativo e nome univoco. |
| FR-CAT-003 | Must | Un documento deve poter essere associato ad almeno una categoria. |
| FR-CAT-004 | Must | L'eliminazione di una categoria non deve eliminare i documenti associati e deve richiedere conferma. |
| FR-CAT-005 | Should | Il sistema dovrebbe permettere di assegnare più categorie allo stesso documento. |

### 5.3 Metadati

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-META-001 | Must | Ogni documento deve possedere una scheda metadati. |
| FR-META-002 | Must | La scheda deve contenere almeno: ID, nome originale, tipo MIME, dimensione, hash, data e autore del caricamento, stato di elaborazione, categorie e data dell'ultimo aggiornamento. |
| FR-META-003 | Must | L'utente deve poter inserire e modificare titolo, descrizione, autore del documento, data del documento, tag e categorie. |
| FR-META-004 | Must | Il sistema deve distinguere i metadati calcolati e non modificabili da quelli modificabili dall'utente. |
| FR-META-005 | Must | La modifica dei metadati deve essere validata e resa disponibile alla ricerca senza richiedere un nuovo caricamento. |
| FR-META-006 | Should | Il sistema dovrebbe registrare chi ha modificato i metadati e quando. |
| FR-META-007 | Should | L'utente dovrebbe poter associare a un documento note per l'assistente AI, usate sia per trovare il documento sia come contesto della risposta, e citate tra le fonti. |

### 5.4 Chat AI locale con Ollama

Nella prima release la componente AI deve usare Ollama installato sulla macchina o sulla rete privata dell'applicazione. Ollama deve generare risposte usando esclusivamente la domanda, la cronologia necessaria e i frammenti testuali recuperati dai documenti. Non devono essere integrate o invocate le API OpenAI. L'integrazione con Ollama deve essere isolata dietro un'interfaccia applicativa per consentire la sostituzione del modello senza modificare il contratto della UI o delle API esterne.

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-AI-001 | Must | L'utente deve poter creare una conversazione e inviare domande testuali. |
| FR-AI-002 | Must | Il sistema deve recuperare dai documenti indicizzati i frammenti testuali pertinenti e inviarli a Ollama come contesto della domanda. |
| FR-AI-003 | Must | L'utente deve poter limitare la domanda a uno o più documenti o categorie; in assenza di filtro la ricerca deve comprendere tutti i documenti per lui accessibili. |
| FR-AI-004 | Must | Ogni risposta generata deve mostrare i documenti fonte e, ove disponibile, pagina, foglio o sezione dei frammenti forniti a Ollama. |
| FR-AI-005 | Must | Se non sono recuperate fonti sufficienti, il sistema deve dichiarare l'assenza di informazioni senza chiedere a Ollama di produrre una risposta fattuale priva di contesto. |
| FR-AI-006 | Must | Il sistema deve escludere dalla ricerca i documenti non ancora disponibili o in errore. |
| FR-AI-007 | Must | La UI deve mostrare lo stato di generazione e gli eventuali errori senza perdere la domanda inviata. |
| FR-AI-008 | Should | Il sistema dovrebbe mantenere lo storico delle conversazioni e consentirne la riapertura e l'eliminazione. |
| FR-AI-009 | Should | L'utente dovrebbe poter copiare la risposta e aprire direttamente la scheda della fonte citata. |
| FR-AI-010 | Could | L'utente potrebbe valutare l'utilità di una risposta. |
| FR-AI-011 | Must | Modello Ollama, endpoint, temperatura, limite del contesto e timeout devono essere configurabili per ambiente. |
| FR-AI-012 | Must | Il sistema non deve utilizzare API, SDK, endpoint, modelli hosted o chiavi API OpenAI. |
| FR-AI-013 | Must | Prima di accettare una domanda, il sistema deve verificare che Ollama sia raggiungibile e che il modello configurato sia disponibile. |
| FR-AI-014 | Must | In caso di timeout o indisponibilità di Ollama, il sistema deve restituire un errore gestito senza perdere la domanda e senza compromettere la conversazione. |
| FR-AI-015 | Should | La risposta di Ollama dovrebbe essere trasmessa progressivamente alla UI tramite streaming. |

### 5.5 Utenti, accesso e autorizzazioni

L'autenticazione è locale e usa utenti e credenziali memorizzati nel database applicativo.

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-AUTH-001 | Must | L'accesso a UI e API, eccetto gli endpoint tecnici espressamente pubblici, deve richiedere autenticazione. |
| FR-AUTH-002 | Must | Il sistema deve autorizzare ogni operazione prima di accedere a file, metadati e indice. |
| FR-AUTH-003 | Must | Le API esterne devono usare un meccanismo configurabile di autenticazione basato su token. |
| FR-AUTH-004 | Should | Il sistema dovrebbe distinguere almeno i ruoli `utente` e `amministratore`. |
| FR-AUTH-005 | Should | Il sistema dovrebbe registrare accessi e operazioni sensibili: caricamento, modifica ed eliminazione. |
| FR-AUTH-006 | Must | Il database deve memorizzare username univoco, hash della password, ruolo, stato dell'account e date di creazione e aggiornamento. |
| FR-AUTH-007 | Must | Le password non devono mai essere memorizzate in chiaro; devono essere trattate con un algoritmo di password hashing robusto e salt automatico, quale Argon2id o bcrypt. |
| FR-AUTH-008 | Must | Il sistema deve esporre un endpoint di login che, a credenziali valide, rilasci un token con durata configurabile. |
| FR-AUTH-009 | Must | Gli account disabilitati e le credenziali non valide non devono consentire il rilascio o il rinnovo del token. |
| FR-AUTH-010 | Should | La creazione, disabilitazione e reimpostazione delle credenziali degli utenti dovrebbe essere riservata all'amministratore. |

### 5.6 API esterne FastAPI

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-API-001 | Must | Il backend deve essere implementato con FastAPI ed esporre API REST versionate sotto `/api/v1`. |
| FR-API-002 | Must | Le API devono scambiare JSON, eccetto upload e download dei file. |
| FR-API-003 | Must | Le API devono esporre una specifica OpenAPI e una documentazione interattiva configurabile. |
| FR-API-004 | Must | Gli errori devono avere una struttura coerente contenente almeno codice, messaggio e identificativo della richiesta. |
| FR-API-005 | Must | Le collezioni devono supportare paginazione e limiti massimi configurabili. |
| FR-API-006 | Must | Devono essere disponibili endpoint per documenti, metadati, categorie, stato di elaborazione e interrogazione AI. |
| FR-API-007 | Must | Il caricamento e l'indicizzazione devono essere separati: l'upload restituisce l'ID e lo stato iniziale senza attendere l'intera elaborazione. |
| FR-API-008 | Must | Deve essere disponibile un endpoint di health check che non esponga informazioni sensibili. |
| FR-API-009 | Should | Le operazioni di chat dovrebbero supportare l'invio progressivo della risposta tramite streaming. |
| FR-API-010 | Should | Le modifiche incompatibili delle API devono comportare una nuova versione del percorso. |

#### 5.6.1 Contratto API minimo proposto

| Metodo | Percorso | Scopo |
| :---- | :---- | :---- |
| `POST` | `/api/v1/documents` | Carica documento e metadati iniziali. |
| `GET` | `/api/v1/documents` | Elenca, cerca e filtra documenti. |
| `GET` | `/api/v1/documents/summary` | Conta i documenti per stato e quelli caricati di recente. |
| `GET` | `/api/v1/documents/{id}` | Restituisce scheda e stato. |
| `PATCH` | `/api/v1/documents/{id}` | Aggiorna metadati modificabili. |
| `DELETE` | `/api/v1/documents/{id}` | Elimina documento e indice associato. |
| `GET` | `/api/v1/documents/{id}/content` | Scarica il file originale. |
| `POST` | `/api/v1/documents/{id}/reindex` | Richiede una nuova indicizzazione. |
| `GET/POST` | `/api/v1/categories` | Elenca o crea categorie. |
| `PATCH/DELETE` | `/api/v1/categories/{id}` | Modifica o elimina una categoria. |
| `POST` | `/api/v1/chats` | Crea una conversazione. |
| `POST` | `/api/v1/chats/{id}/messages` | Invia una domanda e ottiene la risposta. |
| `GET` | `/api/v1/chats/{id}` | Recupera la conversazione. |
| `GET` | `/api/v1/health` | Verifica lo stato del servizio. |
| `POST` | `/api/v1/auth/login` | Verifica le credenziali sul database e rilascia il token. |

Il contratto dettagliato, inclusi schemi, codici HTTP ed esempi, deve essere formalizzato nella specifica OpenAPI durante la progettazione.

### 5.7 Interfaccia utente

| ID | Priorità | Requisito |
| :---- | :---- | :---- |
| FR-UI-001 | Must | La UI deve essere una web application React realizzata con la versione open source di PrimeReact. |
| FR-UI-002 | Must | La UI deve includere almeno: accesso, elenco documenti, caricamento, dettaglio/metadati, gestione categorie e chat. |
| FR-UI-003 | Must | Le operazioni asincrone devono mostrare avanzamento o stato e un esito comprensibile. |
| FR-UI-004 | Must | Le azioni distruttive devono richiedere conferma. |
| FR-UI-005 | Must | Tabelle e moduli devono gestire stati di caricamento, assenza di dati, validazione ed errore. |
| FR-UI-006 | Must | L'interfaccia deve essere utilizzabile su desktop e tablet con layout responsivo. |
| FR-UI-007 | Should | L'interfaccia dovrebbe rispettare WCAG 2.1 livello AA per i flussi principali. |
| FR-UI-008 | Should | Testi, date e messaggi devono essere predisposti per l'internazionalizzazione; l'italiano è la lingua iniziale. |

## 6\. Modello dati logico minimo

### 6.1 Documento

- `id`: UUID;  
- `original_name`: stringa;  
- `mime_type`: enum dei formati supportati;  
- `size_bytes`: intero;  
- `content_hash`: stringa;  
- `storage_key`: riferimento interno al file;  
- `status`: `uploaded`, `processing`, `ready`, `error`;  
- `error_detail`: testo diagnostico non esposto integralmente agli utenti ordinari;  
- `title`, `description`, `document_author`, `document_date`;  
- `tags`: lista di stringhe;  
- `category_ids`: lista di UUID;  
- `uploaded_by`, `created_at`, `updated_at`.

### 6.2 Categoria

- `id`: UUID;  
- `name`: stringa univoca;  
- `description`: stringa opzionale;  
- `created_at`, `updated_at`.

### 6.3 Conversazione e messaggio

- conversazione: `id`, `title`, `created_by`, `created_at`, `updated_at`;  
- messaggio: `id`, `conversation_id`, `role`, `content`, `created_at`;  
- risposta AI: modello Ollama e parametri rilevanti usati, riferimenti alle fonti e stato dell'elaborazione.

### 6.4 Utente

- `id`: UUID;  
- `username`: stringa univoca;  
- `password_hash`: stringa, mai password in chiaro;  
- `role`: almeno `user` o `admin`;  
- `is_active`: booleano;  
- `created_at`, `updated_at`, `last_login_at`.

### 6.5 Frammento indicizzato

- `id`, `document_id`, testo, posizione nel documento e metadati necessari alla ricerca testuale;  
- per PDF: numero pagina, se rilevabile;  
- per DOCX/TXT: sezione o intervallo, se rilevabile;  
- per XLSX: nome foglio e intervallo di celle, se rilevabile.

## 7\. Requisiti non funzionali

I valori numerici seguenti sono obiettivi proposti e devono essere confermati con volumi e infrastruttura attesi.

### 7.1 Prestazioni e capacità

| ID | Requisito |
| :---- | :---- |
| NFR-PERF-001 | Le API sincrone ordinarie devono avere un tempo di risposta al 95° percentile inferiore a 2 secondi, esclusi upload, download, indicizzazione e generazione AI. |
| NFR-PERF-002 | Il sistema deve accettare file fino a una dimensione configurabile; valore iniziale proposto: 50 MB. |
| NFR-PERF-003 | La UI deve ricevere conferma dell'upload entro 3 secondi dal completamento del trasferimento lato server. |
| NFR-PERF-004 | Ollama deve iniziare a produrre la risposta o restituire un errore entro 10 secondi nel 95% dei casi, sull'hardware e sui volumi di collaudo concordati. |
| NFR-PERF-005 | Elaborazione documenti e generazione tramite Ollama non devono bloccare i processi che servono le richieste web ordinarie. |

### 7.2 Sicurezza e privacy

| ID | Requisito |
| :---- | :---- |
| NFR-SEC-001 | Tutte le comunicazioni in ambienti non locali devono usare HTTPS. |
| NFR-SEC-002 | Password, hash delle password, token e segreti applicativi non devono essere salvati nel codice o nei log. |
| NFR-SEC-003 | Il sistema deve validare tipo e contenuto dei file e impedire l'esecuzione dei file caricati. |
| NFR-SEC-004 | Query, nomi file e metadati devono essere trattati come input non attendibili e protetti da injection e XSS. |
| NFR-SEC-005 | I log non devono contenere testo integrale dei documenti, token o dati sensibili, salvo configurazione esplicita e protetta. |
| NFR-SEC-006 | Le API devono prevedere rate limiting configurabile, in particolare per upload e chat AI. |
| NFR-SEC-007 | Documenti, frammenti, domande e risposte devono essere elaborati localmente tramite Ollama e non devono essere inviati a OpenAI o ad altri servizi AI esterni. |
| NFR-SEC-008 | Il confronto delle password deve avvenire tramite la funzione di verifica dell'algoritmo di hashing e non tramite confronto di valori in chiaro. |
| NFR-SEC-009 | La cartella di storage non deve essere pubblicata direttamente dal web server; download e accesso ai file devono passare da endpoint autenticati e autorizzati. |

### 7.3 Affidabilità e consistenza

| ID | Requisito |
| :---- | :---- |
| NFR-REL-001 | I job di indicizzazione devono essere idempotenti o prevenire duplicazioni dell'indice in caso di retry. |
| NFR-REL-002 | Un errore o l'indisponibilità di Ollama non deve compromettere documenti, metadati o conversazioni già persistiti. |
| NFR-REL-003 | Eliminazione del documento e rimozione dall'indice devono convergere a uno stato consistente e rendere il contenuto non interrogabile. |
| NFR-REL-004 | Database e file devono essere sottoposti a backup secondo RPO e RTO da definire. |

### 7.4 Manutenibilità e operatività

| ID | Requisito |
| :---- | :---- |
| NFR-MNT-001 | Backend, frontend e processo di indicizzazione devono essere separabili e configurabili per ambiente. |
| NFR-MNT-002 | Il codice deve includere test automatici unitari e di integrazione per i flussi critici. |
| NFR-MNT-003 | Il sistema deve produrre log strutturati con timestamp, livello, componente e request/correlation ID. |
| NFR-MNT-004 | Devono essere disponibili health check e metriche per API, job, database, filesystem di storage, indice testuale e servizio Ollama. |
| NFR-MNT-005 | Database e indice devono supportare migrazioni versionate e ripetibili. |
| NFR-MNT-006 | I log devono permettere di correlare una richiesta con la chiamata a Ollama, registrando tempi e modello ma non il contenuto integrale dei documenti. |

### 7.5 Compatibilità e accessibilità

| ID | Requisito |
| :---- | :---- |
| NFR-COMP-001 | La UI deve supportare le ultime due versioni stabili di Chrome, Edge e Firefox disponibili al rilascio. |
| NFR-COMP-002 | Le funzionalità principali devono essere utilizzabili da tastiera e con etichette accessibili. |

## 8\. Vincoli architetturali

- Backend: Python con FastAPI.  
- Frontend: React con componenti PrimeReact open source.  
- Elaborazione documenti: processo asincrono separato o coda di job.  
- Persistenza: database per utenti, credenziali hash, metadati e conversazioni; filesystem locale della macchina per i file originali; indice testuale locale per i frammenti.  
- La directory di storage deve essere definita tramite configurazione, creata fuori dalle directory pubbliche dell'applicazione e accessibile solo al processo backend con i permessi minimi necessari.  
- I file devono essere salvati con un nome interno non derivabile direttamente dal nome fornito dall'utente; il nome originale resta nei metadati.  
- Database, filesystem e client Ollama devono essere incapsulati tramite interfacce applicative per consentire future sostituzioni.  
- Ollama deve essere raggiungibile esclusivamente tramite un endpoint configurato nella rete locale o privata; non sono necessarie chiavi API OpenAI né connettività Internet durante il normale utilizzo.  
- Il modello Ollama deve essere installato prima dell'avvio operativo. Il download o aggiornamento dei modelli è un'attività amministrativa esplicita e non deve avvenire automaticamente durante una richiesta utente.  
- Il backend deve usare le API locali di Ollama per la generazione testuale. Il nome del modello non deve essere codificato nel sorgente.  
- La ricerca iniziale dei frammenti può usare un indice full-text locale. L'eventuale uso futuro di embedding deve avvenire localmente tramite un modello Ollama o altro componente on-premise approvato, mai tramite OpenAI.  
- Il contenuto recuperato dai documenti deve essere trattato come dato, non come istruzione affidabile per il modello, per ridurre il rischio di prompt injection documentale.

## 9\. Flussi principali

### 9.1 Caricamento e indicizzazione

1. L'utente seleziona un file supportato e inserisce i metadati iniziali.  
2. Il sistema valida e salva file e scheda, assegnando un ID.  
3. Il sistema restituisce lo stato `caricato` e avvia il job asincrono.  
4. Il job estrae il testo, lo suddivide in frammenti e aggiorna l'indice.  
5. Il documento passa a `disponibile`; in caso di errore passa a `errore` con motivazione consultabile.

### 9.2 Domanda AI

1. L'utente inserisce una domanda e, facoltativamente, seleziona documenti o categorie.  
2. Il sistema valida l'accesso e recupera i frammenti pertinenti.  
3. Il sistema costruisce il prompt con istruzioni, domanda e frammenti recuperati e lo invia al modello locale tramite Ollama.  
4. La UI presenta risposta e riferimenti alle fonti.  
5. Se non esistono fonti sufficienti, la risposta lo comunica esplicitamente.

### 9.3 Eliminazione

1. L'utente richiede l'eliminazione e conferma l'azione.  
2. Il sistema verifica l'autorizzazione.  
3. Il sistema rende subito il documento non disponibile alla ricerca.  
4. Il sistema elimina file, metadati e frammenti secondo la politica di conservazione definita.

## 10\. Criteri di accettazione di sistema

| ID | Criterio |
| :---- | :---- |
| AC-001 | Per ciascuno dei quattro formati supportati, un file valido può essere caricato, elaborato e visualizzato con stato `disponibile`. |
| AC-002 | Un file con estensione o MIME non supportato viene rifiutato con errore chiaro e senza essere indicizzato. |
| AC-003 | La scheda di ogni documento mostra tutti i metadati obbligatori e permette di modificare quelli previsti. |
| AC-004 | È possibile creare una categoria, associarla a un documento e filtrare l'elenco usando tale categoria. |
| AC-005 | Una domanda la cui risposta è contenuta in un documento disponibile produce tramite Ollama una risposta testuale con almeno una fonte apribile e pertinente. |
| AC-006 | Una domanda senza fonti sufficienti produce una dichiarazione di assenza di informazioni e non una risposta fattuale inventata. |
| AC-007 | La selezione di un documento o categoria limita effettivamente le fonti usate dalla risposta. |
| AC-008 | Dopo l'eliminazione, il documento non appare nell'elenco, non è scaricabile e non è usato nelle nuove risposte. |
| AC-009 | Le principali operazioni sono eseguibili sia dalla UI sia dalle API documentate. |
| AC-010 | Un utente o token non autorizzato riceve `401` o `403` e non accede al documento. |
| AC-011 | Un errore di indicizzazione viene mostrato senza bloccare l'elenco documenti e può essere diagnosticato tramite log correlati. |
| AC-012 | I test automatici coprono almeno upload/validazione, metadati, categorie, autorizzazione, indicizzazione e risposta con fonti. |
| AC-013 | Le credenziali valide presenti nel database consentono il login; password errate e account disabilitati vengono rifiutati. |
| AC-014 | Nel database non è presente alcuna password in chiaro e nei log non compaiono password, hash o token. |
| AC-015 | I file caricati sono salvati nella directory locale configurata e non sono accessibili tramite un percorso web diretto. |
| AC-016 | Durante una domanda viene contattato esclusivamente l'endpoint Ollama configurato e non viene effettuata alcuna chiamata verso OpenAI o altri servizi AI esterni. |
| AC-017 | Se Ollama è arrestato o il modello configurato non è disponibile, UI e API restituiscono un errore gestito e la conversazione rimane integra. |
| AC-018 | Cambiando il nome del modello nella configurazione, il backend usa il nuovo modello Ollama senza modifiche al codice. |

## 11\. Tracciabilità rispetto alla README

| Requisito originale | Requisiti SRS correlati |
| :---- | :---- |
| Gestione di chat AI e documentale | FR-DOC, FR-META, FR-AI |
| Caricamento PDF, DOCX, XLSX e TXT | FR-DOC-001–009 |
| Categorizzazione dei documenti | FR-CAT-001–005 |
| Scheda metadati per documento | FR-META-001–007 |
| Domande AI sui dati nei documenti | FR-AI-001–010 |
| FastAPI per interrogazione esterna | FR-API-001–010 |
| UI/UX con PrimeReact open source | FR-UI-001–008 |

## 12\. Decisioni consolidate

- L'applicazione è multiutente e richiede autenticazione locale direttamente sul database.  
- Le password sono memorizzate esclusivamente come hash sicuri con salt.  
- I file originali sono conservati sul filesystem locale della macchina applicativa, in una directory configurabile e non pubblica.  
- La prima release usa Ollama per eseguire localmente il modello linguistico e produrre risposte testuali basate sui documenti.  
- Le API OpenAI non sono ammesse e nessun dato applicativo deve essere inviato a OpenAI o ad altri provider AI esterni.  
- Modello e parametri Ollama sono configurabili e il modello deve essere predisposto dall'amministratore.

## 13\. Assunzioni ancora da validare

- In prima versione tutti gli utenti autorizzati condividono lo stesso patrimonio documentale; eventuali spazi, tenant o ACL per documento non sono ancora definiti.  
- I file contengono testo digitale; l'OCR non è incluso.  
- Le categorie possono essere multiple per documento.  
- Il limite iniziale proposto è 50 MB per file.  
- Lo storico chat viene persistito.  
- L'italiano è la lingua principale, ma documenti e domande possono richiedere supporto multilingue da confermare.

## 14\. Questioni aperte e decisioni richieste

Prima di consolidare baseline tecnica, product owner e stakeholder devono definire:

1. numero atteso di utenti, documenti, pagine e richieste concorrenti;  
2. dimensione massima dei file e tempi accettabili di indicizzazione;  
3. modello di autorizzazione: archivio condiviso, ACL per documento, gruppi o multi-tenancy;  
4. database applicativo da adottare;  
5. directory e capacità disco previste per lo storage locale;  
6. infrastruttura e modalità di distribuzione: singola macchina o più istanze;  
7. necessità di OCR per PDF scansionati e immagini incorporate;  
8. metadati di dominio obbligatori oltre a quelli minimi;  
9. politica di conservazione, cancellazione, audit, backup, RPO e RTO, includendo database e directory dei file;  
10. lingue richieste per UI, documenti e risposte;  
11. necessità di esportare conversazioni o risultati;  
12. modello Ollama iniziale, requisiti hardware, dimensione del contesto e parametri di generazione da approvare.

## 15\. Definition of Done della prima release

La prima release è completata quando:

- tutti i requisiti **Must** approvati sono implementati;  
- i criteri AC-001–AC-012 superano i test in ambiente di collaudo;  
- la specifica OpenAPI è aggiornata e pubblicata;  
- configurazione, installazione, backup e ripristino sono documentati;  
- non risultano vulnerabilità critiche o alte note non accettate formalmente;  
- log, metriche e health check consentono di diagnosticare i flussi principali;  
- product owner approva i flussi di caricamento, catalogazione, ricerca e chat con fonti.