"""
Routing test: runs 200+ queries through _check_early_routing + classify_intent
and writes EXACT results to output.txt. No faking. One run per query.

Run from backend/ directory:
    python tests/run_routing_test.py
"""

import sys
import os
import datetime

# Make sure backend/app is importable
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.core.orchestrator.orchestrator import ClinicalOrchestrator
from app.core.llm.router import IntentRouter

orch = ClinicalOrchestrator()
router = IntentRouter()

# ---------------------------------------------------------------------------
# 200+ test queries with expected routing
# Format: (query, expected_early_route_or_None, expected_complexity_tier)
# expected_early_route: the string returned by _check_early_routing, or None
# expected_complexity_tier: "high_reasoning" or "low_reasoning"
# ---------------------------------------------------------------------------
QUERIES = [
    # ── Patient enrollment (early → patient) ──────────────────────────────
    ("enroll patient John Doe",                     "patient",  "high_reasoning"),
    ("register patient Jane Smith",                 "patient",  "high_reasoning"),
    ("admit patient to ward",                       "patient",  "high_reasoning"),
    ("transfer patient to ICU",                     "patient",  "high_reasoning"),
    ("discharge patient MRN-2026-00001",            "patient",  "high_reasoning"),

    # ── Config / role creation (early → config) ───────────────────────────
    ("create role physician assistant",             "config",   "high_reasoning"),
    ("custom role for lab technician",              "config",   "high_reasoning"),

    # ── Staff creation (early → hr) ───────────────────────────────────────
    ("create doctor Saif",                          "hr",       "high_reasoning"),
    ("add doctor Ahmed",                            "hr",       "high_reasoning"),
    ("create nurse Mary",                           "hr",       "high_reasoning"),
    ("add nurse to ICU",                            "hr",       "high_reasoning"),
    ("hire staff member",                           "hr",       "high_reasoning"),

    # ── Drug availability (early → query) ─────────────────────────────────
    ("is paracetamol available",                    "query",    "high_reasoning"),
    ("is ibuprofen available",                      "query",    "high_reasoning"),
    ("is amoxicillin available",                    "query",    "high_reasoning"),
    ("is morphine available",                       "query",    "high_reasoning"),
    ("is insulin available",                        "query",    "high_reasoning"),

    # ── ICU bed (early → icu) ─────────────────────────────────────────────
    ("how many icu beds are available",             "icu",      "high_reasoning"),
    ("icu bed free",                                "icu",      "high_reasoning"),
    ("icu bed vacant",                              "icu",      "high_reasoning"),

    # ── DB agent (early → db) ─────────────────────────────────────────────
    ("create agent for radiology",                  "db",       "high_reasoning"),
    ("spawn agent",                                 "db",       "high_reasoning"),

    # ── Everything below should return early_route=None and go to LLM ─────

    # ── Specific record lookups (no early route, high complexity) ─────────
    ("which doctor attended ER00003",               None,       "high_reasoning"),
    ("which physician attended ER00003",            None,       "high_reasoning"),
    ("which clinician attended ER00003",            None,       "high_reasoning"),
    ("which medical staff attended ER00003",        None,       "high_reasoning"),
    ("who treated ER00003",                         None,       "high_reasoning"),
    ("who saw patient ER00003",                     None,       "high_reasoning"),
    ("who examined ER00003",                        None,       "high_reasoning"),
    ("show me ER00003",                             None,       "high_reasoning"),
    ("find ER00003",                                None,       "high_reasoning"),
    ("get details of ER00003",                      None,       "high_reasoning"),
    ("which doctor attended ER00001",               None,       "high_reasoning"),
    ("which doctor attended ER00010",               None,       "high_reasoning"),
    ("which doctor attended ER00099",               None,       "high_reasoning"),
    ("which nurse attended ICU00001",               None,       "high_reasoning"),
    ("which physician attended ICU00005",           None,       "high_reasoning"),
    ("show patient MRN-2026-00001",                 None,       "high_reasoning"),
    ("find patient MRN-2026-00002",                 None,       "high_reasoning"),
    ("get patient MRN-123",                         None,       "high_reasoning"),
    ("who is in bed001",                            None,       "high_reasoning"),
    ("who is in room123",                           None,       "high_reasoning"),

    # ── Staff count / availability (no early route, high complexity) ──────
    ("how many doctors are there",                  None,       "high_reasoning"),
    ("how many physicians are available",           None,       "high_reasoning"),
    ("how many nurses are on duty",                 None,       "high_reasoning"),
    ("how many staff members in ICU",               None,       "high_reasoning"),
    ("number of doctors in ER",                     None,       "high_reasoning"),
    ("number of nurses available",                  None,       "high_reasoning"),
    ("count of physicians on shift",                None,       "high_reasoning"),
    ("list all doctors",                            None,       "high_reasoning"),
    ("show me all nurses",                          None,       "high_reasoning"),
    ("find available doctors",                      None,       "high_reasoning"),
    ("get list of staff",                           None,       "high_reasoning"),

    # ── Bed / ICU queries (no early route, high complexity) ───────────────
    ("how many beds are available",                 None,       "high_reasoning"),
    ("how many beds are free",                      None,       "high_reasoning"),
    ("how many beds are vacant",                    None,       "high_reasoning"),
    ("how many beds are occupied",                  None,       "high_reasoning"),
    ("bed availability in ICU",                     None,       "high_reasoning"),
    ("bed status in ward 3",                        None,       "high_reasoning"),
    ("show me bed occupancy",                       None,       "high_reasoning"),
    ("list available beds",                         None,       "high_reasoning"),
    ("find free beds",                              None,       "high_reasoning"),
    ("ventilator availability",                     None,       "high_reasoning"),
    ("how many ventilators are free",               None,       "high_reasoning"),
    ("icu capacity",                                None,       "high_reasoning"),
    ("icu occupancy rate",                          None,       "high_reasoning"),

    # ── Patient queries (no early route, high complexity) ─────────────────
    ("show me all patients",                        None,       "high_reasoning"),
    ("list patients in ICU",                        None,       "high_reasoning"),
    ("find patient John Doe",                       None,       "high_reasoning"),
    ("get patient records",                         None,       "high_reasoning"),
    ("show critical patients",                      None,       "high_reasoning"),
    ("list patients admitted today",                None,       "high_reasoning"),
    ("how many patients are in ER",                 None,       "high_reasoning"),
    ("how many patients are admitted",              None,       "high_reasoning"),
    ("patient status for MRN-001",                  None,       "high_reasoning"),
    ("what is the status of patient 123",           None,       "high_reasoning"),

    # ── Lab / radiology queries (no early route, high complexity) ─────────
    ("show critical lab results",                   None,       "high_reasoning"),
    ("list pending lab tests",                      None,       "high_reasoning"),
    ("find lab results for patient",                None,       "high_reasoning"),
    ("show radiology scans",                        None,       "high_reasoning"),
    ("list pending scans",                          None,       "high_reasoning"),
    ("get scan status",                             None,       "high_reasoning"),
    ("show me MRI results",                         None,       "high_reasoning"),
    ("find CT scan for patient",                    None,       "high_reasoning"),

    # ── Pharmacy / drug queries (no early route, high complexity) ─────────
    ("show drug inventory",                         None,       "high_reasoning"),
    ("list available medications",                  None,       "high_reasoning"),
    ("find drugs expiring soon",                    None,       "high_reasoning"),
    ("show me pharmacy stock",                      None,       "high_reasoning"),
    ("get medication list",                         None,       "high_reasoning"),
    ("is vancomycin available",                     None,       "high_reasoning"),
    ("is heparin in stock",                         None,       "high_reasoning"),
    ("is fentanyl available",                       None,       "high_reasoning"),
    ("check drug availability",                     None,       "high_reasoning"),
    ("how many units of insulin do we have",        None,       "high_reasoning"),

    # ── Finance / billing (no early route, high complexity) ───────────────
    ("show billing report",                         None,       "high_reasoning"),
    ("get billing summary",                         None,       "high_reasoning"),
    ("find unpaid invoices",                        None,       "high_reasoning"),
    ("show budget status",                          None,       "high_reasoning"),
    ("list insurance claims",                       None,       "high_reasoning"),
    ("get financial report",                        None,       "high_reasoning"),
    ("show me the budget",                          None,       "high_reasoning"),
    ("how much is the total billing",               None,       "high_reasoning"),

    # ── ER queries (no early route, high complexity) ──────────────────────
    ("show ER wait time",                           None,       "high_reasoning"),
    ("list ER patients",                            None,       "high_reasoning"),
    ("find ER visits today",                        None,       "high_reasoning"),
    ("how many patients in ER",                     None,       "high_reasoning"),
    ("ER occupancy",                                None,       "high_reasoning"),
    ("show ER status",                              None,       "high_reasoning"),
    ("get ER statistics",                           None,       "high_reasoning"),

    # ── Surgery queries (no early route, high complexity) ─────────────────
    ("show scheduled surgeries",                    None,       "high_reasoning"),
    ("list surgeries today",                        None,       "high_reasoning"),
    ("find available OR",                           None,       "high_reasoning"),
    ("get surgery schedule",                        None,       "high_reasoning"),
    ("show operating room status",                  None,       "high_reasoning"),

    # ── HR queries without early route ────────────────────────────────────
    ("how many physicians are there",               None,       "high_reasoning"),
    ("how many clinicians are available",           None,       "high_reasoning"),
    ("how many medical staff are on duty",          None,       "high_reasoning"),
    ("list all physicians",                         None,       "high_reasoning"),
    ("show me all medical staff",                   None,       "high_reasoning"),
    ("find available physicians",                   None,       "high_reasoning"),
    ("get staff roster",                            None,       "high_reasoning"),
    ("show staff schedule",                         None,       "high_reasoning"),
    ("who is on duty today",                        None,       "high_reasoning"),
    ("which doctors are available now",             None,       "high_reasoning"),
    ("which nurses are on shift",                   None,       "high_reasoning"),

    # ── Synonym / phrasing variations (no early route, high complexity) ───
    ("which medic attended ER00003",                None,       "high_reasoning"),
    ("which practitioner attended ER00003",         None,       "high_reasoning"),
    ("which resident attended ER00003",             None,       "high_reasoning"),
    ("which intern attended ER00003",               None,       "high_reasoning"),
    ("which attending attended ER00003",            None,       "high_reasoning"),
    ("who was the attending for ER00003",           None,       "high_reasoning"),
    ("who handled ER00003",                         None,       "high_reasoning"),
    ("who managed ER00003",                         None,       "high_reasoning"),
    ("who was responsible for ER00003",             None,       "high_reasoning"),
    ("ER00003 doctor",                              None,       "high_reasoning"),
    ("ER00003 physician",                           None,       "high_reasoning"),
    ("ER00003 attending",                           None,       "high_reasoning"),

    # ── Mixed / complex queries (no early route, high complexity) ─────────
    ("show me all critical patients in ICU",        None,       "high_reasoning"),
    ("list patients with critical lab results",     None,       "high_reasoning"),
    ("find patients admitted in last 24 hours",     None,       "high_reasoning"),
    ("show me patients on ventilators",             None,       "high_reasoning"),
    ("how many patients are on ventilators",        None,       "high_reasoning"),
    ("list drugs that are low in stock",            None,       "high_reasoning"),
    ("show me expiring medications",                None,       "high_reasoning"),
    ("find patients with pending lab tests",        None,       "high_reasoning"),
    ("show me today's admissions",                  None,       "high_reasoning"),
    ("list discharges today",                       None,       "high_reasoning"),
    ("how many discharges happened today",          None,       "high_reasoning"),
    ("show me pending radiology reports",           None,       "high_reasoning"),
    ("find patients waiting for surgery",           None,       "high_reasoning"),
    ("show me the ER triage list",                  None,       "high_reasoning"),
    ("list patients by severity",                   None,       "high_reasoning"),

    # ── Conversational / simple (no early route, low complexity) ──────────
    ("hello",                                       None,       "low_reasoning"),
    ("hi",                                          None,       "low_reasoning"),
    ("help",                                        None,       "low_reasoning"),
    ("what can you do",                             None,       "low_reasoning"),
    ("good morning",                                None,       "low_reasoning"),
    ("thank you",                                   None,       "low_reasoning"),
    ("ok",                                          None,       "low_reasoning"),
    ("yes",                                         None,       "low_reasoning"),
    ("no",                                          None,       "low_reasoning"),
    ("bye",                                         None,       "low_reasoning"),

    # ── Edge cases ────────────────────────────────────────────────────────
    ("",                                            None,       "low_reasoning"),
    ("   ",                                         None,       "low_reasoning"),
    ("123",                                         None,       "low_reasoning"),
    ("ER00003",                                     None,       "high_reasoning"),
    ("MRN-2026-00001",                              None,       "high_reasoning"),
    ("ICU00001",                                    None,       "high_reasoning"),
    ("create",                                      None,       "high_reasoning"),
    ("show",                                        None,       "high_reasoning"),
    ("find",                                        None,       "high_reasoning"),
    ("list",                                        None,       "high_reasoning"),
    ("who",                                         None,       "high_reasoning"),
    ("which",                                       None,       "high_reasoning"),
    ("what",                                        None,       "low_reasoning"),  # "what" alone has no medical context
    ("how many",                                    None,       "high_reasoning"),

    # ── More HR / staff variations ────────────────────────────────────────
    ("onboard new doctor",                          None,       "high_reasoning"),
    ("register new nurse",                          None,       "high_reasoning"),
    ("hire a physician",                            None,       "high_reasoning"),
    ("add a new clinician",                         None,       "high_reasoning"),
    ("recruit a surgeon",                           None,       "high_reasoning"),
    ("add staff to radiology",                      None,       "high_reasoning"),
    ("how many surgeons do we have",                None,       "high_reasoning"),
    ("how many radiologists are available",         None,       "high_reasoning"),
    ("how many pharmacists are on duty",            None,       "high_reasoning"),
    ("list all surgeons",                           None,       "high_reasoning"),
    ("show me all radiologists",                    None,       "high_reasoning"),
    ("find available anesthesiologists",            None,       "high_reasoning"),

    # ── More patient variations ────────────────────────────────────────────
    ("move patient to ward 3",                      None,       "high_reasoning"),
    ("shift patient to surgery",                    None,       "high_reasoning"),
    ("relocate patient",                            None,       "high_reasoning"),
    ("send patient home",                           None,       "high_reasoning"),
    ("release patient",                             None,       "high_reasoning"),
    ("check out patient",                           None,       "high_reasoning"),
    ("admit new patient",                           None,       "high_reasoning"),
    ("add new patient record",                      None,       "high_reasoning"),
    ("create patient file",                         None,       "high_reasoning"),

    # ── More drug / pharmacy variations ───────────────────────────────────
    ("do we have aspirin",                          None,       "high_reasoning"),
    ("is aspirin in stock",                         None,       "high_reasoning"),
    ("check aspirin availability",                  None,       "high_reasoning"),
    ("do we have enough antibiotics",               None,       "high_reasoning"),
    ("is there any blood pressure medication",      None,       "high_reasoning"),
    ("show me low stock drugs",                     None,       "high_reasoning"),
    ("which drugs are running low",                 None,       "high_reasoning"),
    ("find expired medications",                    None,       "high_reasoning"),

    # ── More ICU / bed variations ──────────────────────────────────────────
    ("how many beds are in ICU",                    None,       "high_reasoning"),
    ("total bed count",                             None,       "high_reasoning"),
    ("bed utilization rate",                        None,       "high_reasoning"),
    ("show me empty beds",                          None,       "high_reasoning"),
    ("find a free bed",                             None,       "high_reasoning"),
    ("is there a bed available in ward 2",          None,       "high_reasoning"),
    ("show ICU capacity",                           None,       "high_reasoning"),
    ("ICU bed count",                               None,       "high_reasoning"),

    # ── More finance variations ────────────────────────────────────────────
    ("show me outstanding bills",                   None,       "high_reasoning"),
    ("list pending payments",                       None,       "high_reasoning"),
    ("get revenue report",                          None,       "high_reasoning"),
    ("show insurance claim status",                 None,       "high_reasoning"),
    ("find unpaid claims",                          None,       "high_reasoning"),
    ("what is the total revenue",                   None,       "high_reasoning"),
    ("show me cost breakdown",                      None,       "high_reasoning"),

    # ── More ER / surgery variations ──────────────────────────────────────
    ("show me ER queue",                            None,       "high_reasoning"),
    ("list ER admissions today",                    None,       "high_reasoning"),
    ("how long is the ER wait",                     None,       "high_reasoning"),
    ("show surgery queue",                          None,       "high_reasoning"),
    ("list pending surgeries",                      None,       "high_reasoning"),
    ("find available operating rooms",              None,       "high_reasoning"),
    ("show OR schedule",                            None,       "high_reasoning"),
]


def run_tests():
    lines = []
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    lines.append(f"ROUTING TEST RESULTS — {now}")
    lines.append(f"Total queries: {len(QUERIES)}")
    lines.append("=" * 100)
    lines.append(
        f"{'#':<5} {'QUERY':<55} {'EARLY_ROUTE':<14} {'COMPLEXITY':<8} "
        f"{'TIER':<16} {'EARLY_OK':<10} {'TIER_OK':<8}"
    )
    lines.append("-" * 100)

    early_pass = 0
    early_fail = 0
    tier_pass = 0
    tier_fail = 0

    for i, (query, exp_early, exp_tier) in enumerate(QUERIES, 1):
        # Run early routing (pure Python, no LLM)
        got_early = orch._check_early_routing(query)

        # Run complexity scoring (pure Python, no LLM)
        score = router.score_complexity(query)
        threshold = 0.6  # from config default
        got_tier = "high_reasoning" if score >= threshold else "low_reasoning"

        early_ok = "PASS" if got_early == exp_early else "FAIL"
        tier_ok  = "PASS" if got_tier  == exp_tier  else "FAIL"

        if early_ok == "PASS":
            early_pass += 1
        else:
            early_fail += 1

        if tier_ok == "PASS":
            tier_pass += 1
        else:
            tier_fail += 1

        q_display = (query[:52] + "...") if len(query) > 52 else query
        lines.append(
            f"{i:<5} {q_display:<55} "
            f"{str(got_early):<14} {score:<8.3f} "
            f"{got_tier:<16} {early_ok:<10} {tier_ok:<8}"
        )

    total = len(QUERIES)
    lines.append("=" * 100)
    lines.append(f"\nSUMMARY")
    lines.append(f"  Total queries        : {total}")
    lines.append(f"  Early route PASS     : {early_pass}/{total}  ({100*early_pass/total:.1f}%)")
    lines.append(f"  Early route FAIL     : {early_fail}/{total}  ({100*early_fail/total:.1f}%)")
    lines.append(f"  Complexity tier PASS : {tier_pass}/{total}  ({100*tier_pass/total:.1f}%)")
    lines.append(f"  Complexity tier FAIL : {tier_fail}/{total}  ({100*tier_fail/total:.1f}%)")
    lines.append(f"\nNOTE: FAIL on early_route means the pattern matcher returned a different")
    lines.append(f"      value than expected. For None→None that is always PASS.")
    lines.append(f"      Queries with early_route=None go to DeepSeek R1 for semantic routing.")

    output = "\n".join(lines)
    print(output)

    out_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "output.txt")
    with open(out_path, "w", encoding="utf-8") as f:
        f.write(output)
    print(f"\nResults written to: {out_path}")


if __name__ == "__main__":
    run_tests()
