'use strict';

const { Plugin, ItemView, Modal, Notice, MarkdownView, TFile, PluginSettingTab, Setting } = require('obsidian');
const { EditorView, Decoration, ViewPlugin } = require('@codemirror/view');
const { StateEffect } = require('@codemirror/state');

const TIPO_VISTA = 'commenti-pannello';
const CARTELLA = '.commenti';
const CONTESTO = 48;

const IMPOSTAZIONI_DEFAULT = {
  autore: 'Io',
  mostraRisolti: false
};

/* ------------------------------------------------------------------ */
/* Ancoraggio: ritrova nel testo la porzione a cui il commento si lega */
/* ------------------------------------------------------------------ */

function suffissoComune(a, b) {
  let n = 0;
  while (n < a.length && n < b.length && a[a.length - 1 - n] === b[b.length - 1 - n]) n++;
  return n;
}

function prefissoComune(a, b) {
  let n = 0;
  while (n < a.length && n < b.length && a[n] === b[n]) n++;
  return n;
}

function trovaAncora(testo, c) {
  if (!c.quote) return null;
  const pre = c.prefix || '';
  const suf = c.suffix || '';

  // 1. contesto completo: la corrispondenza piu' affidabile
  if (pre || suf) {
    const intero = pre + c.quote + suf;
    const i = testo.indexOf(intero);
    if (i !== -1) return { from: i + pre.length, to: i + pre.length + c.quote.length };
  }

  // 2. tutte le occorrenze della citazione, scelta per somiglianza di contesto
  const posizioni = [];
  let i = testo.indexOf(c.quote);
  while (i !== -1 && posizioni.length < 200) {
    posizioni.push(i);
    i = testo.indexOf(c.quote, i + 1);
  }
  if (posizioni.length === 0) return null;
  if (posizioni.length === 1) return { from: posizioni[0], to: posizioni[0] + c.quote.length };

  let migliore = posizioni[0];
  let punteggio = -1;
  for (const p of posizioni) {
    const primaDi = testo.slice(Math.max(0, p - pre.length), p);
    const dopoDi = testo.slice(p + c.quote.length, p + c.quote.length + suf.length);
    const s = suffissoComune(primaDi, pre) + prefissoComune(dopoDi, suf);
    if (s > punteggio) { punteggio = s; migliore = p; }
  }
  return { from: migliore, to: migliore + c.quote.length };
}

/* ------------------------------------------------------------------ */
/* Evidenziazione nell'editor                                          */
/* ------------------------------------------------------------------ */

const effettoAggiorna = StateEffect.define();

function fileDellaVista(app, view) {
  let trovato = null;
  app.workspace.iterateAllLeaves((leaf) => {
    const v = leaf.view;
    if (!trovato && v instanceof MarkdownView && v.editor && v.editor.cm === view) trovato = v.file;
  });
  return trovato;
}

function estensioneEvidenziazione(plugin) {
  return ViewPlugin.fromClass(
    class {
      constructor(view) {
        this.decorations = this.calcola(view);
      }
      update(aggiornamento) {
        const richiesto = aggiornamento.transactions.some((tr) =>
          tr.effects.some((e) => e.is(effettoAggiorna))
        );
        if (aggiornamento.docChanged || aggiornamento.viewportChanged || richiesto) {
          this.decorations = this.calcola(aggiornamento.view);
        }
      }
      calcola(view) {
        const file = fileDellaVista(plugin.app, view);
        if (!file) return Decoration.none;
        const commenti = plugin.cache.get(file.path) || [];
        if (commenti.length === 0) return Decoration.none;
        const testo = view.state.doc.toString();
        const range = [];
        for (const c of commenti) {
          if (c.stato === 'risolto' && !plugin.impostazioni.mostraRisolti) continue;
          const a = trovaAncora(testo, c);
          if (!a || a.to <= a.from || a.to > testo.length) continue;
          range.push(
            Decoration.mark({
              class: c.stato === 'risolto' ? 'commento-ancora commento-ancora-risolto' : 'commento-ancora',
              attributes: { 'data-commento': c.id }
            }).range(a.from, a.to)
          );
        }
        return Decoration.set(range, true);
      }
    },
    { decorations: (v) => v.decorations }
  );
}

/* ------------------------------------------------------------------ */
/* Modale di inserimento                                               */
/* ------------------------------------------------------------------ */

class ModaleCommento extends Modal {
  constructor(app, opzioni) {
    super(app);
    this.citazione = opzioni.citazione || '';
    this.valore = opzioni.valore || '';
    this.titolo = opzioni.titolo || 'Nuovo commento';
    this.onConferma = opzioni.onConferma;
  }

  onOpen() {
    const { contentEl } = this;
    contentEl.addClass('commenti-modale');
    contentEl.createEl('h3', { text: this.titolo });

    if (this.citazione) {
      const q = contentEl.createDiv({ cls: 'commenti-modale-citazione' });
      q.setText(this.citazione.length > 400 ? this.citazione.slice(0, 400) + '...' : this.citazione);
    }

    const area = contentEl.createEl('textarea', { cls: 'commenti-modale-testo' });
    area.value = this.valore;
    area.rows = 6;
    area.placeholder = 'Cosa non va, o cosa manca.';
    window.setTimeout(() => area.focus(), 0);

    const barra = contentEl.createDiv({ cls: 'commenti-modale-barra' });
    barra.createSpan({ cls: 'commenti-modale-aiuto', text: 'Cmd+Invio per salvare' });
    const salva = barra.createEl('button', { text: 'Salva', cls: 'mod-cta' });

    const conferma = () => {
      const testo = area.value.trim();
      if (!testo) { new Notice('Commento vuoto.'); return; }
      this.close();
      this.onConferma(testo);
    };

    salva.addEventListener('click', conferma);
    area.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); conferma(); }
    });
  }

  onClose() {
    this.contentEl.empty();
  }
}

/* ------------------------------------------------------------------ */
/* Fumetto sul testo evidenziato                                       */
/* ------------------------------------------------------------------ */

class Fumetto {
  constructor(plugin) {
    this.plugin = plugin;
    this.el = null;
    this.scollega = [];
  }

  chiudi() {
    if (!this.el) return;
    this.el.remove();
    this.el = null;
    for (const f of this.scollega) f();
    this.scollega = [];
  }

  apri(x, y, file, commenti) {
    this.chiudi();
    const el = document.body.createDiv({ cls: 'commenti-fumetto' });
    this.el = el;
    for (const c of commenti) this.disegnaVoce(el, file, c);

    // posiziona sotto il click, e sopra se sotto non ci sta
    el.style.visibility = 'hidden';
    el.style.left = '0px';
    el.style.top = '0px';
    const r = el.getBoundingClientRect();
    const sinistra = Math.min(Math.max(8, x - 24), Math.max(8, window.innerWidth - r.width - 8));
    const alto = y + 18 + r.height > window.innerHeight ? Math.max(8, y - 14 - r.height) : y + 18;
    el.style.left = sinistra + 'px';
    el.style.top = alto + 'px';
    el.style.visibility = '';

    const fuori = (evt) => { if (this.el && !this.el.contains(evt.target)) this.chiudi(); };
    const tasto = (evt) => { if (evt.key === 'Escape') this.chiudi(); };
    const via = () => this.chiudi();
    window.setTimeout(() => {
      if (!this.el) return;
      document.addEventListener('mousedown', fuori, true);
      document.addEventListener('keydown', tasto, true);
      window.addEventListener('wheel', via, true);
      window.addEventListener('resize', via, true);
      this.scollega.push(
        () => document.removeEventListener('mousedown', fuori, true),
        () => document.removeEventListener('keydown', tasto, true),
        () => window.removeEventListener('wheel', via, true),
        () => window.removeEventListener('resize', via, true)
      );
    }, 0);
  }

  disegnaVoce(padre, file, c) {
    const voce = padre.createDiv({
      cls: 'commenti-fumetto-voce' + (c.stato === 'risolto' ? ' commenti-fumetto-risolta' : '')
    });

    voce.createDiv({
      cls: 'commenti-fumetto-citazione',
      text: c.quote.length > 120 ? c.quote.slice(0, 120) + '...' : c.quote
    });

    const testo = voce.createDiv({ cls: 'commenti-fumetto-testo', text: c.testo });

    voce.createDiv({
      cls: 'commenti-fumetto-meta',
      text: `${c.autore || ''} - ${(c.creato || '').slice(0, 10)}${c.stato === 'risolto' ? ' - risolto' : ''}`
    });

    if (c.risposta) voce.createDiv({ cls: 'commenti-fumetto-risposta', text: 'Fatto: ' + c.risposta });

    const azioni = voce.createDiv({ cls: 'commenti-fumetto-azioni' });

    const modifica = azioni.createEl('button', { cls: 'mod-cta', text: 'Modifica' });
    modifica.addEventListener('click', () => {
      testo.hide();
      azioni.hide();

      const area = voce.createEl('textarea', { cls: 'commenti-fumetto-area' });
      area.value = c.testo;
      area.rows = 4;
      window.setTimeout(() => { area.focus(); area.select(); }, 0);

      const barra = voce.createDiv({ cls: 'commenti-fumetto-azioni' });
      barra.createSpan({ cls: 'commenti-fumetto-aiuto', text: 'Cmd+Invio' });
      const salva = barra.createEl('button', { cls: 'mod-cta', text: 'Salva' });
      const annulla = barra.createEl('button', { text: 'Annulla' });

      const esci = () => { area.remove(); barra.remove(); testo.show(); azioni.show(); };
      annulla.addEventListener('click', esci);

      const conferma = async () => {
        const nuovo = area.value.trim();
        if (!nuovo) { new Notice('Commento vuoto.'); return; }
        await this.plugin.modificaCommento(file.path, c.id, nuovo);
        c.testo = nuovo;
        testo.setText(nuovo);
        esci();
        await this.plugin.ridisegnaPannello();
      };
      salva.addEventListener('click', conferma);
      area.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) { e.preventDefault(); conferma(); }
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); esci(); }
      });
    });

    const risolvi = azioni.createEl('button', { text: c.stato === 'risolto' ? 'Riapri' : 'Risolvi' });
    risolvi.addEventListener('click', async () => {
      await this.plugin.cambiaStato(file.path, c.id, c.stato === 'risolto' ? 'aperto' : 'risolto');
      this.chiudi();
      await this.plugin.ridisegnaPannello();
    });

    const elimina = azioni.createEl('button', { cls: 'commenti-elimina', text: 'Elimina' });
    elimina.addEventListener('click', async () => {
      await this.plugin.eliminaCommento(file.path, c.id);
      this.chiudi();
      await this.plugin.ridisegnaPannello();
    });
  }
}

/* ------------------------------------------------------------------ */
/* Pannello laterale                                                   */
/* ------------------------------------------------------------------ */

class PannelloCommenti extends ItemView {
  constructor(leaf, plugin) {
    super(leaf);
    this.plugin = plugin;
  }

  getViewType() { return TIPO_VISTA; }
  getDisplayText() { return 'Commenti'; }
  getIcon() { return 'message-square'; }

  async onOpen() {
    this.registerEvent(this.app.workspace.on('file-open', () => this.disegna()));
    this.registerEvent(this.app.workspace.on('active-leaf-change', () => this.disegna(false)));
    await this.disegna();
  }

  async disegna(forza = true) {
    const attuale = this.plugin.fileAttivo();
    if (!forza && attuale && this.notaDisegnata === attuale.path) return;
    this.notaDisegnata = attuale ? attuale.path : null;

    const contenitore = this.containerEl.children[1];
    contenitore.empty();
    contenitore.addClass('commenti-pannello');

    const file = attuale;
    if (!file) {
      contenitore.createDiv({ cls: 'commenti-vuoto', text: 'Nessuna nota aperta.' });
      return;
    }

    const commenti = await this.plugin.caricaCache(file.path);
    const aperti = commenti.filter((c) => c.stato !== 'risolto');
    const risolti = commenti.filter((c) => c.stato === 'risolto');

    const testata = contenitore.createDiv({ cls: 'commenti-testata' });
    testata.createDiv({ cls: 'commenti-titolo', text: file.basename });
    testata.createDiv({
      cls: 'commenti-conteggio',
      text: `${aperti.length} aperti, ${risolti.length} risolti`
    });

    if (commenti.length === 0) {
      contenitore.createDiv({
        cls: 'commenti-vuoto',
        text: 'Nessun commento. Seleziona del testo e premi il comando "Commenti: aggiungi".'
      });
      return;
    }

    const testo = await this.app.vault.cachedRead(file);
    const lista = contenitore.createDiv({ cls: 'commenti-lista' });

    for (const c of aperti) this.disegnaCommento(lista, c, file, testo);
    if (risolti.length) {
      lista.createDiv({ cls: 'commenti-separatore', text: 'Risolti' });
      for (const c of risolti) this.disegnaCommento(lista, c, file, testo);
    }
  }

  disegnaCommento(padre, c, file, testo) {
    const ancora = trovaAncora(testo, c);
    const carta = padre.createDiv({
      cls: 'commenti-carta' + (c.stato === 'risolto' ? ' commenti-carta-risolta' : '') + (ancora ? '' : ' commenti-carta-orfana')
    });
    carta.dataset.commento = c.id;

    const citazione = carta.createDiv({ cls: 'commenti-citazione' });
    citazione.setText(c.quote.length > 160 ? c.quote.slice(0, 160) + '...' : c.quote);

    carta.createDiv({ cls: 'commenti-testo', text: c.testo });

    if (!ancora) {
      carta.createDiv({
        cls: 'commenti-avviso',
        text: 'Testo non più trovato nella nota: commento orfano.'
      });
    }

    const meta = carta.createDiv({ cls: 'commenti-meta' });
    meta.createSpan({ text: `${c.autore || ''} - ${(c.creato || '').slice(0, 10)}` });

    const azioni = carta.createDiv({ cls: 'commenti-azioni' });

    if (ancora) {
      const vai = azioni.createEl('button', { text: 'Vai' });
      vai.addEventListener('click', () => this.plugin.vaiAlCommento(file, c));
    }

    const risolvi = azioni.createEl('button', { text: c.stato === 'risolto' ? 'Riapri' : 'Risolvi' });
    risolvi.addEventListener('click', async () => {
      await this.plugin.cambiaStato(file.path, c.id, c.stato === 'risolto' ? 'aperto' : 'risolto');
      await this.disegna(true);
    });

    const modifica = azioni.createEl('button', { text: 'Modifica' });
    modifica.addEventListener('click', () => {
      new ModaleCommento(this.app, {
        titolo: 'Modifica commento',
        citazione: c.quote,
        valore: c.testo,
        onConferma: async (nuovo) => {
          await this.plugin.modificaCommento(file.path, c.id, nuovo);
          await this.disegna(true);
        }
      }).open();
    });

    const elimina = azioni.createEl('button', { cls: 'commenti-elimina', text: 'Elimina' });
    elimina.addEventListener('click', async () => {
      await this.plugin.eliminaCommento(file.path, c.id);
      await this.disegna(true);
    });

    carta.addEventListener('click', (e) => {
      if (e.target.tagName === 'BUTTON') return;
      if (ancora) this.plugin.vaiAlCommento(file, c);
    });
  }

  evidenzia(id) {
    const carte = this.containerEl.querySelectorAll('.commenti-carta');
    carte.forEach((el) => el.removeClass('commenti-carta-attiva'));
    const bersaglio = this.containerEl.querySelector(`.commenti-carta[data-commento="${id}"]`);
    if (bersaglio) {
      bersaglio.addClass('commenti-carta-attiva');
      bersaglio.scrollIntoView({ block: 'nearest', behavior: 'smooth' });
    }
  }
}

/* ------------------------------------------------------------------ */
/* Impostazioni                                                        */
/* ------------------------------------------------------------------ */

class SchedaImpostazioni extends PluginSettingTab {
  constructor(app, plugin) {
    super(app, plugin);
    this.plugin = plugin;
  }

  display() {
    const { containerEl } = this;
    containerEl.empty();

    new Setting(containerEl)
      .setName('Autore')
      .setDesc('Nome scritto su ogni commento nuovo.')
      .addText((t) =>
        t.setValue(this.plugin.impostazioni.autore).onChange(async (v) => {
          this.plugin.impostazioni.autore = v;
          await this.plugin.salvaImpostazioni();
        })
      );

    new Setting(containerEl)
      .setName('Evidenzia anche i commenti risolti')
      .setDesc('Se attivo, il testo dei commenti già chiusi resta segnato nell\'editor.')
      .addToggle((t) =>
        t.setValue(this.plugin.impostazioni.mostraRisolti).onChange(async (v) => {
          this.plugin.impostazioni.mostraRisolti = v;
          await this.plugin.salvaImpostazioni();
          this.plugin.aggiornaEditor();
        })
      );
  }
}

/* ------------------------------------------------------------------ */
/* Plugin                                                              */
/* ------------------------------------------------------------------ */

module.exports = class PluginCommenti extends Plugin {
  async onload() {
    this.cache = new Map();
    this.fumetto = new Fumetto(this);
    this.impostazioni = Object.assign({}, IMPOSTAZIONI_DEFAULT, await this.loadData());

    this.registerView(TIPO_VISTA, (leaf) => new PannelloCommenti(leaf, this));
    this.addSettingTab(new SchedaImpostazioni(this.app, this));

    this.registerEditorExtension([
      estensioneEvidenziazione(this),
      EditorView.domEventHandlers({
        click: (evt, view) => {
          if (!view.state.selection.main.empty) return;
          const el = evt.target && evt.target.closest ? evt.target.closest('.commento-ancora') : null;
          if (!el) return;
          const file = fileDellaVista(this.app, view);
          const posizione = view.posAtCoords({ x: evt.clientX, y: evt.clientY });
          if (!file || posizione == null) return;
          const testo = view.state.doc.toString();
          const sotto = (this.cache.get(file.path) || []).filter((c) => {
            const a = trovaAncora(testo, c);
            return a && posizione >= a.from && posizione <= a.to;
          });
          if (sotto.length === 0) return;
          this.fumetto.apri(evt.clientX, evt.clientY, file, sotto);
          this.mostraNelPannello(sotto[0].id);
        }
      })
    ]);

    this.addCommand({
      id: 'aggiungi',
      name: 'Aggiungi commento sulla selezione',
      editorCallback: (editor, vista) => this.aggiungiCommento(editor, vista),
      hotkeys: [{ modifiers: ['Mod', 'Shift'], key: 'M' }]
    });

    this.addCommand({
      id: 'apri-pannello',
      name: 'Apri il pannello dei commenti',
      callback: () => this.apriPannello()
    });

    // Via piu' affidabile della scorciatoia: tasto destro sulla selezione.
    this.registerEvent(
      this.app.workspace.on('editor-menu', (menu, editor, vista) => {
        const selezione = editor.getSelection();
        if (!selezione || !selezione.trim()) return;
        menu.addItem((voce) =>
          voce
            .setTitle('Aggiungi commento')
            .setIcon('message-square')
            .onClick(() => this.aggiungiCommento(editor, vista))
        );
      })
    );

    this.addRibbonIcon('message-square', 'Commenti', () => this.apriPannello());

    console.log('[commenti] plugin caricato, versione ' + this.manifest.version);

    this.registerEvent(
      this.app.workspace.on('file-open', async (file) => {
        if (file instanceof TFile && file.extension === 'md') {
          await this.caricaCache(file.path);
          this.aggiornaEditor();
        }
      })
    );

    this.registerEvent(
      this.app.vault.on('rename', async (file, vecchioPercorso) => {
        if (!(file instanceof TFile) || file.extension !== 'md') return;
        await this.spostaSidecar(vecchioPercorso, file.path);
      })
    );

    // I commenti scritti da fuori (un agente con commenti.py) compaiono senza riaprire la nota:
    // ogni pochi secondi si guarda se il file di appoggio della nota attiva e' cambiato su disco.
    this.visti = new Map();
    this.registerInterval(window.setInterval(async () => {
      const file = this.fileAttivo();
      if (!file) return;
      const st = await this.app.vault.adapter.stat(this.percorsoSidecar(file.path));
      const ora = st ? st.mtime : 0;
      const prima = this.visti.get(file.path);
      this.visti.set(file.path, ora);
      if (prima === undefined || prima === ora) return;
      await this.caricaCache(file.path);
      this.aggiornaEditor();
      await this.ridisegnaPannello();
    }, 3000));

    this.app.workspace.onLayoutReady(async () => {
      const file = this.fileAttivo();
      if (file) {
        await this.caricaCache(file.path);
        this.aggiornaEditor();
      }
    });
  }

  onunload() {
    this.fumetto.chiudi();
    this.cache.clear();
  }

  async ridisegnaPannello() {
    const leaf = this.app.workspace.getLeavesOfType(TIPO_VISTA)[0];
    if (leaf && leaf.view instanceof PannelloCommenti) await leaf.view.disegna(true);
  }

  async salvaImpostazioni() {
    await this.saveData(this.impostazioni);
  }

  /* --- stato --- */

  fileAttivo() {
    const file = this.app.workspace.getActiveFile();
    if (file && file.extension === 'md') {
      this.ultimoFile = file;
      return file;
    }
    const vista = this.app.workspace.getActiveViewOfType(MarkdownView);
    if (vista && vista.file) {
      this.ultimoFile = vista.file;
      return vista.file;
    }
    return this.ultimoFile || null;
  }

  vistaDellaNota(percorso) {
    let trovata = null;
    this.app.workspace.iterateAllLeaves((leaf) => {
      const v = leaf.view;
      if (!trovata && v instanceof MarkdownView && v.file && v.file.path === percorso) trovata = v;
    });
    return trovata;
  }

  percorsoSidecar(percorsoNota) {
    return `${CARTELLA}/${percorsoNota}.json`;
  }

  async assicuraCartelle(percorsoFile) {
    const parti = percorsoFile.split('/');
    parti.pop();
    let acc = '';
    for (const parte of parti) {
      acc = acc ? `${acc}/${parte}` : parte;
      if (!(await this.app.vault.adapter.exists(acc))) {
        await this.app.vault.adapter.mkdir(acc);
      }
    }
  }

  async leggiSidecar(percorsoNota) {
    const p = this.percorsoSidecar(percorsoNota);
    if (!(await this.app.vault.adapter.exists(p))) {
      return { versione: 1, nota: percorsoNota, commenti: [] };
    }
    try {
      const dati = JSON.parse(await this.app.vault.adapter.read(p));
      if (!Array.isArray(dati.commenti)) dati.commenti = [];
      return dati;
    } catch (e) {
      console.error('[commenti] file illeggibile:', p, e);
      new Notice('Commenti: file di appoggio illeggibile, controlla la console.');
      return { versione: 1, nota: percorsoNota, commenti: [] };
    }
  }

  async scriviSidecar(percorsoNota, dati) {
    const p = this.percorsoSidecar(percorsoNota);
    dati.nota = percorsoNota;
    if (dati.commenti.length === 0) {
      if (await this.app.vault.adapter.exists(p)) await this.app.vault.adapter.remove(p);
    } else {
      await this.assicuraCartelle(p);
      await this.app.vault.adapter.write(p, JSON.stringify(dati, null, 2) + '\n');
    }
    this.cache.set(percorsoNota, dati.commenti);
  }

  async caricaCache(percorsoNota) {
    const dati = await this.leggiSidecar(percorsoNota);
    this.cache.set(percorsoNota, dati.commenti);
    return dati.commenti;
  }

  async spostaSidecar(vecchio, nuovo) {
    const daVecchio = this.percorsoSidecar(vecchio);
    if (!(await this.app.vault.adapter.exists(daVecchio))) return;
    const dati = JSON.parse(await this.app.vault.adapter.read(daVecchio));
    await this.scriviSidecar(nuovo, dati);
    await this.app.vault.adapter.remove(daVecchio);
    this.cache.delete(vecchio);
  }

  /* --- operazioni --- */

  async aggiungiCommento(editor, vista) {
    const file = vista && vista.file ? vista.file : this.fileAttivo();
    if (!file) { new Notice('Nessuna nota aperta.'); return; }

    const selezione = editor.getSelection();
    if (!selezione || !selezione.trim()) {
      new Notice('Seleziona prima il testo da commentare.');
      return;
    }

    const testo = editor.getValue();
    const inizio = editor.posToOffset(editor.getCursor('from'));
    const fine = editor.posToOffset(editor.getCursor('to'));

    new ModaleCommento(this.app, {
      citazione: selezione,
      onConferma: async (corpo) => {
        const dati = await this.leggiSidecar(file.path);
        dati.commenti.push({
          id: Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
          quote: testo.slice(inizio, fine),
          prefix: testo.slice(Math.max(0, inizio - CONTESTO), inizio),
          suffix: testo.slice(fine, Math.min(testo.length, fine + CONTESTO)),
          riga: editor.getCursor('from').line + 1,
          testo: corpo,
          stato: 'aperto',
          autore: this.impostazioni.autore,
          creato: new Date().toISOString(),
          risposta: null,
          risolto: null
        });
        await this.scriviSidecar(file.path, dati);
        this.aggiornaEditor();
        await this.apriPannello(false);
        new Notice('Commento salvato.');
      }
    }).open();
  }

  async cambiaStato(percorsoNota, id, stato) {
    const dati = await this.leggiSidecar(percorsoNota);
    const c = dati.commenti.find((x) => x.id === id);
    if (!c) return;
    c.stato = stato;
    c.risolto = stato === 'risolto' ? new Date().toISOString() : null;
    await this.scriviSidecar(percorsoNota, dati);
    this.aggiornaEditor();
  }

  async modificaCommento(percorsoNota, id, nuovoTesto) {
    const dati = await this.leggiSidecar(percorsoNota);
    const c = dati.commenti.find((x) => x.id === id);
    if (!c) return;
    c.testo = nuovoTesto;
    await this.scriviSidecar(percorsoNota, dati);
    this.aggiornaEditor();
  }

  async eliminaCommento(percorsoNota, id) {
    const dati = await this.leggiSidecar(percorsoNota);
    dati.commenti = dati.commenti.filter((x) => x.id !== id);
    await this.scriviSidecar(percorsoNota, dati);
    this.aggiornaEditor();
  }

  /* --- interfaccia --- */

  async apriPannello(attiva = true) {
    let leaf = this.app.workspace.getLeavesOfType(TIPO_VISTA)[0];
    if (!leaf) {
      leaf = this.app.workspace.getRightLeaf(false);
      if (!leaf) {
        new Notice('Commenti: non riesco ad aprire la colonna di destra.');
        return null;
      }
      await leaf.setViewState({ type: TIPO_VISTA, active: attiva });
    }
    if (attiva) this.app.workspace.revealLeaf(leaf);
    if (leaf.view instanceof PannelloCommenti) await leaf.view.disegna(true);
    return leaf;
  }

  mostraNelPannello(id) {
    const leaf = this.app.workspace.getLeavesOfType(TIPO_VISTA)[0];
    if (leaf && leaf.view instanceof PannelloCommenti) leaf.view.evidenzia(id);
  }

  vaiAlCommento(file, c) {
    const vista = this.vistaDellaNota(file.path);
    if (!vista || !vista.editor) {
      new Notice('Apri la nota in modalità modifica per saltare al testo.');
      return;
    }
    this.app.workspace.setActiveLeaf(vista.leaf, { focus: true });
    const editor = vista.editor;
    const ancora = trovaAncora(editor.getValue(), c);
    if (!ancora) { new Notice('Testo non trovato: commento orfano.'); return; }
    const da = editor.offsetToPos(ancora.from);
    const a = editor.offsetToPos(ancora.to);
    editor.setSelection(da, a);
    editor.scrollIntoView({ from: da, to: a }, true);
    editor.focus();
  }

  aggiornaEditor() {
    this.app.workspace.iterateAllLeaves((leaf) => {
      const v = leaf.view;
      if (v instanceof MarkdownView && v.editor && v.editor.cm) {
        v.editor.cm.dispatch({ effects: effettoAggiorna.of(null) });
      }
    });
  }
};
