'use strict';
// Admin page for the public site's access analytics (admin site only).
(function(){
 const status=document.getElementById('status'),select=document.getElementById('analytics-days');
 const say=(text,error)=>{status.textContent=text;status.style.color=error?'#f18c8c':'';};
 const API={'/api/predict':'24時間予測','/api/coverage':'カバー範囲（1時刻）','/api/coverage-matrix':'カバー範囲（周波数×時刻）','/api/diversity':'ダイバーシティー予測',
  '/api/mesh':'メッシュ予測','/api/annual':'12か月予測','/api/power':'必要な送信電力','/api/sites':'拠点の候補','/api/coverage-stations':'送信所の重ね合わせ'};
 // Tabs as named in the app, and the calculations each one runs.
 const FEATURES=[['prediction','24時間予測',['/api/predict']],['coverage','カバー範囲',['/api/coverage','/api/coverage-matrix','/api/coverage-stations']],
  ['propagation-chart','Propagation Chart',[]],['diversity','ダイバーシティー予測',['/api/diversity']],['mesh','メッシュ予測',['/api/mesh']],
  ['annual','12か月予測',['/api/annual']],['power','必要な送信電力',['/api/power']],['sites','拠点の候補',['/api/sites']],
  ['conditions-tab','予測条件・宇宙天気',[]],['space-weather-view','宇宙天気の実況・予報',[]],['location-presets','地点プリセット',[]],
  ['antenna-presets','アンテナプリセット',[]],['history','計算履歴',[]],['guide','はじめての方へ（案内を開いた回数）',[]],['guide-calc','案内からの計算',[]]];
 const PAGES={'/':'アプリ','/catalog.html':'アンテナ資料の送付','/data-licenses.html':'外部データの出典・ライセンス・利用条件'};
 // Language names stay native, as in the language menu.
 const LANGUAGES={ja:'日本語',en:'English',fr:'Français',es:'Español',it:'Italiano',pt:'Português',de:'Deutsch',ko:'한국어'};
 const SVG='http://www.w3.org/2000/svg',num=n=>n.toLocaleString('en-US');
 function el(tag,props,...children){const e=Object.assign(document.createElement(tag),props||{});e.append(...children);return e;}
 function table(target,headers,rows){
  if(!rows.length)return target.replaceChildren(el('p',{className:'muted',textContent:'まだありません'}));
  const t=document.createElement('table'),head=t.insertRow();
  // Names (the leading columns, native names included) on the left, counts on the right.
  const count=v=>typeof v==='number'||/^(—|[\d.,]+ ?(%|ms|s))$/.test(v),align=i=>i&&count(rows[0][i])?'right':'left';
  headers.forEach((h,i)=>{const th=el('th',{textContent:h});th.style.textAlign=align(i);head.append(th);});
  for(const r of rows){const tr=t.insertRow();r.forEach((v,i)=>{const td=tr.insertCell();td.style.textAlign=align(i);if(i<(r.native===true?1:r.native||0))td.dataset.userContent='';td.textContent=typeof v==='number'?num(v):v;});}
  target.replaceChildren(t);
 }
 function share(entries,total){return entries.map(([k,n])=>[k,n,total?`${(100*n/total).toFixed(1)}%`:'—']);}
 function summary(s,prev){
  const tile=(label,key,note)=>{
   // Change from the previous period of the same length.
   const now=s[key],was=prev?.[key],change=was?`前の期間比 ${now>=was?'+':''}${Math.round(100*(now-was)/was)}%`:prev?'前の期間：0':'';
   return el('div',null,el('span',{textContent:label}),el('strong',{textContent:num(now)}),...[note,change].filter(Boolean).map(t=>el('small',{textContent:t,style:'display:block'})));
  };
  document.getElementById('analytics-summary').replaceChildren(
   tile('ページビュー','page_views'),tile('ユニーク訪問者','visitors','日ごとの人数の合計'),tile('計算の実行回数','api_calls'),tile('上限で拒否','api_limited'),tile('計算の失敗','api_failed'),tile('ボット等（除外）','bots'));
 }
 function chart(days){
  // Bars: page views per day. Dots: unique visitors that day.
  const w=1000,h=220,left=44,bottom=24,top=10,plot=h-bottom-top,max=Math.max(1,...days.map(d=>Math.max(d.page_views,d.visitors)));
  const step=(w-left)/days.length,y=v=>top+plot-plot*v/max,svg=document.createElementNS(SVG,'svg');
  svg.setAttribute('viewBox',`0 0 ${w} ${h}`);svg.setAttribute('role','img');svg.setAttribute('aria-label','日別のページビューとユニーク訪問者');svg.style.cssText='width:100%;display:block;margin-top:6px';
  const add=(tag,attrs,text)=>{const e=document.createElementNS(SVG,tag);for(const [k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text!==undefined)e.textContent=text;svg.append(e);return e;};
  for(const v of [0,max/2,max]){const yy=y(v);add('line',{x1:left,x2:w,y1:yy,y2:yy,stroke:'#26384a'});add('text',{x:left-6,y:yy+4,'text-anchor':'end','font-size':11,fill:'#8da2b7'},num(Math.round(v)));}
  const every=Math.ceil(days.length/10);
  days.forEach((d,i)=>{
   const x=left+i*step,bw=Math.max(1,Math.min(48,step*.7)),bar=add('rect',{x:x+(step-bw)/2,width:bw,y:y(d.page_views),height:top+plot-y(d.page_views),fill:'#56d9b0',rx:Math.min(2,step*.2)});
   const tip=document.createElementNS(SVG,'title');tip.textContent=`${d.day}　PV ${num(d.page_views)}／${num(d.visitors)}`;bar.append(tip);
   add('circle',{cx:x+step/2,cy:y(d.visitors),r:Math.min(4,Math.max(2,step*.25)),fill:'#f7b965'});
   if(i%every===0||i===days.length-1)add('text',{x:x+step/2,y:h-6,'text-anchor':'middle','font-size':11,fill:'#8da2b7'},d.day.slice(5));
  });
  const key=(color,label,round)=>el('span',null,Object.assign(el('i'),{style:`background:${color};${round?'border-radius:50%;width:10px':''}`}),label);
  document.getElementById('analytics-chart').replaceChildren(svg,el('div',{className:'coverage-legend'},key('#56d9b0','ページビュー'),key('#f7b965','ユニーク訪問者',true)));
 }
 // Country names come from the browser in the chosen language; '--' is an address with no known country.
 function countryName(code){
  if(code==='--')return null;
  try{return new Intl.DisplayNames([window.HF_I18N?.language||'ja'],{type:'region'}).of(code)||code;}catch{return code;}
 }
 let last=null;
 function countries(r){
  const rows=Object.entries(r.countries||{}).sort((a,b)=>b[1]-a[1]),total=rows.reduce((s,[,n])=>s+n,0),target=document.getElementById('analytics-countries');
  table(target,['国・地域','訪問者','割合'],share(rows,total).map(([k,n,p])=>{const name=countryName(k);return Object.assign([name?`${name} (${k})`:'不明',n,p],{native:!!name});}));
  const t=r.country_table||{},note=document.getElementById('analytics-geoip');
  const credit=Object.assign(document.createElement('a'),{href:'https://db-ip.com',target:'_blank',rel:'noopener noreferrer',textContent:'IP Geolocation by DB-IP',style:'color:var(--accent)'});
  const state=t.loaded?`国・地域の判定：DB-IP IP to Country Lite（${t.edition}版、CC BY 4.0）。`:t.error?`国・地域の判定表を読み込めていません（${t.error}）。読み込むまでは「不明」として数えます。`:'国・地域の判定表を読み込み中です。読み込むまでは「不明」として数えます。';
  note.replaceChildren(state+' ',credit);
 }
 window.addEventListener('hf-language-change',()=>{if(last){countries(last);hours(last);}});
 const seconds=ms=>ms<1000?`${Math.round(ms)} ms`:`${(ms/1000).toFixed(ms<10000?1:0)} s`;
 // Referring sites grouped by kind; other sites are listed as they are.
 const SEARCH=/(^|\.)(google\.[a-z.]+|bing\.com|search\.yahoo\.[a-z.]+|yahoo\.co\.jp|duckduckgo\.com|baidu\.com|yandex\.[a-z.]+|naver\.com|ecosia\.org|search\.brave\.com|startpage\.com)$/;
 const SOCIAL=/(^|\.)(t\.co|x\.com|twitter\.com|facebook\.com|instagram\.com|linkedin\.com|lnkd\.in|reddit\.com|youtube\.com|threads\.net|bsky\.app|line\.me|discord\.com|qrz\.com)$|^mastodon\./;
 const group=host=>host==='direct'?'直接（ブックマーク・URLの入力・QRコードなど）':host==='other'?'不明':SEARCH.test(host)?'検索エンジン':SOCIAL.test(host)?'SNS・コミュニティ':'その他のサイト';
 function sources(r){
  const all=Object.entries(r.sources||{}),total=all.reduce((s,[,n])=>s+n,0),groups={};
  for(const [host,n]of all){const g=group(host);groups[g]=(groups[g]||0)+n;}
  table(document.getElementById('analytics-source-groups'),['流入経路','回数','割合'],share(Object.entries(groups).sort((a,b)=>b[1]-a[1]),total));
  const sites=all.filter(([h])=>h!=='direct'&&h!=='other').sort((a,b)=>b[1]-a[1]);
  table(document.getElementById('analytics-sources'),['サイト','種類','回数','割合'],share(sites,total).map(([h,n,p])=>Object.assign([h,group(h),n,p],{native:1})));
  const campaigns=Object.entries(r.campaigns||{}).sort((a,b)=>b[1]-a[1]);
  table(document.getElementById('analytics-campaigns'),['キャンペーン名','回数'],campaigns.map(([k,n])=>Object.assign([k,n],{native:true})));
 }
 // Weekday names from the browser in the chosen language (2024-01-01 was a Monday).
 const weekday=w=>{try{return new Intl.DateTimeFormat(window.HF_I18N?.language||'ja',{weekday:'short',timeZone:'UTC'}).format(Date.UTC(2024,0,1+w));}catch{return String(w);}};
 const hoursKind=document.getElementById('analytics-hours-kind');
 function hours(r){
  // Weekday by hour; brighter is more, on the same scale as the map legend.
  const data=r[hoursKind.value]||{},max=Math.max(1,...Object.values(data)),t=document.createElement('table');t.className='heat';
  const head=t.insertRow();head.append(el('th'));for(let h=0;h<24;h++)head.append(el('th',{textContent:String(h)}));
  [0,1,2,3,4,5,6].forEach(w=>{
   const day=weekday(w),tr=t.insertRow(),th=el('th',{textContent:day});th.dataset.userContent='';tr.append(th);
   for(let h=0;h<24;h++){
    const n=data[`${w}-${String(h).padStart(2,'0')}`]||0,f=n/max,td=tr.insertCell();
    td.style.background=n?`color-mix(in srgb, #7bdfac ${Math.round(15+85*f)}%, #18324c)`:'#0c1824';td.style.color=f>.4?'#062c24':'var(--text)';
    td.textContent=n?num(n):'';td.title=`${day} ${h}:00–${h}:59  ${num(n)}`;td.dataset.userContent='';
   }
  });
  document.getElementById('analytics-hours').replaceChildren(Object.keys(data).length?t:el('p',{className:'muted',textContent:'まだありません'}));
 }
 hoursKind.onchange=()=>{if(last)hours(last);};
 const DEVICES={desktop:'パソコン',mobile:'スマートフォン',tablet:'タブレット'},RETURNS={new:'新規',returning:'再訪'};
 function devices(r){
  const part=(id,header,data,label)=>{const rows=Object.entries(data||{}).sort((a,b)=>b[1]-a[1]),total=rows.reduce((s,[,n])=>s+n,0);
   table(document.getElementById(id),[header,'訪問者','割合'],share(rows,total).map(([k,n,p])=>label?[label[k]||'その他',n,p]:Object.assign([k==='other'?'その他':k,n,p],{native:k==='other'?0:1})));};
  part('analytics-devices','端末',r.devices,DEVICES);part('analytics-browsers','ブラウザ',r.browsers);part('analytics-systems','OS',r.systems);
  const rows=Object.entries(r.returns||{}).sort((a,b)=>b[1]-a[1]),total=rows.reduce((s,[,n])=>s+n,0);
  table(document.getElementById('analytics-returns'),['区分','回数','割合'],share(rows,total).map(([k,n,p])=>[RETURNS[k]||k,n,p]));
 }
 function show(r){
  last=r;
  summary(r.summary,r.previous);chart(r.days);
  table(document.getElementById('analytics-daily'),['日付','ページビュー','ユニーク訪問者','計算の実行回数','上限で拒否'],
   r.days.slice().reverse().map(d=>[d.day,d.page_views,d.visitors,d.api_calls,d.api_limited]));
  table(document.getElementById('analytics-features'),['機能','開いた回数','計算の実行回数','上限で拒否'],
   FEATURES.map(([id,label,apis])=>[label,r.features?.[id]||0,apis.length?apis.reduce((s,a)=>s+(r.api[a]||0),0):'—',apis.length?apis.reduce((s,a)=>s+(r.limited[a]||0),0):'—'])
    .filter(row=>row[1]||typeof row[2]==='number'&&(row[2]||row[3])).sort((a,b)=>b[1]-a[1]));
  countries(r);
  const kinds=[...new Set([...Object.keys(API),...Object.keys(r.api),...Object.keys(r.limited),...Object.keys(r.admin_api||{})])].filter(k=>r.api[k]||r.limited[k]||r.admin_api?.[k]);
  const average=k=>{const done=(r.api[k]||0)-(r.failed[k]||0)-(r.busy[k]||0)-(r.invalid?.[k]||0)-(r.cancelled?.[k]||0);return done>0&&r.api_ms[k]!==undefined?seconds(r.api_ms[k]/done):'—';};
  table(document.getElementById('analytics-api'),['計算の種類','実行回数','上限で拒否','入力エラー','中止','混雑','失敗','平均時間','管理サイト'],
   kinds.sort((a,b)=>(r.api[b]||0)-(r.api[a]||0)).map(k=>[API[k]||k,r.api[k]||0,r.limited[k]||0,r.invalid?.[k]||0,r.cancelled?.[k]||0,r.busy[k]||0,r.failed[k]||0,average(k),r.admin_api?.[k]||0]));
  sources(r);hours(r);devices(r);
  table(document.getElementById('analytics-pages'),['ページ','表示回数','割合'],
   share(Object.entries(r.pages).sort((a,b)=>b[1]-a[1]),r.summary.page_views).map(([k,n,p])=>[PAGES[k]||k,n,p]));
  const languages=Object.entries(r.languages).sort((a,b)=>b[1]-a[1]),total=languages.reduce((s,[,n])=>s+n,0);
  table(document.getElementById('analytics-languages'),['表示言語','回数','割合'],share(languages,total).map(([k,n,p])=>Object.assign([k==='--'?'不明':LANGUAGES[k]||k,n,p],{native:k!=='--'})));
  const switches=Object.entries(r.switches||{}).sort((a,b)=>b[1]-a[1]),switched=switches.reduce((s,[,n])=>s+n,0),name=k=>LANGUAGES[k]||k;
  table(document.getElementById('analytics-switches'),['切り替え前','切り替え後','回数','割合'],
   share(switches,switched).map(([k,n,p])=>{const [from,to]=k.split('>');return Object.assign([name(from),name(to),n,p],{native:2});}));
  // The languages visitors switched to, whatever they came from.
  const targets={};for(const [k,n]of switches){const to=k.split('>')[1];targets[to]=(targets[to]||0)+n;}
  const targetRows=Object.entries(targets).sort((a,b)=>b[1]-a[1]);
  if(targetRows.length)table(document.getElementById('analytics-switch-targets'),['切り替え後の言語','回数','割合'],share(targetRows,switched).map(([k,n,p])=>Object.assign([name(k),n,p],{native:true})));
  else document.getElementById('analytics-switch-targets').replaceChildren();
  document.getElementById('analytics-retention').textContent=`集計期間：${r.start}〜${r.end}（日本時間）。集計は${r.retention_days}日間保存します（環境変数 CHUCK_ANALYTICS_RETENTION_DAYS）。`;
 }
 async function load(){
  say('読み込み中…');
  try{
   document.getElementById('analytics-csv').href='/api/admin/analytics.csv?days='+encodeURIComponent(select.value);
   const response=await fetch('/api/admin/analytics?days='+encodeURIComponent(select.value)),v=await response.json().catch(()=>({}));
   if(!response.ok)throw Error(v.error||'失敗しました');
   show(v);say('');
  }catch(e){say(e.message,true);}
 }
 select.onchange=load;load();
 // Daily report by mail: settings state, recent sends, a PDF preview and a test send.
 const reportState=document.getElementById('report-state');
 const KINDS={daily:'日報',weekly:'週報',monthly:'月報'},reportKind=document.getElementById('report-kind');
 reportKind.onchange=()=>{document.getElementById('report-pdf').href='/api/admin/analytics-report.pdf?kind='+encodeURIComponent(reportKind.value);};
 async function reportStatus(){
  try{
   const r=await fetch('/api/admin/analytics-report'),v=await r.json();if(!r.ok)throw Error(v.error||'失敗しました');
   const utc=String(v.hour_utc).padStart(2,'0'),jst=String((v.hour_utc+9)%24).padStart(2,'0');
   reportState.textContent=v.configured?`送信先 ${v.recipients}件、毎日 ${utc}:00Z（日本時間 ${jst}:00）に送信します。`:'送信先またはSMTPサーバーが設定されていないため、送信していません。PDFのダウンロードはできます。';
   document.getElementById('report-test').disabled=!v.configured;
   table(document.getElementById('report-history'),['種類','集計期間の最終日','送信時刻','試行回数','エラー'],
    v.history.map(h=>[KINDS[h.kind]||h.kind,h.day,h.sent_at?when(h.sent_at):'未送信',h.tries,h.error||'—']));
  }catch(e){reportState.textContent=e.message;}
 }
 const when=iso=>new Date(iso).toLocaleString('sv-SE',{timeZone:'Asia/Tokyo'}).slice(0,16)+' JST';
 document.getElementById('report-test').onclick=async e=>{
  e.target.disabled=true;say('送信中…');
  try{const r=await fetch('/api/admin/analytics-report/send',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({kind:reportKind.value})}),v=await r.json().catch(()=>({}));
   if(!r.ok)throw Error(v.error||'失敗しました');say('テスト送信しました');}
  catch(err){say(err.message,true);}
  finally{e.target.disabled=false;reportStatus();}
 };
 reportStatus();
})();
