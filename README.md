# Clinical Notes Library — Windows desktop app

A portable Windows app built from `assets/app.html` (your Clinical Notes Library
export, plus the four desktop edits listed under *Rebuilding*). Double-click the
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
  26 × 23 px on the poster's toolbar and a 200 × 31 px row in the reader's menu.
  Their names survive as the tooltip and the accessible label: *Save as image
  (.png)* on the poster's button, *Snapshot (.png)* on the menu row, whose tooltip
  goes further and explains that picking a heading in the outline first narrows the
  note to that one section. Neither can report progress by rewriting its own label,
  which an icon-only button has none of, so a toast carries the result instead.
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

## Home tab: Deep Dive and Rapid Revision

The home tab opens on a choice between two ways of studying. Directly under the
two options sit **Create with AI** and **⚙ AI Settings**, then the
**Previously Read** and **Previously Reviewed** logs, then today's counters:

| Option | What it opens |
|---|---|
| **DEEP DIVE** | the library as before — long form notes, flashcards and quiz |
| **RAPID REVISION** | every poster you have saved, as concise notes |

- Once a mode is chosen the two options stay on screen as a compact switcher and
  a third button, **HOME**, joins them. It returns to the home screen above,
  which is the only place the AI controls and the logs appear — Deep Dive and
  Rapid Revision hide both so each has the window to itself. Rapid Revision's
  own ← arrow is not the same thing: it steps out of a poster, then a chapter,
  then a subject, and only then leaves the mode.
- **AI Settings** is thus one click away from either mode. That matters because
  the reader's own keys button was removed, so the home screen is the only way
  in to the API keys and the provider choice.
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
  decks and activity logs share that folder and the same suffix but are not
  listed as posters.

## The reader's top bar

Three groups, left to right:

- **Left** — ← Back and ⌂ Home, the app's own two, unchanged.
- **Centre** — the **Aa** reading-settings menu, centred on the bar itself rather
  than in the space left over between the other two groups.
- **Right** — the app's reader toolbar, now led by the **☰ Contents** toggle. That
  button used to sit at the far left next to Back and Home; it has moved to the
  right-hand end and opens the outline as a panel sliding in from the right, which
  is the side it appears on. Read aloud, Poster, Flashcards, Quiz and the ⋯ save
  menu follow it in the app's own order.

Below **1000 px** the centred **Aa** drops back to sit beside ⌂ Home instead. The
right-hand toolbar is a fixed ~464 px wide and anchored to the window edge, so as
the window narrows the middle of the bar eventually falls inside it, and a centred
button there would cover the ☰ toggle and take its clicks. The swap happens about
30 px before the two would actually touch, so there is always a visible gap.

## Reading view: Compact and Relaxed

The reader's **Aa** menu carries the layout choice — see *Type and spacing
controls* below for the menu as a whole. Two of its four groups are independent
choices:

| | |
|---|---|
| **Mode** | *Compact* is the app's own rendering on a 680 px (18 cm) page. This build changes only two things about it — the shared cell padding and the page colour, both described below. *Relaxed* is a calmer layout on a narrower 650 px page: 9.5 pt body at 1.55 line-height, larger headings, tighter paragraph spacing, three bullet indent levels. Both shrink with the window instead of overflowing it. |
| **Font** | *Averia Serif Libre* or *Inter*. Each mode keeps its own face and both start in Averia, so you can move Relaxed to Inter for a session without touching Compact. Relaxed tables always stay in Averia at 8.5 pt whichever face the body uses. |

The reader opens in **Relaxed with Averia Serif Libre** on a first run. Every
choice you make — mode, font, text size, line spacing and the three poster bars —
is written to `data\study-data\reader-prefs.json` and read back at launch, so what
you pick is next launch's default rather than a session-only setting. The app
serves itself on a fresh loopback port each time, which is why the durable copy is
a file: the browser storage the page also writes starts empty on every launch and
cannot carry a preference across. The menu stays open while you pick, so you can
compare both modes against the note in front of you; Escape or a click elsewhere
closes it.

Relaxed treats the first row of *every* table as the header, exactly as Compact
does: `#6F3D5D` behind white bold text, with the body rows keeping the app's own
white / `#E7E1E4` banding. Nothing inspects the note to decide otherwise. Word's
`w:tblHeader` mark is missing from most of this library's tables — the pituitary
note bolds the row through a paragraph style instead — and a rendered-bold test
that tried to guess which first rows were headers was removed on request, because
guessing is what left tables reading as broken next to Compact.

Relaxed also sizes and rules the tables. Every text element inside a table — the
cell itself, the paragraph in it, and each run imported from Word — renders at
**8.5 pt** in Averia Serif Libre, whatever size the surrounding note uses. Every
cell also draws a **1 px `#ADADAD`** inside border, so a table reads as a full grid
in the same colour as its outer frame rather than as unruled text, and the table
sits with **0.65 em** of margin above and below. Compact keeps the app's own 9.5 pt
table text and its borderless cells.

Cell padding is the one thing the two modes share. Every cell in **both** pads
**8 px top and bottom and 10 px left and right**, so switching mode changes a
table's colours, ruling and type but not the room its text sits in. Cells are
`border-box`, so that padding is taken out of the column's declared width rather
than added to it, and a table whose columns you have dragged to a saved width does
not grow when the mode changes. A table with no saved widths does grow, by 14 px per
column, but both modes cap a table at `max-width:100%` of the page, so the growth
stops at the margin and the columns give the room back instead of running off the
edge. This is one of only two deliberate changes to Compact's own rendering; the
page colour below is the other, and everything else about Compact is still exactly
the app's.

The page colour is not a mode choice. The sheet a note sits on is tinted
**#EDF2F9** in Compact and Relaxed alike, from `--cnl-sheet` in
`html_transform.py`, which carries no mode gate — switching mode does not
change it. That token was split out of a single `--cnl-page:#FCFCFC` that had
painted four surfaces at once; the flashcard front, the quiz options and the
modal dialogs keep the near-white value on `--cnl-page` of their own, because
the ask was for the note's page and not for every surface in the app. The tint
is **screen only**: `cnlNoteTarget()` in `save_js.py` forces `background:#fff`
on `html`, `body` and `.paper` for every note PDF and PNG, so a printed note
stays white whatever the sheet looks like on screen. Poster exports are
deliberately the opposite — `cnlPosterTarget()` sets `print-color-adjust:exact`,
so a poster's own tints, the section banding included, do carry into its PDF and
PNG.

Relaxed also tightens the gap under a heading. When a **BoldSide 1, 2 or 3**
paragraph directly follows an **H1**, an **H2** or a higher BoldSide, the space
between the two is a fixed **12 px** instead of the sum of both blocks' own
padding, so a heading and the bold line it introduces read as one unit. Two blocks
of the **same level** tighten the same way — H1 under H1, H2 under H2, H3 under
H3, H4 under H4, and each BoldSide level under itself — so a run of consecutive
bold lines no longer accumulates a full block of padding between every one of
them. In your library that is 471 places across 60 of the 117 notes, and almost
all of them are BoldSide 2 and BoldSide 3 runs; a heading directly repeated is
rare (two H1, six H2, one H3, no H4). Mixed-level heading pairs — an H1 followed
by an H2, say — are deliberately left alone and keep the spec's normal spacing, as
does every other neighbour. A table between the two breaks the pair. Blank
imported paragraphs are stepped over, so a heading with an empty line under it
still tightens the bold line below it. Compact is untouched.

## Type and spacing controls

Two sets, both stored in `data\study-data\reader-prefs.json` and both restored at
launch.

**Reader** — the **Aa** button in the reader's top bar, centred in the bar:

| | |
|---|---|
| **Mode** | *Compact* or *Relaxed*. The layout choice described above; it used to be a button of its own beside this one. |
| **Font** | *Averia Serif Libre* or *Inter*, remembered per mode. |
| **Text size** | 100 / 105 / 110 / 115 / 120 % of the note as authored. Tables are left alone. |
| **Line spacing** | the same five steps, applied to line height. |

Resting the pointer on the button shows all four current settings as a tooltip, so
the mode and font are readable without opening the menu.

100 % means *the note as authored* rather than a frozen snapshot: the pass keeps
each element's own inline declaration and puts it back, so a size the app wrote in
pt still follows whichever mode is underneath it.

**Poster** — three bars in the poster's own toolbar:

| | |
|---|---|
| **Text** | 8 pt to 14 pt in 0.25 pt steps, against the 10.5 pt the poster is designed at. The poster keeps its own hierarchy — the title stays larger than the body at every setting. |
| **Space** | 0.6× to 1.6× of every gap, margin and padding the sheet sets. Paragraph-level blocks gain room **above as well as below** as the bar rises; at 1× the poster is the design down to the pixel, and below 1× nothing is added rather than something subtracted. The sheet's own 30 px / 68 px margin is deliberately not scaled — growing it would shrink the area the content has to fit into, which is the opposite of what turning the text up is for. |
| **Line** | 0.9× to 1.6× of the designed line height: 1.15 for poster text, 1.3 for the page and anything that inherits from it. The ratios stay unitless, so a run inside a paragraph follows the size that paragraph ends up at. |

All three are written inline on the poster page, which is what carries them into
the PDF and the PNG.

## PDF and image exports

All four exports — the poster's **Save as PDF** and the icon-only image button
beside it, plus the ⋯ menu's **PDF (.pdf)** and its snapshot icon — are rendered
by a **headless Microsoft Edge** that ships with Windows, driven on a throwaway
temp page. That means exports match the screen exactly (same engine, same fonts),
need no internet and add no dependency. If Edge is ever missing the buttons say
so instead of producing a broken file.

PDF and PNG exports follow the mode and font you have selected — a Relaxed note
prints as Relaxed, a Compact note as Compact.

The one exception is the **Word document (.docx)** option: it is the app's own
DOCX builder, which hardcodes Averia Serif Libre, so a note saved as Word will not
reflect an Inter choice.

## Window and layout

The app opens **centred on the screen**, at 1440 × 940 where the display has
room for it, and everything you read sits in a centred column **1400 px** wide.
On a maximised or wider window the content stops stretching and the paper
background fills the two sides; on a narrower window the column simply fills what
there is.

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
act on. The reader's original one-click DOCX download is also hidden, replaced by
the ⋯ menu above (its Word option still calls the app's own DOCX builder, which
is the highest-fidelity path available).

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
  four desktop edits, so replacing it with a newer export means re-applying all
  four rather than just the two AI hooks: `cnlAutoSaveFirstPoster` and
  `window.cnlOpenSavedPosterByRef` inside the AI block; `readerDocLabel`, a
  module-level record declared beside `currentSubject`, written by
  `renderDocumentBlob` and read back in `setAppView`'s reader branch, which is
  what lets the breadcrumb name the folder *and* the file — `getCurrentReaderDocument()`
  is still empty at the moment that branch runs; and the poster's alternating
  section banding, moved off `#E8EFF8` and `var(--poster-neutral)` onto the
  literals `#EDF2F9` and `#F2EEF0`. The banding had to become a literal instead of
  a retint of the token because `--poster-neutral` is shared with the even table
  rows, which keep `#E7E1E4`. Substitutions (offline JSZip/fonts, icon) assert
  exact match counts, so an incompatible export fails the build loudly instead of
  silently reverting to CDNs.
- Everything else that is desktop-only lives in three places, none of which edits
  the HTML on disk: `html_transform.py` (CSS policy, injected before `</head>`),
  `view_modes.py` (the Compact/Relaxed and font stylesheets) and `save_js.py`
  (the save/rename/delete and view-picker JavaScript, spliced *inside* the app's
  own outer IIFE so it can reach `pendingDocuments`). The splice anchor is the
  app's `#aiCreateQuizBtn` binding — if a future export moves it, the build fails
  rather than shipping save buttons that cannot find the note they must write.
- The reading view's defaults live in `save_js.py` — `CNL_VIEW_DEFAULT_FONT` and
  the mode fallback in `cnlReadViewPrefs` — and they are what every launch of the
  packaged app opens with, not merely a fallback for a missing key: `start_server`
  binds port 0, so the origin, and the localStorage holding `cnlViewPrefsV1` with
  it, is new on every launch. Editing those two lines changes what every user sees
  on open. The two reader buttons removed at the user's request (`#aiToolsBtn` and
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
  which `prepend`s the app's own `#readerSidebarToggle` into
  `.reader-header-actions`. It is a move for the same reason as the three home-tab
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
- The 1400 px column is a single rule in `DESKTOP_UI_CSS`. The app's own "TRUE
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
- `view_modes.py` keeps the Relaxed spec as supplied and gates it on the mode class
  mechanically, so the numbers in that file can be diffed against what was actually
  asked for. Three things in it are deliberate deviations, all forced by the app's
  own markup: the page carries a real `width:min(100%,650px)` because the spec's
  `max-width` cannot narrow a page the app already pins to `min(100%,18cm)`; the row
  selectors are `*-of-type` rather than `*-child` because a `<colgroup>` is every
  table's first child; and the table colours are applied from JavaScript because
  `applyFixedPalette` stamps the app's palette onto every cell as inline
  `!important`, which no stylesheet can beat.
- `TABLE_FIXES_CSS` is appended *after* the scoped spec rather than edited into it,
  so `RELAXED_SPEC` still diffs against what was supplied — which is also why the
  count of deliberate deviations above stays at three. It corrects three things in
  the spec: two it asks for but does not achieve, and one it asks for and later
  instruction overruled. Its "all table text" rule is `#paper table *`,
  specificity (1,2,2), which the spec's own `.doc-p` and `.boldside*` rules outrank
  at (1,3,1) and (1,4,1), so table text never actually reached 8.5 pt; the fix
  restates it against `.doc-root table *` and `.doc-root table .doc-p`, which
  out-specify both. And its cell rules set a border *colour* on all four sides but
  never a width or style, so every cell computed to `0 / none` and no inside border
  rendered. The grid is drawn as `border-right` plus `border-bottom` per cell with
  the last column and last row reset, because the table keeps
  `border-collapse:separate` — that is what allows its 8 px radius and
  `overflow:hidden` — and in that model a full `border` on every cell doubles to
  2 px wherever two cells meet. The row reset uses `tr:last-of-type` for the same
  `<colgroup>` reason as above, and still resolves in exports, where re-parsing the
  serialised markup implies a single `<tbody>`. Third, the spec's `6px 7px` cell
  padding, `0.75em` table margin and `9.5 pt` / `1.2` table text were all overruled
  by later instruction: the same block now sets `padding:6px`,
  `margin:0.20em auto 0.15em` and `9 pt` / `1.25`. The cell override
  wins on source order **alone**, which the selectors conceal — `_scope_to_view`
  adds the mode class to the spec too, so its `6px 7px` rule and this one are
  character-for-character the same selector, both `!important`, both (1,3,3).
  Reordering the two blocks would silently bring `6px 7px` back while specificity
  appeared to be protecting the value — and since the two now differ by 1px of
  horizontal padding and nothing else, that regression would not show on the page.
  The text override is safer, because naming `.doc-root` puts it at (1,3,2) and
  (1,4,2) against the spec's (1,2,3), so it wins on specificity before order.
  The margin is the ordinary case: equal
  specificity and later in the served sheet, the mechanism the tight-pair rules use.
- `COMPACT_TABLE_CSS` is one of two places this build changes Compact's own
  rendering; the other is `.paper{background:var(--cnl-sheet)!important}` in
  `html_transform.py`, which carries no mode gate. This one exists because the
  8 px / 10 px cell padding was asked for in both modes, and it cannot be folded
  into a single ungated rule: `body.cnl-reading-view #paper
  .doc-root table td` is (1,2,3) while the scoped spec's cell rule is (1,3,3), so
  an ungated value would *lose* in Relaxed and take effect only in Compact. Gating
  each half on its own mode class puts both at (1,3,3). In Compact it outranks the
  app's `.doc-root table th, .doc-root table td{padding:3px !important}` at (0,1,3)
  — itself the rule that beat the app's own `3px 5px`, which is why Compact measured
  3 px on every side before this. Nothing writes cell padding inline, since
  `applyFixedPalette` sets background, colour and border-colour only, so a
  stylesheet rule is enough where the Relaxed palette needs JavaScript.
- Every table's first row is a header, and nothing inspects the note to decide
  otherwise. `cnlMarkTablesHeaderOn` in `save_js.py` stamps
  `data-cnl-has-header="true"` on every table unconditionally, and the Relaxed
  colours are applied from JavaScript (`cnlPaintRelaxedTables`) rather than from
  a stylesheet because `applyFixedPalette` writes the app's own palette onto
  every cell as inline `!important`, which no CSS rule can beat however
  specific. An earlier version derived the mark from the OOXML — `w:tblHeader`
  first, then a *rendered*-bold fallback, testing that every non-empty text node
  in row one computed to weight 600 or heavier — and both were removed on
  request. They had to guess, and guessing was the problem: Word's own header
  mark is missing from most of this library's tables, because the pituitary note
  bolds the row through a paragraph style instead, and Compact shades row one of
  every table regardless, so waiting for Word to declare a header left those
  tables reading as broken next to Compact. The attribute survives as a constant
  only because the supplied Relaxed spec keys its header colours on it, and that
  stylesheet rule is what still shades row one if the JavaScript palette throws
  and is rolled back. Like the tight-pair tags it is written once per render and
  is mode-independent, so in Compact the flag is simply inert.
- PDF and PNG export launch headless Edge with
  `--edge-skip-compat-layer-relaunch`. Without it, Edge's compat-layer relaunch
  hands the launch to the user's already-running browser and drops `--headless`
  and the output flag: the render then waits on a file that never appears and the
  export times out. Found on Edge 152 with the user's browser open; every headless
  verification harness in this project needs the same flag for the same reason.
- Relaxed's conditional 12 px spacing is split across the same two files: the
  numbers live in `view_modes.py` (`TIGHT_PAIR_CSS`, driven by one
  `--cnl-tight-gap` property) and the pairing is decided in `save_js.py`
  (`cnlMarkTightPairs`, run from the `renderDocumentBlob` wrapper). It cannot be
  an adjacent-sibling selector, because the spec hides blank imported paragraphs
  with `display:none` and a hidden block is still a sibling. The blocks to step
  over are therefore `view_modes.BLANK_BLOCK_SELECTORS`, substituted into the
  JavaScript at build time and asserted against the spec so the two cannot drift.
  It is deliberately *not* a computed-`display` test: the app also hides real
  content with `.cnl-section-hidden` when a section is collapsed, and a collapsed
  heading must still pair with what follows it. Since the test does not depend on
  the mode, tags are written once per render and are simply inert in Compact.
  A tight class is keyed to the *predecessor's `padding-bottom`*, not to one
  particular pair, because that is the only thing the rule subtracts from
  `--cnl-tight-gap`. Levels sharing a `padding-bottom` therefore share a class:
  H1–H3 all sit on 0.75 em and use `cnl-tight-after-heading`, and H4 shares
  BoldSide 1's 0.55 em and `cnl-tight-after-bs1`. Same-level pairs are expressed
  as a `same` list in `CNL_TIGHT_PAIRS` and matched as *predecessor === successor*,
  so they cannot widen the cross-level rules; only `cnl-tight-after-bs3` (0.40 em)
  was added for them, since BoldSide 3 never precedes anything else. The cross-level
  rules are listed first and `find` takes the first match, which is safe because no
  same-level pair satisfies a cross-level rule's `then` list.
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
