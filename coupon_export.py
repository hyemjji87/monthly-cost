"""coupon_export.py — 주간보고 붙여넣기용 xlsx 생성

시트 2개
  [비용률분석]  1차 결과. 주간보고_YYMMDD.xlsx 의 같은 이름 시트 양식을 따른다.
  [일반제휴]    2차 월별 누적. 쿠폰 파트는 raw 에서 전량 산출, 실적 파트는 JSON 스냅샷이 있을 때만.

비율은 원본 보고서와 동일하게 '분수(0.0863)' 로 저장하고 셀 서식으로 % 표기한다.
"""
from __future__ import annotations

import io

import numpy as np
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

import coupon_core as cc

F_WON = "#,##0"
F_PCT = "0.00%"
F_PP = "+0.00%;-0.00%"

_HEAD_FILL = PatternFill("solid", fgColor="E8EAF6")
_TITLE_FONT = Font(bold=True, size=12)
_HEAD_FONT = Font(bold=True, size=10)
_TOTAL_FILL = PatternFill("solid", fgColor="FFF7E6")
_THIN = Side(style="thin", color="D0D5DD")
_BORDER = Border(left=_THIN, right=_THIN, top=_THIN, bottom=_THIN)


# ────────────────────────── 저수준 헬퍼 ──────────────────────────
def _title(ws, row, text):
    ws.cell(row=row, column=1, value=text).font = _TITLE_FONT
    return row + 1


def _table(ws, row, df, formats: dict, total_rows: tuple = ()):
    """DataFrame 을 헤더+본문으로 기록. formats = {컬럼명: 셀서식}."""
    for j, col in enumerate(df.columns, start=1):
        c = ws.cell(row=row, column=j, value=str(col))
        c.font, c.fill, c.border = _HEAD_FONT, _HEAD_FILL, _BORDER
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    row += 1

    for _, r in df.iterrows():
        is_total = str(r.iloc[0]) in total_rows
        for j, col in enumerate(df.columns, start=1):
            v = r[col]
            if isinstance(v, float) and np.isnan(v):
                v = None
            c = ws.cell(row=row, column=j, value=v)
            c.border = _BORDER
            if col in formats:
                c.number_format = formats[col]
            if is_total:
                c.font, c.fill = _HEAD_FONT, _TOTAL_FILL
        row += 1
    return row + 1


def _autosize(ws, widths: dict | None = None, default=14):
    widths = widths or {}
    for j in range(1, ws.max_column + 1):
        ws.column_dimensions[get_column_letter(j)].width = widths.get(j, default)


# ────────────────────────── 시트 1 : 비용률분석 ──────────────────────────
def _sheet_cost_analysis(wb, df, ym_cur, ym_base, cur_label, base_label, ins, max_day=None):
    ws = wb.create_sheet("비용률분석")
    r = 1
    r = _title(ws, r, f"비용률 변화 원인 분석 — {cur_label} vs {base_label} (제휴사별)")
    if max_day:
        ws.cell(row=r, column=1, value=f"※ 양쪽 모두 1~{max_day}일 동일 기간(MTD) 기준")
        r += 1
    r += 1

    # 1) 제휴사별
    dec = ins["dec_af"].copy()
    t = pd.DataFrame({
        "제휴사": dec[cc.COL_AF],
        f"{base_label} 거래액": dec["기준_거래액"],
        f"{base_label} 비용률": dec["기준_비용률"],
        f"{cur_label} 거래액": dec["당월_거래액"],
        f"{cur_label} 비용률": dec["당월_비용률"],
        "비용률 변화(pp)": dec["비용률변화pp"],
        f"{cur_label} 거래액 비중": dec["당월_비중"],
        "전체 비용률 기여(pp)": dec["기여pp"],
        "MIX효과": dec["MIX효과"], "요율효과": dec["요율효과"], "교차항": dec["교차항"],
        "구분": dec["구분"],
    }).sort_values("전체 비용률 기여(pp)")

    cur_t, base_t = ins["cur_tot"], ins["base_tot"]
    t.loc[len(t)] = ["전체 (TOTAL)", base_t["거래액"], base_t["비용률"], cur_t["거래액"], cur_t["비용률"],
                     cur_t["비용률"] - base_t["비용률"], 1.0,
                     ins["eff_af"]["전체변화pp"], ins["eff_af"]["MIX효과"],
                     ins["eff_af"]["요율효과"], ins["eff_af"]["교차항"], ""]

    fmt = {f"{base_label} 거래액": F_WON, f"{cur_label} 거래액": F_WON,
           f"{base_label} 비용률": F_PCT, f"{cur_label} 비용률": F_PCT,
           f"{cur_label} 거래액 비중": F_PCT,
           "비용률 변화(pp)": F_PP, "전체 비용률 기여(pp)": F_PP,
           "MIX효과": F_PP, "요율효과": F_PP, "교차항": F_PP}
    r = _table(ws, r, t, fmt, total_rows=("전체 (TOTAL)",))

    # 2) 권종별 MIX
    r = _title(ws, r, "■ 권종별 분석 (전 제휴사 합계) — 비용률 변화 = 권종 MIX 변화 + 요율 변화")
    d2 = ins["dec_ct"]
    t2 = pd.DataFrame({
        "권종": d2[cc.COL_TYPE],
        f"{base_label} 거래액": d2["기준_거래액"], f"{base_label} 비중": d2["기준_비중"],
        f"{base_label} 비용률": d2["기준_비용률"],
        f"{cur_label} 거래액": d2["당월_거래액"], f"{cur_label} 비중": d2["당월_비중"],
        f"{cur_label} 비용률": d2["당월_비용률"],
        "비중 변화(pp)": d2["비중변화pp"], "기여(pp)": d2["기여pp"],
        "MIX효과": d2["MIX효과"], "요율효과": d2["요율효과"],
    }).sort_values(f"{cur_label} 거래액", ascending=False)
    t2.loc[len(t2)] = ["전체", base_t["거래액"], 1.0, base_t["비용률"],
                       cur_t["거래액"], 1.0, cur_t["비용률"], 0.0,
                       ins["eff_ct"]["전체변화pp"], ins["eff_ct"]["MIX효과"], ins["eff_ct"]["요율효과"]]
    fmt2 = {k: F_WON for k in (f"{base_label} 거래액", f"{cur_label} 거래액")}
    fmt2 |= {k: F_PCT for k in (f"{base_label} 비중", f"{base_label} 비용률",
                                f"{cur_label} 비중", f"{cur_label} 비용률")}
    fmt2 |= {k: F_PP for k in ("비중 변화(pp)", "기여(pp)", "MIX효과", "요율효과")}
    r = _table(ws, r, t2, fmt2, total_rows=("전체",))

    # 3) 최대 기여 제휴사 드릴다운
    top_af = ins["dec_af"].reindex(ins["dec_af"]["기여pp"].abs().sort_values(ascending=False).index)
    if len(top_af):
        name = top_af.iloc[0][cc.COL_AF]
        share = top_af.iloc[0]["당월_비중"]
        r = _title(ws, r, f"■ {name} 권종별 (기여 최대 — {cur_label} 거래액의 {share:.1%})")
        cur_af = cc.slice_month(df, ym_cur, max_day)
        base_af = cc.slice_month(df, ym_base, max_day)
        d3 = cc.decompose(cur_af[cur_af[cc.COL_AF] == name], base_af[base_af[cc.COL_AF] == name], "권종")
        t3 = pd.DataFrame({
            "권종": d3["권종"],
            f"{base_label} 거래액": d3["기준_거래액"], f"{base_label} 비중": d3["기준_비중"],
            f"{base_label} 비용률": d3["기준_비용률"],
            f"{cur_label} 거래액": d3["당월_거래액"], f"{cur_label} 비중": d3["당월_비중"],
            f"{cur_label} 비용률": d3["당월_비용률"], "비중 변화(pp)": d3["비중변화pp"],
        }).sort_values(f"{cur_label} 거래액", ascending=False)
        fmt3 = {k: F_WON for k in (f"{base_label} 거래액", f"{cur_label} 거래액")}
        fmt3 |= {k: F_PCT for k in (f"{base_label} 비중", f"{base_label} 비용률",
                                    f"{cur_label} 비중", f"{cur_label} 비용률")}
        fmt3 |= {"비중 변화(pp)": F_PP}
        r = _table(ws, r, t3, fmt3)

    # 4) 일자별
    r = _title(ws, r, f"■ {ym_cur} 일자별 권종 비중 (RAW 집계, 거래액 기준)")
    daily, cats = ins["daily"], ins["cats"]
    t4 = pd.DataFrame({"일": daily["일"], "전체 거래액": daily["전체거래액"], "비용률": daily["비용률"]})
    for c in cats:
        t4[f"{c} 거래액"] = daily[c]
        t4[f"{c} 비중"] = daily[f"{c}_비중"]
    t4["취소집중일"] = np.where(daily["이상일"], "Y", "")
    fmt4 = {"전체 거래액": F_WON, "비용률": F_PCT}
    fmt4 |= {f"{c} 거래액": F_WON for c in cats} | {f"{c} 비중": F_PCT for c in cats}
    r = _table(ws, r, t4, fmt4)

    # 5) 구간 요약 + 해석
    cp = ins["cp"]
    if cp:
        last = int(daily["일"].max())
        rows = []
        for lo, hi, lab in ((1, cp["split_day"] - 1, f"1~{cp['split_day'] - 1}일"),
                            (cp["split_day"], last, f"{cp['split_day']}~{last}일")):
            seg = cc.segment_totals(df, ym_cur, lo, hi)
            row = {"구간": lab, "거래액": seg["거래액"].sum(),
                   "비용률": seg["비용"].sum() / seg["거래액"].sum() if seg["거래액"].sum() else np.nan}
            for c in cats:
                m = seg[seg[cc.COL_TYPE] == c]
                row[f"{c} 비중"] = float(m["비중"].iloc[0]) if len(m) else 0.0
            rows.append(row)
        t5 = pd.DataFrame(rows)
        fmt5 = {"거래액": F_WON, "비용률": F_PCT} | {f"{c} 비중": F_PCT for c in cats}
        r = _table(ws, r, t5, fmt5)

    r = _title(ws, r, "■ 해석 (자동 생성 — 수치는 확정, 원인은 가설)")
    for txt in [ins["txt_headline"], ins["txt_effect"], ins["txt_top_af"], ins["txt_mix"],
                ins["txt_cp"], *ins["txt_hypo"], ins["txt_anomaly"]]:
        if not txt:
            continue
        plain = (txt.replace("<b>", "").replace("</b>", "").replace("<br>", " ")
                    .replace("&nbsp;", " "))
        c = ws.cell(row=r, column=1, value=plain)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        r += 1

    _autosize(ws, {1: 22}, default=15)
    ws.freeze_panes = "B4"
    return ws


# ────────────────────────── 시트 2 : 일반제휴 (월별 누적) ──────────────────────────
def monthly_table(df, snaps: pd.DataFrame | None = None) -> pd.DataFrame:
    """월별 누적표. 행=지표, 열=연월. 쿠폰 파트는 raw 전량, 실적 파트는 스냅샷 있을 때만."""
    ms = cc.month_series(df).set_index(cc.COL_YM)
    yms = list(ms.index)

    seg = df.groupby([cc.COL_YM, "세그먼트"]).agg(거래액=(cc.COL_REV, "sum"),
                                                 비용=(cc.COL_COST, "sum")).reset_index()

    def _seg(name, col):
        s = seg[seg["세그먼트"] == name].set_index(cc.COL_YM)[col]
        return s.reindex(yms).fillna(0.0)

    rows: dict[tuple[str, str], pd.Series] = {
        ("쿠폰 거래액", "쿠폰 거래액"): ms["거래액"],
        ("쿠폰 거래액", "당년 신규"): _seg("당년신규", "거래액"),
        ("쿠폰 거래액", "기존"): _seg("기존", "거래액"),
        ("쿠폰 비용", "쿠폰 비용"): ms["비용"],
        ("쿠폰 비용", "당년 신규"): _seg("당년신규", "비용"),
        ("쿠폰 비용", "기존"): _seg("기존", "비용"),
        ("쿠폰 비용율", "쿠폰 비용율"): ms["비용률"],
        ("쿠폰 비용율", "당년 신규"): _seg("당년신규", "비용") / _seg("당년신규", "거래액").replace(0, np.nan),
        ("쿠폰 비용율", "기존"): _seg("기존", "비용") / _seg("기존", "거래액").replace(0, np.nan),
    }

    if snaps is not None and len(snaps):
        s = snaps.set_index("ym")
        av = s.reindex(yms)
        rows[("거래액 (제휴 전체)", "거래액")] = av["전체거래액"]
        # 전체거래액 세그 분해 — 신버전 JSON(rev_all_*)에만 존재. 없으면 열 전체 NaN.
        for nm in ("신규", "윈백", "기존"):
            col = f"전체_{nm}"
            if col in av.columns:
                rows[("거래액 (제휴 전체)", nm)] = av[col]
        rows[("당월 인증거래액", "당월인증거래액")] = av["당월인증거래액"]
        for nm in ("신규", "윈백", "기존"):
            rows[("당월 인증거래액", nm)] = av[f"인증_{nm}"]
        rows[("전체 비용률", "쿠폰비용 ÷ 제휴 전체거래액")] = ms["비용"] / av["전체거래액"].replace(0, np.nan)
        rows[("LF몰 대비", "제휴 거래액 비중")] = av["전체거래액"] / av["LF몰거래액"].replace(0, np.nan)
        rows[("참고", "스냅샷 경과일수")] = av["경과일수"]

    out = pd.DataFrame(
        {ym: {k: v.get(ym, np.nan) for k, v in rows.items()} for ym in yms}
    )
    out.index = pd.MultiIndex.from_tuples(rows.keys(), names=["구분", ""])
    return out


def _sheet_monthly(wb, df, snaps):
    ws = wb.create_sheet("일반제휴")
    tbl = monthly_table(df, snaps)
    yms = list(tbl.columns)

    r = _title(ws, 1, "□ 제휴 쿠폰 비용 및 비용률 (월별 누적)")
    ws.cell(row=r, column=1, value="* VAT 제외 / 순결제 (판매−취소). 쿠폰 파트는 raw 전량 산출.")
    r += 2

    ws.cell(row=r, column=1, value="구분").font = _HEAD_FONT
    ws.cell(row=r, column=1).fill = _HEAD_FILL
    ws.cell(row=r, column=2, value="").fill = _HEAD_FILL
    for j, ym in enumerate(yms, start=3):
        c = ws.cell(row=r, column=j, value=int(ym))
        c.font, c.fill, c.border = _HEAD_FONT, _HEAD_FILL, _BORDER
        c.alignment = Alignment(horizontal="center")
    head_row = r
    r += 1

    prev_group = None
    for (group, label), vals in tbl.iterrows():
        ws.cell(row=r, column=1, value=group if group != prev_group else "").font = _HEAD_FONT
        ws.cell(row=r, column=2, value=label)
        prev_group = group
        pct = "비용율" in group or "비용률" in group or "비중" in label
        for j, ym in enumerate(yms, start=3):
            v = vals[ym]
            c = ws.cell(row=r, column=j, value=None if pd.isna(v) else float(v))
            c.number_format = F_PCT if pct else F_WON
            c.border = _BORDER
        r += 1

    if snaps is None or not len(snaps):
        r += 1
        ws.cell(row=r, column=1,
                value="※ 실적 JSON 스냅샷이 없어 '거래액(제휴 전체)/당월 인증거래액/전체 비용률/LF몰 대비 비중' "
                      "행은 비어 있습니다. 앱의 [실적 스냅샷] 탭에서 dashboard_data_*.json 을 적립하세요.")
    elif "전체_신규" not in snaps.columns or snaps["전체_신규"].isna().all():
        r += 1
        ws.cell(row=r, column=1,
                value="※ '거래액(제휴 전체) > 신규/윈백/기존' 3행은 구버전 JSON(rev_all 세그 분해 없음)이라 비어 있습니다. "
                      "kimhyemin 앱 최신 버전으로 JSON을 다시 뽑으면 채워집니다.")

    _autosize(ws, {1: 18, 2: 22}, default=15)
    ws.freeze_panes = ws.cell(row=head_row + 1, column=3).coordinate
    return ws


# ────────────────────────── 엔트리 ──────────────────────────
def build_workbook(df, ym_cur, ym_base, cur_label, base_label, ins,
                   snaps: pd.DataFrame | None = None, max_day: int | None = None) -> bytes:
    wb = Workbook()
    wb.remove(wb.active)
    _sheet_cost_analysis(wb, df, ym_cur, ym_base, cur_label, base_label, ins, max_day)
    _sheet_monthly(wb, df, snaps)
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
