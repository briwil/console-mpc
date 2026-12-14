"""The clock's settings page: http://<the Pi>:8080 on the home Wi-Fi. Colours for the time, the date and the background, the
sizes, and the font (upload a .ttf or .otf). A preview is drawn by the clock's own code (wide.py), so it is what the screen
will show. Saving writes clock.json, which the clock reads again within a second. Run by the console-clockweb service.
"""
import io
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import wide                                                    # noqa: E402  (the clock's drawing)

PORT = int(os.environ.get("CONSOLE_CLOCK_PORT", "8080"))
FONTS = os.path.join(wide.CLOCK_DIR, "fonts")
MAX_FONT = 20 * 1024 * 1024


def fonts():
    ours = sorted(f for f in os.listdir(os.path.join(HERE, "fonts")) if f.lower().endswith((".ttf", ".otf")) and "Silkscreen" not in f)
    up = sorted(f for f in os.listdir(FONTS) if f.lower().endswith((".ttf", ".otf"))) if os.path.isdir(FONTS) else []
    return [{"name": f, "uploaded": False} for f in ours] + [{"name": f, "uploaded": True} for f in up if f not in ours]


def clean(s):
    """Settings from the page, checked."""
    out = dict(wide.CLOCK_DEFAULT)
    s = dict(s)
    for k, was in (("head_color", "time_color"), ("source_color", "date_color")):
        if k not in s and was in s:                        # (saved before the headlines had colours of their own)
            s[k] = s[was]
    for k in ("time_color", "date_color", "bg_color", "head_color", "source_color"):
        v = str(s.get(k, out[k]))
        if re.fullmatch(r"#[0-9a-fA-F]{6}", v):
            out[k] = v.lower()
    for k, lo, hi in (("time_size", 20, 100), ("date_size", 8, 80), ("head_size", 16, 72), ("source_size", 10, 40),
                      ("brightness", 10, 100)):
        try:
            out[k] = max(lo, min(hi, int(s.get(k, out[k]))))
        except (TypeError, ValueError):
            pass
    out["sleep_on"] = bool(s.get("sleep_on", out["sleep_on"]))
    for k in ("sleep_from", "sleep_to"):
        v = str(s.get(k, out[k]))[:5]
        if re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            out[k] = v
    if s.get("news_align") in ("left", "center", "right"):
        out["news_align"] = s["news_align"]
    out["news_on"] = bool(s.get("news_on", out["news_on"]))
    for k, lo, hi in (("clock_secs", 10, 600), ("news_secs", 5, 120)):
        try:
            out[k] = max(lo, min(hi, int(s.get(k, out[k]))))
        except (TypeError, ValueError):
            pass
    feeds = s.get("feeds", out["feeds"])
    if isinstance(feeds, list):
        ok = []
        for fd in feeds[:10]:
            name = re.sub(r"[^\w &.'-]", "", str(fd.get("name", "")))[:24].strip() if isinstance(fd, dict) else ""
            url = str(fd.get("url", "")).strip() if isinstance(fd, dict) else ""
            if name and re.fullmatch(r"https?://\S+", url):
                ok.append({"name": name, "url": url})
        out["feeds"] = ok
    names = {x["name"] for x in fonts()}
    for k in ("font", "date_font", "head_font", "source_font"):
        f = os.path.basename(str(s.get(k, out[k])))
        if f in names:
            out[k] = f
    return out


def current():
    try:
        with open(wide.CLOCK_FILE) as f:
            return clean(json.load(f))
    except (OSError, ValueError):
        return dict(wide.CLOCK_DEFAULT)


def headlines():
    """Three of the headlines the screen has fetched (news.json), for the preview."""
    try:
        with open(wide.NEWS_FILE) as f:
            items = json.load(f).get("items", {})
    except (OSError, ValueError):
        items = {}
    out = [dict(wide.news_item(v[0]), source=k) for k, v in items.items() if v][:3]
    return out or [{"source": "NEWS", "title": "No headlines fetched yet: the screen fetches them every 15 minutes"}]


def preview(settings, news=False):
    p = wide.Pen()
    if news:
        wide.draw_news(p, headlines(), settings)
    else:
        wide.draw_waiting(p, 0, settings=settings)
    b = io.BytesIO()
    p.im.save(b, "PNG")
    return b.getvalue()


PAGE = """<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Clock</title><style>
:root{color-scheme:dark}body{margin:0;background:#101410;color:#e6efe0;font:15px/1.4 -apple-system,system-ui,sans-serif}
main{max-width:760px;margin:0 auto;padding:20px 16px 40px}h1{font-size:20px;margin:0 0 14px}
img{width:100%;aspect-ratio:1280/400;border:1px solid #3a4a34;border-radius:6px;background:#000;display:block}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:14px;margin:18px 0}
label{display:block;font-size:13px;color:#a9b8a0;margin-bottom:6px}.box{background:#182018;border:1px solid #2c3a28;border-radius:8px;padding:12px}
input[type=color]{width:100%;height:42px;border:0;background:none;padding:0}
input[type=number],textarea{font:inherit;width:100%;box-sizing:border-box;padding:8px;border-radius:6px;border:1px solid #3a4a34;background:#101410;color:#e6efe0}
textarea{font:13px/1.5 ui-monospace,Menlo,monospace}
.lbl{font-size:13px;color:#a9b8a0}input[type=time]{flex:1;min-width:0}
.pair{display:flex;gap:8px;align-items:center}.sw{flex:1;height:42px;border-radius:6px;border:1px solid #3a4a34}
.hsv{margin-top:10px;display:grid;grid-template-columns:auto 1fr;gap:6px 10px;align-items:center}.hsv span{font-size:12px;color:#a9b8a0}
.hsv input[type=range]{-webkit-appearance:none;appearance:none;height:22px;border-radius:11px;margin:0}
.hsv input[type=range]::-webkit-slider-thumb{-webkit-appearance:none;width:24px;height:24px;border-radius:50%;background:#fff;border:2px solid #000}
.hsv input[type=range]::-moz-range-thumb{width:22px;height:22px;border-radius:50%;background:#fff;border:2px solid #000}.hex{width:96px;flex:none;font:14px ui-monospace,Menlo,monospace;padding:9px 8px;border-radius:6px;border:1px solid #3a4a34;background:#101410;color:#e6efe0}
.fonts{display:grid;grid-template-columns:auto 1fr;gap:8px 10px;align-items:center}.fonts span{font-size:13px;color:#a9b8a0}h1+.grid{margin-top:8px}input[type=range]{width:100%}
select,button{font:inherit;padding:9px 12px;border-radius:6px;border:1px solid #3a4a34;background:#223022;color:#e6efe0;width:100%}
button.main{background:#6f9a3c;border-color:#6f9a3c;color:#0c100a;font-weight:600}.row{display:flex;gap:10px;margin-top:10px}
.note{font-size:13px;color:#a9b8a0;margin-top:8px;min-height:18px}
</style></head><body><main><h1>Clock</h1><img id="pv" alt="the clock">
<div class="box" style="margin-top:12px"><label>Screen brightness <span id="bv"></span></label><input type="range" id="brightness" min="10" max="100"></div>
<div class="box" style="margin-top:12px"><label><input type="checkbox" id="sleep_on"> Screen off at night</label>
<div class="row" style="align-items:center"><span class="lbl">From</span><input type="time" id="sleep_from"><span class="lbl">to</span><input type="time" id="sleep_to"></div>
<div class="lbl" style="margin-top:6px">A tap wakes it for a minute. It stays on while the Sample is plugged in.</div></div>
<div class="grid">
<div class="box col" data-id="time_color"><label>Time colour</label><div class="pair"><div class="sw"></div><input class="hex" data-for="time_color"></div><input type="hidden" id="time_color"><div class="hsv"><span>Hue</span><input type="range" class="h" min="0" max="360"><span>Strength</span><input type="range" class="s" min="0" max="100"><span>Brightness</span><input type="range" class="v" min="0" max="100"></div></div>
<div class="box col" data-id="date_color"><label>Date colour</label><div class="pair"><div class="sw"></div><input class="hex" data-for="date_color"></div><input type="hidden" id="date_color"><div class="hsv"><span>Hue</span><input type="range" class="h" min="0" max="360"><span>Strength</span><input type="range" class="s" min="0" max="100"><span>Brightness</span><input type="range" class="v" min="0" max="100"></div></div>
<div class="box col" data-id="bg_color"><label>Background</label><div class="pair"><div class="sw"></div><input class="hex" data-for="bg_color"></div><input type="hidden" id="bg_color"><div class="hsv"><span>Hue</span><input type="range" class="h" min="0" max="360"><span>Strength</span><input type="range" class="s" min="0" max="100"><span>Brightness</span><input type="range" class="v" min="0" max="100"></div></div>
<div class="box"><label>Time size <span id="tsv"></span></label><input type="range" id="time_size" min="20" max="100"></div>
<div class="box"><label>Date size <span id="dsv"></span></label><input type="range" id="date_size" min="8" max="80"></div>
<div class="box" style="grid-column:1/-1"><label>Fonts</label>
<div class="fonts"><span>Time</span><select id="font" class="fsel"></select><span>Date</span><select id="date_font" class="fsel"></select>
<span>Headline</span><select id="head_font" class="fsel"></select><span>Source</span><select id="source_font" class="fsel"></select></div>
<div class="row"><button id="up">Upload a font…</button><select id="rm"></select></div>
<input type="file" id="file" accept=".ttf,.otf" hidden></div>
</div>
<h1>News</h1>
<div class="grid">
<div class="box"><label><input type="checkbox" id="news_on"> Show headlines</label>
<label style="margin-top:10px">Clock for (seconds)</label><input type="number" id="clock_secs" min="10" max="600">
<label style="margin-top:10px">Headlines for (seconds)</label><input type="number" id="news_secs" min="5" max="120"></div>
<div class="box col nl" data-id="head_color"><label>Headline colour</label><div class="pair"><div class="sw"></div><input class="hex" data-for="head_color"></div><input type="hidden" id="head_color"><div class="hsv"><span>Hue</span><input type="range" class="h" min="0" max="360"><span>Strength</span><input type="range" class="s" min="0" max="100"><span>Brightness</span><input type="range" class="v" min="0" max="100"></div></div>
<div class="box col nl" data-id="source_color"><label>Source colour</label><div class="pair"><div class="sw"></div><input class="hex" data-for="source_color"></div><input type="hidden" id="source_color"><div class="hsv"><span>Hue</span><input type="range" class="h" min="0" max="360"><span>Strength</span><input type="range" class="s" min="0" max="100"><span>Brightness</span><input type="range" class="v" min="0" max="100"></div></div>
<div class="box nl"><label>Headline size <span id="hsv_"></span></label><input type="range" id="head_size" min="16" max="72">
<label style="margin-top:10px">Source size <span id="ssv_"></span></label><input type="range" id="source_size" min="10" max="40"></div>
<div class="box nl"><label>Line up</label><select id="news_align"><option value="left">Left</option><option value="center">Centre</option><option value="right">Right</option></select></div>
<div class="box" style="grid-column:1/-1"><label>Feeds: one a line, NAME | address</label><textarea id="feeds" rows="5"></textarea>
<div class="row"><button id="pvn">Preview the headlines</button></div></div>
</div>
<div class="row"><button class="main" id="save">Save</button><button id="reset">Back to the default</button></div>
<div class="note" id="note"></div></main><script>
const fontIds=["font","date_font","head_font","source_font"];
const ids=["time_color","date_color","bg_color","time_size","date_size","clock_secs","news_secs","head_color","source_color","head_size","source_size","news_align","brightness","sleep_from","sleep_to"].concat(fontIds);const $=i=>document.getElementById(i);
let timer=null,newsView=false;
function vals(){const o={};ids.forEach(i=>o[i]=$(i).value);o.news_on=$("news_on").checked;o.sleep_on=$("sleep_on").checked;
 o.feeds=$("feeds").value.split("\\n").map(l=>l.split("|")).filter(p=>p.length>1).map(p=>({name:p[0].trim(),url:p.slice(1).join("|").trim()}));return o}
let bt=null;$("brightness").addEventListener("input",()=>{$("bv").textContent=$("brightness").value+"%";clearTimeout(bt);
 bt=setTimeout(()=>fetch("/brightness?v="+$("brightness").value,{method:"POST"}),120)});
function show(){$("bv").textContent=$("brightness").value+"%";$("tsv").textContent=$("time_size").value+"%";$("dsv").textContent=$("date_size").value+" px";
 $("hsv_").textContent=$("head_size").value+" px";$("ssv_").textContent=$("source_size").value+" px";
 clearTimeout(timer);timer=setTimeout(()=>{$("pv").src="/preview?s="+encodeURIComponent(JSON.stringify(vals()))+(newsView?"&news=1":"")+"&t="+Date.now()},150)}
function hsv2hex(h,s,v){s/=100;v/=100;const f=n=>{const k=(n+h/60)%6;return v-v*s*Math.max(0,Math.min(k,4-k,1))};
 return "#"+[f(5),f(3),f(1)].map(x=>Math.round(x*255).toString(16).padStart(2,"0")).join("")}
function hex2hsv(x){const r=parseInt(x.slice(1,3),16)/255,g=parseInt(x.slice(3,5),16)/255,b=parseInt(x.slice(5,7),16)/255;
 const mx=Math.max(r,g,b),d=mx-Math.min(r,g,b);let h=0;
 if(d){h=mx===r?((g-b)/d)%6:mx===g?(b-r)/d+2:(r-g)/d+4;h*=60;if(h<0)h+=360}
 return [Math.round(h),Math.round(mx?d/mx*100:0),Math.round(mx*100)]}
function paint(box,fromSliders){const id=box.dataset.id,q=c=>box.querySelector(c);let v=$(id).value||"#000000";
 if(fromSliders){v=hsv2hex(+q(".h").value,+q(".s").value,+q(".v").value);$(id).value=v}
 else{const [h,s,b]=hex2hsv(v);q(".h").value=h;q(".s").value=s;q(".v").value=b}
 const h=+q(".h").value,s=+q(".s").value,b=+q(".v").value;
 q(".sw").style.background=v;if(document.activeElement!==q(".hex"))q(".hex").value=v.toUpperCase();
 q(".h").style.background="linear-gradient(to right,"+[0,60,120,180,240,300,360].map(a=>hsv2hex(a,100,100)).join(",")+")";
 q(".s").style.background="linear-gradient(to right,"+hsv2hex(h,0,b)+","+hsv2hex(h,100,b)+")";
 q(".v").style.background="linear-gradient(to right,#000,"+hsv2hex(h,s,100)+")"}
const cols=[...document.querySelectorAll(".col")];
function syncHex(){cols.forEach(b=>paint(b,false))}
cols.forEach(b=>{b.querySelectorAll(".hsv input").forEach(r=>r.addEventListener("input",()=>{paint(b,true);show()}));
 b.querySelector(".hex").addEventListener("input",e=>{let v=e.target.value.trim();if(!v.startsWith("#"))v="#"+v;
  if(/^#[0-9a-fA-F]{6}$/.test(v)){$(b.dataset.id).value=v.toLowerCase();paint(b,false);show()}})});
function setAll(s){ids.forEach(i=>$(i).value=s[i]);syncHex();$("news_on").checked=!!s.news_on;$("sleep_on").checked=!!s.sleep_on;
 $("feeds").value=(s.feeds||[]).map(f=>f.name+" | "+f.url).join("\\n");show()}
function newsPreview(){if(!newsView){newsView=true;$("pvn").textContent="Preview the clock"}}
document.querySelectorAll(".nl input,.nl select,#head_font,#source_font").forEach(e=>e.addEventListener("input",newsPreview,true));
$("pvn").onclick=()=>{newsView=!newsView;$("pvn").textContent=newsView?"Preview the clock":"Preview the headlines";show()};
["news_on","feeds"].forEach(i=>$(i).addEventListener("input",show));
async function loadFonts(){const f=await (await fetch("/fonts")).json();
 fontIds.forEach(id=>{const s=$(id),keep=s.value;s.innerHTML="";
  f.forEach(x=>{const o=document.createElement("option");o.value=x.name;o.textContent=x.name.replace(/\\.(ttf|otf)$/i,"")+(x.uploaded?"":" (built in)");s.appendChild(o)});
  if(keep&&f.some(x=>x.name===keep))s.value=keep});
 const up=f.filter(x=>x.uploaded);$("rm").innerHTML="<option value=''>Remove a font…</option>";
 up.forEach(x=>{const o=document.createElement("option");o.value=x.name;o.textContent=x.name;$("rm").appendChild(o)});$("rm").disabled=!up.length}
function note(t){$("note").textContent=t}
ids.forEach(i=>$(i).addEventListener("input",show));
$("save").onclick=async()=>{const r=await fetch("/settings",{method:"POST",body:JSON.stringify(vals())});note(r.ok?"Saved: the clock shows it now.":"Couldn't save.")};
$("reset").onclick=async()=>{const d=await (await fetch("/default")).json();setAll(d);note("The default is in the preview: Save to use it.")};
$("up").onclick=()=>$("file").click();
$("file").onchange=async()=>{const f=$("file").files[0];if(!f)return;note("Uploading "+f.name+"…");
 const r=await fetch("/font?name="+encodeURIComponent(f.name),{method:"POST",body:f});const j=await r.json().catch(()=>({}));
 if(r.ok){await loadFonts();show();note(j.name+" is uploaded: pick it in a font menu, then Save.")}else note(j.error||"That font couldn't be used.");$("file").value=""};
$("rm").onchange=async()=>{const n=$("rm").value;if(!n)return;if(!confirm("Remove "+n+"?")){$("rm").value="";return}
 const r=await fetch("/font?name="+encodeURIComponent(n),{method:"DELETE"});await loadFonts();setAll(await (await fetch("/settings")).json());note(r.ok?"Removed.":"Couldn't remove it.")};
(async()=>{await loadFonts();setAll(await (await fetch("/settings")).json())})();
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, code, body, kind="application/json"):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        elif isinstance(body, str):
            body = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def body(self, limit):
        n = int(self.headers.get("Content-Length") or 0)
        if n > limit:
            raise ValueError("too big")
        return self.rfile.read(n)

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/":
            return self.send(200, PAGE, "text/html; charset=utf-8")
        if u.path == "/settings":
            return self.send(200, current())
        if u.path == "/default":
            return self.send(200, dict(wide.CLOCK_DEFAULT))
        if u.path == "/fonts":
            return self.send(200, fonts())
        if u.path == "/preview":
            try:
                s = clean(json.loads(parse_qs(u.query).get("s", ["{}"])[0]))
            except ValueError:
                s = current()
            return self.send(200, preview(s, parse_qs(u.query).get("news", ["0"])[0] == "1"), "image/png")
        self.send(404, {"error": "not here"})

    def do_POST(self):
        u = urlparse(self.path)
        try:
            if u.path == "/settings":
                s = clean(json.loads(self.body(10000) or b"{}"))
                os.makedirs(wide.CLOCK_DIR, exist_ok=True)
                tmp = wide.CLOCK_FILE + ".new"
                with open(tmp, "w") as f:
                    json.dump(s, f, indent=1)
                os.replace(tmp, wide.CLOCK_FILE)
                return self.send(200, s)
            if u.path == "/brightness":                                 # (the slider: on the screen at once)
                s = current()
                s["brightness"] = clean({"brightness": parse_qs(u.query).get("v", ["100"])[0]})["brightness"]
                os.makedirs(wide.CLOCK_DIR, exist_ok=True)
                tmp = wide.CLOCK_FILE + ".new"
                with open(tmp, "w") as f:
                    json.dump(s, f, indent=1)
                os.replace(tmp, wide.CLOCK_FILE)
                return self.send(200, {"brightness": s["brightness"]})
            if u.path == "/font":
                name = os.path.basename(parse_qs(u.query).get("name", [""])[0])
                name = re.sub(r"[^A-Za-z0-9._ -]", "", name).strip() or "font.ttf"
                if not name.lower().endswith((".ttf", ".otf")):
                    return self.send(400, {"error": "Use a .ttf or .otf font file."})
                data = self.body(MAX_FONT)
                os.makedirs(FONTS, exist_ok=True)
                path = os.path.join(FONTS, name)
                tmp = path + ".new"
                with open(tmp, "wb") as f:
                    f.write(data)
                try:
                    wide.ImageFont.truetype(tmp, 40)                    # (it must be a font the clock can draw with)
                except OSError:
                    os.remove(tmp)
                    return self.send(400, {"error": "That file isn't a font the clock can use."})
                os.replace(tmp, path)
                return self.send(200, {"name": name})
        except ValueError as ex:
            return self.send(400, {"error": str(ex)})
        self.send(404, {"error": "not here"})

    def do_DELETE(self):
        u = urlparse(self.path)
        if u.path == "/font":
            name = os.path.basename(parse_qs(u.query).get("name", [""])[0])
            path = os.path.join(FONTS, name)
            if name and os.path.isfile(path):
                os.remove(path)
                s = current()
                used = [k for k in ("font", "date_font", "head_font", "source_font") if s[k] == name]
                for k in used:                                          # (in use: back to the default font there)
                    s[k] = wide.CLOCK_FONT
                if used:
                    with open(wide.CLOCK_FILE, "w") as f:
                        json.dump(s, f, indent=1)
                return self.send(200, {"removed": name})
        self.send(404, {"error": "no such font"})


if __name__ == "__main__":
    print("console-clockweb: the clock's settings on port %d" % PORT, flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
