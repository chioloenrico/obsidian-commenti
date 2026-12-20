#!/usr/bin/env python3
"""Reads, writes and resolves the comments of the Obsidian plugin "Commenti".

Comments live in .commenti/<note path>.json at the root of the vault. This
script lets you read them all in one pass and resolve them once they are dealt
with, without opening Obsidian.

    commenti.py list                     every open comment in the vault
    commenti.py list --note "My note"    only notes whose path matches
    commenti.py list --all               include resolved comments
    commenti.py list --json              output for another program
    commenti.py resolve ID [ID ...]      resolve one or more comments
    commenti.py resolve --note "My note" --all-open
    commenti.py reply ID "text"          record what was done
    commenti.py orphans                  comments whose text no longer exists
    commenti.py add --note "My note" --quote "exact sentence" "comment"
    commenti.py add --note "My note" --file comments.json
                                         several comments at once: [{"quote": "...", "text": "..."}]

Comments added from here are signed "Claude" (change it with --author), so they
stay distinct from the ones you write in the editor.

The Italian command and option names (lista, rispondi, risolvi, aggiungi,
orfani, --nota, --cita, --contesto, --autore, --tutti, --tutti-aperti) still work.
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
        print(f"[commenti] {sidecar}: unreadable ({errore})", file=sys.stderr)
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
    """Return (start, end) of the quote in the text, or None if it is no longer there."""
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
    """Return [(note_path, note_text, [comments with computed fields])]."""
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
        print("No open comments." if not args.tutti else "No comments.")
        return 0

    totale = 0
    for nota, testo, commenti in gruppi:
        aperti = sum(1 for c in commenti if c.get("stato") != "risolto")
        print(f"\n=== {nota}  ({aperti} open of {len(commenti)} shown)")
        for c in commenti:
            totale += 1
            stato = "" if c.get("stato") != "risolto" else "  [RESOLVED]"
            marchio = ""
            if c["_nota_mancante"]:
                marchio = "  [NOTE MISSING]"
            elif c["_orfano"]:
                marchio = "  [ORPHAN: text no longer present]"
            print(f"\n  [{c['id']}] line {c['_riga']}{stato}{marchio}")
            print(f"    quote  : {accorcia(c.get('quote', ''))}")
            print(f"    asks   : {accorcia(c.get('testo', ''), 600)}")
            if c.get("risposta"):
                print(f"    done   : {accorcia(c['risposta'], 400)}")
            if args.contesto and testo is not None and not c["_orfano"]:
                righe = testo.splitlines()
                a = max(0, (c["_riga"] or 1) - 1 - args.contesto)
                b = min(len(righe), (c["_riga"] or 1) + args.contesto)
                print("    context:")
                for n in range(a, b):
                    print(f"      {n + 1:>5} | {righe[n]}")

    print(f"\n--- {totale} comments in {len(gruppi)} notes.")
    print("To resolve them: commenti.py resolve <id> [<id> ...]")
    return 0


def comando_risolvi(args) -> int:
    radice = radice_vault()
    ids = set(args.id)
    if not ids and not args.tutti_aperti:
        print("Give at least one id, or --all-open.", file=sys.stderr)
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
        print(f"Not found or already resolved: {mancante}", file=sys.stderr)

    for nota, i in chiusi:
        print(f"resolved {i}  ({nota})")
    print(f"{len(chiusi)} comments resolved.")
    return 0


def comando_rispondi(args) -> int:
    radice = radice_vault()
    for sidecar in sidecar_tutti(radice):
        dati = carica(sidecar)
        for c in dati["commenti"]:
            if c["id"] == args.id:
                c["risposta"] = args.testo
                salva(sidecar, dati)
                print(f"reply saved on {args.id} ({percorso_nota(radice, sidecar)})")
                return 0
    print(f"Comment {args.id} not found.", file=sys.stderr)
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
            causa = "note missing" if c["_nota_mancante"] else "text changed"
            print(f"  [{c['id']}] {causa}: {accorcia(c.get('quote', ''), 120)}")
            trovati += 1
    print(f"\n{trovati} comments without an anchor." if trovati else "No orphaned comments.")
    return 0


def trova_nota(radice: Path, pezzo: str) -> str:
    """Relative path of the note whose path contains `pezzo`. Exactly one must match."""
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
        sys.exit(f'No note matches "{pezzo}".')
    sys.exit("More than one note matches:\n" + "\n".join(sorted(trovate)))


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
        voci = [{"quote": args.cita, "text": args.testo}]
    else:
        print("Give --quote with the comment text, or --file.", file=sys.stderr)
        return 2

    # Check every quote first: if one fails, nothing is written.
    nuovi, errori = [], []
    for n, v in enumerate(voci, 1):
        # "quote"/"text" keys, or the older Italian "cita"/"testo".
        cita = v.get("quote") or v.get("cita") or ""
        corpo = (v.get("text") or v.get("testo") or "").strip()
        volte = testo_nota.count(cita) if cita else 0
        if not corpo:
            errori.append(f"{n}: empty comment")
        elif volte == 0:
            errori.append(f"{n}: quote not found in the note: {accorcia(cita, 80)}")
        elif volte > 1:
            errori.append(f"{n}: quote appears {volte} times, make it longer: {accorcia(cita, 80)}")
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
        print("Nothing saved.\n" + "\n".join(errori), file=sys.stderr)
        return 1

    sidecar = radice / CARTELLA / (nota + ".json")
    dati = carica(sidecar) if sidecar.is_file() else {"versione": 1, "nota": nota, "commenti": []}
    dati.setdefault("versione", 1)
    dati["nota"] = nota
    dati["commenti"].extend(nuovi)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    salva(sidecar, dati)
    for c in sorted(nuovi, key=lambda x: x["riga"]):
        print(f"[{c['id']}] line {c['riga']}: {accorcia(c['quote'], 70)}")
    print(f"{len(nuovi)} comments added to {nota}.")
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="comando", required=True)

    pl = sub.add_parser("list", aliases=["lista"], help="show comments")
    pl.add_argument("--note", "--nota", dest="nota", metavar="NOTE", help="filter by part of the note path")
    pl.add_argument("--all", "--tutti", dest="tutti", action="store_true", help="include resolved comments")
    pl.add_argument("--json", action="store_true", help="JSON output")
    pl.add_argument("--context", "--contesto", dest="contesto", type=int, default=0, metavar="N",
                    help="print N lines of the note around the anchor")
    pl.set_defaults(func=comando_lista)

    pr = sub.add_parser("resolve", aliases=["risolvi"], help="resolve one or more comments")
    pr.add_argument("id", nargs="*", help="comment ids")
    pr.add_argument("--note", "--nota", dest="nota", metavar="NOTE", help="limit to one note (with --all-open)")
    pr.add_argument("--all-open", "--tutti-aperti", dest="tutti_aperti", action="store_true",
                    help="resolve every open comment")
    pr.set_defaults(func=comando_risolvi)

    pp = sub.add_parser("reply", aliases=["rispondi"], help="record what was done on a comment")
    pp.add_argument("id")
    pp.add_argument("testo", metavar="text", help="what was done")
    pp.set_defaults(func=comando_rispondi)

    po = sub.add_parser("orphans", aliases=["orfani"], help="comments whose anchor no longer exists")
    po.add_argument("--note", "--nota", dest="nota", metavar="NOTE", help="filter by part of the note path")
    po.set_defaults(func=comando_orfani)

    pa = sub.add_parser("add", aliases=["aggiungi"], help="add comments anchored to a quote from the note")
    pa.add_argument("testo", nargs="?", metavar="comment", help="the comment text")
    pa.add_argument("--note", "--nota", dest="nota", metavar="NOTE", required=True, help="path of the note, or part of it")
    pa.add_argument("--quote", "--cita", dest="cita", metavar="QUOTE",
                    help="the exact text to anchor the comment to; it must appear only once")
    pa.add_argument("--file", help='JSON with several comments: [{"quote": "...", "text": "..."}]')
    pa.add_argument("--author", "--autore", dest="autore", metavar="AUTHOR", default="Claude", help="author name (default: Claude)")
    pa.set_defaults(func=comando_aggiungi)

    args = p.parse_args()
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
