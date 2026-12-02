"""Listening examples for the page, made with the hybrid mode of the backend
(https://github.com/ai-sound-design/ai-services, running on this machine).

    python tools/make_example.py make FILM --start 33 --length 27.6 --slug waking-up --title "Waking up" --seed 1
    python tools/make_example.py review                      # all runs side by side, to listen and choose
    python tools/make_example.py use waking-up auto-t50-s1   # put that run on the page
    python tools/make_example.py rebuild                     # only rebuild the examples block of index.html

`make` does one run for a stretch of film and keeps it under tools/work/<slug>/runs/<variant>/:
  1. cuts the stretch out of FILM, without its sound (once per slug);
  2. asks the spotting service for the sound events (once per slug; `--hints` adds a line
     about the scene and gives a second set of events; `--events FILE` takes them from a file);
  3. sends the events to POST /hybrid with library matching on: one generated sound per
     event, and the library recordings found with it;
  4. mixes two soundtracks, each the plain sum of its sounds at the positions the run gave
     them: one of the generated sounds only, one of the library recordings only. Both are
     brought to the same loudness. `--ambience-db`, `--gain LABEL=DB` and `--fade-out` set
     levels and fades by hand, the same in both soundtracks.
Run it with several seeds: the events stay the same, the generated sounds and with them the
recordings they retrieve change. The library search weighs description and generated sound as
the plugin does (`--text-weight`, `--min-similarity`). `review` writes tools/work/review.html with every run, the newest
first. `use` copies one run into assets/examples/<slug>/ and rebuilds
the examples block of index.html.

Needs ffmpeg, ffprobe and curl on the PATH; Python's standard library only.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent
EXAMPLES = SITE / "assets" / "examples"
WORK = SITE / "tools" / "work"
START, END = "<!--EXAMPLES-->", "<!--/EXAMPLES-->"

# The matching settings of the plugin (MATCH_DEFAULTS in its api/adapters.py) and of the web UI
# (src/store.ts): the description and the generated sound each count half in the library search,
# and a recording under 0.5 similarity is not placed. Only the ambience handles differ: they are
# for fades in the session, and the soundtracks here are plain sums.
TEXT_WEIGHT, MIN_SIMILARITY = 0.5, 0.5
MATCH = {"match": "true", "pieces_per_10s": "0", "min_piece_seconds": "1", "layers": "1",
         "ambience_handle_seconds": "0", "split_gain": "0"}
LOUDNESS = -19.0     # LUFS, both soundtracks
EDGE_FADE = 0.03     # seconds, at the start and end of every sound, against clicks


def run(cmd: list[str], **kw) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, check=True, capture_output=True, text=True, encoding="utf-8", errors="replace", **kw)


def seconds_of(path: Path) -> float:
    out = run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)]).stdout
    return float(out.strip())


def stamp(seconds: float) -> str:
    return "%d:%02d" % divmod(int(round(seconds)), 60)


def read(path: Path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path: Path, data) -> None:
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


# ── the services ─────────────────────────────────────────────────────────────

def post(url: str, progress_url: str, fields: dict[str, str], files: dict[str, str], cwd: Path, answer: Path) -> dict:
    """A multipart POST with curl, the job's progress printed while it runs. `files` values are
    curl's own notation, relative to `cwd`: "@name" uploads a file, "<name" sends its text."""
    job = uuid.uuid4().hex
    cmd = ["curl", "-sS", "--max-time", "7200", "-X", "POST", url, "-o", str(answer), "-w", "%{http_code}"]
    for key, value in files.items():
        cmd += ["-F", "%s=%s" % (key, value)]
    for key, value in {**fields, "job_id": job}.items():
        cmd += ["--form-string", "%s=%s" % (key, value)]
    done = threading.Event()

    def progress() -> None:
        shown = ""
        while not done.wait(5):
            try:
                with urllib.request.urlopen("%s/%s" % (progress_url, job), timeout=5) as got:
                    state = json.load(got)
            except Exception:  # noqa: BLE001  (the service answers nothing while a model loads)
                continue
            line = "%3d%%  %s" % (round(100 * float(state.get("fraction") or 0)), state.get("detail") or state.get("stage") or "")
            if line != shown:
                print("   ", line, flush=True)
                shown = line

    threading.Thread(target=progress, daemon=True).start()
    try:
        code = run(cmd, cwd=str(cwd)).stdout.strip()
    finally:
        done.set()
    if code != "200":
        raise SystemExit("%s answered %s: %s" % (url, code, answer.read_text(encoding="utf-8", errors="replace")[:400]))
    return read(answer)


def fetch(service: str, url: str, dst: Path) -> None:
    if not url.startswith("http"):
        url = service + url
    with urllib.request.urlopen(url, timeout=120) as got:
        dst.write_bytes(got.read())


# ── the two soundtracks ──────────────────────────────────────────────────────

def mix(items: list[tuple[Path, float, float, float, float]], length: float, dst: Path) -> None:
    """`items`: (file, start in the clip, seconds to use, gain in dB, fade-out in seconds or 0
    for the short one every sound gets). The plain sum."""
    cmd, chains, labels = ["ffmpeg", "-y", "-v", "error"], [], []
    for n, (path, start, use, gain, out) in enumerate(items):
        cmd += ["-i", str(path)]
        use = max(0.05, min(use, length - start))
        fade = min(EDGE_FADE, use / 4)
        out = min(max(out, fade), use / 2)
        chains.append("[%d:a]aresample=48000,aformat=sample_fmts=fltp:channel_layouts=stereo,atrim=0:%.3f,"
                      "afade=t=in:d=%.3f,afade=t=out:st=%.3f:d=%.3f,volume=%.2fdB,adelay=%d:all=1[s%d]"
                      % (n, use, fade, use - out, out, gain, round(max(0.0, start) * 1000), n))
        labels.append("[s%d]" % n)
    chains.append("%samix=inputs=%d:normalize=0:duration=longest,apad,atrim=0:%.3f[out]" % ("".join(labels), len(items), length))
    cmd += ["-filter_complex", ";".join(chains), "-map", "[out]", "-c:a", "pcm_f32le", str(dst)]
    run(cmd)


def loudness(path: Path) -> float:
    out = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128", "-f", "null", "-"],
                         capture_output=True, text=True, encoding="utf-8", errors="replace").stderr
    found = re.findall(r"I:\s+(-?[0-9.]+) LUFS", out)
    return float(found[-1]) if found else -70.0


def finish(raw: Path, dst: Path) -> float:
    """The mix at LOUDNESS with a ceiling at -1 dB, as AAC. Returns the gain applied, in dB."""
    gain = LOUDNESS - loudness(raw)
    run(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-af",
         "volume=%.2fdB,alimiter=limit=0.891:level=false" % gain, "-c:a", "aac", "-b:a", "192k", str(dst)])
    return round(gain, 2)


# ── one run ──────────────────────────────────────────────────────────────────

def prepare(args, work: Path) -> dict:
    """The clip's picture, poster and the small copy for the services; its facts in clip.json."""
    clip_file, picture = work / "clip.json", work / "picture.mp4"
    wanted = {"film": Path(args.film).name, "start_seconds": args.start, "length": args.length}
    clip = read(clip_file) if clip_file.exists() else {}
    if not picture.exists() or any(clip.get(k) != v for k, v in wanted.items()):
        print("   cutting the picture")
        run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % args.start, "-i", args.film, "-t", "%.3f" % args.length,
             "-map", "0:v:0", "-an", "-sn", "-dn",
             "-vf", "scale=-2:min(ih\\,720)", "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-pix_fmt", "yuv420p",
             "-movflags", "+faststart", "-write_tmcd", "0", str(picture)])
        length = seconds_of(picture)
        run(["ffmpeg", "-y", "-v", "error", "-ss", "%.3f" % min(1.0, length / 2), "-i", str(picture), "-frames:v", "1",
             "-q:v", "4", str(work / "poster.jpg")])
        run(["ffmpeg", "-y", "-v", "error", "-i", str(picture), "-an", "-vf", "scale=-2:min(ih\\,360)", "-c:v", "libx264",
             "-preset", "ultrafast", "-crf", "26", "-pix_fmt", "yuv420p", str(work / "proxy.mp4")])
        rate = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=r_frame_rate", "-of", "csv=p=0",
                    str(picture)]).stdout.strip()
        num, _, den = rate.partition("/")
        clip = {**wanted, "length_seconds": round(length, 3), "fps": float(num) / float(den or 1) if num else 25.0}
        for stale in work.glob("events-*.json"):
            stale.unlink()                       # another stretch: its events no longer apply
    clip.update({"slug": args.slug, "title": args.title or clip.get("title") or args.slug,
                 "credit": args.credit if args.credit is not None else clip.get("credit", ""),
                 "order": args.order if args.order is not None else clip.get("order", 100)})
    write(clip_file, clip)
    return clip


def spotted(args, work: Path, clip: dict) -> tuple[list[dict], str, str]:
    """The sound events of the clip, the way they were found ("auto", "hinted", "markers") and the hint."""
    if args.events:
        return read(Path(args.events)), "markers", ""
    how = "hinted" if args.hints else "auto"
    file = work / ("events-%s.json" % how)
    if file.exists() and (read(file).get("hints") or "") == (args.hints or ""):
        return read(file)["events"], how, args.hints or ""
    print("   spotting" + (" with the hint" if args.hints else ""))
    fields = {"fps": str(clip["fps"]), "categories": args.categories}
    if args.hints:
        fields["hints"] = args.hints
    answer = post(args.spotting + "/spot", args.spotting + "/spot/progress", fields, {"video": "@proxy.mp4"},
                  work, work / ("spot-%s.json" % how))
    events = [{k: e.get(k) for k in ("label", "category", "description", "start_seconds", "end_seconds", "temporal") if e.get(k) is not None}
              for e in answer.get("events", [])]
    write(file, {"hints": args.hints or "", "model": answer.get("model"), "events": events})
    return events, how, args.hints or ""


def make(args) -> None:
    work = WORK / args.slug
    work.mkdir(parents=True, exist_ok=True)
    print("1. clip")
    clip = prepare(args, work)
    length = clip["length_seconds"]

    print("2. events")
    events, how, hints = spotted(args, work, clip)
    if not events:
        raise SystemExit("no sound events for this clip")
    print("   %d events (%s)" % (len(events), how))

    match = {**MATCH, "text_weight": "%g" % args.text_weight, "min_similarity": "%g" % args.min_similarity}
    variant = args.variant or "%s-t%d-s%d" % (how, round(args.text_weight * 100), args.seed)
    folder = work / "runs" / variant
    folder.mkdir(parents=True, exist_ok=True)
    write(folder / "events.json", events)

    print("3. hybrid run %s (%.1f s of picture)" % (variant, length))
    began = time.time()
    answer = folder / "hybrid.json"
    result = read(answer) if args.reuse and answer.exists() else post(
        args.service + "/hybrid", args.service + "/hybrid/progress",
        {"fps": str(clip["fps"]), "seed": str(args.seed), **match},
        {"video": "@proxy.mp4", "events": "<runs/%s/events.json" % variant}, work, answer)
    sounds = sorted(result.get("sounds", []), key=lambda s: (float(s["start_seconds"]), s.get("label", "")))
    print("   %d sounds in %.0f s" % (len(sounds), time.time() - began))
    if not sounds:
        raise SystemExit("the run returned no sounds")

    print("4. fetch and mix")
    levels = {}
    for given in args.gain:
        label, _, db = given.rpartition("=")
        try:
            levels[label.strip().lower()] = float(db)
        except ValueError:
            raise SystemExit("--gain wants LABEL=DB, not %r" % given)
    fades = {}
    for given in args.fade_out:
        label, _, seconds = given.rpartition("=")
        try:
            fades[label.strip().lower()] = float(seconds)
        except ValueError:
            raise SystemExit("--fade-out wants LABEL=SECONDS, not %r" % given)
    unknown = (set(levels) | set(fades)) - {str(s.get("label", "")).strip().lower() for s in sounds}
    if unknown:
        raise SystemExit("--gain / --fade-out: no event is called %s" % ", ".join(sorted(unknown)))
    generated, library, record = [], [], []
    for n, sound in enumerate(sounds, start=1):
        start, end = float(sound["start_seconds"]), float(sound["end_seconds"])
        gain = (args.ambience_db if sound.get("category") == "ambience" else 0.0)             + levels.get(str(sound.get("label", "")).strip().lower(), 0.0)
        wav = folder / ("gen_%02d.wav" % n)
        if not (args.reuse and wav.exists()):
            fetch(args.service, sound["audio_url"], wav)
        out = fades.get(str(sound.get("label", "")).strip().lower(), 0.0)
        generated.append((wav, start, end - start, gain, out))
        pieces = []
        found = [p for p in (sound.get("match") or {}).get("pieces") or [] if int(p.get("layer", 1)) == 1]
        for k, piece in enumerate(found, start=1):
            file = folder / ("lib_%02d_%02d.wav" % (n, k))
            if not (args.reuse and file.exists()):
                fetch(args.service, piece["audio_url"], file)
            at = start + float(piece.get("start_seconds", 0.0)) - float(piece.get("handle_before_seconds", 0.0))
            library.append((file, at, float(piece.get("length_seconds") or seconds_of(file)), gain,
                            out if k == len(found) else 0.0))     # the event fades out with its last piece
            pieces.append({key: piece.get(key) for key in ("start_seconds", "length_seconds", "sound_id", "library", "external_id",
                                                             "description", "category", "offset_seconds", "similarity")})
        record.append({"label": sound.get("label", ""), "category": sound.get("category", ""), "description": sound.get("description", ""),
                       "start_seconds": start, "end_seconds": end, "pieces": pieces,
                       "match_error": (sound.get("match") or {}).get("error")})
    gains = {}
    for name, items in (("generated", generated), ("library", library)):
        if not items:
            raise SystemExit("no %s sounds to mix" % name)
        raw = folder / (name + "_raw.wav")
        mix(items, length, raw)
        gains[name] = finish(raw, folder / (name + ".m4a"))
        raw.unlink()

    example = {"slug": args.slug, "variant": variant, "events_from": how, "hints": hints, "seed": args.seed,
               "categories": args.categories, "match": match, "ambience_db": args.ambience_db,
               "event_gain_db": {s.get("label", ""): levels[str(s.get("label", "")).strip().lower()] for s in sounds
                                 if str(s.get("label", "")).strip().lower() in levels},
               "event_fade_out_seconds": {s.get("label", ""): fades[str(s.get("label", "")).strip().lower()] for s in sounds
                                          if str(s.get("label", "")).strip().lower() in fades},
               "loudness_lufs": LOUDNESS, "gain_db": gains, "length_seconds": length,
               "seconds_taken": result.get("seconds_taken"), "score": score(record), "sounds": record}
    write(folder / "example.json", example)
    print("   average similarity %.2f" % example["score"])
    for sound in record:
        found = "; ".join("%s (%.2f)" % ((p["description"] or "?")[:60], p["similarity"]) for p in sound["pieces"]) or "nothing"
        print("   %5.1f %-9s %-34s -> %s" % (sound["start_seconds"], sound["category"], sound["label"][:34], found))


def score(sounds: list[dict]) -> float:
    """Average similarity between the generated sounds and what they retrieved, weighted by
    the seconds covered; an event without a recording counts as zero. A hint, not a verdict:
    it says how alike the two sound, not how well either fits the picture."""
    total = sum(s["end_seconds"] - s["start_seconds"] for s in sounds) or 1.0
    got = sum(min(float(p["length_seconds"]), s["end_seconds"] - s["start_seconds"]) * float(p["similarity"])
              for s in sounds for p in s["pieces"])
    return round(got / total, 3)


# ── the page ─────────────────────────────────────────────────────────────────

def fragment(example: dict, clip: dict, media: str, picture: str, heading: str = "") -> str:
    """One example as HTML. `media`: where its two soundtracks are, `picture`: where picture and poster are."""
    rows = []
    for sound in example["sounds"]:
        head = ('<th scope="row">%s <small>%.1f–%.1f s · %s</small></th>'
                % (html.escape(sound["label"]), sound["start_seconds"], sound["end_seconds"], html.escape(sound["category"])))
        if sound["pieces"]:
            cell = "".join('%s <span class="t">%s%s · from %s in the recording · similarity %.2f</span>'
                           % (html.escape(p["description"] or "library recording"),
                              html.escape((p.get("library") or "").upper()),
                              (" " + html.escape(str(p["external_id"]))) if p.get("external_id") else "",
                              stamp(p["offset_seconds"]), p["similarity"]) for p in sound["pieces"])
            rows.append("            <tr>%s<td>%s</td></tr>" % (head, cell))
        else:
            rows.append('            <tr>%s<td class="none">No recording found. The generated sound would stay as a placeholder.</td></tr>' % head)
    found = sum(1 for s in example["sounds"] if s["pieces"])
    length = example["length_seconds"]
    how = {"auto": "%d sound events spotted in %d seconds of picture",
           "hinted": "%d sound events spotted in %d seconds of picture, with one line about the scene as a hint",
           "markers": "%d sound events given as markers for %d seconds of picture"}[example.get("events_from", "auto")]
    lead = (how % (len(example["sounds"]), round(length))) + ", %d of them placed from the library." % found
    return """    <article class="example" data-example data-on="none" id="ex-%(id)s">
      <div class="ex-player">
        <div class="ex-stage">
          <video class="ex-video" muted playsinline preload="metadata" width="1280" height="720" poster="%(picture)s/poster.jpg">
            <source src="%(picture)s/picture.mp4" type="video/mp4">
          </video>
          <audio data-track="gen" preload="auto" src="%(media)s/generated.m4a"></audio>
          <audio data-track="lib" preload="auto" src="%(media)s/library.m4a"></audio>
          <span class="ex-now" aria-live="polite">Silent picture</span>
          <button class="ex-big" type="button" aria-label="Play"><svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg></button>
        </div>
        <div class="ex-bar">
          <button class="ex-pp" type="button" aria-label="Play or pause">
            <svg class="i-play" viewBox="0 0 24 24" aria-hidden="true"><path d="M7 4.5v15l13-7.5z"/></svg>
            <svg class="i-pause" viewBox="0 0 24 24" aria-hidden="true"><path d="M6 5h4v14H6zM14 5h4v14h-4z"/></svg>
          </button>
          <input class="ex-seek" type="range" min="0" max="1000" value="0" aria-label="Position in the clip">
          <span class="ex-time">0:00 / %(total)s</span>
        </div>
        <div class="ex-switch" role="radiogroup" aria-label="What is audible">
          <button type="button" role="radio" aria-checked="true" data-set="none"><span class="k">1 · Input</span><b>Silent picture</b></button>
          <button type="button" role="radio" aria-checked="false" data-set="gen"><span class="k">2 · Generation</span><b>Generated reference</b></button>
          <button type="button" role="radio" aria-checked="false" data-set="lib"><span class="k">3 · Placement</span><b>Library recordings</b></button>
        </div>
      </div>
      <div class="ex-text">
        <h3>%(title)s</h3>
        <p>%(lead)s</p>
        <div class="ex-scroll" tabindex="0">
          <table class="ex-events">
            <caption>Event and the recording it retrieved</caption>
%(rows)s
          </table>
        </div>
        <p class="credit">%(credit)s</p>
      </div>
    </article>""" % {"id": html.escape(example["slug"] + (("--" + example["variant"]) if heading else "")),
                     "picture": picture, "media": media, "title": heading or html.escape(clip["title"]),
                     "total": stamp(length), "lead": lead, "rows": "\n".join(rows), "credit": clip.get("credit", "")}


def rebuild() -> None:
    page = SITE / "index.html"
    text = page.read_text(encoding="utf-8")
    a, b = text.index(START) + len(START), text.index(END)
    found = []
    for folder in sorted(p for p in EXAMPLES.iterdir() if (p / "example.html").exists()) if EXAMPLES.exists() else []:
        found.append((read(folder / "example.json").get("order", 100), folder.name, (folder / "example.html").read_text(encoding="utf-8").rstrip()))
    block = "\n\n".join(f for _, _, f in sorted(found)) if found else \
        '    <div class="examples-empty"><p>The example clips are being prepared.</p></div>'
    page.write_text(text[:a] + "\n" + block + "\n  " + text[b:], encoding="utf-8", newline="\n")
    print("index.html: %d example(s)" % len(found))


def use(args) -> None:
    work, out = WORK / args.slug, EXAMPLES / args.slug
    folder = work / "runs" / args.variant
    if not (folder / "example.json").exists():
        raise SystemExit("no such run: %s" % folder)
    clip, example = read(work / "clip.json"), read(folder / "example.json")
    if args.note is not None:
        example["note"] = args.note
    if (folder / "patched.json").exists():     # single events taken from runs of their own, see the note
        example["events_run_again"] = read(folder / "patched.json").get("events", {})
        example["event_text_weight"] = read(folder / "patched.json").get("text_weight", {})
    out.mkdir(parents=True, exist_ok=True)
    for name, src in (("picture.mp4", work), ("poster.jpg", work), ("generated.m4a", folder), ("library.m4a", folder)):
        shutil.copyfile(src / name, out / name)
    base = "assets/examples/" + args.slug
    write(out / "example.json", {**example, "title": clip["title"], "credit": clip.get("credit", ""), "order": clip.get("order", 100),
                                 "film": clip.get("film"), "start_seconds": clip.get("start_seconds")})
    (out / "example.html").write_text(fragment(example, clip, base, base) + "\n", encoding="utf-8", newline="\n")
    print("%s: run %s is on the page" % (args.slug, args.variant))
    rebuild()


def review(_args) -> None:
    """tools/work/review.html: every run of every clip, to listen to and compare."""
    sections, total = [], 0
    for work in sorted(p for p in WORK.iterdir() if (p / "clip.json").exists()):
        clip = read(work / "clip.json")
        files = sorted(work.glob("runs/*/example.json"), key=lambda f: -f.stat().st_mtime)   # the newest run first
        runs = [read(f) for f in files]
        if not runs:
            continue
        on_page = EXAMPLES / work.name / "example.json"
        current = read(on_page).get("variant") if on_page.exists() else None
        shown = []
        for example in runs:
            heading = "%s%s <small style=\"font:400 0.8rem var(--mono);color:var(--mute)\">text weight %d %% · average similarity %.2f</small>" % (
                html.escape(example["variant"]), " · on the page" if example["variant"] == current else "",
                round(float(example.get("match", {}).get("text_weight", 0)) * 100), example.get("score", 0))
            if example.get("hints"):
                example = {**example, "note": "Hint: “%s”" % html.escape(example["hints"])}
            shown.append(fragment(example, clip, "%s/runs/%s" % (work.name, example["variant"]), work.name, heading))
            total += 1
        sections.append('<section class="section">\n<div class="section-head"><h2>%s</h2><p>%s · %d run(s)</p></div>\n'
                        '<div class="examples">\n%s\n</div>\n</section>'
                        % (html.escape(clip["title"]), html.escape(work.name), len(runs), "\n\n".join(shown)))
    page = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Runs to choose from</title><link rel="stylesheet" href="../../assets/style.css"></head>
<body><main class="wrap" style="padding-bottom:80px">
<section class="section"><h1 style="font-size:2.4rem">Runs to choose from</h1>
<p class="intro" style="margin-top:16px">Every run of every clip, the newest first. To put one on the page:
<code>python tools/make_example.py use &lt;slug&gt; &lt;run&gt;</code>. The similarity says how alike a generated sound and its recording are, not how well either fits the picture.</p></section>
%s
</main><script src="../../assets/main.js" defer></script></body></html>
""" % "\n".join(sections)
    (WORK / "review.html").write_text(page, encoding="utf-8", newline="\n")
    print("review.html: %d run(s) -> %s" % (total, WORK / "review.html"))


# ── main ─────────────────────────────────────────────────────────────────────

def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="command", required=True)

    m = sub.add_parser("make", help="one run for a stretch of film")
    m.add_argument("film", help="the film file the stretch is cut from")
    m.add_argument("--start", type=float, default=0.0, help="where the stretch starts in the film, seconds")
    m.add_argument("--length", type=float, required=True, help="its length, seconds")
    m.add_argument("--slug", required=True, help="name of the clip: its folder under tools/work/ and assets/examples/")
    m.add_argument("--title", help="heading of the example")
    m.add_argument("--credit", help="credit line for the picture and the recordings (HTML)")
    m.add_argument("--order", type=int, help="position on the page, lowest first")
    m.add_argument("--seed", type=int, default=1, help="seed of the generation")
    m.add_argument("--hints", help="one line about the scene for the spotting")
    m.add_argument("--events", help="JSON file with the sound events, instead of spotting")
    m.add_argument("--text-weight", type=float, default=TEXT_WEIGHT,
                   help="share of the description in the library search, the rest is the generated sound (default: %(default)s, as in the plugin)")
    m.add_argument("--min-similarity", type=float, default=MIN_SIMILARITY,
                   help="a recording below this is not placed (default: %(default)s, as in the plugin)")
    m.add_argument("--variant", help="name of the run (default: auto-t50-s<seed>, or hinted- and markers-: how the events came, text weight, seed)")
    m.add_argument("--categories", default="ambience,foley,sfx")
    m.add_argument("--ambience-db", type=float, default=0.0, help="gain of the ambience events in both soundtracks")
    m.add_argument("--gain", action="append", default=[], metavar="LABEL=DB",
                   help="gain of one event, by its label, in both soundtracks (repeatable), e.g. --gain \"Door slam=6\"")
    m.add_argument("--fade-out", action="append", default=[], metavar="LABEL=SECONDS",
                   help="a longer fade-out for one event, by its label, in both soundtracks (repeatable)")
    m.add_argument("--service", default="http://localhost:8004", help="the hybrid service")
    m.add_argument("--spotting", default="http://localhost:8003", help="the spotting service")
    m.add_argument("--reuse", action="store_true", help="mix again from the answer and sounds of this run, without asking the service")
    m.set_defaults(func=make)

    u = sub.add_parser("use", help="put one run on the page")
    u.add_argument("slug")
    u.add_argument("variant")
    u.add_argument("--note", help="a sentence added to the example's text, e.g. how the run was chosen")
    u.set_defaults(func=use)

    sub.add_parser("review", help="write tools/work/review.html with every run").set_defaults(func=review)
    sub.add_parser("rebuild", help="rebuild the examples block of index.html").set_defaults(func=lambda _a: rebuild())

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    sys.exit(main())
