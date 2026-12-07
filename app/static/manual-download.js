'use strict';
// The manual download follows the screen language (one illustrated PDF per locale).
// The brochure exists in Japanese and English only: Japanese screens get Japanese, all others English.
(function(){
 const link=document.getElementById('manual-pdf'),brochure=document.getElementById('brochure-pdf');if(!link)return;
 const locales=['ja','en','fr','es','it','pt','de','ko'];
 function update(language){
  const name=`CHUCK_Operation_Manual_${locales.includes(language)?language:'ja'}.pdf`;
  link.href='manual/'+name;link.download=name;
  if(brochure){const file=`CHUCK_Brochure_${language==='ja'?'ja':'en'}.pdf`;brochure.href='brochure/'+file;brochure.download=file;}
 }
 update(document.documentElement.lang);
 window.addEventListener('hf-language-change',e=>update(e.detail.language));
})();
