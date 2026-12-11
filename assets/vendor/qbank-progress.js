/* Saved Qbank attempts use original answer indices and independent bookmarks. */
(() => {
 'use strict';
 const Q=window.cnlQbank={banks:{},active:null};let queue=Promise.resolve();
 const el=(tag,text,cls)=>{const node=document.createElement(tag);if(text!=null)node.textContent=text;if(cls)node.className=cls;return node;};
 const button=(host,label,run,primary=false)=>{const b=el('button',label,'folder-btn'+(primary?' primary':''));b.type='button';b.onclick=run;host.append(b);return b;};
 const error=message=>window.cnlToast?.(message)||console.warn(message);
 Q.key=row=>JSON.stringify(row.sourceBankId?['master',row.sourceBankId]:[row.folder||'',row.document||'',row.headingText||'']);
 Q.questionKey=(row,index)=>String(row.questions[index]?.id||row.questions[index]?.sourceId||'index:'+index);
 Q.signature=row=>{let hash=2166136261;const value=JSON.stringify((row.questions||[]).map(q=>[q.question,q.options,q.correctIndex,q.answerReviewRequired]));for(let i=0;i<value.length;i++){hash^=value.charCodeAt(i);hash=Math.imul(hash,16777619);}return 'v1:'+row.questions.length+':'+(hash>>>0).toString(16);};
 Q.entry=row=>Q.banks[Q.key(row)]||{bookmarks:[],attempt:null};
 Q.attempt=row=>{const attempt=Q.entry(row).attempt;return attempt?.signature===Q.signature(row)?attempt:null;};
 Q.marked=row=>{const marks=new Set(Q.entry(row).bookmarks||[]);return row.questions.map((_,i)=>i).filter(i=>marks.has(Q.questionKey(row,i)));};
 Q.load=async()=>{await queue;const response=await fetch('/api/qbank-progress',{cache:'no-store'});if(!response.ok)throw Error('Could not load Qbank progress. Try again.');const data=await response.json();Q.banks=data.banks||{};return data;};
 Q.send=(row,payload)=>{
   const work=queue.then(async()=>{const response=await fetch('/api/qbank-progress',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({bank:Q.key(row),...payload})});
     const data=await response.json();if(!response.ok)throw Error(data.error||'Could not save Qbank progress.');Q.banks[Q.key(row)]=data.entry;return data;});
   queue=work.catch(()=>{});return work;
 };
 Q.confirmRetry=(row,after)=>{
   const dialog=el('dialog',null,'cnl-study-editor');dialog.setAttribute('aria-label','Retry Qbank');
   dialog.append(el('h2','Retry Qbank'),el('p','Reset this bank’s answers, paused progress and result? Your bookmarks will be kept.'));
   const actions=el('div',null,'cnl-study-editor-actions');button(actions,'Cancel',()=>dialog.close());
   const retry=button(actions,'Retry',async()=>{retry.disabled=true;try{await Q.send(row,{op:'retry'});dialog.close();after?.();}catch(e){error(e.message);retry.disabled=false;}},true);
   dialog.append(actions);dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
 };
 Q.decorate=(tile,row,open,refresh)=>{
   tile.dataset.qbankTile=Q.key(row);const attempt=Q.attempt(row);
   if(attempt){
     const status=el('p',attempt.status==='submitted'?`Result: ${attempt.score} / ${attempt.total}${attempt.total?' · '+Math.round(100*attempt.score/attempt.total)+'%':''}`:`Paused · ${attempt.answers.filter(a=>a!==null).length} / ${row.questions.length} answered`,'cnl-qbank-status');tile.append(status);
     if(attempt.status==='submitted')button(tile,'Review',event=>{event.stopPropagation();open({review:true});}).classList.add('cnl-qbank-review-button');
   }
   tile.tabIndex=0;tile.setAttribute('role','button');tile.setAttribute('aria-description','Open Qbank. Long press or right click to retry.');
   let timer=null,suppress=0,start=null;
   const cancel=()=>{clearTimeout(timer);timer=null;};
   const retry=()=>{cancel();suppress=Date.now()+1500;Q.confirmRetry(row,refresh);};
   tile.addEventListener('pointerdown',event=>{if(event.button!==0||event.target.closest('button'))return;start=[event.clientX,event.clientY];timer=setTimeout(retry,650);});
   tile.addEventListener('pointermove',event=>{if(start&&Math.hypot(event.clientX-start[0],event.clientY-start[1])>10)cancel();});
   for(const name of ['pointerup','pointercancel','pointerleave'])tile.addEventListener(name,cancel);
   tile.addEventListener('contextmenu',event=>{event.preventDefault();retry();});
   tile.addEventListener('click',event=>{if(Date.now()<suppress){event.preventDefault();event.stopImmediatePropagation();return;}if(event.target.closest('button'))return;open({review:attempt?.status==='submitted'});});
   tile.addEventListener('keydown',event=>{if(event.target!==tile)return;if(event.key==='Enter'||event.key===' '){event.preventDefault();open({review:attempt?.status==='submitted'});}if(event.key==='ContextMenu'||(event.shiftKey&&event.key==='F10')){event.preventDefault();retry();}});
 };
 const gradable=q=>!q.answerReviewRequired&&Number.isInteger(q.correctIndex)&&q.correctIndex>=0&&q.correctIndex<(q.options||[]).length;
 Q.exportQuestionPng=(row,index,answer)=>{
   const question=row.questions[index], width=1080, padding=54;
   const canvas=document.createElement('canvas');
   const ctx=canvas.getContext('2d');
   if(!ctx){error('PNG export is unavailable.');return;}
   const blocks=[];
   const add=(text,size,color,gap,bold=false)=>{
     const font=(bold?'700 ':'400 ')+size+'px Arial, sans-serif';
     ctx.font=font;
     const lines=[];
     for(const paragraph of String(text||'').split('\n')){
       let line='';
       for(const word of paragraph.trim().split(/\s+/)){
         const candidate=line?line+' '+word:word;
         if(line&&ctx.measureText(candidate).width>width-2*padding){lines.push(line);line=word;}
         else line=candidate;
       }
       if(line)lines.push(line);
     }
     if(lines.length)blocks.push({lines,font,size,color,gap});
   };
   add(row.document||row.headingText||'Qbank',32,'#292664',24,true);
   add('Question '+(index+1)+' of '+row.questions.length,23,'#536284',25);
   add(question.question,30,'#22242e',24,true);
   question.options.forEach((option,i)=>add(String.fromCharCode(65+i)+'. '+option,27,
     answer&&gradable(question)&&i===question.correctIndex?'#175537':'#22242e',12,
     answer&&gradable(question)&&i===question.correctIndex));
   if(answer){
     const explanation=document.createElement('div');
     window.cnlRenderQbankExplanation(explanation,question,gradable(question));
     add('Answer and explanation',28,'#292664',18,true);
     const text=Array.from(explanation.querySelectorAll('h1,h2,h3,h4,p,li,tr'))
       .filter(node=>!node.querySelector('h1,h2,h3,h4,p,li,tr'))
       .map(node=>node.matches('tr')?Array.from(node.cells,cell=>cell.textContent.trim()).join(' | '):
         (node.matches('li')?'• ':'')+node.textContent.trim()).join('\n');
     add(text||question.explanation||question.answerText,25,'#22242e',16);
   }
   const height=2*padding+blocks.reduce((sum,block)=>sum+block.lines.length*Math.ceil(block.size*1.42)+block.gap,0);
   if(height>16000){error('This question is too long for one PNG.');return;}
   canvas.width=width;canvas.height=height;
   ctx.fillStyle='#fff';ctx.fillRect(0,0,width,height);
   ctx.fillStyle='#292664';ctx.fillRect(0,0,width,14);
   let y=padding;
   ctx.textBaseline='top';
   for(const block of blocks){
     ctx.font=block.font;ctx.fillStyle=block.color;
     for(const line of block.lines){ctx.fillText(line,padding,y,width-2*padding);y+=Math.ceil(block.size*1.42);}
     y+=block.gap;
   }
   canvas.toBlob(blob=>{
     if(!blob){error('Could not create the question image.');return;}
     const url=URL.createObjectURL(blob),link=document.createElement('a');
     link.href=url;link.download='Cortex-Qbank-'+(index+1)+(answer?'-Answer.png':'-Question.png');
     document.body.append(link);link.click();link.remove();
     setTimeout(()=>URL.revokeObjectURL(url),30000);
   },'image/png');
 };
 function offlineQuiz(){
   const {title,questions}=JSON.parse(document.getElementById('qbank-data').textContent);
   const heading=document.querySelector('h1'), body=document.querySelector('main');
   const status=document.getElementById('progress'), previous=document.getElementById('previous'), next=document.getElementById('next');
   const answers=Array(questions.length).fill(null);
   let index=0;
   heading.textContent=title;
   document.title=title;
   const make=(tag,text)=>{const node=document.createElement(tag);node.textContent=text;return node;};
   function paint(){
     const question=questions[index];
     body.replaceChildren(make('h2',question.question));
     status.textContent=(index+1)+' / '+questions.length+' · '+answers.filter(answer=>answer!==null).length+' answered';
     previous.disabled=index===0;
     next.disabled=index===questions.length-1;
     question.options.forEach((option,i)=>{
       const button=make('button',String.fromCharCode(65+i)+'. '+option);
       button.type='button';
       button.disabled=answers[index]!==null||!question.gradable;
       if(answers[index]!==null){
         if(question.gradable&&i===question.correct)button.className='correct';
         else if(i===answers[index])button.className='incorrect';
       }
       button.onclick=()=>{answers[index]=i;paint();};
       body.append(button);
     });
     if(answers[index]!==null){
       const explanation=document.createElement('section');
       explanation.innerHTML=question.explanation;
       body.append(explanation);
     }else if(!question.gradable){
       const reveal=make('button','Show explanation');
       reveal.onclick=()=>{answers[index]=-1;paint();};body.append(reveal);
     }
   }
   previous.onclick=()=>{index--;paint();};
   next.onclick=()=>{index++;paint();};
   paint();
 }
 Q.exportHtml=row=>{
   const title=[row.document,row.headingText].filter(Boolean).join(' · ')||'Qbank';
   const data=JSON.stringify({title,questions:row.questions.map(question=>{
     const box=document.createElement('div');
     window.cnlRenderQbankExplanation(box,question,gradable(question));
     return {question:question.question,options:question.options,correct:question.correctIndex,
       gradable:gradable(question),explanation:box.innerHTML};
   })}).replace(/</g,'\\u003c');
   const html='<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'+
     '<meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; base-uri \'none\'; form-action \'none\'">'+
     '<style>body{max-width:780px;margin:2rem auto;padding:0 1rem;font:16px/1.55 system-ui;color:#252540}button{font:inherit;padding:.55rem .8rem;border:1px solid #c8c7d8;border-radius:6px;background:#f4f3f9;color:inherit}main>button{display:block;width:100%;text-align:left;margin:.5rem 0}button:disabled{opacity:.85}.correct{background:#e3f5e7}.incorrect{background:#fae8e8}section{margin-top:1rem;padding:1rem;border:1px solid #d9d6e6;border-radius:8px}nav{display:flex;gap:1rem;align-items:center}table{border-collapse:collapse}td,th{border:1px solid #d9d6e6;padding:.35rem}</style>'+
     '<h1></h1><nav aria-label="Question navigation"><button id="previous">Previous</button><span id="progress" role="status"></span><button id="next">Next</button></nav><main></main>'+
     '<script type="application/json" id="qbank-data">'+data+'<\/script><script>('+offlineQuiz.toString()+')();<\/script></html>';
   const link=document.createElement('a');
   const url=URL.createObjectURL(new Blob([html],{type:'text/html;charset=utf-8'}));
   link.href=url;link.download=(title.replace(/[<>:"/\\|?*]/g,' ').trim().slice(0,120)||'Qbank')+'.html';
   document.body.append(link);link.click();link.remove();
   setTimeout(()=>URL.revokeObjectURL(url),30000);
 };
 function markButton(host,row,index){
   const b=button(host,'',async()=>{b.disabled=true;try{const marked=!(Q.entry(row).bookmarks||[]).includes(Q.questionKey(row,index));await Q.send(row,{op:'bookmark',question:Q.questionKey(row,index),marked});paint();}catch(e){error(e.message);}finally{b.disabled=false;}});
   const paint=()=>{const marked=(Q.entry(row).bookmarks||[]).includes(Q.questionKey(row,index));b.textContent=marked?'★ Bookmarked':'☆ Bookmark';b.setAttribute('aria-pressed',String(marked));};paint();return b;
 }
 Q.leave=callback=>{
   const session=Q.active;if(!session||session.review||!session.dirty){Q.active=null;callback();return;}
   const dialog=el('dialog',null,'cnl-study-editor');dialog.setAttribute('aria-label','Leave Qbank');
   dialog.append(el('h2','Leave Qbank'),el('p','Pause to save your answers and position, or exit without saving changes to this attempt. Bookmarks are kept.'));
   const actions=el('div',null,'cnl-study-editor-actions');button(actions,'Continue solving',()=>dialog.close());
   button(actions,'Exit without saving',()=>{Q.active=null;dialog.close();callback();});
   const pause=button(actions,'Pause and save',async()=>{pause.disabled=true;try{await session.save('paused');Q.active=null;dialog.close();callback();}catch(e){error(e.message);pause.disabled=false;}},true);
   dialog.append(actions);dialog.onclose=()=>dialog.remove();document.body.append(dialog);dialog.showModal();
 };
 document.addEventListener('click',event=>{
   if(!Q.active||event.defaultPrevented)return;
   const target=event.target.closest?.('#cnlTabBar .cnl-tab,.cnl-drawer-row,#headerBackBtn,#headerHomeBtn,#cnlQuizPage .cnl-study-mount > .folder-btn');
   if(!target)return;
   if(Q.active.saving){event.preventDefault();event.stopImmediatePropagation();error('Saving Qbank progress…');return;}
   if(Q.active.review||!Q.active.dirty){Q.active=null;return;}
   event.preventDefault();event.stopImmediatePropagation();Q.leave(()=>target.click());
 },true);
 window.addEventListener('beforeunload',event=>{if(Q.active?.dirty){event.preventDefault();event.returnValue='';}});
 window.cnlRenderSavedQbank=async(row,options={})=>{
   const area=document.getElementById('aiResultArea');if(!area)return;
   const attempt=Q.attempt(row),questions=row.questions,signature=Q.signature(row);
   const startIndex=Number.isInteger(options.startIndex)&&questions[options.startIndex]?options.startIndex:null;
   const session={row,review:!!options.review||attempt?.status==='submitted',dirty:false,
     answers:attempt?[...attempt.answers]:questions.map(()=>null),index:startIndex??attempt?.index??0,
     id:attempt?.id||crypto.randomUUID(),signature};
   Q.active=session;
   const wrap=el('div',null,'ai-quiz cnl-qbank-session');area.replaceChildren(wrap);
   const exit=()=>{Q.active=null;options.onExit?.();};
   const result=()=>({score:questions.reduce((sum,q,i)=>sum+(gradable(q)&&session.answers[i]===q.correctIndex?1:0),0),total:questions.filter(gradable).length});
   session.save=async status=>{if(session.saving)throw Error('Saving Qbank progress…');session.saving=true;wrap.inert=true;const stats=result();let saved;
     try{saved=await Q.send(row,{op:'attempt',attempt:{id:session.id,signature:session.signature,answers:[...session.answers],index:session.index,status,...stats}});session.dirty=false;}
     finally{session.saving=false;wrap.inert=false;}
     if(status==='submitted'&&saved.newSubmission&&stats.total)fetch('/api/study-attempt',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({correct:stats.score,total:stats.total,label:[row.folder,row.document,row.headingText].join(' · ')})}).catch(()=>{});
     return saved;
   };
   function renderQuestionCard(index,review){
     const q=questions[index],chosen=session.answers[index],card=el('section',null,review?'cnl-qbank-review-card':'cnl-qbank-question-card');
     const group=el('div',null,'cnl-qbank-question-group');group.append(card);
     const tools=el('div',null,'cnl-qbank-tools');tools.append(el('span','Question '+(index+1)+' of '+questions.length));
     const origin=row.questionOrigins?.[index];markButton(tools,origin?.row||row,origin?.index??index);
     button(tools,'Question PNG',()=>Q.exportQuestionPng(row,index,false));
     if(review||chosen!==null)button(tools,'Answer PNG',()=>Q.exportQuestionPng(row,index,true));
     card.append(tools);
     card.append(el('div',q.question,'ai-quiz-question'));
     const order=q.options.map((_,i)=>i);
     let seed=2166136261;
     for(const char of (session.id+':'+index))seed=Math.imul(seed^char.charCodeAt(0),16777619);
     for(let i=order.length-1;i>0;i--){seed^=seed<<13;seed^=seed>>>17;seed^=seed<<5;const j=(seed>>>0)%(i+1);[order[i],order[j]]=[order[j],order[i]];}
     if(review)card.append(el('p',chosen===null?'Your answer: Not answered':chosen===-1?'Reviewed as recall':'Your answer: '+String.fromCharCode(65+order.indexOf(chosen))+'. '+q.options[chosen],'cnl-qbank-your-answer'));
     const opts=el('div',null,'ai-quiz-options');
     order.forEach((i,position)=>{const b=el('button',String.fromCharCode(65+position)+'. '+q.options[i],'ai-quiz-opt');b.type='button';b.dataset.optionIndex=String(i);b.disabled=review||chosen!==null||!gradable(q);
       if(chosen!==null||review){if(gradable(q)&&i===q.correctIndex)b.classList.add('correct');else if(i===chosen)b.classList.add('incorrect');if(i===chosen)b.dataset.candidateAnswer='true';}
       b.onclick=()=>{if(session.answers[index]!==null)return;session.answers[index]=i;session.dirty=true;render();};opts.append(b);});card.append(opts);
     if(review||chosen!==null){const explanation=el('section',null,'ai-quiz-explain');explanation.setAttribute('aria-label','Explanation');window.cnlRenderQbankExplanation(explanation,{...q,options:order.map(i=>q.options[i]),correctIndex:order.indexOf(q.correctIndex)},gradable(q));group.append(explanation);}
     if(!review&&!gradable(q)&&chosen===null)button(card,'Show answer and mark reviewed',()=>{session.answers[index]=-1;session.dirty=true;render();});
     if(!review&&!row.readOnly)window.cnlAddSavedQuizEditor?.(card,q,row,index,()=>{session.signature=Q.signature(row);session.answers[index]=null;session.id=crypto.randomUUID();session.dirty=true;render();});
     return group;
   }
   function review(){
     delete wrap.dataset.solving;
     wrap.replaceChildren();const toolbar=el('div',null,'cnl-qbank-tools');button(toolbar,options.bookmarksOnly?'Back to bookmarks':'Back to Qbank',exit);wrap.append(toolbar);
     button(toolbar,'Export offline HTML',()=>Q.exportHtml(row));
     const stored=Q.attempt(row);
     if(stored?.status==='submitted'&&!options.bookmarksOnly)wrap.append(el('h2',`Result: ${stored.score} / ${stored.total}`));
     (options.questionIndices||(startIndex===null?questions.map((_,i)=>i):[startIndex])).forEach(i=>wrap.append(renderQuestionCard(i,true)));
     requestAnimationFrame(()=>wrap.scrollIntoView({block:'start',behavior:'instant'}));
   }
   function final(){
     delete wrap.dataset.solving;
     wrap.replaceChildren();session.review=true;const stats=result();wrap.append(el('h2',`Result: ${stats.score} / ${stats.total}`,'ai-quiz-final-score'));
     wrap.append(el('p',stats.total?Math.round(100*stats.score/stats.total)+'% correct':'Recall review complete'));
     button(wrap,'Review answers',review,true);button(wrap,'Back to Qbank',exit);
     button(wrap,'Export offline HTML',()=>Q.exportHtml(row));
     requestAnimationFrame(()=>wrap.scrollIntoView({block:'start',behavior:'instant'}));
   }
   function render(){
     wrap.dataset.solving='';
     wrap.replaceChildren();const actions=el('div',null,'cnl-qbank-tools');
     const pause=button(actions,'Pause',async()=>{pause.disabled=true;try{await session.save('paused');exit();}catch(e){error(e.message);pause.disabled=false;}});
     button(actions,'Exit without saving',()=>{if(!session.saving)exit();});wrap.append(actions);
     const progress=el('nav',null,'cnl-qbank-progress-strip');progress.setAttribute('aria-label','Question progress');
     for(let i=Math.max(0,session.index-12);i<Math.min(questions.length,session.index+13);i++){
       const dot=button(progress,String(i+1),()=>{session.index=i;session.dirty=true;render();});
       dot.setAttribute('aria-label','Go to question '+(i+1));
       if(i===session.index)dot.setAttribute('aria-current','step');
       if(session.answers[i]!==null)dot.dataset.answered='';
     }
     wrap.append(progress,renderQuestionCard(session.index,false));
     button(actions,'Export offline HTML',()=>Q.exportHtml(row));
     const nav=el('div',null,'ai-quiz-nav');const previous=button(nav,'Previous',()=>{session.index--;session.dirty=true;render();});previous.disabled=session.index===0;
     if(session.index<questions.length-1){const next=button(nav,'Next',()=>{session.index++;session.dirty=true;render();},true);next.disabled=session.answers[session.index]===null;}
     else{const submit=button(nav,'Submit',async()=>{submit.disabled=true;try{await session.save('submitted');final();}catch(e){error(e.message);submit.disabled=false;}},true);submit.disabled=session.answers.some(answer=>answer===null);}
     wrap.append(nav);
     requestAnimationFrame(()=>wrap.scrollIntoView({block:'start',behavior:'instant'}));
   }
   if(session.review)review();else render();
 };
 const style=el('style');style.textContent=`
 .cnl-qbank-tools{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:14px}.cnl-qbank-tools>span{flex:1}
 .cnl-qbank-status{font:600 14px/1.4 system-ui,sans-serif;color:#365c80;margin:8px 0}
 body #cnlQuizPage [data-qbank-tile]>.cnl-qbank-status{grid-column:2;grid-row:2!important;margin:0!important;padding:3px 0!important;border:0;background:transparent;font:600 14px/1.4 system-ui,sans-serif!important;text-transform:none!important}
 body #cnlQuizPage [data-qbank-tile]>.cnl-qbank-review-button{grid-column:2;grid-row:3!important;justify-self:start;width:auto!important;min-width:90px!important;max-width:100%;padding:7px 14px!important;margin:4px 0 0!important;display:inline-flex;justify-content:center;font:600 13px/1.4 system-ui,sans-serif;text-transform:none}
 .cnl-qbank-session{scroll-margin-top:70px}
 .cnl-qbank-question-group{margin:16px 0;min-width:0}
 .cnl-qbank-question-card,.cnl-qbank-review-card{box-sizing:border-box;width:100%;padding:20px;border:1px solid #d6def1;border-radius:14px;background:#fff;margin:0}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation{box-sizing:border-box;width:80%;max-width:80%;min-width:0;margin:16px auto 0!important;padding:20px!important;border:1px solid #d6def1!important;border-radius:14px!important;background:#fff!important;box-shadow:0 4px 16px rgba(41,38,100,.08)!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation,body .ai-quiz .ai-quiz-explain .cnl-notes-explanation{font-size:15px!important}
 body .ai-quiz .ai-quiz-explain p{margin:0 0 5px!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation :is(h3,h4,p.boldside1,p.boldside2,p.boldside3,p.boldside4){font-family:"Averia Serif Libre",serif!important;font-size:15px!important;font-weight:700!important;line-height:1.2!important;color:#5C3A52!important;text-transform:uppercase!important;background:none!important;border:0!important;border-bottom:1.333333px solid #D9D9D9!important;border-radius:0!important;padding:0 0 2px!important;margin:16px 0 3px!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation :is(h1,h2){font-family:"Averia Serif Libre",serif!important;font-size:18px!important;font-weight:700!important;line-height:1.2!important;color:#5C3A52!important;text-transform:uppercase!important;background:#E7E1E4!important;border:0!important;border-left:4px solid #E7E1E4!important;border-radius:0!important;padding:6px 8px!important;margin:0 0 6px!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation :is(ul,ol){margin:3px 0 5px!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation :is(ul,ol) :is(ul,ol){margin:2px 0 0!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation li{margin:2px 0!important;padding-bottom:1px!important}
 body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation li:last-child{margin-bottom:0!important;padding-bottom:0!important}
 body .ai-quiz .ai-quiz-explain table{font-size:14px!important}
 @media(max-width:600px){body .ai-quiz .ai-quiz-explain.cnl-qbank-explanation{padding:14px!important}}
 .cnl-qbank-your-answer{font-weight:700}.cnl-qbank-session .ai-quiz-explain{display:block!important;max-height:none!important;overflow:visible!important}
 .cnl-qbank-session .ai-quiz-opt[data-candidate-answer]{box-shadow:inset 0 0 0 2px #775374}
 article.cnl-study-row{cursor:pointer;text-align:left}.cnl-qbank-session [disabled]{cursor:default}
 `;document.head.append(style);
})();
