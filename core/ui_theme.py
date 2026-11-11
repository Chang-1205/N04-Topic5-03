"""Theme dung chung (CSS + bang mau). Sua o day de doi dien mao toan dashboard."""

PALETTE = {
    "bg": "#070d16", "surface": "#0f1b2d", "surface2": "#13243a", "border": "#223650",
    "text": "#e6edf5", "muted": "#8ea3b8",
    "teal": "#3dd6c0", "blue": "#5aa9ff", "amber": "#ffb547", "rose": "#ff6b81",
    "violet": "#a78bfa", "green": "#4ade80", "slate": "#64748b",
}

CSS = """
<style>
@import url('https://fonts.googleapis.com/css2?family=DM+Sans:wght@400;500;600;700&family=Space+Grotesk:wght@500;600;700&family=JetBrains+Mono:wght@500&display=swap');
:root{--bg:#070d16;--s1:#0f1b2d;--s2:#13243a;--bd:#223650;--tx:#e6edf5;--mu:#8ea3b8;
--teal:#3dd6c0;--blue:#5aa9ff;--amber:#ffb547;--rose:#ff6b81;--violet:#a78bfa;--green:#4ade80;--slate:#64748b}
html,body,[class*="css"]{font-family:'DM Sans',system-ui,sans-serif}
.stApp{background:radial-gradient(1100px 520px at 88% -8%,#17314d 0%,transparent 60%),
 radial-gradient(800px 420px at -5% 20%,#10283a 0%,transparent 55%),var(--bg);color:var(--tx)}
h1,h2,h3,h4{font-family:'Space Grotesk',sans-serif;letter-spacing:-.01em}
.block-container{padding-top:1.6rem;max-width:1480px}
[data-testid="stSidebar"]{background:linear-gradient(180deg,#0b1626,#08111d);border-right:1px solid var(--bd)}
[data-testid="stTabs"] button{font-weight:600;font-size:.95rem}
[data-testid="stExpander"]{border:1px solid var(--bd);border-radius:12px;background:rgba(15,27,45,.55)}
.hero{position:relative;overflow:hidden;padding:30px 34px;border:1px solid var(--bd);border-radius:22px;margin-bottom:22px;
 background:linear-gradient(125deg,#152e47 0%,#0f1d30 58%,#12303a 100%)}
.hero:before{content:"";position:absolute;inset:0;opacity:.35;pointer-events:none;
 background-image:linear-gradient(rgba(61,214,192,.10) 1px,transparent 1px),linear-gradient(90deg,rgba(61,214,192,.10) 1px,transparent 1px);
 background-size:34px 34px;mask-image:linear-gradient(120deg,transparent 25%,#000 100%)}
.hero>*{position:relative}
.kicker{color:var(--teal);letter-spacing:.22em;font-size:11px;font-weight:700;text-transform:uppercase}
.hero h1{font-size:38px;margin:8px 0 6px;line-height:1.1}
.hero .sub{color:var(--mu);font-size:15px;max-width:780px}
.hero .pills{margin-top:16px;display:flex;gap:8px;flex-wrap:wrap}
.pill{border:1px solid #2c4a68;background:rgba(10,24,40,.6);color:#bcd0e4;border-radius:999px;padding:5px 12px;font-size:12px}
.sec{margin:6px 0 14px}.sec h3{margin:0;font-size:21px}.sec p{margin:2px 0 0;color:var(--mu);font-size:13px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:12px;margin:8px 0 18px}
.kpi{position:relative;background:var(--s1);border:1px solid var(--bd);border-radius:16px;padding:15px 16px 14px;overflow:hidden}
.kpi:before{content:"";position:absolute;left:0;top:0;bottom:0;width:4px;background:var(--acc,var(--teal))}
.kpi .l{color:var(--mu);font-size:11.5px;text-transform:uppercase;letter-spacing:.09em;font-weight:600}
.kpi .v{font-family:'Space Grotesk';font-size:27px;font-weight:700;margin:3px 0 1px;line-height:1.15}
.kpi .s{color:var(--mu);font-size:12px}
.kpi.teal{--acc:var(--teal)}.kpi.blue{--acc:var(--blue)}.kpi.amber{--acc:var(--amber)}
.kpi.rose{--acc:var(--rose)}.kpi.violet{--acc:var(--violet)}.kpi.green{--acc:var(--green)}
.badge{display:inline-block;padding:2px 9px;border-radius:999px;font-size:11px;font-weight:600;margin:0 4px 3px 0;
 border:1px solid;white-space:nowrap}
.badge.green{color:var(--green);border-color:#2b6b47;background:rgba(74,222,128,.10)}
.badge.rose{color:var(--rose);border-color:#7a3340;background:rgba(255,107,129,.10)}
.badge.amber{color:var(--amber);border-color:#7a5a24;background:rgba(255,181,71,.10)}
.badge.blue{color:var(--blue);border-color:#2d5a8c;background:rgba(90,169,255,.10)}
.badge.violet{color:var(--violet);border-color:#55458a;background:rgba(167,139,250,.10)}
.badge.teal{color:var(--teal);border-color:#23766c;background:rgba(61,214,192,.10)}
.badge.slate{color:#a9b8c9;border-color:#3a4c63;background:rgba(100,116,139,.12)}
.cite{display:inline-block;font-family:'JetBrains Mono',monospace;font-size:11px;color:var(--teal);
 background:rgba(61,214,192,.09);border:1px solid #23766c;border-radius:6px;padding:0 6px;margin-right:3px}
.verdict{display:flex;gap:22px;align-items:center;flex-wrap:wrap;background:var(--s1);border:1px solid var(--bd);
 border-radius:20px;padding:22px 26px;margin-bottom:14px}
.verdict .rating{font-family:'Space Grotesk';font-size:30px;font-weight:700;padding:8px 20px;border-radius:14px;border:1px solid}
.rating.green{color:var(--green);border-color:#2b6b47;background:rgba(74,222,128,.10)}
.rating.rose{color:var(--rose);border-color:#7a3340;background:rgba(255,107,129,.10)}
.rating.amber{color:var(--amber);border-color:#7a5a24;background:rgba(255,181,71,.10)}
.rating.slate{color:#a9b8c9;border-color:#3a4c63;background:rgba(100,116,139,.12)}
.verdict .txt{flex:1;min-width:280px;color:#d3deea;line-height:1.6}
.claim{border-left:2px solid var(--bd);padding:4px 0 4px 10px;margin:9px 0}
.claim-text{color:#d3deea;font-size:14px;margin-top:3px;line-height:1.5}
.persona-head{display:flex;justify-content:space-between;align-items:center;font-family:'Space Grotesk';font-weight:700;
 font-size:18px;padding-bottom:8px;margin-bottom:8px;border-bottom:2px solid var(--acc)}
.persona-head.teal{--acc:var(--teal)}.persona-head.blue{--acc:var(--blue)}.persona-head.rose{--acc:var(--rose)}
.debate{display:grid;grid-template-columns:1fr 40px 1fr;gap:10px;align-items:stretch;margin:12px 0}
.debate>div{background:var(--s1);border:1px solid var(--bd);border-radius:14px;padding:12px 16px}
.debate-bull{border-left:4px solid var(--green)!important}.debate-bear{border-left:4px solid var(--rose)!important}
.debate-vs{display:flex;align-items:center;justify-content:center;background:none!important;border:none!important;font-size:20px;padding:0!important}
.debate p{margin:6px 0 0;line-height:1.55;font-size:14px}.debate small{color:var(--mu)}
.chips{margin:4px 0 14px}
.src{background:var(--s1);border:1px solid var(--bd);border-radius:14px;padding:12px 15px;margin:9px 0;display:flex;gap:13px}
.src .n{font-family:'JetBrains Mono';font-weight:500;color:var(--teal);background:rgba(61,214,192,.09);
 border:1px solid #23766c;border-radius:9px;height:34px;min-width:34px;display:flex;align-items:center;justify-content:center}
.src .t{font-weight:600}.src .m{color:var(--mu);font-size:12px;margin:2px 0 5px;word-break:break-all}
.src .b{color:#c3d1df;font-size:13.5px;line-height:1.5}.src a{color:var(--blue);text-decoration:none}
.mini{display:flex;gap:8px;margin:4px 0 8px}
.mini div{flex:1;background:var(--s1);border:1px solid var(--bd);border-radius:10px;padding:6px 10px}
.mini b{display:block;font-family:'Space Grotesk';font-size:18px}.mini span{font-size:11px;color:var(--mu)}
table.t{width:100%;border-collapse:separate;border-spacing:0;border:1px solid var(--bd);border-radius:14px;overflow:hidden;font-size:13.5px}
table.t th{background:var(--s2);color:var(--mu);font-size:11.5px;text-transform:uppercase;letter-spacing:.07em;text-align:left;padding:10px 12px}
table.t td{padding:10px 12px;border-top:1px solid var(--bd);background:var(--s1);vertical-align:top}
table.t td.win{color:var(--green);font-weight:700}table.t td.lose{color:#a9b8c9}
.arch{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px;margin:10px 0 18px}
.arch .card{background:var(--s1);border:1px solid var(--bd);border-top:3px solid var(--acc);border-radius:16px;padding:16px 18px}
.arch .who{color:var(--acc);font-size:11px;font-weight:700;letter-spacing:.14em;text-transform:uppercase}
.arch h4{margin:4px 0 8px;font-size:19px}.arch code{display:block;color:#bcd0e4;font-size:12.5px;margin:2px 0}
.arch p{color:var(--mu);font-size:13px;margin:8px 0 0;line-height:1.5}
.arch .card.teal{--acc:var(--teal)}.arch .card.blue{--acc:var(--blue)}.arch .card.violet{--acc:var(--violet)}.arch .card.amber{--acc:var(--amber)}
.core-bar{border:1px dashed #2f4d6b;border-radius:14px;padding:10px 16px;color:var(--mu);font-size:13px;text-align:center;margin-bottom:12px}
.warn{background:rgba(255,181,71,.08);border:1px solid #7a5a24;border-radius:12px;padding:8px 14px;margin:6px 0;font-size:13.5px;color:#f3d9a8}
@media (max-width:900px){.debate{grid-template-columns:1fr}.debate-vs{display:none}}
</style>
"""
