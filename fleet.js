document.documentElement.classList.add('js-ready');
for(const form of document.querySelectorAll('.editor')){
  const sections=[...form.querySelectorAll('fieldset')],actions=form.querySelector('.form-actions'),save=actions.querySelector('.save-appliance');
  if(sections.length!==4||!save)continue;
  const titles=['Customer','Access','Coverage','Services'];
  const progress=document.createElement('ol');progress.className='wizard-progress';progress.setAttribute('aria-label','Form progress');
  const items=titles.map(title=>{const li=document.createElement('li');li.textContent=title;progress.append(li);return li});
  form.prepend(progress);
  const prev=document.createElement('button'),next=document.createElement('button');
  prev.type=next.type='button';prev.className='secondary step-back';next.className='primary wizard-next';prev.textContent='Back';next.textContent='Continue';
  actions.prepend(prev);actions.insertBefore(next,save);
  let step=0;
  function show(n,focus=false){step=n;sections.forEach((s,i)=>{s.hidden=i!==step;items[i].classList.toggle('done',i<step);if(i===step)items[i].setAttribute('aria-current','step');else items[i].removeAttribute('aria-current')});prev.hidden=step===0;next.hidden=step===sections.length-1;save.hidden=!next.hidden;if(focus){sections[step].querySelector('input,textarea,select')?.focus();}}
  function valid(section){for(const input of section.querySelectorAll('input,textarea,select'))if(!input.checkValidity()){input.reportValidity();return false}return true}
  prev.onclick=()=>show(step-1,true);
  next.onclick=()=>{if(valid(sections[step]))show(step+1,true)};
  form.noValidate=true;
  form.addEventListener('submit',event=>{if(event.submitter?.classList.contains('save-draft'))return;if(step<sections.length-1){event.preventDefault();next.click();return}for(let i=0;i<sections.length;i++){const invalid=[...sections[i].querySelectorAll('input,textarea,select')].find(el=>!el.checkValidity());if(invalid){event.preventDefault();show(i);invalid.reportValidity();return}}});
  show(0);
}
for(const button of document.querySelectorAll('[data-copy]'))button.addEventListener('click',async()=>{const text=document.getElementById(button.dataset.copy)?.textContent;if(!text)return;try{await navigator.clipboard.writeText(text);button.textContent='Copied';}catch{button.textContent='Select the command above';}});

const quoteInput=document.getElementById('quote-input'),pasteQuote=document.getElementById('paste-quote');
if(quoteInput&&pasteQuote)pasteQuote.addEventListener('click',async()=>{const status=document.getElementById('paste-status');quoteInput.focus();try{const value=await navigator.clipboard.readText();if(!value){status.textContent='Clipboard is empty. Copy the JSON first.';return}if(value.length>quoteInput.maxLength){status.textContent='Configuration is too long. Copy only the JSON.';return}quoteInput.value=value;status.textContent='JSON pasted. Click Match hardware.'}catch{status.textContent='Use Ctrl+V, Cmd+V or your device’s Paste action in the field above.';quoteInput.focus()}});

const finalQuote=document.getElementById('final-quote');
if(finalQuote){
 const el=id=>document.getElementById('final-'+id),fields=['computer','drive','qty','extra','currency','support','market'];
 let quoteText='';
 function cents(id){const input=el(id);if(input.value.trim()===''||!input.checkValidity())return null;return Math.round(Number(input.value)*100)}
 function renderFinal(){
  const cur=el('currency').value,fmt=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:cur,currencyDisplay:'code'}).format(n/100);
  const computer=cents('computer'),drive=cents('drive'),extra=cents('extra'),qty=el('qty').value!==''&&el('qty').checkValidity()?Number(el('qty').value):null;
  const market=el('market').value,fx=market==='MX'?(cur==='USD'?1/18:1):(cur==='MXN'?18:1),annual=market==='MX'?119900:9900;
  const fee=Math.round(((market==='MX'?299900:24900)+(el('support').value==='12'?annual/2:0))*fx);
  el('service').textContent=fmt(fee);el('annual').textContent=fmt(Math.round(annual*fx));quoteText='';
  if(computer===null||extra===null||qty===null||(qty>0&&drive===null)){for(const k of ['hardware','markup','total'])el(k).textContent='—';el('copy').disabled=true;el('output').hidden=true;return}
  const hw=computer+(drive??0)*qty+extra,markup=Math.round(hw*12/100),total=hw+markup+fee;
  for(const [k,n] of [['hardware',hw],['markup',markup],['total',total]])el(k).textContent=fmt(n);
  quoteText=['JobbiSoft Home — final quote (subject to stock and written terms)',el('spec').textContent,'Complete computer: '+fmt(computer),'Data drives: '+qty+' × '+fmt(drive??0),'Acquisition shipping, taxes and other costs: '+fmt(extra),'Hardware subtotal: '+fmt(hw),'Hardware markup: '+fmt(markup),'Installation + '+el('support').value+' months limited support: '+fmt(fee),'Total: '+fmt(total),'Applicable customer sales tax or delivery is separate. Warranty and coverage confirmed in writing.'].join('\n');
  el('copy').disabled=!el('confirm').checked;el('output').hidden=true;
 }
 for(const k of fields)el(k).addEventListener('input',()=>{el('confirm').checked=false;el('status').textContent='';if(k==='computer'||k==='drive')el(k+'-source').textContent='Manual cost';if(k==='currency'){for(const n of ['computer','drive','extra'])el(n).value='';for(const n of ['computer','drive'])el(n+'-source').textContent='';el('status').textContent='Currency changed; reselect listings or enter costs in the new currency.'}renderFinal()});
 el('confirm').addEventListener('change',renderFinal);
 for(const button of document.querySelectorAll('.use-listing'))button.addEventListener('click',()=>{
  const d=button.dataset,k=d.part==='computer'?'computer':'drive',target=el('currency').value,price=Number(d.price),converted=d.currency===target?price:d.currency==='USD'?price*18:price/18;
  el(k).value=converted.toFixed(2);if(k==='drive'&&Number(el('qty').value)===0)el('qty').value='1';
  el(k+'-source').textContent=d.title+' — '+d.currency+' '+d.price+'; shipping '+d.shipping+' (enter actual landed extras separately).';
  el('confirm').checked=false;el('status').textContent='Listing price added. Verify options, quantities and shipping.';renderFinal();finalQuote.scrollIntoView({block:'start'});
 });
 el('copy').addEventListener('click',async()=>{if(!quoteText||!el('confirm').checked)return;el('output').value=quoteText;try{await navigator.clipboard.writeText(quoteText);el('status').textContent='Final quote copied.'}catch{el('output').hidden=false;el('output').focus();el('output').select();el('status').textContent='Select and copy the final quote text.'}});
 renderFinal();
}

for(const icon of document.querySelectorAll('.markup-info-icon')){icon.addEventListener('click',()=>icon.focus());icon.addEventListener('keydown',event=>{if(event.key==='Escape')icon.blur()})}

// Follow the system appearance by default, with an optional local override.
const themeButton=document.getElementById('theme-toggle');
if(themeButton){
  const modes=['auto','light','dark'];
  let mode='auto';
  try{const saved=localStorage.getItem('jobbi-fleet-appearance');if(modes.includes(saved))mode=saved}catch{}
  function applyTheme(){
    if(mode==='auto')delete document.documentElement.dataset.theme;
    else document.documentElement.dataset.theme=mode;
    themeButton.textContent='Appearance: '+mode[0].toUpperCase()+mode.slice(1);
    themeButton.setAttribute('aria-label','Change appearance, currently '+mode);
  }
  themeButton.addEventListener('click',()=>{
    mode=modes[(modes.indexOf(mode)+1)%modes.length];
    try{localStorage.setItem('jobbi-fleet-appearance',mode)}catch{}
    applyTheme();
  });
  applyTheme();
}

// Keep the original request payload and server validation. Show exactly the
// target type that the operation accepts; do not silently pick a service.
for(const form of document.querySelectorAll('.maintenance-form')){
  const operation=form.elements.operation,target=form.elements.target,revision=form.elements.revision;
  const targetField=target.closest('.field'),revisionField=revision.closest('.field');
  const placeholder=target.querySelector('option[value=""]');
  function updateFields(){
    const op=operation.value;
    const group=op==='vendor-update'?'Application groups':(['restart','service-events'].includes(op)?'Services':'');
    const requiresRevision=['host-verify','host-activate','host-prepare-rollback','package-update'].includes(op);
    targetField.hidden=!group;target.disabled=!group;target.required=!!group;
    placeholder.textContent=group?'Choose a target':'Not applicable';
    for(const optgroup of target.querySelectorAll('optgroup')){
      optgroup.hidden=optgroup.label!==group;optgroup.disabled=optgroup.hidden;
    }
    target.value='';
    revisionField.hidden=!requiresRevision;revision.disabled=!requiresRevision;revision.required=requiresRevision;
    revision.value='';
    revision.placeholder=op==='package-update'?'jobbi-home-v1.0.0':'40-character commit SHA';
    revision.pattern=op==='package-update'?'jobbi-home-v(?:0|[1-9][0-9]{0,5})(?:\\.(?:0|[1-9][0-9]{0,5})){2}':'[0-9a-f]{40}';
    revisionField.querySelector('span').textContent=op==='package-update'?'Approved package tag':'Exact host revision (SHA)';
  }
  operation.addEventListener('change',updateFields);
  updateFields();
}
