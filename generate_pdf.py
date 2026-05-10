from fpdf import FPDF

pdf = FPDF()
pdf.add_page()
pdf.set_font('Arial', 'B', 24)
pdf.cell(190, 20, 'ST. JUDE GENERAL HOSPITAL', 0, 1, 'C')
pdf.set_font('Arial', '', 12)
pdf.cell(190, 10, '123 Medical Plaza, Health City | Phone: (555) 123-4567', 0, 1, 'C')
pdf.line(10, 40, 200, 40)

pdf.ln(15)
pdf.set_font('Arial', 'B', 14)
pdf.cell(190, 10, 'PRESCRIPTION', 0, 1, 'C')

pdf.ln(10)
pdf.set_font('Arial', '', 12)
pdf.cell(95, 10, 'Patient Name: _________________', 0, 0)
pdf.cell(95, 10, 'Date: _________________', 0, 1)
pdf.cell(95, 10, 'Age/Sex: _________________', 0, 0)
pdf.cell(95, 10, 'Patient ID: _________________', 0, 1)
pdf.cell(190, 10, 'Diagnosis: _________________________________', 0, 1)

pdf.ln(15)
pdf.set_font('Arial', 'B', 24)
pdf.cell(20, 10, 'Rx', 0, 1)

pdf.set_font('Arial', '', 12)
pdf.ln(10)
pdf.cell(190, 10, '1. __________________________________________________', 0, 1)
pdf.cell(190, 10, '2. __________________________________________________', 0, 1)
pdf.cell(190, 10, '3. __________________________________________________', 0, 1)
pdf.cell(190, 10, '4. __________________________________________________', 0, 1)

pdf.ln(40)
pdf.cell(120, 10, '', 0, 0)
pdf.cell(70, 10, '________________________', 0, 1, 'C')
pdf.cell(120, 10, '', 0, 0)
pdf.cell(70, 10, 'Doctor Signature', 0, 1, 'C')

pdf.output('sample_prescription_template.pdf')
print("Successfully created sample_prescription_template.pdf")
