"""Offline JSON export adapter for ChatGPT-browser discovery; never asserts official evidence."""
import json
from .joint_intake import evaluate_routes

def import_browser_export(raw, vps_rows=(), *, prior_ids=()):
    payload=json.loads(raw) if isinstance(raw,str) else raw
    if not isinstance(payload,dict) or payload.get('schema')!='vacancy-browser-export.v1' or not isinstance(payload.get('results'),list):
        raise ValueError('invalid_browser_export')
    rows=[]
    for item in payload['results']:
        if not isinstance(item,dict) or not isinstance(item.get('url'),str):
            raise ValueError('invalid_result')
        rows.append({'url':item['url'],'title':item.get('title'),'source_official':False})
    return evaluate_routes({'vps':list(vps_rows),'browser':rows},prior_ids=prior_ids)

[executed on device: aUvLo0MaFvMGdQOhqHhY (60c8f066-f4f6-4f8a-bebc-3437168fded5)]