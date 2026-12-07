"""Builds the MANGANEX IBM real-data package from values transcribed out of
Indian Bureau of Mines (IBM) MCDR inspection reports for MOIL mines.

Every row carries the report URL it came from. Nothing here is estimated:
blanks mean the report did not state the value. Derived columns
(shortfall_pct, suggested_confidence, daily averages) are computed in this
script and named as derived.
"""
import csv, json, os, shutil

# Writes next to this script (data/ibm/ in the repo).
OUT = os.path.dirname(os.path.abspath(__file__))
os.makedirs(OUT, exist_ok=True)

SRC = {
    "BAL24": ("https://ibm.gov.in/writereaddata/files/1748946720683ecf2058f67mcdr_Balaghat_182.300_hect..pdf", "2024-11-28", "Jabalpur"),
    "BAL23": ("https://ibm.gov.in/writereaddata/files/170644456565b647150fd56mcdr_balaghat_182.3_Hect.pdf", "2023-10-10", "Jabalpur"),
    "UKW":   ("https://ibm.gov.in/writereaddata/files/1730980127672ca91f29bd1mcdr_Ukwa_199.067_hect..pdf", "2023-09-25", "Jabalpur"),
    "TIR":   ("https://ibm.gov.in/writereaddata/files/174334130967e946fd3c779mcdr_Tirodi_254.593_hect..pdf", "2024-10-02", "Jabalpur"),
    "SIT":   ("https://ibm.gov.in/writereaddata/files/174332742667e910c2056e0mcdr_Sitapathore_43.353_Hect..pdf", "2024-10-02", "Jabalpur"),
    "CHK":   ("https://ibm.gov.in/writereaddata/files/17180860926667e9cccd878mcdr_rep_Chikla_28.6.2023_OPG.pdf", "2023-06-28", "Nagpur"),
    "DBZ":   ("https://ibm.gov.in/writereaddata/files/08202018160439MCDR%20Dongri%20Main%20Lease.pdf", "2017-12-27", "Nagpur"),
    "KAN":   ("https://ibm.gov.in/writereaddata/files/08162018180251MCDR%20kandri.pdf", "2017-09-13", "Nagpur"),
    "MUN":   ("https://ibm.gov.in/writereaddata/files/1687868888649ad5d8498a1mcdr_rep_revisedMUNSAR.pdf", "2022-01-19", "Nagpur"),
    "BEL":   ("https://ibm.gov.in/writereaddata/files/17180862706667ea7e25783mcdr_rep_Beldongari.pdf", "2023-05-15", "Nagpur"),
    "GUM":   ("https://ibm.gov.in/writereaddata/files/05202022152703Gumgaon_35_MCDR_MKK.pdf", "2021-12-01", "Nagpur"),
}

def src(k):
    return {"source_url": SRC[k][0], "inspection_date": SRC[k][1]}

# ---------------------------------------------------------------- mines
# site_id follows data/moil_sites.json in the repo. Tirodi and Sitapatore are
# left unassigned (see README: Sitapatore is in Balaghat district MP per IBM,
# not at the Bhandara coordinate the repo currently uses).
mines = [
    dict(mine_id="balaghat_bharveli", mine_name="Balaghat Manganese Mine (Bharveli)", site_id="balaghat", district="Balaghat", state="Madhya Pradesh", ibm_mine_code="40MPR01002", lease_area_ha=182.3004, working_type="underground", mining_method="Cut and fill with hydraulic sand stowing", first_opened="1901", ibm_regional_office="Jabalpur", repo_lat=21.8502, repo_lon=80.2274, latest_report="BAL24"),
    dict(mine_id="ukwa", mine_name="Ukwa Manganese Mine", site_id="balaghat", district="Balaghat", state="Madhya Pradesh", ibm_mine_code="40MPR01018", lease_area_ha=199.047, working_type="underground", mining_method="Cut and fill with pre-mining support, hydraulic sand stowing", first_opened="", ibm_regional_office="Jabalpur", repo_lat=21.9708, repo_lon=80.4666, latest_report="UKW"),
    dict(mine_id="tirodi", mine_name="Tirodi Manganese Mine", site_id="", district="Balaghat", state="Madhya Pradesh", ibm_mine_code="40MPR01017", lease_area_ha=254.593, working_type="opencast", mining_method="In-situ and dump mining, drilling and blasting, semi-mechanised sorting", first_opened="1962", ibm_regional_office="Jabalpur", repo_lat=21.6836, repo_lon=79.725, latest_report="TIR"),
    dict(mine_id="sitapatore", mine_name="Sitapatore Manganese Mine", site_id="", district="Balaghat", state="Madhya Pradesh", ibm_mine_code="40MPR01016", lease_area_ha=43.35, working_type="opencast", mining_method="Semi-mechanised opencast, manual sorting", first_opened="", ibm_regional_office="Jabalpur", repo_lat="", repo_lon="", latest_report="SIT"),
    dict(mine_id="kandri", mine_name="Kandri Mine", site_id="nagpur", district="Nagpur", state="Maharashtra", ibm_mine_code="40MSH14008", lease_area_ha=83.06, working_type="underground", mining_method="Overhand flat-back cut and fill (plus dump mining)", first_opened="1898", ibm_regional_office="Nagpur", repo_lat=21.4205, repo_lon=79.2764, latest_report="KAN"),
    dict(mine_id="munsar", mine_name="Munsar Mine", site_id="nagpur", district="Nagpur", state="Maharashtra", ibm_mine_code="40MSH14010", lease_area_ha=108.63, working_type="underground", mining_method="Cut and fill stoping", first_opened="", ibm_regional_office="Nagpur", repo_lat=21.3981, repo_lon=79.2795, latest_report="MUN"),
    dict(mine_id="beldongri", mine_name="Beldongri Mine", site_id="nagpur", district="Nagpur", state="Maharashtra", ibm_mine_code="40MSH14002", lease_area_ha=12.99, working_type="underground", mining_method="Overhand cut and fill", first_opened="", ibm_regional_office="Nagpur", repo_lat=21.408, repo_lon=79.266, latest_report="BEL"),
    dict(mine_id="gumgaon", mine_name="Gumgaon (Khapapeth) Mine, 35.97 ha lease", site_id="nagpur", district="Nagpur", state="Maharashtra", ibm_mine_code="40MSH14049", lease_area_ha=35.97, working_type="underground", mining_method="Overhand cut and fill with hydraulic sand stowing", first_opened="2000", ibm_regional_office="Nagpur", repo_lat=21.4, repo_lon=78.983333, latest_report="GUM"),
    dict(mine_id="chikla", mine_name="Chikla Mine", site_id="bhandara", district="Bhandara", state="Maharashtra", ibm_mine_code="40MSH05001", lease_area_ha=150.64, working_type="underground", mining_method="Underground (levels -170 to -470 ft)", first_opened="", ibm_regional_office="Nagpur", repo_lat=21.5385, repo_lon=79.7523, latest_report="CHK"),
    dict(mine_id="dongri_buzurg", mine_name="Dongri Buzurg Mine, main lease 46.25 ha", site_id="bhandara", district="Bhandara", state="Maharashtra", ibm_mine_code="40MSH05002", lease_area_ha=46.25, working_type="opencast", mining_method="Fully mechanised opencast", first_opened="1934", ibm_regional_office="Nagpur", repo_lat=21.5502, repo_lon=79.694, latest_report="DBZ"),
]
for m in mines:
    k = m.pop("latest_report")
    m["latest_report_url"], m["latest_inspection_date"] = SRC[k][0], SRC[k][1]

# ---------------------------------------------------------------- production
# label: 'labelled' = report names the columns proposed/actual;
# 'inferred_by_match' = columns unlabelled, assigned because the review-year
# pair in the same report matches; 'ambiguous' = could not be assigned safely.
P = []
def prod(mine, k, rows, label, note=""):
    for fy, prop, act, *rest in rows:
        extra = rest[0] if rest else {}
        P.append(dict(mine_id=mine, fiscal_year=fy, rom_proposed_t=prop, rom_actual_t=act,
                      column_label=label, partial_year=extra.get("partial", False),
                      note=extra.get("note", note), **src(k)))

prod("balaghat_bharveli", "BAL23", [
    ("2018-19", 455897, 328731), ("2019-20", 594813, 374374), ("2020-21", 643983, 345072),
    ("2021-22", 668566, 330440), ("2022-23", 349755, 328975)], "inferred_by_match",
    "5-year table unlabelled; 2022-23 pair equals the labelled review-year proposed/actual")
prod("balaghat_bharveli", "BAL24", [("2023-24", 382383, 382383)], "labelled")
prod("ukwa", "UKW", [
    ("2017-18", 32000, 23930), ("2018-19", 55000, 49303), ("2019-20", 114000, 89994),
    ("2020-21", 114000, 74884), ("2021-22", 101500, 94587), ("2022-23", 113470, 113946)],
    "inferred_by_match", "Unlabelled series; last pair equals labelled review-year 113470/113946. Report heads that section 'FY 2023-24'")
prod("tirodi", "TIR", [("2023-24", 109000, 109000,
    {"note": "Item 3b. Item 1e of same report gives 2023-24 pit production 26766 t - conflict left as-is"})], "labelled")
prod("sitapatore", "SIT", [("2023-24", 409096, 16985,
    {"note": "Actual = opencast 10716 + dump 6269. Saleable proposed 27000. Violation issued for shortfall"})], "labelled")
prod("chikla", "CHK", [
    ("2018-19", 180000, 175609), ("2019-20", 180000, 179524), ("2020-21", 180000, 171882),
    ("2021-22", 180000, 179974), ("2022-23", 200000, 179991)], "labelled")
prod("dongri_buzurg", "DBZ", [
    ("2012-13", 600000, 390001), ("2013-14", 364994, 364997), ("2014-15", 337197, 337197),
    ("2015-16", 350000, 281215), ("2016-17", 450000, 252664)], "inferred_by_match",
    "Unlabelled series; 2016-17 pair equals labelled review-year 450000/252664. Opencast, main lease only")
prod("kandri", "KAN", [
    ("2012-13", 95600, 71460), ("2013-14", 96600, 71294), ("2014-15", 95350, 76336),
    ("2015-16", 94750, 69794), ("2016-17", 108600, 76372)], "inferred_by_match",
    "Columns unlabelled; 2016-17 pair equals labelled review-year 108600/76372. Latest public IBM report found for Kandri is the 2017 inspection")
prod("munsar", "MUN", [
    ("2016-17", 50000, 45488), ("2017-18", 50000, 49987), ("2018-19", 50000, 49744),
    ("2019-20", 50000, 49966), ("2020-21", 50000, 40726)], "labelled")
prod("beldongri", "BEL", [
    ("2018-19", 32000, 31921), ("2019-20", 30000, 26610), ("2020-21", 30000, 14369),
    ("2021-22", 30000, 12625),
    ("2022-23", 18410, 4480, {"note": "Remarks section gives the proposal as 18140 t - conflicts with table"})], "labelled")
prod("gumgaon", "GUM", [
    ("2017-18", 38000, 39729), ("2018-19", 60000, 37933), ("2019-20", 53000, 41119),
    ("2020-21", 53000, 38939.59),
    ("2021-22", 80000, 40226.58, {"partial": True, "note": "Actual covers Apr-Nov 2021 only; do not compute a full-year shortfall"})],
    "labelled", "Report says earlier-year columns are not clearly labelled; treated as proposed/actual")

site_of = {m["mine_id"]: m["site_id"] for m in mines}
for r in P:
    r["site_id"] = site_of[r["mine_id"]]
    if r["partial_year"] or not r["rom_proposed_t"]:
        r["shortfall_pct"] = ""
    else:
        r["shortfall_pct"] = round((r["rom_proposed_t"] - r["rom_actual_t"]) / r["rom_proposed_t"] * 100, 2) + 0.0
        if r["shortfall_pct"] == 0: r["shortfall_pct"] = 0.0
    r["avg_daily_actual_t_365d"] = "" if r["partial_year"] else round(r["rom_actual_t"] / 365, 1)

# ---------------------------------------------------------------- reserves
UNFC = {
    "111": ("Proved mineral reserve", "reserve", 0.95),
    "121": ("Probable mineral reserve", "reserve", 0.85),
    "122": ("Probable mineral reserve", "reserve", 0.80),
    "211": ("Feasibility mineral resource", "resource", 0.70),
    "221": ("Prefeasibility mineral resource", "resource", 0.60),
    "222": ("Prefeasibility mineral resource", "resource", 0.55),
    "332": ("Indicated mineral resource", "resource", 0.40),
    "333": ("Inferred mineral resource", "resource", 0.25),
}
R = []
def res(mine, k, as_on, code, t, note=""):
    if code in UNFC:
        cat, kind, conf = UNFC[code]
    else:
        cat, kind, conf = code, ("resource" if "resource" in code else "reserve"), ""
    R.append(dict(mine_id=mine, site_id=site_of[mine], as_on_date=as_on, unfc_code=code if code in UNFC else "",
                  category=cat, kind=kind, tonnes=t, suggested_confidence=conf, note=note, **src(k)))

res("balaghat_bharveli", "BAL24", "2024-04-01", "reserve (UNFC code not stated)", 13577198)
res("balaghat_bharveli", "BAL24", "2024-04-01", "resource UNFC 211 + 332 combined", 11285361)
res("balaghat_bharveli", "BAL24", "2023-04-01", "reserve (UNFC code not stated)", 13959581, "BAL23 report gives 14244963 t for the same date - conflict")
res("balaghat_bharveli", "BAL23", "2023-04-01", "reserve (UNFC code not stated)", 14244963, "BAL24 report gives 13959581 t for the same date - conflict")
res("balaghat_bharveli", "BAL23", "2023-04-01", "resource UNFC 211 + 332 combined", 10520861)
res("ukwa", "UKW", "2024-03-31", "111", 1092329)
res("ukwa", "UKW", "2024-03-31", "122", 1174187)
res("tirodi", "TIR", "2024-03-31", "reserve (UNFC code not stated)", 772198)
res("tirodi", "TIR", "2023-04-01", "reserve (UNFC code not stated)", 798964)
res("sitapatore", "SIT", "2024-03-31", "reserve (UNFC code not stated)", 331205.84)
for code, t in [("111", 1488942), ("121", 434331), ("211", 368355), ("222", 2598901)]:
    res("chikla", "CHK", "2022-01-31", code, t, "Date printed as 31/01/2022")
for code, t in [("111", 119828), ("121", 24568)]:
    res("beldongri", "BEL", "2021-12-01", code, t)
for code, t in [("111", 1964009), ("121", 205625), ("211", 407015), ("222", 1554973), ("332", 801955), ("333", 281190)]:
    res("munsar", "MUN", "2021-04-01", code, t, "Report labels date both 01/04/20 and 01.04.2021")
for code, t in [("111", 2747134), ("221", 5710187), ("332", 218750)]:
    res("gumgaon", "GUM", "2021-04-01", code, t, "35.97 ha lease only")
res("kandri", "KAN", "2017-04-01", "reserve (UNFC code not stated)", 1568451)
res("dongri_buzurg", "DBZ", "2017-04-01", "reserve (UNFC code not stated)", 10880612, "Unit not printed; assumed tonnes")

# ---------------------------------------------------------------- grade-wise
G = []
BANDS = {"<25": (0, 25), "25-35": (25, 35), "35-46": (35, 46), ">=46": (46, None)}
def grade(mine, k, fy, band, opening=None, production=None, despatch=None, closing=None, price=None, note=""):
    lo, hi = BANDS[band]
    G.append(dict(mine_id=mine, site_id=site_of[mine], fiscal_year=fy, grade_band_mn_pct=band,
                  grade_low_pct=lo, grade_high_pct="" if hi is None else hi,
                  opening_stock_t=opening if opening is not None else "", production_t=production if production is not None else "",
                  despatch_t=despatch if despatch is not None else "", closing_stock_t=closing if closing is not None else "",
                  ex_mine_price_inr_per_t=price if price is not None else "", note=note, **src(k)))

for b, o, p, d, c, pr in [("<25", 1892.28, 37734.80, 21172.31, 18454.77, 5154.44),
                          ("25-35", 1235.103, 137651.42, 136463.22, 2423.303, 3808.49),
                          (">=46", 825.89, 117562, 112088.69, 6299.2, 25074.28)]:
    grade("balaghat_bharveli", "BAL23", "2022-23", b, o, p, d, c, pr)
for b, o, p, d, c, pr in [("<25", 18454.77, 108816.669, 70088.630, 57182.809, 3436.01),
                          ("25-35", 2423.303, 134372.807, 136563.140, 232.970, 2668.27),
                          (">=46", 6299.200, 134451.00, 140261.470, 488.730, 19572.05)]:
    grade("balaghat_bharveli", "BAL24", "2023-24", b, o, p, d, c, pr)
for b, c, pr in [("<25", 16817, 4709.07), ("25-35", 3101, 9942.03), ("35-46", 37.92, 15243.41), (">=46", 4.08, 24142)]:
    grade("ukwa", "UKW", "2022-23", b, closing=c, price=pr, note="Stock figures printed as ROM stock")
for b, c, pr in [("<25", 20001.68, 2426.68), ("25-35", 29259.90, 6023.78), ("35-46", None, 11688.23)]:
    grade("tirodi", "TIR", "2023-24", b, closing=c, price=pr, note="Closing stock as on 01.04.2024")
for b, pr in [("25-35", 6803.20), ("35-46", 12002.51)]:
    grade("sitapatore", "SIT", "2023-24", b, price=pr)
for b, c, pr in [("<25", 0.450, None), ("25-35", 172.710, 6090.37), ("35-46", 65.250, 12525.70)]:
    grade("chikla", "CHK", "2022-23", b, closing=c, price=pr)
for b, o, c, pr in [("<25", 859.947, 1042.9, 4591.55), ("25-35", 0.370, 90.020, 5899.86), ("35-46", 289.0, 112.62, 14468.46)]:
    grade("beldongri", "BEL", "2022-23", b, opening=o, closing=c, price=pr)
for b, o, p, d, c, pr in [("<25", 0, 97, 0, 97, None),
                          ("25-35", 4131.300, 23321.890, 25206.860, 2246.330, 7229.73),
                          ("35-46", 1437.000, 13717.920, 14746.060, 408.860, None)]:
    grade("gumgaon", "GUM", "2020-21", b, o, p, d, c, pr)
grade("gumgaon", "GUM", "2020-21", ">=46", price=13639.75, note="Price printed for 46%+ band though no 46%+ production is listed")

# ---------------------------------------------------------------- economics / operations
E = []
def econ(mine, k, fy, **kw):
    row = dict(mine_id=mine, site_id=site_of[mine], fiscal_year=fy)
    for c in ["cost_of_production_inr_per_t", "saleable_proposed_t", "saleable_actual_t", "recovery_pct",
              "rejects_proposed_t", "rejects_actual_t", "overburden_proposed_m3", "overburden_actual_m3",
              "sand_stowing_proposed_m3", "sand_stowing_actual_m3", "boreholes_proposed", "boreholes_actual",
              "drilling_proposed_m", "drilling_actual_m", "exploration_spend_proposed_lakh_inr",
              "exploration_spend_actual_lakh_inr", "note"]:
        row[c] = kw.get(c, "")
    row.update(src(k)); E.append(row)

econ("balaghat_bharveli", "BAL23", "2022-23", cost_of_production_inr_per_t=8346.95, saleable_proposed_t=314780, saleable_actual_t=292948.22,
     rejects_proposed_t=34976, rejects_actual_t=36026.78, overburden_proposed_m3=44494, overburden_actual_m3=8810,
     sand_stowing_proposed_m3=79855, sand_stowing_actual_m3=77102, boreholes_proposed=5, boreholes_actual=8,
     exploration_spend_proposed_lakh_inr=104.80, exploration_spend_actual_lakh_inr=190.367, note="Boreholes are backlog boreholes")
econ("balaghat_bharveli", "BAL24", "2023-24", cost_of_production_inr_per_t=6909.03, saleable_proposed_t=344145, saleable_actual_t=377640.476,
     rejects_proposed_t=38238, rejects_actual_t=4743, overburden_proposed_m3=28908, overburden_actual_m3=24245,
     sand_stowing_proposed_m3=89048, sand_stowing_actual_m3=81283, boreholes_proposed=5, boreholes_actual=26,
     drilling_proposed_m=3270, drilling_actual_m=11140, exploration_spend_proposed_lakh_inr=130.80, exploration_spend_actual_lakh_inr=334.20)
econ("ukwa", "UKW", "2022-23", cost_of_production_inr_per_t=6198.51, recovery_pct=100, rejects_proposed_t=10150, rejects_actual_t=0,
     sand_stowing_proposed_m3=30000, sand_stowing_actual_m3=28000, note="Cost basis (per tonne) not printed")
econ("tirodi", "TIR", "2023-24", saleable_actual_t=109000, overburden_proposed_m3=405520, overburden_actual_m3=146564)
econ("sitapatore", "SIT", "2023-24", saleable_proposed_t=27000, saleable_actual_t=16985, overburden_proposed_m3=194548,
     overburden_actual_m3=125234.11, boreholes_proposed=9, boreholes_actual=0)
econ("chikla", "CHK", "2022-23", cost_of_production_inr_per_t=7460.48, recovery_pct=100, boreholes_proposed=4, boreholes_actual=2)
econ("beldongri", "BEL", "2022-23", cost_of_production_inr_per_t=31130.40)
econ("munsar", "MUN", "2020-21", recovery_pct=99, rejects_actual_t=169)
econ("gumgaon", "GUM", "2020-21", cost_of_production_inr_per_t=6504.93, note="Inspector notes cost calculation was not done properly")
econ("gumgaon", "GUM", "2021-22", saleable_actual_t=35397.051, recovery_pct=88, rejects_proposed_t=8000, rejects_actual_t=4830,
     note="Apr-Nov 2021 only; proposed recovery 90%")
econ("kandri", "KAN", "2016-17", recovery_pct="", note="Proposed recovery 83% incl. fines; sub-grade 8182 t (proposed 17230 t)")
econ("dongri_buzurg", "DBZ", "2016-17", recovery_pct=83, overburden_proposed_m3=1730178, overburden_actual_m3=3874603,
     note="Rejects 31422 m3 (proposed 25714 m3); stripping ratio actual 1:16 vs proposed 1:4")

# ---------------------------------------------------------------- equipment
Q = []
def eq(mine, k, etype, count, cap="", unit="", note=""):
    Q.append(dict(mine_id=mine, site_id=site_of[mine], equipment_type=etype, count=count,
                  capacity=cap, capacity_unit=unit, note=note, **src(k)))
for t, n, c, u in [("Winding engine (electric)", 1, 422, "kg"), ("Winding engine (electric)", 1, 250, "kg"),
                   ("Diesel generator", 2, 1500, "kWh (as printed)"), ("Diesel generator", 1, 500, "kWh (as printed)"),
                   ("Ventilation fan", 3, "", ""), ("Pump (electric)", 9, 2000, "L/min"), ("Tipper", 6, 9, "m3"),
                   ("Air compressor", 9, 28, "m3/min"), ("Locomotive (non-electric)", 4, 3, "t"), ("Explosive van", 1, "", ""),
                   ("Crusher", 3, "", ""), ("Conveyor belt", 5, "", ""), ("Front end loader", 1, "", "")]:
    eq("chikla", "CHK", t, n, c, u, "Fan capacity printed as placeholder 99999" if t == "Ventilation fan" else "")
for t, n, c, u in [("Air compressor", 2, 17, "m3/min"), ("Dumper", 2, 10, "t"), ("Front end loader", 1, "", ""),
                   ("Diesel generator", 1, 400, "kWh (as printed)"), ("Haulage (electric)", 1, "", ""), ("Ventilation fan", 1, "", ""),
                   ("Winding engine (electric)", 1, 7607, "kg"), ("Rock drill (non-electric)", 6, 320, "mm"),
                   ("Pump (electric)", 9, "", ""), ("Jeep/tractor", 1, "", "")]:
    eq("beldongri", "BEL", t, n, c, u)
for t, n in [("Hydraulic shovel", 1), ("Dozer", 1), ("Tipper", 2), ("Blast hole drill", 1), ("Front end loader", 1)]:
    eq("sitapatore", "SIT", t, n)
eq("tirodi", "TIR", "Dumper", 10, note="List ends with 'etc.'"); eq("tirodi", "TIR", "Shovel", 5, note="List ends with 'etc.'")
for t, n in [("Pump", 17), ("Locomotive", 7), ("Tipper", 3), ("Loader", 2), ("Winding engine", 1),
             ("Air compressor", 4), ("Ventilation fan", 1), ("Rock drill", 1)]:
    eq("gumgaon", "GUM", t, n, note="Combined for all Gumgaon leases")
for t, c, u in [("Ventilation fan", 300, "m3/h"), ("Rock drill (non-electric)", 32, "mm"), ("Diesel generator", 1500, "kWh (as printed)"),
                ("Air compressor", 1000, "m3/min (as printed)"), ("Front end loader", 0.9, "m3"), ("Air compressor", 600, "m3/min (as printed)"),
                ("Backhoe", 1.1, "m3"), ("Electric conveyor", 40, "t/h"), ("Crane", 12, "t"), ("Explosive van", 1, "t"), ("Jeep/tractor", 60, "HP")]:
    eq("ukwa", "UKW", t, "", c, u, "Count not printed")

# ---------------------------------------------------------------- inspection findings
F = []
def find(mine, k, kind, text, rule=""):
    F.append(dict(mine_id=mine, site_id=site_of[mine], finding_type=kind, rule=rule, text=text, **src(k)))
find("balaghat_bharveli", "BAL24", "violation", "Development lagging behind approved mining plan proposal.", "MCDR 2017 r.11(1)")
find("balaghat_bharveli", "BAL24", "violation", "Retaining wall / garland drain of 140 m proposed but not constructed.", "MCDR 2017 r.11(1)")
find("balaghat_bharveli", "BAL24", "violation", "Only 100 saplings planted against 3,000 proposed.", "MCDR 2017 r.11(1)")
find("balaghat_bharveli", "BAL24", "violation", "Old pit backfill 650 m3 against 23,126 m3 proposed. Show-cause notice issued 20.02.2025.", "MCDR 2017 r.11(1)")
find("balaghat_bharveli", "BAL24", "observation", "Exploration 2023-24: 26 boreholes (11,140 m) drilled against 5 proposed; spend Rs 334.20 lakh vs 130.80 lakh proposed.")
find("balaghat_bharveli", "BAL23", "violation", "Less development and less overburden generated than proposed.")
find("balaghat_bharveli", "BAL23", "violation", "Mineral rejects stacked at places without the 7.5 m barrier.")
find("balaghat_bharveli", "BAL23", "violation", "Lease-area utilisation and land-use figures in annual return incorrect.")
find("ukwa", "UKW", "observation", "No violations. Development 240 m horizontal and 132 m vertical; sand stowing 28,000 m3 of 30,000 m3 proposed.")
find("tirodi", "TIR", "observation", "No violations. Overburden removal 146,564 m3 against 405,520 m3 proposed.")
find("sitapatore", "SIT", "violation", "No exploration against 9 boreholes proposed for 2023-24.", "MCDR 2017 r.11(1), letter 27.03.2025")
find("sitapatore", "SIT", "violation", "Production only from Pit 6; Pit 3 not opened (one pit worked against two proposed).", "MCDR 2017 r.11(1)")
find("sitapatore", "SIT", "violation", "ROM (16,985 t vs 409,096 t), saleable ore and overburden below proposal.", "MCDR 2017 r.11(1)")
find("chikla", "CHK", "observation", "No violations. ROM 179,991 t vs 200,000 t proposed in 2022-23; 2 of 4 proposed boreholes drilled.")
find("beldongri", "BEL", "violation", "Violation letter issued for non-compliance with approved proposals; ROM fell to 4,480 t in 2022-23 against 18,410 t proposed.")
find("munsar", "MUN", "violation", "Violation issued for slippage in exploration drilling: 16 of 52 proposed boreholes drilled; 3 of the backlog completed.")
find("gumgaon", "GUM", "violation", "Land-use mismatch, mineral rejects missing from annual return, despatch and cost-of-production errors, combined machinery reporting. Show-cause 19.05.2022.", "MCDR 2017 r.45(7)")
find("gumgaon", "GUM", "observation", "High-speed shaft from -300L to -900L being sunk in the 35.97 ha lease; working levels -200 to -300.")
find("kandri", "KAN", "observation", "No violations. 3 of 8 backlog boreholes drilled each year in 2015-16 and 2016-17; exploration spend Rs 49.2 lakh.")
find("dongri_buzurg", "DBZ", "observation", "No violations. Stripping ratio 1:16 actual against 1:4 proposed; overburden 3.87 million m3.")

# ---------------------------------------------------------------- write
def write(name, rows, cols=None):
    cols = cols or list(rows[0].keys())
    with open(os.path.join(OUT, name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows)
    return len(rows), len(cols)

pcols = ["mine_id", "site_id", "fiscal_year", "rom_proposed_t", "rom_actual_t", "shortfall_pct", "avg_daily_actual_t_365d",
         "partial_year", "column_label", "note", "source_url", "inspection_date"]
stats = {
    "mines.csv": write("mines.csv", mines),
    "annual_production.csv": write("annual_production.csv", P, pcols),
    "reserves.csv": write("reserves.csv", R),
    "grade_production.csv": write("grade_production.csv", G),
    "mine_operations.csv": write("mine_operations.csv", E),
    "equipment_roster.csv": write("equipment_roster.csv", Q),
    "inspection_findings.csv": write("inspection_findings.csv", F),
}
srows = [dict(key=k, url=v[0], inspection_date=v[1], ibm_regional_office=v[2]) for k, v in SRC.items()]
stats["sources.csv"] = write("sources.csv", srows)

bundle = {"generated": "2026-12-07", "publisher": "Indian Bureau of Mines (MCDR inspection reports)",
          "mines": mines, "annual_production": P, "reserves": R, "grade_production": G,
          "mine_operations": E, "equipment_roster": Q, "inspection_findings": F, "sources": srows}
json.dump(bundle, open(os.path.join(OUT, "ibm_moil_dataset.json"), "w"), indent=1, default=str)
for k, (r, c) in stats.items():
    print(f"{k:26s} {r:3d} rows x {c:2d} cols")
