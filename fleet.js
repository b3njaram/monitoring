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
