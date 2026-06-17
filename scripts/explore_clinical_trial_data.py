#!/usr/bin/env python3
"""Clinical trial tabular data explorer.

This script profiles CSV/XLS/XLSX files, handles multi-row Excel headers,
infers candidate clinical endpoints and join keys, scans data quality issues,
and emits a reusable exploration report for hypothesis-generating analysis.
"""

from __future__ import annotations

import argparse
import csv
import json
import math
import re
import sys
import warnings
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable

try:
    import numpy as np
    import pandas as pd
except ImportError as exc:  # pragma: no cover - early user guidance
    raise SystemExit(
        "Missing pandas/numpy. Install dependencies with: "
        "python3 -m pip install -r requirements.txt"
    ) from exc

try:
    from scipy import stats as scipy_stats
except Exception:  # pragma: no cover - optional dependency
    scipy_stats = None

try:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
except Exception:  # pragma: no cover - optional dependency
    plt = None

warnings.filterwarnings("ignore", category=UserWarning)


NA_TOKENS = {
    "",
    " ",
    "na",
    "n/a",
    "nan",
    "none",
    "null",
    "missing",
    "not done",
    "nd",
    "unknown",
    "unk",
    "未查",
    "未做",
    "未知",
    "缺失",
    "无",
    "不详",
}

ID_KEYWORDS = [
    "usubjid",
    "subjid",
    "subject",
    "participant",
    "patient",
    "ptid",
    "patid",
    "pid",
    "case",
    "screen",
    "random",
    "rand",
    "enroll",
    "center",
    "site",
    "record",
    "住院号",
    "病历号",
    "病例号",
    "患者编号",
    "受试者",
    "受试者编号",
    "筛选号",
    "随机号",
    "入组号",
    "中心号",
    "研究中心",
    "编号",
]

STRONG_ID_KEYWORDS = [
    "usubjid",
    "subjid",
    "subject id",
    "participant id",
    "patient id",
    "ptid",
    "patid",
    "pid",
    "screening number",
    "randomization number",
    "medical record",
    "mrn",
    "住院号",
    "病历号",
    "病例号",
    "患者编号",
    "受试者编号",
    "筛选号",
    "随机号",
    "入组号",
]

LOW_PRIORITY_ID_KEYWORDS = [
    "name",
    "姓名",
    "患者姓名",
    "受试者姓名",
]

DATE_KEYWORDS = [
    "date",
    "dt",
    "time",
    "visit",
    "day",
    "日期",
    "时间",
    "访视",
    "天",
]

EFFICACY_KEYWORDS = [
    "orr",
    "dcr",
    "recist",
    "response",
    "best overall response",
    "bor",
    "cr",
    "pr",
    "sd",
    "pd",
    "pfs",
    "os",
    "dor",
    "tumor",
    "lesion",
    "target lesion",
    "non-target",
    "progression",
    "survival",
    "death",
    "疗效",
    "缓解",
    "客观缓解",
    "疾病控制",
    "完全缓解",
    "部分缓解",
    "稳定",
    "进展",
    "靶病灶",
    "肿瘤",
    "生存",
    "死亡",
    "无进展",
]

SAFETY_KEYWORDS = [
    "ae",
    "sae",
    "adverse",
    "toxicity",
    "grade",
    "ctcae",
    "lab",
    "laboratory",
    "alt",
    "ast",
    "bilirubin",
    "creatinine",
    "hemoglobin",
    "neutrophil",
    "platelet",
    "安全",
    "不良事件",
    "严重不良",
    "毒性",
    "分级",
    "实验室",
    "检验",
    "血红蛋白",
    "中性粒",
    "血小板",
    "肌酐",
    "胆红素",
]

BASELINE_KEYWORDS = [
    "age",
    "sex",
    "gender",
    "race",
    "ecog",
    "stage",
    "baseline",
    "prior",
    "history",
    "diagnosis",
    "mutation",
    "biomarker",
    "line",
    "年龄",
    "性别",
    "基线",
    "分期",
    "病史",
    "诊断",
    "突变",
    "生物标志物",
    "治疗线",
    "既往",
]

EXPOSURE_KEYWORDS = [
    "dose",
    "drug",
    "treatment",
    "exposure",
    "cycle",
    "duration",
    "start",
    "end",
    "用药",
    "剂量",
    "给药",
    "治疗",
    "周期",
    "暴露",
    "开始",
    "结束",
]

RESPONSE_VALUES = {
    "cr",
    "pr",
    "sd",
    "pd",
    "ne",
    "not evaluable",
    "complete response",
    "partial response",
    "stable disease",
    "progressive disease",
    "完全缓解",
    "部分缓解",
    "疾病稳定",
    "疾病进展",
    "不可评价",
}

TABLE_ROLE_KEYWORDS = {
    "efficacy": EFFICACY_KEYWORDS,
    "safety": SAFETY_KEYWORDS,
    "baseline": BASELINE_KEYWORDS,
    "exposure": EXPOSURE_KEYWORDS,
}


@dataclass
class Table:
    table_id: str
    source_file: Path
    sheet_name: str | None
    df: pd.DataFrame
    read_notes: list[str]


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, float) and math.isnan(value):
        return ""
    text = str(value).strip()
    text = re.sub(r"\s+", " ", text)
    return text


def slug(text: str) -> str:
    text = normalize_text(text).lower()
    text = re.sub(r"[^\w\u4e00-\u9fff]+", "_", text)
    text = re.sub(r"_+", "_", text).strip("_")
    return text or "column"


def clean_header_piece(value: Any) -> str:
    text = normalize_text(value)
    if not text:
        return ""
    if text.lower().startswith("unnamed:"):
        return ""
    if re.fullmatch(r"level_\d+", text.lower()):
        return ""
    return text


def flatten_columns(columns: Iterable[Any]) -> list[str]:
    flattened: list[str] = []
    seen: Counter[str] = Counter()
    for index, col in enumerate(columns, start=1):
        if isinstance(col, tuple):
            pieces = [clean_header_piece(part) for part in col]
            pieces = [piece for piece in pieces if piece]
            name = " | ".join(pieces)
        else:
            name = clean_header_piece(col)
        if not name:
            name = f"column_{index}"
        name = re.sub(r"\s+", " ", name).strip()
        seen[name] += 1
        if seen[name] > 1:
            name = f"{name}__{seen[name]}"
        flattened.append(name)
    return flattened


def non_empty_score(df: pd.DataFrame) -> float:
    if df.empty:
        return 0.0
    rows = min(len(df), 25)
    sample = df.head(rows)
    total = sample.shape[0] * max(sample.shape[1], 1)
    return float(sample.notna().sum().sum()) / float(total or 1)


def header_quality(columns: Iterable[str]) -> float:
    names = [normalize_text(c) for c in columns]
    if not names:
        return 0.0
    bad = 0
    informative = 0
    for name in names:
        low = name.lower()
        if not name or low.startswith("unnamed") or re.fullmatch(r"\d+(\.\d+)?", name):
            bad += 1
        if len(name) > 2 and not re.fullmatch(r"column_\d+", low):
            informative += 1
    unique_ratio = len(set(names)) / max(len(names), 1)
    return informative / len(names) + unique_ratio - bad / len(names)


HEADER_LIKE_PIECES = [
    "id",
    "subject",
    "patient",
    "usubjid",
    "subjid",
    "gene",
    "exon",
    "coding",
    "response",
    "change",
    "baseline",
    "visit",
    "date",
    "time",
    "value",
    "count",
    "percent",
    "ratio",
    "pfs",
    "os",
    "orr",
    "dcr",
    "recist",
    "ca19",
    "姓名",
    "编号",
    "病案",
    "拼音",
    "样本",
    "基因",
    "突变",
    "检验",
    "项目",
    "首次",
    "末次",
    "变化",
    "计数",
    "百分比",
    "比值",
    "时间",
    "报告",
    "结果",
    "是否",
    "类型",
    "名称",
]


def header_candidate_penalty(columns: Iterable[str], header_rows: int) -> float:
    """Penalize false multi-row headers that absorb the first data row."""
    if header_rows <= 1:
        return 0.0
    data_like_scores = []
    for column in columns:
        pieces = [piece.strip() for piece in str(column).split(" | ") if piece.strip()]
        for piece in pieces[1:]:
            data_like_scores.append(header_piece_data_like_score(piece))
    if not data_like_scores:
        return 0.15 * (header_rows - 1)
    return 0.15 * (header_rows - 1) + 3.0 * (
        sum(data_like_scores) / max(len(data_like_scores), 1)
    )


def header_piece_data_like_score(piece: str) -> float:
    text = normalize_text(piece)
    low = text.lower()
    if not text:
        return 0.0
    if any(token in low for token in HEADER_LIKE_PIECES):
        return 0.0
    if low in RESPONSE_VALUES or low in {"true", "false", "yes", "no", "是", "否"}:
        return 1.0
    if low in NA_TOKENS:
        return 1.0
    if re.fullmatch(r"[ps]\d{1,4}", low):
        return 1.0
    if re.fullmatch(r"\d{4,}", text):
        return 1.0
    if re.fullmatch(r"[-+]?\d+(\.\d+)?%?", text):
        return 1.0
    if re.fullmatch(r"\d{4}[-/]\d{1,2}[-/]\d{1,2}.*", text):
        return 1.0
    if re.fullmatch(r"[\u4e00-\u9fff]{2,4}", text):
        return 0.8
    if re.fullmatch(r"[A-Z]{2,4}", text) and low not in {"ecog", "tmb", "hrd", "msi", "pdl1"}:
        return 0.5
    return 0.0


def choose_csv_encoding(path: Path) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030", "latin1"):
        try:
            with path.open("r", encoding=encoding, newline="") as handle:
                handle.read(4096)
            return encoding
        except UnicodeDecodeError:
            continue
    return "utf-8"


def sniff_delimiter(path: Path, encoding: str) -> str:
    try:
        with path.open("r", encoding=encoding, newline="") as handle:
            sample = handle.read(8192)
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
        return dialect.delimiter
    except Exception:
        return "\t" if path.suffix.lower() == ".tsv" else ","


def read_csv_table(path: Path, max_header_rows: int) -> Table:
    encoding = choose_csv_encoding(path)
    delimiter = sniff_delimiter(path, encoding)
    candidates = []
    notes = [f"encoding={encoding}", f"delimiter={repr(delimiter)}"]
    for header_rows in range(1, max_header_rows + 1):
        header_arg: int | list[int] = 0 if header_rows == 1 else list(range(header_rows))
        try:
            df = pd.read_csv(
                path,
                header=header_arg,
                sep=delimiter,
                dtype=object,
                na_values=list(NA_TOKENS),
                keep_default_na=True,
                encoding=encoding,
            )
            df.columns = flatten_columns(df.columns)
            df = drop_empty_edges(df)
            score = header_quality(df.columns) + non_empty_score(df) - header_candidate_penalty(
                df.columns, header_rows
            )
            candidates.append((score, header_rows, df))
        except Exception as exc:
            notes.append(f"header_rows={header_rows} failed: {exc}")
    if not candidates:
        raise ValueError(f"Could not read CSV file: {path}")
    score, header_rows, df = max(candidates, key=lambda item: item[0])
    notes.append(f"selected_header_rows={header_rows}")
    return Table(path.stem, path, None, df, notes)


def read_excel_tables(path: Path, max_header_rows: int) -> list[Table]:
    tables: list[Table] = []
    try:
        xls = pd.ExcelFile(path)
    except ImportError as exc:
        raise RuntimeError(
            "Excel reading requires openpyxl/xlrd. Install dependencies with: "
            "python3 -m pip install -r requirements.txt"
        ) from exc
    for sheet_name in xls.sheet_names:
        candidates = []
        notes: list[str] = []
        for header_rows in range(1, max_header_rows + 1):
            header_arg: int | list[int] = 0 if header_rows == 1 else list(range(header_rows))
            try:
                df = pd.read_excel(
                    path,
                    sheet_name=sheet_name,
                    header=header_arg,
                    dtype=object,
                    na_values=list(NA_TOKENS),
                    keep_default_na=True,
                )
                df.columns = flatten_columns(df.columns)
                df = drop_empty_edges(df)
                score = header_quality(df.columns) + non_empty_score(df) - header_candidate_penalty(
                    df.columns, header_rows
                )
                candidates.append((score, header_rows, df))
            except Exception as exc:
                notes.append(f"header_rows={header_rows} failed: {exc}")
        if not candidates:
            tables.append(
                Table(
                    f"{path.stem}::{sheet_name}",
                    path,
                    sheet_name,
                    pd.DataFrame(),
                    notes + ["sheet could not be parsed"],
                )
            )
            continue
        score, header_rows, df = max(candidates, key=lambda item: item[0])
        notes.append(f"selected_header_rows={header_rows}")
        table_id = f"{path.stem}::{sheet_name}"
        tables.append(Table(table_id, path, sheet_name, df, notes))
    return tables


def drop_empty_edges(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    df = df.dropna(axis=0, how="all").dropna(axis=1, how="all")
    df = drop_auto_index_columns(df)
    return df.reset_index(drop=True)


def drop_auto_index_columns(df: pd.DataFrame) -> pd.DataFrame:
    """Drop blank Excel index columns accidentally exported as 0..n-1."""
    if df.empty or df.shape[1] == 0:
        return df
    first = df.columns[0]
    if not re.fullmatch(r"column_\d+", str(first)):
        return df
    values = pd.to_numeric(df.iloc[:, 0], errors="coerce")
    if values.notna().sum() != len(df):
        return df
    expected_zero = pd.Series(range(len(df)), index=df.index, dtype="float64")
    expected_one = pd.Series(range(1, len(df) + 1), index=df.index, dtype="float64")
    if values.astype(float).equals(expected_zero) or values.astype(float).equals(expected_one):
        return df.iloc[:, 1:]
    return df


def read_inputs(paths: list[Path], max_header_rows: int) -> list[Table]:
    tables: list[Table] = []
    for path in paths:
        if not path.exists():
            raise FileNotFoundError(path)
        suffix = path.suffix.lower()
        if suffix in {".xlsx", ".xlsm", ".xls"}:
            tables.extend(read_excel_tables(path, max_header_rows))
        elif suffix in {".csv", ".tsv", ".txt"}:
            tables.append(read_csv_table(path, max_header_rows))
        else:
            raise ValueError(f"Unsupported file type: {path}")
    return tables


def lowercase_name(name: str) -> str:
    return normalize_text(name).lower()


def keyword_score(name: str, keywords: list[str]) -> int:
    return sum(1 for kw in keywords if contains_keyword(name, kw))


def contains_keyword(name: str, keyword: str) -> bool:
    low_name = lowercase_name(name)
    low_keyword = keyword.lower().strip()
    if not low_keyword:
        return False
    if re.search(r"[\u4e00-\u9fff]", low_keyword):
        return low_keyword in low_name
    normalized_name = re.sub(r"[^a-z0-9]+", " ", low_name)
    normalized_keyword = re.sub(r"[^a-z0-9]+", " ", low_keyword).strip()
    if not normalized_keyword:
        return False
    return re.search(rf"(?<![a-z0-9]){re.escape(normalized_keyword)}(?![a-z0-9])", normalized_name) is not None


def series_as_str(series: pd.Series) -> pd.Series:
    return series.dropna().map(lambda value: normalize_text(value)).replace("", np.nan).dropna()


def infer_column_type(series: pd.Series, name: str) -> str:
    non_null = series.dropna()
    if len(non_null) == 0:
        return "empty"
    if keyword_score(name, DATE_KEYWORDS) > 0:
        parsed = pd.to_datetime(non_null, errors="coerce")
        if parsed.notna().mean() >= 0.5:
            return "date"
    numeric = pd.to_numeric(non_null, errors="coerce")
    numeric_ratio = numeric.notna().mean() if len(non_null) else 0
    unique_count = non_null.astype(str).nunique(dropna=True)
    if numeric_ratio >= 0.8:
        if unique_count <= min(12, max(3, len(non_null) * 0.1)):
            return "ordinal_or_numeric_category"
        return "numeric"
    if unique_count <= min(20, max(5, len(non_null) * 0.2)):
        return "categorical"
    return "text"


def column_profile(df: pd.DataFrame, column: str) -> dict[str, Any]:
    series = df[column]
    non_null = series.dropna()
    missing_count = int(series.isna().sum())
    unique_count = int(non_null.astype(str).nunique(dropna=True))
    sample_values = []
    for value in non_null.astype(str).head(8).tolist():
        text = normalize_text(value)
        if text and text not in sample_values:
            sample_values.append(text)
    profile: dict[str, Any] = {
        "name": column,
        "type": infer_column_type(series, column),
        "missing_count": missing_count,
        "missing_rate": round(missing_count / max(len(series), 1), 4),
        "unique_count": unique_count,
        "sample_values": sample_values,
    }
    if profile["type"] in {"numeric", "ordinal_or_numeric_category"}:
        nums = pd.to_numeric(non_null, errors="coerce").dropna()
        if len(nums) > 0:
            nums = nums.astype(float)
            profile.update(
                {
                    "min": safe_float(nums.min()),
                    "median": safe_float(nums.median()),
                    "max": safe_float(nums.max()),
                }
            )
    return profile


def safe_float(value: Any) -> float | None:
    try:
        if pd.isna(value):
            return None
        return round(float(value), 6)
    except Exception:
        return None


def infer_table_roles(df: pd.DataFrame) -> list[dict[str, Any]]:
    joined_names = " ".join(df.columns)
    roles = []
    for role, keywords in TABLE_ROLE_KEYWORDS.items():
        score = keyword_score(joined_names, keywords)
        value_hits = 0
        if role == "efficacy":
            for column in df.columns:
                values = set(series_as_str(df[column]).str.lower().head(200).tolist())
                if values & RESPONSE_VALUES:
                    value_hits += 2
        score += value_hits
        if score > 0:
            roles.append({"role": role, "score": score})
    roles.sort(key=lambda item: item["score"], reverse=True)
    return roles


def detect_candidate_id_columns(tables: list[Table]) -> dict[str, list[dict[str, Any]]]:
    by_table: dict[str, list[dict[str, Any]]] = {}
    for table in tables:
        candidates = []
        row_count = len(table.df)
        for column in table.df.columns:
            series = series_as_str(table.df[column])
            if len(series) == 0:
                continue
            unique_count = int(series.nunique(dropna=True))
            unique_ratio = unique_count / max(len(series), 1)
            name_score = keyword_score(column, ID_KEYWORDS)
            low_priority = keyword_score(column, LOW_PRIORITY_ID_KEYWORDS)
            col_type = infer_column_type(table.df[column], column)
            clinical_measure_score = keyword_score(
                column, EFFICACY_KEYWORDS + SAFETY_KEYWORDS + BASELINE_KEYWORDS + EXPOSURE_KEYWORDS
            )
            if name_score == 0 and low_priority == 0:
                continue
            if col_type in {"numeric", "ordinal_or_numeric_category"} and name_score == 0:
                continue
            if unique_count <= 3 and name_score <= 1:
                continue
            if clinical_measure_score > 0 and name_score == 0 and low_priority == 0:
                continue
            repeated_ok = row_count > 0 and unique_count <= row_count
            pattern_score = 0
            sample = series.head(100).tolist()
            if sample:
                alnum_ratio = sum(bool(re.search(r"[A-Za-z0-9\u4e00-\u9fff]", v)) for v in sample) / len(sample)
                pattern_score += 1 if alnum_ratio >= 0.8 else 0
                if any(re.search(r"\d", v) for v in sample):
                    pattern_score += 1
            score = name_score * 3 + pattern_score + min(unique_ratio, 1.0) * 2
            if low_priority:
                score += 1
            if score >= 2 and repeated_ok:
                candidates.append(
                    {
                        "column": column,
                        "score": round(score, 3),
                        "unique_count": unique_count,
                        "unique_ratio": round(unique_ratio, 4),
                        "missing_rate": round(1 - len(series) / max(row_count, 1), 4),
                        "priority": "low_requires_explicit_confirmation"
                        if low_priority and not name_score
                        else "normal",
                    }
                )
        candidates.sort(key=lambda item: item["score"], reverse=True)
        by_table[table.table_id] = candidates[:10]
    return by_table


def infer_relationships(tables: list[Table], id_candidates: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    relationships = []
    value_cache: dict[tuple[str, str], set[str]] = {}
    meta_cache: dict[tuple[str, str], dict[str, Any]] = {}
    for table in tables:
        for candidate in id_candidates.get(table.table_id, [])[:8]:
            column = candidate["column"]
            values = set(series_as_str(table.df[column]).astype(str).tolist())
            if values:
                value_cache[(table.table_id, column)] = values
                meta_cache[(table.table_id, column)] = candidate
    keys = list(value_cache.keys())
    for i, left_key in enumerate(keys):
        for right_key in keys[i + 1 :]:
            left_table, left_col = left_key
            right_table, right_col = right_key
            if left_table == right_table:
                continue
            left_values = value_cache[left_key]
            right_values = value_cache[right_key]
            left_strong = infer_name_is_identifier(left_col)
            right_strong = infer_name_is_identifier(right_col)
            sameish_name = slug(left_col).endswith(slug(right_col)) or slug(right_col).endswith(slug(left_col))
            if not (left_strong or right_strong or sameish_name):
                continue
            if min(len(left_values), len(right_values)) <= 3 and not (left_strong and right_strong):
                continue
            overlap = left_values & right_values
            if not overlap:
                continue
            left_coverage = len(overlap) / max(len(left_values), 1)
            right_coverage = len(overlap) / max(len(right_values), 1)
            name_bonus = 1 if slug(left_col) == slug(right_col) else 0
            confidence = (left_coverage + right_coverage) / 2 + name_bonus * 0.2
            if confidence >= 0.15 or len(overlap) >= 3:
                relationships.append(
                    {
                        "left_table": left_table,
                        "left_column": left_col,
                        "right_table": right_table,
                        "right_column": right_col,
                        "overlap_count": len(overlap),
                        "left_coverage": round(left_coverage, 4),
                        "right_coverage": round(right_coverage, 4),
                        "confidence": round(min(confidence, 1.0), 4),
                        "note": "Confirm with the user before joining tables; patient names require explicit confirmation.",
                    }
                )
    relationships.sort(key=lambda item: (item["confidence"], item["overlap_count"]), reverse=True)
    return relationships[:50]


def infer_endpoint_candidates(tables: list[Table]) -> list[dict[str, Any]]:
    candidates = []
    for table in tables:
        roles = {item["role"]: item["score"] for item in infer_table_roles(table.df)}
        for column in table.df.columns:
            name = lowercase_name(column)
            profile = column_profile(table.df, column)
            values = set(series_as_str(table.df[column]).str.lower().head(500).tolist())
            domain_scores = {
                "efficacy": keyword_score(column, EFFICACY_KEYWORDS),
                "safety": keyword_score(column, SAFETY_KEYWORDS),
                "baseline": keyword_score(column, BASELINE_KEYWORDS),
                "exposure": keyword_score(column, EXPOSURE_KEYWORDS),
            }
            if values & RESPONSE_VALUES:
                domain_scores["efficacy"] += 4
            if any(token in name for token in ("orr", "dcr", "pfs", "os", "recist")):
                domain_scores["efficacy"] += 4
            if "grade" in name or "分级" in name:
                domain_scores["safety"] += 2
            if profile["type"] in {"numeric", "ordinal_or_numeric_category"} and any(
                token in name for token in ("change", "变化", "率", "percent", "%")
            ):
                domain_scores["efficacy"] += 2
            best_domain, best_score = max(domain_scores.items(), key=lambda item: item[1])
            if best_score <= 0:
                continue
            overall = best_score + roles.get(best_domain, 0) * 0.25
            candidates.append(
                {
                    "table": table.table_id,
                    "column": column,
                    "domain": best_domain,
                    "score": round(overall, 3),
                    "type": profile["type"],
                    "missing_rate": profile["missing_rate"],
                    "unique_count": profile["unique_count"],
                    "sample_values": profile["sample_values"],
                    "why": explain_endpoint_candidate(column, best_domain, values),
                }
            )
    candidates.sort(key=lambda item: item["score"], reverse=True)
    return candidates[:80]


def explain_endpoint_candidate(column: str, domain: str, values: set[str]) -> str:
    hits = []
    keyword_map = {
        "efficacy": EFFICACY_KEYWORDS,
        "safety": SAFETY_KEYWORDS,
        "baseline": BASELINE_KEYWORDS,
        "exposure": EXPOSURE_KEYWORDS,
    }
    for keyword in keyword_map[domain]:
        if contains_keyword(column, keyword):
            hits.append(keyword)
    if domain == "efficacy" and values & RESPONSE_VALUES:
        hits.append("RECIST/response-like values")
    if not hits:
        return f"Matches {domain} table context."
    return "Matches " + ", ".join(hits[:5]) + "."


def scan_quality(table: Table) -> list[dict[str, Any]]:
    issues: list[dict[str, Any]] = []
    df = table.df
    if df.empty:
        return [{"severity": "high", "issue": "empty_table", "detail": "Table has no parsed rows or columns."}]
    duplicate_rows = int(df.duplicated().sum())
    if duplicate_rows:
        issues.append(
            {
                "severity": "medium",
                "issue": "duplicate_rows",
                "detail": f"{duplicate_rows} fully duplicated rows.",
            }
        )
    for column in df.columns:
        profile = column_profile(df, column)
        if profile["missing_rate"] >= 0.8:
            issues.append(
                {
                    "severity": "high" if profile["missing_rate"] >= 0.95 else "medium",
                    "issue": "high_missingness",
                    "column": column,
                    "detail": f"Missing rate {profile['missing_rate']:.1%}.",
                }
            )
        if profile["type"] == "categorical" and profile["unique_count"] > 0:
            values = series_as_str(df[column]).astype(str)
            normalized = values.map(lambda v: normalize_category(v))
            raw_unique = set(values.tolist())
            norm_unique = set(normalized.tolist())
            if len(raw_unique) > len(norm_unique) and len(raw_unique) <= 50:
                issues.append(
                    {
                        "severity": "low",
                        "issue": "category_format_variants",
                        "column": column,
                        "detail": "Category values differ only by case, spaces, punctuation, or full-width variants.",
                    }
                )
        if profile["type"] in {"numeric", "ordinal_or_numeric_category"}:
            nums = pd.to_numeric(df[column], errors="coerce").dropna()
            if len(nums) >= 8:
                nums = nums.astype(float)
                q1, q3 = nums.quantile([0.25, 0.75])
                iqr = q3 - q1
                if iqr > 0:
                    outliers = nums[(nums < q1 - 3 * iqr) | (nums > q3 + 3 * iqr)]
                    if len(outliers) > 0:
                        issues.append(
                            {
                                "severity": "low",
                                "issue": "numeric_outliers",
                                "column": column,
                                "detail": f"{len(outliers)} values outside 3*IQR range.",
                            }
                        )
        if profile["type"] == "date":
            parsed = pd.to_datetime(df[column], errors="coerce")
            if parsed.notna().sum() > 0:
                future = int((parsed > pd.Timestamp.today() + pd.Timedelta(days=1)).sum())
                if future:
                    issues.append(
                        {
                            "severity": "medium",
                            "issue": "future_dates",
                            "column": column,
                            "detail": f"{future} dates are later than today.",
                        }
                    )
    return issues[:100]


def normalize_category(value: Any) -> str:
    text = normalize_text(value).lower()
    text = text.replace("　", " ")
    text = re.sub(r"[\s_\-，,。.;；:/\\|]+", "", text)
    return text


def summarize_tables(tables: list[Table]) -> list[dict[str, Any]]:
    summaries = []
    for table in tables:
        profiles = [column_profile(table.df, column) for column in table.df.columns]
        summaries.append(
            {
                "table": table.table_id,
                "source_file": str(table.source_file),
                "sheet_name": table.sheet_name,
                "rows": int(table.df.shape[0]),
                "columns": int(table.df.shape[1]),
                "read_notes": table.read_notes,
                "roles": infer_table_roles(table.df),
                "columns_profile": profiles,
                "quality_issues": scan_quality(table),
            }
        )
    return summaries


def cramers_v(confusion: pd.DataFrame) -> float | None:
    if scipy_stats is None:
        return None
    if confusion.empty:
        return None
    chi2 = scipy_stats.chi2_contingency(confusion, correction=False)[0]
    n = confusion.to_numpy().sum()
    if n == 0:
        return None
    r, k = confusion.shape
    denom = n * (min(k - 1, r - 1) or 1)
    return safe_float(math.sqrt(chi2 / denom))


def categorical_association(x: pd.Series, y: pd.Series) -> dict[str, Any] | None:
    data = pd.DataFrame({"x": x, "y": y}).dropna()
    if len(data) < 6:
        return None
    data["x"] = data["x"].astype(str)
    data["y"] = data["y"].astype(str)
    if data["x"].nunique() < 2 or data["y"].nunique() < 2:
        return None
    if data["x"].nunique() > 30 or data["y"].nunique() > 30:
        return None
    table = pd.crosstab(data["x"], data["y"])
    result: dict[str, Any] = {
        "method": "chi-square_or_fisher_for_categorical",
        "n": int(len(data)),
        "x_levels": int(data["x"].nunique()),
        "y_levels": int(data["y"].nunique()),
    }
    if scipy_stats is not None:
        try:
            chi2, pvalue, _, expected = scipy_stats.chi2_contingency(table)
            result["p_value"] = safe_float(pvalue)
            result["effect_size_cramers_v"] = cramers_v(table)
            if (expected < 5).mean() > 0.2:
                result["caution"] = "Many expected counts are <5; use exact methods or collapse sparse categories."
        except Exception as exc:
            result["test_error"] = str(exc)
    else:
        result["caution"] = "Install scipy to compute p-values."
    return result


def numeric_vs_categorical(x: pd.Series, y: pd.Series) -> dict[str, Any] | None:
    data = pd.DataFrame({"x": pd.to_numeric(x, errors="coerce"), "y": y}).dropna()
    data["x"] = data["x"].astype(float)
    if len(data) < 6 or data["x"].nunique() < 2 or data["y"].nunique() < 2:
        return None
    data["y"] = data["y"].astype(str)
    if data["y"].nunique() > 20:
        return None
    result: dict[str, Any] = {
        "method": "rank_sum_or_kruskal_for_numeric_by_group",
        "n": int(len(data)),
        "groups": int(data["y"].nunique()),
        "group_medians": {
            str(k): safe_float(v) for k, v in data.groupby("y")["x"].median().sort_index().to_dict().items()
        },
    }
    if scipy_stats is not None:
        groups = [grp["x"].to_numpy() for _, grp in data.groupby("y") if len(grp) > 0]
        try:
            if len(groups) == 2:
                stat, pvalue = scipy_stats.mannwhitneyu(groups[0], groups[1], alternative="two-sided")
                result["p_value"] = safe_float(pvalue)
                result["test"] = "Mann-Whitney U"
            elif len(groups) > 2:
                stat, pvalue = scipy_stats.kruskal(*groups)
                result["p_value"] = safe_float(pvalue)
                result["test"] = "Kruskal-Wallis"
        except Exception as exc:
            result["test_error"] = str(exc)
    else:
        result["caution"] = "Install scipy to compute p-values."
    return result


def numeric_correlation(x: pd.Series, y: pd.Series) -> dict[str, Any] | None:
    data = pd.DataFrame(
        {"x": pd.to_numeric(x, errors="coerce"), "y": pd.to_numeric(y, errors="coerce")}
    ).dropna()
    data["x"] = data["x"].astype(float)
    data["y"] = data["y"].astype(float)
    if len(data) < 6 or data["x"].nunique() < 2 or data["y"].nunique() < 2:
        return None
    result: dict[str, Any] = {"method": "spearman_correlation", "n": int(len(data))}
    if scipy_stats is not None:
        try:
            rho, pvalue = scipy_stats.spearmanr(data["x"], data["y"])
            result["spearman_rho"] = safe_float(rho)
            result["p_value"] = safe_float(pvalue)
        except Exception as exc:
            result["test_error"] = str(exc)
    else:
        result["caution"] = "Install scipy to compute correlations."
    return result


def association_strength(result: dict[str, Any]) -> float:
    if "effect_size_cramers_v" in result and result["effect_size_cramers_v"] is not None:
        return abs(float(result["effect_size_cramers_v"]))
    if "spearman_rho" in result and result["spearman_rho"] is not None:
        return abs(float(result["spearman_rho"]))
    medians = result.get("group_medians")
    if isinstance(medians, dict) and len(medians) >= 2:
        vals = [v for v in medians.values() if v is not None]
        if len(vals) >= 2:
            return abs(max(vals) - min(vals)) / (abs(np.nanmedian(vals)) + 1e-9)
    pvalue = result.get("p_value")
    if pvalue is not None:
        return max(0.0, -math.log10(max(float(pvalue), 1e-300)) / 10)
    return 0.0


def explore_within_table_associations(
    tables: list[Table], endpoint_candidates: list[dict[str, Any]], max_pairs: int
) -> list[dict[str, Any]]:
    endpoints_by_table: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for endpoint in endpoint_candidates:
        if endpoint["domain"] not in {"efficacy", "safety"} and endpoint["score"] < 4:
            continue
        endpoints_by_table[endpoint["table"]].append(endpoint)
    findings: list[dict[str, Any]] = []
    seen_pairs: set[tuple[str, str, str]] = set()
    for table in tables:
        if table.table_id not in endpoints_by_table:
            continue
        profiles = {column: column_profile(table.df, column) for column in table.df.columns}
        for endpoint in endpoints_by_table[table.table_id][:12]:
            y_col = endpoint["column"]
            y_type = endpoint["type"]
            for x_col in table.df.columns:
                if x_col == y_col:
                    continue
                pair_key = (table.table_id, *sorted([x_col, y_col]))
                if pair_key in seen_pairs:
                    continue
                if infer_name_is_identifier(x_col) or infer_name_is_identifier(y_col):
                    continue
                x_profile = profiles[x_col]
                if x_profile["missing_rate"] > 0.6 or endpoint["missing_rate"] > 0.6:
                    continue
                x_type = x_profile["type"]
                result = None
                if x_type in {"categorical", "ordinal_or_numeric_category"} and y_type in {
                    "categorical",
                    "ordinal_or_numeric_category",
                }:
                    result = categorical_association(table.df[x_col], table.df[y_col])
                elif x_type in {"numeric", "ordinal_or_numeric_category"} and y_type in {
                    "categorical",
                    "ordinal_or_numeric_category",
                }:
                    result = numeric_vs_categorical(table.df[x_col], table.df[y_col])
                elif x_type in {"categorical", "ordinal_or_numeric_category"} and y_type == "numeric":
                    result = numeric_vs_categorical(table.df[y_col], table.df[x_col])
                    if result:
                        result["method"] += "_endpoint_numeric"
                elif x_type == "numeric" and y_type == "numeric":
                    result = numeric_correlation(table.df[x_col], table.df[y_col])
                if result:
                    seen_pairs.add(pair_key)
                    result.update(
                        {
                            "table": table.table_id,
                            "candidate_predictor": x_col,
                            "candidate_endpoint": y_col,
                            "endpoint_domain": endpoint["domain"],
                            "predictor_type": x_type,
                            "endpoint_type": y_type,
                            "missing_rate_predictor": x_profile["missing_rate"],
                            "missing_rate_endpoint": endpoint["missing_rate"],
                            "strength_rank": association_strength(result),
                            "interpretation_guardrail": "Exploratory association only; do not infer causality without protocol-defined analysis and confounding control.",
                        }
                    )
                    findings.append(result)
    findings.sort(
        key=lambda item: (
            item.get("strength_rank", 0),
            -1 if item.get("p_value") is None else -float(item.get("p_value", 1)),
            item.get("n", 0),
        ),
        reverse=True,
    )
    return findings[:max_pairs]


def infer_name_is_identifier(column: str) -> bool:
    if keyword_score(column, LOW_PRIORITY_ID_KEYWORDS) > 0:
        return True
    return keyword_score(column, STRONG_ID_KEYWORDS) > 0 or lowercase_name(column) in {
        "usubjid",
        "subjid",
        "subject id",
        "patient id",
        "pid",
        "受试者编号",
        "患者编号",
    }


def recommend_charts(
    table_summaries: list[dict[str, Any]],
    endpoint_candidates: list[dict[str, Any]],
    associations: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    charts: list[dict[str, Any]] = []
    if relationships:
        charts.append(
            {
                "chart": "table_relationship_network",
                "purpose": "Show candidate joins across files/sheets before merging.",
                "inputs": ["candidate_relationships"],
            }
        )
    if any(summary["quality_issues"] for summary in table_summaries):
        charts.append(
            {
                "chart": "missingness_heatmap",
                "purpose": "Reveal fields or records with systematic missingness.",
                "inputs": ["table columns by missing rate"],
            }
        )
    domains = {endpoint["domain"] for endpoint in endpoint_candidates}
    if "efficacy" in domains:
        charts.extend(
            [
                {
                    "chart": "waterfall_plot",
                    "purpose": "Show best percentage tumor burden change per subject when lesion-change data exist.",
                    "inputs": ["subject id", "best percent change", "response category"],
                },
                {
                    "chart": "spider_plot",
                    "purpose": "Show longitudinal tumor burden change when repeated assessments exist.",
                    "inputs": ["subject id", "visit/date", "percent change"],
                },
                {
                    "chart": "swimmer_plot",
                    "purpose": "Show treatment duration, response timing, progression, and censoring.",
                    "inputs": ["subject id", "treatment start/end", "response/progression dates"],
                },
                {
                    "chart": "kaplan_meier_curve",
                    "purpose": "Show PFS/OS-like time-to-event endpoints when event and censoring fields exist.",
                    "inputs": ["time", "event", "stratification variable"],
                },
            ]
        )
    if "safety" in domains:
        charts.extend(
            [
                {
                    "chart": "adverse_event_bar_chart",
                    "purpose": "Rank AE/SAE terms by incidence and grade.",
                    "inputs": ["subject id", "AE term", "grade", "seriousness"],
                },
                {
                    "chart": "laboratory_shift_plot",
                    "purpose": "Show baseline-to-worst or visit-level lab changes.",
                    "inputs": ["subject id", "visit/date", "lab parameter", "value/grade"],
                },
            ]
        )
    if associations:
        charts.extend(
            [
                {
                    "chart": "association_heatmap",
                    "purpose": "Compare exploratory association strength between candidate predictors and endpoints.",
                    "inputs": ["associations.strength_rank"],
                },
                {
                    "chart": "subgroup_forest_plot",
                    "purpose": "Summarize endpoint differences across clinically meaningful subgroups.",
                    "inputs": ["endpoint", "subgroup", "effect size", "confidence interval"],
                },
            ]
        )
    if "baseline" in domains or associations:
        charts.append(
            {
                "chart": "baseline_balance_table_or_love_plot",
                "purpose": "Compare baseline characteristics across response, treatment, or subgroup categories.",
                "inputs": ["baseline variables", "group variable"],
            }
        )
    return dedupe_charts(charts)


def dedupe_charts(charts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen = set()
    result = []
    for chart in charts:
        name = chart["chart"]
        if name not in seen:
            seen.add(name)
            result.append(chart)
    return result


def write_basic_figures(
    output_dir: Path,
    tables: list[Table],
    endpoint_candidates: list[dict[str, Any]],
    associations: list[dict[str, Any]],
) -> list[str]:
    if plt is None:
        return []
    figures_dir = output_dir / "figures"
    figures_dir.mkdir(parents=True, exist_ok=True)
    outputs: list[str] = []
    missing_rows = []
    for table in tables:
        for column in table.df.columns:
            missing_rows.append(
                {
                    "table": table.table_id,
                    "column": column[:60],
                    "missing_rate": table.df[column].isna().mean(),
                }
            )
    if missing_rows:
        miss_df = pd.DataFrame(missing_rows).sort_values("missing_rate", ascending=False).head(40)
        fig, ax = plt.subplots(figsize=(10, max(4, len(miss_df) * 0.18)))
        ax.barh(range(len(miss_df)), miss_df["missing_rate"])
        ax.set_yticks(range(len(miss_df)))
        ax.set_yticklabels((miss_df["table"] + " | " + miss_df["column"]).tolist(), fontsize=7)
        ax.invert_yaxis()
        ax.set_xlabel("Missing rate")
        ax.set_title("Top Missing Fields")
        fig.tight_layout()
        path = figures_dir / "missing_rate_top_fields.png"
        fig.savefig(path, dpi=160)
        plt.close(fig)
        outputs.append(str(path))
    if associations:
        assoc_df = pd.DataFrame(associations).head(30)
        labels = (
            assoc_df["table"].astype(str)
            + " | "
            + assoc_df["candidate_predictor"].astype(str).str.slice(0, 30)
            + " -> "
            + assoc_df["candidate_endpoint"].astype(str).str.slice(0, 30)
        )
        fig, ax = plt.subplots(figsize=(10, max(4, len(assoc_df) * 0.22)))
        ax.barh(range(len(assoc_df)), assoc_df["strength_rank"].astype(float))
        ax.set_yticks(range(len(assoc_df)))
        ax.set_yticklabels(labels.tolist(), fontsize=7)
        ax.invert_yaxis()
        ax.set_xlabel("Exploratory strength rank")
        ax.set_title("Top Exploratory Associations")
        fig.tight_layout()
        path = figures_dir / "top_associations.png"
        fig.savefig(path, dpi=160)
        plt.close(fig)
        outputs.append(str(path))
    return outputs


def make_markdown_report(report: dict[str, Any]) -> str:
    lines = [
        "# Clinical Trial Data Exploration Report",
        "",
        "This is an exploratory, hypothesis-generating report. Confirm candidate endpoints, join keys, and data handling decisions with the user before producing final analyses.",
        "",
        "## Tables",
    ]
    for table in report["tables"]:
        role_text = ", ".join(f"{r['role']}({r['score']})" for r in table["roles"]) or "unknown"
        lines.append(f"- `{table['table']}`: {table['rows']} rows, {table['columns']} columns; roles: {role_text}")
    lines.extend(["", "## Candidate Endpoints And Focus Variables"])
    if report["candidate_endpoints"]:
        for item in report["candidate_endpoints"][:30]:
            lines.append(
                f"- `{item['table']}` / `{item['column']}`: {item['domain']}, type={item['type']}, missing={item['missing_rate']:.1%}; {item['why']}"
            )
    else:
        lines.append("- No strong candidate endpoints detected; ask the user which fields matter clinically.")
    lines.extend(["", "## Candidate Join Keys"])
    for table, candidates in report["candidate_id_columns"].items():
        top = candidates[:5]
        if not top:
            lines.append(f"- `{table}`: no obvious key candidates.")
            continue
        labels = [
            f"`{c['column']}` score={c['score']} unique={c['unique_count']} missing={c['missing_rate']:.1%}"
            for c in top
        ]
        lines.append(f"- `{table}`: " + "; ".join(labels))
    lines.extend(["", "## Candidate Relationships"])
    if report["candidate_relationships"]:
        for rel in report["candidate_relationships"][:20]:
            lines.append(
                f"- `{rel['left_table']}`.`{rel['left_column']}` <-> `{rel['right_table']}`.`{rel['right_column']}`: overlap={rel['overlap_count']}, confidence={rel['confidence']}"
            )
    else:
        lines.append("- No cross-table relationships exceeded the heuristic threshold.")
    lines.extend(["", "## Data Quality Issues"])
    any_issue = False
    for table in report["tables"]:
        for issue in table["quality_issues"][:20]:
            any_issue = True
            column = f" `{issue.get('column')}`" if issue.get("column") else ""
            lines.append(f"- `{table['table']}`{column}: [{issue['severity']}] {issue['issue']} - {issue['detail']}")
    if not any_issue:
        lines.append("- No major heuristic data quality issues detected.")
    lines.extend(["", "## Exploratory Associations"])
    if report["exploratory_associations"]:
        for item in report["exploratory_associations"][:30]:
            pvalue = item.get("p_value")
            p_text = f", p={pvalue}" if pvalue is not None else ""
            lines.append(
                f"- `{item['table']}`: `{item['candidate_predictor']}` vs `{item['candidate_endpoint']}` using {item['method']} (n={item['n']}{p_text}, strength={item['strength_rank']:.3g})."
            )
    else:
        lines.append("- No within-table associations were eligible under current heuristics.")
    lines.extend(["", "## Recommended Charts"])
    for chart in report["recommended_charts"]:
        lines.append(f"- `{chart['chart']}`: {chart['purpose']}")
    if report.get("generated_figures"):
        lines.extend(["", "## Generated Figures"])
        for figure in report["generated_figures"]:
            lines.append(f"- `{figure}`")
    lines.extend(
        [
            "",
            "## Suggested Next User Confirmation",
            "- Confirm whether comprehensive exploration should remain the default scope or whether the user wants efficacy, safety, baseline, or exposure prioritized.",
            "- Confirm the primary endpoint/focus variables and whether RECIST/ORR/PFS/OS definitions match the protocol.",
            "- Confirm join keys before merging tables; do not use patient name unless the user explicitly approves it.",
            "- Confirm how to handle missing values, duplicate records, inconsistent categories, outliers, and visit/date conflicts.",
        ]
    )
    return "\n".join(lines) + "\n"


def write_csv_outputs(output_dir: Path, report: dict[str, Any]) -> None:
    rows = []
    for table in report["tables"]:
        for col in table["columns_profile"]:
            rows.append({"table": table["table"], **col})
    if rows:
        pd.DataFrame(rows).to_csv(output_dir / "column_profiles.csv", index=False)
    endpoint_rows = report["candidate_endpoints"]
    if endpoint_rows:
        pd.DataFrame(endpoint_rows).to_csv(output_dir / "candidate_endpoints.csv", index=False)
    relationship_rows = report["candidate_relationships"]
    if relationship_rows:
        pd.DataFrame(relationship_rows).to_csv(output_dir / "candidate_relationships.csv", index=False)
    assoc_rows = report["exploratory_associations"]
    if assoc_rows:
        pd.DataFrame(assoc_rows).to_csv(output_dir / "exploratory_associations.csv", index=False)
    quality_rows = []
    for table in report["tables"]:
        for issue in table["quality_issues"]:
            quality_rows.append({"table": table["table"], **issue})
    if quality_rows:
        pd.DataFrame(quality_rows).to_csv(output_dir / "data_quality_issues.csv", index=False)


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Explore clinical trial CSV/Excel datasets and emit candidate endpoints, joins, quality checks, associations, and chart recommendations."
    )
    parser.add_argument("inputs", nargs="+", help="CSV, TSV, XLS, XLSX, or XLSM files to explore.")
    parser.add_argument(
        "-o",
        "--output-dir",
        default="clinical_trial_exploration_output",
        help="Directory for report outputs.",
    )
    parser.add_argument(
        "--max-header-rows",
        type=int,
        default=4,
        help="Maximum number of top rows to test as multi-row headers.",
    )
    parser.add_argument(
        "--max-associations",
        type=int,
        default=80,
        help="Maximum number of exploratory association results to report.",
    )
    parser.add_argument(
        "--no-figures",
        action="store_true",
        help="Skip generation of basic PNG figures.",
    )
    return parser.parse_args(argv)


def main(argv: list[str]) -> int:
    args = parse_args(argv)
    paths = [Path(value).expanduser().resolve() for value in args.inputs]
    output_dir = Path(args.output_dir).expanduser().resolve()
    output_dir.mkdir(parents=True, exist_ok=True)
    tables = read_inputs(paths, max_header_rows=max(1, args.max_header_rows))
    table_summaries = summarize_tables(tables)
    id_candidates = detect_candidate_id_columns(tables)
    relationships = infer_relationships(tables, id_candidates)
    endpoint_candidates = infer_endpoint_candidates(tables)
    associations = explore_within_table_associations(tables, endpoint_candidates, args.max_associations)
    recommended_charts = recommend_charts(table_summaries, endpoint_candidates, associations, relationships)
    report: dict[str, Any] = {
        "input_files": [str(path) for path in paths],
        "tables": table_summaries,
        "candidate_id_columns": id_candidates,
        "candidate_relationships": relationships,
        "candidate_endpoints": endpoint_candidates,
        "exploratory_associations": associations,
        "recommended_charts": recommended_charts,
        "dependency_notes": {
            "scipy_available": scipy_stats is not None,
            "matplotlib_available": plt is not None,
        },
    }
    generated_figures = [] if args.no_figures else write_basic_figures(output_dir, tables, endpoint_candidates, associations)
    report["generated_figures"] = generated_figures
    with (output_dir / "exploration_report.json").open("w", encoding="utf-8") as handle:
        json.dump(report, handle, ensure_ascii=False, indent=2)
    write_csv_outputs(output_dir, report)
    (output_dir / "exploration_report.md").write_text(make_markdown_report(report), encoding="utf-8")
    print(f"Wrote exploration report to: {output_dir}")
    print(f"Markdown: {output_dir / 'exploration_report.md'}")
    print(f"JSON: {output_dir / 'exploration_report.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
