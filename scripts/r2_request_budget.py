"""Conservative attempt budget for serialized Archive writer jobs."""
import json
import os
import threading
import time
from pathlib import Path
from contextlib import contextmanager

class BudgetExhausted(RuntimeError):
    pass

_lock=threading.RLock()
_memory={}
@contextmanager
def locked_state(path,key):
    with _lock:
        if path is None:
            yield _memory.setdefault(key,{})
            return
        import fcntl
        with path.open("a+",encoding="utf-8") as f:
            fcntl.flock(f,fcntl.LOCK_EX)
            f.seek(0)
            raw=f.read()
            state=json.loads(raw) if raw else {}
            try:yield state
            finally:
                f.seek(0);f.truncate();json.dump(state,f);f.flush()
                fcntl.flock(f,fcntl.LOCK_UN)

class RequestBudget:
    def __init__(self,account,token,cutoff,*,query=None,clock=time.time,path=None):
        from r2_guard import query_usage,classify,billing_window_allowed,read_json,CONFIG_PATH
        self.account=account
        self.token=token
        self.cutoff=min(int(cutoff),995000)
        self.query=query or (lambda:query_usage(account,token))
        config = read_json(CONFIG_PATH, None)
        self.window_allowed = (lambda: True) if query is not None else (lambda: isinstance(config,dict) and billing_window_allowed(config))
        self.classify=classify
        self.clock=clock
        temp=os.environ.get("RUNNER_TEMP")
        self.path=Path(path) if path else (Path(temp)/("r2-attempts-"+account+".json") if temp and os.name=="posix" else None)

    def reserve(self,operation):
        if self.classify(operation)!="A":return
        if not self.window_allowed():raise BudgetExhausted("Billing reset unverified; Class A paused")
        try:
            with locked_state(self.path,self.account) as state:
                now=self.clock()
                upper=int(state.get("upper",0))
                interval=1000 if upper<980000 else 100 if upper<990000 else 25
                if "checked" not in state or now-state["checked"]>=60 or state.get("attempts",0)>=interval:
                    if not self.token:raise BudgetExhausted("Class A accounting credentials unavailable")
                    reported=self.query()["classA"]
                    if type(reported) is not int or reported<0:raise BudgetExhausted("Invalid Class A observation")
                    # Do not credit delayed/declining counts; conservatively include
                    # locally issued attempts even if the provider has counted some.
                    upper=max(upper,reported+state.get("totalAttempts",0))
                    state.update(upper=upper,checked=now,attempts=0)
                if upper>=self.cutoff:raise BudgetExhausted("Class A request-attempt cutoff reached")
                state.update(upper=upper+1,attempts=state.get("attempts",0)+1,totalAttempts=state.get("totalAttempts",0)+1)
        except BudgetExhausted:raise
        except Exception as exc:raise BudgetExhausted("Class A accounting unavailable; writes paused") from exc

