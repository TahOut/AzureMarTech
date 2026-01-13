import csv
import json
from pathlib import Path
from datetime import datetime
from statistics import mean
from typing import List, Union, Optional

PathLike = Union[str, Path]


def _to_path(p: PathLike) -> Path:
    return Path(p)


def _try_parse_datetime(value: str) -> Optional[datetime]:
    if not value or value.strip() == "":
        return None
    value = value.strip()
    # Try common formats, fallback to fromisoformat
    fmts = [
        "%Y-%m-%d %H:%M:%S",
        "%Y-%m-%dT%H:%M:%S",
        "%Y-%m-%d",
        "%Y/%m/%d %H:%M:%S",
        "%Y/%m/%d",
    ]
    for f in fmts:
        try:
            return datetime.strptime(value, f)
        except Exception:
            continue
    try:
        # Python's fromisoformat handles many ISO variants
        return datetime.fromisoformat(value)
    except Exception:
        return None


def _infer_type_for_values(values: List[str]) -> str:
    # Try int -> float -> datetime -> string
    saw_any = False
    can_be_int = True
    can_be_float = True
    can_be_datetime = True
    for v in values:
        if v is None:
            continue
        s = v.strip()
        if s == "":
            continue
        saw_any = True
        if can_be_int:
            try:
                int(s)
            except Exception:
                can_be_int = False
        if can_be_float:
            try:
                float(s)
            except Exception:
                can_be_float = False
        if can_be_datetime:
            if _try_parse_datetime(s) is None:
                can_be_datetime = False
    if not saw_any:
        return "string"
    if can_be_int:
        return "int"
    if can_be_float:
        return "float"
    if can_be_datetime:
        return "datetime"
    return "string"


class GoogleAnalyticsPlugin:
    """Google Analytics style plugin implementing bronze/silver/gold stages.

    Methods accept Path-like arguments (str or pathlib.Path). Only standard
    library is used.
    """

    def __init__(self):
        self.name = "google_analytics"

    def ingest_raw(self, source_paths: List[PathLike], raw_base: PathLike) -> List[str]:
        """Copy CSV files into raw/<name>/ and write companion .schema.json files.

        Returns list of written CSV paths as strings.
        """
        raw_base = _to_path(raw_base)
        out_dir = raw_base / self.name
        out_dir.mkdir(parents=True, exist_ok=True)
        written: List[str] = []
        for sp in source_paths:
            src = _to_path(sp)
            if not src.exists():
                print(f"Source not found, skipping: {src}")
                continue
            # Only process CSV files
            if src.suffix.lower() != ".csv":
                print(f"Skipping non-csv: {src}")
                continue
            dst = out_dir / src.name
            # Copy file content
            with src.open("r", newline="") as inf, dst.open("w", newline="") as outf:
                data = inf.read()
                outf.write(data)
            written.append(str(dst))
            # Build schema by sampling up to first 100 rows
            with dst.open("r", newline="") as f:
                reader = csv.reader(f)
                try:
                    headers = next(reader)
                except StopIteration:
                    headers = []
                samples = {h: [] for h in headers}
                count = 0
                for row in reader:
                    if count >= 100:
                        break
                    for i, h in enumerate(headers):
                        val = row[i] if i < len(row) else ""
                        samples[h].append(val)
                    count += 1
            types = {h: _infer_type_for_values(samples.get(h, [])) for h in headers}
            schema = {"columns": headers, "types": types}
            schema_path = dst.with_suffix(dst.suffix + ".schema.json")
            with schema_path.open("w", encoding="utf-8") as sf:
                json.dump(schema, sf, indent=2)
            print(f"Ingested {dst} and wrote schema {schema_path}")
        return written

    def _load_schema_for_file(self, csv_path: Path) -> dict:
        schema_path = csv_path.with_suffix(csv_path.suffix + ".schema.json")
        if schema_path.exists():
            try:
                with schema_path.open("r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        # Fallback: infer from file content
        with csv_path.open("r", newline="") as f:
            reader = csv.reader(f)
            try:
                headers = next(reader)
            except StopIteration:
                headers = []
            samples = {h: [] for h in headers}
            count = 0
            for row in reader:
                if count >= 100:
                    break
                for i, h in enumerate(headers):
                    val = row[i] if i < len(row) else ""
                    samples[h].append(val)
                count += 1
        types = {h: _infer_type_for_values(samples.get(h, [])) for h in headers}
        return {"columns": headers, "types": types}

    def transform_silver(self, raw_base: PathLike, silver_base: PathLike) -> List[str]:
        """Read raw CSVs, enforce schema, normalize types, deduplicate, and write to silver layer.

        Returns list of written CSV paths as strings.
        """
        raw_base = _to_path(raw_base) / self.name
        silver_base = _to_path(silver_base) / self.name
        silver_base.mkdir(parents=True, exist_ok=True)
        written: List[str] = []
        if not raw_base.exists():
            print(f"No raw data directory: {raw_base}")
            return written
        for csv_path in sorted(raw_base.glob("*.csv")):
            schema = self._load_schema_for_file(csv_path)
            headers = schema.get("columns", [])
            types = schema.get("types", {})
            rows_out = []
            seen = set()
            with csv_path.open("r", newline="") as f:
                reader = csv.DictReader(f)
                # Preserve header order from schema if present, else use reader.fieldnames
                fieldnames = headers if headers else (reader.fieldnames or [])
                for raw_row in reader:
                    # Build ordered row dict
                    row = {k: (raw_row.get(k, "") if raw_row.get(k, None) is not None else "") for k in fieldnames}
                    # Require customer_id and session_id present (both non-empty)
                    cust = row.get("customer_id", "").strip()
                    sess = row.get("session_id", "").strip()
                    if cust == "" or sess == "":
                        # drop row
                        continue
                    # Apply schema conversions
                    for col in fieldnames:
                        val = row.get(col, "")
                        t = types.get(col, None)
                        lower_col = col.lower()
                        if ("date" in lower_col) or ("timestamp" in lower_col):
                            dt = _try_parse_datetime(val)
                            if dt is None:
                                row[col] = ""
                            else:
                                # If time is midnight and original had no time, write YYYY-MM-DD, else full datetime
                                if dt.hour == 0 and dt.minute == 0 and dt.second == 0 and " " not in val and "T" not in val:
                                    row[col] = dt.date().isoformat()
                                else:
                                    row[col] = dt.replace(microsecond=0).isoformat(sep="T")
                        elif t == "int":
                            try:
                                if val is None or str(val).strip() == "":
                                    row[col] = ""
                                else:
                                    row[col] = str(int(float(str(val).strip())))
                            except Exception:
                                row[col] = ""
                        elif t == "float":
                            try:
                                if val is None or str(val).strip() == "":
                                    row[col] = ""
                                else:
                                    row[col] = str(float(str(val).strip()))
                            except Exception:
                                row[col] = ""
                        else:
                            # leave as-is (string)
                            if val is None:
                                row[col] = ""
                            else:
                                row[col] = str(val)
                    # Deduplicate by (customer_id, session_id, booking_date_attempted) if those fields exist
                    key_parts = []
                    key_fields = ["customer_id", "session_id", "booking_date_attempted"]
                    for kf in key_fields:
                        if kf in fieldnames:
                            key_parts.append(row.get(kf, ""))
                        else:
                            key_parts.append("")
                    key = tuple(key_parts)
                    if key in seen:
                        continue
                    seen.add(key)
                    rows_out.append(row)
            # Write silver CSV
            out_path = silver_base / csv_path.name
            with out_path.open("w", newline="") as outf:
                writer = csv.DictWriter(outf, fieldnames=fieldnames, extrasaction='ignore')
                writer.writeheader()
                for r in rows_out:
                    writer.writerow(r)
            written.append(str(out_path))
            print(f"Wrote silver file: {out_path} (rows={len(rows_out)})")
        return written

    def build_gold(self, silver_base: PathLike, gold_base: PathLike) -> str:
        """Aggregate silver CSVs to produce customer-level aggregates in gold layer.

        Returns path to produced customers_aggregates.csv (string).
        """
        silver_base = _to_path(silver_base) / self.name
        gold_dir = _to_path(gold_base) / self.name
        gold_dir.mkdir(parents=True, exist_ok=True)
        customer = {}
        if not silver_base.exists():
            print(f"No silver data directory: {silver_base}")
        for csv_path in sorted(silver_base.glob("*.csv")):
            with csv_path.open("r", newline="") as f:
                reader = csv.DictReader(f)
                for row in reader:
                    cid = (row.get("customer_id") or "").strip()
                    if cid == "":
                        continue
                    sid = (row.get("session_id") or "").strip()
                    # time_on_site_minutes
                    tos = row.get("time_on_site_minutes", "")
                    try:
                        tos_v = float(tos) if tos not in (None, "") else None
                    except Exception:
                        tos_v = None
                    # abandoned_price
                    ap = row.get("abandoned_price", "")
                    try:
                        ap_v = float(ap) if ap not in (None, "") else 0.0
                    except Exception:
                        ap_v = 0.0
                    entry = customer.setdefault(cid, {"sessions": set(), "tos": [], "abandoned": 0.0})
                    if sid:
                        entry["sessions"].add(sid)
                    if tos_v is not None:
                        entry["tos"].append(tos_v)
                    entry["abandoned"] += ap_v
        # Build output rows
        rows = []
        for cid in sorted(customer.keys()):
            entry = customer[cid]
            sessions_count = len(entry["sessions"])
            avg_tos = float(mean(entry["tos"])) if entry["tos"] else 0.0
            total_abandoned = float(entry["abandoned"]) if entry["abandoned"] else 0.0
            rows.append({
                "customer_id": cid,
                "sessions_count": str(sessions_count),
                "avg_time_on_site_minutes": f"{avg_tos}",
                "total_abandoned_price": f"{total_abandoned}",
            })
        out_path = gold_dir / "customers_aggregates.csv"
        with out_path.open("w", newline="") as outf:
            fieldnames = ["customer_id", "sessions_count", "avg_time_on_site_minutes", "total_abandoned_price"]
            writer = csv.DictWriter(outf, fieldnames=fieldnames)
            writer.writeheader()
            for r in rows:
                writer.writerow(r)
        print(f"Wrote gold aggregates: {out_path} (customers={len(rows)})")
        return str(out_path)
