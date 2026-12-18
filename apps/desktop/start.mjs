import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
const main=fileURLToPath(new URL('./main.py',import.meta.url));
const commands=process.platform==='win32'?[['py','-3'],['python']]:[['python3']];
for (const [cmd,...flags] of commands) {
  const probe=spawnSync(cmd,[...flags,'-c','import tkinter,sys; assert sys.version_info >= (3,10)']);
  if (probe.status!==0)continue;
  const app=spawnSync(cmd,[...flags,main],{stdio:'inherit'});
  process.exit(app.status??1);
}
console.error('Install Python 3.10+ with Tk support. Check with python -m tkinter.');
process.exit(1);
