"""Read-only Cloudflare subscription period evidence. Never authorize R2 writes."""
import datetime as dt
import json
import os
import re
import requests

def parse_date(value):
    if not isinstance(value, str):
        raise ValueError("missing period")
    parsed = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        raise ValueError("missing timezone")
    return parsed.astimezone(dt.timezone.utc)

def evaluate(rows, now):
    # Only direct R2-labelled active monthly subscriptions are evidence.
    periods = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        plan = row.get("rate_plan") or {}
        if not isinstance(plan, dict):
            continue
        names = " ".join(str(plan.get(k) or "") for k in ("id", "public_name"))
        if not re.search(r"(?i)(?:^|[^a-z0-9])r2(?:[^a-z0-9]|$)", names):
            continue
        if str(row.get("state", "")).lower() not in {"paid", "provisioned"} or str(row.get("frequency", "")).lower() != "monthly":
            continue
        try:
            start, end = parse_date(row.get("current_period_start")), parse_date(row.get("current_period_end"))
        except (ValueError, TypeError):
            continue
        if start <= now < end and 27 <= (end-start).total_seconds()/86400 <= 32:
            periods.add((start.isoformat(), end.isoformat()))
    if len(periods) != 1:
        return {"status": "ambiguous-r2-period" if periods else "no-explicit-current-r2-period"}
    start, end = next(iter(periods))
    return {"status": "subscription-period-observed", "start":start, "end":end,
            "note":"Subscription period only; compare against R2 usage invoice and configured reporting boundary before enabling writes."}

def main():
    account = os.environ.get("CLOUDFLARE_R2_ACCOUNT_ID")
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not account or not token:
        print(json.dumps({"status":"credentials-unavailable"})); return
    try:
        response = requests.get(f"https://api.cloudflare.com/client/v4/accounts/{account}/subscriptions",
                               headers={"Authorization": f"Bearer {token}"}, timeout=25)
        if not response.ok:
            print(json.dumps({"status":"subscription-api-unavailable","httpStatus":response.status_code})); return
        payload = response.json()
        rows = payload.get("result")
        info = payload.get("result_info") or {}
        if not payload.get("success") or not isinstance(rows,list) or (info.get("total_pages") or 1) > 1:
            print(json.dumps({"status":"subscription-result-unavailable-or-incomplete"})); return
        result = evaluate(rows, dt.datetime.now(dt.timezone.utc))
        print(json.dumps(result,sort_keys=True))
    except (requests.RequestException, ValueError, TypeError):
        print(json.dumps({"status":"subscription-request-failed"}))
if __name__ == "__main__":
    main()
