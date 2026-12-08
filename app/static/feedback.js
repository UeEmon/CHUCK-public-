'use strict';
// Bug reports and feature requests; public_server.py files them as GitHub Issues with a token only the server holds.
(function(){
 const form=document.getElementById('feedback-form'),f=form.elements,status=document.getElementById('status'),closed=document.getElementById('feedback-closed');
 const say=(text,error)=>{status.textContent=text;status.style.color=error?'#f18c8c':'';};
 const tab=new URLSearchParams(location.search).get('tab')||'';
 let token=null,loaded=0;
 async function load(){
  const v=await fetch('/api/feedback/form').then(r=>r.ok?r.json():{}).catch(()=>({}));
  token=v.token||null;loaded=Date.now();form.hidden=!v.enabled;closed.hidden=!!v.enabled;
 }
 const showKind=()=>{for(const el of form.querySelectorAll('[data-kind]'))el.hidden=el.dataset.kind!==f.kind.value;};
 form.addEventListener('change',e=>{if(e.target.name==='kind')showKind();});
 form.addEventListener('submit',async e=>{
  e.preventDefault();
  // A form left open for hours gets a fresh token (the server accepts one for 6 hours).
  if(Date.now()-loaded>5*3600*1000)await load();
  const button=form.querySelector('button[type="submit"]');button.disabled=true;say('送信中…');
  try{
   const body={token,kind:f.kind.value,title:f.title.value,description:f.description.value,steps:f.kind.value==='bug'?f.steps.value:'',
    expected:f.expected.value,include_browser:f.include_browser.checked,website:f.website.value,language:window.HF_I18N?.language||'ja',tab};
   const r=await fetch('/api/feedback',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
   const v=await r.json().catch(()=>({}));
   if(!r.ok)throw Error(v.error||'送信内容が不正です');
   form.reset();showKind();await load();
   say(v.number?`受け付けました（受付番号 #${v.number}）。ご協力ありがとうございます。`:'受け付けました。ご協力ありがとうございます。');
  }catch(err){say(err.message,true);}
  finally{button.disabled=false;}
 });
 showKind();load();
})();
