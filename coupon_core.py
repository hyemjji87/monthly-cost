"""coupon_core.py — 쿠폰 비용률 분석 코어 (Streamlit 비의존 계산 모듈)

용어
  거래액 = raw '거래액' 합 (원, VAT 제외/순결제)
  비용   = raw '쿠폰할인' 합
  비용률 = 비용 / 거래액
  권종   = 쿠폰종류(일반쿠폰/장바구니/플러스) + 할인내용(12%/3천/1만/2만…)
"""
from __future__ import annotations

import calendar

import numpy as np
import pandas as pd

RAW_SHEET = "쿠폰비용raw"
USE_COLS = "A:Q"

COL_YM = "결제_연월(YYYYMM)"
COL_DATE = "결제_일자(YYYYMMDD)"
COL_REV = "거래액"
COL_COST = "쿠폰할인"
COL_TYPE = "쿠폰종류"
COL_AF = "제휴사_2"
COL_DISC = "할인내용"
COL_NEW = "당년신규"
COL_GRADE = "회원등급"
COL_GRADE2 = "등급_2"
COL_AFSEG = "제휴사3"

_STR_COLS = (COL_TYPE, COL_AF, COL_DISC, COL_NEW, COL_GRADE, COL_GRADE2, COL_AFSEG)


# ────────────────────────────── 로드 ──────────────────────────────
def _read_sheet(src):
    """calamine(고속) 우선, 실패 시 openpyxl 폴백. 두 엔진 값 동일함 검증됨."""
    try:
        return pd.read_excel(src, sheet_name=RAW_SHEET, usecols=USE_COLS, engine="calamine")
    except Exception:
        # BytesIO 등은 앞선 시도로 커서가 이동했을 수 있어 되감는다
        try:
            src.seek(0)
        except (AttributeError, ValueError):
            pass
        return pd.read_excel(src, sheet_name=RAW_SHEET, usecols=USE_COLS, engine="openpyxl")


def load_raw(src) -> pd.DataFrame:
    """쿠폰거래액 엑셀의 '쿠폰비용raw' 시트를 정제해서 로드."""
    df = _read_sheet(src)
    df.columns = [str(c).strip() for c in df.columns]

    missing = [c for c in (COL_YM, COL_DATE, COL_REV, COL_COST, COL_TYPE, COL_AF) if c not in df.columns]
    if missing:
        raise ValueError(f"필수 컬럼 누락: {missing}")

    # 할인내용에 ' 12%' / '12% ' 처럼 앞뒤 공백이 섞여 있어 같은 권종이 둘로 갈라짐 → 정제
    for c in _STR_COLS:
        if c in df.columns:
            df[c] = df[c].astype(str).str.strip().replace({"nan": "", "<NA>": ""})

    df[COL_YM] = df[COL_YM].astype(int)
    df[COL_DATE] = df[COL_DATE].astype(int)
    df[COL_REV] = pd.to_numeric(df[COL_REV], errors="coerce").fillna(0)
    df[COL_COST] = pd.to_numeric(df[COL_COST], errors="coerce").fillna(0)

    df["일"] = df[COL_DATE] % 100
    df["일자"] = pd.to_datetime(df[COL_DATE].astype(str), format="%Y%m%d")
    df["권종"] = (df[COL_TYPE] + " " + df[COL_DISC]).str.strip()
    df["세그먼트"] = np.where(df[COL_NEW].eq("Y"), "당년신규", "기존")
    return df


# ────────────────────────────── 기간 헬퍼 ──────────────────────────────
def days_in_month(ym: int) -> int:
    return calendar.monthrange(ym // 100, ym % 100)[1]


def prev_month(ym: int) -> int:
    y, m = ym // 100, ym % 100
    return (y - 1) * 100 + 12 if m == 1 else ym - 1


def prev_year_month(ym: int) -> int:
    return ym - 100


def month_last_day(df: pd.DataFrame, ym: int) -> int:
    s = df.loc[df[COL_YM] == ym, "일"]
    return int(s.max()) if len(s) else 0


def slice_month(df: pd.DataFrame, ym: int, max_day: int | None = None) -> pd.DataFrame:
    out = df[df[COL_YM] == ym]
    if max_day is not None:
        out = out[out["일"] <= max_day]
    return out


def available_months(df: pd.DataFrame) -> list[int]:
    return sorted(df[COL_YM].unique().tolist())


# ────────────────────────────── 집계 ──────────────────────────────
def totals(df: pd.DataFrame) -> dict:
    rev = float(df[COL_REV].sum())
    cost = float(df[COL_COST].sum())
    return {"거래액": rev, "비용": cost, "비용률": (cost / rev) if rev else np.nan}


def agg_by(df: pd.DataFrame, key: str | list[str]) -> pd.DataFrame:
    keys = [key] if isinstance(key, str) else list(key)
    g = df.groupby(keys, dropna=False).agg(거래액=(COL_REV, "sum"), 비용=(COL_COST, "sum")).reset_index()
    g["비용률"] = np.where(g["거래액"] != 0, g["비용"] / g["거래액"], np.nan)
    return g.sort_values("거래액", ascending=False, ignore_index=True)


def month_series(df: pd.DataFrame) -> pd.DataFrame:
    """월별 거래액/비용/비용률 + 해당 월 최종일/경과일수."""
    g = df.groupby(COL_YM).agg(
        거래액=(COL_REV, "sum"), 비용=(COL_COST, "sum"), 최종일=("일", "max")
    ).reset_index()
    g["비용률"] = np.where(g["거래액"] != 0, g["비용"] / g["거래액"], np.nan)
    g["월일수"] = g[COL_YM].map(days_in_month)
    g["완결"] = g["최종일"] >= g["월일수"]
    return g


def project_full_month(value: float, elapsed_days: int, ym: int) -> float:
    """예상마감 = MTD × (월일수 ÷ 경과일수). 주간보고에서 쓰는 단순 일할 환산과 동일."""
    if not elapsed_days:
        return np.nan
    return value * days_in_month(ym) / elapsed_days


# ────────────────────────────── 변화 분해 ──────────────────────────────
def decompose(df_cur: pd.DataFrame, df_base: pd.DataFrame, key: str) -> pd.DataFrame:
    """비용률 변화를 key(제휴사/권종/…)별로 분해.

    기여pp = w_c·r_c − w_b·r_b   (= 비용_c/총거래액_c − 비용_b/총거래액_b)
      · MIX효과  = (w_c − w_b)·r_b      비중이 바뀌어서 생긴 변화
      · 요율효과 = w_b·(r_c − r_b)      해당 항목 자체 비용률이 바뀌어서 생긴 변화
      · 교차항   = (w_c − w_b)·(r_c − r_b)
    세 항의 합 = 기여pp, 기여pp의 합 = 전체 비용률 변화 (항등식이라 오차 없음).
    신규 진입/완전 종료 건은 분해가 무의미해서 전액 MIX효과로 귀속.
    """
    c = agg_by(df_cur, key).set_index(key)
    b = agg_by(df_base, key).set_index(key)
    idx = c.index.union(b.index)

    rev_c = c["거래액"].reindex(idx).fillna(0.0)
    rev_b = b["거래액"].reindex(idx).fillna(0.0)
    cost_c = c["비용"].reindex(idx).fillna(0.0)
    cost_b = b["비용"].reindex(idx).fillna(0.0)

    R_c = float(rev_c.sum())
    R_b = float(rev_b.sum())

    w_c = rev_c / R_c if R_c else rev_c * 0
    w_b = rev_b / R_b if R_b else rev_b * 0
    r_c = np.where(rev_c != 0, cost_c / rev_c.replace(0, np.nan), 0.0)
    r_b = np.where(rev_b != 0, cost_b / rev_b.replace(0, np.nan), 0.0)
    r_c = pd.Series(np.nan_to_num(r_c), index=idx)
    r_b = pd.Series(np.nan_to_num(r_b), index=idx)

    contrib = (cost_c / R_c if R_c else 0.0) - (cost_b / R_b if R_b else 0.0)
    dw, dr = w_c - w_b, r_c - r_b
    mix, rate, cross = dw * r_b, w_b * dr, dw * dr

    entered = (rev_b == 0) & (rev_c != 0)
    exited = (rev_c == 0) & (rev_b != 0)
    special = entered | exited
    mix = mix.where(~special, contrib)
    rate = rate.where(~special, 0.0)
    cross = cross.where(~special, 0.0)

    out = pd.DataFrame({
        "기준_거래액": rev_b, "기준_비용": cost_b, "기준_비중": w_b, "기준_비용률": r_b.where(rev_b != 0),
        "당월_거래액": rev_c, "당월_비용": cost_c, "당월_비중": w_c, "당월_비용률": r_c.where(rev_c != 0),
    })
    out["비중변화pp"] = out["당월_비중"] - out["기준_비중"]
    out["비용률변화pp"] = out["당월_비용률"] - out["기준_비용률"]
    out["기여pp"] = contrib
    out["MIX효과"] = mix
    out["요율효과"] = rate
    out["교차항"] = cross
    out["구분"] = np.select([entered, exited], ["신규", "종료"], default="유지")
    return out.sort_values("기여pp").reset_index().rename(columns={"index": key})


def effect_summary(dec: pd.DataFrame) -> dict:
    return {
        "전체변화pp": float(dec["기여pp"].sum()),
        "MIX효과": float(dec["MIX효과"].sum()),
        "요율효과": float(dec["요율효과"].sum()),
        "교차항": float(dec["교차항"].sum()),
    }


# ────────────────────────────── 일자별 ──────────────────────────────
def daily_frame(df: pd.DataFrame, ym: int, level: str = COL_TYPE,
                max_day: int | None = None) -> pd.DataFrame:
    """일자별 권종 거래액/비중 + 취소집중일 플래그.

    거래액은 순결제(판매−취소)라 취소가 몰린 날은 음수가 나온다.
    그런 날의 '비중'은 −355% 같은 값이 되어 차트를 망가뜨리므로 이상일로 분리한다.
    """
    d = slice_month(df, ym, max_day)
    piv = d.pivot_table(index="일", columns=level, values=COL_REV, aggfunc="sum", fill_value=0.0)
    cost = d.groupby("일")[COL_COST].sum()

    out = piv.copy()
    out["전체거래액"] = piv.sum(axis=1)
    out["비용"] = cost.reindex(out.index).fillna(0.0)
    out["비용률"] = np.where(out["전체거래액"] != 0, out["비용"] / out["전체거래액"], np.nan)

    cats = list(piv.columns)
    out["이상일"] = (out["전체거래액"] <= 0) | (piv < 0).any(axis=1)
    for cat in cats:
        share = np.where(out["전체거래액"] > 0, piv[cat] / out["전체거래액"], np.nan)
        out[f"{cat}_비중"] = np.where(out["이상일"], np.nan, share)
    return out.reset_index()


def mix_categories(daily: pd.DataFrame) -> list[str]:
    """daily_frame 결과에서 권종 목록 복원."""
    return [c[:-3] for c in daily.columns if isinstance(c, str) and c.endswith("_비중")]


def find_changepoint(days, values, min_seg: int = 3) -> dict | None:
    """단일 변화점 탐지 — 구간 평균 차이를 CUSUM류 통계량으로 최대화.

    scipy 없이 계산. NaN(취소집중일)은 제외하고, 반환하는 split_day 는
    '후반 구간이 시작되는 일자'.
    """
    d = np.asarray(days)
    v = np.asarray(values, dtype=float)
    ok = ~np.isnan(v)
    if ok.sum() < 2 * min_seg:
        return None
    vv, dd = v[ok], d[ok]

    n = len(vv)
    best = None
    for t in range(min_seg, n - min_seg + 1):
        a, b = vv[:t], vv[t:]
        stat = abs(a.mean() - b.mean()) * np.sqrt(len(a) * len(b) / n)
        if best is None or stat > best["stat"]:
            best = {
                "stat": float(stat), "split_day": int(dd[t]),
                "before": float(a.mean()), "after": float(b.mean()),
                "n_before": int(len(a)), "n_after": int(len(b)),
            }
    if best:
        best["diff"] = best["after"] - best["before"]
    return best


def segment_totals(df: pd.DataFrame, ym: int, day_from: int, day_to: int, level: str = COL_TYPE) -> pd.DataFrame:
    d = slice_month(df, ym)
    d = d[(d["일"] >= day_from) & (d["일"] <= day_to)]
    g = agg_by(d, level)
    tot = g["거래액"].sum()
    g["비중"] = g["거래액"] / tot if tot else np.nan
    return g
