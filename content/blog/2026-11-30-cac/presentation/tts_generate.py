#!/usr/bin/env python3
"""Regenerate the per-slide narration from the deck's speaker notes.

The deck keeps the real spelling; only the text SENT to ElevenLabs is
respelled.  eleven_multilingual_v2 does not support <phoneme> tags, so
pronunciation is controlled by respelling, which works on every model.

  python3 tts_generate.py --dry-run     # print what would be spoken
  python3 tts_generate.py               # ONE take, cut into audio/slide<h>.0.mp3
  python3 tts_generate.py --per-slide   # legacy: one request per slide
  python3 tts_generate.py --recut       # re-cut the cached take, no API call
  python3 tts_generate.py --verify      # transcribe audio/ clips (nlmixr2 spelled
                                        # right) and check each opens with its words
  python3 tts_generate.py --draft       # FREE local draft via piper -- no API call,
                                        # no key needed; audio-draft/slide<h>.0.wav
                                        # plus a concatenated full-draft.wav.  Runs
                                        # the exact same slides_from()/spoken() text
                                        # through a local voice, so it catches the
                                        # same sentence-break/gap bugs and lets you
                                        # hear pacing before spending a real take.
"""
import re, sys, html, time, pathlib, subprocess, requests

DECK   = pathlib.Path(__file__).with_name("cac.html")
OUT    = pathlib.Path(__file__).with_name("audio")

# -- free local draft voice (piper, no API, no cost) -----------------------
# Self-contained release binary (bundles its own espeak-ng + onnxruntime),
# no apt/pip needed.  https://github.com/rhasspy/piper/releases
PIPER_BIN    = pathlib.Path.home() / ".local/opt/piper/piper"
PIPER_VOICE  = pathlib.Path.home() / ".local/opt/piper-voices/en_US-ryan-medium.onnx"
DRAFT_OUT    = pathlib.Path(__file__).with_name("audio-draft")
DRAFT_GAP_S  = 0.5   # silence spliced between slides in the concatenated preview

VOICE  = "Q2BxE1QwrstK5TvS1kaT"
# Back to multilingual_v2: it matches the cloned voice better than eleven_v3,
# which was tried for its audio tags.  v2 has NO tag support -- it reads
# "[cheerful][smiling]" out loud -- so the tag is empty and the warmth has to
# come from `style` instead.  Every SAY entry below is re-measured under v2.
MODEL  = "eleven_multilingual_v2"
TAG    = ""

# Continuity across slides comes from recording ONE take (see single_take()),
# so stability can be lower here and let more expression through; style is what
# gives the read its smile.
# Listeners said the 0.30/0.72 read sounded like someone reading a script, so
# this deck lowers stability for more pitch and pacing variation and lifts
# style for more emphasis (2026-11-05).
VOICE_SETTINGS = {"stability": 0.28, "similarity_boost": 0.75,
                  "style": 0.82, "use_speaker_boost": True,
                  # Pace is controlled HERE and nowhere else: per-word re-timing
                  # in post (TERM_* below) made the read sound processed AND
                  # mispronounced FOCEI, so it is off.
                  #
                  # 1.0 is the default now.  1.13 is the practical pronunciation
                  # ceiling (above it spelled-out names break down -- a short
                  # sample will NOT show this, only a full ~4,700-character
                  # script has enough chances to fail):
                  #   1.17 -> SAEM heard as "SAM", etas as "Ada's"
                  #   1.18 -> FOCEI heard as "FOCEA"
                  #   1.21 -> terms not recognisable at all
                  # But real listeners on the 1.13 deck said the delivery
                  # sounded rushed and nervous, so speed is no longer pushed
                  # toward that ceiling -- 1.0 reads calmer even though 1.13
                  # was technically "clean".
                  "speed": 1.04}

# Pitch shifting made it sound less like the real voice, so it is off.
PITCH = 1.0
# The technical terms drag at the slower global `speed`, while the prose reads
# well.  The API has no per-word speed, so they are sped back up in post:
# TERM_TEMPO is the ratio applied to those words only.  Set to 1.0 to disable.
# Returns flatten past ~1.23: at 1.32 FOCEI gains only another 0.04s and starts
# to sound clipped.
TERM_TEMPO = 1.0     # 1.0 disables per-term re-timing entirely

# A FIXED ratio leaves the variance intact: the model said FOCEI anywhere from
# 0.58s to 0.86s in one take, and scaling them all equally keeps that 0.28s
# spread -- which is what reads as inconsistent and robotic.  Normalise each
# occurrence to a TARGET LENGTH instead, so every instance of a term is the
# same length however the model happened to say it.  Values are seconds, set
# near the fastest instance the model produces naturally.
TERM_TARGETS = [
    (r"F-?O-?C-?E-?I",        0.68),   # 0.58 split one into "FOCE I"; 0.62 still clipped
    (r"S-?A-?E-?M",           0.60),
    (r"N-?L-?M-?I-?N-?B",     0.74),
    (r"B-?O-?B-?Y-?Q-?A",     0.86),   # 6 letters -- 0.75 rushed it
    (r"Rx?-?ODE\s*2",         0.66),
    (r"NL\s*Mixer\s*2",      0.78),
    (r"D-?O-?P-?\s*853",      0.74),
]

# Terms must be allowed to SLOW DOWN as well as speed up.  With the floor at
# 1.0 only the long instances were ever touched, so the naturally-fast ones
# stayed clipped -- which is why some sounded rushed and robotic while others
# were fine.
TERM_TEMPO_MIN, TERM_TEMPO_MAX = 0.80, 1.45

# How hard to pull toward the target.  1.0 makes every instance exactly the
# same length, which is itself unnatural -- real speech varies a term's length
# with position and emphasis.  0.7 removes the extremes but keeps some of that
# variation.
TERM_STRENGTH = 0.0   # 0.0 = leave every term exactly as spoken

# Word sequences to speed up, as they appear in a Scribe TRANSCRIPT (not as
# they are spelled in SAY).  Matched case-insensitively against runs of 1-3
# consecutive words.
TERM_TRANSCRIPTS = [
    r"F-?O-?C-?E-?I", r"S-?A-?E-?M", r"N-?L-?M-?I-?N-?B",
    r"B-?O-?B-?Y-?Q-?A", r"NL\s*Mixer\s*2", r"Rx?-?ODE\s*2",
    r"D-?O-?P-?\s*853", r"N-?L-?M-?I-?X-?R?\s*2",
]

# Extra pace applied in post, on top of the model's own `speed`.  atempo keeps
# the pitch where it is, so this brightens the delivery without altering timbre.
TEMPO = 1.0   # 1.0 = no post time-stretch; pace comes from the model

# Denoise + edge fades.  The take carries room tone (mean floor about -36 dB)
# while the renderer pads each slide with DIGITAL silence at -91 dB, so the
# hiss audibly vanishes at every gap.  highpass removes rumble, afftdn the
# broadband hiss (about 3 dB across a deck), and the fades ramp what is left
# so it is not cut off dead.
#
# This is safe ON ITS OWN.  What made an earlier deck sound robotic was
# STACKING time-domain processing on top: denoise + a post atempo + per-word
# atempo splices all at once.  Keep TEMPO and TERM_* off (they are) and this
# is just noise reduction.  Do not push nf above about -40 -- more aggressive
# settings start eating breath.
DENOISE  = "highpass=f=70,afftdn=nf=-40"
FADE_IN  = 0.05
FADE_OUT = 0.20
DRY    = "--dry-run" in sys.argv

# --- pronunciation -------------------------------------------------------
# Ordered: longer/more specific keys first so phi0 is not eaten by phi.
#
# Every entry below was chosen by measurement, not guesswork: each candidate
# was synthesised and then transcribed with ElevenLabs Scribe, and the spelling
# kept is the one whose transcript came back as the intended word.  Re-run the
# experiment with /tmp/probe.py if a new term needs adding.
#
# HYPHEN-SEPARATED CAPITALS: every letter is sounded, with little space
# between them, which is how these are actually said out loud.  Spaces work too
# but the model breathes between the letters and it drags -- chosen by ear from
# pronunciation-samples/, and confirmed by clip duration in the same carrier
# sentence (FOCEI 4.73s spaced vs 4.13s hyphenated).
# Forms that FAIL outright:
#   periods   "F.O.C.E.I."  -> "FOCI"   (letters dropped)
#   plain     "SAEM"        -> "SAM";  "NLMINB" -> "NLMNB"
#   phonetic  "eff-oh-see-ee-eye" -> "FOCEA"
# rxode2 is the exception: the plain token "RXODE2" is spelled out correctly
# by itself and is the tightest of nine variants tried.
#
# Greek letters must NOT be left as plain words: "eta" is read as the
# initialism E-T-A (estimated time of arrival).  Of six spellings tried in the
# real carrier sentence, several spellings ("eeta", "aytuh", "eightuh", "aita")
# all transcribe back as a lowercase "eta", i.e. said as a word rather than the
# ETA acronym -- but transcription CANNOT tell the vowels apart, and the vowel
# is the whole point.  "eightuh" was picked by ear from eta-samples/; it gives
# the AY sound that matches how "theta" is already read.  Plain "eta" and
# "etah" come back as "ETA"; the literal Greek character is read as "eye".
# "theta"/"thetas" are already correct as plain words and are left alone.
SAY = [
    (r"\bphi0\b",            "phi zero"),
    (r"(?i)\bfocei\b",       "F-O-C-E-I"),   # covers FOCEI/focei/FOCEi
    (r"(?i)\bfoce\b",        "F-O-C-E"),     # FOCE on its own, and "FOCE P"
    (r"\bSAEM\b",            "S-A-E-M"),
    (r"\bsaem\b",            "S-A-E-M"),
    (r"\bBOBYQA\b",          "B-O-B-Y-Q-A"),
    (r"\bbobyqa\b",          "B-O-B-Y-Q-A"),
    (r"\bnlmixr2\b",         "N L mixer two"),
    (r"\bS C M\b",           "S-C-M"),          # house form: hyphenated letters
    (r"\bP S N\b",           "P-S-N"),
    (r"\bYaping\b",          "Yahping"),        # YahPing, not "Yay-ping"
    # Picked by ear from pronunciation-samples/ (sample b of each): the plain
    # tokens were read inconsistently across a full take.
    (r"(?i)\bcovariate(s?)\b", r"co-variate\1"),
    (r"\bNONMEM\b",          "Non-mem"),
    (r"\bO-D-E\b|\bODEs?\b",  "O-D-E"),          # not "ode"
    (r"\brxode2\b",          "RXODE2"),
    (r"\bn1qn1\b",           "N one Q N one"),
    (r"\bnlminb\b",          "N-L-M-I-N-B"),
    (r"L-BFGS-B3c|\blbfgsb3c\b", "L B F G S B three C"),
    (r"\bDOP853\b",          "D-O-P 853"),       # letters, not "dop"
    (r"\bOctave\b",          "Ock-tayve"),       # GNU Octave: long a
    (r"\bHidde\b",           "Hiddee"),          # one word; "Hid-ee" split in two
    (r"\bBayesian\b",        "Bayzian"),
    (r"(?i)\bagq\b",         "A-G-Q"),
    (r"\bCAC\b",            "C-A-C"),
    (r"\bVPCs?\b",          "V-P-C"),
    (r"\bexpit\b",          "ex-pit"),
    (r"\betas\b",            "eightuhz"),   # plural: "eightuhs" was heard as "ADHS"
    (r"\beta\b",             "eightuh"),
]

# Scribe never spells nlmixr2 the way it is written: across takes it has
# returned "NL Mixer 2", "NLMixer 2", "nlmixer2", "nl_mixer2", "nlmix2", "nl mixer. Two",
# "And lmixer2" and "nlmixer2rpt".  This is a blog about nlmixr2, so every
# transcript is canonicalised before anything reads it -- both the text
# shown for verification and the word list that places the slide cuts.
NLMIXR_TEXT = re.compile(
    r"\b(?:an(?:d)?\s+(?=l))?(?:n\s*\.?\s*l|en\s*el|nel|l)\s*[-._]?\s*mix(?:e?r)?s?"
    r"\s*[-.,_]?\s*(?:2|two|too|to)(?![0-9])(?:\s*-?\s*(rpt|plot|extra|lib)\b)?",
    re.I)
NLMIXR_TOKEN = re.compile(
    r"(?:nl|enl|nel|andl|anl|l)mix(?:e?r)?s?(?:2|two|too|to)(rpt|plot|extra|lib|report)?")


def expand(t: str) -> str:
    """Contractions spelled out, so "There's" in the script and Scribe's
    "There is" compare equal."""
    t = re.sub(r"(?i)\b(there|here|it|that|what|let)'s\b",
               lambda m: m.group(1) + (" us" if m.group(1).lower() == "let" else " is"), t)
    t = re.sub(r"(?i)'re\b", " are", t)
    t = re.sub(r"(?i)\bcan't\b", "cannot", t)
    return re.sub(r"(?i)n't\b", " not", t)


def canon_text(t: str) -> str:
    """Transcript text with every nlmixr2 variant written as nlmixr2."""
    return NLMIXR_TEXT.sub(lambda m: "nlmixr2" + (m.group(1) or "").lower(), t)


def canon_words(words):
    """Normalised word tokens ({"text", "start", "end"}) with runs of single
    letters joined ("r p t" -> "rpt") and every nlmixr2 variant merged into
    one "nlmixr2" token (plus its suffix, e.g. "plot", as the next token), so
    the spoken script and Scribe's transcript can be compared word for word."""
    norm = lambda x: re.sub(r"[^a-z0-9]", "", x.lower())
    toks = [{"text": norm(w["text"]), "start": w["start"], "end": w["end"]}
            for w in words if norm(w["text"])]
    out, i = [], 0
    while i < len(toks):                       # join runs of >= 2 letters
        j = i
        while (j < len(toks) and len(toks[j]["text"]) == 1
               and toks[j]["text"].isalpha()):
            j += 1
        if j - i >= 2:
            out.append({"text": "".join(t["text"] for t in toks[i:j]),
                        "start": toks[i]["start"], "end": toks[j - 1]["end"]})
            i = j
        else:
            out.append(toks[i]); i += 1
    toks, out, i = out, [], 0
    while i < len(toks):                       # merge nlmixr2 variants
        for n in (4, 3, 2, 1):
            m = NLMIXR_TOKEN.fullmatch("".join(t["text"] for t in toks[i:i + n]))
            if i + n <= len(toks) and m:
                out.append({"text": "nlmixr2", "start": toks[i]["start"],
                            "end": toks[i + n - 1]["end"]})
                if m.group(1):
                    out.append({"text": m.group(1), "start": toks[i]["start"],
                                "end": toks[i + n - 1]["end"]})
                i += n
                break
        else:
            out.append(toks[i]); i += 1
    return out


# No inline <break> tags.  They were what made the delivery sound clipped and
# robotic; ordinary punctuation already gives the model natural sentence
# rhythm.  The audible gap BETWEEN slides is real silence added by ffmpeg in
# render_presentation.js, which is also what stops the first word being clipped.


def slides_from(deck: pathlib.Path):
    h = deck.read_text()
    body = h.split('<div class="slides">', 1)[1]
    secs = [s for s in re.split(r"(?=<section )", body)
            if s.lstrip().startswith("<section ")]
    out = []
    for i, s in enumerate(secs):
        m = re.search(r'<aside class="notes">(.*?)</aside>', s, re.S)
        if m:                                   # normal slide
            frag = re.sub(r"<(style|script)\b.*?</\1>", "", m.group(1), flags=re.S | re.I)
            # A markdown list in the notes becomes <li>...</li>; stripping tags
            # blindly welds the items into one run-on sentence that the model
            # reads without pausing.  Make each block a sentence boundary.
            frag = re.sub(r"</(li|p|h[1-6]|div)>", ". ", frag, flags=re.I)
            frag = re.sub(r"<br\s*/?>", ". ", frag, flags=re.I)
            t = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", frag))).strip()
            t = re.sub(r"\s*\.\s*\.", ".", t)          # no ".." from items that
            t = re.sub(r"([,;:])\s*\.", r"\1", t)      # already ended in punctuation
            # ...and no "?." / "!." either: a note ending in a question mark
            # still gets ". " appended by the </p> rule above, and the model
            # audibly stumbles on the doubled terminator.
            t = re.sub(r"([?!])\s*\.", r"\1", t)
            t = re.sub(r"\.\s*$", ".", t).strip()
        else:                                   # title slide uses data-notes
            d = re.search(r'data-notes="([^"]*)"', s)
            t = html.unescape(d.group(1)).strip() if d else ""
        sid = (re.search(r'id="([^"]+)"', s) or [None, f"slide-{i}"])[1]
        if not t:
            # A slide with no notes is nearly always a mistake, so this aborts
            # -- except for a background-video slide, where it is the way to
            # say "let the film's own audio play".  render_presentation.js
            # already builds that chunk from the file when no clip exists, so
            # the clip has to be absent rather than silent.
            if "data-background-video" in s.split(">", 1)[0]:
                print(f"slide {i} ({sid}): background video with no notes "
                      f"-- no clip, it keeps its own audio")
                continue
            sys.exit(f"slide {i} ({sid}) has no transcript -- aborting")
        out.append({"h": i, "id": sid, "raw": t})
    return out


def spoken(text: str) -> str:
    t = text
    # An en/em dash marks a parenthetical.  Flattening it to "-" gives no
    # pause at all; a comma is what the model actually breathes on.
    for a, b in [("’", "'"), ("‘", "'"), ("“", '"'),
                 ("”", '"'), (" – ", ", "), (" — ", ", "),
                 ("–", ","), ("—", ",")]:
        t = t.replace(a, b)
    t = re.sub(r",\s*,", ",", t)
    t = re.sub(r",\s*([.!?])", r"\1", t)
    for pat, rep in SAY:
        t = re.sub(pat, rep, t)
    # an initialism already ends in "." -- collapse the doubled stop it makes
    # at the end of a sentence ("S.A.E.M.." -> "S.A.E.M.")
    t = re.sub(r"\.{2,}", ".", t)
    # a list item that already ended in punctuation leaves an orphan " ."
    t = re.sub(r"\s+\.(?=\s|$)", "", t)
    parts = [p for p in re.split(r"(?<=[.!?])\s+", t) if re.search(r"\w", p)]
    return re.sub(r"\s+", " ", " ".join(parts)).strip()


# Disfluencies the model invents that are not in the notes ("...ODE solvers
# and, uh, nonlinear mixed effect estimation methods").  Cut out of the audio
# rather than hoping a regeneration comes back clean.
FILLERS = r"uh|um|uhm|erm|hmm|mmm"


def remove_fillers(path, key):
    """Excise invented filler words from a finished clip.

    Uses Scribe word timings on the rendered audio, and cuts from the end of
    the preceding word to the start of the following one, so the filler AND the
    hesitation around it both go.
    """
    import subprocess, tempfile
    r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                      headers={"xi-api-key": key}, data={"model_id": "scribe_v1"},
                      files={"file": open(path, "rb")}, timeout=180)
    if r.status_code != 200:
        return 0
    ws = r.json().get("words", [])
    words = [w for w in ws if w.get("type") == "word"]
    cuts = []
    for i, w in enumerate(words):
        if re.fullmatch(FILLERS, w["text"].strip(" ,."), re.I):
            a = words[i - 1]["end"] if i else max(0.0, w["start"] - 0.05)
            b = words[i + 1]["start"] if i + 1 < len(words) else w["end"]
            cuts.append((a, b))
    if not cuts:
        return 0
    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                  "format=duration", "-of", "default=nw=1:nk=1",
                                  str(path)], capture_output=True, text=True).stdout)
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td); parts = []; cur = 0.0; n = 0
        def keep(a, b):
            nonlocal n
            if b - a < 0.02:
                return
            out = td / f"{n:03d}.wav"; n += 1
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.3f}",
                            "-to", f"{b:.3f}", "-i", str(path), "-ar", "44100",
                            "-ac", "1", str(out)], check=True)
            parts.append(out)
        for a, b in cuts:
            keep(cur, a); cur = b
        keep(cur, total)
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{q}'\n" for q in parts))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe",
                        "0", "-i", str(lst), "-c:a", "libmp3lame", "-b:a", "192k",
                        str(path)], check=True)
    return len(cuts)


def speed_up_terms(path, key):
    """Re-time just the technical terms inside one finished clip.

    Word timings come from Scribe, i.e. from the RENDERED audio -- unlike the
    TTS character alignment, which drifts.  The clip is split at the silences
    BETWEEN words, so the joins land in gaps rather than mid-syllable.
    """
    import json, subprocess, tempfile
    if TERM_TEMPO == 1.0:
        return 0
    r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                      headers={"xi-api-key": key}, data={"model_id": "scribe_v1"},
                      files={"file": open(path, "rb")}, timeout=180)
    if r.status_code != 200:
        return 0
    words = [w for w in r.json().get("words", []) if w.get("type") == "word"]
    if not words:
        return 0

    spans, i = [], 0
    while i < len(words):
        hit = None
        for n in (3, 2, 1):                       # longest match wins
            if i + n > len(words):
                continue
            joined = " ".join(w["text"] for w in words[i:i + n])
            if any(re.fullmatch(p, joined, re.I) for p in TERM_TRANSCRIPTS):
                hit = (words[i]["start"], words[i + n - 1]["end"], n)
                break
        if hit:
            a, b, n = hit
            joined = " ".join(w["text"] for w in words[i:i + n])
            tempo = TERM_TEMPO
            for pat, target in TERM_TARGETS:
                if re.fullmatch(pat, joined, re.I):
                    full = (b - a) / target
                    tempo = 1.0 + TERM_STRENGTH * (full - 1.0)   # partial pull
                    break
            tempo = max(TERM_TEMPO_MIN, min(TERM_TEMPO_MAX, tempo))
            spans.append((a, b, tempo)); i += n
        else:
            i += 1
    if not spans:
        return 0

    total = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                                  "format=duration", "-of", "default=nw=1:nk=1",
                                  str(path)], capture_output=True, text=True).stdout)
    # widen each span into the surrounding gap so the cut is in silence
    PAD = 0.02
    spans = [(max(0.0, a - PAD), min(total, b + PAD), t) for a, b, t in spans]

    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        parts, cur, n = [], 0.0, 0
        def seg(a, b, tempo):
            nonlocal n
            if b - a < 0.02:
                return
            out = td / f"{n:03d}.wav"; n += 1
            cmd = ["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{a:.3f}",
                   "-to", f"{b:.3f}", "-i", str(path)]
            if tempo != 1.0:
                cmd += ["-af", f"atempo={tempo}"]
            cmd += ["-ar", "44100", "-ac", "1", str(out)]
            subprocess.run(cmd, check=True)
            parts.append(out)
        for a, b, tempo in spans:
            seg(cur, a, 1.0)
            seg(a, b, tempo)
            cur = b
        seg(cur, total, 1.0)
        lst = td / "list.txt"
        lst.write_text("".join(f"file '{p}'\n" for p in parts))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat",
                        "-safe", "0", "-i", str(lst),
                        "-c:a", "libmp3lame", "-b:a", "192k", str(path)], check=True)
    return len(spans)


def refine_bounds(full, slides, bounds, key):
    """Move each slide boundary onto the first word that slide actually says.

    Neither of the earlier signals is dependable on its own: the TTS character
    alignment drifts, and silence-snapping needs a silence to exist -- when the
    model ran "...FOCEI variants." straight into "To summarize," there was no
    gap, and slide 19 lost its opening words to slide 18.

    Scribe's word timings are measured on the rendered audio, so matching each
    slide's opening words against them puts the cut in the right place whether
    or not anyone paused.
    """
    import requests as rq
    r = rq.post("https://api.elevenlabs.io/v1/speech-to-text",
                headers={"xi-api-key": key}, data={"model_id": "scribe_v1"},
                files={"file": open(full, "rb")}, timeout=600)
    if r.status_code != 200:
        print(f"  (boundary refine skipped: STT HTTP {r.status_code})")
        return bounds, [0.0] * len(bounds)
    words = canon_words([w for w in r.json().get("words", [])
                         if w.get("type") == "word"])
    heard = [w["text"] for w in words]

    out, cursor = list(bounds), 0
    floors = [0.0] * len(bounds)
    # Slide 0 is refined too: its start is where the throwaway priming line
    # ends, and the character alignment has put that cut after the opening
    # "Hi." more than once.
    for k in range(0, len(slides)):
        want = [w["text"] for w in canon_words(
            [{"text": x, "start": 0, "end": 0}
             for x in slides[k]["say"].split()[:12]])][:6]
        if len(want) < 2:
            continue
        best, bd = None, 12.0            # only look near the existing estimate
        for j in range(cursor, len(heard) - len(want) + 1):   # +1: the take can end on the match
            if heard[j] != want[0]:
                continue
            # Six words, not three: slide 17 ends "...the nlmixr2 report
            # package" and slide 18 opens with the same words, and a
            # three-word match put the cut inside slide 17.  A character-
            # prefix match also accepts Scribe merging two words into one.
            hits = sum(1 for a, b in zip(heard[j:j + len(want)], want) if a == b)
            chars = "".join(heard[j:j + len(want) + 2]).startswith("".join(want))
            if not chars and hits < max(2, len(want) - 1):
                continue
            d = abs(words[j]["start"] - bounds[k])
            if d < bd:
                best, bd = j, d
        if best is not None:
            prev = out[k - 1] + 0.30 if k else 0.0
            out[k] = max(prev, words[best]["start"] - 0.18)
            # Where the PREVIOUS slide's last word ended.  The 0.18 back-off
            # above (plus the 0.10 lead at cut time) is there so the opening
            # word is not clipped, but when the previous word ends close to
            # the boundary that same 0.28s reaches back over it: slide 3 ends
            # "...that it is right." and slide 4 opened "Right. So let's
            # start...", the word audible in both clips.
            if best > 0:
                floors[k] = words[best - 1]["end"]
            cursor = best
    moved = sum(1 for a, b in zip(bounds, out) if abs(a - b) > 0.05)
    print(f"  boundary refine: {moved} of {len(slides) - 1} moved onto the spoken word")
    return out, floors


def api_key() -> str:
    for line in (pathlib.Path.home() / ".bashrc").read_text().splitlines():
        if line.startswith("export ELEVENLABS_API_KEY="):
            return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit("no ELEVENLABS_API_KEY in ~/.bashrc")


def single_take(slides, key):
    """Record all slides in ONE request, then cut it at the slide boundaries.

    Generating each slide separately made every clip its own performance --
    the speaker audibly reset between slides.  One request is one continuous
    read, so the tone carries across the whole deck; /with-timestamps gives
    per-character times, which is what lets it be cut back apart exactly.
    """
    import base64, json, subprocess, tempfile

    # The whole take is cached so the cutting can be re-tuned without paying
    # to synthesise it again -- see --recut.
    CACHE = pathlib.Path(__file__).with_name(".take")
    CACHE.mkdir(exist_ok=True)
    RECUT = "--recut" in sys.argv

    SEP = "\n\n"                       # a real beat between slides
    # eleven_v3 needs a run-up: the opening seconds of a take come out in the
    # wrong voice before it settles.  Record a throwaway line first and drop
    # its clip, so slide 0 begins on an already-warmed-up voice.
    # A longer "I will take this slowly..." run-up was tried on the CAC deck
    # (2026-11-30) and made the take halting; keep the one-liner.
    PRIME = TAG + "Right, let us get started."
    combined, spans = PRIME + SEP, []
    for s in slides:
        start = len(combined)
        combined += TAG + s["say"]
        spans.append((start, len(combined)))
        combined += SEP
    combined = combined[: -len(SEP)]
    print(f"single take: {len(combined)} characters, {len(slides)} slides")

    if RECUT:
        if not (CACHE / "take.json").exists():
            sys.exit("no cached take to re-cut; run without --recut first")
        data = json.loads((CACHE / "take.json").read_text())
        print("re-cutting the cached take (no API call)")
    else:
        r = requests.post(
            f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}/with-timestamps",
            headers={"xi-api-key": key, "Content-Type": "application/json"},
            json={"text": combined, "model_id": MODEL,
                  "voice_settings": VOICE_SETTINGS}, timeout=600)
        if r.status_code != 200:
            sys.exit(f"with-timestamps: HTTP {r.status_code} {r.text[:300]}")
        data = r.json()
        (CACHE / "take.json").write_text(json.dumps(data))
    al = data["alignment"]
    chars, ends = al["characters"], al["character_end_times_seconds"]
    starts = al["character_start_times_seconds"]
    if len(chars) != len(combined):
        sys.exit(f"alignment length {len(chars)} != text length {len(combined)}; "
                 "cannot cut safely")

    OUT.mkdir(exist_ok=True)
    if True:
        full = CACHE / "full.mp3"
        full.write_bytes(base64.b64decode(data["audio_base64"]))
        total = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(full)],
            capture_output=True, text=True).stdout.strip())

        # The character alignment is only a HINT.  Under eleven_v3 it drifts
        # from the real audio (cuts landed mid-word: a clip would open with
        # "CEI." left over from the previous slide's "FOCEI").  The blank line
        # between slides produces genuine silence, so find those gaps and snap
        # each boundary to the nearest one.  Verified by transcribing every
        # clip afterwards -- see --verify.
        det = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostats", "-i", str(full),
             "-af", "silencedetect=noise=-32dB:d=0.18", "-f", "null", "-"],
            capture_output=True, text=True).stderr
        gaps = []
        for m in re.finditer(r"silence_start: ([\d.]+)(?:.|\n)*?silence_end: ([\d.]+)", det):
            gaps.append((float(m.group(1)), float(m.group(2))))
        print(f"detected {len(gaps)} silent gaps for {len(slides) - 1} boundaries")

        def snap(t, window=1.2):
            """Nearest silence midpoint WITHIN `window` seconds of t, else t.

            The window matters: an unbounded search let a boundary jump to a
            silence minutes away, which produced non-monotonic cuts
            (ffmpeg: "-to value smaller than -ss").  Keep it tight -- at 2.5s a
            boundary skipped a sentence-internal pause and swallowed "To
            summarize," off the front of a slide.
            """
            # Prefer a gap at or BEFORE the hint.  Cutting early only carries a
            # little trailing silence into the previous clip; cutting late
            # steals the next slide's opening words -- slide 19 once lost
            # "To summarize," to the end of slide 18.
            early = [(abs((g0 + g1) / 2 - t), (g0 + g1) / 2)
                     for g0, g1 in gaps
                     if (g0 + g1) / 2 <= t + 0.15 and abs((g0 + g1) / 2 - t) < window]
            if early:
                return min(early)[1]
            best, bd = t, window
            for g0, g1 in gaps:
                mid = (g0 + g1) / 2
                if abs(mid - t) < bd:
                    best, bd = mid, abs(mid - t)
            return best

        # bounds[0] ends the throwaway priming line; slide k spans
        # bounds[k] -> bounds[k+1].  Hints come from the alignment (monotonic
        # by construction); each is then snapped to nearby real silence.
        hints = [(ends[len(PRIME) - 1] + starts[spans[0][0]]) / 2]
        for k in range(len(slides) - 1):
            hints.append((ends[spans[k][1] - 1] + starts[spans[k + 1][0]]) / 2)
        bounds = []
        for h in hints:
            b = snap(h)
            # never go backwards, and always leave room for the next clip
            if bounds and b <= bounds[-1] + 0.30:
                b = max(h, bounds[-1] + 0.30)
            bounds.append(min(max(b, 0.0), total - 0.05))
        bounds, floors = refine_bounds(full, slides, bounds, key)
        bounds.append(total)
        assert all(bounds[i] < bounds[i + 1] for i in range(len(bounds) - 1)), \
            f"non-monotonic cut boundaries: {bounds}"
        print(f"discarding {bounds[0]:.2f}s of priming audio")

        for idx, (s, (a, b)) in enumerate(zip(slides, spans)):
            t0, t1 = bounds[idx], bounds[idx + 1]
            # never reach back over the previous slide's last word
            t0 = max(0.0, t0 - 0.10, floors[idx])
            t1 = min(total, t1 + 0.10)
            dest = OUT / f"slide{s['h']}.0.mp3"
            # -ss/-to MUST come before -i.  As output options they make ffmpeg
            # seek within the decoded stream, which fails on the last frames of
            # an mp3 ("Could not seek to ...") and writes a truncated file --
            # the final slide came out as 671 bytes of nothing.
            cmd = ["ffmpeg", "-y", "-loglevel", "error",
                   "-ss", f"{t0:.3f}", "-to", f"{t1:.3f}", "-i", str(full)]
            af = []
            if DENOISE:
                af.append(DENOISE)
            if PITCH != 1.0:
                af.append(f"rubberband=pitch={PITCH}:formant=preserved")
            if TEMPO != 1.0:
                af.append(f"atempo={TEMPO}")
            # fades come last, so their times are on the post-tempo timeline
            out_dur = (t1 - t0) / TEMPO
            if FADE_IN:
                af.append(f"afade=t=in:st=0:d={FADE_IN}")
            if FADE_OUT and out_dur > FADE_OUT * 2:
                af.append(f"afade=t=out:st={out_dur - FADE_OUT:.3f}:d={FADE_OUT}")
            if af:
                cmd += ["-af", ",".join(af)]
            cmd += ["-c:a", "libmp3lame", "-b:a", "192k", str(dest)]
            subprocess.run(cmd, check=True)
            nfill = remove_fillers(dest, key)
            nterms = speed_up_terms(dest, key)
            print(f"slide{s['h']}.0  {t0:7.2f}-{t1:7.2f}s  "
                  f"{t1 - t0:5.1f}s  {dest.stat().st_size:>7} bytes"
                  f"{f'  ({nfill} filler cut)' if nfill else ''}"
                  f"{f'  ({nterms} terms re-timed)' if nterms else ''}")
    print(f"\ncut {len(slides)} clips from one {total:.1f}s take")


def draft(slides):
    """Synthesise every slide with the local piper voice -- no API, no cost.

    Runs the SAME slides_from()/spoken() text that would be sent to
    ElevenLabs, so this catches the same problems for free: a stray period
    that splits one sentence into two, an un-normalised acronym, a garbled
    camelCase token.  It will not tell you whether ElevenLabs pronounces
    something correctly -- piper's phonemizer is different -- but it WILL
    tell you whether the text has an unwanted gap, a run-on, or an odd
    sentence break, which is most of what a first listen is for.
    """
    if not PIPER_BIN.exists():
        sys.exit(f"no piper binary at {PIPER_BIN} -- download a release from "
                  "github.com/rhasspy/piper (self-contained tarball, no "
                  "apt/pip needed) and a voice .onnx from "
                  "huggingface.co/rhasspy/piper-voices")
    if not PIPER_VOICE.exists():
        sys.exit(f"no piper voice at {PIPER_VOICE}")

    DRAFT_OUT.mkdir(exist_ok=True)
    clips = []
    for s in slides:
        dest = DRAFT_OUT / f"slide{s['h']}.0.wav"
        r = subprocess.run([str(PIPER_BIN), "-m", str(PIPER_VOICE),
                            "-f", str(dest), "-q"],
                           input=s["say"], capture_output=True, text=True)
        if r.returncode != 0:
            sys.exit(f"piper failed on slide{s['h']}.0: {r.stderr[-300:]}")
        secs = float(subprocess.run(
            ["ffprobe", "-v", "error", "-show_entries", "format=duration",
             "-of", "default=nw=1:nk=1", str(dest)],
            capture_output=True, text=True).stdout.strip())
        clips.append(dest)
        print(f"slide{s['h']}.0  {secs:5.1f}s  {s['say'][:70]}"
              f"{'...' if len(s['say']) > 70 else ''}")

    # One concatenated file for a single continuous listen-through, silence
    # spliced between slides so it reads the same way the real deck does.
    silence = DRAFT_OUT / "_silence.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"anullsrc=r=22050:cl=mono", "-t", str(DRAFT_GAP_S),
                    str(silence)], check=True)
    lst = DRAFT_OUT / "_concat.txt"
    parts = []
    for c in clips:
        parts.append(c)
        parts.append(silence)
    lst.write_text("".join(f"file '{p.resolve()}'\n" for p in parts[:-1]))
    full = DRAFT_OUT / "full-draft.wav"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat",
                    "-safe", "0", "-i", str(lst), "-c", "copy", str(full)],
                   check=True)
    silence.unlink()
    lst.unlink()
    print(f"\n{len(slides)} draft clips in {DRAFT_OUT}/ -- "
          f"play the whole thing with {full}")


def verify(slides):
    """Transcribe every audio/slide<h>.0.mp3 with Scribe and print the
    canonicalised text, flagging a clip whose opening words are not its own
    slide's -- the check to run before rendering a video."""
    key, bad = api_key(), 0
    for s in slides:
        f = OUT / f"slide{s['h']}.0.mp3"
        r = requests.post("https://api.elevenlabs.io/v1/speech-to-text",
                          headers={"xi-api-key": key},
                          data={"model_id": "scribe_v1"},
                          files={"file": open(f, "rb")}, timeout=600)
        r.raise_for_status()
        j = r.json()
        # compare characters, not tokens: Scribe writes "target-mediated"
        # as one word where the script has two
        heard = "".join(w["text"] for w in canon_words(
            [{"text": x, "start": 0, "end": 0}
             for x in expand(j["text"]).split()]))
        want = "".join(w["text"] for w in canon_words(
            [{"text": x, "start": 0, "end": 0}
             for x in expand(spoken(s["raw"])).split()[:8]])[:3])
        ok = heard.startswith(want)
        bad += not ok
        print(f"{'  ' if ok else '!!'} slide{s['h']}.0 | {canon_text(j['text'])}")
    print(f"\n{len(slides) - bad} of {len(slides)} clips open with their own words")


def main():
    slides = slides_from(DECK)
    for s in slides:
        s["say"] = spoken(s["raw"])

    if DRY:
        for s in slides:
            print(f"--- slide{s['h']}.0  ({s['id'][:44]}) ---")
            print(s["say"])
            print()
        print(f"{len(slides)} slides, {sum(len(s['say']) for s in slides)} characters")
        return

    if "--draft" in sys.argv:
        return draft(slides)

    if "--verify" in sys.argv:
        return verify(slides)

    key = api_key()
    if "--per-slide" not in sys.argv:
        return single_take(slides, key)

    OUT.mkdir(exist_ok=True)
    sess, billed = requests.Session(), 0
    for k, s in enumerate(slides):
        payload = {
            "text": s["say"],
            "model_id": MODEL,
            "voice_settings": VOICE_SETTINGS,
        }
        if k:                       # context only -- never spoken
            payload["previous_text"] = slides[k - 1]["say"]
        if k + 1 < len(slides):
            payload["next_text"] = slides[k + 1]["say"]

        for attempt in (1, 2, 3):
            r = sess.post(f"https://api.elevenlabs.io/v1/text-to-speech/{VOICE}",
                          headers={"xi-api-key": key, "Content-Type": "application/json"},
                          json=payload, timeout=180)
            if r.status_code == 200:
                break
            if r.status_code == 429 and attempt < 3:
                time.sleep(5 * attempt)
                continue
            sys.exit(f"slide{s['h']}.0: HTTP {r.status_code} {r.text[:200]}")

        dest = OUT / f"slide{s['h']}.0.mp3"
        dest.write_bytes(r.content)
        billed += len(s["say"])
        print(f"slide{s['h']}.0  {len(s['say']):>5} chars -> {dest.stat().st_size:>8} bytes")
        time.sleep(0.3)
    print(f"\n{len(slides)} clips, {billed} characters billed")


if __name__ == "__main__":
    main()
