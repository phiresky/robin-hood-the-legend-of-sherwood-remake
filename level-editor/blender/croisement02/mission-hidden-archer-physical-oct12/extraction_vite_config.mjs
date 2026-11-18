import path from 'node:path';
/** Explicit dependencies keep unrelated historical HTML out of the optimizer scan. */
export function extractionViteConfig(root, packet, middlewareMode=false) {
 return {
  configFile:false,
  root:path.join(root,'level-editor'),
  cacheDir:path.join(packet,'vite-cache'),
  optimizeDeps:{noDiscovery:true,entries:[],include:['polygon-clipping','clipper-lib']},
  server:{hmr:false,host:'127.0.0.1',port:0,fs:{allow:[root]},...(middlewareMode?{middlewareMode:true}:{})},
  resolve:{alias:[
   {find:'@rle/shared',replacement:path.join(root,'level-editor/shared/src/index.ts')},
   {find:/^three$/,replacement:path.join(root,'level-editor/app/node_modules/three/build/three.module.js')},
   {find:/^three\/addons\//,replacement:path.join(root,'level-editor/app/node_modules/three/examples/jsm/')},
   {find:'polygon-clipping',replacement:path.join(root,'level-editor/shared/node_modules/polygon-clipping/dist/polygon-clipping.umd.js')},
   {find:'clipper-lib',replacement:path.join(root,'level-editor/shared/node_modules/clipper-lib/clipper.js')},
  ]},
 };
}
