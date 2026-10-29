"""Separate point-event exports for ordinary Evaluation 6/7 score-only CLIs."""
from __future__ import annotations

import csv
from datetime import timedelta
import hashlib
import json
from pathlib import Path

from src.behavior_pattern_mining.evaluation.adl import parse_timestamp
from src.behavior_pattern_mining.evaluation.wakeup import (
    DEFINITION_VERSION, infer_wakeup_events, score_wakeup_events,
)


def observed_coverage(source):
    first = last = None
    digest = hashlib.sha256()
    with Path(source).open('rb') as stream:
        for number,line in enumerate(stream,1):
            digest.update(line)
            parts=line.decode('utf-8').split()
            if len(parts)<4:
                continue
            try:
                timestamp=parse_timestamp(parts[0],parts[1])
            except ValueError as exc:
                raise ValueError(f'{source}:{number}: invalid observation timestamp') from exc
            first=timestamp if first is None else min(first,timestamp)
            last=timestamp if last is None else max(last,timestamp)
    if first is None:
        raise ValueError(f'no sensor observations in {source}')
    return first,last+timedelta(microseconds=1),digest.hexdigest()


class WakeupEvaluation:
    """Keep event denominators outside interval-set metrics and CSV contracts."""
    def __init__(self, intervals, source=None):
        self.intervals=intervals
        self.source=Path(source) if source is not None else None
        self.coverage=observed_coverage(self.source) if self.source is not None else None
        self.periods={}
        self.scores=[]

    def record(self, patterns, occurrences, *, method, period_start, period_end, **metadata):
        key=(period_start,period_end)
        prefix=dict(method=method,**metadata,period_start=period_start.isoformat(),period_end=period_end.isoformat())
        if self.coverage is None:
            self.scores.append(dict(**prefix,status='unavailable_no_sensor_observation_source',definition_version=DEFINITION_VERSION))
            return
        if key not in self.periods:
            start,end,_=self.coverage
            self.periods[key]=infer_wakeup_events(self.intervals,coverage_start=start,coverage_end=end,
                                                period_start=period_start,period_end=period_end)
        self.scores.append(dict(**prefix,status='available',**score_wakeup_events(patterns,occurrences,self.periods[key])))

    def write(self, output_dir):
        root=Path(output_dir)
        root.mkdir(parents=True,exist_ok=True)
        events=[dict(period_start=start.isoformat(),period_end=end.isoformat(),**d.to_dict())
                for (start,end),decisions in sorted(self.periods.items()) for d in decisions]
        def write_csv(name,rows,default_fields):
            fields=list(dict.fromkeys(default_fields+[key for row in rows for key in row]))
            with (root/name).open('w',encoding='utf-8',newline='') as stream:
                writer=csv.DictWriter(stream,fieldnames=fields);writer.writeheader()
                writer.writerows({k:json.dumps(v,ensure_ascii=False) if isinstance(v,(list,dict)) else v for k,v in row.items()} for row in rows)
        write_csv('wakeup_events.csv',events,['period_start','period_end','event_id','timestamp','status','reason'])
        write_csv('wakeup_event_scores.csv',self.scores,['method','period_start','period_end','status','definition_version','event_tp','event_fp','event_fn','event_precision','event_recall','event_f1','predicted_occurrence_count','confirmed_event_count','unknown_event_count','unknown_prediction_count','matched_event_ids'])
        metadata=dict(definition_version=DEFINITION_VERSION,status='available' if self.coverage else 'unavailable_no_sensor_observation_source',
            source=str(self.source) if self.source else None,source_sha256=self.coverage[2] if self.coverage else None,
            observed_start=self.coverage[0].isoformat() if self.coverage else None,
            observed_end_exclusive=self.coverage[1].isoformat() if self.coverage else None,
            new_event10_f1=None,new_event10_status='not_used_independent_event_plus_nine_categories',
            aggregation='per method/run/condition; no mixing with interval seconds',
            temporal_support='start <= event < end; one-to-one matching',
            outputs=['wakeup_events.csv','wakeup_event_scores.csv','wakeup_event_evaluation.json'])
        metadata.update(
            generation_label_semantics='post_wakeup_activity_context',
            metric_scope='secondary_temporal_support_diagnostic',
            used_for_parameter_selection=False,
        )
        (root/'wakeup_event_evaluation.json').write_text(json.dumps(metadata,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
        return metadata


def casas_source(args, source):
    path=getattr(args,'labeled_casas',None)
    return Path(path) if path is not None and str(path)==str(source) else None
