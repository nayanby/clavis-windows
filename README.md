# Clinical Notes Library — Windows desktop app

A portable Windows app built from `assets/app.html` (your Clinical Notes Library
export, plus the five desktop edits listed under *Rebuilding*). Double-click the
exe; it scans the `data\files` folder on every launch and re-reads every `.docx`
when you open it.

**One naming note, because it runs through the whole of this file.** The app calls
a saved summary a **Snapshot**, which is what the phone app calls it too. The code
does not: every identifier, CSS class, route and filename still says `poster`
(`aiPosterTopBtn`, `.ai-poster-page`, `/api/poster`, `*.poster.json`), on the same
deliberate split the phone app makes. So the rule this file follows is that
anything you click or read on screen — a button, a label, a tab, a dialog, a
breadcrumb — says *Snapshot*, and anything you would find in the source says
*poster*. That is why the layout, type-scale and export-geometry sections further
down still talk about "the poster": nearly every sentence in them names the sheet's
own CSS, and calling the sheet a snapshot while quoting `.ai-poster-page` beside it
would make the two harder to line up, not easier.

## Run it

Copy the whole folder anywhere (USB stick included) and run
`Clinical Notes Library.exe`. Nothing is installed and nothing is written
outside the folder.

```
Clinical Notes Library\
├── Clinical Notes Library.exe
├── _internal\                 runtime, bundled app.html + offline JSZip/fonts
└── data\
    ├── files\                 YOUR NOTES — one subfolder per subject, *.docx
    │   ├── Cardiology\Heart Failure.docx
    │   ├── My Notes\          generated: AI notes you saved from the reader
    │   └── AI Notes\          the earlier save destination, still writable
    ├── Snapshots\             generated: saved snapshots, plus phone export input
    ├── flashcards\            generated: flashcards and phone-compatible deck pack
    ├── Qbank\                 generated: individual saved quizzes and quiz results
    ├── performance\           generated: quiz attempts and performance history
    ├── study-data\            generated: activity logs, reading progress,
    │                          reader settings and other study state
    ├── exports\               generated: backup ZIPs, formatted DOCX, standalone HTML
    ├── trash\                 generated: notes and snapshot rows you deleted
    └── cnl-desktop.log        generated: diagnostics
```

- **Adding notes:** drop `.docx` files into `data\files\<Subject>\` (subfolder name
  becomes the subject). Leading digits/underscores in filenames are stripped for
  display (`09_Cardiomyopathy.docx` → “Cardiomyopathy”). Word lock files (`~$…`)
  are ignored.
- **Rescan:** on every launch — close and reopen the app to pick up added,
  renamed or deleted files.
- **Exports:** the in-app export buttons (library backup ZIP, formatted DOCX)
  save into `data\exports` (Save dialog opens there with the filename prefilled).
- **Snapshots:** new snapshots are stored one JSON file per note under
  `data\Snapshots\<Subject>\`. The phone app's `phone_snapshots.json` export can
  also be placed in `data\Snapshots`; its rows are imported into those per-note
  files. The share endpoint exports snapshots in the phone-compatible format.
  Deleting a snapshot copies its row into `data\trash` so it can be recovered.
- **Flashcards and quizzes:** flashcard question/deck content is saved under
  `data\flashcards`, while card review progress is saved separately in
  `data\performance\flashcard-progress.json`. Saved quiz questions are under
  `data\Qbank\saved` (one JSON file per saved quiz); quiz attempts are under
  `data\performance`. Existing packs and per-note records under `data\study-data`
  remain readable; phone-compatible import/export continues to exchange the same
  deck and quiz formats.
- **Reset everything:** delete `%LOCALAPPDATA%\ClinicalNotesDesktop\app-profile`
  (loses saved AI keys, quiz settings and flashcard index — notes and data files
  are untouched). The WebView2 profile lives there rather than in `data\` so that a
  `data\` folder inside OneDrive never syncs it: the profile holds whatever the app
  writes to `localStorage`, an AI key included, in plaintext, and OneDrive offers no
  way to exclude a single subfolder from upload.
- **Diagnostics:** `data\cnl-desktop.log`.

## What the app can change

`data\files` is read-only **except for the `My Notes` and `AI Notes` subfolders**.
Your own subject folders are managed in Explorer, never by the app.

| Where | What you can do |
|---|---|
| `My Notes` / `AI Notes` folder card | delete every note in it (moves them to `data\trash`; the folder itself stays) |
| `My Notes` / `AI Notes` note cards | rename (renames the real `.docx`) or delete (moves it to `data\trash`) |
| any note, reader view | ⋯ menu → the image icon (PNG), **Word document (.docx)** or **PDF (.pdf)** into `data\exports` |
| Snapshot | **Save as PDF**, then an icon-only button that saves a PNG, into `data\exports` |
| `data\Snapshots\phone_snapshots.json` | save, rename and delete a summary — the file the phone app exports, written back into |

- Rename/delete buttons appear **only on cards in those two folders**, and only
  while the pointer is over the card or one of them holds keyboard focus. Cards in
  other subjects show no controls at all.
- Both PNG exports are **icon-only** — a small picture glyph with no words on it,
  26 × 23 px on the snapshot page's toolbar and a 31 px row in the reader's menu.
  The row is 8 px of padding around a 15 px icon, against the 31.6 px the labelled
  rows beside it make, so dropping the label does not move the menu's height; it is
  as wide as the menu, which starts at 202 px inside its own 5 px of padding and
  grows with the longest label in it. Their names survive as the tooltip and the
  accessible label: *Save as image (.png)* on the snapshot page's button,
  *Image (.png)* on the menu row, whose tooltip goes further and explains that
  picking a heading in the outline first narrows the note to that one section.
  The menu row used to read *Snapshot (.png)*, and gave that word up when the AI
  summary took it: this row saves a picture of whatever is on screen, which is not
  a summary of anything, so both PNG buttons now say *image* and only the one that
  means it says *snapshot*.
  Neither can report progress by rewriting its own label, which an icon-only button
  has none of, so a toast carries the result instead.
- The reader's top bar no longer shows the **Gemini** button; API keys and the
  provider choice are still set from the home screen's AI settings panel. A
  generated note opens in the reader and stays in the session until you press
  **Save in My Notes**, which appears on that bar only while one is open and
  writes it into `data\files\My Notes`.
- Deletes go to `data\trash` with a timestamp prefix
  (`20260910-001530__My Note.docx`) so two notes with the same name both survive.
  Restore by moving the file back in Explorer. Nothing is ever permanently
  deleted, and the Recycle Bin is not involved.
- A saved note that would collide with an existing name becomes `Name (2).docx`
  rather than overwriting anything.

## Home tab: Deep Dive, Snapshots and Performance

The home tab opens on *How do you want to study?* and a choice between three ways
of studying. Directly under the three options sit **Create with AI**,
**⚙ AI Settings** and **Flashcard Settings**, then the **Previously Read** and
**Previously Reviewed** logs, then today's counters:

| Option | What it opens |
|---|---|
| **DEEP DIVE** | the library as before — long form notes, flashcards and quiz |
| **SNAPSHOTS** | every summary you have saved — here or on the phone — as concise notes |
| **PERFORMANCE** | a report on your quizzes and flashcards — see *Performance* below |

- Once a mode is chosen the three options stay on screen as a compact switcher, four
  columns across, and a fourth button, **HOME**, joins them. It returns to the home
  screen above, which is the only place the AI controls, the two logs and today's
  counters appear — every mode hides all of them, along with the question and the
  switcher's own subtitles, so each has the window to itself. The Snapshots mode's
  own ← arrow is not the same thing: it steps out of a chapter, then a subject, and
  only then leaves the mode. A snapshot is not one of those steps, because picking
  one opens its note in the reader and leaves this mode behind.
- **AI Settings** is therefore two clicks away from any mode — **HOME**, then the
  button — and never more than two. That matters because the reader's own keys
  button was removed, so the home screen is the only way in to the API keys and the
  provider choice.
- Two colour families, and only two: **Deep Dive is blue and Snapshots is red**,
  so a card says which half of the library it belongs to before its label has been
  read. The chooser on the landing is washed the same way, and the colour then
  carries into everything that mode opens. **HOME stays white** — it is the way out
  of both, and tinting it would make three families where two were asked for. Both
  washes are the app's own palette colours thinned against white rather than new
  hexes, so they follow `--cnl-mist` and `--cnl-coral` if those are ever retuned:
  20 % at rest and 34 % on hover or on the pill that marks where you are, which is
  the step the app already takes between a card and its highlight. PERFORMANCE
  carries neither wash: the two rules name Deep Dive's own surface and the
  Snapshots mode's own, and nothing in the report is either of them.
- **Flashcard Settings** is the one button of the three that is built rather than
  moved. The app has no home-screen flashcard button to reparent, and its own gear
  sits inside the AI drawer where only flashcard mode can reach it, which is where
  the scheduler's five settings were stranded. See *Flashcard settings* below.
- **Read today** and **Reviewed today** count headings, because that is the
  granularity the activity log records: a heading read at all today, and a
  heading reviewed today by snapshot, quiz or flashcards.
- Deep Dive keeps exactly one line from the app's original home action row —
  `Loaded 115 DOCX notes from the files folder.` — which reports what the library
  scan found on that launch, so the number moves as notes are added or removed.
  Every button in that row has either moved to the home screen above or is a
  hidden browser-only control.
- Snapshots lists subject folders, then the chapter inside each (the note the
  snapshots came from), then that chapter's snapshots in the order their
  headings appear in the note. A whole-document snapshot has no heading and lists
  first, as the chapter's overview. Picking a snapshot opens its note and shows
  it exactly as it was saved.
- A folder only appears once a snapshot exists in it; subjects and chapters with
  no saved snapshots stay out of the tree while still counting towards the two
  counters above.
- The first snapshot generated for a section saves itself. A regenerated one does
  not: the copy on disk stays until you press **Save**, so an accidental
  regeneration cannot replace a snapshot you liked.
- Snapshots live in `data\Snapshots\<Subject>\<Note>.json`, one file per note.
  A `phone_snapshots.json` file dropped into `data\Snapshots` is imported, and the
  phone-compatible share endpoint still exports the same pack format. Rows are
  matched to a note on the file name and the heading's scope key, never on
  `documentKey` — the two apps hash different extracts of the same DOCX and do not
  agree.
- Flashcard question/deck content and its phone-compatible pack live in
  `data\flashcards`; card review/scheduler progress lives separately in
  `data\performance\flashcard-progress.json`. Saved quiz questions live in
  `data\Qbank\saved` (one JSON file per saved quiz); quiz attempts and performance
  history live in `data\performance`.
  Existing records and packs under `data\study-data` are still read for backward
  compatibility. Activity logs and reader settings remain under `study-data`.
- The credit at the foot of the screen — a plum *NERD BEHIND THIS* caption over a
  navy signature, *Nerd behind this: Dr Nayan Yadav* — is supplied artwork,
  vendored at `/vendor/nerd-behind-this.svg` and served as an `<img>` rather than
  inlined, which keeps 23 KB of path data out of every page this payload is spliced
  into. It is appended last, so it is the last child of `#homeScreen` and sits below
  whichever of the four states is showing; the per-state hiding lists name specific
  furniture and never touch it. It is kept out of the reader on purpose: a signature
  under a clinical note is the wrong company, and the reader is the surface that gets
  exported to PDF and PNG. It sits at the bottom of the *page* rather than merely at
  the end of the content because `#homeScreen` is a flex column whose min-height is
  the viewport less the 72 px sticky header, and `margin-top:auto` takes whatever
  free space is above it. The 44 px of air is padding and not margin for that reason
  — an auto margin resolves to zero once the content is tall enough to leave no free
  space, so the gap has to live on a property that always applies.

## The reader's top bar

Three groups, left to right:

- **Left** — ← Back and ⌂ Home, the app's own two, unchanged.
- **Centre** — the **Cortex** wordmark and the breadcrumb, then the **Aa**
  reading-settings menu. The **Aa** sits on the header itself rather than in either
  cluster, because it is centred on the bar absolutely and has to be out of both
  flows to do that.
- **Right** — the app's reader toolbar, in this order: **Mark as read** with its
  *Last read* line, Snapshot, Flashcards, Quiz, a ▣ that appears only when the open
  heading has a saved snapshot, the ⋯ save menu, and the **☰ Contents** toggle last.

**Snapshot is the way back into a snapshot, not the way into the generator.** It
opens the one saved for the heading being read, and only opens the AI dialog when
that heading has none — which is the common case, since the rows in the pack were
made on the phone and not here. It resolves the heading from the navigation
index (`cnlReadingScopeDescriptor()`) rather than from the dialog's scope select,
because that select is only populated once the dialog has been opened, and the
button has to work before then. A lookup that fails is treated as "there is none"
and falls through silently, so a transient error cannot strand the button.

The ▣ beside it is now the narrower of the two: same click, same heading, but it
appears only once a lookup has already found a saved snapshot, and it alerts rather
than falling through when there is none. It is left in place because removing a
button that still does what it says is not part of this change.

The ☰ toggle used to sit at the far left next to Back and Home. It has moved to the
right-hand *end* rather than the right-hand start — it is appended after everything
else in the bar, with the ⋯ menu inserted just before it — and it opens the outline
as a panel sliding in from the right, which is the side it appears on. There is no
**Read aloud** button in the toolbar or anywhere else in the app; nothing here
speaks.

Below **1000 px** the centred **Aa** drops back to sit beside ⌂ Home instead. The
right-hand toolbar is a fixed ~464 px wide and anchored to the window edge, so as
the window narrows the middle of the bar eventually falls inside it, and a centred
button there would cover the ☰ toggle and take its clicks. The swap happens about
30 px before the two would actually touch, so there is always a visible gap.

## Reading view

There is one layout. The Compact / Relaxed choice is gone: the reader shows the
Relaxed spec to every note, and the **Aa** menu no longer offers a mode. What that
menu holds is the face and three step pairs — see *Type and spacing* below.
`.cnl-view-relaxed` survives in the stylesheet as the scope every rule keys
off, but it is now always on and no longer means *as opposed to Compact*.

| | |
|---|---|
| **Font** | One face for the whole note, *Averia Serif Libre* by default: headings, body, lists, boldside lines and tables all follow it, and formula glyphs keep their own face. The Aa menu offers the bundled families and remembers the choice. |
| **Page** | 650 px of text inside a 710 px sheet — `width:min(calc(100% - 60px),710px)` with `max-width:710px` — so the note shrinks with the window instead of overflowing it. |
| **Type** | 10 pt body at 1.55 line-height as designed, larger headings, tighter paragraph spacing, three bullet indent levels. The three scales move every one of those — see *Type and spacing* below. |

Every choice you make — the face, the three scales, and the five numbers on the
flashcard panel — is written to `data\study-data\reader-prefs.json` and read back at
launch, so what you pick is next launch's default rather than a session-only setting.
A file written by a build that still had the poster's menu carries those three keys
too; nothing reads them and the next save drops them. The reader's own three are read
again, but only off their five-rung ladders: a value the old long ladders could hold
— a text size of 110 %, say — is ignored rather than clamped, so the default shows
until the next save writes over it. The app serves itself on a fresh loopback port
each time, which is why the durable copy is a file: the browser storage the page also
writes starts empty on every launch and cannot carry a preference across. The menu
stays open while you pick, so you can compare a face against the note in front of you
or watch it move one step at a time; Escape or a click elsewhere closes it.

The first row of *every* table is treated as the header: `#6F3D5D` behind white bold
text, with the body rows keeping the app's own `#E7E6F0` / white banding. That runs
**lavender first**, not white first as the stylesheet's own comment claims:
`renderTable` builds no `<tbody>`, so the app's `tbody tr:nth-child(...)` striping
never matches, and the `tr:nth-child(2n)` fallback written for the `<colgroup>` offset
paints row one white — under the plum. `#E7E1E4` appears in the spec's header-*off*
banding and nowhere on screen, because nothing is ever marked header-off. Nothing
inspects the note to decide otherwise. Word's `w:tblHeader` mark is missing from
most of this library's tables — the pituitary note bolds the row through a paragraph
style instead — and a rendered-bold test that tried to guess which first rows were
headers was removed on request, because guessing is what left tables reading as
broken. The colours cannot be a stylesheet rule either: the app's `applyFixedPalette`
writes `background`, `color` and `border-color` onto every cell as inline
`!important`, which beats any selector however specific, so `save_js.py` writes the
same values the same way, over the top, and takes the coat back off before each
fresh one so a re-render cannot stack them.

Tables are sized and ruled by `TABLE_FIXES_CSS`. Every text element inside a table —
the cell itself, the paragraph in it, and each run imported from Word — renders at
**9 pt** in Averia Serif Libre at **1.25** line-height, whatever size or face the
surrounding note uses. Every cell pads **6 px on all four sides** and draws a
**1 px `#ADADAD`** border to the right and below, so a table reads as a full grid in
the same colour as its outer frame rather than as unruled text. The last column and
the last row have those two borders taken back off, so the grid is not doubled
against the frame it already sits inside — a table is `border-collapse:separate`
with `border-spacing:0`, its own 1 px `#ADADAD` border and an 8 px radius. The table
itself sits with **0.20 em above and 0.15 em below**, still centred.

Two of those numbers override the supplied spec rather than agreeing with it — the
spec says `6px 7px` for a cell and `0.75em` for the margin, `9.5pt / 1.2` for the
text — and the cell override wins on source order alone rather than on specificity,
because the two rules end up with character-for-character identical selectors.
Reordering the served sheets would silently bring `6px 7px` back, a regression of
1 px and nothing visible enough to catch by eye.

Cells are `border-box`, so that padding is taken out of the column's declared width
rather than added to it, and a table whose columns you have dragged to a saved width
does not grow. A table with no saved widths does grow, by 6 px per column against
the app's own 3 px, but tables are capped at `max-width:100%` of the page, so the
growth stops at the margin and the columns give the room back instead of running off
the edge. A table's margin is also the one spacing the paragraph scale deliberately
does not reach: `--cnl-para-scale` rewrites `.doc-block` padding, and a table is not
one.

The page colour is not a setting. The sheet a note sits on is **#FBFBFB**, from
`--cnl-sheet` in `html_transform.py`. That token was split out of a single
`--cnl-page:#FCFCFC` that had painted four surfaces at once, and the two stay split
even though the values now sit one step apart — merging them would make the note
sheet and the study surfaces move together from then on. The flashcard front,
the quiz options and the modal dialogs keep the near-white value on `--cnl-page` of
their own, because the ask was for the note's page and not for every surface in the
app. The colour is **screen only**: `cnlNoteTarget()` in `save_js.py` forces
`background:#fff` on `html`, `body` and `.paper` for every note PDF and PNG, so a
printed note stays white whatever the sheet looks like on screen. Poster exports are
deliberately the opposite — `cnlPosterTarget()` sets `print-color-adjust:exact`,
so a poster's own tints, the section banding and the table grid and striping
included, do carry into its PDF and PNG.

**BoldSide 1** is the only level with a rule under its own line: **0.5 pt** of the app's
gray `#AEAAAA`, on the section head. It is declared in a four-`#paper` rule because the
frame-removal rule that strips every section head's border is one too, and the later of
the two decides. The width stays in points as asked: at 100 % display scaling the browser
snaps it to one device pixel, and only a scaled display draws it under a pixel.

The gap under a heading is tightened. When a **BoldSide 1, 2 or 3** paragraph
directly follows an **H1**, an **H2** or a higher BoldSide, the space between the
two is a fixed **12 px** — **8.4 px** as it renders, the paragraph scale reaching it
like every other block gap — instead of the sum of both blocks' own padding, so a
heading and the bold line it introduces read as one unit. Two blocks of the **same
level** tighten the same way — H1 under H1, H2 under H2, H3 under H3, H4 under H4,
and each BoldSide level under itself — so a run of consecutive bold lines no longer
accumulates a full block of padding between every one of them. In your library that
is 471 places across 60 of the 117 notes, and almost all of them are BoldSide 2 and
BoldSide 3 runs; a heading directly repeated is rare (two H1, six H2, one H3, no
H4). Mixed-level heading pairs — an H1 followed by an H2, say — are deliberately
left alone and keep the spec's normal spacing, as does every other neighbour. A
table between the two breaks the pair. Blank imported paragraphs are stepped over,
so a heading with an empty line under it still tightens the bold line below it.

The 12 px is `calc(12px * var(--cnl-para-scale,1))` — 8.4 px at the default 70 % —
and so is the predecessor padding each rule subtracts from it, which means the
paragraph scale moves these gaps as well. Both halves have to scale together: scaling
the gap alone would subtract an unscaled 0.75 em from a scaled predecessor, a
different total at every step, and scaling the subtraction alone would pin these pairs
at the full 12 px while everything around them closed up. They are the commonest
spacing in the library — boldside runs outnumber repeated headings by hundreds to
single digits — so a scale that skipped them would barely have moved anything.

## Listen: read a note aloud

A **♪ Listen** pill sits at the foot of the reader page. It opens a player dock and
reads the note that page is showing, sentence by sentence, in an offline neural
voice — no account, no API key, no network once the voice is installed. The first
Listen ever pressed offers **Download offline voice · 44 MB**; the archive comes from
the sherpa-onnx release page, is checked against its published SHA-256, and is
written to `%LOCALAPPDATA%\ClinicalNotesDesktop\speech\voice\kitten-micro-en-v0_8`.
Nothing else is fetched, ever.

| | |
|---|---|
| **Sentence model** | Built on the client from `#paper .doc-root`'s `.doc-p` blocks, so it follows whatever the reader is showing. Splitting guards decimals and abbreviations (`Dr.`, `e.g.`, `Fig.`) and caps a sentence at 320 characters. |
| **Highlight** | The sentence being spoken is marked with the CSS Custom Highlight API (`::highlight(cnl-read-aloud)`), not by rewriting text, so every run's own formatting stays underneath, untouched. |
| **Controls** | Play/pause, −30 and +30 words (mapped onto sentence boundaries), speed 0.8×–1.8×, three voices (Original voice, Hugo · male, Deep male — Clavis's speaker ids), and ✕. Escape closes the player, Space toggles play while it is focused outside a form field. |
| **Following** | The page scrolls to keep the spoken sentence in view, and stops doing so for eight seconds after you scroll yourself, so reading ahead does not fight you. |
| **Remembering** | Each note's sentence is saved in `localStorage` under `cnlListenPositions`, keyed by breadcrumb and filename and matched by text, so a re-rendered note still finds its place. Speed and voice persist in `cnlListenPrefs`. |
| **Leaving** | Opening another note, changing section from the outline, or leaving the reader stops the narration instead of talking over a different page. |

Synthesis is per sentence, cached as a 16-bit mono WAV named by
`SHA-1(voice|speaker|speed|spoken text)` under
`%LOCALAPPDATA%\ClinicalNotesDesktop\speech\audio`, pruned oldest-first past 512 MB.
The next three sentences are asked for while the current one plays, which is what
hides the first-sentence cost: this machine synthesises at roughly a quarter to a
half of realtime on four threads, so a fresh sentence takes a second or two before
the first one is heard. A repeat of the same sentence at the same settings is served
from disk. Both the voice and the clips live beside the WebView2 profile rather than
in `data\`, for the same reason: they are machine-local and must not sync.

`reader-listen.js` / `reader-listen.css` are injected by `html_transform.py` at
runtime, not written into `assets\app.html`, so a standalone HTML export — which
reuses that file — never shows a Listen button whose server is not there.

## Type and spacing

The reader has three controls and the poster has none. **Text size**, **Line
spacing** and **Paragraph spacing** are back in the reader's **Aa** menu, not as the
long ladders they were but as a −/+ pair around the value, two rungs either side of
the default: text **92 – 112 %** in 5 % steps, line **75 – 115 %** and paragraph
**50 – 90 %** in 10 % steps. The defaults are unchanged — the reader still opens at
**102 / 95 / 70** — so the ladder is centred on the numbers the app was being read at
when the menus came out, and a reader nobody has touched looks exactly as it did.
The poster's own three stay baked at **103 / 90 / 120**. The two were never set
alike, and each surface keeping its own numbers is what keeps both looking the way
they did; one set of three for the whole app would have changed the poster.

A step ends rather than wraps or clamps: the button that has no rung left to offer is
disabled, so the furthest any scale can move from its default is two clicks and there
is no way to reach a number the ladder does not have. One step constant and one rung
count build all three ladders, and the post route rebuilds the same three from the
same defaults, steps and rung count, so a value the client can offer is always a
value the server will store and the two cannot drift apart. Off-ladder is dropped
rather than corrected, which is what keeps a stored number nobody can reach any
more from being quietly nudged onto a rung it was never picked from. That bites once
here: widening the text step to 5 % retired **100, 101, 103 and 104**, so a reader
that had been set to any of them reopens at the **102 %** default.

What a row shows between its two buttons is the rung it sits on counted from the
default — **0**, **+1**, **−2** — and not the percentage underneath it. The three
scales step by different amounts, so a bare percentage would mean a different
distance on each row, while "+1" means one click up on all three.

The **Aa** itself offers the face — *Averia Serif Libre* or *Inter* — above those
three rows, and its tooltip recites all four: the face, then the three percentages.
Since the rows gave theirs up, that tooltip is the only place the absolute numbers
are still readable on screen.

The poster's **Aa** is still gone: its three scales were all it held, so there was no
button left to keep. One installer builds what remains, `cnlInstallPickMenu`, which
renders a group as a ladder of radio rows or, when the group declares a step, as the
single −/+ row instead.

The numbers stay percentages of a design rather than being multiplied out into the
stylesheets. Both apply paths already read them, every token they feed is a ratio in
which 1 is that design, and both export paths carry them — a note PDF states
`--cnl-para-scale` again in its own wrapper CSS, and a poster PDF takes all three of
its tokens inline on the page. Folding them in would have meant restating every
declared size as a new number to reach the same pixels by a longer route, and would
have left the two exports with nothing to read.

### What the reader's default 102 / 95 / 70 produces

Text size is a pass and not a stylesheet: it measures each element's own computed
size and writes back that size times **1.02**, inline and `!important`, rounded to
two decimals. Because it multiplies rather than replaces, a size the app wrote in pt
per document still follows whatever is underneath it.

| | designed | as it renders |
|---|---|---|
| body, list text and list markers | 10 pt / 13.33 px | **10.2 pt / 13.60 px** |
| H1 | 15.45 pt / 20.60 px | **15.76 pt / 21.01 px** |
| H2 and H3, one rule | 13.5 pt / 18.00 px | **13.77 pt / 18.36 px** |
| H4 and BoldSide 1, one rule | 11.5 pt / 15.33 px | **11.73 pt / 15.64 px** |
| BoldSide 2 and BoldSide 3, one rule | 10.5 pt / 14.00 px | **10.71 pt / 14.28 px** |
| tables | 9 pt / 12.00 px | **9 pt / 12.00 px — untouched** |

Five declarations cover the eight names, because the spec pairs them: H2 and H3 are
one rule, H4 and BoldSide 1 another, BoldSide 2 and BoldSide 3 a third. Every px
figure here and in the two tables below was read off the built artifact with a real
note open, not derived from the percentages.

Tables are the exception, and it predates the controls: `CNL_TYPE_SKIP` is
`table,.cnl-col-grip,.cnl-img-grip` and the pass tests it with `closest`, so a table
and everything inside it is left alone. The pass was built for the text and not the
tables, which is why that 9 pt is the one size on the page no percentage has ever
reached.

Line spacing multiplies the unitless ratio by **0.95**, rounded to three decimals, and
writes it back unitless so it stays a ratio and keeps tracking the scaled size of
anything that inherits it:

| | designed | as it renders | line box |
|---|---|---|---|
| body, list text and markers | 1.55 | **1.473** | 20.03 px, was 20.67 px |
| headings | 1.15 | **1.092 or 1.093** | H1 22.94 px, was 23.69 px |
| tables | 1.25 | **1.25 — untouched** | 15.00 px |

Headings come out at two ratios rather than one because the pass measures each
element's own line box instead of reading the spec's 1.15, and Chromium quantises
that box to a fraction of a pixel. 1.15 × 0.95 is 1.0925, so a measured base a
thousandth either side of 1.15 rounds to 1.092 or to 1.093: H1 and H2 land on 1.092,
BoldSide 3 on 1.093. The split is not a consequence of baking anything — the same
measurement ran when a menu was writing the number.

Paragraph spacing is the one token of the three, `--cnl-para-scale:0.7` written
inline on `#paper`. It moves inter-block air and nothing else. It rewrites the
spec's own `.doc-block` padding into `calc(Nem * var(--cnl-para-scale,1))`, six
rules above and nine below, and the build asserts those two counts so that a future
revision of the spec which reshapes them fails rather than passing through
half-converted. It does not reach a heading's own pill padding, a list's indent, a
table's cell padding or a table's margin.

| block | designed above / below | at 0.7 | px rendered |
|---|---|---|---|
| H1 | 0.90em / 0.75em | 0.63em / 0.525em | 8.57 / 7.14 |
| H2 and H3, one rule | 1.20em / 0.75em | 0.84em / 0.525em | 11.42 / 7.14 |
| H4 | 1.05em / 0.55em | 0.735em / 0.385em | 10.00 / 5.24 |
| BoldSide 1 | 0.75em / 0.55em | 0.525em / 0.385em | 7.14 / 5.24 |
| BoldSide 2 | 0.70em / 0.50em | 0.49em / 0.35em | 6.66 / 4.76 |
| BoldSide 3 | 0.60em / 0.40em | 0.42em / 0.28em | 5.71 / 3.81 |
| list blocks | 0.34 / 0.30 / 0.22em below | 0.238 / 0.21 / 0.154em | 3.24 / 2.86 / 2.09 |

Every one of these lands on the `.doc-block` wrapper, and the wrapper carries the
body's **13.60 px** rather than the heading's own larger size — that sits on the
`.doc-p` inside it — so all seven rows resolve against the same em, and a heading's
larger type does not make its gap larger. Measured on a real note:
H1 8.568 / 7.14, H2 and H3 11.424 / 7.14, BoldSide 3 5.712 / 3.808, a list block's
0.21em 2.856 px. H4, BoldSide 1 and BoldSide 2 were not in that note and follow by
the same multiplication.

The heading's own pill padding is the proof that the scale stops at the wrapper: an
H1's `.doc-p` measures 4.62 px against its own 21.01 px, which is the spec's 0.22em
with no 0.7 anywhere in it.

The heading-tightening pair moves with it, `--cnl-tight-gap` going from 12 px to
**8.4 px**, and each of its four rules subtracts a matching `em` so that both halves
of every pair stay in step.

A stored record is trusted for the reader's three and not for the poster's.
`cnlNormalisePrefs` keeps a reader scale only when the file's value is one of the five
rungs and takes it off `CNL_PREFS_DEFAULT` otherwise, because a record written by a
build that still had the long ladders would put a size on screen this one offers no
way to reach or change. The poster's three are ignored whatever they hold: the post
route drops them from a posted payload and retires them from the stored record on the
next save — the same treatment the two reading-mode keys already got — so the file
stops carrying them rather than merging them forward forever.

### What the poster's 103 / 90 / 120 produces

The poster is tokens rather than a pass, so unlike the reader its tables do scale.
`--cnl-poster-text:1.03`, `--cnl-poster-space:0.9` and `--cnl-poster-line:1.2` are
written inline on `#aiPosterPage`, which is what carries them into the PDF and the
PNG, and every `calc()` in the poster sheet reads one of them. At 100 % a token is 1
and the poster is the design down to the pixel; at these three it is not, by exactly
the amounts below.

| | designed | as it renders |
|---|---|---|
| body, off `--body-size` | 10.5 pt | **10.815 pt** |
| body line, off `--body-lh` | 1.3 | **1.56** |
| title | 16.5 pt | **16.995 pt** |
| section head | 11.25 pt | **11.59 pt** |
| table caption | 9.5 pt at 1.15 | **9.785 pt at 1.38** |
| numbered runs | 9.5 pt | **9.785 pt** |
| table | 9 pt at 1.25 | **9.27 pt at 1.5** |
| subsection | 8.5 pt | **8.755 pt** |
| footer | 9.5 px | **9.785 px** |

Two sizes the sheet declares are not in that table, because nothing renders them.
`.ai-poster-eyebrow` (9 px, system-ui, 800, uppercase) and `.ai-poster-subtitle`
(9.75 pt at 1.15) appear in `app.html` as CSS and nowhere else: no builder assigns
either class, so both rules are read by nothing and this table used to carry a row
for each. The footer is the real one and is measured, not derived.

The poster keeps its own hierarchy through all of it — the title stays larger than
the body, the section head larger than the caption — because one token multiplies
every declared size rather than any of them being restated.

Poster spacing at 0.9 is scoped exactly as it was when it was a control: it scales
the margins and gaps between blocks, and deliberately pins everything that would
change the sheet's geometry rather than its air — box padding, table cell padding,
list indents, the two-column flow's `6px` gutter, and the header and footer
chrome. The sheet's own 30 px / 68 px margin is pinned for the reason it always was:
growing it would shrink the area the content has to fit into.

There is no scaling card gap, which is what this paragraph used to claim. It said
that under 760 px the grid falls back to a single column whose `0.35em` gap does
scale, and that an export — 18 cm, about 680 px — lands inside that query, so in the
PDF and the PNG the gap is vertical air like any other block gap. An export does land
inside that query, measured below, and everything that followed from the grid was not.
The rule that query writes for the gap keys off `.ai-poster-section-grid`, which
nothing builds: `appendBalancedBlocks` is the only function that would create one and
it has no call site, so a poster put through the real export path contains zero grids
and zero `.ai-poster-section-col` elements. **That rule is inert. The other rule in the
same block is not**, and it is the one that decides how wide an exported poster is. The
two rules the injected sheet carried for the grid are gone. The columns
are CSS `column-count` on `.ai-poster-flow` instead, and the only collapse to one of
them anywhere in the sheet is under **560 px** — narrower than the sheet itself — so
an export is the two-column branch: five of the six flows in a measured poster were
`column-count:2`, and the sixth was one column because the builder marked it
`.one-col` for holding a single block, not because of any query. The gutter between
those two columns is `column-gap:6px`, horizontal, and pinned with the rest of the
geometry.

Four of its rules are written `max(0px,calc(Nem * (var(--cnl-poster-space,1) - 1)))`
and exist to put growth on the side of a block that had none. At 0.9 the term in
brackets is negative, the `max` floors them, and all four add nothing — which is the
behaviour they were built for below 100 %, not a defect. They stay because they are
the mechanism, and a baked number is no reason to take out the floor that keeps it
honest if it is ever changed.

Poster **tables** no longer have a look of their own. They wear the reading view's
table box, from the same numbers: a 1 px `#ADADAD` outer frame and inside grid,
`border-collapse:separate` with `border-spacing:0`, an 8 px radius with 7 px corners
on the four edge cells, **6 px of cell padding on all four sides**, **9 pt** text at
**1.25** as declared — which the poster's own tokens render at **9.27 pt** and
**1.5** — a `#6F3D5D` header row behind white bold text, `#FFFFFF` / `#E7E6F0` body
banding and black body text. The poster's previous variant — 4 px by 6 px cells, a
4.5 pt radius, no grid at all, `#E7E1E4` banding, `#2E2E2E` text and `#28467C` bold
runs — is gone from the injected sheet, and the base poster block in `app.html` that
still declares it is overridden rather than edited, which is how every other desktop
change to the poster is made.

The type tokens still reach the table, so its 9 pt and its 1.25 are multiplied out
like every other declared size on the sheet; padding, borders, radii and colours are
pinned, because they are the box rather than the air. The gap around a table is the
one spacing here that is air, and it is 6 pt above and below the whole block —
caption included — written as `calc(6pt * var(--cnl-poster-space,1))`, which at the
baked 0.9 lands on **5.4 pt**. That replaces the reader's own `0.20em` / `0.15em`,
which is about 2.4 px and 1.8 px and works there only because the enclosing
`.doc-block` supplies the rest; a poster has no such wrapper.

The two surfaces differ in exactly one respect, on purpose: **the phase of the
banding**. The reader's first body row is lavender, because `renderTable` builds no
`<tbody>` and the fallback striping paints row one white under the plum header. The
poster builds a real `<thead>`, so its first body row is genuinely first and opens
white — which is what the stylesheet's own comment always said the striping meant to
do. Same two colours, same alternation, opposite phase.

## Flashcard settings

The home screen's **Flashcard Settings** button is the only way in. The app's own
gear for the scheduler sits inside the AI drawer, which flashcard mode alone can
reach, so the settings were stranded there; this button opens the same panel from
anywhere. It is a modal — **Cancel** or **Save Settings**, and Escape or a click on
the backdrop closes it without saving — and saving raises a *Flashcard settings
saved.* toast. These set how the scheduler spaces every deck in the library.

| Setting | What moving it does | Options | Default |
|---|---|---|---|
| **Desired retention** | how reliably a card should come back to you | 0.90 — wider gaps · 0.91 · 0.92 — exam pace | 0.92 |
| **New cards per day** | unseen cards a deck offers at one sitting | 20 · 30 · 40 | 30 |
| **Maximum interval** | the longest gap a well-known card can reach | 90 · 180 · 365 days | 365 |
| **Lapse step** | how soon a card rated *Again* comes back | 5 · 10 · 20 · 30 minutes | 10 |
| **Reviews per day** | ceiling on the due queue, oldest first | 100 · 200 · 500 · Unlimited | Unlimited |

Changes apply to a deck **the next time it is opened**, not to the one on screen.

They live with the rest of your preferences, in
`data\study-data\reader-prefs.json`, and are written a second time to the browser
key the app's own scheduler re-parses on every call. That mirror is the whole
interface: nothing here patches the scheduler. The server validates a saved value
against the same five lists, and a value off its list is dropped back to the default
rather than nudged onto the nearest rung it does offer: a retention the scheduler was
never asked about moves every deck's gaps in a way nothing on the panel would have
predicted, so an unknown number falls back instead of being rounded into a setting
that looks chosen.

The app keeps eight scheduler settings and reads five. The three it does not —
`enabled`, `learningMinutes` and `rescheduleOnChange` — are written into its own
record and then never looked at: FSRS runs whether the toggle says ON or not, and a
lapse always uses `relearningMinutes`. They are left out rather than offered as
controls that change nothing, and the app fills them back in from its own defaults
when it merges this record over them. The drawer's own copies of the five are kept
in step with the panel, so the two cannot disagree.

## Performance

The third study mode, and a report rather than a library. It is worked out from the
results already saved in `data\study-data`; nothing here records anything new.
Quizzes taken and decks reviewed before this tab existed were never stored, so there
is nothing to show for them.

The bar across the top carries the title, the time the report was generated, and a
⟳ that recalculates it from the saved results. Entering the tab recalculates too,
but entries close together share one request: the summary reads a file per deck and
per quiz record in the library, so it is throttled to one fetch every 1.5 seconds.
A failed request leaves the last good summary on screen rather than emptying it,
because an emptied report reads as *your results are gone*, which is not what
happened.

**Quizzes** — four tiles: *Accuracy*, with the question count behind it; *Quizzes
taken*, across how many notes; and *Best* and *Last*, each naming its note. Below
them, *Accuracy by day* over the last days that had a quiz, then *Recent quizzes*,
newest first.

**Flashcards** — five tiles: *Due now*, with how many decks are saved; *Cards*, with
how many have never been seen; *Retention*, lapses against reviews; *Touched today*,
each card counted once; and *Average gap*, with the longest beneath it. Below them,
*Where the cards are*, then *Decks, most due first*.

The two halves are not symmetric and cannot be made so. A quiz attempt is a dated
event, so the quiz side has a real series. A flashcard record holds each card's
current state and the one time it was last reviewed, so the flashcard side has
accurate lifetime totals and an accurate count for today but no history at all —
every earlier review was overwritten by the latest one. Nothing reconstructs the days
that were never stored.

Each section has its own empty state, *No quiz results recorded yet.* and *No
flashcard decks saved yet.*, and a library with neither shows *Nothing to show yet.*

## Exports: PDF, PNG and Word

The four PDF and PNG exports — the snapshot page's **Save as PDF** and the icon-only
image button beside it, plus the ⋯ menu's **PDF (.pdf)** and its image icon — are
rendered by a **headless Microsoft Edge** that ships with Windows, driven on a
throwaway temp page. The ⋯ menu's third option, **Word document (.docx)**, is not
rendered at all: it is the source DOCX rewritten in place, which is why its
pagination is Word's business and not Edge's. Rendering means exports match the
screen in engine and in fonts, and need no internet and no extra dependency —
though not in layout width, which is its own problem and is measured below. If Edge
is ever missing the buttons say so instead of producing a broken file.

PDF and PNG exports follow the face and the three scales you have set — a *note*
export does, that is. A poster export does not follow the face: `app.html` pins
`.ai-poster-page` to *Averia Serif Libre* and the `cnl-font-` rules reach only
`#paper`, so a poster is Averia whichever face the reader uses, its footer being
system-ui either way. Both are rendered from the page you are looking at: a note
export restates
`--cnl-para-scale` in its own wrapper CSS, and a poster export carries all three of
its tokens inline on the page it prints.

### Where a note is allowed to break

A section — a heading or a **BoldSide** paragraph together with the content under
it, up to the next heading, BoldSide, table or picture — stays on one page unless
holding it together would leave unused space at the foot of the previous page. The
thresholds, counted in body-text lines of the note itself, are **16** for an H1 or
H2, **10** for an H3 or H4, **7** for BoldSide 1 or 2, **5** for BoldSide 3 and
**8** for a Level-1 bullet group. Under its number the section moves to the next
page whole; at or over it the section starts where it is and runs over, breaking
between completed bullet groups. Four things are never split whatever the space
costs: a heading from the first bullet beneath it, the text of a single Level-1 or
Level-2 bullet, a table row, and a picture.

**The PDF export measures it.** `cnlPaginateNote()` in `save_js.py` lays the exact
export HTML out once, offscreen, in an iframe at the printed content width, reads
every block's real height and the note's own line pitch out of that layout, and
fills a 695 × 935 px page greedily. The blocks that have to move get
`break-before:page`; the protected ones get `break-inside:avoid`, table rows
included, and split body paragraphs keep three lines on each side. On the
41-page *Development of heart and physiology* note that places 34 of its 35 marked
blocks at the very top of the page they were moved to, and the seven pages left
short by more than five lines are all short for a stated reason — a picture or a
table moved whole. The two biggest are 18.1 lines to move a 958 × 968 picture and
22.6 lines to move the coronary-territory table: the rule sets no threshold for a
picture or a table, so both move whole unless one is taller than a page by itself.
Evidence: `D:\Cortex-build\verify_pagebreak_endtoend.py`.

**The Word export cannot measure anything**, because Word paginates the file
itself, when it opens it, with its own metrics. So `applyPageBreakRules()` in
`app.html` hands Word the rule as constraints and lets Word do the arithmetic:
`w:keepLines` on every heading, BoldSide, bullet, picture and table-cell
paragraph, `w:keepNext` on every heading and BoldSide paragraph so it never stands
alone at the foot of a page, `w:cantSplit` on every table row, and `w:keepNext`
down a whole section only when that section's estimated height plus its threshold
still fits the note's own content box, read from its `w:pgSz` and `w:pgMar`. A
section too big for that is left to break between its own bullet groups. No
`w:pageBreakBefore` is ever written, so a wrong estimate costs a section its
bonding rather than mis-placing a break. On the same note that is 351 bonded and
511 unsplit paragraphs out of 520, in 125 chains, the tallest 241 pt against a
770 pt page; on the 3434-unit *Clinical examination* note it is 422 of 422 rows
unsplit and 764 chains, none taller than the page. Evidence:
`D:\Cortex-build\verify_word_pagebreak.py`.

Two limits are worth knowing. A heading typed by hand in the source DOCX, with no
Word style behind it, is body text as far as either export is concerned, so it is
not bonded to the bullet under it — the reader gives it no semantic class to work
from. And because the Word export only constrains, its page breaks are Word's
decision: the same file can break differently at another margin, another font
substitution or another Word version, where the PDF is fixed once rendered.

### How wide an export actually is

A PDF has no pixels, so the honest units are the ones Chromium lays out in: CSS px at
96 per inch. Measured by reading the rectangle operators straight out of a PDF the
app's own `render.to_pdf` produced — it writes them at 0.75 pt per user unit, which
makes one user unit one CSS px — and the border pixels out of a `render.to_png` PNG:

| export | page / canvas | layout viewport | poster sheet | its content box |
|---|---|---|---|---|
| poster PDF | 612 × 792 pt = **816 × 1056 px** | **756 px** | **743 px** | 681 px |
| poster PNG | **1360 × 600** device px | **680 px** | **668 px** | 606 px |
| note PDF | 612 × 792 pt = **816 × 1056 px** | **695 px** | 683 px | 621 px |

The PDF page is **US Letter, not A4**: neither `@page` rule in the source declares a
`size`, so Edge falls back to its own default. The poster's `@page{margin:8mm}` leaves
756 × 996 px to print on and the note's `@page{margin:16mm}` leaves 695 × 935 px.
`render.to_png` gets no paper at all — it passes `--window-size` from the width
`cnlPosterTarget()` measured on screen, so the PNG's viewport is that 680 px.

**Neither export is 18 cm wide.** `cnlPosterTarget()` posts about 680 px and writes it
into the document as `.ai-poster-page{width:680px!important}`, but that declaration
never wins. `app.html` line 3043 carries

```css
@media (max-width: 760px){
  #aiPosterBackdrop .ai-poster-page{
    width:min(calc(100vw - 12px), 20cm) !important;
    max-width:20cm !important;
    min-width:0 !important;
  }
```

and `cnlPosterTarget()` wraps the exported page in exactly that ID, because the
poster's colours are custom properties declared on the backdrop. The ID-scoped rule
therefore outranks the export's class-scoped one at equal `!important`, and the sheet
comes out **12 px narrower than whatever viewport renders it** — a different viewport
in each format. So the same poster is laid out **75 px, 11 %, wider in the PDF than in
the PNG**, and line wrapping, where the two columns break and how much of a section
fits all differ between the two files the same pair of buttons produces. Evidence:
`D:\Cortex-build\pdf-width-probe.json`, from `pdf_width_probe.py`.

The one exception is the **Word document (.docx)** option: it is the app's own
DOCX builder, which hardcodes Averia Serif Libre, so a note saved as Word will not
reflect an Inter choice.

## Window and layout

The app opens **centred on the screen**, at 1440 × 940 where the display has
room for it, and everything you read sits in a centred column **1000 px** wide.
On a maximised or wider window the content stops stretching and the paper
background fills the two sides; on a narrower window the column simply fills what
there is.

The cap governs the home and subject screens. It does not govern the note: the
reading page sets its own width, the 710 px sheet described under *Reading view*,
and never reached 1400 px in the first place.

Narrowing the column leaves the app's own sizes too large for it — a 30 px title
reads larger over 960 px of content than it did over 1344 px — so the composition
is scaled by the same ratio the column was, **1000 / 1400 = 5 / 7**. Two classes
of size, and only two:

- **Layout geometry, scaled in full** — the column padding, the grid minimums that
  decide how many cards fit a row, and every gap, padding, margin, radius and
  min-height that was set against them. Scaling the grid minimums is what keeps the
  column count, five subject cards and four chapter cards across, instead of
  leaving three and four much wider ones in a narrower room.
- **Display type above 20 px, scaled in full**, so the hierarchy keeps its
  proportions: 32 → 23, 30 → 21, 26 → 19, 24 → 17.

Type at 20 px or below is deliberately left alone. It was sized for legibility and
for the steps between it, not against the column, and 5 / 7 of it lands in the low
teens where a card title and its own body copy come out the same size. The 20 px
boundary is what keeps that from happening: the Snapshots mode's breadcrumb stays
20 px and the snapshot names under it stay 16 px, and the subject card's 19 px name
still sits above the app's 17 px chapter name. Nothing is enlarged, so the smallest
sizes in the sheet are unchanged. The whole block is scoped to `min-width:901px`,
because that is where the app's own narrow-screen tuning stops — it drops the
padding again at 900 px, 700 px and 560 px and collapses both grids to a single
column, and an unscoped override would beat all three and leave a phone-width
window with desktop margins.

The window is sized against the monitor's *work area* — the screen minus the
taskbar — and is reduced to fit it rather than being allowed to hang off the
edge. This matters on a scaled display, where the window is larger in real pixels
than its nominal size suggests: at 150 % scaling a 940-logical-pixel-tall window
is 1410 physical pixels, which is taller than a 1440p screen's 1368-pixel work
area, so the title bar used to open above the top of the screen. On such a
display the window now opens **1440 × 848** — 2160 × 1272 physical — centred with
**48 physical pixels** of desktop visible above and below it and 200 either side,
rather than filling the work area edge to edge. The margin is reserved only where
the screen has room for it: on a display so small that 48 pixels either side would
leave less than the window's own 940 × 620 minimum, the reservation is dropped and
the window fills the work area as before, because a window smaller than its minimum
is one Windows simply grows back. Placement is computed
rather than left to Windows, so it does not depend on which monitor the mouse
cursor happens to be on at launch.

The header deliberately stays full width. Its reader toolbar is fixed to the
window rather than to the content, so narrowing the bar would strand the toolbar
at the edge, and a sticky bar that stops short of the window reads as broken.
Posters, the AI settings dialog and every other modal sit outside the capped
column and still cover the whole window.

## Hidden browser-only controls

Refresh Files, Select Folder Manually, Select Save Directory, Save Formatted
Copy, Save Standalone HTML, Create Folder and Upload New Document are hidden —
the desktop app owns `data\files`, so folder pickers and upload have nothing to
act on. Hidden with them are the two file inputs those buttons drive
(`#homeDocumentInput` and `#masterFolderInput`), the master-folder row and the help
text beside it, and `.chapter-meta`. Flashcards and Qbank put `.chapter-meta` back
on their own chapter cards, because there the line is the coverage count — how many
of a note's Heading 1s already have a deck or a quiz — rather than a repeat of the
heading count the reader already shows.

One line of that furniture is kept: `#formattedSaveStatus`, the count of notes the
library scan found, which stays because it still says something true. That is why
the help rule is written `.master-folder-help:not(#formattedSaveStatus)` rather than
plainly — the status line carries that class and has to survive its own hiding rule.

The reader's original one-click DOCX download is also hidden, replaced by
the ⋯ menu above (its Word option still calls the app's own DOCX builder, which
is the highest-fidelity path available). So is the reader's **Gemini** button,
described above; it is hidden rather than deleted from the DOM, because the app
re-queries it on every refresh of the AI panel. The AI note's save button sits
beside it and is *not* hidden — it is the **Save in My Notes** button above.

## Security notes

- `%LOCALAPPDATA%\ClinicalNotesDesktop\app-profile` and the in-app **library backup
  ZIP** both contain your AI API keys (Gemini/OpenAI/OpenRouter) in plaintext. Do not
  share, upload or commit either. The profile is kept out of `data\` for exactly that
  reason: if `data\` sits inside OneDrive then everything in it is uploaded, and
  OneDrive has no way to exclude a single subfolder.
- The local server listens on `127.0.0.1` only, on a random port, and refuses any
  path that escapes the data folder.
- Every write into `My Notes` or `AI Notes` re-derives the filename from a fixed
  safe set, so a name containing `..\` or a drive letter collapses into a harmless
  name instead of becoming a path. The folder boundary is checked again after
  resolution. Which of the two folders a request may write to is decided by the
  server from that fixed pair, never from a path in the request; anything else is
  refused.

## Known limitations

- **AI generation needs internet** and your own API keys — that is the app's own
  design. Everything else (reading, flashcards you already generated, snapshots,
  exports) works fully offline.
- Deleting an entire subject folder other than `My Notes` or `AI Notes` is not
  offered in the app; do it in Explorer.
- If the app is force-killed from Task Manager, a relaunch cleans up leftover
  WebView2 processes automatically; before that fix a relaunch could open blank.

## Rebuilding (developers)

```
build.bat            # or: python -m PyInstaller ClinicalNotesDesktop.spec --noconfirm
```

If this folder is inside OneDrive the build above fails part-way with
`PermissionError: [WinError 5] Access is denied`. Every item in a synced folder is
a reparse point, and PyInstaller clears `dist\` before writing by calling
`os.rmdir` on directories OneDrive still owns. Send the output somewhere
unsynced instead — OneDrive has no per-subfolder exclusion:

```
python -m PyInstaller ClinicalNotesDesktop.spec --noconfirm ^
  --distpath "D:\Cortex-build\dist" --workpath "D:\Cortex-build\build"
```

- Source lives in `src\cnl_desktop\`. `assets\app.html` is your HTML export plus
  six desktop edits, so replacing it with a newer export means re-applying all
  six rather than just the two AI hooks: `cnlAutoSaveFirstPoster` and
  `window.cnlOpenSavedPosterByRef` inside the AI block; `readerDocLabel`, a
  module-level record declared beside `currentSubject`, written by
  `renderDocumentBlob` and read back in `setAppView`'s reader branch, which is
  what lets the breadcrumb name the folder *and* the file — `getCurrentReaderDocument()`
  is still empty at the moment that branch runs; the poster's alternating
  section banding, moved off `#E8EFF8` and `var(--poster-neutral)` onto the
  literals `#EDF2F9` and `#F2EEF0`; the `.cnl-fsrs-*` CSS block beside the AI
  dialog's own, which styles elements only `cnlInstallFsrsPanel` creates and so has
  nothing in a fresh export to attach to; and the AI-note save flow — the bold plum
  `Emphasis` style in `cnlMainNoteStylesXml`, the **Save in My Notes** caption in
  three places (`#saveGeneratedAiDocxBtn`'s markup, its click handler's two
  transient states, and `cnlRefreshGeneratedAiSaveButton`), the Create-with-AI
  modal's copy, and the `'My Notes'` strings that decide where a generated note is
  filed and saved. The banding became a literal instead of a retint of the token
  because `--poster-neutral` was shared with the poster's even table rows. It no
  longer is — poster tables now wear the reading view's `#FFFFFF` / `#E7E6F0`
  banding, stated as literals in the injected sheet — but the section banding stays a
  literal all the same, because a token that any other rule still reads is exactly how
  the two came to be coupled. The FSRS block sits *before* the AI dialog's
  `max-width` media query on purpose: `.cnl-fsrs-row` and `.cnl-ai-setting-row` are
  both one class, so the collapse to a single column that query already writes has to
  come later in the sheet to win on source order. Substitutions (offline
  JSZip/fonts, icon) assert exact match counts, so an incompatible export fails the
  build loudly instead of silently reverting to CDNs.
- **`sherpa-onnx` must stay pinned at 1.13.8.** 2.x resolves the Kitten model
  through a separate `--kitten-lexicon` file, and the `kitten-micro-en-v0_8` archive
  does not contain one: synthesis returns zero samples and Listen fails with "the
  offline voice returned no audio". 1.13.8 is also what Clavis ships. The spec
  collects the whole package with `collect_all('sherpa_onnx')` because its
  `onnxruntime.dll` and `sherpa-onnx-c-api.dll` sit beside the extension and static
  analysis does not follow them into the bundle.
- Everything else that is desktop-only lives in three places, none of which edits
  the HTML on disk: `html_transform.py` (CSS policy, injected before `</head>`),
  `view_modes.py` (the reading-view spec, its table fixes and the font rules) and
  `save_js.py` (the save/rename/delete and view-picker JavaScript, spliced *inside*
  the app's own outer IIFE so it can reach `pendingDocuments`). The splice anchor is
  the app's `#aiCreateQuizBtn` binding — if a future export moves it, the build fails
  rather than shipping save buttons that cannot find the note they must write.
- The reading view's defaults live in `save_js.py` — `CNL_PREFS_DEFAULT`, one object
  covering the face, the six type scales and the five scheduler settings,
  validated on the way in by `cnlNormalisePrefs` and read by `cnlReadStoredPrefs` —
  and they are what every launch of the packaged app opens with, not merely a
  fallback for a missing key: `start_server` binds port 0, so the origin, and the
  localStorage holding `cnlPrefsV1` with it, is new on every launch. Editing that
  object changes what every user sees on open, and for the poster's three scales it is
  still the only way to move the type at all, nothing on screen offering them. For the
  reader's three it does something wider, because `cnlScaleLadder` builds each ladder
  as that default plus or minus the step: editing one re-centres its five rungs, and
  `_READER_SCALE_DEFAULTS` in `server.py` has to move with it or the client will offer
  values the post route refuses to store. `CNL_SCALE_STEP` couples the same way to
  `_READER_SCALE_STEPS`, and a step moved on one side alone is the worse half of that:
  the default still posts, so the menu looks alive while every other rung is dropped
  on the way in. There is no mode
  key in it and none is read; a record left over from an older build that carried
  one, and a font per mode, has those keys dropped by the server rather than
  migrated, because both slots always held the same value and that value is the
  default. The same route retires the poster's three scales a menu-era build wrote
  into the file, so they are not merged forward forever; the reader's three are
  accepted again, but only when the value posted is one of the five rungs.
  The two reader buttons removed at the user's request (`#aiToolsBtn` and
  `#saveGeneratedAiDocxBtn`) are hidden from `DESKTOP_UI_CSS` rather than deleted
  from the DOM, because the app re-queries both on every refresh of the AI panel
  and of the generated-note state; the consequence is that `cnlInstallAiNoteSave`'s
  override of `window.cnlSaveGeneratedAiNote` has no remaining trigger and is
  unreachable, kept only so the save can be re-attached to a future affordance.
- Three nodes on the home tab are *moves*, not copies, and all three happen in
  `save_js.py`'s `cnlInstallHomeLanding`. `#createWithAiHomeBtn`,
  `#aiSettingsHomeBtn` and the whole `.cnl-home-activity` log section are
  reparented out of `#homeScreen` and into `#cnlHomeLanding`, because the app
  binds its own click handlers to those nodes during its boot and a handler
  follows its node through a reparent — a clone would show a button that looks
  right and does nothing. `.cnl-home-activity` is queried *before* the landing is
  prepended, so it cannot match something the landing itself just created. The
  consequence for `html_transform.py` is the thing to watch: the per-state rules
  that hid those panels as *children* of `#homeScreen` stopped matching anything
  the moment they moved, and were replaced by descendant rules. A child selector
  that silently matches nothing is the failure mode here, not one that errors.
- The **☰ Contents** toggle is moved by `cnlMoveSidebarToggle` in `save_js.py`,
  which `append`s the app's own `#readerSidebarToggle` to the end of
  `.reader-header-actions`, so it is the last button in the strip; the ⋯ menu is
  inserted just before it. It is a move for the same reason as the three home-tab
  nodes: the app binds this button's click handler once at startup and afterwards
  only ever looks it up by id, and never re-parents it, so `appendChild` carries the
  handler across while a clone would leave a button that does nothing. The
  consequence is geometric rather than behavioural. It leaves `.top-left-nav`, so
  `.top-left-nav .icon-btn` (30 px) stops reaching it and `.app-header .icon-btn`
  (28 px, later in source order at the same specificity) does — and its new parent
  is `overflow-y:hidden` at exactly 28 px, so the app's own id rule would carry it
  in at 30 px and lose a pixel off each edge to the clip. `DESKTOP_UI_CSS`
  therefore restates the strip's own 28 px / 7 px geometry for it.
- The centred **Aa** is appended to `.app-header` and taken out of flow with
  `position:absolute`, which is what lets it sit in the middle without disturbing
  the header's grid — `.app-header` has one in-flow child, and `position:sticky`
  makes it a valid containing block. Its `top` is a length, not `50%`: the bar's
  36 px border box carries a 1 px bottom border, so centring in the 35 px padding
  box puts a 30 px button half a pixel above the `.top-left-nav` pair the app pins
  at `top:3px`. Its `z-index:100100` is chosen to sit between the two toolbar
  clusters' 100000 and 100200, where nothing else is — which is also why the
  sub-1000 px fallback exists, since that same value puts the button *above* the
  right-hand strip once the bar's centre falls inside it.
- The 1000 px column is a single rule in `DESKTOP_UI_CSS`, and the COLUMN SCALE
  block that scales the geometry and display type down by the same 5 / 7 is in the
  same sheet. The app's own "TRUE
  NARROW" block sets `max-width:100% !important` on `.app-shell`, `.screen-area`
  and `.screen`, which is what let the home and subject screens run edge to edge
  and quietly defeated the `max-width:1180px` the app declares for them twice;
  `transform_html` injects this stylesheet before `</head>`, so it is last in the
  cascade and an equal-specificity `!important` wins on source order. Only
  `.screen-area` is capped. `.app-shell` has to stay full-bleed or the sticky
  header stops short of the window, and capping the header itself would not move
  its reader toolbar, which is `position:fixed` to the viewport and would not
  follow a narrowed ancestor. The poster backdrop and every modal are siblings of
  `<main>`, outside the capped element entirely, so they still cover the window.
- `view_modes.py` keeps the Relaxed spec as supplied, byte for byte, so the numbers
  in that file can be diffed against what was actually asked for. It is never served
  as written. `_scope_to_view` adds the scope class mechanically rather than having
  it retyped there, which is what preserves that diff property, and two transforms
  run over the text first. `_fix_row_selectors` rewrites the spec's `*-child` row
  selectors as `*-of-type`, because `renderTable` appends a `<colgroup>` before the
  first row, so no `<tr>` is ever the table's first or last child and `nth-child`
  counts the colgroup as row one — which would invert the header-off banding as well
  as missing the header row entirely. `_apply_para_scale` turns every inter-block
  gap into a multiple of `--cnl-para-scale`, so the one token the type pass writes on
  `#paper` moves all of them together. Both assert the count of what they touched,
  so a future revision of the spec that reshapes those rules fails the build instead
  of passing through half-converted.
- Two properties of the spec are not visible from reading it. Its table colours are
  not what paints tables: the app's `applyFixedPalette` writes `background`, `color`
  and `border-color` onto every cell as inline `!important`, which beats any
  stylesheet rule however specific, so `save_js.py` writes the same values the same
  way, over the top, and takes the coat back off before each fresh one. The rules
  are kept because the rest of the table spec — widths, padding, margins, layout —
  has no inline competition and does apply from the sheet. And
  `data-cnl-has-header` is always `"true"`, because `cnlMarkTablesHeaderOn` stamps
  every table rather than guessing which first rows are headers, so the spec's
  header-*off* banding rules are inert by design; they are kept because the
  header-*on* rules are what still shade row one when the JavaScript palette throws
  and is rolled back.
- `TABLE_FIXES_CSS` is appended *after* the scoped spec rather than edited into it,
  so `RELAXED_SPEC` still diffs against what was supplied. It corrects two things
  the spec's own rules cannot achieve. The first is its "all table text" rule:
  scoped, `#paper table .doc-p` is (1,3,2), while the spec's own `.doc-p.boldside3`
  is (1,4,1) and matches the same paragraph, so a boldside line inside a cell
  renders at 10.5 pt rather than at the table's own size and "all table text" never
  reaches it. Naming `.doc-root` as well lifts the rule to (1,4,2), which outranks
  everything in the spec and everything the app has. The runs inside the paragraph
  need no rule of their own — the spec already gives them
  `font-size:inherit !important`, so they follow the corrected paragraph, and the
  plain inline `font-size` the app writes on them is beaten by `table *` because a
  stylesheet `!important` outranks a normal inline.
- The second is that the spec's spacing is not what was asked for. It says `6px 7px`
  for a cell, `0.75em` for the table margin and `9.5 pt` / `1.2` for the text, where
  the instruction was `6px`, `0.20em auto 0.15em` and `9 pt` / `1.25`, so the same
  block overrides all three. The cell override wins on source order **alone**, which
  the selectors conceal: `_scope_to_view` rewrites the spec's scope to this one as
  well, so the spec's `6px 7px` rule and the `6px` rule have character-for-character
  identical selectors, both `!important`, both (1,3,3). The later sheet wins, so
  reordering `TABLE_FIXES_CSS` before `RELAXED_SPEC` would silently bring `6px 7px`
  back — a regression of 1 px of horizontal padding and nothing else, which would
  not be visible on the page. The order of the two sheets is load-bearing in a way a
  glance cannot check. The text override is safer, because naming `.doc-root` puts it
  above the spec's own boldside rules on specificity before order, and the margin is
  the ordinary case: equal specificity and later in the served sheet, the mechanism
  the tight-pair rules use.
- The border declarations ride along in the same cell rule. This revision of the spec
  draws the inside grid itself, so they now restate what it already says; they are
  kept so that one rule decides a cell's whole box. The grid is `border-right` plus
  `border-bottom` per cell with the last column and last row reset, because the table
  keeps `border-collapse:separate` — that is what allows its 8 px radius and
  `overflow:hidden` — and in that model a full `border` on every cell doubles to
  2 px wherever two cells meet. The row reset uses `tr:last-of-type` for the same
  `<colgroup>` reason as above, and still resolves in exports, where re-parsing the
  serialised markup implies a single `<tbody>`. Nothing writes cell padding inline,
  since `applyFixedPalette` sets background, colour and border-colour only, so a
  stylesheet rule is enough here where the palette needs JavaScript.
- The page tint is the one surface change that is not in `view_modes.py` at all:
  `.paper{background:var(--cnl-sheet)!important}` in `html_transform.py`, ungated,
  with the near-white `--cnl-page` kept for the flashcard front, the quiz options and
  the modals.
- Every table's first row is a header, and nothing inspects the note to decide
  otherwise. `cnlMarkTablesHeaderOn` in `save_js.py` stamps
  `data-cnl-has-header="true"` on every table unconditionally, and the table colours
  are applied from JavaScript — `cnlApplyTablePalette` walks the rendered roots and
  calls `cnlPaintNoteTables` on each, rolling back through `cnlRestoreTablePalette`
  if one throws — rather than from a stylesheet, because `applyFixedPalette` writes
  the app's own palette onto every cell as inline `!important`, which no CSS rule can
  beat however specific. An earlier version derived the mark from the OOXML —
  `w:tblHeader` first, then a *rendered*-bold fallback, testing that every non-empty
  text node in row one computed to weight 600 or heavier — and both were removed on
  request. They had to guess, and guessing was the problem: Word's own header mark is
  missing from most of this library's tables, because the pituitary note bolds the
  row through a paragraph style instead, and the app shades row one of every table
  regardless, so waiting for Word to declare a header left those tables reading as
  broken. The attribute survives as a constant only because the supplied spec keys
  its header colours on it, and that stylesheet rule is what still shades row one if
  the JavaScript palette throws and is rolled back. Like the tight-pair tags it is
  written once per render, because nothing the pass reads can change without the note
  being rendered again.
- PDF and PNG export launch headless Edge with
  `--edge-skip-compat-layer-relaunch`. Without it, Edge's compat-layer relaunch
  hands the launch to the user's already-running browser and drops `--headless=new`
  and the output flag: the render then waits on a file that never appears and the
  export times out. Found on Edge 152 with the user's browser open; every headless
  verification harness in this project needs the same flag for the same reason.
- The conditional 12 px spacing is split across the same two files: the numbers live
  in `view_modes.py` (`TIGHT_PAIR_CSS`, driven by one `--cnl-tight-gap` property) and
  the pairing is decided in `save_js.py` (`cnlMarkTightPairs`, run from the
  `renderDocumentBlob` wrapper). It cannot be an adjacent-sibling selector, because
  the spec hides blank imported paragraphs with `display:none` and a hidden block is
  still a sibling. The blocks to step over are therefore
  `view_modes.BLANK_BLOCK_SELECTORS`, substituted into the JavaScript at build time
  and asserted against the spec so the two cannot drift. It is deliberately *not* a
  computed-`display` test: the app also hides real content with `.cnl-section-hidden`
  when a section is collapsed, and a collapsed heading must still pair with what
  follows it. Tags are written once per render, because nothing the pass reads can
  change without the note being rendered again.
- Both halves of every tight-pair rule carry `--cnl-para-scale`, and they have to
  move together. Scaling the gap alone would leave the subtraction taking an unscaled
  0.75 em off a scaled predecessor, a different total at every step; scaling the
  subtraction alone would pin these pairs at 12 px while everything around them grew.
  A tight class is keyed to the *predecessor's `padding-bottom`*, not to one
  particular pair, because that is the only thing the rule subtracts from
  `--cnl-tight-gap`. Levels sharing a `padding-bottom` therefore share a class:
  H1–H3 all sit on 0.75 em and use `cnl-tight-after-heading`, and H4 shares
  BoldSide 1's 0.55 em and `cnl-tight-after-bs1`. Same-level pairs are expressed as
  a `same` list in `CNL_TIGHT_PAIRS` and matched as *predecessor === successor*, so
  they cannot widen the cross-level rules. Only `cnl-tight-after-bs3` (0.40 em) is
  used by the same-level pairs alone, since BoldSide 3 never precedes anything else;
  `cnl-tight-after-bs2` (0.50 em) serves both a cross-level pair, BoldSide 2 into
  BoldSide 3, and BoldSide 2 under itself. The cross-level rules are listed first and
  `find` takes the first match, which is safe because no same-level pair satisfies a
  cross-level rule's `then` list.
- **PyInstaller wipes `dist\Clinical Notes Library` on every build.** Never keep
  your `data` folder inside `dist`; the shipped folder above is the safe place.
- Window placement (`window_geometry` in `__main__.py`) is computed rather than
  left to pywebview, for two reasons that are easy to miss. First, pywebview
  treats every `create_window` geometry argument as *logical* pixels and
  multiplies each by the monitor DPI scale when it sets the WinForms `Size`,
  `MinimumSize` and `Location` (`winforms.py:202-220`), so the intended
  1440 × 940 arrives as 2160 × 1410 physical at 150 % scaling — 42 px taller than
  a 1440p work area. Second, with no `x`/`y` pywebview falls back to WinForms
  `CenterScreen`, which centres on whichever monitor holds the *mouse cursor*, and
  centring an over-tall window puts its title bar off the top of the screen. The
  helper therefore decides everything in physical pixels against
  `SPI_GETWORKAREA` and divides back down, and passes an explicit `x`/`y` so the
  start position becomes `Manual`. `min_size` is clamped to the final size as well
  as to the screen, because a WinForms `MinimumSize` larger than `Size` grows the
  form back past the clamp.
- `_work_area` must call `SetProcessDPIAware()` itself before measuring.
  pywebview calls it too, but only at `winforms.py:820`, which runs inside
  `webview.start()` — *after* `create_window` — so a process that measured first
  would be handed virtualised metrics and compute against a screen size the window
  is never placed on. Setting the same awareness pywebview is about to set makes
  its later call a harmless no-op. This is also why verifying the arithmetic needs
  the same call: a DPI-*unaware* test process gets `GetDpiForWindow() == 96` and
  WinForms silently clamps the form to a virtualised screen, so it reports a
  different size from the one assigned and the test appears to fail for a reason
  that does not exist in the app.
- `hookspath` in the .spec must stay empty: pywebview ships its own PyInstaller
  hook, and a custom hookspath shadows it and breaks the bundle.
- Dev server without a window: `python -m cnl_desktop --server-only`.

## Consumer Cortex study navigation

Flashcards and Qbank are browsed the way Deep Dive browses notes: the subject
grid first, then the chapters inside one, then the Heading 1s inside a chapter.
`study_navigation.py` builds that tree in the page from the library records the
reader already has (`record.headings`, level 1) plus the saved decks and quizzes
from `/api/study-pack`, matching the two by folder, note stem and heading text
with the same fold the server uses, so a row is the row the reader would find.
A saved item whose note has been renamed or deleted still gets a chapter of its
own rather than disappearing. Nothing new is stored and no note is opened to
paint a level.

Each level carries the actions that were on the old dropdowns: review due cards
globally or in one subject, the FSRS settings, make cards for a single heading,
for a whole note or for a whole subject; on the Qbank side, solve a chapter's
saved questions shuffled, write a quiz for one heading, for a note or for a
subject, and generate a quiz from a topic with the configured provider. Chapter
cards report coverage (`8/8 headings with cards`) and heading rows report what
exists or name the gap (`No quiz yet - writes one from this heading`).

The supplied consumer INI-SS Neurology bank contains 213 questions, retains
source metadata, and merges with user quizzes without replacing them. Generated
practice questions are separate from supplied past-exam recall questions.
Quiz attempts still append to Performance.

Run `python tools/test_study_navigation.py` for bank, migration and progress checks
and `python tools/check_study_nav.py` for the navigation itself.
`build.bat` invokes `build.ps1`, which deploys the executable and runtime to
`%USERPROFILE%\OneDrive\Cortex Windows` and does not copy or remove `data`.

The desktop note viewer now uses the consumer Cortex reader style: locally bundled
Source Sans Pro body text (16px / 1.5), Averia heading bars (23px / 20px),
Noto Serif bold-side headings (18px / 16px), 14px tables, plum section accents,
and matching bullet geometry. Sections flow without surrounding boxes. Rules are scoped to the note page so the desktop
outline, study panels, annotations and snapshot styling retain their controls.
The first run adopts the consumer typography baseline; subsequent Aa font and
spacing choices are saved under the viewer version marker. FSRS settings remain intact.

Notes and snapshots now keep separate Aa preferences: each has its own font,
text size, line spacing and paragraph spacing. Existing shared choices seed the
snapshot preferences once; later changes remain independent and survive restarts.
Snapshot exports carry the selected snapshot face rather than the notes face.

The body-font pickers also offer Averia Sans Libre, Lato, Open Sans and Aptos;
Noto Serif is available in both viewers. Supplied Averia Sans Libre and Noto Serif
files are bundled with their licenses. Lato and Open Sans are bundled locally.
Aptos uses the existing Windows/Office font installation or Office font cache.
Font selection changes body text only; heading fonts remain fixed.

Notes and snapshots accept two-finger touchscreen pinch and touchpad pinch
(Ctrl+wheel events) with smooth zoom from 50% to 300%. One wheel notch is 5% of
the page on notes, notebooks and PDFs — a trackpad's smaller deltas add up to the
same notch — and the PDF's +/− buttons and Ctrl+/− keys step the same 5%.
Zoom values are kept per page kind: the note and its notebooks share one, and
snapshots and PDFs keep their own. Custom page zoom scales the page while
menus and tools retain their size. Native WebView2 pinch is also enabled for
hardware gestures that bypass DOM wheel/touch handlers. Run `node tools/test-view-zoom.cjs` for gesture regression checks.

Averia Serif Libre is also selectable for note body text, independently of snapshots.

Consumer typography ladders now match TypeSettings.kt exactly. Size changes are
additive quarter-points from -1.5pt to +1.5pt (13 rungs). Line values run from
16/16 through 32/16; notes default to 23/16 and snapshots to 22/16. Paragraph
values are 1000, 1300, 1600, 1900 and 2200, defaulting to 1600. Default body text
is 16px, with notes leading of 23px and snapshot leading of 22px. At default
paragraph spacing, paragraphs have 14px after and bullets 6px after.
Steppers use the consumer's point labels for size and signed rung positions for
spacing, 46px rows, 52px buttons, 9px corners and 35% opacity at ladder limits.
The first run migrates old percent-based spacing to these defaults while retaining
independent body font selections and scheduler settings.
Run `node tools/test-consumer-type.cjs` and `python tools/test_webview_pinch.py`
for the typography and native-pinch regression checks.


The notes and snapshot viewers now follow the current local Cortex Consumer 2
textbook presentation (native-overrides.css, TypeSettings.kt and PosterHtml.kt).
New preferences default to Lato in both viewers; existing font and Aa choices
remain saved. Notes use 12.25pt body text, Noto Serif side headings, flowing
unboxed sections and scrollable table boxes. Snapshot section boxes remain. Snapshots use a 12.25pt body,
23px Averia title, 20px Lato section headings, alternating blue/plum sections,
and tables one point smaller than body text. Snapshot leading is 1.5 at its
default Aa rung, and body/table sizes change together in quarter-point steps.
Desktop navigation, annotation and export controls remain available.

The notes reader now reads in one face. Its default is Averia Serif Libre, and
headings, body text, lists, bold-side lines and tables all follow the chosen Aa
face, so a page cannot come out half serif and half sans; formula glyphs keep
their symbol face. A preferences record written before this change falls back to
the new default once, then keeps whatever face is picked afterwards. Snapshots
keep their own default and font list.

Desktop navigation, study tools, drawing controls, menus, home cards and bottom
tabs now share the original Consumer PNG artwork in assets/icons/consumer.Icon controls use 36px hit areas, 24px artwork, 10px corners and 6px toolbar
gaps, with matching hover/focus/active states. Dynamic controls keep the same
artwork after reopening and preserve their labels, tooltips and disabled state.

Qbank explanations support an optional explanationDetail version-1 object with
notes-style headings, paragraphs, bullets, real comparison tables, alternative
option reasoning, takeaways and reference links. The renderer creates DOM text
nodes rather than accepting raw HTML. Old explanations still render normally.
Content rewrites retain originalExplanation and the unchanged question/options/
answer key. Authored batch progress is tracked separately from app code; original
Qbank JSON files are archived under data/backups before each applied batch.
