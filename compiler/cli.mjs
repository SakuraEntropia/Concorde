import {analyzeDocument} from './src/compiler.mjs';
import {readFileSync,writeFileSync} from 'node:fs';
import {fileURLToPath} from 'node:url';
import {join} from 'node:path';
import {parseArgs} from 'node:util';
import {findClip,scan,extract} from './corpus.mjs';
import {compilePair} from './pair.mjs';
import {generation,feedback,policyFor,withCandidate,replay,checkClip} from './rules.mjs';

const local=fileURLToPath(new URL('../.concorde-local/',import.meta.url));
const str={type:'string'};
const json=file=>JSON.parse(readFileSync(file==='-'?0:file,'utf8'));
const {positionals:[cmd,arg],values:opts}=parseArgs({allowPositionals:true,
  options:{data:str,out:str,policy:str,candidate:str,patch:str,save:str}});
const data=opts.data??join(local,'Symbolic-Music-Dataset-V1.0','data');

async function run() {
  if (cmd==='analyze') return analyzeDocument(json(arg));
  if (cmd==='pair') return compilePair(json(arg));
  if (cmd==='scan') {
    if (opts.policy||opts.candidate||opts.patch) throw Error('scan uses the baseline profile only');
    const out=opts.out??join(local,'run');
    const {clips,eventRows,splits}=await scan(data,out);
    return {out,clips,eventRows,splits};
  }
  if (!['features','generate','review'].includes(cmd)||!arg)
    throw Error('Expected analyze FILE | scan | pair FILE | features ID | generate ID | review ID');
  let clip=await findClip(data,arg);
  const policy=opts.policy?json(opts.policy):policyFor(clip.task);
  if (cmd==='generate') {
    if (opts.candidate||opts.patch) throw Error('Use review for candidate events');
    return generation(clip,policy);
  }
  if (opts.candidate) clip=withCandidate(clip,json(opts.candidate),policy);
  if (opts.patch) clip=replay(clip,policy,json(opts.patch)).clip;
  if (cmd==='features') return {id:clip.id,features:extract(clip),report:checkClip(clip,policy)};
  return feedback(clip,policy);
}

try {
  const output=JSON.stringify(await run(),null,2)+'\n';
  if (opts.save) writeFileSync(opts.save,output);
  else process.stdout.write(output);
} catch (err) {
  console.error(err.message);
  process.exitCode=1;
}
