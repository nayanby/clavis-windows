"""Desktop-only save features, injected at build time by html_transform.

This module holds a JavaScript payload as a string. It is spliced into the app's
outer IIFE rather than added as a separate script tag, because saving an
AI-generated note needs the in-memory DOCX blob the app already holds, which is
not exposed on window.

Everything else works from the DOM and the local server, so a future HTML export
that renames a private variable degrades one feature instead of breaking the page.

Adds three things: AI notes save into data/files/AI Notes; the poster's Print
button becomes Save as PDF beside an icon-only image button; each note's download
button becomes a menu of an icon-only snapshot, Word and PDF. PDF and PNG are
rendered server-side by headless Edge, so exports match the screen and need
neither internet nor a new dependency.
"""

from __future__ import annotations

import json

from .view_modes import BLANK_BLOCK_SELECTORS


def _fill(js: str, placeholder: str, value: str) -> str:
    parts = js.split(placeholder)
    if len(parts) != 2:
        raise ValueError(
            f"{placeholder} must appear exactly once in SAVE_JS, "
            f"found {len(parts) - 1} times"
        )
    return parts[0] + value + parts[1]


SAVE_JS = r"""
(() => {
'use strict';

const CNL_AI_SUBJECT = 'AI Notes';
const cnl$ = (sel, root) => (root || document).querySelector(sel);
const cnl$$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

/* Both image exports are icon-only. There is no picture glyph in the block of
   geometric shapes the rest of the chrome draws from - the neighbours there read as
   a grid, a dotted placeholder or a shaded half, not a photograph - so this is an
   inline SVG rather than a character. currentColor is what lets one mark serve the
   poster toolbar's white button and the reader's menu row without a second copy. */
const CNL_IMAGE_ICON = '<svg viewBox="0 0 16 16" aria-hidden="true" focusable="false">'
  + '<rect x="1.6" y="2.6" width="12.8" height="10.8" rx="1.6"'
  + ' fill="none" stroke="currentColor" stroke-width="1.3"/>'
  + '<circle cx="5.4" cy="6" r="1.15" fill="currentColor"/>'
  + '<path d="M3 12.5L6.2 8.6 8.3 10.8 10.5 7.8 13 12.5z" fill="currentColor"/>'
  + '</svg>';

let cnlToastTimer = null;

function cnlToast(message) {
  let box = cnl$('#cnlSaveToast');
  if (!box) {
    box = document.createElement('div');
    box.id = 'cnlSaveToast';
    document.body.appendChild(box);
  }
  box.textContent = message;
  box.classList.add('cnl-on');
  clearTimeout(cnlToastTimer);
  cnlToastTimer = setTimeout(() => box.classList.remove('cnl-on'), 5200);
}

async function cnlPostJson(url, payload) {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload)
  });
  let data = null;
  try { data = await res.json(); } catch (_) { data = null; }
  if (!res.ok) {
    throw new Error((data && data.error) || ('Request failed (' + res.status + ').'));
  }
  return data || {};
}

function cnlBlobToBase64(blob) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(',')[1] || '');
    reader.onerror = () => reject(new Error('Could not read the generated note.'));
    reader.readAsDataURL(blob);
  });
}

function cnlDownloadBlob(blob, name) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 4000);
}

function cnlSafeName(text, fallback) {
  const clean = String(text || '').trim()
    .replace(/[<>:"/\\|?*]+/g, ' ')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 90);
  return clean || fallback;
}

/* ---------- standalone page for the headless renderer ---------- */

function cnlPageStyles() {
  return cnl$$('style').map(s => s.textContent).join('\n');
}

function cnlStandaloneHtml(innerHtml, extraCss) {
  // Absolute URLs: the renderer opens this page from a temp file, so a relative
  // /vendor path would not resolve and the export would lose its fonts. Both
  // families ship because the export must honour whichever one is selected.
  const vendor = location.origin + '/vendor/';
  const fonts = ['averia-serif-libre.css', 'inter.css']
    .map(name => '<link rel="stylesheet" href="' + vendor + name + '">')
    .join('');

  // The exported page is a brand-new document, so it carries none of the classes
  // the live page has. cnlPageStyles already copies the view stylesheet across, but
  // every rule in it is keyed off these body classes - without them the stylesheet
  // matches nothing and the export falls back to the app's own unstyled rendering.
  const bodyClass = 'cnl-reading-view cnl-view-relaxed cnl-font-'
    + (cnlPrefs.font || 'averia');

  return '<!doctype html><html><head><meta charset="utf-8">'
    + fonts
    + '<style>' + cnlPageStyles() + '</style>'
    + '<style>' + (extraCss || '') + '</style>'
    // The app's own @media print block hides everything but the poster backdrop,
    // and --print-to-pdf renders with print media. This later, equal-specificity
    // rule keeps the exported page fully visible on paper.
    + '<style>@media print{body,body *{visibility:visible!important}}</style>'
    + '</head><body class="' + bodyClass + '">' + innerHtml + '</body></html>';
}

async function cnlExport(innerHtml, extraCss, baseName, format, width, height) {
  const res = await fetch('/api/export', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      html: cnlStandaloneHtml(innerHtml, extraCss),
      format: format,
      width: width,
      height: height,
      scale: 2
    })
  });
  if (!res.ok) {
    let message = 'Could not create that file.';
    try { message = (await res.json()).error || message; } catch (_) {}
    throw new Error(message);
  }
  cnlDownloadBlob(await res.blob(), baseName + (format === 'pdf' ? '.pdf' : '.png'));
}

async function cnlRunWithButton(btn, idleLabel, busyLabel, work) {
  btn.disabled = true;
  btn.textContent = busyLabel;
  try {
    await work();
    btn.textContent = 'Saved \u2713';
    setTimeout(() => { btn.textContent = idleLabel; }, 1800);
  } catch (err) {
    console.error(err);
    alert(err && err.message ? err.message : String(err));
    btn.textContent = idleLabel;
  } finally {
    btn.disabled = false;
  }
}

/* ---------- poster: Save as PDF / Save as image ---------- */

function cnlPosterTarget() {
  const page = cnl$('#aiPosterPage');
  if (!page || !page.innerHTML.trim()) {
    throw new Error('Open a poster first.');
  }
  const width = Math.max(320, Math.ceil(page.getBoundingClientRect().width));
  const height = Math.max(200, Math.ceil(page.scrollHeight));
  const extraCss = 'html,body{margin:0!important;padding:0!important;background:#fff!important}'
    + '#aiPosterBackdrop.cnl-export-static{position:static!important;display:block!important;'
    + 'width:auto!important;height:auto!important;min-height:0!important;overflow:visible!important;'
    + 'background:#fff!important}'
    + '.ai-poster-page{box-shadow:none!important;border-radius:0!important;margin:0!important;'
    + 'width:' + width + 'px!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}'
    + '@page{margin:8mm}';
  // The poster's colours are custom properties declared on .ai-poster-backdrop and
  // its layout rules are keyed off #aiPosterBackdrop, so the page must travel
  // inside a stand-in backdrop or every var() resolves to nothing.
  return {
    html: '<div id="aiPosterBackdrop" class="ai-poster-backdrop cnl-export-static">'
      + page.outerHTML + '</div>',
    extraCss: extraCss,
    width: width,
    height: height
  };
}

function cnlPosterName() {
  const heading = cnl$('#aiPosterPage h1, #aiPosterPage h2, #aiPosterPage .ai-poster-title');
  return cnlSafeName(heading && heading.textContent, 'Poster ' + new Date().toISOString().slice(0, 10));
}

function cnlInstallPosterButtons() {
  const toolbar = cnl$('.ai-poster-toolbar-inner');
  if (!toolbar || cnl$('#cnlPosterPdfBtn')) return;

  // The app binds window.print() to this earlier in its own script. Removing the
  // element is what actually takes the print option away.
  const printBtn = cnl$('#aiPosterPrint');
  if (printBtn) printBtn.remove();

  const pdf = document.createElement('button');
  pdf.id = 'cnlPosterPdfBtn';
  pdf.type = 'button';
  pdf.className = 'ai-poster-tool-btn primary';
  pdf.textContent = 'Save as PDF';

  const png = document.createElement('button');
  png.id = 'cnlPosterPngBtn';
  png.type = 'button';
  png.className = 'ai-poster-tool-btn cnl-icon-btn';
  png.innerHTML = CNL_IMAGE_ICON;
  png.title = 'Save as image (.png)';
  png.setAttribute('aria-label', 'Save as image (.png)');

  pdf.addEventListener('click', () => cnlRunWithButton(pdf, 'Save as PDF', 'Making PDF\u2026', async () => {
    const t = cnlPosterTarget();
    await cnlExport(t.html, t.extraCss, cnlPosterName(), 'pdf', t.width, t.height);
  }));

  // Not cnlRunWithButton: that reports by overwriting the button's own label, which
  // an icon-only button has none of, and its restore would leave the text behind in
  // place of the SVG for good. The toast carries the result instead.
  png.addEventListener('click', () => cnlRunToastExport(png, 'Image saved.', async () => {
    const t = cnlPosterTarget();
    await cnlExport(t.html, t.extraCss, cnlPosterName(), 'png', t.width, t.height);
  }));

  toolbar.appendChild(pdf);
  toolbar.appendChild(png);
}

/* ---------- poster: text size, spacing and line spacing ---------- */

function cnlApplyPosterType() {
  const page = cnl$('#aiPosterPage');
  if (!page) return;
  // Inline rather than on a sheet, because cnlPosterTarget() exports
  // page.outerHTML: an inline custom property is what carries the chosen size into
  // the PDF and the PNG. The same write is also what makes the preview live.
  //
  // The three tokens are unitless ratios in which 1 is the design, and the three
  // preferences are now percentages of that same design, so each is a straight
  // division. 100 lands on exactly 1 and every calc() in the poster sheet collapses
  // back to the number it was written as.
  page.style.setProperty('--cnl-poster-text', String(cnlPrefs.posterText / 100));
  page.style.setProperty('--cnl-poster-space', String(cnlPrefs.posterSpace / 100));
  page.style.setProperty('--cnl-poster-line', String(cnlPrefs.posterLine / 100));
}

/* ---------- the reader's More menu: Snapshot / Word / PDF ---------- */

function cnlNoteTarget() {
  const paper = cnl$('#paper');
  const root = cnl$('#paper .doc-root') || paper;
  if (!root || !root.innerHTML.trim()) {
    throw new Error('Open a note first.');
  }
  const width = Math.max(320, Math.ceil(root.getBoundingClientRect().width));
  const height = Math.max(200, Math.ceil(root.scrollHeight));
  // --cnl-para-scale is stated again here rather than copied off the live #paper,
  // because the wrapper below is a fresh element and carries no inline style. Every
  // gap between blocks in the view stylesheet reads its multiplier from it, so
  // without this an exported note would fall back to the stylesheet's default of 1.
  const extraCss = 'html,body{margin:0!important;padding:0!important;background:#fff!important;'
    + '--cnl-para-scale:' + cnlTypeFactor(cnlPrefs.paraScale) + '}'
    + '.paper{box-shadow:none!important;margin:0!important;padding:0!important;'
    + 'background:#fff!important;width:auto!important;max-width:none!important}'
    + '.doc-root{width:auto!important;max-width:none!important}'
    + '@page{margin:16mm}';

  // Every rule in the view stylesheet is keyed off #paper, but the app styles the
  // page through the .paper CLASS and contains no #paper selector at all. So a
  // wrapper carrying only the id gives the stylesheet something to match while
  // adding not one declaration of its own. Skipped when root already is #paper, or
  // the id doubles.
  //
  // A clone, not the live root, because the drag handles are affordances for the
  // screen and have no business in a PDF or a PNG. The widths and picture order
  // the user dragged are inline styles and DOM order, so those travel on their own.
  const clean = root.cloneNode(true);
  cnl$$('.cnl-col-grip,.cnl-img-grip', clean).forEach(el => el.remove());
  cnl$$('.cnl-dragging,.cnl-drop-target,.cnl-drop-end,.cnl-active', clean).forEach(el => {
    el.classList.remove('cnl-dragging', 'cnl-drop-target', 'cnl-drop-end', 'cnl-active');
  });

  const html = (root === paper) ? clean.outerHTML : '<div id="paper">' + clean.outerHTML + '</div>';
  return { html: html, extraCss: extraCss, width: width, height: height };
}

function cnlNoteName() {
  const label = cnl$('#filename');
  return cnlSafeName(label && label.textContent, 'Note').replace(/\.docx$/i, '');
}

/* The name a snapshot is filed under. Two sections of one note would otherwise land
   in Downloads as the same filename twice, so the H1 the page is narrowed to goes
   into it. The app does the narrowing: picking any heading in the outline shows only
   the H1 section containing it (applyH1SectionView) and marks every other top-level
   block .cnl-section-hidden, which is what this reads - no heading index passed
   across from the app's own scope, and no second copy of its section arithmetic.

   Null when nothing is hidden, meaning the whole note is on screen and there is no
   one section to name the file after. */
function cnlSectionHeading() {
  const root = cnl$('#paper .doc-root') || cnl$('#paper');
  if (!root) return null;

  const blocks = cnl$$(':scope > *', root);
  const shown = blocks.filter(el => !el.classList.contains('cnl-section-hidden'));
  if (!shown.length || shown.length === blocks.length) return null;

  for (const block of shown) {
    const head = block.matches('.doc-p.h1') ? block : block.querySelector('.doc-p.h1');
    if (head) return head;
  }
  return null;
}

function cnlSnapshotName() {
  const base = cnlNoteName();
  const head = cnlSectionHeading();
  if (!head) return base;

  // The collapse/expand control is a child of the heading, so its +/- would end up
  // in the filename. Same strip extractHeadingOutline does before reading the text.
  const clone = head.cloneNode(true);
  cnl$$('.cnl-heading-toggle', clone).forEach(el => el.remove());
  const text = head.dataset.headingText || clone.textContent.trim();
  return cnlSafeName(base + ' - ' + text, base);
}

/* An export that reports through the toast rather than through the button's own
   label. cnlRunWithButton swaps in "Making…" and then "Saved", which an icon button
   cannot hold: in the reader's bar it would shove the outline toggle sideways for as
   long as the confirmation was up, and on the poster it would overwrite the SVG and
   never give it back. Every icon-only export goes through here. */
async function cnlRunToastExport(btn, done, work) {
  btn.disabled = true;
  try {
    await work();
    cnlToast(done);
  } catch (err) {
    console.error(err);
    alert(err && err.message ? err.message : String(err));
  } finally {
    btn.disabled = false;
  }
}

const CNL_MORE_GLYPH = '\u22EF';

function cnlInstallMoreMenu() {
  const original = cnl$('#saveCurrentFormattedBtn');
  if (!original || cnl$('#cnlMoreBtn')) return;

  const btn = document.createElement('button');
  btn.id = 'cnlMoreBtn';
  btn.type = 'button';
  btn.className = 'icon-btn reader-only';
  btn.title = 'Snapshot, Word and PDF';
  btn.setAttribute('aria-label', 'More options for this note');
  btn.setAttribute('aria-haspopup', 'true');
  btn.setAttribute('aria-expanded', 'false');
  btn.textContent = CNL_MORE_GLYPH;

  const menu = document.createElement('div');
  menu.id = 'cnlMoreMenu';
  menu.className = 'cnl-save-menu';
  menu.hidden = true;
  menu.setAttribute('role', 'menu');

  const pngOpt = document.createElement('button');
  pngOpt.type = 'button';
  pngOpt.className = 'cnl-icon-item';
  pngOpt.innerHTML = CNL_IMAGE_ICON;
  // With no visible label the title is the only thing on screen that says what this
  // does, and aria-label is what an assistive tech reads - a title on a button is not
  // reliably exposed as its accessible name.
  pngOpt.setAttribute('aria-label', 'Snapshot (.png)');
  pngOpt.title = 'Save what is on screen as an image. Pick a heading in the outline'
    + ' first to narrow the note to that one section.';

  const wordOpt = document.createElement('button');
  wordOpt.type = 'button';
  wordOpt.textContent = 'Word document (.docx)';

  const pdfOpt = document.createElement('button');
  pdfOpt.type = 'button';
  pdfOpt.textContent = 'PDF (.pdf)';

  menu.append(pngOpt, wordOpt, pdfOpt);
  document.body.append(menu);

  const close = () => { menu.hidden = true; btn.setAttribute('aria-expanded', 'false'); };

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const willOpen = menu.hidden;
    if (willOpen) cnlCloseOtherMenus(menu, btn);
    menu.hidden = !willOpen;
    btn.setAttribute('aria-expanded', String(willOpen));
    if (willOpen) {
      // Fixed positioning from the button's own rect keeps the toolbar's flex
      // layout untouched, which a wrapping element would disturb.
      const r = btn.getBoundingClientRect();
      menu.style.top = (r.bottom + 6) + 'px';
      // Parked at the left edge to be measured: a fixed box shrink-wraps to the
      // space available from wherever it last sat, so reading its width at a stale
      // position would measure the clamp rather than the menu.
      menu.style.left = '8px';
      const width = menu.offsetWidth || 220;
      // Hung off the button's right edge rather than its left or its centre: this
      // button sits at the far right of the bar, so anything wider than the space
      // to its left would be clamped back over the outline toggle beside it.
      menu.style.left = Math.max(8, Math.min(
        r.right - width, window.innerWidth - width - 8)) + 'px';
    }
  });

  document.addEventListener('click', close);
  menu.addEventListener('click', e => e.stopPropagation());
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });

  // cnlNoteTarget clones the live root and measures the live root, so the blocks the
  // app has marked .cnl-section-hidden are display:none in both: the image is the
  // section on screen and not the whole note, with no extra slicing here.
  pngOpt.addEventListener('click', () => {
    close();
    cnlRunToastExport(btn, 'Snapshot saved.', async () => {
      const t = cnlNoteTarget();
      await cnlExport(t.html, t.extraCss, cnlSnapshotName(), 'png', t.width, t.height);
    });
  });

  // The app's own DOCX builder is already wired to this button and produces the
  // highest-fidelity Word file available, so delegate instead of rebuilding it.
  // CSS hides the original, but a hidden element still dispatches click().
  wordOpt.addEventListener('click', () => { close(); original.click(); });

  pdfOpt.addEventListener('click', () => {
    close();
    cnlRunToastExport(btn, 'PDF saved.', async () => {
      const t = cnlNoteTarget();
      await cnlExport(t.html, t.extraCss, cnlNoteName(), 'pdf', t.width, t.height);
    });
  });

  original.after(btn);
}

/* ---------- AI-generated notes save into data\files\AI Notes ---------- */

function cnlInstallAiNoteSave() {
  // The app's own button handler resolves window.cnlSaveGeneratedAiNote when it
  // is clicked, not when it is bound, so replacing it here redirects the save.
  // The app's version needs the File System Access API, which WebView2 lacks.
  if (typeof pendingDocuments === 'undefined') return;

  window.cnlSaveGeneratedAiNote = async function () {
    const key = (typeof activePendingKey !== 'undefined') ? activePendingKey : null;
    const record = key ? pendingDocuments.find(x => x.pendingKey === key) : null;
    if (!record || !record.generatedByAi) {
      throw new Error('Open an AI-generated note first.');
    }
    const blob = record.file instanceof Blob ? record.file : record.blob;
    if (!(blob instanceof Blob)) {
      throw new Error('The generated DOCX is no longer available in this session.');
    }

    const base64 = await cnlBlobToBase64(blob);
    const res = await cnlPostJson('/api/ai-note', {
      op: 'save',
      name: record.fileName || record.displayName || 'AI Note',
      base64: base64
    });

    record.aiDocxSavedAt = new Date().toISOString();
    const btn = cnl$('#saveGeneratedAiDocxBtn');
    if (btn) btn.title = 'Saved into data\\files\\AI Notes\\' + res.name;
    cnlToast('Saved to data\\files\\AI Notes\\' + res.name
      + '\nIt joins your library the next time you open the app.');
    return record;
  };
}

/* ---------- rename and delete, for the AI Notes folder only ---------- */

async function cnlAiNoteList() {
  const res = await fetch('/api/library', { cache: 'no-store' });
  const data = await res.json();
  return (data.documents || []).filter(d => d.subject === CNL_AI_SUBJECT);
}

function cnlFail(err) {
  console.error(err);
  alert(err && err.message ? err.message : String(err));
}

function cnlManageChapterCard(card, doc) {
  if (card.dataset.cnlManaged) return;
  card.dataset.cnlManaged = '1';
  card.classList.add('cnl-managed');

  // Capture phase on the card, so stopping propagation here means the app's own
  // handlers on the buttons - which only edit an in-memory array - never run.
  card.addEventListener('click', async e => {
    const isEdit = e.target.closest('.chapter-edit');
    const isDelete = e.target.closest('.chapter-delete');
    if (!isEdit && !isDelete) return;
    e.stopPropagation();
    e.preventDefault();

    try {
      if (isEdit) {
        const next = prompt('Rename this AI note\n\nThe file in data\\files\\AI Notes is renamed.',
          doc.displayName || '');
        if (next == null) return;
        const clean = String(next).trim();
        if (!clean) return;

        const res = await cnlPostJson('/api/ai-note', {
          op: 'rename', name: doc.fileName, newName: clean
        });
        doc.fileName = res.name;
        doc.displayName = res.name.replace(/\.docx$/i, '');
        const label = card.querySelector('.chapter-name');
        if (label) label.textContent = doc.displayName;
        cnlToast('Renamed to ' + res.name);
      } else {
        const ok = confirm('Move \u201c' + (doc.displayName || doc.fileName)
          + '\u201d to the trash folder?\n\nThe file is moved to data\\trash, '
          + 'so you can restore it from Explorer.');
        if (!ok) return;

        await cnlPostJson('/api/ai-note', { op: 'delete', name: doc.fileName });
        card.remove();
        // Trashing the last note empties the subject. Tested outright rather than
        // through cnlDropEmptySubjects, whose "is the library loaded" gate cannot be
        // answered once the folder just cleared was the only one. The subject card
        // needs no removal here: the next renderHomeScreen rebuilds the grid, and by
        // then the name is gone from the list it builds from.
        cnlForgetPendingNote(doc);
        if (cnlSubjectIsEmpty(CNL_AI_SUBJECT)) cnlForgetSubject(CNL_AI_SUBJECT);
        cnlToast('Moved to data\\trash. Restore it from Explorer if that was a mistake.');
      }
    } catch (err) {
      cnlFail(err);
    }
  }, true);
}

function cnlManageSubjectCard(card) {
  if (card.dataset.cnlManaged) return;
  card.dataset.cnlManaged = '1';
  card.classList.add('cnl-managed');

  // Renaming this folder would move the target that generated notes are saved
  // into, so only delete is offered here.
  const edit = card.querySelector('.subject-edit');
  if (edit) edit.remove();

  card.addEventListener('click', async e => {
    if (!e.target.closest('.subject-delete')) return;
    e.stopPropagation();
    e.preventDefault();

    const ok = confirm('Move every note in \u201cAI Notes\u201d to the trash folder?\n\n'
      + 'The files go to data\\trash and can be restored from Explorer. '
      + 'The folder itself stays.');
    if (!ok) return;

    try {
      const res = await cnlPostJson('/api/ai-note', { op: 'delete-folder' });
      card.remove();
      // Without these two the name stays in clinicalNotesFolders and the next
      // renderHomeScreen puts the card straight back - empty, and with a delete
      // button that can now only answer "already empty".
      cnlForgetPendingSubject(CNL_AI_SUBJECT);
      cnlForgetSubject(CNL_AI_SUBJECT);
      cnlToast(res.deleted
        ? 'Moved ' + res.deleted + ' note(s) to data\\trash.'
        : 'The AI Notes folder was already empty.');
    } catch (err) {
      cnlFail(err);
    }
  }, true);
}

/* ---------- empty entries ---------- */

// A subject with nothing behind it is a dead end: opening it leads to a screen whose
// only advice is to upload a DOCX, which this app has no way to do. Nor can it be
// cleared by hand, because only AI Notes is deletable - so once the last note in it
// is trashed the card sits there for good, answering "already empty" every time.
// The card goes and the stored name goes with it. Nothing is removed from disk: an
// empty folder under data\files belongs to the user, and the scanner never reports
// one as a subject in the first place.

function cnlSubjectIsEmpty(name) {
  try {
    return docsForSubject(name).length === 0;
  } catch (_) {
    return false;
  }
}

function cnlForgetSubject(name) {
  // Read through the app's own getters so this cannot drift from how it stores the
  // list. It has a setter for the order but not for the names.
  let saved;
  try {
    saved = getSavedFolders();
  } catch (_) {
    return;
  }
  if (!saved.some(x => x === name)) return;

  localStorage.setItem('clinicalNotesFolders', JSON.stringify(saved.filter(x => x !== name)));
  try {
    setFolderOrder(getFolderOrder().filter(x => x !== name));
  } catch (_) {}
}

// The scan that filled pendingDocuments ran before the delete, so the record for a
// note now sitting in data\trash is still in it and keeps the subject counting a
// chapter that no longer exists. The app's own deleteFolder splices the same array.
function cnlForgetPendingNote(doc) {
  const path = String((doc && doc.path) || '');
  const name = String((doc && doc.fileName) || '');
  for (let i = pendingDocuments.length - 1; i >= 0; i -= 1) {
    const p = pendingDocuments[i];
    // A note generated this session has no serverRelativePath yet, so the filename
    // is the fallback - scoped to AI Notes, the only folder these handlers reach.
    const hit = (path && p.serverRelativePath === path)
      || (name && p.fileName === name && p.folderName === CNL_AI_SUBJECT);
    if (hit) pendingDocuments.splice(i, 1);
  }
}

function cnlForgetPendingSubject(subject) {
  for (let i = pendingDocuments.length - 1; i >= 0; i -= 1) {
    if (pendingDocuments[i].folderName === subject) pendingDocuments.splice(i, 1);
  }
}

function cnlDropEmptySubjects() {
  // Only once there is something to judge by. The home tab is rendered once during
  // boot, before the library scan lands, and at that moment every saved name has no
  // documents behind it.
  let loaded;
  try {
    loaded = allCurrentDocuments().length > 0;
  } catch (_) {
    return;
  }
  if (!loaded) return;

  cnl$$('#subjectGrid .subject-card').forEach(card => {
    const label = card.querySelector('.subject-name');
    const name = label ? String(label.textContent).trim() : '';
    if (!name || !cnlSubjectIsEmpty(name)) return;
    card.remove();
    cnlForgetSubject(name);
  });
}

/* ---------- settings: reading view, reader type, poster type ---------- */

const CNL_PREFS_KEY = 'cnlPrefsV1';
const CNL_VIEW_FONTS = { averia: 'Averia Serif Libre', inter: 'Inter' };
const CNL_VIEW_FONT_ORDER = ['averia', 'inter'];
// Two ladders, one per kind of control, and each shared by the reader and the poster
// so the six scales cannot drift apart.
//
// Text size steps 1% at a time, stopping 5% above the design and 1% below it. The
// asymmetry is the point: the direction anyone travels is up, and going down is only
// ever a small nudge to fit one more line on the screen.
//
// The spacing ladders keep the coarser 5% run they always had - line height is
// perceived in bands rather than in single percent - and gain the 70 and 80 the
// reader was missing, which is where a dense note starts to fit without the type
// having to shrink for it.
const CNL_TEXT_STEPS = [99, 100, 101, 102, 103, 104, 105];
const CNL_SPACE_STEPS = [70, 80, 90, 95, 100, 105, 110, 115, 120];

/* ---------- flashcard scheduler ---------- */

// The app keeps eight scheduler settings and reads five of them. The three it does
// not - enabled, learningMinutes and rescheduleOnChange - are written into its own
// record and then never looked at: FSRS runs whether the toggle says ON or not, and
// a lapse always uses relearningMinutes. They are left out here rather than offered
// as controls that change nothing, and the app fills them back in from its own
// defaults when it merges this record over them.
const CNL_FSRS_DEFAULT = {
  desiredRetention: 0.92,
  newCardsPerDay: 30,
  maxIntervalDays: 365,
  relearningMinutes: 10,
  maxReviewsPerDay: 9999
};

// One list per setting, and the same five lists the server clamps against. A value
// outside its list is dropped rather than snapped to the nearest, unlike the three
// scale controls above: a percentage the menu does not offer is still a percentage,
// whereas a retention the scheduler was never asked about moves every deck's gaps
// in a way no menu item would have predicted.
const CNL_FSRS_CHOICES = {
  desiredRetention: [0.9, 0.91, 0.92],
  newCardsPerDay: [20, 30, 40],
  maxIntervalDays: [90, 180, 365],
  relearningMinutes: [5, 10, 20, 30],
  maxReviewsPerDay: [100, 200, 500, 9999]
};

// The key the app's own scheduler reads on every call. Writing it is the whole
// interface: its getter and setter sit inside its closure, out of reach from here.
const CNL_FSRS_STORAGE = 'cnlFlashcardFsrsSettings';

// What a launch opens in before /api/prefs answers. The server binds an ephemeral
// loopback port, so localStorage - and anything stored in it - starts empty every
// time, which is exactly why the durable copy lives in a file instead.
const CNL_PREFS_DEFAULT = {
  font: 'averia',
  textScale: 100,
  lineScale: 100,
  paraScale: 100,
  // The poster speaks the same percentage of its own design that the reader does,
  // so all three of these are 100 rather than a point size and two ratios.
  posterText: 100,
  posterSpace: 100,
  posterLine: 100,
  // A copy, not the object itself: a normalised record is handed around freely and
  // one in-place edit to it would otherwise rewrite the fallback below.
  fsrs: { ...CNL_FSRS_DEFAULT }
};

// A hand-edited record could ask for 107%, which no menu item offers and which
// would therefore leave the picker with nothing ticked. Snapping to the nearest
// step keeps the menu honest without discarding the user's intent. Which ladder to
// snap against belongs to the caller, because text and spacing no longer share one -
// and a value that was legal under an older build's wider text ladder lands on the
// nearest rung of the new one rather than being thrown away.
function cnlSnapScale(value, steps, fallback) {
  const n = Number(value);
  if (!Number.isFinite(n)) return fallback;
  return steps.reduce(
    (best, step) => (Math.abs(step - n) < Math.abs(best - n) ? step : best),
    fallback);
}

// The point size the poster was designed at. It survives only as the divisor that
// turns an old record's posterText back into a percentage; the poster's scales are
// percentages now and the stylesheet tokens are ratios of that same design.
const CNL_POSTER_DESIGNED_PT = 10.5;

// A record written before the poster joined this system stored a point size for text
// and a unitless ratio for each of the two spacings: 10.5 and 1 where this build
// wants 100. Nothing on the new ladders reaches below 70 and nothing on the old ones
// reached above 14, so one threshold tells the two units apart and the conversion is
// exact rather than a guess at what the user had meant.
function cnlPosterPercent(value, designedAt) {
  const n = Number(value);
  if (!Number.isFinite(n)) return NaN;
  return n < 50 ? (n / designedAt) * 100 : n;
}

function cnlNormaliseFsrs(raw) {
  const src = (raw && typeof raw === 'object') ? raw : {};
  const out = {};
  Object.keys(CNL_FSRS_CHOICES).forEach(key => {
    const wanted = Number(src[key]);
    const known = CNL_FSRS_CHOICES[key];
    out[key] = known.indexOf(wanted) >= 0 ? wanted : CNL_FSRS_DEFAULT[key];
  });
  return out;
}

function cnlNormalisePrefs(raw) {
  // Every value is validated against the known sets. A record written by an older
  // build - which carried a mode and a font per mode - or edited by hand, must not
  // leave the page with a face it has no rule for. The old keys are not read: both
  // slots always held the same value, and that value is the default.
  const src = (raw && typeof raw === 'object') ? raw : {};
  return {
    font: CNL_VIEW_FONTS[src.font] ? src.font : CNL_PREFS_DEFAULT.font,
    textScale: cnlSnapScale(src.textScale, CNL_TEXT_STEPS, CNL_PREFS_DEFAULT.textScale),
    lineScale: cnlSnapScale(src.lineScale, CNL_SPACE_STEPS, CNL_PREFS_DEFAULT.lineScale),
    paraScale: cnlSnapScale(src.paraScale, CNL_SPACE_STEPS, CNL_PREFS_DEFAULT.paraScale),
    posterText: cnlSnapScale(cnlPosterPercent(src.posterText, CNL_POSTER_DESIGNED_PT),
      CNL_TEXT_STEPS, CNL_PREFS_DEFAULT.posterText),
    posterSpace: cnlSnapScale(cnlPosterPercent(src.posterSpace, 1),
      CNL_SPACE_STEPS, CNL_PREFS_DEFAULT.posterSpace),
    posterLine: cnlSnapScale(cnlPosterPercent(src.posterLine, 1),
      CNL_SPACE_STEPS, CNL_PREFS_DEFAULT.posterLine),
    fsrs: cnlNormaliseFsrs(src.fsrs)
  };
}

function cnlReadStoredPrefs() {
  let raw = {};
  try { raw = JSON.parse(localStorage.getItem(CNL_PREFS_KEY) || '{}'); } catch (_) { raw = {}; }
  return cnlNormalisePrefs(raw);
}

let cnlPrefs = cnlReadStoredPrefs();
let cnlPrefsTimer = null;
let cnlPrefsWarned = false;

// Each picker registers the closure that repaints its own tick marks, because
// those live inside the installer that built the menu and are not reachable from
// here by name.
const cnlPickerPainters = [];

function cnlRepaintPickers() {
  cnlPickerPainters.forEach(paint => { try { paint(); } catch (_) {} });
}

function cnlApplyPrefs() {
  // View classes first: they decide which spec is on the page. The paragraph scale
  // next, because it moves that spec's gaps. The reader type pass last, multiplying
  // whatever the spec says each element is.
  cnlApplyViewClasses();
  cnlApplyParaScale();
  cnlApplyReaderType();
  cnlApplyPosterType();
  cnlRepaintPickers();
}

function cnlSavePrefs() {
  // localStorage is the instant copy, and the only one a plain browser tab gets.
  // A failure here costs nothing the durable copy does not already cover.
  try { localStorage.setItem(CNL_PREFS_KEY, JSON.stringify(cnlPrefs)); } catch (_) {}
  // Debounced because stepping through several rungs of a ladder in quick succession
  // is one decision rather than four, and only the last of them has to reach disk.
  clearTimeout(cnlPrefsTimer);
  cnlPrefsTimer = setTimeout(cnlPushPrefs, 400);
}

async function cnlPushPrefs() {
  const sent = JSON.stringify(cnlPrefs);
  try {
    const reply = await cnlPostJson('/api/prefs', { prefs: cnlPrefs });
    // Adopt the server's cleaned copy only while nothing newer is pending, or a
    // change made during the round trip would be reverted by its own save.
    if (reply && reply.prefs && JSON.stringify(cnlPrefs) === sent) {
      cnlPrefs = cnlNormalisePrefs(reply.prefs);
    }
  } catch (err) {
    // The setting still applies now; it just will not be next launch's default.
    // Said once, because a run of picks would otherwise repeat it on every step.
    if (!cnlPrefsWarned) {
      cnlPrefsWarned = true;
      cnlToast('Settings apply now but could not be saved for next launch.');
    }
  }
}

async function cnlLoadPrefs() {
  let stored = null;
  try {
    const res = await fetch('/api/prefs', { cache: 'no-store' });
    if (res.ok) stored = await res.json();
  } catch (_) { stored = null; }
  // 404 means "nothing chosen yet" and a failure means "keep the defaults", which
  // are already on the page - neither is worth interrupting the user for.
  if (stored) {
    cnlPrefs = cnlNormalisePrefs(stored);
    try { localStorage.setItem(CNL_PREFS_KEY, JSON.stringify(cnlPrefs)); } catch (_) {}
    cnlApplyPrefs();
  }
  // Run on the empty path too. The reader's own defaults are already in the sheet,
  // but the scheduler's are not: it reads a localStorage key that starts empty on
  // every launch, and the AI drawer shows two of its numbers as hardcoded text.
  cnlSyncFsrsToApp();
}

// The scheduler's getter and setter live inside the app's closure and are not on
// window, so this script cannot call either. It does not need to: the getter parses
// CNL_FSRS_STORAGE afresh on every call, which makes writing that key the whole
// interface - no export, no edit to the scheduler.
function cnlSyncFsrsToApp() {
  const fsrs = cnlPrefs.fsrs || CNL_FSRS_DEFAULT;

  // Merged over whatever is there, because the app's own setter writes all eight of
  // its keys and the three this layer does not offer must not be dropped by a save
  // made from the drawer.
  try {
    let stored = {};
    try { stored = JSON.parse(localStorage.getItem(CNL_FSRS_STORAGE) || '{}'); } catch (_) { stored = {}; }
    localStorage.setItem(CNL_FSRS_STORAGE, JSON.stringify({ ...stored, ...fsrs }));
  } catch (_) {}

  // The AI drawer's own copy of three of the five, kept in step so the two panels
  // cannot disagree about a deck. Dispatching change is what re-renders a session
  // open right now; the handler re-reads the key written above, so the two paths
  // cannot arrive at different values. Skipped when the select refuses the value,
  // because a select left at its old option would write that old option straight
  // back over the one just chosen.
  [['#aiFsrsRetention', fsrs.desiredRetention],
   ['#aiFsrsNewPerDay', fsrs.newCardsPerDay],
   ['#aiFsrsMaxInterval', fsrs.maxIntervalDays]].forEach(pair => {
    const field = cnl$(pair[0]);
    if (!field) return;
    const want = String(pair[1]);
    field.value = want;
    if (field.value === want) field.dispatchEvent(new Event('change', { bubbles: true }));
  });

  const relearning = cnl$('#aiFsrsRelearningOut');
  if (relearning) relearning.textContent = `${fsrs.relearningMinutes}m`;
  const reviews = cnl$('#aiFsrsMaxReviewsOut');
  if (reviews) {
    reviews.textContent = fsrs.maxReviewsPerDay >= 9999 ? 'Unlimited' : String(fsrs.maxReviewsPerDay);
  }
}

function cnlApplyViewClasses() {
  const body = document.body;
  if (!body) return;

  body.classList.toggle('cnl-reading-view', body.classList.contains('view-reader'));

  // Relaxed stays on body outside the reader. Every rule in the view stylesheet
  // also requires cnl-reading-view, so it is inert there, and leaving it means
  // re-opening a note needs no extra work.
  //
  // toggle and not add. add runs its update steps even when the token is already
  // there, so it rewrites the class attribute and records a mutation - and
  // cnlWatchViewClasses observes exactly that attribute from a callback that calls
  // this function. Written as an add, the two feed each other forever and the page
  // never finishes parsing.
  body.classList.toggle('cnl-view-relaxed', true);

  const font = cnlPrefs.font || 'averia';
  body.classList.toggle('cnl-font-inter', font === 'inter');
  body.classList.toggle('cnl-font-averia', font === 'averia');
}

// The paragraph-spacing control. Every gap between blocks in the view stylesheet is
// written as `calc(<the spec's own em> * var(--cnl-para-scale,1))`, so this one
// property moves all of them and the spec stays the only place that says how much
// room each level takes.
//
// Inline on #paper, not on body and not in a stylesheet: a note export rebuilds the
// page around a copy of #paper, and an inline property on that copy is what carries
// the setting into the PDF or PNG. The export path states it again in its own CSS for
// the case where the wrapper is built fresh rather than cloned.
function cnlApplyParaScale() {
  const paper = cnl$('#paper');
  if (!paper) return;
  paper.style.setProperty('--cnl-para-scale', String(cnlTypeFactor(cnlPrefs.paraScale)));
}

function cnlWatchViewClasses() {
  // The app owns the view-reader class: setAppView strips the four view classes and
  // adds the one for the tab it is switching to. Ours are not in that list, but the
  // font and the mode still have to be re-asserted after anything that touches body,
  // so follow the attribute rather than wrap the function - that keeps working if a
  // future export renames setAppView or changes its scope.
  //
  // The whole apply, not just the classes: setAppView('reader') is what turns the
  // view-mode stylesheet on, and it runs after the note has been rendered and
  // measured. Without re-running the type pass here, the sizes the user picks would
  // be multiplied into a base taken under the wrong spec. cnlApplyReaderType keeps
  // that cheap by skipping the walk when nothing it cares about has moved.
  //
  // The breadcrumb rides along because this is the only hook that sees a return
  // to the home tab: setAppView has just written 'Library' over whatever the
  // current home state calls itself, and nothing else runs afterwards.
  const observer = new MutationObserver(() => {
    cnlApplyPrefs();
    cnlPaintHomeBreadcrumb();
    // Drop what the apply just wrote. This callback watches the attribute it
    // re-applies, so a write that is not a no-op comes straight back as a fresh
    // record - and a mutation callback runs in the microtask checkpoint, so a
    // self-fed loop starves the parser and the page never finishes loading at all.
    // Left to the writes being idempotent, the whole cnlApplyPrefs chain has to hold
    // that invariant; holding it here costs one call.
    observer.takeRecords();
  });
  observer.observe(document.body, { attributes: true, attributeFilter: ['class'] });
}

/* The outline toggle moves out of the left navigation cluster and into the reader
   toolbar, leaving Back and Home alone on the left.

   A move rather than a rebuild: the app binds this button's click handler to the
   node itself at startup and afterwards only ever looks it up by id, so appendChild
   carries the handler across while a clone would leave a button that does nothing.
   The per-view rules that show and hide it are keyed on its id too, so it still
   hides itself outside the reader with no help from here. */
function cnlMoveSidebarToggle() {
  const toggle = cnl$('#readerSidebarToggle');
  const bar = cnl$('.reader-header-actions');
  if (!toggle || !bar || toggle.parentElement === bar) return;
  // Last in the strip, at the extreme right of the bar. The More button is already
  // in place by now - cnlInit installs it first - so this lands to its right and
  // leaves it as the outline's nearest neighbour. The app's own tool buttons keep
  // the relative order its stylesheet was written against.
  bar.appendChild(toggle);
}

/* ---------- Table header rows, for the Relaxed table rules ---------- */

// Every table's first row is a header, and nothing inspects the note to decide
// otherwise. Word's own w:tblHeader mark is missing from most of this library's
// tables - the pituitary note bolds the row through a boldside paragraph style
// instead - so a rule that waited for Word to declare a header left those tables
// reading as broken beside the app's own rendering, which shades row one regardless.
// A rendered-bold test was tried and removed on request: it still had to guess which
// first rows were headers, and guessing is what the user did not want.
//
// The attribute survives as a constant because the supplied Relaxed spec keys its
// header colours on it, and that stylesheet rule is what still shades row one when
// the JavaScript palette below throws and is rolled back.
function cnlMarkTablesHeaderOn(root) {
  if (!root) return;
  root.querySelectorAll('table').forEach(table => {
    table.dataset.cnlHasHeader = 'true';
  });
}

/* Conditional spacing. A boldside block that follows an H1/H2 or a higher
   boldside leaves a fixed 12px gap instead of the sum of both blocks' paddings;
   view_modes.py holds the numbers. The pairing is decided here rather than by an
   adjacent-sibling selector because the Relaxed spec hides blank imported
   paragraphs, and a display:none block is still a sibling - so a heading followed
   by a blank line would silently stop tightening the boldside underneath it.
   The blocks to step over are the spec's own list, imported from view_modes.py so
   the CSS and this pass cannot drift. It is deliberately not a computed-display
   test: the app also hides real content with .cnl-section-hidden when a heading's
   section is collapsed, and a collapsed heading must still pair with what follows
   it. The tags are written once per render, because nothing this pass reads can
   change without the note being rendered again. */
const CNL_TIGHT_PAIRS = [
  { after: ['h1', 'h2'],  then: ['boldside1', 'boldside2', 'boldside3'], cls: 'cnl-tight-after-heading' },
  { after: ['boldside1'], then: ['boldside2', 'boldside3'],              cls: 'cnl-tight-after-bs1' },
  { after: ['boldside2'], then: ['boldside3'],                           cls: 'cnl-tight-after-bs2' },

  /* Two blocks of the same level. The class each earns is set by the level's
     padding-bottom in the Relaxed spec, which is what the matching rule subtracts
     from the 12px gap - so levels that share a padding-bottom share a class:
     h1-h3 all sit on 0.75em, and h4 shares boldside1's 0.55em. */
  { same: ['h1', 'h2', 'h3'],   cls: 'cnl-tight-after-heading' },
  { same: ['h4', 'boldside1'],  cls: 'cnl-tight-after-bs1' },
  { same: ['boldside2'],        cls: 'cnl-tight-after-bs2' },
  { same: ['boldside3'],        cls: 'cnl-tight-after-bs3' }
];
const CNL_TIGHT_CLASSES = CNL_TIGHT_PAIRS.map(rule => rule.cls);
const CNL_BLOCK_KINDS = ['h1', 'h2', 'h3', 'h4', 'boldside1', 'boldside2', 'boldside3'];
const CNL_BLANK_BLOCK = {{CNL_BLANK_BLOCK}};

function cnlBlockKind(el) {
  if (!el.classList || !el.classList.contains('doc-block')) return null;
  for (const kind of CNL_BLOCK_KINDS) {
    if (el.classList.contains(kind)) return kind;
  }
  return 'body';
}

function cnlMarkTightPairs(root) {
  if (!root) return;

  // Blocks and tables, the same set the app's own applyCompactSpacing walks. A
  // table between two paragraphs breaks the pair rather than being skipped.
  const seen = Array.from(root.children).filter(el => el.matches('.doc-block,table'));
  let prev = null;

  seen.forEach(el => {
    // Cleared first, so a block can only ever carry the tag its own predecessor
    // earns it, whichever render put it there.
    CNL_TIGHT_CLASSES.forEach(cls => el.classList.remove(cls));
    if (el.matches(CNL_BLANK_BLOCK)) return;

    const kind = cnlBlockKind(el);
    if (prev && kind) {
      const rule = CNL_TIGHT_PAIRS.find(r => r.same
        ? (r.same.indexOf(prev) !== -1 && kind === prev)
        : (r.after.indexOf(prev) !== -1 && r.then.indexOf(kind) !== -1));
      if (rule) el.classList.add(rule.cls);
    }
    prev = kind || 'table';
  });
}

/* The table colours cannot be CSS. applyFixedPalette writes background, colour and
   border onto every cell and its descendants as inline !important, and an inline
   !important beats any stylesheet rule however specific. So the spec's values are
   written the same way the app writes its own - over the top - and taken back off
   before each fresh coat, which is what stops a re-render from stacking one on
   another and what returns each table's style attribute to its pre-paint state
   before the dragged column widths are re-applied over it. */
const CNL_TABLE_BORDER = '#ADADAD';
const CNL_TABLE_HEADER_FILL = '#6F3D5D';
const CNL_TABLE_HEADER_TEXT = '#FFFFFF';
const CNL_TABLE_BODY_TEXT = '#000000';

const cnlInlineStyleBackup = new WeakMap();
const cnlRepainted = new Set();

function cnlSetInline(el, props) {
  if (!cnlInlineStyleBackup.has(el)) {
    cnlInlineStyleBackup.set(el, el.getAttribute('style'));
  }
  cnlRepainted.add(el);
  Object.keys(props).forEach(name => {
    el.style.setProperty(name, props[name], 'important');
  });
}

function cnlRestoreTablePalette() {
  cnlRepainted.forEach(el => {
    // Elements from a document that has since been re-rendered are detached; their
    // backup dies with them, so there is nothing to put back.
    if (el.isConnected) {
      const saved = cnlInlineStyleBackup.get(el);
      if (saved === null) el.removeAttribute('style');
      else el.setAttribute('style', saved);
    }
    cnlInlineStyleBackup.delete(el);
  });
  cnlRepainted.clear();
}

function cnlPaintNoteTables(root) {
  root.querySelectorAll('table').forEach(table => {
    cnlSetInline(table, {
      'border-collapse': 'separate',
      'border-spacing': '0',
      'border': '1px solid ' + CNL_TABLE_BORDER,
      'border-radius': '8px',
      'overflow': 'hidden'
    });

    Array.from(table.rows).forEach((row, index) => {
      // Only the first row is specified; the body rows keep the app's own
      // white/lavender banding, which is what the spec asks for by saying
      // nothing about them.
      const isHeaderRow = index === 0;
      const fill = isHeaderRow ? CNL_TABLE_HEADER_FILL : null;
      const text = isHeaderRow ? CNL_TABLE_HEADER_TEXT : CNL_TABLE_BODY_TEXT;

      Array.from(row.cells).forEach(cell => {
        const props = { 'border-color': CNL_TABLE_BORDER };
        if (fill !== null) {
          props.background = fill;
          props['background-color'] = fill;
          props.color = text;
        }
        if (isHeaderRow) props['font-weight'] = '700';
        cnlSetInline(cell, props);

        if (fill === null) return;
        cell.querySelectorAll('*').forEach(d => {
          if (d.tagName === 'IMG') return;
          // A nested table is reached by its own pass; painting it from out here
          // would flatten it to the outer table's banding.
          if (d.closest('table') !== table) return;
          cnlSetInline(d, {
            background: 'transparent',
            'background-color': 'transparent',
            color: text
          });
        });
      });
    });
  });
}

function cnlApplyTablePalette() {
  cnlRestoreTablePalette();
  const root = cnl$('#paper .doc-root');
  // A malformed note must cost the table colours, never the note.
  if (root) {
    try { cnlPaintNoteTables(root); } catch (_) { cnlRestoreTablePalette(); }
  }
  // Last. cnlRestoreTablePalette puts each table's style attribute back to whatever
  // it was before the first paint - which is also what it was before a dragged width
  // was written onto it. Re-applying afterwards is what lets a column resize survive
  // every repaint.
  try { cnlRefreshColumnWidths(); } catch (_) {}
}

/* ---------- Reader layout: column widths and image position ---------- */

// Both are in-app overrides and neither touches the .docx. What the user drags
// still has to survive a relaunch, which rules out localStorage: the server binds
// a fresh port each time it starts and with it a fresh origin, so browser storage
// is empty on every launch. The record goes to /api/layout instead, which files it
// beside the note's own study data - inside the data folder, but outside the
// read-only notes tree.
const CNL_LAYOUT_KEY = 'reader';
const CNL_LAYOUT_TIMEOUT = 4000;
const CNL_LAYOUT_DEBOUNCE = 350;
const CNL_DRAG_THRESHOLD = 4;
const CNL_MAX_LAYOUT_INDEX = 100000;

// The caps server.py applies, mirrored. Keeping them equal means a save cannot
// hand back numbers that differ from the ones still on screen.
const CNL_MIN_COLUMN_PX = 20;
const CNL_MAX_COLUMN_PX = 4000;
const CNL_MAX_LAYOUT_TABLES = 200;
const CNL_MAX_LAYOUT_COLUMNS = 40;
const CNL_MAX_LAYOUT_MOVES = 500;

const cnlLayoutState = { doc: null, data: null, promise: null, timer: null };
let cnlLayoutWarned = false;

function cnlLayoutEmpty() {
  return { columns: {}, images: [] };
}

function cnlLayoutDoc() {
  // The note's own library path is the whole identity: one layout per note, owned
  // by the reader rather than by a study feature, so there is no scope component.
  // This is the same record the poster routes save against. A note that is not in
  // the library has no path and so no record - dragging still works, it just lasts
  // only as long as the note stays open.
  let record = null;
  try {
    record = (typeof getCurrentReaderDocument === 'function') ? getCurrentReaderDocument() : null;
  } catch (_) { record = null; }
  const path = (record && record.serverRelativePath) ? String(record.serverRelativePath) : '';
  return path || null;
}

function cnlLayoutIndex(value) {
  if (value === null || value === undefined || value === '') return null;
  const number = Math.trunc(Number(value));
  if (!Number.isFinite(number) || number < 0 || number > CNL_MAX_LAYOUT_INDEX) return null;
  return number;
}

function cnlLayoutNormalise(raw) {
  const out = cnlLayoutEmpty();
  const src = (raw && typeof raw === 'object') ? raw : {};

  const columns = (src.columns && typeof src.columns === 'object') ? src.columns : {};
  Object.keys(columns).slice(0, CNL_MAX_LAYOUT_TABLES).forEach(rawIndex => {
    const index = cnlLayoutIndex(rawIndex);
    if (index === null) return;
    const list = Array.isArray(columns[rawIndex]) ? columns[rawIndex] : [];
    const widths = [];
    list.slice(0, CNL_MAX_LAYOUT_COLUMNS).forEach(rawPx => {
      const px = Math.round(Number(rawPx));
      if (!Number.isFinite(px)) return;
      widths.push(Math.min(CNL_MAX_COLUMN_PX, Math.max(CNL_MIN_COLUMN_PX, px)));
    });
    if (widths.length) out.columns[String(index)] = widths;
  });

  const moves = Array.isArray(src.images) ? src.images : [];
  moves.slice(0, CNL_MAX_LAYOUT_MOVES).forEach(move => {
    if (!move || typeof move !== 'object') return;
    const image = cnlLayoutIndex(move.image);
    const before = cnlLayoutIndex(move.before);
    if (image === null || before === null) return;
    out.images.push({ image: image, before: before });
  });
  return out;
}

async function cnlLayoutFetch(doc) {
  const url = '/api/layout?doc=' + encodeURIComponent(doc)
    + '&documentKey=' + encodeURIComponent(CNL_LAYOUT_KEY);
  const controller = (typeof AbortController === 'function') ? new AbortController() : null;
  const timeout = controller ? setTimeout(() => controller.abort(), CNL_LAYOUT_TIMEOUT) : null;
  try {
    const res = await fetch(url, {
      cache: 'no-store',
      signal: controller ? controller.signal : undefined
    });
    // 404 means "nothing saved yet", exactly as the poster routes treat it.
    if (res.status === 404) return cnlLayoutEmpty();
    if (!res.ok) throw new Error('Could not read the saved layout (' + res.status + ').');
    return cnlLayoutNormalise(await res.json());
  } catch (err) {
    // A note must still open when the store is slow or unreachable; it just opens
    // the way Word wrote it. There is nothing to tell the user until they drag.
    console.warn('cnl layout load failed:', (err && err.message) || err);
    return cnlLayoutEmpty();
  } finally {
    if (timeout !== null) clearTimeout(timeout);
  }
}

function cnlLayoutFetchInto(doc) {
  return cnlLayoutFetch(doc).then(loaded => {
    if (cnlLayoutState.doc !== doc) return null;
    // Anything dragged while the read was in flight wins. It is newer than the
    // record on disk, and there is no third copy to reconcile the two against.
    const current = cnlLayoutState.data || cnlLayoutEmpty();
    Object.keys(current.columns).forEach(index => { loaded.columns[index] = current.columns[index]; });
    if (current.images.length) {
      const dragged = current.images.map(move => move.image);
      loaded.images = loaded.images
        .filter(move => dragged.indexOf(move.image) === -1)
        .concat(current.images);
    }
    cnlLayoutState.data = loaded;
    return loaded;
  });
}

function cnlLayoutSaveSoon() {
  clearTimeout(cnlLayoutState.timer);
  cnlLayoutState.timer = setTimeout(cnlLayoutSaveNow, CNL_LAYOUT_DEBOUNCE);
}

async function cnlLayoutSaveNow() {
  const data = cnlLayoutState.data;
  const doc = cnlLayoutState.doc;
  if (!data || (!Object.keys(data.columns).length && !data.images.length)) return;

  if (!doc) {
    if (!cnlLayoutWarned) {
      cnlLayoutWarned = true;
      cnlToast('Layout kept for this session only: this note is not in the library.');
    }
    return;
  }
  // The reader moved on while the debounce was running. Writing now would file
  // this note's layout under the next one, so the change is dropped instead.
  if (doc !== cnlLayoutDoc()) return;

  try {
    const reply = await cnlPostJson('/api/layout', {
      doc: doc,
      documentKey: CNL_LAYOUT_KEY,
      layout: data
    });
    // Adopt the server's cleaned copy, so what is on screen and what is on disk
    // cannot drift by a clamped pixel.
    if (reply && reply.layout && cnlLayoutState.doc === doc) {
      cnlLayoutState.data = cnlLayoutNormalise(reply.layout);
    }
  } catch (err) {
    cnlToast('Column and image layout not saved: ' + ((err && err.message) || err));
  }
}

// Runs before anything is merged or moved, so a stored override always names its
// target by the position Word wrote it in. That is what lets one record replay
// identically on every render, however the DOM was rearranged the last time.
function cnlAnchorLayoutTargets(root) {
  let flow = 0;
  Array.from(root.children).forEach(el => {
    if (!el.matches || !el.matches('.doc-block,table')) return;
    el.setAttribute('data-cnl-flow', String(flow));
    flow += 1;
  });
  root.setAttribute('data-cnl-flow-count', String(flow));

  let image = 0;
  cnl$$('.doc-image-wrap', root).forEach(wrap => {
    // A picture inside a table cell is that cell's content. Moving it into the
    // paragraph flow would take it out of the table, which is a different edit
    // from the one asked for, so it gets no index and no handle.
    if (wrap.closest('table')) return;
    wrap.setAttribute('data-cnl-image', String(image));
    image += 1;
  });
}

function cnlOwnBlock(node) {
  if (!node || !node.closest) return null;
  const root = node.closest('.doc-root');
  if (!root) return null;
  let el = node;
  while (el && el.parentElement && el.parentElement !== root) el = el.parentElement;
  return (el && el.parentElement === root) ? el : null;
}

function cnlTextOf(el) {
  return String((el && el.textContent) || '').replace(/\u00a0/g, ' ').trim();
}

// A paragraph Word used as a picture frame: no text, no bullet marker, nothing but
// the image. Only these join the line above. A picture that already shares a
// paragraph with text is inline already, and lifting it out would break that line.
function cnlIsImageOnlyBlock(block) {
  if (!block || !block.classList || !block.classList.contains('doc-block')) return false;
  if (cnlTextOf(block) !== '') return false;
  if (block.querySelector('[data-list-level],.list-content,table')) return false;
  return !!block.querySelector('.doc-image-wrap');
}

function cnlMergeHostFor(block) {
  let prev = block.previousElementSibling;
  while (prev) {
    const next = prev.previousElementSibling;
    if (prev.matches('.doc-block,table')) {
      if (prev.tagName === 'TABLE') return null;
      // A heading is a title, not a line of text: a picture appended to one would
      // inherit its size and its colour. Step over the blank paragraphs the Relaxed
      // spec hides, and over a picture frame still waiting for a host of its own,
      // so two pictures in a row both end up on the line above them.
      if (!prev.matches(CNL_BLANK_BLOCK) && !cnlIsImageOnlyBlock(prev)) {
        if (cnlBlockKind(prev) !== 'body') return null;
        if (prev.querySelector('[data-list-level],.list-content')) return null;
        const para = prev.querySelector(':scope > .doc-p');
        if (!para) return null;
        return (cnlTextOf(para) !== '' || para.querySelector('.doc-image-wrap')) ? para : null;
      }
    }
    prev = next;
  }
  return null;
}

function cnlMergeImageParagraphs(root) {
  if (!root) return;
  cnl$$('.doc-image-wrap', root).forEach(wrap => {
    if (wrap.closest('table')) return;
    const block = cnlOwnBlock(wrap);
    if (!cnlIsImageOnlyBlock(block)) return;
    const para = cnlMergeHostFor(block);
    if (!para) return;

    // One space, so the picture does not butt against the last word. A paragraph
    // that held only a picture brings no trailing space of its own.
    const tail = (para.lastChild && para.lastChild.nodeType === 3) ? para.lastChild.nodeValue : '';
    if (!/\s$/.test(tail)) para.appendChild(document.createTextNode(' '));
    para.appendChild(wrap);
    block.remove();
  });
}

function cnlDetachImage(wrap) {
  const block = cnlOwnBlock(wrap);
  if (!block) return null;
  if (cnlIsImageOnlyBlock(block) && block.querySelectorAll('.doc-image-wrap').length === 1) {
    return block;
  }

  // The picture is leaving a line that still has text on it, so it needs a block
  // of its own to travel in. Plain body classes on purpose: copying the host
  // paragraph would carry a heading's or a list item's styling to wherever the
  // picture is dropped.
  const carrier = document.createElement('div');
  carrier.className = 'doc-block';
  const para = document.createElement('div');
  para.className = 'doc-p';
  carrier.appendChild(para);
  para.appendChild(wrap);
  return carrier;
}

function cnlApplyImageMoves(root, moves) {
  if (!root || !moves || !moves.length) return;

  const blocks = {};
  cnl$$('[data-cnl-flow]', root).forEach(el => {
    blocks[el.getAttribute('data-cnl-flow')] = el;
  });
  const wraps = {};
  cnl$$('[data-cnl-image]', root).forEach(w => {
    wraps[w.getAttribute('data-cnl-image')] = w;
  });
  const total = Number(root.getAttribute('data-cnl-flow-count')) || 0;

  // In stored order, which is the order the drops were made. Two pictures dropped
  // in front of the same paragraph therefore land in the order they were dropped,
  // the most recent one nearest the paragraph.
  moves.forEach(move => {
    const wrap = wraps[String(move.image)];
    if (!wrap || !wrap.isConnected) return;
    const carrier = cnlDetachImage(wrap);
    if (!carrier) return;

    if (move.before >= total) { root.appendChild(carrier); return; }
    const target = blocks[String(move.before)];
    // No target, or the picture already stands there: leave the note alone rather
    // than guess at a position the record cannot describe.
    if (!target || target === carrier) return;
    root.insertBefore(carrier, target);
  });
}

function cnlDropTarget(root, y) {
  const blocks = cnl$$('[data-cnl-flow]', root);
  const total = Number(root.getAttribute('data-cnl-flow-count')) || blocks.length;
  for (let i = 0; i < blocks.length; i++) {
    const rect = blocks[i].getBoundingClientRect();
    // Zero height means hidden - by a collapsed section, or by the Relaxed spec's
    // blank-paragraph rule. Neither is somewhere a picture can be dropped.
    if (!rect.height) continue;
    if (y < rect.top + rect.height / 2) {
      return {
        before: Number(blocks[i].getAttribute('data-cnl-flow')),
        element: blocks[i],
        end: false
      };
    }
  }
  return { before: total, element: blocks[blocks.length - 1] || null, end: true };
}

function cnlTableColCount(table) {
  let max = 0;
  Array.from(table.rows).forEach(row => {
    let count = 0;
    Array.from(row.cells).forEach(cell => { count += cell.colSpan || 1; });
    if (count > max) max = count;
  });
  return Math.max(1, max);
}

// The app builds a colgroup only when the docx carries a w:tblGrid, so one is
// created here on demand - and only for a table the user actually resizes, or has
// resized before. That is what keeps every untouched note rendering exactly as it
// did before this feature existed.
function cnlEnsureColgroup(table) {
  const count = cnlTableColCount(table);
  let group = table.querySelector(':scope > colgroup');
  if (!group) {
    group = document.createElement('colgroup');
    table.insertBefore(group, table.firstChild);
  }
  while (group.children.length < count) group.appendChild(document.createElement('col'));
  return group;
}

function cnlReadColumns(table) {
  const group = table.querySelector(':scope > colgroup');
  return group ? cnl$$('col', group).map(col => parseFloat(col.style.width) || 0) : [];
}

// Pitch, not cell width. Under border-collapse:separate the distance between two
// neighbouring left edges is the column plus its share of the spacing, which is
// what the fixed-layout algorithm wants in a col. A colspan's pitch is split
// evenly, because nothing on the page says how Word divided it.
function cnlMeasureColumns(table) {
  const row = table.rows[0];
  if (!row) return [];
  const right = table.getBoundingClientRect().right;
  const cells = Array.from(row.cells);
  const widths = [];
  cells.forEach((cell, i) => {
    const span = Math.max(1, cell.colSpan || 1);
    const next = cells[i + 1];
    const pitch = (next ? next.getBoundingClientRect().left : right) - cell.getBoundingClientRect().left;
    const each = pitch > 0 ? pitch / span : 0;
    for (let s = 0; s < span; s++) widths.push(each);
  });
  return widths;
}

function cnlWriteColumns(table, widths) {
  const cols = cnl$$('col', cnlEnsureColgroup(table));
  widths.forEach((px, i) => {
    if (cols[i]) cols[i].style.width = Math.round(px) + 'px';
  });
  // The app sets an explicit table width from w:tblW and CSS forces
  // table-layout:fixed, so a table whose width disagrees with its columns is
  // rescaled to fit and the drag would not stick. The two are kept equal instead.
  const sum = widths.reduce((a, b) => a + b, 0);
  if (sum > 0) table.style.width = Math.round(sum) + 'px';
}

// Give every column that has no width yet the one it is visibly rendered at.
// Word's own values are never overwritten, so a first drag changes one column and
// not the whole table.
function cnlSeedColumns(table) {
  const cols = cnl$$('col', cnlEnsureColgroup(table));
  if (cols.some(col => !col.style.width)) {
    const measured = cnlMeasureColumns(table);
    cols.forEach((col, i) => {
      if (col.style.width) return;
      const px = Math.round(measured[i] || 0);
      col.style.width = (px > 0 ? px : 80) + 'px';
    });
  }
  return cnlReadColumns(table);
}

function cnlTableMaxWidth(table) {
  // The page is the ceiling. CSS clamps every table with max-width:100%, so a
  // column dragged past the page edge would be silently squeezed straight back.
  const parent = table.parentElement;
  const available = parent ? parent.clientWidth : 0;
  return available > 0 ? available : CNL_MAX_COLUMN_PX;
}

function cnlApplyColumnWidths(root, columns) {
  if (!root || !columns) return;
  cnl$$('table', root).forEach((table, tableIndex) => {
    const stored = columns[String(tableIndex)];
    if (!Array.isArray(stored) || !stored.length) return;
    const widths = cnlSeedColumns(table);
    stored.forEach((px, i) => { if (i < widths.length) widths[i] = px; });
    cnlWriteColumns(table, widths);
  });
}

function cnlRefreshColumnWidths() {
  const root = cnl$('#paper .doc-root');
  if (!root || !cnlLayoutState.data) return;
  cnlApplyColumnWidths(root, cnlLayoutState.data.columns);
}

function cnlCellColumnIndex(row, cell) {
  let index = 0;
  const cells = Array.from(row.cells);
  for (let i = 0; i < cells.length; i++) {
    if (cells[i] === cell) return index;
    index += cells[i].colSpan || 1;
  }
  return index;
}

function cnlInstallColumnGrips(root) {
  cnl$$('table', root).forEach((table, tableIndex) => {
    table.setAttribute('data-cnl-table', String(tableIndex));
    const row = table.rows[0];
    if (!row) return;
    Array.from(row.cells).forEach(cell => {
      // Only a cell that owns exactly one column has an edge that means something;
      // dragging the border of a colspan would resize an unknown set of columns.
      if ((cell.colSpan || 1) !== 1) return;
      if (cell.querySelector(':scope > .cnl-col-grip')) return;
      const grip = document.createElement('span');
      grip.className = 'cnl-col-grip';
      grip.title = 'Drag to resize this column';
      cell.appendChild(grip);
      cnlBindColumnDrag(grip, table, tableIndex, cnlCellColumnIndex(row, cell));
    });
  });
}

function cnlBindColumnDrag(grip, table, tableIndex, colIndex) {
  grip.addEventListener('pointerdown', event => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();

    const start = cnlSeedColumns(table);
    if (colIndex >= start.length) return;

    const startX = event.clientX;
    const neighbour = (colIndex + 1 < start.length) ? colIndex + 1 : null;
    const baseSum = start.reduce((a, b) => a + b, 0);
    const headroom = Math.max(0, cnlTableMaxWidth(table) - baseSum);

    document.body.classList.add('cnl-drag-col');
    grip.classList.add('cnl-active');
    try { grip.setPointerCapture(event.pointerId); } catch (_) {}

    const onMove = move => {
      // A border between two columns moves width from one to the other, so the
      // table keeps its place on the page. Only the last column has no neighbour
      // to take from, and it grows the table instead.
      const floor = CNL_MIN_COLUMN_PX - start[colIndex];
      const ceiling = (neighbour === null) ? headroom : (start[neighbour] - CNL_MIN_COLUMN_PX);
      const delta = Math.max(floor, Math.min(ceiling, Math.round(move.clientX - startX)));
      const next = start.slice();
      next[colIndex] = start[colIndex] + delta;
      if (neighbour !== null) next[neighbour] = start[neighbour] - delta;
      cnlWriteColumns(table, next);
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
      document.body.classList.remove('cnl-drag-col');
      grip.classList.remove('cnl-active');
      try { grip.releasePointerCapture(event.pointerId); } catch (_) {}

      // Read back rather than reuse the arithmetic: the clamps above are what the
      // user actually saw, so the saved numbers have to match it.
      const widths = cnlReadColumns(table);
      if (!widths.length) return;
      if (!cnlLayoutState.data) cnlLayoutState.data = cnlLayoutEmpty();
      cnlLayoutState.data.columns[String(tableIndex)] = widths.map(px => Math.round(px));
      cnlLayoutSaveSoon();
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  });
}

function cnlInstallImageGrips(root) {
  cnl$$('[data-cnl-image]', root).forEach(wrap => {
    if (wrap.querySelector(':scope > .cnl-img-grip')) return;
    const grip = document.createElement('span');
    grip.className = 'cnl-img-grip';
    grip.textContent = '\u2261';
    grip.title = 'Drag to move this image';
    wrap.appendChild(grip);
    cnlBindImageDrag(grip, wrap);
  });
}

function cnlBindImageDrag(grip, wrap) {
  grip.addEventListener('pointerdown', event => {
    if (event.button !== 0) return;
    event.preventDefault();
    event.stopPropagation();

    const root = wrap.closest('.doc-root');
    const index = cnlLayoutIndex(wrap.getAttribute('data-cnl-image'));
    if (!root || index === null) return;

    const startY = event.clientY;
    let dragging = false;
    let drop = null;

    const clearMark = () => {
      cnl$$('.cnl-drop-target,.cnl-drop-end', root).forEach(el => {
        el.classList.remove('cnl-drop-target', 'cnl-drop-end');
      });
    };

    const onMove = move => {
      // A click on the handle must not rearrange the note, so the picture only
      // leaves its line once the pointer has actually travelled.
      if (!dragging) {
        if (Math.abs(move.clientY - startY) < CNL_DRAG_THRESHOLD) return;
        dragging = true;
        document.body.classList.add('cnl-drag-img');
        wrap.classList.add('cnl-dragging');
        try { grip.setPointerCapture(event.pointerId); } catch (_) {}
      }
      drop = cnlDropTarget(root, move.clientY);
      clearMark();
      if (drop.element) drop.element.classList.add(drop.end ? 'cnl-drop-end' : 'cnl-drop-target');
    };

    const onUp = () => {
      window.removeEventListener('pointermove', onMove);
      window.removeEventListener('pointerup', onUp);
      window.removeEventListener('pointercancel', onUp);
      clearMark();
      document.body.classList.remove('cnl-drag-img');
      wrap.classList.remove('cnl-dragging');
      try { grip.releasePointerCapture(event.pointerId); } catch (_) {}
      if (!dragging || !drop) return;

      const carrier = cnlDetachImage(wrap);
      if (!carrier) return;
      const total = Number(root.getAttribute('data-cnl-flow-count')) || 0;
      if (drop.before >= total) {
        root.appendChild(carrier);
      } else {
        const target = cnl$('[data-cnl-flow="' + drop.before + '"]', root);
        if (!target || target === carrier) return;
        root.insertBefore(carrier, target);
      }

      // Re-run the two passes the move invalidates, so what is on screen now is
      // what the next render replays from the saved record: the picture joins the
      // line above its new home, and the spacing tags follow it down.
      try { cnlMergeImageParagraphs(root); } catch (_) {}
      try { cnlMarkTightPairs(root); } catch (_) {}

      if (!cnlLayoutState.data) cnlLayoutState.data = cnlLayoutEmpty();
      const moves = cnlLayoutState.data.images.filter(m => m.image !== index);
      moves.push({ image: index, before: drop.before });
      cnlLayoutState.data.images = moves;
      cnlLayoutSaveSoon();
    };

    window.addEventListener('pointermove', onMove);
    window.addEventListener('pointerup', onUp);
    window.addEventListener('pointercancel', onUp);
  });
}

function cnlInstallLayoutGrips(root) {
  if (!root) return;
  cnlInstallColumnGrips(root);
  cnlInstallImageGrips(root);
}

function cnlStopNativeDrags() {
  // A browser makes every <img> draggable by default, and that native drag would
  // swallow the pointer stream the handles need. The note has no drop targets of
  // its own, so nothing is lost by refusing it.
  document.addEventListener('dragstart', event => {
    const target = event.target;
    if (target && target.closest && target.closest('.doc-root')) event.preventDefault();
  });
}

async function cnlLayoutPass(root) {
  if (!root) return;
  cnlAnchorLayoutTargets(root);

  const doc = cnlLayoutDoc();
  if (doc !== cnlLayoutState.doc) {
    cnlLayoutState.doc = doc;
    cnlLayoutState.data = cnlLayoutEmpty();
    cnlLayoutState.promise = doc ? cnlLayoutFetchInto(doc) : null;
  }
  if (cnlLayoutState.promise) {
    try { await cnlLayoutState.promise; } catch (_) {}
  }

  // The reader can move to another note while the store is being read. Applying
  // the old note's record to the new one would rearrange a page the user is
  // already reading, so the pass stops instead.
  if (!root.isConnected || cnlLayoutDoc() !== doc) return;

  const data = cnlLayoutState.data || cnlLayoutEmpty();
  cnlApplyImageMoves(root, data.images);
  cnlMergeImageParagraphs(root);
}

/* ---------- reader type: text size and line spacing ---------- */

// Written as inline !important rather than as stylesheet rules, for two reasons.
// The note's type is a mix of stylesheet !important - the Relaxed spec pins
// line-height:1.55 on #paper .doc-p and is injected AFTER this build's own sheet -
// and per-document inline values, because the app writes H1's size in pt as it
// renders. Only an inline !important beats both, and only a walk can express
// "whatever this element already had, times a factor" when the base differs per
// element. Tables are skipped whole: the user asked for the text, not the tables.
const CNL_TYPE_SKIP = 'table,.cnl-col-grip,.cnl-img-grip';

// Keyed on the element, so a base dies with the render that created it. Keeping
// the original inline declaration alongside the measurement is what lets 100%
// mean "the note as authored" again instead of "a px snapshot of it".
//
// A let, not a const: the cache is replaced rather than patched whenever the spec
// underneath it moves, because a base is a measured px number and means nothing
// once the rule it was measured against no longer applies. cnlTypeSpecKey says
// which spec the current entries were taken under, which is how a stale cache is
// told from a live one.
let cnlTypeBase = new WeakMap();
let cnlTypeSpecKey = null;

// Every rule in the view stylesheet also requires cnl-reading-view, so that class
// changes the computed size of a paragraph just as much as the face does - and the
// app renders a note before it flips the body into the reader view, which is exactly
// how a base measured at 10.5pt ends up scaling a 10pt paragraph.
//
// The outline's own open class is deliberately absent: it moves nothing about type,
// and including it would re-walk a thousand-block note every time the sidebar is
// toggled.
const CNL_TYPE_SPEC_CLASSES = ['cnl-reading-view', 'cnl-font-inter', 'cnl-font-averia'];

function cnlTypeSpec() {
  const body = document.body;
  if (!body) return '';
  return CNL_TYPE_SPEC_CLASSES.filter(c => body.classList.contains(c)).join(' ');
}

function cnlTypeFactor(percent) {
  const n = Number(percent);
  return (Number.isFinite(n) && n > 0) ? n / 100 : 1;
}

function cnlTypeMeasure(el) {
  const cached = cnlTypeBase.get(el);
  if (cached) return cached;

  const cs = getComputedStyle(el);
  const fs = parseFloat(cs.fontSize);
  const lh = parseFloat(cs.lineHeight);
  const hasFs = Number.isFinite(fs) && fs > 0;
  const base = {
    fs: hasFs ? fs : 0,
    // line-height:"normal" parses to NaN, and such an element is left alone: it
    // inherits, and the ancestor it inherits from has been scaled already.
    lh: (hasFs && Number.isFinite(lh) && lh > 0) ? lh / fs : 0,
    fsInline: el.style.getPropertyValue('font-size'),
    fsPriority: el.style.getPropertyPriority('font-size'),
    lhInline: el.style.getPropertyValue('line-height'),
    lhPriority: el.style.getPropertyPriority('line-height')
  };
  cnlTypeBase.set(el, base);
  return base;
}

function cnlTypeWrite(el, base, text, line) {
  if (text === 1) {
    // Back to the authored value, priority included. Writing the measured px
    // instead would freeze it: the app sizes H1 in pt per document, and a frozen
    // copy would survive a change of face and defeat the other one's spec.
    if (base.fsInline) el.style.setProperty('font-size', base.fsInline, base.fsPriority);
    else el.style.removeProperty('font-size');
  } else if (base.fs) {
    el.style.setProperty('font-size', (Math.round(base.fs * text * 100) / 100) + 'px', 'important');
  }

  if (line === 1) {
    if (base.lhInline) el.style.setProperty('line-height', base.lhInline, base.lhPriority);
    else el.style.removeProperty('line-height');
  } else if (base.lh) {
    // Unitless, so it stays a ratio: a px line-height would stop tracking the
    // scaled font size of any descendant that inherits it.
    el.style.setProperty('line-height', String(Math.round(base.lh * line * 1000) / 1000), 'important');
  }
}

function cnlTypeUnwind(nodes) {
  nodes.forEach(el => {
    const base = cnlTypeBase.get(el);
    if (base) cnlTypeWrite(el, base, 1, 1);
  });
  cnlTypeBase = new WeakMap();
}

// The no-argument path runs on every body class change, and most of those changes
// have nothing to do with type. This records what that path last applied so it can
// leave a thousand-block note alone instead of re-walking it to reach the same
// answer. The render path clears it, because a freshly rendered note is all new
// elements and always needs the full walk.
let cnlTypeIdle = null;

function cnlApplyReaderType(root) {
  const target = root || cnl$('#paper .doc-root');
  if (!target) return;

  const spec = cnlTypeSpec();
  const text = cnlTypeFactor(cnlPrefs.textScale);
  const line = cnlTypeFactor(cnlPrefs.lineScale);

  if (root) {
    cnlTypeIdle = null;
  } else {
    const idle = spec + '|' + text + '|' + line;
    if (cnlTypeIdle === idle) return;
    cnlTypeIdle = idle;
  }

  const nodes = [target].concat(cnl$$('*', target));

  // Two things move the spec out from under a cached base without re-rendering the
  // note: changing the face, and the body gaining cnl-reading-view after the app has
  // already rendered and measured it. Either way this pass has written a px size
  // inline at !important, which outranks the stylesheet the base was read from, so
  // measuring again without unwinding would fold the old scale - or the old spec -
  // into the new one. The authored values go back first and the cache is dropped.
  if (cnlTypeSpecKey !== spec) {
    cnlTypeSpecKey = spec;
    cnlTypeUnwind(nodes);
  }

  // Two passes over the same list. Measuring anything after an ancestor has been
  // written would read the scale as part of the base and compound it next time.
  nodes.forEach(el => { if (!el.closest(CNL_TYPE_SKIP)) cnlTypeMeasure(el); });
  nodes.forEach(el => {
    if (el.closest(CNL_TYPE_SKIP)) return;
    cnlTypeWrite(el, cnlTypeMeasure(el), text, line);
  });
}

// Every picker stops propagation on its own button, so the document-level handler
// does not immediately close it again - which also means no picker ever hears
// another one open. Closing the rest by name keeps it to one menu at a time
// without touching the app's own aria-expanded buttons.
function cnlCloseOtherMenus(menu, btn) {
  cnl$$('.cnl-save-menu').forEach(other => { if (other !== menu) other.hidden = true; });
  cnl$$('#cnlMoreBtn,#cnlTypeBtn,#cnlPosterTypeBtn').forEach(other => {
    if (other !== btn) other.setAttribute('aria-expanded', 'false');
  });
}

// The five percentage groups, reader and poster alike: one preference key, one
// ladder, and a dataset string that has to be parsed back into a number on the way
// in. The font group is written out by hand at its own call site because it is a
// name validated against a known set rather than a number.
function cnlScaleGroup(kind, label, key, steps) {
  return {
    kind: kind, label: label, values: steps, suffix: '%',
    read: () => cnlPrefs[key],
    write: value => { cnlPrefs[key] = Number(value); }
  };
}

/* One builder for both settings menus, because they are the same menu.

   The reader's hangs off the centred "Aa" in the app header and offers a face plus
   three scales. The poster's hangs off an "Aa" in the poster toolbar and offers the
   same three scales against its own three preferences. Everything else - the tick
   column, the aria-checked repaint, opening on click, closing on any other click or
   on Escape, staying open while picking, and the measure-then-clamp positioning - is
   identical, so it is written once here and each caller supplies only its host, its
   two ids, its groups, the sentence that describes the current settings and what a
   pick should re-apply.

   menuHost is a separate field from host because the poster's menu cannot go on
   document.body: #aiPosterBackdrop stacks at z-index 120000 and .cnl-save-menu at
   80, so a fixed box on the body would sit behind the poster and never be seen.
   Hanging it inside the backdrop puts it in that stacking context instead. The
   backdrop's own overflow:hidden does not clip it, because an ancestor only clips a
   fixed descendant when it is also that descendant's containing block, and nothing
   on the backdrop establishes one. */
function cnlInstallScaleMenu(cfg) {
  const host = cnl$(cfg.host);
  if (!host || cnl$('#' + cfg.btnId)) return;

  const btn = document.createElement('button');
  btn.id = cfg.btnId;
  btn.type = 'button';
  btn.className = cfg.btnClass;
  btn.textContent = 'Aa';
  btn.setAttribute('aria-haspopup', 'true');
  btn.setAttribute('aria-expanded', 'false');
  host.append(btn);

  const menu = document.createElement('div');
  menu.id = cfg.menuId;
  menu.className = 'cnl-save-menu cnl-view-menu';
  menu.hidden = true;
  menu.setAttribute('role', 'menu');

  const groups = cfg.groups;
  const picks = [];
  groups.forEach(group => {
    const heading = document.createElement('div');
    heading.className = 'cnl-view-menu-label';
    heading.textContent = group.label;
    menu.append(heading);

    group.values.forEach(value => {
      const opt = document.createElement('button');
      opt.type = 'button';
      opt.setAttribute('role', 'menuitemradio');
      opt.dataset.kind = group.kind;
      opt.dataset.value = String(value);

      const tick = document.createElement('span');
      tick.className = 'cnl-view-tick';
      tick.textContent = '\u2713';
      const label = group.labels ? group.labels[value] : value + (group.suffix || '');
      opt.append(tick, document.createTextNode(label));

      menu.append(opt);
      picks.push(opt);
    });
  });
  cnl$(cfg.menuHost).append(menu);

  const paint = () => {
    btn.title = cfg.describe();
    btn.setAttribute('aria-label', cfg.ariaLabel + btn.title);
    picks.forEach(opt => {
      const group = groups.filter(g => g.kind === opt.dataset.kind)[0];
      opt.setAttribute('aria-checked', String(String(group.read()) === opt.dataset.value));
    });
  };

  const close = () => {
    menu.hidden = true;
    btn.setAttribute('aria-expanded', 'false');
  };

  btn.addEventListener('click', e => {
    e.stopPropagation();
    const willOpen = menu.hidden;
    if (willOpen) cnlCloseOtherMenus(menu, btn);
    menu.hidden = !willOpen;
    btn.setAttribute('aria-expanded', String(willOpen));
    if (willOpen) {
      // A fixed overlay positioned from the button's own rect, so opening the menu
      // never reflows the bar it hangs from.
      const r = btn.getBoundingClientRect();
      menu.style.top = (r.bottom + 6) + 'px';
      // Parked at the left edge to be measured: a fixed box shrink-wraps to the
      // space available from wherever it last sat, so reading its width at a stale
      // position near the right edge would measure the clamp instead of the menu.
      menu.style.left = '8px';
      const width = menu.offsetWidth || 220;
      // Centred under the button and kept wholly on screen when there is no room
      // either side of it for that.
      menu.style.left = Math.max(8, Math.min(
        r.left + r.width / 2 - width / 2, window.innerWidth - width - 8)) + 'px';
    }
  });

  document.addEventListener('click', close);
  menu.addEventListener('click', e => e.stopPropagation());
  document.addEventListener('keydown', e => { if (e.key === 'Escape') close(); });

  // Stays open while picking, as both menus did: the point is watching the open note
  // respond to each step - and to each face - rather than reopening it.
  picks.forEach(opt => opt.addEventListener('click', () => {
    const group = groups.filter(g => g.kind === opt.dataset.kind)[0];
    group.write(opt.dataset.value);
    cnlSavePrefs();
    cfg.onChange();
  }));

  cnlPickerPainters.push(paint);
  paint();
}

/* The reading-settings menu, hung off the centred "Aa" button.

   It used to be two menus, and then three groups with a Compact/Relaxed switch at
   the top. Compact is gone, so what is left is a face choice and three scales, all
   sharing one button, one menu and one apply path. */
function cnlInstallTypeMenu() {
  cnlInstallScaleMenu({
    // On the header itself rather than in either toolbar cluster: html_transform.py
    // centres it in the bar absolutely, so it has to be out of both flows.
    host: '.app-header',
    menuHost: 'body',
    btnId: 'cnlTypeBtn',
    menuId: 'cnlTypeMenu',
    btnClass: 'icon-btn',
    ariaLabel: 'Reading settings: ',
    describe: () => CNL_VIEW_FONTS[cnlPrefs.font] + ' \u00b7 text ' + cnlPrefs.textScale
      + '%, lines ' + cnlPrefs.lineScale + '%, paragraphs ' + cnlPrefs.paraScale + '%',
    groups: [
      { kind: 'font', label: 'Font', values: CNL_VIEW_FONT_ORDER, labels: CNL_VIEW_FONTS,
        read: () => cnlPrefs.font,
        write: value => { cnlPrefs.font = value; } },
      cnlScaleGroup('text', 'Text size', 'textScale', CNL_TEXT_STEPS),
      cnlScaleGroup('line', 'Line spacing', 'lineScale', CNL_SPACE_STEPS),
      cnlScaleGroup('para', 'Paragraph spacing', 'paraScale', CNL_SPACE_STEPS)
    ],
    onChange: () => {
      // The whole apply, not just the part this group owns. A change of face swaps
      // the stylesheet the type pass multiplies into, so the scales have to be
      // re-read against the new base even when only the face moved; cnlApplyPrefs
      // repaints every picker's ticks on its way out.
      cnlApplyPrefs();
      // Nothing here re-renders the open note, so the palette has to be recomputed
      // on the elements already on the page: the app wrote it as inline !important,
      // which no stylesheet can override.
      cnlApplyTablePalette();
    }
  });
}

/* The poster's own settings menu, hung off an "Aa" in the poster toolbar.

   It replaces three range sliders that wrote the same three preferences from the
   same bar. What was wrong with them was not the widget but the vocabulary: they
   spoke a point size from 8 to 14 and two unitless ratios, where the reader has
   always spoken in percentages of its own design. One system covers both now, so a
   percentage means the same thing on a poster as it does in a note - and the three
   stylesheet tokens were already ratios in which 1 is the design, which is the same
   statement as 100%. */
function cnlInstallPosterMenu() {
  cnlInstallScaleMenu({
    host: '.ai-poster-toolbar-inner',
    menuHost: '#aiPosterBackdrop',
    btnId: 'cnlPosterTypeBtn',
    menuId: 'cnlPosterTypeMenu',
    // The toolbar's own button chrome, so the control reads as part of the bar the
    // sliders used to sit in rather than as something bolted onto it.
    btnClass: 'ai-poster-tool-btn',
    ariaLabel: 'Poster settings: ',
    describe: () => 'text ' + cnlPrefs.posterText + '%, spacing ' + cnlPrefs.posterSpace
      + '%, lines ' + cnlPrefs.posterLine + '%',
    groups: [
      cnlScaleGroup('text', 'Text size', 'posterText', CNL_TEXT_STEPS),
      cnlScaleGroup('space', 'Spacing', 'posterSpace', CNL_SPACE_STEPS),
      cnlScaleGroup('line', 'Line spacing', 'posterLine', CNL_SPACE_STEPS)
    ],
    onChange: () => {
      // Only the poster's own tokens move. Running the reader's apply here would
      // walk every element of the note behind the overlay for nothing, so this
      // repaints the ticks itself instead of letting cnlApplyPrefs do it.
      cnlApplyPosterType();
      cnlRepaintPickers();
    }
  });
}

/* One hook for every pass this build runs on a note after the app has rendered
   it. Each pass is guarded on its own: the root is already on the page by now, so
   a failure must cost that pass and nothing else - never the note itself.

   The order is the contract. Layout targets are anchored while the DOM is still
   pristine; pictures are moved before they are merged, so a stored move lands the
   picture's own block and the merge then joins it to the text above its new home;
   spacing tags are written after both, against the order that survives; column
   widths go on last, inside the palette pass, because that pass restores each
   table's style attribute and would otherwise undo them.

   Reader type comes after all of it. It is the only pass that writes to elements
   the others created - grips included, which is why they are on the skip list - and
   a render replaces the whole note, so the saved scale has to be written again
   every time rather than once. */
function cnlWatchRender() {
  if (typeof renderDocumentBlob !== 'function' || renderDocumentBlob.cnlWrapsRender) return;

  const original = renderDocumentBlob;
  const wrapped = async function () {
    const result = await original.apply(this, arguments);
    const root = result && result.root;
    try { cnlMarkTablesHeaderOn(root); } catch (_) {}
    try { await cnlLayoutPass(root); } catch (_) {}
    try { cnlMarkTightPairs(root); } catch (_) {}
    try { cnlApplyTablePalette(); } catch (_) {}
    try { cnlInstallLayoutGrips(root); } catch (_) {}
    try { cnlApplyReaderType(root); } catch (_) {}
    return result;
  };
  wrapped.cnlWrapsRender = true;
  renderDocumentBlob = wrapped;
}

let cnlTagQueued = false;

function cnlTagCards() {
  if (cnlTagQueued) return;
  cnlTagQueued = true;

  // setTimeout, not requestAnimationFrame: a page that is never painted (a
  // backgrounded or zero-size window) would starve rAF and leave the AI Notes
  // cards unmanaged.
  setTimeout(async () => {
    cnlTagQueued = false;

    cnl$$('#subjectGrid .subject-card').forEach(card => {
      const name = card.querySelector('.subject-name');
      if (name && String(name.textContent).trim() === CNL_AI_SUBJECT) {
        cnlManageSubjectCard(card);
      }
    });

    if (!document.body.classList.contains('view-subject')) return;
    const title = cnl$('#subjectTitle');
    if (!title || String(title.textContent).trim() !== CNL_AI_SUBJECT) return;

    const cards = cnl$$('#chapterGrid .chapter-card');
    if (!cards.length) return;

    // Real filenames come from the server rather than from the card, because the
    // card only carries the display name and the two are not interchangeable.
    let list;
    try { list = await cnlAiNoteList(); } catch (_) { return; }

    cards.forEach(card => {
      const label = card.querySelector('.chapter-name');
      if (!label) return;
      const want = String(label.textContent).trim().toLowerCase();
      const doc = list.find(d => String(d.displayName || '').trim().toLowerCase() === want);
      if (doc) cnlManageChapterCard(card, doc);
    });
  });
}

/* ---------- home: Deep Dive / Rapid Revision / Performance ---------- */

// The home tab has four states and they hang off #homeScreen rather than body,
// because setAppView owns the body classes and only ever shows or hides the whole
// screen. Nothing outside this block reads the attribute.
const CNL_HOME_LANDING = 'landing';
const CNL_HOME_DEEP = 'deep';
const CNL_HOME_RAPID = 'rapid';
const CNL_HOME_PERFORMANCE = 'performance';

// What the header says while each home state is showing. setAppView writes
// 'Library' into #breadcrumb every time the home tab appears and knows nothing
// about the four states this layer added, so Deep Dive would otherwise be
// labelled with the name of the whole library.
const CNL_HOME_BREADCRUMB = {
  landing: 'Library',
  deep: 'Deep Dive',
  rapid: 'Rapid Revision',
  performance: 'Performance'
};

let cnlHomePosters = { today: { read: 0, reviewed: 0 }, subjects: [] };
let cnlHomeFetchedAt = 0;
let cnlRapidSubject = null;
let cnlRapidDoc = null;

// The last good performance summary, or null before the first fetch has landed.
// Kept so the tab paints something immediately on entry and so a failed refresh
// leaves the previous numbers up rather than an empty report.
let cnlPerformance = null;
let cnlPerformanceFetchedAt = 0;

function cnlPaintHomeBreadcrumb() {
  if (!document.body.classList.contains('view-home')) return;
  const crumb = cnl$('#breadcrumb');
  const home = cnl$('#homeScreen');
  if (!crumb || !home) return;
  const label = CNL_HOME_BREADCRUMB[home.dataset.cnlHome];
  if (label) crumb.textContent = label;
}

function cnlSetHomeMode(mode) {
  const home = cnl$('#homeScreen');
  if (!home) return;
  home.dataset.cnlHome = mode;

  // The three option buttons stay on screen as a compact switcher once a mode is
  // chosen, so each one has to say whether it is the current mode.
  [[cnl$('#cnlHomeDeepDive'), CNL_HOME_DEEP],
   [cnl$('#cnlHomeRapidRevision'), CNL_HOME_RAPID],
   [cnl$('#cnlHomePerformance'), CNL_HOME_PERFORMANCE]].forEach(pair => {
    if (pair[0]) pair[0].classList.toggle('cnl-active', mode === pair[1]);
  });

  // Here rather than left to the body-class observer: moving between these four
  // states changes nothing on body, so that observer never fires for it. It does
  // fire on the way back from a subject or a note, where setAppView has just
  // overwritten the label with 'Library'.
  cnlPaintHomeBreadcrumb();

  if (mode === CNL_HOME_RAPID) cnlRapidRender();
  if (mode === CNL_HOME_PERFORMANCE) {
    // Paint first, then fetch. This is the tab a user opens straight after finishing
    // a quiz, so it has to show the attempt they just made rather than whatever the
    // last visit left behind - and painting from the cached summary keeps it from
    // flashing empty while that request is in flight.
    cnlPerformanceRender();
    cnlRefreshPerformance(true);
  }
}

function cnlCount(value, word) {
  const n = Number(value) || 0;
  return `${n} ${word}${n === 1 ? '' : 's'}`;
}

function cnlDayOf(value) {
  const when = new Date(value);
  return Number.isNaN(when.getTime()) ? '' : when.toLocaleDateString();
}

// The newest savedAt in a chapter, which is what its card reports.
function cnlLatestSave(posters) {
  return (posters || []).reduce((best, ref) => {
    const at = Date.parse(ref.savedAt || '');
    return Number.isFinite(at) && at > best ? at : best;
  }, 0);
}

function cnlEmptyPanel(title, hint) {
  const wrap = document.createElement('div');
  wrap.className = 'empty';
  const inner = document.createElement('div');
  const strong = document.createElement('b');
  strong.textContent = title;
  inner.append(strong, document.createElement('br'), document.createTextNode(hint));
  wrap.appendChild(inner);
  return wrap;
}

function cnlRapidSetPath(parts) {
  const path = cnl$('#cnlRapidPath');
  if (path) path.textContent = ['Rapid Revision', ...parts].join('  \u203a  ');
}

function cnlHomeModeCard(id, name, hint) {
  const button = document.createElement('button');
  button.type = 'button';
  button.id = id;
  button.className = 'cnl-home-mode';

  const title = document.createElement('span');
  title.className = 'cnl-home-mode-name';
  title.textContent = name;

  const sub = document.createElement('span');
  sub.className = 'cnl-home-mode-sub';
  sub.textContent = hint;

  button.append(title, sub);
  return button;
}

function cnlHomeStat(id, label) {
  const tile = document.createElement('div');
  tile.className = 'cnl-home-stat';

  const value = document.createElement('b');
  value.id = id;
  value.textContent = '0';

  const name = document.createElement('span');
  name.textContent = label;

  tile.append(value, name);
  return tile;
}

function cnlInstallHomeLanding() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlHomeLanding')) return;

  const title = document.createElement('div');
  title.className = 'cnl-home-landing-title';
  title.textContent = 'How do you want to study?';

  // HOME comes first and is hidden on the landing itself, where there is nothing
  // to go back to; the three modes are the choice there and a switcher afterwards.
  const modes = document.createElement('div');
  modes.className = 'cnl-home-modes';
  modes.append(
    cnlHomeModeCard('cnlHomeBack', 'HOME', 'Back to the home screen'),
    cnlHomeModeCard('cnlHomeDeepDive', 'DEEP DIVE', 'Long form notes, flashcards and quiz'),
    cnlHomeModeCard('cnlHomeRapidRevision', 'RAPID REVISION', 'Concise notes'),
    cnlHomeModeCard('cnlHomePerformance', 'PERFORMANCE', 'How your quizzes and flashcards are going')
  );

  // Create with AI and AI Settings are reparented out of the app's own action
  // row. That row is hidden on the landing and in Rapid Revision, which had left
  // the API keys unreachable from both - the reader's own keys button was
  // removed, so the home screen is the only way in. Moved rather than cloned:
  // the app binds its own click handlers to these nodes during its boot, and a
  // handler follows its node through a reparent, whereas a clone would show a
  // button that looks right and does nothing.
  const quick = document.createElement('div');
  quick.className = 'cnl-home-quick';
  ['#createWithAiHomeBtn', '#aiSettingsHomeBtn'].forEach(selector => {
    const button = cnl$(selector);
    if (button) quick.appendChild(button);
  });

  // Built rather than reparented like the two above: the app has no home-screen
  // flashcard button to move. Its own gear sits inside the AI drawer, reachable only
  // in flashcard mode, which is where the scheduler's settings were stranded. Same
  // classes so all three match.
  const flashcards = document.createElement('button');
  flashcards.id = 'cnlFsrsHomeBtn';
  flashcards.type = 'button';
  flashcards.className = 'top-upload master-folder-button cnl-ai-settings-button';
  flashcards.setAttribute('aria-label', 'Flashcard settings');
  flashcards.textContent = 'Flashcard Settings';
  flashcards.addEventListener('click', cnlOpenFsrsPanel);
  quick.appendChild(flashcards);

  // Today's reading and reviewing close the landing, below the app's own
  // Previously Read / Previously Reviewed panels. Both are counted in headings,
  // because that is the granularity the activity log records.
  const stats = document.createElement('div');
  stats.className = 'cnl-home-stats';
  stats.append(
    cnlHomeStat('cnlStatRead', 'Read today'),
    cnlHomeStat('cnlStatReviewed', 'Reviewed today')
  );

  const landing = document.createElement('div');
  landing.id = 'cnlHomeLanding';
  landing.className = 'cnl-home-landing';
  landing.append(title, modes, quick);

  // The log panels move the same way the buttons do. The app repopulates
  // #cnlRecentRead and #cnlRecentReviewed on every render and finds them by id,
  // so it never notices which ancestor they hang off. Queried before the landing
  // is prepended, so this cannot match something inside the landing itself.
  const logs = home.querySelector('.cnl-home-activity');
  if (logs) landing.appendChild(logs);
  landing.appendChild(stats);

  // Prepended, so the switcher sits above the app's own heading, subject grid
  // and action row. Only #subjectGrid is emptied per render, so a sibling of it
  // survives every call to renderHomeScreen.
  home.prepend(landing);
}

/* ---------- flashcard settings panel ---------- */

// The five the scheduler reads, in the order a deck feels them: how well you want
// to remember, how much arrives, how far a known card can drift, what a lapse costs
// and how deep the due queue is allowed to go. Each hint says what moving it does
// rather than naming the field, which is what the drawer's bare labels leave out.
const CNL_FSRS_FIELDS = [
  { key: 'desiredRetention', name: 'Desired retention', hint: 'How reliably a card should come back to you',
    options: [[0.9, '0.90 — wider gaps'], [0.91, '0.91'], [0.92, '0.92 — exam pace']] },
  { key: 'newCardsPerDay', name: 'New cards per day', hint: 'Unseen cards a deck offers at one sitting',
    options: [[20, '20'], [30, '30'], [40, '40']] },
  { key: 'maxIntervalDays', name: 'Maximum interval', hint: 'The longest gap a well-known card can reach',
    options: [[90, '90 days'], [180, '180 days'], [365, '365 days']] },
  { key: 'relearningMinutes', name: 'Lapse step', hint: 'How soon a card rated Again comes back',
    options: [[5, '5 minutes'], [10, '10 minutes'], [20, '20 minutes'], [30, '30 minutes']] },
  { key: 'maxReviewsPerDay', name: 'Reviews per day', hint: 'Ceiling on the due queue, oldest first',
    options: [[100, '100'], [200, '200'], [500, '500'], [9999, 'Unlimited']] }
];

const CNL_FSRS_BLURB = 'These set how the scheduler spaces every deck in the library.';
const CNL_FSRS_IDLE = 'Changes apply to a deck the next time it is opened.';

function cnlInstallFsrsPanel() {
  if (cnl$('#cnlFsrsBackdrop')) return;

  const backdrop = document.createElement('div');
  backdrop.id = 'cnlFsrsBackdrop';
  backdrop.className = 'folder-modal-backdrop';
  backdrop.setAttribute('role', 'dialog');
  backdrop.setAttribute('aria-modal', 'true');
  backdrop.setAttribute('aria-labelledby', 'cnlFsrsTitle');

  const modal = document.createElement('div');
  modal.className = 'folder-modal cnl-fsrs-modal';

  const title = document.createElement('h2');
  title.id = 'cnlFsrsTitle';
  title.textContent = 'Flashcard Settings';

  const blurb = document.createElement('p');
  blurb.textContent = CNL_FSRS_BLURB;

  const grid = document.createElement('div');
  grid.className = 'cnl-fsrs-grid';
  CNL_FSRS_FIELDS.forEach(field => {
    // The AI settings row's own classes, so the border, the small capitals label and
    // the select are the ones the dialog beside this already uses. Only the column
    // count differs, and .cnl-fsrs-row is what changes it.
    const row = document.createElement('div');
    row.className = 'cnl-ai-setting-row cnl-fsrs-row';

    const name = document.createElement('div');
    name.className = 'cnl-ai-setting-name';
    name.textContent = field.name;

    const hint = document.createElement('span');
    hint.className = 'cnl-fsrs-hint';
    hint.textContent = field.hint;

    const select = document.createElement('select');
    select.id = `cnlFsrs_${field.key}`;
    field.options.forEach(pair => {
      const option = document.createElement('option');
      option.value = String(pair[0]);
      option.textContent = pair[1];
      select.appendChild(option);
    });

    const label = document.createElement('label');
    label.setAttribute('for', select.id);
    label.append(hint, select);

    row.append(name, label);
    grid.appendChild(row);
  });

  const status = document.createElement('p');
  status.id = 'cnlFsrsStatus';
  status.className = 'cnl-ai-settings-help';
  status.textContent = CNL_FSRS_IDLE;

  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.className = 'folder-btn';
  cancel.textContent = 'Cancel';

  const save = document.createElement('button');
  save.type = 'button';
  save.className = 'folder-btn primary';
  save.textContent = 'Save Settings';

  const actions = document.createElement('div');
  actions.className = 'folder-modal-actions';
  actions.append(cancel, save);

  modal.append(title, blurb, grid, status, actions);
  backdrop.appendChild(modal);
  document.body.appendChild(backdrop);

  const close = () => backdrop.classList.remove('show');
  cancel.addEventListener('click', close);
  backdrop.addEventListener('click', event => { if (event.target === backdrop) close(); });
  // Capture, and only while this dialog is the one showing, so the app's own Escape
  // handling of its dialogs is left alone.
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && backdrop.classList.contains('show')) close();
  }, true);

  save.addEventListener('click', () => {
    const next = {};
    CNL_FSRS_FIELDS.forEach(field => {
      const select = cnl$(`#cnlFsrs_${field.key}`);
      const wanted = Number(select ? select.value : NaN);
      const known = field.options.some(pair => pair[0] === wanted);
      next[field.key] = known ? wanted : CNL_FSRS_DEFAULT[field.key];
    });

    cnlPrefs = { ...cnlPrefs, fsrs: next };
    cnlSavePrefs();
    cnlSyncFsrsToApp();

    // The toast rather than the status line: this closes the dialog, and the line is
    // reset on every reopen, so nothing written to it would ever be read. A push that
    // fails is debounced 400ms behind this and overwrites it, which puts the
    // correction second rather than leaving the user with a save that did not happen.
    cnlToast('Flashcard settings saved.');
    close();
  });
}

function cnlOpenFsrsPanel() {
  cnlInstallFsrsPanel();
  const fsrs = cnlPrefs.fsrs || CNL_FSRS_DEFAULT;
  CNL_FSRS_FIELDS.forEach(field => {
    const select = cnl$(`#cnlFsrs_${field.key}`);
    if (select) select.value = String(fsrs[field.key]);
  });
  const status = cnl$('#cnlFsrsStatus');
  if (status) status.textContent = CNL_FSRS_IDLE;
  cnl$('#cnlFsrsBackdrop')?.classList.add('show');
}

function cnlInstallRapidRevision() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlRapidRevision')) return;

  const back = document.createElement('button');
  back.type = 'button';
  back.id = 'cnlRapidBack';
  back.className = 'icon-btn';
  back.textContent = '\u2190';
  back.title = 'Back';

  const path = document.createElement('div');
  path.id = 'cnlRapidPath';
  path.className = 'cnl-rapid-path';

  const refresh = document.createElement('button');
  refresh.type = 'button';
  refresh.id = 'cnlRapidRefresh';
  refresh.className = 'icon-btn';
  refresh.textContent = '\u27f3';
  refresh.title = 'Refresh saved posters';

  const bar = document.createElement('div');
  bar.className = 'cnl-rapid-bar';
  bar.append(back, path, refresh);

  const body = document.createElement('div');
  body.id = 'cnlRapidBody';
  body.className = 'cnl-rapid-body';

  const panel = document.createElement('section');
  panel.id = 'cnlRapidRevision';
  panel.className = 'cnl-rapid';
  panel.append(bar, body);

  // setAppView hides #headerBackBtn and #headerHomeBtn on the home tab, so Rapid
  // Revision brings its own way out. Appended last: it is shown on its own and the
  // app's panels are hidden, so the order in the DOM is never seen.
  home.appendChild(panel);
}

function cnlRapidBack() {
  if (cnlRapidDoc) { cnlRapidDoc = null; cnlRapidRender(); return; }
  if (cnlRapidSubject) { cnlRapidSubject = null; cnlRapidRender(); return; }
  cnlSetHomeMode(CNL_HOME_LANDING);
}

/* ---------- Performance ---------- */

// The two halves of this report are not symmetric and the view says so rather than
// implying a history the store does not keep. A quiz attempt is a dated event, so the
// quiz side can show a real trend. A flashcard record holds each card's current state
// and the single time it was last reviewed, so that side has accurate lifetime totals
// and an accurate count for today but no series at all: a card reviewed on nine
// earlier days and again today reports today alone. Nothing here draws the days that
// were never stored, and the caption under the flashcard half says as much out loud.

function cnlPerfPercent(ratio) {
  // null comes back when there was nothing to divide by, and it is kept distinct from
  // zero on purpose: no quizzes taken yet is not the same statement as every quiz
  // failed, and a dash is the only honest way to show the difference.
  return ratio == null ? '\u2014' : `${Math.round(Number(ratio) * 100)}%`;
}

function cnlPerfDays(value) {
  const days = Number(value);
  return Number.isFinite(days) ? `${Math.round(days * 10) / 10}d` : '\u2014';
}

// The app's own relative-time wording, so "3d ago" here means what it already means on
// the landing's activity panels. That helper reads an ISO string while the store's
// timestamps are epoch milliseconds, so the conversion happens here rather than asking
// the server for a second format of the same instant.
function cnlPerfAgo(ms) {
  const at = Number(ms);
  if (!Number.isFinite(at) || at <= 0) return '';
  return cnlRelativeActivityTime(new Date(at).toISOString());
}

function cnlPerfStamp(value) {
  const when = new Date(value);
  return Number.isNaN(when.getTime())
    ? ''
    : when.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
}

function cnlPerfTile(value, label, hint) {
  // The landing's own stat tile class, so these numbers match the two it already shows
  // rather than introducing a second kind of box for the same job.
  const tile = document.createElement('div');
  tile.className = 'cnl-home-stat cnl-perf-tile';

  const number = document.createElement('b');
  number.textContent = String(value);

  const name = document.createElement('span');
  name.textContent = label;
  tile.append(number, name);

  if (hint) {
    const sub = document.createElement('span');
    sub.className = 'cnl-perf-hint';
    sub.textContent = hint;
    tile.appendChild(sub);
  }
  return tile;
}

function cnlPerfTiles() {
  const row = document.createElement('div');
  row.className = 'cnl-perf-tiles';
  return row;
}

function cnlPerfSection(title, note) {
  const section = document.createElement('section');
  section.className = 'cnl-perf-section';

  const heading = document.createElement('h3');
  heading.className = 'cnl-perf-heading';
  heading.textContent = title;
  section.appendChild(heading);

  if (note) {
    const caption = document.createElement('p');
    caption.className = 'cnl-perf-note';
    caption.textContent = note;
    section.appendChild(caption);
  }
  return section;
}

function cnlPerfSubhead(text) {
  const heading = document.createElement('h4');
  heading.className = 'cnl-perf-subhead';
  heading.textContent = text;
  return heading;
}

// One bar for the accuracy series rather than a row of numbers: the shape of the
// fortnight is what a trend is for, and reading it off fourteen percentages is work.
function cnlPerfSeries(days) {
  const wrap = document.createElement('div');
  wrap.className = 'cnl-perf-series';

  days.forEach(row => {
    const column = document.createElement('div');
    column.className = 'cnl-perf-day';

    const accuracy = row.accuracy == null ? 0 : Number(row.accuracy);
    const bar = document.createElement('div');
    bar.className = 'cnl-perf-bar';
    // A percentage of its own track, so the series scales with the column it lands in
    // and no maximum ever has to be told to it.
    bar.style.setProperty('--cnl-fill', `${Math.round(accuracy * 100)}%`);

    const detail = `${cnlPerfPercent(row.accuracy)} \u00b7 ${row.correct} of ${row.questions} questions`
      + ` \u00b7 ${cnlCount(row.attempts, 'quiz')}`;
    bar.title = `${row.day}: ${detail}`;

    const label = document.createElement('span');
    label.className = 'cnl-perf-day-label';
    // MM-DD out of the stored YYYY-MM-DD. The year is the same for every column a
    // fortnight can hold, so showing it fourteen times would say nothing.
    label.textContent = String(row.day || '').slice(5);
    label.title = `${row.day}: ${detail}`;

    column.append(bar, label);
    wrap.appendChild(column);
  });
  return wrap;
}

function cnlPerfQuizRows(recent) {
  const list = document.createElement('div');
  list.className = 'cnl-perf-list';

  recent.forEach(item => {
    const row = document.createElement('div');
    row.className = 'cnl-perf-row';

    const when = document.createElement('span');
    when.className = 'cnl-perf-when';
    when.textContent = cnlPerfAgo(item.at) || String(item.day || '');

    const what = document.createElement('span');
    what.className = 'cnl-perf-what';
    what.textContent = item.scopeLabel
      ? `${item.displayName} \u00b7 ${item.scopeLabel}`
      : item.displayName;
    what.title = what.textContent;

    const score = document.createElement('b');
    score.className = 'cnl-perf-score';
    score.textContent = `${item.score}/${item.total}`;

    const pct = document.createElement('span');
    pct.className = 'cnl-perf-pct';
    pct.textContent = cnlPerfPercent(item.accuracy);

    row.append(when, what, score, pct);
    list.appendChild(row);
  });
  return list;
}

// The three card states as one stacked bar. A single hue getting darker as a card
// progresses, because that is what the split means: new, then learning, then in review.
const CNL_PERF_STATES = [['new', 'New'], ['learning', 'Learning'], ['mature', 'In review']];

function cnlPerfSplit(cards) {
  const total = Math.max(1, Number(cards.cards) || 0);

  const bar = document.createElement('div');
  bar.className = 'cnl-perf-split-bar';
  CNL_PERF_STATES.forEach(pair => {
    const count = Number(cards[pair[0]]) || 0;
    if (!count) return;
    const slice = document.createElement('span');
    slice.className = `cnl-perf-slice cnl-perf-${pair[0]}`;
    slice.style.width = `${(count / total) * 100}%`;
    slice.title = `${pair[1]}: ${cnlCount(count, 'card')}`;
    bar.appendChild(slice);
  });

  const legend = document.createElement('div');
  legend.className = 'cnl-perf-legend';
  CNL_PERF_STATES.forEach(pair => {
    const chip = document.createElement('span');
    chip.className = 'cnl-perf-chip';
    const dot = document.createElement('i');
    dot.className = `cnl-perf-dot cnl-perf-${pair[0]}`;
    chip.append(dot, document.createTextNode(
      `${pair[1]} ${cnlCount(Number(cards[pair[0]]) || 0, 'card')}`));
    legend.appendChild(chip);
  });

  const wrap = document.createElement('div');
  wrap.className = 'cnl-perf-split';
  wrap.append(bar, legend);
  return wrap;
}

function cnlPerfDeckTable(decks) {
  const table = document.createElement('table');
  table.className = 'cnl-perf-table';

  const head = document.createElement('thead');
  const headRow = document.createElement('tr');
  ['Deck', 'Cards', 'Due', 'New', 'Learning', 'In review', 'Retention'].forEach((name, index) => {
    const cell = document.createElement('th');
    cell.scope = 'col';
    cell.textContent = name;
    if (index > 0) cell.className = 'cnl-perf-num';
    headRow.appendChild(cell);
  });
  head.appendChild(headRow);

  const body = document.createElement('tbody');
  decks.forEach(deck => {
    const row = document.createElement('tr');

    const name = document.createElement('th');
    name.scope = 'row';
    // A note can hold more than one deck - one per heading and one for the whole
    // document - so the scope is what tells two rows with the same note apart.
    name.textContent = deck.scopeLabel && deck.scopeLabel !== deck.displayName
      ? `${deck.displayName} \u00b7 ${deck.scopeLabel}`
      : deck.displayName;
    name.title = name.textContent;
    row.appendChild(name);

    [deck.cards, deck.due, deck.new, deck.learning, deck.mature, cnlPerfPercent(deck.retention)]
      .forEach(value => {
        const cell = document.createElement('td');
        cell.className = 'cnl-perf-num';
        cell.textContent = String(value == null ? '\u2014' : value);
        row.appendChild(cell);
      });

    body.appendChild(row);
  });

  table.append(head, body);
  return table;
}

function cnlPerfQuizSection(quiz) {
  const section = cnlPerfSection('Quizzes', null);
  const attempts = Number(quiz.attempts) || 0;

  if (!attempts) {
    section.appendChild(cnlEmptyPanel('No quiz results recorded yet.',
      'From now on every finished quiz is written down, one row per attempt. Quizzes '
      + 'taken before this tab existed were never stored, so there is nothing to show '
      + 'for them.'));
    return section;
  }

  const best = quiz.best || null;
  const last = quiz.last || null;
  const tiles = cnlPerfTiles();
  tiles.append(
    cnlPerfTile(cnlPerfPercent(quiz.accuracy), 'Accuracy',
      `${quiz.correct || 0} of ${quiz.questions || 0} questions right`),
    cnlPerfTile(String(attempts), 'Quizzes taken', `across ${cnlCount(quiz.notes, 'note')}`),
    cnlPerfTile(best ? `${best.score}/${best.total}` : '\u2014', 'Best',
      best ? best.displayName : ''),
    cnlPerfTile(last ? `${last.score}/${last.total}` : '\u2014', 'Last',
      last ? cnlPerfAgo(last.at) : '')
  );
  section.appendChild(tiles);

  const days = Array.isArray(quiz.days) ? quiz.days : [];
  if (days.length) {
    section.appendChild(cnlPerfSubhead(
      `Accuracy by day \u00b7 the last ${cnlCount(days.length, 'day')} with a quiz`));
    section.appendChild(cnlPerfSeries(days));
  }

  const recent = Array.isArray(quiz.recent) ? quiz.recent : [];
  if (recent.length) {
    section.appendChild(cnlPerfSubhead(attempts > recent.length
      ? `Recent quizzes \u00b7 newest ${recent.length} of ${attempts}`
      : 'Recent quizzes'));
    section.appendChild(cnlPerfQuizRows(recent));
  }
  return section;
}

function cnlPerfFlashcardSection(cards) {
  const section = cnlPerfSection('Flashcards',
    'Every card counted as it stands now, with the reviews it has had in total. A card '
    + 'keeps only the last time it was reviewed, so there is no day-by-day flashcard '
    + 'history to draw - the quizzes above do have one.');

  const total = Number(cards.cards) || 0;
  if (!total) {
    section.appendChild(cnlEmptyPanel('No flashcard decks saved yet.',
      'Generate flashcards in a note and save them. A deck is counted here from the '
      + 'moment it is saved, whether or not it has been reviewed.'));
    return section;
  }

  const tiles = cnlPerfTiles();
  tiles.append(
    cnlPerfTile(String(cards.due || 0), 'Due now', `${cnlCount(cards.deckCount, 'deck')} saved`),
    cnlPerfTile(String(total), 'Cards', `${cnlCount(cards.new, 'card')} never seen`),
    cnlPerfTile(cnlPerfPercent(cards.retention), 'Retention',
      `${cnlCount(cards.lapses, 'lapse')} of ${cnlCount(cards.reps, 'review')} rated Again`),
    cnlPerfTile(String(cards.reviewedToday || 0), 'Touched today',
      'Each card counted once'),
    cnlPerfTile(cnlPerfDays(cards.averageIntervalDays), 'Average gap',
      `Longest ${cnlPerfDays(cards.longestIntervalDays)}`)
  );
  section.appendChild(tiles);

  section.appendChild(cnlPerfSubhead('Where the cards are'));
  section.appendChild(cnlPerfSplit(cards));

  const rows = Array.isArray(cards.decks) ? cards.decks : [];
  if (rows.length) {
    const deckCount = Number(cards.deckCount) || rows.length;
    section.appendChild(cnlPerfSubhead(deckCount > rows.length
      ? `Decks, most due first \u00b7 ${rows.length} of ${deckCount}`
      : 'Decks, most due first'));
    section.appendChild(cnlPerfDeckTable(rows));
  }
  return section;
}

function cnlPerformanceRender() {
  const body = cnl$('#cnlPerfBody');
  if (!body) return;
  body.textContent = '';

  const stamp = cnl$('#cnlPerfStamp');
  if (stamp) stamp.textContent = cnlPerformance ? cnlPerfStamp(cnlPerformance.generatedAt) : '';

  if (!cnlPerformance) {
    body.appendChild(cnlEmptyPanel('Nothing to show yet.',
      'This report is worked out from the results saved in your library. Finish a quiz '
      + 'or review a deck and come back.'));
    return;
  }

  body.appendChild(cnlPerfQuizSection(cnlPerformance.quiz || {}));
  body.appendChild(cnlPerfFlashcardSection(cnlPerformance.flashcards || {}));
}

async function cnlRefreshPerformance(force) {
  // The summary reads a file per deck and per quiz record in the library, so entries
  // into the tab close together share one request the way the poster listing does.
  const now = Date.now();
  if (!force && now - cnlPerformanceFetchedAt < 1500) return;
  cnlPerformanceFetchedAt = now;

  let data = null;
  try {
    const res = await fetch('/api/performance', { cache: 'no-store' });
    if (res.ok) data = await res.json();
  } catch (_) { data = null; }

  // A failed request leaves the last good summary on screen. An emptied report would
  // read as "your results are gone", which is not what happened.
  if (!data) return;

  cnlPerformance = data;
  if (cnl$('#homeScreen')?.dataset.cnlHome === CNL_HOME_PERFORMANCE) cnlPerformanceRender();
}

function cnlInstallPerformance() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlPerformance')) return;

  const title = document.createElement('div');
  title.className = 'cnl-perf-path';
  title.textContent = 'Performance';

  const stamp = document.createElement('span');
  stamp.id = 'cnlPerfStamp';
  stamp.className = 'cnl-perf-stamp';

  const refresh = document.createElement('button');
  refresh.type = 'button';
  refresh.id = 'cnlPerfRefresh';
  refresh.className = 'icon-btn';
  refresh.textContent = '\u27f3';
  refresh.title = 'Recalculate from the saved results';

  const bar = document.createElement('div');
  bar.className = 'cnl-perf-bar';
  bar.append(title, stamp, refresh);

  const body = document.createElement('div');
  body.id = 'cnlPerfBody';
  body.className = 'cnl-perf-body';

  const panel = document.createElement('div');
  panel.id = 'cnlPerformance';
  panel.className = 'cnl-perf';
  panel.append(bar, body);

  // Appended after Rapid Revision and before the credit, which stays the last child of
  // #homeScreen so the signature lands below whichever state is showing.
  home.appendChild(panel);
}

// The closing credit, appended last so it is the last child of #homeScreen and
// therefore below whatever any of the four states is showing. An <img> rather
// than inlined paths: the artwork is a bundled asset like the fonts, and serving
// it keeps 23KB of path data out of every page this payload is spliced into.
function cnlInstallCredit() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlCredit')) return;
  const art = document.createElement('img');
  art.id = 'cnlCredit';
  art.className = 'cnl-credit';
  art.src = '/vendor/nerd-behind-this.svg';
  art.alt = 'Nerd behind this: Dr Nayan Yadav';
  home.appendChild(art);
}

let cnlHomeInstalled = false;

function cnlInstallHome() {
  if (cnlHomeInstalled) return;
  cnlInstallHomeLanding();
  cnlInstallFsrsPanel();
  cnlInstallRapidRevision();
  cnlInstallPerformance();
  cnlInstallCredit();
  if (!cnl$('#cnlHomeBack') || !cnl$('#cnlHomeDeepDive') || !cnl$('#cnlHomeRapidRevision')) return;
  if (!cnl$('#cnlHomePerformance') || !cnl$('#cnlPerformance')) return;
  cnlHomeInstalled = true;

  // HOME goes straight to the landing, where the AI controls and the log live.
  // Rapid Revision's own back arrow is different: it steps out of a chapter,
  // then a subject, and only then leaves the mode.
  cnl$('#cnlHomeBack').addEventListener('click', () => cnlSetHomeMode(CNL_HOME_LANDING));
  cnl$('#cnlHomeDeepDive').addEventListener('click', () => cnlSetHomeMode(CNL_HOME_DEEP));
  cnl$('#cnlHomeRapidRevision').addEventListener('click', () => {
    cnlSetHomeMode(CNL_HOME_RAPID);
    cnlRefreshHomePosters(true);
  });
  // No fetch here: entering the mode recalculates inside cnlSetHomeMode, which is what
  // makes the summary show a quiz that was finished a moment ago.
  cnl$('#cnlHomePerformance').addEventListener('click',
    () => cnlSetHomeMode(CNL_HOME_PERFORMANCE));
  cnl$('#cnlRapidBack').addEventListener('click', cnlRapidBack);
  cnl$('#cnlRapidRefresh').addEventListener('click', () => cnlRefreshHomePosters(true));
  cnl$('#cnlPerfRefresh').addEventListener('click', () => cnlRefreshPerformance(true));

  cnlSetHomeMode(CNL_HOME_LANDING);
  cnlRefreshHomePosters(true);
}

function cnlRapidRender() {
  const body = cnl$('#cnlRapidBody');
  if (!body) return;
  body.textContent = '';

  // A subject or chapter can leave the listing between renders - its last poster
  // deleted, or its note moved - so a stale selection steps back a level rather
  // than showing an empty screen with no way to read why.
  let group = null;
  if (cnlRapidSubject) {
    group = cnlHomePosters.subjects.find(g => g.subject === cnlRapidSubject) || null;
    if (!group) { cnlRapidSubject = null; cnlRapidDoc = null; }
  }

  let chapter = null;
  if (cnlRapidDoc && group) {
    chapter = group.documents.find(d => d.doc === cnlRapidDoc) || null;
    if (!chapter) cnlRapidDoc = null;
  }

  if (!group) { cnlRapidRenderSubjects(body); return; }
  if (!chapter) { cnlRapidRenderChapters(body, group); return; }
  cnlRapidRenderPosters(body, group, chapter);
}

function cnlRapidRenderSubjects(body) {
  cnlRapidSetPath([]);
  const groups = cnlHomePosters.subjects;
  if (!groups.length) {
    body.appendChild(cnlEmptyPanel('No saved posters yet.',
      'Create a poster in any note and its subject folder appears here.'));
    return;
  }

  const grid = document.createElement('div');
  grid.className = 'subject-grid';
  groups.forEach(group => {
    // The app's own subject cards, so Rapid Revision reads as the same library and not
    // a second one. They carry no edit or delete actions: a saved poster follows
    // its note, so deleting the note is what removes it.
    const card = document.createElement('article');
    card.className = 'subject-card';

    const inner = document.createElement('div');
    const icon = document.createElement('div');
    icon.className = 'subject-icon';
    icon.textContent = subjectInitial(group.subject);
    const name = document.createElement('div');
    name.className = 'subject-name';
    name.textContent = group.subject;
    const count = document.createElement('div');
    count.className = 'subject-count';
    count.textContent = `${cnlCount(group.posters, 'poster')} in ${cnlCount(group.documents.length, 'chapter')}`;

    inner.append(icon, name, count);
    card.appendChild(inner);
    card.addEventListener('click', () => { cnlRapidSubject = group.subject; cnlRapidRender(); });
    grid.appendChild(card);
  });
  body.appendChild(grid);
}

function cnlRapidRenderChapters(body, group) {
  cnlRapidSetPath([group.subject]);

  const grid = document.createElement('div');
  grid.className = 'chapter-grid';
  group.documents.forEach(chapter => {
    const card = document.createElement('article');
    card.className = 'chapter-card';

    // The card is named after the note that holds the main text, and the eyebrow
    // is the poster count rather than the app's "Chapter N": numbering here would
    // only be the order of whichever notes happen to have posters.
    const eyebrow = document.createElement('div');
    eyebrow.className = 'chapter-number';
    eyebrow.textContent = cnlCount(chapter.posters.length, 'poster');

    const name = document.createElement('div');
    name.className = 'chapter-name';
    name.textContent = chapter.displayName;

    const meta = document.createElement('div');
    meta.className = 'chapter-meta';
    const saved = cnlLatestSave(chapter.posters);
    meta.textContent = saved ? `Last saved ${cnlDayOf(saved)}` : 'Saved date not recorded';

    card.append(eyebrow, name, meta);
    card.addEventListener('click', () => { cnlRapidDoc = chapter.doc; cnlRapidRender(); });
    grid.appendChild(card);
  });
  body.appendChild(grid);
}

function cnlRapidRenderPosters(body, group, chapter) {
  cnlRapidSetPath([group.subject, chapter.displayName]);

  const list = document.createElement('div');
  list.className = 'cnl-rapid-list';

  // Already ordered by heading position on the server, which is the order the
  // headings have in the note, so the list is not sorted again here.
  chapter.posters.forEach(ref => {
    // A row, not a button: a poster can be renamed and deleted from here, and a
    // button cannot contain one. The thing that opens the poster keeps the class
    // the stylesheet already styles.
    const rowWrap = document.createElement('div');
    rowWrap.className = 'cnl-rapid-row';

    const row = document.createElement('button');
    row.type = 'button';
    row.className = 'cnl-rapid-item';

    const name = document.createElement('span');
    name.className = 'cnl-rapid-item-name';
    name.textContent = ref.title || ref.scopeLabel || 'Poster';

    const meta = document.createElement('span');
    meta.className = 'cnl-rapid-item-meta';
    const bits = [];
    if (ref.headingIndex == null) bits.push('Whole document');
    if (ref.savedAt) bits.push(`Saved ${cnlDayOf(ref.savedAt)}`);
    if (ref.provider) bits.push(String(ref.provider));
    meta.textContent = bits.join(' \u00b7 ');

    row.append(name, meta);
    row.addEventListener('click', () => cnlRapidOpen(ref));

    const actions = document.createElement('div');
    actions.className = 'cnl-rapid-actions';

    const rename = document.createElement('button');
    rename.type = 'button';
    rename.className = 'card-action cnl-poster-rename';
    rename.title = 'Rename poster';
    rename.textContent = '\u270e';
    rename.addEventListener('click', () => cnlPosterRename(ref, name));

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'card-action danger cnl-poster-delete';
    remove.title = 'Delete poster';
    remove.textContent = '\u00d7';
    remove.addEventListener('click', () => cnlPosterDelete(ref, rowWrap));

    actions.append(rename, remove);
    rowWrap.append(row, actions);
    list.appendChild(rowWrap);
  });

  body.appendChild(list);
}

/* Renaming and deleting a poster are offered here and nowhere else. A poster is
   study data this app wrote, so unlike a note in data\files it is the user's to
   change; and Rapid Revision is the only place that lists posters one by one, so
   it is the only place with a row to hang the controls on. */

async function cnlPosterRename(ref, label) {
  const current = ref.title || ref.scopeLabel || 'Poster';
  const next = prompt(
    'Rename this poster\n\nOnly the name it is listed under changes. '
    + 'It stays attached to the same part of the same note.',
    current);
  if (next == null) return;

  const clean = String(next).trim();
  if (!clean || clean === current) return;

  try {
    const res = await cnlPostJson('/api/poster', {
      op: 'rename',
      doc: ref.doc,
      documentKey: ref.documentKey,
      scope: ref.scopeKey,
      title: clean
    });
    ref.title = res.title;
    label.textContent = res.title;
    cnlToast('Renamed to ' + res.title);
  } catch (err) {
    cnlFail(err);
  }
}

async function cnlPosterDelete(ref, row) {
  const name = ref.title || ref.scopeLabel || 'Poster';
  const ok = confirm('Move the poster \u201c' + name + '\u201d to the trash folder?\n\n'
    + 'It goes to data\\trash, so you can restore it from Explorer. '
    + 'The note it was made from is not touched.');
  if (!ok) return;

  try {
    await cnlPostJson('/api/poster', {
      op: 'delete',
      doc: ref.doc,
      documentKey: ref.documentKey,
      scope: ref.scopeKey
    });
  } catch (err) {
    cnlFail(err);
    return;
  }

  row.remove();
  // Re-scanned rather than patched: the poster counts on the two levels above this
  // list, and the chapter and subject folders themselves once this was the last
  // poster in them, all come from the server's scan. cnlRefreshHomePosters re-renders
  // this view, and cnlRapidRender steps back a level when the selection has gone.
  await cnlRefreshHomePosters(true);
  cnlToast('Moved to data\\trash. Restore it from Explorer if that was a mistake.');
}

async function cnlRapidOpen(ref) {
  // The note is opened before the poster rather than the poster being shown on
  // its own, because Save, Review and the read/reviewed counts all hang off the
  // open document. Every note the desktop app serves lives in pendingDocuments
  // with its blob fetched on open, so that is where the poster's doc resolves.
  const record = pendingDocuments.find(p => p.serverRelativePath === ref.doc);
  if (!record) {
    cnlToast('That note is no longer in the library.');
    return;
  }

  // The heading level travels in the stored scope key, and the reader wants it
  // alongside the index to land on the right section.
  const level = /^h(\d)-/.exec(String(ref.scopeKey || ''));
  currentSubject = record.folderName || cnlRapidSubject;
  currentReaderDocKey = record.pendingKey;

  try {
    await openPendingDocument(record.pendingKey, ref.headingIndex, level ? Number(level[1]) : null);
  } catch (err) {
    cnlToast('Could not open that note.');
    return;
  }

  setAppView('reader');
  renderReaderSidebar(getCurrentReaderDocument() || record);

  const opened = await window.cnlOpenSavedPosterByRef?.(ref);
  if (!opened) cnlToast('That saved poster could not be loaded.');
}

async function cnlRefreshHomePosters(force) {
  // Home is rendered at launch and again on every visit, and the listing reads a
  // file per poster on the server, so back-to-back renders share one request.
  const now = Date.now();
  if (!force && now - cnlHomeFetchedAt < 1500) return;
  cnlHomeFetchedAt = now;

  let data = null;
  try {
    const res = await fetch('/api/posters', { cache: 'no-store' });
    if (res.ok) data = await res.json();
  } catch (_) { data = null; }

  // A failed request leaves the last good listing alone. An empty Rapid Revision would
  // read as "your posters are gone", which is not what happened.
  if (!data) return;

  cnlHomePosters = {
    today: data.today || { read: 0, reviewed: 0 },
    subjects: Array.isArray(data.subjects) ? data.subjects : []
  };
  cnlPaintHomeStats();
  if (cnl$('#homeScreen')?.dataset.cnlHome === CNL_HOME_RAPID) cnlRapidRender();
}

function cnlPaintHomeStats() {
  const read = cnl$('#cnlStatRead');
  const reviewed = cnl$('#cnlStatReviewed');
  if (read) read.textContent = String(cnlHomePosters.today.read || 0);
  if (reviewed) reviewed.textContent = String(cnlHomePosters.today.reviewed || 0);
}

function cnlWatchHomeScreen() {
  // Wrapped rather than observed: a poster auto-saves in the reader and has to be
  // in the listing the moment the user goes home, and renderHomeScreen is the one
  // place that knows they have.
  const original = renderHomeScreen;
  if (typeof original !== 'function' || original.cnlWrapsHome) return;

  const wrapped = function () {
    const result = original.apply(this, arguments);
    // The backstop for names that reach clinicalNotesFolders by any route other
    // than the two delete handlers, which clear up after themselves.
    cnlDropEmptySubjects();
    cnlRefreshHomePosters(false);
    return result;
  };
  wrapped.cnlWrapsHome = true;
  renderHomeScreen = wrapped;
}

function cnlInit() {
  cnlInstallPosterButtons();
  cnlInstallPosterMenu();
  cnlInstallMoreMenu();
  cnlInstallAiNoteSave();
  // After the More menu, so the outline toggle is appended to the right of it.
  cnlMoveSidebarToggle();
  cnlInstallTypeMenu();
  cnlStopNativeDrags();

  const observer = new MutationObserver(() => cnlTagCards());
  ['#subjectGrid', '#chapterGrid'].forEach(sel => {
    const el = cnl$(sel);
    if (el) observer.observe(el, { childList: true });
  });
  cnlTagCards();
}

// Not deferred to DOMContentLoaded. This script is spliced into a <script> that
// sits inside <body>, so document.body already exists, and applying the classes
// now puts them on body before the first note is painted - waiting would let the
// reader flash in the wrong typography on every launch.
cnlApplyPrefs();
cnlWatchViewClasses();
// Not awaited. The defaults are already on the page, so the reader is usable at
// once and whatever the user chose last lands a moment later.
cnlLoadPrefs();
// Installed now for the same reason: the first note can be rendered long before
// DOMContentLoaded handlers run. The assignment reaches the app's own scope -
// this payload is a nested IIFE, so renderDocumentBlob resolves outward.
cnlWatchRender();
// Wrapped here for the same reason. The library load that renders the home tab is
// a fetch, so it cannot run until this synchronous payload has finished, and the
// wrapper is in place before the first render rather than after it.
cnlWatchHomeScreen();
// Built here rather than at DOMContentLoaded: #homeScreen is already in the markup
// above, and waiting would let the app's own home tab paint in full before the
// landing hides it - a visible jump on every launch.
cnlInstallHome();

if (document.readyState === 'loading') {
  document.addEventListener('DOMContentLoaded', cnlInit);
} else {
  cnlInit();
}

})();
"""


# The conditional-spacing pass has to step over the same blocks the Relaxed spec
# hides, so it is handed the spec's own selectors instead of a copy of them. One
# string literal holding a selector list: Element.matches accepts a list and
# matches if any part of it does.
SAVE_JS = _fill(
    SAVE_JS,
    "{{CNL_BLANK_BLOCK}}",
    json.dumps(", ".join(BLANK_BLOCK_SELECTORS)),
)


# SAVE_JS is spliced inside the app's outer IIFE precisely so it can reach state
# that is never exposed on window. That reach is the one part of the payload a
# browser cannot fail loudly: if a future export renames any of these, the note
# still renders and the feature just quietly stops working. So the build asserts
# them instead. Each must occur exactly once in assets/app.html.
APP_SCOPE_ANCHORS = (
    # The DOCX blob an AI note is saved from lives on a record in this list.
    "let pendingDocuments = [];",
    # Wrapped so Word header rows can be marked on the tables it just built.
    "async function renderDocumentBlob(",
    # The wrapper reads the freshly built root and the prototype off this.
    "return {root,proto};",
    # proto.document is the already-parsed word/document.xml, which is what makes
    # re-unzipping the note unnecessary.
    "req('word/document.xml')",
    # The whole empty-entry test. A rename would be caught by cnlSubjectIsEmpty's
    # try/catch and quietly leave every empty card on screen.
    "function docsForSubject(subject){",
    # How the prune reads the stored folder names; there is no setter to anchor to.
    "function getSavedFolders(){",
)
