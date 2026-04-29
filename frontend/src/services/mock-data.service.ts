import { Department, DepartmentStatus, AlertItem, Patient, BedInfo, StaffMember, HospitalRole, KPIStat, Equipment } from "@/types";

/* ──────────────────────────── KPI Stats ──────────────────────────── */

export const mockKPIStats: KPIStat[] = [
  { label: "Total Patients", value: 847, change: 12, changeLabel: "from yesterday", trend: "up" },
  { label: "Bed Occupancy", value: "87%", change: -2, changeLabel: "from last week", trend: "down" },
  { label: "ICU Utilization", value: "92%", change: 5, changeLabel: "above target", trend: "up" },
  { label: "Pending Surgeries", value: 23, change: -3, changeLabel: "from yesterday", trend: "down" },
  { label: "ER Wait Time", value: "18 min", change: -4, changeLabel: "improvement", trend: "down" },
  { label: "Staff On Duty", value: 342, change: 0, changeLabel: "fully staffed", trend: "neutral" },
];

/* ──────────────────────────── Department Status ──────────────────── */

export const mockDepartments: DepartmentStatus[] = [
  { id: "d1", name: "Intensive Care Unit", department: Department.ICU, status: "warning", load: 92, activeCases: 28, alerts: 3 },
  { id: "d2", name: "Emergency Room", department: Department.ER, status: "normal", load: 65, activeCases: 41, alerts: 1 },
  { id: "d3", name: "Surgery", department: Department.SURGERY, status: "normal", load: 78, activeCases: 12, alerts: 0 },
  { id: "d4", name: "Pharmacy", department: Department.PHARMACY, status: "normal", load: 45, activeCases: 0, alerts: 2 },
  { id: "d5", name: "Radiology", department: Department.RADIOLOGY, status: "normal", load: 58, activeCases: 15, alerts: 0 },
  { id: "d6", name: "Laboratory", department: Department.LAB, status: "warning", load: 88, activeCases: 67, alerts: 1 },
  { id: "d7", name: "Compliance", department: Department.COMPLIANCE, status: "normal", load: 30, activeCases: 5, alerts: 0 },
  { id: "d8", name: "Finance", department: Department.FINANCE, status: "normal", load: 40, activeCases: 0, alerts: 0 },
];

/* ──────────────────────────── Alerts ─────────────────────────────── */

export const mockAlerts: AlertItem[] = [
  { id: "a1", severity: "critical", title: "ICU Bed Capacity > 90%", description: "ICU utilization at 92%. Consider transferring stable patients.", department: "ICU", timestamp: new Date(Date.now() - 300000).toISOString(), acknowledged: false },
  { id: "a2", severity: "high", title: "Drug Interaction Alert", description: "Warfarin-Aspirin interaction flagged for patient P-2847.", department: "Pharmacy", timestamp: new Date(Date.now() - 600000).toISOString(), acknowledged: false },
  { id: "a3", severity: "high", title: "Lab Results Critical", description: "Troponin levels elevated for patient P-1923. Immediate review required.", department: "Lab", timestamp: new Date(Date.now() - 900000).toISOString(), acknowledged: false },
  { id: "a4", severity: "medium", title: "Surgery Schedule Conflict", description: "OR-3 double-booked for 14:00-16:00 slot tomorrow.", department: "Surgery", timestamp: new Date(Date.now() - 1800000).toISOString(), acknowledged: true },
  { id: "a5", severity: "medium", title: "Ventilator Maintenance Due", description: "Ventilator V-07 scheduled maintenance overdue by 2 days.", department: "ICU", timestamp: new Date(Date.now() - 3600000).toISOString(), acknowledged: false },
  { id: "a6", severity: "low", title: "Staff Shift Change", description: "Night shift handover for Ward B completed.", department: "Admin", timestamp: new Date(Date.now() - 7200000).toISOString(), acknowledged: true },
];

/* ──────────────────────────── Patients ───────────────────────────── */

export const mockPatients: Patient[] = [
  { id: "P-1001", name: "Rajesh Kumar", age: 58, gender: "M", mrn: "MRN-20260401", status: "critical", department: Department.ICU, admissionDate: "2026-04-15", attendingDoctor: "Dr. Priya Sharma", diagnosis: "Acute Myocardial Infarction", room: "ICU-A", bed: "B-01" },
  { id: "P-1002", name: "Meera Patel", age: 34, gender: "F", mrn: "MRN-20260402", status: "stable", department: Department.ICU, admissionDate: "2026-04-16", attendingDoctor: "Dr. Priya Sharma", diagnosis: "Post-operative monitoring (Appendectomy)", room: "ICU-A", bed: "B-03" },
  { id: "P-1003", name: "Arjun Singh", age: 72, gender: "M", mrn: "MRN-20260403", status: "critical", department: Department.ICU, admissionDate: "2026-04-14", attendingDoctor: "Dr. James ICU Head", diagnosis: "Sepsis - Pneumonia", room: "ICU-B", bed: "B-05" },
  { id: "P-1004", name: "Sunita Devi", age: 45, gender: "F", mrn: "MRN-20260404", status: "admitted", department: Department.SURGERY, admissionDate: "2026-04-17", attendingDoctor: "Dr. Vikram Rathore", diagnosis: "Cholecystectomy (Scheduled)", room: "W-3A", bed: "B-12" },
  { id: "P-1005", name: "Amit Verma", age: 29, gender: "M", mrn: "MRN-20260405", status: "observation", department: Department.ER, admissionDate: "2026-04-18", attendingDoctor: "Dr. Neha Gupta", diagnosis: "Suspected Fracture - Right Femur", room: "ER-2", bed: "B-07" },
  { id: "P-1006", name: "Lakshmi Rao", age: 67, gender: "F", mrn: "MRN-20260406", status: "stable", department: Department.ICU, admissionDate: "2026-04-13", attendingDoctor: "Dr. Priya Sharma", diagnosis: "COPD Exacerbation", room: "ICU-B", bed: "B-06" },
  { id: "P-1007", name: "Vikash Mehta", age: 51, gender: "M", mrn: "MRN-20260407", status: "admitted", department: Department.SURGERY, admissionDate: "2026-04-18", attendingDoctor: "Dr. Vikram Rathore", diagnosis: "Hernia Repair", room: "W-2B", bed: "B-09" },
  { id: "P-1008", name: "Priya Nair", age: 42, gender: "F", mrn: "MRN-20260408", status: "discharged", department: Department.ICU, admissionDate: "2026-04-10", attendingDoctor: "Dr. James ICU Head", diagnosis: "Diabetic Ketoacidosis (Resolved)", room: "—", bed: "—" },
];

/* ──────────────────────────── Beds ───────────────────────────────── */

export const mockBeds: BedInfo[] = [
  { id: "b1", number: "B-01", ward: "ICU-A", department: Department.ICU, status: "occupied", patient: "Rajesh Kumar", patientId: "P-1001" },
  { id: "b2", number: "B-02", ward: "ICU-A", department: Department.ICU, status: "available" },
  { id: "b3", number: "B-03", ward: "ICU-A", department: Department.ICU, status: "occupied", patient: "Meera Patel", patientId: "P-1002" },
  { id: "b4", number: "B-04", ward: "ICU-A", department: Department.ICU, status: "cleaning" },
  { id: "b5", number: "B-05", ward: "ICU-B", department: Department.ICU, status: "occupied", patient: "Arjun Singh", patientId: "P-1003" },
  { id: "b6", number: "B-06", ward: "ICU-B", department: Department.ICU, status: "occupied", patient: "Lakshmi Rao", patientId: "P-1006" },
  { id: "b7", number: "B-07", ward: "ER", department: Department.ER, status: "occupied", patient: "Amit Verma", patientId: "P-1005" },
  { id: "b8", number: "B-08", ward: "ER", department: Department.ER, status: "available" },
  { id: "b9", number: "B-09", ward: "W-2B", department: Department.SURGERY, status: "occupied", patient: "Vikash Mehta", patientId: "P-1007" },
  { id: "b10", number: "B-10", ward: "W-2B", department: Department.SURGERY, status: "reserved" },
  { id: "b11", number: "B-11", ward: "W-3A", department: Department.SURGERY, status: "available" },
  { id: "b12", number: "B-12", ward: "W-3A", department: Department.SURGERY, status: "occupied", patient: "Sunita Devi", patientId: "P-1004" },
  { id: "b13", number: "B-13", ward: "Gen-1", department: Department.GENERAL, status: "available" },
  { id: "b14", number: "B-14", ward: "Gen-1", department: Department.GENERAL, status: "maintenance" },
  { id: "b15", number: "B-15", ward: "Gen-1", department: Department.GENERAL, status: "available" },
  { id: "b16", number: "B-16", ward: "Gen-2", department: Department.GENERAL, status: "occupied", patient: "Ram Prasad", patientId: "P-1010" },
];

/* ──────────────────────────── Equipment ──────────────────────────── */

export const mockEquipment: Equipment[] = [
  { id: "e1", name: "Ventilator V-01", type: "Ventilator", department: Department.ICU, status: "in-use", lastServiced: "2026-03-20" },
  { id: "e2", name: "Ventilator V-02", type: "Ventilator", department: Department.ICU, status: "in-use", lastServiced: "2026-03-18" },
  { id: "e3", name: "Ventilator V-03", type: "Ventilator", department: Department.ICU, status: "available", lastServiced: "2026-04-01" },
  { id: "e4", name: "Defibrillator D-01", type: "Defibrillator", department: Department.ER, status: "available", lastServiced: "2026-04-10" },
  { id: "e5", name: "X-Ray Machine XR-01", type: "Imaging", department: Department.RADIOLOGY, status: "in-use", lastServiced: "2026-03-25" },
  { id: "e6", name: "CT Scanner CT-01", type: "Imaging", department: Department.RADIOLOGY, status: "available", lastServiced: "2026-04-05" },
  { id: "e7", name: "MRI Scanner MR-01", type: "Imaging", department: Department.RADIOLOGY, status: "maintenance", lastServiced: "2026-02-15" },
  { id: "e8", name: "Infusion Pump IP-01", type: "Infusion", department: Department.ICU, status: "in-use", lastServiced: "2026-04-12" },
];

/* ──────────────────────────── Staff ──────────────────────────────── */

export const mockStaff: StaffMember[] = [
  { id: "s1", name: "Dr. Sarah CMO", role: HospitalRole.CMO, department: Department.GENERAL, specialization: "Internal Medicine", email: "cmo@hospital.com", phone: "+91-9876543210", status: "on-duty" },
  { id: "s2", name: "Dr. James ICU Head", role: HospitalRole.DEPT_HEAD, department: Department.ICU, specialization: "Critical Care", email: "icu.head@hospital.com", phone: "+91-9876543211", status: "on-duty", shift: "Day" },
  { id: "s3", name: "Dr. Priya Sharma", role: HospitalRole.DOCTOR, department: Department.ICU, specialization: "Pulmonology", email: "doctor@hospital.com", phone: "+91-9876543212", status: "on-duty", shift: "Day" },
  { id: "s4", name: "Nurse Anita Roy", role: HospitalRole.NURSE, department: Department.ICU, email: "nurse@hospital.com", phone: "+91-9876543213", status: "on-duty", shift: "Day" },
  { id: "s5", name: "Dr. Vikram Rathore", role: HospitalRole.DOCTOR, department: Department.SURGERY, specialization: "General Surgery", email: "surgeon@hospital.com", phone: "+91-9876543214", status: "on-duty", shift: "Day" },
  { id: "s6", name: "Dr. Neha Gupta", role: HospitalRole.DOCTOR, department: Department.ER, specialization: "Emergency Medicine", email: "er.doc@hospital.com", phone: "+91-9876543215", status: "on-call", shift: "Night" },
  { id: "s7", name: "Admin Staff", role: HospitalRole.ADMIN, department: Department.ADMIN, email: "admin@hospital.com", phone: "+91-9876543216", status: "on-duty", shift: "Day" },
  { id: "s8", name: "Dr. Anand Reddy", role: HospitalRole.DOCTOR, department: Department.RADIOLOGY, specialization: "Diagnostic Radiology", email: "radiology@hospital.com", phone: "+91-9876543217", status: "off-duty" },
  { id: "s9", name: "Nurse Kavita Das", role: HospitalRole.NURSE, department: Department.ER, email: "er.nurse@hospital.com", phone: "+91-9876543218", status: "on-duty", shift: "Day" },
  { id: "s10", name: "Pharmacist Ravi Kumar", role: HospitalRole.ADMIN, department: Department.PHARMACY, email: "pharmacy@hospital.com", phone: "+91-9876543219", status: "on-duty", shift: "Day" },
];

/* ──────────────────────────── Chart Data ─────────────────────────── */

export const mockBedUtilizationTrend = [
  { date: "Mon", icu: 88, er: 62, surgery: 70, general: 55 },
  { date: "Tue", icu: 91, er: 58, surgery: 75, general: 60 },
  { date: "Wed", icu: 85, er: 71, surgery: 68, general: 52 },
  { date: "Thu", icu: 93, er: 65, surgery: 82, general: 58 },
  { date: "Fri", icu: 90, er: 69, surgery: 78, general: 61 },
  { date: "Sat", icu: 87, er: 55, surgery: 60, general: 48 },
  { date: "Sun", icu: 92, er: 63, surgery: 65, general: 50 },
];

export const mockAdmissionsTrend = [
  { date: "Mon", admissions: 32, discharges: 28 },
  { date: "Tue", admissions: 28, discharges: 31 },
  { date: "Wed", admissions: 35, discharges: 25 },
  { date: "Thu", admissions: 41, discharges: 30 },
  { date: "Fri", admissions: 38, discharges: 35 },
  { date: "Sat", admissions: 22, discharges: 20 },
  { date: "Sun", admissions: 18, discharges: 22 },
];

/* ──────────────────────────── Surgery Schedule ──────────────────── */

export const mockSurgerySchedule = [
  { id: "sg1", patient: "Sunita Devi", procedure: "Cholecystectomy", surgeon: "Dr. Vikram Rathore", or: "OR-1", time: "08:00 - 10:30", status: "scheduled", date: "2026-04-19" },
  { id: "sg2", patient: "Vikash Mehta", procedure: "Hernia Repair", surgeon: "Dr. Vikram Rathore", or: "OR-2", time: "11:00 - 13:00", status: "scheduled", date: "2026-04-19" },
  { id: "sg3", patient: "Anil Kumar", procedure: "Knee Replacement", surgeon: "Dr. Meena Shah", or: "OR-1", time: "14:00 - 17:00", status: "scheduled", date: "2026-04-19" },
  { id: "sg4", patient: "Geeta Kumari", procedure: "Appendectomy", surgeon: "Dr. Vikram Rathore", or: "OR-3", time: "09:00 - 10:30", status: "in-progress", date: "2026-04-18" },
];

/* ──────────────────────────── Pharmacy ───────────────────────────── */

export const mockMedicationOrders = [
  { id: "rx1", patient: "Rajesh Kumar", patientId: "P-1001", medication: "Heparin 5000 IU", route: "IV", frequency: "Q12H", status: "active", prescribedBy: "Dr. Priya Sharma", interactionAlert: false },
  { id: "rx2", patient: "Arjun Singh", patientId: "P-1003", medication: "Meropenem 1g", route: "IV", frequency: "Q8H", status: "active", prescribedBy: "Dr. James ICU Head", interactionAlert: false },
  { id: "rx3", patient: "Rajesh Kumar", patientId: "P-1001", medication: "Warfarin 5mg", route: "PO", frequency: "QD", status: "flagged", prescribedBy: "Dr. Priya Sharma", interactionAlert: true },
  { id: "rx4", patient: "Lakshmi Rao", patientId: "P-1006", medication: "Salbutamol Nebulization", route: "INH", frequency: "Q6H", status: "active", prescribedBy: "Dr. Priya Sharma", interactionAlert: false },
  { id: "rx5", patient: "Meera Patel", patientId: "P-1002", medication: "Paracetamol 500mg", route: "PO", frequency: "PRN", status: "active", prescribedBy: "Dr. Priya Sharma", interactionAlert: false },
];

export const mockDrugInventory = [
  { id: "di1", name: "Heparin 5000 IU/mL", category: "Anticoagulant", stock: 245, unit: "vials", reorderLevel: 100, expiryDate: "2027-03-15", status: "adequate" },
  { id: "di2", name: "Meropenem 1g", category: "Antibiotic", stock: 82, unit: "vials", reorderLevel: 50, expiryDate: "2026-12-20", status: "adequate" },
  { id: "di3", name: "Morphine Sulfate 10mg/mL", category: "Opioid", stock: 15, unit: "ampoules", reorderLevel: 30, expiryDate: "2026-08-10", status: "low" },
  { id: "di4", name: "Insulin Glargine 100 IU/mL", category: "Endocrine", stock: 120, unit: "pens", reorderLevel: 50, expiryDate: "2026-11-30", status: "adequate" },
  { id: "di5", name: "Normal Saline 0.9% 500mL", category: "IV Fluid", stock: 350, unit: "bags", reorderLevel: 200, expiryDate: "2027-06-01", status: "adequate" },
  { id: "di6", name: "Epinephrine 1mg/mL", category: "Emergency", stock: 8, unit: "ampoules", reorderLevel: 20, expiryDate: "2026-07-15", status: "critical" },
];

/* ──────────────────────────── Lab Reports ────────────────────────── */

export const mockLabReports = [
  { id: "lr1", patient: "Rajesh Kumar", patientId: "P-1001", test: "Troponin I", result: "2.8 ng/mL", reference: "< 0.04 ng/mL", status: "critical", orderedBy: "Dr. Priya Sharma", date: "2026-04-18T08:30:00" },
  { id: "lr2", patient: "Arjun Singh", patientId: "P-1003", test: "Blood Culture", result: "Positive - Klebsiella", reference: "Negative", status: "abnormal", orderedBy: "Dr. James ICU Head", date: "2026-04-17T14:00:00" },
  { id: "lr3", patient: "Lakshmi Rao", patientId: "P-1006", test: "ABG - pO2", result: "72 mmHg", reference: "80-100 mmHg", status: "abnormal", orderedBy: "Dr. Priya Sharma", date: "2026-04-18T06:00:00" },
  { id: "lr4", patient: "Meera Patel", patientId: "P-1002", test: "CBC - WBC", result: "9,200 /µL", reference: "4,500-11,000 /µL", status: "normal", orderedBy: "Dr. Priya Sharma", date: "2026-04-18T07:00:00" },
  { id: "lr5", patient: "Amit Verma", patientId: "P-1005", test: "X-Ray Right Femur", result: "Fracture confirmed", reference: "N/A", status: "abnormal", orderedBy: "Dr. Neha Gupta", date: "2026-04-18T10:00:00" },
];
