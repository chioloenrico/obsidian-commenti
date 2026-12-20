# Commenti

Un plugin di Obsidian per commentare il testo come in Google Docs: selezioni una frase, ci scrivi sopra un commento, e la frase resta evidenziata in giallo.

L'ho scritto per lavorare con un LLM sui miei testi. Invece di chiedergli di riscrivere tutto, gli lascio i commenti nei punti precisi in cui una frase non funziona, manca un dato o va cambiato qualcosa. Lui li legge tutti in una passata, interviene solo lì e chiude ogni commento dicendo cosa ha cambiato.

La nota resta pulita, perché nel markdown non finisce niente. I commenti stanno in un file JSON a parte, sotto `.commenti/` nella radice del vault, con lo stesso percorso della nota più `.json`.

## Installazione

In Obsidian apri Impostazioni → Plugin della community, cerca «Commenti», installalo e attivalo. Poi, nelle impostazioni del plugin, scrivi il tuo nome come autore.

Lo script `commenti.py` serve solo all'agente e Obsidian non lo scarica insieme al plugin: lo prendi dall'[ultima release](https://github.com/chioloenrico/obsidian-commenti/releases/latest) e lo copi in `.obsidian/plugins/commenti/`. Chiede Python 3, senza librerie esterne.

Per installare il plugin a mano, copia `main.js`, `manifest.json` e `styles.css` della release nella stessa cartella, poi ricarica l'elenco dei plugin e attiva «Commenti».

## Commentare in Obsidian

- Selezioni il testo, poi tasto destro e «Aggiungi commento». Funziona anche dalla tavolozza dei comandi, cercando «Commenti», e se vuoi una scorciatoia la assegni da Impostazioni → Tasti di scelta rapida.
- Cliccando su un testo evidenziato si apre un fumetto da cui modifichi, risolvi o elimini il commento. Se più commenti cadono sullo stesso punto, il fumetto li mostra tutti.
- L'icona a fumetto nella barra laterale apre il pannello con tutti i commenti della nota.

L'evidenziazione si vede in modalità modifica, non in lettura. Il pannello funziona in tutte e due.

## Far lavorare l'agente sui commenti

L'agente (Claude Code, Codex o un altro che lancia comandi nel terminale) usa `commenti.py` dalla radice del vault:

```sh
P=.obsidian/plugins/commenti/commenti.py
python3 $P lista --nota "La mia nota" --contesto 2      # i commenti aperti, con le righe intorno
python3 $P rispondi <id> "cosa ho cambiato"             # annota cosa è stato fatto
python3 $P risolvi <id> [<id> ...]                      # chiude i commenti lavorati
python3 $P orfani                                        # commenti la cui frase non c'è più
```

Anche l'agente può commentare, per esempio quando gli chiedi di rileggere un testo senza riscriverlo:

```sh
python3 $P aggiungi --nota "La mia nota" --cita "frase esatta" "cosa non funziona"
python3 $P aggiungi --nota "La mia nota" --file commenti.json   # [{"cita": "...", "testo": "..."}]
```

La citazione deve comparire una volta sola nella nota, altrimenti lo script non salva niente e dice quale non ha trovato. I commenti dell'agente sono firmati `Claude` (si cambia con `--autore`) e compaiono in Obsidian dopo pochi secondi, senza riaprire la nota.

Nel file di istruzioni dell'agente (`CLAUDE.md`, `AGENTS.md`) basta una riga che dica di leggere i commenti con `lista`, lavorarli tutti e chiuderli con `rispondi` e `risolvi`.

## Cosa succede quando il testo cambia

Un commento non ricorda una posizione ma tre pezzi di testo: la frase citata, i 48 caratteri prima e i 48 dopo. Quando la nota cambia, il plugin ritrova la frase cercando prima frase e contesto insieme, poi la frase da sola, e se compare più volte sceglie quella col contesto più simile.

Riscrivere il resto della nota quindi non sposta il commento. Riscrivere la frase commentata invece lo lascia orfano, ed è voluto: se la frase è cambiata, il commento è stato lavorato, e `orfani` li mostra tutti insieme.

## Limiti

- Niente evidenziazione in modalità lettura.
- Un commento ha una risposta sola, non un thread.
- Se rinomini una nota il file dei commenti la segue. Se la cancelli il file resta, e `orfani` lo segnala.

## Licenza

MIT.
