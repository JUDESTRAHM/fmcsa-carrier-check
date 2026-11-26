import argparse
import json
import sys

from .core import lookup, parse_number, search_name, LookupError_, __version__

FOOT = ("Source: FMCSA public data, data.transportation.gov. May lag reality; not legal advice.\n"
        "Daily alerts when a carrier's authority or insurance changes: https://carrierwatch.judestrahm.workers.dev")


def money(n):
    return "$%s" % format(n, ",") if n else "none"


def render(r):
    out = []
    out.append("%s  (USDOT %s)" % (r["legal_name"], r["usdot"]))
    if r["dba"]:
        out.append("DBA: %s" % r["dba"])
    if r["dockets"]:
        out.append("Dockets: " + ", ".join("%s%s" % (d["docket"], " [%s]" % d["status"] if d["status"] else "") for d in r["dockets"]))
    c = r["census"]
    if c:
        out.append("Census status: %s | Power units: %s | Drivers: %s" % (c["status"], c["power_units"] or "n/a", c["drivers"] or "n/a"))
        if c["operation"] or c["org"]:
            out.append("Operation: %s | Org: %s" % (c["operation"] or "n/a", c["org"] or "n/a"))
        out.append("MCS-150 updated: %s | Census added: %s" % (c["mcs150_date"] or "n/a", c["add_date"] or "n/a"))
    out.append("Address: %s" % (r["address"] or "n/a"))
    out.append("")
    out.append("Authority:")
    for a in r["authority"] or []:
        extra = " (last change %s%s)" % (a["last_change"], ", " + a["last_reason"] if a["last_reason"] else "") if a["last_change"] else ""
        out.append("  %s  %s: %s%s" % (a["docket"], a["type"], a["status"], extra))
    if not r["authority"]:
        out.append("  none on file")
    ins = r["insurance"]
    out.append("")
    out.append("Insurance on file: BIPD %s (listed minimum %s) | Cargo filed: %s" % (
        money(ins["bipd_on_file"]), money(ins["bipd_required_listed"]), "yes" if ins["cargo_on_file"] else "no"))
    for p in ins["policies"]:
        out.append("  %s %s: up to %s, %s, effective %s" % (p["type"], p["class"], money(p["max_coverage"]), p["insurer"] or "insurer n/a", p["effective"] or "n/a"))
    if r["notices"]:
        out.append("")
        out.append("Suspension/revocation notices:")
        for n in r["notices"][:5]:
            out.append("  served %s: %s (effective %s)" % (n["served"], n["type"], n["effective"]))
    out.append("")
    if r["flags"]:
        out.append("Flags:")
        for f in r["flags"]:
            out.append("  [%s] %s - %s" % ("REVIEW" if f["level"] == "review" else "note", f["title"], f["detail"]))
    else:
        out.append("Flags: none from these checks")
    out.append("")
    out.append(FOOT)
    return "\n".join(out)


def main(argv=None):
    p = argparse.ArgumentParser(prog="carrier-check", description="Free FMCSA carrier check (public data, no API key).")
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--dot", help="USDOT number")
    g.add_argument("--mc", help="MC docket number")
    g.add_argument("--name", help="legal name or DBA contains (lists matches, largest fleets first)")
    p.add_argument("--json", action="store_true", help="JSON output")
    p.add_argument("--version", action="version", version=__version__)
    a = p.parse_args(argv)
    try:
        if a.name:
            rows = search_name(a.name)
            if a.json:
                print(json.dumps(rows, indent=2))
            else:
                if not rows:
                    print("No carriers matched.")
                for r in rows:
                    print("USDOT %-8s %-40s %s, %s  status=%s  power units=%s" % (
                        r.get("dot_number"), r.get("legal_name"), r.get("phy_city", ""), r.get("phy_state", ""), r.get("status_code"), r.get("power_units", "n/a")))
                if rows:
                    print("\nRun again with --dot <USDOT> for the full check.")
            return 0
        kind, num = parse_number(a.dot) if a.dot else parse_number(a.mc)
        if a.mc and kind == "dot":
            kind = "mc"
        rep = lookup(kind, num)
    except ValueError as e:
        print("error: %s" % e, file=sys.stderr)
        return 2
    except LookupError_ as e:
        print("error: %s" % e, file=sys.stderr)
        return 3
    if rep is None:
        print("Not found in FMCSA datasets.", file=sys.stderr)
        return 1
    print(json.dumps(rep, indent=2) if a.json else render(rep))
    return 0


if __name__ == "__main__":
    sys.exit(main())
