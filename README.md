# Synthetic Reference Audio

Project page for *Synthetic Reference Audio: Generated Sound as an Intermediate Step to Real Library Recordings in Film Sound Design* ([arXiv:2612.03517](https://arxiv.org/abs/2612.03517)), with the method, listening examples, the tool and the links to the open-source [plugin, services, web UI, installer and index](https://github.com/ai-sound-design).

The page is plain static HTML for GitHub Pages, served from the root of `main`: `index.html`, `paper/index.html` (where the QR code leads, see below) and everything under `assets/` (styles, script, self-hosted fonts, images, videos and the listening examples). `tools/` is not part of the page.

## The link to the paper

The **Paper** button in the title block and the BibTeX entry point to the arXiv listing. They were set, and can be set again, with one command:

```bash
python tools/paper_link.py online 2612.01234   # the arXiv number, or its address
python tools/paper_link.py pending             # back to "arXiv, soon"
```

It writes the Paper button and the BibTeX entry under **Cite** (both between their markers in `index.html`), and the forward in `paper/index.html`.

The QR code (`assets/img/paper-qr.png` and `paper-qr.svg`, for slides, posters and video; the page itself does not show it) does not hold the arXiv address but `https://ai-sound-design.github.io/paper`. That address forwards to the project page while the preprint is pending and to arXiv afterwards, so the code is final from the start and can be used before the arXiv number exists. It only has to be drawn again if the page moves to another address: change `ADDRESS` in `tools/paper_link.py`, then `pip install segno` and `python tools/paper_link.py qr`.

## Listening examples

Every example under *One picture, three soundtracks* is one folder in `assets/examples/`: the picture without sound, one soundtrack of the generated sounds and one of the library recordings those sounds retrieved in the hybrid mode. Played, a clip runs once per stage (silent, generated, library) and stops; with several examples the page shows one at a time, with arrows.

`tools/make_example.py` makes the runs, lets you compare them and puts the chosen one on the page:

```bash
# the backend (ai-services) must be running on this machine, with the sound index loaded
python tools/make_example.py make film.mov --start 33 --length 27.6 --slug waking-up --title "Waking up" \
  --credit 'Picture: <cite>Big Buck Bunny</cite>, © 2008 Blender Foundation, CC&nbsp;BY&nbsp;3.0.' --seed 1
python tools/make_example.py make film.mov --start 33 --length 27.6 --slug waking-up --seed 2   # same events, other sounds
python tools/make_example.py review                    # tools/work/review.html: every run, to listen and choose
python tools/make_example.py use waking-up auto-t50-s2 # that run goes onto the page
```

The spotting is done once per clip and its events are reused for every seed; `--hints "one line about the scene"` gives the spotting some context and a second set of events, `--events file.json` takes the events from a file, as the plugin does with existing markers. The library search weighs the description and the generated sound half and half and places nothing under 0.5 similarity, as the plugin does by default (`--text-weight`, `--min-similarity`); a run is named after how its events came, the text weight and the seed (`markers-t50-s2`). The two soundtracks are the plain sum of their sounds at the positions the run gave them, brought to the same loudness. Levels can be set by hand, always the same in both: `--ambience-db -6` for the ambiences, `--gain "Door slam=6"` for one event by its label, `--fade-out "Door slam=0.2"` for a longer fade at its end. `--reuse` mixes a run again from the sounds it already has, without the backend. Next to the media, `use` keeps `example.json` (the events, the recordings, the seed and the settings) and `example.html` (the block for the page); both stay local and are not published. To drop an example, delete its folder in `assets/examples/` and run `python tools/make_example.py rebuild`.

The picture of an example must be free to publish, and so must the recordings: the BBC Sound Effects archive is free for personal, educational and research use under the [BBC's terms](https://sound-effects.bbcrewind.co.uk/licensing), which ask for the credit line the examples carry.

## Credits

Fonts: Inter and Space Grotesk, SIL Open Font License (`assets/fonts/`). Frames and clips from *Big Buck Bunny*, © 2008 Blender Foundation, [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/).
