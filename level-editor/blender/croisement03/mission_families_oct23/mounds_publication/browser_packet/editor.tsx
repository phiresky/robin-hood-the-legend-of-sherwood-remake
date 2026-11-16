import { SceneAssetLoader } from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/scene-assets.ts';
import { disposeObjectResources } from '/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/resources.ts';
import { decode as decodePng } from 'fast-png';
import * as reviewThree from 'three';
Object.assign(window,{reviewThree});
// Read-only local review of generated library scenes; served by the Vite dev server.
import { openHttpGameData } from "/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/http-game-data.ts";
import { render } from "@solidjs/web";
import { EditorViewport } from "/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/editor-viewport.ts";
import { encodeMapThumbnail } from "/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/map-thumbnail.ts";
import Editor3D from "/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/Editor3D.tsx";
import "/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/styles.css";

const query = new URLSearchParams(location.search);
const map = "croisement03";
if (!/^[a-zA-Z0-9_-]+$/.test(map)) throw new Error("Invalid scene name");
const root = '/library/';
const result = document.querySelector("#result")!;
import {openHttpLibrary} from "/@fs/home/phire/data/dev/2026/robin-hood-the-legend-of-sherwood/level-editor/app/src/http-library.ts";
if (query.has("view")) {
  const style = document.createElement("style");
  style.textContent =
    ".asset-browser,.shared-library,.editor-panel,.editor-bar,#result{display:none!important}";
  document.head.appendChild(style);
}
const setup = EditorViewport.prototype.setup;
EditorViewport.prototype.setup = function (element) {
  setup.call(this, element);
  const viewport = this; Object.assign(window,{reviewViewport: viewport});
  Object.assign(window, {
    async captureMapThumbnail() {
      const blob = await encodeMapThumbnail(viewport.captureThumbnail());
      return { type: blob.type, bytes: Array.from(new Uint8Array(await blob.arrayBuffer())) };
    },
  });
};
result.textContent='STAGE module-ready/library-start';
result.textContent='STAGE module-ready/library-start';
const library = await openHttpLibrary('/library/');
result.textContent='STAGE library-ready/game-data-start';
result.textContent='STAGE library-ready/game-data-start';
const gameIndex = await openHttpGameData("/library/game-data/");
result.textContent="STAGE game-data-ready/editor-mount";
result.textContent="STAGE game-data-ready/editor-mount";
Object.assign(window,{reviewGameIndex: gameIndex,reviewLibrary:library});
render(
  () => (
    <Editor3D
      index={() => gameIndex}
      library={() => library}
      onError={(error) => {
        result.textContent = "FAIL " + error;
      }}
      onStatus={(status) => {
        if (status === null)
          setTimeout(() => {
            if (
              !result.textContent?.startsWith("FAIL") &&
              document.querySelector("[data-map-name]") &&
              !document.querySelector(".map-load-dialog")
            )
              result.textContent = "READY";
          }, 1800);
        else result.textContent = status;
      }}
    />
  ),
  document.querySelector("#root")!,
);

// This review fixture explicitly opens its requested map; the editor starts at Select Map.
const openRequested = setInterval(() => {
  const card = document.querySelector<HTMLButtonElement>(sessionStorage.getItem('mounds-reopen')?'.map-card-open[data-map="croisement03 (Modified)"]':'.map-card-open[data-map="croisement03"]');
  if (card) {
    clearInterval(openRequested);
    card.click();
  }
}, 50);


Object.assign(window,{assertBoundedCanvas:()=>{
 const v=window.reviewViewport,c=v.renderer.domElement,r=c.getBoundingClientRect(),gl=v.renderer.getContext(),ratio=devicePixelRatio,w=Math.round(r.width*ratio),h=Math.round(r.height*ratio);
 const proof={rect:{x:r.x,y:r.y,width:r.width,height:r.height},backing:[c.width,c.height],buffer:[gl.drawingBufferWidth,gl.drawingBufferHeight],window:[innerWidth,innerHeight],contextLost:gl.isContextLost(),camera:{left:v.camera.left,right:v.camera.right,top:v.camera.top,bottom:v.camera.bottom},render:{...v.renderer.info.render},mode:v.statePresentationMode};
 if(document.compatMode!=='CSS1Compat'||r.width<200||r.height<200||r.width>innerWidth+1||r.height>innerHeight+1||Math.abs(c.width-w)>1||Math.abs(c.height-h)>1||c.width!==gl.drawingBufferWidth||c.height!==gl.drawingBufferHeight||gl.isContextLost()||!(v.camera.right>v.camera.left))throw Error('Invalid bounded canvas '+JSON.stringify(proof));return proof;
}});

Object.assign(window,{scatterImports:{SceneAssetLoader,disposeObjectResources,decodePng,THREE:reviewThree}});
