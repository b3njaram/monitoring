"""Private read-only sourcing report browser and explicit host-worker requests."""
import datetime as dt, html, json, os, re
from pathlib import Path
from decimal import Decimal, InvalidOperation
from urllib.parse import urlencode, urlsplit

PROFILES={'core':'Core — 4 TB','family':'Family — 4 TB mirrored','family8':'Family — 8 TB mirrored','plus':'Plus — 32 GB / 8 TB mirrored'}
REPORT=re.compile(r'(?:core|family|family8|plus)-\d{8}T\d{12}Z')
HOSTS={'ebay.com','ebay.com.mx','amazon.com','amazon.com.mx','dellrefurbished.com','bhphotovideo.com','cyberpuerta.mx','pcel.com'}
def e(x):return html.escape(str(x),quote=True)
def now():return dt.datetime.now(dt.timezone.utc).isoformat()
def root():return Path(os.environ.get('JOBBI_FLEET_DATA',str(Path.home()/'.local/share/jobbi-fleet')))/'sourcing'
def schema(db):
    db.execute("""CREATE TABLE IF NOT EXISTS hardware_jobs(id INTEGER PRIMARY KEY,profile TEXT NOT NULL,markets TEXT NOT NULL,target TEXT NOT NULL,state TEXT NOT NULL,created TEXT NOT NULL,finished TEXT,detail TEXT NOT NULL DEFAULT '')""")
def request(db,profile,markets,target):
    if profile not in PROFILES or markets not in ('US','MX','both') or target not in ('US','MX'):raise ValueError('Invalid sourcing request')
    db.execute('BEGIN IMMEDIATE')
    if db.execute("SELECT 1 FROM hardware_jobs WHERE state IN ('queued','running')").fetchone():raise ValueError('Search already pending')
    db.execute("INSERT INTO hardware_jobs(profile,markets,target,state,created) VALUES(?,?,?,'queued',?)",(profile,markets,target,now()))
def ids():
    p=root()
    if not p.is_dir() or p.is_symlink():return []
    return sorted((x.name for x in p.iterdir() if REPORT.fullmatch(x.name) and x.is_dir() and not x.is_symlink() and (x/'offers.json').is_file() and not (x/'offers.json').is_symlink()),key=lambda x:x.split('-',1)[1],reverse=True)[:100]
def report(rid):
    if not REPORT.fullmatch(rid) or rid not in ids():raise ValueError('Invalid report')
    p=root()/rid/'offers.json'
    if p.is_symlink() or p.stat().st_size>20_000_000:raise ValueError('Invalid report size')
    d=json.loads(p.read_text())
    if not isinstance(d,dict) or not isinstance(d.get('offers'),list):raise ValueError('Invalid sourcing report')
    return d
def safe_link(value):
    if not isinstance(value,str) or len(value)>2000:return ''
    try:
        u=urlsplit(value);host=u.hostname or ''
        return value if u.scheme=='https' and not u.username and not u.password and u.port in (None,443) and any(host==h or host.endswith('.'+h) for h in HOSTS) else ''
    except ValueError:return ''
def money(v):
    try:
        d=Decimal(str(v))
        if d.is_finite() and 0<=d<=10000000:return d
    except InvalidOperation:pass
    return None
def filtered(d,market,part,decision):
    rows=[]
    for r in d['offers']:
        if not isinstance(r,dict) or not safe_link(r.get('url')) or r.get('market') not in ('US','MX') or r.get('part') not in ('computer','hdd') or r.get('decision') not in ('candidate','review','reject'):continue
        if market!='all' and r['market']!=market or part!='all' and r['part']!=part or decision!='all' and r['decision']!=decision:continue
        rows.append(r)
    return sorted(rows,key=lambda r:(r['market'],r['part'],money(r.get('price')) if money(r.get('price')) is not None else Decimal('Infinity')))
# Keep the quote estimator's workload model in sync with AIO quote/app.js.
WORKLOAD={'music':(2,2,2),'movies':(6,4,4),'photos':(6,8,2),'files':(4,3,2),
          'passwords':(2,.5,0),'tasks':(2,1,0),'dns':(2,.5,0),'remote':(2,.5,0),'monitor':(2,1,0)}
def match_quote(raw):
    if not isinstance(raw,str) or len(raw)>10000:raise ValueError('Invalid quote export')
    try:q=json.loads(raw.strip().lstrip('\ufeff'))
    except json.JSONDecodeError:
        # Clipboard text from formatted quotes can contain nonbreaking spaces.
        # The validated fields below are identifiers, integers and booleans.
        try:q=json.loads(raw.replace('\u00a0',' ').replace('\u202f',' ').strip().lstrip('\ufeff'))
        except json.JSONDecodeError as exc:raise ValueError('Invalid JSON. Copy the configuration JSON, not the formatted price quote.') from exc
    if not isinstance(q,dict) or type(q.get('schema')) is not int or q['schema']!=1:raise ValueError('Invalid quote schema')
    apps=q.get('apps')
    if not isinstance(apps,list) or len(apps)>len(WORKLOAD) or any(not isinstance(x,str) or x not in WORKLOAD for x in apps) or len(set(apps))!=len(apps):raise ValueError('Invalid app selection')
    region=q.get('region');tb=q.get('requestedTB');ram=q.get('ramGB');mirror=q.get('mirror');own=q.get('customerHardware')
    if region not in ('US','MX') or type(tb) is not int or not 1<=tb<=100 or type(ram) is not int or ram not in (8,16,32,64,128) or type(mirror) is not bool or type(own) is not bool:raise ValueError('Invalid hardware specification')
    loads=[WORKLOAD[x] for x in apps]
    cores=max([4]+[x[0] for x in loads])
    media=bool({'movies','photos'}&set(apps))
    required_ram=16 if media or 3+sum(x[1] for x in loads)>8 else 8
    # Recalculate recommendations; never silently change the purchased spec.
    # Old schema-1 quotes lack the top-level SSD choice; retain their stated SSD
    # if present, otherwise use the new standard tier.
    rec=q.get('recommendedHardware')
    legacy_ssd=rec.get('ssdGB',256) if isinstance(rec,dict) else 256
    ssd=q.get('ssdGB',legacy_ssd)
    if type(ssd) is not int or ssd not in (256,512):raise ValueError('Invalid system SSD selection')
    currency=q.get('currency','MXN' if region=='MX' else 'USD')
    if currency not in ('USD','MXN'):raise ValueError('Invalid display currency')
    support=q.get('supportMonths',6)
    if type(support) is not int or support not in (6,12):raise ValueError('Invalid support term')
    estimate=tb
    profile=None
    if not own:
        if mirror and tb<=8 and ram<=32:profile='plus' if ram>16 else ('family' if tb<=4 else 'family8')
        elif not mirror and tb<=4 and ram<=16:profile='core'
    return dict(apps=apps,region=region,tb=tb,ram=ram,cores=cores,ssd=ssd,estimate=estimate,mirror=mirror,own=own,profile=profile,required_ram=required_ram,media=media,support=support,currency=currency)

def match_panel(match,csrf,raw='',error=''):
    a=['<section id="match-quote" class="tone-good"><div class="section-title"><span class="section-icon" aria-hidden="true">1</span><h2>Match a customer quote</h2></div><p class="muted">Copy the configuration JSON on quote.jobbisoft.com.mx and paste it below. This is a private preview; the quote is not stored.</p><form method="post" action="/hardware-match"><input type="hidden" name="csrf" value="'+e(csrf)+'"><label class="field"><span>Quote JSON</span><textarea id="quote-input" name="quote" rows="9" maxlength="10000" spellcheck="false" autocapitalize="off" autocomplete="off" placeholder="Paste configuration JSON here" required>'+e(raw)+'</textarea></label><div class="actions"><button id="paste-quote" type="button" class="secondary">Paste JSON</button><button class="primary">Match hardware</button></div><p id="paste-status" role="status"></p></form>']
    if error:a.append('<p class="quote-error" role="alert">'+e(error)+'</p>')
    if match:
        m=match
        a.append('<h3>Selected hardware</h3><p>'+e(', '.join(m['apps']) or 'Dashboard only')+'</p><p><strong>'+e(str(m['cores'])+' physical CPU cores · '+str(m['ram'])+' GB RAM · '+str(m['ssd'])+' GB system SSD · '+str(m['tb'])+' TB usable data')+'</strong></p><p>'+e(('Intel UHD 630 or newer with Quick Sync; validate acceleration.' if m['media'] else 'Basic integrated graphics; no discrete GPU required.')+(' Mirrored drives.' if m['mirror'] else ' No mirror.'))+'</p>')
        if m['ram']<m['required_ram']:a.append('<p>Selected RAM is below the '+str(m['required_ram'])+' GB planning recommendation; review compatibility. The selection has not been changed.</p>')
        if m['profile']:
            a.append('<p>Closest sourcing profile: <strong>'+e(PROFILES[m['profile']])+'</strong>. These are leads, not confirmed matches. Check physical CPU cores, SSD, RAM, bays, power and exact graphics before ordering; the preset is a search starting point and may include more storage or RAM than requested.</p><form method="post" action="/hardware-search"><input type="hidden" name="csrf" value="'+e(csrf)+'"><input type="hidden" name="profile" value="'+e(m['profile'])+'"><input type="hidden" name="markets" value="both"><input type="hidden" name="target" value="'+e(m['region'])+'"><button class="primary">Search matching profile</button></form>')
        else:a.append('<p>'+('Customer supplies hardware: verify it against the requirements above.' if m['own'] else 'No existing sourcing profile covers these requirements. Request a custom hardware quote; do not order an undersized preset.')+'</p>')
    return ''.join(a)+'</section>'

def final_quote_panel(match=None):
    m=match or {}
    region=m.get('region','US')
    currency=m.get('currency','MXN' if region=='MX' else 'USD')
    support=m.get('support',6)
    qty=0 if m.get('own') else 2 if m.get('mirror') else 1
    own='0' if m.get('own') else ''
    spec=(str(m['cores'])+' cores / '+str(m['ram'])+' GB RAM / '+str(m['ssd'])+' GB SSD / '+str(m['tb'])+' TB usable'+(' mirrored' if m['mirror'] else '')) if match else 'No configuration matched yet; verify requested hardware manually.'
    return '<section id="final-quote" class="tone-good"><div class="section-title"><span class="section-icon" aria-hidden="true">4</span><h2>Final customer quote</h2></div><p id="final-spec">'+e(spec)+'</p><p class="muted">Select listings below or enter verified costs. Conversion uses the fixed quote rate of 18 MXN per USD; edit to actual costs. Nothing is ordered or saved automatically.</p><div class="final-grid"><label class="field"><span>Market</span><select id="final-market"><option value="US"'+(' selected' if region=='US' else '')+'>El Paso</option><option value="MX"'+(' selected' if region=='MX' else '')+'>Ciudad Juárez</option></select></label><label class="field"><span>Currency</span><select id="final-currency"><option value="USD"'+(' selected' if currency=='USD' else '')+'>USD</option><option value="MXN"'+(' selected' if currency=='MXN' else '')+'>MXN</option></select></label><div class="field"><span class="markup-info"><label for="final-support">Support months</label> <button type="button" class="markup-info-icon" aria-label="About support duration" aria-describedby="support-choice-help">i</button><span id="support-choice-help" class="markup-info-tip" role="tooltip">During the selected 6- or 12-month term: onboarding, tutorials and guidance for using installed apps, setting up accounts and connecting compatible devices, and remote troubleshooting of the supplied configuration. Remote access requires customer permission. On-site visits, new hardware, data recovery and third-party fees are separate unless agreed in writing.</span></span><select id="final-support"><option value="6"'+(' selected' if support==6 else '')+'>6</option><option value="12"'+(' selected' if support==12 else '')+'>12</option></select></div><label class="field"><span>Complete computer cost (RAM + SSD included)</span><input id="final-computer" type="number" min="0" max="10000000" step="0.01" value="'+own+'" placeholder="Actual price"><small id="final-computer-source"></small></label><label class="field"><span>Data drive unit cost</span><input id="final-drive" type="number" min="0" max="10000000" step="0.01" value="'+own+'" placeholder="Actual price"><small id="final-drive-source"></small></label><label class="field"><span>Number of drives</span><input id="final-qty" type="number" min="0" max="40" step="1" value="'+str(qty)+'"></label><label class="field"><span>Total acquisition shipping, tax and other costs</span><input id="final-extra" type="number" min="0" max="10000000" step="0.01" placeholder="Enter 0 if none"></label></div><p class="muted">Include any RAM/SSD upgrades in the computer cost. Verify checkout prices, shipping, taxes, quantities, compatibility, condition and warranty.</p><dl class="final-totals"><dt>Hardware acquisition cost</dt><dd id="final-hardware">—</dd><dt class="markup-info">Hardware markup (12%) <button type="button" class="markup-info-icon" aria-label="About the hardware markup" aria-describedby="markup-help">i</button><span id="markup-help" class="markup-info-tip" role="tooltip">The 12% hardware markup helps cover sourcing, compatibility checks, procurement and handling, and the risk of defective hardware and covered warranty replacements. It also contributes to business overhead and profit. Installation and support are priced separately.</span></dt><dd id="final-markup">—</dd><dt><span class="markup-info">Installation and support <button type="button" class="markup-info-icon" aria-label="About included support" aria-describedby="support-help">i</button><span id="support-help" class="markup-info-tip" role="tooltip">During the selected 6- or 12-month term: onboarding, tutorials and guidance for using installed apps, setting up accounts and connecting compatible devices, and remote troubleshooting of the supplied configuration. Remote access requires customer permission. On-site visits, new hardware, data recovery and third-party fees are separate unless agreed in writing.</span></span></dt><dd id="final-service">—</dd><dt>Customer total before applicable sales tax or delivery</dt><dd id="final-total">—</dd><dt><span class="markup-info">Optional annual maintenance (not included in total) <button type="button" class="markup-info-icon" aria-label="About annual maintenance" aria-describedby="annual-help">i</button><span id="annual-help" class="markup-info-tip" role="tooltip">Optional yearly renewal: continued limited support and tutorials, scheduled server health and storage checks, backup status review, compatible software and security updates with customer approval, and remote troubleshooting. Parts, new backup storage, data recovery, on-site visits and third-party fees are separate unless agreed in writing. No mandatory subscription.</span></span></dt><dd id="final-annual">—</dd></dl><label class="field final-confirm"><input type="checkbox" id="final-confirm"> I verified all costs and the selected configuration.</label><button type="button" class="primary" id="final-copy" disabled>Copy final quote</button> <button type="button" class="secondary" id="final-order" disabled>Create order from quote</button><p id="final-status" role="status"></p><textarea id="final-output" rows="6" readonly aria-label="Final quote text" hidden></textarea></section>'

def render(db,csrf,params,match=None):
    reports=ids();rid=params.get('report',reports[0] if reports else '')
    market=params.get('market','all');part=params.get('part','all');decision=params.get('decision','candidate')
    if market not in ('all','US','MX') or part not in ('all','computer','hdd') or decision not in ('all','candidate','review','reject'):raise ValueError('Invalid filter')
    def options(items,current):return ''.join(f'<option value="{e(k)}" {"selected" if k==current else ""}>{e(v)}</option>' for k,v in items)
    job=db.execute('SELECT * FROM hardware_jobs ORDER BY id DESC LIMIT 1').fetchone()
    a=[match_panel(match,csrf,params.get('_quote_raw',''),params.get('_quote_error','')),'<section id="find-hardware" class="tone-purple"><div class="section-title"><span class="section-icon" aria-hidden="true">2</span><h2>Find hardware</h2></div><p>Uses the existing AIO hardware finder and authorized eBay Browse API on your Mac Mini. Other suppliers are prepared search links unless collection is authorized. No automatic purchases.</p><form class="filters" method="post" action="/hardware-search"><input type="hidden" name="csrf" value="'+e(csrf)+'"><label class="field"><span>Build</span><select name="profile">'+options(PROFILES.items(),'family')+'</select></label><label class="field"><span>Markets</span><select name="markets">'+options([('both','US & Mexico'),('US','US'),('MX','Mexico')],'both')+'</select></label><label class="field"><span>Target market</span><select name="target">'+options([('US','USD'),('MX','MXN')],'US')+'</select></label><button class="primary">Search hardware</button></form>']
    if job:a.append('<p>Latest search: '+e(job['state'])+' — '+e(job['detail'] or 'Host worker required. Refresh to see results.')+'</p>')
    a.append('</section>')
    if not reports:return ''.join(a)+'<section id="saved-listings"><h2>No reports imported</h2><p>Configure the host sourcing worker to import the previous AIO reports and process requested searches.</p></section>'+final_quote_panel(match)
    d=report(rid)
    a.append('<section id="saved-listings" class="tone-blue"><div class="section-title"><span class="section-icon" aria-hidden="true">3</span><h2>Saved listings</h2></div><form class="filters" method="get" action="/"><input type="hidden" name="view" value="hardware"><label class="field"><span>Report</span><select name="report">'+options([(r,r) for r in reports],rid)+'</select></label><label class="field"><span>Market</span><select name="market">'+options([('all','All'),('US','US'),('MX','Mexico')],market)+'</select></label><label class="field"><span>Part</span><select name="part">'+options([('all','All'),('computer','Server'),('hdd','Drive')],part)+'</select></label><label class="field"><span>Screening</span><select name="decision">'+options([(v,v.title()) for v in ('all','candidate','review','reject')],decision)+'</select></label><button class="secondary">Filter</button></form>')
    rows=filtered(d,market,part,decision)
    page=int(params.get('page','1'))
    if not 1<=page<=max(1,(len(rows)+49)//50):raise ValueError('Invalid page')
    a.append('<p class="muted">'+str(len(rows))+' matching leads. Prices are not landed costs; verify exact configuration, shipping, taxes and warranty. USD and MXN are sorted separately.</p><div class="cards">')
    for r in rows[(page-1)*50:page*50]:
        price=money(r.get('price'));shipping=money(r.get('shipping'))
        use=''
        currency=r.get('currency')
        if price is not None and currency in ('USD','MXN') and r['decision']!='reject':
            use='<button type="button" class="secondary use-listing" data-part="'+e(r['part'])+'" data-price="'+e(str(price))+'" data-currency="'+e(currency)+'" data-title="'+e(str(r.get('title',''))[:300])+'" data-shipping="'+e(str(shipping) if shipping is not None else 'unknown')+'">Use in final quote</button>'
        a.append('<article class="appliance"><h3>'+e(str(r.get('title',''))[:300])+'</h3><p>'+e(r['market']+' · '+str(r.get('supplier',''))+' · '+str(r.get('condition','')))+'</p><p><strong>'+e((str(price)+' '+str(r.get('currency',''))) if price is not None else 'Price unknown')+'</strong> · Shipping '+e(str(shipping) if shipping is not None else 'unverified')+'</p><p class="muted">'+e(str(r.get('decision'))+' · '+str(r.get('reason',''))[:400])+'</p><a class="button secondary" rel="noopener noreferrer" target="_blank" href="'+e(safe_link(r['url']))+'">Open listing</a>'+use+'</article>')
    a.append('</div>')
    for n,label in ((page-1,'Previous'),(page+1,'Next')):
        if 1<=n<=max(1,(len(rows)+49)//50):a.append('<a class="button secondary" href="/?'+e(urlencode(dict(view='hardware',report=rid,market=market,part=part,decision=decision,page=n)))+'">'+label+'</a>')
    a.append('</section><section><h2>Provider coverage</h2>')
    for entry in d.get('coverage',[])[:100]:
        if isinstance(entry,list):a.append('<p class="muted">'+e(' · '.join(str(x)[:250] for x in entry))+'</p>')
    a.append('</section>')
    return ''.join(a)+final_quote_panel(match)
