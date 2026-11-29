// Disposable test-only child; never imported by the journal or runner.
import {unlink} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {basename,dirname,resolve} from 'node:path';
import {SOURCE,WINDOW_MS} from '../package.mjs';
import {PURPOSE,expiryJob,runExpiry} from './runner.mjs';
import {createLocalJournal,GUARDED_LOCAL_FORMAT} from './local-journal.mjs';
const [mode,directory,journalId,guardBinding]=process.argv.slice(2);
const guarded=guardBinding?{guardProtocol:GUARDED_LOCAL_FORMAT,guardBinding}:{};
const journal=createLocalJournal(directory,{journalId,enabled:true,authorization:'USE_SYNTHETIC_LOCAL_JOURNAL',...guarded});
function awaitRelease(){
 return new Promise((resolve,reject)=>{
  const timer=setTimeout(()=>reject(Error('SYNTHETIC_WORKER_TIMEOUT')),15000);
  process.once('message',message=>{clearTimeout(timer);message?.kind==='RELEASE'?resolve():reject(Error('SYNTHETIC_WORKER_PROTOCOL'));});
 });
}
try{
 if(mode==='intent-crash'){
  if(dirname(resolve(directory))!==resolve(tmpdir())
   ||!/^bsre-synthetic-expiry-journal-[A-Za-z0-9_-]{6,80}$/.test(basename(directory))){
   throw Error('SYNTHETIC_WORKER_SCOPE');
  }
  const nowMs=1700000000000+WINDOW_MS;
  const job=expiryJob({filename:'SYNTHETIC_CRASH_INTENT.bsre',packageSha256:'a'.repeat(64),expiresAtMs:nowMs});
  const provider={source:SOURCE,purpose:PURPOSE,
   inspect:async()=>({state:'PRESENT',packageSha256:job.packageSha256}),
   expire:async()=>{
    await unlink(directory+'-package');
    process.send?.({kind:'DELETED'});
    await awaitRelease();
   }};
  await runExpiry({jobs:[job],journal,provider,nowMs,enabled:true,authorization:'RUN_SYNTHETIC_EXPIRY_ONLY'});
 }else await journal.exclusive(async tx=>{
  const state=await tx.load();
  if(mode==='read'){process.send?.({kind:'READ',lastNowMs:state.lastNowMs});return;}
  if(mode==='crash'){state.lastNowMs=1700000000000;await tx.save(state);}
  if(!['hold','crash'].includes(mode))throw Error('UNKNOWN_SYNTHETIC_WORKER_MODE');
  process.send?.({kind:mode==='crash'?'SAVED':'LOCKED'});
  await awaitRelease();
 });
 process.disconnect?.();
}catch{process.send?.({kind:'HELD'});process.exitCode=1;process.disconnect?.();}
