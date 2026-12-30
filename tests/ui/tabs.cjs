const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
const path=require('node:path');
const webRoot=path.resolve(__dirname,'..','..','gateway','web');
const apRadio={name:'wlan0',mac:'02:00:00:00:00:01',driver:'brcmfmac',bus:'Built-in',ap:true,ap_capable:true};
const usbRadio={name:'wlan1',mac:'02:00:00:00:00:02',driver:'ath9k_htc',bus:'USB',ap:false,ap_capable:true};
const radioKey='wifi:'+usbRadio.mac;
const current={role:'wifi',key:radioKey,name:usbRadio.name,gateway:'192.0.2.1',ip:'192.0.2.20'};
const d={
  routing:{policy:{order:[radioKey],dns:[],watch:true,failover:true,autoVpn:false},current,
    available:{[radioKey]:current},known:{[usbRadio.mac]:usbRadio,[apRadio.mac]:apRadio},health:{},events:[]},
  managed:{items:[],totals:{},ready:true},
  firewall:{policy:{sshLan:true,sshHome:true,wifi:true,cable:true,ethernet:'all',sources:[]},addresses:[],trusted:''},
  tunnel:{installed:false,enabled:false,state:'off',handshake:0,profiles:[],slot:0},
  health:{voltage:'OK',throttled:false,temperature:52,space:2000000000,clock:'OK',cert:''},
  usage:{available:true,budget:0,tx:12000,rx:16000,since:0,stop:false,limited:false},
  checks:{plain:'portal',secure:'unavailable',dns:true,checked:1},
  devices:[usbRadio],adapters:[apRadio,usbRadio],active:usbRadio,
  ap:{enabled:true,mac:apRadio.mac,ssid:'tg1',channel:6,isolate:false,online:true},
  ethernet:{mode:'auto',timeout:15,state:'Disconnected',applied:'auto',address:''},
  link:{ssid:'Example hotel',freq:2437,key_mgmt:'OWE',signal:-60,ip_address:current.ip,gateway:current.gateway},
  saved:[],lan:{cidr:'192.168.253.1/24',start:'192.168.253.100',end:'192.168.253.200'},
  live:true,leases:[],clients:[],conflict:[],uptime:3600,os:'Raspberry Pi OS',kernel:'Linux',minutes:60,version:'4.3.0'
};
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 try {
 for(const width of [375,320,800,1280]){
  const page=await browser.newPage({viewport:{width,height:width>500?900:812},isMobile:width<500,hasTouch:width<500,ignoreHTTPSErrors:true});
  page.setDefaultTimeout(7500);
  const errors=[];
  page.on('pageerror',e=>errors.push(e.message));
  const url='https://gateway.test/';
  const assets={'/':'index.html','/ui.css':'ui.css','/ui.js':'ui.js','/extras.js':'extras.js'};
  await page.route('**/*',route=>{
    const target=new URL(route.request().url());
    const asset=assets[target.pathname];
    if(target.origin+'/'!==url||!asset)return route.abort();
    return route.fulfill({path:path.join(webRoot,asset)});
  });
  let submitted;
  d.pending=0;d.busy=false;d.message='';d.sessionIP='192.168.253.1';d.clientIP='192.168.253.123';d.firewall.policy.cable=true;
  d.state='Connected, captive portal suspected';d.checking=false;
  await page.route(url+'session',route=>route.fulfill({json:{signed:true,csrf:'test'}}));
  await page.route(url+'api',route=>{
    const body=route.request().postDataJSON();
    if(body.op==='status')return route.fulfill({json:{data:d}});
    if(body.op==='scan')return route.fulfill({json:{data:[{ssid:'<Hotel & Wi-Fi>',bssid:'02:00:00:00:00:03',freq:2462,mode:'OWE',strength:77},{ssid:'Work',bssid:'02:00:00:00:00:04',freq:2412,mode:'WPA3',strength:50}]}});
    submitted=body;
    return route.fulfill({json:{data:'test'}});
  });
  page.on('dialog',dlg=>dlg.accept());
  await page.goto(url);
  await page.waitForSelector('#down dd');
  assert.equal(await page.locator('#login #minutes').count(),0);
  assert.equal(await page.locator('nav button').count(),7);
  const old=structuredClone(d);
  const usb=d.adapters.find(x=>x.bus==='USB'),ap=d.adapters.find(x=>x.ap);
  const key='wifi:'+usb.mac;
  async function check(id) {
    await page.waitForSelector('#'+id);
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),'overflow '+width+' '+id);
    if(width<=375||width===1280)await page.screenshot({path:'screenshots/tabs-'+width+'-'+id+'.png'});
  }
  for(const id of ['home','uplink','wifi','lan','vpn','firewall','settings']){
    await page.click('[data-page='+id+']');
    await check(id);
    if(id==='wifi'){
      assert.equal(await page.inputValue('#wifi #apName'),'tg1');
      assert(await page.locator('#wifi #qrForm').isVisible());
      assert(await page.locator('#scan').isHidden());
    }
    if(id==='uplink'){
      await page.click('#scan');await page.waitForSelector('#networks .row');
      await page.fill('#filter','hotel');await page.click('#networks button');
      assert(await page.locator('#pass').isHidden());await page.click('#cancel');
      await page.click('#showPriorities');await check('prioritiesPanel');
      assert.equal(await page.inputValue('#first'),key);
      assert.equal(await page.locator('#first option[value^="wifi:"]').count(),2);
      assert(await page.locator('#first option[value="wifi:'+ap.mac+'"]').isDisabled());
      await page.click('#routeForm details summary');
      await page.locator('#presets button').nth(3).click();
      await page.click('#applyRoute');await page.waitForTimeout(100);
      assert.deepEqual(submitted.policy.order,[key,'phone']);
      await page.click('#showHealth');await check('healthPanel');
    }
    if(id==='settings'){
      await page.selectOption('#minutes','15');await page.click('#timeoutForm button');
      await page.waitForTimeout(150);assert.equal(submitted.op,'timeout');assert.equal(submitted.minutes,15);
    }
  }
  d.adapters=[ap];d.devices=[];d.active=null;d.link={};d.routing.current={};d.routing.available={};
  await page.reload();await check('hardwareNotice');
  assert.match(await page.textContent('#hardwareNotice'),/USB Wi-Fi.*ath9k_htc/);
  await page.click('#reviewHardware');assert.match(await page.locator('#first option:checked').textContent(),/missing/);
  Object.assign(d,structuredClone(old));
  d.ap.enabled=false;d.ap.online=false;d.adapters.forEach(a=>a.ap=false);d.devices=d.adapters;
  await page.reload();await page.waitForSelector('#connectionHealth dd',{state:'attached'});
  assert(await page.locator('#hardwareNotice').isHidden());
  await page.click('[data-page=uplink]');await page.click('#showPriorities');
  await page.selectOption('#second','wifi:'+ap.mac);await page.click('#applyRoute');await page.waitForTimeout(150);
  assert.deepEqual(submitted.policy.order,[key,'wifi:'+ap.mac]);
  assert.deepEqual(errors,[]);
  Object.assign(d,old);
  console.log('PASS',width,'7 tabs, AP, scan, per-radio priority, timeout, simulated removal and dual free radios');
  await page.close();
 }
 }finally{await browser.close();}
})().catch(e=>{console.error(e.stack);process.exitCode=1;});
