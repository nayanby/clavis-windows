"""Desktop-only save features, injected at build time by html_transform.

This module holds a JavaScript payload as a string. It is spliced into the app's
outer IIFE rather than added as a separate script tag, because saving an
AI-generated note needs the in-memory DOCX blob the app already holds, which is
not exposed on window.

Everything else works from the DOM and the local server, so a future HTML export
that renames a private variable degrades one feature instead of breaking the page.

Adds three things: AI notes save into data/files/My Notes, with rename and delete
on the cards of both writable note folders; the poster's Print button becomes
Save as PDF beside an icon-only image button; each note's download button becomes
a menu of an icon-only snapshot, Word and PDF. PDF and PNG are rendered
server-side by headless Edge, so exports match the screen and need neither
internet nor a new dependency.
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

const CNL_MY_SUBJECT = 'My Notes';
const CNL_AI_SUBJECT = 'AI Notes';

/* The two folders the app may write to. My Notes is where a generated note is
   saved; AI Notes is the earlier destination, kept writable because live
   libraries hold notes there that can still be renamed or trashed.

   Resolved case-insensitively: Windows folders are case-insensitive and the
   library scanner reports a subject with the casing it happens to have on disk,
   so a library whose folder reads "AI notes" has to reach the same handler as
   one spelled "AI Notes". cnlWritableSubject answers with the canonical
   spelling, which is what the server's allow-list is keyed on. Everything the
   app itself compares - docsForSubject, the saved folder list, pendingDocuments
   - keeps using the string exactly as it was observed, because those all match
   with === and would silently miss a case-corrected name. */
const CNL_WRITABLE_SUBJECTS = [CNL_MY_SUBJECT, CNL_AI_SUBJECT];

function cnlWritableSubject(name) {
  const key = String(name || '').trim().toLowerCase();
  return CNL_WRITABLE_SUBJECTS.find(s => s.toLowerCase() === key) || null;
}

const cnl$ = (sel, root) => (root || document).querySelector(sel);
const cnl$$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

/* Original Consumer PNG artwork, shared by every desktop surface. */
function cnlPngIcon(name) {
  return '<img class="cnl-ui-icon" src="/icons/consumer/art_' + name + '.png" alt="" aria-hidden="true" draggable="false">';
}
const CNL_IMAGE_ICON = cnlPngIcon('image');
const CNL_SNAPSHOT_ICON = cnlPngIcon('snapshot');
const CNL_FLASH_ICON = cnlPngIcon('flashcards');
const CNL_QUIZ_ICON = cnlPngIcon('quiz');
const CNL_PEN_ICON = cnlPngIcon('pen');
const CNL_SLIDES_ICON = cnlPngIcon('book');
const CNL_UNDO_ICON = cnlPngIcon('undo');
const CNL_REDO_ICON = cnlPngIcon('redo');
const CNL_OUTLINE_ICON = cnlPngIcon('outline');
const CNL_MENU_ICON = cnlPngIcon('menu');
const CNL_PREV_ICON = cnlPngIcon('left');
const CNL_NEXT_ICON = cnlPngIcon('right');

function cnlMarkPillIcon(btn, svg, label, title) {
  if (!btn) return;
  btn.classList.add('cnl-pill-icon');
  btn.setAttribute('aria-label', label);
  btn.title = title || label;
  btn.innerHTML = svg;
}

function cnlMarkStudyIcon(btn, svg, label) {
  if (!btn) return;
  btn.classList.add('study-top-icon', 'cnl-tool-icon');
  btn.setAttribute('aria-label', label);
  if (!btn.getAttribute('title')) btn.title = label;
  btn.innerHTML = svg;
}

function cnlInstallStudyIcons() {
  cnlMarkStudyIcon(cnl$('#aiPosterTopBtn'), CNL_SNAPSHOT_ICON, 'Snapshot');
  cnlMarkStudyIcon(cnl$('#aiFlashcardsTopBtn'), CNL_FLASH_ICON, 'Flashcards');
  cnlMarkStudyIcon(cnl$('#aiQuizTopBtn'), CNL_QUIZ_ICON, 'Quiz');
  cnlMarkStudyIcon(cnl$('#cnlSlidesTopBtn'), CNL_SLIDES_ICON, 'Slides');
  const slides = cnl$('#cnlSlidesTopBtn');
  if (slides) slides.title = 'Teaching slides for this heading';
}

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
  return cnl$$('style').map(s => s.textContent).join('\n')
    .replace(/url\((['"]?)\/(vendor|local-fonts)\//g,(_match,quote,folder)=>'url('+quote+location.origin+'/'+folder+'/');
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
    + (cnlPrefs.font || 'inter') + ' cnl-snapshot-font-' + (cnlPrefs.snapshotFont || 'averia');

  return '<!doctype html><html><head><meta charset="utf-8">'
    + fonts
    + '<style>' + cnlPageStyles() + '</style>'
    + '<style>' + (extraCss || '') + '</style>'
    // The app's own @media print block hides everything but the poster backdrop,
    // and --print-to-pdf renders with print media. This later, equal-specificity
    // rule keeps the exported page fully visible on paper.
    + '<style>@media print{body,body *{visibility:visible!important}'
    + 'html,body,#paper,.doc-root,.doc-block,.doc-p{'
    + '-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}}</style>'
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

async function cnlExportPdf(innerHtml, extraCss, baseName, width, height, outline) {
  const res = await fetch('/api/export', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      html: cnlStandaloneHtml(innerHtml, extraCss),
      format: 'pdf',
      width: width,
      height: height,
      outline: Array.isArray(outline) ? outline : []
    })
  });
  if (!res.ok) {
    let message = 'Could not create that file.';
    try { message = (await res.json()).error || message; } catch (_) {}
    throw new Error(message);
  }
  cnlDownloadBlob(await res.blob(), baseName + '.pdf');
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
    throw new Error('Open a snapshot first.');
  }
  const zoom = cnlCssZoom(page) || 1;
  const width = Math.max(320, Math.ceil(page.getBoundingClientRect().width / zoom));
  const height = Math.max(200, Math.ceil(page.scrollHeight || (page.getBoundingClientRect().height / zoom)));
  const extraCss = 'html,body{margin:0!important;padding:0!important;background:#fff!important}'
    + '#aiPosterBackdrop.cnl-export-static{position:static!important;display:block!important;'
    + 'width:auto!important;height:auto!important;min-height:0!important;overflow:visible!important;'
    + 'background:#fff!important}'
    + '.ai-poster-page{box-shadow:none!important;border-radius:0!important;margin:0!important;'
    + 'width:' + width + 'px!important;zoom:1!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}'
    + '@page{margin:8mm}';
  const clone = page.cloneNode(true);
  clone.style.zoom = '1';
  return {
    html: '<div id="aiPosterBackdrop" class="ai-poster-backdrop cnl-export-static">'
      + clone.outerHTML + '</div>',
    extraCss: extraCss,
    width: width,
    height: height
  };
}

function cnlPosterName() {
  const heading = cnl$('#aiPosterPage h1, #aiPosterPage h2, #aiPosterPage .ai-poster-title');
  return cnlSafeName(heading && heading.textContent, 'Snapshot ' + new Date().toISOString().slice(0, 10));
}

/* ---------- snapshot PDF: the master's own break rule ---------- */

/* A section stays on one page unless keeping it whole would leave 8+ body lines
   empty at the foot (then it may continue without repeating the head). Breaks
   fall only between whole bullets, never mid-bullet. With 3-7 leftover lines,
   only a Level-2 list may split, and only after its second Level-2 (needs 3+
   Level-2s). Tables and numbered items stay whole. A group heading travels with
   the first block under it.

   Ported from the master's poster-print.js, walked over this app's class names
   rather than the phone's .section / .doc-li, which this page does not have. */

const CNL_POSTER_PRINT_CSS = '@page{size:A4;margin:0}'
  + 'html,body{margin:0!important;padding:0!important;background:#fff!important;width:100%!important}'
  + '#aiPosterBackdrop.cnl-export-static{position:static!important;display:block!important;'
  + 'width:100%!important;height:auto!important;min-height:0!important;overflow:visible!important;'
  + 'background:#fff!important;padding:0!important;margin:0!important}'
  + '#aiPosterBackdrop.cnl-export-static .ai-poster-page,'
  + '#aiPosterBackdrop.cnl-export-static .ai-poster-page.paged{'
  + 'box-shadow:none!important;border-radius:0!important;margin:0 auto!important;'
  + 'width:100%!important;max-width:none!important;min-width:0!important;padding:0!important;'
  + 'background:transparent!important;-webkit-print-color-adjust:exact;print-color-adjust:exact}'
  + '.cnl-print-page{width:210mm;height:297mm;max-width:100%;margin:0 auto;'
  + 'padding:0.5cm 1cm 1cm;box-sizing:border-box;'
  + 'page-break-after:always;break-after:page;overflow:hidden;background:#fff}'
  + '.cnl-print-page:last-child{page-break-after:auto;break-after:auto}'
  + '.ai-poster-credit{display:block!important}';

function cnlPosterMm(n) {
  return (n * 96) / 25.4;
}

/* Master's snapshot credit: "Created with Cortex," then Play Store, PDF only.
   The four-colour mark is the Play badge the phone inlines as a data URL so the
   export still shows it offline. */
const CNL_PLAY_ICON = 'data:image/svg+xml,' + encodeURIComponent(
  '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
  + '<path fill="#34A853" d="M3 20.5v-17L14.5 12 3 20.5z"/>'
  + '<path fill="#FBBC04" d="M16.5 16.4 14.5 12l-11.5 8.5c.7.7 1.9.8 3.3.1z"/>'
  + '<path fill="#4285F4" d="M20.9 10.6c-.4-.2-6.4-3.7-6.4-3.7L12 12l2.5 4.4 6.4-3.7c1.1-.6 1.1-1.8 0-2.1z"/>'
  + '<path fill="#EA4335" d="M14.5 12 3 3.5C2.3 4 1.7 4.8 1.7 6.1v11.8C1.7 19.2 2.3 20 3 20.5z"/>'
  + '</svg>');

function cnlPosterCreditEl() {
  const el = document.createElement('div');
  el.className = 'ai-poster-credit';
  el.style.display = 'block';
  const brand = document.createElement('span');
  brand.className = 'brand';
  brand.textContent = 'Cortex';
  const icon = document.createElement('img');
  icon.className = 'play-icon';
  icon.alt = '';
  icon.src = CNL_PLAY_ICON;
  el.append('Created with ', brand, ',');
  el.appendChild(document.createElement('br'));
  el.append('Available on Play Store');
  el.appendChild(icon);
  return el;
}

function cnlPosterLineHeight(paper) {
  const probe = document.createElement('div');
  probe.textContent = 'Mg';
  probe.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;width:auto;'
    + 'font-size:var(--body-size);line-height:var(--body-lh)';
  (paper || document.body).appendChild(probe);
  const h = probe.getBoundingClientRect().height || 18;
  probe.remove();
  return h;
}

function cnlPosterMeasureNodes(nodes, width, paper) {
  const host = document.createElement('div');
  host.className = 'ai-poster-section-body';
  host.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;width:'
    + width + 'px;font:inherit';
  (paper || document.body).appendChild(host);
  const prefix = [0];
  nodes.forEach(node => {
    host.appendChild(node.cloneNode(true));
    prefix.push(host.scrollHeight);
  });
  host.remove();
  return prefix;
}

function cnlPosterMeasureEl(el, width, paper) {
  const host = document.createElement('div');
  host.style.cssText = 'position:absolute;left:-9999px;top:0;visibility:hidden;width:'
    + width + 'px';
  (paper || document.body).appendChild(host);
  host.appendChild(el.cloneNode(true));
  const h = host.scrollHeight;
  host.remove();
  return h;
}

function cnlPosterMakeItem(parts, splits, width, paper) {
  const prefix = cnlPosterMeasureNodes(parts, width, paper);
  return { parts, splits: splits || [], prefix, height: prefix[parts.length] };
}

function cnlPosterBulletCut(item, room) {
  let best = -1;
  item.splits.forEach(at => {
    if (at >= 1 && at < item.parts.length && item.prefix[at] <= room) best = at;
  });
  return best;
}

function cnlPosterSplitItem(item, cut, width, paper) {
  return [
    cnlPosterMakeItem(item.parts.slice(0, cut), [], width, paper),
    cnlPosterMakeItem(item.parts.slice(cut), [], width, paper),
  ];
}

function cnlPosterLiParts(li) {
  const parts = [];
  let nested = null;
  Array.from(li.children).forEach(child => {
    if (child.tagName === 'UL') nested = child;
  });
  const headLi = li.cloneNode(false);
  Array.from(li.childNodes).forEach(n => {
    if (n.nodeType === 1 && n.tagName === 'UL') return;
    headLi.appendChild(n.cloneNode(true));
  });
  const headUl = document.createElement('ul');
  headUl.appendChild(headLi);
  parts.push(headUl);
  if (nested) {
    Array.from(nested.children).forEach(child => {
      const wrap = document.createElement('ul');
      const sub = child.cloneNode(true);
      wrap.appendChild(sub);
      parts.push(wrap);
    });
  }
  const subCount = parts.length - 1;
  const splits = [];
  if (subCount >= 3) {
    for (let k = 3; k <= subCount; k++) splits.push(k);
  }
  return { parts, splits };
}

function cnlPosterCollectItems(body, width, paper) {
  const items = [];
  let pendingHead = null;

  function pushItem(item) {
    if (pendingHead) {
      const glued = [pendingHead].concat(item.parts);
      const splits = item.splits.map(s => s + 1);
      items.push(cnlPosterMakeItem(glued, splits, width, paper));
      pendingHead = null;
    } else {
      items.push(item);
    }
  }

  function walk(root) {
    Array.from(root.children).forEach(child => {
      if (child.classList.contains('ai-poster-flow') || child.classList.contains('ai-poster-group')) {
        walk(child);
        return;
      }
      if (child.classList.contains('ai-poster-subsection')) {
        pendingHead = child.cloneNode(true);
        return;
      }
      if (child.classList.contains('ai-poster-point-block')) {
        const li = child.querySelector(':scope > ul > li') || child.querySelector('li');
        if (li) {
          const pack = cnlPosterLiParts(li);
          pushItem(cnlPosterMakeItem(pack.parts, pack.splits, width, paper));
        }
        return;
      }
      if (child.tagName === 'UL' && !child.classList.contains('ai-poster-numbered')) {
        Array.from(child.children).forEach(li => {
          const pack = cnlPosterLiParts(li);
          pushItem(cnlPosterMakeItem(pack.parts, pack.splits, width, paper));
        });
        return;
      }
      if (child.tagName === 'OL' || child.classList.contains('ai-poster-numbered')) {
        Array.from(child.children).forEach(li => {
          const one = document.createElement('ol');
          one.className = child.className || 'ai-poster-numbered';
          one.appendChild(li.cloneNode(true));
          pushItem(cnlPosterMakeItem([one], [], width, paper));
        });
        return;
      }
      if (child.classList.contains('ai-poster-table-wrap')) {
        pushItem(cnlPosterMakeItem(
          Array.from(child.children).map(n => n.cloneNode(true)), [], width, paper));
        return;
      }
      if (child.classList.contains('ai-poster-table-title')) {
        const table = child.nextElementSibling;
        if (table && (table.tagName === 'TABLE' || table.classList.contains('ai-poster-table'))) {
          pushItem(cnlPosterMakeItem([child.cloneNode(true), table.cloneNode(true)], [], width, paper));
        } else {
          pushItem(cnlPosterMakeItem([child.cloneNode(true)], [], width, paper));
        }
        return;
      }
      if (child.tagName === 'TABLE' || child.classList.contains('ai-poster-table')) {
        const prev = child.previousElementSibling;
        if (prev && prev.classList.contains('ai-poster-table-title')) return;
        pushItem(cnlPosterMakeItem([child.cloneNode(true)], [], width, paper));
        return;
      }
      pushItem(cnlPosterMakeItem([child.cloneNode(true)], [], width, paper));
    });
  }

  walk(body);
  if (pendingHead) items.push(cnlPosterMakeItem([pendingHead], [], width, paper));
  return items;
}

function cnlPosterRunHeight(items) {
  return items.reduce((h, item) => h + item.height, 0);
}

function cnlPosterChunkHeight(headerH, bodyPad, items, withHeader) {
  return (withHeader ? headerH : 0) + bodyPad + cnlPosterRunHeight(items);
}

function cnlPosterBuildSection(sectionEl, items, withHeader) {
  const card = document.createElement('div');
  card.className = sectionEl.className;
  if (withHeader) {
    const head = sectionEl.querySelector('.ai-poster-section-head');
    if (head) card.appendChild(head.cloneNode(true));
  }
  const body = document.createElement('div');
  body.className = 'ai-poster-section-body';
  items.forEach(item => item.parts.forEach(part => body.appendChild(part.cloneNode(true))));
  card.appendChild(body);
  return card;
}

function cnlPosterPreparePrint(paper) {
  if (!paper) return 0;
  if (paper.dataset.paged === '1') return paper.querySelectorAll('.cnl-print-page').length;

  const pageW = cnlPosterMm(210);
  const pageH = cnlPosterMm(297);
  const padT = cnlPosterMm(5);
  const padB = cnlPosterMm(10);
  const padS = cnlPosterMm(10);
  const usable = pageH - padT - padB;
  const innerW = pageW - 2 * padS;
  const lineH = cnlPosterLineHeight(paper);
  const eightLines = 8 * lineH;
  const threeLines = 3 * lineH;
  const gap = cnlPosterMm(4.2);
  const contentW = innerW - 24;

  const title = paper.querySelector('.kd-title, .ai-poster-title');
  const footer = paper.querySelector('.ai-poster-footer');
  const sections = Array.from(paper.querySelectorAll('.ai-poster-section'));

  const pages = [[]];
  const used = [0];

  function addView(el, height) {
    pages[pages.length - 1].push(el);
    used[used.length - 1] += height;
  }

  if (title) addView(title.cloneNode(true), cnlPosterMeasureEl(title, innerW, paper));

  const credit = cnlPosterCreditEl();
  addView(credit, Math.max(cnlPosterMeasureEl(credit, innerW, paper), lineH * 2.5));

  sections.forEach(section => {
    const head = section.querySelector('.ai-poster-section-head');
    const body = section.querySelector('.ai-poster-section-body');
    if (!body) return;
    const headerH = head ? cnlPosterMeasureEl(head, innerW, paper) : 0;
    const bodyPad = 6 + 14;
    let rest = cnlPosterCollectItems(body, contentW, paper);
    let withHeader = true;

    while (rest.length) {
      const at = pages.length - 1;
      const space = usable - used[at];
      const air = pages[at].length ? gap : 0;
      const need = cnlPosterChunkHeight(headerH, bodyPad, rest, withHeader) + air;
      const pads = air + (withHeader ? headerH : 0) + bodyPad;
      const room = space - pads;
      let placed;
      let left;

      if (need <= space) {
        placed = rest;
        left = [];
      } else if (used[at] > 0 && space < eightLines) {
        const cut = space >= threeLines ? cnlPosterBulletCut(rest[0], room) : -1;
        if (cut < 1) {
          pages.push([]);
          used.push(0);
          continue;
        }
        const split = cnlPosterSplitItem(rest[0], cut, contentW, paper);
        placed = [split[0]];
        left = [split[1]].concat(rest.slice(1));
      } else {
        let acc = 0;
        let take = 0;
        for (let i = 0; i < rest.length; i++) {
          if (acc + rest[i].height > room) break;
          acc += rest[i].height;
          take = i + 1;
        }
        if (take === 0) {
          const cut2 = cnlPosterBulletCut(rest[0], room);
          if (cut2 >= 1) {
            const sp = cnlPosterSplitItem(rest[0], cut2, contentW, paper);
            placed = [sp[0]];
            left = [sp[1]].concat(rest.slice(1));
          } else if (used[at] > 0) {
            pages.push([]);
            used.push(0);
            continue;
          } else {
            placed = [rest[0]];
            left = rest.slice(1);
          }
        } else {
          placed = rest.slice(0, take);
          left = rest.slice(take);
        }
      }

      const card = cnlPosterBuildSection(section, placed, withHeader);
      let cardH = cnlPosterMeasureEl(card, innerW, paper);
      if (air > 0) {
        card.style.marginTop = air + 'px';
        cardH += air;
      }
      addView(card, cardH);
      rest = left;
      withHeader = false;
    }
  });

  if (footer) {
    const fh = cnlPosterMeasureEl(footer, innerW, paper);
    if (used[used.length - 1] + fh > usable && pages[pages.length - 1].length) {
      pages.push([]);
      used.push(0);
    }
    addView(footer.cloneNode(true), fh);
  }

  paper.innerHTML = '';
  paper.classList.add('paged');
  paper.dataset.paged = '1';
  pages.forEach(views => {
    const sheet = document.createElement('div');
    sheet.className = 'cnl-print-page';
    views.forEach(view => sheet.appendChild(view));
    paper.appendChild(sheet);
  });
  return pages.length;
}

function cnlPosterPdfTarget() {
  const page = cnl$('#aiPosterPage');
  if (!page || !page.innerHTML.trim()) {
    throw new Error('Open a snapshot first.');
  }

  /* Paginate a clone so the on-screen sheet never flashes the A4 pages. The
     clone sits inside the live backdrop, off-screen, so the snapshot's own
     type tokens and colours still apply while the break rule measures. */
  const clone = page.cloneNode(true);
  clone.style.zoom = '1';
  clone.style.position = 'absolute';
  clone.style.left = '-9999px';
  clone.style.top = '0';
  clone.style.visibility = 'hidden';
  page.parentNode.appendChild(clone);
  try {
    cnlPosterPreparePrint(clone);
    clone.style.position = '';
    clone.style.left = '';
    clone.style.top = '';
    clone.style.visibility = '';
    return {
      html: '<div id="aiPosterBackdrop" class="ai-poster-backdrop cnl-export-static">'
        + clone.outerHTML + '</div>',
      extraCss: CNL_POSTER_PRINT_CSS,
      width: Math.round(cnlPosterMm(210)),
      height: Math.round(cnlPosterMm(297)),
    };
  } finally {
    clone.remove();
  }
}

function cnlInstallPosterButtons() {
  const toolbar = cnl$('.ai-poster-toolbar-inner');
  if (!toolbar) return;

  // Visible here, not reader-only: the snapshot overlay is not the notes reader,
  // so the study-top Pen never appears while this toolbar is what the user has.
  if (!cnl$('#cnlPosterZoom')) {
    const zoom = cnlPageZoomControl('cnlPosterZoom', 'ai-poster-tool-btn');
    const before = cnl$('#cnlPosterPenBtn') || cnl$('#cnlPosterTypeBtn') || cnl$('#cnlPosterPdfBtn') || cnl$('#aiPosterPrint');
    if (before) toolbar.insertBefore(zoom, before);
    else toolbar.appendChild(zoom);
  }

  if (!cnl$('#cnlPosterPenBtn')) {
    const pen = cnlPenControl('cnlPosterPenBtn', 'cnlPosterPenMenu', 'ai-poster-tool-btn');
    const before = cnl$('#cnlPosterPdfBtn') || cnl$('#aiPosterPrint');
    if (before) toolbar.insertBefore(pen, before);
    else toolbar.appendChild(pen);
  }

  cnlInstallPosterTypeMenu();
  cnlPosterInkWatch();
  if (cnl$('#cnlPosterPdfBtn')) return;

  // The app binds window.print() to this earlier in its own script. Removing the
  // element is what actually takes the print option away.
  const printBtn = cnl$('#aiPosterPrint');
  if (printBtn) printBtn.remove();

  const pdf = document.createElement('button');
  pdf.id = 'cnlPosterPdfBtn';
  pdf.type = 'button';
  pdf.className = 'ai-poster-tool-btn primary';
  pdf.textContent = 'Save as PDF';

  pdf.addEventListener('click', () => cnlRunWithButton(pdf, 'Save as PDF', 'Making PDF\u2026', async () => {
    const t = cnlPosterPdfTarget();
    await cnlExport(t.html, t.extraCss, cnlPosterName(), 'pdf', t.width, t.height);
  }));

  toolbar.appendChild(pdf);

  const page = cnl$('#aiPosterPage');
  if (page && !page.cnlWatchesType) {
    page.cnlWatchesType = true;
    new MutationObserver(mutations => {
      // Ink canvases are children of this page. Counting them as content was
      // re-running type and re-syncing the pen on every stroke setup, which
      // reflowed the snapshot under the nib.
      const matter = mutations.some(m => {
        const nodes = [];
        m.addedNodes.forEach(n => nodes.push(n));
        m.removedNodes.forEach(n => nodes.push(n));
        return nodes.some(n => n.nodeType === 1
          && !(n.classList && n.classList.contains('cnl-ink-layer')));
      });
      if (!matter) return;
      cnlApplyPosterType();
      cnl$$('.ai-poster-flow', page).forEach(flow => flow.classList.add('one-col'));
      cnlPosterInkSync();
    }).observe(page, { childList: true });
  }
}

/* Where a snapshot's marks are filed.

   The note path plus the heading the snapshot covers, so two snapshots of the same
   note do not share a page of handwriting. The AI module holds both pieces and the
   desktop payload is spliced outside it, so the path comes through the getter that
   module exports rather than by reaching for a let it does not share. */
function cnlPosterInkKey() {
  if (typeof window.cnlPosterInkDoc === 'function') {
    try {
      const doc = window.cnlPosterInkDoc();
      if (doc) return String(doc);
    } catch (_) {}
  }
  let path = null;
  try {
    const record = (typeof getCurrentReaderDocument === 'function')
      ? getCurrentReaderDocument() : null;
    if (record && record.serverRelativePath) path = String(record.serverRelativePath);
  } catch (_) { path = null; }
  return path ? path + '::full' : null;
}

function cnlPosterInkSync() {
  const backdrop = cnl$('#aiPosterBackdrop');
  const page = cnl$('#aiPosterPage');
  if (!backdrop || !page) return;

  if (backdrop.classList.contains('show')) {
    cnlNoteZoomApply();
    cnlInkEnsureSurface();
    return;
  }

  if (!(cnlInkOverride && cnlInkOverride.scope === 'poster')) return;
  cnlInkSetOverride(null, null);
  cnlInkDetachLayers();
  if (cnlPdfState.doc) {
    const slot = cnlPdfState.slots[cnlPdfVisiblePage()] || cnlPdfState.slots[0];
    if (slot) cnlPdfInkActivate(slot);
  } else if (cnlNbState.open) {
    cnlInkEnsureSurface();
  } else {
    cnlInkOnRender();
  }
}

function cnlInkIsChrome(event) {
  const node = event && event.target;
  if (!node || !node.closest) return false;
  return !!node.closest(
    '.cnl-pen-wrap, .cnl-pen-menu, .ai-poster-toolbar, #cnlPosterTypeMenu, .cnl-nb-bar, .cnl-rapid-bar'
  );
}

function cnlPosterInkCatch(event) {
  if (!cnlInkState.tool || !cnlInkDraws(event) || cnlInkIsChrome(event)) return;
  const backdrop = cnl$('#aiPosterBackdrop');
  const page = cnl$('#aiPosterPage');
  if (!backdrop || !backdrop.classList.contains('show') || !page) return;
  if (!page.contains(event.target) && !cnlInkOver(page, event)) return;
  if (cnlInkState.host !== page) cnlInkEnsureSurface();
  if (cnlInkState.host === page) cnlInkDown(event);
}

function cnlPosterInkWatch() {
  const backdrop = cnl$('#aiPosterBackdrop');
  if (!backdrop || backdrop.cnlInkWatch) return;
  backdrop.cnlInkWatch = true;
  backdrop.addEventListener('pointerdown', cnlPosterInkCatch, true);
  new MutationObserver(cnlPosterInkSync)
    .observe(backdrop, { attributes: true, attributeFilter: ['class'] });
  cnlPosterInkSync();
}

/* ---------- poster: the three baked type tokens ---------- */

function cnlApplyPosterType() {
  const page = cnl$('#aiPosterPage');
  if (!page) return;
  const face = CNL_SNAPSHOT_FONTS[cnlPrefs.snapshotFont] || 'Arial';
  page.style.removeProperty('font-family');
  page.style.setProperty('--cnl-snapshot-body-font', '"'+face+'"');

  const delta=cnlPrefs.snapshotTextScale/1000;
  const line=cnlPrefs.snapshotLineScale/CNL_PREFS_DEFAULT.snapshotLineScale;
  const para=Math.SQRT2*cnlConsumerParagraphScale('snapshotParaScale');
  const bodyLh=1.3696*line;
  const bodySize=(12.25+delta)+'pt';
  const paraAir=(0.1*cnlPrefs.snapshotParaScale/1000)+'em';
  const tableSize=(10.25+delta)+'pt';
  page.style.setProperty('--cnl-snapshot-font-delta',String(delta*4/3)+'px');
  page.style.setProperty('--cnl-snapshot-heading-lh',String(1.125*line));
  page.style.setProperty('--cnl-snapshot-paragraph-gap',String(para));
  page.style.setProperty('--cnl-snapshot-prose-gap',8*para/1.4142125+'px');
  page.style.setProperty('--cnl-snapshot-bullet-gap',3*para/1.4142125+'px');
  if (page.style.getPropertyValue('--body-size') === bodySize
      && page.style.getPropertyValue('--body-lh') === String(bodyLh)
      && page.style.getPropertyValue('--para-air') === paraAir
      && page.style.getPropertyValue('--cnl-para-scale') === String(para)
      && page.style.getPropertyValue('--table-size') === tableSize) return;
  page.style.setProperty('--body-size', bodySize);
  page.style.setProperty('--body-lh', String(bodyLh));
  page.style.setProperty('--para-air', paraAir);
  page.style.setProperty('--cnl-para-scale', String(para));
  page.style.setProperty('--table-size', tableSize);
  page.style.setProperty('--cnl-poster-text', '1');
  page.style.setProperty('--cnl-poster-space', '1');
  page.style.setProperty('--cnl-poster-line', '1');
}

/* ---------- the reader's More menu: Image / Word / PDF ---------- */

/* The reader builds every picture with URL.createObjectURL, so the live DOM carries
   blob: URLs. An export is re-rendered by a separate headless Edge process against a
   file:// page, where this document's blob store does not exist - the pictures come
   back blank. Rewriting them to data URIs first makes the HTML self-contained.

   The MIME type has to be sniffed rather than asked for: the blobs come out of JSZip
   and a canvas with no usable type on them, and FileReader.readAsDataURL then writes
   data:text/plain, which Chromium will not decode as a picture. So the bytes are read
   directly and named from their magic number, and anything that is not a format the
   renderer can decode is left exactly as it was rather than turned into a URI that
   lies about itself.

   Runs on the detached clone, never the live root, so the reader keeps its own URLs
   and nothing is revoked out from under it. */
const CNL_IMAGE_SIGNATURES = [
  [[0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a], 'image/png'],
  [[0xff, 0xd8, 0xff], 'image/jpeg'],
  [[0x47, 0x49, 0x46, 0x38], 'image/gif'],
  [[0x42, 0x4d], 'image/bmp'],
  [[0x52, 0x49, 0x46, 0x46], 'image/webp']
];

function cnlImageMime(bytes) {
  for (const [signature, mime] of CNL_IMAGE_SIGNATURES) {
    if (signature.every((value, i) => bytes[i] === value)) return mime;
  }
  return null;
}

function cnlBase64(bytes) {
  // String.fromCharCode over a whole 400 KB image blows the argument stack, so it is
  // encoded a chunk at a time.
  let text = '';
  for (let i = 0; i < bytes.length; i += 0x8000) {
    text += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
  }
  return btoa(text);
}

async function cnlInlineImages(root) {
  const imgs = cnl$$('img', root).filter(im => String(im.src).indexOf('blob:') === 0);
  await Promise.all(imgs.map(async im => {
    const src = im.src;
    try {
      const bytes = new Uint8Array(await (await fetch(src)).arrayBuffer());
      const mime = cnlImageMime(bytes);
      if (mime) im.src = 'data:' + mime + ';base64,' + cnlBase64(bytes);
    } catch (e) {
      // A picture that cannot be read keeps its blob: URL: the export loses that one
      // image, which is what it did before, instead of the whole save failing.
    }
  }));
  return imgs.length;
}

async function cnlNoteTarget() {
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
    + 'width:100%!important;--cnl-para-scale:' + cnlTypeFactor(cnlPrefs.paraScale) + '}'
    + 'html,body,#paper,.doc-root,.doc-block,.doc-p{'
    + '-webkit-print-color-adjust:exact!important;print-color-adjust:exact!important}'
    + 'html body.cnl-reading-view #paper,html body.cnl-reading-view #paper.paper{'
    + 'box-shadow:none!important;margin:0 auto!important;padding:0!important;'
    + 'background:#fff!important;width:auto!important;max-width:none!important;'
    + 'min-width:0!important}'
    + '.doc-root{width:auto!important;max-width:none!important;margin:0 auto!important}'
    + '.cnl-section-hidden{display:revert!important}'
    + '@page{size:letter;margin:16mm}';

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
  // The reader hides every H1 section but the one on screen. A PDF is the whole
  // note, so those marks come off the clone rather than travelling into print.
  cnl$$('.cnl-section-hidden,.cnl-reader-scope-hidden', clean).forEach(el => el.classList.remove('cnl-section-hidden','cnl-reader-scope-hidden'));

  await cnlInlineImages(clean);

  const html = (root === paper) ? clean.outerHTML : '<div id="paper">' + clean.outerHTML + '</div>';
  return {
    html: html,
    extraCss: extraCss,
    width: width,
    height: height,
    outline: cnlNoteOutline(clean)
  };
}

function cnlNoteOutline(root) {
  if (!root) return [];
  return Array.from(root.querySelectorAll('.doc-p.h1,.doc-p.h2,.doc-p.h3,.doc-p.h4'))
    .map(el => {
      const level = el.classList.contains('h1') ? 1
        : el.classList.contains('h2') ? 2
        : el.classList.contains('h3') ? 3 : 4;
      const copy = el.cloneNode(true);
      cnl$$('.cnl-heading-toggle', copy).forEach(n => n.remove());
      return { level: level, title: String(copy.textContent || '').replace(/\s+/g, ' ').trim() };
    })
    .filter(row => row.title);
}

/* ---------- the page-break rule (PDF only) ---------- */

/* Stated here and in the @page rule above rather than read back out of a finished
   PDF, so the box this engine fills is by construction the box Edge prints. Both
   numbers were measured on the shipped path: --print-to-pdf over @page{margin:16mm}
   gives an 816 x 1056 CSS px page - Letter - with a 695 x 936 px content box. */
const CNL_PAGE_MM = { width: 215.9, height: 279.4, margin: 16 };

function cnlPageBox() {
  const px = mm => mm / 25.4 * 96;
  return {
    width: Math.floor(px(CNL_PAGE_MM.width) - 2 * px(CNL_PAGE_MM.margin)),
    height: Math.floor(px(CNL_PAGE_MM.height) - 2 * px(CNL_PAGE_MM.margin))
  };
}

/* Unused space, counted in body-text lines, at which splitting a section becomes the
   better of the two choices. At or above its number the section starts on the
   current page and runs over; below it the section moves to the next page whole.
   A table gets no number of its own - the rule protects its rows, not its position -
   so it moves whole unless it cannot fit on a page by itself. */
const CNL_WASTE_LINES = {
  heading: { 1: 16, 2: 16, 3: 10, 4: 10 },
  boldside: { 1: 7, 2: 7, 3: 5 },
  bulletGroup: 8
};

/* Chromium honours break-inside but its break-after:avoid cannot be relied on, so
   "never split a heading from the first bullet beneath it" is decided by the fill
   below rather than asked of the engine. What is left here is what only CSS can do:
   keep the protected blocks and the table rows in one piece, and give a split body
   paragraph three lines on each side. */
const CNL_BREAK_CSS = '.cnl-keep{break-inside:avoid;page-break-inside:avoid}'
  + '.cnl-page-break{break-before:page;page-break-before:always}'
  + '.doc-root table tr{break-inside:avoid;page-break-inside:avoid}'
  + '.doc-root table thead{display:table-header-group}'
  + '.doc-root .doc-p{orphans:3;widows:3}';

/* The reader emits one .doc-block per paragraph and bare <table> elements, both as
   direct children of .doc-root, so those children are the units this fills. */
function cnlUnitKind(unit) {
  if (unit.matches('table') || unit.querySelector('table')) return { kind: 'table' };
  const p = unit.matches('.doc-p') ? unit : unit.querySelector('.doc-p');
  if (!p) return { kind: 'body' };
  const heading = Number(p.dataset.headingLevel || 0);
  if (heading) return { kind: 'heading', level: heading };
  for (let level = 1; level <= 3; level++) {
    if (p.classList.contains('boldside' + level)) return { kind: 'boldside', level: level };
  }
  if (p.classList.contains('doc-list')) {
    return { kind: 'list', level: Number(p.dataset.listLevel || 0) };
  }
  if (p.querySelector('img')) return { kind: 'image' };
  return { kind: 'body' };
}

/* What counts as one section, which is what the waste thresholds are measured
   against: a heading or BoldSide paragraph together with the content under it, up
   to the next heading, BoldSide paragraph, table or picture. A level-2 or level-3
   bullet belongs to the level-1 bullet that opened the group, however many siblings
   sit between them - compared against that group's head, not the unit before, or two
   sibling level-2 bullets would part company. So "between completed Level-1 bullet
   groups" and "after a completed heading and its content" come out as the same
   decision: a boundary between two of these. */
function cnlStartsGroup(kind, head) {
  if (!head) return true;
  if (kind.kind === 'heading' || kind.kind === 'boldside') return true;
  if (kind.kind === 'table' || kind.kind === 'image') return true;
  const inSection = (head.kind === 'heading' || head.kind === 'boldside');
  if (kind.kind === 'list' && head.kind === 'list') return kind.level <= head.level;
  return !inSection;
}

/* soft: an ordinary body paragraph is on none of the rule's protected lists, so it
   is left for the engine to split under the orphans and widows above instead of
   being pushed to the next page whole. Everything else either moves whole or breaks
   at a member boundary once its waste threshold is reached. */
function cnlGroupLimits(units) {
  const head = units[0].kind;
  if (head.kind === 'heading') {
    return { lines: CNL_WASTE_LINES.heading[head.level] || 16, soft: false };
  }
  if (head.kind === 'boldside') {
    return { lines: CNL_WASTE_LINES.boldside[head.level] || 7, soft: false };
  }
  if (head.kind === 'list') return { lines: CNL_WASTE_LINES.bulletGroup, soft: false };
  if (head.kind === 'body') return { lines: 0, soft: true };
  return { lines: Infinity, soft: false };
}

/* The rule protects bullets, headings, BoldSide paragraphs, tables and pictures from
   being cut in half. An ordinary body paragraph is not on that list. */
function cnlMustKeep(kind) {
  return kind.kind !== 'body';
}

function cnlGroupUnits(units) {
  const groups = [];
  units.forEach(unit => {
    const open = groups.length ? groups[groups.length - 1] : null;
    const head = open ? open.units[0].kind : null;
    if (cnlStartsGroup(unit.kind, head)) groups.push({ units: [] });
    groups[groups.length - 1].units.push(unit);
  });
  groups.forEach(group => {
    const limits = cnlGroupLimits(group.units);
    group.lines = limits.lines;
    group.soft = limits.soft;
  });
  return groups;
}

/* Height a block consumes on the page it starts on. One taller than a page runs
   over, and only its tail is left standing on the last page it touches - without
   this a single long table would poison the cursor and push every later block onto
   a page of its own. */
function cnlConsume(cursor, advance, pageHeight) {
  const total = cursor + advance;
  return total <= pageHeight ? total : (total - pageHeight) % pageHeight;
}

function cnlPlanBreaks(groups, pageHeight, linePx) {
  const breaks = [];
  let cursor = 0;

  groups.forEach(group => {
    const height = group.units.reduce((sum, u) => sum + u.advance, 0);
    if (cursor + height <= pageHeight) {
      cursor += height;
      return;
    }

    if (group.soft) {
      cursor = cnlConsume(cursor, height, pageHeight);
      return;
    }

    const waste = linePx > 0 ? (pageHeight - cursor) / linePx : 0;
    const maySplit = height > pageHeight || waste >= group.lines;
    if (!maySplit) {
      breaks.push(group.units[0].index);
      cursor = height;
      return;
    }

    // Filling member by member. The first member of a group is bonded to the one
    // after it, which is what keeps a heading with its first bullet and a level-1
    // bullet with its first level-2 child.
    const members = group.units;
    for (let m = 0; m < members.length; m++) {
      const last = members.length - 1;
      const bonded = (m === 0 && last > 0) ? 1 : 0;
      let take = members[m].advance;
      if (bonded) take += members[m + 1].advance;
      if (cursor > 0 && cursor + take > pageHeight) {
        breaks.push(members[m].index);
        cursor = 0;
      }
      cursor = cnlConsume(cursor, take, pageHeight);
      m += bonded;
    }
  });

  return breaks.filter(index => index > 0);
}

/* One body-text line, in px, out of the document's own body text: every threshold
   in the rule is counted in these, so the number has to come from the note rather
   than from a constant here. */
function cnlBodyLinePx(doc, win) {
  const body = doc.querySelector('.doc-root .doc-p:not(.h1):not(.h2):not(.h3):not(.h4)'
      + ':not(.boldside1):not(.boldside2):not(.boldside3)')
    || doc.querySelector('.doc-root .doc-p');
  if (!body) return 19;
  const style = win.getComputedStyle(body);
  const size = parseFloat(style.fontSize) || 16;
  const lineHeight = parseFloat(style.lineHeight);
  return (isFinite(lineHeight) && lineHeight > 0) ? lineHeight : size * 1.2;
}

/* Lay the exact export HTML out once, offscreen, at the printed content width, and
   measure it. An iframe rather than a hidden div because the export is a whole
   document - its own <style> blocks, its own body classes, an #paper id that must
   not collide with the live one - and this way what is measured is byte-for-byte
   what Edge is handed. Screen media is the right media to measure in: the app's
   only @media print block changes visibility, never a box height. */
async function cnlMeasureBreaks(html, extraCss) {
  const box = cnlPageBox();
  const frame = document.createElement('iframe');
  frame.setAttribute('aria-hidden', 'true');
  frame.tabIndex = -1;
  frame.style.cssText = 'position:fixed;left:-30000px;top:0;border:0;width:'
    + box.width + 'px;height:2000px;overflow:hidden';
  document.body.appendChild(frame);

  try {
    // overflow:hidden is for the measure only: an inner scrollbar would narrow the
    // layout below the printed content width and every height would come out wrong.
    await new Promise(resolve => {
      frame.onload = resolve;
      setTimeout(resolve, 20000);
      frame.srcdoc = cnlStandaloneHtml(html, extraCss + 'html,body{overflow:hidden!important}');
    });

    const doc = frame.contentDocument;
    const win = frame.contentWindow;
    if (!doc || !win) return null;
    if (doc.fonts && doc.fonts.ready) { try { await doc.fonts.ready; } catch (_) {} }
    await Promise.all(Array.from(doc.images).filter(im => !im.complete).map(im =>
      new Promise(resolve => {
        im.onload = resolve; im.onerror = resolve; setTimeout(resolve, 5000);
      })));

    const paper = doc.querySelector('#paper') || doc.body;
    const scope = paper.querySelector('.doc-root') || paper;
    const elements = Array.from(scope.children);
    if (!elements.length) return null;

    const origin = doc.body.getBoundingClientRect().top;
    const tops = elements.map(el => el.getBoundingClientRect().top - origin);
    const linePx = cnlBodyLinePx(doc, win);

    // Each unit's advance is the distance to the next unit's top, which folds in
    // the gap after it. Every gap in the view stylesheet is !important padding on
    // .doc-block, so nothing collapses away and the box really is what it costs.
    const units = elements.map((el, i) => ({
      index: i,
      kind: cnlUnitKind(el),
      advance: (i + 1 < elements.length)
        ? Math.max(0, tops[i + 1] - tops[i])
        : Math.max(0, el.getBoundingClientRect().height)
    }));

    const groups = cnlGroupUnits(units);

    return {
      units: units,
      groups: groups,
      linePx: linePx,
      pageHeight: box.height,
      breaks: cnlPlanBreaks(groups, box.height, linePx)
    };
  } finally {
    frame.remove();
  }
}

/* Mark the serialized clone with what the plan decided. Returns null when the note
   could not be measured, and the caller then exports exactly as before - Edge's own
   pagination - rather than failing the save. */
async function cnlPaginateNote(html, extraCss) {
  const plan = await cnlMeasureBreaks(html, extraCss);
  if (!plan) return null;

  const parsed = new DOMParser().parseFromString(html, 'text/html');
  const paper = parsed.querySelector('#paper');
  if (!paper) return null;
  const scope = paper.querySelector('.doc-root') || paper;
  const elements = Array.from(scope.children);

  plan.units.forEach(unit => {
    if (elements[unit.index] && cnlMustKeep(unit.kind)) {
      elements[unit.index].classList.add('cnl-keep');
    }
  });
  plan.breaks.forEach(index => {
    if (elements[index]) elements[index].classList.add('cnl-page-break');
  });

  return {
    html: paper.outerHTML,
    lines: Math.round(plan.linePx * 10) / 10,
    breaks: plan.breaks.length
  };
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

function cnlImageName() {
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
  btn.title = 'Word and PDF';
  btn.setAttribute('aria-label', 'More options for this note');
  btn.setAttribute('aria-haspopup', 'true');
  btn.setAttribute('aria-expanded', 'false');
  btn.textContent = CNL_MORE_GLYPH;

  const menu = document.createElement('div');
  menu.id = 'cnlMoreMenu';
  menu.className = 'cnl-save-menu';
  menu.hidden = true;
  menu.setAttribute('role', 'menu');

  const wordOpt = document.createElement('button');
  wordOpt.type = 'button';
  wordOpt.textContent = 'Word document (.docx)';

  const pdfOpt = document.createElement('button');
  pdfOpt.type = 'button';
  pdfOpt.textContent = 'PDF (.pdf)';

  menu.append(wordOpt, pdfOpt);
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

  // The app's own DOCX builder is already wired to this button and produces the
  // highest-fidelity Word file available, so delegate instead of rebuilding it.
  // CSS hides the original, but a hidden element still dispatches click().
  wordOpt.addEventListener('click', () => { close(); original.click(); });

  pdfOpt.addEventListener('click', () => {
    close();
    cnlRunToastExport(btn, 'PDF saved.', async () => {
      const t = await cnlNoteTarget();
      let html = t.html;
      try {
        const paged = await cnlPaginateNote(t.html, t.extraCss);
        if (paged) html = paged.html;
      } catch (err) {
        console.warn('page-break rule skipped', err);
      }
      await cnlExportPdf(html, t.extraCss + CNL_BREAK_CSS, cnlNoteName(), t.width, t.height, t.outline);
    });
  });

  original.after(btn);
}

/* ---------- AI-generated notes save into data\files\My Notes ---------- */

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
      folder: CNL_MY_SUBJECT,
      name: record.fileName || record.displayName || 'AI Note',
      base64: base64
    });

    // Quoted from the response, not restated: the server picks the root from its
    // own allow-list, and a hardcoded string here would be the one place left to
    // go stale if that ever changes.
    const where = 'data\\files\\' + (res.folder || CNL_MY_SUBJECT) + '\\' + res.name;
    record.aiDocxSavedAt = new Date().toISOString();
    const btn = cnl$('#saveGeneratedAiDocxBtn');
    if (btn) btn.title = 'Saved into ' + where;
    cnlToast('Saved to ' + where
      + '\nIt joins your library the next time you open the app.');
    return record;
  };
}

/* ---------- rename and delete, for the two writable folders ---------- */

// Scoped to the folder being viewed, and matched case-insensitively for the same
// reason cnlWritableSubject is. Cards are paired with documents by display name
// alone, so a list spanning both writable folders could hand a rename to a
// same-named note sitting in the other one.
async function cnlAiNoteList(subject) {
  const res = await fetch('/api/library', { cache: 'no-store' });
  const data = await res.json();
  const key = String(subject || '').trim().toLowerCase();
  return (data.documents || []).filter(
    d => String(d.subject || '').trim().toLowerCase() === key);
}

function cnlFail(err) {
  console.error(err);
  alert(err && err.message ? err.message : String(err));
}

function cnlManageChapterCard(card, doc, subject) {
  if (card.dataset.cnlManaged) return;
  card.dataset.cnlManaged = '1';
  card.classList.add('cnl-managed');

  // The canonical spelling goes to the server, whose allow-list is keyed on it;
  // the observed one stays with every app-side lookup below, which matches with
  // === against names carrying the folder's on-disk casing.
  const folder = cnlWritableSubject(subject);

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
        const next = prompt('Rename this AI note\n\nThe file in data\\files\\' + subject
          + ' is renamed.',
          doc.displayName || '');
        if (next == null) return;
        const clean = String(next).trim();
        if (!clean) return;

        const res = await cnlPostJson('/api/ai-note', {
          op: 'rename', folder: folder, name: doc.fileName, newName: clean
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

        await cnlPostJson('/api/ai-note', {
          op: 'delete', folder: folder, name: doc.fileName
        });
        card.remove();
        // Trashing the last note empties the subject. Tested outright rather than
        // through cnlDropEmptySubjects, whose "is the library loaded" gate cannot be
        // answered once the folder just cleared was the only one. The subject card
        // needs no removal here: the next renderHomeScreen rebuilds the grid, and by
        // then the name is gone from the list it builds from.
        cnlForgetPendingNote(doc);
        if (cnlSubjectIsEmpty(subject)) cnlForgetSubject(subject);
        cnlToast('Moved to data\\trash. Restore it from Explorer if that was a mistake.');
      }
    } catch (err) {
      cnlFail(err);
    }
  }, true);
}

function cnlManageSubjectCard(card, subject) {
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

    const ok = confirm('Move every note in \u201c' + subject + '\u201d to the trash folder?\n\n'
      + 'The files go to data\\trash and can be restored from Explorer. '
      + 'The folder itself stays.');
    if (!ok) return;

    try {
      const res = await cnlPostJson('/api/ai-note', {
        op: 'delete-folder', folder: cnlWritableSubject(subject)
      });
      card.remove();
      // Without these two the name stays in clinicalNotesFolders and the next
      // renderHomeScreen puts the card straight back - empty, and with a delete
      // button that can now only answer "already empty".
      cnlForgetPendingSubject(subject);
      cnlForgetSubject(subject);
      cnlToast(res.deleted
        ? 'Moved ' + res.deleted + ' note(s) to data\\trash.'
        : 'The ' + subject + ' folder was already empty.');
    } catch (err) {
      cnlFail(err);
    }
  }, true);
}

/* ---------- New Deep Dive note in My Notes: upload or paste ---------- */

function cnlIsMyNotes(name) {
  return String(name || '').trim().toLowerCase() === CNL_MY_SUBJECT.toLowerCase();
}

/* ChatGPT / KaTeX / MathJax copies both the visible formula and the TeX source
   (\mathbf, \frac, \text). Keep one readable line: FMD(%) = (A) / (B) × 100. */
function cnlDecodeLatex(src) {
  let s = String(src || '');
  for (let i = 0; i < 12; i++) {
    const next = s
      .replace(/\\(?:mathbf|boldsymbol|textbf|textrm|mathrm|mathsf|mathit|textit|text|operatorname)\s*\{([^{}]*)\}/gi, '$1')
      .replace(/\\(?:dfrac|tfrac|cfrac|frac)\s*\{([^{}]*)\}\s*\{([^{}]*)\}/g, '($1) / ($2)');
    if (next === s) break;
    s = next;
  }
  s = s.replace(/\\(?:left|right|bigl|bigr|Bigl|Bigr|biggl|biggr)\s*/g, '');
  s = s.replace(/\\times/g, '×')
    .replace(/\\cdot/g, '·')
    .replace(/\\div/g, '÷')
    .replace(/\\pm/g, '±')
    .replace(/\\leq/g, '≤')
    .replace(/\\geq/g, '≥')
    .replace(/\\neq/g, '≠')
    .replace(/\\approx/g, '≈')
    .replace(/\\rightarrow/g, '→')
    .replace(/\\to(?![a-zA-Z])/g, '→')
    .replace(/\\%/g, '%')
    .replace(/\\circ/g, '°')
    .replace(/\\degree/g, '°')
    .replace(/\\mu/g, 'μ')
    .replace(/\\alpha/g, 'α')
    .replace(/\\beta/g, 'β')
    .replace(/\\gamma/g, 'γ')
    .replace(/\\delta/g, 'δ')
    .replace(/\\,/g, ' ')
    .replace(/\\;/g, ' ')
    .replace(/\\!/g, '')
    .replace(/\\quad/g, ' ')
    .replace(/~/g, ' ');
  s = s.replace(/\\[a-zA-Z]+\s*/g, '');
  s = s.replace(/[{}]+/g, '');
  return s.replace(/[ \t]+/g, ' ').trim();
}

function cnlPasteFormulaKey(s) {
  return String(s || '').toLowerCase().replace(/[^a-z0-9]/g, '');
}

function cnlPreferReadableFormula(left, right) {
  const a = cnlPasteFormulaKey(left);
  const b = cnlPasteFormulaKey(right);
  if (!a) return right;
  if (!b) return left;
  const stem = Math.min(16, a.length, b.length);
  const same = stem >= 8 && (
    b.indexOf(a.slice(0, stem)) === 0 || a.indexOf(b.slice(0, stem)) === 0
  );
  if (!same) return (left + ' ' + right).trim();
  if (/\/|÷/.test(right) && !/\/|÷/.test(left)) return right;
  if (/\/|÷/.test(left) && !/\/|÷/.test(right)) return left;
  return right.length >= left.length ? right : left;
}

function cnlCleanPasteText(text) {
  let s = String(text || '').replace(/\u00a0/g, ' ');
  s = s.replace(/\$\$([\s\S]+?)\$\$/g, (_, inner) => ' ' + cnlDecodeLatex(inner) + ' ');
  s = s.replace(/\\\[([\s\S]+?)\\\]/g, (_, inner) => ' ' + cnlDecodeLatex(inner) + ' ');
  s = s.replace(/\\\(([\s\S]+?)\\\)/g, (_, inner) => cnlDecodeLatex(inner));
  s = s.replace(/\$([^$\n]+)\$/g, (_, inner) => cnlDecodeLatex(inner));
  if (/\\[a-zA-Z]/.test(s)) {
    const idx = s.search(/\\(?:mathbf|boldsymbol|frac|dfrac|text|mathrm|times|textbf)/);
    if (idx >= 0) {
      s = cnlPreferReadableFormula(s.slice(0, idx).trim(), cnlDecodeLatex(s.slice(idx)));
    } else {
      s = cnlDecodeLatex(s);
    }
  }
  return s.replace(/[ \t]+/g, ' ').replace(/\s+([,.;:])/g, '$1').trim();
}

function cnlPreparePasteRoot(root) {
  if (!root || !root.querySelectorAll) return;
  root.querySelectorAll('script,style,noscript').forEach(node => node.remove());
  const mathSel = '.katex, .katex-display, .MathJax, .MathJax_Display, mjx-container, .mwe-math-element';
  root.querySelectorAll(mathSel).forEach(el => {
    const tex = el.querySelector('annotation[encoding="application/x-tex"]') || el.querySelector('annotation');
    const readable = tex ? cnlDecodeLatex(tex.textContent) : cnlCleanPasteText(el.textContent);
    el.replaceWith(document.createTextNode(readable ? ' ' + readable + ' ' : ''));
  });
  root.querySelectorAll('math').forEach(el => {
    const tex = el.querySelector('annotation[encoding="application/x-tex"]');
    const readable = tex ? cnlDecodeLatex(tex.textContent) : cnlCleanPasteText(el.textContent);
    el.replaceWith(document.createTextNode(readable ? ' ' + readable + ' ' : ''));
  });
}

function cnlCleanParsedNote(parsed) {
  if (!parsed) return parsed;
  parsed.blocks = (parsed.blocks || []).map(block => {
    if (!block) return null;
    if (block.type === 'table') {
      const headers = (Array.isArray(block.headers) ? block.headers : [])
        .map(cell => cnlCleanPasteText(cell));
      const rows = (Array.isArray(block.rows) ? block.rows : [])
        .map(row => (Array.isArray(row) ? row : []).map(cell => cnlCleanPasteText(cell)))
        .filter(row => row.some(cell => cell));
      if (!headers.length || !rows.length) return null;
      return {
        type: 'table',
        level: 1,
        text: cnlCleanPasteText(block.text || '') || 'Table',
        headers: headers,
        rows: rows
      };
    }
    if (typeof block.text !== 'string') return block;
    const text = cnlCleanPasteText(block.text);
    if (!text) return null;
    return Object.assign({}, block, { text: text });
  }).filter(Boolean);
  if (parsed.title) parsed.title = cnlCleanPasteText(parsed.title) || parsed.title;
  return parsed;
}

function cnlInlineMarkdown(el) {
  const clone = el.cloneNode(true);
  clone.querySelectorAll('script,style').forEach(node => node.remove());
  clone.querySelectorAll('b,strong').forEach(node => {
    node.replaceWith(document.createTextNode('**' + (node.textContent || '') + '**'));
  });
  clone.querySelectorAll('i,em').forEach(node => {
    const text = String(node.textContent || '');
    if (text && !text.includes('*')) {
      node.replaceWith(document.createTextNode('*' + text + '*'));
    }
  });
  clone.querySelectorAll('[style]').forEach(node => {
    const style = String(node.getAttribute('style') || '').toLowerCase();
    const text = String(node.textContent || '');
    if (!text || text.includes('**')) return;
    if (/font-weight\s*:\s*(bold|[7-9]00)/.test(style)) {
      node.replaceWith(document.createTextNode('**' + text + '**'));
    }
  });
  return String(clone.textContent || '').replace(/\u00a0/g, ' ').replace(/[ \t]+/g, ' ').trim();
}

function cnlHeadingLevelFromEl(el) {
  const tag = String(el.tagName || '').toLowerCase();
  if (/^h[1-6]$/.test(tag)) return Math.min(4, Number(tag.slice(1)));
  const cls = String(el.className || '');
  const mso = cls.match(/msoheading(\d)/i) || cls.match(/heading\s*([1-4])/i);
  if (mso) return Math.min(4, Number(mso[1]));
  const style = String(el.getAttribute('style') || '').toLowerCase();
  const size = style.match(/font-size\s*:\s*(\d+(?:\.\d+)?)pt/);
  if (size) {
    const pt = Number(size[1]);
    if (pt >= 18) return 1;
    if (pt >= 15) return 2;
    if (pt >= 13) return 3;
  }
  return 0;
}

function cnlIsVisuallyBold(el) {
  const style = String(el.getAttribute('style') || '').toLowerCase();
  if (/font-weight\s*:\s*(bold|[7-9]00)/.test(style)) return true;
  const kids = Array.from(el.childNodes);
  if (!kids.length) return false;
  return kids.every(node => {
    if (node.nodeType === 3) return !String(node.textContent || '').trim();
    const name = String(node.nodeName || '').toLowerCase();
    return name === 'b' || name === 'strong';
  });
}

function cnlBlockFromEl(el) {
  const text = cnlInlineMarkdown(el);
  if (!text) return null;
  const tag = String(el.tagName || '').toLowerCase();
  if (tag === 'li') return { type: 'bullet', level: 1, text: text };
  const heading = cnlHeadingLevelFromEl(el);
  if (heading) return { type: 'heading', level: heading, text: text };
  if (cnlIsVisuallyBold(el) && text.length < 90 && !/[.!?].+/.test(text)) {
    if (/^[A-Z]\.\s/.test(text) || /^[0-9]+\.\s/.test(text)) {
      return { type: 'boldside', level: 1, text: text };
    }
    return { type: 'heading', level: 2, text: text };
  }
  return { type: 'paragraph', level: 1, text: text };
}

function cnlTableBlockFromEl(table) {
  if (!table || !table.rows || !table.rows.length) return null;
  const rows = [];
  Array.from(table.rows).forEach(tr => {
    const cells = Array.from(tr.cells).map(td => cnlInlineMarkdown(td));
    if (cells.some(cell => cell)) rows.push(cells);
  });
  if (!rows.length) return null;
  const width = rows.reduce((max, row) => Math.max(max, row.length), 0);
  if (width < 2 && rows.length < 2) return null;
  const pad = row => {
    const next = row.slice();
    while (next.length < width) next.push('');
    return next.slice(0, width);
  };
  const headers = pad(rows[0]);
  const body = rows.slice(1).map(pad);
  if (!body.length) return null;
  const caption = table.querySelector('caption');
  const title = caption ? cnlInlineMarkdown(caption) : '';
  return { type: 'table', level: 1, text: title || 'Table', headers: headers, rows: body };
}

function cnlPipeRow(line) {
  const raw = String(line || '').trim();
  if (!/\|/.test(raw)) return null;
  if (/^\s*\|?\s*:?-{3,}/.test(raw)) return { kind: 'rule' };
  const cells = raw.replace(/^\|/, '').replace(/\|$/, '').split('|').map(cell => cell.trim());
  if (cells.length < 2) return null;
  return { kind: 'row', cells: cells };
}

function cnlTableFromPipeRows(collected) {
  const rows = collected.filter(row => row.kind === 'row').map(row => row.cells);
  if (rows.length < 2) return null;
  const width = rows.reduce((max, row) => Math.max(max, row.length), 0);
  const pad = row => {
    const next = row.slice();
    while (next.length < width) next.push('');
    return next.slice(0, width);
  };
  return {
    type: 'table',
    level: 1,
    text: 'Table',
    headers: pad(rows[0]),
    rows: rows.slice(1).map(pad)
  };
}

function cnlWalkPasteBlocks(root, out) {
  Array.from(root.children || []).forEach(child => {
    const tag = String(child.tagName || '').toUpperCase();
    if (tag === 'TABLE') {
      const table = cnlTableBlockFromEl(child);
      if (table) out.push(table);
      return;
    }
    if (tag === 'UL' || tag === 'OL') {
      cnlWalkPasteBlocks(child, out);
      return;
    }
    if ((tag === 'DIV' || tag === 'SECTION' || tag === 'CENTER') &&
        child.querySelector('p,h1,h2,h3,h4,h5,h6,li,div,table,ul,ol')) {
      cnlWalkPasteBlocks(child, out);
      return;
    }
    const block = cnlBlockFromEl(child);
    if (block) out.push(block);
  });
}

function cnlParsePlainNote(text, fallbackTitle) {
  const lines = String(text || '').replace(/\r\n/g, '\n').split('\n');
  const blocks = [];
  let title = String(fallbackTitle || '').trim();
  let pipes = [];
  const flushPipes = () => {
    const table = cnlTableFromPipeRows(pipes);
    pipes = [];
    if (table) blocks.push(table);
  };
  lines.forEach(raw => {
    const piped = cnlPipeRow(raw);
    if (piped) {
      pipes.push(piped);
      return;
    }
    if (pipes.length) flushPipes();
    const line = raw.replace(/\t/g, ' ').trim();
    if (!line) return;
    const hashes = line.match(/^(#{1,4})\s+(.+)$/);
    if (hashes) {
      const level = hashes[1].length;
      const body = hashes[2].trim();
      if (!title) title = body;
      blocks.push({ type: 'heading', level: level, text: body });
      return;
    }
    if (/^[IVXLCDM]+\.\s+\S/.test(line) || (/^[A-Z][A-Z0-9 /,&-]{8,80}$/.test(line) && line.length < 70)) {
      if (!title) title = line;
      blocks.push({ type: 'heading', level: 2, text: line });
      return;
    }
    if (/^[A-Z]\.\s+\S/.test(line) && line.length < 80) {
      blocks.push({ type: 'boldside', level: 1, text: line });
      return;
    }
    const bullet = line.replace(/^[-*•]\s+/, '');
    blocks.push({ type: line !== bullet ? 'bullet' : 'paragraph', level: 1, text: bullet });
  });
  if (pipes.length) flushPipes();
  if (!title) {
    const first = blocks.find(b => b.text && b.type !== 'table');
    title = first ? first.text.replace(/\*+/g, '').slice(0, 80) : 'Pasted note';
  }
  return { title: title, blocks: blocks };
}

function cnlParseHtmlNote(html, fallbackTitle) {
  const doc = new DOMParser().parseFromString(String(html || ''), 'text/html');
  const root = doc.body || doc.documentElement;
  cnlPreparePasteRoot(root);
  const blocks = [];
  cnlWalkPasteBlocks(root, blocks);
  const promoted = cnlPromotePipeTables(blocks);
  if (!promoted.length) return cnlParsePlainNote(root ? root.textContent : '', fallbackTitle);
  let title = String(fallbackTitle || '').trim();
  if (!title && promoted[0] && promoted[0].type === 'heading') {
    title = promoted[0].text.replace(/\*+/g, '').trim();
    promoted.shift();
  }
  if (!title) title = 'Pasted note';
  return { title: title, blocks: promoted };
}

function cnlPromotePipeTables(blocks) {
  const out = [];
  let pipes = [];
  const flush = () => {
    const table = cnlTableFromPipeRows(pipes);
    pipes = [];
    if (table) out.push(table);
  };
  (blocks || []).forEach(block => {
    if (block && block.type === 'paragraph') {
      const piped = cnlPipeRow(block.text);
      if (piped) {
        pipes.push(piped);
        return;
      }
    }
    if (pipes.length) flush();
    out.push(block);
  });
  if (pipes.length) flush();
  return out;
}

function cnlParseClipboardNote(html, text, fallbackTitle) {
  const parsed = (html && /<[a-z][\s\S]*>/i.test(html))
    ? cnlParseHtmlNote(html, fallbackTitle)
    : cnlParsePlainNote(text || '', fallbackTitle);
  return cnlCleanParsedNote(parsed);
}

function cnlCloseNewNoteDialog() {
  cnl$('#cnlNewNoteBackdrop')?.remove();
}

function cnlNewNoteDialog() {
  cnlCloseNewNoteDialog();
  const backdrop = document.createElement('div');
  backdrop.id = 'cnlNewNoteBackdrop';
  backdrop.className = 'folder-modal-backdrop show';
  backdrop.addEventListener('click', e => {
    if (e.target === backdrop) cnlCloseNewNoteDialog();
  });

  const modal = document.createElement('div');
  modal.className = 'folder-modal cnl-new-note-modal';

  const heading = document.createElement('h2');
  heading.textContent = 'New note in My Notes';

  const hint = document.createElement('p');
  hint.textContent = 'Upload a Word file, or paste text. Headings and bold from Word or a browser are kept.';

  const nameLabel = document.createElement('label');
  nameLabel.className = 'cnl-ai-note-label';
  nameLabel.textContent = 'Note name';
  const name = document.createElement('input');
  name.className = 'cnl-ai-note-input';
  name.type = 'text';
  name.placeholder = 'e.g. Sarcoidosis';

  const pasteBox = document.createElement('textarea');
  pasteBox.className = 'cnl-new-note-paste';
  pasteBox.hidden = true;
  pasteBox.placeholder = 'Paste the note here (Ctrl+V). Headings and bold are detected from Word, a browser, or Markdown.';
  let lastHtml = '';
  pasteBox.addEventListener('paste', e => {
    const html = e.clipboardData?.getData('text/html') || '';
    if (html) lastHtml = html;
  });

  const actions = document.createElement('div');
  actions.className = 'cnl-new-note-actions';

  const uploadBtn = document.createElement('button');
  uploadBtn.type = 'button';
  uploadBtn.className = 'top-upload master-folder-button';
  uploadBtn.textContent = 'Upload document';
  uploadBtn.addEventListener('click', () => {
    const input = document.createElement('input');
    input.type = 'file';
    input.accept = '.docx,application/vnd.openxmlformats-officedocument.wordprocessingml.document';
    input.addEventListener('change', () => {
      const file = input.files && input.files[0];
      if (file) cnlCreateMyNoteFromFile(file, name.value);
    });
    input.click();
  });

  const pasteBtn = document.createElement('button');
  pasteBtn.type = 'button';
  pasteBtn.className = 'top-upload master-folder-button';
  pasteBtn.textContent = 'Paste from clipboard';
  pasteBtn.addEventListener('click', async () => {
    pasteBox.hidden = false;
    pasteBox.focus();
    try {
      if (navigator.clipboard && navigator.clipboard.read) {
        const items = await navigator.clipboard.read();
        for (const item of items) {
          if (item.types.includes('text/html')) {
            lastHtml = await (await item.getType('text/html')).text();
            break;
          }
        }
      }
      if (!pasteBox.value && navigator.clipboard && navigator.clipboard.readText) {
        const text = await navigator.clipboard.readText();
        if (text) pasteBox.value = text;
      }
    } catch (_) {}
    makeBtn.hidden = false;
  });

  const makeBtn = document.createElement('button');
  makeBtn.type = 'button';
  makeBtn.className = 'folder-btn';
  makeBtn.hidden = true;
  makeBtn.textContent = 'Create from paste';
  makeBtn.addEventListener('click', () => {
    cnlCreateMyNoteFromPaste(lastHtml, pasteBox.value, name.value);
  });

  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.className = 'folder-btn';
  cancel.textContent = 'Cancel';
  cancel.addEventListener('click', cnlCloseNewNoteDialog);

  const row = document.createElement('div');
  row.className = 'folder-modal-actions';
  row.append(makeBtn, cancel);

  actions.append(uploadBtn, pasteBtn);
  modal.append(heading, hint, nameLabel, name, actions, pasteBox, row);
  backdrop.appendChild(modal);
  document.body.appendChild(backdrop);
  setTimeout(() => name.focus(), 0);
}

async function cnlCreateMyNoteFromFile(file, wantedName) {
  try {
    const title = String(wantedName || '').trim()
      || String(file.name || '').replace(/\.docx$/i, '')
      || 'Uploaded note';
    await cnlSaveMyNoteDocx(file, title);
  } catch (err) {
    cnlFail(err);
  }
}

async function cnlCreateMyNoteFromPaste(html, text, wantedName) {
  const parsed = cnlParseClipboardNote(html, text, wantedName);
  if (!parsed.blocks.length) {
    cnlToast('Paste a note first.');
    return;
  }
  if (typeof window.cnlBuildMainNoteDocx !== 'function') {
    cnlToast('Could not build a Word file from that paste.');
    return;
  }
  try {
    const fileName = (window.cnlSafeDocxName || (t => String(t || 'Note') + '.docx'))(parsed.title);
    const file = await window.cnlBuildMainNoteDocx({
      title: parsed.title,
      part: '1/1',
      blocks: parsed.blocks
    }, fileName);
    await cnlSaveMyNoteDocx(file, parsed.title);
  } catch (err) {
    cnlFail(err);
  }
}

async function cnlSaveMyNoteDocx(file, title) {
  const blob = file instanceof Blob ? file : new Blob([file]);
  const base64 = await cnlBlobToBase64(blob);
  const name = (String(title || '').trim() || 'Note') + (/\.docx$/i.test(String(file.name || '')) ? '' : '.docx');
  const res = await cnlPostJson('/api/ai-note', {
    op: 'save',
    folder: CNL_MY_SUBJECT,
    name: file.name || name,
    base64: base64
  });
  const fileName = res.name || name;
  const displayName = fileName.replace(/\.docx$/i, '');
  const rel = CNL_MY_SUBJECT + '/' + fileName;
  const pendingKey = 'server:' + rel;
  if (typeof pendingDocuments !== 'undefined' &&
      !pendingDocuments.some(d => d.pendingKey === pendingKey || d.fileName === fileName)) {
    pendingDocuments.push({
      pendingKey: pendingKey,
      id: pendingKey,
      folderName: CNL_MY_SUBJECT,
      displayName: displayName,
      fileName: fileName,
      mimeType: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
      blob: blob,
      headings: [],
      serverPath: '/files/' + encodeURI(rel),
      serverRelativePath: rel.replace(/\\/g, '/'),
      serverFresh: true
    });
  }
  try { saveFolderName(CNL_MY_SUBJECT); } catch (_) {}
  cnlCloseNewNoteDialog();
  cnlToast('Saved to My Notes');
  currentSubject = CNL_MY_SUBJECT;
  if (typeof openSubjectScreen === 'function') openSubjectScreen(CNL_MY_SUBJECT);
  else if (typeof setAppView === 'function') {
    setAppView('home');
    try { cnlSetHomeMode(CNL_HOME_DEEP); } catch (_) {}
  }
}

function cnlEnsureNewNoteButton(host, id) {
  if (!host) return null;
  let btn = cnl$('#' + id);
  if (!btn) {
    btn = document.createElement('button');
    btn.id = id;
    btn.type = 'button';
    btn.className = 'top-upload master-folder-button cnl-new-note-btn';
    btn.textContent = 'New note';
    btn.addEventListener('click', cnlNewNoteDialog);
    host.appendChild(btn);
  }
  return btn;
}

function cnlPaintNewNoteButtons() {
  const home = cnl$('#homeScreen');
  const deep = !!(home && home.dataset.cnlHome === CNL_HOME_DEEP
    && document.body.classList.contains('view-home'));
  let deepHost = cnl$('#cnlDeepNewNoteHost');
  if (deep) {
    if (!deepHost && home) {
      deepHost = document.createElement('div');
      deepHost.id = 'cnlDeepNewNoteHost';
      deepHost.className = 'cnl-deep-new-note';
      const grid = cnl$('#subjectGrid');
      if (grid) home.insertBefore(deepHost, grid);
      else home.appendChild(deepHost);
    }
    cnlEnsureNewNoteButton(deepHost, 'cnlDeepNewNoteBtn');
    if (deepHost) deepHost.hidden = false;
  } else if (deepHost) {
    deepHost.hidden = true;
  }

  const subject = (typeof currentSubject !== 'undefined') ? currentSubject : '';
  const inMine = document.body.classList.contains('view-subject') && cnlIsMyNotes(subject);
  const heading = cnl$('#subjectScreen .screen-heading > div');
  let mine = cnl$('#cnlSubjectNewNoteBtn');
  if (inMine && heading) {
    mine = cnlEnsureNewNoteButton(heading, 'cnlSubjectNewNoteBtn');
    if (mine) mine.hidden = false;
  } else if (mine) {
    mine.hidden = true;
  }
}

function cnlWatchSubjectScreen() {
  if (typeof openSubjectScreen !== 'function' || openSubjectScreen.cnlWrapsNewNote) return;
  const original = openSubjectScreen;
  const wrapped = function () {
    const result = original.apply(this, arguments);
    try { cnlPaintNewNoteButtons(); } catch (_) {}
    return result;
  };
  wrapped.cnlWrapsNewNote = true;
  openSubjectScreen = wrapped;
}

/* ---------- empty entries ---------- */

// A subject with nothing behind it is a dead end: opening it leads to a screen whose
// only advice is to upload a DOCX, which this app has no way to do. Nor can it be
// cleared by hand, because only the two writable note folders carry a delete control
// at all - so an empty card for any other subject sits there for good.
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
  // Scoped to the folder the note was listed from, because the same filename can
  // now sit in either writable one. Compared loosely: a note generated this
  // session carries the canonical spelling in folderName while one already on
  // disk carries the folder's own casing. An unknown subject matches nothing -
  // better to leave a stale record than to splice one from the wrong folder.
  const subject = String((doc && doc.subject) || '').trim().toLowerCase();
  for (let i = pendingDocuments.length - 1; i >= 0; i -= 1) {
    const p = pendingDocuments[i];
    // A note generated this session has no serverRelativePath yet, so the filename
    // is the fallback.
    const hit = (path && p.serverRelativePath === path)
      || (name && p.fileName === name && !!subject
          && String(p.folderName || '').trim().toLowerCase() === subject);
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
const CNL_VIEW_FONTS = {arial:'Arial',helvetica:'Helvetica',inter:'Inter',roboto:'Roboto',averia:'Noto Serif','averia-serif':'Averia Serif Libre','averia-sans':'Averia Sans Libre',lato:'Lato','open-sans':'Open Sans',aptos:'Aptos'};
const CNL_SNAPSHOT_FONTS = {arial:'Arial',helvetica:'Helvetica',inter:'Inter',roboto:'Roboto',averia:'Averia Serif Libre','noto-serif':'Noto Serif','averia-sans':'Averia Sans Libre',lato:'Lato','open-sans':'Open Sans',aptos:'Aptos'};
const CNL_VIEW_FONT_ORDER = Object.keys(CNL_VIEW_FONTS);
const CNL_SNAPSHOT_FONT_ORDER = Object.keys(CNL_SNAPSHOT_FONTS);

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
// outside its list is dropped rather than nudged onto the nearest one it offers: a
// retention the scheduler was never asked about moves every deck's gaps in a way
// nothing on the panel would have predicted, so an unknown number falls back to the
// default rather than being rounded into a setting that looks chosen.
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
  appearance: 'light',
  font: 'arial',
  consumerViewerVersion: 2,
  typeLadderVersion: 2,
  snapshotFont: 'arial',
  snapshotTextScale: 0,
  snapshotLineScale: 22,
  snapshotParaScale: 1600,
  // The reader's three are what its "Aa" menu opens at, and the middle rung of each
  // of its three ladders. The poster's three are not controls: each is frozen at the
  // value the app was being read at when that menu came out, so taking the menu away
  // moved nothing on screen. The two were never set alike and each keeps its own look.
  //
  // They stay percentages of a design rather than being multiplied out into the
  // stylesheets, because both apply paths and both export paths already read them and
  // every token they feed is a ratio in which 1 is that design. Folding them in would
  // mean restating a hundred-odd declared sizes as new numbers, and the result would
  // be the same pixels reached by a longer route.
  textScale: 0,
  lineScale: 23,
  paraScale: 1600,
  posterText: 103,
  posterSpace: 90,
  posterLine: 120,
  // A copy, not the object itself: a normalised record is handed around freely and
  // one in-place edit to it would otherwise rewrite the fallback below.
  fsrs: { ...CNL_FSRS_DEFAULT }
};

/* What each reader scale steps by, and how far it reaches.

   Two rungs either side of the default and no further, so the pair is there to nudge
   a note that reads too small or too airy rather than to offer the whole range the old
   ladders did: at the ends the button goes dead instead of a list running out. All
   three move far enough for one click to be worth seeing - text 5% a step, the two
   spacings 10% - so two rungs is a real reach on each: ±10% of a size, ±20% of a
   spacing.

   The ladders are built from the default and the step rather than written out, so the
   ends cannot drift away from the middle when either of those changes. The server
   validates a posted scale against the same five numbers. */
// Consumer TypeSettings: size is millipoints, line is sixteenths, paragraph is permille.
const CNL_SCALE_STEP = {textScale:250,lineScale:1,paraScale:300,
  snapshotTextScale:250,snapshotLineScale:1,snapshotParaScale:300};
function cnlConsumerParagraphScale(key, defaultOffset=0) {
  const offset = (cnlPrefs[key] - CNL_PREFS_DEFAULT[key]) / CNL_SCALE_STEP[key];
  return Math.pow(2, (offset + defaultOffset) / 2);
}
const CNL_SCALE_LADDERS = {
  textScale:Array.from({length:13},(_,i)=>(i-6)*250),
  lineScale:Array.from({length:17},(_,i)=>16+i),
  paraScale:[1000,1300,1600,1900,2200],
  snapshotTextScale:Array.from({length:13},(_,i)=>(i-6)*250),
  snapshotLineScale:Array.from({length:17},(_,i)=>16+i),
  snapshotParaScale:[1000,1300,1600,1900,2200]
};
function cnlScaleStepLabel(key){
  const value=Number(cnlPrefs[key]);
  if(key==='textScale'||key==='snapshotTextScale'){
    return value===0?'0':(value>0?'+':'\u2212')+String(Math.abs(value)/1000);
  }
  const values=CNL_SCALE_LADDERS[key];
  const offset=values.indexOf(value)-values.indexOf(CNL_PREFS_DEFAULT[key]);
  return offset===0?'0':(offset>0?'+':'\u2212')+Math.abs(offset);
}

// One preference key, one ladder, one step. The value is the rung the pair is sitting
// on, so the menu reads it back rather than counting clicks. What the row shows is the
// rung counted from the default, not the percentage it stands for.
function cnlScaleGroup(label, key) {
  return {
    kind: key, label: label, values: CNL_SCALE_LADDERS[key],
    step: CNL_SCALE_STEP[key] || (key==='snapshotTextScale'?5:10),
    read: () => cnlPrefs[key],
    write: value => { cnlPrefs[key] = Number(value); },
    display: () => cnlScaleStepLabel(key)
  };
}

function cnlNormaliseFsrs(raw) {
  const src = (raw && typeof raw === 'object') ? raw : {};
  const out = {};
  Object.keys(CNL_FSRS_CHOICES).forEach(key => {
    const readerKey = key.startsWith('snapshot') ? key.charAt(8).toLowerCase()+key.slice(9) : key;
    const wanted = Number(src[key] ?? src[readerKey]);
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
  //
  // The reader's three scales come off the record when the record offers a rung this
  // build's menu also offers, and off the defaults otherwise: a hand-edited 130 opens
  // at 102 rather than being clamped to the top of a ladder it was never picked from.
  // The poster's three always come off the defaults, because nothing offers them and
  // honouring a stored one would leave a poster at a size this build cannot change.
  // Version 2 moved the reader's default face to Averia Serif Libre, so a record
  // written before it is not consulted for the font: the note changes over once,
  // and any font picked afterwards is honoured because that record carries 2.
  const src = (raw && typeof raw === 'object') ? raw : {};
  const out = {
    ...CNL_PREFS_DEFAULT,
    appearance: ['system','light','dark'].includes(src.appearance) ? src.appearance : CNL_PREFS_DEFAULT.appearance,
    font: src.consumerViewerVersion===2 && CNL_VIEW_FONTS[src.font] ? src.font : CNL_PREFS_DEFAULT.font,
    snapshotFont: CNL_SNAPSHOT_FONTS[src.snapshotFont] ? src.snapshotFont : CNL_PREFS_DEFAULT.snapshotFont,
    // Built fresh, so the spread's shared fsrs object is replaced rather than handed
    // out to a caller free to edit it in place.
    fsrs: cnlNormaliseFsrs(src.fsrs)
  };
  Object.keys(CNL_SCALE_LADDERS).forEach(key => {
    const readerKey = key.startsWith('snapshot') ? key.charAt(8).toLowerCase()+key.slice(9) : key;
    const wanted = Number(src[key] ?? src[readerKey]);
    if (src.typeLadderVersion===2 && CNL_SCALE_LADDERS[key].indexOf(wanted) >= 0) out[key] = wanted;
  });
  return out;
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
  cnlApplyAppearance();
  // View classes first: they decide which spec is on the page. The paragraph scale
  // next, because it moves that spec's gaps. The reader type pass last, multiplying
  // whatever the spec says each element is.
  cnlApplyViewClasses();
  cnlApplyParaScale();
  cnlApplyReaderType();
  cnlApplyPosterType();
  cnlRepaintPickers();
}

const cnlSystemAppearance = window.matchMedia('(prefers-color-scheme: dark)');
function cnlApplyAppearance(){
  document.documentElement.classList.toggle('cnl-dark',cnlPrefs.appearance==='dark'||
    (cnlPrefs.appearance==='system'&&cnlSystemAppearance.matches));
}
cnlSystemAppearance.addEventListener('change',cnlApplyAppearance);

function cnlOpenAppearance(){
  const dialog=document.createElement('dialog');dialog.id='cnlAppearanceDialog';dialog.className='cnl-study-editor';
  dialog.setAttribute('aria-label','Appearance');
  const heading=document.createElement('h2');heading.textContent='Appearance';dialog.append(heading);
  for(const [value,title] of [['system','Use Windows setting'],['light','Light mode'],['dark','Dark mode']]){
    const label=document.createElement('label'), input=document.createElement('input');
    input.type='radio';input.name='cnlAppearance';input.value=value;input.checked=cnlPrefs.appearance===value;
    input.addEventListener('change',()=>{
      cnlPrefs.appearance=value;cnlApplyAppearance();cnlSavePrefs();
    });
    label.append(input,document.createTextNode(title));dialog.append(label);
  }
  cnlStudyButton(dialog,'Done',()=>dialog.close(),true);
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  document.body.append(dialog);dialog.showModal();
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

  const font = cnlPrefs.font || 'averia-serif';
  cnl$('#paper')?.style.setProperty('--cnl-note-body-font','"'+(CNL_VIEW_FONTS[font]||'Arial')+'"');
  body.classList.toggle('cnl-font-inter', font === 'inter');
  body.classList.toggle('cnl-font-averia', font === 'averia');
  body.classList.toggle('cnl-snapshot-font-inter', cnlPrefs.snapshotFont === 'inter');
  body.classList.toggle('cnl-snapshot-font-averia', cnlPrefs.snapshotFont === 'averia');
}

// The paragraph spacing. Every gap between blocks in the view stylesheet is written
// as `calc(<the spec's own em> * var(--cnl-para-scale,1))`, so this one property
// moves all of them and the spec stays the only place that says how much room each
// level takes. It reads a baked 70 now rather than a percentage off a control, but
// the mechanism is the one that was built for the control: one token, and the fifteen
// block paddings plus the tight-pair gap all hang off it.
//
// Inline on #paper, not on body and not in a stylesheet: a note export rebuilds the
// page around a copy of #paper, and an inline property on that copy is what carries
// the setting into the PDF or PNG. The export path states it again in its own CSS for
// the case where the wrapper is built fresh rather than cloned.
function cnlApplyParaScale() {
  const paper = cnl$('#paper');
  if (!paper) return;
  paper.style.setProperty('--cnl-para-scale', String(cnlPrefs.paraScale/1600));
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
    cnlPaintReaderTitle();
    try { cnlPaintNewNoteButtons(); } catch (_) {}
    cnlNoteZoomApply();
    observer.takeRecords();
  });
  observer.observe(document.body, { attributes: true, attributeFilter: ['class'] });
}

/* Folder over document name in the notes viewer, two smaller lines. setAppView
   still writes "folder / name" into #breadcrumb; this replaces that with spans
   the stylesheet can size independently. */
function cnlPaintReaderTitle() {
  const crumb = cnl$('#breadcrumb');
  if (!crumb) return;
  if (!document.body.classList.contains('view-reader')) {
    crumb.classList.remove('cnl-reader-title');
    return;
  }
  let doc = null;
  try {
    doc = (typeof getCurrentReaderDocument === 'function') ? getCurrentReaderDocument() : null;
  } catch (_) { doc = null; }
  let label = {};
  try {
    label = (typeof readerDocLabel !== 'undefined' && readerDocLabel) ? readerDocLabel : {};
  } catch (_) { label = {}; }
  const rawName = label.name || (doc && doc.displayName) || '';
  let stripped = '';
  try {
    stripped = (typeof stripDocxExtension === 'function')
      ? stripDocxExtension((doc && doc.fileName) || '')
      : ((doc && doc.fileName) || '');
  } catch (_) { stripped = ''; }
  const name = rawName || stripped || 'Reader';
  let folder = label.folder || (doc && doc.folderName) || '';
  if (!folder) {
    try {
      folder = (typeof currentSubject !== 'undefined' && currentSubject) ? currentSubject : '';
    } catch (_) { folder = ''; }
  }
  crumb.classList.add('cnl-reader-title');
  crumb.replaceChildren();
  if (folder) {
    const folderEl = document.createElement('span');
    folderEl.className = 'cnl-reader-title-folder';
    folderEl.textContent = folder;
    crumb.appendChild(folderEl);
  }
  const fileEl = document.createElement('span');
  fileEl.className = 'cnl-reader-title-file';
  fileEl.textContent = name;
  crumb.appendChild(fileEl);
}

function cnlWatchAppView() {
  if (typeof setAppView !== 'function' || setAppView.cnlWrapsView) return;
  const original = setAppView;
  const wrapped = function (view) {
    const result = original.apply(this, arguments);
    if (view === 'reader' || view === 'subject') {
      document.body.removeAttribute('data-cnl-tab');
      try { cnlDrawerOpen(false); } catch (_) {}
    }
    // The page opens the contents list with the note on desktop. Outline is
    // its own button now, so a note starts with that list closed.
    if (view === 'reader') {
      document.body.classList.remove('reader-sidebar-open');
      document.body.classList.add('reader-sidebar-hidden');
      try { cnlInstallOutlineButton(); } catch (_) {}
      try { cnlInstallInkEditPills(); } catch (_) {}
      try { cnlInstallTypeMenu(); } catch (_) {}
    }
    try { cnlPaintReaderTitle(); } catch (_) {}
    try { cnlPaintHomeBack(); } catch (_) {}
    try { cnlWatchGoHome(); } catch (_) {}
    return result;
  };
  wrapped.cnlWrapsView = true;
  setAppView = wrapped;
}

function cnlWatchSidebarToggleLabel() {
  if (typeof updateReaderSidebarToggle !== 'function' || updateReaderSidebarToggle.cnlDrawerLabel) return;
  const original = updateReaderSidebarToggle;
  const wrapped = function () {
    original.apply(this, arguments);
    const btn = cnl$('#readerSidebarToggle');
    if (!btn) return;
    btn.title = 'Open menu';
    btn.setAttribute('aria-label', 'Open menu');
    btn.removeAttribute('aria-expanded');
  };
  wrapped.cnlDrawerLabel = true;
  updateReaderSidebarToggle = wrapped;
}

/* Left hamburger opens the app drawer. Outline is a separate fixed button on
   the far right: putting it in .reader-header-actions hid it past Snapshot /
   Pen / Canvas, and a capture listener on the original ☰ still ran after the
   page's own click (target-phase order), so ☰ kept toggling the contents. */
let cnlOutlineToggleAt = 0;
function cnlToggleReaderOutline(event) {
  if (event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }
  const now = Date.now();
  if (now - cnlOutlineToggleAt < 250) return;
  cnlOutlineToggleAt = now;
  if (innerWidth <= 900) {
    document.body.classList.toggle('reader-sidebar-open');
  } else {
    document.body.classList.toggle('reader-sidebar-hidden');
  }
  if (typeof updateReaderSidebarToggle === 'function') updateReaderSidebarToggle();
}
window.cnlToggleReaderOutline = cnlToggleReaderOutline;

function cnlMoveSidebarToggle() {
  const toggle = cnl$('#readerSidebarToggle');
  const nav = cnl$('#topLeftNav');
  if (!toggle || !nav) return;
  const source = toggle.dataset.cnlDrawerBound === '1' ? toggle : toggle.cloneNode(true);
  source.dataset.cnlDrawerBound = '1';
  source.title = 'Open menu';
  source.setAttribute('aria-label', 'Open menu');
  source.removeAttribute('aria-expanded');
  if (source !== toggle) toggle.replaceWith(source);
  if (source.parentElement !== nav) nav.insertBefore(source, nav.firstChild);
  if (source.dataset.cnlDrawerClick === '1') return;
  source.dataset.cnlDrawerClick = '1';
  source.addEventListener('click', event => {
    event.preventDefault();
    event.stopImmediatePropagation();
    if (document.body.classList.contains('view-reader')) cnlDrawerOpen(true);
  });
}

function cnlInstallOutlineButton() {
  let pill = cnl$('#cnlOutlinePill');
  if (!pill) {
    pill = document.createElement('div');
    pill.id = 'cnlOutlinePill';
  }
  let btn = cnl$('#cnlOutlineBtn');
  if (!btn) {
    btn = document.createElement('button');
    btn.id = 'cnlOutlineBtn';
    btn.type = 'button';
  }
  cnlMarkPillIcon(btn, CNL_OUTLINE_ICON, 'Outline', 'Show or hide the outline');
  if (btn.parentElement !== pill) pill.appendChild(btn);
  if (document.body && pill.parentElement !== document.body) {
    document.body.appendChild(pill);
  }
  if (btn.dataset.cnlOutlineBound === '1') return;
  btn.dataset.cnlOutlineBound = '1';
  btn.addEventListener('click', cnlToggleOutline);
}

function cnlToggleOutline(event) {
  if (cnlPdfState && cnlPdfState.doc) {
    if (event) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
    cnlPdfToggleOutline();
    return;
  }
  cnlToggleReaderOutline(event);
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
  { after: ['boldside1'], then: ['boldside2', 'boldside3'],              cls: 'cnl-tight-after-bs1b' },
  { after: ['boldside2'], then: ['boldside3'],                           cls: 'cnl-tight-after-bs2' },

  /* Two blocks of the same level. The class each earns is set by the level's
     padding-bottom in the Relaxed spec, which is what the matching rule subtracts
     from the 12px gap - so levels that share a padding-bottom share a class:
     h1-h3 all sit on 0.75em. H4 and BoldSide 1 no longer share a bottom pad. */
  { same: ['h1', 'h2', 'h3'],   cls: 'cnl-tight-after-heading' },
  { same: ['h4'],               cls: 'cnl-tight-after-bs1' },
  { same: ['boldside1'],        cls: 'cnl-tight-after-bs1b' },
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
// Font face is deliberately absent: swapping Inter for Averia does not change
// any computed point size, and treating it as a spec change was what made the
// note unwind every run to Word's authored size and then rewrite the scale, so
// the text jumped twice and wrapped again each time the face moved.
const CNL_TYPE_SPEC_CLASSES = ['cnl-reading-view'];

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

function cnlTypeWrite(el,base,fontDeltaPt,lineTimes,restore=false){
  if(restore){
    if(base.fsInline)el.style.setProperty('font-size',base.fsInline,base.fsPriority);else el.style.removeProperty('font-size');
    if(base.lhInline)el.style.setProperty('line-height',base.lhInline,base.lhPriority);else el.style.removeProperty('line-height');
    return;
  }
  if(!base.fs)return;
  const heading=el.closest('.h1,.h2,.h3,.h4,.boldside1,.boldside2,.boldside3,.word-h1,.word-h2,.word-h3,.word-h4,.word-boldside1,.word-boldside2,.word-boldside3');
  const size=(heading?base.fs:17)+fontDeltaPt*4/3;
  const leading=size*(heading?1.125:1.3696)*lineTimes;
  el.style.setProperty('font-size',size+'px','important');
  el.style.setProperty('line-height',leading+'px','important');
  if(el.classList.contains('doc-list'))el.style.setProperty('--cnl-list-first-line-height',leading+'px');
}

// The consumer bridge adds paragraph air as pixels, rather than scaling Word gaps.
function cnlConsumerParagraphs(root){
  const gap=cnlConsumerParagraphScale('paraScale',1);
  const proseGap=8*gap, bulletGap=3*gap;
  const headings='.h1,.h2,.h3,.h4,.boldside1,.boldside2,.boldside3';
  root.querySelectorAll('.doc-block').forEach(block=>{
    if(block.closest('table')||block.matches(headings))return;
    const list=block.querySelector(':scope > .doc-list');
    const nextList=block.nextElementSibling?.querySelector(':scope > .doc-list');
    const depth=Number(list?.getAttribute('data-list-level'))||0;
    const nextDepth=Number(nextList?.getAttribute('data-list-level'))||0;
    block.style.setProperty('margin-top','0','important');block.style.setProperty('margin-bottom','0','important');
    block.style.setProperty('padding-top',(list&&!block.previousElementSibling?6*gap:0)+'px','important');
    block.style.setProperty('padding-bottom',(list&&nextList?(depth||nextDepth?2*Math.SQRT2*gap:bulletGap):proseGap)+'px','important');
  });
  root.querySelectorAll('.doc-p').forEach(paragraph=>{
    if(paragraph.closest('table')||paragraph.closest(headings))return;
    const inBlock=paragraph.parentElement?.classList.contains('doc-block');
    paragraph.style.setProperty('margin-top','0','important');
    paragraph.style.setProperty('margin-bottom',(inBlock?0:proseGap)+'px','important');
  });
  let previous=null;
  root.querySelectorAll('.doc-block,table').forEach(block=>{
    if(block.tagName!=='TABLE'&&block.closest('table'))return;
    if(!block.matches(headings)){previous=block;return;}
    const side=block.matches('.boldside2,.boldside3');
    if(previous){
      previous.style.setProperty('margin-bottom','0','important');previous.style.setProperty('padding-bottom','0','important');
      previous.querySelector(':scope > .doc-p')?.style.setProperty('margin-bottom','0','important');
      const box=previous.parentElement;
      if(box&&previous===box.lastElementChild&&box.matches('.cnl-bs-section,.cnl-table-box,.cnl-section-table-box')&&!box.contains(block)){
        box.style.setProperty('margin-bottom','0','important');
        if(box.classList.contains('cnl-bs-section'))box.style.setProperty('padding-bottom','0','important');
      }
    }
    const before=block.matches('.h2')?12:block.matches('.boldside1')?10:side?8:4;
    block.style.setProperty('margin-top',(before*gap+(side?2:0))+'px','important');
    const nextList=block.nextElementSibling?.querySelector(':scope > .doc-list');
    block.style.setProperty('margin-bottom',(nextList?6*gap:proseGap)+'px','important');
    block.style.setProperty('padding-top','0','important');block.style.setProperty('padding-bottom','0','important');
    const title=block.querySelector(':scope > .doc-p');
    if(title){title.style.setProperty('margin-top','0','important');title.style.setProperty('margin-bottom','0','important');}
    previous=block;
  });
  root.querySelectorAll('.cnl-bs-section').forEach(section=>{
    section.style.setProperty('padding-bottom','0','important');
    if(section.lastElementChild?.matches(headings))section.style.setProperty('margin-bottom','0','important');
  });
  window.cnlIndentHeadingPrefixes?.(root);window.cnlAlignBulletMarkers?.(root);
}

function cnlTypeUnwind(nodes) {
  nodes.forEach(el => {
    const base = cnlTypeBase.get(el);
    if (base) cnlTypeWrite(el, base, 0, 1.5, true);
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
  const text = cnlPrefs.textScale/1000;
  const line = cnlPrefs.lineScale/CNL_PREFS_DEFAULT.lineScale;
  const idle = spec + '|' + text + '|' + line + '|' + cnlPrefs.paraScale;

  // A render must still walk: the nodes are new. A later prefs apply with the
  // same spec and the same scales must not. Clearing idle on render was what
  // made the body-class observer immediately unwind the note and write it
  // again, so the text wrapped twice every time a note opened or the font
  // moved.
  if (!root && cnlTypeIdle === idle) return;
  cnlTypeIdle = idle;
  target.style.setProperty('--cnl-notes-table-size',(13+text*4/3)+'px');

  const nodes = [target].concat(cnl$$('*', target));

  // Two things used to move the spec out from under a cached base without
  // re-rendering the note: changing the face, and the body gaining
  // cnl-reading-view after the app had already measured. The face is no longer
  // part of the spec, so it cannot unwind the note. Reading-view still can, and
  // an inline px size written at !important outranks the stylesheet the base
  // was read from, so measuring again without unwinding would fold the old
  // spec into the new one. The authored values go back first and the cache is
  // dropped.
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

  /* The section bands go on the end of this pass rather than after it.

     They are measured in the heading's own type, so they have to follow the write
     above. They are also written inline, and the unwind at the top of this pass
     puts Word's authored style attribute back over the whole note - so a band
     written before any later run of this pass is simply gone, which is what had
     the heads coming out in Word's colour with no rule under them. Being the last
     thing it does makes the band as durable as the type it is sized from. */
  try { cnlStyleSections(cnl$('#paper'));cnlConsumerParagraphs(target); } catch (_) {}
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

/* The settings-menu builder: the tick column, the aria-checked repaint, the scale
   rows, opening on click, closing on any other click or on Escape, staying open while
   picking, and the measure-then-clamp positioning. The caller supplies the host, the
   two ids, the groups, the sentence that describes the current settings and what a
   pick should re-apply.

   One menu calls it now - the reader's "Aa", which offers a face and the three
   scales - but it stays a builder over a group list rather than being folded into
   that one call, because the shape is what holds a group's read, write and repaint
   together, and a group is either a list of picks or a pair of steps around one.

   menuHost is separate from host so a menu can be hung somewhere other than
   document.body. Nothing needs that at the moment. The poster's menu did:
   #aiPosterBackdrop stacks at z-index 120000 against .cnl-save-menu's 80, so a fixed
   box on the body sat behind the poster and was never seen, while hanging it inside
   the backdrop put it in that stacking context instead - the backdrop's own
   overflow:hidden does not clip it, because an ancestor only clips a fixed descendant
   when it is also that descendant's containing block. */
/* Where a picker button sits if it is not simply appended to its host. The
   snapshot Aa goes in front of Pen, and Pen lives inside a wrap, so the wrap is
   the neighbour rather than the button inside it. */
function cnlPickMenuBefore(cfg, host) {
  if (!cfg.before) return null;
  const el = cnl$(cfg.before);
  if (!el) return null;
  const wrap = el.closest && el.closest('.cnl-pen-wrap');
  const node = (wrap && wrap.parentNode === host) ? wrap : el;
  return node.parentNode === host ? node : null;
}

function cnlTypeMenuGroups(snapshot = false) {
  if(snapshot) return [
    {kind:'font',label:'Font',values:CNL_SNAPSHOT_FONT_ORDER,labels:CNL_SNAPSHOT_FONTS,
      read:()=>cnlPrefs.snapshotFont,write:value=>{cnlPrefs.snapshotFont=value;}},
    cnlScaleGroup('Text size','snapshotTextScale'),
    cnlScaleGroup('Line spacing','snapshotLineScale'),
    cnlScaleGroup('Paragraph spacing','snapshotParaScale')
  ];
  return [
    { kind: 'font', label: 'Font', values: CNL_VIEW_FONT_ORDER, labels: CNL_VIEW_FONTS,
      read: () => cnlPrefs.font,
      write: value => { cnlPrefs.font = value; } },
    cnlScaleGroup('Text size', 'textScale'),
    cnlScaleGroup('Line spacing', 'lineScale'),
    cnlScaleGroup('Paragraph spacing', 'paraScale')
  ];
}

function cnlSnapshotTypeMenuDescribe(){
  return CNL_SNAPSHOT_FONTS[cnlPrefs.snapshotFont]+' · size '+cnlScaleStepLabel('snapshotTextScale')+'pt · lines '+cnlScaleStepLabel('snapshotLineScale')+' · paragraphs '+cnlScaleStepLabel('snapshotParaScale');
}
function cnlTypeMenuDescribe(){
  return CNL_VIEW_FONTS[cnlPrefs.font]+' · size '+cnlScaleStepLabel('textScale')+'pt · lines '+cnlScaleStepLabel('lineScale')+' · paragraphs '+cnlScaleStepLabel('paraScale');
}

function cnlTypeMenuChanged() {
  cnlApplyPrefs();
}

function cnlInstallPickMenu(cfg) {
  const host = cnl$(cfg.host);
  if (!host || cnl$('#' + cfg.btnId)) return;

  const btn = document.createElement('button');
  btn.id = cfg.btnId;
  btn.type = 'button';
  btn.className = cfg.btnClass;
  btn.textContent = 'Aa';
  btn.setAttribute('aria-haspopup', 'true');
  btn.setAttribute('aria-expanded', 'false');
  const before = cnlPickMenuBefore(cfg, host);
  if (cfg.prepend && host.firstChild) host.insertBefore(btn, host.firstChild);
  else if (before) host.insertBefore(btn, before);
  else host.append(btn);

  const menu = document.createElement('div');
  menu.id = cfg.menuId;
  menu.className = 'cnl-save-menu cnl-view-menu';
  menu.hidden = true;
  menu.setAttribute('role', 'menu');

  const groups = cfg.groups;
  const picks = [];
  const steppers = [];
  groups.forEach(group => {
    const heading = document.createElement('div');
    heading.className = 'cnl-view-menu-label';
    heading.textContent = group.label;
    menu.append(heading);

    // A scale is a pair of buttons around the rung it sits on rather than a row per
    // rung: the note behind the menu moves once per click either way, and the end of
    // the ladder is two clicks away instead of two rows down.
    if (group.step) {
      const row = document.createElement('div');
      row.className = 'cnl-view-step';

      const minus = document.createElement('button');
      minus.type = 'button';
      minus.textContent = '\u2212';
      minus.setAttribute('aria-label', 'Decrease ' + group.label + ' by one step');

      const value = document.createElement('span');
      value.className = 'cnl-view-step-value';

      const plus = document.createElement('button');
      plus.type = 'button';
      plus.textContent = '+';
      plus.setAttribute('aria-label', 'Increase ' + group.label + ' by one step');

      row.append(minus, value, plus);
      menu.append(row);
      steppers.push({ group: group, minus: minus, plus: plus, value: value });
      return;
    }

    group.values.forEach(value => {
      const opt = document.createElement('button');
      opt.type = 'button';
      opt.setAttribute('role', 'menuitemradio');
      opt.dataset.kind = group.kind;
      opt.dataset.value = String(value);

      const tick = document.createElement('span');
      tick.className = 'cnl-view-tick';
      tick.textContent = '\u2713';
      const label = group.labels ? group.labels[value] : String(value);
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
    steppers.forEach(s => {
      const at = s.group.values.indexOf(Number(s.group.read()));
      s.value.textContent = s.group.display();
      // Dead at the ends rather than wrapping or clamping: there is nothing past two
      // rungs from the default for either button to offer.
      s.minus.disabled = at <= 0;
      s.plus.disabled = at < 0 || at >= s.group.values.length - 1;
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
      // never reflows the bar it hangs from. When the button sits in a bottom
      // corner there is no room underneath, so it hangs above instead.
      const r = btn.getBoundingClientRect();
      menu.style.maxHeight = '';
      menu.style.left = '8px';
      const width = menu.offsetWidth || 220;
      menu.style.left = Math.max(8, Math.min(
        r.left + r.width / 2 - width / 2, window.innerWidth - width - 8)) + 'px';
      const height = menu.offsetHeight || 280;
      const gap = 6;
      const roomBelow = window.innerHeight - r.bottom - gap - 8;
      const roomAbove = r.top - gap - 8;
      if (roomBelow < height && roomAbove > roomBelow) {
        const fit = Math.min(height, Math.max(160, roomAbove));
        menu.style.maxHeight = fit + 'px';
        menu.style.top = Math.max(8, r.top - gap - fit) + 'px';
      } else {
        menu.style.top = (r.bottom + gap) + 'px';
        menu.style.maxHeight = Math.max(160, roomBelow) + 'px';
      }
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

  // One rung a click, then the same save and re-apply a face pick runs. The row is
  // inside the menu, which stops propagation, so the menu survives its own buttons and
  // the note behind it can be watched moving.
  steppers.forEach(s => {
    const move = by => () => {
      const at = s.group.values.indexOf(Number(s.group.read()));
      const next = s.group.values[at + by];
      if (next === undefined) return;
      s.group.write(next);
      cnlSavePrefs();
      cfg.onChange();
    };
    s.minus.addEventListener('click', move(-1));
    s.plus.addEventListener('click', move(1));
  });

  cnlPickerPainters.push(paint);
  paint();
}

/* The reading-settings menu, hung off the centred "Aa" button.

   It used to be two menus, and then three groups with a Compact/Relaxed switch at
   the top. Compact went first, then the three scales went with the poster's, and now
   the reader's three are back - as a pair of steps around the value rather than the
   long ladders they were, so the menu is a face and three rows instead of thirty-one
   rows. The snapshot toolbar has the same four groups, hanging inside the backdrop
   so the menu is not sat behind it. */
function cnlInstallTypeMenu() {
  const host = cnl$('.reader-header-actions');
  const btn = cnl$('#cnlTypeBtn');
  if (host && btn && btn.parentElement !== host) host.insertBefore(btn, host.firstChild);
  cnlInstallPickMenu({
    host: '.reader-header-actions',
    menuHost: 'body',
    prepend: true,
    btnId: 'cnlTypeBtn',
    menuId: 'cnlTypeMenu',
    btnClass: 'icon-btn reader-only',
    ariaLabel: 'Reading settings: ',
    describe: cnlTypeMenuDescribe,
    groups: cnlTypeMenuGroups(),
    onChange: cnlTypeMenuChanged
  });
}

function cnlInstallPosterTypeMenu() {
  cnlInstallPickMenu({
    host: '.ai-poster-toolbar-inner',
    menuHost: '#aiPosterBackdrop',
    before: '#cnlPosterPenBtn',
    btnId: 'cnlPosterTypeBtn',
    menuId: 'cnlPosterTypeMenu',
    btnClass: 'ai-poster-tool-btn',
    ariaLabel: 'Snapshot settings: ',
    describe: cnlSnapshotTypeMenuDescribe,
    groups: cnlTypeMenuGroups(true),
    onChange: cnlTypeMenuChanged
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
// Outline seeks must follow the desktop layout/type passes, not the raw DOCX render.
let cnlReaderSeekCancel = null;
window.cnlSeekReaderHeading = function (target) {
  if (cnlReaderSeekCancel) cnlReaderSeekCancel();
  if (!target) return;
  let stopped = false, queued = false, observer = null, timer = null;
  const root = target.closest('.doc-root');
  const stop = () => {
    stopped = true;
    if (observer) observer.disconnect();
    clearTimeout(timer);
    for (const name of ['wheel', 'touchstart', 'pointerdown', 'keydown'])
      window.removeEventListener(name, stop, true);
    if (cnlReaderSeekCancel === stop) cnlReaderSeekCancel = null;
  };
  cnlReaderSeekCancel = stop;
  const align = () => {
    if (stopped || queued) return;
    queued = true;
    requestAnimationFrame(() => requestAnimationFrame(() => {
      queued = false;
      if (stopped || !target.isConnected) return;
      if (!document.body.classList.contains('view-reader') || !target.getClientRects().length) return;
      // Reserve toolbar space even while its auto-hide transition is running.
      const header = document.querySelector('.app-header');
      const inset = (header ? header.getBoundingClientRect().height : 0) + 12;
      const old = target.style.getPropertyValue('scroll-margin-top');
      const priority = target.style.getPropertyPriority('scroll-margin-top');
      target.style.setProperty('scroll-margin-top', inset + 'px', 'important');
      target.scrollIntoView({behavior:'instant', block:'start', inline:'nearest'});
      if (old) target.style.setProperty('scroll-margin-top', old, priority);
      else target.style.removeProperty('scroll-margin-top');
    }));
  };
  // Fonts, images and desktop wrappers can all change a heading's final position.
  if (root && typeof ResizeObserver === 'function') {
    observer = new ResizeObserver(align);
    observer.observe(root);
  }
  if (document.fonts) document.fonts.ready.then(align);
  for (const name of ['wheel', 'touchstart', 'pointerdown', 'keydown'])
    window.addEventListener(name, stop, {capture:true, passive:true});
  timer = setTimeout(stop, 2500);
  align();
};

function cnlWatchRender() {
  if (typeof renderDocumentBlob !== 'function' || renderDocumentBlob.cnlWrapsRender) return;

  const original = renderDocumentBlob;
  const wrapped = async function () {
    const result = await original.apply(this, arguments);
    const root = result && result.root;
    try { cnlMarkTablesHeaderOn(root); } catch (_) {}
    // Before the layout pass, which measures blocks: the section wrappers change
    // what is a sibling of what, so they have to be in place first.
    try { cnlSectionPaper(cnl$('#paper')); } catch (_) {}
    try { await cnlLayoutPass(root); } catch (_) {}
    try { cnlMarkTightPairs(root); } catch (_) {}
    try { cnlApplyTablePalette(); } catch (_) {}
    try { cnlInstallLayoutGrips(root); } catch (_) {}
    // View classes before the type walk, so a note is never measured under the
    // app's pre-reader styles and then rewritten once cnl-reading-view lands.
    try { cnlApplyViewClasses(); } catch (_) {}
    try { cnlApplyParaScale(); } catch (_) {}
    try { cnlApplyReaderType(root); } catch (_) {}
    // Last, and after the type pass: the canvases are sized to the laid-out page,
    // so they have to be measured once nothing else is going to move it.
    try { cnlInkOnRender(); } catch (_) {}
    try { cnlPaintReaderTitle(); } catch (_) {}
    try { window.cnlRecordOpenedNote?.(); } catch (_) {}
    // The app queued its original seek before these layout changes completed.
    try {
      const options = arguments[1] || {};
      const heads = headingElements(root);
      const index = options.scrollHeadingIndex == null
        ? heads.findIndex(h => h.classList.contains('h1')) : Number(options.scrollHeadingIndex);
      window.cnlFocusReaderHeading?.(index);
      window.cnlSeekReaderHeading(heads[index]);
    } catch (_) {}
    return result;
  };
  wrapped.cnlWrapsRender = true;
  renderDocumentBlob = wrapped;
}

function cnlWatchH1SectionView() {
  const selector = '.doc-p.h1,.doc-p.h2,.doc-p.h3,.doc-p.h4';
  const hidden = 'cnl-reader-scope-hidden';
  let selected = null;
  const level = node => ['h1','h2','h3','h4'].findIndex(name => node.classList.contains(name)) + 1;
  const label = node => {
    const copy = node.cloneNode(true);copy.querySelectorAll('.cnl-heading-toggle').forEach(n => n.remove());
    return node.dataset.headingText || copy.textContent.trim();
  };
  function focus(node) {
    const root = activeDocumentRoot;
    if (!root || !node || !root.contains(node)) return false;
    root.querySelectorAll('.' + hidden + ',.cnl-section-hidden').forEach(el => el.classList.remove(hidden,'cnl-section-hidden'));
    const headings = headingElements(root), index = headings.indexOf(node);
    const all = Array.from(root.querySelectorAll(selector + ',.doc-p.boldside1'));
    // Navigation may target any heading, but visibility is always H1 to H1.
    const start = all.indexOf(node);
    const anchor = all.slice(0, start + 1).reverse().find(head => head.classList.contains('h1'));
    const stop = anchor ? all.slice(all.indexOf(anchor) + 1).find(head => head.classList.contains('h1')) : null;
    const units = [], wrappers = [];
    function visit(el) {
      if (el.matches('.cnl-bs-section,.cnl-h1-section,.cnl-card-flow,.cnl-document-pages')) {
        wrappers.push(el);Array.from(el.children).forEach(visit);
      } else if (!el.matches('.cnl-ink-wash,.cnl-ink-pen,.cnl-layout-grip')) units.push(el);
    }
    Array.from(root.children).forEach(visit);
    const first = anchor ? units.findIndex(el => el === anchor || el.contains(anchor)) : 0;
    let end = stop ? units.findIndex(el => el === stop || el.contains(stop)) : units.length;
    if (first < 0) return false;
    if (end <= first) end = first + 1; // Tables remain atomic, including merged cells.
    units.forEach((el,i) => el.classList.toggle(hidden,i < first || i >= end));
    wrappers.reverse().forEach(el => el.classList.toggle(hidden,Array.from(el.children).every(child => child.classList.contains(hidden))));
    if (index >= 0) {
      window.cnlCurrentHeadingIndex = index;
      activeSectionH1Index = containingH1HeadingIndex(index,root);
      window.cnlAiPosterScopeChanged?.(index);
    }
    selected = node;renderOutline();window.cnlSeekReaderHeading(node);
    return true;
  }
  function renderOutline() {
    const toc = document.querySelector('#toc'), root = activeDocumentRoot;
    if (!toc || !root) return;
    const heads = headingElements(root);
    let first = Math.min(Number(window.cnlCurrentHeadingIndex) || 0,heads.length - 1);
    while (first > 0 && !heads[first].classList.contains('h1')) first--;
    if (!heads[first]) { toc.textContent = 'No document headings';return; }
    const nextH1 = heads.slice(first + 1).find(el => el.classList.contains('h1'));
    const nodes = Array.from(root.querySelectorAll(selector + ',.doc-p.boldside1'));
    const end = nextH1 ? nodes.indexOf(nextH1) : nodes.length;
    const rows = nodes.slice(nodes.indexOf(heads[first]),end).filter(el => el === heads[first] || el.matches('.h2,.h3,.boldside1'));
    toc.replaceChildren();toc.classList.add('cnl-scoped-outline');
    rows.forEach(node => {
      const button = document.createElement('button');button.type = 'button';
      button.className = 'reader-heading cnl-scoped-outline-row';
      button.dataset.scopeDepth = node === heads[first] ? '0' : node.matches('.h2') ? '1' : node.matches('.h3') ? '2' : '3';
      button.textContent = label(node);button.classList.toggle('active',node === selected);
      if (node === selected) button.setAttribute('aria-current','location');
      button.onclick = () => { focus(node);hideReaderSidebar(); };
      toc.append(button);
    });
  }
  window.cnlFocusReaderHeading = index => focus(headingElements(activeDocumentRoot)[Number(index)]);
  applyH1SectionView = window.cnlFocusReaderHeading;
  navigateToHeadingInCurrentDocument = window.cnlFocusReaderHeading;
  renderReaderSidebar = renderOutline;
  if (!document.querySelector('#cnlReaderBottomPill')) {
    const dock = document.createElement('nav');dock.id = 'cnlReaderBottomPill';
    dock.setAttribute('aria-label','Notes navigation');
    function add(label,icon,run) {
      const button = document.createElement('button');button.type = 'button';
      button.title = label;button.setAttribute('aria-label',label);button.innerHTML = icon;
      button.onclick = run;dock.append(button);return button;
    }
    function page(direction) {
      const root = activeDocumentRoot;
      const host = root && typeof cnlZoomScrollHost === 'function' ? cnlZoomScrollHost(root) : document.scrollingElement;
      if (host) host.scrollBy({top:direction * Math.max(100,(host.clientHeight || innerHeight) - 100),behavior:'smooth'});
    }
    function heading(direction) {
      const heads = headingElements(activeDocumentRoot);
      const chapters = heads.map((node,index) => ({node,index})).filter(row => row.node.classList.contains('h1'));
      const current = Number(window.cnlCurrentHeadingIndex) || 0;
      let position = chapters.findLastIndex(row => row.index <= current);
      const target = chapters[position + direction];
      if (target) focus(target.node);
    }
    add('Snapshot',CNL_SNAPSHOT_ICON,() => {
      const saved = document.querySelector('#aiSavedPosterBtn');
      (saved && !saved.hidden ? saved : document.querySelector('#aiPosterTopBtn'))?.click();
    });
    add('Previous page',CNL_PREV_ICON,() => page(-1));
    add('Previous heading','<span aria-hidden="true">↑</span>',() => heading(-1));
    add('Next heading','<span aria-hidden="true">↓</span>',() => heading(1));
    add('Next page',CNL_NEXT_ICON,() => page(1));
    add('Outline',CNL_OUTLINE_ICON,() => (document.querySelector('#cnlOutlineBtn') || document.querySelector('#readerSidebarToggle'))?.click());
    document.body.append(dock);
  }
}

let cnlTagQueued = false;

function cnlTagCards() {
  if (cnlTagQueued) return;
  cnlTagQueued = true;

  // setTimeout, not requestAnimationFrame: a page that is never painted (a
  // backgrounded or zero-size window) would starve rAF and leave the note cards
  // unmanaged.
  setTimeout(async () => {
    cnlTagQueued = false;

    cnl$$('#subjectGrid .subject-card').forEach(card => {
      const name = card.querySelector('.subject-name');
      if (!name) return;
      const subject = String(name.textContent).trim();
      if (cnlWritableSubject(subject)) cnlManageSubjectCard(card, subject);
    });

    if (!document.body.classList.contains('view-subject')) return;
    const title = cnl$('#subjectTitle');
    if (!title) return;
    // The observed spelling, not the canonical one: everything downstream that
    // looks a subject up in the app's own state compares with ===.
    const subject = String(title.textContent).trim();
    if (!cnlWritableSubject(subject)) return;

    const cards = cnl$$('#chapterGrid .chapter-card');
    if (!cards.length) return;

    // Real filenames come from the server rather than from the card, because the
    // card only carries the display name and the two are not interchangeable.
    let list;
    try { list = await cnlAiNoteList(subject); } catch (_) { return; }

    cards.forEach(card => {
      const label = card.querySelector('.chapter-name');
      if (!label) return;
      const want = String(label.textContent).trim().toLowerCase();
      const doc = list.find(d => String(d.displayName || '').trim().toLowerCase() === want);
      if (doc) cnlManageChapterCard(card, doc, subject);
    });
  });
}

/* ---------- home: Deep Dive / Snapshots / Performance ---------- */

// The home tab has four states and they hang off #homeScreen rather than body,
// because setAppView owns the body classes and only ever shows or hides the whole
// screen. Nothing outside this block reads the attribute.
const CNL_HOME_LANDING = 'landing';
const CNL_HOME_DEEP = 'deep';
const CNL_HOME_RAPID = 'rapid';
const CNL_HOME_PDF = 'pdf';
const CNL_HOME_NOTEBOOK = 'notebook';
const CNL_HOME_PERFORMANCE = 'performance';

// What the header says while each home state is showing. setAppView writes
// 'Library' into #breadcrumb every time the home tab appears and knows nothing
// about the four states this layer added, so Deep Dive would otherwise be
// labelled with the name of the whole library.
const CNL_HOME_BREADCRUMB = {
  landing: '',
  deep: 'Notes',
  rapid: 'Snapshots',
  pdf: 'PDFs',
  notebook: 'Notebooks',
  performance: 'Performance'
};

let cnlHomePosters = { today: { read: 0, reviewed: 0 }, subjects: [] };
let cnlRapidLoading = false;
let cnlSnapFollowUp = false;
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
  if (label != null) crumb.textContent = label;
}

function cnlHomeCategoryOpen() {
  const home = cnl$('#homeScreen');
  return !!(document.body.classList.contains('view-home')
    && home && home.dataset.cnlHome && home.dataset.cnlHome !== CNL_HOME_LANDING);
}

function cnlPaintHomeBack() {
  const back = cnl$('#headerBackBtn');
  const homeBtn = cnl$('#headerHomeBtn');
  const inCategory = cnlHomeCategoryOpen();
  if (back && inCategory) {
    back.hidden = false;
    back.disabled = false;
    back.style.opacity = '1';
  }
  if (!homeBtn) return;
  if (inCategory) {
    homeBtn.hidden = false;
    homeBtn.disabled = false;
  } else if (document.body.classList.contains('view-home')) {
    homeBtn.hidden = true;
  }
}

function cnlHomeCategoryBack() {
  const home = cnl$('#homeScreen');
  const mode = home && home.dataset.cnlHome;
  if (mode === CNL_HOME_PDF) { cnlPdfBack(); return; }
  if (mode === CNL_HOME_NOTEBOOK) { cnlNbBack(); return; }
  if (mode === CNL_HOME_RAPID) { cnlRapidBack(); return; }
  cnlSetHomeMode(CNL_HOME_LANDING);
}

function cnlWatchHomeBack() {
  const back = cnl$('#headerBackBtn');
  if (!back || back.dataset.cnlHomeBack === '1') return;
  back.dataset.cnlHomeBack = '1';
  back.addEventListener('click', event => {
    if (!cnlHomeCategoryOpen()) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    cnlHomeCategoryBack();
  }, true);
}

function cnlHeaderGoHome() {
  try {
    document.body.classList.remove('reader-sidebar-open', 'cnl-pdf-outline-open');
    document.body.classList.add('reader-sidebar-hidden');
  } catch (_) {}
  try { currentSubject = null; } catch (_) {}
  try { currentReaderDocKey = null; } catch (_) {}
  try { appView = 'home'; } catch (_) {}
  document.body.classList.remove('view-subject', 'view-reader', 'reader-sidebar-open');
  document.body.classList.add('view-home');
  const home = cnl$('#homeScreen');
  const subject = cnl$('#subjectScreen');
  const reader = cnl$('#readerScreen');
  if (home) { home.hidden = false; home.style.display = ''; }
  if (subject) { subject.hidden = true; subject.style.display = 'none'; }
  if (reader) { reader.hidden = true; reader.style.display = 'none'; }
  try { cnlSetTab('home'); } catch (_) {}
  if (typeof setAppView === 'function') setAppView('home');
  cnlSetHomeMode(CNL_HOME_LANDING);
}

function cnlWatchGoHome() {
  if (typeof goHomeFromHeader === 'function' && !goHomeFromHeader.cnlGoesHome) {
    goHomeFromHeader = function () { cnlHeaderGoHome(); };
    goHomeFromHeader.cnlGoesHome = true;
  }
  const old = cnl$('#headerHomeBtn');
  if (old && old.dataset.cnlHomeClick !== '1') {
    const btn = old.cloneNode(true);
    btn.dataset.cnlHomeClick = '1';
    old.replaceWith(btn);
    btn.addEventListener('click', event => {
      event.preventDefault();
      event.stopImmediatePropagation();
      cnlHeaderGoHome();
    });
  }
  if (document.documentElement.dataset.cnlHomeDoc === '1') return;
  document.documentElement.dataset.cnlHomeDoc = '1';
  document.addEventListener('click', event => {
    const hit = event.target && event.target.closest && event.target.closest('#headerHomeBtn');
    if (!hit) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    cnlHeaderGoHome();
  }, true);
}

function cnlSetHomeMode(mode) {
  const home = cnl$('#homeScreen');
  if (!home) return;
  home.dataset.cnlHome = mode;
  document.body.dataset.cnlHome = mode;
  const homeTab = cnl$('#cnlTabBar [data-cnl-tab="home"]');
  if (document.body.dataset.cnlTab==='home' && homeTab) {
    homeTab.classList.toggle('cnl-active', mode===CNL_HOME_LANDING);
    if (mode===CNL_HOME_LANDING) homeTab.setAttribute('aria-current','page');
    else homeTab.removeAttribute('aria-current');
  }

  // The three option buttons stay on screen as a compact switcher once a mode is
  // chosen, so each one has to say whether it is the current mode.
  [[cnl$('#cnlHomeDeepDive'), CNL_HOME_DEEP],
   [cnl$('#cnlHomeRapidRevision'), CNL_HOME_RAPID],
   [cnl$('#cnlHomePdfs'), CNL_HOME_PDF],
   [cnl$('#cnlHomeNotebooks'), CNL_HOME_NOTEBOOK]].forEach(pair => {
    if (pair[0]) pair[0].classList.toggle('cnl-active', mode === pair[1]);
  });

  // Here rather than left to the body-class observer: moving between these four
  // states changes nothing on body, so that observer never fires for it. It does
  // fire on the way back from a subject or a note, where setAppView has just
  // overwritten the label with 'Library'.
  cnlPaintHomeBreadcrumb();
  try { cnlPaintHomeBack(); } catch (_) {}
  try { cnlPaintNewNoteButtons(); } catch (_) {}

  if (mode === CNL_HOME_LANDING) {
    try { cnlPaintH1Coverage(false); } catch (_) {}
  }
  if (mode === CNL_HOME_RAPID) cnlRapidRender();
  // Leaving the mode tears the page column down. It holds a decoded bitmap per
  // page, and a long PDF left mounted behind another tab is tens of megabytes of
  // images nobody is looking at.
  if (mode !== CNL_HOME_PDF) {
    try { cnlPdfLeave(); } catch (_) {}
  }
  if (mode !== CNL_HOME_NOTEBOOK) {
    try { cnlNbLeave(); } catch (_) {}
  }
  if (mode === CNL_HOME_PDF) {
    try { cnlMountPdfHeaderBar(); } catch (_) {}
    cnlPdfRender();
  }
  if (mode === CNL_HOME_NOTEBOOK) {
    try { cnlMountNbHeaderBar(); } catch (_) {}
    cnlNbShelfRender();
  }
  cnlPdfArmWatch(mode === CNL_HOME_PDF || mode === CNL_HOME_NOTEBOOK);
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

function cnlWaitDialog(title, message) {
  cnl$('#cnlWaitBackdrop')?.remove();
  const backdrop = document.createElement('div');
  backdrop.id = 'cnlWaitBackdrop';
  backdrop.className = 'folder-modal-backdrop show cnl-wait-backdrop';
  backdrop.setAttribute('role', 'dialog');
  backdrop.setAttribute('aria-modal', 'true');
  backdrop.setAttribute('aria-busy', 'true');
  backdrop.setAttribute('aria-labelledby', 'cnlWaitTitle');
  const modal = document.createElement('div');
  modal.className = 'folder-modal cnl-wait-modal';
  const heading = document.createElement('h2');
  heading.id = 'cnlWaitTitle';
  heading.textContent = title;
  const spin = document.createElement('div');
  spin.className = 'cnl-wait-spin';
  spin.setAttribute('aria-hidden', 'true');
  const body = document.createElement('p');
  body.className = 'cnl-wait-copy';
  body.textContent = message || 'One moment.';
  modal.append(heading, spin, body);
  backdrop.appendChild(modal);
  document.body.appendChild(backdrop);
  return {
    set(next) { if (next) body.textContent = next; },
    close() { if (backdrop.parentNode) backdrop.remove(); }
  };
}

function cnlWaitClose() {
  cnl$('#cnlWaitBackdrop')?.remove();
}

let cnlLibraryWait = null;

function cnlEnsureLibraryWait() {
  try {
    if (typeof pendingDocuments !== 'undefined' && pendingDocuments.length) return;
  } catch (_) {}
  if (cnlLibraryWait) return;
  cnlLibraryWait = cnlWaitDialog('Opening library', 'Loading your saved library.');
}

function cnlCloseLibraryWait() {
  cnlLibraryWait?.close();
  cnlLibraryWait = null;
}

function cnlInstallNoteWait() {
  if (typeof openPendingDocument === 'function' && !openPendingDocument.cnlWait) {
    const origPending = openPendingDocument;
    openPendingDocument = async function (key) {
      let name = '';
      try {
        const rec = pendingDocuments.find(p => p.pendingKey === key);
        name = rec && rec.displayName ? rec.displayName : '';
      } catch (_) {}
      const wait = cnlWaitDialog(
        'Opening note',
        name ? 'Opening \u201c' + name + '\u201d.' : 'Opening your note.'
      );
      try {
        return await origPending.apply(this, arguments);
      } finally {
        wait.close();
      }
    };
    openPendingDocument.cnlWait = true;
  }
  if (typeof loadServerLibrary === 'function' && !loadServerLibrary.cnlWait) {
    const origLoad = loadServerLibrary;
    loadServerLibrary = async function () {
      let empty = true;
      try { empty = !pendingDocuments.length; } catch (_) {}
      if (empty) cnlEnsureLibraryWait();
      try {
        return await origLoad.apply(this, arguments);
      } finally {
        cnlCloseLibraryWait();
      }
    };
    loadServerLibrary.cnlWait = true;
  }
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
  if (path) path.textContent = ['Snapshots', ...parts].join('  \u203a  ');
}

function cnlHomeModeCard(id, name, hint, icon) {
  const button = document.createElement('button');
  button.type = 'button';
  button.id = id;
  button.className = 'cnl-home-mode';

  const mark = document.createElement('span');
  mark.className = 'cnl-home-mode-icon';
  mark.setAttribute('aria-hidden', 'true');
  mark.innerHTML = cnlPngIcon(({cnlHomeBack:'home',cnlHomeDeepDive:'book',cnlHomeRapidRevision:'snapshot',cnlHomePdfs:'pdf',cnlHomeNotebooks:'notebook'})[id] || 'performance');

  const text = document.createElement('span');
  text.className = 'cnl-home-mode-text';
  const title = document.createElement('span');
  title.className = 'cnl-home-mode-name';
  title.textContent = name;
  const sub = document.createElement('span');
  sub.className = 'cnl-home-mode-sub';
  sub.textContent = hint;
  text.append(title, sub);

  const go = document.createElement('span');
  go.className = 'cnl-home-mode-go';
  go.setAttribute('aria-hidden', 'true');
  go.innerHTML = cnlPngIcon('right');

  button.append(mark, text, go);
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

/* Library-wide flashcard, quiz and snapshot walks, matching Master's home
   cards. One Heading 1 at a time, skip what is already kept, stop on a missing
   API key. SAVE_JS can open notes itself; the AI module's generate/save live on
   window because they sit in a nested closure. */
let cnlH1Job = { running: false, cancel: false };
let cnlH1Coverage = { total: 0, flash: 0, quiz: 0, snapshot: 0 };
let cnlH1CoverageAt = 0;

function cnlH1HeadingLabel(el) {
  if (!el) return '';
  const clone = el.cloneNode(true);
  clone.querySelectorAll('button').forEach(node => node.remove());
  return (clone.textContent || '').trim();
}

function cnlH1LibraryRecords() {
  const seen = new Set();
  const out = [];
  (pendingDocuments || []).forEach(record => {
    const key = record.pendingKey || record.serverRelativePath || record.fileName;
    if (!key || seen.has(key)) return;
    seen.add(key);
    out.push(record);
  });
  out.sort((a, b) => {
    const folder = String(a.folderName || '').localeCompare(String(b.folderName || ''));
    if (folder) return folder;
    return String(a.displayName || a.fileName || '').localeCompare(
      String(b.displayName || b.fileName || '')
    );
  });
  return out;
}

function cnlH1QuizRef(record, headingText) {
  const path = String(record.serverRelativePath || '');
  const parts = path.split(/[\\/]/).filter(Boolean);
  const file = parts.pop() || String(record.fileName || '');
  const folder = parts.pop() || String(record.folderName || record.subject || '');
  return {
    folder,
    document: file.replace(/\.docx$/i, ''),
    headingText: String(headingText || '').trim()
  };
}

async function cnlH1QuizExists(record, headingText) {
  const ref = cnlH1QuizRef(record, headingText);
  if (!ref.headingText) return false;
  try {
    const url = '/api/saved-quiz?folder=' + encodeURIComponent(ref.folder)
      + '&document=' + encodeURIComponent(ref.document)
      + '&heading=' + encodeURIComponent(ref.headingText);
    const res = await fetch(url, { cache: 'no-store' });
    if (res.status === 404) return false;
    const data = await res.json().catch(() => null);
    return !!(res.ok && data && Array.isArray(data.questions) && data.questions.length);
  } catch (_) {
    return false;
  }
}

async function cnlH1FlashExists() {
  const descriptor = window.cnlReadingScopeDescriptor?.();
  if (!descriptor || descriptor.scopeValue === 'full') return false;
  const saved = await window.aiLoadSavedFlashcardsForDescriptor?.(descriptor).catch(() => null);
  return Array.isArray(saved?.data?.cards) && saved.data.cards.length > 0;
}

async function cnlH1PosterExists() {
  const descriptor = window.cnlReadingScopeDescriptor?.();
  if (!descriptor || descriptor.scopeValue === 'full') return false;
  const saved = await window.aiLoadSavedPosterForDescriptor?.(descriptor).catch(() => null);
  return !!(saved && saved.data);
}

function cnlH1HideStudyUi() {
  cnl$('#aiModalBackdrop')?.classList.remove('show');
  cnl$('#aiPosterBackdrop')?.classList.remove('show');
}

function cnlAskConfirm(title, message, action) {
  return new Promise(resolve => {
    const backdrop = document.createElement('div');
    backdrop.className = 'folder-modal-backdrop show';
    const modal = document.createElement('div');
    modal.className = 'folder-modal';
    const heading = document.createElement('h2');
    heading.textContent = title;
    const body = document.createElement('p');
    body.textContent = message;
    const row = document.createElement('div');
    row.className = 'folder-modal-actions';
    const cancel = document.createElement('button');
    cancel.type = 'button';
    cancel.className = 'folder-btn';
    cancel.textContent = 'Cancel';
    const ok = document.createElement('button');
    ok.type = 'button';
    ok.className = 'folder-btn primary';
    ok.textContent = action;
    const finish = value => {
      backdrop.remove();
      resolve(value);
    };
    cancel.addEventListener('click', () => finish(false));
    ok.addEventListener('click', () => finish(true));
    backdrop.addEventListener('click', event => {
      if (event.target === backdrop) finish(false);
    });
    row.append(cancel, ok);
    modal.append(heading, body, row);
    backdrop.appendChild(modal);
    document.body.appendChild(backdrop);
    ok.focus();
  });
}

function cnlH1JobDialog(title) {
  const backdrop = document.createElement('div');
  backdrop.className = 'folder-modal-backdrop show cnl-h1-job-backdrop';
  const modal = document.createElement('div');
  modal.className = 'folder-modal';
  const heading = document.createElement('h2');
  heading.textContent = title;
  const count = document.createElement('p');
  count.className = 'cnl-h1-job-count';
  const bar = document.createElement('progress');
  bar.className = 'cnl-h1-job-bar';
  bar.value = 0;
  bar.max = 1;
  const file = document.createElement('p');
  file.className = 'cnl-h1-job-file';
  const row = document.createElement('div');
  row.className = 'folder-modal-actions';
  const cancel = document.createElement('button');
  cancel.type = 'button';
  cancel.className = 'folder-btn';
  cancel.textContent = 'Cancel';
  cancel.addEventListener('click', () => { cnlH1Job.cancel = true; });
  row.appendChild(cancel);
  modal.append(heading, count, bar, file, row);
  backdrop.appendChild(modal);
  document.body.appendChild(backdrop);
  return {
    count,
    bar,
    file,
    close() { backdrop.remove(); }
  };
}

async function cnlH1Prepare(record, headingIndex, kind) {
  currentSubject = record.folderName || currentSubject;
  currentReaderDocKey = record.pendingKey;
  await openPendingDocument(record.pendingKey, headingIndex, 1);
  setAppView('reader');
  try { renderReaderSidebar(getCurrentReaderDocument() || record); } catch (_) {}
  window.cnlCurrentHeadingIndex = headingIndex;
  window.aiPopulateScopeSelect?.();
  const scopeSelect = cnl$('#aiScopeSelect');
  if (scopeSelect) scopeSelect.value = String(headingIndex);
  const rangeSelect = cnl$('#aiStudyRangeSelect');
  if (rangeSelect) rangeSelect.value = 'current';
  window.aiSelectTool?.(kind);
}

async function cnlConfirmLibraryH1(kind) {
  if (cnlH1Job.running) {
    cnlToast('A library-wide run is already going.');
    return;
  }
  if (!(pendingDocuments || []).length) {
    cnlToast('No notes in the library.');
    return;
  }
  if (typeof window.aiGetActiveKey !== 'function' || !window.aiGetActiveKey(kind)) {
    const name = window.aiProviderLabel?.(kind)
      || (kind === 'quiz' ? 'quiz' : kind === 'poster' ? 'snapshot' : 'flashcard');
    cnlToast('Save your ' + name + ' API key in AI Settings first.');
    return;
  }
  const spec = cnlH1KindSpec(kind);
  if (!await cnlAskConfirm(spec.title, spec.message, 'Create')) return;
  await cnlRunLibraryH1(kind);
}

function cnlH1KindSpec(kind) {
  if (kind === 'quiz') {
    return {
      title: 'Quizzes for all H1s',
      making: 'Writing quizzes',
      already: 'Every Heading 1 already has a quiz.',
      message: 'Write a quiz for every Heading 1 in every note that has none yet? The quizzes are kept, so you can take them later without spending the key again. This uses your quiz AI key, one heading at a time.'
    };
  }
  if (kind === 'poster') {
    return {
      title: 'Snapshots for all H1s',
      making: 'Making snapshots',
      already: 'Every Heading 1 already has a snapshot.',
      message: 'Make a snapshot for every Heading 1 in every note that does not already have one? This uses your snapshot AI key, one heading at a time.'
    };
  }
  return {
    title: 'Flashcards for all H1s',
    making: 'Making flashcards',
    already: 'Every Heading 1 already has flashcards.',
    message: 'Make flashcards for every Heading 1 in every note that has none yet? How many cards a section gets follows from its own length. This uses your flashcard AI key, one heading at a time.'
  };
}

// `onlyLabel` narrows the walk to one heading, so a tapped row uses this loop too.
async function cnlRunLibraryH1(kind, selection = null, quizOptions = null, onlyLabel = null) {
  if (cnlH1Job.running) return;
  cnlH1Job = { running: true, cancel: false };
  window.cnlH1JobRunning = true;
  const flash = kind === 'flashcards';
  const poster = kind === 'poster';
  const onlyFold = onlyLabel == null ? null : cnlFoldHeading(onlyLabel);
  const spec = cnlH1KindSpec(kind);
  const progress = cnlH1JobDialog(spec.making);
  let made = 0;
  let failed = 0;
  let skipped = 0;
  let fatal = '';
  let work = 0;

  try {
    const records = cnlH1LibraryRecords().filter(record => !selection || selection(record));
    for (let r = 0; r < records.length && !cnlH1Job.cancel && !fatal; r++) {
      const record = records[r];
      try {
        await cnlH1Prepare(record, 0, kind);
      } catch (err) {
        failed++;
        continue;
      }
      const heads = headingElements(activeDocumentRoot);
      const h1s = [];
      heads.forEach((el, index) => {
        if (el.classList.contains('h1')) h1s.push({ el, index, label: cnlH1HeadingLabel(el) });
      });
      if (!h1s.length) continue;

      for (let i = 0; i < h1s.length && !cnlH1Job.cancel && !fatal; i++) {
        const item = h1s[i];
        if (onlyFold != null && cnlFoldHeading(item.label) !== onlyFold) continue;
        work++;
        progress.bar.max = onlyFold == null
          ? Math.max(work + (records.length - r - 1), 1)
          : 1;
        progress.bar.value = work;
        progress.count.textContent = work + ' headings';
        progress.file.textContent = (record.displayName || record.fileName || 'Note')
          + ' \u00b7 ' + (item.label || 'Heading 1');
        await cnlYield();
        if (cnlH1Job.cancel) break;

        try {
          await cnlH1Prepare(record, item.index, kind);
        } catch (_) {
          failed++;
          continue;
        }

        const already = flash
          ? await cnlH1FlashExists()
          : poster
            ? await cnlH1PosterExists()
            : await cnlH1QuizExists(record, item.label);
        if (already) {
          skipped++;
          continue;
        }

        try {
          if(kind==='quiz'&&quizOptions){
            const count=cnl$('#aiQuizCount'),depth=cnl$('#aiQuizDepth');
            if(count)count.value=quizOptions.count;if(depth)depth.value=quizOptions.depth;
          }
          await window.aiGenerate?.(kind);
        } catch (err) {
          const text = String((err && err.message) || err || '');
          if (/API key/i.test(text)) {
            fatal = text;
            failed++;
            break;
          }
          failed++;
          cnlH1HideStudyUi();
          continue;
        }

        const errBox = cnl$('#aiResultArea .ai-error');
        if (errBox) {
          const text = String(errBox.textContent || '');
          if (/API key/i.test(text)) {
            fatal = text;
            failed++;
            break;
          }
          failed++;
        } else {
          if (!flash && !poster) {
            const start = Date.now();
            while (Date.now() - start < 4000) {
              if (await cnlH1QuizExists(record, item.label)) break;
              await new Promise(resolve => setTimeout(resolve, 200));
            }
          }
          made++;
        }
        cnlH1HideStudyUi();
      }
    }
  } finally {
    progress.close();
    cnlH1HideStudyUi();
    cnlH1Job.running = false;
    window.cnlH1JobRunning = false;
    try {
      setAppView('home');
      cnlSetHomeMode(CNL_HOME_LANDING);
    } catch (_) {}
    try { cnlPaintH1Coverage(true); } catch (_) {}
  }

  if (fatal) {
    cnlToast(fatal);
    return;
  }
  if (cnlH1Job.cancel) {
    cnlToast('Stopped. ' + made + ' heading' + (made === 1 ? '' : 's') + ' covered'
      + (failed ? ', ' + failed + ' failed' : '') + '.');
    return;
  }
  if (!made && !failed && skipped) {
    cnlToast(spec.already);
    return;
  }
  if (!work) {
    cnlToast(onlyFold == null
      ? 'No Heading 1s were found in the library.'
      : 'That heading is not in this note any more.');
    return;
  }
  cnlToast(made + ' heading' + (made === 1 ? '' : 's') + ' covered'
    + (failed ? ', ' + failed + ' failed' : '') + '.');
}

function cnlYield() {
  return new Promise(resolve => setTimeout(resolve, 40));
}

function cnlH1StatCard(kind, label, wash, icon) {
  const card = document.createElement('div');
  card.className = 'cnl-h1-stat ' + wash;
  card.dataset.cnlH1Kind = kind;

  const mark = document.createElement('div');
  mark.className = 'cnl-h1-stat-icon';
  mark.setAttribute('aria-hidden', 'true');
  mark.innerHTML = icon;

  const name = document.createElement('div');
  name.className = 'cnl-h1-stat-label';
  name.textContent = label;

  const count = document.createElement('div');
  count.className = 'cnl-h1-stat-count';
  count.dataset.cnlH1Count = kind;
  count.textContent = '\u2013 / \u2013 H1';

  const countH2 = document.createElement('div');
  countH2.className = 'cnl-h1-stat-count-h2';
  countH2.dataset.cnlH2Count = kind;
  countH2.textContent = '\u2013 / \u2013 H2';

  const create = document.createElement('button');
  create.type = 'button';
  create.className = 'cnl-h1-stat-create';
  create.textContent = 'Create more';
  create.setAttribute('aria-label', 'Create more ' + label.toLowerCase());
  create.disabled = true;
  create.addEventListener('click', () => cnlConfirmLibraryH1(kind));

  card.append(mark, name, count, countH2, create);
  return card;
}

function cnlH1CountText(have, total, label) {
  return String(Number(have) || 0) + ' / ' + String(Number(total) || 0) + ' ' + label;
}

function cnlPaintH1Card(kind, h1Have, h1Total, h2Have, h2Total, createLeft) {
  const count = document.querySelector('.cnl-h1-stat-count[data-cnl-h1-count="' + kind + '"]');
  if (count) count.textContent = cnlH1CountText(h1Have, h1Total, 'H1');
  const countH2 = document.querySelector('.cnl-h1-stat-count-h2[data-cnl-h2-count="' + kind + '"]');
  if (countH2) countH2.textContent = cnlH1CountText(h2Have, h2Total, 'H2');
  const card = count && count.closest('.cnl-h1-stat');
  const create = card && card.querySelector('.cnl-h1-stat-create');
  if (!create) return;
  const remaining = createLeft == null
    ? Math.max(0, (Number(h1Total) || 0) - (Number(h1Have) || 0))
    : Math.max(0, Number(createLeft) || 0);
  create.disabled = remaining < 1;
}

async function cnlPaintH1Coverage(force) {
  const now = Date.now();
  if (!force && now - cnlH1CoverageAt < 1500) return;
  cnlH1CoverageAt = now;
  let data = null;
  try {
    const res = await fetch('/api/h1-coverage', { cache: 'no-store' });
    if (res.ok) data = await res.json();
  } catch (_) {
    data = null;
  }
  if (!data) return;
  const h1 = Number(data.h1 != null ? data.h1 : data.total) || 0;
  const h2 = Number(data.h2) || 0;
  const flash = Number(data.flash) || 0;
  const quiz = Number(data.quiz) || 0;
  const snapshot = Number(data.snapshot) || 0;
  const flashH1 = Number(data.flashH1 != null ? data.flashH1 : flash) || 0;
  const flashH2 = Number(data.flashH2 != null ? data.flashH2 : Math.max(0, flash - flashH1)) || 0;
  const quizH1 = Number(data.quizH1 != null ? data.quizH1 : quiz) || 0;
  const quizH2 = Number(data.quizH2 != null ? data.quizH2 : Math.max(0, quiz - quizH1)) || 0;
  const snapshotH1 = Number(data.snapshotH1 != null ? data.snapshotH1 : snapshot) || 0;
  const snapshotH2 = Number(data.snapshotH2 != null ? data.snapshotH2 : Math.max(0, snapshot - snapshotH1)) || 0;
  cnlH1Coverage = {
    total: h1,
    h1,
    h2,
    flash: flashH1,
    quiz: quizH1,
    snapshot: snapshotH1
  };
  cnlPaintH1Card('flashcards', flashH1, h1, flashH2, h2, h1 - flashH1);
  cnlPaintH1Card('quiz', quizH1, h1, quizH2, h2, h1 - quizH1);
  cnlPaintH1Card('poster', snapshotH1, h1, snapshotH2, h2, h1 - snapshotH1);
}

function cnlInstallHomeLanding() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlHomeLanding')) return;

  // HOME is hidden on the landing and becomes the switcher back-button once a
  // category is open. Settings live in the side drawer, not on this page.
  const modes = document.createElement('div');
  modes.className = 'cnl-home-modes';
  modes.append(
    cnlHomeModeCard('cnlHomeBack', 'HOME', 'Back to the home screen', ''),
    cnlHomeModeCard('cnlHomeDeepDive', 'NOTES', 'Long form notes, flashcards and quiz', '\ud83d\udcd6'),
    cnlHomeModeCard('cnlHomeRapidRevision', 'SNAPSHOTS', 'Concise notes', '\u26a1'),
    cnlHomeModeCard('cnlHomePdfs', 'PDFS', 'Books and papers, read in the app', '\ud83d\udcc4'),
    cnlHomeModeCard('cnlHomeNotebooks', 'NOTEBOOKS', 'Blank paper to write on', '\ud83d\udcd3')
  );

  const quick = document.createElement('div');
  quick.className = 'cnl-home-quick';
  quick.append(
    cnlH1StatCard('flashcards', 'Flashcards', 'cnl-h1-stat-flash', CNL_FLASH_ICON),
    cnlH1StatCard('quiz', 'Quizzes', 'cnl-h1-stat-quiz', CNL_QUIZ_ICON),
    cnlH1StatCard('poster', 'Snapshots', 'cnl-h1-stat-snapshot', CNL_SNAPSHOT_ICON)
  );

  const landing = document.createElement('div');
  landing.id = 'cnlHomeLanding';
  landing.className = 'cnl-home-landing';
  landing.append(modes, quick);

  const logs = home.querySelector('.cnl-home-activity');
  if (logs) landing.appendChild(logs);

  home.prepend(landing);
}

/* ---------- storage: share the three packs Master imports ---------- */

function cnlPageFlashDecks() {
  const lib = (typeof window.aiGetFlashcardLibrary === 'function')
    ? (window.aiGetFlashcardLibrary() || {})
    : {};
  const decks = [];
  Object.keys(lib).forEach(key => {
    const entry = lib[key];
    if (!entry || !entry.data || !(entry.data.cards || []).length) return;
    decks.push(entry);
  });
  return decks;
}

async function cnlShareStudyPack(kind, fileName, emptyMessage) {
  const payload = { kind };
  if (kind === 'flashcards') payload.decks = cnlPageFlashDecks();
  let res;
  try {
    res = await fetch('/api/study-pack', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload)
    });
  } catch (_) {
    cnlToast('Could not build that pack.');
    return;
  }
  if (res.status === 404) {
    cnlToast(emptyMessage);
    return;
  }
  if (!res.ok) {
    cnlToast('Could not build that pack.');
    return;
  }
  const data = await res.json().catch(() => null);
  if (!data) {
    cnlToast('Could not build that pack.');
    return;
  }
  cnlDownloadBlob(new Blob([JSON.stringify(data)], { type: 'application/json' }), fileName);
  cnlToast('Saved ' + fileName);
}

function cnlStorageRow(title, hint, onShare) {
  const row = document.createElement('div');
  row.className = 'cnl-storage-row';
  const text = document.createElement('div');
  const name = document.createElement('b');
  name.textContent = title;
  const sub = document.createElement('p');
  sub.textContent = hint;
  text.append(name, sub);
  const share = document.createElement('button');
  share.type = 'button';
  share.className = 'folder-btn primary';
  share.textContent = 'Share pack';
  share.addEventListener('click', onShare);
  row.append(text, share);
  return row;
}

function cnlInstallStoragePanel() {
  if (cnl$('#cnlStorageBackdrop')) return;

  const backdrop = document.createElement('div');
  backdrop.id = 'cnlStorageBackdrop';
  backdrop.className = 'folder-modal-backdrop';
  backdrop.setAttribute('role', 'dialog');
  backdrop.setAttribute('aria-modal', 'true');
  backdrop.setAttribute('aria-labelledby', 'cnlStorageTitle');

  const modal = document.createElement('div');
  modal.className = 'folder-modal cnl-storage-modal';

  const title = document.createElement('h2');
  title.id = 'cnlStorageTitle';
  title.textContent = 'Storage';

  const blurb = document.createElement('p');
  blurb.textContent = 'Share a pack Master can import: flashcards, snapshots or ready-made quizzes.';

  const rows = document.createElement('div');
  rows.append(
    cnlStorageRow(
      'Flashcards',
      'Every deck on this PC, including review dates.',
      () => cnlShareStudyPack(
        'flashcards',
        'phone_flashcards.json',
        'There are no flashcards to put in that pack.'
      )
    ),
    cnlStorageRow(
      'Snapshots',
      'The summaries kept for Rapid Revision.',
      () => cnlShareStudyPack(
        'snapshots',
        'phone_snapshots.json',
        'There are no snapshots to put in that pack.'
      )
    ),
    cnlStorageRow(
      'Ready-made quizzes',
      'Quizzes written ahead of being taken.',
      () => cnlShareStudyPack(
        'quizzes',
        'phone_quizzes.json',
        'There are no quizzes to put in that pack.'
      )
    )
  );

  const done = document.createElement('button');
  done.type = 'button';
  done.className = 'folder-btn';
  done.textContent = 'Done';
  const actions = document.createElement('div');
  actions.className = 'folder-modal-actions';
  actions.appendChild(done);

  modal.append(title, blurb, rows, actions);
  backdrop.appendChild(modal);
  document.body.appendChild(backdrop);

  const close = () => backdrop.classList.remove('show');
  done.addEventListener('click', close);
  backdrop.addEventListener('click', event => { if (event.target === backdrop) close(); });
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && backdrop.classList.contains('show')) close();
  }, true);
}

function cnlOpenStoragePanel() {
  cnlInstallStoragePanel();
  const backdrop = cnl$('#cnlStorageBackdrop');
  if (backdrop) backdrop.classList.add('show');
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
  refresh.title = 'Refresh saved snapshots';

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

  // Appended after Snapshots and before the credit, which stays the last child of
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

/* ---------- PDFs: the shelf and the reader ---------------------------------

   Two screens behind one home mode. The shelf lists what is in data/PDFs, and
   opening a row swaps the same panel over to the reader, because the two are
   never wanted at once and a second panel would be a second thing to keep hidden.

   Pages are images the server draws, not a PDF engine running in the page. The
   app already has MuPDF on the Python side for the phone's sake, and asking it for
   a PNG per page costs one request each and renders identically to what an export
   would produce - whereas shipping a JS renderer would mean a second engine that
   has to be kept agreeing with the first about what a page looks like. */

// What a page is drawn at, as a multiple of the column's own width. The column is
// the width of the panel, so 1 is "fits the window" and the value above it is the
// zoom. Held as a multiplier rather than a percentage of the paper's real size
// because the paper's real size is not something the reader can see. The wheel, the
// + and - buttons and the keys all move it in five-point turns, like the note.
const CNL_PDF_MIN_ZOOM = 0.5;
const CNL_PDF_MAX_ZOOM = 3;
const CNL_PDF_ZOOM_STEP = 0.05;

// Pages either side of the viewport that are drawn before they are scrolled to.
// One screen's worth: enough that an ordinary scroll never waits, and little
// enough that opening a 900-page book does not fetch 900 images.
const CNL_PDF_MARGIN = '150% 0px';

// Until a page has been drawn once, its placeholder is sized at A4. Every page of
// a book is the same shape as its neighbours, so the first page's real aspect is
// used for the rest as soon as it is known and the column stops shifting.
const CNL_PDF_A4 = 1.414;

// The column is never asked for more pixels than this however far it is zoomed.
// The server refuses a width outside its own range, and a wide monitor at 3x would
// otherwise ask for one and get an error instead of a page.
const CNL_PDF_MAX_WIDTH = 4000;

const cnlPdfState = {
  shelf: [],          // every PDF row from /api/paper
  notebooks: [],      // and every notebook, which the same answer carries
  fetchedAt: 0,
  watchTimer: 0,
  doc: null,          // the open PDF's row, or null on the shelf
  pages: 0,
  aspect: CNL_PDF_A4,
  zoom: 1,
  outline: null,
  observer: null,
  slots: []
};

function cnlPdfPath(row) {
  return row && (row.path || row.file) ? String(row.path || row.file) : '';
}

/* The panel, built once and then swapped between its two screens. */
function cnlInstallPdfShelf() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlPdfShelf')) return;

  const back = document.createElement('button');
  back.type = 'button';
  back.id = 'cnlPdfBack';
  back.className = 'icon-btn';
  back.textContent = '\u2190';
  back.title = 'Back';

  const path = document.createElement('div');
  path.id = 'cnlPdfPath';
  path.className = 'cnl-rapid-path';

  // Only meaningful with a PDF open, so it is hidden on the shelf rather than
  // sitting there dead. Same for the outline toggle beside it.
  const zoom = document.createElement('div');
  zoom.id = 'cnlPdfZoom';
  zoom.className = 'cnl-pdf-zoom';
  zoom.hidden = true;

  const out = document.createElement('button');
  out.type = 'button';
  out.id = 'cnlPdfOutlineBtn';
  out.className = 'icon-btn';
  out.textContent = '\u2630';
  out.title = 'Contents';
  out.hidden = true;

  const refresh = document.createElement('button');
  refresh.type = 'button';
  refresh.id = 'cnlPdfRefresh';
  refresh.className = 'icon-btn';
  refresh.textContent = '\u27f3';
  refresh.title = 'Look for new PDFs';

  // The folder beside the notes is still the store, but nobody should have to go
  // and find it in Explorer to put a book in it.
  const add = document.createElement('button');
  add.type = 'button';
  add.id = 'cnlPdfImport';
  add.className = 'cnl-nb-new';
  add.textContent = '+ Import PDF';
  add.addEventListener('click', cnlPdfImport);

  const picker = document.createElement('input');
  picker.type = 'file';
  picker.id = 'cnlPdfPicker';
  picker.accept = 'application/pdf,.pdf';
  picker.multiple = true;
  picker.hidden = true;
  picker.addEventListener('change', cnlPdfPicked);

  const bar = document.createElement('div');
  bar.className = 'cnl-rapid-bar';
  // Same control the notebook uses: the reader's Pen is reader-only and a PDF is
  // on the home screen. Hidden on the shelf, shown once a book is open.
  const pen = cnlPenControl('cnlPdfPenBtn', 'cnlPdfPenMenu', 'cnl-nb-new');
  pen.id = 'cnlPdfPenWrap';
  pen.hidden = true;
  bar.append(back, path, zoom, pen, out, add, refresh, picker);

  const body = document.createElement('div');
  body.id = 'cnlPdfBody';
  body.className = 'cnl-rapid-body';

  const panel = document.createElement('section');
  panel.id = 'cnlPdfShelf';
  panel.className = 'cnl-rapid';
  panel.append(bar, body);
  home.appendChild(panel);

  back.addEventListener('click', cnlPdfBack);
  refresh.addEventListener('click', () => {
    if (cnlPdfState.doc) cnlPdfPaintPages();
    else cnlRefreshLibrary();
  });
  out.addEventListener('click', cnlPdfToggleOutline);

  [['\u2212', -1], ['+', 1]].forEach(pair => {
    const step = document.createElement('button');
    step.type = 'button';
    step.className = 'icon-btn';
    step.textContent = pair[0];
    step.title = pair[1] < 0 ? 'Zoom out' : 'Zoom in';
    step.addEventListener('click', () => cnlPdfStepZoom(pair[1]));
    zoom.appendChild(step);
  });
  const level = document.createElement('span');
  level.id = 'cnlPdfZoomLevel';
  level.className = 'cnl-pdf-zoom-level';
  zoom.insertBefore(level, zoom.children[1] || null);
  cnlMountPdfHeaderBar();
}

function cnlMountPdfHeaderBar() {
  const header = cnl$('.app-header');
  const bar = cnl$('#cnlPdfShelf .cnl-rapid-bar') || cnl$('#cnlPdfHeaderBar');
  if (!header || !bar) return;
  bar.id = 'cnlPdfHeaderBar';
  if (bar.parentElement !== header) header.appendChild(bar);
}

function cnlPdfImport() {
  const picker = cnl$('#cnlPdfPicker');
  if (picker) { picker.value = ''; picker.click(); }
}

/* Send each picked file up, then show the shelf with them on it.

   One at a time rather than in one request: a textbook is tens of megabytes, and a
   single body holding four of them is one failure that loses all four. */
async function cnlPdfPicked(event) {
  const files = Array.from((event.target && event.target.files) || []);
  if (!files.length) return;

  const button = cnl$('#cnlPdfImport');
  if (button) { button.disabled = true; button.textContent = 'Importing\u2026'; }

  let added = 0;
  let failed = 0;
  for (const file of files) {
    try {
      const base64 = await cnlBlobToBase64(file);
      await cnlPostJson('/api/pdf/import', { name: file.name, base64: base64 });
      added += 1;
    } catch (error) {
      failed += 1;
      cnlToast(`${file.name}: ${error.message || 'could not be imported.'}`);
    }
  }

  if (button) { button.disabled = false; button.textContent = '+ Import PDF'; }
  if (added) {
    cnlToast(added === 1 ? 'Imported 1 PDF.' : `Imported ${added} PDFs.`);
    await cnlPdfFetch(true);
    // The fetch only repaints when nothing is open, and importing from the shelf
    // means nothing is - but say so explicitly rather than relying on that.
    if (!cnlPdfState.doc && !cnlNbState.open) cnlPdfRender();
  }
  if (!added && !failed) cnlToast('Nothing was imported.');
}

function cnlPdfBack() {
  if (cnlPdfState.doc) { cnlPdfLeave(); cnlPdfRender(); return; }
  cnlSetHomeMode(CNL_HOME_LANDING);
}

/* Drop the open PDF and everything drawn for it. */
function cnlPdfLeave() {
  if (cnlPdfState.observer) {
    cnlPdfState.observer.disconnect();
    cnlPdfState.observer = null;
  }
  cnlPdfState.slots = [];
  cnlPdfState.doc = null;
  cnlPdfState.outline = null;

  const zoom = cnl$('#cnlPdfZoom');
  const out = cnl$('#cnlPdfOutlineBtn');
  const pen = cnl$('#cnlPdfPenWrap');
  const canvasEnter = cnl$('#cnlPdfCanvasEnter');
  if (zoom) zoom.hidden = true;
  if (out) out.hidden = true;
  if (pen) pen.hidden = true;
  if (canvasEnter) canvasEnter.hidden = true;
  cnlCanvasSet(false);

  if (cnlInkOverride && cnlInkOverride.el &&
      cnlInkOverride.el.classList && cnlInkOverride.el.classList.contains('cnl-pdf-page')) {
    cnlInkSetOverride(null, null);
    cnlInkPark();
  }
  cnlInkHolster();
  document.body.classList.remove('cnl-pdf-outline-open');
  cnlPdfPaintOpenChrome();
}

async function cnlPdfFetch(force, quiet) {
  // The shelf changes when a file is dropped into the PDFs folder. A short
  // debounce is enough to collapse two clicks; a 30s cache hid new files.
  if (!force && Date.now() - cnlPdfState.fetchedAt < 1500) return;
  try {
    const res = await fetch('/api/paper', { cache: 'no-store' });
    if (!res.ok) throw new Error('Request failed (' + res.status + ').');
    const data = await res.json();
    const pdfs = Array.isArray(data.pdfs) ? data.pdfs : [];
    const notebooks = Array.isArray(data.notebooks) ? data.notebooks : [];
    const same = cnlPdfShelfKey(pdfs) === cnlPdfShelfKey(cnlPdfState.shelf) &&
      cnlPdfShelfKey(notebooks) === cnlPdfShelfKey(cnlPdfState.notebooks);
    cnlPdfState.shelf = pdfs;
    cnlPdfState.notebooks = notebooks;
    cnlPdfState.fetchedAt = Date.now();
    if (same) return;
  } catch (error) {
    if (!quiet) cnlToast('Could not read the PDF folder.');
    return;
  }
  // Neither shelf repaints while something is open: it is behind them, and
  // redrawing would tear down a page column or a sheet being written on.
  const mode = cnl$('#homeScreen')?.dataset.cnlHome;
  if (mode === CNL_HOME_PDF && !cnlPdfState.doc) cnlPdfRender();
  if (mode === CNL_HOME_NOTEBOOK && !cnlNbState.open) cnlNbShelfRender();
}

function cnlPdfShelfKey(list) {
  return (list || []).map(row =>
    [row.id || '', row.file || row.path || '', row.folder || '', row.pages || ''].join('\t')
  ).join('\n');
}

function cnlPdfArmWatch(on) {
  if (cnlPdfState.watchTimer) {
    clearInterval(cnlPdfState.watchTimer);
    cnlPdfState.watchTimer = 0;
  }
  if (!on) return;
  cnlPdfState.watchTimer = setInterval(() => {
    const mode = cnl$('#homeScreen')?.dataset.cnlHome;
    if (mode !== CNL_HOME_PDF && mode !== CNL_HOME_NOTEBOOK) return;
    if (cnlPdfState.doc || (cnlNbState && cnlNbState.open)) return;
    cnlPdfFetch(true, true);
  }, 2500);
}

function cnlPdfRender() {
  const body = cnl$('#cnlPdfBody');
  if (!body) return;
  if (cnlNbState.open) { cnlNbRender(); return; }
  if (cnlPdfState.doc) { cnlPdfOpenRender(); return; }

  const path = cnl$('#cnlPdfPath');
  if (path) path.textContent = 'PDFs';
  body.textContent = '';

  if (!cnlPdfState.fetchedAt) {
    cnlPdfFetch(false);
    body.appendChild(cnlEmptyPanel('Reading the folder\u2026', 'One moment.'));
    return;
  }

  const shelf = document.createElement('div');
  shelf.className = 'cnl-rapid-list';

  if (!cnlPdfState.shelf.length) {
    shelf.appendChild(cnlEmptyPanel(
      'No PDFs yet',
      'Use Import PDF above, or drop one into the PDFs folder beside your notes.'));
    body.appendChild(shelf);
    return;
  }

  // Loose files first and then each folder, which is the order they read in on
  // disk. Grouped rather than flat so a shelf of two hundred papers filed under a
  // dozen headings is still something to scan.
  const groups = new Map();
  cnlPdfState.shelf.forEach(row => {
    const key = String(row.folder || '');
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key).push(row);
  });

  Array.from(groups.keys()).sort((a, b) => {
    if (!a) return -1;
    if (!b) return 1;
    return a.toLowerCase().localeCompare(b.toLowerCase());
  }).forEach(name => {
    if (name) {
      const sub = document.createElement('div');
      sub.className = 'cnl-pdf-group cnl-pdf-subgroup';
      sub.textContent = name;
      shelf.appendChild(sub);
    }
    groups.get(name).forEach(row => shelf.appendChild(cnlPdfShelfRow(row)));
  });

  body.appendChild(shelf);
}

/* ---------- notebooks --------------------------------------------------------

   Blank paper filed beside the PDFs, because /api/paper hands back both in one
   answer and the two are the same question: what is there to read or write on that
   is not a note.

   A notebook opens one page at a time rather than as a scrolling column. The ink
   controller holds one stroke list for one surface, and a column of twenty writable
   pages would mean twenty of them; turning a page saves and reloads, which is also
   what the paper it is imitating does. */

// Letter portrait, same 18 cm sheet Master draws (180 mm × 180 mm × 11/8.5).
const CNL_NB_ASPECT = 11 / 8.5;

const cnlNbState = { open: null, page: 0 };

/* The notebooks panel, built once. Its own home category rather than a section of
   the PDF shelf: a notebook is something you write, not something you read, and
   the two were only ever together because one request answers for both. */
function cnlInstallNotebookShelf() {
  const home = cnl$('#homeScreen');
  if (!home || cnl$('#cnlNotebookShelf')) return;

  const back = document.createElement('button');
  back.type = 'button';
  back.id = 'cnlNbBack';
  back.className = 'icon-btn';
  back.textContent = '\u2190';
  back.title = 'Back';
  back.addEventListener('click', cnlNbBack);

  const path = document.createElement('div');
  path.id = 'cnlNbPath';
  path.className = 'cnl-rapid-path';

  const add = document.createElement('button');
  add.type = 'button';
  add.id = 'cnlNbNew';
  add.className = 'cnl-nb-new';
  add.textContent = '+ New notebook';
  add.addEventListener('click', cnlNbCreate);

  const refresh = document.createElement('button');
  refresh.type = 'button';
  refresh.id = 'cnlNbRefresh';
  refresh.className = 'icon-btn';
  refresh.textContent = '\u27f3';
  refresh.title = 'Refresh library';
  refresh.addEventListener('click', () => cnlRefreshLibrary());

  const prev = document.createElement('button');
  prev.type = 'button';
  prev.id = 'cnlNbPrev';
  prev.className = 'icon-btn';
  prev.textContent = '\u2039';
  prev.title = 'Previous page';
  prev.addEventListener('click', () => cnlNbTurn(-1));

  const count = document.createElement('span');
  count.id = 'cnlNbCount';
  count.className = 'cnl-nb-count';

  const next = document.createElement('button');
  next.type = 'button';
  next.id = 'cnlNbNext';
  next.className = 'icon-btn';
  next.textContent = '\u203a';
  next.title = 'Next page';
  next.addEventListener('click', () => cnlNbTurn(1));

  const addPage = document.createElement('button');
  addPage.type = 'button';
  addPage.id = 'cnlNbAddPage';
  addPage.className = 'cnl-nb-new';
  addPage.textContent = '+ Add page';
  addPage.addEventListener('click', cnlNbAddPage);

  const tools = document.createElement('div');
  tools.id = 'cnlNbTools';
  tools.hidden = true;
  tools.append(
    prev, count, next, addPage,
    cnlPageZoomControl('cnlNbZoom', 'icon-btn', 0.05),
    cnlPenControl('cnlNbPenBtn', 'cnlNbPenMenu', 'cnl-nb-new'),
    cnlCanvasEnterButton('cnlNbCanvasEnter', 'cnl-nb-new'),
    cnlCanvasExitButton('cnlNbCanvasExit', 'cnl-nb-new')
  );

  const bar = document.createElement('div');
  bar.className = 'cnl-rapid-bar';
  bar.append(back, path, add, refresh, tools);

  const body = document.createElement('div');
  body.id = 'cnlNbBody';
  body.className = 'cnl-rapid-body';

  const panel = document.createElement('section');
  panel.id = 'cnlNotebookShelf';
  panel.className = 'cnl-rapid';
  panel.append(bar, body);
  home.appendChild(panel);
  cnlMountNbHeaderBar();
}

function cnlMountNbHeaderBar() {
  const header = cnl$('.app-header');
  const bar = cnl$('#cnlNotebookShelf .cnl-rapid-bar') || cnl$('#cnlNbHeaderBar');
  if (!header || !bar) return;
  bar.id = 'cnlNbHeaderBar';
  if (bar.parentElement !== header) header.appendChild(bar);
}

function cnlNbBack() {
  if (cnlNbState.open) { cnlNbLeave(); cnlNbShelfRender(); return; }
  cnlSetHomeMode(CNL_HOME_LANDING);
}

function cnlNbPaintChrome() {
  const open = !!(cnlNbState && cnlNbState.open);
  const path = cnl$('#cnlNbPath');
  const add = cnl$('#cnlNbNew');
  const tools = cnl$('#cnlNbTools');
  if (path) {
    path.textContent = open
      ? ['Notebooks', cnlNbState.open.name || 'Notebook'].join('  \u203a  ')
      : 'Notebooks';
  }
  if (add) add.hidden = open;
  if (tools) tools.hidden = !open;
  if (!open) return;
  const row = cnlNbState.open;
  const pages = Math.max(1, Number(row.pages) || 1);
  const page = Math.min(Math.max(0, cnlNbState.page), pages - 1);
  cnlNbState.page = page;
  const count = cnl$('#cnlNbCount');
  const prev = cnl$('#cnlNbPrev');
  const next = cnl$('#cnlNbNext');
  if (count) count.textContent = `Page ${page + 1} of ${pages}`;
  if (prev) prev.disabled = page === 0;
  if (next) next.disabled = page >= pages - 1;
}

/* The list of notebooks. */
function cnlNbShelfRender() {
  const body = cnl$('#cnlNbBody');
  if (!body) return;
  if (cnlNbState.open) { cnlNbRender(); return; }

  cnlNbPaintChrome();

  body.textContent = '';

  if (!cnlPdfState.fetchedAt) {
    cnlPdfFetch(false);
    body.appendChild(cnlEmptyPanel('Looking\u2026', 'One moment.'));
    return;
  }

  const books = cnlPdfState.notebooks || [];
  if (!books.length) {
    body.appendChild(cnlEmptyPanel(
      'No notebooks yet',
      'Start one to write on blank or ruled paper with the pen.'));
    return;
  }

  const list = document.createElement('div');
  list.className = 'cnl-rapid-list';
  books.forEach(row => list.appendChild(cnlNbRow(row)));
  body.appendChild(list);
}

function cnlNbRow(row) {
  const item = document.createElement('button');
  item.type = 'button';
  item.className = 'cnl-rapid-item';

  const name = document.createElement('span');
  name.className = 'cnl-rapid-item-name';
  name.textContent = row.name || 'Notebook';

  const meta = document.createElement('span');
  meta.className = 'cnl-rapid-item-meta';
  const bits = [cnlCount(row.pages, 'page'), row.ruled ? 'ruled' : 'blank'];
  const day = row.createdAt ? cnlDayOf(row.createdAt) : '';
  if (day) bits.push('started ' + day);
  meta.textContent = bits.join('  \u00b7  ');

  item.append(name, meta);
  item.addEventListener('click', () => cnlNbOpen(row));

  const actions = document.createElement('div');
  actions.className = 'cnl-rapid-actions';
  actions.append(
    cnlNbAction('\u270e', 'Rename', () => cnlNbRename(row)),
    cnlNbAction('\u2715', 'Delete', () => cnlNbDelete(row))
  );

  const wrap = document.createElement('div');
  wrap.className = 'cnl-rapid-row';
  wrap.append(item, actions);
  return wrap;
}

function cnlNbAction(glyph, title, handler) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'icon-btn';
  button.textContent = glyph;
  button.title = title;
  button.addEventListener('click', event => {
    // The row behind it opens the notebook, which is not what a rename means.
    event.stopPropagation();
    handler();
  });
  return button;
}

async function cnlNbPost(payload) {
  const reply = await cnlPostJson('/api/paper', payload);
  // Re-read rather than patching the row in place: create, delete and add-page all
  // change what the list is, and the server is the one that knows the result.
  await cnlPdfFetch(true);
  if (!cnlNbState.open) cnlNbShelfRender();
  return reply;
}

async function cnlNbCreate() {
  const name = window.prompt('What is this notebook for?', 'Notebook');
  if (name === null) return;
  const ruled = window.confirm('Ruled paper?  OK for ruled, Cancel for blank.');
  try {
    const reply = await cnlNbPost({ action: 'create-notebook', name: name, ruled: ruled });
    if (reply && reply.notebook) {
      const row = reply.notebook;
      const books = cnlPdfState.notebooks || [];
      if (!books.some(item => item.id === row.id)) {
        cnlPdfState.notebooks = [row, ...books];
      }
      cnlNbOpen(row);
    }
  } catch (error) {
    cnlToast(error.message || 'Could not start that notebook.');
  }
}

async function cnlNbRename(row) {
  const name = window.prompt('Rename this notebook', row.name || '');
  if (name === null || !name.trim()) return;
  try {
    await cnlNbPost({ action: 'rename-notebook', id: row.id, name: name });
  } catch (error) {
    cnlToast(error.message || 'Could not rename that notebook.');
  }
}

async function cnlNbDelete(row) {
  if (!window.confirm(`Delete "${row.name || 'this notebook'}" and everything written in it?`)) return;
  try {
    await cnlNbPost({ action: 'delete-notebook', id: row.id });
  } catch (error) {
    cnlToast(error.message || 'Could not delete that notebook.');
  }
}

function cnlNbOpen(row) {
  cnlNbState.open = row;
  cnlNbState.page = 0;
  cnlNbRender();
}

/* Put the pen down and leave the notebook. */
function cnlNbLeave() {
  if (!cnlNbState.open) return;
  cnlInkSetOverride(null, null);
  cnlInkDetachLayers();
  cnlNbState.open = null;
  cnlNbState.page = 0;
  cnlCanvasSet(false);
  cnlInkHolster();
}

function cnlNbRender() {
  const body = cnl$('#cnlNbBody');
  const row = cnlNbState.open;
  if (!body || !row) return;

  cnlMountNbHeaderBar();
  cnlNbPaintChrome();

  body.textContent = '';

  const sheet = document.createElement('div');
  sheet.id = 'cnlNbSheet';
  sheet.className = 'cnl-nb-sheet' + (row.ruled ? ' cnl-nb-ruled' : '');
  // The sheet is the ink host, so it has to be a positioned box with a real height
  // before the canvases are sized against it.
  sheet.style.aspectRatio = '1 / ' + CNL_NB_ASPECT;

  const stage = document.createElement('div');
  stage.className = 'cnl-nb-stage';
  stage.appendChild(sheet);

  body.append(stage);

  // After the sheet is in the document and has a measurable size: the controller
  // sizes its canvases off the host's own box, which is zero until it is laid out.
  sheet.addEventListener('pointerdown', cnlNbInkCatch, true);
  cnlNoteZoomApply();
  requestAnimationFrame(() => {
    if (cnlNbState.open !== row || !sheet.isConnected) return;
    cnlInkEnsureSurface();
  });
}

function cnlNbInkCatch(event) {
  if (!cnlInkState.tool || !cnlInkDraws(event)) return;
  const sheet = cnl$('#cnlNbSheet');
  if (!sheet || !sheet.contains(event.target)) return;
  if (cnlInkState.host !== sheet) cnlInkEnsureSurface();
  if (cnlInkState.host === sheet) cnlInkDown(event);
}

/* What one notebook page's ink is filed under.

   Mirrors paper.notebook_ink_key on the server, which is itself the phone's format.
   Built here rather than fetched because it is derived from two things the view
   already holds, and a round trip per page turn to be told a string it could have
   written is a page turn that waits on the network. */
function cnlNbInkDoc(row, page) {
  return 'nb:' + row.id + ':' + page;
}

/* Attach and load, the part of cnlInkOnRender that is not about the reader. */
function cnlInkOnSurface() {
  if (!cnlInkAttach()) return;
  const doc = cnlInkDoc();
  if (doc === cnlInkState.doc) { cnlInkRepaint(); return; }
  cnlInkState.doc = doc;
  cnlInkLoad(doc);
}

function cnlNbTurn(direction) {
  const row = cnlNbState.open;
  if (!row) return;
  const pages = Math.max(1, Number(row.pages) || 1);
  const next = cnlNbState.page + direction;
  if (next < 0 || next >= pages) return;
  // Saved by cnlInkSetOverride on the way into the next page, so a stroke drawn a
  // moment before the arrow is not lost to the debounce.
  cnlNbState.page = next;
  cnlNbRender();
}

async function cnlNbAddPage() {
  const row = cnlNbState.open;
  if (!row) return;
  try {
    const reply = await cnlPostJson('/api/paper', { action: 'add-page', id: row.id });
    if (reply && reply.notebook) {
      cnlNbState.open = reply.notebook;
      cnlNbState.page = Math.max(0, (Number(reply.notebook.pages) || 1) - 1);
      cnlNbRender();
      cnlPdfFetch(true);
      return;
    }
  } catch (error) {
    cnlToast(error.message || 'Could not add a page.');
  }
}

function cnlPdfShelfRow(row) {
  const item = document.createElement('button');
  item.type = 'button';
  item.className = 'cnl-rapid-item';

  const name = document.createElement('span');
  name.className = 'cnl-rapid-item-name';
  name.textContent = row.name || row.file || 'Untitled';

  const meta = document.createElement('span');
  meta.className = 'cnl-rapid-item-meta';
  const bits = [cnlCount(row.pages, 'page')];
  if (row.addedAt) {
    const day = cnlDayOf(row.addedAt);
    if (day) bits.push('added ' + day);
  }
  meta.textContent = bits.join('  \u00b7  ');

  item.append(name, meta);
  item.addEventListener('click', () => cnlPdfOpen(row));

  const actions = document.createElement('div');
  actions.className = 'cnl-rapid-actions';
  actions.append(cnlNbAction('\u2715', 'Delete', () => cnlPdfDelete(row)));

  const wrap = document.createElement('div');
  wrap.className = 'cnl-rapid-row';
  wrap.append(item, actions);
  return wrap;
}

async function cnlPdfDelete(row) {
  const label = row.name || row.file || 'this PDF';
  if (!window.confirm('Delete "' + label + '"?')) return;
  try {
    await cnlPostJson('/api/paper', { action: 'delete-pdf', id: row.id });
    await cnlPdfFetch(true);
  } catch (error) {
    cnlToast(error.message || 'Could not delete that PDF.');
  }
}

function cnlPdfOpen(row) {
  cnlPdfState.doc = row;
  cnlPdfState.pages = Math.max(1, Number(row.pages) || 1);
  cnlPdfState.aspect = CNL_PDF_A4;
  cnlPdfState.zoom = 1;
  cnlPdfState.outline = null;
  cnlPdfOpenRender();
  cnlPdfLoadOutline();
}

function cnlPdfOpenRender() {
  const body = cnl$('#cnlPdfBody');
  const path = cnl$('#cnlPdfPath');
  const row = cnlPdfState.doc;
  if (!body || !row) return;

  if (path) {
    path.textContent = ['PDFs', row.folder || null, row.name || row.file]
      .filter(Boolean).join('  \u203a  ');
  }
  const zoom = cnl$('#cnlPdfZoom');
  if (zoom) zoom.hidden = false;
  const pen = cnl$('#cnlPdfPenWrap');
  if (pen) pen.hidden = false;
  const canvasEnter = cnl$('#cnlPdfCanvasEnter');
  if (canvasEnter) canvasEnter.hidden = false;

  body.textContent = '';

  const outline = document.createElement('aside');
  outline.id = 'cnlPdfOutline';
  outline.className = 'cnl-pdf-outline';
  outline.hidden = true;

  const column = document.createElement('div');
  column.id = 'cnlPdfColumn';
  column.className = 'cnl-pdf-column';

  const split = document.createElement('div');
  split.className = 'cnl-pdf-split';
  split.append(outline, column);
  body.appendChild(split);
  column.addEventListener('pointerdown', cnlPdfInkCatch, true);
  column.addEventListener('scroll', () => { column.scrollLeft = 0; });
  column.addEventListener('wheel', event => {
    if (event.ctrlKey || event.metaKey) return;
    if (event.deltaX && !event.deltaY) {
      event.preventDefault();
      column.scrollTop += event.deltaX;
    }
  }, { passive: false });

  cnlPdfPaintPages();
  cnlPdfPaintOpenChrome();
  try { cnlInstallOutlineButton(); } catch (_) {}
  try { cnlInstallPdfPagePills(); } catch (_) {}
}

/* One PDF page's ink, named the way paper.pdf_ink_key names it. */
function cnlPdfInkDoc(slot) {
  const row = cnlPdfState.doc;
  if (!row || !row.id || !slot) return null;
  return 'pdf:' + row.id + ':' + (Number(slot.dataset.page) || 0);
}

function cnlPdfInkCatch(event) {
  if (!cnlInkState.tool || !cnlInkDraws(event)) return;
  const slot = event.target.closest && event.target.closest('.cnl-pdf-page');
  if (!slot || cnlPdfState.slots.indexOf(slot) < 0) return;
  if (cnlInkState.host !== slot) {
    if (!slot.cnlInkReady) {
      event.preventDefault();
      event.stopPropagation();
      cnlPdfInkActivate(slot);
      return;
    }
    cnlPdfInkActivate(slot);
  }
  if (cnlInkState.host === slot) cnlInkDown(event);
}

function cnlPdfInkActivate(slot) {
  if (!slot || !slot.isConnected) return;
  const doc = cnlPdfInkDoc(slot);
  if (!doc) return;
  if (cnlInkState.host === slot && cnlInkState.doc === doc) return;

  if (slot.cnlInkReady) {
    cnlInkSave();
    cnlInkPark();
    cnlInkOverride = { el: slot, doc: doc, scope: 'note' };
    cnlInkState.doc = doc;
    cnlInkState.strokes = slot.cnlInkStrokes || [];
    cnlInkState.undone = [];
    cnlInkState.live = null;
    cnlInkState.dirty = false;
    cnlInkState.baseWidth = slot.cnlInkPw || 0;
    if (!cnlInkAttach()) return;
    cnlInkRepaint();
    return;
  }

  cnlInkSetOverride(slot, doc, 'note');
  cnlInkOnSurface();
}

function cnlPdfInkLayers(slot) {
  cnlInkStyle();
  let wash = slot.querySelector(':scope > .cnl-ink-wash');
  let pen = slot.querySelector(':scope > .cnl-ink-pen');
  if (!wash) {
    wash = cnlInkLayer('cnl-ink-wash');
    slot.appendChild(wash);
  }
  if (!pen) {
    pen = cnlInkLayer('cnl-ink-pen');
    slot.appendChild(pen);
  } else {
    slot.appendChild(pen);
  }
  if (cnlInkState.tool && pen === cnlInkState.pen) pen.classList.add('cnl-ink-live');
  else pen.classList.remove('cnl-ink-live');
  wash.classList.toggle('cnl-ink-off', !cnlInkState.shown);
  pen.classList.toggle('cnl-ink-off', !cnlInkState.shown);
  return { wash: wash, pen: pen };
}

function cnlPdfInkBox(slot) {
  const rect = slot.getBoundingClientRect();
  return {
    width: Math.max(1, Math.ceil(slot.scrollWidth || rect.width || slot.clientWidth || 1)),
    height: Math.max(1, Math.ceil(rect.height || slot.offsetHeight || slot.scrollHeight || 1))
  };
}

function cnlPdfInkFit(slot, wash, pen) {
  const box = cnlPdfInkBox(slot);
  const ratio = cnlInkRatio(box.width, box.height);
  [wash, pen].forEach(canvas => cnlInkSizeCanvas(canvas, box.width, box.height, ratio, 0));
  return box;
}

function cnlInkPaintList(canvas, strokes, wantWash, width, height, shown) {
  if (!canvas) return;
  const ctx = cnlInk2d(canvas);
  if (!ctx) return;
  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!shown) return;
  const w = Math.max(1, width);
  const h = Math.max(1, height);
  ctx.setTransform(canvas.width / w, 0, 0, canvas.height / h, 0, 0);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  (strokes || []).forEach(stroke => {
    if (!!(stroke.hl && stroke.wash) !== wantWash) return;
    cnlInkDraw(ctx, stroke);
  });
}

async function cnlPdfInkPrepare(slot) {
  if (!slot || !cnlPdfState.doc) return;
  const layers = cnlPdfInkLayers(slot);
  const box = cnlPdfInkFit(slot, layers.wash, layers.pen);
  const doc = cnlPdfInkDoc(slot);
  if (!doc || slot.cnlInkLoading === doc || slot.cnlInkReady) return;
  slot.cnlInkLoading = doc;

  let payload = null;
  try {
    const res = await fetch('/api/ink?doc=' + encodeURIComponent(doc) + '&scope=note');
    if (res.ok) payload = await res.json();
  } catch (_) { payload = null; }

  if (slot.cnlInkLoading !== doc || !slot.isConnected) return;
  if (cnlInkState.host === slot) {
    slot.cnlInkReady = true;
    return;
  }
  const strokes = Array.isArray(payload && payload.strokes) ? payload.strokes : [];
  slot.cnlInkStrokes = strokes;
  slot.cnlInkPw = Number(payload && payload.pw) || box.width;
  slot.cnlInkReady = true;

  cnlInkPaintList(layers.wash, strokes, true, box.width, box.height, cnlInkState.shown);
  cnlInkPaintList(layers.pen, strokes, false, box.width, box.height, cnlInkState.shown);
}

/* Build one empty slot per page and let the observer fill them in. */
function cnlPdfPaintPages() {
  const column = cnl$('#cnlPdfColumn');
  if (!column || !cnlPdfState.doc) return;

  cnlInkSave();
  if (cnlInkOverride && cnlInkOverride.el &&
      cnlInkOverride.el.classList && cnlInkOverride.el.classList.contains('cnl-pdf-page')) {
    cnlInkPark();
    cnlInkOverride = null;
    cnlInkState.doc = null;
  }

  if (cnlPdfState.observer) cnlPdfState.observer.disconnect();
  column.textContent = '';
  cnlPdfState.slots = [];
  const zoom = cnlPdfState.zoom || 1;
  const stack = document.createElement('div');
  stack.className = 'cnl-pdf-stack';
  // A percentage width plus CSS zoom cancels out (100% of the column after
  // zoom is still the column). Pin the un-zoomed width in pixels so 125–300%
  // actually enlarges the page. The column stays overflow-x:hidden, so the
  // extra width is clipped and only vertical scroll remains.
  const base = Math.max(1, column.clientWidth);
  stack.style.width = base + 'px';
  stack.style.zoom = String(zoom);
  column.appendChild(stack);

  for (let i = 0; i < cnlPdfState.pages; i++) {
    const slot = document.createElement('div');
    slot.className = 'cnl-pdf-page';
    slot.dataset.page = String(i);
    // Sized before anything is drawn, so the column has its full scroll height from
    // the start and the scrollbar does not grow under the user as pages arrive.
    slot.style.paddingTop = (cnlPdfState.aspect * 100) + '%';

    const number = document.createElement('span');
    number.className = 'cnl-pdf-number';
    number.textContent = String(i + 1);
    slot.appendChild(number);

    stack.appendChild(slot);
    cnlPdfState.slots.push(slot);
  }

  cnlPdfPaintZoom();

  cnlPdfState.observer = new IntersectionObserver(entries => {
    entries.forEach(entry => {
      if (entry.isIntersecting) {
        cnlPdfDrawPage(entry.target);
        cnlPdfInkPrepare(entry.target);
      }
    });
  }, { root: column, rootMargin: CNL_PDF_MARGIN });

  cnlPdfState.slots.forEach(slot => cnlPdfState.observer.observe(slot));

  requestAnimationFrame(() => {
    if (!cnlPdfState.doc) return;
    const visible = cnlPdfState.slots[cnlPdfVisiblePage()] || cnlPdfState.slots[0];
    if (visible) {
      try { cnlPdfInkActivate(visible); } catch (_) {}
    }
  });
}

function cnlPdfWidth() {
  const column = cnl$('#cnlPdfColumn');
  const base = column ? column.clientWidth : 0;
  const zoom = cnlPdfState.zoom || 1;
  // devicePixelRatio is not multiplied in here: the server takes a quality scale of
  // its own and draws at it, which is the same pixels by a route that keeps the
  // width the page is laid out for honest.
  return Math.max(200, Math.min(CNL_PDF_MAX_WIDTH, Math.round((base || 760) * zoom)));
}

async function cnlPdfDrawPage(slot) {
  if (!slot || slot.dataset.drawn === '1' || !cnlPdfState.doc) return;
  slot.dataset.drawn = '1';

  const page = Number(slot.dataset.page) || 0;
  const width = cnlPdfWidth();
  const url = '/api/pdf/page?' + new URLSearchParams({
    doc: cnlPdfPath(cnlPdfState.doc),
    page: String(page),
    width: String(width),
    quality: String(Math.min(2, window.devicePixelRatio || 1))
  });

  const image = new Image();
  image.className = 'cnl-pdf-image';
  image.alt = 'Page ' + (page + 1);
  image.decoding = 'async';

  image.addEventListener('load', () => {
    // The page's real shape, now that it is known. Applied to every slot that has
    // not been drawn yet rather than to this one alone: they were all sized at A4,
    // and correcting them one at a time as they scroll into view is what makes a
    // column jump under the reader.
    if (image.naturalWidth > 0) {
      const aspect = image.naturalHeight / image.naturalWidth;
      if (Math.abs(aspect - cnlPdfState.aspect) > 0.005) {
        cnlPdfState.aspect = aspect;
        cnlPdfState.slots.forEach(other => {
          if (other.dataset.drawn !== '1') {
            other.style.paddingTop = (aspect * 100) + '%';
          }
        });
      }
      slot.style.paddingTop = (aspect * 100) + '%';
    }
    slot.classList.add('cnl-on');
    cnlPdfInkPrepare(slot);
  });

  image.addEventListener('error', () => {
    // Left undrawn so scrolling back re-asks. A page that failed once is usually a
    // page the server was busy with, not one that cannot be drawn.
    slot.dataset.drawn = '';
    slot.classList.add('cnl-pdf-failed');
  });

  image.src = url;
  slot.appendChild(image);
  const pen = slot.querySelector(':scope > .cnl-ink-pen');
  if (pen) slot.appendChild(pen);
}

function cnlSetPdfZoom(value) {
  const zoom = Math.round(Math.max(CNL_PDF_MIN_ZOOM, Math.min(CNL_PDF_MAX_ZOOM, value)) * 1000) / 1000;
  if (!cnlPdfState.doc || zoom === cnlPdfState.zoom) return;

  // Which page is being read, so the same one is still under the eye afterwards.
  // Kept as a page number rather than a scroll offset: the column's height changes
  // with the zoom, so the offset would land somewhere else entirely.
  const column = cnl$('#cnlPdfColumn');
  const anchor = cnlPdfVisiblePage();
  cnlPdfState.zoom = zoom;
  cnlPdfPaintPages();

  if (column && anchor > 0) {
    const slot = cnlPdfState.slots[anchor];
    if (slot) column.scrollTop = cnlPdfSlotTop(column, slot);
  }
}

function cnlPdfStepZoom(direction) {
  cnlSetPdfZoom(cnlPdfState.zoom + direction * CNL_PDF_ZOOM_STEP);
}

function cnlPdfSlotTop(column, slot) {
  if (!column || !slot) return 0;
  const cr = column.getBoundingClientRect();
  const sr = slot.getBoundingClientRect();
  return sr.top - cr.top + column.scrollTop;
}

function cnlPdfVisiblePage() {
  const column = cnl$('#cnlPdfColumn');
  if (!column) return 0;
  const top = column.scrollTop + 1;
  for (let i = 0; i < cnlPdfState.slots.length; i++) {
    const slot = cnlPdfState.slots[i];
    if (cnlPdfSlotTop(column, slot) + slot.getBoundingClientRect().height > top) return i;
  }
  return 0;
}

function cnlPdfPaintZoom() {
  const level = cnl$('#cnlPdfZoomLevel');
  if (level) {
    level.textContent = Math.round((cnlPdfState.zoom || 1) * 100) + '%';
  }
  const zoom = cnl$('#cnlPdfZoom');
  if (!zoom) return;
  const buttons = cnl$$('button', zoom);
  if (buttons[0]) buttons[0].disabled = cnlPdfState.zoom <= CNL_PDF_MIN_ZOOM + 1e-9;
  if (buttons[1]) buttons[1].disabled = cnlPdfState.zoom >= CNL_PDF_MAX_ZOOM - 1e-9;
}

/* Window zoom used to scale the header, menus and the pen nib with the page.
   These rungs live on the sheet instead, so the chrome stays 100%. */
const CNL_NOTE_ZOOMS = [0.5, 0.75, 0.9, 1, 1.1, 1.25, 1.5, 1.75, 2, 2.5, 3];
const CNL_NOTE_ZOOM_KEY = 'cnlNoteZoomV1';
const CNL_SNAPSHOT_ZOOM_KEY = 'cnlSnapshotZoomV1';
let cnlNoteZoom = 1, cnlSnapshotZoom = 1;
let cnlPinchGesture = null;

function cnlPageZoomKind() {
  if(cnl$('#aiPosterBackdrop')?.classList.contains('show'))return 'snapshot';
  if(cnlPdfState&&cnlPdfState.doc)return 'pdf';
  if(cnl$('#cnlNbSheet')||document.body?.classList.contains('view-reader'))return 'note';
  return '';
}
function cnlNoteZoomValue(kind = cnlPageZoomKind()) {return kind==='snapshot'?cnlSnapshotZoom:cnlNoteZoom;}
function cnlNoteZoomLoad() {
  for(const [key,kind] of [[CNL_NOTE_ZOOM_KEY,'note'],[CNL_SNAPSHOT_ZOOM_KEY,'snapshot']]){
    try{const value=Number(localStorage.getItem(key));if(value>=0.5&&value<=3){if(kind==='snapshot')cnlSnapshotZoom=value;else cnlNoteZoom=value;}}catch(_){}
  }
}
function cnlNoteZoomApply() {
  const paper=cnl$('#paper'),sheet=cnl$('#cnlNbSheet'),poster=cnl$('#aiPosterPage');
  if(paper)paper.style.zoom=String(cnlNoteZoom);
  if(sheet)sheet.style.zoom=String(cnlNoteZoom);
  if(poster)poster.style.zoom=String(cnlSnapshotZoom);
  document.body.classList.toggle('cnl-page-zoomed',cnlNoteZoom!==1);
  document.body.classList.toggle('cnl-snapshot-zoomed',cnlSnapshotZoom!==1);
  cnlSheetZoomPaint();
  try{cnlInkSyncCursor();}catch(_){}
}
function cnlSheetZoomPaint() {
  cnl$$('.cnl-sheet-zoom').forEach(control=>{
    const kind=control.id==='cnlPosterZoom'?'snapshot':'note';
    const label=control.querySelector('.cnl-pdf-zoom-level');
    if(label)label.textContent=Math.round(cnlNoteZoomValue(kind)*100)+'%';
  });
}
function cnlPageZoomControl(id,btnClass,step) {
  const existing=cnl$('#'+id);if(existing)return existing;
  const kind=id==='cnlPosterZoom'?'snapshot':'note';
  const wrap=document.createElement('div');wrap.id=id;wrap.className='cnl-pdf-zoom cnl-sheet-zoom';
  wrap.title='Zoom the page with these buttons or a pinch gesture.';
  for(const [label,direction] of [['\u2212',-1],['+',1]]){
    const button=document.createElement('button');button.type='button';button.className=btnClass;
    button.textContent=label;button.title=direction<0?'Zoom out':'Zoom in';
    button.addEventListener('click',event=>{event.stopPropagation();
      if(step)cnlPageZoomStep(direction,step,kind);else cnlPageZoomBy(direction,kind);});
    wrap.appendChild(button);
  }
  const level=document.createElement('span');level.className='cnl-pdf-zoom-level';
  level.textContent=Math.round(cnlNoteZoomValue(kind)*100)+'%';wrap.insertBefore(level,wrap.children[1]);return wrap;
}
function cnlPageZoomTyping(el) {return !!el&&(el.isContentEditable||/^(input|textarea|select)$/i.test(el.tagName||''));}
function cnlZoomScrollHost(element) {
  for(let parent=element?.parentElement;parent;parent=parent.parentElement){
    const style=getComputedStyle(parent);
    if(/auto|scroll/.test(style.overflowY+' '+style.overflowX)&&
       (parent.scrollHeight>parent.clientHeight||parent.scrollWidth>parent.clientWidth))return parent;
  }
  return document.scrollingElement;
}
function cnlSetViewZoom(value,kind=cnlPageZoomKind(),point=null) {
  if(kind!=='note'&&kind!=='snapshot')return;
  value=Math.round(Math.max(0.5,Math.min(3,value))*1000)/1000;
  const old=cnlNoteZoomValue(kind);if(old===value)return;
  const element=kind==='snapshot'?cnl$('#aiPosterPage'):(cnl$('#cnlNbSheet')||cnl$('#paper'));
  const before=point&&element?element.getBoundingClientRect():null;
  const scroll=before?cnlZoomScrollHost(element):null;
  if(kind==='snapshot')cnlSnapshotZoom=value;else cnlNoteZoom=value;
  try{localStorage.setItem(kind==='snapshot'?CNL_SNAPSHOT_ZOOM_KEY:CNL_NOTE_ZOOM_KEY,String(value));}catch(_){}
  cnlNoteZoomApply();
  if(before&&scroll){
    const after=element.getBoundingClientRect();
    scroll.scrollLeft+=after.left+(point.x-before.left)*value/old-point.x;
    scroll.scrollTop+=after.top+(point.y-before.top)*value/old-point.y;
  }
}
function cnlPageZoomBy(direction,kind=cnlPageZoomKind()) {
  if(kind==='pdf'){cnlPdfStepZoom(direction);return;}
  const current=cnlNoteZoomValue(kind);
  const next=direction>0?CNL_NOTE_ZOOMS.find(value=>value>current+0.001):CNL_NOTE_ZOOMS.slice().reverse().find(value=>value<current-0.001);
  if(next!==undefined)cnlSetViewZoom(next,kind);
}
// A five-point turn, for the controls that ask for one rather than a rung off the
// ladder. Used by the notebook, whose sheet is paged like the PDF column.
function cnlPageZoomStep(direction,amount,kind=cnlPageZoomKind()) {
  if(kind==='pdf'){cnlSetPdfZoom(cnlPdfState.zoom+direction*amount);return;}
  cnlSetViewZoom(cnlNoteZoomValue(kind)+direction*amount,kind);
}
function cnlPageZoomReset() {
  if(cnlPageZoomKind()==='pdf'){cnlSetPdfZoom(1);return;}
  cnlSetViewZoom(1);
}
// One wheel notch is 5% of the page. A notch is taken to be 100 px of wheel,
// which is what a mouse reports; a trackpad sends many smaller deltas, and each
// one is finer than the three decimals the stored zoom keeps, so the leftover is
// carried into the next event rather than rounded away. Each surface carries its
// own remainder, so a trackpad flick on one page cannot nudge the next.
const cnlWheelZoomCarry={note:0,snapshot:0,pdf:0};
function cnlWheelZoom(pixels,kind,point) {
  const carry=(cnlWheelZoomCarry[kind]||0)-pixels/100;
  const steps=Math.trunc(carry);
  cnlWheelZoomCarry[kind]=carry-steps;
  if(!steps)return;
  if(kind==='pdf'){cnlSetPdfZoom(cnlPdfState.zoom+steps*CNL_PDF_ZOOM_STEP);return;}
  cnlSetViewZoom(cnlNoteZoomValue(kind)+steps*0.05,kind,point);
}
function cnlPageZoomWheel(event) {
  if((!event.ctrlKey&&!event.metaKey)||cnlPageZoomTyping(event.target))return;
  const kind=cnlPageZoomKind();if(!kind)return;
  event.preventDefault();
  const delta=event.deltaY||event.deltaX;if(!delta)return;
  const pixels=delta*(event.deltaMode===1?16:event.deltaMode===2?100:1);
  cnlWheelZoom(pixels,kind,{x:event.clientX,y:event.clientY});
}
function cnlPageZoomKeys(event) {
  if((!event.ctrlKey&&!event.metaKey)||cnlPageZoomTyping(event.target)||!cnlPageZoomKind())return;
  const plus=['+','=','Add'].includes(event.key),minus=['-','_','Subtract'].includes(event.key);
  if(!plus&&!minus&&event.key!=='0')return;event.preventDefault();
  if(plus)cnlPageZoomBy(1);else if(minus)cnlPageZoomBy(-1);else cnlPageZoomReset();
}
function cnlPinchPoint(touches) {
  const [a,b]=touches;return {distance:Math.hypot(a.clientX-b.clientX,a.clientY-b.clientY),x:(a.clientX+b.clientX)/2,y:(a.clientY+b.clientY)/2};
}
function cnlPinchStart(event) {
  if(event.touches.length!==2)return;
  const kind=cnlPageZoomKind();if(kind!=='note'&&kind!=='snapshot')return;
  const selector=kind==='snapshot'?'#aiPosterPage':'#paper,#cnlNbSheet';
  if(!Array.from(event.touches).every(touch=>touch.target?.closest?.(selector)))return;
  const point=cnlPinchPoint(event.touches);if(point.distance<1)return;
  event.preventDefault();event.stopPropagation();
  cnlPinchGesture={kind,distance:point.distance,zoom:cnlNoteZoomValue(kind)};
  // Two fingers are a gesture, not a pen stroke. Discard only an unfinished mark.
  try{cnlInkState.live=null;cnlInkState.ptr=null;cnlInkArmWindow(false);cnlInkFlushPaint();}catch(_){}
}
function cnlPinchMove(event) {
  if(!cnlPinchGesture||event.touches.length!==2)return;
  event.preventDefault();event.stopPropagation();
  const point=cnlPinchPoint(event.touches);
  cnlSetViewZoom(cnlPinchGesture.zoom*point.distance/cnlPinchGesture.distance,cnlPinchGesture.kind,point);
}
function cnlPinchEnd(event) {
  if(!cnlPinchGesture)return;
  if(event.cancelable)event.preventDefault();event.stopPropagation();
  if(event.touches.length<2)cnlPinchGesture=null;
}
window.addEventListener('touchstart',cnlPinchStart,{passive:false,capture:true});
window.addEventListener('touchmove',cnlPinchMove,{passive:false,capture:true});
window.addEventListener('touchend',cnlPinchEnd,{passive:false,capture:true});
window.addEventListener('touchcancel',cnlPinchEnd,{passive:false,capture:true});

async function cnlPdfLoadOutline() {
  const row = cnlPdfState.doc;
  if (!row) return;
  try {
    const res = await fetch('/api/pdf/outline?' + new URLSearchParams({ doc: cnlPdfPath(row) }));
    if (!res.ok) return;
    const data = await res.json();
    cnlPdfState.outline = Array.isArray(data.outline) ? data.outline : [];
  } catch (error) {
    cnlPdfState.outline = [];
  }

  // A book with no bookmarks gets no button rather than a button onto an empty
  // panel. Re-read here rather than trusted from open time: the fetch is async and
  // the reader may have gone back to the shelf while it was in flight.
  const button = cnl$('#cnlPdfOutlineBtn');
  if (button && cnlPdfState.doc === row) {
    button.hidden = !(cnlPdfState.outline && cnlPdfState.outline.length);
  }
}

function cnlPdfToggleOutline() {
  const panel = cnl$('#cnlPdfOutline');
  if (!panel) return;
  panel.hidden = !panel.hidden;
  document.body.classList.toggle('cnl-pdf-outline-open', !panel.hidden);
  if (panel.hidden) return;

  panel.textContent = '';
  const list = document.createElement('div');
  list.className = 'cnl-pdf-outline-list';
  (cnlPdfState.outline || []).forEach(entry => cnlPdfOutlineRow(entry, list, 0));
  panel.appendChild(list);
}

function cnlPdfOutlineRow(entry, list, depth) {
  if (!entry) return;

  const row = document.createElement('button');
  row.type = 'button';
  row.className = 'cnl-pdf-outline-item';
  row.style.paddingLeft = (12 + depth * 14) + 'px';
  row.textContent = entry.title || 'Untitled';
  row.addEventListener('click', () => cnlPdfGoto(entry.pageIndex));
  list.appendChild(row);

  // Flattened with an indent rather than drawn as collapsible branches: the panel
  // is a jump list, and a heading whose children are hidden is one more click
  // between the reader and the page they wanted.
  (entry.children || []).forEach(child => cnlPdfOutlineRow(child, list, depth + 1));
}

function cnlPdfGoto(index) {
  const column = cnl$('#cnlPdfColumn');
  const slot = cnlPdfState.slots[Math.max(0, Number(index) || 0)];
  if (!column || !slot) return;
  column.scrollTop = cnlPdfSlotTop(column, slot);
}

function cnlPdfPaintOpenChrome() {
  const open = !!(cnlPdfState && cnlPdfState.doc);
  document.body.classList.toggle('cnl-pdf-open', open);
  const pills = cnl$('#cnlPdfPagePills');
  if (pills) pills.hidden = !open;
}

function cnlPdfTurnPage(direction) {
  if (!cnlPdfState || !cnlPdfState.doc) return;
  const column = cnl$('#cnlPdfColumn');
  if (!column) return;
  const at = cnlPdfVisiblePage();
  const next = at + direction;
  if (next < 0 || next >= cnlPdfState.slots.length) return;
  const slot = cnlPdfState.slots[next];
  if (slot) column.scrollTop = cnlPdfSlotTop(column, slot);
}

function cnlInstallPdfPagePills() {
  let row = cnl$('#cnlPdfPagePills');
  if (!row) {
    row = document.createElement('div');
    row.id = 'cnlPdfPagePills';
    const prev = document.createElement('button');
    prev.type = 'button';
    prev.id = 'cnlPdfPrevPage';
    const next = document.createElement('button');
    next.type = 'button';
    next.id = 'cnlPdfNextPage';
    row.append(prev, next);
  }
  if (document.body && row.parentElement !== document.body) {
    document.body.appendChild(row);
  }
  const prev = cnl$('#cnlPdfPrevPage');
  const next = cnl$('#cnlPdfNextPage');
  cnlMarkPillIcon(prev, CNL_PREV_ICON, 'Previous page', 'Previous page');
  cnlMarkPillIcon(next, CNL_NEXT_ICON, 'Next page', 'Next page');
  if (prev && prev.dataset.cnlBound !== '1') {
    prev.dataset.cnlBound = '1';
    prev.addEventListener('click', () => cnlPdfTurnPage(-1));
  }
  if (next && next.dataset.cnlBound !== '1') {
    next.dataset.cnlBound = '1';
    next.addEventListener('click', () => cnlPdfTurnPage(1));
  }
  cnlPdfPaintOpenChrome();
}

// The column is a percentage of the window, so a resized window changes what a
// page should be drawn at. Only the undrawn slots are re-sized; the drawn ones are
// left at the width they were fetched at until the reader zooms, because refetching
// every visible page on every drag frame is a request storm for no visible gain.
let cnlPdfResizeTimer = null;
window.addEventListener('resize', () => {
  if (!cnlPdfState.doc) return;
  clearTimeout(cnlPdfResizeTimer);
  cnlPdfResizeTimer = setTimeout(() => {
    if (cnlPdfState.doc) cnlPdfPaintPages();
  }, 220);
});

let cnlStudyResultHome = null;

function cnlDrawerOpen(open) {
  const backdrop = cnl$('#cnlDrawerBackdrop');
  if (!backdrop) return;
  backdrop.classList.toggle('show', !!open);
}

function cnlLibraryField(parent, name, control) {
  const label = document.createElement('label');
  control.setAttribute('aria-label', name);
  label.append(name, control);
  parent.append(label);
  return control;
}

function cnlLibrarySelect(parent, name, choices) {
  const select = document.createElement('select');
  choices.forEach(([value, label]) => select.add(new Option(label, value)));
  return cnlLibraryField(parent, name, select);
}

async function cnlOpenLibrarySearch() {
  const dialog = cnlMediaDialog('Search library');
  dialog.classList.add('cnl-library-dialog');
  const query = document.createElement('input');
  query.type = 'search';
  query.maxLength = 180;
  cnlLibraryField(dialog, 'Search titles, headings and document names', query);
  const filters = document.createElement('div');
  filters.className = 'cnl-library-fields';
  dialog.append(filters);
  const types = [['', 'Everything'], ['notes', 'Notes'], ['snapshots', 'Snapshots'], ['pdfs', 'PDFs'], ['notebooks', 'Notebooks']];
  const type = cnlLibrarySelect(filters, 'Library', types);
  const folder = cnlLibrarySelect(filters, 'Folder', [['', 'All folders']]);
  const mode = cnlLibrarySelect(filters, 'Match', [['all', 'All words'], ['any', 'Any word'], ['phrase', 'Phrase']]);
  const level = cnlLibrarySelect(filters, 'Heading level', [['', 'Any'], ['1', 'Heading 1'], ['2', 'Heading 2']]);
  const sort = cnlLibrarySelect(filters, 'Sort', [['relevance', 'Relevance'], ['title', 'Title']]);
  const status = document.createElement('p');
  status.setAttribute('role', 'status');
  const list = document.createElement('div');
  dialog.append(status, list);
  const historyKey = 'cnl-library-search-history';
  const fold = text => String(text || '').normalize('NFD').replace(/\p{M}/gu, '').toLowerCase().replace(/\s+/g, ' ').trim();
  const nameOrder = (a, b) => a.localeCompare(b, undefined, {numeric:true, sensitivity:'base'});
  let history = [];
  try {
    const saved = JSON.parse(localStorage.getItem(historyKey) || '[]');
    if (Array.isArray(saved)) history = saved.filter(value => typeof value === 'string').slice(0, 10);
  } catch (_) {}
  const saveHistory = () => {
    try { localStorage.setItem(historyKey, JSON.stringify(history)); } catch (_) {}
  };
  const remember = () => {
    const value = query.value.trim();
    if (!value) return;
    history = [value, ...history.filter(item => fold(item) !== fold(value))].slice(0, 10);
    saveHistory();
  };
  const entries = [];
  for (const doc of allCurrentDocuments()) {
    const add = (title, heading, occurrence) => entries.push({
      title, folder:doc.folderName, kind:'notes', level:heading?.level,
      detail:heading ? doc.displayName : doc.fileName,
      open:async () => {
        cnlSetTab('notes');
        currentSubject = doc.folderName;
        currentReaderDocKey = doc.storageKey;
        if (doc._pending) await openPendingDocument(doc.pendingKey);
        else await openStoredDocument(doc.storageKey);
        setAppView('reader');
        renderReaderSidebar(getCurrentReaderDocument() || doc);
        if (heading) {
          const heads = headingElements();
          const matching = heads.filter(node => node.matches('.h' + heading.level)
            && fold(node.dataset.headingText || node.textContent) === fold(title));
          if (matching[occurrence]) navigateToHeadingInCurrentDocument(heads.indexOf(matching[occurrence]), heading.level);
          else cnlToast('Opened the chapter. The saved heading could not be located.');
        }
      }
    });
    add(doc.displayName || doc.fileName);
    const seen = new Map();
    for (const head of doc.headings || []) {
      if (!head?.text || ![1, 2].includes(head.level)) continue;
      const key = head.level + ':' + fold(head.text);
      const occurrence = seen.get(key) || 0;
      add(head.text, head, occurrence);
      seen.set(key, occurrence + 1);
    }
  }
  let loading = true, missing = false;
  function paint() {
    if (!dialog.open) return;
    list.replaceChildren();
    const needle = fold(query.value);
    const headingFilter = !type.value || type.value === 'notes';
    level.disabled = !headingFilter;
    if (!needle) {
      status.textContent = history.length ? 'Recent searches' : 'Enter a search term.';
      history.forEach(item => cnlStudyButton(list, item, () => { query.value = item; paint(); }));
      if (history.length) cnlStudyButton(list, 'Clear history', () => { history = []; saveHistory(); paint(); });
      return;
    }
    const words = needle.split(' ');
    const matches = [];
    for (const entry of entries) {
      if ((type.value && entry.kind !== type.value) || (folder.value && entry.folder !== folder.value)
          || (headingFilter && level.value && entry.level !== Number(level.value))) continue;
      const title = fold(entry.title);
      const value = fold([entry.title, entry.detail, entry.folder].join(' '));
      const match = mode.value === 'phrase' ? value.includes(needle)
        : mode.value === 'any' ? words.some(word => value.includes(word)) : words.every(word => value.includes(word));
      if (match) matches.push({entry, rank:title === needle ? 0 : title.startsWith(needle) ? 1 : title.includes(needle) ? 2 : 3});
    }
    matches.sort((a, b) => (sort.value === 'title' ? 0 : a.rank - b.rank) || nameOrder(a.entry.title, b.entry.title));
    status.textContent = cnlCount(matches.length, 'result') + (matches.length > 100 ? ' · showing first 100' : '')
      + (loading ? ' · loading shelves…' : missing ? ' · some shelves could not be loaded' : '');
    matches.slice(0, 100).forEach(({entry}) => {
      const detail = [types.find(([key]) => key === entry.kind)?.[1], entry.folder, entry.detail].filter(Boolean).join(' · ');
      list.append(cnlStudyRow(entry.title, detail, async () => {
        remember();
        dialog.close();
        try { await entry.open(); } catch (error) { cnlToast(error.message || 'Could not open search result.'); }
      }));
    });
  }
  query.addEventListener('input', paint);
  query.addEventListener('keydown', event => { if (event.key === 'Enter') { remember(); paint(); } });
  filters.addEventListener('change', paint);
  query.focus();
  paint();
  const controller = new AbortController();
  dialog.addEventListener('close', () => controller.abort(), {once:true});
  const read = async path => {
    const response = await fetch(path, {signal:controller.signal});
    if (!response.ok) throw new Error('Could not load shelf.');
    return response.json();
  };
  const [paper, snapshots] = await Promise.allSettled([read('/api/paper'), read('/api/posters')]);
  if (!dialog.open) return;
  if (paper.status === 'fulfilled') {
    for (const [kind, category, open] of [['pdfs', CNL_HOME_PDF, cnlPdfOpen], ['notebooks', CNL_HOME_NOTEBOOK, cnlNbOpen]]) {
      for (const row of paper.value[kind] || []) entries.push({
        kind, title:row.name, folder:row.folder,
        open:() => { cnlGoHomeCategory(category); open(row); }
      });
    }
  }
  if (snapshots.status === 'fulfilled') {
    for (const group of snapshots.value.subjects || []) {
      for (const chapter of group.documents) {
        for (const ref of chapter.posters) entries.push({
          kind:'snapshots', title:ref.title || ref.scopeLabel, folder:group.subject, detail:chapter.displayName,
          open:() => {
            cnlGoHomeCategory(CNL_HOME_RAPID);
            cnlRapidSubject = group.subject;
            cnlRapidDoc = chapter.doc;
            return cnlRapidOpen(ref);
          }
        });
      }
    }
  }
  const folders = [...new Set(entries.map(entry => entry.folder).filter(Boolean))].sort(nameOrder);
  folders.forEach(value => folder.add(new Option(value, value)));
  loading = false;
  missing = [paper, snapshots].some(result => result.status === 'rejected');
  paint();
}

function cnlOpenHtmlImport() {
  const dialog = cnlMediaDialog('Import HTML');
  dialog.classList.add('cnl-library-dialog');
  const fields = document.createElement('div');
  fields.className = 'cnl-library-fields';
  dialog.append(fields);
  const kind = cnlLibrarySelect(fields, 'Destination', [['pearls', 'Pearls'], ['notes', 'Notes']]);
  const subject = cnlLibraryField(fields, 'Subject', document.createElement('input'));
  subject.maxLength = 120;
  const files = document.createElement('input');
  files.type = 'file';
  files.accept = '.html,.htm,.xhtml,text/html,application/xhtml+xml';
  files.multiple = true;
  cnlLibraryField(dialog, 'Choose HTML files', files);
  const report = document.createElement('div');
  report.setAttribute('aria-live', 'polite');
  dialog.append(report);
  let pending = [], busy = false;
  const save = cnlStudyButton(dialog, 'Import', async () => {
    if (!subject.value.trim()) {
      subject.focus();
      subject.reportValidity();
      return;
    }
    let noteAdded = false;
    setBusy(true);
    try {
      for (const row of pending.filter(item => !item.saved)) {
        try {
          const result = await cnlPostJson('/api/html-import', {
            op:'save', kind:kind.value, subject:subject.value, filename:row.name, source:row.source
          });
          row.saved = true;
          row.report.textContent = ['Saved ' + result.path, result.warning].filter(Boolean).join(' · ');
          if (kind.value === 'notes') noteAdded = true;
        } catch (error) {
          row.report.textContent = row.name + ' · ' + error.message;
        }
      }
      if (noteAdded) {
        const response = await fetch('/api/library');
        if (!response.ok) throw new Error('Notes were saved. Refresh the library to open them.');
        const data = await response.json();
        const existing = new Set(pendingDocuments.map(doc => doc.serverRelativePath));
        const added = data.documents.filter(doc => !existing.has(doc.path));
        for (const doc of added) {
          const key = 'server:' + doc.path;
          pendingDocuments.push({pendingKey:key, id:key, key, folderName:doc.subject, displayName:doc.displayName,
            fileName:doc.fileName, mimeType:'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
            headings:doc.headings, sortOrder:pendingDocuments.length, serverPath:doc.url, serverRelativePath:doc.path, serverFresh:true});
        }
        cnlSetTab('notes');
        renderHomeScreen();
      }
    } catch (error) { cnlToast(error.message); }
    finally { setBusy(false); }
  }, true);
  function setBusy(active) {
    busy = active;
    files.disabled = subject.disabled = kind.disabled = active;
    save.disabled = active || !pending.some(row => !row.saved);
    dialog.querySelector('button').disabled = active;
  }
  subject.required = true;
  dialog.addEventListener('cancel', event => { if (busy) event.preventDefault(); });
  files.addEventListener('change', async () => {
    pending = [];
    report.replaceChildren();
    const picked = [...files.files];
    if (picked.reduce((sum, file) => sum + file.size, 0) > 50 * 1024 * 1024) {
      report.textContent = 'Choose up to 50 MB of HTML per import.';
      setBusy(false);
      return;
    }
    setBusy(true);
    try {
      for (const file of picked) {
        const line = document.createElement('p');
        line.textContent = 'Reading ' + file.name + '…';
        report.append(line);
        try {
          if (file.size > 10 * 1024 * 1024) throw new Error('Choose a file up to 10 MB.');
          const bytes = await file.arrayBuffer();
          const probe = new TextDecoder().decode(bytes.slice(0, 2048));
          const prefix = new Uint8Array(bytes, 0, Math.min(2, bytes.byteLength));
          const encoding = prefix[0] === 255 && prefix[1] === 254 ? 'utf-16le'
            : prefix[0] === 254 && prefix[1] === 255 ? 'utf-16be'
            : probe.match(/charset\s*=\s*["']?([a-z0-9_-]+)/i)?.[1] || 'utf-8';
          const source = new TextDecoder(encoding).decode(bytes);
          const preview = await cnlPostJson('/api/html-import', {op:'preview', source});
          line.textContent = [file.name, cnlCount(preview.headingCount, 'heading'), ...preview.headings].join(' · ');
          pending.push({name:file.name, source, report:line});
        } catch (error) { line.textContent = file.name + ' · ' + error.message; }
      }
    } finally { setBusy(false); }
  });
  setBusy(false);
}

function cnlMediaDialog(title) {
  const dialog=document.createElement('dialog');
  dialog.className='cnl-study-editor';
  dialog.setAttribute('aria-label',title);
  const heading=document.createElement('h2');heading.textContent=title;dialog.append(heading);
  cnlStudyButton(dialog,'Close',()=>dialog.close());
  dialog.addEventListener('close',()=>dialog.remove(),{once:true});
  document.body.append(dialog);
  dialog.showModal();
  return dialog;
}

async function cnlOpenMediaBookmarks(){
  const dialog=cnlMediaDialog('Media bookmarks');
  try {
    const response=await fetch('/api/media-bookmarks');
    if(!response.ok)throw new Error('Could not load media bookmarks.');
    const bookmarks=await response.json();
    if(!bookmarks.length)cnlListHint(dialog,'No saved figures. Right-click a reader or Snapshot image to bookmark it.');
    for(const item of bookmarks){
      const card=document.createElement('figure');
      const image=document.createElement('img');
      image.loading='lazy';image.alt=item.caption||'Bookmarked figure';
      image.src='/api/media-bookmark-image?'+new URLSearchParams({id:item.id});
      image.style.cssText='max-width:100%;max-height:55vh;object-fit:contain';
      const label=document.createElement('figcaption');
      label.textContent=[item.source,item.caption].filter(Boolean).join(' · ');
      cnlStudyButton(card,'Remove bookmark',async()=>{
        try{
          await cnlPostJson('/api/media-bookmarks',{op:'remove',id:item.id});
          card.remove();
        }catch(error){cnlToast(error.message);}
      });
      card.prepend(image,label);dialog.append(card);
    }
  }catch(error){cnlListHint(dialog,error.message);}
}

document.addEventListener('contextmenu',event=>{
  const img=event.target.closest?.('#paper .doc-image-wrap img,#aiPosterPage img');
  if(!img?.naturalWidth||!img.naturalHeight)return;
  event.preventDefault();
  const dialog=cnlMediaDialog('Figure');
  const caption=img.closest('figure')?.querySelector('figcaption')?.textContent.trim()||img.alt||'';
  const preview=document.createElement('img');
  preview.src=img.currentSrc||img.src;preview.alt=caption;preview.style.cssText='display:block;max-width:100%;max-height:55vh';
  dialog.append(preview);
  const save=cnlStudyButton(dialog,'Bookmark image',async()=>{
    save.disabled=true;
    try{
      const canvas=document.createElement('canvas');
      const scale=Math.min(1,1800/Math.max(img.naturalWidth,img.naturalHeight));
      canvas.width=Math.max(1,Math.round(img.naturalWidth*scale));
      canvas.height=Math.max(1,Math.round(img.naturalHeight*scale));
      canvas.getContext('2d').drawImage(img,0,0,canvas.width,canvas.height);
      const source=img.closest('#aiPosterPage')?.querySelector('.ai-poster-title')?.textContent.trim()||cnlNoteName();
      await cnlPostJson('/api/media-bookmarks',{op:'save',source,caption,png:canvas.toDataURL('image/png').split(',')[1]});
      dialog.close();cnlToast('Figure bookmarked.');
    }catch(error){cnlToast(error.message||'Could not bookmark this figure.');save.disabled=false;}
  },true);
});
window.cnlDrawerOpen = cnlDrawerOpen;

function cnlSetTab(tab) {
  const next = tab || 'home';
  document.body.dataset.cnlTab = next;
  cnlDrawerOpen(false);
  cnl$$('#cnlTabBar .cnl-tab').forEach(btn => {
    const active = btn.dataset.cnlTab === next;
    btn.classList.toggle('cnl-active', active);
    if (active) btn.setAttribute('aria-current', 'page');
    else btn.removeAttribute('aria-current');
  });
  if (next !== 'flash' && next !== 'quiz') cnlRestoreStudyResult();
  if (next !== 'create') cnl$('#createAiNoteBackdrop')?.classList.remove('show');
  if (next !== 'home' && typeof setAppView === 'function') setAppView('home');
  if (next === 'notes') cnlSetHomeMode(CNL_HOME_DEEP);
  if (next === 'create') {
    cnl$('#createWithAiHomeBtn')?.click();
    const cancel = cnl$('#cancelCreateAiNoteBtn');
    if (cancel && !cancel.dataset.cnlTabBound) {
      cancel.dataset.cnlTabBound = '1';
      cancel.addEventListener('click', () => cnlSetTab('home'));
    }
  }
  if (next === 'flash') cnlPaintFlashPage();
  if (next === 'quiz') cnlPaintQuizPage();
}

function cnlGoHomeCategory(mode) {
  cnlSetTab('home');
  if (typeof setAppView === 'function') setAppView('home');
  cnlSetHomeMode(mode);
  if (mode === CNL_HOME_RAPID) {
    cnlRapidLoading = true;
    cnlRefreshHomePosters(true);
  }
  if (mode === CNL_HOME_PDF) cnlPdfFetch(true);
  if (mode === CNL_HOME_NOTEBOOK) cnlPdfFetch(true);
  if (mode === CNL_HOME_PERFORMANCE) {
    cnlPerformanceRender();
    cnlRefreshPerformance(true);
  }
}

function cnlInstallChrome() {
  if (!cnl$('#cnlMenuBtn')) {
    const menu = document.createElement('button');
    menu.id = 'cnlMenuBtn';
    menu.type = 'button';
    menu.className = 'icon-btn';
    menu.setAttribute('aria-label', 'Open menu');
    menu.addEventListener('click', () => cnlDrawerOpen(true));
    document.body.appendChild(menu);
  }
  const menuBtn = cnl$('#cnlMenuBtn');
  if (menuBtn) {
    menuBtn.classList.add('icon-btn');
    cnlMarkPillIcon(menuBtn, CNL_MENU_ICON, 'Menu', 'Open menu');
    const nav = cnl$('#topLeftNav');
    if (nav && menuBtn.parentElement !== nav) nav.insertBefore(menuBtn, nav.firstChild);
    if (nav && !cnl$('#cnlLibrarySearch')) {
      const search = document.createElement('button');
      search.id = 'cnlLibrarySearch';
      search.type = 'button';
      search.className = 'icon-btn';
      search.setAttribute('aria-label', 'Search library');
      search.title = 'Search library';
      search.textContent = '⌕';
      search.addEventListener('click', cnlOpenLibrarySearch);
      menuBtn.after(search);
    }
  }
  if (cnl$('#cnlTabBar')) return;

  const backdrop = document.createElement('div');
  backdrop.id = 'cnlDrawerBackdrop';
  backdrop.addEventListener('click', event => {
    if (event.target === backdrop) cnlDrawerOpen(false);
  });
  const drawer = document.createElement('div');
  drawer.id = 'cnlDrawer';
  const head = document.createElement('div');
  head.className = 'cnl-drawer-head';
  const close = document.createElement('button');
  close.type = 'button';
  close.setAttribute('aria-label', 'Close menu');
  close.style.width = '40px';
  close.style.border = '0';
  close.style.background = 'transparent';
  close.style.fontSize = '20px';
  close.style.cursor = 'pointer';
  close.innerHTML = cnlPngIcon('close');
  close.addEventListener('click', () => cnlDrawerOpen(false));
  const name = document.createElement('b');
  name.textContent = 'Cortex';
  head.append(close, name);

  function row(icon, label, action) {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'cnl-drawer-row';
    const mark = document.createElement('span');
    mark.innerHTML = cnlPngIcon(({'Home':'home','Notes':'book','Snapshots':'snapshot','Flashcards':'flashcards','PDFs':'pdf','Notebooks':'notebook','Create with AI':'create','Performance':'performance','Flashcard settings':'schedule','Storage':'storage','Import HTML':'storage','AI Settings':'settings'})[label] || 'settings');
    btn.append(mark, document.createTextNode(label));
    btn.addEventListener('click', () => { cnlDrawerOpen(false); action(); });
    return btn;
  }

  drawer.append(
    head,
    row('\u2302', 'Home', () => cnlGoHomeCategory(CNL_HOME_LANDING)),
    row('\ud83d\udcd6', 'Notes', () => cnlSetTab('notes')),
    row('\u26a1', 'Snapshots', () => cnlGoHomeCategory(CNL_HOME_RAPID)),
    row('\u2605', 'Flashcards', () => cnlSetTab('flash')),
    row('', 'PDFs', () => cnlGoHomeCategory(CNL_HOME_PDF)),
    row('', 'Notebooks', () => cnlGoHomeCategory(CNL_HOME_NOTEBOOK)),
    row('\u2728', 'Create with AI', () => cnlSetTab('create')),
    row('\ud83d\udcca', 'Performance', () => cnlGoHomeCategory(CNL_HOME_PERFORMANCE)),
    row('\u23f1', 'Flashcard settings', () => cnlOpenFsrsPanel()),
    row('\ud83d\uddc4', 'Storage', () => cnlOpenStoragePanel()),
    row('\u2605', 'Media bookmarks', cnlOpenMediaBookmarks),
    row('\u2699', 'Appearance', cnlOpenAppearance),
    row('\u2699', 'AI Settings', () => cnl$('#aiSettingsHomeBtn')?.click()),
    row('', 'Import HTML', cnlOpenHtmlImport)
  );
  backdrop.appendChild(drawer);
  document.body.appendChild(backdrop);

  const tabs = document.createElement('nav');
  tabs.id = 'cnlTabBar';
  [
    ['home', '\u2302', 'Home'],
    ['notes', '\ud83d\udcd6', 'Notes'],
    ['create', '\u2728', 'Create with AI'],
    ['quiz', '\u2753', 'Qbank']
  ].forEach(item => {
    const btn = document.createElement('button');
    btn.type = 'button';
    btn.className = 'cnl-tab' + (item[0] === 'home' ? ' cnl-active' : '');
    btn.dataset.cnlTab = item[0];
    const icon = document.createElement('span');
    icon.className = 'cnl-tab-icon';
    icon.innerHTML = cnlPngIcon(({home:'home',notes:'book',create:'create',quiz:'quiz'})[item[0]]);
    const label = document.createElement('span');
    label.textContent = item[2];
    btn.append(icon, label);
    if (item[0] === 'home') btn.setAttribute('aria-current', 'page');
    btn.addEventListener('click', () => {
      if (item[0] === 'home') cnlGoHomeCategory(CNL_HOME_LANDING);
      else cnlSetTab(item[0]);
    });
    tabs.appendChild(btn);
  });
  document.body.appendChild(tabs);

  function page(id, title, blurb) {
    const wrap = document.createElement('section');
    wrap.id = id;
    wrap.className = 'cnl-tab-page';
    const heading = document.createElement('h2');
    heading.textContent = title;
    const note = document.createElement('p');
    note.className = 'cnl-tab-blurb';
    note.textContent = blurb;
    const setup = document.createElement('div');
    setup.className = 'cnl-study-setup';
    const list = document.createElement('div');
    list.className = 'cnl-tab-list';
    wrap.append(heading, note, setup, list);
    document.body.appendChild(wrap);
    return wrap;
  }

  const create = page(
    'cnlCreatePage',
    'Create with AI',
    'Type a topic. The note is generated as a DOCX and opens in the reader; save it into My Notes from the top bar.'
  );
  const createHost = document.createElement('div');
  createHost.id = 'cnlCreateHost';
  create.appendChild(createHost);

  page(
    'cnlFlashPage',
    'Flashcards',
    'Subjects, then chapters, then the Heading 1s inside one - the way Deep Dive lists them. Open a heading to review its cards or to make them.'
  );
  page(
    'cnlQuizPage',
    'Qbank',
    'Subjects, then chapters, then the Heading 1s inside one - the way Deep Dive lists them. Open a heading to take its quiz or to write one.'
  );

  document.addEventListener('keydown', event => {
    if (event.key === 'Escape' && cnl$('#cnlDrawerBackdrop')?.classList.contains('show')) {
      cnlDrawerOpen(false);
    }
  }, true);

  document.body.dataset.cnlTab = 'home';
  document.body.dataset.cnlHome = CNL_HOME_LANDING;
}

// Shared Master-style numbered heading rows for the four library browsers.
function cnlLibraryNumberRow(row, number, label) {
  row.classList.add('cnl-library-heading-row');
  let badge = row.querySelector(':scope > .cnl-library-number');
  if (!badge) { badge = document.createElement('span'); badge.className = 'cnl-library-number'; row.prepend(badge); }
  badge.textContent = String(number);
  if (label) label.textContent = label.textContent.replace(/^\s*\d+[. _-]+/, '');
  return row;
}

function cnlSortNumberedChapters(records) {
  return records.slice().sort((a,b) => {
    const name = row => row.displayName || row.fileName || '';
    const difference = cnlStudyOrdinal(name(a)) - cnlStudyOrdinal(name(b));
    return difference || (a.sortOrder ?? Number.MAX_SAFE_INTEGER) - (b.sortOrder ?? Number.MAX_SAFE_INTEGER)
      || name(a).localeCompare(name(b),undefined,{numeric:true});
  });
}

function cnlInstallDeepHeadingNavigation() {
  const grid = document.querySelector('#chapterGrid');
  if (!grid || grid.cnlHeadingNavigation) return;
  grid.cnlHeadingNavigation = true;
  const originalDocsForSubject = docsForSubject;
  docsForSubject = subject => cnlSortNumberedChapters(originalDocsForSubject(subject));
  let selected = null, revision = 0;
  function paintChapters() {
    grid.querySelectorAll(':scope > .chapter-card').forEach((card,index) => {
      const name = card.querySelector('.chapter-name');
      const ordinal = typeof cnlStudyOrdinal === 'function' ? cnlStudyOrdinal(name?.textContent) : index + 1;
      cnlLibraryNumberRow(card, ordinal < Number.MAX_SAFE_INTEGER ? ordinal : index + 1, name);
      if (name) name.textContent = name.textContent.replace(/^\s*[IVXLCDM]+[. _-]+/i, '');
    });
  }
  function paintHeadings() {
    if (!selected) return;
    const {doc, heads, subject} = selected;
    document.querySelector('#subjectTitle').textContent = doc.displayName || stripDocxExtension(doc.fileName);
    document.querySelector('#subjectMeta').textContent = subject;
    const breadcrumb = document.querySelector('#breadcrumb');
    if (breadcrumb) breadcrumb.textContent = subject + ' / ' + (doc.displayName || stripDocxExtension(doc.fileName));
    grid.replaceChildren();grid.classList.add('cnl-library-heading-list');
    if (!heads.length) {
      const row = cnlStudyRow('Open chapter', 'This chapter has no Heading 1 sections.', () => open(null));
      // Keep chapters without headings usable.
      grid.append(row);
      return;
    }
    heads.forEach((head,index) => {
      const row = cnlStudyRow(head.text, '', () => open(head.index));
      cnlLibraryNumberRow(row,index + 1,row.querySelector('b'));
      grid.append(row);
    });
    function open(index) {
      currentSubject = subject; currentReaderDocKey = doc.storageKey;
      Promise.resolve(doc._pending ? openPendingDocument(doc.pendingKey,index,1) : openStoredDocument(doc.storageKey,index,1)).then(() => {
        setAppView('reader');renderReaderSidebar(getCurrentReaderDocument() || doc);
      }).catch(error => cnlToast(error.message || 'Could not open heading.'));
    }
  }
  const original = openSubjectScreen;
  openSubjectScreen = function(subject) {
    const result = original.apply(this,arguments);
    if (selected && selected.subject === subject) paintHeadings();
    else { selected = null;grid.classList.remove('cnl-library-heading-list');paintChapters(); }
    return result;
  };
  grid.addEventListener('click',async event => {
    if (selected || event.target.closest('.card-action')) return;
    const card = event.target.closest('.chapter-card');
    if (!card || card.parentElement !== grid) return;
    const index = Array.from(grid.children).indexOf(card);
    const doc = docsForSubject(currentSubject)[index];
    if (!doc) return;
    event.preventDefault();event.stopImmediatePropagation();
    const ticket = ++revision, subject = currentSubject;
    const wait = cnlWaitDialog('Opening chapter','Loading heading navigation.');
    try {
      const blob = doc.serverPath ? await fetchServerDoc(doc)
        : doc.fileHandle ? await doc.fileHandle.getFile() : (doc.blob || doc.file);
      if (!(blob instanceof Blob)) throw Error('The chapter file is not available.');
      const proto = new DocxPrototype(blob);await proto.init();
      const root = await proto.render();
      const heads = extractHeadingOutline(root).filter(head => Number(head.level) === 1);
      if (ticket !== revision || currentSubject !== subject || appView !== 'subject') return;
      selected = {doc, heads, subject};paintHeadings();
    } catch(error) { cnlToast(error.message || 'Could not load chapter headings.'); }
    finally { wait.close(); }
  },true);
  document.querySelector('#headerBackBtn')?.addEventListener('click',event => {
    if (appView !== 'subject' || !selected) return;
    event.preventDefault();event.stopImmediatePropagation();
    const subject = selected.subject;selected = null;++revision;
    openSubjectScreen(subject);
  },true);
  document.querySelector('#headerHomeBtn')?.addEventListener('click',() => { selected = null;++revision; },true);
}

function cnlStudyRow(title, detail, onClick) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.className = 'cnl-study-row';
  const text = document.createElement('div');
  const name = document.createElement('b');
  name.textContent = title;
  const sub = document.createElement('small');
  sub.textContent = detail;
  text.append(name, sub);
  btn.appendChild(text);
  btn.addEventListener('click', onClick);
  return btn;
}

function cnlMountStudyResult(host) {
  const area = cnl$('#aiResultArea');
  if (!area || !host) return;
  if (!cnlStudyResultHome) {
    cnlStudyResultHome = { parent: area.parentNode, next: area.nextSibling };
  }
  host.appendChild(area);
  area.classList.remove('ai-mode-hidden');
}

function cnlRestoreStudyResult() {
  const area = cnl$('#aiResultArea');
  if (!area || !cnlStudyResultHome || !cnlStudyResultHome.parent) return;
  if (cnlStudyResultHome.next?.parentNode === cnlStudyResultHome.parent) {
    cnlStudyResultHome.parent.insertBefore(area, cnlStudyResultHome.next);
  } else {
    cnlStudyResultHome.parent.appendChild(area);
  }
}

function cnlStudyMountFor(pageId) {
  const page = cnl$('#' + pageId);
  if (!page) return null;
  let mount = page.querySelector('.cnl-study-mount');
  if (!mount) {
    mount = document.createElement('div');
    mount.className = 'cnl-study-mount';
    page.appendChild(mount);
  }
  return mount;
}

async function cnlFetchStudyPack(kind) {
  try {
    const res = await fetch('/api/study-pack?kind=' + encodeURIComponent(kind), { cache: 'no-store' });
    if (res.status === 404) return kind === 'flashcards' ? { decks: [] } : { quizzes: [] };
    if (!res.ok) return null;
    return await res.json();
  } catch (_) {
    return null;
  }
}

function cnlListHint(list, text) {
  list.textContent = '';
  const empty = document.createElement('div');
  empty.className = 'cnl-study-empty';
  empty.textContent = text;
  list.appendChild(empty);
}

function cnlPageDecksByFolder() {
  const fromPage = cnlPageFlashDecks();
  const by = {};
  fromPage.forEach(entry => {
    const folder = String(entry.folderName || 'Unfiled');
    const cards = (entry.data && entry.data.cards) || [];
    if (!cards.length) return;
    if (!by[folder]) by[folder] = { folder, decks: 0, cards: 0, entries: [] };
    by[folder].decks += 1;
    by[folder].cards += cards.length;
    by[folder].entries.push(entry);
  });
  return by;
}

async function cnlFlashDecksByFolder() {
  const pack = await cnlFetchStudyPack('flashcards');
  const by = cnlPageDecksByFolder();
  ((pack && pack.decks) || []).forEach(entry => {
    const cards = (entry.data && entry.data.cards) || [];
    if (!cards.length) return;
    const folder = String(entry.folderName || 'Unfiled');
    if (!by[folder]) by[folder] = { folder, decks: 0, cards: 0, entries: [] };
    const key = String(entry.key || '');
    const local = key && by[folder].entries.find(row => String(row.key || '') === key);
    if (local) {
      local.chapterOrder = entry.chapterOrder;
      local.topicOrder = entry.topicOrder;
      return;
    }
    by[folder].decks += 1;
    by[folder].cards += cards.length;
    by[folder].entries.push(entry);
  });
  return by;
}

function cnlOpenFlashDeck(entry) {
  const cards = (entry && entry.data && entry.data.cards) || [];
  if (!cards.length || typeof window.aiRenderFlashcards !== 'function') {
    cnlToast('Could not open those flashcards.');
    return;
  }
  const mount = cnlStudyMountFor('cnlFlashPage');
  cnlMountStudyResult(mount);
  window.aiSetInterfaceMode?.('flashcards');
  window.aiRenderFlashcards(
    entry.data,
    {
      preserve: false,
      libraryEntry: entry,
      descriptor: {
        scopeKey: String(entry.scope?.scopeKey || entry.scopeKey || entry.key || 'deck'),
        scopeLabel: String(entry.scopeLabel || entry.documentName || 'Flashcards')
      }
    }
  );
  window.cnlSetLibraryFlashSession?.(entry);
}

function cnlOpenSavedQuiz(row) {
  if (!row || !Array.isArray(row.questions) || !row.questions.length) return;
  if (typeof window.aiRenderQuiz !== 'function') {
    cnlToast('Could not open that quiz.');
    return;
  }
  const mount = cnlStudyMountFor('cnlQuizPage');
  cnlMountStudyResult(mount);
  window.aiSetInterfaceMode?.('quiz');
  window.aiRenderQuiz(row);
}

function cnlInstallHome() {
  if (cnlHomeInstalled) return;
  cnlInstallHomeLanding();
  cnlInstallFsrsPanel();
  cnlInstallStoragePanel();
  cnlInstallRapidRevision();
  cnlInstallPdfShelf();
  cnlInstallNotebookShelf();
  cnlInstallPerformance();
  cnlInstallCredit();
  cnlInstallChrome();
  if (!cnl$('#cnlHomeBack') || !cnl$('#cnlHomeDeepDive') || !cnl$('#cnlHomeRapidRevision')) return;
  if (!cnl$('#cnlPerformance')) return;
  if (!cnl$('#cnlHomePdfs') || !cnl$('#cnlPdfShelf')) return;
  if (!cnl$('#cnlHomeNotebooks') || !cnl$('#cnlNotebookShelf')) return;
  cnlHomeInstalled = true;

  cnl$('#cnlHomeBack').addEventListener('click', () => {
    cnlSetTab('home');
    cnlSetHomeMode(CNL_HOME_LANDING);
  });
  cnl$('#cnlHomeDeepDive').addEventListener('click', async () => {
    cnlSetTab('notes');
    let empty = true;
    try { empty = !pendingDocuments.length; } catch (_) {}
    if (empty && typeof loadServerLibrary === 'function') {
      try { await loadServerLibrary(); } catch (_) {}
      cnlSetHomeMode(CNL_HOME_DEEP);
    } else if (typeof renderHomeScreen === 'function') {
      renderHomeScreen();
    }
  });
  cnl$('#cnlHomeRapidRevision').addEventListener('click', () => {
    cnlRapidLoading = true;
    cnlSetHomeMode(CNL_HOME_RAPID);
    cnlRefreshHomePosters(true);
  });
  cnl$('#cnlHomePdfs').addEventListener('click', () => {
    cnlSetHomeMode(CNL_HOME_PDF);
    cnlPdfFetch(true);
  });
  cnl$('#cnlHomeNotebooks').addEventListener('click', () => {
    cnlSetHomeMode(CNL_HOME_NOTEBOOK);
    cnlPdfFetch(true);
  });
  cnl$('#cnlRapidBack').addEventListener('click', cnlRapidBack);
  cnl$('#cnlRapidRefresh').addEventListener('click', () => cnlRefreshLibrary());
  cnl$('#cnlPerfRefresh').addEventListener('click', () => cnlRefreshPerformance(true));
  cnlInstallLibraryRefresh();

  cnlSetHomeMode(CNL_HOME_LANDING);
  cnlInstallNoteWait();
  cnlRefreshHomePosters(true);
  try { cnlPaintH1Coverage(true); } catch (_) {}
}

function cnlInstallLibraryRefresh() {
  if (cnl$('#cnlLibraryRefresh')) return;
  const btn = document.createElement('button');
  btn.id = 'cnlLibraryRefresh';
  btn.type = 'button';
  btn.className = 'icon-btn';
  btn.textContent = '\u27f3';
  btn.title = 'Refresh library';
  btn.setAttribute('aria-label', 'Refresh library');
  btn.addEventListener('click', () => cnlRefreshLibrary());
  const actions = cnl$('.reader-header-actions');
  if (actions) actions.appendChild(btn);
  else cnl$('.app-header')?.appendChild(btn);
}

async function cnlRefreshLibrary() {
  if (window.cnlLibraryRefreshing) return;
  window.cnlLibraryRefreshing = true;
  const buttons = cnl$$('#cnlLibraryRefresh, #cnlPdfRefresh, #cnlNbRefresh, #cnlRapidRefresh');
  buttons.forEach(btn => {
    btn.disabled = true;
    btn.classList.add('cnl-busy');
  });
  const home = cnl$('#homeScreen');
  const mode = home && home.dataset.cnlHome;
  try {
    const res = await fetch('/api/refresh', { cache: 'no-store' });
    if (!res.ok) throw new Error('Could not refresh the library.');
    const data = await res.json().catch(() => ({}));
    if (typeof loadServerLibrary === 'function') {
      await loadServerLibrary();
      if (mode && mode !== CNL_HOME_LANDING) cnlSetHomeMode(mode);
    }
    await cnlPdfFetch(true);
    try { await cnlPaintH1Coverage(true); } catch (_) {}
    try { await cnlRefreshHomePosters(true); } catch (_) {}
    const notes = Number(data.notes) || 0;
    const pdfs = Number(data.pdfs) || 0;
    const notebooks = Number(data.notebooks) || 0;
    cnlToast('Updated \u00b7 ' + notes + ' notes \u00b7 ' + pdfs + ' PDFs \u00b7 '
      + notebooks + ' notebooks');
  } catch (err) {
    cnlToast((err && err.message) || 'Could not refresh the library.');
  } finally {
    window.cnlLibraryRefreshing = false;
    buttons.forEach(btn => {
      btn.disabled = false;
      btn.classList.remove('cnl-busy');
    });
  }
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
    body.appendChild(cnlEmptyPanel(
      cnlRapidLoading ? 'Loading snapshots…' : 'No saved snapshots yet.',
      cnlRapidLoading
        ? 'Loading saved snapshots.'
        : 'Create a snapshot in any note and its subject folder appears here.'
    ));
    return;
  }

  const grid = document.createElement('div');
  grid.className = 'subject-grid';
  groups.forEach(group => {
    // The app's own subject cards, so Snapshots reads as the same library and not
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
    count.textContent = `${cnlCount(group.posters, 'snapshot')} in ${cnlCount(group.documents.length, 'chapter')}`;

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
    eyebrow.textContent = (chapter.chapterOrder && chapter.chapterOrder<1000000 ? 'Chapter '+chapter.chapterOrder+' · ' : '') + cnlCount(chapter.posters.length, 'snapshot');

    const name = document.createElement('div');
    name.className = 'chapter-name';
    name.textContent = chapter.displayName.replace(/^\s*(?:\d+|[IVXLCDM]+)[. _-]+/i,'');

    const meta = document.createElement('div');
    meta.className = 'chapter-meta';
    const saved = cnlLatestSave(chapter.posters);
    meta.textContent = saved ? `Last saved ${cnlDayOf(saved)}` : 'Saved date not recorded';

    card.append(eyebrow, name, meta);
    cnlLibraryNumberRow(card,chapter.chapterOrder && chapter.chapterOrder < 1000000 ? chapter.chapterOrder : group.documents.indexOf(chapter) + 1,name);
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
  chapter.posters.forEach((ref,index) => {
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
    name.textContent = (ref.topicOrder ? String(ref.topicOrder).padStart(2,'0')+'. ' : '') + (ref.title || ref.scopeLabel || 'Snapshot');

    const meta = document.createElement('span');
    meta.className = 'cnl-rapid-item-meta';
    const bits = [];
    if (ref.headingIndex == null) bits.push('Whole document');
    if (ref.savedAt) bits.push(`Saved ${cnlDayOf(ref.savedAt)}`);
    if (ref.provider) bits.push(String(ref.provider));
    meta.textContent = bits.join(' \u00b7 ');

    row.append(name, meta);
    cnlLibraryNumberRow(row,ref.topicOrder || index + 1,name);
    row.addEventListener('click', () => cnlRapidOpen(ref));

    const actions = document.createElement('div');
    actions.className = 'cnl-rapid-actions';

    const rename = document.createElement('button');
    rename.type = 'button';
    rename.className = 'card-action cnl-poster-rename';
    rename.title = 'Rename snapshot';
    rename.textContent = '\u270e';
    rename.addEventListener('click', () => cnlPosterRename(ref, name));

    const remove = document.createElement('button');
    remove.type = 'button';
    remove.className = 'card-action danger cnl-poster-delete';
    remove.title = 'Delete snapshot';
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
   change; and Snapshots is the only place that lists posters one by one, so
   it is the only place with a row to hang the controls on. */

async function cnlPosterRename(ref, label) {
  const current = ref.title || ref.scopeLabel || 'Snapshot';
  const next = prompt(
    'Rename this snapshot\n\nOnly the name it is listed under changes. '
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
  const name = ref.title || ref.scopeLabel || 'Snapshot';
  const ok = confirm('Move the snapshot \u201c' + name + '\u201d to the trash folder?\n\n'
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
  // Snapshots category opens the saved sheet itself. The note stays closed so
  // back from the snapshot returns to this list, not the reader.
  const wait = cnlWaitDialog(
    'Opening snapshot',
    'Loading “' + (ref.title || ref.scopeLabel || 'snapshot') + '”.'
  );
  try {
    const url = '/api/poster?doc=' + encodeURIComponent(ref.doc || '')
      + '&documentKey=' + encodeURIComponent(ref.documentKey || '')
      + '&scope=' + encodeURIComponent(ref.scopeKey || '');
    const res = await fetch(url, { cache: 'no-store' });
    const saved = await res.json().catch(() => null);
    const data = saved && (saved.data || (saved.payload && saved.payload.data));
    if (!data) {
      cnlToast('That saved snapshot could not be loaded.');
      return;
    }
    const opened = window.cnlOpenSavedPosterData?.(data, {
      scopeKey: ref.scopeKey,
      scopeValue: ref.scopeValue,
      scopeLabel: ref.scopeLabel || ref.title,
      headingIndex: ref.headingIndex,
      documentKey: ref.documentKey,
      docName: ref.displayName || ref.title,
      saved: true,
      savedAt: ref.savedAt,
      provider: ref.provider
    });
    if (!opened) cnlToast('That saved snapshot could not be loaded.');
  } catch (err) {
    cnlFail(err);
  } finally {
    wait.close();
  }
}

async function cnlRefreshHomePosters(force) {
  // Home is rendered at launch and again on every visit, and the listing reads a
  // file per poster on the server, so back-to-back renders share one request.
  const now = Date.now();
  if (!force && now - cnlHomeFetchedAt < 1500) return;
  cnlHomeFetchedAt = now;
  const onRapid = cnl$('#homeScreen')?.dataset.cnlHome === CNL_HOME_RAPID;
  cnlRapidLoading = true;
  if (onRapid) cnlRapidRender();
  const haveSubjects = (cnlHomePosters.subjects || []).length > 0;
  const wait = force && onRapid && !haveSubjects
    ? cnlWaitDialog('Loading snapshots', 'Loading your saved library.')
    : null;

  let data = null;
  try {
    const res = await fetch('/api/posters', { cache: 'no-store' });
    if (res.ok) data = await res.json();
  } catch (_) { data = null; }
  cnlRapidLoading = false;
  wait?.close();

  // A failed request leaves the last good listing alone. An empty Snapshots would
  // read as "your posters are gone", which is not what happened.
  if (!data) return;
  if (onRapid && !cnlSnapFollowUp) {
    cnlSnapFollowUp = true;
    setTimeout(() => { cnlRefreshHomePosters(true); }, 2500);
  }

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
    try { cnlPaintH1Coverage(false); } catch (_) {}
    try {
      cnlCloseLibraryWait();
    } catch (_) {}
    return result;
  };
  wrapped.cnlWrapsHome = true;
  renderHomeScreen = wrapped;
}

/* ---------- stylus: ink drawn over a note ----------

   Ten tools in three families and an eraser, the same set and the same colours the
   phone draws with. What separates the families is not the colour but which of two
   canvases the stroke lands on: a wash highlighter paints behind the glyphs so the
   text stays crisp on top of it, while an underliner and a pen paint over them. A
   stroke carries both flags rather than a family name, because the pair is what the
   two layers are sorted by and it is what the stored record already holds.

   Coordinates are the page's own, measured from the top-left of #paper and never
   from the screen, so a stroke stays on the word it was drawn under while the page
   is scrolled. The page's width at the time of drawing is stored beside them: type
   size and window width both reflow the note, and a stroke drawn at one width is
   scaled to whatever the width is now when it is read back. Without that the ink
   would drift off its words the first time the reader changed its type.

   A stylus always draws when a tool is up. A finger never does - it is left to
   scroll the page, which is also what rejects a resting palm - and a mouse draws,
   because a desktop without a pen would otherwise have no way in. */

const CNL_INK_TOOLS = {
  'pen-fine': { color: '#555879', width: 2, hl: false, wash: false, label: 'Fine' },
  'pen-medium': { color: '#6F826A', width: 2, hl: false, wash: false, label: 'Medium' },
  'pen-bold': { color: '#AF3E3E', width: 2, hl: false, wash: false, label: 'Bold' },
  'highlight-rose': { color: '#FFEAEA', width: 14, hl: true, wash: true, label: 'Rose' },
  'highlight-lemon': { color: '#FFF9BD', width: 14, hl: true, wash: true, label: 'Lemon' },
  'highlight-peach': { color: '#CCFBFA', width: 14, hl: true, wash: true, label: 'Mint' },
  'underline-rose': { color: '#E89090', width: 2, hl: true, wash: false, label: 'Rose' },
  'underline-lemon': { color: '#D4C04A', width: 2, hl: true, wash: false, label: 'Lemon' },
  'underline-peach': { color: '#B1E5E6', width: 2, hl: true, wash: false, label: 'Mint' },
  eraser: { color: '#667395', width: 22, hl: false, wash: false, eraser: true, label: 'Eraser' }
};

const CNL_INK_FAMILIES = [
  { key: 'pen', label: 'Pen', tools: ['pen-fine', 'pen-medium', 'pen-bold'] },
  { key: 'highlight', label: 'Highlighter', tools: ['highlight-rose', 'highlight-lemon', 'highlight-peach'] },
  { key: 'underline', label: 'Underliner', tools: ['underline-rose', 'underline-lemon', 'underline-peach'] }
];

/* One ladder per family, middle rung the baked-in default. A tip is a width in CSS
   points, so the same number means the same thickness whatever the note's type is
   set to. */
const CNL_INK_LADDERS = {
  pen: [1, 1.5, 2, 3, 4],
  highlight: [8, 11, 14, 18, 22],
  underline: [1, 1.5, 2, 3, 4]
};

const CNL_INK_TIP_KEY = 'cnlInkTipsV1';
const CNL_INK_TOOL_KEY = 'cnlInkLastToolV1';

// Undo is bounded because every entry holds the stroke it removed. A revision pass
// over one chapter is tens of strokes; this is far past it and still cheap.
const CNL_INK_MAX_UNDO = 200;

// Drop samples that did not actually move. This is not smoothing: it only skips
// duplicates the coalesced pointer list repeats. The stroke is the points.
const CNL_INK_MIN_STEP = 0.25;

const cnlInkState = {
  doc: null, host: null, wash: null, pen: null,
  strokes: [], undone: [], live: null,
  tool: null, shown: true, width: 0, height: 0,
  // The page width the stroke coordinates in memory are expressed in. Kept beside
  // them rather than folded into them, so moving the ink onto a reflowed page is
  // one multiplication from a known base instead of a chain of deltas that drifts.
  baseWidth: 0,
  // Window of the long note the two canvases currently back. PDF pages and
  // notebook sheets keep these equal to the full surface. A chapter used to
  // back the whole scrollHeight, which is what made inked notes hitch.
  sliceTop: 0, sliceW: 0, sliceH: 0,
  saveTimer: null, loadToken: 0, dirty: false, observer: null, sizeTimer: null,
  paintFrame: 0, ptr: null, scrollFn: null, scrollFrame: 0
};

function cnlInkFamilyOf(id) {
  const found = CNL_INK_FAMILIES.find(f => f.tools.indexOf(id) >= 0);
  return found ? found.key : null;
}

function cnlInkTips() {
  let raw = {};
  try { raw = JSON.parse(localStorage.getItem(CNL_INK_TIP_KEY) || '{}'); } catch (_) { raw = {}; }
  const out = {};
  Object.keys(CNL_INK_LADDERS).forEach(family => {
    const ladder = CNL_INK_LADDERS[family];
    const wanted = Number(raw[family]);
    // Off the ladder falls back to its middle rung rather than being nudged onto the
    // nearest one, for the reason the reader's scales do: a width nothing offered is
    // a record written by hand, not a size anybody picked.
    out[family] = ladder.indexOf(wanted) >= 0 ? wanted : ladder[(ladder.length - 1) / 2 | 0];
  });
  return out;
}

function cnlInkSetTip(family, value) {
  const tips = cnlInkTips();
  tips[family] = value;
  try { localStorage.setItem(CNL_INK_TIP_KEY, JSON.stringify(tips)); } catch (_) {}
}

function cnlInkLastTool() {
  try {
    const id = localStorage.getItem(CNL_INK_TOOL_KEY);
    if (id && CNL_INK_TOOLS[id]) return id;
  } catch (_) {}
  return 'pen-medium';
}

function cnlInkRememberTool(id) {
  if (!id || !CNL_INK_TOOLS[id]) return;
  try { localStorage.setItem(CNL_INK_TOOL_KEY, id); } catch (_) {}
}

function cnlInkWidthFor(id) {
  const tool = CNL_INK_TOOLS[id];
  if (!tool) return 2;
  const family = cnlInkFamilyOf(id);
  return family ? cnlInkTips()[family] : tool.width;
}

/* A stored tip is CSS pt, the same unit Master keeps on a stroke. Canvas space
   is CSS pixels, and 1pt is 96/72 px at the CSS reference DPI - which is also
   the first half of Master's strokeWidthPx before density. Density itself is
   the canvas backing ratio, so drawing `w` as pixels made a 1.5pt nib two
   device pixels on a 150% display and the stroke looked stepped. */
function cnlInkTipPx(width) {
  return Math.max(0.2, Number(width) * (96 / 72));
}

function cnlInkCursorRing(color) {
  const hex = String(color || '').replace('#', '');
  if (hex.length < 6) return '#292664';
  const r = parseInt(hex.slice(0, 2), 16);
  const g = parseInt(hex.slice(2, 4), 16);
  const b = parseInt(hex.slice(4, 6), 16);
  if ([r, g, b].some(n => Number.isNaN(n))) return '#292664';
  return (r * 299 + g * 587 + b * 114) / 1000 > 170 ? '#555879' : 'rgba(255,255,255,.85)';
}

/* A CSS cursor whose nib is the live colour and thickness, hotspot on the
   centre so the mark lands under the dot rather than beside a crosshair.
   Windows scales any cursor smaller than 32px up to 32px, which used to make
   a Fine nib look several times thicker than the stroke it draws. The circle
   is therefore painted at true tip size inside a 32px (or larger) sheet. */
function cnlInkCursor() {
  const id = cnlInkState.tool;
  const tool = id && CNL_INK_TOOLS[id];
  if (!tool) return '';
  const zoom = cnlInkState.host ? cnlCssZoom(cnlInkState.host) : 1;
  const diameter = Math.max(2, Math.min(48, cnlInkTipPx(cnlInkWidthFor(id)) * zoom));
  const ring = diameter < 6 ? 0.5 : 1;
  const size = Math.max(32, Math.ceil(diameter + ring * 2 + 2));
  const mid = size / 2;
  const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="' + size
    + '" height="' + size + '" viewBox="0 0 ' + size + ' ' + size + '">'
    + '<circle cx="' + mid + '" cy="' + mid + '" r="' + (diameter / 2)
    + '" fill="' + tool.color + '" stroke="' + cnlInkCursorRing(tool.color)
    + '" stroke-width="' + ring + '"/></svg>';
  const hot = Math.round(mid);
  return 'url("data:image/svg+xml,' + encodeURIComponent(svg) + '") '
    + hot + ' ' + hot + ', crosshair';
}

function cnlInkSyncCursor() {
  const css = cnlInkState.tool ? cnlInkCursor() : '';
  cnl$$('.cnl-ink-pen').forEach(layer => {
    layer.style.cursor = layer.classList.contains('cnl-ink-live') ? css : '';
  });
  if (cnlInkState.host) cnlInkState.host.style.cursor = css;
}

/* The surface the ink is being drawn on, and what it is filed under.

   Normally the open note, and the two are read off the reader. A notebook page sets
   this instead: it is a sheet of paper with nothing rendered on it, but it is the
   same two canvases over the same host, saved through the same route, so pointing
   the controller at a different element is the whole of what it needs rather than a
   second drawing stack that would have to be kept agreeing with this one.

   One surface at a time is deliberate. The controller holds one stroke list, so a
   notebook shows one page at a time and turning the page saves and reloads - which
   is also how the thing it is imitating works. */
let cnlInkOverride = null;

function cnlInkSetOverride(element, doc, scope) {
  // Whatever is unsaved belongs to the surface being left, not the one arriving.
  cnlInkSave();
  cnlInkOverride = element && doc
    ? { el: element, doc: String(doc), scope: scope || 'note' }
    : null;
  cnlInkState.doc = null;
}

function cnlInkFileScope() {
  return (cnlInkOverride && cnlInkOverride.scope) || 'note';
}

function cnlInkSurface() {
  if (cnlInkOverride) {
    return cnlInkOverride.el && cnlInkOverride.el.isConnected ? cnlInkOverride.el : null;
  }
  return cnl$('#paper');
}

/* The surface the user can actually see. Notes work because the bound canvas is
   the one on #paper. A snapshot, notebook or PDF was leaving that notes canvas
   armed, so the overlay in front ate the clicks and nothing drew. */
function cnlInkWantedSurface() {
  const backdrop = cnl$('#aiPosterBackdrop');
  if (backdrop && backdrop.classList.contains('show')) {
    const page = cnl$('#aiPosterPage');
    if (page) {
      return { el: page, doc: cnlPosterInkKey() || 'snapshot', scope: 'poster' };
    }
  }
  const home = cnl$('#homeScreen');
  const mode = home && home.dataset.cnlHome;
  if (mode === 'notebook' && cnlNbState && cnlNbState.open) {
    const sheet = cnl$('#cnlNbSheet');
    if (sheet) {
      return {
        el: sheet,
        doc: cnlNbInkDoc(cnlNbState.open, cnlNbState.page),
        scope: 'note'
      };
    }
  }
  if (mode === 'pdf' && cnlPdfState && cnlPdfState.doc && cnlPdfState.slots && cnlPdfState.slots.length) {
    const current = (cnlInkState.host && cnlInkState.host.classList
      && cnlInkState.host.classList.contains('cnl-pdf-page')
      && cnlInkState.host.isConnected) ? cnlInkState.host : null;
    const slot = current || cnlPdfState.slots[cnlPdfVisiblePage()] || cnlPdfState.slots[0];
    if (slot) return { el: slot, doc: cnlPdfInkDoc(slot), scope: 'note' };
  }
  const paper = cnl$('#paper');
  return paper ? { el: paper, doc: null, scope: 'note' } : null;
}

function cnlInkSyncLive() {
  cnl$$('.cnl-ink-pen').forEach(layer => {
    layer.classList.toggle('cnl-ink-live', !!cnlInkState.tool && layer === cnlInkState.pen);
  });
  cnlInkSyncCursor();
}

function cnlInkEnsureSurface() {
  const want = cnlInkWantedSurface();
  if (!want || !want.el) return;
  const onPaper = want.el.id === 'paper';
  if (onPaper) {
    if (cnlInkOverride) cnlInkSetOverride(null, null);
  } else if (!(cnlInkOverride && cnlInkOverride.el === want.el && cnlInkOverride.doc === want.doc)) {
    if (!want.doc) return;
    cnlInkSetOverride(want.el, want.doc, want.scope);
  }
  if (cnlInkState.host === want.el && cnlInkState.pen && cnlInkState.pen.isConnected) {
    cnlInkSyncLive();
    return;
  }
  cnlInkOnSurface();
  cnlInkSyncLive();
}

function cnlInkDoc() {
  if (cnlInkOverride) return cnlInkOverride.doc;

  // The same record the layout and snapshot routes resolve against, so a note's ink
  // is filed under the path the rest of its study data already uses.
  let record = null;
  try {
    record = (typeof getCurrentReaderDocument === 'function') ? getCurrentReaderDocument() : null;
  } catch (_) { record = null; }
  if (record && record.serverRelativePath) return String(record.serverRelativePath);

  /* That record is keyed on currentReaderDocKey, which several ways into the reader
     leave unset - the note renders, the key does not follow it, and the lookup comes
     back null with a note plainly on screen. Ink then had nowhere to be filed and
     every stroke was dropped on the way to disk, silently, because a save with no
     document to save against returns rather than complains.

     readerDocLabel is written by renderDocumentBlob itself, so it is set whenever
     something has actually been rendered, whichever route rendered it. It holds
     display text rather than a path, so the path comes from matching it against the
     library the app already has in memory. */
  let label = null;
  try {
    label = (typeof readerDocLabel !== 'undefined') ? readerDocLabel : null;
  } catch (_) { label = null; }
  if (!label || !label.name) return null;

  let docs = [];
  try {
    docs = (typeof allCurrentDocuments === 'function') ? allCurrentDocuments() : [];
  } catch (_) { docs = []; }

  const wanted = String(label.name).trim().toLowerCase();
  const folder = label.folder ? String(label.folder).trim().toLowerCase() : null;
  const named = docs.filter(d => {
    if (!d || !d.serverRelativePath) return false;
    const name = String(d.displayName || d.fileName || '')
      .replace(/\.docx$/i, '').trim().toLowerCase();
    return name === wanted;
  });

  // Two notes of the same name in different subjects are two notes. Where the folder
  // tells them apart, use it; where it does not, file nothing rather than file the
  // marks against the wrong note.
  if (named.length === 1) return String(named[0].serverRelativePath);
  const inFolder = named.filter(
    d => String(d.folderName || '').trim().toLowerCase() === folder);
  return inFolder.length === 1 ? String(inFolder[0].serverRelativePath) : null;
}

/* =========================================================================
   Slides: a teaching deck made from a note, drawn in the snapshot's language
   =========================================================================

   The same material a snapshot is built from, laid out as cards instead of a
   sheet. Nothing here is new machinery: the scope descriptor, the study material,
   the provider call and the file the deck is saved into are all the snapshot's,
   and the only reason a deck is not simply a snapshot is that it is read a card
   at a time rather than scrolled. The `slides-` prefix on its scope key is what
   keeps it out of the Snapshots list - the same trick a flashcard deck uses.  */

/* How far the fitter may shrink a crowded card, and in what steps. */
const CNL_SLIDE_MIN_FIT = 0.55;
const CNL_SLIDE_FIT_STEP = 0.03;

/* A heading the model has carried onto another card. */
const CNL_SLIDE_CONTINUED = /\s*[(\[\u2014\u2013-]*\s*cont(?:inued|\.)?\s*[)\]]*\s*$/i;

/* Where a wrapped bullet keeps its words, and what sits under it. A deck is
   written by a model, and the shape it answers in has drifted between models and
   between versions of the schema, so every name that has been seen is read rather
   than the bullet being dropped for having the wrong key. */
const CNL_SLIDE_TEXT_KEYS = ['text', 'point', 'label', 'content', 'title', 'heading', 'step'];
const CNL_SLIDE_SUB_KEYS = ['subs', 'subBullets', 'subpoints', 'subPoints', 'bullets', 'points'];

/* Keys the card already draws. Anything else a deck carries is swept up and
   shown rather than leaving a blank card. */
const CNL_SLIDE_HANDLED = new Set([
  'title', 'layout', 'bullets', 'bulletGroups', 'leftBullets', 'rightBullets',
  'numbered', 'groups', 'boxes', 'tables', 'flowcharts', 'keyPoint', 'speakerNotes',
  'section', 'subtitle', 'visual',
]);

const CNL_SLIDE_LABEL_BOLD = /^\s*\*\*\s*([^:\n]{2,80}:)\s*\*\*/;
const CNL_SLIDE_LABEL_PLAIN = /^\s*([^:\n]{2,80}:)/;
const CNL_SLIDE_LEADING_NUMBER = /^\s*\d+[.)]\s*/;

/* What the model is asked for. Verbatim from the master's own teaching prompt, so
   a deck made here reads like a deck made on the phone. */
const CNL_SLIDES_PROMPT = `Create a clean **teaching slide deck** from the selected study material, using the same content philosophy as the poster.

Requirements:
- Use only the supplied material; do not add unsupported facts.
- Preserve the source order from first line to last line.
- Start with a title slide.
- Keep only a **small number of broad major headings** as slide titles. Use major sections such as **Definition, Etiology/Classification, Pathogenesis, Clinical Features, Diagnosis/Investigations, Complications, and Management** when present in the source.
- **Do not create a new slide or heading for every minor subsection, category, organ system, or teaching point.** Minor headings should usually become structured content inside the relevant major slide.
- If one major section is too large for a single slide, continue it across additional slides using the **same major heading**, optionally with "(continued)".

## Core writing rule
- **Use fewer words to say more.** Remove filler, repetition, and explanatory padding while preserving every clinically important idea.
- Write **telegraphic clinical phrases, not sentences**. Drop articles, linking verbs and lead-ins ("It is important to note that", "This condition is characterised by").
- Do not make the deck skeletal. Compression should come primarily from **better structure**, not from deleting useful content.
- A slide is a fixed frame that cannot scroll. When a heading has more content than fits sparsely, **continue it on the next slide** under the same major heading - never crowd one slide.

## Hard limits per slide
These are limits, not targets; fewer is better.
- At most **5 Level-1 bullets** in total across the slide (counting any inside \`groups\`), each at most **10 words**.
- At most **2 subheadings** (\`groups\`) per slide.
- At most **3 Level-2 sub-bullets** under a bullet, each at most **8 words**.
- At most **2 text boxes** (\`boxes\`) per slide, each a heading plus up to 3 short lines.
- At most **one** table or flowchart per slide; a table you build yourself is at most **4 columns and 5 rows**; flowchart at most **5 steps**, each a few words.
- A table copied from the source keeps all of its columns; if it is too tall for one slide, carry the remaining rows onto the next slide under the same heading rather than deleting them.
- A cell or flow step is a label or value, not a sentence.
- Do not put a table and a flowchart on the same slide, or a table beside a long numbered list.

## How to build a slide
Slides are drawn in the same language as a revision snapshot. Build every slide out of these elements, in this order of preference.

1. **Major heading** - the slide \`title\`, drawn as the coloured head band. Every slide a heading runs across repeats that heading, with "(continued)" on the later ones, so they read as one shaded section.
2. **Subheadings inside the slide** - \`groups\`. A subheading is a short bold heading with its own bullets or numbered list under it. Use one whenever a slide covers two named parts of its heading (for example "Clinical features" then "Red flags"). This, not a table, is the normal way to hold two ideas on one slide.
3. **Labels** - open a bullet with a short \`Label:\` when the point names a category (\`Onset:\`, \`First line:\`, \`Monitoring:\`, \`Hallmark:\`). The label is coloured for you; do not bold it yourself, and do not write a label that only restates the sentence after it.
4. **Two-level bullets** - this is the backbone of the deck. A Level-1 bullet states the idea; Level-2 sub-bullets under it hold the causes, examples, tests, drugs, exceptions or qualifiers. Use \`bulletGroups\` (\`text\` with \`subBullets\`) whenever a point has details, rather than stretching one long bullet.
5. **Text boxes** - \`boxes\`, each a \`heading\` with its own \`text\` or \`bullets\`, drawn set apart from the section. Use a box to lift one self-contained item off the slide: a definition, a diagnostic criteria set, a dose regimen, a classic triad, a caveat. At most one or two per slide, and never for content that is simply the next bullet.
6. **Numbered lists** - \`numbered\`, for anything genuinely ordered: stages, steps, algorithms, criteria that are counted.
7. **Flowcharts** - for a mechanism or a decision pathway, as a few short steps.
8. **Tables** - in two cases only.
   - **The source already has a table.** A table in the notes is fenced in the study material as \`[TABLE]\` ... \`[/TABLE]\`, one row per line with cells separated by \` | \`. **Always keep such a table as a table**, with its first row as the headers and its own rows and column order preserved. Shorten long cells to key words, drop a row only if the slide cannot hold it (then continue the table on the next slide under the same heading), and give it a short title. Never rewrite a fenced table into bullets or prose.
   - **The facts are truly parallel and read across columns** - a comparison of two or more entities, or one attribute measured across several options. If a table would have one real column of content, or a column that just repeats the row label, write it as bullets with labels or a subheading instead. Never build a table for a plain list, and never turn prose into a two-column table just to shorten it.

## Emphasis
Bold carries the point of the slide, so it must stay rare enough to stand out.
- Bold the **drug names, doses, thresholds, cut-off values, diagnostic criteria, and defining terms**.
- Roughly **one or two bolded fragments per bullet at most**; never bold a whole bullet.
- Use \`keyPoint\` only for the single highest-yield line of the slide, in under 15 words.

- Do not repeat the same information in bullets and again in a box, table or flowchart. Choose the one structure that carries it best.
- Use flat Level-1 bullets with no sub-bullets only when the points really are simple and parallel.

## Density and hierarchy
- Aim for **3-4 Level-1 ideas per slide**, with Level-2 bullets beneath them when required.
- A main bullet must fit on **one line**; move supporting detail into Level-2 bullets instead of lengthening the main bullet.
- Level-2 bullets should be **shorter than the parent bullet**.
- Avoid excessive fragmentation: closely related words should stay together.
- Use two-column layout when it clearly improves a broad section, but do not force two columns when a table, numbered list, or flowchart is clearer.

## Clinical preservation
- Keep essential **criteria, thresholds, drug names/doses/routes/frequency/duration, mechanisms, exceptions, complications, prognostic markers, and important investigation findings** visible on the slide when supported by the source.
- speakerNotes may add narration, but **must not become a dumping ground for important source content removed from the slide**.

Before returning JSON, check every slide against the hard limits above and against this shape: **major heading -> subheadings, labelled two-level bullets and at most one boxed item -> no prose**. Check that every \`[TABLE]\` block in the source appears as a table in the deck, and rewrite any table you invented as bullets unless its columns genuinely compare. Split any slide that exceeds a limit into two slides under the same heading rather than trimming clinical content.
- Return valid structured JSON matching the slides schema.`;

/* The shape the answer has to come back in.

   Gemini's responseSchema, which is also what the app's OpenAI and OpenRouter
   calls translate from, so one schema serves all three providers the way the
   snapshot's does. Everything below `slides` is optional: a card is allowed to be
   bullets alone, and a model that fills in every field at once would be ignoring
   the prompt's own "fewer is better". */
const CNL_SLIDES_SCHEMA = (() => {
  const line = { type: 'STRING' };
  const lines = { type: 'ARRAY', items: line };
  const bullet = {
    type: 'OBJECT',
    properties: { text: line, subBullets: lines },
    required: ['text'],
  };
  const bullets = { type: 'ARRAY', items: bullet };
  return {
    type: 'OBJECT',
    properties: {
      title: line,
      subtitle: line,
      slides: {
        type: 'ARRAY',
        items: {
          type: 'OBJECT',
          properties: {
            title: line,
            layout: { type: 'STRING', enum: ['title', 'one-column', 'two-column'] },
            bullets: bullets,
            leftBullets: bullets,
            rightBullets: bullets,
            numbered: bullets,
            groups: {
              type: 'ARRAY',
              items: {
                type: 'OBJECT',
                properties: { heading: line, bullets: bullets, numbered: bullets },
                required: ['heading'],
              },
            },
            boxes: {
              type: 'ARRAY',
              items: {
                type: 'OBJECT',
                properties: { heading: line, text: line, bullets: lines },
                required: ['heading'],
              },
            },
            tables: {
              type: 'ARRAY',
              items: {
                type: 'OBJECT',
                properties: {
                  title: line,
                  headers: lines,
                  rows: { type: 'ARRAY', items: lines },
                },
                required: ['headers', 'rows'],
              },
            },
            flowcharts: {
              type: 'ARRAY',
              items: {
                type: 'OBJECT',
                properties: { title: line, steps: lines },
                required: ['steps'],
              },
            },
            keyPoint: line,
            speakerNotes: line,
          },
          required: ['title'],
        },
      },
    },
    required: ['title', 'slides'],
  };
})();

/* ---------- reading a deck, however the model wrote it ---------- */

function cnlSlidePlain(value) {
  if (value === null || value === undefined) return '';
  if (typeof value === 'string') return value.trim();
  if (typeof value === 'object') return '';
  return String(value);
}

/* One bullet and whatever sits under it, out of an array that may hold plain
   strings, wrapped objects, or further arrays. */
function cnlSlidePoints(array, limit = 8) {
  if (!Array.isArray(array)) return [];
  const out = [];
  for (const item of array) {
    if (out.length >= limit) break;
    if (Array.isArray(item)) {
      out.push(...cnlSlidePoints(item, limit - out.length));
    } else if (item && typeof item === 'object') {
      const key = CNL_SLIDE_TEXT_KEYS.find(k => cnlSlidePlain(item[k]));
      const text = key ? cnlSlidePlain(item[key]) : '';
      const subKey = CNL_SLIDE_SUB_KEYS.find(k => Array.isArray(item[k]) && item[k].length);
      const subs = subKey ? cnlSlidePoints(item[subKey], 5).map(p => p.text) : [];
      if (text || subs.length) out.push({ text, subs });
    } else {
      const text = cnlSlidePlain(item);
      if (text) out.push({ text, subs: [] });
    }
  }
  return out;
}

function cnlSlideEscape(raw) {
  return String(raw == null ? '' : raw)
    .replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;')
    .replace(/"/g, '&quot;').replace(/'/g, '&#39;');
}

/* The snapshot's two inline marks, and only those: an opening `Label:` in navy,
   and `**emphasis**` in plum. Everything else is escaped, because this text came
   from a model and is about to be written into the page as HTML. */
function cnlSlideInline(raw, withLabels = true) {
  let text = String(raw || '');
  if (!text.trim()) return '';
  let out = '';

  if (withLabels) {
    const bold = CNL_SLIDE_LABEL_BOLD.exec(text);
    const plain = (!bold && !text.trimStart().startsWith('**'))
      ? CNL_SLIDE_LABEL_PLAIN.exec(text) : null;
    const match = bold || plain;
    if (match) {
      out += '<span class="cnl-slide-label">' + cnlSlideEscape(match[1].trim()) + '</span>';
      text = text.slice(match[0].length).trimStart();
      if (text) out += ' ';
    }
  }

  let i = 0;
  while (i < text.length) {
    const open = text.indexOf('**', i);
    if (open < 0) { out += cnlSlideEscape(text.slice(i)); break; }
    if (open > i) out += cnlSlideEscape(text.slice(i, open));
    const close = text.indexOf('**', open + 2);
    if (close < 0) { out += cnlSlideEscape(text.slice(open)); break; }
    out += '<strong>' + cnlSlideEscape(text.slice(open + 2, close)) + '</strong>';
    i = close + 2;
  }
  return out;
}

/* ---------- drawing one card ---------- */

function cnlSlideListHtml(items) {
  if (!items.length) return '';
  let out = '<ul class="cnl-slide-list">';
  for (const point of items) {
    out += '<li class="cnl-slide-li">' + cnlSlideInline(point.text);
    if (point.subs.length) {
      out += '<ul class="cnl-slide-list">';
      for (const sub of point.subs) {
        out += '<li class="cnl-slide-li sub">' + cnlSlideInline(sub) + '</li>';
      }
      out += '</ul>';
    }
    out += '</li>';
  }
  return out + '</ul>';
}

function cnlSlideNumberedHtml(items) {
  if (!items.length) return '';
  let out = '<ol class="cnl-slide-list">';
  for (const point of items) {
    // The model sometimes writes its own numbers; the list draws them.
    const text = point.text.replace(CNL_SLIDE_LEADING_NUMBER, '');
    if (!text) continue;
    out += '<li class="cnl-slide-num">' + cnlSlideInline(text);
    if (point.subs.length) {
      out += '<ul class="cnl-slide-list">';
      for (const sub of point.subs) {
        out += '<li class="cnl-slide-li sub">' + cnlSlideInline(sub) + '</li>';
      }
      out += '</ul>';
    }
    out += '</li>';
  }
  return out + '</ol>';
}

function cnlSlideBoxHtml(box) {
  const heading = cnlSlidePlain(box && box.heading);
  const text = cnlSlidePlain(box && box.text);
  const bullets = cnlSlidePoints(box && box.bullets);
  if (!heading && !text && !bullets.length) return '';
  let out = '<div class="cnl-slide-box">';
  if (heading) out += '<div class="cnl-slide-box-h">' + cnlSlideEscape(heading) + '</div>';
  if (text) out += '<div class="cnl-slide-box-text">' + cnlSlideInline(text) + '</div>';
  return out + cnlSlideListHtml(bullets) + '</div>';
}

/* One cell, however it was written: a string, a number, or a wrapped value. */
function cnlSlideCell(row, at) {
  const value = Array.isArray(row) ? row[at] : undefined;
  if (value && typeof value === 'object' && !Array.isArray(value)) {
    const key = CNL_SLIDE_TEXT_KEYS.find(k => cnlSlidePlain(value[k]));
    return key ? cnlSlidePlain(value[key]) : '';
  }
  return cnlSlidePlain(value);
}

function cnlSlideTableHtml(table) {
  const headers = Array.isArray(table && table.headers) ? table.headers : [];
  const rows = Array.isArray(table && table.rows) ? table.rows : [];
  const widest = rows.reduce((n, r) => Math.max(n, Array.isArray(r) ? r.length : 0), 0);
  const columns = Math.max(headers.length, widest);
  if (!columns) return '';

  let out = '';
  const title = cnlSlidePlain(table.title);
  if (title) out += '<div class="cnl-slide-table-title">' + cnlSlideInline(title) + '</div>';
  out += '<table class="cnl-slide-table"><tbody>';
  if (headers.length) {
    out += '<tr>';
    for (let c = 0; c < columns; c++) {
      out += '<th>' + cnlSlideInline(cnlSlideCell(headers, c), false) + '</th>';
    }
    out += '</tr>';
  }
  // A table carried over from the note keeps its rows; the fitter shrinks the
  // card rather than the renderer dropping data.
  rows.forEach((row, r) => {
    out += r % 2 ? '<tr class="stripe">' : '<tr>';
    for (let c = 0; c < columns; c++) {
      out += '<td>' + cnlSlideInline(cnlSlideCell(row, c), false) + '</td>';
    }
    out += '</tr>';
  });
  return out + '</tbody></table>';
}

function cnlSlideFlowHtml(flow) {
  const steps = cnlSlidePoints(flow && flow.steps, 6)
    .map(p => p.text).filter(Boolean);
  if (!steps.length) return '';
  let out = '<div class="cnl-slide-flow">';
  const title = cnlSlidePlain(flow.title);
  if (title) out += '<div class="cnl-slide-flow-title">' + cnlSlideInline(title) + '</div>';
  steps.forEach((step, i) => {
    out += '<div class="cnl-slide-step">' + cnlSlideInline(step, false) + '</div>';
    if (i < steps.length - 1) out += '<div class="cnl-slide-arrow">&#8594;</div>';
  });
  return out + '</div>';
}

/* Whatever a card carries that none of the known shapes claimed. A deck made by
   an older build, or a model that answered in its own shape, would otherwise come
   out as a blank card. */
function cnlSlideStrandedHtml(slide) {
  const lines = [];
  Object.keys(slide || {}).forEach(key => {
    if (CNL_SLIDE_HANDLED.has(key)) return;
    const value = slide[key];
    if (Array.isArray(value)) {
      lines.push(...cnlSlidePoints(value).map(p => p.text).filter(Boolean));
    } else if (!value || typeof value !== 'object') {
      const text = cnlSlidePlain(value);
      if (text) lines.push(text);
    }
  });
  if (!lines.length) return '';
  return cnlSlideListHtml(lines.map(text => ({ text, subs: [] })));
}

/* A card's body in source order: its own bullets first, then each subheading with
   the points under it, then boxes, tables and flows. */
function cnlSlideStructuredHtml(slide, own) {
  let out = cnlSlideListHtml(own);
  out += cnlSlideNumberedHtml(cnlSlidePoints(slide.numbered));

  (Array.isArray(slide.groups) ? slide.groups : []).forEach(group => {
    if (!group) return;
    const heading = cnlSlidePlain(group.heading);
    if (heading) out += '<div class="cnl-slide-group-h">' + cnlSlideEscape(heading) + '</div>';
    out += cnlSlideListHtml(cnlSlidePoints(group.bullets));
    out += cnlSlideNumberedHtml(cnlSlidePoints(group.numbered));
  });

  (Array.isArray(slide.boxes) ? slide.boxes : []).slice(0, 2)
    .forEach(box => { out += cnlSlideBoxHtml(box); });
  (Array.isArray(slide.tables) ? slide.tables : []).slice(0, 2)
    .forEach(table => { out += cnlSlideTableHtml(table); });
  (Array.isArray(slide.flowcharts) ? slide.flowcharts : []).slice(0, 2)
    .forEach(flow => { out += cnlSlideFlowHtml(flow); });

  const visual = cnlSlidePlain(slide.visual);
  if (visual) out += cnlSlideBoxHtml({ heading: 'Suggested visual', text: visual });
  return out;
}

function cnlSlideTitleCardHtml(slide, deckTitle, deckSubtitle) {
  const heading = cnlSlidePlain(slide.title) || deckTitle;
  const under = cnlSlidePlain(slide.keyPoint) || deckSubtitle;
  let out = '<div class="cnl-slide-body">';
  out += '<div class="cnl-slide-kicker">Teaching slide deck</div>';
  out += '<h1 class="cnl-slide-deck-title">' + cnlSlideEscape(heading) + '</h1>';
  if (under) out += '<div class="cnl-slide-deck-sub">' + cnlSlideInline(under) + '</div>';
  return out + '</div>';
}

function cnlSlideContentCardHtml(slide, layout) {
  const title = cnlSlidePlain(slide.title);
  const continued = CNL_SLIDE_CONTINUED.test(title);
  let out = '<div class="cnl-slide-head"><span>' +
    cnlSlideEscape(title.replace(CNL_SLIDE_CONTINUED, '')) + '</span>';
  if (continued) out += '<span class="cont">continued</span>';
  out += '</div>';

  const twoColumn = layout === 'two-column';
  out += '<div class="cnl-slide-body' + (twoColumn ? ' two-column' : '') + '">';

  // Decks made before subheadings existed carry one line of their own.
  const subtitle = cnlSlidePlain(slide.subtitle);
  if (subtitle) {
    out += '<div class="cnl-slide-group-h' + (twoColumn ? ' full' : '') + '">' +
      cnlSlideEscape(subtitle) + '</div>';
  }

  const left = cnlSlidePoints(slide.leftBullets);
  const right = cnlSlidePoints(slide.rightBullets);
  let body;
  if (twoColumn && (left.length || right.length)) {
    body = cnlSlideListHtml(left.length ? left : cnlSlidePoints(slide.bullets)) +
      cnlSlideListHtml(right);
    // Anything structured spans both columns rather than sitting in one.
    const structured = cnlSlideStructuredHtml(slide, []);
    if (structured.trim()) body += '<div class="full">' + structured + '</div>';
  } else {
    let own = cnlSlidePoints(slide.bulletGroups);
    if (!own.length) own = cnlSlidePoints(slide.bullets);
    if (!own.length) own = left.concat(right);
    body = cnlSlideStructuredHtml(slide, own);
  }

  // A card is never left blank: anything the shape did not account for is still
  // shown rather than dropped.
  out += body.trim() ? body : cnlSlideStrandedHtml(slide);
  out += '</div>';

  const keyPoint = cnlSlidePlain(slide.keyPoint);
  if (keyPoint) out += '<div class="cnl-slide-key">' + cnlSlideInline(keyPoint) + '</div>';
  return out;
}

/* ---------- the player ---------- */

let cnlSlideDeck = null;      // {data, scope, meta, saved}
let cnlSlideAt = 0;

/* A section is a run of cards carrying the same major heading, and it is toned the
   way a snapshot tones its sections - navy on the pale blue wash, then plum on the
   pale rose - so every card a heading expands into reads as one block. */
function cnlSlideSections(slides) {
  const tones = [];
  let section = -1;
  let last = null;
  slides.forEach(slide => {
    const bare = cnlSlidePlain(slide && slide.title)
      .replace(CNL_SLIDE_CONTINUED, '').trim().toLowerCase();
    if (bare !== last) { section += 1; last = bare; }
    tones.push(section);
  });
  return tones;
}

/* The type on a card is a share of the card's own width, so a deck looks the same
   whatever the window is doing, and every size inside the card is an em off this
   one figure. Written in px here rather than in cqw in the stylesheet because an
   element cannot query itself: a cqw on .cnl-slide would resolve against the
   stage, and the card is narrower than the stage whenever the window is taller
   than 16:9. */
function cnlSlideBase(card) {
  return Math.max(1, card.clientWidth) * 0.0215 * (cnlSlideScale / 100);
}

/* Type that would run past the card is stepped down until the whole card is on
   it. Nothing is ever clipped away - a crowded slide goes small rather than
   losing its last bullet, which is the one thing a fixed frame must not do. */
function cnlSlideFit(card) {
  const body = card.querySelector('.cnl-slide-body');
  const tooTall = () =>
    (body && body.scrollHeight > body.clientHeight + 1) ||
    card.scrollHeight > card.clientHeight + 1;

  const base = cnlSlideBase(card);
  let fit = 1;
  card.style.fontSize = base + 'px';
  if (body) body.style.overflowY = 'hidden';
  while (fit > CNL_SLIDE_MIN_FIT && tooTall()) {
    fit -= CNL_SLIDE_FIT_STEP;
    card.style.fontSize = (base * fit) + 'px';
  }

  /* There is a floor on how small the type may go, and a card crowded enough to
     reach it still does not fit. The frame cannot grow, so the choice is between
     hiding the overflow and letting it scroll, and a note is the wrong place to
     lose a line quietly: the bullet that goes over the edge is as likely to be a
     dose as a pleasantry. So the last resort scrolls.

     It engages only at the floor, which the prompt's own per-slide limits are
     meant to keep a deck away from, so an ordinary card is still the fixed frame
     it is supposed to be. */
  if (body && tooTall()) body.style.overflowY = 'auto';
}

function cnlSlidePaint() {
  const stage = cnl$('#cnlSlideStage');
  if (!stage || !cnlSlideDeck) return;

  const slides = Array.isArray(cnlSlideDeck.data && cnlSlideDeck.data.slides)
    ? cnlSlideDeck.data.slides : [];
  if (!slides.length) {
    stage.innerHTML = '<div class="cnl-slide-empty">That deck has no slides in it.</div>';
    return;
  }

  cnlSlideAt = Math.max(0, Math.min(cnlSlideAt, slides.length - 1));
  const slide = slides[cnlSlideAt] || {};
  const deckTitle = cnlSlidePlain(cnlSlideDeck.data.title);
  const deckSub = cnlSlidePlain(cnlSlideDeck.data.subtitle);
  const layout = cnlSlidePlain(slide.layout) || 'one-column';
  const titleCard = layout === 'title';
  const even = cnlSlideSections(slides)[cnlSlideAt] % 2 === 1;

  const card = document.createElement('section');
  card.className = 'cnl-slide' + (even ? ' even' : '') + (titleCard ? ' title-card' : '');
  card.innerHTML =
    (titleCard
      ? cnlSlideTitleCardHtml(slide, deckTitle, deckSub)
      : cnlSlideContentCardHtml(slide, layout)) +
    '<div class="cnl-slide-foot">' + (cnlSlideAt + 1) + ' / ' + slides.length + '</div>';

  stage.innerHTML = '';
  stage.appendChild(card);
  cnlSlideFit(card);
  // Averia arrives after first layout, and its metrics change what fits.
  if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => cnlSlideFit(card));

  const count = cnl$('#cnlSlideCount');
  if (count) count.textContent = (cnlSlideAt + 1) + ' / ' + slides.length;
  const prev = cnl$('#cnlSlidePrev');
  const next = cnl$('#cnlSlideNext');
  if (prev) prev.disabled = cnlSlideAt === 0;
  if (next) next.disabled = cnlSlideAt >= slides.length - 1;
}

function cnlSlideTurn(by) {
  if (!cnlSlideDeck) return;
  const slides = Array.isArray(cnlSlideDeck.data && cnlSlideDeck.data.slides)
    ? cnlSlideDeck.data.slides : [];
  const at = cnlSlideAt + by;
  if (at < 0 || at >= slides.length) return;
  cnlSlideAt = at;
  cnlSlidePaint();
}

function cnlSlideStep(by) {
  cnlSlideScale = Math.max(70, Math.min(150, (cnlSlideScale || 100) + by * 5));
  try { localStorage.setItem('cnlSlideScaleV1', String(cnlSlideScale)); } catch (_) {}
  // Repainting re-runs the fitter, which is what a size change has to do: a step
  // up may no longer fit, and a step down may mean the last one need not have
  // shrunk at all.
  cnlSlidePaint();
}

let cnlSlideScale = (() => {
  try {
    const saved = Number(localStorage.getItem('cnlSlideScaleV1'));
    if (Number.isFinite(saved) && saved >= 70 && saved <= 150) return saved;
  } catch (_) {}
  return 100;
})();

function cnlSlideClose() {
  const back = cnl$('#cnlSlideBackdrop');
  if (back) back.hidden = true;
  document.body.classList.remove('cnl-slides-open');
}

function cnlSlideOpen() {
  const back = cnl$('#cnlSlideBackdrop');
  if (!back) return;
  back.hidden = false;
  document.body.classList.add('cnl-slides-open');
  cnlSlidePaint();
}

/* ---------- where a deck is kept ---------- */

/* A deck is saved beside the note, in the same file a snapshot would use, under a
   scope key the Snapshots list is taught to skip. */
/* The AI module is a closure of its own and this payload is spliced in after it
   closes, so none of what follows is in scope here by name. html_transform hands
   the seven pieces out on window from inside that closure, beside the export the
   module already made for the Create-with-AI modal. */
function cnlSlideFallbackDescriptor() {
  return { scopeValue: 'full', scopeKey: 'full', scopeLabel: 'Full document' };
}

function cnlSlideLiveDescriptor() {
  try {
    const live = typeof window.cnlReadingScopeDescriptor === 'function'
      ? window.cnlReadingScopeDescriptor()
      : null;
    if (live && typeof live === 'object') return live;
  } catch (err) {
    console.warn('Slide scope failed', err);
  }
  return cnlSlideFallbackDescriptor();
}

function cnlSlideDescriptor(descriptor) {
  const base = (descriptor && typeof descriptor === 'object')
    ? descriptor
    : cnlSlideLiveDescriptor();
  return { ...base, scopeKey: 'slides-' + (base.scopeKey || 'full') };
}

async function cnlSlideLoadSaved(descriptor) {
  try {
    const saved = await window.aiLoadSavedPosterForDescriptor(cnlSlideDescriptor(descriptor));
    return saved && saved.data && Array.isArray(saved.data.slides) ? saved : null;
  } catch (err) {
    console.warn('Saved slides lookup failed', err);
    return null;
  }
}

async function cnlSlideSave() {
  if (!cnlSlideDeck) return;
  const status = cnl$('#cnlSlideStatus');
  const btn = cnl$('#cnlSlideSave');
  if (btn) btn.disabled = true;
  if (status) { status.className = 'cnl-slide-status'; status.textContent = 'Saving…'; }

  try {
    const payload = {
      kind: 'slides',
      data: cnlSlideDeck.data,
      scope: cnlSlideDeck.scope,
      meta: cnlSlideDeck.meta,
      savedAt: new Date().toISOString(),
    };
    const result = await window.aiSavePosterPayload(payload);
    cnlSlideDeck.saved = true;
    if (status) {
      status.className = 'cnl-slide-status ok';
      status.textContent = result && result.path ? 'Saved in ' + result.path : 'Slides saved';
    }
  } catch (err) {
    console.error(err);
    if (status) {
      status.className = 'cnl-slide-status err';
      status.textContent = (err && err.message) || 'Could not save these slides.';
    }
  } finally {
    if (btn) btn.disabled = false;
  }
}

/* ---------- making one ---------- */

async function cnlSlideGenerate() {
  const status = cnl$('#cnlSlideStatus');
  const stage = cnl$('#cnlSlideStage');
  const gen = cnl$('#cnlSlideGen');

  if (!window.aiGetActiveKey('poster')) {
    if (status) {
      status.className = 'cnl-slide-status err';
      status.textContent =
        'Save your ' + window.aiProviderLabel('poster') + ' API key in AI Settings first.';
    }
    return;
  }

  if (gen) gen.disabled = true;
  if (status) { status.className = 'cnl-slide-status'; status.textContent = 'Generating slides…'; }
  if (stage) stage.innerHTML = '<div class="cnl-slide-empty">Generating slides…</div>';

  try {
    // The snapshot's own resolver, so a deck is built from exactly the text a
    // snapshot of the same scope would have been.
    const { material, scopeLabel, scopeVal } = await window.aiResolveStudyMaterial('poster');
    if (!material || !material.trim()) throw new Error('No text found for that selection.');

    const sourceRules = 'You are helping a medical student/clinician revise from the clinical ' +
      'reference material below. Base your output strictly on this material; do not introduce ' +
      'facts it does not support. IMPORTANT COVERAGE RULE: the supplied study material is the ' +
      'COMPLETE extracted heading section. EVERY extracted character is included in this ' +
      'request. Read it from the FIRST line to the LAST line. Preserve source order. Before ' +
      'returning JSON, perform a coverage audit and ensure no clinically meaningful source ' +
      'subsection has been skipped.';
    const prompt = sourceRules +
      '\n\n--- STUDY MATERIAL START ---\n' + material + '\n--- STUDY MATERIAL END ---\n\n' +
      '--- USER-EDITABLE INSTRUCTIONS ---\n' + CNL_SLIDES_PROMPT;

    const data = await window.aiCallSelectedProvider(prompt, CNL_SLIDES_SCHEMA, 'poster');
    if (!data || !Array.isArray(data.slides) || !data.slides.length) {
      throw new Error('The model did not return any slides.');
    }

    const descriptor =
      cnlSlideDescriptor(window.aiPosterScopeDescriptor(scopeVal, scopeLabel));
    cnlSlideDeck = {
      data,
      scope: descriptor,
      meta: {
        docName: (cnl$('#filename') || {}).textContent || '',
        scopeValue: descriptor.scopeValue,
        scopeLabel: descriptor.scopeLabel,
        provider: window.aiProviderLabel('poster'),
      },
      saved: false,
    };
    cnlSlideAt = 0;
    cnlSlidePaint();

    // The first deck for a section saves itself, the way the first snapshot does;
    // a regenerated one waits for Save, because the previous copy is on disk and
    // only an explicit Save should replace it.
    const existing = await cnlSlideLoadSaved(descriptor);
    if (!existing) {
      await cnlSlideSave();
      if (status && status.classList.contains('ok')) {
        status.textContent = 'Saved automatically · first deck for this section';
      }
    } else if (status) {
      status.className = 'cnl-slide-status';
      status.textContent = 'Generated · press Save to replace the saved deck';
    }
  } catch (err) {
    console.error(err);
    if (status) {
      status.className = 'cnl-slide-status err';
      status.textContent = (err && err.message) || 'Could not generate slides.';
    }
    if (stage) stage.innerHTML = '<div class="cnl-slide-empty">No slides yet.</div>';
  } finally {
    if (gen) gen.disabled = false;
  }
}

/* ---------- the overlay, and the way in ---------- */

function cnlInstallSlides() {
  if (cnl$('#cnlSlideBackdrop')) return;

  const back = document.createElement('div');
  back.id = 'cnlSlideBackdrop';
  back.className = 'cnl-slide-backdrop';
  back.hidden = true;
  back.innerHTML =
    '<div class="cnl-slide-bar">' +
      '<button id="cnlSlideClose" class="study-top-btn" type="button">Close</button>' +
      '<span id="cnlSlideStatus" class="cnl-slide-status"></span>' +
      '<span class="cnl-slide-spacer"></span>' +
      '<button id="cnlSlideSmaller" class="icon-btn" type="button" title="Smaller type">A-</button>' +
      '<button id="cnlSlideBigger" class="icon-btn" type="button" title="Larger type">A+</button>' +
      '<button id="cnlSlideGen" class="study-top-btn" type="button">Generate</button>' +
      '<button id="cnlSlideSave" class="study-top-btn" type="button">Save</button>' +
    '</div>' +
    '<div id="cnlSlideStage" class="cnl-slide-stage"></div>' +
    '<div class="cnl-slide-nav">' +
      '<button id="cnlSlidePrev" class="icon-btn" type="button" title="Previous slide">‹</button>' +
      '<span id="cnlSlideCount" class="cnl-slide-count"></span>' +
      '<button id="cnlSlideNext" class="icon-btn" type="button" title="Next slide">›</button>' +
    '</div>';
  document.body.appendChild(back);

  cnl$('#cnlSlideClose').addEventListener('click', cnlSlideClose);
  cnl$('#cnlSlidePrev').addEventListener('click', () => cnlSlideTurn(-1));
  cnl$('#cnlSlideNext').addEventListener('click', () => cnlSlideTurn(1));
  cnl$('#cnlSlideGen').addEventListener('click', cnlSlideGenerate);
  cnl$('#cnlSlideSave').addEventListener('click', cnlSlideSave);
  cnl$('#cnlSlideSmaller').addEventListener('click', () => cnlSlideStep(-1));
  cnl$('#cnlSlideBigger').addEventListener('click', () => cnlSlideStep(1));

  // A deck is read a card at a time, so the arrow keys are the main control.
  document.addEventListener('keydown', e => {
    const open = cnl$('#cnlSlideBackdrop');
    if (!open || open.hidden) return;
    if (e.key === 'Escape') { cnlSlideClose(); return; }
    if (e.key === 'ArrowRight' || e.key === 'PageDown' || e.key === ' ') {
      e.preventDefault(); cnlSlideTurn(1);
    } else if (e.key === 'ArrowLeft' || e.key === 'PageUp') {
      e.preventDefault(); cnlSlideTurn(-1);
    }
  });
}

/* Opens a deck the caller already has, the way the app's own
   cnlOpenSavedPosterByRef opens a snapshot from outside the reader. The player is
   the only thing that can draw a deck, so anything that comes to hold one - a
   listing, a shelf, a test - needs a way in that is not the reader's button. */
window.cnlOpenSlidesDeck = (data, meta = {}) => {
  if (!data || !Array.isArray(data.slides) || !data.slides.length) return false;
  cnlInstallSlides();
  cnlSlideDeck = {
    data,
    scope: meta.scope || cnlSlideDescriptor(null),
    meta,
    saved: meta.saved === true,
  };
  cnlSlideAt = 0;
  cnlSlideOpen();
  const status = cnl$('#cnlSlideStatus');
  if (status) {
    status.className = 'cnl-slide-status';
    status.textContent = String(meta.scopeLabel || '');
  }
  return true;
};

/* The button in the reader's top bar. Like the Snapshot button beside it, it is
   the way back into a deck that already exists first, and only offers to make one
   when the heading being read has none. */
function cnlInstallSlidesButton() {
  // Prefer the markup html_transform already planted beside Snapshot. Creating
  // here is the fallback for an export that has not been rewritten yet.
  // Binding is separate from creating: a button that is already in the HTML
  // used to make this function return before the click landed on anything.
  let btn = cnl$('#cnlSlidesTopBtn');
  if (!btn) {
    const anchor = cnl$('#aiPosterTopBtn') || cnl$('#aiQuizTopBtn');
    if (!anchor) return;
    btn = document.createElement('button');
    btn.id = 'cnlSlidesTopBtn';
    btn.className = 'study-top-btn reader-only';
    btn.type = 'button';
    btn.title = 'Teaching slides for this heading';
    anchor.insertAdjacentElement('afterend', btn);
  }
  cnlMarkStudyIcon(btn, CNL_SLIDES_ICON, 'Slides');
  btn.title = 'Teaching slides for this heading';
  if (btn.dataset.cnlBound === '1') return;
  btn.dataset.cnlBound = '1';

  btn.addEventListener('click', async event => {
    event.preventDefault();
    event.stopPropagation();
    try {
      cnlInstallSlides();
      cnlSlideDeck = null;
      cnlSlideAt = 0;
      cnlSlideOpen();
      const status = cnl$('#cnlSlideStatus');
      const stage = cnl$('#cnlSlideStage');
      if (stage) stage.innerHTML = '<div class="cnl-slide-empty">Looking for saved slides…</div>';
      if (status) { status.className = 'cnl-slide-status'; status.textContent = ''; }

      const descriptor = cnlSlideLiveDescriptor();
      const saved = await cnlSlideLoadSaved(descriptor);
      if (saved) {
        cnlSlideDeck = {
          data: saved.data,
          scope: cnlSlideDescriptor(descriptor),
          meta: saved.meta || {},
          saved: true,
        };
        if (status) status.textContent = 'Saved deck · ' + (descriptor.scopeLabel || '');
        cnlSlidePaint();
        return;
      }

      if (stage) {
        stage.innerHTML = '<div class="cnl-slide-empty">' +
          'No slides for this heading yet.<br>Press <strong>Generate</strong> to make a deck ' +
          'from it.</div>';
      }
      if (status) status.textContent = descriptor.scopeLabel || '';
    } catch (err) {
      console.error(err);
      cnlToast((err && err.message) || 'Could not open slides.');
    }
  });
}

/* ---------- bold side headings, drawn as a snapshot's sections ---------- */

/* A snapshot reads as a run of shaded sections, each opening on its heading, and
   the master draws a note the same way: a first-level bold side heading takes the
   head of a box, and everything under it down to the next heading sits inside
   that box. The levels below stay as headings within the section, exactly as they
   are on a snapshot.

   The page has no such wrapper, so one is put in after every render. */
const CNL_BS_CLASS = 'cnl-bs-section';
const CNL_BS_HEAD = '.doc-block.boldside1';
// A section ends at the next section head, or at any Word heading above it.
const CNL_BS_END = '.doc-block.h1, .doc-block.h2, .doc-block.h3, .doc-block.h4, ' + CNL_BS_HEAD;
// The head's air, as a share of its own type: what it keeps above itself, and the
// narrower gap between its underline and the first line beneath.
const CNL_BS_PAD = 0.42;
const CNL_BS_GAP = 0.65;

function cnlSectionPaper(paper) {
  if (!paper) return;

  cnl$$(CNL_BS_HEAD, paper).forEach(head => {
    const parent = head.parentNode;
    if (!parent || (parent.classList && parent.classList.contains(CNL_BS_CLASS))) return;

    const section = document.createElement('div');
    section.className = CNL_BS_CLASS;
    parent.insertBefore(section, head);

    let node = head;
    while (node) {
      const next = node.nextElementSibling;
      section.appendChild(node);
      if (!next || !next.matches || next.matches(CNL_BS_END) ||
          next.classList.contains(CNL_BS_CLASS)) {
        break;
      }
      node = next;
    }
  });

  // Tone is a section's place in the note, not its heading level, so two
  // sections never touch in the same colour.
  Array.from(paper.getElementsByClassName(CNL_BS_CLASS)).forEach((section, i) => {
    section.setAttribute('data-tone', i % 2 ? '1' : '0');
  });
}

/* The band sits flush against the top of its box, so Word's space-before is
   dropped rather than left to read as a stripe of colour above the heading; what
   that air was doing goes under the band and at the foot of the box instead.

   In the heading's own type, so it follows the reader's type scale. */
function cnlStyleSections(paper) {
  if (!paper) return;
  Array.from(paper.getElementsByClassName(CNL_BS_CLASS)).forEach(section => {
    const head = section.firstElementChild;
    if (!head) return;
    const size = parseFloat(getComputedStyle(head).fontSize) || 0;
    const pad = (size * CNL_BS_PAD) + 'px';
    const gap = (size * CNL_BS_GAP) + 'px';
    head.style.setProperty('margin-top', '0px', 'important');
    head.style.setProperty('margin-bottom', '0px', 'important');
    head.style.setProperty('padding-top', pad, 'important');
    head.style.setProperty('padding-bottom', gap, 'important');
    section.style.setProperty('padding-bottom', pad, 'important');

    /* The head's colour has to be written here rather than left to the
       stylesheet. Word puts a colour on every run inline, and this reader's own
       palette pass rewrites those inline and marked important; an author rule
       cannot reach past that, however important it is, so the phone's
       navy-on-blue / plum-on-rose rule matched and lost, and every head came out
       whatever colour the note happened to give it.

       Written inline and important for the same reason the palette pass is, and
       after it, so this is the one that stands. */
    const tint = '#6F3D5D';
    const title = head.firstElementChild;
    if (!title) return;
    title.style.setProperty('border-bottom', '0', 'important');
    [title, ...cnl$$('*', title)].forEach(node => {
      node.style.setProperty('color', tint, 'important');
      node.style.setProperty('background', 'transparent', 'important');
      node.style.setProperty('background-color', 'transparent', 'important');
    });
  });
}

function cnlSectionsOnRender() {
  const paper = cnl$('#paper');
  if (!paper) return;
  cnlSectionPaper(paper);
  cnlStyleSections(paper);
}

/* ---------- the two canvases ---------- */

/* The most a canvas may measure on one side, and in total, before the browser
   refuses to back it.

   Refuses silently, which is the part that matters. Past the limit there is no
   exception and no warning: the canvas keeps its width and height, every drawing
   call is accepted, and nothing is ever painted. A long note is enough to cross it
   - fifty thousand CSS pixels of text on a 1.4x display is over seventy thousand
   device pixels - so the pen menu opened, a colour could be chosen, and drawing did
   nothing at all.

   Measured at 65535 in Chromium; the margin is because exceeding it costs the whole
   feature and a slightly smaller backing store costs nothing anyone can see. */
const CNL_INK_MAX_SIDE = 65000;
const CNL_INK_MAX_AREA = 256 * 1024 * 1024;

/* How many device pixels to back one CSS pixel of the page with.

   Normally the display's own ratio, for ink that is as sharp as the text under it.
   On a page too long to back at that ratio it is whatever does fit, which on a very
   long note drops below 1 and makes the ink a little soft. That is the right trade:
   soft ink on a fifty-page note is a note you can write on, and the sharp version
   of it was a canvas that silently threw every stroke away. */
function cnlInkRatio(width, height) {
  const w = Math.max(1, width);
  const h = Math.max(1, height);

  const dpr = window.devicePixelRatio || 1;
  let ratio = Math.min(3, Math.max(1, dpr));
  // 2x on a PDF page, a notebook sheet, a snapshot, or a short note. A long
  // chapter stays at display ratio rather than 2x, which is what used to OOM.
  // Never drop below 1x for scroll: that stretched a handful of pixels across
  // the page and the stroke looked stepped.
  const twoXBytes = w * h * 4 * 4;
  if (twoXBytes <= 48 * 1024 * 1024 && w * 2 <= CNL_INK_MAX_SIDE && h * 2 <= CNL_INK_MAX_SIDE) {
    ratio = Math.max(ratio, 2);
  }
  ratio = Math.min(ratio, CNL_INK_MAX_SIDE / w, CNL_INK_MAX_SIDE / h);
  ratio = Math.min(ratio, Math.sqrt(CNL_INK_MAX_AREA / (w * h)));
  return Math.max(1, ratio);
}

function cnlInk2d(canvas) {
  if (!canvas) return null;
  if (!canvas.cnlCtx) {
    canvas.cnlCtx = canvas.getContext('2d', { alpha: true, desynchronized: false });
  }
  return canvas.cnlCtx;
}

function cnlInkSyncCtx(canvas) {
  const ctx = cnlInk2d(canvas);
  if (!ctx) return null;
  const w = Math.max(1, cnlInkState.sliceW || cnlInkState.width);
  const h = Math.max(1, cnlInkState.sliceH || cnlInkState.height);
  const top = cnlInkState.sliceTop || 0;
  const sx = canvas.width / w;
  const sy = canvas.height / h;
  ctx.setTransform(sx, 0, 0, sy, 0, -top * sy);
  ctx.imageSmoothingEnabled = sx < 0.98;
  if ('imageSmoothingQuality' in ctx) ctx.imageSmoothingQuality = 'high';
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  return ctx;
}

function cnlInkSizeCanvas(canvas, width, height, ratio, originY) {
  if (!canvas) return;
  const bw = Math.max(1, Math.round(width * ratio));
  const bh = Math.max(1, Math.round(height * ratio));
  const same = canvas.width === bw && canvas.height === bh
    && canvas.style.width === width + 'px' && canvas.style.height === height + 'px';
  if (!same) {
    canvas.width = bw;
    canvas.height = bh;
    canvas.style.width = width + 'px';
    canvas.style.height = height + 'px';
    canvas.cnlCtx = null;
  }
  const top = originY == null ? (cnlInkState.sliceTop || 0) : originY;
  canvas.style.left = '0';
  canvas.style.top = top + 'px';
  const ctx = cnlInk2d(canvas);
  if (!ctx) return;
  const sx = canvas.width / Math.max(1, width);
  const sy = canvas.height / Math.max(1, height);
  ctx.setTransform(sx, 0, 0, sy, 0, -top * sy);
  ctx.imageSmoothingEnabled = sx < 0.98;
  if ('imageSmoothingQuality' in ctx) ctx.imageSmoothingQuality = 'high';
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
}

function cnlInkStyle() {
  if (cnl$('#cnlInkStyle')) return;
  const style = document.createElement('style');
  style.id = 'cnlInkStyle';
  style.textContent = [
    /* Isolate the sheet so a highlighter can sit at z-index:-1 behind the glyphs.
       Lifting every paragraph with position:relative;z-index:1 did the same job
       and made a long note hitch on every scroll. */
    '#paper{position:relative;isolation:isolate;z-index:0}',
    '#aiPosterPage{position:relative;isolation:isolate;z-index:1}',
    '#aiPosterBackdrop .ai-poster-toolbar{z-index:6}',
    '.cnl-nb-sheet{position:relative;isolation:isolate;z-index:1}',
    '.cnl-nb-sheet .cnl-ink-pen{z-index:4}',
    '.cnl-nb-bar,.cnl-rapid-bar{position:relative;z-index:6}',
    '.cnl-pdf-page{position:relative}',
    '#aiPosterPage .cnl-ink-pen{z-index:4}',
    '.cnl-ink-layer{position:absolute;left:0;top:0;display:block;pointer-events:none;touch-action:none;image-rendering:auto}',
    '.cnl-ink-wash{z-index:-1}',
    '.cnl-ink-pen{z-index:4}',
    /* Off-screen paragraphs are not laid out until they scroll in. Only while
       the note has no full-page ink canvas: measuring that canvas needs the
       real height, not the estimated one. */
    '#paper.cnl-scroll-light .doc-block,#paper.cnl-scroll-light .doc-root>table{content-visibility:auto;contain-intrinsic-size:auto 3.2em}',
    '.cnl-pdf-page .cnl-pdf-image{z-index:1}',
    /* Multiply against the page picture: a highlighter is a wash on top of a
       raster, not behind glyphs, so without this it would just sit as a slab. */
    '.cnl-pdf-page .cnl-ink-wash{z-index:2;mix-blend-mode:multiply}',
    '.cnl-pdf-page .cnl-ink-pen{z-index:3}',
    '#cnlPdfPenWrap[hidden]{display:none!important}',
    '.cnl-ink-layer.cnl-ink-live{pointer-events:auto;cursor:crosshair;touch-action:none;user-select:none;-webkit-user-select:none}',
    'body.cnl-inking .ai-poster-toolbar,body.cnl-inking .ai-poster-toolbar *,body.cnl-inking .cnl-pen-wrap,body.cnl-inking .cnl-pen-wrap *,body.cnl-inking .cnl-pen-menu,body.cnl-inking .cnl-pen-menu *,body.cnl-inking .cnl-nb-bar,body.cnl-inking .cnl-nb-bar *,body.cnl-inking .cnl-rapid-bar,body.cnl-inking .cnl-rapid-bar *,body.cnl-inking #cnlInkEditPills,body.cnl-inking #cnlInkEditPills *{cursor:auto}',
    'body.cnl-inking .cnl-pen-dot,body.cnl-inking .cnl-pen-tip button,body.cnl-inking .cnl-pen-acts button{cursor:pointer}',
    'body.cnl-inking .cnl-pdf-page .cnl-pdf-image,body.cnl-inking .cnl-pdf-page .cnl-pdf-number{pointer-events:none}',
    '.cnl-ink-off{display:none}',
    /* The menu hangs inside the toolbar rather than on body, for the reason the
       type menu does: the snapshot backdrop stacks above body-level boxes. */
    '.cnl-pen-wrap{position:relative;display:inline-flex;align-items:center;gap:4px}',
    '.cnl-cursor-btn{display:inline-flex;align-items:center;justify-content:center}',
    '.cnl-cursor-btn svg{display:block;width:15px;height:15px}',
    '.cnl-pen-open[aria-pressed="true"],.cnl-cursor-btn[aria-pressed="true"]{box-shadow:inset 0 0 0 2px #292664}',
    '.cnl-pen-menu{position:fixed;z-index:200000;',
    'background:#fff;border:1px solid rgba(41,38,100,.18);border-radius:12px;',
    'box-shadow:0 12px 32px rgba(23,20,60,.18);padding:10px;min-width:232px}',
    '.cnl-pen-menu[hidden]{display:none}',
    '.cnl-pen-row{display:flex;align-items:center;gap:7px;margin:0 0 8px}',
    '.cnl-pen-row:last-child{margin-bottom:0}',
    '.cnl-pen-name{font:600 11px/1 "Inter",sans-serif;letter-spacing:.04em;',
    'text-transform:uppercase;color:rgba(41,38,100,.62);width:64px;flex:none}',
    '.cnl-pen-dot{width:24px;height:24px;border-radius:50%;border:2px solid transparent;',
    'cursor:pointer;padding:0;flex:none;box-shadow:inset 0 0 0 1px rgba(23,20,60,.16)}',
    '.cnl-pen-dot[aria-pressed="true"]{border-color:#292664}',
    '.cnl-pen-tip{margin-left:auto;display:flex;align-items:center;gap:4px}',
    '.cnl-pen-tip button{width:20px;height:20px;border-radius:6px;cursor:pointer;',
    'border:1px solid rgba(41,38,100,.2);background:#fff;font:600 12px/1 "Inter",sans-serif;',
    'color:#292664;padding:0}',
    '.cnl-pen-tip button:disabled{opacity:.35;cursor:default}',
    '.cnl-pen-tip span{font:600 11px/1 "Inter",sans-serif;color:#292664;min-width:20px;text-align:center}',
    '.cnl-pen-acts{display:flex;gap:6px;border-top:1px solid rgba(41,38,100,.12);padding-top:8px;margin-top:9px}',
    '.cnl-pen-acts button{flex:1;padding:5px 6px;border-radius:8px;cursor:pointer;',
    'border:1px solid rgba(41,38,100,.2);background:#fff;font:600 11px/1.2 "Inter",sans-serif;color:#292664}',
    '.cnl-pen-acts button:disabled{opacity:.35;cursor:default}',
    '.cnl-pen-acts button.danger{color:#AF3E3E;border-color:rgba(175,62,62,.34)}'
  ].join('');
  document.head.appendChild(style);
}

function cnlInkLayer(cls) {
  const canvas = document.createElement('canvas');
  canvas.className = 'cnl-ink-layer ' + cls;
  canvas.setAttribute('aria-hidden', 'true');
  return canvas;
}

function cnlInkContext(event) {
  if (cnlInkState.tool) event.preventDefault();
}

function cnlInkOver(host, event) {
  if (!host || !event) return false;
  if (host === event.target || host.contains(event.target)) return true;
  const r = host.getBoundingClientRect();
  return event.clientX >= r.left && event.clientX < r.right
      && event.clientY >= r.top && event.clientY < r.bottom;
}

function cnlInkBindHost(host) {
  if (!host || host.cnlInkBound) return;
  host.cnlInkBound = true;
  const opts = { capture: true, passive: false };
  host.addEventListener('pointerdown', cnlInkDown, opts);
  host.addEventListener('pointerup', cnlInkUp, opts);
  host.addEventListener('pointercancel', cnlInkUp, opts);
  host.addEventListener('contextmenu', cnlInkContext, opts);
}

function cnlInkUnbindHost(host) {
  if (!host || !host.cnlInkBound) return;
  cnlInkBindMove(false);
  host.cnlInkBound = false;
  host.style.cursor = '';
  const opts = { capture: true };
  host.removeEventListener('pointerdown', cnlInkDown, opts);
  host.removeEventListener('pointerup', cnlInkUp, opts);
  host.removeEventListener('pointercancel', cnlInkUp, opts);
  host.removeEventListener('contextmenu', cnlInkContext, opts);
}

function cnlInkBindPen(pen) {
  if (!pen || pen.cnlInkBound) return;
  pen.cnlInkBound = true;
  const opts = { passive: false };
  pen.addEventListener('pointerdown', cnlInkDown, opts);
  pen.addEventListener('pointerup', cnlInkUp);
  pen.addEventListener('pointercancel', cnlInkUp);
  pen.addEventListener('contextmenu', cnlInkContext);
}

function cnlInkUnbindPen(pen) {
  if (!pen || !pen.cnlInkBound) return;
  cnlInkBindMove(false);
  pen.cnlInkBound = false;
  pen.removeEventListener('pointerdown', cnlInkDown);
  pen.removeEventListener('pointerup', cnlInkUp);
  pen.removeEventListener('pointercancel', cnlInkUp);
  pen.removeEventListener('contextmenu', cnlInkContext);
}

/* pointermove is non-passive so a stylus can preventDefault. Listening for it
   on the whole note while the pen is holstered is what made wheel scrolling
   wait on JS. Bind it only while a tool is up. */
function cnlInkBindMove(on) {
  const host = cnlInkState.host;
  const pen = cnlInkState.pen;
  const hostOpts = { capture: true, passive: false };
  if (on) {
    if (host && !host.cnlInkMove) {
      host.cnlInkMove = true;
      host.addEventListener('pointermove', cnlInkMove, hostOpts);
    }
    if (pen && !pen.cnlInkMove) {
      pen.cnlInkMove = true;
      pen.addEventListener('pointermove', cnlInkMove, { passive: false });
    }
    return;
  }
  if (host && host.cnlInkMove) {
    host.cnlInkMove = false;
    host.removeEventListener('pointermove', cnlInkMove, hostOpts);
  }
  if (pen && pen.cnlInkMove) {
    pen.cnlInkMove = false;
    pen.removeEventListener('pointermove', cnlInkMove);
  }
}

function cnlInkArmWindow(on) {
  if (on) {
    window.addEventListener('pointerup', cnlInkUp, true);
    window.addEventListener('pointercancel', cnlInkUp, true);
  } else {
    window.removeEventListener('pointerup', cnlInkUp, true);
    window.removeEventListener('pointercancel', cnlInkUp, true);
  }
}

function cnlInkAttach() {
  const paper = cnlInkSurface();
  if (!paper) return false;

  if (cnlInkState.host === paper && cnlInkState.pen && cnlInkState.pen.isConnected) {
    paper.appendChild(cnlInkState.pen);
    cnlInkBindHost(paper);
    cnlInkBindPen(cnlInkState.pen);
    if (cnlInkState.tool) cnlInkBindMove(true);
    cnlInkSyncLive();
    return true;
  }

  cnlInkStyle();
  // Park rather than tear down: a PDF column keeps a canvas on every page, and
  // removing the last one would wipe marks the reader can still see.
  cnlInkPark();

  let wash = paper.querySelector(':scope > .cnl-ink-wash');
  let pen = paper.querySelector(':scope > .cnl-ink-pen');
  if (!wash || !pen) {
    wash = cnlInkLayer('cnl-ink-wash');
    pen = cnlInkLayer('cnl-ink-pen');
    paper.insertBefore(wash, paper.firstChild);
  }
  // Pen last on every host, the way notes and snapshots already stack, so a PDF
  // picture or notebook sheet cannot sit on top of the live canvas.
  if (wash.parentNode !== paper) paper.insertBefore(wash, paper.firstChild);
  paper.appendChild(pen);

  if (cnlInkState.tool) pen.classList.add('cnl-ink-live');
  else pen.classList.remove('cnl-ink-live');
  wash.classList.toggle('cnl-ink-off', !cnlInkState.shown);
  pen.classList.toggle('cnl-ink-off', !cnlInkState.shown);

  cnlInkState.host = paper;
  cnlInkState.wash = wash;
  cnlInkState.pen = pen;
  cnlInkBindHost(paper);
  cnlInkBindPen(pen);
  if (cnlInkState.tool) cnlInkBindMove(true);
  cnlInkSyncLive();
  cnlInkWatchScroll(true);

  /* The render pass runs before the reader is on screen, so #paper measures zero at
     that point and a canvas sized from it would be one pixel square. Watching the
     element is what catches the size it reaches a frame later - and the same watch
     then covers every later reflow, which is most of them: the outline panel
     opening, the window resizing, the type scale stepping. */
  if (cnlInkState.observer) cnlInkState.observer.disconnect();
  if (typeof ResizeObserver === 'function') {
    cnlInkState.observer = new ResizeObserver(() => {
      clearTimeout(cnlInkState.sizeTimer);
      // Coalesced: a reflow fires this several times as the note settles, and only
      // the size it settles at is worth redrawing for.
      cnlInkState.sizeTimer = setTimeout(() => {
        if (cnlInkState.host) cnlInkResize();
      }, 60);
    });
    cnlInkState.observer.observe(paper);
  }

  cnlInkResize();
  return true;
}

function cnlInkPark() {
  cnlInkCancelPaint();
  cnlInkWatchScroll(false);
  const host = cnlInkState.host;
  if (host && host.classList && host.classList.contains('cnl-pdf-page')) {
    host.cnlInkStrokes = cnlInkState.strokes;
    host.cnlInkPw = cnlInkState.width;
    host.cnlInkReady = true;
  }
  cnlInkUnbindHost(host);
  cnlInkUnbindPen(cnlInkState.pen);
  cnlInkArmWindow(false);
  if (cnlInkState.observer) {
    cnlInkState.observer.disconnect();
    cnlInkState.observer = null;
  }
  cnlInkState.host = null;
  cnlInkState.wash = null;
  cnlInkState.pen = null;
}

function cnlInkDetachLayers() {
  cnlInkCancelPaint();
  cnlInkWatchScroll(false);
  cnlInkArmWindow(false);
  cnlInkUnbindHost(cnlInkState.host);
  cnlInkUnbindPen(cnlInkState.pen);
  ['wash', 'pen'].forEach(key => {
    const layer = cnlInkState[key];
    if (layer && layer.parentNode) layer.parentNode.removeChild(layer);
    cnlInkState[key] = null;
  });
  if (cnlInkState.observer) {
    cnlInkState.observer.disconnect();
    cnlInkState.observer = null;
  }
  cnlInkState.host = null;
}

/* The canvas is sized in device pixels and scaled back down in CSS, so a stroke is
   as sharp as the screen allows rather than as sharp as a CSS pixel. Everything
   above this line works in CSS pixels and never learns the ratio. */
function cnlInkVisible(paper) {
  const zoom = cnlCssZoom(paper) || 1;
  const rect = paper.getBoundingClientRect();
  const top = Math.max(0, Math.floor((0 - rect.top) / zoom));
  const bottom = Math.max(top + 1, Math.ceil((window.innerHeight - rect.top) / zoom));
  return { top, bottom, height: bottom - top };
}

function cnlInkSlice(paper, pageH) {
  // A short sheet is cheaper as one bitmap. A long chapter is not: two full-height
  // canvases are what made inked notes hitch on every wheel tick.
  if (!paper || paper.id !== 'paper' || pageH < window.innerHeight * 1.5) {
    return { top: 0, h: Math.max(1, pageH) };
  }
  const vis = cnlInkVisible(paper);
  const over = Math.max(vis.height, 720);
  const top = Math.max(0, vis.top - over);
  const bot = Math.min(pageH, vis.bottom + over);
  return { top, h: Math.max(1, bot - top) };
}

function cnlInkWatchScroll(on) {
  if (!on) {
    if (cnlInkState.scrollFn) {
      window.removeEventListener('scroll', cnlInkState.scrollFn, true);
      document.removeEventListener('scroll', cnlInkState.scrollFn, true);
      cnlInkState.scrollFn = null;
    }
    if (cnlInkState.scrollFrame) {
      cancelAnimationFrame(cnlInkState.scrollFrame);
      cnlInkState.scrollFrame = 0;
    }
    return;
  }
  if (cnlInkState.scrollFn) return;
  if (!cnlInkState.host || cnlInkState.host.id !== 'paper') return;
  cnlInkState.scrollFn = () => {
    if (cnlInkState.scrollFrame) return;
    cnlInkState.scrollFrame = requestAnimationFrame(() => {
      cnlInkState.scrollFrame = 0;
      cnlInkMaybeReslice();
    });
  };
  window.addEventListener('scroll', cnlInkState.scrollFn, { passive: true, capture: true });
  document.addEventListener('scroll', cnlInkState.scrollFn, { passive: true, capture: true });
}

function cnlInkMaybeReslice() {
  const paper = cnlInkState.host;
  if (!paper || paper.id !== 'paper') return;
  const vis = cnlInkVisible(paper);
  const top = cnlInkState.sliceTop || 0;
  const bot = top + (cnlInkState.sliceH || 0);
  if (vis.top >= top && vis.bottom <= bot) return;
  cnlInkResize();
}

function cnlInkHostBox(paper) {
  // Measuring with the canvases visible folds their own size into scrollHeight,
  // which then sizes them larger, which then reflows the text. Hide them for
  // the two reads so the box is the note, not the note plus its overlays.
  const observer = cnlInkState.observer;
  if (observer) observer.disconnect();
  const hidden = [];
  for (let i = 0; i < paper.children.length; i += 1) {
    const child = paper.children[i];
    if (child.classList && child.classList.contains('cnl-ink-layer')) {
      hidden.push([child, child.style.display]);
      child.style.display = 'none';
    }
  }
  const rect = paper.getBoundingClientRect();
  const zoom = cnlCssZoom(paper) || 1;
  const width = Math.max(1, Math.ceil(
    paper.scrollWidth || paper.clientWidth || (rect.width / zoom) || 1));
  const height = Math.max(1, Math.ceil(
    paper.scrollHeight || paper.offsetHeight || paper.clientHeight || (rect.height / zoom) || 1));
  hidden.forEach(pair => { pair[0].style.display = pair[1]; });
  if (observer && cnlInkState.host) observer.observe(cnlInkState.host);
  return { width, height };
}

function cnlInkResize() {
  const paper = cnlInkState.host;
  if (!paper) return;

  const box = cnlInkHostBox(paper);
  const width = box.width;
  const height = box.height;
  const slice = cnlInkSlice(paper, height);
  const ratio = cnlInkRatio(width, slice.h);

  cnlInkState.width = width;
  cnlInkState.height = height;
  cnlInkState.sliceTop = slice.top;
  cnlInkState.sliceW = width;
  cnlInkState.sliceH = slice.h;
  cnlInkRebase();

  [cnlInkState.wash, cnlInkState.pen].forEach(canvas => {
    cnlInkSizeCanvas(canvas, width, slice.h, ratio);
  });

  cnlInkRepaint();
}

/* Move the strokes from the width they were drawn at onto the width the page is
   now. A stroke is glued to the words rather than to the page, and the note reflows
   when its type size or the window changes, so without this the ink would sit where
   the words used to be.

   Only the width scales. A note grows taller as it reflows without its lines
   getting taller, so scaling by the height would stretch every stroke down the page.

   Idempotent: it is the distance from baseWidth that is applied, so being called
   twice at the same width does nothing the second time. That matters because the
   page is measured on render, on resize and again whenever the reader reflows it. */
function cnlInkRebase() {
  const width = cnlInkState.width;
  const base = cnlInkState.baseWidth;

  if (!width || width <= 1) return;
  if (!base || base <= 1) {
    // Nothing has been drawn at a known width yet - the first real measurement
    // becomes the base rather than scaling anything onto it.
    cnlInkState.baseWidth = width;
    return;
  }
  if (Math.abs(width - base) < 0.5) return;

  const factor = width / base;
  cnlInkState.baseWidth = width;
  if (!(factor > 0.2 && factor < 5)) return;

  const move = stroke => {
    stroke.w *= factor;
    stroke.pts.forEach(p => { p[0] *= factor; p[1] *= factor; });
  };
  cnlInkState.strokes.forEach(move);
  // The undo stack holds strokes that are not on the page, and they have to land on
  // the reflowed text too if they are put back.
  cnlInkState.undone.forEach(entry => move(entry.stroke));

  if (cnlInkState.strokes.length) {
    cnlInkState.dirty = true;
    cnlInkQueueSave();
  }
}

/* ---------- painting ---------- */

function cnlInkCancelPaint() {
  if (!cnlInkState.paintFrame) return;
  cancelAnimationFrame(cnlInkState.paintFrame);
  cnlInkState.paintFrame = 0;
}

function cnlInkFlushPaint() {
  cnlInkCancelPaint();
  cnlInkRepaint();
}

function cnlInkRepaint() {
  cnlInkPaint(cnlInkState.wash, true);
  cnlInkPaint(cnlInkState.pen, false);
}

function cnlInkPaint(canvas, wantWash) {
  if (!canvas) return;
  const ctx = cnlInk2d(canvas);
  if (!ctx) return;

  ctx.setTransform(1, 0, 0, 1, 0, 0);
  ctx.clearRect(0, 0, canvas.width, canvas.height);
  if (!cnlInkState.shown) return;
  cnlInkSyncCtx(canvas);

  const all = cnlInkState.live
    ? cnlInkState.strokes.concat([cnlInkState.live])
    : cnlInkState.strokes;

  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';

  all.forEach(stroke => {
    // A wash goes on the layer behind the text and everything else on the one in
    // front, which is the whole reason there are two.
    if (!!(stroke.hl && stroke.wash) !== wantWash) return;
    cnlInkDraw(ctx, stroke);
  });
}

/* Master writes ColorInt as #AARRGGBB. Canvas 8-digit hex is #RRGGBBAA, so a
   slate Fine stroke (#FF555879) painted red on PC. Six-digit #RRGGBB is already
   CSS and is left alone. */
function cnlInkCssColor(raw) {
  const s = String(raw || '').trim();
  if (!s) return '#555879';
  let hex = (s[0] === '#' ? s.slice(1) : s).toUpperCase();
  let alpha = '';
  if (/^[0-9A-F]{8}$/.test(hex)) {
    alpha = hex.slice(0, 2);
    hex = hex.slice(2);
  }
  if (/^[0-9A-F]{6}$/.test(hex)) {
    if (hex === 'FFD6BA') hex = 'CCFBFA';
    if (hex === 'E8A070') hex = 'B1E5E6';
    if (!alpha || parseInt(alpha, 16) >= 250) return '#' + hex;
    const r = parseInt(hex.slice(0, 2), 16);
    const g = parseInt(hex.slice(2, 4), 16);
    const b = parseInt(hex.slice(4, 6), 16);
    return 'rgba(' + r + ',' + g + ',' + b + ',' +
      (Math.round((parseInt(alpha, 16) / 255) * 1000) / 1000) + ')';
  }
  return s[0] === '#' ? s : s;
}

function cnlInkStrokeStyle(ctx, stroke) {
  ctx.strokeStyle = cnlInkCssColor(stroke.c);
  ctx.lineCap = 'round';
  ctx.lineJoin = 'round';
  ctx.lineWidth = cnlInkTipPx(stroke.w);
  // A wash is laid down with multiply so overlapping passes deepen the way a real
  // marker does, instead of the second pass hiding the first.
  ctx.globalCompositeOperation = (stroke.hl && stroke.wash) ? 'multiply' : 'source-over';
  ctx.globalAlpha = (stroke.hl && stroke.wash) ? 0.85 : 1;
}

function cnlInkDraw(ctx, stroke) {
  const pts = stroke.pts;
  if (!pts || !pts.length) return;

  ctx.save();
  cnlInkStrokeStyle(ctx, stroke);

  if (pts.length === 1) {
    ctx.beginPath();
    ctx.arc(pts[0][0], pts[0][1], cnlInkTipPx(stroke.w) / 2, 0, Math.PI * 2);
    ctx.fillStyle = cnlInkCssColor(stroke.c);
    ctx.fill();
    ctx.restore();
    return;
  }

  // Straight through the samples. Midpoint quadratics and predicted points were
  // rounding the line off the nib and then snapping it back on lift.
  ctx.beginPath();
  ctx.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length; i += 1) {
    ctx.lineTo(pts[i][0], pts[i][1]);
  }
  ctx.stroke();
  ctx.restore();
}

function cnlInkDrawLiveFrom(fromIndex) {
  const live = cnlInkState.live;
  if (!live || !live.pts || live.pts.length < 2) return;
  const start = Math.max(0, fromIndex);
  if (start >= live.pts.length - 1) return;
  const canvas = (live.hl && live.wash) ? cnlInkState.wash : cnlInkState.pen;
  const ctx = cnlInkSyncCtx(canvas);
  if (!ctx) return;
  ctx.save();
  cnlInkStrokeStyle(ctx, live);
  ctx.beginPath();
  ctx.moveTo(live.pts[start][0], live.pts[start][1]);
  for (let i = start + 1; i < live.pts.length; i += 1) {
    ctx.lineTo(live.pts[i][0], live.pts[i][1]);
  }
  ctx.stroke();
  ctx.restore();
}

/* ---------- input ---------- */

/* CSS zoom on the sheet scales getBoundingClientRect but not the canvas
   coordinate space the strokes are stored in. Walk ancestors so a zoomed
   notebook page and a zoomed note both map the nib onto the words. */
function cnlCssZoom(node) {
  let zoom = 1;
  let el = node;
  while (el && el.nodeType === 1) {
    let z = 0;
    try {
      const cs = getComputedStyle(el).zoom;
      if (cs && cs !== 'normal') z = Number(cs);
    } catch (_) {}
    if (!(z > 0)) z = Number(el.style && el.style.zoom) || 0;
    if (z > 0 && z !== 1) zoom *= z;
    el = el.parentElement;
  }
  return zoom > 0 ? zoom : 1;
}

function cnlInkPoint(event) {
  const box = cnlInkState.host || cnlInkState.pen;
  if (!box) return [0, 0, 1];
  const rect = box.getBoundingClientRect();
  const zoom = cnlCssZoom(box);
  return [
    (event.clientX - rect.left) / zoom,
    (event.clientY - rect.top) / zoom,
    typeof event.pressure === 'number' && event.pressure > 0 ? event.pressure : 1
  ];
}

function cnlInkDraws(event) {
  if(event.pointerType==='touch'&&(cnlPinchGesture||event.isPrimary===false))return false;
  if (!cnlInkState.tool) return false;
  // A resting palm is left to scroll. A stylus is sometimes reported as touch
  // in WebView2, so a contact with pressure still draws.
  if (event.pointerType === 'touch' && !(event.pressure > 0)) return false;
  return true;
}

function cnlInkDown(event) {
  if (!cnlInkDraws(event) || cnlInkIsChrome(event)) return;
  try { cnlInkEnsureSurface(); } catch (_) {}
  if (!cnlInkState.host || !cnlInkState.pen) return;
  if (!cnlInkOver(cnlInkState.host, event)) return;
  if (cnlInkState.ptr === event.pointerId && cnlInkState.live) return;
  event.preventDefault();

  const point = cnlInkPoint(event);
  cnlInkState.ptr = event.pointerId;
  try { cnlInkState.host.setPointerCapture(event.pointerId); } catch (_) {}
  try { cnlInkState.pen.setPointerCapture(event.pointerId); } catch (_) {}
  cnlInkArmWindow(true);

  if (cnlInkState.tool === 'eraser') {
    cnlInkState.live = null;
    cnlInkErase(point[0], point[1]);
    return;
  }

  const tool = CNL_INK_TOOLS[cnlInkState.tool];
  cnlInkState.live = {
    c: tool.color,
    w: cnlInkWidthFor(cnlInkState.tool),
    hl: tool.hl,
    wash: tool.wash,
    pts: [point]
  };
  cnlInkFlushPaint();
}

function cnlInkMove(event) {
  if (!cnlInkDraws(event)) return;

  if (cnlInkState.tool === 'eraser') {
    if (event.buttons) {
      const point = cnlInkPoint(event);
      cnlInkErase(point[0], point[1]);
    }
    return;
  }

  const live = cnlInkState.live;
  if (!live) return;
  event.preventDefault();

  // Coalesced events are the samples the browser buffered between frames, so a fast
  // stroke keeps the shape the pen actually made rather than the one two frames
  // apart suggest.
  let raw = [];
  try {
    if (typeof event.getCoalescedEvents === 'function') raw = event.getCoalescedEvents();
  } catch (_) { raw = []; }
  const batch = raw.length ? raw : [event];
  const from = live.pts.length - 1;

  batch.forEach(sample => {
    const point = cnlInkPoint(sample);
    const previous = live.pts[live.pts.length - 1];
    const dx = point[0] - previous[0];
    const dy = point[1] - previous[1];
    if (dx * dx + dy * dy >= CNL_INK_MIN_STEP * CNL_INK_MIN_STEP) live.pts.push(point);
  });

  // Paint the new segment now. Waiting a frame, then redrawing a guessed tip,
  // is what made the line lag and then change.
  if (live.pts.length > from + 1) cnlInkDrawLiveFrom(from);
}

function cnlInkUp(event) {
  cnlInkArmWindow(false);
  try { cnlInkState.host && cnlInkState.host.releasePointerCapture(event.pointerId); } catch (_) {}
  try { cnlInkState.pen && cnlInkState.pen.releasePointerCapture(event.pointerId); } catch (_) {}
  cnlInkState.ptr = null;

  const live = cnlInkState.live;
  cnlInkState.live = null;
  if (!live) return;

  cnlInkState.strokes.push(live);
  // A new mark is a new branch: what was undone before it can no longer be redone
  // onto a page that has moved on.
  cnlInkState.undone.length = 0;
  if (cnlInkState.strokes.length > CNL_INK_MAX_UNDO * 4) {
    cnlInkState.strokes.splice(0, cnlInkState.strokes.length - CNL_INK_MAX_UNDO * 4);
  }

  cnlInkState.dirty = true;
  cnlInkFlushPaint();
  cnlInkQueueSave();
  cnlInkPaintMenu();
}

/* Whole strokes, not pixels. A pixel eraser would have to rewrite the points of a
   stroke it clipped, which is neither what the phone does nor what a reader wants
   from a mark they drew in one motion. */
function cnlInkErase(x, y) {
  const reach = cnlInkWidthFor('eraser') / 2;
  let removed = false;

  for (let i = cnlInkState.strokes.length - 1; i >= 0; i -= 1) {
    if (cnlInkNear(cnlInkState.strokes[i], x, y, reach)) {
      cnlInkState.undone.push({ at: i, stroke: cnlInkState.strokes[i] });
      cnlInkState.strokes.splice(i, 1);
      removed = true;
    }
  }

  if (!removed) return;
  if (cnlInkState.undone.length > CNL_INK_MAX_UNDO) {
    cnlInkState.undone.splice(0, cnlInkState.undone.length - CNL_INK_MAX_UNDO);
  }
  cnlInkState.dirty = true;
  cnlInkRepaint();
  cnlInkQueueSave();
  cnlInkPaintMenu();
}

function cnlInkNear(stroke, x, y, reach) {
  const limit = reach + cnlInkTipPx(stroke.w) / 2;
  const pts = stroke.pts;
  if (pts.length === 1) {
    return Math.hypot(x - pts[0][0], y - pts[0][1]) <= limit;
  }
  for (let i = 0; i < pts.length - 1; i += 1) {
    if (cnlInkToSegment(x, y, pts[i], pts[i + 1]) <= limit) return true;
  }
  return false;
}

function cnlInkToSegment(px, py, a, b) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len = dx * dx + dy * dy;
  if (len < 0.0001) return Math.hypot(px - a[0], py - a[1]);
  let t = ((px - a[0]) * dx + (py - a[1]) * dy) / len;
  t = Math.max(0, Math.min(1, t));
  return Math.hypot(px - (a[0] + t * dx), py - (a[1] + t * dy));
}

/* ---------- undo, redo, clear ---------- */

function cnlInkUndo() {
  if (!cnlInkState.strokes.length) return;
  cnlInkState.undone.push({ at: cnlInkState.strokes.length - 1, stroke: cnlInkState.strokes.pop() });
  if (cnlInkState.undone.length > CNL_INK_MAX_UNDO) cnlInkState.undone.shift();
  cnlInkState.dirty = true;
  cnlInkRepaint();
  cnlInkQueueSave();
  cnlInkPaintMenu();
}

function cnlInkRedo() {
  const entry = cnlInkState.undone.pop();
  if (!entry) return;
  // Back where it was, so a stroke erased from under a later one returns beneath it
  // rather than on top.
  const at = Math.min(Math.max(0, entry.at), cnlInkState.strokes.length);
  cnlInkState.strokes.splice(at, 0, entry.stroke);
  cnlInkState.dirty = true;
  cnlInkRepaint();
  cnlInkQueueSave();
  cnlInkPaintMenu();
}

function cnlInkClear() {
  if (!cnlInkState.strokes.length) return;
  if (!window.confirm('Remove every mark on this note?')) return;
  cnlInkState.strokes = [];
  cnlInkState.undone = [];
  cnlInkState.dirty = true;
  cnlInkRepaint();
  cnlInkQueueSave();
  cnlInkPaintMenu();
}

/* ---------- the note's file ---------- */

function cnlInkQueueSave() {
  clearTimeout(cnlInkState.saveTimer);
  // A stroke is one decision and a pass over a paragraph is a dozen of them a second
  // apart; only the last needs to reach disk.
  cnlInkState.saveTimer = setTimeout(cnlInkSave, 900);
}

async function cnlInkSave() {
  clearTimeout(cnlInkState.saveTimer);
  const doc = cnlInkState.doc;
  const scope = cnlInkFileScope();
  if (!doc || !cnlInkState.dirty) return;

  const payload = {
    strokes: cnlInkState.strokes.map(s => ({
      c: cnlInkCssColor(s.c), w: s.w, hl: s.hl, wash: s.wash,
      // Rounded on the way out: a tenth of a pixel is past what any screen shows and
      // three decimals a point would double the file for nothing.
      pts: s.pts.map(p => [Math.round(p[0] * 10) / 10, Math.round(p[1] * 10) / 10,
        Math.round(p[2] * 100) / 100])
    })),
    pw: cnlInkState.width,
    ph: cnlInkState.height
  };

  try {
    // Scope is captured above: this save is often started on the way to another
    // surface, and reading cnlInkFileScope() after the await would file poster
    // marks under the note that is about to load.
    await cnlPostJson('/api/ink', { doc: doc, scope: scope, ink: payload });
    cnlInkState.dirty = false;
    cnlInkRememberHost();
  } catch (err) {
    // Left dirty on purpose, so the next stroke tries again rather than the page
    // quietly deciding the note was saved.
    cnlToast('Could not save your marks. They are still on screen.');
  }
}

async function cnlInkLoad(doc) {
  const token = ++cnlInkState.loadToken;
  cnlInkState.strokes = [];
  cnlInkState.undone = [];
  cnlInkState.live = null;
  cnlInkState.dirty = false;
  cnlInkRepaint();

  if (!doc) return;

  let payload = null;
  try {
    const res = await fetch('/api/ink?doc=' + encodeURIComponent(doc)
      + '&scope=' + encodeURIComponent(cnlInkFileScope()));
    // 404 is "nothing drawn yet", which is what most notes are.
    if (res.status === 404) {
      if (token === cnlInkState.loadToken) cnlInkRememberHost();
      return;
    }
    if (!res.ok) throw new Error(String(res.status));
    payload = await res.json();
  } catch (_) {
    if (token === cnlInkState.loadToken) cnlInkRememberHost();
    return;
  }

  // A second note opened while the first was still loading must not have the first
  // one's ink land on it.
  if (token !== cnlInkState.loadToken) return;
  // Drawn on while this fetch was in flight: keep those marks rather than
  // replacing them with a snapshot that does not include them.
  if (cnlInkState.dirty) return;

  const strokes = Array.isArray(payload && payload.strokes) ? payload.strokes : [];
  cnlInkState.strokes = strokes
    .filter(s => s && Array.isArray(s.pts) && s.pts.length)
    .map(s => ({
      c: cnlInkCssColor(s.c || '#555879'),
      w: Number(s.w) || 2,
      hl: !!s.hl,
      wash: !!s.wash,
      pts: s.pts.map(p => [Number(p[0]) || 0, Number(p[1]) || 0,
        typeof p[2] === 'number' ? p[2] : 1])
    }));

  // The width these coordinates were written at. Declaring it as the base and then
  // rebasing is what moves them onto the page as it is now - a different window, or
  // a different type size - rather than leaving them where the pixels used to be. A
  // record with no width stored is taken to have been drawn at the present one.
  const was = Number(payload && payload.pw);
  cnlInkState.baseWidth = (was > 1) ? was : cnlInkState.width;
  cnlInkRebase();

  // Opening a note is not an edit, whatever the rebase just had to move. The file
  // keeps the width it was written at, and the next real stroke saves the lot at
  // the width the page is then - so nothing is lost by not writing back here, and a
  // library browsed through would otherwise rewrite every note it opened.
  clearTimeout(cnlInkState.saveTimer);
  cnlInkState.dirty = false;

  cnlInkRepaint();
  cnlInkPaintMenu();
  cnlInkRememberHost();
}

function cnlInkRememberHost() {
  const host = cnlInkState.host;
  if (!host || !host.classList || !host.classList.contains('cnl-pdf-page')) return;
  host.cnlInkStrokes = cnlInkState.strokes;
  host.cnlInkPw = cnlInkState.width || host.cnlInkPw;
  host.cnlInkReady = true;
}

/* ---------- the pen menu ---------- */

function cnlInkHolster() {
  try {
    if (cnlInkState.tool) cnlInkApplyTool(null);
    cnlInkCloseMenus();
  } catch (_) {}
}

function cnlInkApplyTool(id) {
  cnlInkState.tool = id || null;
  if (cnlInkState.tool) cnlInkRememberTool(cnlInkState.tool);
  if (!cnlInkState.tool) {
    cnlInkState.live = null;
    cnlInkArmWindow(false);
    cnlInkBindMove(false);
  }
  document.body.classList.toggle('cnl-inking', !!cnlInkState.tool);
  if (cnlInkState.tool) {
    try {
      cnlInkSetScrollLight(false);
      cnlInkEnsureSurface();
      cnlInkBindMove(true);
    } catch (_) {}
  } else if (!cnlInkOverride && !(cnlInkState.strokes && cnlInkState.strokes.length)) {
    const paper = cnl$('#paper');
    if (paper && cnlInkState.host === paper) cnlInkDetachLayers();
    cnlInkSetScrollLight(true);
  }
  cnlInkSyncLive();
  cnl$$('.cnl-pen-wrap > .cnl-pen-open').forEach(button => {
    button.setAttribute('aria-pressed', cnlInkState.tool ? 'true' : 'false');
  });
  cnl$$('.cnl-cursor-btn').forEach(button => {
    button.setAttribute('aria-pressed', cnlInkState.tool ? 'false' : 'true');
  });
  cnlInkPaintMenu();
}

function cnlInkSetTool(id) {
  cnlInkApplyTool(id);
}

function cnlInkCloseMenus() {
  cnl$$('.cnl-pen-menu').forEach(menu => { menu.hidden = true; });
}

function cnlInkPlaceMenu(menu, button) {
  const r = button.getBoundingClientRect();
  menu.style.top = (r.bottom + 6) + 'px';
  menu.style.left = '8px';
  const width = menu.offsetWidth || 232;
  menu.style.left = Math.max(8, Math.min(
    r.right - width, window.innerWidth - width - 8)) + 'px';
}

function cnlInkToggleShown() {
  cnlInkState.shown = !cnlInkState.shown;
  cnl$$('.cnl-ink-layer').forEach(layer => {
    layer.classList.toggle('cnl-ink-off', !cnlInkState.shown);
  });
  if (!cnlInkState.shown && cnlInkState.tool) cnlInkApplyTool(null);
  cnlInkRepaint();
  cnlInkPaintMenu();
}

function cnlInkBuildMenu(menuId) {
  const menu = document.createElement('div');
  menu.className = 'cnl-pen-menu';
  menu.id = menuId || 'cnlPenMenu';
  menu.hidden = true;

  CNL_INK_FAMILIES.forEach(family => {
    const row = document.createElement('div');
    row.className = 'cnl-pen-row';

    const name = document.createElement('span');
    name.className = 'cnl-pen-name';
    name.textContent = family.label;
    row.appendChild(name);

    family.tools.forEach(id => {
      const tool = CNL_INK_TOOLS[id];
      const dot = document.createElement('button');
      dot.type = 'button';
      dot.className = 'cnl-pen-dot';
      dot.dataset.cnlTool = id;
      dot.style.background = tool.color;
      dot.title = family.label + ' \u00b7 ' + tool.label;
      dot.setAttribute('aria-label', family.label + ' ' + tool.label);
      dot.addEventListener('click', event => {
        event.preventDefault();
        event.stopPropagation();
        cnlInkApplyTool(id);
      });
      row.appendChild(dot);
    });

    const tip = document.createElement('div');
    tip.className = 'cnl-pen-tip';
    const down = document.createElement('button');
    down.type = 'button'; down.textContent = '\u2212';
    down.title = 'Thinner';
    down.addEventListener('click', event => {
      event.stopPropagation();
      cnlInkStepTip(family.key, -1);
    });
    const size = document.createElement('span');
    size.dataset.cnlTipFor = family.key;
    const up = document.createElement('button');
    up.type = 'button'; up.textContent = '+';
    up.title = 'Thicker';
    up.addEventListener('click', event => {
      event.stopPropagation();
      cnlInkStepTip(family.key, 1);
    });
    tip.append(down, size, up);
    row.appendChild(tip);

    menu.appendChild(row);
  });

  const eraserRow = document.createElement('div');
  eraserRow.className = 'cnl-pen-row';
  const eraserName = document.createElement('span');
  eraserName.className = 'cnl-pen-name';
  eraserName.textContent = 'Eraser';
  const eraserDot = document.createElement('button');
  eraserDot.type = 'button';
  eraserDot.className = 'cnl-pen-dot';
  eraserDot.dataset.cnlTool = 'eraser';
  eraserDot.style.background = CNL_INK_TOOLS.eraser.color;
  eraserDot.title = 'Eraser';
  eraserDot.setAttribute('aria-label', 'Eraser');
  eraserDot.addEventListener('click', event => {
    event.preventDefault();
    event.stopPropagation();
    cnlInkApplyTool('eraser');
  });
  eraserRow.append(eraserName, eraserDot);
  menu.appendChild(eraserRow);

  /* Marked by class rather than by id, because there is more than one of this menu
     on the page: the reader has one and a notebook has its own. Ids would have
     collided and cnlInkPaintMenu would have kept updating whichever came first. */
  const acts = document.createElement('div');
  acts.className = 'cnl-pen-acts';
  const undo = document.createElement('button');
  undo.type = 'button'; undo.className = 'cnl-pen-undo'; undo.textContent = 'Undo';
  undo.addEventListener('click', cnlInkUndo);
  const redo = document.createElement('button');
  redo.type = 'button'; redo.className = 'cnl-pen-redo'; redo.textContent = 'Redo';
  redo.addEventListener('click', cnlInkRedo);
  const hide = document.createElement('button');
  hide.type = 'button'; hide.className = 'cnl-pen-hide'; hide.textContent = 'Hide';
  hide.addEventListener('click', cnlInkToggleShown);
  const clear = document.createElement('button');
  clear.type = 'button'; clear.className = 'cnl-pen-clear danger';
  clear.textContent = 'Clear';
  clear.addEventListener('click', cnlInkClear);
  acts.append(undo, redo, hide, clear);
  menu.appendChild(acts);

  return menu;
}

function cnlInkStepTip(family, direction) {
  const ladder = CNL_INK_LADDERS[family];
  const current = cnlInkTips()[family];
  const at = ladder.indexOf(current);
  const next = ladder[Math.min(ladder.length - 1, Math.max(0, at + direction))];
  if (next === current) return;
  cnlInkSetTip(family, next);
  cnlInkPaintMenu();
  cnlInkSyncCursor();
}

/* Bring every pen menu on the page up to date with the one controller behind them.

   Every, not the one: the reader and a notebook each carry their own copy, and the
   tool, the nib sizes and what there is to undo are shared. Painting only the first
   would leave the notebook's menu showing the tool it had when it was built. */
function cnlInkPaintMenu() {
  const tips = cnlInkTips();

  cnl$$('.cnl-pen-menu').forEach(menu => {
    cnl$$('.cnl-pen-dot', menu).forEach(dot => {
      dot.setAttribute('aria-pressed', dot.dataset.cnlTool === cnlInkState.tool ? 'true' : 'false');
    });

    Object.keys(CNL_INK_LADDERS).forEach(family => {
      const ladder = CNL_INK_LADDERS[family];
      const at = ladder.indexOf(tips[family]);
      const label = cnl$('[data-cnl-tip-for="' + family + '"]', menu);
      if (label) label.textContent = String(tips[family]);
      const row = label && label.closest('.cnl-pen-tip');
      if (row) {
        const buttons = cnl$$('button', row);
        if (buttons[0]) buttons[0].disabled = at <= 0;
        if (buttons[1]) buttons[1].disabled = at >= ladder.length - 1;
      }
    });

    const undo = cnl$('.cnl-pen-undo', menu);
    if (undo) undo.disabled = !cnlInkState.strokes.length;
    const redo = cnl$('.cnl-pen-redo', menu);
    if (redo) redo.disabled = !cnlInkState.undone.length;
    const clear = cnl$('.cnl-pen-clear', menu);
    if (clear) clear.disabled = !cnlInkState.strokes.length;
    const hide = cnl$('.cnl-pen-hide', menu);
    if (hide) hide.textContent = cnlInkState.shown ? 'Hide' : 'Show';
  });
  const pillUndo = cnl$('#cnlInkUndoBtn');
  const pillRedo = cnl$('#cnlInkRedoBtn');
  if (pillUndo) pillUndo.disabled = !cnlInkState.strokes.length;
  if (pillRedo) pillRedo.disabled = !cnlInkState.undone.length;
}

/* One pen button with its menu, ready to be put in a toolbar.

   The reader's copy and the notebook's are the same control over the same
   controller; only where they hang differs. */
function cnlInkListenEscape() {
  if (cnlInkListenEscape.bound) return;
  cnlInkListenEscape.bound = true;
  document.addEventListener('keydown', event => {
    if (event.key === 'Escape') {
      if (!cnlInkState.tool && cnl$$('.cnl-pen-menu').every(m => m.hidden)) return;
      cnlInkApplyTool(null);
      cnlInkCloseMenus();
      return;
    }
    if (!event.ctrlKey && !event.metaKey) return;
    if (typeof cnlPageZoomTyping === 'function' && cnlPageZoomTyping(event.target)) return;
    const key = (event.key || '').toLowerCase();
    const redo = key === 'y' || (key === 'z' && event.shiftKey);
    const undo = key === 'z' && !event.shiftKey;
    if (!undo && !redo) return;
    event.preventDefault();
    event.stopImmediatePropagation();
    if (undo) cnlInkUndo();
    else cnlInkRedo();
  }, true);
}

function cnlInstallInkEditPills() {
  let row = cnl$('#cnlInkEditPills');
  if (!row) {
    row = document.createElement('div');
    row.id = 'cnlInkEditPills';
    const undo = document.createElement('button');
    undo.type = 'button';
    undo.id = 'cnlInkUndoBtn';
    const redo = document.createElement('button');
    redo.type = 'button';
    redo.id = 'cnlInkRedoBtn';
    row.append(undo, redo);
  }
  if (document.body && row.parentElement !== document.body) {
    document.body.appendChild(row);
  }
  const undo = cnl$('#cnlInkUndoBtn');
  const redo = cnl$('#cnlInkRedoBtn');
  cnlMarkPillIcon(undo, CNL_UNDO_ICON, 'Undo', 'Undo (Ctrl+Z)');
  cnlMarkPillIcon(redo, CNL_REDO_ICON, 'Redo', 'Redo (Ctrl+Y)');
  if (undo && undo.dataset.cnlBound !== '1') {
    undo.dataset.cnlBound = '1';
    undo.addEventListener('click', cnlInkUndo);
  }
  if (redo && redo.dataset.cnlBound !== '1') {
    redo.dataset.cnlBound = '1';
    redo.addEventListener('click', cnlInkRedo);
  }
  cnlInkPaintMenu();
}

function cnlPenControl(buttonId, menuId, buttonClass) {
  cnlInkStyle();
  cnlInkListenEscape();

  const wrap = document.createElement('span');
  wrap.className = 'cnl-pen-wrap';

  const button = document.createElement('button');
  button.type = 'button';
  button.id = buttonId;
  button.className = buttonClass + ' cnl-pen-open';
  button.title = 'Pen, highlighter and underliner.';
  button.setAttribute('aria-label', 'Pen');
  button.setAttribute('aria-pressed', 'false');
  cnlMarkStudyIcon(button, CNL_PEN_ICON, 'Pen');
  button.title = 'Pen, highlighter and underliner.';

  const cursor = document.createElement('button');
  cursor.type = 'button';
  cursor.className = buttonClass + ' cnl-cursor-btn';
  cursor.title = 'Cursor. Puts the pen away so you can scroll and select.';
  cursor.setAttribute('aria-label', 'Cursor');
  cursor.setAttribute('aria-pressed', 'true');
  cursor.innerHTML = cnlPngIcon('cursor');

  const menu = cnlInkBuildMenu(menuId);
  wrap.append(button, cursor, menu);

  button.addEventListener('click', event => {
    event.stopPropagation();
    cnl$$('.cnl-pen-menu').forEach(other => { if (other !== menu) other.hidden = true; });
    if (!cnlInkState.tool) cnlInkApplyTool(cnlInkLastTool());
    menu.hidden = !menu.hidden;
    if (!menu.hidden) {
      cnlInkPaintMenu();
      cnlInkPlaceMenu(menu, button);
    }
  });
  cursor.addEventListener('click', event => {
    event.stopPropagation();
    cnlInkApplyTool(null);
    cnlInkCloseMenus();
  });
  menu.addEventListener('click', event => event.stopPropagation());
  document.addEventListener('click', event => {
    if (event.target.closest && event.target.closest('.cnl-pen-wrap, .cnl-pen-menu')) return;
    menu.hidden = true;
  });

  return wrap;
}

function cnlInstallPenMenu() {
  if (cnl$('#cnlPenBtn')) return;
  const anchor = cnl$('#aiPosterTopBtn');
  const bar = anchor && anchor.parentNode;
  if (!bar) return;

  // The same class the neighbouring reader buttons carry, so it inherits their look
  // and their reader-only visibility rather than restating either.
  bar.insertBefore(
    cnlPenControl('cnlPenBtn', 'cnlPenMenu', 'study-top-btn reader-only'), anchor);
  if (!cnl$('#cnlNoteZoom')) {
    const zoom = cnlPageZoomControl('cnlNoteZoom', 'icon-btn reader-only');
    zoom.classList.add('reader-only');
    const before=cnl$('#cnlPenBtn');
    bar.insertBefore(zoom,before?.parentNode===bar ? before : null);
  }
  cnlInkPaintMenu();
}

function cnlInkSetScrollLight(on) {
  const paper = cnl$('#paper');
  if (paper) paper.classList.toggle('cnl-scroll-light', !!on);
}

/* Called after every render, which is also every time the note changes. */
function cnlInkOnRender() {
  // A note rendering behind a notebook must not drag the pen back onto it. The
  // reader is not on screen while a notebook is open, but it still re-renders on a
  // type change, and that would otherwise move the ink mid-page.
  if (cnlInkOverride) return;
  cnlInkStyle();
  const doc = cnlInkDoc();
  const paper = cnl$('#paper');
  const needsLayer = !!(cnlInkState.tool || (cnlInkState.strokes && cnlInkState.strokes.length));
  if (doc === cnlInkState.doc) {
    // Same note re-rendered - a type change, say. Keep a canvas only if there
    // is something to draw; otherwise leave the note cheap to scroll.
    if (needsLayer) {
      cnlInkSetScrollLight(false);
      if (!cnlInkAttach()) return;
      cnlInkRepaint();
    } else {
      if (paper && cnlInkState.host === paper) cnlInkDetachLayers();
      cnlInkSetScrollLight(true);
    }
    return;
  }
  // Whatever is still unsaved belongs to the note being left, not the one arriving.
  cnlInkSave();
  cnlInkState.doc = doc;
  if (paper && cnlInkState.host === paper) cnlInkDetachLayers();
  cnlInkSetScrollLight(true);
  Promise.resolve(cnlInkLoad(doc)).then(() => {
    if (cnlInkOverride || cnlInkState.doc !== doc) return;
    if (cnlInkState.tool || (cnlInkState.strokes && cnlInkState.strokes.length)) {
      cnlInkSetScrollLight(false);
      if (cnlInkAttach()) cnlInkRepaint();
    }
  });
}

let cnlInkResizeTimer = null;
window.addEventListener('resize', () => {
  clearTimeout(cnlInkResizeTimer);
  cnlInkResizeTimer = setTimeout(() => { if (cnlInkState.host) cnlInkResize(); }, 180);
});

// A page closed mid-stroke should still have its marks. The debounce is the normal
// path; this is the one that catches a window shut two hundred milliseconds after
// the last line.
window.addEventListener('beforeunload', () => {
  if (!cnlInkState.dirty || !cnlInkState.doc) return;
  try {
    navigator.sendBeacon('/api/ink', new Blob([JSON.stringify({
      doc: cnlInkState.doc,
      scope: cnlInkFileScope(),
      ink: { strokes: cnlInkState.strokes, pw: cnlInkState.width, ph: cnlInkState.height }
    })], { type: 'application/json' }));
  } catch (_) {}
});

function cnlCanvasAllowed() {
  if (document.body.classList.contains('view-reader')) return true;
  const home = cnl$('#homeScreen');
  if (!home) return false;
  if (home.dataset.cnlHome === CNL_HOME_PDF && cnlPdfState && cnlPdfState.doc) return true;
  if (home.dataset.cnlHome === CNL_HOME_NOTEBOOK && cnlNbState && cnlNbState.open) return true;
  return false;
}

function cnlCanvasSet(on) {
  const want = !!on && cnlCanvasAllowed();
  document.body.classList.toggle('cnl-canvas-mode', want);
  requestAnimationFrame(() => {
    try { window.dispatchEvent(new Event('resize')); } catch (_) {}
    try { if (cnlInkState.host) cnlInkResize(); } catch (_) {}
  });
}

function cnlCanvasEnterButton(id, btnClass) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.id = id;
  btn.className = (btnClass || 'study-top-btn') + ' cnl-canvas-enter';
  btn.textContent = 'Canvas';
  btn.title = 'Fill the window with the page, pen, page options and outline.';
  btn.addEventListener('click', event => {
    event.preventDefault();
    event.stopPropagation();
    cnlCanvasSet(true);
  });
  return btn;
}

function cnlCanvasExitButton(id, btnClass) {
  const btn = document.createElement('button');
  btn.type = 'button';
  btn.id = id;
  btn.className = (btnClass || 'study-top-btn') + ' cnl-canvas-exit';
  btn.textContent = 'Exit canvas';
  btn.title = 'Leave canvas mode.';
  btn.addEventListener('click', event => {
    event.preventDefault();
    event.stopPropagation();
    cnlCanvasSet(false);
  });
  return btn;
}

function cnlInstallCanvasMode() {
  if (cnl$('#cnlCanvasEnterBtn')) return;
  const bar = cnl$('.reader-header-actions');
  if (!bar) return;
  bar.append(
    cnlCanvasEnterButton('cnlCanvasEnterBtn', 'study-top-btn reader-only'),
    cnlCanvasExitButton('cnlCanvasExit', 'study-top-btn reader-only')
  );
}

/* The notes header auto-hides after ~200px of scroll down (initTopbarAutoHide
   in the app HTML). When it is gone, the header itself has pointer-events:none,
   so a mouseenter on .app-header never fires. A document mousemove watches the
   top ~48px (36px bar plus slop) and the fixed chrome on that row - Outline,
   Aa, and ink pills if they exist - and asks the same applyHidden path the
   scroll handler uses to show the bar. Leaving the region re-hides only if
   scroll still wants it hidden; hovering the bar itself keeps it visible. */
function cnlInstallTopbarHoverReveal() {
  if (window.cnlTopbarHoverRevealInstalled) return;
  window.cnlTopbarHoverRevealInstalled = true;

  const HIT = 48;
  const CHROME = '.app-header, #cnlTypeBtn';

  function pointerInTop(e) {
    if (e && typeof e.clientY === 'number' && e.clientY <= HIT) return true;
    const t = e && e.target;
    return !!(t && t.closest && t.closest(CHROME));
  }

  function apply(inTop) {
    if (inTop === !!window.cnlTopbarPointerInTop) return;
    window.cnlTopbarPointerInTop = !!inTop;
    if (typeof window.cnlApplyTopbarHidden === 'function') {
      window.cnlApplyTopbarHidden();
      return;
    }
    const header = cnl$('.app-header');
    if (inTop) {
      if (header) header.classList.remove('cnl-topbar-hidden');
      document.body.classList.remove('cnl-topbar-hidden');
      return;
    }
    const y = Math.max(
      (document.documentElement && document.documentElement.scrollTop) || 0,
      (document.body && document.body.scrollTop) || 0,
      window.scrollY || 0
    );
    if (y > 200) {
      if (header) header.classList.add('cnl-topbar-hidden');
      document.body.classList.add('cnl-topbar-hidden');
    }
  }

  document.addEventListener('mousemove', function (e) {
    apply(pointerInTop(e));
  }, true);
  document.addEventListener('mouseout', function (e) {
    if (e.relatedTarget) return;
    apply(false);
  }, true);
}

function cnlInit() {
  window.cnlRefreshFlashcardCounts = async () => {};
  try { cnlInstallInkEditPills(); } catch (_) {}
  cnlInstallOutlineButton();
  cnlInstallPosterButtons();
  cnlInstallMoreMenu();
  cnlInstallAiNoteSave();
  cnlInstallPenMenu();
  try { cnlInstallInkEditPills(); } catch (_) {}
  cnlInkListenEscape();
  cnlInstallSlidesButton();
  cnlInstallStudyIcons();
  cnlInstallCanvasMode();
  cnlMoveSidebarToggle();
  cnlInstallOutlineButton();
  cnlInstallTypeMenu();
  cnlWatchHomeBack();
  cnlWatchGoHome();
  try { cnlInstallPdfPagePills(); } catch (_) {}
  cnlInstallTopbarHoverReveal();
  cnlStopNativeDrags();
  cnlNoteZoomApply();

  const observer = new MutationObserver(() => cnlTagCards());
  ['#subjectGrid', '#chapterGrid'].forEach(sel => {
    const el = cnl$(sel);
    if (el) observer.observe(el, { childList: true });
  });
  cnlWatchSubjectScreen();
cnlInstallDeepHeadingNavigation();
  cnlPaintNewNoteButtons();
  cnlTagCards();
}

// Not deferred to DOMContentLoaded. This script is spliced into a <script> that
// sits inside <body>, so document.body already exists, and applying the classes
// now puts them on body before the first note is painted - waiting would let the
// reader flash in the wrong typography on every launch.
cnlNoteZoomLoad();
window.addEventListener('wheel', cnlPageZoomWheel, { passive: false, capture: true });
document.addEventListener('keydown', cnlPageZoomKeys, true);

cnlApplyPrefs();
cnlWatchViewClasses();
// Not awaited. The defaults are already on the page, so the reader is usable at
// once and whatever the user chose last lands a moment later.
cnlLoadPrefs();
// Installed now for the same reason: the first note can be rendered long before
// DOMContentLoaded handlers run. The assignment reaches the app's own scope -
// this payload is a nested IIFE, so renderDocumentBlob resolves outward.
cnlWatchRender();
cnlWatchH1SectionView();
cnlWatchAppView();
cnlWatchSidebarToggleLabel();
cnlWatchSubjectScreen();
cnlInstallDeepHeadingNavigation();
// Wrapped here for the same reason. The library load that renders the home tab is
// a fetch, so it cannot run until this synchronous payload has finished, and the
// wrapper is in place before the first render rather than after it.
cnlWatchHomeScreen();
// Built here rather than at DOMContentLoaded: #homeScreen is already in the markup
// above, and waiting would let the app's own home tab paint in full before the
// landing hides it - a visible jump on every launch.
cnlInstallHome();
cnlInstallTopbarHoverReveal();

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
    "function setAppView(view){",
    # Retitled so the left ☰ keeps saying Open menu after the page relabels it.
    "function updateReaderSidebarToggle(){",
    "function openSubjectScreen(subject){",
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
    # Slides are generated and stored through the snapshot's own machinery: which
    # heading is being read, the text it resolves to, the provider call, and the
    # file a snapshot is kept in. These live in the AI module's own closure, which
    # this payload is spliced in after, so html_transform exports them on window
    # from inside it - and that export line names each of them. A rename would
    # therefore throw at page load rather than only when Slides is pressed, which
    # is worse, not better, so each is anchored here as well.
    "function cnlReadingScopeDescriptor(){",
    "function aiPosterScopeDescriptor(",
    "async function aiResolveStudyMaterial(kind){",
    "async function aiCallSelectedProvider(",
    "function aiGetActiveKey(",
    "function aiProviderLabel(",
    "async function aiSavePosterPayload(",
    "async function aiLoadSavedPosterForDescriptor(",
    "async function aiGenerate(kind,opts={}){",
    "function aiRenderQuiz(data){",
    "function aiCurrentSourceRecord(){",
    "function aiSelectTool(kind){",
    "function aiPopulateScopeSelect(){",
    "async function aiLoadSavedFlashcardsForDescriptor(descriptor=null){",
    "function aiGetFlashcardLibrary(){",
)
