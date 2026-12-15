"""Execute E5's actual staged lock/unlock UI, with local HTTP only."""
from functools import partial
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import runpy
import tempfile
import threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright

repo=Path(__file__).resolve().parents[2]
sources=runpy.run_path(str(repo/'devices/common/infoscreen/stage.py'))['sources']()
state=dict(sims=[],time=1795599871,tz_offset=0,clock='',modem={'sim_card':0},wan={},traffic={},wifi={},clients=[],battery={},usb={},system={},sms={'unread':[]},notifications=[],screen=dict(idle=0,awake=True,touch=True,lang='zh',lock_enabled=True,ui_theme='dark',donate_seen=True,ui_motion=False))
posts=[]
class Handler(SimpleHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_GET(self):
        path=urlsplit(self.path).path
        if not path.startswith('/api/'):return super().do_GET()
        self.send_response(200);self.send_header('Content-Type','application/json');self.end_headers()
        self.wfile.write(json.dumps(state if path=='/api/status' else {}).encode())
    def do_POST(self):
        posts.append(self.path)
        data=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or '{}')
        if self.path=='/api/backlight':state['screen']['awake']=data.get('level',0)>0
        self.send_response(200);self.end_headers();self.wfile.write(b'{"ok":true}')
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp)
    for name,data in sources.items():
        if not name.startswith('www/'):continue
        path=root/name[4:];path.parent.mkdir(parents=True,exist_ok=True);path.write_text(data,encoding='utf8')
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=tmp))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as p:
            chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
            browser=p.chromium.launch(**({'executable_path':str(chrome)} if chrome.exists() else {}))
            page=browser.new_page(viewport={'width':320,'height':480},has_touch=True)
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.wait_for_function('typeof last!=="undefined" && last!==null')
            page.evaluate('''()=>{
                window.gestureClock=performance.now()+10000;
                Object.defineProperty(performance,'now',{configurable:true,value:()=>gestureClock});
            }''')
            baseline=posts.count('/api/wifi-wake')
            for i in range(2):
                page.evaluate('gestureClock+=10000;T551M.power(true);T551M.power(false)')
                page.wait_for_timeout(500)
                page.evaluate('''()=>{
                    const target=document.querySelector('#mobile-lockscreen');
                    const base=gestureClock;
                    for (const [type,y,delay] of [['start',425,500],['move',300,650],['end',160,800]]) {
                        gestureClock=base+delay;
                        const finger=new Touch({identifier:1,target,clientX:160,clientY:y});
                        target.dispatchEvent(new TouchEvent('touch'+type,{bubbles:true,cancelable:true,
                            touches:type==='end'?[]:[finger],changedTouches:[finger]}));
                    }
                }''')
                page.wait_for_function('!T551M.isLocked()')
                page.wait_for_timeout(100)
                assert posts.count('/api/wifi-wake')==baseline+i+1,posts
                page.evaluate('for(let n=0;n<10;n++)T551M.status(last)')
                page.wait_for_timeout(100)
                assert posts.count('/api/wifi-wake')==baseline+i+1
            baseline=posts.count('/api/wifi-wake')
            page.evaluate('setLocked(true);setLocked(false);setLocked(false)')
            page.evaluate('powerQueue');page.wait_for_timeout(100)
            assert posts.count('/api/wifi-wake')==baseline+1,posts
            state['screen']['lock_enabled']=False
            page.evaluate('T551M.status({...last,screen:{...last.screen,lock_enabled:false}});gestureClock+=1000')
            # Home notice consumes only the ordinary cached SIM snapshot.
            page.evaluate("last.sims=[{slot:0,present:true,registration:'locked',pin:'SIM PIN',stale:false}];showPage(P.overview);stPINNoticeSync(last)")
            assert page.locator('#screen-pin-notice').is_visible()
            assert 'SIM 1' in page.locator('#screen-pin-notice').inner_text()
            if __import__('os').environ.get('SCREEN_PIN_CAPTURE'):
                page.screenshot(path=str(repo/'work/screen-pin/home-notice.png'))
            page.locator('#screen-pin-notice button',has_text='关闭').click()
            page.evaluate('for(let i=0;i<10;i++)stPINNoticeSync(last)')
            assert page.locator('#screen-pin-notice').count()==0
            page.evaluate("last.sims=[{slot:0,present:true,registration:'home',stale:false}];stPINNoticeSync(last);last.sims=[{slot:1,present:true,registration:'locked',pin:'SIM PUK',stale:false}];stPINNoticeSync(last)")
            assert 'PUK' in page.locator('#screen-pin-notice').inner_text()
            page.locator('#screen-pin-notice button',has_text='去解锁').click()
            page.wait_for_function('stTop().saving===false')
            assert page.evaluate('page===P.settings && stTop().slot==="1"')
            assert page.locator('#screen-pin-notice').count()==0
            page.evaluate("last.sims=[{slot:0,present:true,registration:'locked',pin:'SIM PIN',stale:true}];showPage(P.overview)")
            assert page.locator('#screen-pin-notice').count()==0
            # Source may change while the dialog is open: never navigate using the old slot state.
            page.evaluate("last.sims=[{slot:0,present:true,registration:'locked',pin:'SIM PIN',stale:false}];stPINNoticeSync(last);last.sims=[]")
            page.locator('#screen-pin-notice button',has_text='去解锁').click()
            assert page.evaluate('page===P.overview')
            posts.clear()
            # Actual generated app: PIN entry must work without a browser keyboard.
            page.evaluate("showPage(P.settings);st=[{view:'pin',slot:'0',pin:{ok:1,state:'SIM PIN',retries:{pin:{remaining:2,total:3},puk:{remaining:10,total:10}}}}];stRender()")
            if __import__('os').environ.get('SCREEN_PIN_CAPTURE'):
                page.wait_for_timeout(3000)
                page.screenshot(path=str(repo/'work/screen-pin/status.png'))
            page.locator('[data-st="pin:edit:unlock"]').click()
            for n in '1234':page.locator('[data-st="pin:digit:'+n+'"]').click()
            assert page.locator('.sim-pin-secret').inner_text()=='●●●●'
            submit=page.locator('[data-st="pin:submit"]').bounding_box()
            nav=page.locator('#mobile-nav').bounding_box()
            assert submit['y']+submit['height']<=nav['y'],(submit,nav)
            assert page.locator('.pin-entry-heading').bounding_box()['y']>=72

            if __import__('os').environ.get('SCREEN_PIN_CAPTURE'):
                page.screenshot(path=str(repo/'work/screen-pin/input.png'))
            page.locator('[data-st="pin:submit"]').click()
            assert page.locator('[data-st="pin:submit"]').inner_text()=='确认提交'
            assert posts.count('/api/sim-pin')==0
            page.locator('[data-st="pin:submit"]').click()
            page.wait_for_function('stTop().saving===false')
            assert posts.count('/api/sim-pin')==1
            assert page.locator('.sim-pin-secret').count()==0
            assert '已提交' in page.locator('#st-view').inner_text()
            page.evaluate("stTop().pin={ok:1,state:'READY',enabled:true};stRender()")
            page.locator('[data-st="pin:edit:change"]').click()
            page.locator('[data-st="pin:digit:1"]').click()
            page.evaluate('setBlank(true)')
            assert page.evaluate('stTop().edit') is None
            assert page.evaluate('Object.keys(stTop().fields).length')==0
            page.evaluate('setBlank(false)')
            assert not errors,errors
            browser.close()
    finally:server.shutdown();server.server_close()
print('PASS actual staged screen: wake regression, touch PIN keypad, explicit confirmation, one write and sleep clears credentials')
