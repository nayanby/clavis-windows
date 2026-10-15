"""Consumer Cortex study navigation adapted to the desktop DOM."""

STUDY_BRIDGE_JS = r"""
window.cnlGenerateTopicQuiz = async function(keyword, count, depth) {
  if(!aiGetActiveKey('quiz'))throw new Error('Save your quiz API key in AI Settings first.');
  const prompt=aiBuildPrompt('quiz','Create original practice questions about: '+keyword,
    {count:Number(count)||8,depth});
  const data=await aiCallSelectedProvider(prompt,QUIZ_SCHEMA,'quiz');
  if(!Array.isArray(data.questions)||!data.questions.length)throw new Error('No questions were generated.');
  const row={folder:'AI Practice',document:keyword,headingText:'Practice: '+keyword,
    questions:data.questions,madeAt:Date.now()};
  const res=await fetch('/api/saved-quiz',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(row)});
  if(!res.ok)throw new Error('Could not save the generated quiz.');
  return {...row,studyLabel:keyword};
};
window.cnlStartLibraryCards = function(entries, label) {
  const lib = aiGetFlashcardLibrary();
  const cards = [];
  entries.forEach(entry => {
    if (!entry.key) return;
    lib[entry.key] = entry;
    (entry.data?.cards || []).forEach(card => cards.push({
      ...card, _libraryEntryKey:entry.key,
      _sourceDocument:entry.documentName, _sourceFolder:entry.folderName
    }));
  });
  aiSetFlashcardLibrary(lib);
  aiFlashcardReviewMode = 'due';
  aiFlashcardSession = null;
  aiRenderFlashcards({cards,aggregateRange:'all',aggregateLabel:label}, {
    preserve:false, saved:true, descriptor:{scopeKey:'library-review',scopeLabel:label}
  });
  aiFlashcardSession.aggregateRange = 'all';
};
const cnlOriginalPersistCards=aiPersistCurrentFlashcardSession;
aiPersistCurrentFlashcardSession=async function(){
  await cnlOriginalPersistCards();
  if(!aiFlashcardSession?.aggregateRange)return;
  const keys=new Set(aiFlashcardSession.data.cards.map(card=>card._libraryEntryKey));
  const lib=aiGetFlashcardLibrary();
  const decks=Array.from(keys,key=>lib[key]).filter(Boolean);
  try{
    const res=await fetch('/api/study-pack',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:'flashcards',decks})});
    if(!res.ok)throw new Error('Could not save flashcard review progress.');
  }catch(error){console.warn(error);window.cnlToast?.('Review saved locally; could not sync the deck file.');}
};
"""

STUDY_NAV_JS = r"""
const cnlStudyStyle=document.createElement('style');
cnlStudyStyle.textContent=`
.cnl-study-setup{display:grid;gap:14px;max-width:720px;padding:20px;border-radius:16px;background:#fff;border:1px solid #d9e1ec}
.cnl-study-setup[hidden],.cnl-tab-list[hidden]{display:none!important}
.cnl-study-field{display:grid;gap:7px;font-weight:600}
.cnl-study-select{padding:10px;border:1px solid #b9c7db;border-radius:9px;background:#fff;color:#23354f;font:inherit;width:100%}
.cnl-study-select[multiple]{min-height:90px}
.cnl-study-actions{display:flex;gap:10px;flex-wrap:wrap}
.cnl-study-mount{max-width:900px}.cnl-study-mount>.folder-btn{margin-bottom:14px}
.cnl-question-source{display:block;color:#516781;margin-bottom:12px}
`;
document.head.appendChild(cnlStudyStyle);
const cnlQbankSelection = {mode:'choice',exam:'',subjects:[],topics:[],count:'8',depth:'standard',session:'',source:'notes',keyword:''};

function cnlStudyField(host, label, values, selected, multi, onChange) {
  const wrap=document.createElement('label');
  wrap.className='cnl-study-field';
  const text=document.createElement('span'); text.textContent=label;
  const select=document.createElement('select');
  select.className='cnl-study-select'; select.multiple=!!multi;
  if(multi) select.size=Math.min(6,Math.max(2,values.length));
  values.forEach(([value,title])=>{
    const option=document.createElement('option'); option.value=value; option.textContent=title;
    option.selected=multi ? selected.includes(value) : value===selected;
    select.appendChild(option);
  });
  select.addEventListener('change',()=>onChange(multi
    ? Array.from(select.selectedOptions,option=>option.value) : select.value));
  wrap.append(text,select);host.appendChild(wrap);return select;
}

function cnlStudyButton(host,label,action,primary=false) {
  const button=document.createElement('button');button.type='button';
  button.className='folder-btn'+(primary?' primary':'');button.textContent=label;
  button.addEventListener('click',action);host.appendChild(button);return button;
}

function cnlStudyExit(pageId, action) {
  const page=cnl$('#'+pageId);
  const mount=cnlStudyMountFor(pageId);
  mount.replaceChildren();
  cnlStudyButton(mount,'Back to setup',()=>{cnlRestoreStudyResult();mount.replaceChildren();action();});
  page.querySelector('.cnl-study-setup').hidden=true;
  page.querySelector('.cnl-tab-list').hidden=true;
  cnlMountStudyResult(mount);
}

cnlPaintFlashPage = async function() {
  const page=cnl$('#cnlFlashPage'); if(!page) return;
  cnlRestoreStudyResult();
  cnlStudyMountFor('cnlFlashPage').replaceChildren();
  const setup=page.querySelector('.cnl-study-setup'); setup.hidden=false;setup.replaceChildren();
  const list=page.querySelector('.cnl-tab-list');list.hidden=false;
  cnlListHint(list,'Loading saved cards…');
  const by=await cnlFlashDecksByFolder();
  const names=Object.keys(by).sort((a,b)=>a.localeCompare(b));
  let selected='';
  const stats=document.createElement('p');setup.appendChild(stats);
  function entries(){return selected ? (by[selected]?.entries||[]) : names.flatMap(name=>by[name].entries);}
  function paintStats(){
    const cards=entries().flatMap(entry=>entry.data?.cards||[]);
    const now=Date.now();
    const due=cards.filter(card=>card.review?.state==='new' || !card.review?.due || Number(card.review.due)<=now).length;
    const fresh=cards.filter(card=>!card.review || card.review.state==='new').length;
    stats.textContent=cards.length+' cards · '+due+' due · '+fresh+' new';
  }
  cnlStudyField(setup,'Subject',[['','All subjects'],...names.map(name=>[name,name])],'',false,
    value=>{selected=value;paintStats();});
  const actions=document.createElement('div');actions.className='cnl-study-actions';setup.appendChild(actions);
  cnlStudyButton(actions,'Review due cards',()=>{
    const chosen=entries();
    if(!chosen.length){cnlToast('No saved flashcards for this subject yet.');return;}
    cnlStudyExit('cnlFlashPage',cnlPaintFlashPage);
    window.aiSetInterfaceMode?.('flashcards');
    window.cnlStartLibraryCards(chosen,selected||'All subjects');
  },true);
  cnlStudyButton(actions,'Flashcard settings',cnlOpenFsrsPanel);
  paintStats();
  cnlListHint(list,names.length ? 'Review uses your saved cards and spaced repetition schedule. Create cards from a note in the reader.' : 'No saved flashcards yet. Open a note and choose Flashcards to create them.');
};

function cnlQuestionExam(question,row) {return String(question.exam||row.exam||'').trim();}
function cnlFilteredQuestions(rows,state) {
  const seen=new Set(), questions=[];
  rows.forEach(row=>{
    if(state.subjects.length&&!state.subjects.includes(row.folder||'Unfiled')) return;
    if(state.topics.length&&!state.topics.includes(row.document||'')) return;
    (row.questions||[]).forEach(question=>{
      if(state.exam&&cnlQuestionExam(question,row).toLowerCase()!==state.exam.toLowerCase()) return;
      if(state.session&&String(question.session||row.session||'')!==state.session) return;
      const id=question.sourceId||JSON.stringify([question.question,question.options]);
      if(seen.has(id))return;seen.add(id);
      questions.push({...question,exam:cnlQuestionExam(question,row),session:question.session||row.session,
        chapter:question.chapter||row.document,subject:question.subject||row.folder});
    });
  });
  return questions;
}
function cnlSampleQuestions(questions,count,random=Math.random) {
  const copy=questions.slice();
  for(let i=copy.length-1;i>0;i--){const j=Math.floor(random()*(i+1));[copy[i],copy[j]]=[copy[j],copy[i]];}
  return count==='all' ? copy : copy.slice(0,Number(count)||8);
}

cnlPaintQuizPage = async function() {
  const page=cnl$('#cnlQuizPage');if(!page)return;
  cnlRestoreStudyResult();cnlStudyMountFor('cnlQuizPage').replaceChildren();
  const setup=page.querySelector('.cnl-study-setup');setup.hidden=false;setup.replaceChildren();
  const list=page.querySelector('.cnl-tab-list');list.hidden=false;
  cnlListHint(list,'Loading saved questions…');
  const pack=await cnlFetchStudyPack('quizzes');
  if(!pack){cnlListHint(list,'Could not load saved questions. Please reopen Qbank to retry.');return;}
  const rows=pack.quizzes||[];
  const state=cnlQbankSelection;
  if(state.mode==='create'&&state.count==='all')state.count='8';
  function paint(){
    setup.replaceChildren();list.replaceChildren();
    if(state.mode==='choice'){
      cnlStudyButton(setup,'Solve',()=>{state.mode='solve';paint();},true);
      cnlStudyButton(setup,'Create',()=>{state.mode='create';if(state.count==='all')state.count='8';state.subjects=[];state.topics=[];paint();});
      cnlListHint(list,'Solve saved questions without generating new ones, or create a quiz from your notes.');return;
    }
    cnlStudyButton(setup,'Back',()=>{state.mode='choice';paint();});
    const solving=state.mode==='solve';
    const title=document.createElement('h3');title.textContent=solving?'Solve questions':'Create questions';setup.appendChild(title);
    const exams=Array.from(new Set(['INI-SS',...rows.flatMap(row=>(row.questions||[]).map(q=>cnlQuestionExam(q,row)))]))
      .filter(Boolean).sort();
    if(solving){
      cnlStudyField(setup,'Exam',[['','All exams'],...exams.map(exam=>[exam,exam])],state.exam,false,value=>{
        state.exam=value;state.subjects=[];state.topics=[];state.session='';paint();});
      const sessions=Array.from(new Set(cnlFilteredQuestions(rows,{...state,subjects:[],topics:[],session:''})
        .map(q=>q.session).filter(Boolean))).sort();
      if(state.exam&&sessions.length)cnlStudyField(setup,'Exam session',[['','All sessions'],...sessions.map(s=>[s,s])],state.session,false,
        value=>{state.session=value;state.subjects=[];state.topics=[];paint();});
    }
    if(!solving)cnlStudyField(setup,'Mode',[['notes','From my notes'],['everywhere','Topic / keyword']],state.source,false,value=>{state.source=value;paint();});
    if(!solving&&state.source==='everywhere'){
      const label=document.createElement('label');label.className='cnl-study-field';
      const text=document.createElement('span');text.textContent='Topic / keyword';
      const input=document.createElement('input');input.className='cnl-study-select';input.value=state.keyword;
      input.addEventListener('input',()=>{state.keyword=input.value;});label.append(text,input);setup.appendChild(label);
    }
    const available=solving ? rows.filter(row=>cnlFilteredQuestions([row],{...state,subjects:[],topics:[]}).length) : [];
    const subjects=solving ? Array.from(new Set(available.map(row=>row.folder||'Unfiled'))).sort() : cnlLibraryFolders();
    if(solving||state.source==='notes')cnlStudyField(setup,'Subjects (select one or more)',subjects.map(name=>[name,name]),state.subjects,true,value=>{
      state.subjects=value;state.topics=[];paint();});
    if((solving||state.source==='notes')&&state.subjects.length===1){
      const subject=state.subjects[0];
      const topics=solving ? Array.from(new Set(available.filter(row=>(row.folder||'Unfiled')===subject).map(row=>row.document))).filter(Boolean).sort()
        : cnlH1LibraryRecords().filter(row=>row.folderName===subject).map(row=>row.displayName||row.fileName);
      cnlStudyField(setup,'Topics (leave empty for all)',topics.map(topic=>{
        if(!solving)return [topic,topic];
        const selectedRows=available.filter(row=>row.folder===subject&&row.document===topic);
        const all=cnlFilteredQuestions(selectedRows,{subjects:[],topics:[],exam:'',session:state.session});
        const ini=all.filter(q=>q.exam.toUpperCase()==='INI-SS').length;
        const count=cnlFilteredQuestions(selectedRows,{...state,topics:[]}).length;
        return [topic,topic+' ('+count+' questions; INI-SS '+ini+', other '+(all.length-ini)+')'];
      }),state.topics,true,value=>{state.topics=value;paint();});
    }
    const questions=cnlFilteredQuestions(rows,state);
    cnlStudyField(setup,'Number of questions',[
      ...(solving?[['all','All questions ('+questions.length+')']]:[]),
      ...[5,8,12,20].map(n=>[String(n),String(n)])],state.count,false,value=>{state.count=value;});
    if(!solving) cnlStudyField(setup,'Depth',[
      ['basic','Basic'],['standard','Standard'],['advanced','Advanced'],['ini_ss','INI-SS']
    ],state.depth,false,value=>{state.depth=value;});
    const action=cnlStudyButton(setup,solving?'Start quiz':'Create quiz',async()=>{
      if(!state.subjects.length&&(solving?!state.exam:state.source==='notes')){cnlToast('Choose a subject or an exam first.');return;}
      if(solving){
        const pool=cnlFilteredQuestions(rows,state);
        if(!pool.length){cnlToast('No saved questions match this selection.');return;}
        cnlStudyExit('cnlQuizPage',cnlPaintQuizPage);
        window.aiSetInterfaceMode?.('quiz');
        const label=[state.exam,state.session,...state.subjects,...state.topics].filter(Boolean).join(' · ');
        window.aiRenderQuiz({questions:cnlSampleQuestions(pool,state.count),studyLabel:label||'Qbank'});
      }else{
        if(state.source==='everywhere'){
          if(!state.keyword.trim()){cnlToast('Enter a topic first.');return;}
          action.disabled=true;action.textContent='Creating quiz…';
          try{
            const row=await window.cnlGenerateTopicQuiz(state.keyword.trim(),state.count,state.depth);
            cnlStudyExit('cnlQuizPage',cnlPaintQuizPage);window.aiSetInterfaceMode?.('quiz');window.aiRenderQuiz(row);
          }catch(error){cnlToast(error.message||'Could not create quiz.');}
          finally{action.disabled=false;action.textContent='Create quiz';}
          return;
        }
        if(!window.aiGetActiveKey?.('quiz')){cnlToast('Save your quiz API key in AI Settings first.');return;}
        action.disabled=true;
        const picked={subjects:state.subjects.slice(),topics:state.topics.slice(),count:state.count,depth:state.depth};
        try{
          const count=cnl$('#aiQuizCount'),depth=cnl$('#aiQuizDepth');
          if(count)count.value=picked.count;if(depth)depth.value=picked.depth;
          await cnlRunLibraryH1('quiz',record=>picked.subjects.includes(record.folderName)
            &&(!picked.topics.length||picked.topics.includes(record.displayName||record.fileName)),picked);
          cnlSetTab('quiz');
        }finally{action.disabled=false;}
      }
    },true);
    cnlListHint(list,solving ? questions.length+' saved questions available.'
      : state.source==='everywhere' ? 'Creates original practice questions using your configured quiz provider, then saves them in Qbank.'
      : 'Creates and saves quizzes for uncovered headings in the selected notes using your configured quiz provider.');
  }
  paint();
};
"""
