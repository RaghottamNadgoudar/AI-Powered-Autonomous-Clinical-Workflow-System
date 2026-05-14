"""
Realistic Hospital Data Generator

Generates 7 CSV files with realistic hospital data for:
  - patients.csv      (500 rows)
  - icubeds.csv       (200 rows)
  - pharmacy.csv      (1000 rows)
  - labresults.csv    (2000 rows)
  - er.csv            (500 rows)
  - billing.csv       (1000 rows)
  - radio.csv         (500 rows)

Total: ~5700 rows, ~2MB — well within Supabase free tier (500MB / 50k rows).

Usage:
  python backend/scripts/generate_realistic_data.py
  # Outputs to data/ directory
"""

import csv
import random
import uuid
from datetime import datetime, timedelta
from pathlib import Path

try:
    from faker import Faker
except ImportError:
    raise SystemExit("Install faker first: pip install faker")

fake = Faker()
random.seed(42)  # Reproducible output
Faker.seed(42)

OUTPUT_DIR = Path(__file__).resolve().parent.parent.parent / "data"
OUTPUT_DIR.mkdir(exist_ok=True)

# ── Domain Data ───────────────────────────────────────────────────────────────

BLOOD_TYPES = ["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
GENDERS = ["male", "female"]
DEPARTMENTS = ["icu", "er", "surgery", "pharmacy", "radiology", "lab", "general"]
ADMISSION_TYPES = ["emergency", "elective", "transfer", "observation"]

ICD10_CODES = [
    ("J18.9",   "Community-acquired pneumonia"),
    ("I21.9",   "Acute myocardial infarction"),
    ("J44.1",   "COPD with acute exacerbation"),
    ("N18.3",   "Chronic kidney disease stage 3"),
    ("E11.9",   "Type 2 diabetes mellitus"),
    ("I10",     "Essential hypertension"),
    ("K92.1",   "Melena / GI bleed"),
    ("S72.001A","Femoral neck fracture"),
    ("A41.9",   "Sepsis unspecified"),
    ("G93.1",   "Anoxic brain damage"),
    ("I50.9",   "Heart failure unspecified"),
    ("J96.00",  "Acute respiratory failure"),
    ("K80.20",  "Calculus of gallbladder"),
    ("M54.5",   "Low back pain"),
    ("R07.9",   "Chest pain unspecified"),
    ("Z87.891", "Personal history of nicotine dependence"),
    ("I63.9",   "Cerebral infarction unspecified"),
    ("C34.10",  "Malignant neoplasm of upper lobe bronchus"),
    ("F32.9",   "Major depressive disorder"),
    ("N39.0",   "Urinary tract infection"),
]

INSURANCE_PROVIDERS = [
    "BUPA", "AXA Health", "Cigna", "Aetna", "Blue Cross Blue Shield",
    "United Health", "Humana", "Anthem", "Medicare", "Medicaid", "Self-Pay",
]

DRUG_CATALOG = [
    # (name, generic, category, unit, controlled, rx_required, price_range)
    ("Paracetamol 500mg", "Acetaminophen", "analgesic", "tablet", False, False, (0.05, 0.20)),
    ("Ibuprofen 400mg", "Ibuprofen", "analgesic", "tablet", False, False, (0.10, 0.30)),
    ("Amoxicillin 500mg", "Amoxicillin", "antibiotic", "capsule", False, True, (0.30, 0.80)),
    ("Ciprofloxacin 500mg", "Ciprofloxacin", "antibiotic", "tablet", False, True, (0.50, 1.20)),
    ("Metformin 500mg", "Metformin", "antidiabetic", "tablet", False, True, (0.10, 0.40)),
    ("Atorvastatin 20mg", "Atorvastatin", "statin", "tablet", False, True, (0.20, 0.60)),
    ("Lisinopril 10mg", "Lisinopril", "ACE inhibitor", "tablet", False, True, (0.15, 0.50)),
    ("Omeprazole 20mg", "Omeprazole", "PPI", "capsule", False, False, (0.20, 0.60)),
    ("Salbutamol Inhaler", "Albuterol", "bronchodilator", "inhaler", False, True, (5.00, 15.00)),
    ("Morphine 10mg/mL", "Morphine sulfate", "opioid analgesic", "vial", True, True, (2.00, 8.00)),
    ("Fentanyl 50mcg/mL", "Fentanyl", "opioid analgesic", "vial", True, True, (5.00, 20.00)),
    ("Midazolam 5mg/mL", "Midazolam", "benzodiazepine", "vial", True, True, (3.00, 12.00)),
    ("Vancomycin 500mg", "Vancomycin", "antibiotic", "vial", False, True, (8.00, 25.00)),
    ("Heparin 5000 IU/mL", "Heparin sodium", "anticoagulant", "vial", False, True, (4.00, 15.00)),
    ("Insulin Glargine", "Insulin glargine", "insulin", "vial", False, True, (20.00, 60.00)),
    ("Adrenaline 1mg/mL", "Epinephrine", "vasopressor", "vial", False, True, (3.00, 10.00)),
    ("Norepinephrine 4mg/4mL", "Norepinephrine", "vasopressor", "vial", False, True, (5.00, 18.00)),
    ("Propofol 200mg/20mL", "Propofol", "anesthetic", "vial", True, True, (8.00, 30.00)),
    ("Ceftriaxone 1g", "Ceftriaxone", "antibiotic", "vial", False, True, (5.00, 18.00)),
    ("Dexamethasone 4mg/mL", "Dexamethasone", "corticosteroid", "vial", False, True, (2.00, 8.00)),
    ("Furosemide 40mg", "Furosemide", "diuretic", "tablet", False, True, (0.10, 0.40)),
    ("Warfarin 5mg", "Warfarin", "anticoagulant", "tablet", False, True, (0.15, 0.50)),
    ("Metoprolol 50mg", "Metoprolol", "beta blocker", "tablet", False, True, (0.20, 0.60)),
    ("Amlodipine 5mg", "Amlodipine", "calcium channel blocker", "tablet", False, True, (0.15, 0.50)),
    ("Pantoprazole 40mg", "Pantoprazole", "PPI", "tablet", False, True, (0.25, 0.70)),
    ("Azithromycin 500mg", "Azithromycin", "antibiotic", "tablet", False, True, (0.80, 2.50)),
    ("Ondansetron 4mg", "Ondansetron", "antiemetic", "tablet", False, True, (0.50, 2.00)),
    ("Tramadol 50mg", "Tramadol", "opioid analgesic", "capsule", True, True, (0.30, 1.00)),
    ("Diazepam 5mg", "Diazepam", "benzodiazepine", "tablet", True, True, (0.20, 0.80)),
    ("Prednisolone 5mg", "Prednisolone", "corticosteroid", "tablet", False, True, (0.10, 0.40)),
]

LAB_TESTS = [
    # (name, category, unit, low, high)
    ("Complete Blood Count", "hematology", "cells/μL", 4000, 11000),
    ("Hemoglobin", "hematology", "g/dL", 12.0, 17.5),
    ("Platelet Count", "hematology", "×10³/μL", 150, 400),
    ("Serum Creatinine", "chemistry", "mg/dL", 0.6, 1.2),
    ("Blood Urea Nitrogen", "chemistry", "mg/dL", 7, 20),
    ("Serum Sodium", "electrolytes", "mEq/L", 136, 145),
    ("Serum Potassium", "electrolytes", "mEq/L", 3.5, 5.0),
    ("Blood Glucose", "chemistry", "mg/dL", 70, 100),
    ("HbA1c", "chemistry", "%", 4.0, 5.6),
    ("Troponin I", "cardiac", "ng/mL", 0.0, 0.04),
    ("CRP", "inflammatory", "mg/L", 0.0, 10.0),
    ("Procalcitonin", "inflammatory", "ng/mL", 0.0, 0.5),
    ("D-Dimer", "coagulation", "μg/mL", 0.0, 0.5),
    ("PT/INR", "coagulation", "ratio", 0.8, 1.2),
    ("ALT", "liver", "U/L", 7, 56),
    ("AST", "liver", "U/L", 10, 40),
    ("Total Bilirubin", "liver", "mg/dL", 0.1, 1.2),
    ("Albumin", "liver", "g/dL", 3.5, 5.0),
    ("TSH", "thyroid", "mIU/L", 0.4, 4.0),
    ("Urine Culture", "microbiology", "CFU/mL", 0, 10000),
    ("Blood Culture", "microbiology", "growth", 0, 0),
    ("Lipid Panel", "chemistry", "mg/dL", 0, 200),
    ("Serum Calcium", "electrolytes", "mg/dL", 8.5, 10.5),
    ("Magnesium", "electrolytes", "mEq/L", 1.7, 2.2),
    ("Arterial Blood Gas pH", "blood gas", "pH", 7.35, 7.45),
]

SCAN_TYPES = ["X-Ray", "CT Scan", "MRI", "Ultrasound", "PET Scan", "Fluoroscopy"]
BODY_PARTS = [
    "Chest", "Abdomen", "Head", "Spine", "Pelvis", "Knee", "Shoulder",
    "Ankle", "Wrist", "Neck", "Brain", "Heart", "Liver", "Kidney",
]
CHIEF_COMPLAINTS = [
    "Chest pain", "Shortness of breath", "Abdominal pain", "Fever",
    "Altered mental status", "Syncope", "Headache", "Back pain",
    "Nausea and vomiting", "Dizziness", "Palpitations", "Weakness",
    "Trauma", "Seizure", "Allergic reaction", "Urinary symptoms",
]
ER_DISPOSITIONS = ["admitted", "discharged", "transferred", "left AMA", "deceased"]
PAYMENT_STATUSES = ["paid", "pending", "partial", "insurance_pending", "overdue"]
CPT_CODES = {
    "icu": ["99291", "99292", "94002", "94003"],
    "er": ["99281", "99282", "99283", "99284", "99285"],
    "surgery": ["27447", "27130", "43239", "47562", "49505"],
    "pharmacy": ["99070", "J0696", "J1030", "J2270"],
    "radiology": ["71046", "74177", "70553", "76700"],
    "lab": ["85025", "80053", "86140", "83036"],
    "general": ["99213", "99214", "99215"],
}


def rand_date(start_days_ago: int, end_days_ago: int = 0) -> datetime:
    start = datetime.now() - timedelta(days=start_days_ago)
    end = datetime.now() - timedelta(days=end_days_ago)
    return start + timedelta(seconds=random.randint(0, int((end - start).total_seconds())))


def rand_date_str(start_days_ago: int, end_days_ago: int = 0) -> str:
    return rand_date(start_days_ago, end_days_ago).strftime("%Y-%m-%d %H:%M:%S")


# ── Generators ────────────────────────────────────────────────────────────────

def generate_patients(n: int = 500) -> list[dict]:
    rows = []
    for i in range(1, n + 1):
        icd = random.choice(ICD10_CODES)
        admission = rand_date(365, 1)
        discharged = random.random() < 0.7
        discharge_date = (admission + timedelta(days=random.randint(1, 30))).strftime("%Y-%m-%d") if discharged else ""
        status = random.choice(["admitted", "icu", "discharged", "transferred"]) if not discharged else "discharged"
        dept = random.choice(DEPARTMENTS)
        rows.append({
            "patient_id": f"P-{i:04d}",
            "mrn": f"MRN-2026-{i:05d}",
            "full_name": fake.name(),
            "date_of_birth": fake.date_of_birth(minimum_age=18, maximum_age=90).strftime("%Y-%m-%d"),
            "gender": random.choice(GENDERS),
            "blood_type": random.choice(BLOOD_TYPES),
            "nationality": fake.country(),
            "phone": fake.phone_number()[:20],
            "email": fake.email(),
            "address": fake.street_address(),
            "city": fake.city(),
            "emergency_contact_name": fake.name(),
            "emergency_contact_phone": fake.phone_number()[:20],
            "emergency_contact_relationship": random.choice(["spouse", "parent", "sibling", "child", "friend"]),
            "insurance_provider": random.choice(INSURANCE_PROVIDERS),
            "insurance_id": f"INS-{fake.bothify('??####??').upper()}",
            "admission_type": random.choice(ADMISSION_TYPES),
            "admission_date": admission.strftime("%Y-%m-%d %H:%M:%S"),
            "discharge_date": discharge_date,
            "primary_diagnosis": icd[0],
            "diagnosis_description": icd[1],
            "department": dept,
            "room_number": f"{dept.upper()[:2]}-{random.randint(100, 599)}",
            "bed_number": f"BED-{random.randint(1, 40):02d}",
            "status": status,
            "allergies": random.choice(["Penicillin", "Sulfa", "NSAIDs", "Latex", "None", "Aspirin"]),
            "current_medications": random.choice(["Metformin", "Lisinopril", "Atorvastatin", "None", "Warfarin"]),
            "height_cm": round(random.uniform(150, 195), 1),
            "weight_kg": round(random.uniform(45, 120), 1),
            "blood_pressure": f"{random.randint(100, 160)}/{random.randint(60, 100)}",
            "heart_rate": random.randint(55, 110),
            "temperature": round(random.uniform(36.0, 39.5), 1),
            "oxygen_saturation": round(random.uniform(88, 100), 1),
        })
    return rows


def generate_icubeds(n: int = 200) -> list[dict]:
    rows = []
    wards = ["ICU-A", "ICU-B", "MICU", "SICU", "NICU", "PICU"]
    statuses = ["available", "occupied", "maintenance", "cleaning"]
    weights = [0.25, 0.55, 0.10, 0.10]
    for i in range(1, n + 1):
        status = random.choices(statuses, weights=weights)[0]
        admission = rand_date_str(90, 1) if status == "occupied" else ""
        discharge = ""
        if status in ("available", "cleaning") and random.random() < 0.6:
            discharge = rand_date_str(180, 91)
        rows.append({
            "bed_id": f"ICU-BED-{i:03d}",
            "bed_number": f"ICU-{i:03d}",
            "ward": random.choice(wards),
            "department": "icu",
            "bed_type": "icu",
            "status": status,
            "patient_id": f"P-{random.randint(1, 500):04d}" if status == "occupied" else "",
            "admission_datetime": admission,
            "discharge_datetime": discharge,
            "ventilator_required": random.choice([True, False, False]),
            "ventilator_equipped": random.choice([True, True, False]),
            "monitor_equipped": True,
            "acuity_score": random.randint(1, 5),
            "attending_nurse": fake.name(),
            "attending_doctor": f"Dr. {fake.last_name()}",
        })
    return rows


def generate_pharmacy(n: int = 1000) -> list[dict]:
    rows = []
    suppliers = ["MedSupply Co", "PharmaDist", "HealthCare Logistics", "MedLine", "Cardinal Health"]
    for i in range(1, n + 1):
        drug = random.choice(DRUG_CATALOG)
        qty = random.randint(0, 500)
        reorder = random.randint(20, 100)
        price = round(random.uniform(*drug[6]), 2)
        expiry = (datetime.now() + timedelta(days=random.randint(-30, 730))).strftime("%Y-%m-%d")
        rows.append({
            "drug_id": f"DRUG-{i:04d}",
            "drug_name": drug[0],
            "generic_name": drug[1],
            "category": drug[2],
            "unit": drug[3],
            "quantity_in_stock": qty,
            "reorder_level": reorder,
            "expiry_date": expiry,
            "controlled_substance": drug[4],
            "requires_prescription": drug[5],
            "price_per_unit": price,
            "supplier": random.choice(suppliers),
            "last_restocked": rand_date_str(90, 1),
            "is_available": qty > 0 and datetime.strptime(expiry, "%Y-%m-%d") > datetime.now(),
        })
    return rows


def generate_labresults(n: int = 2000) -> list[dict]:
    rows = []
    statuses = ["pending", "resulted", "reviewed", "critical_notified"]
    for i in range(1, n + 1):
        test = random.choice(LAB_TESTS)
        low, high = test[3], test[4]
        # Generate realistic values — 15% chance of abnormal
        if random.random() < 0.15:
            value = round(random.uniform(high * 1.1, high * 2.5), 2)
            is_critical = value > high * 1.8
        elif random.random() < 0.10:
            value = round(random.uniform(low * 0.3, low * 0.9), 2)
            is_critical = value < low * 0.5
        else:
            value = round(random.uniform(low, high), 2)
            is_critical = False
        ordered_at = rand_date(180, 1)
        resulted_at = ordered_at + timedelta(hours=random.randint(1, 24))
        rows.append({
            "result_id": f"LAB-{i:05d}",
            "patient_id": f"P-{random.randint(1, 500):04d}",
            "test_name": test[0],
            "test_category": test[1],
            "ordered_by": f"Dr. {fake.last_name()}",
            "ordered_at": ordered_at.strftime("%Y-%m-%d %H:%M:%S"),
            "resulted_at": resulted_at.strftime("%Y-%m-%d %H:%M:%S"),
            "result_value": value,
            "unit": test[2],
            "reference_range_low": low,
            "reference_range_high": high,
            "is_critical": is_critical,
            "status": "critical_notified" if is_critical else random.choice(statuses[:3]),
            "reviewed_by": f"Dr. {fake.last_name()}" if random.random() > 0.3 else "",
        })
    return rows


def generate_er(n: int = 500) -> list[dict]:
    rows = []
    for i in range(1, n + 1):
        arrival = rand_date(365, 1)
        triage = random.choices([1, 2, 3, 4, 5], weights=[5, 15, 40, 30, 10])[0]
        wait = random.randint(5, 240)
        disposition = random.choices(
            ER_DISPOSITIONS, weights=[35, 45, 10, 8, 2]
        )[0]
        discharge = (arrival + timedelta(hours=random.randint(1, 12))).strftime("%Y-%m-%d %H:%M:%S")
        rows.append({
            "visit_id": f"ER-{i:05d}",
            "patient_id": f"P-{random.randint(1, 500):04d}",
            "arrival_datetime": arrival.strftime("%Y-%m-%d %H:%M:%S"),
            "triage_level": triage,
            "triage_description": {1: "Resuscitation", 2: "Emergent", 3: "Urgent", 4: "Less Urgent", 5: "Non-Urgent"}[triage],
            "chief_complaint": random.choice(CHIEF_COMPLAINTS),
            "attending_physician": f"Dr. {fake.last_name()}",
            "nurse_assigned": fake.first_name(),
            "wait_time_minutes": wait,
            "disposition": disposition,
            "discharge_datetime": discharge,
            "diagnosis": random.choice(ICD10_CODES)[1],
            "diagnosis_code": random.choice(ICD10_CODES)[0],
        })
    return rows


def generate_billing(n: int = 1000) -> list[dict]:
    rows = []
    for i in range(1, n + 1):
        dept = random.choice(list(CPT_CODES.keys()))
        cpt = random.choice(CPT_CODES[dept])
        amount = round(random.uniform(50, 15000), 2)
        insurance_pct = random.uniform(0.6, 0.95) if random.random() > 0.15 else 0
        insurance_covered = round(amount * insurance_pct, 2)
        patient_resp = round(amount - insurance_covered, 2)
        rows.append({
            "bill_id": f"BILL-{i:05d}",
            "patient_id": f"P-{random.randint(1, 500):04d}",
            "visit_date": rand_date_str(365, 1),
            "department": dept,
            "service_description": fake.bs().title(),
            "cpt_code": cpt,
            "amount": amount,
            "insurance_provider": random.choice(INSURANCE_PROVIDERS),
            "insurance_covered": insurance_covered,
            "patient_responsibility": patient_resp,
            "payment_status": random.choices(
                PAYMENT_STATUSES, weights=[40, 25, 15, 15, 5]
            )[0],
            "invoice_date": rand_date_str(365, 1),
            "due_date": rand_date_str(30, 0),
        })
    return rows


def generate_radiology(n: int = 500) -> list[dict]:
    rows = []
    findings_templates = [
        "No acute cardiopulmonary process identified.",
        "Bilateral infiltrates consistent with pneumonia.",
        "No evidence of fracture or dislocation.",
        "Mild degenerative changes noted.",
        "Mass lesion identified — further evaluation recommended.",
        "Normal study. No significant abnormality detected.",
        "Pleural effusion present on the right side.",
        "Consolidation in the right lower lobe.",
        "Cardiomegaly noted.",
        "Acute appendicitis suspected.",
    ]
    for i in range(1, n + 1):
        scan_type = random.choice(SCAN_TYPES)
        ordered_at = rand_date(365, 2)
        performed_at = ordered_at + timedelta(hours=random.randint(1, 8))
        finding = random.choice(findings_templates)
        is_critical = "mass" in finding.lower() or "appendicitis" in finding.lower()
        rows.append({
            "scan_id": f"RAD-{i:05d}",
            "patient_id": f"P-{random.randint(1, 500):04d}",
            "scan_type": scan_type,
            "ordered_by": f"Dr. {fake.last_name()}",
            "ordered_at": ordered_at.strftime("%Y-%m-%d %H:%M:%S"),
            "performed_at": performed_at.strftime("%Y-%m-%d %H:%M:%S"),
            "radiologist": f"Dr. {fake.last_name()}",
            "body_part": random.choice(BODY_PARTS),
            "findings": finding,
            "impression": finding.split(".")[0] + ".",
            "is_critical": is_critical,
            "dicom_reference": f"DICOM-{uuid.uuid4().hex[:12].upper()}",
            "status": random.choice(["pending", "completed", "reviewed"]),
        })
    return rows


# ── Writer ────────────────────────────────────────────────────────────────────

def write_csv(filename: str, rows: list[dict]) -> None:
    if not rows:
        return
    path = OUTPUT_DIR / filename
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)
    print(f"  ✅ {filename}: {len(rows)} rows → {path}")


# ── Main ──────────────────────────────────────────────────────────────────────

if __name__ == "__main__":
    print("🏥 Generating realistic hospital data...\n")

    write_csv("patients.csv",    generate_patients(500))
    write_csv("icubeds.csv",     generate_icubeds(200))
    write_csv("pharmacy.csv",    generate_pharmacy(1000))
    write_csv("labresults.csv",  generate_labresults(2000))
    write_csv("er.csv",          generate_er(500))
    write_csv("billing.csv",     generate_billing(1000))
    write_csv("radio.csv",       generate_radiology(500))

    total = 500 + 200 + 1000 + 2000 + 500 + 1000 + 500
    print(f"\n✅ Done! Generated {total:,} rows across 7 files in {OUTPUT_DIR}")
    print("   Upload these via the Config Agent CSV upload panel.")
