const fs=require('fs'),vm=require('vm'),assert=require('assert');
async function run(win) {
const elements={};
const doc={querySelector:q=>elements[q]??={value:'',classList:{toggle(){},remove(){},add(){}},style:{setProperty(){}},addEventListener(){},setAttribute(){}},querySelectorAll:()=>[],addEventListener(){},body:{classList:{toggle(){},remove(){}}}};
const rows=Array.from({length:610},(_,i)=>({id:i+1,start_date:'2024-01-01',end_date:'2024-01-01',category:'Life',importance:'major',title:'Synthetic '+(i+1),status:'confirmed'}));
const sample={events:rows.slice(0,6),people:[],places:[],trips:[],chapters:[],years:[{year:'2024',event_count:610,major_count:610}],category_counts:[['Life',610]],event_count:610};
let pages=0;
const ctx={sources(){},localStorage:{getItem(){}},AbortController,URLSearchParams,console,document:doc,requestAnimationFrame(){},addEventListener(){},setTimeout,clearTimeout,fetch:async path=>{
let result=path.includes('snapshot')?{...sample,events:rows}:sample;
if(path.includes('timeline')){pages++;assert(path.includes('start=2024-01-01&end=2024-12-31'));let i=Number(new URL('http://localhost/'+path).searchParams.get('cursor'));result={events:rows.slice(i,i+200),next_cursor:i+200<610?String(i+200):null}}
return {ok:true,json:async()=>result}
}};
ctx.window=ctx;vm.createContext(ctx);
const script=p=>vm.runInContext(fs.readFileSync(p,'utf8'),ctx);
if(win)script('static/logic.js');
script(win?'static/app-v8.js':'static/app.js');
await new Promise(r=>setImmediate(r));
assert(elements['#content'].innerHTML.includes('Your life at a glance'));
vm.runInContext(win?'state.year=2024':'selectedYear=2024',ctx);vm.runInContext((win?'state.view':'view')+"='timeline';render()",ctx);
await new Promise(r=>setImmediate(r));
assert.equal(pages,4);
if(win)vm.runInContext('windowStart=600;render()',ctx);
assert(elements['#content'].innerHTML.includes('Synthetic 610'));
elements['#search'].value='Synthetic 601';
vm.runInContext('render()',ctx);
assert(elements['#content'].innerHTML.includes('Synthetic 601'));
assert(!elements['#content'].innerHTML.includes('Synthetic 610'));
elements['#search'].value='';
vm.runInContext('openYear(2024)',ctx);
await new Promise(r=>setImmediate(r));
assert(elements['#content'].innerHTML.includes('Synthetic 610'));
console.log('OK',win?'Windows':'HA');
}
run(fs.existsSync('static/app-v8.js')).catch(error => {console.error(error); process.exitCode = 1;});
