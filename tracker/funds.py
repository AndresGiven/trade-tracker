"""Quarterly holdings (SEC Form 13F) of every US investment manager with over $100M.

Source: the daily Hugging Face dataset ZipLime/institutional-portfolio-13f.
Each manager's two latest reports are compared to see what was bought and sold.
"""
import datetime as dt, json
from concurrent.futures import ThreadPoolExecutor
import duckdb, pandas as pd
from .congress import CLASSES
from .common import CACHE, HF, STATIC, fetch, get

REPO = "ZipLime/institutional-portfolio-13f"
TOP_OTHER, TOP_TRACKED = 25, 250      # holdings kept per manager


def download():
    """The quarter filed in January or February is compared with one filed the year before, so two years are read early in the year."""
    today = dt.date.today()
    years = [today.year] + ([today.year - 1] if today.month <= 5 else [])
    listing = json.loads(get(f"https://huggingface.co/api/datasets/{REPO}/tree/main/data/positions?recursive=true&limit=1000"))
    want = [x["path"] for x in listing if x["type"] == "file" and x["path"].endswith(".parquet") and any(f"knowledge_year={y}/" in x["path"] for y in years)]
    folder = CACHE / "13f"
    with ThreadPoolExecutor(3) as ex:                                  # files never change, so each is downloaded once
        paths = list(ex.map(lambda p: fetch(f"{HF}{REPO}/resolve/main/{p}", folder / p.split("/")[-1], fresh=False, timeout=300), want))
    for old in set(folder.glob("*.parquet")) - set(paths):
        old.unlink()
    return folder


def tracked():
    t = pd.read_csv(STATIC / "tracked_managers.csv", dtype={"cik": str})
    return t.set_index("cik")


def collect():
    folder, keep = download(), tracked()
    c = duckdb.connect()
    c.sql("set memory_limit='10GB'")
    c.sql(f"set temp_directory='{CACHE}/duck'")
    c.sql(f"""create table pos as
      with r as (select logical_position_id id, revision, operation, manager_cik m, manager_name mn, event_date q, knowledge_date kd, cusip, ticker, issuer_name nm,
                        put_call pc, shares sh, value_usd v, value_flagged bad, accession_number acc
                 from read_parquet('{folder}/*.parquet') where event_date >= current_date - 400),
      last as (select * from r qualify row_number() over (partition by id order by revision desc, kd desc) = 1)
      -- a stock is followed by its ticker, because its CUSIP number can change in a merger or reorganisation
      select * exclude (cusip), coalesce(ticker, cusip) cusip from last where operation <> 'RETRACT' and v > 0 and sh > 0""")
    c.sql("create table label as select cusip, mode(nm) nm from pos where pc is null or pc = '' group by 1")
    # each manager's latest quarter, and the one before it
    c.sql("""create table books as
      with a as (select m, q, arg_max(mn, kd) mn, min(kd) filed, arg_min(acc, kd) acc, sum(v) filter (pc is null or pc = '') total,
                        count(distinct cusip) filter (pc is null or pc = '') n, bool_or(bad) bad from pos group by 1, 2)
      select *, row_number() over (partition by m order by q desc) k, lead(q) over (partition by m order by q desc) prevq from a where total > 0""")
    # stock splits: the price implied by all reports fell by the same factor that share counts rose
    c.sql("""create table split as
      with h as (select m, cusip, q, sum(sh) sh, sum(v)/sum(sh) p from pos where (pc is null or pc = '') and not bad group by all),
      z as (select a.cusip, a.q, median(a.sh/b.sh) sr, median(b.p/a.p) pr, count(*) n from h a join h b on a.m=b.m and a.cusip=b.cusip and b.q = last_day(a.q - interval 3 month)
            group by 1, 2)
      select cusip, q, case when sr >= 1 then round(sr) else 1/round(1/sr) end f from z where n >= 5 and (sr > 1.9 or sr < 0.55) and pr/sr between 0.6 and 1.6""")
    c.sql("""create table chg as
      with s as (select m, q, cusip, any_value(ticker) t, any_value(label.nm) nm, sum(sh) sh, sum(v) v from pos join label using (cusip) where pc is null or pc = '' group by all),
      cur as (select b.m, b.q, b.total, s.* exclude (m, q) from books b join s on s.m=b.m and s.q=b.q where b.k=1),
      prv as (select b.m, b.q, p.total ptotal, s.* exclude (m, q) from books b join s on s.m=b.m and s.q=b.prevq join books p on p.m=b.m and p.q=b.prevq where b.k=1)
      select coalesce(cur.m, prv.m) m, coalesce(cur.q, prv.q) q, coalesce(cur.cusip, prv.cusip) cusip, coalesce(cur.t, prv.t) t, coalesce(cur.nm, prv.nm) nm,
             coalesce(cur.sh, 0) sh, coalesce(cur.v, 0) v, coalesce(cur.v / cur.total, 0) w, coalesce(prv.v / prv.ptotal, 0) pw, prv.v pv,
             prv.sh * coalesce(split.f, 1) psh
      from cur full join prv on cur.m=prv.m and cur.cusip=prv.cusip left join split on split.cusip=coalesce(cur.cusip, prv.cusip) and split.q=coalesce(cur.q, prv.q)""")
    c.sql("""create table moves as select c.*, b.prevq is not null cmp,
      case when b.prevq is null then 'held' when psh is null then 'new' when c.sh = 0 then 'exit' when c.sh > psh * 1.01 then 'add' when c.sh < psh * 0.99 then 'cut' else 'held' end act,
      case when psh > 0 then c.sh / psh - 1 end dsh,
      case when b.prevq is null then 0 when c.sh = 0 then -pv when psh is null then v else v * (1 - psh / c.sh) end flow
      from chg c join books b on b.m=c.m and b.k=1""")
    ids = pd.DataFrame({"m": keep.index})
    c.register("ids", ids)
    newest = c.sql("select max(q) from books").fetchall()[0][0]
    quarter = c.sql("select q from books where k=1 group by 1 having count(*) > 1000 order by q desc limit 1").fetchall()[0][0]    # the quarter most have reported
    mgr = c.sql("""select b.m cik, b.mn as name, b.q, strftime(b.filed, '%Y-%m-%d') filed, b.acc, b.total, b.n, b.bad, coalesce(x.buys, 0) buys, coalesce(x.sells, 0) sells, x.news, x.exits, x.top5
      from books b left join (select m, sum(greatest(flow, 0)) buys, -sum(least(flow, 0)) sells, count(*) filter (act='new') news, count(*) filter (act='exit') exits,
        list_sum(max(w, 5)) top5 from moves group by 1) x on x.m=b.m where b.k=1""").df()
    hold = c.sql(f"""select m, cusip, t, nm, sh, v, w, pw, act, dsh, flow from (
        select *, row_number() over (partition by m order by v desc) r, row_number() over (partition by m order by abs(flow) desc) f, m in (select m from ids) tr from moves)
      where (tr and (r <= {TOP_TRACKED} or f <= 100)) or (not tr and (r <= {TOP_OTHER} or f <= 10)) order by m, v desc""").df()
    # one row per stock: who holds it and what they did, all managers and tracked ones
    stock = c.sql(f"""select t, any_value(nm) nm, count(*) filter (sh > 0) holders, sum(v) val, count(*) filter (act='new') n_new, count(*) filter (act='add') n_add,
        count(*) filter (act='cut') n_cut, count(*) filter (act='exit') n_exit, sum(flow) flow,
        count(*) filter (tr and sh > 0) t_holders, count(*) filter (tr and act='new') t_new, count(*) filter (tr and act='add') t_add,
        count(*) filter (tr and act='cut') t_cut, count(*) filter (tr and act='exit') t_exit, sum(flow) filter (tr) t_flow
      from (select *, m in (select m from ids) tr from moves where q = '{quarter}') where t is not null group by 1""").df()
    who = c.sql(f"""select t, m, sh, v, w, act, dsh, flow from (
        select *, row_number() over (partition by t order by v desc) r, row_number() over (partition by t order by w desc) rw, row_number() over (partition by t order by abs(flow) desc) f,
               m in (select m from ids) tr from moves where q = '{quarter}' and t is not null)
      where r <= 12 or f <= 8 or (tr and (act = 'new' or w > 0.02 or rw <= 15)) order by t, v desc""").df()
    options = c.sql("""select p.m, p.ticker t, any_value(p.nm) nm, p.pc, sum(p.v) v from pos p join books b on b.m=p.m and b.q=p.q and b.k=1 join ids on ids.m=p.m
      where p.pc in ('Put', 'Call') group by all order by v desc""").df()
    c.close()
    for d in (hold, stock, who, options):
        d["t"] = d.t.replace(CLASSES)
    mgr["q"], quarter = mgr.q.astype(str).str[:10], str(quarter)[:10]
    print(f"funds: {len(mgr):,} managers, {len(hold):,} positions kept, quarter {quarter}, newest filing {mgr.filed.max()}, newest quarter {newest}")
    return dict(managers=mgr, holdings=hold, stocks=stock, holders=who, options=options, quarter=quarter, tracked=keep)
