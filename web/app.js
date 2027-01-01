'use strict';
const $ = id => document.getElementById(id);
const en = Object.fromEntries([...document.querySelectorAll('[data-t]')].map(e => [e.dataset.t, e.textContent]));
Object.assign(en, {
  pending:'Awaiting confirmation', confirmed:'Recorded on-chain', reverted:'Transaction reverted',
  pendingHint:'Not confirmed yet. Check again; do not submit this event with a new request ID.',
  confirmedHint:'Included in a canonical block, verified through Faravel BaaS.',
  revertedHint:'No successful record. Keep this receipt for diagnosis.',
  unknown:'Connection uncertain. Your original request is retained. Check, or retry the exact original request.',
  id:'Request ID', commitment:'Fingerprint', transaction_hash:'Transaction hash', block:'Block', time:'Block time',
  chain_id:'Chain ID',contract:'Contract',
  match:'Event matches the saved fingerprint.', mismatch:'Event does not match the saved fingerprint.',
  invalid:'Invalid receipt or request failed. Keep your receipt and try again.',
  empty:'Enter a test event first.', offline:'Cannot verify the chain right now. This is not a current confirmation.',
  recovered:'An unfinished request was recovered in this tab. Keep the original event and receipt.',
  local:'Receipt recovery storage unavailable. Save the receipt before leaving this page.',
  wait:'Registering…'
});
const ru = {
  title:'Событие. Неизменяемая запись.', intro:'Попробуйте блокчейн-журнал событий. Без кошелька и управления приватными ключами.',
  event:'Тестовое событие', privacy:'Текст остаётся в браузере. В цепочку попадает только отпечаток со случайной солью. Не вводите секреты.',
  register:'Зарегистрировать событие',check:'Проверить подтверждение',save:'Сохранить квитанцию',retry:'Повторить исходный запрос',new:'Новое событие',
  alpha:'Тестовая цепочка Alpha: история может быть сброшена. Запись доказывает включение, но не истинность, авторство или реальное время события.',
  verify:'Проверить сохранённую квитанцию',verifyHint:'Откройте квитанцию, введите исходное событие выше, затем сравните отпечаток и проверьте запись в цепочке.',
  compare:'Сравнить событие и проверить',developers:'Разработчикам и ИИ-агентам',
  devHint:'Передайте SHA-256 со случайной солью и постоянным ID запроса. Публичный пример ограничен квотами и не требует API-ключа. Сохраните ID, соль и точные байты события до отправки; повторяйте только тот же ID и тело.',
  formula:'Отпечаток = SHA-256(UTF-8("Faravel Log v1\\n") || 32 случайных байта соли || точные UTF-8 байты события). Новая соль создаёт новое событие даже для одинакового текста. API-ключ хранится только на backend.',
  pending:'Ожидается подтверждение',confirmed:'Записано в блокчейне',reverted:'Транзакция отклонена',
  pendingHint:'Подтверждения пока нет. Проверьте позже; не отправляйте это событие с новым ID.',
  confirmedHint:'Включение в канонический блок проверено через Faravel BaaS.',revertedHint:'Успешной записи нет. Сохраните квитанцию для диагностики.',
  unknown:'Результат соединения неизвестен. Исходный запрос сохранён. Проверьте или повторите именно его.',
  id:'ID запроса',commitment:'Отпечаток',transaction_hash:'Hash транзакции',block:'Блок',time:'Время блока',
  chain_id:'ID цепочки',contract:'Контракт',
  match:'Событие совпадает с сохранённым отпечатком.',mismatch:'Событие не совпадает с сохранённым отпечатком.',
  invalid:'Неверная квитанция или ошибка запроса. Сохраните квитанцию и попробуйте позже.',
  empty:'Сначала введите тестовое событие.',offline:'Сейчас проверить цепочку не удалось. Актуальное подтверждение не получено.',
  recovered:'Незавершённый запрос восстановлен в этой вкладке. Сохраните исходное событие и квитанцию.',
  local:'Хранилище восстановления недоступно. Сохраните квитанцию перед уходом со страницы.',wait:'Регистрация…'
};
let language='en', current=null, shown=null, messageKey='', busy=false, storageOK=true;
try { language=localStorage.getItem('log-language')==='ru'?'ru':'en'; } catch {}
const t = key => (language==='ru'?ru:en)[key] || en[key] || key;
const hex = bytes => [...bytes].map(b=>b.toString(16).padStart(2,'0')).join('');
async function commitment(text,salt) {
  if (!/^[a-f0-9]{64}$/.test(salt)) throw Error('salt');
  const prefix = new TextEncoder().encode('Faravel Log v1\n');
  const event = new TextEncoder().encode(text);
  const bytes = new Uint8Array(prefix.length+32+event.length);
  bytes.set(prefix); bytes.set(salt.match(/../g).map(x=>parseInt(x,16)),prefix.length);
  bytes.set(event,prefix.length+32);
  return '0x'+hex(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)));
}
function validReceipt(r) {
  return r && r.version===1 && /^[a-zA-Z0-9_-]{8,48}$/.test(r.id) &&
    /^[a-f0-9]{64}$/.test(r.salt) && /^0x[a-f0-9]{64}$/.test(r.commitment);
}
function persist() {
  try { if(current) sessionStorage.setItem('log-receipt',JSON.stringify(current));else sessionStorage.removeItem('log-receipt'); }
  catch { storageOK=false; }
}
function render() {
  document.documentElement.lang=language;
  document.querySelectorAll('[data-t]').forEach(e=>{e.textContent=t(e.dataset.t);});
  $('language').textContent=language==='en'?'RU':'EN';
  $('receipt').setAttribute('aria-label',language==='ru'?'Квитанция JSON':'Receipt JSON');
  $('register').disabled=busy || !!current;
  $('register').textContent=t(busy?'wait':'register');
  $('result').hidden=!current;
  if(!current)return;
  $('status').textContent=t(shown?.status || 'pending');
  $('message').textContent=t(messageKey || ((shown?.status || 'pending')+'Hint'))+(storageOK?'':' '+t('local'));
  $('metadata').replaceChildren();
  const data={id:current.id,commitment:current.commitment,...(shown||{})};
  for(const key of ['id','commitment','transaction_hash','block','time']) {
    if(data[key]===undefined)continue;
    const dt=document.createElement('dt'),dd=document.createElement('dd');
    dt.textContent=t(key);dd.textContent=key==='time'?new Date(data[key]).toLocaleString(language==='ru'?'ru-RU':'en-GB'):String(data[key]);
    $('metadata').append(dt,dd);
  }
  $('retry').hidden=!!shown?.transaction_hash;
  for(const id of ['check','retry','new'])$(''+id).disabled=busy;
}
async function request(method) {
  if(!current || busy)return;
  busy=true;messageKey='';render();
  try {
    const response=await fetch('/log/api/records'+(method==='GET'?'/'+current.id:''), {
      method,headers:method==='POST'?{'Content-Type':'application/json','Idempotency-Key':current.id}:{},
      body:method==='POST'?JSON.stringify({commitment:current.commitment}):undefined,
      signal:AbortSignal.timeout(35000)
    });
    const body=await response.json();
    if(body.record) {
      if(body.record.id!==current.id || body.record.commitment!==current.commitment)throw Error('binding');
      if(current.chain_id && (current.chain_id!==body.record.chain_id || current.contract!==body.record.contract || current.genesis_hash!==body.record.genesis_hash))throw Error('network binding');
      for(const key of ['chain_id','contract','genesis_hash'])current[key]=body.record[key];
      persist();
      shown=body.record;
    }
    if(!response.ok){if(shown){shown.status='pending';delete shown.block;delete shown.time;}messageKey='offline';}
    else if(body.warning)messageKey='unknown';
  } catch { if(shown){shown.status='pending';delete shown.block;delete shown.time;}messageKey='unknown'; }
  finally{busy=false;render();}
}
$('register').onclick=async()=>{
  if(!$('event').value.trim()){alert(t('empty'));return;}
  try {
    const salt=hex(crypto.getRandomValues(new Uint8Array(32)));
    current={version:1,id:crypto.randomUUID(),salt,commitment:await commitment($('event').value,salt)};
    persist();render();await request('POST');
  } catch {messageKey='invalid';render();}
};
$('check').onclick=()=>request('GET');
$('retry').onclick=()=>request('POST');
$('new').onclick=()=>{current=null;shown=null;messageKey='';persist();render();};
$('save').onclick=()=>{
  if(!current)return;
  const url=URL.createObjectURL(new Blob([JSON.stringify(current,null,2)+'\n'],{type:'application/json'}));
  const link=document.createElement('a');link.href=url;link.download='faravel-log-'+current.id+'.json';link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);
};
$('compare').onclick=async()=>{
  try {
    const file=$('receipt').files[0];
    if(!file || file.size>8192)throw Error('receipt');
    const r=JSON.parse(await file.text());if(!validReceipt(r))throw Error('receipt');
    const matches=await commitment($('event').value,r.salt)===r.commitment;
    $('comparison').textContent=t(matches?'match':'mismatch');
    current={version:1,id:r.id,salt:r.salt,commitment:r.commitment};
    for(const key of ['chain_id','contract','genesis_hash'])if(r[key])current[key]=r[key];
    shown=null;persist();render();
    await request('GET');
  } catch {$('comparison').textContent=t('invalid');}
};
$('language').onclick=()=>{
  language=language==='en'?'ru':'en';try{localStorage.setItem('log-language',language);}catch{}
  $('comparison').textContent='';render();
};
try {
  const saved=JSON.parse(sessionStorage.getItem('log-receipt')||'null');
  if(validReceipt(saved)){current=saved;messageKey='recovered';}
}catch {}
render();
