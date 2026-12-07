/* Prints dist/brochure/CHUCK_Brochure_<ja|en>.html (from build_brochure.py) to the PDFs the app serves,
 * app/static/brochure/CHUCK_Brochure_<ja|en>.pdf, and saves page previews in dist/brochure/.
 *   NODE_PATH=<Playwright package directory> node docs/brochure/render_brochure.cjs
 */
'use strict';
const path=require('node:path');
const {chromium}=require('playwright');
const root=path.join(__dirname,'../..'),dist=path.join(root,'dist/brochure');
(async()=>{
 const browser=await chromium.launch();
 const page=await browser.newPage({viewport:{width:794,height:1123}});
 for(const language of ['ja','en']){
  await page.goto('file://'+path.join(dist,`CHUCK_Brochure_${language}.html`),{waitUntil:'load'});
  await page.evaluate(()=>document.fonts.ready);
  await page.pdf({path:path.join(root,`app/static/brochure/CHUCK_Brochure_${language}.pdf`),format:'A4',printBackground:true,preferCSSPageSize:true});
  const pages=await page.$$('.page');
  for(let i=0;i<pages.length;i++)await pages[i].screenshot({path:path.join(dist,`preview_${language}_${i+1}.png`)});
  console.log('saved',language,pages.length,'pages');
 }
 await browser.close();
})();
