import {initializeApp} from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js';
import {getAuth,signInAnonymously} from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js';
import {getFirestore,doc,getDocFromServer,getDocsFromServer,collection,query,limit,setDoc,serverTimestamp,writeBatch,increment,runTransaction} from 'https://www.gstatic.com/firebasejs/13.5.1/firebase-firestore.js';
const config={apiKey:"AIzaSyB0o3Wsdg9rVDXuGZ_WCvZ6szFc_jvlVIA",authDomain:"dnevniki-pamyati-comments.firebaseapp.com",projectId:"dnevniki-pamyati-comments",appId:"1:738010472475:web:05c79a5006052808ca58be",messagingSenderId:"738010472475"};
const app=initializeApp(config,'site-traffic'),db=getFirestore(app),key='dp-traffic-consent-v1';
const path=location.pathname, slug=path.match(/^\/read\/(\d{8}T\d{2}(?:-[A-Za-z0-9_-]{1,40})?)\.html$/)?.[1];
const page=path==='/'||path==='/index.html'?'home':path==='/read/'||path==='/read/index.html'?'archive':path==='/privacy.html'?'privacy':slug;
const make=(tag,text)=>{const e=document.createElement(tag);if(text)e.textContent=text;return e};
async function banner(){try{const r=await getDocFromServer(doc(db,'siteConfig','banner'));const msg=r.data()?.message;if(typeof msg!=='string'||!msg.trim()||msg.length>220)return;const n=make('aside',msg);n.setAttribute('role','note');n.style.cssText='background:#30271b;color:#f8dfb3;border-bottom:1px solid #6b5433;padding:12px 18px;text-align:center;overflow-wrap:anywhere;font:600 14px/1.5 system-ui';const header=document.querySelector('header');if(header)header.after(n);else document.body.prepend(n)}catch{}}
function pref(){try{return localStorage.getItem(key)}catch{return null}}
function save(v){try{localStorage.setItem(key,v)}catch{}}
function source(){if(!document.referrer)return 'direct';try{const h=new URL(document.referrer).hostname.toLowerCase();if(h===location.hostname)return 'internal';if(h==='t.me'||h==='telegram.org'||h.endsWith('.telegram.org'))return 'telegram';if(h==='youtu.be'||h==='youtube.com'||h.endsWith('.youtube.com'))return 'youtube';if(h==='dzen.ru'||h.endsWith('.dzen.ru'))return 'dzen';if(/(^|\.)(google\.[a-z.]+|yandex\.[a-z.]+|bing\.com|duckduckgo\.com)$/.test(h))return 'search';return 'other'}catch{return 'direct'}}
let recording=false;
async function record(){if(!page||recording||pref()!=='yes')return;recording=true;try{const day=new Date(Date.now()+5*3600000).toISOString().slice(0,10),seen='dp-seen-'+day+'-'+page;try{if(localStorage.getItem(seen)==='1')return}catch{}const user=await anonymousUser();if(!user?.isAnonymous||pref()!=='yes')return;await setDoc(doc(db,'siteVisits',user.uid+'_'+day+'_'+page),{uid:user.uid,day,page,source:source(),createdAt:serverTimestamp()});try{localStorage.setItem(seen,'1');for(let i=localStorage.length-1;i>=0;i--){let k=localStorage.key(i);if(k?.startsWith('dp-seen-')&&!k.startsWith('dp-seen-'+day+'-'))localStorage.removeItem(k)}}catch{}}catch(e){console.debug('Site statistics unavailable:',e.code||'error')}finally{recording=false}}
function consent(){const style=make('style');style.textContent='.dp-consent{position:fixed;bottom:14px;left:14px;right:14px;max-width:520px;z-index:1200;background:#24201b;color:#fbf1e1;border:1px solid #796141;border-radius:12px;padding:14px;box-shadow:0 5px 30px #0008;font:14px/1.5 system-ui}.dp-consent p{margin:0 0 9px}.dp-consent button,.dp-pref{border:1px solid #8c704a;padding:9px 12px;border-radius:7px;background:#e5ba73;color:#21190f;font:600 13px system-ui;cursor:pointer;margin:3px}.dp-consent button:last-child{background:#2e2922;color:#fbf1e1}.dp-pref{background:transparent;color:inherit;text-decoration:underline;border:0;padding:5px}.dp-consent a{color:#e5ba73}.dp-consent[hidden]{display:none!important}';document.head.append(style);const panel=make('section');panel.className='dp-consent';panel.setAttribute('aria-label','Настройки статистики');const info=make('p','Разрешить анонимную статистику посещений? Она помогает понять, какие рассказы читают. Нажмите «Нет», чтобы отказаться.');const detail=make('a','Подробнее');detail.href='/privacy.html';const yes=make('button','Разрешить'),no=make('button','Нет');yes.type=no.type='button';panel.append(info,detail,document.createElement('br'),yes,no);panel.hidden=true;document.body.append(panel);const toggle=make('button','Настройки статистики');toggle.className='dp-pref';toggle.type='button';(document.querySelector('footer')||document.body).append(toggle);toggle.onclick=()=>{panel.hidden=!panel.hidden};yes.onclick=()=>{save('yes');panel.hidden=true;record();recordStoryView()};no.onclick=()=>{save('no');panel.hidden=true};if(pref()==='yes'){record();recordStoryView()}}
const palette={gold:'#e4b96c',rose:'#edb3b7',sage:'#a8c9a0',blue:'#a9cfee'};
function textField(selector,value,max){const e=document.querySelector(selector);if(e&&typeof value==='string'&&value.trim()&&value.length<=max)e.textContent=value.trim()}
async function applyEditor(){try{const r=await getDocFromServer(doc(db,'siteConfig','editor'));if(!r.exists())return;const d=r.data();if(d.palette!=='gold'&&palette[d.palette])document.documentElement.style.setProperty('--gold',palette[d.palette]);if(page==='home'){const hero=document.querySelector('.hero-title');if(hero&&((typeof d.heroTitle==='string'&&d.heroTitle.trim())||(typeof d.heroAccent==='string'&&d.heroAccent.trim()))){const t=typeof d.heroTitle==='string'&&d.heroTitle.trim()?d.heroTitle.trim():'Истории, которые';const em=make('em',typeof d.heroAccent==='string'&&d.heroAccent.trim()?d.heroAccent.trim():'остаются с нами.');hero.replaceChildren(document.createTextNode(t+' '),em)}textField('.hero-copy > p',d.heroSubtitle,300);textField('#catalog-title',d.catalogTitle,100);textField('#stories .section-top p',d.catalogSubtitle,200);textField('.telegram h2',d.telegramTitle,100);textField('.telegram p',d.telegramSubtitle,250);if(d.showTelegram===false)document.querySelector('.telegram')?.style.setProperty('display','none','important');if(d.showPlaylists===false)document.querySelector('#playlists')?.style.setProperty('display','none','important')}if(page==='archive'){textField('.archive-head h1',d.archiveTitle,100);textField('.archive-head p',d.archiveSubtitle,250)}if(typeof d.footerText==='string'&&d.footerText.trim()&&d.footerText.length<=180){const foot=document.querySelector('footer .footer-inner')||document.querySelector('footer');if(foot){const n=make('small',d.footerText);n.style.cssText='display:block;flex-basis:100%;text-align:center;color:var(--muted,#b8ada0);overflow-wrap:anywhere';foot.append(n)}}}catch{}}
function applyArticle(d){const root=document.querySelector('#story-text'),h=document.querySelector('.reader article h1');if(!root||!h||typeof d.title!=='string'||typeof d.body!=='string'||d.title.length>180||d.body.length>12500||d.body.length<300)return;h.textContent=d.title;document.title=d.title+' — Дневники памяти';const frag=document.createDocumentFragment();for(const paragraph of d.body.split(/\n\s*\n/)){const p=make('p',paragraph);p.style.whiteSpace='pre-wrap';frag.append(p)}root.replaceChildren(frag)}
function keyForLink(a){try{const u=new URL(a.href,location.origin);if(u.origin!==location.origin)return null;return u.pathname.match(/^\/read\/(\d{8}T\d{2}(?:-[A-Za-z0-9_-]{1,40})?)\.html$/)?.[1]||null}catch{return null}}
async function applyStoryEdits(){try{if(slug){const d=await getDocFromServer(doc(db,'storyEdits',slug));if(d.exists())applyArticle(d.data())}else if(page==='archive'){const edits=await getDocsFromServer(query(collection(db,'storyEdits'),limit(100)));const map=new Map(edits.docs.map(d=>[d.id,d.data()]));for(const a of document.querySelectorAll('article.card h2 a,.hero-info h2 a')){const d=map.get(keyForLink(a));if(!d||typeof d.title!=='string'||d.title.length>180||typeof d.body!=='string')continue;a.textContent=d.title;const card=a.closest('.card-body,.hero-info');const p=card?.querySelector('p:not(.meta):not(.eyebrow)');if(p)p.textContent=d.body.slice(0,250);const image=a.closest('article.card,.hero-story')?.querySelector('.story-image');if(image)image.setAttribute('aria-label',d.title);const more=card?.querySelector('.read-more');if(more)more.setAttribute('aria-label','Читать: '+d.title)}document.querySelector('#story-search')?.dispatchEvent(new Event('input'))}}catch{}}

const viewLabels=new Map(),viewReads=new Map();
const formatViews=new Intl.NumberFormat('ru-RU');
function showViews(id,count){
  for(const el of viewLabels.get(id)||[]){
    el.textContent='Просмотры: '+(Number.isSafeInteger(count)&&count>=0?formatViews.format(count):'—');
  }
}
function readViews(id,refresh=false){
  if(!refresh&&viewReads.has(id))return viewReads.get(id);
  const job=getDocFromServer(doc(db,'storyViews',id)).then(s=>{
    if(viewReads.get(id)===job)showViews(id,s.exists()?s.data().count:0);
  }).catch(()=>{if(viewReads.get(id)===job)showViews(id,null)});
  viewReads.set(id,job);return job;
}
function setupViews(){
  const observe=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{
    for(const entry of entries)if(entry.isIntersecting){observe.unobserve(entry.target);readViews(entry.target.dataset.viewStory)}
  },{rootMargin:'120px'}):null;
  const attach=(meta,id)=>{
    if(!meta||!id||meta.querySelector('[data-view-story]'))return;
    const el=make('span','Просмотры: —');el.dataset.viewStory=id;el.style.whiteSpace='nowrap';
    meta.append(el);if(!viewLabels.has(id))viewLabels.set(id,[]);viewLabels.get(id).push(el);
    if(observe)observe.observe(el);else readViews(id);
  };
  if(slug)attach(document.querySelector('.reader article > .meta'),slug);
  for(const card of document.querySelectorAll('article.card,.hero-story')){
    const a=card.querySelector('h2 a');if(a)attach(card.querySelector('.meta'),keyForLink(a));
  }
}
let visitorPromise;
function anonymousUser(forVote=false){if(!forVote&&pref()!=='yes')return Promise.resolve(null);if(!visitorPromise){const auth=getAuth(app);visitorPromise=(async()=>{await auth.authStateReady();if(!forVote&&pref()!=='yes')return null;return auth.currentUser||(await signInAnonymously(auth)).user;})().finally(()=>{visitorPromise=null})}return visitorPromise;}
let countingView=false;
async function recordStoryView(){
  if(!slug||countingView||pref()!=='yes'||document.visibilityState==='hidden')return;
  const key='dp-story-view-'+slug;try{const previous=Number(localStorage.getItem(key)||0);if(previous&&Date.now()-previous<86400000)return}catch{}
  countingView=true;
  try{
    const user=await anonymousUser();if(!user?.isAnonymous||pref()!=='yes')return;
    const batch=writeBatch(db);
    batch.set(doc(db,'storyViewReceipts',user.uid,'stories',slug),{at:serverTimestamp()});
    batch.set(doc(db,'storyViews',slug),{count:increment(1)},{merge:true});
    await batch.commit();
    try{localStorage.setItem(key,String(Date.now()))}catch{}
    await readViews(slug,true);
  }catch(e){console.debug('Story counter unavailable or already counted:',e.code||'error')}
  finally{countingView=false}
}

/* Story reactions: public totals, private per-browser votes, atomic updates. */
const reactionNodes=new Map(),reactionReads=new Map();
const emptyTotals=()=>({likes:0,ratingCount:0,ratingSum:0});
const emptyVote=()=>({liked:0,rating:0});
const scoreFormat=new Intl.NumberFormat('ru-RU',{minimumFractionDigits:1,maximumFractionDigits:1});
function validTotals(d){return d&&['likes','ratingCount','ratingSum'].every(k=>Number.isSafeInteger(d[k])&&d[k]>=0)&&d.ratingSum>=d.ratingCount&&d.ratingSum<=5*d.ratingCount}
function reactionText(d){return d?'♥ '+formatViews.format(d.likes)+' · ★ '+(d.ratingCount?scoreFormat.format(d.ratingSum/d.ratingCount)+' / 5 ('+formatViews.format(d.ratingCount)+')':'Нет оценок'):'Лайки и оценки недоступны'}
function paintReactions(id,d){for(const el of reactionNodes.get(id)||[])el.textContent=reactionText(d)}
function readReactions(id,refresh=false){
  if(!refresh&&reactionReads.has(id))return reactionReads.get(id);
  const job=getDocFromServer(doc(db,'storyReactions',id)).then(s=>{const d=s.exists()?s.data():emptyTotals();if(!validTotals(d))throw Error('invalid totals');if(reactionReads.get(id)===job)paintReactions(id,d);return d}).catch(()=>{if(reactionReads.get(id)===job)paintReactions(id,null);return null});
  reactionReads.set(id,job);return job;
}
function addReactionLabel(meta,id,observer){
  if(!meta||!id||meta.querySelector('[data-reaction-story]'))return;
  const el=make('span','♥ — · ★ —');el.dataset.reactionStory=id;el.className='dp-reaction-summary';meta.append(el);
  if(!reactionNodes.has(id))reactionNodes.set(id,[]);reactionNodes.get(id).push(el);
  if(observer)observer.observe(el);else readReactions(id);
}
function setupReactions(){
  const style=make('style');
  style.textContent='.dp-reaction-summary{white-space:normal;color:var(--gold,#e4b96c);font:600 13px/1.5 system-ui}.dp-reactions{margin:12px 0 30px;padding:20px;border:1px solid var(--line,#43382a);border-radius:14px;background:var(--panel,#24201b);color:var(--ink,#f6ecdf);font:14px/1.5 system-ui}.dp-reactions h2{font:600 23px/1.2 Georgia,serif;margin:0 0 9px}.dp-reactions .dp-reaction-row{display:flex;align-items:center;gap:10px 16px;flex-wrap:wrap;margin:12px 0}.dp-reactions button{min-height:44px;min-width:44px;border:1px solid var(--line,#6a5336);border-radius:9px;background:var(--bg,#151412);color:var(--ink,#f6ecdf);cursor:pointer;padding:8px 13px;font:600 14px system-ui}.dp-reactions button:focus-visible{outline:2px solid var(--gold,#e4b96c);outline-offset:3px}.dp-reactions button:disabled{opacity:.55;cursor:wait}.dp-reactions button[aria-pressed="true"]{color:#24190b;background:var(--gold,#e4b96c);border-color:var(--gold,#e4b96c)}.dp-reactions .dp-stars{display:inline-flex;gap:4px;flex-wrap:wrap}.dp-reactions .dp-stars button{font-size:22px;padding:5px 8px;color:var(--gold,#e4b96c)}.dp-reactions .dp-stars button[aria-pressed="true"]{color:#24190b}.dp-reactions .dp-reaction-note,.dp-reactions .dp-reaction-message{font-size:13px;color:var(--muted,#c3b5a5);margin:8px 0 0}.dp-reactions a{color:var(--gold,#e4b96c)}';
  document.head.append(style);
  const observer=typeof IntersectionObserver==='function'?new IntersectionObserver(entries=>{for(const entry of entries)if(entry.isIntersecting){observer.unobserve(entry.target);readReactions(entry.target.dataset.reactionStory)}},{rootMargin:'120px'}):null;
  if(slug)addReactionLabel(document.querySelector('.reader article > .meta'),slug,observer);
  for(const card of document.querySelectorAll('article.card,.hero-story')){const a=card.querySelector('h2 a');if(a)addReactionLabel(card.querySelector('.meta'),keyForLink(a),observer)}
  const article=document.querySelector('.reader article');
  if(!slug||!article)return;
  const panel=make('section');panel.className='dp-reactions';panel.setAttribute('aria-label','Оценить рассказ');
  const heading=make('h2','Понравился рассказ?');
  const summary=make('div','Загрузка оценок…');summary.className='dp-reaction-summary';summary.setAttribute('aria-live','polite');
  if(!reactionNodes.has(slug))reactionNodes.set(slug,[]);reactionNodes.get(slug).push(summary);
  const row=make('div');row.className='dp-reaction-row';
  const like=make('button','♡ Нравится');like.type='button';like.setAttribute('aria-pressed','false');
  const stars=make('div');stars.className='dp-stars';stars.setAttribute('role','group');stars.setAttribute('aria-label','Оценка от одной до пяти звёзд');
  const starButtons=Array.from({length:5},(_,i)=>{const b=make('button','☆');b.type='button';b.setAttribute('aria-label','Оценить на '+(i+1)+' из 5');b.setAttribute('aria-pressed','false');stars.append(b);return b});
  row.append(like,stars);
  const message=make('p');message.className='dp-reaction-message';message.setAttribute('role','status');
  const note=make('p','Один лайк и одна оценка на браузер. Оценку можно изменить, лайк — отменить. При голосовании создаётся гостевой идентификатор. ');note.className='dp-reaction-note';const privacy=make('a','Подробнее');privacy.href='/privacy.html';note.append(privacy);
  panel.append(heading,summary,row,message,note);article.after(panel);
  let own=emptyVote(),busy=true;
  const buttons=[like,...starButtons];
  const showOwn=()=>{like.textContent=own.liked?'♥ Нравится':'♡ Нравится';like.setAttribute('aria-pressed',String(!!own.liked));starButtons.forEach((b,i)=>{b.textContent=i<own.rating?'★':'☆';b.setAttribute('aria-pressed',String(i+1===own.rating))})};
  const disable=v=>buttons.forEach(b=>b.disabled=v);
  const voteRef=user=>doc(db,'storyReactionVotes',user.uid,'stories',slug);
  async function vote(kind,value){
    if(busy)return;busy=true;disable(true);message.textContent='Сохраняем…';
    try{
      const user=await anonymousUser(true)||await anonymousUser(true);if(!user?.isAnonymous)throw Error('guest unavailable');
      const personal=voteRef(user),total=doc(db,'storyReactions',slug);
      const result=await runTransaction(db,async tx=>{
        const v=await tx.get(personal),t=await tx.get(total);const before=v.exists()?v.data():emptyVote(),totals=t.exists()?t.data():emptyTotals();
        if(!validTotals(totals)||![0,1].includes(before.liked)||!Number.isInteger(before.rating)||before.rating<0||before.rating>5)throw Error('invalid vote');
        const after={liked:kind==='like'?1-before.liked:before.liked,rating:kind==='rating'?value:before.rating};
        const updated={likes:totals.likes+after.liked-before.liked,ratingCount:totals.ratingCount+Number(after.rating>0)-Number(before.rating>0),ratingSum:totals.ratingSum+after.rating-before.rating};
        if(after.liked!==before.liked||after.rating!==before.rating){tx.set(personal,{...after,at:serverTimestamp()});tx.set(total,{...updated,at:serverTimestamp()})}
        return {after,updated};
      });
      own=result.after;showOwn();paintReactions(slug,result.updated);message.textContent=kind==='like'&&!own.liked?'Лайк убран.':'Спасибо! Ваш голос учтён.';await readReactions(slug,true);
    }catch(e){message.textContent='Не удалось сохранить голос. Попробуйте позже.';console.debug('Story reaction unavailable:',e.code||'error')}
    finally{busy=false;disable(false)}
  }
  like.onclick=()=>vote('like');starButtons.forEach((b,i)=>b.onclick=()=>vote('rating',i+1));
  disable(true);
  (async()=>{try{
    const totals=await readReactions(slug);if(!totals){message.textContent='Голосование пока недоступно.';return}
    const auth=getAuth(app);await auth.authStateReady();if(auth.currentUser?.isAnonymous){const v=await getDocFromServer(voteRef(auth.currentUser));if(v.exists())own=v.data()}
    showOwn();busy=false;disable(false);
  }catch{message.textContent='Не удалось загрузить оценки. Обновите страницу.'}})();
}

if(page==='privacy'){
  const heading=[...document.querySelectorAll('h2')].find(e=>e.textContent==='Статистика посещений');
  const p=heading?.nextElementSibling;
  if(p?.tagName==='P')p.textContent+=' Публично показывается только суммарное число учтённых просмотров каждого рассказа. Для защиты от повторных просмотров сохраняется время последнего учтённого чтения для псевдонимного идентификатора; оно недоступно другим посетителям. Один браузер учитывается для рассказа не чаще одного раза за 24 часа.';
}
if(page==='privacy'){
  const h=make('h2','Лайки и оценки рассказов'),p=make('p','Если вы нажимаете «Нравится» или выбираете звёзды, Firebase создаёт или использует псевдонимный гостевой идентификатор браузера. Для предотвращения повторных голосов сохраняются выбранный лайк, оценка и время последнего изменения. Другие посетители видят только общие суммы и среднюю оценку. Голосование не требует согласия на статистику посещений; без голосования новый идентификатор для этой функции не создаётся. Лайк можно отменить, оценку изменить. При очистке данных браузера или использовании другого устройства возможен новый гостевой идентификатор.');
  const before=[...document.querySelectorAll('h2')].find(e=>e.textContent==='Комментарии');if(before)before.before(h,p);
}
document.addEventListener('visibilitychange',()=>{if(document.visibilityState==='visible')recordStoryView()});

setupViews();setupReactions();banner();consent();applyEditor();applyStoryEdits();