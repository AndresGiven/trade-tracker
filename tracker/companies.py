"""Company names as people write them, for finding companies in ordinary text such as social media posts.

Matching every listed company's legal name against free text gives mostly false hits (People, News, Bill, Target), so the well-known
names are listed here by hand. Longer official names of other companies are matched in full.
"""
import re

# ticker: names. Capital letters count: "Target" and "TARGET" match, "target" doesn't.
NAMES = {
    "AAPL": "Apple|Tim Cook|iPhone", "AMZN": "Amazon|Bezos", "GOOGL": "Google|Alphabet|YouTube", "META": "Facebook|Instagram|Zuckerberg|Zuckerbucks|Zuckerschmuck|Meta Platforms|Meta", "MSFT": "Microsoft|LinkedIn", "NVDA": "Nvidia|Jensen Huang", "TSLA": "Tesla|TESLAs|Teslas",
    "INTC": "Intel", "AMD": "Advanced Micro Devices|AMD", "AVGO": "Broadcom", "QCOM": "Qualcomm", "MU": "Micron", "TSM": "TSMC|T.S.M.C.|Taiwan Semiconductor", "ORCL": "Oracle|Larry Ellison", "IBM": "IBM", "DELL": "Dell|Michael Dell", "CSCO": "Cisco", "CRM": "Salesforce", "ADBE": "Adobe",
    "PLTR": "Palantir", "NFLX": "Netflix", "SPOT": "Spotify", "RBLX": "Roblox", "RDDT": "Reddit", "SNAP": "Snapchat", "PINS": "Pinterest", "UBER": "Uber", "LYFT": "Lyft", "ABNB": "Airbnb", "DASH": "DoorDash", "ZM": "Zoom Video", "HPQ": "Hewlett Packard|Hewlett-Packard", "SMCI": "Supermicro|Super Micro",
    "CRWV": "CoreWeave", "ARM": "Arm Holdings", "ASML": "ASML", "TXN": "Texas Instruments", "GFS": "GlobalFoundries", "GLW": "Corning", "MSTR": "MicroStrategy|Michael Saylor", "COIN": "Coinbase", "HOOD": "Robinhood", "CRCL": "Circle Internet",
    "BA": "Boeing|Kelly Ortberg", "LMT": "Lockheed Martin|Lockheed|Sikorsky", "RTX": "Raytheon|RTX|Pratt & Whitney", "NOC": "Northrop Grumman|Northrop", "GD": "General Dynamics|Gulfstream|Electric Boat", "LHX": "L3Harris", "HII": "Huntington Ingalls|Newport News Shipbuilding", "GE": "GE Aerospace|General Electric", "GEV": "GE Vernova", "HON": "Honeywell", "KTOS": "Kratos", "AVAV": "AeroVironment",
    "RKLB": "Rocket Lab", "CAT": "Caterpillar", "DE": "John Deere|Deere", "MMM": "3M", "CARR": "Carrier Corporation|Carrier Global|Carrier Air Conditioner|Carrier Air Conditioning", "GEO": "GEO Group", "CXW": "CoreCivic",
    "F": "Ford Motor Company|Ford Motors|Ford Motor|Ford", "GM": "General Motors|GM|Mary Barra", "STLA": "Stellantis|Chrysler", "HOG": "Harley-Davidson|Harley Davidson", "TM": "Toyota", "HMC": "Honda", "RIVN": "Rivian", "LCID": "Lucid Motors",
    "DAL": "Delta Air Lines|Delta Airlines", "UAL": "United Airlines", "AAL": "American Airlines", "LUV": "Southwest Airlines", "JBLU": "JetBlue", "UNP": "Union Pacific", "NSC": "Norfolk Southern", "CSX": "CSX", "FDX": "FedEx|Federal Express", "UPS": "United Parcel Service",
    "WMT": "Walmart|Wal-Mart", "TGT": "Target", "COST": "Costco", "HD": "Home Depot", "LOW": "Lowe's|Lowes", "BBY": "Best Buy", "KR": "Kroger", "CVS": "CVS", "M": "Macy's|Macys", "NKE": "Nike", "GAP": "Gap Inc", "AEO": "American Eagle", "CBRL": "Cracker Barrel", "MCD": "McDonald's|McDonalds", "SBUX": "Starbucks", "CMG": "Chipotle", "WEN": "Wendy's",
    "KO": "Coca-Cola|Coca Cola|Diet Coke", "PEP": "Pepsi|PepsiCo", "BUD": "Bud Light|Anheuser-Busch|Anheuser Busch|Budweiser", "TAP": "Molson Coors|Coors", "STZ": "Constellation Brands", "GIS": "General Mills", "KHC": "Kraft Heinz", "TSN": "Tyson Foods", "HSY": "Hershey", "MAT": "Mattel", "HAS": "Hasbro", "PG": "Procter & Gamble", "CL": "Colgate-Palmolive",
    "JPM": "JPMorgan Chase|JPMorgan|JP Morgan|J.P. Morgan|Jamie Dimon|Chase Bank", "BAC": "Bank of America|Brian Moynihan", "GS": "Goldman Sachs|David Solomon", "MS": "Morgan Stanley", "C": "Citigroup|Citibank|CitiBank|Jane Fraser", "WFC": "Wells Fargo|WellsFargo", "SCHW": "Charles Schwab", "BLK": "BlackRock|Blackrock|Larry Fink", "BX": "Blackstone|Steve Schwarzman|Stephen Schwarzman|Stephen Schwarzmann", "COF": "Capital One", "AXP": "American Express",
    "V": "Visa", "MA": "Mastercard|MasterCard", "PYPL": "PayPal|Paypal", "BRK-B": "Berkshire Hathaway|Warren Buffett", "DB": "Deutsche Bank", "CME": "CME Group", "FNMA": "Fannie Mae|Fannie", "FMCC": "Freddie Mac|Freddie", "RKT": "Rocket Mortgage|Rocket Companies", "SOFI": "SoFi",
    "PFE": "Pfizer", "MRNA": "Moderna", "JNJ": "Johnson & Johnson", "LLY": "Eli Lilly|Lilly", "NVO": "Novo Nordisk|Ozempic", "MRK": "Merck", "ABBV": "AbbVie", "ABT": "Abbott Laboratories", "AMGN": "Amgen", "BMY": "Bristol Myers Squibb|Bristol-Myers Squibb|Bristol Myers", "GILD": "Gilead", "REGN": "Regeneron", "AZN": "AstraZeneca", "GSK": "GSK|GlaxoSmithKline", "SNY": "Sanofi", "NVS": "Novartis", "RHHBY": "Genentech",
    "UNH": "UnitedHealth|UnitedHealthcare|United Healthcare", "CI": "Cigna", "ELV": "Elevance|Anthem Blue Cross", "HUM": "Humana", "CNC": "Centene", "KVUE": "Tylenol|Kenvue", "TMO": "Thermo Fisher",
    "XOM": "ExxonMobil|Exxon Mobil|Exxon", "CVX": "Chevron", "COP": "ConocoPhillips|Conoco", "OXY": "Occidental Petroleum", "HAL": "Halliburton", "BP": "British Petroleum", "SHEL": "Shell Oil|Royal Dutch Shell", "VG": "Venture Global", "LNG": "Cheniere", "VLO": "Valero", "WMB": "Williams Companies", "NEE": "NextEra", "CEG": "Constellation Energy", "VST": "Vistra", "BE": "Bloom Energy", "PCG": "PG&E|Pacific Gas & Electric",
    "NUE": "Nucor", "CLF": "Cleveland-Cliffs|Cleveland Cliffs", "AA": "Alcoa", "FCX": "Freeport-McMoRan|Freeport McMoRan", "MP": "MP Materials", "LAC": "Lithium Americas", "TMQ": "Trilogy Metals", "USAR": "USA Rare Earth", "BTU": "Peabody", "CCJ": "Cameco|Westinghouse",
    "DIS": "Walt Disney|Disney|Bob Iger", "CMCSA": "Comcast|Concast|Brian Roberts", "WBD": "Warner Bros. Discovery|Warner Bros|Warner Brothers", "PSKY": "Paramount Skydance|Paramount|Skydance", "SIRI": "Sirius XM|SiriusXM", "LYV": "Live Nation|Ticketmaster", "TKO": "TKO Group", "SBGI": "Sinclair", "NXST": "Nexstar", "TGNA": "Tegna|TEGNA", "ROKU": "Roku", "T": "AT&T", "VZ": "Verizon", "TMUS": "T-Mobile", "SATS": "EchoStar", "CHTR": "Charter Communications", "IHRT": "iHeart",
    "DJT": r"Trump Media & Technology Group|Trump Media|TMTG|\$DJT", "RUM": "Rumble", "MAR": "Marriott", "HLT": "Hilton Hotels|Hilton Worldwide", "MGM": "MGM Resorts", "WYNN": "Steve Wynn|Wynn Resorts", "LVS": "Las Vegas Sands", "DKNG": "DraftKings", "MO": "Altria", "PM": "Philip Morris", "BABA": "Alibaba", "SONY": "Sony", "NTDOY": "Nintendo", "TLRY": "Tilray", "SPCX": "SpaceX|Starlink|SpaceXSI",
}

# Everyday words, places, and other people's names: what must not be part of the match ...
NOT = {
    "AAPL": r"(?i)(rotten|bad|big) apple", "AMZN": r"Survival in the Amazon|(?i:\b(on|from) amazon\b)|Amazon (River|Rainforest|rain ?forest)", "F": r"(?:Aaron|JD|Doug|Rob|Gerald|Betty|Harold|Harrison|Tom|Christine|Blasey|President|\() ?Ford|(?i:ford['’]?s? the?at)|USS (?:Gerald R\. )?Ford|Ford R\b",
    "INTC": r"(?i)(51|big|fmr|former|obama) intel\b|intel (agent|chief|comm|politic|official|report|assess|source|agenc|director)", "DIS": r"(?i)disney ?world|disneyland", "DAL": r"(?i)delta airlines center", "AAL": r"(?i)american airlines (center|arena)", "TMUS": r"(?i)t-mobile (arena|center|park)", "COF": r"(?i)capital one (arena|center|hall)",
    "TGT": r"(?i)a target of", "AMD": r"(?i)russia amd", "DJT": r"(?i)anti[- ]trump media|pro[- ]trump media", "V": r"(?i)visas|(h-?1b|student|travel|tourist|entry|gold card|work) visa", "GM": r"(?i)\bgm (everyone|patriots|america|to all)",
}
# ... and words that must appear somewhere in the post
WITH = {
    "F": r"(?i)\b(cars?|autos?|automakers?|trucks?|motors?|plants?|factor(y|ies)|tariffs?|manufactur\w*|great ad by)\b", "INTC": r"(?i)\b(stock|ceo|chips?|compan(y|ies)|semiconductors?|percent|billion|shares?|lip-bu|intel inside)\b", "TGT": r"(?i)target('s)? (stock|stores?|corporation|shares|ceo|boycott)",
    "AMD": r"(?i)\b(chips?|compan(y|ies)|nvidia|semiconductors?|lisa su)\b", "V": r"Visa, |, Visa|(?i:mastercard|visa inc|credit card)", "GM": r"(?i)\b(cars?|autos?|trucks?|motors|plants?|factor(y|ies)|tariffs?|barra|buick|chevrolet)\b", 
    "RUM": r"(?i)\b(stock|shares|ceo|company|compan(y|ies)|pavlovski)\b", "ROKU": r"(?i)\b(stock|shares|ceo|compan(y|ies))\b",
}


def _pattern(names):
    each = {b for a in names.split("|") if a for b in ((a,) if a.startswith("\\") else (re.escape(a), re.escape(a.upper())))}
    return re.compile(r"(?<![\w@#/.])(?:" + "|".join(sorted(each, key=len, reverse=True)) + r")(?![\w@])")


FIND = [(t, _pattern(n), re.compile(NOT[t]) if t in NOT else None, re.compile(WITH[t]) if t in WITH else None) for t, n in NAMES.items()]
QUICK = {t: [w for a in n.split("|") if a for w in ((a[1:],) if a.startswith("\\") else (a, a.upper()))] for t, n in NAMES.items()}      # plain search first, as it is much faster
LISTED = re.compile(r"\b(?:NYSE|NASDAQ|Nasdaq)\s*:\s*([A-Z]{1,5})\b|(?<![\w$])\$([A-Z]{2,5})\b(?!\s*(?:MILLION|BILLION))|(?<=\w )\(([A-Z]{2,5})\)")


def companies(text, known=()):
    """{ticker: (start, end)} of the companies named in a text. `known`: tickers that exist, for spelled-out ones such as (NYSE: BA)."""
    text = re.sub(r"https?://\S+", lambda m: " " * len(m[0]), text or "")
    out = {}
    for t, p, no, need in FIND:
        if not any(n in text for n in QUICK[t]):
            continue
        if need and not need.search(text):
            continue
        for m in p.finditer(text):
            if no and any(x.start() <= m.start() < x.end() for x in no.finditer(text)):
                continue
            out[t] = m.span()
            break
    for m in LISTED.finditer(text):
        t = m[1] or m[2] or m[3]
        if t in known and t not in out and (m[1] or m[2] or t in NAMES):         # (CEO) or (GOP) are not tickers
            out[t] = m.span()
    return out


GOOD = re.compile(r"(?i)\b(great|congratulations?|thank|thanks|amazing|incredible|beautiful|best|fantastic|love|success\w*|honou?r\w*|proud|winn(er|ing)|genius|hottest|respect|outstanding|wonderful|terrific|brilliant|tremendous|excellent|spectacular|favorite|up big|record|invest(s|ed|ing|ments?)?|expand(s|ing)?|truly)\b")
BAD = re.compile(r"(?i)\b(fake|crooked|corrupt\w*|disgrac\w*|disgusting|boycott|scum|failing|terribl[ey]|bad|badly|worse|worst|horribl[ey]|radical|loser|woke|dying|ashamed|resign|conflicted|enemy|interference|rig(ged)?|lowlife|pathetic|dopey|sleaz\w*|slimeball|overrated|weak|dishonest|illegal\w*|incompetent|suing|sues?|lawsuit|fined?|fire|racist|deranged|defective|biased?|discriminat\w*|scam|censor\w*|don't use|least responsive|overpriced|should stop|mess|unfair\w*)\b")


def tone(text, span):
    """A rough guess from the words around the name: 1 praise, -1 criticism, 0 neither or unclear."""
    a = max([m.end() for m in re.finditer(r"[.!?]\s|\n", text[:span[0]])][-2:-1] or [0])
    ends = [m.end() for m in re.finditer(r"[.!?](\s|$)|\n", text[span[1]:])]
    near = text[max(a, span[0] - 300):span[1] + min((ends[1:2] or ends[-1:] or [300])[0], 300)]
    g, b = len(GOOD.findall(near)), len(BAD.findall(near))
    return 1 if g > b else -1 if b > g else 0


TOPICS = {
    "Tariffs and trade": r"tariffs?|trade (deal|war|deficit|agreement)s?|usmca", "Interest rates and the Fed": r"interest rates?|federal reserve|the fed|powell|rate cuts?", "Stock market": r"stock markets?|dow( jones)?|s&p( 500)?|nasdaq|401\(?k\)?s?",
    "Oil and energy": r"oil|gasoline|gas prices|natural gas|lng|opec|drill,? baby|coal|nuclear (power|energy|reactors?|plants?)", "Crypto": r"crypto\w*|bitcoin|stablecoins?|genius act", "Drug prices": r"(prescription )?drug prices?|pharma\w*|most favou?red nations?", "Chips and AI": r"artificial intelligence|semiconductors?|chips act|ai (action|race|data|infrastructure|chips)|data centers?",
    "China": r"china|president xi|xi jinping", "Taxes": r"tax cuts?|no tax on|big,? beautiful bill|income tax"}
TOPICS = {k: re.compile(rf"(?i)\b(?:{p})\b") for k, p in TOPICS.items()}


def topics(text):
    return [k for k, p in TOPICS.items() if p.search(text or "")]
