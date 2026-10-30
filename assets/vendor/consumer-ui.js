/* Consumer artwork and control semantics for static and lazily built UI. */
(() => {
  'use strict';
  const icons = {
    headerBackBtn:'back', headerHomeBtn:'home', readerSidebarToggle:'outline',
    cnlMenuBtn:'menu', cnlTypeBtn:'text_size', cnlPosterTypeBtn:'text_size',
    cnlMoreBtn:'more', aiSavedPosterBtn:'saved', aiPosterTopBtn:'snapshot',
    aiFlashcardsTopBtn:'flashcards', aiQuizTopBtn:'quiz', cnlSlidesTopBtn:'book',
    cnlPenBtn:'pen', cnlPosterPenBtn:'pen', cnlPdfPenBtn:'pen', cnlNbPenBtn:'pen',
    cnlInkUndoBtn:'undo', cnlInkRedoBtn:'redo', cnlOutlineBtn:'outline',
    cnlRapidBack:'back', cnlPdfBack:'back', cnlNbBack:'back',
    cnlRapidRefresh:'refresh', cnlPdfRefresh:'refresh', cnlNbRefresh:'refresh',
    cnlLibraryRefresh:'refresh', cnlPerfRefresh:'refresh', cnlPdfOutline:'outline',
    cnlPdfPrev:'left', cnlPdfNext:'right', cnlNbPrev:'left', cnlNbNext:'right',
    cnlSlidePrev:'left', cnlSlideNext:'right', aiModalClose:'close',
    aiSourceClose:'close', aiFlashcardSettingsGear:'settings',
    aiPosterClose:'close', aiPosterSave:'save', aiPosterChatToggle:'chat',
    cnlCanvasEnterBtn:'expand', cnlPdfCanvasEnter:'expand', cnlNbCanvasEnter:'expand'
  };
  const labelled = {
    aiPosterClose:'close', aiPosterSave:'save', aiPosterPrint:'pdf',
    aiPosterChatToggle:'chat', cnlPosterPdfBtn:'pdf', cnlPosterReviewBtn:'done',
    cnlTopReadBtn:'done', cnlTopReadUndo:'undo', cnlPosterReviewUndo:'undo',
    cnlAiReviewBtn:'done', cnlAiReviewUndo:'undo', saveGeneratedAiDocxBtn:'save',
    createWithAiHomeBtn:'create', aiSettingsHomeBtn:'settings',
    uploadDocumentHomeBtn:'upload', createFolderHomeBtn:'folder',
    refreshServerLibraryBtn:'refresh', aiViewSavedPosterBtn:'saved',
    aiCreateQuizBtn:'quiz', generateCreateAiNoteBtn:'create',
    aiPrimaryGenerateBtn:'create', cnlCanvasEnterBtn:'expand',
    cnlCanvasExit:'expand', cnlPdfCanvasEnter:'expand', cnlNbCanvasEnter:'expand'
  };
  function image(name) {
    const img = document.createElement('img');
    img.className = 'cnl-ui-icon';
    img.src = '/icons/consumer/art_' + name + '.png';
    img.alt = '';
    img.setAttribute('aria-hidden','true');
    img.draggable = false;
    return img;
  }
  function paint(button, name, iconOnly) {
    const marker = button.querySelector(':scope > .cnl-ui-icon');
    const url = '/icons/consumer/art_' + name + '.png';
    button.classList.add(iconOnly ? 'cnl-ui-icon-button' : 'cnl-ui-label-button');
    if (iconOnly) {
      button.classList.remove('cnl-ui-label-button');
      // Legacy toolbar rules set ID-specific sizes. A single inline geometry
      // prevents those older rules from shrinking individual controls.
      for (const [key,value] of Object.entries({width:'36px',height:'36px','min-width':'36px','min-height':'36px',flex:'0 0 36px',padding:'6px','box-sizing':'border-box'})) {
        if (button.style.getPropertyValue(key)!==value) button.style.setProperty(key,value,'important');
      }
    }
    if (!button.getAttribute('aria-label')) {
      button.setAttribute('aria-label', button.title || button.textContent.trim() || name.replaceAll('_',' '));
    }
    if (marker?.getAttribute('src') === url) return;
    if (iconOnly) {
      if (!button.title) button.title = button.getAttribute('aria-label');
      button.replaceChildren(image(name));
    } else {
      // Labels may be replaced with progress text by the action itself.
      marker?.remove();
      button.querySelector(':scope > span[aria-hidden="true"]')?.remove();
      button.prepend(image(name));
    }
  }
  function refresh() {
    for (const [id,name] of Object.entries(icons)) {
      const button = document.getElementById(id);
      if (button) paint(button,name,true);
    }
    for (const [id,name] of Object.entries(labelled)) {
      if (icons[id]) continue;
      const button = document.getElementById(id);
      if (button) paint(button,name,false);
    }
    document.querySelectorAll('.cnl-cursor-btn').forEach(b=>paint(b,'cursor',true));
    document.querySelectorAll('.cnl-pen-open').forEach(b=>paint(b,'pen',true));
    document.querySelectorAll('.cnl-pen-name').forEach(label=>{
      if (label.querySelector('.cnl-ui-icon')) return;
      const name=({Pen:'pen',Highlighter:'highlighter',Underliner:'underliner',Eraser:'eraser'})[label.textContent.trim()];
      if (name) label.prepend(image(name));
    });
    // Only chrome buttons are eligible; document text and colour swatches are untouched.
    document.querySelectorAll('.icon-btn,.ai-modal-close,.cnl-save-menu button,.cnl-pen-acts button').forEach(button=>{
      if (icons[button.id] || labelled[button.id] || button.closest('.doc-root')) return;
      if (button.matches('.cnl-pen-dot,.cnl-heading-toggle')) return;
      const label = (button.getAttribute('aria-label') || button.title || button.textContent).trim().toLowerCase();
      let name;
      if (/^close|^cancel/.test(label)) name='close';
      else if (/^back|^previous/.test(label)) name='back';
      else if (/^next/.test(label)) name='right';
      else if (/^refresh/.test(label)) name='refresh';
      else if (/^undo/.test(label)) name='undo';
      else if (/^redo/.test(label)) name='redo';
      else if (/^outline|^contents|show or hide.*outline/.test(label)) name='outline';
      else if (/^image|save as image/.test(label)) name='image';
      else if (/^pdf|^save as pdf/.test(label)) name='pdf';
      else if (/^word document/.test(label)) name='book';
      else if (/^settings|flashcard settings/.test(label)) name='settings';
      if (name) paint(button,name,button.matches('.icon-btn,.ai-modal-close') || label.startsWith('image'));
    });
  }
  let queued = false;
  function schedule() {
    if (queued) return;
    queued = true;
    requestAnimationFrame(()=>{ queued=false;refresh(); });
  }
  function ready() {
    refresh();
    new MutationObserver(records=>{
      if (records.some(record=>!record.target.closest?.('.doc-root') &&
          [...record.addedNodes,...record.removedNodes].some(node=>node.nodeType!==1 || !node.matches('.cnl-ui-icon')))) schedule();
    }).observe(document.body,{childList:true,subtree:true});
  }
  if (document.readyState==='loading') document.addEventListener('DOMContentLoaded',ready);
  else ready();
})();
