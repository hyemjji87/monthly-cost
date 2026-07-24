"""insights.py — 비용률 변화 자동 해석 문장 생성

수치는 확정적으로, 원인은 '가설'로만 쓴다. 데이터가 말해주는 것(무엇이 얼마나 바뀌었나)과
말해주지 않는 것(왜 바뀌었나)을 문장에서 구분한다.
"""
from __future__ import annotations

import numpy as np

import coupon_core as cc


def _pct(v, d=2):
    return "-" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v * 100:.{d}f}%"


def _pp(v, d=2):
    return "-" if v is None or (isinstance(v, float) and np.isnan(v)) else f"{v * 100:+.{d}f}%p"


def _b(s):
    return f"<b>{s}</b>"


def headline(cur: dict, base: dict, cur_label: str, base_label: str) -> str:
    d = cur["비용률"] - base["비용률"]
    direction = "상승" if d > 0 else "하락"
    return (f"{base_label} 비용률 {_b(_pct(base['비용률']))} → {cur_label} {_b(_pct(cur['비용률']))} "
            f"({_b(_pp(d))} {direction}). "
            f"거래액 {base['거래액']:,.0f}원 → {cur['거래액']:,.0f}원, "
            f"비용 {base['비용']:,.0f}원 → {cur['비용']:,.0f}원.")


def effect_sentence(summary: dict) -> str:
    """MIX효과 / 요율효과 중 무엇이 변화를 지배했는지."""
    total = summary["전체변화pp"]
    mix, rate, cross = summary["MIX효과"], summary["요율효과"], summary["교차항"]
    denom = abs(mix) + abs(rate) + abs(cross)
    if denom == 0:
        return "변화 없음."

    share = {"MIX효과": abs(mix) / denom, "요율효과": abs(rate) / denom, "교차항": abs(cross) / denom}
    top = max(share, key=share.get)

    detail = (f"MIX효과 {_pp(mix)} · 요율효과 {_pp(rate)} · 교차항 {_pp(cross)} "
              f"(합 {_pp(total)} = 실제 변화)")
    if top == "MIX효과":
        why = ("권종별 요율은 거의 그대로인데 " + _b("어떤 권종이 얼마나 쓰였는지(MIX)가 바뀌어서") +
               " 생긴 변화입니다. 스킴 변경이 아니라 사용 패턴 변화로 봐야 합니다.")
    elif top == "요율효과":
        why = ("권종 구성은 비슷한데 " + _b("권종 자체의 비용률이 바뀌어서") +
               " 생긴 변화입니다. 할인 스킴 변경·특정 제휴사 조건 변경 여부를 확인해야 합니다.")
    else:
        why = ("MIX와 요율이 " + _b("같은 방향으로 동시에") + " 움직여 교차항이 커졌습니다. "
               "구성 변화와 요율 변화가 함께 일어난 구간입니다.")
    return f"{detail}<br>→ 변화의 {share[top]:.0%}가 {_b(top)}에서 나왔습니다. {why}"


def top_contributors(dec, key: str, n: int = 3) -> str:
    total = dec["기여pp"].sum()
    if total == 0:
        return ""
    same = dec[np.sign(dec["기여pp"]) == np.sign(total)]
    top = same.reindex(same["기여pp"].abs().sort_values(ascending=False).index).head(n)
    if top.empty:
        return ""

    parts = []
    for _, r in top.iterrows():
        seg = ""
        if r["구분"] == "신규":
            seg = " (신규 진입)"
        elif r["구분"] == "종료":
            seg = " (거래 종료)"
        parts.append(f"{_b(r[key])} {_pp(r['기여pp'], 3)}{seg}")

    covered = top["기여pp"].sum() / total
    word = "상승" if total > 0 else "하락"
    head = (f"{word} 기여 상위 {len(top)}개의 합이 순변화의 {_b(f'{covered:.0%}')}입니다 "
            f"(반대 방향 기여가 일부 상쇄)"
            if covered > 1.0 else
            f"{word}분의 {_b(f'{covered:.0%}')}를 상위 {len(top)}개가 설명합니다")
    return head + " — " + ", ".join(parts) + "."


def mix_shift(dec, key: str, n: int = 2, mix_dominant: bool = True) -> str:
    """비중이 가장 크게 움직인 항목 + 고비용/저비용 이동인지 판정."""
    d = dec.dropna(subset=["비중변화pp"])
    if d.empty:
        return ""
    # 항목 수가 적으면 nlargest/nsmallest 가 겹치므로 부호로 먼저 가른다
    up = d[d["비중변화pp"] > 0].nlargest(n, "비중변화pp")
    dn = d[d["비중변화pp"] < 0].nsmallest(n, "비중변화pp")

    def _fmt(rows):
        if rows.empty:
            return "없음"
        return ", ".join(
            f"{_b(r[key])} {_pct(r['기준_비중'], 1)}→{_pct(r['당월_비중'], 1)} ({_pp(r['비중변화pp'], 1)}, "
            f"비용률 {_pct(r['당월_비용률'], 1)})" for _, r in rows.iterrows())

    msg = f"비중 확대: {_fmt(up)}<br>비중 축소: {_fmt(dn)}"

    # 고비용 권종에서 저비용 권종으로 이동했는지
    # (단, 변화의 크기를 실제로 좌우한 게 MIX일 때만 'MIX 패턴'이라고 결론짓는다)
    base_rate = dec["기준_비용률"].where(dec["기준_거래액"] > 0)
    avg = (dec["기준_비용"].sum() / dec["기준_거래액"].sum()) if dec["기준_거래액"].sum() else np.nan
    if not mix_dominant:
        return msg + ("<br>→ 비중은 위처럼 움직였지만 변화 크기를 좌우한 건 "
                      + _b("요율효과") + "입니다. MIX 이동은 부차적입니다.")
    if not np.isnan(avg):
        hi_dn = dn[(dn[key].map(dict(zip(dec[key], base_rate))) > avg)]
        lo_up = up[(up[key].map(dict(zip(dec[key], base_rate))) < avg)]
        if len(hi_dn) and len(lo_up):
            msg += (f"<br>→ 평균({_pct(avg, 1)})보다 {_b('비용률이 높은 권종의 비중이 줄고')}, "
                    f"{_b('낮은 권종으로 옮겨간')} 전형적인 MIX 개선 패턴입니다.")
        elif len(up) and (up[key].map(dict(zip(dec[key], base_rate))) > avg).all():
            msg += (f"<br>→ 평균({_pct(avg, 1)})보다 {_b('비용률이 높은 권종의 비중이 늘어')} "
                    f"전체 비용률을 밀어올렸습니다.")
    return msg


def changepoint_sentence(cp: dict | None, daily, focus_cat: str, ym: int) -> str:
    if not cp:
        return "구간을 나눌 만한 뚜렷한 변화점이 없습니다. 월 내내 비슷한 패턴입니다."
    day = cp["split_day"]
    last = int(daily["일"].max())
    skipped = int(daily["이상일"].sum())
    note = f" ※ 취소집중일 {skipped}일은 평균에서 제외" if skipped else ""
    return (f"{_b(f'{ym % 100}월 {day}일')}을 기점으로 {_b(focus_cat)} 비중이 "
            f"{_b(_pct(cp['before'], 1))}(1~{day - 1}일 중 {cp['n_before']}일 평균) → "
            f"{_b(_pct(cp['after'], 1))}({day}~{last}일 중 {cp['n_after']}일 평균), "
            f"{_b(_pp(cp['diff'], 1))} 변했습니다.{note}")


def changepoint_hypotheses(cp: dict | None, seg_before, seg_after, focus_cat: str) -> list[str]:
    """변화점 전/후 권종 구성으로 가설 후보를 만든다. 단정하지 않는다."""
    if not cp:
        return []
    out = []
    drop = cp["diff"] < 0
    b = dict(zip(seg_before[cc.COL_TYPE], seg_before["비중"]))
    a = dict(zip(seg_after[cc.COL_TYPE], seg_after["비중"]))
    moved = sorted(((k, a.get(k, 0) - b.get(k, 0)) for k in set(b) | set(a)),
                   key=lambda x: -x[1])

    if drop:
        gain = [f"{k} {_pp(v, 1)}" for k, v in moved if v > 0.02]
        where = f"다른 권종({', '.join(gain)})" if gain else "다른 권종"
        out.append(f"{_b(focus_cat)} 사용이 줄고 {where}으로 이동했습니다. 해당 기간 "
                   + _b("전사 프로모션 쿠폰이 제휴쿠폰을 대체") + "했을 가능성 — 행사 일정 대조가 필요합니다.")
        out.append(f"또는 {_b(focus_cat)} 발급 자체가 중단/축소된 구간일 수 있습니다. "
                   "쿠폰 발급 이력 확인 권장.")
    else:
        out.append(f"{_b(focus_cat)} 비중이 오히려 올라갔습니다. 해당 구간에 "
                   + _b("제휴사 전용 행사 또는 고할인 권종 집중 발급") + "이 있었는지 확인이 필요합니다.")
    return out


def anomaly_note(daily) -> str:
    bad = daily[daily["이상일"]]
    if bad.empty:
        return ""
    days = ", ".join(f"{int(d)}일" for d in bad["일"])
    return (f"{_b('취소집중일')} {len(bad)}일 감지 ({days}) — 거래액이 순결제(판매−취소) 기준이라 "
            f"취소가 몰린 날은 음수가 나옵니다. 이 날들은 비중 계산과 변화점 탐지에서 제외했습니다.")


def build_all(df, ym_cur: int, ym_base: int, cur_label: str, base_label: str,
              max_day: int | None = None) -> dict:
    """1차 인사이트 전체 묶음."""
    cur = cc.slice_month(df, ym_cur, max_day)
    base = cc.slice_month(df, ym_base, max_day)

    dec_af = cc.decompose(cur, base, cc.COL_AF)
    dec_ct = cc.decompose(cur, base, cc.COL_TYPE)
    dec_kd = cc.decompose(cur, base, "권종")
    eff_ct = cc.effect_summary(dec_ct)
    mix_dom = abs(eff_ct["MIX효과"]) >= abs(eff_ct["요율효과"])

    daily = cc.daily_frame(df, ym_cur, max_day=max_day)
    cats = cc.mix_categories(daily)
    focus = max(cats, key=lambda c: cur.loc[cur[cc.COL_TYPE] == c, cc.COL_REV].sum()) if cats else ""
    cp = cc.find_changepoint(daily["일"].to_numpy(), daily[f"{focus}_비중"].to_numpy()) if focus else None

    seg_b = seg_a = None
    if cp:
        seg_b = cc.segment_totals(df, ym_cur, 1, cp["split_day"] - 1)
        seg_a = cc.segment_totals(df, ym_cur, cp["split_day"], int(daily["일"].max()))

    return {
        "cur_tot": cc.totals(cur), "base_tot": cc.totals(base),
        "dec_af": dec_af, "dec_ct": dec_ct, "dec_kd": dec_kd,
        "eff_af": cc.effect_summary(dec_af), "eff_ct": eff_ct,
        "daily": daily, "cats": cats, "focus": focus, "cp": cp,
        "seg_before": seg_b, "seg_after": seg_a,
        "txt_headline": headline(cc.totals(cur), cc.totals(base), cur_label, base_label),
        "txt_effect": effect_sentence(eff_ct),
        "txt_top_af": top_contributors(dec_af, cc.COL_AF),
        "txt_mix": mix_shift(dec_ct, cc.COL_TYPE, mix_dominant=mix_dom),
        "txt_cp": changepoint_sentence(cp, daily, focus, ym_cur),
        "txt_hypo": changepoint_hypotheses(cp, seg_b, seg_a, focus) if cp else [],
        "txt_anomaly": anomaly_note(daily),
    }
