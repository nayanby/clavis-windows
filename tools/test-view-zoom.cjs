const fs=require('node:fs');
const vm=require('node:vm');
const assert=require('node:assert/strict');
const source=fs.readFileSync('src/cnl_desktop/save_js.py','utf8');
const zoom=source.slice(source.indexOf('const CNL_NOTE_ZOOMS ='),source.indexOf('async function cnlPdfLoadOutline()'));
const listeners={};let snapshotOpen=false;
const classes=new Set(['view-reader']);
const scroll={scrollLeft:0,scrollTop:0};
function page(){return {style:{},parentElement:null,getBoundingClientRect:()=>({left:0,top:0})};}
const note=page(),snapshot=page();
const store=new Map();
const context={Math,Number,Array,Set,String,console,
  window:{addEventListener:(name,handler)=>listeners[name]=handler},
  localStorage:{getItem:key=>store.get(key),setItem:(key,val)=>store.set(key,val)},
  document:{body:{classList:{contains:key=>classes.has(key),toggle:(key,on)=>on?classes.add(key):classes.delete(key)}},scrollingElement:scroll},
  cnl$:selector=>selector==='#aiPosterBackdrop'?{classList:{contains:()=>snapshotOpen}}:selector==='#paper'?note:selector==='#aiPosterPage'?snapshot:null,
  cnl$$:()=>[],cnlPdfState:{doc:null},cnlInkSyncCursor:()=>{},getComputedStyle:()=>({overflowY:'auto',overflowX:'auto'})};
vm.createContext(context);vm.runInContext(zoom,context);
const run=code=>vm.runInContext(code,context);
run("cnlSetViewZoom(1.4,'note');cnlSetViewZoom(1.8,'snapshot')");
assert.equal(note.style.zoom,'1.4');assert.equal(snapshot.style.zoom,'1.8');
run("cnlSetViewZoom(1,'note')");
const target={closest:()=>note,tagName:'DIV'};
let prevented=0;
function event(touches){return {touches,target,cancelable:true,preventDefault:()=>prevented++,stopPropagation:()=>{}};}
const touches=distance=>[{clientX:0,clientY:0,target},{clientX:distance,clientY:0,target}];
listeners.touchstart(event(touches(100)));
listeners.touchmove(event(touches(150)));
assert.equal(note.style.zoom,'1.5');assert.equal(snapshot.style.zoom,'1.8');
listeners.touchend(event([]));
assert(prevented>=2);
snapshotOpen=true;
listeners.touchstart(event(touches(100)));listeners.touchmove(event(touches(200)));listeners.touchend(event([]));
assert.equal(snapshot.style.zoom,'3');assert.equal(note.style.zoom,'1.5');
run("cnlSetViewZoom(1,'snapshot')");
run("cnlPageZoomWheel({ctrlKey:true,deltaY:-100,deltaMode:0,clientX:0,clientY:0,target:{tagName:'DIV'},preventDefault(){}})");
assert.equal(snapshot.style.zoom,'1.05');
// Below one notch's worth of wheel: carried, not applied yet.
run("cnlPageZoomWheel({ctrlKey:true,deltaY:-3,deltaMode:0,clientX:0,clientY:0,target:{tagName:'DIV'},preventDefault(){}})");
assert.equal(snapshot.style.zoom,'1.05');
run("cnlPageZoomReset()");assert.equal(snapshot.style.zoom,'1');assert.equal(note.style.zoom,'1.5');
run("cnlSetViewZoom(0.01,'note')");assert.equal(note.style.zoom,'0.5');
run("cnlSetViewZoom(20,'snapshot')");assert.equal(snapshot.style.zoom,'3');
run("cnlNoteZoom=1;cnlSnapshotZoom=1;cnlNoteZoomLoad()");
assert.equal(run("cnlNoteZoomValue('note')"),0.5);assert.equal(run("cnlNoteZoomValue('snapshot')"),3);
console.log('Pinch ratios, touchpad smoothing, zoom bounds, independent zoom and saved values passed.');
