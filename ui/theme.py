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
#MainMenu,footer,[data-testid="stSidebar"],[data-testid="collapsedControl"],[data-testid="stToolbar"]{display:none!important}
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
    labels = ["EXPLORE", "SELECT", "COMPARE"]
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
