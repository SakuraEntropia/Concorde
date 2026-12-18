import {tick,qn,validPitch,readEvents} from '../score.mjs';
import {harmony} from './core/harmony.mjs';
import {counterpoint} from './core/counterpoint.mjs';
import {form} from './core/form.mjs';
import {orchestration} from './core/orchestration.mjs';
import {modern} from './modern/index.mjs';

const modules={harmony,counterpoint,form,orchestration,modern};
const rules=new Set(['harmony.outside','harmony.tendency','counterpoint.parallel',
  'counterpoint.crossing','form.return','orchestration.range','orchestration.capacity','modern.offbeat']);
function intervals(rows,length,label) {
  let last=0;
  return (rows??[]).map(([from,to,name])=>{
    const at=tick(from), end=tick(to);
    if(at<last||at>=end||end>length||typeof name!=='string'||!name)throw Error('Invalid '+label+' span');
    last=end;
    return {at,end,[label]:name};
  });
}
export function compilePlan(config,length){
  const {enabled=Object.keys(modules),key=null,instruments={},policy={},intentional=[],beatQN=1}=config;
  const beat=tick(beatQN);
  if(beat<=0||!Array.isArray(enabled)||new Set(enabled).size!==enabled.length||
     enabled.some(m=>!Object.hasOwn(modules,m)))throw Error('Invalid modules or beat');
  for(const [id,level] of Object.entries(policy))if(!rules.has(id)||!['hard','soft','observe'].includes(level))
    throw Error('Invalid rule '+id);
  for(const [role,c] of Object.entries(instruments)){
    if(c.range&&(role==='drums'||!Array.isArray(c.range)||c.range.length!==2||
      !c.range.every(validPitch)||c.range[0]>c.range[1]))throw Error('Invalid range');
    if(c.voices!==undefined&&(!Number.isSafeInteger(c.voices)||c.voices<=0))throw Error('Invalid voices');
  }
  const exceptions=intentional.map(({rule,id,atQN,reason})=>{
    if(!rules.has(rule)||typeof id!=='string'||!id||!reason?.trim()||policy[rule]==='hard')
      throw Error('Exception must name a non-hard rule, event, time and reason');
    const at=tick(atQN);
    if(at<0||at>=length)throw Error('Exception outside score');
    return {rule,id,at,reason};
  });
  return {enabled,policy,key,beat,instruments,exceptions,keyAreas:intervals(config.keyAreas,length,"key"),changes:intervals(config.chords,length,'label'),
    sections:intervals(config.sections,length,'name').map((s,i)=>({...s,theme:config.sectionThemes?.[i]??s.name}))};
}

export function inspect(parts,length,config={}) {
  const plan=compilePlan(config,length);
  const findings=[],features={},used=new Set();
  function emit(rule,n,actual,why,repair,at=n.at) {
    const severity=plan.policy[rule]??'observe';
    const intent=plan.exceptions.find(e=>e.rule===rule&&e.id===n.id&&e.at===at);
    if(intent)used.add(intent);
    const status=intent?'intentional':({observe:'fact',soft:'warning',hard:'error'})[severity];
    findings.push({rule,status,id:n.id,role:n.role,atQN:qn(at),actual,why,
      repair:intent?null:repair,preserveReason:intent?.reason});
  }
  for(const mod of plan.enabled)features[mod]=modules[mod]({...plan,parts,emit});
  const missing=plan.exceptions.filter(e=>!used.has(e)).map(e=>({id:e.id,rule:e.rule,atQN:qn(e.at)}));
  const unresolved=Object.entries(plan.policy).filter(([rule,level])=>{
    if(level!=='hard')return false;
    const mod=rule.split('.')[0], f=features[mod];
    if(!f||f.status==='unknown')return true;
    if(rule==='harmony.outside')return !f.events.length||f.events.some(e=>!e.shell);
    if(rule==='harmony.tendency')return !f.events.length||f.events.some(e=>!e.kernel);
    if(rule.startsWith('orchestration.'))return !Object.keys(parts).some(r=>plan.instruments[r]?.[rule.endsWith('range')?'range':'voices']);
    if(rule==='form.return')return !f.phrases.some(e=>e.change!=='first');
    return false;
  }).map(([id])=>id);
  const verdict=findings.some(f=>f.status==='error')?'fail':unresolved.length?'unknown':
    findings.some(f=>f.status==='warning')?'advisory':'pass';
  return {schema:'concorde.lmt/1',features,findings,verdict,unresolved,unmatchedIntent:missing,
    llm:{action:({fail:'revise',unknown:'request_context',advisory:'compare',pass:'audition'})[verdict],
      fix:findings.filter(f=>['warning','error'].includes(f.status)),keep:findings.filter(f=>f.status==='intentional'),unresolved}};
}
export function analyzeDocument(doc){
  const length=tick(doc.lengthQN), ids=new Set();
  if(length<=0||!doc.parts||!Object.keys(doc.parts).length)throw Error('Missing score');
  const parts=Object.fromEntries(Object.entries(doc.parts).map(([r,rows])=>[r,readEvents(rows,r,length,ids)]));
  return inspect(parts,length,doc.theory);
}
