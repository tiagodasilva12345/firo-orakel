"""Kostenlose, lokale Tipp-Erkennung in der Stream-Mitschrift (ohne KI-Dienst).

Sucht nach Ergebnissen ("2:1", "zwei zu eins"), ordnet nahe genannte Vereine zu
(unscharf, weil die Spracherkennung Namen oft verhunzt) und erkennt Torschützen-Sätze.
"""

import difflib
import re

ZAHLEN = {"null": 0, "eins": 1, "ein": 1, "eine": 1, "zwei": 2, "drei": 3, "vier": 4,
          "fünf": 5, "fuenf": 5, "sechs": 6, "sieben": 7}
Z = r"(\d|null|eins|eine?|zwei|drei|vier|fünf|fuenf|sechs|sieben)"
# "2:1", "2 : 1", "2 zu 1", "zwei zu eins", "2-1" (aber keine Formation wie 4-2-3-1)
SCORE_RE = re.compile(rf"(?<![\d:-]){Z}\s*(?::|\bzu\b|-(?=\s*\d(?![\d-])))\s*{Z}(?![\d:-])", re.I)

TIPP_WORTE = re.compile(
    r"tipp|tippe|prognose|prediction|vorhersage|ich sag|ich glaub|endet|gewinnt|"
    r"ergebnis|ausgang|wird es|geht aus|mein\w* pick", re.I)
TOR_RE = re.compile(
    r"(trifft|treffen|torschütze|torschützen|macht (?:auch |heute |sicher |wieder |bestimmt |safe |noch |mal )?(?:das|ein|den|sein) tor|"
    r"tor (?:von|durch|für)|netzt|knipst|schießt (?:ein|das) tor|doppelpack|scorer|anytime)", re.I)

# Vereine/Länder -> Schreibweisen, die vorkommen können
VEREINE = {
    "Bayern München": ["bayern", "fc bayern", "münchen"],
    "Borussia Dortmund": ["dortmund", "bvb", "borussia dortmund"],
    "RB Leipzig": ["leipzig", "rb leipzig"],
    "Bayer Leverkusen": ["leverkusen", "bayer"],
    "Eintracht Frankfurt": ["frankfurt", "eintracht"],
    "VfB Stuttgart": ["stuttgart", "vfb"],
    "SC Freiburg": ["freiburg"],
    "Gladbach": ["gladbach", "mönchengladbach"],
    "VfL Wolfsburg": ["wolfsburg"],
    "Werder Bremen": ["bremen", "werder"],
    "Hoffenheim": ["hoffenheim"],
    "Mainz 05": ["mainz", "main"],
    "FC Augsburg": ["augsburg"],
    "Union Berlin": ["union", "union berlin"],
    "Heidenheim": ["heidenheim", "haidenheim"],
    "FC St. Pauli": ["pauli", "st. pauli", "sankt pauli"],
    "Hamburger SV": ["hamburg", "hsv"],
    "1. FC Köln": ["köln"],
    "VfL Bochum": ["bochum"],
    "Holstein Kiel": ["kiel", "holstein"],
    "Hertha BSC": ["hertha"],
    "FC Schalke 04": ["schalke"],
    "Fortuna Düsseldorf": ["düsseldorf", "fortuna"],
    "Hannover 96": ["hannover"],
    "Kaiserslautern": ["lautern", "kaiserslautern"],
    "Nürnberg": ["nürnberg"],
    "Karlsruher SC": ["karlsruhe", "ksc"],
    "VfL Osnabrück": ["osnabrück", "osterbrück", "osnabrücker"],
    "SC Paderborn": ["paderborn"],
    "Darmstadt 98": ["darmstadt"],
    "Arminia Bielefeld": ["bielefeld", "arminia"],
    "Dynamo Dresden": ["dresden", "dynamo"],
    "Magdeburg": ["magdeburg"],
    "Greuther Fürth": ["fürth"],
    "Eintracht Braunschweig": ["braunschweig"],
    "Preußen Münster": ["münster"],
    "SV Elversberg": ["elversberg"],
    "Arsenal": ["arsenal"], "Chelsea": ["chelsea"], "Liverpool": ["liverpool"],
    "Manchester City": ["man city", "manchester city", "city"],
    "Manchester United": ["man united", "manchester united", "united"],
    "Tottenham": ["tottenham", "spurs"], "Newcastle": ["newcastle"],
    "Aston Villa": ["aston villa", "villa"], "Brighton": ["brighton"],
    "West Ham": ["west ham"], "Everton": ["everton"], "Fulham": ["fulham"],
    "Crystal Palace": ["palace", "crystal palace"], "Brentford": ["brentford"],
    "Wolverhampton": ["wolves", "wolverhampton"], "Bournemouth": ["bournemouth"],
    "Nottingham Forest": ["nottingham", "forest"], "Sunderland": ["sunderland"],
    "Leeds": ["leeds"], "Burnley": ["burnley"],
    "Real Madrid": ["real madrid", "real"], "FC Barcelona": ["barcelona", "barca", "barça"],
    "Atlético Madrid": ["atletico", "atlético"], "Sevilla": ["sevilla"],
    "Villarreal": ["villarreal"], "Real Sociedad": ["sociedad"], "Athletic Bilbao": ["bilbao"],
    "Betis": ["betis"], "Valencia": ["valencia"], "Girona": ["girona"],
    "Inter Mailand": ["inter", "inter mailand"], "AC Mailand": ["milan", "ac mailand"],
    "Juventus": ["juventus", "juve"], "Napoli": ["napoli", "neapel"], "AS Rom": ["roma", "rom"],
    "Lazio": ["lazio"], "Atalanta": ["atalanta", "bergamo"], "Florenz": ["fiorentina", "florenz"],
    "Bologna": ["bologna"], "Como": ["como"],
    "Paris Saint-Germain": ["paris", "psg"], "Marseille": ["marseille"], "Lyon": ["lyon"],
    "Monaco": ["monaco"], "Lille": ["lille"],
    "Ajax": ["ajax"], "PSV": ["psv", "eindhoven"], "Feyenoord": ["feyenoord"],
    "Benfica": ["benfica"], "FC Porto": ["porto"], "Sporting": ["sporting"],
    "Galatasaray": ["galatasaray", "gala"], "Fenerbahce": ["fenerbahce", "fener"],
    "Besiktas": ["besiktas", "beşiktaş"], "Celtic": ["celtic"], "Rangers": ["rangers"],
    "Club Brügge": ["brügge", "brugge"], "Salzburg": ["salzburg"],
    "Deutschland": ["deutschland"], "Frankreich": ["frankreich"], "Spanien": ["spanien"],
    "England": ["england"], "Italien": ["italien"], "Niederlande": ["niederlande", "holland"],
    "Portugal": ["portugal"], "Belgien": ["belgien"], "Kroatien": ["kroatien"],
    "Österreich": ["österreich"], "Schweiz": ["schweiz"], "Türkei": ["türkei"],
    "Brasilien": ["brasilien"], "Argentinien": ["argentinien"], "Dänemark": ["dänemark"],
    "Polen": ["polen"], "Schottland": ["schottland"], "Norwegen": ["norwegen"],
    "USA": ["usa"], "Mexiko": ["mexiko"], "Japan": ["japan"], "Marokko": ["marokko"],
}
# Kurze/mehrdeutige Wörter nur exakt, längere auch unscharf ("Haidenheim", "Osterbrück")
_ALIASE = [(a, name) for name, al in VEREINE.items() for a in al]


def _norm(w):
    return re.sub(r"[^\wäöüß. ]", "", w.lower())


def find_teams(text):
    """Liste (position, Vereinsname) in der Reihenfolge des Auftretens."""
    found = []
    words = [(m.start(), m.group()) for m in re.finditer(r"[\wÄÖÜäöüß.]+", text)]
    i = 0
    while i < len(words):
        pos, w = words[i]
        hit = None
        for n in (2, 1):   # erst Zwei-Wort-Namen ("aston villa"), dann einzelne Wörter
            if i + n > len(words):
                continue
            cand = _norm(" ".join(x[1] for x in words[i:i + n]))
            for alias, name in _ALIASE:
                if cand == alias or (len(alias) >= 6 and len(cand) >= 5 and cand[:2] == alias[:2] and
                                     difflib.SequenceMatcher(None, cand, alias).ratio() >= 0.8):
                    hit = (n, name)
                    break
            if hit:
                break
        if hit:
            if not found or found[-1][1] != hit[1]:
                found.append((pos, hit[1]))
            i += hit[0]
        else:
            i += 1
    return found


def _zahl(s):
    s = s.lower()
    return int(s) if s.isdigit() else ZAHLEN[s]


_SATZENDE = re.compile(r"[.!?\n]\s+")


def _satz_start(text, pos, saetze=1):
    """Anfang des Satzes, in dem pos liegt (bzw. saetze-1 Sätze davor)."""
    starts = [0] + [m.end() for m in _SATZENDE.finditer(text, 0, pos)]
    return starts[max(0, len(starts) - saetze)]


def _satz_ende(text, pos):
    m = _SATZENDE.search(text, pos)
    return m.start() + 1 if m else len(text)


def _kuerzen(t, n, links=False):
    t = " ".join(t.split())
    if len(t) <= n:
        return t
    if links:
        cut = t.find(" ", len(t) - n)
        return "…" + t[cut + 1:]
    cut = t.rfind(" ", 0, n)
    return t[:cut] + " …"


def _zitat(text, start, end, mit_vorsatz=True):
    """Der Satz, in dem das Ergebnis/der Torschütze genannt wird."""
    a, b = _satz_start(text, start), _satz_ende(text, end)
    if mit_vorsatz and start - a < 15:       # sehr kurzer Satzanfang -> Satz davor dazu
        a = _satz_start(text, start, 2)
    if start - a > 110:
        a = text.find(" ", start - 110) + 1
        return "…" + " ".join(text[a:b].split())[:260]
    return " ".join(text[a:b].split())[:260]


def _kontext(text, pos):
    """Ein Satz vor dem Zitat – damit man sich vorstellen kann, worum es gerade ging."""
    a = _satz_start(text, pos)
    if a == 0:
        return ""
    if pos - a < 15:
        a = _satz_start(text, a - 1)
        if a == 0:
            return ""
    vorher = text[_satz_start(text, a - 1):a].strip()
    return _kuerzen(vorher, 140, links=True) if len(vorher) > 12 else ""


NAME = r"([A-ZÄÖÜ][\wäöüßéáíóúçñ'-]+(?:\s(?:van|de|da|di|von)?\s?[A-ZÄÖÜ][\wäöüßéáíóúçñ'-]+)?)"
SPIELER_VOR = re.compile(NAME + r"\s+(?:trifft|wird treffen|macht (?:auch |heute |sicher |wieder |bestimmt |safe |noch |mal )?(?:das|ein|den|sein|zwei)\w* tor\w*|"
                         r"netzt|knipst|schießt (?:ein|das|sein)\w* tor|mit (?:einem )?doppelpack|"
                         r"als torschütze)", re.I)
SPIELER_NACH = re.compile(r"(?:tor von|tor durch|torschütze(?:n)?(?: ist| wird| sind)?|anytime|scorer)"
                          r"\s+(?:auf\s+|ist\s+|wird\s+)?" + NAME, re.I)
KEIN_NAME = {"der", "die", "das", "er", "sie", "es", "wer", "keiner", "jeder", "einer", "man", "beide",
             "dann", "und", "aber", "also", "ich", "wir", "da", "hier", "heute", "auch", "der eine",
             "chat", "bruder", "digga", "jemand", "irgendwer", "team"}


def _spieler(text, m):
    a, b = _satz_start(text, m.start()), _satz_ende(text, m.end())
    satz = text[a:b]
    names = [x.group(1) for x in SPIELER_VOR.finditer(satz)] + \
            [x.group(1) for x in SPIELER_NACH.finditer(satz)]
    out = []
    for n in names:
        # führende Kleinwörter/Füllwörter abschneiden ("und Musiala" -> "Musiala")
        teile = n.split()
        while teile and (not teile[0][0].isupper() or teile[0].lower() in KEIN_NAME):
            teile.pop(0)
        n = " ".join(teile)
        if not n or n.lower() in KEIN_NAME or not n[0].isupper() or find_teams(n):
            continue   # Vereine ("Bayern trifft") sind keine Torschützen
        if n not in out:
            out.append(n)
    return out


def find_tips(text, start=0, end=None):
    """Sucht Tipps, deren Fundstelle zwischen start und end liegt (Kontext darf außerhalb liegen)."""
    end = len(text) if end is None else end
    tips = []
    for m in SCORE_RE.finditer(text):
        if not (start <= m.start() < end):
            continue
        try:
            h, g = _zahl(m.group(1)), _zahl(m.group(2))
        except (KeyError, ValueError):
            continue
        if h > 7 or g > 7:
            continue
        # "das 4:0", "nach dem 2:1", "zur Halbzeit 1:0" -> vergangenes/laufendes Ergebnis
        if re.search(r"(\b(das|dem|den|im|beim|steht|stand|halbzeit|letzte\w*|gestern|"
                     r"war|hinspiel)\s*)$", text[max(0, m.start() - 25):m.start()], re.I):
            continue
        # Vereine: zuerst im selben Satz vor dem Ergebnis, dann im Satz davor, dann danach
        pair = []
        for n in (1, 2):
            a = _satz_start(text, m.start(), n)
            pair = [t for _, t in find_teams(text[a:m.start()])][-2:]
            if len(pair) == 2:
                break
        if len(pair) < 2:
            after = [t for _, t in find_teams(text[m.end():_satz_ende(text, m.end())])]
            pair = (pair + [t for t in after if t not in pair])[:2]
        satz = text[_satz_start(text, m.start(), 2):_satz_ende(text, m.end())]
        if not pair and not TIPP_WORTE.search(satz):
            continue   # weder Verein noch Tipp-Wort in der Nähe -> vermutlich Quote/Formation
        tips.append({
            "art": "ergebnis", "pos": m.start(), "ergebnis": f"{h}:{g}", "teams": pair,
            "zitat": _zitat(text, m.start(), m.end()), "kontext": _kontext(text, m.start()),
            "torschuetzen": [], "tor_zitate": [],
        })
    for m in TOR_RE.finditer(text):
        # Wett-Begriffe wie "beide treffen" sind keine Torschützen-Tipps
        if re.search(r"beide\s*$", text[max(0, m.start() - 12):m.start()], re.I):
            continue
        if start <= m.start() < end:
            tips.append({"art": "tor", "pos": m.start(), "spieler": _spieler(text, m),
                         "zitat": _zitat(text, m.start(), m.end(), mit_vorsatz=False)})
    # mehrere Treffer im selben Satz ("trifft ... Doppelpack") zusammenfassen
    tips.sort(key=lambda t: t["pos"])
    merged = []
    for t in tips:
        prev = merged[-1] if merged else None
        if prev and t["art"] == "tor" and prev["art"] == "tor" and prev["zitat"] == t["zitat"]:
            prev["spieler"] += [n for n in t["spieler"] if n not in prev["spieler"]]
            continue
        merged.append(t)
    return merged


def link(all_tips):
    """Ordnet jeden Torschützen-Fund dem nächstgelegenen Ergebnis-Tipp zu (max. ~400 Zeichen)."""
    ergs = [t for t in all_tips if t["art"] == "ergebnis"]
    for t in all_tips:
        if t["art"] != "tor" or "zu" in t:
            continue
        best = None
        for e in ergs:
            d = t["pos"] - e["pos"]
            # bevorzugt ein Ergebnis davor; danach nur, wenn sehr nah
            if (0 <= d <= 400 or -150 <= d < 0) and (best is None or abs(d) < abs(t["pos"] - best["pos"])):
                best = e
        t["zu"] = best
        if best is not None:
            for n in t["spieler"]:
                if n not in best["torschuetzen"]:
                    best["torschuetzen"].append(n)
            if t["zitat"].strip("…") not in best["zitat"] and t["zitat"] not in best["tor_zitate"]:
                best["tor_zitate"].append(t["zitat"])


# ---------------------------------------------------------------- Telegram-Texte (HTML)

def _h(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def spiel(t):
    return " – ".join(t["teams"]) if t["teams"] else "Spiel nicht sicher erkannt"


def block(t):
    """Ein übersichtlicher Block für einen Ergebnis-Tipp."""
    zeilen = [f"⚽ <b>{_h(spiel(t))}</b>",
              f"📊 Tipp: <b>{t['ergebnis']}</b>"]
    if t["torschuetzen"]:
        zeilen.append(f"🥅 Torschützen: <b>{_h(', '.join(t['torschuetzen']))}</b>")
    zeilen.append(f"💬 <i>„{_h(t['zitat'])}“</i>")
    for z in t["tor_zitate"][:2]:
        zeilen.append(f"💬 <i>„{_h(z)}“</i>")
    if t["kontext"]:
        zeilen.append(f"📝 Davor: {_h(t['kontext'])}")
    return "\n".join(zeilen)


def tor_block(t):
    """Torschützen-Fund ohne neuen Ergebnis-Tipp (Nachtrag oder ohne Spielzuordnung)."""
    wer = ", ".join(t["spieler"]) if t["spieler"] else "Name nicht sicher erkannt"
    kopf = f"🥅 <b>Torschützen-Tipp: {_h(wer)}</b>"
    if t.get("zu"):
        kopf += f"\n⚽ zu {_h(spiel(t['zu']))} ({t['zu']['ergebnis']})"
    return kopf + f"\n💬 <i>„{_h(t['zitat'])}“</i>"


def live_message(new, gesendet_ids):
    """Nachricht für neu gefundene Tipps. gesendet_ids: id() schon gemeldeter Ergebnis-Tipps."""
    teile = []
    for t in new:
        if t["art"] == "ergebnis":
            teile.append(block(t))
        elif t.get("zu") is None or id(t["zu"]) in gesendet_ids:
            teile.append(tor_block(t))   # gehört zu keinem / einem früher gemeldeten Tipp
    if not teile:
        return ""
    kopf = "🔮 <b>Neuer Tipp von Firo</b>" if len(teile) == 1 else f"🔮 <b>{len(teile)} neue Tipps von Firo</b>"
    return kopf + "\n\n" + "\n\n".join(teile)


# "Das waren meine Tipps", "Predictions sind durch" … -> Übersicht sofort schicken
ENDE_RE = re.compile(
    r"(das war(?:en|'?s)? (?:es |dann )?(?:auch )?(?:schon )?(?:meine |die |alle |unsere )?"
    r"(?:tipps|predictions?|prognosen|vorhersagen)|"
    r"das war'?s (?:dann )?(?:mit|für) (?:den |die |meinen )?(?:tipps|predictions?|prognosen)|"
    r"(?:tipps|predictions?|prognosen) (?:sind )?(?:jetzt )?(?:alle )?(?:durch|fertig)|"
    r"fertig mit (?:den |meinen )?(?:tipps|predictions?|prognosen))", re.I)


def summary_message(all_tips, titel="📋 <b>Firos Prediction ist durch – zum Eintragen</b>"):
    """Geordnete Übersicht: pro Spiel der letzte Tipp, plus Torschützen."""
    spiele = {}
    for t in all_tips:
        if t["art"] == "ergebnis":
            k = "|".join(sorted(t["teams"])) or f"unklar{t['pos']}"
            alt = spiele.get(k)
            if alt:   # Tipp geändert -> neuen nehmen, Torschützen behalten
                t["torschuetzen"] = alt["torschuetzen"] + [n for n in t["torschuetzen"]
                                                           if n not in alt["torschuetzen"]]
                t["geaendert"] = alt["ergebnis"] != t["ergebnis"] and alt["ergebnis"]
            spiele[k] = t
    sicher = [t for t in spiele.values() if len(t["teams"]) == 2]
    unsicher = [t for t in spiele.values() if len(t["teams"]) < 2]
    lose = [t for t in all_tips if t["art"] == "tor" and t.get("zu") is None and t["spieler"]]
    if not spiele and not lose:
        return titel + "\n\nIch habe keine Ergebnistipps erkannt."

    zeilen = [titel, ""]
    for i, t in enumerate(sicher, 1):
        z = f"{i}. <b>{_h(spiel(t))}  {t['ergebnis']}</b>"
        if t.get("geaendert"):
            z += f"  <i>(vorher {t['geaendert']})</i>"
        zeilen.append(z)
        if t["torschuetzen"]:
            zeilen.append(f"     🥅 {_h(', '.join(t['torschuetzen']))}")
    if unsicher:
        zeilen += ["", "❓ <b>Spiel nicht sicher erkannt:</b>"]
        for t in unsicher:
            zeilen.append(f"• <b>{t['ergebnis']}</b> {('(' + _h(t['teams'][0]) + ') ') if t['teams'] else ''}"
                          f"– <i>„{_h(_kuerzen(t['zitat'], 90))}“</i>")
    if lose:
        zeilen += ["", "🥅 <b>Weitere Torschützen-Tipps:</b>"]
        for t in lose:
            zeilen.append(f"• {_h(', '.join(t['spieler']))} – <i>„{_h(_kuerzen(t['zitat'], 90))}“</i>")
    return "\n".join(zeilen)


def key(t):
    if t["art"] == "tor":
        return "tor|" + re.sub(r"\W", "", t["zitat"].lower())[:80]
    return "erg|" + "|".join(t["teams"]) + "|" + t["ergebnis"]
