'use strict';
const $=id=>document.getElementById(id);
let token,latest,editing=false,refreshing=false,lastMessage='',webEditing=false,found=[],nextRefresh;
const fmtBytes=n=>{let i=0;while(n>=1000&&i<4){i++;n/=1000;}return n.toLocaleString(undefined,{maximumFractionDigits:i?2:0})+' '+['B','KB','MB','GB','TB'][i];};
const stamp=t=>new Date(t*1000).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'});
let apEditing=false,wireEditing=false;
const say=(id,msg)=>{ $(id).textContent=msg; $(id).hidden=!msg; };
function uplinkTab(tab){
  for(const name of ['connect','priorities','health']){
    $(name+'Panel').hidden=tab!==name;
    $('show'+name[0].toUpperCase()+name.slice(1)).setAttribute('aria-pressed',String(tab===name));
  }
}
$('showConnect').onclick=()=>uplinkTab('connect');
$('showPriorities').onclick=()=>uplinkTab('priorities');
$('showHealth').onclick=()=>uplinkTab('health');
async function api(op,args={}) {
  const r=await fetch('/api',{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':token},body:JSON.stringify({op,...args})});
  if ((r.status===401 && op!=='login') || r.status===403) { location.reload(); throw Error('Session expired'); }
  if(r.status===413)throw Error('The selected file is too large.');
  const body=await r.json();
  if(body.error) throw Error(body.error);
  return body.data;
}
function showError(e){say('message',e.message||'Connection lost. Retry after reconnecting.');$('message').scrollIntoView({block:'nearest'});}
async function action(op,args={},prompt){
  if(prompt && !confirm(prompt)) return;
  try{
    const msg=await api(op,{...args,confirm:true});
    lastMessage='';say('message',msg);
    $('message').scrollIntoView({block:'nearest'});
    setTimeout(refresh,600);
    return true;
  }catch(e){showError(e);return false;}
}
function details(id,values){
  $(id).replaceChildren();
  for(const [k,v] of Object.entries(values)){
    const a=document.createElement('dt'),b=document.createElement('dd');
    a.textContent=k;b.textContent=v||'—';$(id).append(a,b);
  }
}
function row(id,title,info,buttons=[]){
  const el=document.createElement('div'),label=document.createElement('div'),desc=document.createElement('small');
  el.className='row';label.textContent=title;desc.textContent=info;label.append(desc);el.append(label);
  for(const [text,fn] of buttons){
    const b=document.createElement('button');b.textContent=text;b.onclick=fn;
    if(text==='Forget') b.className='ghost';el.append(b);
  }
  $(id).append(el);
}
function page(id,tab='connect'){
  if(id==='uplink')uplinkTab(tab);
  document.querySelectorAll('section').forEach(el=>el.hidden=el.id!==id);
  document.querySelectorAll('nav button').forEach(b=>b.setAttribute('aria-current',String(b.dataset.page===(id==='diag'?'settings':id==='devices'?'home':id))));
  if(location.hash!=='#'+id)history.replaceState(null,'','#'+id);
  window.scrollTo(0,0);
}
document.querySelectorAll('nav button').forEach(b=>b.onclick=()=>page(b.dataset.page));
function render(d){
  const a=d.active,l=d.link,c=d.lan,portal=d.state.includes('captive'),online=d.state==='Internet available';
  const v=d.tunnel,h=d.health,fw=d.firewall;
  const source=d.routing?.current||{},linked=!!source.name;
  const bridge=d.sessionIP===c.cidr.split('/')[0];
  const waiting=online&&v.enabled&&v.state!=='Connected';
  $('state').textContent=d.usage.limited?'Trip limit reached':waiting?'Uplink online · VPN pending':portal?'Hotel sign-in may be needed':d.state;
  $('home').firstElementChild.dataset.tone=online&&!waiting&&!d.usage.limited?'ok':'warn';
  $('summary').textContent=d.usage.limited?'Internet sharing is paused. Raise the limit or reset Trip data to resume.':portal?(v.enabled?'Turn off WireGuard to sign in, then reconnect it.':bridge?
    'Open the hotel page here, sign in, then check again.':'Join '+(d.ap.online?d.ap.ssid:'the travel LAN')+' and open the portal from that device.'):
    !linked?(d.routing?.policy.order.length?'Connect to a network or change your uplink settings.':'Internet sharing is off. Choose an uplink to reconnect.'):d.checks.dns===false?'The uplink has an IP address but its DNS server did not answer.':
    online?(v.enabled?'Check the VPN status before browsing.':'Your uplink is online.'):(source.role==='wifi'?l.ssid:'Checking the selected uplink.');
  $('badge').textContent=online?'UPLINK ONLINE':portal?'CAPTIVE PORTAL':'INTERNET STATUS';
  $('fresh').textContent=d.checking?'Checking…':d.checks.checked?'Checked '+stamp(d.checks.checked):'';
  $('routeWan').textContent=source.role==='wifi'?l.ssid:source.role==='phone'?'USB phone':source.role==='wired'?'Ethernet':'None';$('routeVpn').textContent=v.state;$('routeLan').textContent=d.ap.online?d.ap.ssid:'Off';
  $('portal').hidden=!linked||v.enabled||d.usage.limited||online;
  $('choose').textContent=a?'Change Wi-Fi':'Find Wi-Fi';
  $('check').disabled=!linked||d.checking;
  say('vpnNotice',v.enabled&&v.state!=='Connected'?'VPN protection is on. Protected clients cannot use the uplink directly while WireGuard waits for a handshake.':'');
  say('powerAlert',h.voltage==='Low voltage now'?'Low voltage detected. Check the Pi’s power supply and cable.':h.throttled?'The Pi is throttling. Check power and cooling.':'');
  const channel=l.freq===undefined?'':(+l.freq===2484?14:(+l.freq- (+l.freq<2500?2407:5000))/5);
  details('up',{'Network':l.ssid,'Adapter':a&&a.name,'Driver':a&&a.driver,'Signal':l.signal,
    'Frequency':channel?l.freq+' MHz · Ch '+channel:'','Security':l.key_mgmt==='NONE'?'Open':l.key_mgmt,
    'BSSID':l.bssid,'IPv4 address':l.ip_address,'Gateway':l.gateway});
  const uptime=Math.floor(d.uptime/3600)+'h '+Math.floor(d.uptime%3600/60)+'m';
  details('down',{'Travel LAN':c.cidr,'Private Wi-Fi':d.ap.online?d.ap.ssid:(d.ap.enabled?'Starting':'Off'),
    'Ethernet':d.ethernet.address||d.ethernet.state,'Portal':portal?'Suspected':online?'Not detected':'Unknown',
    'Uplink internet':online?'Available':(d.state.startsWith('Checking')?'Checking':'Unverified'),'VPN':v.state,'Power':h.voltage,'Uptime':uptime});
  $('clientCount').textContent=String(d.clients.length);
  $('currentWifi').hidden=!a;
  $('currentName').textContent=l.ssid||'Connecting…';
  $('currentMeta').textContent=[a?.name,l.key_mgmt,l.signal,l.ip_address].filter(Boolean).join(' · ');
  $('disconnect').disabled=!d.saved.some(s=>s.uid===l.uid)||d.busy;
  details('health',{'Input voltage':h.voltage,'CPU temperature':h.temperature===null?'Unavailable':h.temperature+' °C',
    'Throttling':h.throttled?'Active':'None','Storage free':fmtBytes(h.space),'Pi time':h.clock});
  $('healthHint').textContent=h.voltage==='Recovered'?'Voltage is normal now. The Pi recorded low voltage since boot. Check the power supply and cable.':h.voltage==='Low voltage now'?'Power is low. Use a reliable power supply and a short cable.':'Check the Pi clock if HTTPS fails after boot.';
  meterView(d.usage);firewallView(d);vpnView(v,d.busy);
  details('versions',{'Gateway':d.version,'OS':d.os,'Kernel':d.kernel,'Uptime':uptime});
  say('alert',d.conflict.length?'Subnet conflict with '+d.conflict.join(', ')+'. Choose a different LAN subnet.':
    !d.live?'The travel bridge is offline.':'');
  if(lastMessage!==d.message){say('message',d.message);lastMessage=d.message;}
  $('pending').hidden=!d.pending;
  $('remaining').textContent=(d.pendingKind==='route'?'Check routing and internet access. ':d.pendingKind==='firewall'?'Confirm web access from this device. ':d.pendingKind==='ap'?'Verify the access point. ':'Check DHCP, DNS and access. ')+'Automatic rollback in '+d.pending+' seconds.';
  $('keep').textContent=d.pendingKind==='route'?'Keep uplink settings':d.pendingKind==='firewall'?'Keep access rules':d.pendingKind==='ap'?'Keep access point':'Keep LAN settings';
  const ap=d.ap,eth=d.ethernet;
  $('apStatus').textContent=ap.ssid+' · '+(ap.online?'Online on channel '+ap.channel:ap.enabled?'Unavailable':'Off')+' · WPA2';
  if(!apEditing && (!latest || JSON.stringify(latest.ap)!==JSON.stringify(ap) || JSON.stringify(d.adapters)!==JSON.stringify(latest.adapters))){
    $('apEnabled').checked=ap.enabled;$('apIsolate').checked=!!ap.isolate;
    $('apName').value=ap.ssid;
    $('apChannel').value=String(ap.channel);
    $('apAdapter').replaceChildren();
    d.adapters.filter(v=>v.ap_capable).forEach(v=>$('apAdapter').add(new Option(v.bus+' · '+v.driver+' · '+v.name,v.mac)));
    $('apAdapter').value=ap.mac;
    $('apAdapter').onchange();
  }
  $('ethStatus').textContent=eth.state+(eth.address?' · '+eth.address:'')+(eth.applied && eth.applied!==eth.mode?' · New mode saved for next connection':'');
  if(!wireEditing){$('ethMode').value=eth.mode;$('ethWait').value=eth.timeout;wireHint();}
  for(const id of ['ethApply','apApply','keep','undo']) $(id).disabled=d.busy || (!!d.pending && !['keep','undo'].includes(id));
  for(const id of ['clients','leases']){
    const records=id==='clients'?(d.clients||[]):d.leases;
    $(id).textContent=records.length?'':id==='clients'?'No active clients detected.':'No downstream leases yet.';
    records.forEach(([exp,mac,ip,host])=>row(id,ip+(host==='*'?'':' · '+host),mac+(id==='leases'?' · '+new Date(+exp*1000).toLocaleString():'')));
  }
  if(!editing) for(const key of ['cidr','start','end']) $(key).value=c[key];
  $('apply').disabled=!d.live||d.busy||!!d.pending;
  $('lanHint').textContent=d.live?'Changing the gateway disconnects this page. Renew DHCP and confirm at the new address within five minutes.':'Activate Travel LAN before editing. The gateway also serves DNS.';
  $('systemHint').textContent=d.live?'These actions disconnect clients.':'Power controls unlock when Travel LAN is active.';
  document.querySelectorAll('[data-op]').forEach(b=>b.disabled=!d.live||!!d.pending||d.busy);
  const usable=s=>d.devices.some(v=>v.mac===s.mac);
  const preferred=d.saved.find(s=>s.uid===l.uid&&usable(s))||d.saved.find(s=>s.auto&&usable(s));
  $('reconnect').disabled=!preferred||d.busy;$('reconnect').hidden=linked&&source.role!=='wifi';
  $('reconnect').onclick=()=>action('connect',{uid:preferred.uid,auto:preferred.auto},'Reconnect to '+preferred.ssid+'? Clients will briefly lose internet.');
  if(JSON.stringify(latest?.devices)!==JSON.stringify(d.devices)){
    const prev=$('adapter').value;
    $('adapter').replaceChildren();
    d.devices.forEach(v=>$('adapter').add(new Option(v.bus+' · '+v.driver+' · '+v.name,v.mac)));
    const priority=d.routing.policy.order.find(k=>d.devices.some(v=>'wifi:'+v.mac===k));
    $('adapter').value=d.devices.some(v=>v.mac===prev)?prev:(a?.mac||priority?.slice(5)||d.devices[0]?.mac||'');
    if(prev!==$('adapter').value)$('adapter').onchange();
    $('manual').disabled=$('scan').disabled=!d.devices.length;
  }
  if(JSON.stringify(latest?.saved)!==JSON.stringify(d.saved)||latest?.link.uid!==l.uid||JSON.stringify(latest?.devices)!==JSON.stringify(d.devices)){
    $('saved').textContent=d.saved.length?'':'No saved networks.';
    d.saved.forEach(s=>{
      const buttons=[];
      if(s.connected&&s.uid!==l.uid)buttons.push(['Disconnect',()=>action('disconnect',{uid:s.uid},'Disconnect '+s.ssid+' and stop auto-join?')]);
      if(usable(s)&&!s.connected)buttons.push(['Connect',()=>action('connect',{uid:s.uid,auto:s.auto},'Switch to '+s.ssid+' on '+s.mac+'?')]);
      if(usable(s)&&(s.auto||s.connected))buttons.push([s.auto?'Stop auto-join':'Auto-join',()=>action('preference',{uid:s.uid,auto:!s.auto},(s.auto?'Stop reconnecting to ':'Automatically connect to ')+s.ssid+'?')]);
      buttons.push(['Forget',()=>action('forget',{uid:s.uid},'Forget '+s.ssid+'? This can disconnect the uplink.')]);
      row('saved',s.ssid,(s.connected?'Connected · ':usable(s)?'':'Adapter unavailable · ')+(s.auto?'Auto':'Manual')+' · '+s.security+' · '+s.mac+' · '+s.privacy+(s.auto&&s.expires?' · Until '+new Date(s.expires*1000).toLocaleDateString():''),buttons);
    });
  }
  if(window.renderExtras)renderExtras(d);
  latest=d;
}
async function refresh(){
  if(refreshing)return;
  refreshing=true;
  try{render(await api('status'));say('lost','');}
  catch(e){say('lost','Gateway unreachable. Reconnect or wait for automatic rollback if you were testing a change.');}
  finally{refreshing=false;clearTimeout(nextRefresh);nextRefresh=setTimeout(()=>{if(!document.hidden)refresh();},latest?.busy||latest?.checking||latest?.pending?2200:7500);}
}
$('login').onsubmit=async e=>{
  e.preventDefault();
  try{await api('login',{password:$('admin').value,code:$('loginCode').value});location.reload();}
  catch(err){say('loginError',err.message);}
  $('admin').value='';$('loginCode').value='';
};
$('logout').onclick=async()=>{await api('logout');location.reload();};
$('scan').onclick=async()=>{
  $('scan').disabled=true;$('networks').textContent='Scanning…';
  const mac=$('adapter').value;
  try{
    const list=await api('scan',{mac});
    if(mac!==$('adapter').value)return;
    found=list;$('filter').value='';$('searchBox').hidden=!found.length;
    drawScan();
  }catch(e){$('networks').textContent=e.message;}finally{$('scan').disabled=!$('adapter').value;}
};
$('adapter').onchange=()=>{found=[];$('networks').replaceChildren();$('searchBox').hidden=true;say('scanStatus','');};
function drawScan(){
  const q=$('filter').value.trim().toLowerCase();
  const list=found.filter(n=>n.ssid.toLowerCase().includes(q)||n.bssid.toLowerCase().includes(q));
  $('networks').textContent=list.length?'':found.length?'No matches.':'No networks found. Try again.';
  say('scanStatus',found.length?list.length+' of '+found.length+' access points · strongest first':'');
  list.forEach(n=>row('networks',n.ssid||'Hidden network',n.mode+' · '+n.strength+'% · '+n.freq+' MHz · '+n.bssid,
    n.mode==='Unsupported'?[]:[['Select',()=>join(n)]]));
}
$('filter').oninput=drawScan;
function join(n){
  $('privacy').value='permanent';$('expiry').value='0';
  $('choice').textContent=$('adapter').selectedOptions[0]?.textContent||'';
  $('ssid').value=n?.ssid||'';$('mode').value=n?.mode||'Open';$('hidden').checked=!n?.ssid;
  $('mode').onchange();$('join').showModal();
}
$('manual').onclick=()=>join();
$('mode').onchange=()=>{
  const needs=$('mode').value.startsWith('WPA');
  $('joinAuto').checked=needs;$('expiry').disabled=!needs;
  say('joinWarning',needs?'':'Open and OWE networks do not authenticate the hotspot. Check the name before joining.');
  $('passLabel').hidden=!needs;$('pass').required=needs;$('pass').value='';
};
$('joinAuto').onchange=()=>$('expiry').disabled=!$('joinAuto').checked;
$('join').onclose=()=>$('pass').value='';
$('cancel').onclick=()=>$('join').close();
$('joinForm').onsubmit=e=>{
  e.preventDefault();
  action('connect',{mac:$('adapter').value,ssid:$('ssid').value,mode:$('mode').value,hidden:$('hidden').checked,password:$('pass').value,days:Number($('expiry').value),privacy:$('privacy').value,auto:$('joinAuto').checked});
  $('join').close();page('home');
};
function wireHint(){
  const mode=$('ethMode').value;
  $('waitLabel').hidden=mode!=='auto';
  $('ethWait').disabled=mode!=='auto';
  $('ethHint').textContent=({auto:'If DHCP times out, a final check takes about six seconds. Only an isolated cable joins the travel bridge.',
    dhcp:'The port remains a DHCP client even if no server answers.',
    lan:'Skip the long wait. A DHCP server or an inconclusive check prevents bridging.'})[mode]+' Changes take effect at the next cable connection or boot.';
}
$('wired').oninput=()=>{wireEditing=true;wireHint();};
$('wired').onsubmit=async e=>{
  e.preventDefault();
  if(!confirm('Save this Ethernet mode for the next cable connection or boot?'))return;
  try{await api('ethernet',{mode:$('ethMode').value,timeout:Number($('ethWait').value),confirm:true});wireEditing=false;setTimeout(refresh,800);}catch(err){showError(err);}
};
$('apAdapter').onchange=()=>say('apMac',$('apAdapter').value?'Permanent MAC · '+$('apAdapter').value:'');
$('access').oninput=()=>apEditing=true;
$('access').onsubmit=async e=>{
  e.preventDefault();
  if(!confirm('Restart the private Wi-Fi network? Rejoin and confirm within five minutes. Disabling it requires another path to confirm.'))return;
  try{
    const msg=await api('ap',{enabled:$('apEnabled').checked,isolate:$('apIsolate').checked,mac:$('apAdapter').value,ssid:$('apName').value,
      channel:Number($('apChannel').value),password:$('apPassword').value,confirm:true});
    apEditing=false;lastMessage='';say('message',msg);setTimeout(refresh,3500);
  }catch(err){showError(err);}finally{$('apPassword').value='';}
};
$('subnetForm').oninput=()=>editing=true;
$('subnetForm').onsubmit=e=>{
  e.preventDefault();
  const cidr=$('cidr').value,host=cidr.split('/')[0];
  action('apply',{cidr,start:$('start').value,end:$('end').value},'This disconnects LAN clients. Renew DHCP and open https://'+host+':8443/ within 5 minutes to keep settings. Apply?');
  editing=false;
};
$('keep').onclick=()=>action('confirm',{},'Keep these settings after reboot?');
$('undo').onclick=()=>action('revert',{},'Restore the previous network? This disconnects clients.');
document.querySelectorAll('[data-op]').forEach(b=>b.onclick=()=>action(b.dataset.op,{},b.textContent+'? This interrupts service for all clients.'));
$('tests').onclick=async()=>{
  $('tests').disabled=true;$('report').textContent='Running checks…';$('copyReport').disabled=$('download').disabled=true;
  try{$('report').textContent=await api('diagnostics');$('copyReport').disabled=$('download').disabled=false;}
  catch(e){$('report').textContent=e.message;}finally{$('tests').disabled=false;}
};
$('download').onclick=()=>{
  const a=document.createElement('a');a.href=URL.createObjectURL(new Blob([$('report').textContent],{type:'text/plain'}));
  a.download='travel-diagnostics.txt';a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);
};
(async()=>{
  const s=await (await fetch('/session')).json();token=s.csrf;
  $('factorLabel').hidden=!s.factor;$('loginCode').required=!!s.factor;
  $('factorSettings').dataset.enabled=s.factor?'1':'0';
  $('removeFactorCode').hidden=!s.factor;$('factorDisable').required=!!s.factor;
  $('factorAction').textContent=s.factor?'Disable and sign out':'Set up authenticator';
  $('factorHelp').textContent=s.factor?'Enabled. Enter your password and a fresh code to disable.':'Optional. Pair an authenticator app to require a second code at sign-in.';
  $('login').hidden=s.signed;$('console').hidden=$('logout').hidden=!s.signed;
  if(s.signed){const id=location.hash.slice(1);page(id==='routes'?'uplink':id==='system'?'settings':$(id)?.tagName==='SECTION'?id:'home',id==='routes'?'priorities':'connect');await refresh();}
})().catch(()=>{$('login').hidden=false;say('loginError','Unable to open session. Reload the page.');});
document.addEventListener('visibilitychange',()=>{if(!document.hidden&&!$('console').hidden)refresh();});
$('choose').onclick=()=>{page('uplink');if($('adapter').value)$('scan').click();};
$('check').onclick=async()=>{try{await api('check');await refresh();}catch(e){showError(e);}};
$('seeLeases').onclick=()=>{page('lan');$('leases').scrollIntoView({block:'center'});};
$('disconnect').onclick=()=>action('disconnect',{uid:latest.link.uid},'Disconnect the uplink and turn off auto-join? Your private network remains available.');
$('diagnose').onclick=()=>page('diag');
$('backTools').onclick=()=>page('settings');
$('copyReport').onclick=async()=>{
  try{await navigator.clipboard.writeText($('report').textContent);$('copyReport').textContent='Copied';setTimeout(()=>$('copyReport').textContent='Copy',2000);}
  catch{const range=document.createRange();range.selectNodeContents($('report'));getSelection().removeAllRanges();getSelection().addRange(range);say('message','Report selected. Copy it using your browser.');}
};
function meterView(m){
  if(!m.available){$('total').textContent='Unavailable';$('meterEdit').disabled=true;return;}
  const bytes=m.rx+m.tx,limit=m.budget*1000000;
  $('meterEdit').disabled=false;
  $('total').textContent=fmtBytes(bytes);
  $('period').textContent='Since '+new Date(m.since*1000).toLocaleDateString()+' · '+stamp(m.since);
  $('progress').hidden=!limit;$('progress').value=limit?Math.min(100,bytes*100/limit):0;
  $('budgetText').textContent=!limit?'No reminder set':bytes<limit?fmtBytes(limit-bytes)+' remaining of '+fmtBytes(limit):'Reminder reached · '+fmtBytes(limit);
  $('budgetText').classList.toggle('warn',!!limit&&bytes>=limit);
  details('transfer',{'Downloaded':fmtBytes(m.rx),'Uploaded':fmtBytes(m.tx)});
  $('limitNotice').hidden=!m.limited;
  if($('meterForm').hidden){$('budget').value=m.budget;$('stopData').checked=!!m.stop;}
  if(m.stop&&limit)$('budgetText').textContent+=(m.limited?' · Paused':' · Auto-pause on');
}
$('meterEdit').onclick=()=>{$('meterForm').hidden=!$('meterForm').hidden;};
$('meterForm').onsubmit=async e=>{e.preventDefault();if(await action('meter',{budget:Number($('budget').value),reset:false,stop:$('stopData').checked},$('stopData').checked?'Automatically pause internet at this limit? The pause may apply immediately.':null))$('meterForm').hidden=true;};
$('resetTrip').onclick=async()=>{if(await action('meter',{budget:latest.usage.budget,reset:true},'Reset the trip counter to zero? The previous total will be lost.'))$('meterForm').hidden=true;};
function setPolicy(p){
  $('sshLan').checked=p.sshLan!==false;$('sshHome').checked=p.sshHome!==false;
  $('allowWifi').checked=p.wifi;$('allowCable').checked=p.cable;
  $('allowEth').value=p.ethernet;$('allowIPs').value=p.sources.join(', ');
}
function firewallView(d){
  const fw=d.firewall;
  details('here',{'Your address':d.clientIP,'Admin address':d.sessionIP,'Port':'8443'});
  details('locked',{'Wireless uplink':'Always blocked','VPN interface':'Always blocked','Trusted Ethernet':fw.trusted||'Not attached'});
  $('fingerprint').textContent=d.health.cert;
  if(!webEditing)setPolicy(fw.policy);
  $('onlyMe').disabled=!d.clientIP||d.clientIP==='127.0.0.1';
  $('applyWeb').disabled=d.busy||!!d.pending;
  if(JSON.stringify(latest?.firewall?.addresses)!==JSON.stringify(fw.addresses)){
    $('endpoints').replaceChildren();
    fw.addresses.forEach(a=>{
      const ip=a.cidr.split('/')[0],url='https://'+ip+':8443/';
      row('endpoints',a.iface==='br-travel'?'Travel LAN':a.iface,url,[['Copy',async()=>{try{await navigator.clipboard.writeText(url);say('message','Address copied.');}catch{say('message',url);}}]]);
    });
  }
}
$('webForm').oninput=()=>webEditing=true;
$('defaults').onclick=()=>{webEditing=true;setPolicy({wifi:true,cable:true,ethernet:'local',sources:[]});};
$('onlyMe').onclick=()=>{webEditing=true;$('allowIPs').value=latest.clientIP;};
$('webForm').onsubmit=async e=>{
  e.preventDefault();
  const policy={sshLan:$('sshLan').checked,sshHome:$('sshHome').checked,wifi:$('allowWifi').checked,cable:$('allowCable').checked,ethernet:$('allowEth').value,
    sources:$('allowIPs').value.split(/[,\s]+/).filter(Boolean)};
  if(await action('firewall',{policy},'Test these admin access rules? You may lose access here. Confirm within two minutes or wait for automatic rollback.')){
    webEditing=false;
  }
};
function vpnView(v,busy){
  $('vpnName').textContent=v.label||'Travel tunnel';
  $('vpnState').textContent=v.state;
  $('vpnHelp').textContent=!v.installed?'Import a provider profile to protect travel clients.':v.enabled?
    v.state==='Connected'?'The peer answered. Direct internet fallback is blocked.':'Direct internet is blocked for protected clients. Check the uplink and hotel sign-in if the handshake is missing.':
    'VPN is off. Devices can use the selected uplink directly.';
  const info=v.installed?{'Endpoint':v.endpoint,'Tunnel IPv4':v.address,'VPN DNS':v.dns.join(', '),'When VPN drops':'Block direct access'}:{};
  if(v.enabled){
    info['Last handshake']=v.handshake===null?'None yet':v.handshake+'s ago';
    if(v.rx!==undefined){info['Received']=fmtBytes(v.rx);info['Sent']=fmtBytes(v.tx);}
  }
  details('vpnInfo',info);
  $('vpnToggle').hidden=!v.installed;$('vpnToggle').disabled=busy;
  $('vpnToggle').textContent=v.enabled?'Turn VPN off':'Connect VPN';
  $('vpnDelete').hidden=v.enabled||!v.installed;$('vpnDelete').disabled=busy;
  $('importVpn').hidden=v.enabled;
  $('importTitle').textContent='Add a profile';
  $('importButton').disabled=busy;
}
$('vpnToggle').onclick=()=>action('vpn_switch',{enabled:!latest.tunnel.enabled},latest.tunnel.enabled?
 'Turn off WireGuard and automatic VPN? Clients may use the selected uplink directly.':'Connect WireGuard? Direct fallback will be blocked for protected devices. Any explicit Direct exceptions stay outside the VPN.');
$('vpnDelete').onclick=()=>action('vpn_forget',{},'Delete the VPN profile from this Pi? Backup copies will remain.');
$('importVpn').onsubmit=async e=>{
  e.preventDefault();
  const file=$('vpnFile').files[0];
  if(!file||file.size>10000){showError(Error('Choose a WireGuard profile smaller than 10 KB.'));return;}
  try{
    if(await action('vpn_import',{config:await file.text(),label:$('vpnLabel').value,dns:$('vpnDNS').value},
      latest.tunnel.installed?'Save and select a new WireGuard profile?':null))$('importVpn').reset();
  }catch(err){showError(err);}
};
const icons={
 uplink:'M4 17V20M9 12V20M14 8V20M19 3V20',
 home:'M3 11 12 3 21 11V21H15V14H9V21H3Z',
 wifi:'M2 8Q12 -1 22 8M6 12Q12 6 18 12M9 16Q12 13 15 16M12 20h.1',
 lan:'M8 3H16V9H8ZM12 9V13M5 16V13H19V16M2 16H8V21H2ZM16 16H22V21H16Z',
 vpn:'M5 10H19V21H5ZM8 10V7A4 4 0 0 1 16 7V10M12 14V17',
 shield:'M12 2 21 6V11Q21 18 12 22Q3 18 3 11V6ZM8 12 11 15 16 9',
 tools:'M3 6H8M13 6H21M3 18H11M16 18H21M8 6A2.5 2.5 0 1 0 13 6A2.5 2.5 0 1 0 8 6M11 18A2.5 2.5 0 1 0 16 18A2.5 2.5 0 1 0 11 18'
};
document.querySelectorAll('[data-icon]').forEach(el=>{
  const ns='http://www.w3.org/2000/svg',svg=document.createElementNS(ns,'svg'),path=document.createElementNS(ns,'path');
  svg.setAttribute('viewBox','0 0 24 24');svg.setAttribute('aria-hidden','true');path.setAttribute('d',icons[el.dataset.icon]);svg.append(path);el.prepend(svg);
});
function appearance(value){
  document.documentElement.dataset.mode=value;
  $('theme').textContent=value==='dark'?'☀':'◐';
  $('theme').title='Switch to '+(value==='dark'?'light':'dark')+' mode';
}
let initialTheme=matchMedia('(prefers-color-scheme: dark)').matches?'dark':'light';
try{initialTheme=localStorage.getItem('theme')||initialTheme;}catch{}
appearance(initialTheme);
$('theme').onclick=()=>{const v=document.documentElement.dataset.mode==='dark'?'light':'dark';appearance(v);try{localStorage.setItem('theme',v);}catch{}};
