"""snapshot_store.py — 실적 JSON(dashboard_data_*.json) 스냅샷 적립/조회

JSON은 lf-affiliate-kimhyemin 앱이 뱉는 MTD 스냅샷(당월 1일~기준일 + 전년 동기간)이라
그 자체로는 시계열이 없다. 월별 누적을 만들려면 매월 한 개씩 쌓아야 한다.

  data/snapshots/YYYYMM.json   ← 해당 월 스냅샷 (같은 월은 기준일이 더 늦은 것으로 갱신)

쿠폰 엑셀 raw 는 2025-01부터 누적본이라 적립이 필요 없다. JSON만 여기서 관리한다.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

SNAP_DIR = Path(__file__).parent / "data" / "snapshots"


# ────────────────────────── 파싱 ──────────────────────────
def parse_snapshot(raw: dict) -> dict:
    """JSON 1건에서 월별 누적표에 필요한 값만 뽑는다.

    반환 필드
      ym            분석 연월 (당년 MTD 종료일 기준)
      기준일 / 경과일수
      전체거래액    deep_analysis.daily_26[].rev_all 합  ([일반제휴] '거래액' 행)
      전체_신규/윈백/기존   deep_analysis.by_segment[].rev_all_26 (전체거래액 세그 분해)
      당월인증거래액 daily_26[].rev_cert 합               ([일반제휴] '당월 인증거래액' 행)
      인증_신규/윈백/기존   deep_analysis.by_segment[].rev_26 (※ 당월인증 기준)
      LF몰거래액    tab6_mall.kpi.mall_rev_26
      *_전년        전년 동기간(MTD) 값

    ※ rev_all_26/25 (전체거래액 세그 분해)는 kimhyemin 앱 preprocessor._seg_kpi_deep 에
      추가된 필드. 구버전 JSON(해당 필드 없음)이면 전체_* 는 NaN 으로 남는다.
    """
    meta = raw.get("meta", {})
    da = raw.get("deep_analysis", {}) or {}
    d26 = da.get("daily_26", []) or []
    d25 = da.get("daily_25", []) or []

    end26 = str(meta.get("mtd_end_26", ""))
    if not end26:
        raise ValueError("meta.mtd_end_26 없음 — 지원하지 않는 JSON 형식입니다.")
    ym = int(end26[:4] + end26[5:7])

    def _sum(rows, field):
        return float(sum(r.get(field) or 0 for r in rows))

    seg = {s.get("seg"): s for s in (da.get("by_segment") or [])}
    mall = (raw.get("tab6_mall", {}) or {}).get("kpi", {}) or {}
    kpi = (raw.get("tab1_overview", {}) or {}).get("kpi_total", {}) or {}

    out = {
        "ym": ym,
        "기준일": end26,
        "경과일수": len(d26),
        "전체거래액": _sum(d26, "rev_all"),
        "전체거래액_전년": _sum(d25, "rev_all"),
        "당월인증거래액": _sum(d26, "rev_cert"),
        "당월인증거래액_전년": _sum(d25, "rev_cert"),
        "LF몰거래액": float(mall.get("mall_rev_26") or 0),
        "LF몰거래액_전년": float(mall.get("mall_rev_25") or 0),
        "인증수": float(kpi.get("cert_26") or 0),
        "구매고객수": float(kpi.get("buyers_26") or 0),
        "UV": float(kpi.get("uv_26") or 0),
    }
    has_rev_all_seg = any("rev_all_26" in s for s in seg.values())
    for name, key in (("신규", "신규"), ("윈백", "윈백"), ("기존", "기존")):
        s = seg.get(key, {})
        out[f"인증_{name}"] = float(s.get("rev_26") or 0)
        out[f"인증_{name}_전년"] = float(s.get("rev_25") or 0)
        # 전체거래액 세그 분해 — 신버전 JSON에만 존재. 없으면 NaN 유지.
        out[f"전체_{name}"] = float(s["rev_all_26"]) if has_rev_all_seg and s.get("rev_all_26") is not None else float("nan")
        out[f"전체_{name}_전년"] = float(s["rev_all_25"]) if has_rev_all_seg and s.get("rev_all_25") is not None else float("nan")
    return out


# ────────────────────────── 적립 ──────────────────────────
def save_snapshot(raw: dict, snap_dir: Path = SNAP_DIR) -> tuple[Path, bool]:
    """스냅샷 저장. 같은 월이 이미 있으면 기준일이 더 늦을 때만 덮어쓴다.

    반환: (경로, 실제로_썼는지)
    """
    info = parse_snapshot(raw)
    snap_dir.mkdir(parents=True, exist_ok=True)
    path = snap_dir / f"{info['ym']}.json"

    if path.exists():
        try:
            cur = parse_snapshot(json.loads(path.read_text(encoding="utf-8")))
            if cur["기준일"] >= info["기준일"]:
                return path, False
        except Exception:
            pass  # 기존 파일이 깨졌으면 새 것으로 교체

    path.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    return path, True


def load_all(snap_dir: Path = SNAP_DIR) -> pd.DataFrame:
    """적립된 스냅샷 전부를 월별 DataFrame 으로."""
    if not snap_dir.exists():
        return pd.DataFrame()
    rows = []
    for p in sorted(snap_dir.glob("*.json")):
        try:
            rows.append(parse_snapshot(json.loads(p.read_text(encoding="utf-8"))))
        except Exception as e:  # 깨진 파일 하나가 전체를 막지 않게
            rows.append({"ym": None, "기준일": f"[읽기 실패] {p.name}: {e}"})
    df = pd.DataFrame(rows)
    return df[df["ym"].notna()].sort_values("ym", ignore_index=True) if len(df) else df


def list_files(snap_dir: Path = SNAP_DIR) -> list[Path]:
    return sorted(snap_dir.glob("*.json")) if snap_dir.exists() else []
