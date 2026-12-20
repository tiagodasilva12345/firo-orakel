#!/usr/bin/env python3
"""Hört bei Firos Twitch-Stream mit und schickt seine Ergebnistipps per Telegram.

Ablauf:
  1. Alle paar Minuten prüfen, ob der Kanal live ist (streamlink).
  2. Wenn live: Ton aufnehmen, in 60-Sekunden-Stücke schneiden (ffmpeg).
  3. Jedes Stück lokal mit faster-whisper auf Deutsch transkribieren.
  4. In der Mitschrift lokal nach Ergebnissen, Vereinen und Torschützen suchen
     (tipps.py, kostenlos, kein KI-Dienst).
  5. Jede Fundstelle sofort per Telegram schicken (mit Zitat),
     und sobald er mit der Prediction fertig ist, eine Übersicht zum Eintragen.

Aufruf:
  python orakel.py                 # dauerhaft laufen, auf Livestreams warten
  python orakel.py --chat-id       # Telegram-Chat-ID herausfinden
  python orakel.py --test-telegram # Testnachricht schicken
  python orakel.py --url https://www.twitch.tv/videos/123 --minutes 20
                                   # Test mit einem alten Stream (VOD)
"""

import argparse
import datetime as dt
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


import tipps

BASE = Path(__file__).resolve().parent
DATA = BASE / "daten"
try:
    FFMPEG = shutil.which("ffmpeg") or __import__("imageio_ffmpeg").get_ffmpeg_exe()
except ImportError:
    FFMPEG = "ffmpeg"
STREAMLINK = str(Path(sys.executable).parent / "streamlink")


# ---------------------------------------------------------------- Konfiguration

def load_config():
    cfg = {}
    env_file = BASE / "config.env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                cfg[k.strip()] = v.strip().strip('"').strip("'")
    # Umgebungsvariablen (z. B. GitHub-Secrets) haben Vorrang vor config.env
    for k in ("TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "CHANNEL", "CHECK_INTERVAL",
              "PREDICTION_PAUSE", "WHISPER_MODEL"):
        if os.environ.get(k, "").strip():
            cfg[k] = os.environ[k].strip()   # beim Einfügen mitgerutschte Leerzeichen/Zeilenumbrüche
    cfg.setdefault("CHANNEL", "firo_orakel")
    cfg.setdefault("CHECK_INTERVAL", "120")
    # So viele Sekunden ohne neuen Tipp -> Prediction gilt als fertig, Übersicht kommt
    cfg.setdefault("PREDICTION_PAUSE", "360")
    cfg.setdefault("WHISPER_MODEL", "medium")
    return cfg


CFG = load_config()


def log(msg):
    print(f"[{dt.datetime.now():%Y-%m-%d %H:%M:%S}] {msg}", flush=True)


# ---------------------------------------------------------------- Telegram

def telegram(method, **params):
    token = CFG.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN fehlt in config.env")
    data = urllib.parse.urlencode(params).encode()
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/{method}", data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode())


def gh_error(msg):
    """Fehler auch als GitHub-Annotation ausgeben (ohne Login sichtbar)."""
    log(msg)
    if os.environ.get("GITHUB_ACTIONS"):
        print("::error::" + msg.replace("%", "%25").replace("\r", "").replace("\n", "%0A"), flush=True)


def send(text, strict=False):
    chat = CFG.get("TELEGRAM_CHAT_ID")
    if not chat or not CFG.get("TELEGRAM_BOT_TOKEN"):
        gh_error("TELEGRAM_BOT_TOKEN oder TELEGRAM_CHAT_ID fehlt – Nachricht nur im Log:\n" + text)
        if strict:
            raise SystemExit(1)
        return False
    fehler = ""
    for attempt in range(3):
        try:
            telegram("sendMessage", chat_id=chat, text=text, parse_mode="HTML",
                     disable_web_page_preview="true")
            return True
        except urllib.error.HTTPError as e:
            fehler = f"HTTP {e.code}: {e.read().decode(errors='ignore')[:300]}"
            if e.code in (400, 401, 403, 404):
                break   # falscher Token / falsche Chat-ID – nochmal versuchen bringt nichts
        except Exception as e:  # Netzwerk weg o. Ä. – kurz warten, nochmal
            fehler = str(e)
        time.sleep(5 * (attempt + 1))
    gh_error(f"Telegram-Nachricht konnte nicht gesendet werden ({fehler}). "
             f"Token-Länge {len(CFG['TELEGRAM_BOT_TOKEN'])}, Chat-ID {chat[:3]}…")
    if strict:
        raise SystemExit(1)
    return False


def print_chat_id():
    res = telegram("getUpdates")
    chats = {}
    for upd in res.get("result", []):
        msg = upd.get("message") or upd.get("channel_post") or {}
        chat = msg.get("chat")
        if chat:
            chats[chat["id"]] = chat.get("first_name") or chat.get("title") or ""
    if not chats:
        print("Keine Nachrichten gefunden. Schreib deinem Bot in Telegram zuerst irgendwas "
              "(z. B. /start) und starte das hier dann nochmal.")
        return
    for cid, name in chats.items():
        print(f"TELEGRAM_CHAT_ID={cid}   ({name})")


# ---------------------------------------------------------------- Twitch / Audio

def is_live():
    url = f"https://www.twitch.tv/{CFG['CHANNEL']}"
    try:
        out = subprocess.run([STREAMLINK, "--json", url], capture_output=True,
                             text=True, timeout=60).stdout
        return "streams" in json.loads(out or "{}")
    except Exception as e:
        log(f"Live-Check fehlgeschlagen: {e}")
        return False


def start_recording(url, chunk_dir, minutes=None):
    """streamlink -> ffmpeg, schreibt 16-kHz-Mono-WAVs à 60 s nach chunk_dir."""
    sl = subprocess.Popen(
        [STREAMLINK, "--twitch-disable-ads", "-O", url, "audio_only,worst"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    ff_cmd = [FFMPEG, "-loglevel", "error", "-i", "pipe:0"]
    if minutes:
        ff_cmd += ["-t", str(int(minutes * 60))]
    ff_cmd += ["-vn", "-ac", "1", "-ar", "16000", "-f", "segment",
               "-segment_time", "60", str(chunk_dir / "teil_%05d.wav")]
    ff = subprocess.Popen(ff_cmd, stdin=sl.stdout, stderr=subprocess.DEVNULL)
    sl.stdout.close()
    return sl, ff


_whisper = None


def transcribe(wav):
    global _whisper
    if _whisper is None:
        from faster_whisper import WhisperModel
        log(f"Lade Spracherkennung ({CFG['WHISPER_MODEL']}) …")
        _whisper = WhisperModel(CFG["WHISPER_MODEL"], device="cpu", compute_type="int8",
                                download_root=str(BASE / "modelle"))
    segments, _ = _whisper.transcribe(
        str(wav), language="de", vad_filter=True, beam_size=1,
        initial_prompt="Fußball, Bundesliga, Champions League, Tipp, Prognose, Torschütze.")
    return " ".join(seg.text.strip() for seg in segments).strip()


# ---------------------------------------------------------------- Ein Stream

def run_session(url, minutes=None, notify_start=True, deadline=None):
    stamp = f"{dt.datetime.now():%Y-%m-%d_%H-%M}"
    session_dir = DATA / stamp
    chunk_dir = session_dir / "audio"
    chunk_dir.mkdir(parents=True, exist_ok=True)
    transcript_file = session_dir / "mitschrift.txt"
    log(f"Aufnahme startet: {url} -> {session_dir}")
    if notify_start:
        send(f"🔴 Firo ist live – ich höre mit und schicke dir seine Tipps.\n{url}")

    sl, ff = start_recording(url, chunk_dir, minutes)
    text = ""          # gesamte Mitschrift
    checked = 0        # bis hierhin wurde schon nach Tipps gesucht
    sent = set()
    found = []
    done = set()

    gemeldet = set()   # id() der schon gemeldeten Ergebnis-Tipps
    letzter_tipp = 0.0       # Zeitpunkt des letzten neuen Tipps
    tipp_ende_pos = 0        # Textstelle des letzten Tipps (danach nach "das waren die Tipps" suchen)
    offen = False            # gibt es Tipps, die noch in keiner Übersicht standen?
    uebersichten = 0

    def check(final=False):
        # Die letzten ~2 Sätze erst prüfen, wenn danach noch Text kam – so landen
        # Torschützen, die er direkt nach dem Ergebnis nennt, in derselben Nachricht.
        nonlocal checked, letzter_tipp, tipp_ende_pos, offen
        until = len(text) if final else max(checked, len(text) - 300)
        new = []
        for t in tipps.find_tips(text, checked, until):
            k = tipps.key(t)
            if k not in sent:
                sent.add(k)
                found.append(t)
                new.append(t)
        checked = until
        tipps.link(found)
        msg = tipps.live_message(new, gemeldet)
        gemeldet.update(id(t) for t in new if t["art"] == "ergebnis")
        if msg:
            send(msg)
            log(f"{len(new)} Fundstelle(n) gesendet")
        if any(t["art"] == "ergebnis" for t in new):
            letzter_tipp = time.time()
            tipp_ende_pos = max(t["pos"] for t in new)
            offen = True

    def uebersicht(grund):
        nonlocal offen, uebersichten
        uebersichten += 1
        titel = ("📋 <b>Firos Prediction ist durch – zum Eintragen</b>" if uebersichten == 1 else
                 "📋 <b>Neue Tipps – aktualisierte Übersicht zum Eintragen</b>")
        send(tipps.summary_message(found, titel))
        offen = False
        log(f"Übersicht gesendet ({grund})")

    def prediction_fertig():
        if not offen:
            return None
        if tipps.ENDE_RE.search(text, tipp_ende_pos):
            return "er hat die Tipps beendet"
        if time.time() - letzter_tipp >= int(CFG["PREDICTION_PAUSE"]):
            return "keine neuen Tipps mehr"
        return None

    def process_new(final=False):
        nonlocal text
        files = sorted(chunk_dir.glob("teil_*.wav"))
        if not final:
            files = files[:-1]   # das letzte Stück wird noch geschrieben
        for f in files:
            if f.name in done:
                continue
            part = transcribe(f)
            done.add(f.name)
            f.unlink(missing_ok=True)   # Audio wird nicht aufbewahrt
            if part:
                text += part + "\n"
                with transcript_file.open("a", encoding="utf-8") as fh:
                    fh.write(part + "\n")
                log(f"{f.name}: {part[:100]}")
                check()

    while ff.poll() is None:
        if deadline and time.time() > deadline:
            log("Maximale Laufzeit erreicht – der nächste Durchlauf hört weiter zu.")
            ff.terminate()
            break
        time.sleep(10)
        process_new()
        grund = prediction_fertig()
        if grund:
            check(final=True)   # auch die letzten Sätze noch auswerten
            uebersicht(grund)

    sl.terminate()
    process_new(final=True)
    check(final=True)
    shutil.rmtree(chunk_dir, ignore_errors=True)

    if offen:
        uebersicht("Stream beendet")
    elif not found:
        send("🏁 <b>Stream vorbei</b>\n\nIch habe diesmal keine Ergebnistipps erkannt.")
    log(f"Session beendet. Mitschrift: {transcript_file}")


# ---------------------------------------------------------------- Hauptschleife

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--chat-id", action="store_true")
    ap.add_argument("--test-telegram", action="store_true")
    ap.add_argument("--url", help="einzelnen Stream/VOD verarbeiten (Test)")
    ap.add_argument("--minutes", type=float, help="nur die ersten N Minuten (Test)")
    ap.add_argument("--once", action="store_true",
                    help="einmal prüfen; wenn live, mithören bis Streamende (für GitHub Actions)")
    ap.add_argument("--max-minutes", type=float, help="mit --once: höchstens so lange laufen")
    ap.add_argument("--watch", type=float, metavar="MINUTEN",
                    help="so lange alle 2 Min. prüfen und bei Livestream mithören (für GitHub Actions)")
    args = ap.parse_args()

    if args.chat_id:
        return print_chat_id()
    if args.test_telegram:
        send("✅ Testnachricht: Der Firo-Orakel-Bot funktioniert.", strict=True)
        return log("Testnachricht gesendet.")
    if args.url:
        return run_session(args.url, args.minutes, notify_start=False)

    url = f"https://www.twitch.tv/{CFG['CHANNEL']}"
    if args.watch:
        deadline = time.time() + args.watch * 60
        erster_check = True
        log(f"Warte bis zu {args.watch:.0f} Min. darauf, dass {CFG['CHANNEL']} live geht …")
        while time.time() < deadline - 120:
            if is_live():
                # Schon beim ersten Check live -> wahrscheinlich hat ein vorheriger Durchlauf
                # bereits "ist live" gemeldet; dann nicht nochmal melden.
                run_session(url, notify_start=not erster_check, deadline=deadline)
            erster_check = False
            time.sleep(int(CFG["CHECK_INTERVAL"]))
        return log("Laufzeit vorbei – der nächste Durchlauf übernimmt.")
    if args.once:
        if not is_live():
            return log("Nicht live.")
        deadline = time.time() + args.max_minutes * 60 if args.max_minutes else None
        # Wenn ein vorheriger Durchlauf wegen Zeitlimit endete, nicht nochmal "ist live" melden
        neu = os.environ.get("SCHON_GEMELDET") != "1"
        try:
            return run_session(url, notify_start=neu, deadline=deadline)
        except Exception:
            # Als GitHub-Annotation ausgeben, damit der Fehler ohne Login sichtbar ist
            import traceback
            tb = traceback.format_exc()
            print("::error::" + tb.replace("%", "%25").replace("\r", "").replace("\n", "%0A"))
            raise

    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log(f"Warte darauf, dass {CFG['CHANNEL']} live geht …")
    while True:
        if is_live():
            try:
                run_session(url)
            except Exception as e:
                log(f"Fehler in der Session: {e}")
            time.sleep(60)
        time.sleep(int(CFG["CHECK_INTERVAL"]))


if __name__ == "__main__":
    main()
