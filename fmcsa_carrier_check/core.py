"""Lookup + report building. Standard library only.

Data: FMCSA public datasets on data.transportation.gov (Socrata, no API key).
"""
import json
import os
import re
import shutil
import ssl
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import date, datetime

__version__ = "0.1.0"

BASE = "https://data.transportation.gov/resource/"
DATASETS = {
    "census": "az4n-8mr2",     # Company Census File
    "carrier": "inys-ebih",    # Motus Carrier - All With History (authority + insurance on file per docket)
    "auth": "yu5v-wbh6",       # Motus AuthHist
    "insur": "c5y8-a4uz",      # Motus Insur (active/pending policies)
    "inshist": "3uet-3z4i",    # Motus InsHist (cancelled/replaced policies)
    "revoke": "wb4f-neki",     # Motus RevokeSuspend
}
USER_AGENT = "fmcsa-carrier-check/%s (+https://github.com/JUDESTRAHM/fmcsa-carrier-check)" % __version__
TIMEOUT = 25
PAUSE = 0.2  # seconds between requests, to be polite to the public API


class LookupError_(Exception):
    pass


_SYSTEM_CAS = ("/etc/ssl/cert.pem", "/etc/ssl/certs/ca-certificates.crt")


def _open(req, ctx):
    return urllib.request.urlopen(req, timeout=TIMEOUT, context=ctx)


def _fetch_json(req):
    """GET and parse JSON. If this Python has no usable CA bundle (e.g. python.org builds on macOS before
    'Install Certificates.command'), retry with the OS bundle, then with curl, which uses the OS trust store."""
    try:
        with _open(req, None) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.URLError as e:
        if not isinstance(getattr(e, "reason", None), ssl.SSLCertVerificationError):
            raise
        for f in _SYSTEM_CAS:
            if os.path.exists(f):
                try:
                    with _open(req, ssl.create_default_context(cafile=f)) as r:
                        return json.loads(r.read().decode("utf-8"))
                except urllib.error.URLError:
                    pass
        curl = shutil.which("curl")
        if curl:
            out = subprocess.run([curl, "-s", "-f", "-m", str(TIMEOUT), "-A", USER_AGENT, req.full_url],
                                 capture_output=True, timeout=TIMEOUT + 5)
            if out.returncode == 0:
                return json.loads(out.stdout.decode("utf-8"))
        raise


def _get(dataset, params, fetch=None):
    """Fetch rows from a dataset. `fetch` can be injected for tests."""
    url = BASE + DATASETS[dataset] + ".json?" + urllib.parse.urlencode(params)
    if fetch:
        return fetch(url)
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    last = None
    for attempt in range(2):
        try:
            data = _fetch_json(req)
            time.sleep(PAUSE)
            return data
        except (urllib.error.URLError, TimeoutError, ValueError) as e:
            last = e
            time.sleep(1.5)
    raise LookupError_("request to data.transportation.gov failed: %s" % last)


def parse_number(text):
    """'MC123456' -> ('mc','123456'); 'USDOT 1234567' / '1234567' -> ('dot','1234567')."""
    s = re.sub(r"[\s,.#]", "", str(text).upper())
    m = re.match(r"^(USDOT|DOT|MC|MX|FF)?-?(\d{1,8})$", s)
    if not m:
        raise ValueError("expected a number such as 1234567 or MC123456, got %r" % text)
    num = str(int(m.group(2)))
    if m.group(1) in ("MC", "MX", "FF"):
        return ("mc" if m.group(1) == "MC" else m.group(1).lower(), num)
    return ("dot", num)


def _soql_str(v):
    return v.replace("'", "''")


def search_name(name, limit=10, fetch=None):
    """Return census rows whose legal name or DBA contains `name` (case-insensitive)."""
    n = _soql_str(name.upper().strip())
    if len(n) < 3:
        raise ValueError("name search needs at least 3 characters")
    rows = _get("census", {
        "$select": "dot_number,legal_name,dba_name,status_code,phy_city,phy_state,power_units",
        "$where": "upper(legal_name) like '%%%s%%' OR upper(dba_name) like '%%%s%%'" % (n, n),
        "$order": "power_units DESC",
        "$limit": str(limit),
    }, fetch)
    return rows


def _dot_for_mc(num, fetch=None):
    n = _soql_str(num)
    w = " OR ".join("(docket%dprefix='MC' AND docket%d='%s')" % (i, i, n) for i in (1, 2, 3))
    rows = _get("census", {"$where": w, "$limit": "1"}, fetch)
    if rows:
        return str(int(rows[0]["dot_number"])), rows[0]
    rows = _get("carrier", {"$where": "docket_number in ('MC%s','MC-%s')" % (n, n), "$limit": "1"}, fetch)
    if rows:
        return str(int(rows[0]["usdot_number"])), None
    return None, None


def lookup(kind, num, fetch=None, today=None):
    """Look up a carrier by 'dot' or 'mc'. Returns a report dict, or None if not found."""
    census = None
    dot = num
    if kind == "mc":
        dot, census = _dot_for_mc(num, fetch)
        if dot is None:
            return None
    q = {"$where": "usdot_number='%s'" % _soql_str(dot)}
    if census is None:
        rows = _get("census", {"dot_number": dot, "$limit": "1"}, fetch)
        census = rows[0] if rows else None
    carriers = _get("carrier", dict(q, **{"$limit": "20"}), fetch)
    auth = _get("auth", dict(q, **{"$order": "status_change_date DESC", "$limit": "60"}), fetch)
    insur = _get("insur", dict(q, **{"$limit": "40"}), fetch)
    inshist = _get("inshist", dict(q, **{"$limit": "40"}), fetch)
    rev = _get("revoke", dict(q, **{"$order": "order1_serve_date DESC", "$limit": "20"}), fetch)
    if not census and not carriers:
        return None
    return build_report(dot, census, carriers, auth, insur, inshist, rev, today)


def _ymd(s):
    if s and re.match(r"^\d{8}$", str(s)):
        return "%s-%s-%s" % (s[:4], s[4:6], s[6:8])
    return None


def _days_ago(s, today):
    y = _ymd(s)
    if not y:
        return None
    return (today - datetime.strptime(y, "%Y-%m-%d").date()).days


def _money(v):
    try:
        return int(round(float(v)))
    except (TypeError, ValueError):
        return 0


INS_TYPES = {"1": "BIPD (liability)", "2": "Cargo", "3": "Surety / bond", "4": "Trust fund"}


def build_report(dot, census, carriers, auth, insur, inshist, rev, today=None):
    today = today or date.today()
    c = census or {}
    flags = []

    def flag(level, id_, title, detail):
        flags.append({"level": level, "id": id_, "title": title, "detail": detail})

    name = c.get("legal_name") or (carriers[0].get("legal_name") if carriers else "") or "unknown"
    dba = c.get("dba_name") or (carriers[0].get("dba_name") if carriers else "") or ""

    # Authority: current status per docket+type from the carrier dataset, last change from history.
    last_change = {}
    first_rec = {}
    for r in auth:
        k = (r.get("docket_number"), r.get("op_auth_type"))
        d = r.get("status_change_date") or ""
        if k not in last_change or d > last_change[k][0]:
            last_change[k] = (d, r.get("reason", ""))
        if d and (k not in first_rec or d < first_rec[k]):
            first_rec[k] = d
    authority = []
    seen = set()
    for r in carriers:
        k = (r.get("docket_number"), r.get("op_auth_type"))
        seen.add(k)
        lc = last_change.get(k, ("", ""))
        authority.append({"docket": k[0], "type": k[1], "status": r.get("op_auth_status"),
                          "last_change": _ymd(lc[0]), "last_reason": lc[1], "first_record": _ymd(first_rec.get(k))})
    for k, lc in last_change.items():
        if k not in seen:
            authority.append({"docket": k[0], "type": k[1], "status": "unknown (history only)",
                              "last_change": _ymd(lc[0]), "last_reason": lc[1], "first_record": _ymd(first_rec.get(k))})

    active = [a for a in authority if a["status"] == "Active"]
    if not authority:
        flag("note", "no-authority", "No operating authority records",
             "No MC/FF/MX authority rows for this USDOT number. Private or intrastate fleets can operate without for-hire authority.")
    elif not active:
        flag("review", "authority-not-active", "No active operating authority",
             "Authority status on file: %s." % ", ".join(sorted({str(a["status"]) for a in authority})))
    pending = [a for a in authority if a["status"] == "Pending"]
    if pending and active:
        flag("note", "authority-pending", "Some authority is pending", "; ".join("%s %s" % (a["docket"], a["type"]) for a in pending))
    firsts = sorted(a["first_record"] for a in active if a["first_record"])
    if firsts:
        d = _days_ago(firsts[0].replace("-", ""), today)
        if d is not None and d <= 90:
            flag("review", "authority-new", "Authority is under 90 days old",
                 "Earliest authority record in FMCSA history: %s (%d days ago)." % (firsts[0], d))
    if c.get("add_date"):
        d = _days_ago(c["add_date"], today)
        if d is not None and 0 <= d <= 90:
            flag("review", "dot-new", "USDOT number added in the last 90 days", "Census add date %s." % _ymd(c["add_date"]))
    if c.get("status_code") and c["status_code"] != "A":
        flag("review", "census-inactive", "Census record is not active", "Census status code: %s." % c["status_code"])

    # Insurance
    policies = []
    seen_pol = set()
    for p in insur:
        key = (p.get("ins_type_code"), p.get("ins_class_code"), p.get("insurance_company_name"), p.get("max_cov_amount"), p.get("effective_date"), p.get("policy_no"))
        if key in seen_pol:  # the same filing is listed once per docket; show it once
            continue
        seen_pol.add(key)
        policies.append({"type": INS_TYPES.get(p.get("ins_type_code"), "Other"), "code": p.get("ins_type_code"),
                         "class": {"P": "Primary", "E": "Excess"}.get(p.get("ins_class_code"), ""),
                         "insurer": p.get("insurance_company_name", ""), "max_coverage": _money(p.get("max_cov_amount")),
                         "effective": _ymd(p.get("effective_date"))})
    has_bipd = any(p["code"] == "1" for p in policies)
    prop = [r for r in carriers if r.get("op_auth_status") == "Active"
            and re.match(r"^(Enterprise )?Motor Carrier of (Property|Household)", r.get("op_auth_type") or "")]
    required = max([_money(r.get("min_cov_amount")) for r in prop] or [0])
    bipd_filed = max([_money(r.get("bipd_file")) for r in carriers] or [0])
    if prop and not has_bipd and bipd_filed == 0:
        flag("review", "no-bipd", "No liability (BIPD) insurance filing on record",
             "Active carrier authority, but no BIPD filing appears in the FMCSA insurance datasets.")
    elif required and bipd_filed and bipd_filed < required:
        flag("review", "bipd-low", "BIPD on file is below the listed minimum",
             "On file $%s vs. minimum listed $%s." % (format(bipd_filed, ","), format(required, ",")))
    for r in carriers:
        if r.get("op_auth_status") == "Active" and re.search(r"Broker|Freight Forwarder", r.get("op_auth_type") or "") \
                and r.get("bond_req") == "Y" and r.get("bond_file") != "Y":
            flag("review", "no-bond", "Broker/forwarder bond or trust fund not on file",
                 "%s: bond required = Y, bond on file = %s." % (r.get("docket_number"), r.get("bond_file") or "N"))
    today_s = today.strftime("%Y%m%d")
    for h in inshist:
        cancel = h.get("filing_status_reason") == "CANCEL" or "CANCELLATION" in (h.get("ins_type_desc") or "")
        cd = h.get("cancl_effective_date") or ""
        if cancel and cd >= today_s and cd:
            flag("review", "ins-cancel-pending", "Insurance cancellation effective %s" % _ymd(cd),
                 "%s filing from %s carries a cancellation date of %s." % (h.get("ins_type_desc") or "Filing", h.get("insurance_company_name") or "insurer", _ymd(cd)))
        elif cancel and cd and not has_bipd and "BIPD" in (h.get("ins_type_desc") or "") and _days_ago(cd, today) <= 60:
            flag("review", "ins-cancelled", "Liability filing cancelled in the last 60 days, none active now",
                 "Cancelled %s (%s)." % (_ymd(cd), h.get("insurance_company_name") or "insurer"))

    # Suspension / revocation
    notices = [{"served": _ymd(r.get("order1_serve_date")), "type": r.get("order1_type_desc", ""),
                "effective": _ymd(r.get("order1_effective_date")), "docket": r.get("docket_number", "")} for r in rev]
    recent = [n for n in notices if n["served"] and _days_ago(n["served"].replace("-", ""), today) <= 365]
    if recent:
        flag("review", "suspension", "%d suspension/revocation notice(s) in the last 12 months" % len(recent),
             "; ".join("%s: %s" % (n["served"], n["type"]) for n in recent[:3]))
    if c.get("mcs150_date"):
        d = _days_ago(c["mcs150_date"], today)
        if d is not None and d > 730:
            flag("note", "mcs150-old", "Census profile not updated in over 24 months", "MCS-150 date on file: %s." % _ymd(c["mcs150_date"]))

    def addr(*parts):
        return ", ".join(p for p in parts if p)
    if c:
        phy = addr(c.get("phy_street"), c.get("phy_city"), c.get("phy_state"), c.get("phy_zip"))
    elif carriers:
        r = carriers[0]
        phy = addr(r.get("bus_street_po"), r.get("bus_city"), r.get("bus_state_code"), r.get("bus_zip_code"))
    else:
        phy = ""
    flags.sort(key=lambda f: 0 if f["level"] == "review" else 1)
    dockets = []
    for i in (1, 2, 3):
        if c.get("docket%d" % i):
            dockets.append({"docket": "%s%s" % (c.get("docket%dprefix" % i) or "MC", c["docket%d" % i]),
                            "status": c.get("docket%d_status_code" % i, "")})
    return {
        "usdot": dot, "legal_name": name, "dba": dba, "dockets": dockets,
        "census": {"status": {"A": "Active", "I": "Inactive"}.get(c.get("status_code"), c.get("status_code") or "unknown"),
                   "power_units": c.get("power_units"), "drivers": c.get("total_drivers"),
                   "operation": c.get("classdef", ""), "org": c.get("business_org_desc", ""),
                   "mcs150_date": _ymd(c.get("mcs150_date")), "add_date": _ymd(c.get("add_date"))} if c else None,
        "address": phy, "authority": authority,
        "insurance": {"policies": policies, "bipd_on_file": bipd_filed, "bipd_required_listed": required,
                      "cargo_on_file": any(r.get("cargo_file") == "Y" for r in carriers)},
        "notices": notices, "flags": flags,
        "sources": ["data.transportation.gov/resource/%s" % v for v in DATASETS.values()],
        "checked": today.isoformat(),
    }
