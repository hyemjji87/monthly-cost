"""app.py — LF 제휴 쿠폰 비용률 대시보드 (로컬 실행)

    streamlit run app.py

입력
  · 쿠폰거래액(YYYYMMDD등급포함).xlsx  → '쿠폰비용raw' 시트 (필수)
  · dashboard_data_YYYYMMDD.json       → 실적 스냅샷 (선택, 2차 월별 누적용)
"""
from __future__ import annotations

import json

import numpy as np
import pandas as pd
import streamlit as st

import coupon_core as cc
import coupon_export as ce
import insights as ins_mod
import snapshot_store as snap
import ui

st.set_page_config(page_title="제휴 쿠폰 비용률", page_icon="🎫", layout="wide")
ui.inject_css()


@st.cache_data(show_spinner="쿠폰 raw 읽는 중… (원본 파일은 100MB가 넘어 30초 이상 걸릴 수 있습니다)")
def _load(data: bytes, _name: str) -> pd.DataFrame:
    import io as _io
    return cc.load_raw(_io.BytesIO(data))


def ym_label(ym: int) -> str:
    return f"{ym // 100}년 {ym % 100}월"


import os


def _secret(key: str):
    try:
        return st.secrets.get(key)
    except Exception:
        return None


# 로컬 실행이라 매번 드래그하지 않도록, 기본 쿠폰 폴더에서 바로 고를 수 있게 함.
# 클라우드(Streamlit Cloud)엔 이 폴더가 없으므로 자동으로 업로드 모드가 기본이 된다.
# 경로는 env(COUPON_DIR)/secrets(coupon_dir)로 덮어쓸 수 있다.
DEFAULT_COUPON_DIR = (
    os.environ.get("COUPON_DIR")
    or _secret("coupon_dir")
    or r"C:\Users\USER\Desktop\진행업무\01.제휴\02.실적\02.쿠폰거래액"
)
LOCAL_DIR_EXISTS = os.path.isdir(DEFAULT_COUPON_DIR)


@st.cache_data(show_spinner="쿠폰 raw 읽는 중… (원본 파일은 100MB가 넘어 30초 이상 걸릴 수 있습니다)")
def _load_path(path: str, _mtime: float) -> pd.DataFrame:
    return cc.load_raw(path)


def _list_coupon_files(folder: str) -> list:
    import os
    if not os.path.isdir(folder):
        return []
    fs = [os.path.join(folder, f) for f in os.listdir(folder)
          if f.lower().endswith(".xlsx") and not f.startswith("~$")]
    return sorted(fs, key=lambda p: os.path.getmtime(p), reverse=True)  # 최신 수정순


# ══════════════════════════ 사이드바 ══════════════════════════
st.sidebar.markdown("### 📂 데이터")
# 로컬 폴더가 있을 때만 '폴더 선택'을 기본으로. 클라우드(폴더 없음)에선 업로드가 기본.
_modes = ["로컬 폴더에서 선택", "파일 업로드"] if LOCAL_DIR_EXISTS else ["파일 업로드"]
src_mode = st.sidebar.radio("불러오기", _modes, key="srcmode") if len(_modes) > 1 else _modes[0]

df = None
load_err = None
if src_mode == "파일 업로드":
    up = st.sidebar.file_uploader("쿠폰거래액 엑셀", type=["xlsx"], key="coupon")
    if up is not None:
        try:
            df = _load(up.getvalue(), up.name)
        except Exception as e:
            load_err = str(e)
else:
    import os
    folder = st.sidebar.text_input("쿠폰 폴더 경로", value=DEFAULT_COUPON_DIR, key="cdir")
    files = _list_coupon_files(folder)
    if not files:
        st.sidebar.warning("폴더에서 .xlsx 를 찾지 못했습니다. 경로를 확인하거나 '파일 업로드'를 쓰세요.")
    else:
        label = st.sidebar.selectbox("파일 (최신 수정순)", files,
                                     format_func=lambda p: os.path.basename(p), key="cfile")
        if st.sidebar.button("📥 불러오기", type="primary", width="stretch", key="loadbtn") \
                or st.session_state.get("_loaded_path") == label:
            st.session_state["_loaded_path"] = label
            try:
                df = _load_path(label, os.path.getmtime(label))
            except Exception as e:
                load_err = str(e)

if load_err:
    st.error(f"파일을 읽지 못했습니다: {load_err}\n\n"
             "※ 대상 파일이 Excel에서 열려 있으면 읽지 못합니다(BadZipFile). 닫고 다시 시도하세요.")
    st.stop()

if df is None:
    st.title("🎫 제휴 쿠폰 비용률 대시보드")
    st.info("왼쪽에서 **쿠폰거래액 엑셀**을 고르거나 올려주세요. `쿠폰비용raw` 시트를 읽습니다.")
    st.markdown("""
**1차 · 비용률 원인분석** — 분석월 비용률이 왜 오르내렸는지 제휴사·권종·일자로 분해합니다.
변화를 `MIX효과`(권종 구성 변화) / `요율효과`(권종 자체 비용률 변화) / `교차항` 으로 나눠,
세 항의 합이 실제 변화와 정확히 일치하도록 계산합니다.

**2차 · 월별 누적** — 주간보고 [일반제휴] 시트 형태의 월별 시계열과 차트.
쿠폰 파트는 올린 raw 하나로 전 기간이 나오고, 제휴 전체거래액·당월인증거래액은
[실적 스냅샷] 탭에 `dashboard_data_*.json` 을 적립하면 채워집니다.

두 시트 모두 **엑셀로 내려받아** 주간보고에 시트째 붙일 수 있습니다.
    """)
    st.stop()

months = cc.available_months(df)
if not months:
    st.error("데이터가 비어 있습니다.")
    st.stop()

st.sidebar.markdown("### 📅 분석 기준")
ym_cur = st.sidebar.selectbox("분석월", months, index=len(months) - 1, format_func=ym_label)

last_day = cc.month_last_day(df, ym_cur)
dim = cc.days_in_month(ym_cur)
partial = last_day < dim

base_opts = {}
if cc.prev_month(ym_cur) in months:
    base_opts["전월"] = cc.prev_month(ym_cur)
if cc.prev_year_month(ym_cur) in months:
    base_opts["전년동월"] = cc.prev_year_month(ym_cur)
if not base_opts:
    st.sidebar.warning("비교 가능한 기준월이 없습니다.")
    st.stop()

base_name = st.sidebar.radio("비교 기준", list(base_opts), horizontal=True)
ym_base = base_opts[base_name]

mtd = st.sidebar.checkbox(
    f"동일 기간(MTD) 정렬 — 양쪽 1~{last_day}일", value=partial,
    help="분석월이 미완월이면 기준월도 같은 일수까지만 잘라서 비교합니다. 끄면 기준월 전체와 비교합니다.")
max_day = last_day if mtd else None

st.sidebar.markdown("### 🔍 필터")
af_all = sorted(df[cc.COL_AF].dropna().unique().tolist())
af_sel = st.sidebar.multiselect("제휴사 (비우면 전체)", af_all, default=[])
if af_sel:
    df = df[df[cc.COL_AF].isin(af_sel)]

if partial:
    st.sidebar.info(f"⚠️ {ym_label(ym_cur)}은 **{last_day}일까지**의 미완월입니다 (총 {dim}일).")

snaps = snap.load_all()

ins = ins_mod.build_all(df, ym_cur, ym_base, ym_label(ym_cur), ym_label(ym_base), max_day)
cur_t, base_t = ins["cur_tot"], ins["base_tot"]

st.title("🎫 제휴 쿠폰 비용률 대시보드")
period = f"{ym_label(ym_cur)} vs {ym_label(ym_base)}" + (f" · 1~{last_day}일 동일기간" if mtd else "")
st.caption(f"{period}　|　raw {len(df):,}행　|　표기: 상승 ▼ / 하락 △")

tab1, tab2, tab3, tab4 = st.tabs(
    ["1️⃣ 비용률 원인분석", "2️⃣ 월별 누적", "📥 실적 스냅샷", "🩺 데이터 점검"])

# ══════════════════════════ 1차 ══════════════════════════
with tab1:
    d_rate = cur_t["비용률"] - base_t["비용률"]
    proj_rev = cc.project_full_month(cur_t["거래액"], last_day, ym_cur) if partial else None
    proj_cost = cc.project_full_month(cur_t["비용"], last_day, ym_cur) if partial else None

    ui.kpi_row([
        ui.kpi_card("쿠폰 비용률", ui.fmt_pct(cur_t["비용률"]),
                    ui.delta_html(d_rate, good_when_up=False) +
                    f' <span style="color:#94a3b8">({base_name} {ui.fmt_pct(base_t["비용률"])})</span>'),
        ui.kpi_card("쿠폰 거래액", ui.fmt_won(cur_t["거래액"]),
                    ui.yoy_html(cur_t["거래액"] / base_t["거래액"] - 1 if base_t["거래액"] else np.nan)),
        ui.kpi_card("쿠폰 비용", ui.fmt_won(cur_t["비용"]),
                    ui.yoy_html(cur_t["비용"] / base_t["비용"] - 1 if base_t["비용"] else np.nan,
                                good_when_up=False)),
        ui.kpi_card("예상마감 거래액" if partial else "월 진행률",
                    ui.fmt_won(proj_rev) if partial else f"{last_day}/{dim}일 (마감)",
                    f"비용 {ui.fmt_won(proj_cost)} · MTD×{dim}/{last_day}" if partial else "완결월"),
    ])

    ui.insight(ins["txt_headline"])
    if ins["txt_anomaly"]:
        ui.insight(ins["txt_anomaly"])

    ui.section("① 변화 요인 분해 — MIX효과 vs 요율효과",
               "기여 = 비중ᴹ×비용률ᴹ − 비중ᴮ×비용률ᴮ. MIX/요율/교차 세 항의 합은 실제 변화와 항등식으로 일치합니다.")
    c1, c2 = st.columns([1, 1])
    with c1:
        st.plotly_chart(ui.chart_effects(ins["eff_ct"], "권종 기준 효과 분해"), width="stretch")
    with c2:
        ui.insight(ins["txt_effect"])
        ui.insight(ins["txt_mix"])

    ui.section("② 제휴사별 기여도", "오른쪽(빨강)이 비용률을 올린 쪽, 왼쪽(초록)이 내린 쪽입니다.")
    st.plotly_chart(ui.chart_contribution(ins["dec_af"], cc.COL_AF), width="stretch")
    if ins["txt_top_af"]:
        ui.insight(ins["txt_top_af"])

    show = ins["dec_af"].copy()
    show = show[[cc.COL_AF, "기준_거래액", "기준_비용률", "당월_거래액", "당월_비용률",
                 "비용률변화pp", "당월_비중", "기여pp", "MIX효과", "요율효과", "구분"]]
    st.dataframe(
        show.style.format({
            "기준_거래액": "{:,.0f}", "당월_거래액": "{:,.0f}",
            "기준_비용률": "{:.2%}", "당월_비용률": "{:.2%}", "당월_비중": "{:.2%}",
            "비용률변화pp": "{:+.2%}", "기여pp": "{:+.3%}",
            "MIX효과": "{:+.3%}", "요율효과": "{:+.3%}"}, na_rep="-"),
        width="stretch", hide_index=True)

    ui.section("③ 권종 MIX 변화")
    st.plotly_chart(ui.chart_mix_bar(ins["dec_ct"], cc.COL_TYPE,
                                     ym_label(ym_base), ym_label(ym_cur)), width="stretch")
    with st.expander("권종 상세 (쿠폰종류 × 할인내용)"):
        d = ins["dec_kd"][["권종", "기준_거래액", "기준_비중", "기준_비용률",
                           "당월_거래액", "당월_비중", "당월_비용률", "비중변화pp", "기여pp"]]
        st.dataframe(
            d.sort_values("당월_거래액", ascending=False).style.format({
                "기준_거래액": "{:,.0f}", "당월_거래액": "{:,.0f}",
                "기준_비중": "{:.2%}", "당월_비중": "{:.2%}",
                "기준_비용률": "{:.2%}", "당월_비용률": "{:.2%}",
                "비중변화pp": "{:+.2%}", "기여pp": "{:+.3%}"}, na_rep="-"),
            width="stretch", hide_index=True)

    top_af = ins["dec_af"].reindex(ins["dec_af"]["기여pp"].abs().sort_values(ascending=False).index)
    if len(top_af):
        nm = top_af.iloc[0][cc.COL_AF]
        ui.section(f"④ 최대 기여 제휴사 드릴다운 — {nm}",
                   f"{ym_label(ym_cur)} 거래액의 {top_af.iloc[0]['당월_비중']:.1%}, "
                   f"전체 변화의 {top_af.iloc[0]['기여pp'] / ins['eff_af']['전체변화pp']:.0%} 기여")
        cur_a = cc.slice_month(df, ym_cur, max_day)
        base_a = cc.slice_month(df, ym_base, max_day)
        d3 = cc.decompose(cur_a[cur_a[cc.COL_AF] == nm], base_a[base_a[cc.COL_AF] == nm], "권종")
        st.plotly_chart(ui.chart_mix_bar(d3, "권종", ym_label(ym_base), ym_label(ym_cur)),
                        width="stretch")

    ui.section("⑤ 일자별 흐름과 변화점",
               "거래액이 순결제(판매−취소)라 취소가 몰린 날은 음수가 됩니다. 그런 날은 비중 산출에서 제외했습니다.")
    st.plotly_chart(ui.chart_daily_mix(ins["daily"], ins["cats"], ins["cp"],
                                       f"{ym_label(ym_cur)} 일자별 권종 비중"), width="stretch")
    st.plotly_chart(ui.chart_daily_rate(ins["daily"], f"{ym_label(ym_cur)} 일자별 비용률·거래액"),
                    width="stretch")
    ui.insight(ins["txt_cp"])
    for h in ins["txt_hypo"]:
        ui.insight("💡 가설 · " + h)

    if ins["cp"]:
        last = int(ins["daily"]["일"].max())
        rows = []
        for lo, hi in ((1, ins["cp"]["split_day"] - 1), (ins["cp"]["split_day"], last)):
            seg = cc.segment_totals(df, ym_cur, lo, hi)
            row = {"구간": f"{ym_cur % 100}/{lo}~{hi}", "거래액": seg["거래액"].sum(),
                   "비용률": seg["비용"].sum() / seg["거래액"].sum() if seg["거래액"].sum() else np.nan}
            for c in ins["cats"]:
                m = seg[seg[cc.COL_TYPE] == c]
                row[f"{c} 비중"] = float(m["비중"].iloc[0]) if len(m) else 0.0
            rows.append(row)
        st.dataframe(
            pd.DataFrame(rows).style.format(
                {"거래액": "{:,.0f}", "비용률": "{:.2%}",
                 **{f"{c} 비중": "{:.1%}" for c in ins["cats"]}}, na_rep="-"),
            width="stretch", hide_index=True)

    ui.section("⑥ 엑셀 내려받기")
    xls = ce.build_workbook(df, ym_cur, ym_base, ym_label(ym_cur), ym_label(ym_base),
                            ins, snaps, max_day)
    st.download_button(
        f"📥 비용률분석 + 일반제휴 시트 ({ym_cur}).xlsx", data=xls,
        file_name=f"쿠폰비용률_{ym_cur}_{base_name}.xlsx",
        mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        width="stretch")

# ══════════════════════════ 2차 ══════════════════════════
with tab2:
    ms = cc.month_series(df)
    ui.section("월별 쿠폰 비용률 추이", "실선=최신 연도, 점선=이전 연도. 미완월은 MTD 기준이라 낮게 보일 수 있습니다.")
    st.plotly_chart(ui.chart_month_trend(ms), width="stretch")

    ui.section("월별 권종 MIX")
    lvl = st.radio("분해 기준", [cc.COL_TYPE, "권종", cc.COL_AF], horizontal=True, key="mix_lvl")
    st.plotly_chart(ui.chart_month_mix(df, lvl), width="stretch")

    ui.section("월별 누적표 ([일반제휴] 양식)",
               "쿠폰 파트는 올린 raw 전량. 제휴 전체거래액·당월인증거래액은 적립된 실적 스냅샷이 있는 월만 채워집니다.")
    tbl = ce.monthly_table(df, snaps)
    # 행마다 단위가 달라(원 vs %) 열 기준 서식으로는 안 되므로 표시용 문자열로 변환
    disp = pd.DataFrame(index=tbl.index, columns=[str(c) for c in tbl.columns], dtype=object)
    for (g, l), row in tbl.iterrows():
        as_pct = ("비용율" in g) or ("비용률" in g) or ("비중" in l)
        for ym, v in row.items():
            if pd.isna(v):
                txt = "-"
            elif as_pct:
                txt = f"{v * 100:.2f}%"
            elif "경과일수" in l:
                txt = f"{v:,.0f}일"
            else:
                txt = f"{v:,.0f}"
            disp.loc[(g, l), str(ym)] = txt
    st.dataframe(disp, width="stretch")
    st.caption("엑셀로 내려받으면 동일한 표가 셀 서식(원/%)까지 적용된 상태로 나옵니다.")

    if snaps is None or not len(snaps):
        st.warning("실적 스냅샷이 없어 `거래액(제휴 전체)` · `당월 인증거래액` · `전체 비용률` · "
                   "`LF몰 대비 비중` 행이 비어 있습니다. → [실적 스냅샷] 탭에서 적립하세요.")
    elif "전체_신규" not in snaps.columns or snaps["전체_신규"].isna().all():
        st.info("ℹ️ `거래액(제휴 전체) > 신규/윈백/기존` 3행은 구버전 JSON(전체거래액 세그 분해 없음)이라 "
                "비어 있습니다. kimhyemin 앱 최신 버전으로 JSON을 다시 뽑으면 채워집니다.")

# ══════════════════════════ 스냅샷 ══════════════════════════
with tab3:
    ui.section("실적 JSON 적립",
               "lf-affiliate-kimhyemin 앱의 '전체 JSON (심층분석 보강)' 다운로드 파일을 월별로 쌓습니다. "
               "같은 월은 기준일이 더 늦은 파일로만 갱신됩니다.")
    ups = st.file_uploader("dashboard_data_*.json (여러 개 가능)", type=["json"],
                           accept_multiple_files=True, key="snapjson")
    # 업로더는 파일을 계속 쥐고 있어 rerun마다 같은 파일이 다시 들어온다.
    # 이미 처리한 파일은 건너뛰어야 무한 재처리·중복 메시지·rerun 루프를 막는다.
    processed = st.session_state.setdefault("_snap_processed", set())
    newly = False
    if ups:
        for f in ups:
            sig = (f.name, f.size)
            if sig in processed:
                continue
            try:
                raw = json.loads(f.getvalue().decode("utf-8"))
                info = snap.parse_snapshot(raw)
                path, wrote = snap.save_snapshot(raw)
                if wrote:
                    st.success(f"✅ {f.name} → {path.name} 적립 "
                               f"({info['기준일']} 기준, {info['경과일수']}일)")
                else:
                    cur = snap.parse_snapshot(json.loads(path.read_text(encoding="utf-8")))
                    st.info(f"↔️ {f.name}(기준일 {info['기준일']})은 이미 적립된 "
                            f"{path.name}(기준일 {cur['기준일']})보다 새롭지 않아 기존 것을 유지합니다. "
                            f"덮어쓰려면 아래 '이 달 스냅샷 삭제' 후 다시 올리세요.")
                processed.add(sig)
                newly = True
            except Exception as e:
                st.error(f"❌ {f.name}: {e}")
                processed.add(sig)  # 깨진 파일도 재시도 방지
    if newly:
        st.rerun()  # 새 파일이 실제로 적립됐을 때만 1회 — 상단 snaps/2차 탭까지 갱신

    # 업로드 직후 상태를 정확히 보이도록 여기서 새로 읽는다(상단 snaps는 이번 run 초기값이라 stale 가능)
    snaps_now = snap.load_all()
    files = snap.list_files()
    st.caption(f"적립 위치: `{snap.SNAP_DIR}` · {len(files)}개")
    if len(snaps_now):
        # 이 달 스냅샷 삭제 버튼 — 더 오래된 파일로 강제 교체할 때
        cols = st.columns([3, 1])
        with cols[1]:
            del_ym = st.selectbox("삭제할 월", snaps_now["ym"].tolist(), key="delym",
                                  format_func=lambda y: f"{y//100}년 {y%100}월")
            if st.button("🗑 이 달 스냅샷 삭제", width="stretch"):
                (snap.SNAP_DIR / f"{del_ym}.json").unlink(missing_ok=True)
                st.session_state["_snap_processed"] = set()  # 재업로드 허용
                st.rerun()
        show = snaps_now.copy()
        num_cols = [c for c in show.columns if c not in ("ym", "기준일")]
        st.dataframe(
            show.style.format({c: "{:,.0f}" for c in num_cols}, na_rep="-"),
            width="stretch", hide_index=True)
        if "전체_신규" in show.columns and not show["전체_신규"].isna().all():
            st.caption("✅ 전체거래액 세그 분해(전체_신규/윈백/기존) 포함 — [일반제휴] '거래액' 3행이 채워집니다.")
    else:
        st.info("아직 적립된 스냅샷이 없습니다.")

# ══════════════════════════ 점검 ══════════════════════════
with tab4:
    ui.section("월별 집계 (검증용)", "주간보고 수치와 대조해 보세요.")
    ms = cc.month_series(df)
    st.dataframe(
        ms.style.format({"거래액": "{:,.0f}", "비용": "{:,.0f}", "비용률": "{:.4%}"}, na_rep="-"),
        width="stretch", hide_index=True)

    ui.section("데이터 품질")
    neg = df[df[cc.COL_REV] < 0]
    c1, c2, c3 = st.columns(3)
    c1.metric("전체 행", f"{len(df):,}")
    c2.metric("음수 거래액 행(취소)", f"{len(neg):,}")
    c3.metric("기간", f"{df[cc.COL_DATE].min()} ~ {df[cc.COL_DATE].max()}")

    st.markdown("**할인내용 원본 값** — 앞뒤 공백은 로드 시 정제했습니다 "
                "(`' 12%'` 와 `'12% '` 가 원본에선 다른 값으로 잡혀 있음)")
    st.dataframe(df[cc.COL_DISC].value_counts().rename("건수").reset_index(),
                 width="stretch", hide_index=True)

    c1, c2 = st.columns(2)
    with c1:
        st.markdown("**제휴사**")
        st.dataframe(df[cc.COL_AF].value_counts().rename("건수").reset_index(),
                     width="stretch", hide_index=True)
    with c2:
        st.markdown("**쿠폰종류**")
        st.dataframe(df[cc.COL_TYPE].value_counts().rename("건수").reset_index(),
                     width="stretch", hide_index=True)

    ui.section("분해 항등식 검증", "기여pp 합계 = 실제 비용률 변화 (부동소수점 오차 범위)")
    chk = pd.DataFrame([
        {"기준": "제휴사", "기여합": ins["eff_af"]["전체변화pp"],
         "MIX": ins["eff_af"]["MIX효과"], "요율": ins["eff_af"]["요율효과"],
         "교차": ins["eff_af"]["교차항"]},
        {"기준": "권종", "기여합": ins["eff_ct"]["전체변화pp"],
         "MIX": ins["eff_ct"]["MIX효과"], "요율": ins["eff_ct"]["요율효과"],
         "교차": ins["eff_ct"]["교차항"]},
    ])
    chk["실제변화"] = cur_t["비용률"] - base_t["비용률"]
    chk["오차"] = chk["기여합"] - chk["실제변화"]
    st.dataframe(chk.style.format({c: "{:+.6%}" for c in
                                   ("기여합", "MIX", "요율", "교차", "실제변화", "오차")}),
                 width="stretch", hide_index=True)
