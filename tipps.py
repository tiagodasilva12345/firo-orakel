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
    r"tipp|tippe|prognose|prediction|vorhersage|ich sag(?:e)?(?! (?:dir|euch|ehrlich|mal|doch|ja))|"
    r"ich glaub|endet|gewinnt|ergebnis|ausgang|wird es|geht aus|mein\w* pick|"
    r"logg\w*|einlogg\w*|\block\w*|sieg für|für (?:die |den )?[A-ZÄÖÜ]", re.I)
TOR_RE = re.compile(
    r"(trifft|treffen|torschütze|torschützen|macht (?:auch |heute |sicher |wieder |bestimmt |safe |noch |mal )?"
    r"(?:das|ein|den|sein) tor|tor (?:von|durch|für)|netzt|knipst|schießt (?:ein|das) tor|doppelpack|"
    r"scorer|anytime|\block\w* [\wäöüß-]+(?: [\wäöüß-]+)? ein\b|logg\w* (?:wir |ich )?(?:auch )?ein\b|"
    r"einlogg\w*|gehen wir (?:auch )?(?:mit|auf)|geh(?:e)? ich mit)", re.I)
# Nicht-Namen, die in "lock ... ein" / "gehen wir mit ..." vorkommen
KEIN_SPIELER = {"sieg", "siege", "unentschieden", "remis", "niederlage", "over", "under", "tor", "tore",
                "quote", "schein", "wette", "spiel", "ergebnis", "platzverweis", "karte", "karten", "ecke",
                "ecken", "heimsieg", "auswärtssieg", "x", "euro", "honis", "geld", "beide", "ahnung", "keine",
                "keinem", "wem", "niemand", "egal", "irgendwem", "chat", "torschützen"}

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
    "Galatasaray": ["galatasaray", "gala"], "Trabzonspor": ["trabzon", "trabzonspor"],
    "Deportivo": ["deportivo"], "Slavia Prag": ["slavia"], "Sparta Prag": ["sparta"], "Fenerbahce": ["fenerbahce", "fener"],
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
            cand = _norm(" ".join(x[1] for x in words[i:i + n])).strip(". ")
            for alias, name in _ALIASE:
                if cand == alias or (len(alias) >= 6 and len(cand) >= 5 and cand[:2] == alias[:2] and
                                     difflib.SequenceMatcher(None, cand, alias).ratio() >= 0.8):
                    hit = (n, name)
                    break
            if hit:
                break
        if hit:
            found.append((pos, hit[1]))
            i += hit[0]
        else:
            i += 1
    return found


def _letzte_zwei(namen):
    """Die zwei zuletzt genannten verschiedenen Vereine, in Nennungsreihenfolge."""
    out = []
    for n in reversed(namen):
        if n not in out:
            out.insert(0, n)
        if len(out) == 2:
            break
    return out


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
SPIELER_NACH = re.compile(
    r"(?:tor von|tor durch|torschütze(?:n)?(?: ist| wird| sind)?|anytime|scorer|"
    r"gehen wir (?:auch )?(?:mit|auf)|geh(?:e)? ich mit|\block(?:e|en)?|logg?e ich|würde (?:ich )?)"
    r"\s+(?:auf\s+|ist\s+|wird\s+)?" + NAME, re.I)
# "Konte, Aslany loggen wir ein" / "Kane und Musiala lock ich ein"
SPIELER_LISTE = re.compile(
    r"((?:[A-ZÄÖÜ][\wäöüßéáíóúçñ'-]+(?:,\s*|\s+und\s+|\s+oder\s+))*[A-ZÄÖÜ][\wäöüßéáíóúçñ'-]+)"
    r"\s+(?:loggen wir|logge ich|lock(?:e|en)? (?:ich|wir))\s+(?:auch\s+)?ein")
# "Und bei Bayern Bischof." direkt nach einer Torschützen-Ansage
BEI_TEAM = re.compile(r"\bbei\s+([\wäöüß]+)\s+([A-ZÄÖÜ][\wäöüßéáíóúçñ'-]+)\s*[.!?]")
KEIN_NAME = {"der", "die", "das", "er", "sie", "es", "wer", "keiner", "jeder", "einer", "man", "beide",
             "dann", "und", "aber", "also", "ich", "wir", "da", "hier", "heute", "auch", "der eine",
             "chat", "bruder", "digga", "jemand", "irgendwer", "team"}


def _saubere_namen(names):
    out = []
    for n in names:
        # führende Kleinwörter/Füllwörter abschneiden ("und Musiala" -> "Musiala")
        teile = n.split()
        while teile and (not teile[0][0].isupper() or teile[0].lower() in KEIN_NAME):
            teile.pop(0)
        while teile and (not teile[-1][0].isupper() or teile[-1].lower() in KEIN_NAME):
            teile.pop()   # "Bischoff ein" -> "Bischoff"
        n = " ".join(teile)
        if (not n or n.lower() in KEIN_NAME or n.lower() in KEIN_SPIELER
                or not n[0].isupper() or find_teams(n)):
            continue   # Vereine ("Bayern trifft") und Wett-Begriffe sind keine Torschützen
        if n not in out:
            out.append(n)
    return out


def _spieler(text, m):
    a, b = _satz_start(text, m.start()), _satz_ende(text, m.end())
    satz = text[a:b]
    names = [x.group(1) for x in SPIELER_VOR.finditer(satz)] + \
            [x.group(1) for x in SPIELER_NACH.finditer(satz)]
    for x in SPIELER_LISTE.finditer(satz):
        names += re.split(r",\s*|\s+und\s+|\s+oder\s+", x.group(1))
    # Folgesatz "Und bei Bayern Bischof."
    nb = _satz_ende(text, b + 1) if b < len(text) else b
    x = BEI_TEAM.search(text[b:nb + 1])
    if x and find_teams(x.group(1)):
        names.append(x.group(2))
    return _saubere_namen(names)


_VERGANGEN_NACH = re.compile(r"^\W*(?:\w+\s+){0,2}(gewonnen|verloren|gespielt|geschlagen|abgeschlossen|"
                             r"ausgegangen|geendet)\b", re.I)
_KEIN_ERGEBNIS_NACH = re.compile(r"^\s*(Spieler|Spiele|Mal|Minuten|Tage|Wochen|Monate|Euro|Prozent|Karten|"
                                 r"Ecken|Punkte|Leute|Siege|Niederlagen|Tore|Uhr|K\b|Quote)", re.I)
_VERGANGEN_KONTEXT = re.compile(r"letzte[nr]? (?:spiel|wochen|saison)|letztes spiel|gestern|hinspiel|"
                                r"vorige woche|letzte woche", re.I)
_VERNEINT = re.compile(r"(glaub|belie\w*|denk)\w*\s+(?:\w+\s+){0,2}nicht", re.I)
_GEGEN = re.compile(r"^\W*(?:gegen|vs\.?|versus|-|–)\W*$", re.I)


def _letztes_spiel(text, pos):
    """Das zuletzt genannte Spiel 'X gegen Y' vor pos (für Tipps, bei denen nur ein Verein fällt)."""
    a = max(0, pos - 10000)
    teams = find_teams(text[a:pos])
    for (p1, t1), (p2, t2) in reversed(list(zip(teams, teams[1:]))):
        zwischen = text[a + p1:a + p2]
        zwischen = zwischen[zwischen.find(" "):] if " " in zwischen else ""
        if t1 != t2 and _GEGEN.match(zwischen):
            return [t1, t2]
    return []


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
        nach = text[m.end():m.end() + 40]
        if _VERGANGEN_NACH.search(nach) or _KEIN_ERGEBNIS_NACH.search(nach):
            continue   # "1-0 gewonnen", "3-4 Spieler"
        s_a, s_b = _satz_start(text, m.start(), 2), _satz_ende(text, m.end())
        satz = text[s_a:s_b]
        vor = text[max(_satz_start(text, m.start()), m.start() - 30):m.start()]
        if re.search(r"\b(über|unter|over|under|nicht|kein\w*)\b", vor, re.I) or re.search(r"quote", satz, re.I):
            continue   # "über 1-5 … Quote", "nicht auf 2-0 gehen"
        if _VERGANGEN_KONTEXT.search(satz) or _VERNEINT.search(text[m.end():s_b]):
            continue   # "Bayern letzte Spiele: 3-5 …", "4-1, ich glaube nicht"
        # Vereine: zuerst im selben Satz vor dem Ergebnis, dann im Satz davor, dann danach
        pair = []
        for n in (1, 2):
            a = _satz_start(text, m.start(), n)
            pair = _letzte_zwei([t for _, t in find_teams(text[a:m.start()])])
            if len(pair) == 2:
                break
        if len(pair) < 2:
            after = [t for _, t in find_teams(text[m.end():s_b])]
            for t in after:
                if t not in pair and len(pair) < 2:
                    pair.append(t)
        # Nur ein/kein Verein -> zum zuletzt angesagten Spiel "X gegen Y" zuordnen
        if len(pair) < 2:
            spiel_ = _letztes_spiel(text, m.start())
            if spiel_ and (not pair or pair[0] in spiel_):
                pair = spiel_
        # "2-1 für Hoffenheim" / "Sieg für Bayern"
        sieger = None
        x = re.match(r"^\s*,?\s*(?:für|sieg für)\s+(?:die\s+|den\s+)?([\wäöüß.]+(?:\s[\wäöüß]+)?)", nach, re.I) \
            or re.search(r"sieg für\s+(?:die\s+|den\s+)?([\wäöüß.]+)", text[_satz_start(text, m.start()):s_b], re.I)
        if x:
            t = find_teams(x.group(1).rstrip(".,!?"))
            if t:
                sieger = t[0][1]
                if sieger not in pair:
                    pair = (pair + [sieger])[-2:]
        # "Dann St. Pauli gegen Köln, 1:0" – Spiel direkt davor angesagt, zählt als Tipp
        angesagt = len(pair) == 2 and re.search(r"\bgegen\b|\bvs\b", text[_satz_start(text, m.start()):m.start()], re.I)
        sicher = bool(sieger or angesagt or TIPP_WORTE.search(satz))
        if not pair and not sicher:
            continue   # weder Verein noch Tipp-Wort in der Nähe -> vermutlich Quote/Formation
        tips.append({
            "art": "ergebnis", "pos": m.start(), "ergebnis": f"{h}:{g}", "teams": pair,
            "sieger": sieger, "sicher": sicher,
            "zitat": _zitat(text, m.start(), m.end()), "kontext": _kontext(text, m.start()),
            "torschuetzen": [], "tor_zitate": [],
        })
    for m in TOR_RE.finditer(text):
        # Wett-Begriffe wie "beide treffen" sind keine Torschützen-Tipps
        if re.search(r"beide\s*$", text[max(0, m.start() - 12):m.start()], re.I):
            continue
        if start <= m.start() < end:
            spieler = _spieler(text, m)
            if spieler:   # ohne erkennbaren Namen (z. B. Songtexte) nicht melden
                tips.append({"art": "tor", "pos": m.start(), "spieler": spieler,
                             "zitat": _zitat(text, m.start(), m.end(), mit_vorsatz=False)})
    # mehrere Treffer im selben Satz ("trifft ... Doppelpack") zusammenfassen
    tips.sort(key=lambda t: t["pos"])
    merged = []
    for t in tips:
        prev = merged[-1] if merged else None
        if prev and t["art"] == "tor" and prev["art"] == "tor" and (
                prev["zitat"] == t["zitat"] or set(t["spieler"]) <= set(prev["spieler"])):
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
            if (0 <= d <= 900 or -400 <= d < 0) and (best is None or abs(d) < abs(t["pos"] - best["pos"])):
                best = e
        t["zu"] = best
        if best is not None:
            for n in t["spieler"]:
                _name_dazu(best["torschuetzen"], n)
            if t["zitat"].strip("…") not in best["zitat"] and t["zitat"] not in best["tor_zitate"]:
                best["tor_zitate"].append(t["zitat"])


# ---------------------------------------------------------------- Telegram-Texte (HTML)

def _h(s):
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def spiel(t):
    return " – ".join(t["teams"]) if t["teams"] else "Spiel nicht sicher erkannt"


def ergebnis(t):
    return f"{t['ergebnis']} für {t['sieger']}" if t.get("sieger") else t["ergebnis"]


def block(t):
    """Ein übersichtlicher Block für einen Ergebnis-Tipp."""
    zeilen = []
    if not t.get("sicher", True):
        zeilen.append("❓ <i>unsicher – vielleicht nur nebenbei erwähnt</i>")
    zeilen += [f"⚽ <b>{_h(spiel(t))}</b>",
               f"📊 Tipp: <b>{_h(ergebnis(t))}</b>"]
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
    kopf = f"🥅 <b>Torschützen-Tipp: {_h(', '.join(t['spieler']))}</b>"
    if t.get("zu"):
        kopf += f"\n⚽ zu {_h(spiel(t['zu']))}"
    return kopf + f"\n💬 <i>„{_h(t['zitat'])}“</i>"


def live_message(new, gesendet_ids):
    """Nachricht für neu gefundene Tipps. gesendet_ids: id() schon gemeldeter Ergebnis-Tipps."""
    teile = []
    for t in new:
        if t["art"] == "ergebnis":
            if t.get("sicher", True):
                teile.append(block(t))
        elif t.get("zu") is None or id(t["zu"]) in gesendet_ids:
            teile.append(tor_block(t))   # gehört zu keinem / einem früher gemeldeten Tipp
    if not teile:
        return ""
    kopf = "🔮 <b>Neuer Tipp von Firo</b>" if len(teile) == 1 else f"🔮 <b>{len(teile)} neue Tipps von Firo</b>"
    return kopf + "\n\n" + "\n\n".join(teile)


def _name_dazu(liste, n):
    """Spieler nur einmal aufnehmen – auch bei leicht anderer Schreibweise (Bischof/Bischoff)."""
    if not any(difflib.SequenceMatcher(None, n.lower(), x.lower()).ratio() >= 0.85 for x in liste):
        liste.append(n)


def _spiel_key(t):
    return "|".join(sorted(t["teams"]))


# "Das waren meine Tipps", "Predictions sind durch" … -> Übersicht sofort schicken
ENDE_RE = re.compile(
    r"(das war(?:en|'?s)? (?:es |dann )?(?:auch )?(?:schon )?(?:meine |die |alle |unsere )?"
    r"(?:tipps|predictions?|prognosen|vorhersagen)|"
    r"das war'?s (?:dann )?(?:mit|für) (?:den |die |meinen )?(?:tipps|predictions?|prognosen)|"
    r"(?:tipps|predictions?|prognosen) (?:sind )?(?:jetzt )?(?:alle )?(?:durch|fertig)|"
    r"fertig mit (?:den |meinen )?(?:tipps|predictions?|prognosen))", re.I)


def summary_message(all_tips, titel="📋 <b>Firos Prediction ist durch – zum Eintragen</b>"):
    """Geordnete Übersicht: pro Spiel der letzte sichere Tipp, plus alle Torschützen zu dem Spiel."""
    spiele, scorer = {}, {}
    for t in all_tips:
        if t["art"] == "ergebnis" and t["teams"]:
            for n in t["torschuetzen"]:
                _name_dazu(scorer.setdefault(_spiel_key(t), []), n)
        if t["art"] == "tor" and t.get("zu") and t["zu"]["teams"]:
            for n in t["spieler"]:
                _name_dazu(scorer.setdefault(_spiel_key(t["zu"]), []), n)
    for t in all_tips:
        if t["art"] == "ergebnis" and t.get("sicher", True):
            k = _spiel_key(t) or f"unklar{t['pos']}"
            alt = spiele.get(k)
            t["geaendert"] = alt and ergebnis(alt) != ergebnis(t) and ergebnis(alt)
            spiele[k] = t
    vielleicht = [t for t in all_tips if t["art"] == "ergebnis" and not t.get("sicher", True)
                  and (_spiel_key(t) or f"unklar{t['pos']}") not in spiele]
    sicher = [t for t in spiele.values() if len(t["teams"]) == 2]
    unklar = [t for t in spiele.values() if len(t["teams"]) < 2]
    zugeordnet = {n for v in scorer.values() for n in v}
    def _bekannt(n):
        return any(difflib.SequenceMatcher(None, n.lower(), z.lower()).ratio() >= 0.85 for z in zugeordnet)
    lose = [t for t in all_tips if t["art"] == "tor" and not all(_bekannt(n) for n in t["spieler"])]
    if not spiele and not lose:
        return titel + "\n\nIch habe keine Ergebnistipps erkannt."

    zeilen = [titel, ""]
    for i, t in enumerate(sicher, 1):
        z = f"{i}. <b>{_h(spiel(t))}</b>\n     📊 <b>{_h(ergebnis(t))}</b>"
        if t.get("geaendert"):
            z += f"  <i>(vorher {_h(t['geaendert'])})</i>"
        zeilen.append(z)
        if scorer.get(_spiel_key(t)):
            zeilen.append(f"     🥅 {_h(', '.join(scorer[_spiel_key(t)]))}")
    if unklar:
        zeilen += ["", "❓ <b>Spiel nicht sicher erkannt:</b>"]
        for t in unklar:
            zeilen.append(f"• <b>{_h(ergebnis(t))}</b> {('(' + _h(t['teams'][0]) + ') ') if t['teams'] else ''}"
                          f"– <i>„{_h(_kuerzen(t['zitat'], 90))}“</i>")
    if vielleicht:
        zeilen += ["", "🤔 <b>Nur nebenbei erwähnt (wahrscheinlich kein Tipp):</b>"]
        for t in vielleicht:
            zeilen.append(f"• {_h(spiel(t))} <b>{_h(ergebnis(t))}</b> – <i>„{_h(_kuerzen(t['zitat'], 80))}“</i>")
    if lose:
        zeilen += ["", "🥅 <b>Weitere Torschützen-Tipps:</b>"]
        for t in lose:
            zeilen.append(f"• {_h(', '.join(t['spieler']))} – <i>„{_h(_kuerzen(t['zitat'], 90))}“</i>")
    return "\n".join(zeilen)


def key(t):
    if t["art"] == "tor":
        return "tor|" + re.sub(r"\W", "", t["zitat"].lower())[:80]
    return "erg|" + _spiel_key(t) + "|" + ergebnis(t)
