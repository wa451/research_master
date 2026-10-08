"""Offline human-rating infrastructure. No extractor, scorer, or network imports."""

from __future__ import annotations

import csv
import hashlib
import html
import itertools
import json
import random
import re
import statistics
from collections import Counter, defaultdict
from pathlib import Path

CRITERIA = (
    "adl_correctness", "rationale_faithfulness", "relevance",
    "interpretability", "usefulness",
)
RATING_COLUMNS = ("anonymous_id", "rater_id", *CRITERIA, "comment")
PUBLIC_FIELDS = (
    "time_band", "state_sequence", "sensor_state_context",
    "pattern_name", "adl_sequence", "rationale",
)
TIME_BANDS = ("Morning", "Daytime", "Night", "Midnight")
CANNOT_JUDGE = "Cannot judge"
LEAK_PATTERN = re.compile(
    r"\b(?:gpt|claude|sol|fable\s*5|fable5|anthropic|openai|bedrock|proposed|llm[_ -]?only|"
    r"direct[_ -]?log|internal[_ -]?metric|f1|precision|recall|jaccard|success|failure)\b|提案手法|成功|失敗|"
    r"\brun\s*[_#:= -]*\d+", re.IGNORECASE,
)


def sha256(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def write_json(path, value):
    with Path(path).open("x", encoding="utf-8") as handle:
        json.dump(value, handle, ensure_ascii=False, indent=2, allow_nan=False)
        handle.write("\n")


def write_csv(path, columns, rows):
    with Path(path).open("x", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(rows)


def text_list(value, name):
    if not isinstance(value, list) or not all(isinstance(x, str) and x.strip() for x in value):
        raise ValueError(f"{name} must be an array of nonempty strings")
    return list(value)  # Preserve generated ordering/spelling, including unknown ADLs.


def first(item, keys, default=None):
    for key in keys:
        if key in item:
            return item[key]
    return default


def pattern_records(payload):
    """Read merged Full or flat Strict schemas without ADL normalization."""
    if isinstance(payload, dict):
        payload = payload.get("patterns")
    if not isinstance(payload, list):
        raise ValueError("pattern JSON must be a list or {'patterns': [...]} object")
    for index, item in enumerate(payload):
        if not isinstance(item, dict):
            raise ValueError(f"pattern {index} must be an object")
        interpretations = item.get("time_band_interpretations")
        if interpretations is not None:
            if not isinstance(interpretations, dict) or not interpretations:
                raise ValueError("time_band_interpretations must be a nonempty object")
            for band, body in sorted(interpretations.items()):
                if not isinstance(body, dict):
                    raise ValueError("time-band interpretation must be an object")
                yield index, band, item.get("sequence"), body
        else:
            yield index, first(item, ("time_band", "time_period")), None, item


def visible_record(band, fallback, body, context):
    if band not in TIME_BANDS:
        raise ValueError(f"explicit time band required: {band!r}")
    sequence = text_list(first(body, ("state_sequence", "sequence", "遷移のパターン", "遷移のシーケンス"), fallback), "state sequence")
    if not sequence:
        raise ValueError("empty state sequence")
    states = []
    for state in dict.fromkeys(sequence):
        entry = context.get("states", {}).get(state)
        if not isinstance(entry, dict):
            raise ValueError(f"missing sensor context: {state}")
        sensors = text_list(entry.get("active_sensors"), "active_sensors")
        description = entry.get("description", "")
        if not isinstance(description, str):
            raise ValueError("state description must be text")
        states.append({"state_id": state, "active_sensors": sensors, "description": description})
    evidence = text_list(context.get("time_bands", {}).get(band, {}).get("evidence"), "band evidence")
    name = first(body, ("pattern_name", "パターン名", "name"), "")
    rationale = first(body, ("rationale", "解釈の根拠", "根拠"), "")
    if not isinstance(name, str) or not isinstance(rationale, str):
        raise ValueError("pattern name and rationale must be strings")
    return {
        "time_band": band, "state_sequence": sequence,
        "sensor_state_context": {"states": states, "evidence": evidence},
        "pattern_name": name,
        "adl_sequence": text_list(first(body, ("adl_sequence", "ADL系列ラベル", "adl_labels"), []), "ADL sequence"),
        "rationale": rationale,
    }


def load_candidates(manifest_path):
    manifest_path = Path(manifest_path).resolve()
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if not isinstance(manifest, dict):
        raise ValueError("manifest must be an object")
    if manifest.get("final_patterns_confirmed") is not True or manifest.get("stn_boundary_corrected") is not True:
        raise ValueError("final patterns and STN boundary correction must be explicitly confirmed")
    if not isinstance(manifest.get("artifact_set_id"), str) or not manifest["artifact_set_id"].strip():
        raise ValueError("artifact_set_id required")
    sources = manifest.get("sources")
    if not isinstance(sources, list) or not sources:
        raise ValueError("nonempty sources required")
    for source in sources:
        if not isinstance(source, dict):
            raise ValueError("each source must be an object")
        for field in ("model", "method", "run_id", "pattern_path", "context_path"):
            if not isinstance(source.get(field), str) or not source[field].strip():
                raise ValueError(f"source requires nonempty string {field}")
    hidden_labels = sorted({source[field] for source in sources for field in ("model", "method")})
    records, hashes, seen_paths = [], {}, set()
    for source in sources:
        path = (manifest_path.parent / source["pattern_path"]).resolve()
        context_path = (manifest_path.parent / source["context_path"]).resolve()
        if path in seen_paths:
            raise ValueError(f"duplicate source path: {path}")
        seen_paths.add(path)
        hashes[str(path)] = sha256(path)
        hashes[str(context_path)] = sha256(context_path)
        context = json.loads(context_path.read_text(encoding="utf-8"))
        if not isinstance(context, dict) or not isinstance(context.get("states"), dict) or not isinstance(context.get("time_bands"), dict):
            raise ValueError("context requires states and time_bands objects")
        payload = json.loads(path.read_text(encoding="utf-8"))
        for index, band, fallback, body in pattern_records(payload):
            visible = visible_record(band, fallback, body, context)
            display = canonical(visible)
            # Reject instead of silently rewriting generated names/rationales.
            if LEAK_PATTERN.search(display) or any(
                re.search(r"(?<!\w)" + re.escape(label) + r"(?!\w)", display, re.IGNORECASE)
                for label in hidden_labels
            ):
                raise ValueError(f"potential blinding leak: {path}, record {index}, {band}; review input")
            records.append({
                "visible": visible,
                "provenance": {"model": source["model"], "method": source["method"],
                               "run_id": source["run_id"], "source_path": str(path),
                               "source_index": index, "time_band": band},
            })
    hashes[str(manifest_path)] = sha256(manifest_path)
    return records, {"artifact_set_id": manifest["artifact_set_id"], "input_sha256": hashes}


def balanced_sample(records, count, seed):
    """Greedy least-filled joint strata, without replacement of visible items."""
    if count < 1:
        raise ValueError("sample size must be positive")
    by_content, buckets = {}, defaultdict(set)
    for record in records:
        identity = canonical(record["visible"])
        by_content.setdefault(identity, {"visible": record["visible"], "aliases": {}})
        provenance = record["provenance"]
        by_content[identity]["aliases"][canonical(provenance)] = provenance
        buckets[(provenance["model"], provenance["method"], provenance["time_band"])].add(identity)
    if count > len(by_content):
        raise ValueError(f"requested {count} but only {len(by_content)} unique visible items; no oversampling")
    rng, counts, selected = random.Random(seed), Counter(), []
    remaining = set(by_content)
    while len(selected) < count:
        available = [key for key in sorted(buckets) if buckets[key] & remaining]
        minimum = min(counts[key] for key in available)
        key = rng.choice([key for key in available if counts[key] == minimum])
        identity = rng.choice(sorted(buckets[key] & remaining))
        aliases = sorted(by_content[identity]["aliases"].values(), key=canonical)
        chosen = rng.choice([alias for alias in aliases if (alias["model"], alias["method"], alias["time_band"]) == key])
        selected.append((by_content[identity]["visible"], chosen, aliases))
        counts[key] += 1
        remaining.remove(identity)
    rng.shuffle(selected)  # IDs/order must not reveal stratum selection order.
    public, private = [], []
    for i, (visible, chosen, aliases) in enumerate(selected, 1):
        anonymous_id = f"HE{i:05d}"
        public.append({"anonymous_id": anonymous_id, **{f: visible[f] for f in PUBLIC_FIELDS}})
        private.append({"anonymous_id": anonymous_id, **chosen, "duplicate_provenance": aliases})
    all_strata = itertools.product(sorted({k[0] for k in buckets}), sorted({k[1] for k in buckets}), TIME_BANDS)
    audit = [{"model": k[0], "method": k[1], "time_band": k[2],
              "available_unique": len(buckets[k]), "selected": counts[k]} for k in all_strata]
    return public, private, {"strata": audit, "input_records": len(records), "unique_visible_items": len(by_content), "sample_count": len(public), "seed": seed}


def render_items(items):
    cards = []
    for item in items:
        fields = "".join(f"<dt>{html.escape(field)}</dt><dd><pre>{html.escape(json.dumps(item[field], ensure_ascii=False, indent=2))}</pre></dd>" for field in PUBLIC_FIELDS)
        cards.append(f"<article><h2>{html.escape(item['anonymous_id'])}</h2><dl>{fields}</dl></article>")
    return '<!doctype html><html lang="ja"><meta charset="utf-8"><title>Human evaluation items</title><style>body{max-width:960px;margin:2em auto;font-family:sans-serif}article{border-top:1px solid #888;padding:1em}pre{white-space:pre-wrap;overflow-wrap:anywhere}dt{font-weight:bold}</style><h1>Human evaluation items</h1>' + "".join(cards) + "</html>"


def generate_package(manifest, output_dir, count, seed):
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"refusing existing output directory: {output_dir}")
    candidates, metadata = load_candidates(manifest)
    public, private, audit = balanced_sample(candidates, count, seed)
    output_dir.mkdir(parents=True, mode=0o700)
    public_dir, private_dir = output_dir / "public", output_dir / "private"
    public_dir.mkdir()
    private_dir.mkdir(mode=0o700)
    write_json(public_dir / "items.json", public)
    with (public_dir / "items.html").open("x", encoding="utf-8") as handle:
        handle.write(render_items(public))
    rows = [{column: (item["anonymous_id"] if column == "anonymous_id" else "") for column in RATING_COLUMNS} for item in public]
    write_csv(public_dir / "rating_template.csv", RATING_COLUMNS, rows)
    write_json(private_dir / "blind_key.json", private)
    write_json(private_dir / "sampling_metadata.json", {**metadata, **audit, "protocol": "human_infrastructure_v1", "llm_api_calls": 0, "sampling": "least-filled joint model/method/time_band strata; exact visible-content deduplication"})
    for path in private_dir.iterdir():
        path.chmod(0o600)


def parse_rating(value):
    value = value.strip()
    if not value:
        return None
    if value.casefold() == CANNOT_JUDGE.casefold():
        return CANNOT_JUDGE
    if value not in ("1", "2", "3", "4", "5"):
        raise ValueError(f"rating must be 1–5, blank, or {CANNOT_JUDGE!r}: {value!r}")
    return int(value)


def load_ratings(paths, item_ids):
    rows, seen = [], set()
    for path in paths:
        with Path(path).open(encoding="utf-8-sig", newline="") as handle:
            reader = csv.DictReader(handle)
            if reader.fieldnames != list(RATING_COLUMNS):
                raise ValueError(f"rating header must be {RATING_COLUMNS}: {path}")
            for line, raw in enumerate(reader, 2):
                if None in raw or any(value is None for value in raw.values()):
                    raise ValueError(f"malformed row: {path}:{line}")
                item, rater = raw["anonymous_id"].strip(), raw["rater_id"].strip()
                if item not in item_ids or not rater:
                    raise ValueError(f"unknown item or missing rater: {path}:{line}")
                if (item, rater) in seen:
                    raise ValueError(f"duplicate item/rater: {item}/{rater}")
                seen.add((item, rater))
                rows.append({"anonymous_id": item, "rater_id": rater, "comment": raw["comment"], **{c: parse_rating(raw[c]) for c in CRITERIA}})
    if not rows:
        raise ValueError("no rating rows; refusing to produce empty Human Evaluation results")
    return rows


def weighted_kappa(pairs):
    """Linear disagreement |a-b|/4, fixed ordinal scale 1..5."""
    n = len(pairs)
    if n < 2:
        return {"n_paired": n, "kappa": None, "status": "insufficient_pairs"}
    left, right = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    observed = sum(abs(a - b) / 4 for a, b in pairs) / n
    expected = sum(left[a] * right[b] * abs(a - b) / 4 for a in range(1, 6) for b in range(1, 6)) / (n * n)
    if expected == 0:
        return {"n_paired": n, "kappa": None, "status": "zero_expected_disagreement"}
    return {"n_paired": n, "kappa": 1 - observed / expected, "status": "defined"}


def summarize_ratings(rows, item_ids, expected_raters=None):
    observed_raters = {row["rater_id"] for row in rows}
    if expected_raters is not None:
        if not expected_raters or len(set(expected_raters)) != len(expected_raters) or any(not r.strip() for r in expected_raters):
            raise ValueError("expected rater IDs must be nonempty and unique")
        if observed_raters - set(expected_raters):
            raise ValueError("rating contains an undeclared rater ID")
    raters = sorted(expected_raters if expected_raters is not None else observed_raters)
    expected = len(item_ids) * len(raters)
    summaries = []
    for criterion in CRITERIA:
        valid = [row[criterion] for row in rows if isinstance(row[criterion], int)]
        cannot = sum(row[criterion] == CANNOT_JUDGE for row in rows)
        distribution = Counter(valid)
        summaries.append({"criterion": criterion, "n_valid": len(valid),
                          "n_cannot_judge": cannot, "n_missing": expected - len(valid) - cannot,
                          "mean": statistics.mean(valid) if valid else None,
                          "sd": statistics.stdev(valid) if len(valid) > 1 else None,
                          "median": statistics.median(valid) if valid else None,
                          **{f"rating_{score}": distribution[score] for score in range(1, 6)}})
    indexed = {(row["anonymous_id"], row["rater_id"]): row for row in rows}
    agreement = []
    for criterion in CRITERIA:
        for a, b in itertools.combinations(raters, 2):
            pairs = [(indexed.get((item, a), {}).get(criterion), indexed.get((item, b), {}).get(criterion)) for item in sorted(item_ids)]
            numeric = [(x, y) for x, y in pairs if isinstance(x, int) and isinstance(y, int)]
            agreement.append({"criterion": criterion, "rater_a": a, "rater_b": b, **weighted_kappa(numeric)})
    return summaries, agreement, {"n_items": len(item_ids), "n_raters": len(raters), "n_rating_rows": len(rows), "expected_item_rater_rows": expected, "absent_item_rater_rows": expected - len(rows), "agreement": "pairwise linearly weighted Cohen kappa; scale 1–5; pairwise complete numeric ratings; not a global multi-rater coefficient", "sd": "sample SD (ddof=1); undefined for fewer than two numeric ratings", "mean_grain": "pooled item/rater numeric observations; not independent replicates", "missing_and_cannot_judge": "excluded, never zero-imputed"}


def aggregate_package(items_path, rating_paths, output_dir, expected_raters=None):
    output_dir = Path(output_dir)
    if output_dir.exists():
        raise FileExistsError(f"refusing existing output directory: {output_dir}")
    items = json.loads(Path(items_path).read_text(encoding="utf-8"))
    if not isinstance(items, list) or not items:
        raise ValueError("nonempty items list required")
    if any(not isinstance(item, dict) or not isinstance(item.get("anonymous_id"), str) or not item["anonymous_id"].strip() for item in items):
        raise ValueError("each item requires a nonempty anonymous_id string")
    ids = [item["anonymous_id"] for item in items]
    if len(set(ids)) != len(ids):
        raise ValueError("duplicate anonymous item ID")
    rows = load_ratings(rating_paths, set(ids))
    summaries, agreement, metadata = summarize_ratings(rows, set(ids), expected_raters)
    metadata["rater_ids_source"] = "explicit planned roster" if expected_raters is not None else "observed CSV rows; wholly absent raters cannot be detected"
    metadata["input_sha256"] = {str(Path(p).resolve()): sha256(p) for p in [items_path, *rating_paths]}
    metadata["llm_api_calls"] = 0
    output_dir.mkdir(parents=True, mode=0o700)
    write_json(output_dir / "summary.json", {"criteria": summaries, "pairwise_agreement": agreement, "metadata": metadata})
    write_csv(output_dir / "criterion_summary.csv", list(summaries[0]), summaries)
    write_csv(output_dir / "pairwise_agreement.csv", ("criterion", "rater_a", "rater_b", "n_paired", "kappa", "status"), agreement)
