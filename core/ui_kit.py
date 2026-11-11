"""UI kit dung chung: thanh phan HTML va bieu do Plotly. Escape moi noi dung dong.

Moi module panel dung cac ham o day de giu giao dien dong nhat.
"""
from __future__ import annotations

import html as _html
import re
import unicodedata

import streamlit as st

from core.ui_theme import CSS, PALETTE

esc = _html.escape
_TONES = {"teal", "blue", "amber", "rose", "violet", "green", "slate"}


def inject_theme() -> None:
    st.markdown(CSS, unsafe_allow_html=True)


def html(s: str) -> None:
    st.markdown(s, unsafe_allow_html=True)


def fit(fn, *args, **kwargs):
    """Goi widget full-width tuong thich voi cac phien ban Streamlit.

    Ban moi dung width='stretch'; ban cu dung use_container_width=True.
    """
    try:
        major, minor = (int(x) for x in st.__version__.split(".")[:2])
    except Exception:  # noqa: BLE001
        major, minor = 1, 0
    if (major, minor) >= (1, 50):
        try:
            return fn(*args, width="stretch", **kwargs)
        except TypeError:  # widget nay chua ho tro tham so width o phien ban hien tai
            pass
    return fn(*args, use_container_width=True, **kwargs)


def clean_md(text: str) -> str:
    """Lam sach markdown do LLM tao ra."""
    if not isinstance(text, str):
        return str(text)
    s = unicodedata.normalize("NFKC", text)
    s = re.sub(r"(?<=\w)\n(?=\w)", " ", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return re.sub(r"[ \t]{2,}", " ", s).strip()


# ----------------------------------------------------------------- HTML components
def tone(t: str) -> str:
    return t if t in _TONES else "slate"


def badge(text: str, t: str = "slate") -> str:
    return f"<span class='badge {tone(t)}'>{esc(str(text))}</span>"


def cite_chips(ids) -> str:
    return "".join(f"<span class='cite'>[{int(i)}]</span>" for i in (ids or []))


def section_title(title: str, subtitle: str = "") -> None:
    sub = f"<p>{esc(subtitle)}</p>" if subtitle else ""
    html(f"<div class='sec'><h3>{esc(title)}</h3>{sub}</div>")


def hero(kicker: str, title: str, subtitle: str, pills: list[str]) -> None:
    pill_html = "".join(f"<span class='pill'>{esc(p)}</span>" for p in pills)
    html(f"<div class='hero'><div class='kicker'>{esc(kicker)}</div><h1>{esc(title)}</h1>"
         f"<div class='sub'>{esc(subtitle)}</div><div class='pills'>{pill_html}</div></div>")


def kpi_row(items: list[tuple]) -> None:
    """items: (label, value, sub, tone)."""
    cells = "".join(f"<div class='kpi {tone(t)}'><div class='l'>{esc(l)}</div><div class='v'>{esc(str(v))}</div>"
                    f"<div class='s'>{esc(s)}</div></div>" for l, v, s, t in items)
    html(f"<div class='kpis'>{cells}</div>")


def mini_stats(items: list[tuple[str, str]]) -> None:
    html("<div class='mini'>" + "".join(f"<div><b>{esc(v)}</b><span>{esc(l)}</span></div>" for l, v in items) + "</div>")


def rating_class(rating: str) -> str:
    return {"Bullish": "green", "Bearish": "rose", "Neutral with Caution": "amber"}.get(rating, "slate")


def source_card(index: int, title: str, url: str, meta: str, snippet: str, badges: list[tuple[str, str]]) -> None:
    link = (f"<a href='{esc(url, quote=True)}' target='_blank' rel='noopener noreferrer'>{esc(url)}</a>"
            if url.startswith(("http://", "https://")) else esc(url))
    b = "".join(badge(t, k) for t, k in badges)
    html(f"<div class='src'><div class='n'>{index}</div><div><div class='t'>{esc(title)} {b}</div>"
         f"<div class='m'>{esc(meta)}<br>{link}</div><div class='b'>{esc(snippet)}</div></div></div>")


def table(rows: list[dict]) -> None:
    """Tao bang HTML an toan va danh dau cot thang neu co khoa '_win'."""
    if not rows:
        return
    cols = [c for c in rows[0] if not c.startswith("_")]
    head = "".join(f"<th>{esc(c)}</th>" for c in cols)
    body = ""
    for r in rows:
        cells = ""
        for c in cols:
            cls = ""
            if r.get("_win") and c in ("Original", "Improved"):
                cls = " class='win'" if r["_win"] == c else " class='lose'"
            cells += f"<td{cls}>{esc(str(r.get(c, '')))}</td>"
        body += f"<tr>{cells}</tr>"
    html(f"<table class='t'><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>")


def warning_box(text: str) -> None:
    html(f"<div class='warn'>⚠ {esc(text)}</div>")


# ----------------------------------------------------------------- Plotly charts
def _style(fig, height: int, title: str = ""):
    fig.update_layout(template="plotly_dark", height=height, paper_bgcolor="rgba(0,0,0,0)",
                      plot_bgcolor="rgba(0,0,0,0)", margin=dict(l=10, r=10, t=44 if title else 10, b=10),
                      font=dict(family="DM Sans", color=PALETTE["text"]),
                      title=dict(text=title, font=dict(size=15, family="Space Grotesk")))
    return fig


def _show(fig, key: str) -> None:
    fit(st.plotly_chart, fig, key=key)


def gauge(value: float | None, title: str, key: str, color: str = "teal") -> None:
    import plotly.graph_objects as go
    v = 0 if value is None else value
    fig = go.Figure(go.Indicator(
        mode="gauge+number", value=v, number={"suffix": "" if value is not None else " N/A", "font": {"size": 34}},
        gauge={"axis": {"range": [0, 100], "tickcolor": PALETTE["muted"]}, "bar": {"color": PALETTE[color], "thickness": .28},
               "bgcolor": PALETTE["surface"], "borderwidth": 0,
               "steps": [{"range": [0, 40], "color": "#2a1a24"}, {"range": [40, 70], "color": "#2a2619"},
                         {"range": [70, 100], "color": "#14291f"}]}))
    _show(_style(fig, 210, title), f"g_{key}")


def radar(scores: dict[str, float | None], title: str, key: str) -> None:
    import plotly.graph_objects as go
    labels = list(scores)
    vals = [s if s is not None else 0 for s in scores.values()]
    fig = go.Figure(go.Scatterpolar(r=vals + vals[:1], theta=labels + labels[:1], fill="toself",
                                    line=dict(color=PALETTE["teal"], width=2), fillcolor="rgba(61,214,192,.22)"))
    fig.update_layout(polar=dict(bgcolor="rgba(0,0,0,0)", radialaxis=dict(range=[0, 100], gridcolor=PALETTE["border"]),
                                 angularaxis=dict(gridcolor=PALETTE["border"])), showlegend=False)
    _show(_style(fig, 340, title), f"r_{key}")


def donut(counts: dict[str, int], title: str) -> None:
    import plotly.graph_objects as go
    fig = go.Figure(go.Pie(labels=list(counts), values=list(counts.values()), hole=.6,
                           marker=dict(colors=[PALETTE[c] for c in ("teal", "blue", "amber", "violet", "rose")])))
    fig.update_layout(legend=dict(orientation="h", y=-0.1))
    _show(_style(fig, 300, title), f"d_{title}")


def hbar(values: dict[str, float], title: str, suffix: str = "", key: str | None = None) -> None:
    import plotly.graph_objects as go
    fig = go.Figure(go.Bar(x=list(values.values()), y=list(values), orientation="h",
                           text=[f"{v:.2f}{suffix}" for v in values.values()], textposition="outside",
                           marker=dict(color=PALETTE["teal"])))
    fig.update_yaxes(autorange="reversed")
    fig.update_xaxes(gridcolor=PALETTE["border"])
    _show(_style(fig, max(220, 52 * len(values) + 60), title), f"h_{key or title}")


def grouped_bar(categories: list[str], series: dict[str, list[float]], title: str, key: str) -> None:
    import plotly.graph_objects as go
    colors = {"Original": PALETTE["slate"], "Improved": PALETTE["teal"]}
    fig = go.Figure([go.Bar(name=n, x=categories, y=v, marker=dict(color=colors.get(n, PALETTE["blue"])),
                            text=[f"{x:g}" for x in v], textposition="outside") for n, v in series.items()])
    fig.update_layout(barmode="group", legend=dict(orientation="h", y=1.12))
    fig.update_yaxes(gridcolor=PALETTE["border"])
    _show(_style(fig, 340, title), f"gb_{key}")


def line_chart(series: dict[str, tuple[list, list]], title: str, key: str) -> None:
    import plotly.graph_objects as go
    colors = [PALETTE["teal"], PALETTE["amber"], PALETTE["violet"]]
    fig = go.Figure([go.Scatter(x=x, y=y, name=n, mode="lines", line=dict(color=colors[i % 3], width=2 if i == 0 else 1.4))
                     for i, (n, (x, y)) in enumerate(series.items())])
    fig.update_yaxes(gridcolor=PALETTE["border"])
    fig.update_layout(legend=dict(orientation="h", y=1.1))
    _show(_style(fig, 320, title), f"l_{key}")
