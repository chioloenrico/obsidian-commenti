#!/usr/bin/env python3
"""Legge, scrive e chiude i commenti del plugin Obsidian "Commenti".

I commenti stanno in .commenti/<percorso della nota>.json nella radice del vault.
Questo script serve a leggerli tutti in una passata e a chiuderli dopo averli
lavorati, senza aprire Obsidian.

    commenti.py lista                    tutti i commenti aperti del vault
    commenti.py lista --nota "La mia nota"   solo le note col percorso che combacia
    commenti.py lista --tutti            include i risolti
    commenti.py lista --json             uscita per un altro programma
    commenti.py risolvi ID [ID ...]      chiude uno o piu' commenti
    commenti.py risolvi --nota "La mia nota" --tutti-aperti
    commenti.py rispondi ID "testo"      annota cosa e' stato fatto
    commenti.py orfani                   commenti il cui testo non esiste piu'
    commenti.py aggiungi --nota "La mia nota" --cita "frase esatta" "commento"
    commenti.py aggiungi --nota "La mia nota" --file commenti.json
                                         piu' commenti insieme: [{"cita": "...", "testo": "..."}]

I commenti aggiunti da qui portano l'autore "Claude" (--autore per cambiarlo): cosi'
restano distinti da quelli che scrivi nell'editor.
"""

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

CARTELLA = ".commenti"
CONTESTO = 48
ESCLUSE = ("_modelli",)


def radice_vault() -> Path:
    # .../<vault>/.obsidian/plugins/commenti/commenti.py
    return Path(__file__).resolve().parents[3]


def sidecar_tutti(radice: Path):
    base = radice / CARTELLA
    if not base.is_dir():
        return []
    return sorted(base.rglob("*.json"))


def percorso_nota(radice: Path, sidecar: Path) -> str:
    relativo = sidecar.relative_to(radice / CARTELLA).as_posix()
    return relativo[:-5] if relativo.endswith(".json") else relativo


def carica(sidecar: Path) -> dict:
    try:
        dati = json.loads(sidecar.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as errore:
        print(f"[commenti] {sidecar}: illeggibile ({errore})", file=sys.stderr)
        return {"commenti": []}
    if not isinstance(dati.get("commenti"), list):
        dati["commenti"] = []
    return dati


def salva(sidecar: Path, dati: dict) -> None:
    sidecar.write_text(json.dumps(dati, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def suffisso_comune(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[-1 - n] == b[-1 - n]:
        n += 1
    return n


def prefisso_comune(a: str, b: str) -> int:
    n = 0
    while n < len(a) and n < len(b) and a[n] == b[n]:
        n += 1
    return n


def trova_ancora(testo: str, c: dict):
    """Ritorna (inizio, fine) della citazione nel testo, o None se non c'e' piu'."""
    quote = c.get("quote") or ""
    if not quote:
        return None
    pre = c.get("prefix") or ""
    suf = c.get("suffix") or ""

    if pre or suf:
        i = testo.find(pre + quote + suf)
        if i != -1:
            return (i + len(pre), i + len(pre) + len(quote))

    posizioni = []
    i = testo.find(quote)
    while i != -1 and len(posizioni) < 200:
        posizioni.append(i)
        i = testo.find(quote, i + 1)
    if not posizioni:
        return None
    if len(posizioni) == 1:
        return (posizioni[0], posizioni[0] + len(quote))

    migliore, punteggio = posizioni[0], -1
    for p in posizioni:
        prima = testo[max(0, p - len(pre)):p]
        dopo = testo[p + len(quote):p + len(quote) + len(suf)]
        s = suffisso_comune(prima, pre) + prefisso_comune(dopo, suf)
        if s > punteggio:
            migliore, punteggio = p, s
    return (migliore, migliore + len(quote))


def riga_di(testo: str, offset: int) -> int:
    return testo.count("\n", 0, offset) + 1


def accorcia(s: str, limite: int = 220) -> str:
    s = " ".join(s.split())
    return s if len(s) <= limite else s[:limite] + "..."


def raccogli(radice: Path, filtro: str | None, includi_risolti: bool):
    """Ritorna [(percorso_nota, testo_nota, [commenti arricchiti])]."""
    fuori = []
    for sidecar in sidecar_tutti(radice):
        nota = percorso_nota(radice, sidecar)
        if filtro and filtro.lower() not in nota.lower():
            continue
        dati = carica(sidecar)
        file_nota = radice / nota
        testo = file_nota.read_text(encoding="utf-8") if file_nota.is_file() else None

        selezionati = []
        for c in dati["commenti"]:
            if not includi_risolti and c.get("stato") == "risolto":
                continue
            ancora = trova_ancora(testo, c) if testo is not None else None
            c = dict(c)
            c["_riga"] = riga_di(testo, ancora[0]) if ancora else c.get("riga")
            c["_orfano"] = testo is not None and ancora is None
            c["_nota_mancante"] = testo is None
            selezionati.append(c)

        if selezionati:
            selezionati.sort(key=lambda x: (x["_riga"] or 0))
            fuori.append((nota, testo, selezionati))
    return fuori


def comando_lista(args) -> int:
    radice = radice_vault()
    gruppi = raccogli(radice, args.nota, args.tutti)

    if args.json:
        print(json.dumps(
            [{"nota": n, "commenti": c} for n, _, c in gruppi],
            ensure_ascii=False, indent=2,
        ))
        return 0

    if not gruppi:
        print("Nessun commento aperto." if not args.tutti else "Nessun commento.")
        return 0

    totale = 0
    for nota, testo, commenti in gruppi:
        aperti = sum(1 for c in commenti if c.get("stato") != "risolto")
        print(f"\n=== {nota}  ({aperti} aperti su {len(commenti)} mostrati)")
        for c in commenti:
            totale += 1
            stato = "" if c.get("stato") != "risolto" else "  [RISOLTO]"
            marchio = ""
            if c["_nota_mancante"]:
                marchio = "  [NOTA MANCANTE]"
            elif c["_orfano"]:
                marchio = "  [ORFANO: testo non piu' presente]"
            print(f"\n  [{c['id']}] riga {c['_riga']}{stato}{marchio}")
            print(f"    citato : {accorcia(c.get('quote', ''))}")
            print(f"    chiede : {accorcia(c.get('testo', ''), 600)}")
            if c.get("risposta"):
                print(f"    fatto  : {accorcia(c['risposta'], 400)}")
            if args.contesto and testo is not None and not c["_orfano"]:
                righe = testo.splitlines()
                a = max(0, (c["_riga"] or 1) - 1 - args.contesto)
                b = min(len(righe), (c["_riga"] or 1) + args.contesto)
                print("    contesto:")
                for n in range(a, b):
                    print(f"      {n + 1:>5} | {righe[n]}")

    print(f"\n--- {totale} commenti in {len(gruppi)} note.")
    print("Per chiuderli: commenti.py risolvi <id> [<id> ...]")
    return 0


def comando_risolvi(args) -> int:
    radice = radice_vault()
    ids = set(args.id)
    if not ids and not args.tutti_aperti:
        print("Serve almeno un id, oppure --tutti-aperti.", file=sys.stderr)
        return 2

    chiusi = []
    for sidecar in sidecar_tutti(radice):
        nota = percorso_nota(radice, sidecar)
        if args.nota and args.nota.lower() not in nota.lower():
            continue
        dati = carica(sidecar)
        cambiato = False
        for c in dati["commenti"]:
            bersaglio = c["id"] in ids or (args.tutti_aperti and c.get("stato") != "risolto")
            if bersaglio and c.get("stato") != "risolto":
                c["stato"] = "risolto"
                c["risolto"] = datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")
                chiusi.append((nota, c["id"]))
                cambiato = True
        if cambiato:
            salva(sidecar, dati)

    trovati = {i for _, i in chiusi}
    for mancante in sorted(ids - trovati):
        print(f"Non trovato o gia' risolto: {mancante}", file=sys.stderr)

    for nota, i in chiusi:
        print(f"risolto {i}  ({nota})")
    print(f"{len(chiusi)} commenti chiusi.")
    return 0


def comando_rispondi(args) -> int:
    radice = radice_vault()
    for sidecar in sidecar_tutti(radice):
        dati = carica(sidecar)
        for c in dati["commenti"]:
            if c["id"] == args.id:
                c["risposta"] = args.testo
                salva(sidecar, dati)
                print(f"risposta salvata su {args.id} ({percorso_nota(radice, sidecar)})")
                return 0
    print(f"Commento {args.id} non trovato.", file=sys.stderr)
    return 1


def comando_orfani(args) -> int:
    radice = radice_vault()
    trovati = 0
    for nota, _, commenti in raccogli(radice, args.nota, includi_risolti=True):
        orfani = [c for c in commenti if c["_orfano"] or c["_nota_mancante"]]
        if not orfani:
            continue
        print(f"\n=== {nota}")
        for c in orfani:
            causa = "nota mancante" if c["_nota_mancante"] else "testo cambiato"
            print(f"  [{c['id']}] {causa}: {accorcia(c.get('quote', ''), 120)}")
            trovati += 1
    print(f"\n{trovati} commenti senza ancora." if trovati else "Nessun commento orfano.")
    return 0


def trova_nota(radice: Path, pezzo: str) -> str:
    """Percorso relativo della nota il cui percorso contiene `pezzo`. Deve essercene una sola."""
    if (radice / pezzo).is_file():
        return Path(pezzo).as_posix()
    trovate = []
    for f in radice.rglob("*.md"):
        rel = f.relative_to(radice)
        if any(parte.startswith(".") for parte in rel.parts) or rel.parts[0] in ESCLUSE:
            continue
        if pezzo.lower() in rel.as_posix().lower():
            trovate.append(rel.as_posix())
    if len(trovate) == 1:
        return trovate[0]
    if not trovate:
        sys.exit(f'Nessuna nota per "{pezzo}".')
    sys.exit("Piu' note corrispondono:\n" + "\n".join(sorted(trovate)))


def base36(n: int) -> str:
    cifre = "0123456789abcdefghijklmnopqrstuvwxyz"
    out = ""
    while n:
        n, r = divmod(n, 36)
        out = cifre[r] + out
    return out or "0"


def comando_aggiungi(args) -> int:
    radice = radice_vault()
    nota = trova_nota(radice, args.nota)
    testo_nota = (radice / nota).read_text(encoding="utf-8")

    if args.file:
        voci = json.loads(Path(args.file).read_text(encoding="utf-8"))
    elif args.cita and args.testo:
        voci = [{"cita": args.cita, "testo": args.testo}]
    else:
        print("Serve --cita con il commento, oppure --file.", file=sys.stderr)
        return 2

    # Prima si controllano tutte le citazioni: se una non regge non si scrive niente.
    nuovi, errori = [], []
    for n, v in enumerate(voci, 1):
        cita, corpo = v.get("cita") or "", (v.get("testo") or "").strip()
        volte = testo_nota.count(cita) if cita else 0
        if not corpo:
            errori.append(f"{n}: commento vuoto")
        elif volte == 0:
            errori.append(f"{n}: citazione non trovata nella nota: {accorcia(cita, 80)}")
        elif volte > 1:
            errori.append(f"{n}: citazione presente {volte} volte, allungala: {accorcia(cita, 80)}")
        else:
            inizio = testo_nota.find(cita)
            fine = inizio + len(cita)
            nuovi.append({
                "id": base36(int(time.time() * 1000)) + "".join(random.choices("0123456789abcdefghijklmnopqrstuvwxyz", k=4)),
                "quote": cita,
                "prefix": testo_nota[max(0, inizio - CONTESTO):inizio],
                "suffix": testo_nota[fine:fine + CONTESTO],
                "riga": riga_di(testo_nota, inizio),
                "testo": corpo,
                "stato": "aperto",
                "autore": args.autore,
                "creato": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
                "risposta": None,
                "risolto": None,
            })
            time.sleep(0.002)
    if errori:
        print("Niente salvato.\n" + "\n".join(errori), file=sys.stderr)
        return 1

    sidecar = radice / CARTELLA / (nota + ".json")
    dati = carica(sidecar) if sidecar.is_file() else {"versione": 1, "nota": nota, "commenti": []}
    dati.setdefault("versione", 1)
    dati["nota"] = nota
    dati["commenti"].extend(nuovi)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    salva(sidecar, dati)
    for c in sorted(nuovi, key=lambda x: x["riga"]):
        print(f"[{c['id']}] riga {c['riga']}: {accorcia(c['quote'], 70)}")
    print(f"{len(nuovi)} commenti aggiunti a {nota}.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)

    pl = sub.add_parser("lista", help="mostra i commenti")
    pl.add_argument("--nota", help="filtra per pezzo di percorso della nota")
    pl.add_argument("--tutti", action="store_true", help="includi i risolti")
    pl.add_argument("--json", action="store_true", help="uscita JSON")
    pl.add_argument("--contesto", type=int, default=0, metavar="N", help="stampa N righe della nota intorno all'ancora")
    pl.set_defaults(func=comando_lista)

    pr = sub.add_parser("risolvi", help="chiude uno o piu' commenti")
    pr.add_argument("id", nargs="*", help="id dei commenti")
    pr.add_argument("--nota", help="limita a una nota (con --tutti-aperti)")
    pr.add_argument("--tutti-aperti", action="store_true", help="chiude tutti gli aperti")
    pr.set_defaults(func=comando_risolvi)

    pp = sub.add_parser("rispondi", help="annota cosa e' stato fatto su un commento")
    pp.add_argument("id")
    pp.add_argument("testo")
    pp.set_defaults(func=comando_rispondi)

    po = sub.add_parser("orfani", help="commenti la cui ancora non esiste piu'")
    po.add_argument("--nota", help="filtra per pezzo di percorso della nota")
    po.set_defaults(func=comando_orfani)

    pa = sub.add_parser("aggiungi", help="aggiunge commenti ancorati a una citazione della nota")
    pa.add_argument("testo", nargs="?", help="il commento")
    pa.add_argument("--nota", required=True, help="percorso della nota o un suo pezzo")
    pa.add_argument("--cita", help="il testo esatto a cui ancorare il commento, presente una sola volta")
    pa.add_argument("--file", help='JSON con piu\' commenti: [{"cita": "...", "testo": "..."}]')
    pa.add_argument("--autore", default="Claude")
    pa.set_defaults(func=comando_aggiungi)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
