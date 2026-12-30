'use strict';
const kinds={wifi:'Wi-Fi',wired:'Ethernet WAN',phone:'USB phone'};
const selectors=['first','second','third','fourth'];
const wifiKey=k=>typeof k==='string'&&/^wifi:(?:[0-9A-F]{2}:){5}[0-9A-F]{2}$/.test(k);
let mapped={},signature='',editingTimeout=false;
const describeKey=k=>mapped[k]?.label||kinds[k]||(wifiKey(k)?'Wi-Fi · '+k.slice(5):'Unavailable');
function refreshChoices(d){
  const choices={};
  const conf=d.routing.policy.order;
  const assigned=new Set([...conf.filter(wifiKey).map(k=>k.slice(5)),...d.saved.map(s=>s.mac)]);
  if(d.ap.enabled)assigned.add(d.ap.mac);
  const missing=[];
  for(const v of d.adapters){
    const reserved=v.ap||(d.ap.enabled&&d.ap.mac===v.mac);
    choices['wifi:'+v.mac]={label:v.bus+' Wi-Fi · '+v.driver+' · '+v.name,mac:v.mac,reserved};
    assigned.delete(v.mac);
  }
  for(const mac of assigned){
    const meta=d.routing.known[mac];
    const label=(meta?.bus?meta.bus+' ':'')+'Wi-Fi · '+(meta?.driver||mac);
    if(wifiKey('wifi:'+mac))choices['wifi:'+mac]={label,mac,missing:true};
    missing.push(label+(meta?' · '+mac:''));
  }
  $('hardwareNotice').hidden=!missing.length;
  $('missingTitle').textContent=missing.length===1?'Configured Wi-Fi adapter missing':'Configured Wi-Fi adapters missing';
  $('missingDetail').textContent=missing.join(' / ')+' — reconnect the adapter or update its priority, AP assignment or saved profile.';
  choices.wired={label:'Ethernet WAN · eth0'};
  choices.phone={label:'USB tether · '+(d.routing.available.phone?.name||'when attached')};
  if(conf.includes('wifi'))choices.wifi={label:'Wi-Fi · automatic'};
  const sig=JSON.stringify(choices);
  if(sig!==signature){
    const draft=selectors.map(id=>$(id).value);
    signature=sig;mapped=choices;
    selectors.forEach((id,i)=>{
      const el=$(id);
      el.replaceChildren(new Option('None',''));
      for(const [k,v] of Object.entries(choices)){
        const opt=new Option(v.label+(v.reserved?' (private AP)':v.missing?' (missing)':''),k);
        opt.disabled=!!v.reserved;
        el.add(opt);
      }
      if(routeEditing&&draft[i]&&choices[draft[i]])el.value=draft[i];
    });
    if(routeEditing)hints();
    showPresets();
  }
  const ap=Object.values(choices).find(v=>v.reserved);
  say('reservedNote',ap?ap.label+' serves your private AP. To use it upstream, first connect over trusted Ethernet and move or disable the AP.':'Both radios can be ranked when free. Connect each one to a network in Connect.');
  $('editPrivate').hidden=!ap;
  updateAdapterHint(d);
}
function updateAdapterHint(d){
  const m=$('adapter').value;
  say('adapterMac',m?'Permanent MAC · '+m:'');
  const list=d.routing.policy.order;
  say('adapterHint',!m?'No station adapter available. Check USB or free a radio on the Wi-Fi page.':
    !list.includes('wifi')&&!list.includes('wifi:'+m)?'This adapter is outside your uplink priorities. Add it under Priorities to route client traffic through it.':'');
}
$('adapter').addEventListener('change',()=>{if(latest)updateAdapterHint(latest);});
$('minutes').onchange=()=>editingTimeout=true;
$('timeoutForm').onsubmit=async e=>{
  e.preventDefault();
  const minutes=Number($('minutes').value);
  if(!confirm('Set sign-out to '+minutes+' minutes for all administrators? Older sessions may end immediately.'))return;
  try{
    say('message',await api('timeout',{minutes,confirm:true}));
    editingTimeout=false;
    $('message').scrollIntoView({block:'nearest'});
    await refresh();
  }catch(err){showError(err);}
};
let routeEditing=false,hideCode,prevTraffic;
function routeDraft(){
  return {order:selectors.map(id=>$(id).value).filter(Boolean),dns:$('customDns').value.split(/[,\s]+/).filter(Boolean),
    watch:$('watch').checked,failover:$('failover').checked,autoVpn:$('autoVpn').checked};
}
function hints(){
  const o=routeDraft().order;
  $('routeHint').textContent=o.length?o.map(describeKey).join(' → '):'Local network only. Internet forwarding will stop. The Pi itself stays connected.';
  const warnings=[];
  if(o.includes('wired'))warnings.push('Ethernet becomes untrusted and uses DHCP only. Web and SSH close on that port. Use the private AP, close SSH and unplug any bridged cable before enabling it.');
  if(o.includes('phone'))warnings.push('USB tethering can incur cellular or roaming charges, including health checks. Enable USB tethering on your phone.');
  if(!o.some(k=>k==='wifi'||wifiKey(k))&&o.length)warnings.push('Wi-Fi will not be used for client traffic.');
  say('wanWarning',warnings.join(' '));
}
function loadRoute(p,edit=true){
  routeEditing=edit;
  selectors.forEach((id,i)=>{
    const target=p.order[i];
    const key=target==='wifi'&&!mapped.wifi?('wifi:'+$('adapter').value):target;
    if(key&&!mapped[key]){
      if(!Array.from($(id).options).some(o=>o.value===key))$(id).add(new Option(describeKey(key)+' (unavailable)',key));
    }
    $(id).value=key||'';
  });
  for(const k of ['watch','failover','autoVpn'])$(k).checked=p[k];
  $('customDns').value=p.dns.join(', ');
  hints();
}
for(const [title,caption,order,autoVpn] of [
  ['Hotel','Wi-Fi only',['wifi']],['Wired hotel','Cable then Wi-Fi',['wired','wifi']],
  ['Mobile','USB tether only',['phone']],['Travel backup','Wi-Fi then phone',['wifi','phone']],
  ['VPN after login','Direct until VPN starts',['wifi'],true],['Local only','No forwarding',[]]]){
  const button=document.createElement('button'),small=document.createElement('small');
  button.type='button';button.className='ghost';button.textContent=title;small.textContent=caption;button.append(small);
  button.onclick=()=>loadRoute({order,dns:[],failover:true,watch:true,autoVpn:!!autoVpn});
  $('presets').append(button);
}
$('routeForm').oninput=()=>{routeEditing=true;hints();};
$('routeForm').onsubmit=async e=>{
  e.preventDefault();
  const policy=routeDraft();
  if(new Set(policy.order).size!==policy.order.length)return showError(Error('Choose each uplink once.'));
  if(policy.order.some(k=>!mapped[k]||mapped[k].reserved))return showError(Error('Choose an available adapter that is not serving your private Wi-Fi.'));
  if(policy.autoVpn&&!latest.tunnel.installed)return showError(Error('Import a WireGuard profile first.'));
  if(await action('route',{policy},'Test these uplinks and DNS settings? This may interrupt client traffic. Confirm within two minutes or wait for rollback. '+$('wanWarning').textContent)){
    routeEditing=false;
  }
};
for(const id of ['manageRoute','vpnRoutes','reviewHardware'])$(id).onclick=()=>page('uplink','priorities');
$('editPrivate').onclick=()=>page('wifi');
$('manageClients').onclick=()=>page('devices');
$('backClients').onclick=()=>page('home');
$('suggest').onclick=async()=>{
  try{
    const net=await api('suggest');
    editing=true;
    for(const k of ['cidr','start','end'])$(k).value=net[k];
    $('cidr').focus();
    $('lanHint').textContent='Suggested free subnet. Review and apply only if needed. You will need to rejoin and confirm at the new address.';
  }catch(e){showError(e);}
};
function clientEditor(mac=''){
  const c=latest.managed.items[mac]||{};
  $('deviceMac').value=mac;$('deviceMac').readOnly=!!mac;
  $('deviceName').value=c.label||'';$('deviceMode').value=c.mode||'normal';
  $('deviceRate').value=c.rate||0;$('deviceIp').value=c.ip||'';
  $('removeDevice').hidden=!latest.managed.items[mac];
  $('clientDialog').showModal();
}
$('addClient').onclick=()=>clientEditor();
$('closeDevice').onclick=()=>$('clientDialog').close();
$('clientForm').onsubmit=async e=>{
  e.preventDefault();
  const values={mac:$('deviceMac').value.trim(),label:$('deviceName').value,mode:$('deviceMode').value,
    rate:Number($('deviceRate').value),ip:$('deviceIp').value.trim()};
  if(!confirm(values.mode==='direct'?'Exclude this device from WireGuard? Its traffic will use the uplink directly even if VPN protection is on.':'Apply these device settings? This can interrupt its internet access.'))return;
  $('clientDialog').close();await action('client',values);
};
$('removeDevice').onclick=async()=>{
  if(!confirm('Clear this device’s rules and reservation?'))return;
  $('clientDialog').close();await action('client',{mac:$('deviceMac').value,remove:true});
};
function devicesView(d){
  const {items,totals,ready}=d.managed,known=new Map(),connected=new Set();
  for(const a of d.leases)known.set(a[1].toLowerCase(),a);
  for(const a of d.clients){known.set(a[1].toLowerCase(),a);connected.add(a[1].toLowerCase());}
  const keys=new Set([...connected,...Object.keys(items),...known.keys()]);
  $('deviceRows').textContent=keys.size?'':'No devices yet. Join the private network or add a device by address.';
  for(const mac of keys){
    const c=items[mac]||{},a=known.get(mac),bytes=totals[mac]||{};
    const title=c.label||(a?.[3]&&a[3]!=='*'?a[3]:a?.[2])||mac;
    const desc=[connected.has(mac)?'Active':a?'Lease':'Saved',a?.[2]!==title?a?.[2]:'',mac!==title?mac:'',
        c.ip?'Reserved '+c.ip:'',c.mode==='pause'?'Paused':c.mode==='vpn'?'VPN only':c.mode==='direct'?'Outside VPN':'',c.rate?c.rate+' KB/s':'',
        bytes.up!==undefined?'↑ '+fmtBytes(bytes.up)+'   ↓ '+fmtBytes(bytes.down||0):''].filter(Boolean).join(' · ');
    row('deviceRows',title,desc,[['Edit',()=>clientEditor(mac)]]);
  }
  $('dhcpNotice').textContent=ready?'Renew the client lease to use a reservation.':'Reservations take effect when the bridge next starts or after reboot. Other rules apply immediately.';
}
function renderExtras(d){
  const r=d.routing,c=r.current,p=r.policy,checks=d.checks;
  if(!editingTimeout)$('minutes').value=String(d.minutes);
  refreshChoices(d);
  if(!routeEditing)loadRoute(p,false);
  $('sourceNow').textContent=c.role?kinds[c.role]+(c.ip?' · '+c.ip:''):p.order.length?'Waiting for uplink':'Local network only';
  const lines=[p.order.map(describeKey).join(' → '),d.tunnel.enabled?'VPN DNS':p.dns.length?'Custom DNS':'Automatic DNS'];
  const now=performance.now(),bytes=d.usage.rx+d.usage.tx;
  if(prevTraffic&&now-prevTraffic.time>3300&&bytes>=prevTraffic.bytes)lines.push(fmtBytes(Math.round(1000*(bytes-prevTraffic.bytes)/(now-prevTraffic.time)))+'/s');
  if(!prevTraffic||now-prevTraffic.time>3300)prevTraffic={time:now,bytes};
  $('routeStrip').textContent=lines.filter(Boolean).join(' · ');
  details('connectionHealth',{'Gateway':c.gateway,'DNS probe':checks.dns===undefined?'Pending':checks.dns?'Answered':'No reply',
    'HTTP':checks.plain==='000'?'No reply':checks.plain,'HTTPS':checks.secure==='204'?'Internet verified':checks.secure==='000'?'No reply':checks.secure,
    'Tunnel':d.tunnel.state,'Recovery':p.watch?'Enabled':'Off'});
  $('routeRows').replaceChildren();
  for(const key of Object.keys(mapped)){
    const a=r.available[key],idx=p.order.indexOf(key),h=r.health[key];
    row('routeRows',describeKey(key)+(key===(c.key||c.role)?' · Current':''),[idx<0?'Excluded':'Priority '+(idx+1),a?a.name+' · '+a.ip:mapped[key].missing?'Missing':mapped[key].reserved?'Private AP':'No default route',a&&idx>=0&&h?h.state:''].filter(Boolean).join(' · '));
  }
  $('history').textContent=r.events.length?'':'No recorded events yet.';
  r.events.forEach(x=>row('history',x.text,new Date(x.at*1000).toLocaleString()));
  $('vpnList').textContent=d.tunnel.profiles.length?'':'Add up to eight WireGuard profiles.';
  d.tunnel.profiles.forEach(v=>row('vpnList',v.label,v.slot===d.tunnel.slot?'Selected':'Saved',v.slot===d.tunnel.slot||d.tunnel.enabled?[]:
    [['Select',()=>action('vpn_select',{slot:v.slot},'Select '+v.label+'?')]]));
  if(p.order.includes('wired')){
    $('ethHint').textContent='Ethernet WAN is selected under Uplink → Priorities. This port stays a DHCP client until you remove it there.';
    $('ethApply').disabled=true;
  }
  $('applyRoute').disabled=!!d.pending||d.busy;
  const explicit=Object.values(d.managed.items).filter(x=>x.mode==='direct').length;
  if(explicit&&d.tunnel.enabled){
    const exception=explicit+' device rule(s) explicitly allow direct traffic outside the VPN.';
    say('vpnNotice',[$('vpnNotice').textContent,exception].filter(Boolean).join(' '));
    $('vpnHelp').textContent+=' '+exception;
  }
  devicesView(d);
}
$('repair').onclick=()=>action('repair',{},'Refresh travel routing, firewall and client rules? This resets device counters.');
$('speed').onclick=async()=>{
  if(!confirm('Test the physical uplink outside the VPN using Cloudflare? This uses about 2.5 MB plus overhead and may incur cellular charges.'))return;
  $('speed').disabled=true;$('speed').textContent='Testing…';
  try{details('speeds',await api('speed',{confirm:true}));}catch(e){showError(e);}
  finally{$('speed').textContent='Test speed';$('speed').disabled=false;}
};
$('passwordForm').onsubmit=async e=>{
  e.preventDefault();
  if($('newPw').value!==$('repeatPw').value)return showError(Error('The new passwords do not match.'));
  await action('admin_password',{old:$('oldPw').value,password:$('newPw').value},'Change the web password and sign out all administrators?');
  $('passwordForm').reset();
};
function clearCode(){
  clearTimeout(hideCode);$('qrImage').removeAttribute('src');$('qrDisplay').hidden=true;$('qrForm').hidden=false;
}
$('hideQr').onclick=clearCode;
document.addEventListener('visibilitychange',()=>{if(document.hidden)clearCode();});
$('qrForm').onsubmit=async e=>{
  e.preventDefault();
  try{
    const b64=await api('qr',{ssid:latest.ap.ssid,password:$('qrPass').value});
    if(document.hidden||$('wifi').hidden)return;
    $('qrImage').src='data:image/png;base64,'+b64;
    $('qrForm').hidden=true;$('qrDisplay').hidden=false;hideCode=setTimeout(clearCode,60000);
  }catch(e){showError(e);}
  finally{$('qrPass').value='';}
};
let presets=[];
const localKey='travel.profiles.1';
function validPreset(o){
  const t=o?.policy;
  return typeof o?.name==='string'&&o.name.length>0&&o.name.length<=32&&Array.isArray(t?.order)&&t.order.length<=4&&
    t.order.every(k=>Object.hasOwn(kinds,k)||wifiKey(k))&&new Set(t.order).size===t.order.length&&
    ['watch','failover','autoVpn'].every(k=>typeof t[k]==='boolean')&&Array.isArray(t.dns)&&t.dns.length<=3&&
    t.dns.every(s=>typeof s==='string'&&/^[0-9.]{7,15}$/.test(s));
}
function savePresets(next){
  if(!Array.isArray(next)||next.length>16||!next.every(validPreset))throw Error('Use up to 16 valid profiles.');
  localStorage.setItem(localKey,JSON.stringify(next));presets=next;showPresets();
}
function showPresets(){
  $('myProfiles').replaceChildren();
  presets.forEach((v,i)=>row('myProfiles',v.name,v.policy.order.map(describeKey).join(' → ')||'Local only',
    [['Review',()=>{loadRoute(v.policy);$('routeForm').scrollIntoView();}],['Forget',()=>{
      if(confirm('Delete this browser preset?'))savePresets(presets.filter((_,n)=>n!==i));
    }]]));
}
try{
  const saved=JSON.parse(localStorage.getItem(localKey)||'[]');
  if(Array.isArray(saved)&&saved.length<=16&&saved.every(validPreset))presets=saved;
  showPresets();
}catch{}
$('presetForm').onsubmit=e=>{
  e.preventDefault();
  try{const item={name:$('presetName').value.trim(),policy:routeDraft()};
    if(presets.some(v=>v.name===item.name))throw Error('Choose a unique profile name.');
    savePresets([...presets,item]);$('presetForm').reset();
  }catch(e){showError(e);}
};
async function archiveKey(salt){
  const pw=$('archivePass').value;
  $('archivePass').value='';
  if(pw.length<12)throw Error('Enter at least 12 characters.');
  const raw=await crypto.subtle.importKey('raw',new TextEncoder().encode(pw),'PBKDF2',false,['deriveKey']);
  return crypto.subtle.deriveKey({name:'PBKDF2',hash:'SHA-256',salt,iterations:600000},raw,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
}
$('exportProfiles').onclick=async()=>{
  try{
    if(!presets.length)throw Error('Save at least one preset first.');
    const salt=crypto.getRandomValues(new Uint8Array(16)),iv=crypto.getRandomValues(new Uint8Array(12));
    const key=await archiveKey(salt);
    const data=await crypto.subtle.encrypt({name:'AES-GCM',iv},key,new TextEncoder().encode(JSON.stringify(presets)));
    const a=document.createElement('a');a.href=URL.createObjectURL(new Blob(['TG01',salt,iv,data]));a.download='travel-presets.tg';a.click();
    setTimeout(()=>URL.revokeObjectURL(a.href),2000);
    say('archiveMessage','Encrypted presets downloaded.');
  }catch(e){say('archiveMessage',e.message);}
};
$('importProfiles').onchange=async e=>{
  try{
    const f=e.target.files[0];if(!f||f.size>16384||f.size<48)throw Error();
    const raw=new Uint8Array(await f.arrayBuffer());
    if(new TextDecoder().decode(raw.slice(0,4))!=='TG01')throw Error();
    const key=await archiveKey(raw.slice(4,20));
    const clear=await crypto.subtle.decrypt({name:'AES-GCM',iv:raw.slice(20,32)},key,raw.slice(32));
    const received=JSON.parse(new TextDecoder().decode(clear));
    if(!Array.isArray(received)||!received.every(validPreset))throw Error();
    const fresh=received.filter(x=>!presets.some(v=>v.name===x.name));
    savePresets([...presets,...fresh]);
    say('archiveMessage',fresh.length+' presets imported. Existing names were skipped.');
  }catch{say('archiveMessage','Could not open this archive. Check the passphrase, file and 16-profile limit.');}
  finally{e.target.value='';$('archivePass').value='';}
};
if(latest)renderExtras(latest);
let factorNonce,factorTimer;
function closeEnroll(){
  clearTimeout(factorTimer);factorNonce=null;
  $('factorImage').removeAttribute('src');$('factorSeed').textContent=$('factorRecovery').textContent='';
  $('factorEnroll').reset();$('factorEnroll').hidden=true;$('factorForm').hidden=false;
}
$('factorCancel').onclick=closeEnroll;
$('factorSettings').ontoggle=()=>{if(!$('factorSettings').open)closeEnroll();};
$('factorForm').onsubmit=async e=>{
  e.preventDefault();
  const disable=$('factorSettings').dataset.enabled==='1';
  if(disable&&!confirm('Disable two-factor login and sign out?'))return;
  try{
    say('factorError','');
    const data=await api(disable?'factor_remove':'factor_start',{password:$('factorPw').value,code:$('factorDisable').value,confirm:true});
    if(disable){location.reload();return;}
    factorNonce=data.nonce;
    $('factorImage').src='data:image/png;base64,'+data.image;
    $('factorSeed').textContent=data.seed;
    $('factorRecovery').textContent=data.codes.join('\n');
    $('factorForm').hidden=true;$('factorEnroll').hidden=false;
    factorTimer=setTimeout(closeEnroll,300000);
  }catch(e){say('factorError',e.message);}
  finally{$('factorForm').reset();}
};
$('factorEnroll').onsubmit=async e=>{
  e.preventDefault();
  if(!confirm('Require an authenticator code at future logins? Verify that you saved the recovery codes.'))return;
  try{await api('factor_finish',{nonce:factorNonce,code:$('factorVerify').value,confirm:true});closeEnroll();location.reload();}
  catch(e){say('factorError',e.message);}
};
document.querySelectorAll('nav button').forEach(b=>b.addEventListener('click',()=>{clearCode();closeEnroll();}));
for(const [id,value] of Object.entries({dnsAuto:'',dnsAds:'94.140.14.14, 94.140.15.15',dnsFamily:'94.140.14.15, 94.140.15.16'})){
  $(id).onclick=()=>{routeEditing=true;$('customDns').value=value;hints();};
}
$('rescueAp').onclick=()=>{
  const radio=latest.adapters.find(a=>a.driver==='brcmfmac'&&a.ap_capable);
  if(!radio)return showError(Error('Integrated access point adapter is unavailable.'));
  action('ap',{mac:radio.mac,enabled:true,ssid:'tg1',channel:1,isolate:!!latest.ap.isolate,password:''},'Test tg1 on the integrated radio with your existing password? Rejoin and confirm within five minutes.');
};
