/* Optional real-browser check of the first-visit language: browser preference, fallbacks, a saved choice winning, and a ?lang= link winning over both.
 * Needs no server: loads the static catalog page from disk.
 * NODE_PATH=<Playwright package directory> HF_UI_BROWSER=<Chromium executable> node tests/ui_language_detect.cjs
 */
'use strict';
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('playwright');
const PAGE='file://'+path.resolve(__dirname,'../app/static/catalog.html');
async function shown(browser,languages,saved,query=''){
 const context=await browser.newContext();const page=await context.newPage();
 await page.addInitScript(([languages,saved])=>{
  Object.defineProperty(navigator,'languages',{get:()=>languages});
  Object.defineProperty(navigator,'language',{get:()=>languages[0]??''});
  if(saved)localStorage.setItem('hf-language',saved);
 },[languages,saved]);
 await page.goto(PAGE+query);
 const result=await page.evaluate(()=>({language:HF_I18N.language,lang:document.documentElement.lang,select:document.getElementById('language').value,stored:localStorage.getItem('hf-language')}));
 await context.close();return result;
}
(async()=>{
 const browser=await chromium.launch(process.env.HF_UI_BROWSER?{executablePath:process.env.HF_UI_BROWSER}:{});
 try{
  for(const [languages,expected] of [[['ja-JP','en'],'ja'],[['en-US'],'en'],[['pt-BR','en'],'pt'],[['de_DE'],'de'],[['KO'],'ko'],[['zh-CN','fr-CA','en'],'fr'],[['zh-CN','ru'],'en'],[[],'en']]){
   const r=await shown(browser,languages);
   assert.deepEqual(r,{language:expected,lang:expected,select:expected,stored:null},languages.join(','));
  }
  const kept=await shown(browser,['en-US'],'ja');
  assert.equal(kept.language,'ja','a saved choice wins over the browser');
  const linked=await shown(browser,['en-US'],'ja','?lang=de');
  assert.deepEqual(linked,{language:'de',lang:'de',select:'de',stored:'ja'},'a ?lang= link wins and is not saved');
  assert.equal((await shown(browser,['en-US'],null,'?lang=xx')).language,'en','an unknown ?lang= is ignored');
  console.log('language detection: ok');
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exit(1);});
