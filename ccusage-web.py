#!/usr/bin/env python3
"""Lightweight Claude usage web dashboard: official OAuth quota + ccusage history."""
import json, re, subprocess, os, sys, time, urllib.request, sqlite3
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("CCUSAGE_PORT", "8754"))
HOST = os.environ.get("CCUSAGE_HOST", "0.0.0.0")  # 127.0.0.1 = this machine only
CREDS = os.path.expanduser("~/.claude/.credentials.json")
HERMES_DB = os.path.expanduser("~/.hermes/state.db")
_cache = {"t": 0, "data": None}
_qcache = {"t": 0, "data": None, "good": None}
CACHE_TTL = 60    # ccusage history cache
QCACHE_TTL = 300  # official quota cache (endpoint rate-limits; poll gently)


def load_creds():
    # macOS keeps logins in the Keychain, possibly several ("Claude Code-credentials",
    # "Claude Code-credentials-<id>"); stale ones linger, so take the latest expiry
    if sys.platform == "darwin":
        dump = subprocess.run(["security", "dump-keychain"], capture_output=True, text=True).stdout
        names = set(re.findall(r'"svce"<blob>="(Claude Code-credentials[^"]*)"', dump))
        found = []
        for n in names:
            r = subprocess.run(["security", "find-generic-password", "-s", n, "-w"],
                               capture_output=True, text=True)
            try:
                c = json.loads(r.stdout)
                found.append((c["claudeAiOauth"].get("expiresAt", 0), c))
            except (ValueError, KeyError):
                pass
        if found:
            return max(found, key=lambda x: x[0])[1]
    return json.load(open(CREDS))


def quota(force=False):
    """Fetch official plan quota from Anthropic's OAuth usage endpoint."""
    now = time.time()
    if force:
        _qcache["backoff_until"] = 0  # manual refresh clears backoff
    else:
        # Normal cache window
        if _qcache["data"] and now - _qcache["t"] < QCACHE_TTL:
            return _qcache["data"]
        # Backoff: if we recently got 429, don't hammer — serve last good value
        if now < _qcache.get("backoff_until", 0):
            if _qcache.get("good"):
                d = dict(_qcache["good"]); d["stale"] = True
                return d
    try:
        oauth = load_creds()["claudeAiOauth"]
        token = oauth["accessToken"]
        req = urllib.request.Request(
            "https://api.anthropic.com/api/oauth/usage",
            headers={"Authorization": f"Bearer {token}",
                     "anthropic-beta": "oauth-2025-04-20",
                     "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=20) as r:
            d = json.load(r)
        d["subscriptionType"] = oauth.get("subscriptionType", "")
        d["ok"] = True
        d["fetched"] = time.strftime("%H:%M:%S")
        _qcache["good"] = d  # remember last successful value
    except Exception as e:
        # On 429, back off for 15 min so we stop hammering the endpoint
        if "429" in str(e):
            _qcache["backoff_until"] = now + 900
        if _qcache.get("good"):
            d = dict(_qcache["good"]); d["stale"] = True
        else:
            d = {"ok": False, "error": str(e)}
    _qcache.update(t=now, data=d)
    return d


def run_ccusage(*args):
    out = subprocess.run(
        ["npx", "-y", "ccusage@latest", *args, "--json"],
        capture_output=True, text=True, timeout=120,
    )
    return json.loads(out.stdout) if out.stdout.strip() else {}


def block_tokens(b):
    tc = b.get("tokenCounts", {})
    return (tc.get("inputTokens", 0) + tc.get("outputTokens", 0) +
            tc.get("cacheCreationInputTokens", 0) + tc.get("cacheReadInputTokens", 0))


def gather():
    now = time.time()
    if _cache["data"] and now - _cache["t"] < CACHE_TTL:
        return _cache["data"]
    daily = run_ccusage("daily").get("daily", [])
    weekly = run_ccusage("weekly").get("weekly", [])
    blocks = run_ccusage("blocks").get("blocks", [])

    real = [b for b in blocks if not b.get("isGap")]
    completed = [b for b in real if not b.get("isActive")]
    active = next((b for b in real if b.get("isActive")), None)

    # Token ceiling = busiest completed 5h block (ccusage "max" limit concept)
    limit_tok = max((block_tokens(b) for b in completed), default=0)

    block_pct = time_pct = 0
    block_tok = burn = remaining = 0
    if active:
        block_tok = block_tokens(active)
        if limit_tok:
            block_pct = round(block_tok / limit_tok * 100, 1)
        # time elapsed in the 5h window
        try:
            st = datetime.fromisoformat(active["startTime"].replace("Z", "+00:00"))
            elapsed = (datetime.now(timezone.utc) - st).total_seconds() / 60
            time_pct = round(min(elapsed / 300 * 100, 100), 1)  # 300 min = 5h
        except Exception:
            pass
        burn = (active.get("burnRate") or {}).get("costPerHour", 0) or 0
        remaining = (active.get("projection") or {}).get("remainingMinutes", 0) or 0

    total_cost = sum(sum(m["cost"] for m in d.get("modelBreakdowns", [])) for d in daily)
    total_tok = sum((d.get("inputTokens", 0) + d.get("outputTokens", 0) +
                     d.get("cacheCreationTokens", 0) + d.get("cacheReadTokens", 0)) for d in daily)
    today_cost = sum(m["cost"] for m in daily[-1].get("modelBreakdowns", [])) if daily else 0
    week_cost = weekly[-1].get("totalCost", 0) if weekly else 0
    week_tok = weekly[-1].get("totalTokens", 0) if weekly else 0
    # busiest week as ceiling for a weekly usage %
    wk_limit = max((w.get("totalCost", 0) for w in weekly[:-1]), default=0) or week_cost or 1
    week_pct = round(week_cost / wk_limit * 100, 1)

    data = {"daily": daily, "weekly": weekly, "total_cost": total_cost, "total_tok": total_tok,
            "today_cost": today_cost, "week_cost": week_cost, "week_tok": week_tok,
            "week_pct": week_pct, "block_pct": block_pct, "time_pct": time_pct,
            "block_cost": active.get("costUSD", 0) if active else 0,
            "block_tok": block_tok, "limit_tok": limit_tok,
            "burn": burn, "remaining": remaining,
            "updated": time.strftime("%Y-%m-%d %H:%M:%S")}
    _cache.update(t=now, data=data)
    return data


def hermes():
    """Whisky (Hermes) usage from its own session DB, read-only. Days are UTC."""
    q = """select {group} count(distinct session_id) sessions, sum(api_call_count) calls,
             sum(input_tokens+output_tokens+cache_read_tokens+cache_write_tokens) tokens,
             sum(estimated_cost_usd) cost
           from session_model_usage where last_seen >= ? {tail}"""
    try:
        db = sqlite3.connect(f"file:{HERMES_DB}?mode=ro", uri=True, timeout=5)
        db.row_factory = sqlite3.Row
        try:
            now = time.time()
            since = {"today": now - now % 86400, "week": now - 7 * 86400, "all": 0}
            pro = "and billing_provider like 'claude-subscription%'"
            periods = {k: dict(db.execute(q.format(group="", tail=pro), (v,)).fetchone())
                       for k, v in since.items()}
            routes = [dict(r) for r in db.execute(q.format(
                group="model, billing_provider provider, max(last_seen) last,",
                tail="group by model, billing_provider order by last desc"),
                (now - 14 * 86400,))]
        finally:
            db.close()
        return {"ok": True, "periods": periods, "routes": routes}
    except Exception as e:
        return {"ok": False, "error": str(e)}


PAGE = """<!doctype html><html><head><meta charset=utf-8>
<title>Claude Usage</title><meta name=viewport content="width=device-width,initial-scale=1">
<style>
:root{--bg:#0d1117;--card:#161b22;--bd:#30363d;--fg:#e6edf3;--mut:#8b949e;--acc:#d2a8ff;--grn:#3fb950;--org:#d29922;--red:#f85149}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.5 ui-monospace,Menlo,monospace}
.wrap{max-width:1000px;margin:0 auto;padding:24px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mut);font-size:12px;margin-bottom:20px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(180px,1fr));gap:12px;margin-bottom:24px}
.card{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:16px}
.card .k{color:var(--mut);font-size:11px;text-transform:uppercase;letter-spacing:.5px}
.card .v{font-size:24px;font-weight:600;margin-top:6px}
.card .s{color:var(--mut);font-size:11px;margin-top:4px}
.acc{color:var(--acc)}.grn{color:var(--grn)}.org{color:var(--org)}.red{color:var(--red)}
.bar{height:8px;background:#21262d;border-radius:4px;overflow:hidden;margin-top:10px}
.bar>i{display:block;height:100%;transition:width .4s}
table{width:100%;border-collapse:collapse;background:var(--card);border:1px solid var(--bd);border-radius:10px;overflow:hidden}
th,td{padding:10px 12px;text-align:right;border-bottom:1px solid var(--bd)}
th{color:var(--mut);font-size:11px;text-transform:uppercase;text-align:right}
th:first-child,td:first-child{text-align:left}tr:last-child td{border-bottom:none}
td.date{color:var(--acc)}.models{color:var(--mut);font-size:11px}
.pct{color:var(--mut);font-size:11px}
.mbar{display:inline-block;width:46px;height:6px;background:#21262d;border-radius:3px;overflow:hidden;vertical-align:middle;margin-left:6px}
.mbar>i{display:block;height:100%;background:var(--grn)}
.foot{color:var(--mut);font-size:11px;margin-top:16px;text-align:center}
.qbox{background:var(--card);border:1px solid var(--bd);border-radius:10px;padding:18px 20px;margin-bottom:8px}
.qhead{color:var(--mut);font-size:11px;letter-spacing:.5px;margin-bottom:14px}
.qsrc{color:#5a6470;font-size:10px}
.qwin{margin:14px 0}
.qwin .top{display:flex;justify-content:space-between;align-items:baseline}
.qwin .name{font-size:15px;font-weight:600}
.qwin .pct{font-size:18px;font-weight:700}
.qbar{height:8px;background:#21262d;border-radius:4px;overflow:hidden;margin:8px 0 4px}
.qbar>i{display:block;height:100%;transition:width .4s}
.qwin .bot{display:flex;justify-content:space-between;color:var(--mut);font-size:11px}
.happy{border-radius:8px;padding:12px 14px;margin-bottom:16px;display:flex;align-items:center;gap:12px;border:1px solid}
.happy .ic{font-size:22px}
.happy .t{font-weight:700;font-size:15px}
.happy .m{color:var(--mut);font-size:12px}
</style></head><body><div class=wrap>
<h1>🤖 Claude Usage Dashboard</h1>
<div class=sub id=sub>loading…</div>
<div class=qbox id=qbox>
  <div class=qhead>QUOTA WINDOWS <span id=qsrc class=qsrc></span>
    <a href="#" id=qref style="float:right;color:var(--acc);text-decoration:none;font-size:11px">↻ Refresh</a></div>
  <div id=happy class=happy></div>
  <div id=quota></div>
</div>
<h2 style="font-size:13px;color:var(--mut);margin:24px 0 8px">🥃 WHISKY (Hermes) — on Claude Pro</h2>
<div class=cards id=hcards style="margin-bottom:12px"></div>
<table id=htbl><thead><tr><th>Model · last 14 days</th><th>Route</th><th>Calls</th><th>Total Tok</th><th>Est. cost</th><th>Last used (your time)</th></tr></thead><tbody></tbody></table>
<h2 style="font-size:13px;color:var(--mut);margin:24px 0 8px">📊 HISTORY (ccusage)</h2>
<div class=cards id=cards></div>
<h2 style="font-size:14px;color:var(--mut);margin:8px 0">📅 Weekly</h2>
<table id=wtbl><thead><tr><th>Week</th><th>Models</th><th>Total Tok</th><th>Cost</th><th>% of total</th></tr></thead><tbody></tbody></table>
<h2 style="font-size:14px;color:var(--mut);margin:24px 0 8px">📆 Daily</h2>
<table id=tbl><thead><tr><th>Date</th><th>Models</th><th>Total Tok</th><th>Cost</th><th>% of total</th></tr></thead><tbody></tbody></table>
<div class=foot>Auto-refreshes every 60s · block/week % = vs your busiest block/week · data from ccusage (local, no login)</div>
</div><script>
const fmt=n=>n>=1e6?(n/1e6).toFixed(1)+'M':n>=1e3?(n/1e3).toFixed(1)+'K':n;
const usd=n=>'$'+n.toFixed(2);
const col=p=>p>=90?'var(--red)':p>=70?'var(--org)':'var(--grn)';
async function load(){
 const d=await (await fetch('/api/data')).json();
 document.getElementById('sub').textContent='Updated '+d.updated;
 const bp=d.block_pct||0, tp=d.time_pct||0;
 document.getElementById('cards').innerHTML=`
  <div class=card><div class=k>Current Block Usage</div>
    <div class=v style="color:${col(bp)}">${bp}%</div>
    <div class=bar><i style="width:${Math.min(bp,100)}%;background:${col(bp)}"></i></div>
    <div class=s>${fmt(d.block_tok)} / ${fmt(d.limit_tok)} tok · ${usd(d.block_cost)}</div></div>
  <div class=card><div class=k>5h Window Elapsed</div>
    <div class="v acc">${tp}%</div>
    <div class=bar><i style="width:${tp}%;background:var(--acc)"></i></div>
    <div class=s>${d.remaining}m left · ${usd(d.burn)}/hr burn</div></div>
  <div class=card><div class=k>Total Cost (all time)</div><div class="v grn">${usd(d.total_cost)}</div>
    <div class=s>${fmt(d.total_tok)} tokens</div></div>
  <div class=card><div class=k>This Week</div><div class="v org">${usd(d.week_cost)}</div>
    <div class=bar><i style="width:${Math.min(d.week_pct,100)}%;background:${col(d.week_pct)}"></i></div>
    <div class=s>${d.week_pct}% of peak week · ${fmt(d.week_tok)} tok</div></div>
  <div class=card><div class=k>Today</div><div class="v">${usd(d.today_cost)}</div>
    <div class=s>${d.total_cost?(d.today_cost/d.total_cost*100).toFixed(1):0}% of all-time</div></div>`;
 const tc=d.total_cost||1;
 const row=(label,r)=>{
  const tot=r.totalTokens||((r.inputTokens||0)+(r.outputTokens||0)+(r.cacheCreationTokens||0)+(r.cacheReadTokens||0));
  const cost=r.totalCost!=null?r.totalCost:(r.modelBreakdowns||[]).reduce((a,m)=>a+m.cost,0);
  const pct=cost/tc*100;
  const models=(r.modelsUsed||[]).map(m=>m.replace('claude-','')).join(', ');
  return `<tr><td class=date>${label}</td><td class=models>${models}</td>
   <td>${fmt(tot)}</td><td class=grn>${usd(cost)}</td>
   <td class=pct>${pct.toFixed(1)}%<span class=mbar><i style="width:${Math.min(pct*2,100)}%"></i></span></td></tr>`;
 };
 const wb=document.querySelector('#wtbl tbody');wb.innerHTML='';
 (d.weekly||[]).slice().reverse().forEach(r=>wb.insertAdjacentHTML('beforeend',row(r.period||r.week||'',r)));
 const tb=document.querySelector('#tbl tbody');tb.innerHTML='';
 d.daily.slice().reverse().forEach(r=>tb.insertAdjacentHTML('beforeend',row(r.date||'',r)));
}
async function loadHermes(){
 const box=document.getElementById('hcards'),tb=document.querySelector('#htbl tbody');
 const esc=s=>String(s).replace(/[&<>"]/g,c=>'&#'+c.charCodeAt(0)+';');
 try{
  const h=await (await fetch('/api/hermes')).json();
  if(!h.ok){box.innerHTML=`<div class=card><div class="s red">Hermes data unavailable: ${esc(h.error)}</div></div>`;tb.innerHTML='';return;}
  box.innerHTML=[['today','Today (UTC)'],['week','Last 7 days'],['all','All recorded']].map(([k,label])=>{
   const p=h.periods[k];
   return `<div class=card><div class=k>${label}</div><div class="v acc">${fmt(p.tokens||0)} tok</div>
    <div class=s>${p.calls||0} calls · ${p.sessions||0} sessions · ~${usd(p.cost||0)} at API rates</div></div>`;}).join('');
  tb.innerHTML=h.routes.map(r=>{
   const isPro=(r.provider||'').startsWith('claude-subscription');
   const route=isPro?'<span class=grn>Claude Pro</span>':`<span class=org>${esc(r.provider||'unknown')}</span>`;
   return `<tr><td class=date>${esc(r.model)}</td><td>${route}</td><td>${r.calls}</td><td>${fmt(r.tokens)}</td>
    <td>${usd(r.cost||0)}</td><td class=pct>${new Date(r.last*1000).toLocaleString('en-GB')}</td></tr>`;}).join('');
 }catch(e){}
}
loadHermes();setInterval(loadHermes,60000);
function fmtReset(iso){
 if(!iso)return{rel:'\u2014',abs:''};
 const d=new Date(iso),now=new Date();
 const mins=Math.max(0,Math.round((d-now)/60000));
 const h=Math.floor(mins/60),m=mins%60;
 const rel=h>=24?`${Math.floor(h/24)}d ${h%24}h`:h>0?`${h}h ${m}m`:`${m}m`;
 const abs=d.toLocaleString('en-GB',{day:'2-digit',month:'2-digit',year:'numeric',hour:'2-digit',minute:'2-digit',second:'2-digit'});
 return{rel,abs};
}
function qwin(name,w){
 if(!w)return'';
 const p=w.utilization||0,r=fmtReset(w.resets_at);
 return `<div class=qwin>
  <div class=top><span class=name>${name}</span><span class=pct style="color:${col(p)}">${p.toFixed(1)}%</span></div>
  <div class=qbar><i style="width:${Math.min(p,100)}%;background:${col(p)}"></i></div>
  <div class=bot><span>Resets in ${r.rel}</span><span>${r.abs}</span></div></div>`;
}
async function loadQuota(force){
 try{
  const q=await (await fetch('/api/quota'+(force?'?force=1':''))).json();
  const box=document.getElementById('quota');
  if(!q.ok){box.innerHTML=`<div style="color:var(--red);font-size:12px">⚠️ ${q.error||'unavailable'} — token may need refresh (open Claude Code once)</div>`;return;}
  const tag=q.stale?' · <span style="color:var(--org)">cached</span>':(q.fetched?' · '+q.fetched:'');
  document.getElementById('qsrc').innerHTML='· api.anthropic.com/api/oauth/usage · '+(q.subscriptionType||'')+tag;
  box.innerHTML=qwin('5-Hour Window',q.five_hour)+qwin('7-Day Window',q.seven_day);
 }catch(e){}
}
// Claude off-peak ("Happy Hour"): peak = weekdays 8am-2pm Eastern Time; off-peak = all else + weekends.
function etParts(){
 const now=new Date();
 const f=new Intl.DateTimeFormat('en-US',{timeZone:'America/New_York',weekday:'short',hour:'2-digit',minute:'2-digit',hour12:false});
 const p={};f.formatToParts(now).forEach(x=>p[x.type]=x.value);
 const days={Sun:0,Mon:1,Tue:2,Wed:3,Thu:4,Fri:5,Sat:6};
 return {day:days[p.weekday], hour:(+p.hour)+(+p.minute)/60, now};
}
function dur(mins){const h=Math.floor(mins/60),m=Math.round(mins%60);return h>=24?`${Math.floor(h/24)}d ${h%24}h`:h>0?`${h}h ${m}m`:`${m}m`;}
function happyHour(){
 const el=document.getElementById('happy');
 const {day,hour}=etParts();
 const weekend=(day===0||day===6);
 const peak=(!weekend && hour>=8 && hour<14); // 8am–2pm ET, Mon–Fri
 let ic,t,m,bg,bd,fg;
 if(peak){
   const mins=(14-hour)*60;
   ic='🟠';t='PEAK HOURS';fg='var(--org)';bg='rgba(210,153,34,.08)';bd='rgba(210,153,34,.4)';
   m=`Weekday peak (8am–2pm ET) — tighter limits. <b>Happy Hour in ${dur(mins)}</b> (2pm ET). Tip: defer heavy/long runs.`;
 }else{
   ic='🟢';t='HAPPY HOUR';fg='var(--grn)';bg='rgba(63,185,80,.10)';bd='rgba(63,185,80,.45)';
   let until;
   if(weekend){ const toMon=((1-day+7)%7); const mins=(toMon*24 + (8-hour))*60; until=`all weekend — peak resumes Mon 8am ET (${dur(mins)})`; }
   else if(hour<8){ until=`peak starts 8am ET (${dur((8-hour)*60)})`; }
   else { until=`until 8am ET tomorrow (${dur((24-hour+8)*60)})`; }
   m=`Off-peak — more capacity, best time for heavy work. Lasts ${until}.`;
 }
 el.style.background=bg;el.style.borderColor=bd;
 el.innerHTML=`<span class=ic>${ic}</span><div><div class=t style="color:${fg}">${t}</div><div class=m>${m}</div></div>`;
}
document.getElementById('qref').onclick=e=>{e.preventDefault();const s=document.getElementById('qsrc');s.textContent=' · refreshing…';loadQuota(true);};
happyHour();setInterval(happyHour,60000);
loadQuota();setInterval(()=>loadQuota(),300000);
load();setInterval(load,60000);
</script></body></html>"""


class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        if self.path.startswith("/api/quota"):
            body = json.dumps(quota(force="force" in self.path)).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
        elif self.path.startswith("/api/hermes"):
            body = json.dumps(hermes()).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
        elif self.path.startswith("/api/data"):
            body = json.dumps(gather()).encode()
            self.send_response(200); self.send_header("Content-Type", "application/json")
        else:
            body = PAGE.encode()
            self.send_response(200); self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body))); self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    print(f"ccusage web dashboard on {HOST}:{PORT}")
    ThreadingHTTPServer((HOST, PORT), H).serve_forever()
