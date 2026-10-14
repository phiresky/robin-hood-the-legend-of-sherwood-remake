import {createHash} from 'node:crypto';
export async function checkCatalogHTTP(origin, row) {
 const url=origin+'/library/3d-assets/index.json';
 const response=await fetch(url,{signal:AbortSignal.timeout(120000)});
 const digest=createHash('sha256');let bytes=0,errorBody='';
 for await (const chunk of response.body){digest.update(chunk);bytes+=chunk.length;if(response.status!==200&&errorBody.length<4096)errorBody+=Buffer.from(chunk).toString('utf8').slice(0,4096-errorBody.length)}
 const receipt={url,status:response.status,content_type:response.headers.get('content-type'),bytes,sha256:digest.digest('hex'),expected_sha256:row.sha256,source_path:row.path,browser_launched:false};
 if(response.status!==200||!receipt.content_type?.includes('application/json')||receipt.sha256!==row.sha256){const error=new Error('Catalog HTTP preflight failed: '+JSON.stringify({...receipt,error_body:errorBody}));error.receipt={...receipt,error_body:errorBody};throw error}
 return {...receipt,status:'PASS_ACTUAL_CATALOG_HTTP_HASH'};
}
