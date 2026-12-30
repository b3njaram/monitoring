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
// Select or clear the installed-service checkboxes, not support authorization.
for(const button of document.querySelectorAll('[data-service-select-all]')){
  const group=document.getElementById(button.getAttribute('aria-controls'));
  if(!group)continue;
  const checks=[...group.querySelectorAll('input[type="checkbox"][name="services"]:not(:disabled)')];
  const all=()=>checks.length>0&&checks.every(check=>check.checked);
  const sync=()=>{button.textContent=all()?'Deselect all':'Select all';button.disabled=!checks.length;};
  button.hidden=false;
  for(const check of checks)check.addEventListener('change',sync);
  button.addEventListener('click',()=>{const checked=!all();for(const check of checks)check.checked=checked;sync();});
  sync();
}
for(const button of document.querySelectorAll('[data-copy]'))button.addEventListener('click',async()=>{const text=document.getElementById(button.dataset.copy)?.textContent;if(!text)return;try{await navigator.clipboard.writeText(text);button.textContent='Copied';}catch{button.textContent='Select the command above';}});

const quoteInput=document.getElementById('quote-input'),pasteQuote=document.getElementById('paste-quote');
if(quoteInput&&pasteQuote)pasteQuote.addEventListener('click',async()=>{const status=document.getElementById('paste-status');quoteInput.focus();try{const value=await navigator.clipboard.readText();if(!value){status.textContent='Clipboard is empty. Copy the JSON first.';return}if(value.length>quoteInput.maxLength){status.textContent='Configuration is too long. Copy only the JSON.';return}quoteInput.value=value;status.textContent='JSON pasted. Click Match hardware.'}catch{status.textContent='Use Ctrl+V, Cmd+V or your device’s Paste action in the field above.';quoteInput.focus()}});

const finalQuote=document.getElementById('final-quote');
if(finalQuote){
 const el=id=>document.getElementById('final-'+id),fields=['computer','drive','qty','extra','currency','support','market'];
 let quoteText='',orderDraft=null;
 function cents(id){const input=el(id);if(input.value.trim()===''||!input.checkValidity())return null;return Math.round(Number(input.value)*100)}
 function renderFinal(){
  const cur=el('currency').value,fmt=n=>new Intl.NumberFormat('en-US',{style:'currency',currency:cur,currencyDisplay:'code'}).format(n/100);
  const computer=cents('computer'),drive=cents('drive'),extra=cents('extra'),qty=el('qty').value!==''&&el('qty').checkValidity()?Number(el('qty').value):null;
  const market=el('market').value,fx=market==='MX'?(cur==='USD'?1/18:1):(cur==='MXN'?18:1),annual=market==='MX'?119900:9900;
  const fee=Math.round(((market==='MX'?299900:24900)+(el('support').value==='12'?annual/2:0))*fx);
  el('service').textContent=fmt(fee);el('annual').textContent=fmt(Math.round(annual*fx));quoteText='';orderDraft=null;el('order').disabled=true;
  if(computer===null||extra===null||qty===null||(qty>0&&drive===null)){for(const k of ['hardware','markup','total'])el(k).textContent='—';el('copy').disabled=true;el('output').hidden=true;return}
  const hw=computer+(drive??0)*qty+extra,markup=Math.round(hw*12/100),total=hw+markup+fee;
  for(const [k,n] of [['hardware',hw],['markup',markup],['total',total]])el(k).textContent=fmt(n);
  quoteText=['JobbiSoft Home — final quote (subject to stock and written terms)',el('spec').textContent,'Complete computer: '+fmt(computer),'Data drives: '+qty+' × '+fmt(drive??0),'Acquisition shipping, taxes and other costs: '+fmt(extra),'Hardware subtotal: '+fmt(hw),'Hardware markup: '+fmt(markup),'Installation + '+el('support').value+' months limited support: '+fmt(fee),'Total: '+fmt(total),'Applicable customer sales tax or delivery is separate. Warranty and coverage confirmed in writing.'].join('\n');
  orderDraft={market:cur==='USD'?'US':'MX',total:(total/100).toFixed(2),months:el('support').value,note:quoteText};
  el('copy').disabled=!el('confirm').checked;el('order').disabled=!el('confirm').checked;el('output').hidden=true;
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
 el('order').addEventListener('click',()=>{if(!orderDraft||!el('confirm').checked)return;try{sessionStorage.setItem('jobbi-order-draft',JSON.stringify(orderDraft));location.href='/?view=orders&new=1&quote=1'}catch{el('status').textContent='Copy the quote and create an order manually.'}});
 renderFinal();
}

// Populate the order form for review, never save a quote automatically.
if(new URLSearchParams(location.search).get('quote')==='1'){
 try{const d=JSON.parse(sessionStorage.getItem('jobbi-order-draft')),f=document.querySelector('.ops-form[action="/ops/order"]');if(d&&f&&f.elements.total){for(const k of ['market','total','months','note'])f.elements[k].value=d[k];sessionStorage.removeItem('jobbi-order-draft')}}catch{}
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

// A linked customer is canonical; allow free entry only for a new customer.
for(const select of document.querySelectorAll('[data-customer-select]')){
 const form=select.form,name=form.elements.client,contact=form.elements.contact;
 function sync(){const opt=select.selectedOptions[0],linked=!!opt?.dataset.name;
   name.readOnly=contact.readOnly=linked;
   if(linked){name.value=opt.dataset.name;contact.value=opt.dataset.contact||'';}
 }
 select.addEventListener('change',sync);sync();
}
for(const form of document.querySelectorAll('.ops-form')){
 let pending=false;
 form.addEventListener('submit',event=>{if(pending){event.preventDefault();return}pending=true;});
}
// Spanish presentation is local to the browser. Never translate form values,
// customer records, command output, release identifiers or signed payloads.
(()=>{
 const labels={
  'Business':'Negocio','Customers':'Clientes','Orders':'Pedidos','Profitability':'Rentabilidad','Documents':'Documentos','Orders & warranty':'Pedidos y garantía','JobbiSoft Operations':'JobbiSoft Operations','Sales and payments':'Ventas y pagos','Net received':'Neto recibido','Outstanding':'Pendiente','Open order':'Abrir pedido','Open appliance':'Abrir equipo','New order':'Nuevo pedido','Customer record':'Registro de cliente','New customer':'Nuevo cliente','Create separate customer':'Crear cliente independiente','Save customer':'Guardar cliente','Add customer':'Añadir cliente','Customer':'Cliente','Choose customer':'Selecciona cliente','Search customers':'Buscar clientes','Search orders':'Buscar pedidos','No records yet.':'Aún no hay registros.','Contact':'Contacto','Location':'Ubicación','Asset':'Equipo','Support ends':'Fin de soporte','Warranty ends':'Fin de garantía','Opened':'Fecha de apertura','Agreed total':'Total acordado','Agreed':'Acordado','Received':'Recibido','Status':'Estado','Order status':'Estado del pedido','Link appliance (optional)':'Vincular equipo (opcional)','No appliance selected':'Sin equipo seleccionado','Delivery date':'Fecha de entrega','Hardware condition':'Condición del equipo','Quoted':'Cotizado','Accepted':'Aceptado','Procurement':'Adquisición','Installing':'Instalando','Delivered':'Entregado','Cancelled':'Cancelado','New':'Nuevo','Refurbished':'Reacondicionado','Notes':'Notas','Save order':'Guardar pedido','Order details':'Detalles del pedido','Payment type':'Tipo de pago','Deposit':'Anticipo','Balance':'Saldo','Refund':'Reembolso','Amount':'Importe','Date':'Fecha','Type':'Tipo','Payments':'Pagos','Record payment':'Registrar pago','Component warranties':'Garantías de componentes','Component':'Componente','Provider':'Proveedor','Expires':'Vence','Save warranty':'Guardar garantía','Recorded expenses':'Gastos registrados','Record actual cost':'Registrar costo real','Record expense':'Registrar gasto','Order contribution':'Contribución por pedido','Estimated contribution':'Contribución estimada','Recorded costs':'Costos registrados','Net received less recorded expenses':'Neto recibido menos gastos registrados','Cost category':'Categoría de costo','Choose order':'Seleccionar pedido','Costs':'Costos','Cost':'Costo','Labor':'Mano de obra','Shipping':'Envío','Overhead':'Gastos generales','Fees':'Comisiones','Other':'Otros','Customer documents':'Documentos del cliente','Quotation':'Cotización','Warranty summary':'Resumen de garantía','Delivery acceptance':'Aceptación de entrega','Document':'Documento','Orders to link':'Pedidos por vincular','Create order from quote':'Crear pedido desde cotización',
  'Saving an agreed price creates a linked order unless an existing order needs review.':'Guardar el precio acordado crea un pedido vinculado, salvo si hay un pedido pendiente de vincular.',
  'Manage customers and their linked appliances and orders.':'Administra clientes y sus equipos y pedidos vinculados.',
  'Manage sales, payments, delivery and coverage.':'Administra ventas, pagos, entregas y cobertura.',
  'Track recorded revenue and actual costs in each currency.':'Consulta ingresos y costos reales por moneda.',
  'Create customer quotations, receipts and warranty documents.':'Crea cotizaciones, recibos y documentos de garantía.',

  'Select all':'Seleccionar todos','Deselect all':'Deseleccionar todos','Leave blank if not yet priced.':'Deja en blanco si aún no hay precio.',
  'JobbiSoft / Management console':'JobbiSoft / Consola de administración','Actions':'Acciones','Installed services':'Servicios instalados','Not reporting':'Sin reportes','No asset ID':'Sin identificador',
  'WORKSPACE':'ESPACIO DE TRABAJO','Main navigation':'Navegación principal','Overview':'Resumen','Appliances':'Equipos','Discovery':'Detección','Hardware':'Hardware','Rollouts':'Despliegues','Settings':'Ajustes',
  'Sale details':'Datos de venta','Sale currency':'Moneda de venta','Agreed sale price':'Precio de venta acordado','Not priced':'Sin precio','Business creates the linked order automatically when an agreed price is entered. Leave blank if not yet priced.':'Business crea el pedido vinculado automáticamente al ingresar el precio acordado. Deja en blanco si aún no hay precio.','Operations':'Operaciones','Tools':'Herramientas','Customer inventory':'Inventario de clientes','Management console':'Consola de administración','Your operations at a glance':'Tus operaciones de un vistazo','Manage appliances, customer orders, payments and software releases.':'Administra equipos, cobertura de clientes y versiones de software.',
  'FLEET / OVERVIEW':'FLOTA / RESUMEN','FLEET / INVENTORY':'FLOTA / INVENTARIO','FLEET / APPLIANCE':'FLOTA / EQUIPO','FLEET / CONFIGURATION':'FLOTA / CONFIGURACIÓN','FLEET / DISCOVERY':'FLOTA / DETECCIÓN','FLEET / PROCUREMENT':'FLOTA / COMPRAS','FLEET / RELEASES':'FLOTA / VERSIONES',
  'Discover appliances':'Detectar equipos','+ Add appliance':'+ Añadir equipo','Add appliance':'Añadir equipo','Add first appliance':'Añadir primer equipo','Edit appliance':'Editar equipo','Registered appliances':'Equipos registrados','Active support plans':'Planes de soporte activos','Updates reported':'Actualizaciones reportadas','Needs attention':'Requiere atención',
  'Based on sale date':'Según fecha de venta','From received health reports':'Según reportes recibidos','Warnings or stale reports':'Alertas o reportes antiguos','Recent customer records and reported health.':'Registros recientes y estado de los equipos.','View all':'Ver todos','Open':'Abrir','Edit':'Editar','Support':'Soporte','Warranty':'Garantía','Release':'Versión','Storage free':'Espacio libre','Recent report':'Reporte reciente','Discovery activity':'Actividad de detección','No discovery scan yet':'Aún no hay búsquedas de equipos','Open discovery':'Abrir detección','Release management':'Gestión de versiones','Plan approved updates without executing remote commands.':'Planifica actualizaciones sin ejecutar comandos remotos.','Open rollouts':'Abrir despliegues',
  'Your fleet starts here':'Tu flota empieza aquí','Discover an authorized appliance over SSH, or add your first customer manually.':'Detecta un equipo autorizado por SSH o añade tu primer cliente manualmente.','Search your customer inventory and manage individual servers.':'Busca en el inventario de clientes y administra cada servidor.','Search inventory':'Buscar en inventario','Client, location, hostname or asset ID':'Cliente, ubicación, nombre de host o ID del equipo','Health status':'Estado del equipo','All appliances':'Todos los equipos','Not reporting':'Sin reporte','Filter':'Filtrar','Registration drafts':'Borradores de registro','Incomplete records are not counted as sold appliances or eligible for rollouts.':'Los registros incompletos no cuentan como equipos vendidos ni aptos para despliegues.','Resume':'Continuar','Discard':'Descartar','No matching appliances':'No hay equipos coincidentes','Try another filter or add an appliance.':'Prueba otro filtro o añade un equipo.',
  'Back to inventory':'Volver al inventario','Complete the four sections. Discovery drafts stay separate until you save the customer record.':'Completa las cuatro secciones. Los borradores se mantienen separados hasta guardar el registro.','Customer':'Cliente','Access':'Acceso','Coverage':'Cobertura','Services':'Servicios','Back':'Atrás','Continue':'Continuar','Form progress':'Progreso del formulario','Customer & appliance':'Cliente y equipo','Customer details':'Datos del cliente','Client name':'Nombre del cliente','Location':'Ubicación','Contact':'Contacto','Serial / asset ID':'Serie / ID del equipo','Date sold':'Fecha de venta','Identify the customer and their hardware.':'Identifica al cliente y su equipo.','Private SSH hostname / alias':'Nombre de host / alias SSH privado','SSH username':'Usuario SSH','SSH port':'Puerto SSH','Local SSH key filename':'Archivo local de clave SSH','Coverage & software':'Cobertura y software','Free support months':'Meses de soporte gratuito','Free service months':'Meses de servicio gratuito','Warranty months':'Meses de garantía','Installed release':'Versión instalada','Support notes (no passwords)':'Notas de soporte (sin contraseñas)','Save appliance':'Guardar equipo','Save draft':'Guardar borrador','Select the applications actually installed on this appliance.':'Selecciona las aplicaciones instaladas en el equipo.',
  'Appliance actions':'Acciones del equipo','Free support':'Soporte gratuito','Last verified backup':'Último respaldo verificado','Health & reporting':'Estado y reportes','Refresh status':'Actualizar estado','Private access & reporting':'Acceso privado y reportes','Remote access':'Acceso remoto','Connect remotely':'Conectar de forma remota','Direct SSH':'SSH directo','Direct SSH command':'Comando SSH directo','Copy SSH command':'Copiar comando SSH','Copy relay SSH command':'Copiar comando SSH del relay','Copy administrator SSH command':'Copiar comando SSH de administrador','Copied':'Copiado','Select the command above':'Selecciona el comando anterior','Guided SSH setup':'Configuración guiada de SSH','Advanced: manual provisioning':'Avanzado: aprovisionamiento manual','Advanced: manual listener assignment':'Avanzado: asignación manual del puerto','Verified public host keys':'Claves públicas del host verificadas','Dedicated support account':'Cuenta exclusiva de soporte','Not configured.':'Sin configurar.','Relay not configured.':'Relay sin configurar.','No active relay connection reported':'Sin conexión activa reportada','Technical key details (optional)':'Detalles técnicos de claves (opcional)','Existing relay assignment registered':'Asignación de relay registrada','Save relay assignment':'Guardar asignación de relay','Import provisioned assignment':'Importar asignación aprovisionada','Provisioned relay listener port':'Puerto del relay aprovisionado','Public assignment JSON from dedicated relay':'JSON público de asignación del relay dedicado','Recent SSH access activity':'Actividad reciente de acceso SSH','No activity recorded yet.':'Aún no hay actividad registrada.','Generate enrollment code':'Generar código de registro','Manage enrollment':'Administrar registro','Revoke agent':'Revocar agente','Issue / rotate token':'Emitir / rotar token','Revoke reporting':'Revocar reportes','Customer explicitly authorizes health reporting':'El cliente autoriza explícitamente los reportes de estado','Customer support authorization and enrollment required.':'Se requiere autorización de soporte y registro del cliente.','Remove appliance':'Eliminar equipo','Type REMOVE to confirm':'Escribe REMOVE para confirmar','No maintenance requests yet.':'Aún no hay solicitudes de mantenimiento.',
  'Request maintenance':'Solicitar mantenimiento','Operation':'Operación','Target application or service':'Aplicación o servicio de destino','Exact revision or package tag':'Revisión exacta o etiqueta del paquete','Application groups':'Grupos de aplicaciones','Schedule for later (UTC, optional)':'Programar para después (UTC, opcional)','Request history':'Historial de solicitudes','Cancel request':'Cancelar solicitud','Advanced: signed host updates':'Avanzado: actualizaciones firmadas del host','Signed management updates':'Actualizaciones de administración firmadas','No specific target':'Sin destino específico',
  'Discovery setup':'Configuración de detección','SSH discovery worker':'Servicio de detección SSH','Scan reachable appliances':'Buscar equipos accesibles','Run SSH discovery check':'Ejecutar comprobación SSH','Discovered drafts':'Borradores detectados','Latest scan':'Última búsqueda','Waiting for the host worker.':'Esperando al servicio del host.','No unassigned appliances':'No hay equipos sin asignar','Hardware sourcing':'Búsqueda de hardware','Hardware workflow':'Flujo de hardware','Match hardware':'Buscar hardware compatible','Use listing':'Usar oferta','Manual cost':'Costo manual','Coverage defaults':'Cobertura predeterminada','Save defaults':'Guardar valores predeterminados','Applied to new customer records only.':'Se aplica solo a nuevos clientes.',
  'Plan release':'Planificar versión','Plan update':'Planificar actualización','Approved release tag':'Etiqueta de versión aprobada','Appliance scope':'Alcance de equipos','All eligible appliances':'Todos los equipos elegibles','Choose an approved release to create a plan.':'Elige una versión aprobada para crear un plan.','Planning only. No update has been installed by this action.':'Solo planificación. Esta acción no instala actualizaciones.','Rollout history':'Historial de despliegues','No rollout plans':'No hay planes de despliegue','Request installation for selected plans':'Solicitar instalación de planes seleccionados','Request verification for selected plans':'Solicitar verificación de planes seleccionados','Install after (UTC, optional)':'Instalar después de (UTC, opcional)','Verify after (UTC, optional)':'Verificar después de (UTC, opcional)',
  "Update appliances":"Actualizar equipos","Update appliance":"Actualizar equipo","Software updates":"Actualizaciones de software","Request the latest compatible updates for your appliances.":"Solicita las últimas actualizaciones compatibles para tus equipos.","Appliance details":"Detalles del equipo","How updates work":"Cómo funcionan las actualizaciones","ready":"listos","Ready":"Listo","Update selected":"Actualizar seleccionados","Update all":"Actualizar todos","Remote access not authorized":"Acceso remoto no autorizado","Enrollment revoked":"Registro revocado","Maintenance already queued":"Mantenimiento en cola","Maintenance in progress":"Mantenimiento en curso","Each appliance checks and installs its latest compatible approved application updates. Local owner approval may be required. Requests expire after 30 minutes if not claimed.":"Cada equipo comprueba e instala las últimas actualizaciones de aplicaciones aprobadas y compatibles. Puede requerir aprobación local del propietario. Las solicitudes caducan después de 30 minutos si no se aceptan.","Queued requests are not completed installations.":"Las solicitudes en cola aún no son instalaciones completadas.","queued":"en cola","skipped":"omitidos","Update all includes every currently eligible appliance, even if unchecked. Unavailable appliances are skipped.":"Actualizar todos incluye todos los equipos elegibles, incluso sin marcar. Se omiten los equipos no disponibles.","No registered appliances yet.":"Aún no hay equipos registrados.","Update activity":"Actividad de actualizaciones","No update requests yet.":"Aún no hay solicitudes de actualización.","Application updates":"Actualizaciones de aplicaciones","Approved release":"Versión aprobada","Check for updates":"Buscar actualizaciones","Advanced release requests":"Solicitudes de versiones avanzadas","Plan an exact release":"Planificar una versión exacta","Release history":"Historial de versiones","No release plans":"Sin planes de versiones","Pending":"Pendiente","Claimed":"Aceptada","Succeeded":"Completada","Failed":"Fallida","Rejected":"Rechazada","Expired":"Caducada","Cancelled":"Cancelada","Unknown":"Desconocido","Incomplete records are not counted as sold appliances or eligible for updates.":"Los registros incompletos no cuentan como equipos vendidos ni son elegibles para actualizaciones.",
  'Appearance: Auto':'Apariencia: automática','Appearance: Light':'Apariencia: clara','Appearance: Dark':'Apariencia: oscura','Change appearance':'Cambiar apariencia'
 };
 let lang='en';try{lang=localStorage.getItem('jobbi-fleet-language')==='es'?'es':'en'}catch{}
 const host=document.querySelector('.top-right');if(!host)return;
 const button=document.createElement('button');button.type='button';button.id='language-toggle';button.className='secondary';host.append(button);
 const original=new WeakMap(),attrOriginal=new WeakMap();
 function translate(root=document.body){
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT);let node;
  while((node=walker.nextNode())){
   const parent=node.parentElement;if(!parent||parent.closest('script,style,code,pre,textarea,#language-toggle,[data-no-translate]'))continue;
   if(!parent.closest('nav,header,button,label,option,legend,summary,.eyebrow,.nav-label,.sidebar-foot,footer,.metric,.heading,.section-head,.wizard-progress,.empty,p.muted,.update-panel,.overview-workflows,.legacy-updates,.ops-kpis,.ops-table th'))continue;
   if(parent.closest('.update-client,.update-history .history strong')||parent.closest('option:not([value])')||new URLSearchParams(location.search).get('view')==='device'&&parent.closest('.heading h1,.heading p'))continue;
   const raw=node.nodeValue.trim();const previous=original.get(node);const source=previous&&(raw===previous||raw===labels[previous])?previous:raw;
   if(!Object.hasOwn(labels,source))continue;original.set(node,source);
   const next=lang==='es'?labels[source]:source;if(raw!==next)node.nodeValue=node.nodeValue.replace(raw,next);
  }
  for(const el of root.querySelectorAll('[placeholder],[aria-label]')){
   if(el===button)continue;const saved=attrOriginal.get(el)||{};
   for(const key of ['placeholder','aria-label']){const raw=el.getAttribute(key);if(!raw)continue;const source=saved[key]||raw;if(!Object.hasOwn(labels,source))continue;saved[key]=source;const next=lang==='es'?labels[source]:source;if(raw!==next)el.setAttribute(key,next);}
   attrOriginal.set(el,saved);
  }
 }
 function apply(){document.documentElement.lang=lang;button.textContent=lang==='es'?'English':'Español';button.setAttribute('aria-label',lang==='es'?'Cambiar a inglés':'Switch to Spanish');translate();}
 button.onclick=()=>{lang=lang==='es'?'en':'es';try{localStorage.setItem('jobbi-fleet-language',lang)}catch{}apply()};
 new MutationObserver(()=>translate()).observe(document.body,{subtree:true,childList:true,characterData:true});
 apply();
})();



// Draw the health distribution from the counts rendered by the server.
for(const ring of document.querySelectorAll('.fleet-ring')){
  const good=Number(ring.dataset.goodEnd),warn=Number(ring.dataset.warnEnd);
  if(Number.isFinite(good)&&Number.isFinite(warn)&&good>=0&&warn>=good&&warn<=100){
    ring.style.setProperty('--good-end',good+'%');ring.style.setProperty('--warn-end',warn+'%');
  }
}

// Keep the selected action available only while at least one eligible row is checked.
const bulkForm=document.querySelector('#bulk-update-form');
if(bulkForm){
  const selected=bulkForm.querySelector('button[value="selected"]');
  const sync=()=>{selected.disabled=!bulkForm.querySelector('input[name="appliance"]:checked:not(:disabled)');};
  bulkForm.addEventListener('change',sync);sync();
}
