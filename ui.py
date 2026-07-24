"""ui.py — 포맷터 / KPI 카드 / 차트 헬퍼

표기 컨벤션 (회사 기준, lf-affiliate-kimhyemin 과 동일):
  · 상승 ▼ / 하락 △   ('▲' 는 쓰지 않는다)
  · 거래액·비용은 원 단위 천 단위 콤마
  · 색은 '좋다/나쁘다' 기준. 거래액은 상승이 초록, 비용률은 상승이 빨강.
"""
from __future__ import annotations

import numpy as np
import plotly.graph_objects as go
import streamlit as st

C = dict(
    primary="rgba(79,70,229,0.75)",
    primary_l="rgba(79,70,229,0.25)",
    green="rgba(16,185,129,0.75)",
    red="rgba(239,68,68,0.75)",
    amber="#f59e0b",
    gray="#9ca3af",
    grid="rgba(148,163,184,0.25)",
)
GOOD, BAD = "#16a34a", "#dc2626"

# 권종 고정 색 (탭/차트 간 색이 흔들리지 않게)
CAT_COLORS = {
    "일반쿠폰": "rgba(239,68,68,0.75)",
    "장바구니": "rgba(79,70,229,0.75)",
    "플러스": "rgba(16,185,129,0.75)",
}


def cat_color(name: str, i: int = 0) -> str:
    if name in CAT_COLORS:
        return CAT_COLORS[name]
    palette = ["rgba(79,70,229,.7)", "rgba(16,185,129,.7)", "rgba(239,68,68,.7)",
               "rgba(245,158,11,.7)", "rgba(14,165,233,.7)", "rgba(168,85,247,.7)"]
    return palette[i % len(palette)]


# ────────────────────────── 포맷터 ──────────────────────────
def fmt_won(v) -> str:
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{int(round(v)):,}"


def fmt_eok(v, d=1) -> str:
    """억 단위. 월별 누적표처럼 자릿수가 큰 표에서 사용."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{v / 1e8:,.{d}f}억"


def fmt_pct(v, d=2) -> str:
    """비율(0.0760) → '7.60%'"""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{v * 100:.{d}f}%"


def fmt_pp(v, d=2) -> str:
    """비율차(-0.0103) → '-1.03%p'"""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    return f"{v * 100:+.{d}f}%p"


def delta_html(v, d=2, good_when_up=True, unit="%p") -> str:
    """▼상승 / △하락. 색은 good_when_up 으로 뒤집는다(비용률은 상승이 나쁨)."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    up = v >= 0
    arrow = "▼" if up else "△"
    color = (GOOD if up else BAD) if good_when_up else (BAD if up else GOOD)
    mag = abs(v) * 100 if unit == "%p" else abs(v)
    return f'<span style="color:{color};font-weight:600">{arrow}{mag:.{d}f}{unit}</span>'


def yoy_html(v, d=1, good_when_up=True) -> str:
    """증감률(0.157 = +15.7%) 표기."""
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return "-"
    up = v >= 0
    arrow = "▼" if up else "△"
    color = (GOOD if up else BAD) if good_when_up else (BAD if up else GOOD)
    return f'<span style="color:{color};font-weight:600">{arrow}{abs(v) * 100:.{d}f}%</span>'


# ────────────────────────── 레이아웃 ──────────────────────────
CSS = """
<style>
.kcard{border:1px solid rgba(148,163,184,.35);border-radius:10px;padding:12px 14px;height:100%;}
.kcard .label{font-size:.76rem;color:#94a3b8;margin-bottom:4px;}
.kcard .val{font-size:1.32rem;font-weight:700;line-height:1.25;}
.kcard .sub{font-size:.74rem;margin-top:3px;color:#94a3b8;}
.stitle{font-size:1.02rem;font-weight:700;margin:18px 0 8px;padding-left:8px;
        border-left:4px solid rgba(79,70,229,.75);}
.note{font-size:.78rem;color:#94a3b8;margin:-2px 0 8px;}
.ins{border:1px solid rgba(148,163,184,.3);border-left:4px solid #f59e0b;border-radius:8px;
     padding:10px 13px;margin:6px 0;font-size:.88rem;line-height:1.55;}
</style>
"""


def inject_css():
    st.markdown(CSS, unsafe_allow_html=True)


def section(title: str, note: str = ""):
    st.markdown(f'<div class="stitle">{title}</div>', unsafe_allow_html=True)
    if note:
        st.markdown(f'<div class="note">{note}</div>', unsafe_allow_html=True)


def kpi_card(label, val, sub_html: str = "") -> str:
    return f'<div class="kcard"><div class="label">{label}</div>' \
           f'<div class="val">{val}</div>' \
           f'{f"<div class=\'sub\'>{sub_html}</div>" if sub_html else ""}</div>'


def kpi_row(cards: list[str]):
    cols = st.columns(len(cards))
    for col, html in zip(cols, cards):
        with col:
            st.markdown(html, unsafe_allow_html=True)


def insight(text: str):
    st.markdown(f'<div class="ins">{text}</div>', unsafe_allow_html=True)


# ────────────────────────── 차트 ──────────────────────────
def _base_layout(fig, height=360, title=""):
    fig.update_layout(
        height=height, title=title or None,
        margin=dict(l=10, r=10, t=40 if title else 16, b=10),
        plot_bgcolor="rgba(0,0,0,0)", paper_bgcolor="rgba(0,0,0,0)",
        legend=dict(orientation="h", yanchor="bottom", y=1.0, x=0),
        hovermode="x unified",
    )
    fig.update_xaxes(showgrid=False, zeroline=False)
    fig.update_yaxes(gridcolor=C["grid"], zeroline=True, zerolinecolor=C["grid"])
    return fig


def chart_contribution(dec, key: str, top_n=15, title=""):
    """제휴사/권종별 비용률 기여도(%p) 가로 막대."""
    d = dec.reindex(dec["기여pp"].abs().sort_values(ascending=False).index).head(top_n)
    d = d.sort_values("기여pp")
    colors = [BAD if v > 0 else GOOD for v in d["기여pp"]]
    fig = go.Figure(go.Bar(
        x=d["기여pp"] * 100, y=d[key], orientation="h", marker_color=colors,
        text=[f"{v * 100:+.3f}%p" for v in d["기여pp"]], textposition="outside",
        hovertemplate="%{y}<br>기여 %{x:.3f}%p<extra></extra>",
    ))
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(title="비용률 기여 (%p) — 오른쪽(빨강)이 비용률을 올린 쪽")
    return _base_layout(fig, height=max(300, 26 * len(d) + 90), title=title)


def chart_effects(summary: dict, title=""):
    """MIX / 요율 / 교차 효과 분해 막대."""
    names = ["MIX효과", "요율효과", "교차항"]
    vals = [summary[n] * 100 for n in names]
    colors = [BAD if v > 0 else GOOD for v in vals]
    fig = go.Figure(go.Bar(
        x=names + ["합계(=실제변화)"], y=vals + [summary["전체변화pp"] * 100],
        marker_color=colors + [C["gray"]],
        text=[f"{v:+.3f}%p" for v in vals + [summary["전체변화pp"] * 100]],
        textposition="outside",
    ))
    fig.update_layout(hovermode="closest")
    fig.update_yaxes(title="%p")
    return _base_layout(fig, height=330, title=title)


def chart_mix_bar(dec, key: str, label_base="기준월", label_cur="분석월", title=""):
    """권종 비중 비교 (기준월 vs 분석월)."""
    d = dec.sort_values("당월_비중", ascending=False)
    fig = go.Figure()
    fig.add_bar(name=label_base, x=d[key], y=d["기준_비중"] * 100,
                marker_color=C["gray"], text=[f"{v * 100:.1f}%" for v in d["기준_비중"]],
                textposition="outside")
    fig.add_bar(name=label_cur, x=d[key], y=d["당월_비중"] * 100,
                marker_color=C["primary"], text=[f"{v * 100:.1f}%" for v in d["당월_비중"]],
                textposition="outside")
    fig.update_layout(barmode="group", hovermode="closest")
    fig.update_yaxes(title="거래액 비중 (%)")
    return _base_layout(fig, height=360, title=title)


def chart_daily_mix(daily, cats, cp=None, title=""):
    """일자별 권종 비중 누적영역 + 변화점 표시. 취소집중일은 끊어서 표현."""
    fig = go.Figure()
    for i, cat in enumerate(cats):
        fig.add_trace(go.Scatter(
            x=daily["일"], y=daily[f"{cat}_비중"] * 100, name=cat,
            mode="lines", stackgroup="one", line=dict(width=0.5),
            fillcolor=cat_color(cat, i), connectgaps=False,
            hovertemplate=f"{cat} %{{y:.1f}}%<extra></extra>",
        ))
    bad = daily[daily["이상일"]]
    if len(bad):
        fig.add_trace(go.Scatter(
            x=bad["일"], y=[0] * len(bad), name="취소집중일(비중 산출 제외)",
            mode="markers", marker=dict(symbol="x", size=9, color=C["amber"]),
            hovertemplate="%{x}일 · 취소집중<extra></extra>",
        ))
    if cp:
        fig.add_vline(x=cp["split_day"] - 0.5, line_dash="dash", line_color=C["amber"])
        fig.add_annotation(x=cp["split_day"] - 0.5, y=1.04, yref="paper",
                           text=f"변화점 {cp['split_day']}일", showarrow=False,
                           font=dict(size=11, color=C["amber"]))
    fig.update_xaxes(title="일", dtick=1)
    fig.update_yaxes(title="거래액 비중 (%)", range=[0, 100])
    return _base_layout(fig, height=400, title=title)


def chart_daily_rate(daily, title=""):
    """일자별 비용률 + 거래액."""
    fig = go.Figure()
    fig.add_bar(x=daily["일"], y=daily["전체거래액"], name="거래액",
                marker_color=C["primary_l"], yaxis="y2",
                hovertemplate="거래액 %{y:,.0f}원<extra></extra>")
    fig.add_trace(go.Scatter(
        x=daily["일"], y=daily["비용률"] * 100, name="비용률", mode="lines+markers",
        line=dict(color=C["primary"], width=2), connectgaps=False,
        hovertemplate="비용률 %{y:.2f}%<extra></extra>"))
    fig.update_layout(yaxis2=dict(overlaying="y", side="right", showgrid=False,
                                  title="거래액(원)"))
    fig.update_xaxes(title="일", dtick=1)
    fig.update_yaxes(title="비용률 (%)")
    return _base_layout(fig, height=360, title=title)


def chart_month_trend(ms, title=""):
    """연도별 월 비용률 추이 (전년 겹쳐보기)."""
    fig = go.Figure()
    years = sorted({int(y) // 100 for y in ms["결제_연월(YYYYMM)"]})
    for i, yr in enumerate(years):
        d = ms[ms["결제_연월(YYYYMM)"] // 100 == yr]
        fig.add_trace(go.Scatter(
            x=d["결제_연월(YYYYMM)"] % 100, y=d["비용률"] * 100,
            name=f"{yr}년", mode="lines+markers",
            line=dict(width=2.4 if i == len(years) - 1 else 1.6,
                      color=C["primary"] if i == len(years) - 1 else C["gray"],
                      dash=None if i == len(years) - 1 else "dot"),
            hovertemplate=f"{yr}년 %{{x}}월 · %{{y:.2f}}%<extra></extra>"))
    fig.update_xaxes(title="월", dtick=1)
    fig.update_yaxes(title="쿠폰 비용률 (%)")
    return _base_layout(fig, height=360, title=title)


def chart_month_mix(df, level, title=""):
    """월별 권종 MIX 100% 누적."""
    piv = df.pivot_table(index="결제_연월(YYYYMM)", columns=level, values="거래액", aggfunc="sum",
                         fill_value=0.0)
    share = piv.div(piv.sum(axis=1).replace(0, np.nan), axis=0) * 100
    fig = go.Figure()
    for i, cat in enumerate(share.columns):
        fig.add_bar(x=share.index.astype(str), y=share[cat], name=str(cat),
                    marker_color=cat_color(str(cat), i),
                    hovertemplate=f"{cat} %{{y:.1f}}%<extra></extra>")
    fig.update_layout(barmode="stack")
    fig.update_yaxes(title="거래액 비중 (%)", range=[0, 100])
    return _base_layout(fig, height=380, title=title)
