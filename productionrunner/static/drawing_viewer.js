'use strict';
(() => {
 const dialog=document.querySelector('[data-drawing-viewer]');if(!dialog)return;
 const printStyle=new URL('./drawing_print.css',document.currentScript.src);
 let printing=false,printFrame=null;
 const assetRoot=new URL('./vendor/pdfjs/',document.currentScript.src);
 const close=dialog.querySelector('[data-drawing-close]');
 let trigger,documentPdf,pageNumber=1,zoom=1,rotation=0,sequence=0,chain=Promise.resolve(),renderTask,loadTask,opening=0,currentPath='';
 const retry=dialog.querySelector('[data-drawing-retry]');
 const status=dialog.querySelector('[data-pdf-status]'),area=dialog.querySelector('.drawing-canvas-area'),canvas=dialog.querySelector('canvas');
 const buttons=Array.from(dialog.querySelectorAll('[data-pdf-action]'));
 function controls(){buttons.forEach(b=>{b.disabled=printing||!documentPdf||(b.dataset.pdfAction==='previous'&&pageNumber===1)||(b.dataset.pdfAction==='next'&&pageNumber===documentPdf.numPages)||(b.dataset.pdfAction==='out'&&zoom<=.5)||(b.dataset.pdfAction==='in'&&zoom>=4);});}
 async function printPdf(){
  if(printing||!documentPdf)return;
  const pdf=documentPdf,generation=opening;printing=true;controls();
  printFrame?.remove();const frame=document.createElement('iframe');printFrame=frame;
  frame.className='drawing-print-frame';frame.title='PDF print document';document.body.append(frame);
  try{
   const doc=frame.contentDocument;doc.title=dialog.querySelector('h2').textContent;
   const style=doc.createElement('link');style.rel='stylesheet';style.href=printStyle.href;
   await new Promise((resolve,reject)=>{style.onload=resolve;style.onerror=reject;doc.head.append(style);});
   for(let n=1;n<=pdf.numPages;n++){
    if(generation!==opening||!dialog.open)throw Error('closed');
    status.textContent='Preparing PDF for printing · '+n+' of '+pdf.numPages;
    const page=await pdf.getPage(n),base=page.getViewport({scale:1});
    const scale=Math.min(150/72,8192/base.width,8192/base.height,Math.sqrt(16000000/(base.width*base.height)));
    const viewport=page.getViewport({scale}),sheet=doc.createElement('section'),output=doc.createElement('canvas');
    output.width=Math.ceil(viewport.width);output.height=Math.ceil(viewport.height);sheet.append(output);doc.body.append(sheet);
    await page.render({canvasContext:output.getContext('2d'),viewport,intent:'print'}).promise;
   }
   if(generation!==opening||!dialog.open)throw Error('closed');
   frame.contentWindow.focus();frame.contentWindow.print();
   status.textContent='Print dialog opened. Choose your printer and paper size. Drawing is fitted to the page.';
  }catch(error){if(generation===opening&&dialog.open)status.textContent='Unable to prepare printing. Tap Print PDF to try again.';frame.remove();}
  finally{printing=false;controls();}
 }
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
  }).catch(error=>{if(error.name==='RenderingCancelledException'||id!==sequence)return;canvas.hidden=true;status.textContent='Unable to display this drawing. Retry or ask your planner to check the PDF.';retry.hidden=false;});
 }
 async function openDrawing(link){
  const path=new URL(link.href,location.href);
  if(path.origin!==location.origin||!/^\/parts\/[^/]+\/view$/.test(path.pathname))return;
  const generation=++opening;trigger=link;currentPath=path.href;
  if(!dialog.open)dialog.showModal();close.focus();
  sequence++;if(renderTask)renderTask.cancel();
  buttons.forEach(button=>{button.disabled=true;});
  retry.hidden=true;canvas.hidden=true;status.textContent='Loading drawing…';dialog.querySelector('h2').textContent='Loading drawing…';
  dialog.querySelector('.drawing-external').hidden=true;
  dialog.querySelector('.drawing-toolbar').hidden=false;area.hidden=false;
  try{
   const response=await fetch(path.pathname.replace(/\/view$/,'/drawing-info'),{credentials:'same-origin',cache:'no-store'});
   if(!response.ok||response.redirected)throw Error();
   const info=await response.json();if(generation!==opening)return;
   dialog.querySelector('h2').textContent=info.title;
   if(info.external){
    dialog.querySelector('.drawing-external').hidden=false;dialog.querySelector('[data-external-reference]').textContent=info.external;
    dialog.querySelector('.drawing-toolbar').hidden=true;area.hidden=true;status.textContent='External reference — no PDF stored in ProductionRunner.';return;
   }
   if(documentPdf&&dialog.dataset.pdf===info.pdf){controls();draw();return;}
   if(loadTask){await loadTask.destroy();loadTask=null;}
   if(generation!==opening)return;
   documentPdf=null;controls();pageNumber=1;zoom=1;rotation=0;dialog.dataset.pdf=info.pdf;
   const pdfjs=await import('./vendor/pdfjs/legacy/build/pdf.min.mjs');
   if(generation!==opening)return;
   pdfjs.GlobalWorkerOptions.workerSrc=new URL('legacy/build/pdf.worker.min.mjs',assetRoot).href;
   const task=pdfjs.getDocument({url:info.pdf,cMapUrl:new URL('cmaps/',assetRoot).href,cMapPacked:true,standardFontDataUrl:new URL('standard_fonts/',assetRoot).href,wasmUrl:new URL('wasm/',assetRoot).href,isEvalSupported:false,enableXfa:false,useWasm:false,disableFontFace:true});
   loadTask=task;const loaded=await task.promise;
   if(generation!==opening){await task.destroy();return;}
   documentPdf=loaded;controls();draw();
  }catch(error){if(generation!==opening)return;documentPdf=null;controls();status.textContent='Unable to load this drawing. Retry or ask your planner to check the PDF.';retry.hidden=false;}
 }
 document.addEventListener('click',event=>{
  const link=event.target.closest('a[data-open-drawing]');if(!link||typeof dialog.showModal!=='function')return;
  event.preventDefault();openDrawing(link);
 });
 retry.addEventListener('click',()=>openDrawing({href:currentPath}));
 close.addEventListener('click',()=>dialog.close());
 dialog.addEventListener('close',()=>{opening++;sequence++;if(!printing){printFrame?.remove();printFrame=null;}if(renderTask)renderTask.cancel();trigger?.focus?.();});
 if(dialog.dataset.auto)openDrawing({href:dialog.dataset.auto});
 buttons.forEach(button=>button.addEventListener('click',()=>{
  if(!documentPdf)return;
  if(button.dataset.pdfAction==='print'){printPdf();return;}
  switch(button.dataset.pdfAction){case 'previous':pageNumber=Math.max(1,pageNumber-1);break;case 'next':pageNumber=Math.min(documentPdf.numPages,pageNumber+1);break;case 'out':zoom=Math.max(.5,zoom-.5);break;case 'in':zoom=Math.min(4,zoom+.5);break;case 'fit':zoom=1;break;case 'rotate':rotation=(rotation+90)%360;break;}
  controls();draw();
 }));
 let resize;window.addEventListener('resize',()=>{clearTimeout(resize);resize=setTimeout(()=>{if(dialog.open&&documentPdf)draw();},200);});
})();
