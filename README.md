# fmcsa-carrier-check

Free FMCSA carrier lookup from the command line (and as a Python module). Check a carrier by **USDOT number, MC number or name** and get legal name, DBA, operating authority status, insurance on file, address, fleet size and a short list of red flags. No API key, no account, no dependencies: it reads the public FMCSA datasets on data.transportation.gov.

Useful for freight brokers, dispatchers and developers who want a quick "check MC number" / "USDOT lookup" without a paid API.

## Install

```
pip install git+https://github.com/JUDESTRAHM/fmcsa-carrier-check
```

Python 3.8+. Standard library only.

## Usage

```
carrier-check --dot 80806
carrier-check --mc MC135797
carrier-check --name "schneider national"
carrier-check --dot 80806 --json
```

Real output (run 2026-11-26):

```
J B HUNT TRANSPORT INC  (USDOT 80806)
DBA: J B HUNT
Dockets: MC135797 [A], FF51075 [A]
Census status: Active | Power units: 25280 | Drivers: 24116
Operation: AUTHORIZED FOR HIRE | Org: CORPORATION
MCS-150 updated: 2025-07-07 | Census added: 1974-06-01
Address: 615 J B HUNT CORPORATE DRIVE, LOWELL, AR, 72745

Authority:
  MC135797  Motor Carrier of Household Goods: Active (last change 1997-08-28, GRANTED)
  MC135797  Motor Carrier of Property (Except Household Goods): Active (last change 2026-08-18, Administrative Correction)
  MC135797  Broker of Property (Except Household Goods): Active (last change 2009-02-27, GRANTED)
  MC135797  Broker of Household Goods: Active (last change 2019-12-26, GRANTED)

Insurance on file: BIPD $3,500,000 (listed minimum $1,000,000) | Cargo filed: yes
  BIPD (liability) Primary: up to $1,000,000, Self-Insured, effective 1993-03-01
  BIPD (liability) Excess: up to $2,500,000, Ace American Insurance Company, effective 2025-12-31
  BIPD (liability) Primary: up to $1,000,000, Palisades Insurance Company, effective 1993-03-01
  Surety / bond Primary: up to $75,000, Travelers Casualty and Surety Company of America, effective 2014-01-13
  Cargo Primary: up to $5,000, Travelers Casualty and Surety Company of America, effective 2023-10-23

Flags: none from these checks

Source: FMCSA public data, data.transportation.gov. May lag reality; not legal advice.
Daily alerts when a carrier's authority or insurance changes: https://carrierwatch.judestrahm.workers.dev
```

Name search lists matches (largest fleets first); run `--dot` on the one you want:

```
$ carrier-check --name "schneider national"
USDOT 264184   SCHNEIDER NATIONAL CARRIERS INC          GREEN BAY, WI  status=A  power units=9866
USDOT 147119   SCHNEIDER NATIONAL WEST INC              WILSONVILLE, OR  status=I  power units=634
...
```

Exit codes: 0 found, 1 not found, 2 bad input, 3 network/API error.

### As a module

```python
from fmcsa_carrier_check import lookup, parse_number

kind, num = parse_number("MC135797")      # ("mc", "135797")
report = lookup(kind, num)                # dict, or None if not found
print(report["legal_name"], [f["id"] for f in report["flags"]])
```

## Red flags it checks

Only what the datasets contain: no active operating authority, authority or USDOT number under 90 days old, pending authority, census record not active, no liability (BIPD) filing on record, BIPD on file below the listed minimum, broker/forwarder bond not on file, pending or recent liability cancellation, suspension/revocation notices in the last 12 months, and a census profile not updated in over 24 months. A flag is a prompt to look closer, not a verdict.

## Data source

FMCSA public data from [data.transportation.gov](https://data.transportation.gov) (U.S. Department of Transportation open data), read via the Socrata API with no key:

| Dataset | ID |
|---|---|
| Company Census File | `az4n-8mr2` |
| Motus Carrier - All With History | `inys-ebih` |
| Motus AuthHist - All With History | `yu5v-wbh6` |
| Motus Insur - All With History | `c5y8-a4uz` |
| Motus InsHist - All With History | `3uet-3z4i` |
| Motus RevokeSuspend - All With History | `wb4f-neki` |

Requests use a descriptive User-Agent, 25 s timeouts, a short pause between calls and one retry. Please keep batch use gentle.

## Limitations

- Data lags reality: FMCSA publishes on its own schedule, and filings, cancellations and status changes can show up late or be wrong.
- This is not legal advice, a safety rating or a credit check. Verify anything important on [FMCSA SAFER / L&I](https://li-public.fmcsa.dot.gov/) and with the insurer.
- Insurance shown is what FMCSA has on file, not proof of current coverage.
- Not affiliated with or endorsed by FMCSA or the U.S. DOT.

## Tests

```
python -m unittest discover -s tests
```

Unit tests use recorded API responses (J B Hunt, USDOT 80806, contact fields removed) so they run offline.

## Want alerts when a carrier's authority or insurance changes?

A one-off lookup only tells you the state today. [Carrier Watch](https://carrierwatch.judestrahm.workers.dev) checks your carriers daily and emails you when authority or insurance changes ($29/mo). There is also a free carrier check page there.

## License

MIT
