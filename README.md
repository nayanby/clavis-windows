# Clinical Notes Library — Windows desktop app

A portable Windows app built from `assets/app.html` (your Clinical Notes Library
export, plus the five desktop edits listed under *Rebuilding*). Double-click the
exe; it scans the `data\files` folder on every launch and re-reads every `.docx`
when you open it.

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
    │   └── AI Notes\          the one folder the app writes to
    ├── study-data\            generated: AI posters, flashcards, reading progress
    ├── exports\               generated: backup ZIPs, formatted DOCX, standalone HTML
    ├── trash\                 generated: notes you deleted in the app (recoverable)
    └── app-profile\           generated: WebView2 profile + localStorage (AI keys, settings)
```

- **Adding notes:** drop `.docx` files into `data\files\<Subject>\` (subfolder name
  becomes the subject). Leading digits/underscores in filenames are stripped for
  display (`09_Cardiomyopathy.docx` → “Cardiomyopathy”). Word lock files (`~$…`)
  are ignored.
- **Rescan:** on every launch — close and reopen the app to pick up added,
  renamed or deleted files.
- **Exports:** the in-app export buttons (library backup ZIP, formatted DOCX)
  save into `data\exports` (Save dialog opens there with the filename prefilled).
- **Reset everything:** delete `data\app-profile` (loses saved AI keys, quiz
  settings and flashcard index — notes and study-data are untouched).
- **Diagnostics:** `data\app-profile\cnl-desktop.log`.

## What the app can change

`data\files` is read-only **except for the `AI Notes` subfolder**. Your own
subject folders are managed in Explorer, never by the app.

| Where | What you can do |
|---|---|
| `AI Notes` folder card | delete every note in it (moves them to `data\trash`; the folder itself stays) |
| `AI Notes` note cards | rename (renames the real `.docx`) or delete (moves it to `data\trash`) |
| any note, reader view | ⋯ menu → the snapshot icon (PNG), **Word document (.docx)** or **PDF (.pdf)** into `data\exports` |
| AI poster | **Save as PDF**, then an icon-only button that saves a PNG, into `data\exports` |

- Rename/delete buttons appear **only on `AI Notes` cards**, and only while the
  pointer is over the card or one of them holds keyboard focus. Cards in other
  subjects show no controls at all.
- Both PNG exports are **icon-only** — a small picture glyph with no words on it,
  26 × 23 px on the poster's toolbar and a 31 px row in the reader's menu. The row
  is 8 px of padding around a 15 px icon, against the 31.6 px the labelled rows
  beside it make, so dropping the label does not move the menu's height; it is as
  wide as the menu, which starts at 202 px inside its own 5 px of padding and grows
  with the longest label in it. Their names survive as the tooltip and the
  accessible label: *Save as image (.png)* on the poster's button, *Snapshot
  (.png)* on the menu row, whose tooltip goes further and explains that picking a
  heading in the outline first narrows the note to that one section. Neither can
  report progress by rewriting its own label, which an icon-only button has none
  of, so a toast carries the result instead.
- The reader's top bar no longer shows the **Gemini** button or the AI note's
  **Save DOCX** button. API keys and the provider choice are still set from the
  home screen's AI settings panel; an AI-generated note now lives only in the
  current session and is not written to disk.
- Deletes go to `data\trash` with a timestamp prefix
  (`20260910-001530__My Note.docx`) so two notes with the same name both survive.
  Restore by moving the file back in Explorer. Nothing is ever permanently
  deleted, and the Recycle Bin is not involved.
- A saved note that would collide with an existing name becomes `Name (2).docx`
  rather than overwriting anything.

## Home tab: Deep Dive, Rapid Revision and Performance

The home tab opens on *How do you want to study?* and a choice between three ways
of studying. Directly under the three options sit **Create with AI**,
**⚙ AI Settings** and **Flashcard Settings**, then the **Previously Read** and
**Previously Reviewed** logs, then today's counters:

| Option | What it opens |
|---|---|
| **DEEP DIVE** | the library as before — long form notes, flashcards and quiz |
| **RAPID REVISION** | every poster you have saved, as concise notes |
| **PERFORMANCE** | a report on your quizzes and flashcards — see *Performance* below |

- Once a mode is chosen the three options stay on screen as a compact switcher, four
  columns across, and a fourth button, **HOME**, joins them. It returns to the home
  screen above, which is the only place the AI controls, the two logs and today's
  counters appear — every mode hides all of them, along with the question and the
  switcher's own subtitles, so each has the window to itself. Rapid Revision's own ←
  arrow is not the same thing: it steps out of a poster, then a chapter, then a
  subject, and only then leaves the mode.
- **AI Settings** is therefore two clicks away from any mode — **HOME**, then the
  button — and never more than two. That matters because the reader's own keys
  button was removed, so the home screen is the only way in to the API keys and the
  provider choice.
- Two colour families, and only two: **Deep Dive is blue and Rapid Revision is red**,
  so a card says which half of the library it belongs to before its label has been
  read. The chooser on the landing is washed the same way, and the colour then
  carries into everything that mode opens. **HOME stays white** — it is the way out
  of both, and tinting it would make three families where two were asked for. Both
  washes are the app's own palette colours thinned against white rather than new
  hexes, so they follow `--cnl-mist` and `--cnl-coral` if those are ever retuned:
  20 % at rest and 34 % on hover or on the pill that marks where you are, which is
  the step the app already takes between a card and its highlight. PERFORMANCE
  carries neither wash: the two rules name Deep Dive's and Rapid Revision's own
  surfaces, and nothing in the report is one of them.
- **Flashcard Settings** is the one button of the three that is built rather than
  moved. The app has no home-screen flashcard button to reparent, and its own gear
  sits inside the AI drawer where only flashcard mode can reach it, which is where
  the scheduler's five settings were stranded. See *Flashcard settings* below.
- **Read today** and **Reviewed today** count headings, because that is the
  granularity the activity log records: a heading read at all today, and a
  heading reviewed today by poster, quiz or flashcards.
- Deep Dive keeps exactly one line from the app's original home action row —
  `Loaded 117 DOCX notes from the files folder.` — which reports what the
  library scan found. Every button in that row has either moved to the home
  screen above or is a hidden browser-only control.
- Rapid Revision lists subject folders, then the chapter inside each (the note
  the posters came from), then that chapter's posters in the order their
  headings appear in the note. A whole-document poster has no heading and lists
  first, as the chapter's overview. Picking a poster opens its note and shows
  the poster exactly as it was saved.
- A folder only appears once a poster exists in it; subjects and chapters with
  no saved posters stay out of the tree while still counting towards the two
  counters above.
- The first poster generated for a section saves itself. A regenerated one does
  not: the copy on disk stays until you press **Save**, so an accidental
  regeneration cannot replace a poster you liked.
- Posters live in `data\study-data\<subject>\<note>\*.poster.json`. Flashcard
  decks, quiz results and activity logs share that folder and that same suffix,
  and are told apart by the scope in their filename; none of the three is listed
  as a poster.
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
  *Last read* line, Poster, Flashcards, Quiz, a ▣ that appears only when the open
  heading has a saved poster, the ⋯ save menu, and the **☰ Contents** toggle last.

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
Relaxed spec to every note, and the **Aa** menu no longer offers a mode. What is
left of that menu is a face and three scales — see *Type and spacing controls*
below. `.cnl-view-relaxed` survives in the stylesheet as the scope every rule keys
off, but it is now always on and no longer means *as opposed to Compact*.

| | |
|---|---|
| **Font** | *Averia Serif Libre* or *Inter*, one choice remembered for the reader, which opens in Averia. Tables stay in Averia at 9 pt whichever face the body uses. |
| **Page** | 650 px of text inside a 710 px sheet — `width:min(calc(100% - 60px),710px)` with `max-width:710px` — so the note shrinks with the window instead of overflowing it. |
| **Type** | 10 pt body at 1.55 line-height, larger headings, tighter paragraph spacing, three bullet indent levels. |

Every choice you make — font, text size, line spacing, paragraph spacing and the
three poster bars — is written to `data\study-data\reader-prefs.json` and read back
at launch, so what you pick is next launch's default rather than a session-only
setting. The app serves itself on a fresh loopback port each time, which is why the
durable copy is a file: the browser storage the page also writes starts empty on
every launch and cannot carry a preference across. The menu stays open while you
pick, so you can compare settings against the note in front of you; Escape or a
click elsewhere closes it.

The first row of *every* table is treated as the header: `#6F3D5D` behind white bold
text, with the body rows keeping the app's own white / `#E7E1E4` banding. Nothing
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
the edge. A table's margin is also the one spacing the **Paragraph spacing** control
deliberately does not reach: that control rewrites `.doc-block` padding, and a table
is not one.

The page colour is not a setting. The sheet a note sits on is tinted **#EDF2F9**,
from `--cnl-sheet` in `html_transform.py`. That token was split out of a single
`--cnl-page:#FCFCFC` that had painted four surfaces at once; the flashcard front,
the quiz options and the modal dialogs keep the near-white value on `--cnl-page` of
their own, because the ask was for the note's page and not for every surface in the
app. The tint is **screen only**: `cnlNoteTarget()` in `save_js.py` forces
`background:#fff` on `html`, `body` and `.paper` for every note PDF and PNG, so a
printed note stays white whatever the sheet looks like on screen. Poster exports are
deliberately the opposite — `cnlPosterTarget()` sets `print-color-adjust:exact`,
so a poster's own tints, the section banding included, do carry into its PDF and
PNG.

The gap under a heading is tightened. When a **BoldSide 1, 2 or 3** paragraph
directly follows an **H1**, an **H2** or a higher BoldSide, the space between the
two is a fixed **12 px** instead of the sum of both blocks' own padding, so a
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

The 12 px is `calc(12px * var(--cnl-para-scale,1))`, and so is the predecessor
padding each rule subtracts from it, which means **Paragraph spacing** moves these
gaps as well. Both halves have to scale together: scaling the gap alone would
subtract an unscaled 0.75 em from a scaled predecessor, a different total at every
step, and scaling the subtraction alone would pin these pairs at 12 px while
everything around them grew. They are the commonest spacing in the library —
boldside runs outnumber repeated headings by hundreds to single digits — so a
paragraph-spacing control that skipped them would look as though it did nothing.

## Type and spacing controls

Two menus, one system. Both are an **Aa** button that opens a list of groups, both
write to `data\study-data\reader-prefs.json`, and both are restored at launch. The
poster's three controls used to be range sliders speaking a point size from 8 to 14
and two unitless ratios; they now speak the same percentages the reader has always
spoken, so a number means the same thing on a poster as it does in a note.

Two ladders, shared by both menus:

| | |
|---|---|
| **Text** | 99 / 100 / 101 / 102 / 103 / 104 / 105 %. One percent steps, deliberately narrow and deliberately asymmetric — five up, one down — because text size is the one setting worth a small nudge to fit one more line on the screen. |
| **Spacing** | 70 / 80 / 90 / 95 / 100 / 105 / 110 / 115 / 120 %. The coarser 5 % run line height is perceived in, plus the 70 and 80 the reader was missing, which is where a dense note starts to fit without the type having to shrink for it. |

**Reader** — the **Aa** button centred on the reader's top bar, four groups:

| | |
|---|---|
| **Font** | *Averia Serif Libre* or *Inter*. One choice for the reader, not one per mode. |
| **Text size** | the text ladder, applied to the note's own sizes. |
| **Line spacing** | the spacing ladder, applied to line height. |
| **Paragraph spacing** | the spacing ladder, applied to the gap *between* blocks. |

Resting the pointer on the button shows all four as a tooltip —
`Averia Serif Libre · text 102%, lines 95%, paragraphs 70%` — so the settings are
readable without opening the menu. The menu stays open while you pick.

100 % means *the note as authored* rather than a frozen snapshot: the pass keeps
each element's own inline declaration and puts it back, so a size the app wrote in
pt still follows whatever is underneath it. Tables are skipped whole — the ask was
for the text, not the tables — which is why no setting on this menu can disturb the
9 pt above.

**Paragraph spacing** moves inter-block air and nothing else. It rewrites the
spec's own `.doc-block` padding into `calc(Nem * var(--cnl-para-scale,1))`, six
rules above and nine below, and the build asserts those two counts so that a future
revision of the spec which reshapes them fails rather than passing through
half-converted. It does not reach a heading's own pill padding, a list's indent, a
table's cell padding or a table's margin.

**Poster** — the **Aa** button in the poster's own toolbar, three groups on the
same two ladders:

| | |
|---|---|
| **Text size** | the text ladder, as a percentage of the 10.5 pt the poster is designed at. The poster keeps its own hierarchy — the title stays larger than the body at every setting. |
| **Spacing** | the spacing ladder, against the design, in which 100 % is the sheet as drawn. |
| **Line spacing** | the spacing ladder, applied to line height. |

All three are written inline on the poster page, as `--cnl-poster-text`,
`--cnl-poster-space` and `--cnl-poster-line`, which is what carries them into the
PDF and the PNG. At 100 % the token is 1, so a poster at 100 % is the design down
to the pixel.

Poster **Spacing** is scoped exactly like the reader's: below 100 % only the
inter-block air closes up, above it only that air opens. It scales nine margins and
two gaps, and deliberately pins everything that would change the sheet's geometry
rather than its air — box padding, table cell padding, list indents, the gaps that
separate the section cards, and the header and footer chrome. The sheet's own
30 px / 68 px margin is pinned for the reason it always was: growing it would
shrink the area the content has to fit into, which is the opposite of what turning
the text up is for.

A record written by an older build is converted rather than discarded.
`cnlPosterPercent` turns an old point size or ratio back into a percentage against
the same 10.5 pt design, and `cnlSnapScale` lands the result on the nearest rung of
the new ladder, so a value that was legal under an older build's wider text ladder
survives instead of being thrown away. Nothing on the new ladders reaches below 70
and nothing on the old ones reached above 14, so one threshold tells the two units
apart and the conversion is exact rather than a guess at what you had meant.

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
rather than snapped to the nearest rung — unlike the three scale controls, where a
percentage no menu offers is still a percentage, whereas a retention the scheduler
was never asked about moves every deck's gaps in a way no menu item would have
predicted.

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

## PDF and image exports

All four exports — the poster's **Save as PDF** and the icon-only image button
beside it, plus the ⋯ menu's **PDF (.pdf)** and its snapshot icon — are rendered
by a **headless Microsoft Edge** that ships with Windows, driven on a throwaway
temp page. That means exports match the screen exactly (same engine, same fonts),
need no internet and add no dependency. If Edge is ever missing the buttons say
so instead of producing a broken file.

PDF and PNG exports follow the font and the three scales you have selected, because
they are rendered from the page you are looking at.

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
boundary is what keeps that from happening: the Rapid Revision breadcrumb stays
20 px and the poster names under it stay 16 px, and the subject card's 19 px name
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
text beside it, and `.chapter-meta`.

One line of that furniture is kept: `#formattedSaveStatus`, the count of notes the
library scan found, which stays because it still says something true. That is why
the help rule is written `.master-folder-help:not(#formattedSaveStatus)` rather than
plainly — the status line carries that class and has to survive its own hiding rule.

The reader's original one-click DOCX download is also hidden, replaced by
the ⋯ menu above (its Word option still calls the app's own DOCX builder, which
is the highest-fidelity path available). So are the reader's **Gemini** and AI-note
**Save DOCX** buttons, described above; both are hidden rather than deleted from the
DOM, because the app re-queries them on every refresh of the AI panel and of the
generated-note state.

## Security notes

- `data\app-profile` and the in-app **library backup ZIP** both contain your AI
  API keys (Gemini/OpenAI/OpenRouter) in plaintext. Do not share, upload or
  commit either.
- The local server listens on `127.0.0.1` only, on a random port, and refuses any
  path that escapes the data folder.
- Every write into `AI Notes` re-derives the filename from a fixed safe set, so a
  name containing `..\` or a drive letter collapses into a harmless name instead
  of becoming a path. The folder boundary is checked again after resolution.

## Known limitations

- **AI generation needs internet** and your own API keys — that is the app's own
  design. Everything else (reading, flashcards you already generated, posters,
  exports) works fully offline.
- Deleting an entire subject folder other than `AI Notes` is not offered in the
  app; do it in Explorer.
- If the app is force-killed from Task Manager, a relaunch cleans up leftover
  WebView2 processes automatically; before that fix a relaunch could open blank.

## Rebuilding (developers)

```
build.bat            # or: python -m PyInstaller ClinicalNotesDesktop.spec --noconfirm
```

- Source lives in `src\cnl_desktop\`. `assets\app.html` is your HTML export plus
  five desktop edits, so replacing it with a newer export means re-applying all
  five rather than just the two AI hooks: `cnlAutoSaveFirstPoster` and
  `window.cnlOpenSavedPosterByRef` inside the AI block; `readerDocLabel`, a
  module-level record declared beside `currentSubject`, written by
  `renderDocumentBlob` and read back in `setAppView`'s reader branch, which is
  what lets the breadcrumb name the folder *and* the file — `getCurrentReaderDocument()`
  is still empty at the moment that branch runs; the poster's alternating
  section banding, moved off `#E8EFF8` and `var(--poster-neutral)` onto the
  literals `#EDF2F9` and `#F2EEF0`; and the `.cnl-fsrs-*` CSS block beside the AI
  dialog's own, which styles elements only `cnlInstallFsrsPanel` creates and so has
  nothing in a fresh export to attach to. The banding had to become a literal instead
  of a retint of the token because `--poster-neutral` is shared with the even table
  rows, which keep `#E7E1E4`. The FSRS block sits *before* the AI dialog's
  `max-width` media query on purpose: `.cnl-fsrs-row` and `.cnl-ai-setting-row` are
  both one class, so the collapse to a single column that query already writes has to
  come later in the sheet to win on source order. Substitutions (offline
  JSZip/fonts, icon) assert exact match counts, so an incompatible export fails the
  build loudly instead of silently reverting to CDNs.
- Everything else that is desktop-only lives in three places, none of which edits
  the HTML on disk: `html_transform.py` (CSS policy, injected before `</head>`),
  `view_modes.py` (the reading-view spec, its table fixes and the font rules) and
  `save_js.py` (the save/rename/delete and view-picker JavaScript, spliced *inside*
  the app's own outer IIFE so it can reach `pendingDocuments`). The splice anchor is
  the app's `#aiCreateQuizBtn` binding — if a future export moves it, the build fails
  rather than shipping save buttons that cannot find the note they must write.
- The reading view's defaults live in `save_js.py` — `CNL_PREFS_DEFAULT`, one object
  covering the face, the three reader scales, the three poster scales and the five
  scheduler settings, validated on the way in by `cnlNormalisePrefs` and read by
  `cnlReadStoredPrefs` — and they are what every launch of the packaged app opens
  with, not merely a fallback for a missing key: `start_server` binds port 0, so the
  origin, and the localStorage holding `cnlPrefsV1` with it, is new on every launch.
  Editing that object changes what every user sees on open. There is no mode key in
  it and none is read; a record left over from an older build that carried one, and
  a font per mode, has those keys dropped by the server rather than migrated,
  because both slots always held the same value and that value is the default. The
  two reader buttons removed at the user's request (`#aiToolsBtn` and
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
  gap into a multiple of `--cnl-para-scale` so the paragraph-spacing control can
  move it. Both assert the count of what they touched, so a future revision of the
  spec that reshapes those rules fails the build instead of passing through
  half-converted.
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
