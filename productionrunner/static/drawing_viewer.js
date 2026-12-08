'use strict';
(() => {
 const dialog=document.querySelector('[data-drawing-viewer]');if(!dialog)return;
 const assetRoot=new URL('./vendor/pdfjs/',document.currentScript.src);
 const close=dialog.querySelector('[data-drawing-close]');
 let trigger,documentPdf,pageNumber=1,zoom=1,rotation=0,loading=false,sequence=0,chain=Promise.resolve(),renderTask;
 const status=dialog.querySelector('[data-pdf-status]'),area=dialog.querySelector('.drawing-canvas-area'),canvas=dialog.querySelector('canvas');
 const buttons=Array.from(dialog.querySelectorAll('[data-pdf-action]'));
 function controls(){buttons.forEach(b=>{b.disabled=!documentPdf||(b.dataset.pdfAction==='previous'&&pageNumber===1)||(b.dataset.pdfAction==='next'&&pageNumber===documentPdf.numPages)||(b.dataset.pdfAction==='out'&&zoom<=.5)||(b.dataset.pdfAction==='in'&&zoom>=4);});}
 function draw(){
  const id=++sequence;
  if(renderTask)renderTask.cancel();
  chain=chain.catch(()=>{}).then(async()=>{
   if(id!==sequence||!dialog.open||!documentPdf)return;
   canvas.hidden=true;status.textContent='Rendering drawing…';
   const page=await documentPdf.getPage(pageNumber);if(id!==sequence||!dialog.open)return;
   const angle=(page.rotate+rotation)%360,base=page.getViewport({scale:1,rotation:angle});
   const fit=Math.min(Math.max(100,area.clientWidth-24)/base.width,Math.max(100,area.clientHeight-24)/base.height);
   const viewport=page.getViewport({scale:fit*zoom,rotation:angle});
   const ratio=Math.min(window.devicePixelRatio||1,2,8192/viewport.width,8192/viewport.height,Math.sqrt(16000000/(viewport.width*viewport.height)));
   canvas.width=Math.floor(viewport.width*ratio);canvas.height=Math.floor(viewport.height*ratio);
   canvas.style.width=viewport.width+'px';canvas.style.height=viewport.height+'px';
   renderTask=page.render({canvasContext:canvas.getContext('2d'),viewport,transform:[ratio,0,0,ratio,0,0]});
   await renderTask.promise;renderTask=null;
   if(id!==sequence||!dialog.open)return;
   canvas.hidden=false;status.textContent='Drawing ready · '+Math.round(zoom*100)+'% of fit';
   dialog.querySelector('[data-pdf-page]').textContent='Page '+pageNumber+' of '+documentPdf.numPages;
   area.scrollTo(0,0);controls();
  }).catch(error=>{if(error.name==='RenderingCancelledException'||id!==sequence)return;canvas.hidden=true;status.textContent='Unable to display this drawing. Open the original PDF below.';});
 }
 async function load(){
  if(!dialog.dataset.pdf)return;
  if(documentPdf){draw();return;}if(loading)return;loading=true;
  try{
   const pdfjs=await import('./vendor/pdfjs/legacy/build/pdf.min.mjs');
   const root=assetRoot;
   // Same-origin worker, fonts and PDF; never execute PDF JavaScript or link actions.
   pdfjs.GlobalWorkerOptions.workerSrc=new URL('legacy/build/pdf.worker.min.mjs',root).href;
   documentPdf=await pdfjs.getDocument({url:dialog.dataset.pdf,cMapUrl:new URL('cmaps/',root).href,cMapPacked:true,standardFontDataUrl:new URL('standard_fonts/',root).href,wasmUrl:new URL('wasm/',root).href,isEvalSupported:false,enableXfa:false,useWasm:false,disableFontFace:true}).promise;
   controls();draw();
  }catch(error){status.textContent='Unable to load this drawing. Open the original PDF below, or reconnect and try again.';}
  finally{loading=false;}
 }
 document.querySelectorAll('[data-open-drawing]').forEach(link=>link.addEventListener('click',event=>{
  if(typeof dialog.showModal!=='function')return;
  event.preventDefault();trigger=link;dialog.showModal();close.focus();load();
 }));
 close.addEventListener('click',()=>dialog.close());
 dialog.addEventListener('close',()=>{sequence++;if(renderTask)renderTask.cancel();trigger?.focus();});
 buttons.forEach(button=>button.addEventListener('click',()=>{
  if(!documentPdf)return;
  switch(button.dataset.pdfAction){case 'previous':pageNumber=Math.max(1,pageNumber-1);break;case 'next':pageNumber=Math.min(documentPdf.numPages,pageNumber+1);break;case 'out':zoom=Math.max(.5,zoom-.5);break;case 'in':zoom=Math.min(4,zoom+.5);break;case 'fit':zoom=1;break;case 'rotate':rotation=(rotation+90)%360;break;}
  controls();draw();
 }));
 let resize;window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(()=>{if(dialog.open&&documentPdf)draw();},200);});
})();
