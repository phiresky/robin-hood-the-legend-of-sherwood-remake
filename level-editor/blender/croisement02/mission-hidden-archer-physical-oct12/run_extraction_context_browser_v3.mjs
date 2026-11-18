import {spawn} from 'node:child_process';
import fs from 'node:fs/promises';
import syncfs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {createServer} from '../../../app/node_modules/vite/dist/node/index.js';
import {extractionViteConfig} from './extraction_vite_config.mjs';
import {chromeEndpoint,socketOpen,evaluate} from '../../../app/tests/cdp.mjs';
if(process.env.ARCHER_DISCRETE_BROWSER_ADMITTED!=='1')throw Error('Root admission wrapper required');
const root=process.cwd(),packet=path.resolve(process.argv[2]),out=path.join(packet,'captures');await fs.mkdir(out);
const stage=(stage,detail={})=>syncfs.appendFileSync(path.join(out,'stages.jsonl'),JSON.stringify({stage,time:new Date().toISOString(),...detail})+'\n');stage('runner-start');
const tmp='/home/phire/.cache/c2-archer-gpu-v2';await fs.mkdir(tmp,{recursive:true});
const stat=await fs.statfs(tmp);if(stat.bavail*stat.bsize<10*1024**3)throw Error('Less than10GiB available for browser');
const probe=path.join(tmp,'probe-'+process.pid);const probeBytes=Buffer.alloc(4096,71);await fs.writeFile(probe,probeBytes,{flag:'wx'});if(!(await fs.readFile(probe)).equals(probeBytes))throw Error('Cache write/read probe failed');await fs.unlink(probe);stage('scratch-write-read-verified');
const request=JSON.parse(await fs.readFile(path.join(packet,'browser-request.json')));
for(const [file,expected] of Object.entries(request.pins)){if(createHash('sha256').update(await fs.readFile(file)).digest('hex')!==expected)throw Error('Changed input '+file)}
const html=`<!doctype html><meta charset="utf-8"><script>
window.result={status:'BOOTING'};
window.addEventListener('error',e=>{window.result={status:'FAIL',stage:'bootstrap',error:e.message||('Resource load failed: '+(e.target?.src||e.target?.href||'unknown'))}},true);
window.addEventListener('unhandledrejection',e=>{window.result={status:'FAIL',stage:'bootstrap',error:String(e.reason),stack:e.reason?.stack}});
</script><script type="module">try{const {runExtraction}=await import('/@fs${request.module}');window.result={status:'RUNNING'};window.result=await runExtraction(${JSON.stringify(request.config)});}catch(e){window.result={status:'FAIL',stage:'module-load-or-runtime',error:String(e),stack:e.stack};}</script>`;
await fs.writeFile(path.join(packet,'index.html'),html,{flag:'wx'});
stage('inputs-verified');
const server=await createServer(extractionViteConfig(root,packet));await server.listen();stage('server-listening');
const port=server.httpServer.address().port,profile=await fs.mkdtemp('/home/phire/.cache/c2ag-v2-');
const browser=spawn('/usr/lib/chromium/chromium',['--headless','--no-sandbox','--disable-dev-shm-usage','--disable-background-networking','--enable-unsafe-swiftshader','--use-angle=swiftshader','--remote-debugging-port=0','--user-data-dir='+profile,`http://127.0.0.1:${port}/@fs${packet}/index.html`],{stdio:['ignore','ignore','pipe'],env:{...process.env,TMPDIR:tmp,TMP:tmp,TEMP:tmp}});
stage('browser-spawned',{pid:browser.pid,profile,tmp});
const closed=new Promise(r=>browser.once('close',r));browser.stderr.on('data',b=>syncfs.appendFileSync(path.join(out,'browser.log'),b));let ws,id=0;
try{
 const endpoint=new URL(await chromeEndpoint(browser,{timeoutMs:30000})),pages=await(await fetch('http://'+endpoint.host+'/json/list')).json();
 ws=new WebSocket(pages.find(p=>p.type==='page').webSocketDebuggerUrl);await socketOpen(ws);stage('cdp-ready');let result;
 for(let i=0;i<600;i++){result=await evaluate(ws,++id,'window.result',{timeoutMs:60000});if(i%10===0)stage('poll',{iteration:i,resultStatus:result?.status});if(result?.status==='FAIL')throw Error(JSON.stringify(result));if(i>=30&&(!result||result.status==='BOOTING'))throw Error('Module bootstrap did not complete: '+JSON.stringify(result));if(result?.status?.startsWith('PASS_'))break;await new Promise(r=>setTimeout(r,1000));}
 if(!result?.status?.startsWith('PASS_'))throw Error('Lifecycle timeout');
 const pins={};for(const capture of result.captures){const file=path.join(out,capture.name+'.png'),b=Buffer.from(capture.image.split(',')[1],'base64');await fs.writeFile(file,b,{flag:'wx'});pins[file]=createHash('sha256').update(b).digest('hex')}
 delete result.captures;result.images=pins;await fs.writeFile(path.join(out,'runtime.json'),JSON.stringify(result,null,2)+'\n');console.log(JSON.stringify({status:result.status,occurrences:result.results.length,images:Object.keys(pins).length}));
}catch(error){stage('failure',{error:String(error)});await fs.writeFile(path.join(out,'failure.json'),JSON.stringify({error:String(error)},null,2));throw error}
finally{stage('cleanup-start');ws?.close();browser.kill('SIGTERM');await closed;await server.close();await fs.rm(profile,{recursive:true,force:true});await fs.writeFile(path.join(out,'process-final.json'),JSON.stringify({browserClosed:true,serverClosed:true}));stage('cleanup-complete');}
