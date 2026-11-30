"""Real browser frames and HTTP: retain black scanout before disabling output."""
import argparse
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--webroot',type=Path,required=True)
    p.add_argument('--fixtures',type=Path,required=True)
    args=p.parse_args()
    fixtures=json.loads(args.fixtures.read_text(encoding='utf-8'))
    fixtures['/api/status']['screen'].update(idle=0,awake=True,touch=True,lock_enabled=True)
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self,*args):pass
        def do_GET(self):
            path=urlsplit(self.path).path
            if not path.startswith('/api/'):return super().do_GET()
            self.send_response(200);self.end_headers()
            self.wfile.write(json.dumps(fixtures.get(path,{})).encode())
        def do_POST(self):
            body=json.loads(self.rfile.read(int(self.headers.get('Content-Length',0))) or '{}')
            if self.path=='/api/backlight':fixtures['/api/status']['screen']['awake']=body['level']>0
            self.send_response(200);self.end_headers();self.wfile.write(b'{"ok":true}')
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(args.webroot)))
    threading.Thread(target=server.serve_forever,daemon=True).start()
    try:
        with sync_playwright() as pw:
            chrome=Path('C:/Program Files/Google/Chrome/Application/chrome.exe')
            browser=pw.chromium.launch(**({'executable_path':str(chrome)} if chrome.exists() else {}))
            page=browser.new_page(viewport={'width':320,'height':480},has_touch=True)
            page.add_init_script('''(() => {
                const raf=window.requestAnimationFrame.bind(window), fetch=window.fetch.bind(window);
                let powered=true, waiting=[];
                window.powerFrames={posts:[],lastBlank:false,frames:0};
                function observe() {
                    if (powered) {
                        powerFrames.frames++;
                        powerFrames.lastBlank=document.body?.classList.contains('blank') || false;
                    }
                    raf(observe);
                }
                raf(observe);
                // An output which is off cannot be relied on for frame callbacks.
                window.requestAnimationFrame=cb=>raf(t=>{
                    if (powered) cb(t); else waiting.push(cb);
                });
                window.fetch=(url,options)=>{
                    if (String(url).endsWith('/api/backlight')) {
                        const {level}=JSON.parse(options.body);
                        powerFrames.posts.push({level,presentedBlank:powerFrames.lastBlank,frames:powerFrames.frames});
                        powered=level>0;
                        if (powered) { const pending=waiting;waiting=[];pending.forEach(cb=>raf(cb)); }
                    }
                    const reply=fetch(url,options);
                    if (String(url).endsWith('/api/backlight') &&
                        JSON.parse(options.body).level===0 && powerFrames.holdOff)
                        return reply.then(response=>new Promise(done=>{powerFrames.releaseOff=()=>done(response);}));
                    return reply;
                };
            })();''')
            errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
            page.goto(f'http://127.0.0.1:{server.server_port}/')
            page.wait_for_function('typeof last!=="undefined" && last!==null')
            page.wait_for_timeout(700)
            assert page.evaluate('powerFrames.posts.length===0'), 'Status bootstrap queued a redundant light request'
            def power(dark):
                page.evaluate('''on=>{
                    setBlank(on);
                    return Promise.race([powerQueue,new Promise((_,fail)=>setTimeout(()=>fail(
                        new Error('Frame transition stalled: '+JSON.stringify({on,blank,trace:powerFrames}))),3000))]);
                }''',dark)
            # Round 1: reproduce a desktop buffer retained by immediate power-off.
            page.evaluate('T551M.power(false); document.body.classList.remove("screen-locked")')
            page.wait_for_timeout(60)
            power(True)
            assert page.evaluate('powerFrames.posts.at(-1).presentedBlank'), 'Output stopped before blank overlay reached a browser frame'
            # Round 2: wake must complete when output has stopped frame callbacks.
            power(False)
            assert page.evaluate('!blank && T551M.isLocked()')
            # Round 3: repeated output/lock transitions leave black retained frames.
            for _ in range(20):power(True);power(False)
            assert page.evaluate('powerFrames.posts.filter(p=>p.level===0).every(p=>p.presentedBlank)')
            # Round 4: queued old transitions cannot light a newly blank screen.
            count=page.evaluate('powerFrames.posts.length')
            page.evaluate('()=>{setBlank(true);setBlank(false);setBlank(true);return powerQueue}')
            assert page.evaluate('powerFrames.posts.slice('+str(count)+').every(p=>p.level===0)')
            power(False)
            page.evaluate('powerFrames.holdOff=true;setBlank(true)')
            page.wait_for_function('typeof powerFrames.releaseOff==="function"',polling=20)
            page.evaluate('''()=>{
                setBlank(false);setBlank(true);powerFrames.holdOff=false;powerFrames.releaseOff();
                return Promise.race([powerQueue,new Promise((_,fail)=>setTimeout(()=>fail(new Error('In-flight off stalled')),3000))]);
            }''')
            power(False)
            # Round 5: disabled touch remains a user choice through wake.
            fixtures['/api/status']['screen']['touch']=False
            page.evaluate('last.screen.touch=false;T551M.status(last);applyTouch()')
            power(True);power(False)
            assert page.evaluate('touchOff()')
            # Round 6: no-lock preference still wakes directly, with safe off frame.
            fixtures['/api/status']['screen']['lock_enabled']=False
            page.evaluate('last.screen.lock_enabled=false;T551M.status(last)')
            power(True);power(False)
            assert page.evaluate('!blank && !T551M.isLocked() && touchOff()')
            assert not errors,errors
            browser.close()
            print('PASS: six browser-frame rounds, retained blank scanout, no-frame wake, 20 cycles, rapid toggles and user preferences')
    finally:server.shutdown()


if __name__=='__main__':main()
