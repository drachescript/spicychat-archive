"""Read-only account-wide closed reporting-window totals, not a billing invoice."""
import json
import os
from datetime import datetime, timedelta, timezone
from r2_guard import billing_period_start, query_usage, read_json, CONFIG_PATH, utc_now

def closed_window(now, day):
    end = datetime.fromisoformat(billing_period_start(now, day).replace("Z", "+00:00"))
    start = billing_period_start(end - timedelta(seconds=1), day)
    return start, (end - timedelta(seconds=1)).isoformat().replace("+00:00", "Z")

def main():
    cfg = read_json(CONFIG_PATH, {})
    guard = cfg["storage"]["quota_guard"]
    start, end = closed_window(datetime.now(timezone.utc), int(guard["billing_cycle_day"]))
    usage = query_usage(os.environ["CLOUDFLARE_R2_ACCOUNT_ID"], os.environ["CLOUDFLARE_API_TOKEN"], start_date=start, end_date=end)
    result = {"schemaVersion":1,"checkedAt":utc_now(),"reportingWindowStart":start,"reportingWindowEndInclusive":end,
              "billingCycleVerified":guard.get("billing_cycle_verified") is True,"source":"Cloudflare GraphQL Analytics; not an invoice",
              "classA":usage["classA"],"classB":usage["classB"],"storageBytesAtLastSample":usage["storageBytes"],
              "objectCountAtLastSample":usage["objectCount"],"actions":usage["actions"],
              "classAFreeRemaining":1000000-usage["classA"],"classACutoffRemaining":int(guard["class_a_pause"])-usage["classA"]}
    print(json.dumps(result,sort_keys=True))

if __name__ == "__main__":
    main()
