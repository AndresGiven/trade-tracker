"""One-time job: large purchases and sales by the tracked managers since 2013, saved to static_data/fund_history.csv.gz.

The daily run adds new reports itself (state/fund_moves), so this only has to run again if the list of managers changes.
usage: python tools/fund_history.py <folder with every positions file of ZipLime/institutional-portfolio-13f>
"""
import sys
from pathlib import Path
import duckdb, numpy as np, pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from tracker.common import STATIC
from tracker.congress import CLASSES

ids = pd.DataFrame({"m": pd.read_csv(STATIC / "tracked_managers.csv", dtype={"cik": str}).cik})
c = duckdb.connect()
c.register("ids", ids)
# each report as it was first filed, stocks only
c.sql(f"""create table pos as select manager_cik m, event_date q, min(knowledge_date) kd, cusip, any_value(ticker) t, sum(shares) sh, sum(value_usd) v
    from read_parquet('{sys.argv[1]}/*.parquet', union_by_name=true) where manager_cik in (select m from ids) and amendment_status = 'original' and operation = 'UPSERT'
    and (put_call is null or put_call = '') and not value_flagged and value_usd > 0 and shares > 0 group by 1, 2, 4""")
c.sql("update pos set q = last_day(q)")
c.sql("create table books as select m, q, min(kd) filed, sum(v) total, count(*) n from pos group by 1, 2")
c.sql("""create table split as with z as (select a.cusip, a.q, median(a.sh/b.sh) sr, median((b.v/b.sh)/(a.v/a.sh)) pr, count(*) n from pos a join pos b on a.m=b.m and a.cusip=b.cusip and b.q=last_day(a.q - interval 3 month) group by 1, 2)
    select cusip, q, case when sr >= 1 then round(sr) else 1/round(1/sr) end f from z where n >= 5 and (sr > 1.9 or sr < 0.55) and pr/sr between 0.6 and 1.6""")
c.sql("""create table chg as with cur as (select p.*, b.total from pos p join books b using (m, q)), prv as (select p.* exclude (q), last_day(p.q + interval 3 month) q, b.total from pos p join books b using (m, q))
    select coalesce(a.m, b.m) m, coalesce(a.q, b.q) q, coalesce(a.cusip, b.cusip) cusip, coalesce(a.t, b.t) t, coalesce(a.v/a.total, 0) w, coalesce(b.v/b.total, 0) pw, a.sh, b.sh * coalesce(s.f, 1) psh
    from cur a full join prv b on a.m=b.m and a.q=b.q and a.cusip=b.cusip left join split s on s.cusip=coalesce(a.cusip, b.cusip) and s.q=coalesce(a.q, b.q)""")
d = c.sql("""select c.m, strftime(b.filed, '%Y-%m-%d') filed, c.q::date q, c.cusip, c.t, w, pw, case when psh is null then 'new' when sh is null then 'exit' when sh > psh then 'add' else 'cut' end act
    from chg c join books b using (m, q) join books p on p.m=c.m and p.q=last_day(c.q - interval 3 month)       -- both quarters were reported
    where t is not null and ((w >= .01 and (psh is null or sh >= 1.5 * psh)) or (pw >= .01 and (sh is null or sh <= .5 * psh)))""").df()
# a manager holding the same stock under a new CUSIP after a merger did not trade it
g = d.groupby(["m", "q", "t"]).act.transform(lambda a: {"new", "exit"} <= set(a))
d = d[~g]
d["t"] = d.t.str.replace("[./]", "-", regex=True).replace(CLASSES)
c.sql("select cusip, q, any_value(t) t, median(v/sh) p, count(*) n from pos group by 1, 2").df().to_pickle("/tmp/w/implied.pkl")
d.to_pickle("/tmp/w/fund_hist_raw.pkl")
print(len(d), d.groupby([d.q.astype(str).str[:4], "act"]).size().unstack().to_string())
