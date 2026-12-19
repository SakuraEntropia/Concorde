import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const main=fileURLToPath(new URL('./main.py',import.meta.url));
// Several Python distributions may coexist. Probe for Tk before choosing one.
const commands=process.platform==='win32'
  ? [['py','-3'],['python'],['python3']]
  : [['python3'],['/Library/Frameworks/Python.framework/Versions/Current/bin/python3'],
     ['/usr/local/bin/python3'],['/opt/homebrew/bin/python3']];
for (const [cmd,...flags] of commands) {
  const probe=spawnSync(cmd,[...flags,'-c','import tkinter,sys; assert sys.version_info >= (3,10)']);
  if (probe.status!==0)continue;
  if (process.argv.includes('--install-plugins')) {
    const target=fileURLToPath(new URL('../../.concorde-local/host',import.meta.url));
    const deps=fileURLToPath(new URL('./requirements-plugins.txt',import.meta.url));
    const result=spawnSync(cmd,[...flags,'-m','pip','install','--only-binary=:all:','--upgrade','--target',target,'-r',deps],{stdio:'inherit'});
    process.exit(result.status??1);
  }
  const args=process.argv.slice(2).filter(arg=>
    ['--scene','--connect','--ab-demo','--multi-demo','--history-demo'].includes(arg));
  const app=spawnSync(cmd,[...flags,main,...args],{stdio:'inherit'});
  process.exit(app.status??1);
}
console.error('Install Python 3.10+ with Tk support. Check with python -m tkinter.');
process.exit(1);
