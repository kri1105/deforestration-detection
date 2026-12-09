"""Shared visual theme: near-black console, mono labels, green accent, orange for loss."""

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter+Tight:wght@300;400;500;600&family=JetBrains+Mono:wght@400;500&display=swap');

:root{
  --bg:#050706; --panel:#0a0f0c; --line:rgba(180,255,210,.12); --line-2:rgba(180,255,210,.22);
  --text:#e9f1ec; --muted:#7f948a; --green:#4ade80; --green-2:#86efac; --loss:#ff6a2b;
  --mono:'JetBrains Mono',ui-monospace,monospace; --sans:'Inter Tight',Inter,system-ui,sans-serif;
}
html,body,.stApp{background:var(--bg)!important;color:var(--text);font-family:var(--sans)}
.stApp{background:
  radial-gradient(900px 500px at 25% 40%,rgba(74,222,128,.06),transparent 60%),
  var(--bg)!important}
header[data-testid="stHeader"]{background:transparent;height:0}
#MainMenu,footer,[data-testid="stToolbar"]{display:none!important}

/* --- sidebar: saved forests --- */
[data-testid="stSidebar"]{background:var(--panel)!important;border-right:1px dashed var(--line-2)}
[data-testid="stSidebar"]>div:first-child{background:transparent}
[data-testid="stSidebar"] .block-container,[data-testid="stSidebarUserContent"]{padding-top:1.2rem}
[data-testid="collapsedControl"]{color:var(--green)}
.side-brand{font-family:var(--mono);font-size:12px;letter-spacing:.2em;color:var(--text);display:flex;gap:10px;
  align-items:center;padding-bottom:12px;margin-bottom:14px;border-bottom:1px dashed var(--line)}
.side-brand i{width:8px;height:8px;background:var(--green);box-shadow:0 0 10px var(--green)}
.cur{border:1px dashed var(--line-2);padding:10px 12px}
.cur-name{font-size:15px;margin-bottom:6px}.cur-name span{color:var(--muted);font-family:var(--mono);font-size:10px;letter-spacing:.12em}
.cur-row{margin-top:8px;font-size:13px}.cur-row small{display:block;font-family:var(--mono);font-size:9.5px;letter-spacing:.14em;
  color:var(--muted);text-transform:uppercase}.cur-row span{color:var(--muted);font-size:12px}
.cur-row b{font-weight:500}.cur-row b.state{color:var(--green);font-family:var(--mono);font-size:11px;letter-spacing:.08em}
.cur .ids{margin-top:2px}
.res{font-size:12.5px;line-height:1.5;border-left:2px solid var(--line-2);padding:4px 0 4px 10px;margin:10px 0 6px;color:var(--muted)}
.res b{color:var(--text);font-family:var(--mono);font-size:11px;font-weight:500}.res .l{color:var(--loss)}
.res.on{border-left-color:var(--green)}
.res i{font-style:normal;font-family:var(--mono);font-size:9.5px;letter-spacing:.12em;color:#facc15;text-transform:uppercase;margin-left:6px}
.mon{font-size:11.5px;line-height:1.6;color:var(--muted);border:1px dashed rgba(74,222,128,.35);padding:6px 9px;margin:8px 0}
.mon b{color:var(--green);font-family:var(--mono);font-size:10px;letter-spacing:.14em;font-weight:500}.mon .l{color:var(--loss)}
[data-testid="stSidebar"] .stButton>button{padding:.4rem .6rem;font-size:10.5px}
[data-testid="stExpander"] details{border:1px dashed var(--line-2)!important;border-radius:0!important;background:transparent}
[data-testid="stExpander"] summary p{font-family:var(--mono);font-size:11px;letter-spacing:.06em}
[data-testid="stExpander"] summary:hover svg,[data-testid="stExpander"] summary:hover p{color:var(--green);fill:var(--green)}

/* --- tabs + key/value table --- */
.stTabs [data-baseweb="tab-list"]{gap:18px;border-bottom:1px dashed var(--line)}
.stTabs [data-baseweb="tab"]{font-family:var(--mono);letter-spacing:.14em;text-transform:uppercase;padding:6px 0;background:transparent}
.stTabs [data-baseweb="tab"] p{font-family:var(--mono);font-size:11px}
.stTabs [aria-selected="true"] p{color:var(--green)}
.stTabs [data-baseweb="tab-highlight"]{background:var(--green)}
.stTabs [data-baseweb="tab-border"]{display:none}
.kv{width:100%;border-collapse:collapse;font-size:12px;margin-top:6px}
.kv td{border-bottom:1px dashed var(--line);padding:6px 4px;vertical-align:top}
.kv td:first-child{font-family:var(--mono);font-size:10px;letter-spacing:.12em;color:var(--muted);text-transform:uppercase;white-space:nowrap}
.kv td:last-child{font-family:var(--mono);font-size:11px;word-break:break-all}
.note code{font-size:10.5px;color:var(--green-2);background:transparent}
.stDownloadButton>button{width:100%;background:transparent;color:var(--text);border:1px dashed var(--line-2);border-radius:0;
  font-family:var(--mono);font-size:11px;letter-spacing:.12em;text-transform:uppercase}
.stDownloadButton>button:hover{border-color:var(--green);color:var(--green)}
.block-container{padding:1.1rem 1.6rem 1rem;max-width:1480px}
h1,h2,h3,h4{font-family:var(--sans)!important;font-weight:400!important;letter-spacing:-.02em}
p,li,label,span{font-family:var(--sans)}

/* --- top bar --- */
.topbar{display:flex;align-items:center;justify-content:space-between;gap:16px;flex-wrap:wrap;
  padding:0 0 14px;border-bottom:1px dashed var(--line);margin-bottom:16px}
.brand{font-family:var(--mono);font-size:13px;letter-spacing:.18em;color:var(--text);display:flex;align-items:center;gap:10px}
.brand i{width:10px;height:10px;background:var(--green);display:inline-block;box-shadow:0 0 12px var(--green)}
.brand em{font-style:normal;color:var(--muted)}
.steps{display:flex;gap:22px;font-family:var(--mono);font-size:11px;letter-spacing:.14em;color:var(--muted)}
.steps .on{color:var(--text)} .steps .on b{color:var(--green)}
.live{font-family:var(--mono);font-size:11px;letter-spacing:.12em;color:var(--muted)}
.live b{color:var(--green);font-weight:500}

/* --- panel --- */
.kicker{font-family:var(--mono);font-size:11px;letter-spacing:.16em;color:var(--muted);text-transform:uppercase;margin:2px 0 10px}
.headline{font-size:30px;line-height:1.08;font-weight:300;letter-spacing:-.025em;margin:0 0 14px}
.headline b{font-weight:500;color:var(--green-2)}
.sub{color:var(--muted);font-size:14px;line-height:1.5;margin-bottom:14px}
.stats{display:grid;grid-template-columns:1fr 1fr;border:1px dashed var(--line-2);margin:10px 0 14px}
.stats div{padding:11px 12px;border-right:1px dashed var(--line);border-bottom:1px dashed var(--line)}
.stats div:nth-child(2n){border-right:0}
.stats small{display:block;font-family:var(--mono);font-size:10px;letter-spacing:.14em;color:var(--muted);text-transform:uppercase}
.stats b{font-size:22px;font-weight:400;letter-spacing:-.02em}
.stats b.na{color:var(--muted);font-size:15px}
.stats b.loss{color:var(--loss)}
.badge{display:inline-block;font-family:var(--mono);font-size:10px;letter-spacing:.14em;padding:3px 8px;border:1px solid}
.badge.ok{color:var(--green);border-color:rgba(74,222,128,.5)}
.badge.err{color:var(--loss);border-color:rgba(255,106,43,.55)}
.badge.demo{color:#facc15;border-color:rgba(250,204,21,.5)}
.msg{font-size:13px;color:var(--muted);margin:8px 0 2px}
.stages{list-style:none;padding:0;margin:6px 0 12px;font-family:var(--mono);font-size:11.5px;letter-spacing:.06em}
.stages li{display:flex;justify-content:space-between;padding:8px 0;border-bottom:1px dashed var(--line);color:var(--muted)}
.stages li.done{color:var(--text)} .stages li.done span:last-child{color:var(--green)}
.note{font-size:12px;color:var(--muted);border-left:2px solid var(--line-2);padding:4px 0 4px 10px;margin-top:10px;line-height:1.45}
.banner{border:1px dashed var(--line-2);padding:10px 14px;margin:0 0 14px;font-size:14px;display:flex;gap:10px;align-items:center}
.banner.ok{border-color:rgba(74,222,128,.45)} .banner.warn{border-color:rgba(250,204,21,.5)} .banner.err{border-color:rgba(255,106,43,.6)}
.ids{font-family:var(--mono);font-size:10px;color:var(--muted);line-height:1.6;word-break:break-all;margin-top:-4px}
.card-h{font-family:var(--mono);font-size:11px;letter-spacing:.16em;color:var(--muted);text-transform:uppercase;
  border-bottom:1px dashed var(--line);padding-bottom:6px;margin-bottom:8px}
.card-h b{color:var(--text);font-weight:500}
[data-testid="stImage"] img{border:1px solid var(--line-2)}
.stSelectbox label p{font-family:var(--mono)!important;font-size:10.5px!important;letter-spacing:.14em;color:var(--muted);text-transform:uppercase}
.stSelectbox [data-baseweb="select"]>div{background:var(--panel);border:1px solid var(--line-2);border-radius:0}

/* --- widgets --- */
.stButton>button{width:100%;background:transparent;color:var(--text);border:1px dashed var(--line-2);border-radius:0;
  font-family:var(--mono);font-size:11.5px;letter-spacing:.14em;text-transform:uppercase;padding:.62rem 1rem;transition:all .2s}
.stButton>button:hover{border-color:var(--green);color:var(--green);background:rgba(74,222,128,.05)}
.stButton>button[kind="primary"]{background:var(--text);color:#050706;border:1px solid var(--text)}
.stButton>button[kind="primary"]:hover{background:var(--green);border-color:var(--green);color:#03140a}
.stButton>button:disabled{opacity:.35}
.stTextInput input{background:var(--panel);border:1px solid var(--line-2);border-radius:0;color:var(--text);font-family:var(--sans)}
.stTextInput input:focus{border-color:var(--green);box-shadow:none}
.stTextInput label p{font-family:var(--mono)!important;font-size:10.5px!important;letter-spacing:.14em;color:var(--muted);text-transform:uppercase}
iframe{border:0}
</style>
"""


def topbar(step: int, crumb: str = "") -> str:
    labels = ["EXPLORE", "SELECT", "IMAGERY", "COMPARE"]
    steps = "".join(
        f'<span class="{"on" if i + 1 <= step else ""}"><b>[ 0{i + 1} ]</b> {l}</span>'
        for i, l in enumerate(labels)
    )
    crumb_html = f' · <b>{crumb}</b>' if crumb else ""
    return (
        '<div class="topbar">'
        '<div class="brand"><i></i>FORESTWATCH <em>ORBITAL</em></div>'
        f'<div class="steps">{steps}</div>'
        f'<div class="live">GLOBAL WATCH{crumb_html}</div>'
        "</div>"
    )
