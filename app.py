from flask import Flask, render_template, request, redirect, session, send_file
import mysql.connector
from reportlab.lib.pagesizes import A4
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from io import BytesIO

app = Flask(__name__)
app.secret_key = "secret123"

# ---------- DATABASE ----------
db = mysql.connector.connect(
    host="localhost",
    user="root",
    password="12345",
    database="health"
)
cursor = db.cursor(dictionary=True)

# ---------- LOGIN ----------
@app.route('/', methods=['GET', 'POST'])
def login():
    error = None

    if request.method == 'POST':
        role = request.form['role']
        username = request.form['username']
        password = request.form['password']

        if role == 'patient':
            cursor.execute("""
                SELECT p.patient_id, p.patient_name
                FROM PatientAccounts pa
                JOIN Patients p ON pa.patient_id = p.patient_id
                WHERE pa.username=%s AND pa.password=%s
            """, (username, password))
            patient = cursor.fetchone()

            if patient:
                session['patient_id'] = patient['patient_id']
                session['patient_name'] = patient['patient_name']
                session['role'] = 'patient'
                return redirect('/patient_dashboard')
            else:
                error = "Invalid Patient Login"

        elif role == 'admin':
            cursor.execute("""
                SELECT admin_id, username
                FROM Admins
                WHERE username=%s AND password=%s
            """, (username, password))
            admin = cursor.fetchone()

            if admin:
                session['admin_id'] = admin['admin_id']
                session['admin_name'] = admin['username']
                session['role'] = 'admin'
                return redirect('/admin_dashboard')
            else:
                error = "Invalid Admin Login"

    return render_template('login.html', error=error)

#------------------REGISTER
from flask import flash

@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        patient_name = request.form['patient_name']
        age = request.form['age']
        gender = request.form['gender']
        phone = request.form['phone']
        address = request.form['address']
        username = request.form['username']
        password = request.form['password']

        # Check if username exists
        cursor.execute("SELECT * FROM PatientAccounts WHERE username=%s", (username,))
        if cursor.fetchone():
            flash("❌ Username already exists. Try another.", "danger")
            return redirect('/register')

        # Insert into Patients
        cursor.execute("""
            INSERT INTO Patients (patient_name, age, gender, phone, address)
            VALUES (%s, %s, %s, %s, %s)
        """, (patient_name, age, gender, phone, address))
        db.commit()

        patient_id = cursor.lastrowid

        # Insert into PatientAccounts
        cursor.execute("""
            INSERT INTO PatientAccounts (patient_id, username, password)
            VALUES (%s, %s, %s)
        """, (patient_id, username, password))
        db.commit()

        flash("✅ Registration successful! Please login.", "success")
        return redirect('/login')

    return render_template("register.html")

#book appointments
@app.route('/book_appointment', methods=['GET', 'POST'])
def book_appointment():
    if session.get('role') != 'Patient':
        return redirect('/login')

    patient_id = session.get('patient_id')

    if request.method == 'POST':
        doctor_id = request.form['doctor_id']
        slot_id = request.form['slot_id']

        cursor.execute("""
            INSERT INTO Appointments (patient_id, doctor_id, slot_id, status_id, appointment_date)
            VALUES (%s, %s, %s, 1, CURDATE())
        """, (patient_id, doctor_id, slot_id))
        db.commit()

        flash("✅ Appointment booked successfully!", "success")
        return redirect('/patient_dashboard')

    cursor.execute("SELECT doctor_id, doctor_name FROM Doctors")
    doctors = cursor.fetchall()

    cursor.execute("""
        SELECT slot_id, doctor_id, slot_date, start_time, end_time
        FROM AppointmentSlots
        WHERE slot_status='Available'
    """)
    slots = cursor.fetchall()

    return render_template("book_appointment.html", doctors=doctors, slots=slots)




# ---------- ADMIN DASHBOARD ----------
@app.route('/admin_dashboard')
def admin_dashboard():
    if session.get('role') != 'admin':
        return redirect('/')
    return render_template('admin_dashboard.html', name=session['admin_name'])

# ---------- PATIENTS LIST ----------
@app.route('/patients')
def patients():
    if session.get('role') != 'admin':
        return redirect('/')

    search = request.args.get('search')

    if search:
        cursor.execute(
            "SELECT patient_id, patient_name, age FROM Patients WHERE patient_name LIKE %s",
            ('%' + search + '%',)
        )
    else:
        cursor.execute("SELECT patient_id, patient_name, age FROM Patients")

    patients = cursor.fetchall()
    return render_template('patients.html', patients=patients)

# ---------- PATIENT PROFILE ----------
@app.route('/patient_profile/<int:patient_id>')
def patient_profile(patient_id):
    if session.get('role') != 'admin':
        return redirect('/')

    cursor.execute("""
        SELECT patient_id, patient_name, age, gender, phone
        FROM Patients
        WHERE patient_id = %s
    """, (patient_id,))
    patient = cursor.fetchone()

    cursor.execute("""
        SELECT 
            a.appointment_date,
            d.doctor_name,
            st.status_name,
            pay.amount,
            pay.payment_status
        FROM Appointments a
        JOIN Doctors d ON a.doctor_id = d.doctor_id
        LEFT JOIN AppointmentStatus st ON a.status_id = st.status_id
        LEFT JOIN Payments pay ON a.appointment_id = pay.appointment_id
        WHERE a.patient_id = %s
        ORDER BY a.appointment_date DESC
    """, (patient_id,))
    appointments = cursor.fetchall()

    cursor.execute("""
        SELECT disease_name, diagnosis_date
        FROM MedicalHistories
        WHERE patient_id = %s
        ORDER BY diagnosis_date DESC
    """, (patient_id,))
    histories = cursor.fetchall()

    cursor.execute("""
        SELECT 
            t.test_name,
            t.test_result,
            a.appointment_date
        FROM Tests t
        JOIN Appointments a ON t.appointment_id = a.appointment_id
        WHERE a.patient_id = %s
        ORDER BY a.appointment_date DESC
    """, (patient_id,))
    tests = cursor.fetchall()

    return render_template(
        "patient_profile.html",
        patient=patient,
        appointments=appointments,
        histories=histories,
        tests=tests
    )

# ---------- DOWNLOAD PDF ----------
@app.route('/download_report/<int:patient_id>')
def download_report(patient_id):

    # 🔐 Allow Admin OR Same Patient
    if 'role' not in session:
        return redirect('/')

    if session['role'] == 'patient':
        if session.get('patient_id') != patient_id:
            return redirect('/patient_dashboard')

    if session['role'] == 'admin':
        pass  # admin can download anyone's report

    # -----------------------------
    # FETCH DATA
    cursor.execute("""
        SELECT patient_name, age, gender, phone
        FROM Patients
        WHERE patient_id = %s
    """, (patient_id,))
    patient = cursor.fetchone()

    cursor.execute("""
        SELECT 
            a.appointment_date,
            d.doctor_name,
            st.status_name,
            pay.amount,
            pay.payment_status
        FROM Appointments a
        JOIN Doctors d ON a.doctor_id = d.doctor_id
        LEFT JOIN AppointmentStatus st ON a.status_id = st.status_id
        LEFT JOIN Payments pay ON a.appointment_id = pay.appointment_id
        WHERE a.patient_id = %s
        ORDER BY a.appointment_date DESC
    """, (patient_id,))
    appointments = cursor.fetchall()

    cursor.execute("""
        SELECT disease_name, diagnosis_date
        FROM MedicalHistories
        WHERE patient_id = %s
        ORDER BY diagnosis_date DESC
    """, (patient_id,))
    histories = cursor.fetchall()

    cursor.execute("""
        SELECT 
            t.test_name,
            t.test_result,
            a.appointment_date
        FROM Tests t
        JOIN Appointments a ON t.appointment_id = a.appointment_id
        WHERE a.patient_id = %s
        ORDER BY a.appointment_date DESC
    """, (patient_id,))
    tests = cursor.fetchall()

    # -----------------------------
    # BUILD PDF
    buffer = BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4)
    styles = getSampleStyleSheet()
    elements = []

    elements.append(Paragraph("Medical Report", styles['Title']))
    elements.append(Paragraph(f"Name: {patient['patient_name']}", styles['Normal']))
    elements.append(Paragraph(f"Age: {patient['age']}", styles['Normal']))
    elements.append(Paragraph(f"Gender: {patient['gender']}", styles['Normal']))
    elements.append(Paragraph(f"Phone: {patient['phone']}", styles['Normal']))

    elements.append(Paragraph("Appointments", styles['Heading2']))
    appt_data = [["Date", "Doctor", "Status", "Amount", "Payment"]]
    for a in appointments:
        appt_data.append([
            str(a['appointment_date']),
            a['doctor_name'],
            a['status_name'] or "-",
            str(a['amount'] or "-"),
            a['payment_status'] or "-"
        ])

    appt_table = Table(appt_data)
    appt_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
        ('GRID', (0,0), (-1,-1), 1, colors.black)
    ]))
    elements.append(appt_table)

    elements.append(Paragraph("Medical History", styles['Heading2']))
    hist_data = [["Disease", "Date"]]
    for h in histories:
        hist_data.append([h['disease_name'], str(h['diagnosis_date'])])

    hist_table = Table(hist_data)
    hist_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
        ('GRID', (0,0), (-1,-1), 1, colors.black)
    ]))
    elements.append(hist_table)

    elements.append(Paragraph("Test Details", styles['Heading2']))
    test_data = [["Test", "Result", "Date"]]
    for t in tests:
        test_data.append([
            t['test_name'],
            t['test_result'],
            str(t['appointment_date'])
        ])

    test_table = Table(test_data)
    test_table.setStyle(TableStyle([
        ('BACKGROUND', (0,0), (-1,0), colors.lightgrey),
        ('GRID', (0,0), (-1,-1), 1, colors.black)
    ]))
    elements.append(test_table)

    doc.build(elements)
    buffer.seek(0)

    return send_file(
        buffer,
        as_attachment=True,
        download_name=f"{patient['patient_name']}_medical_report.pdf",
        mimetype='application/pdf'
    )


# ---------- DOCTORS ----------
@app.route('/doctors')
def doctors():
    if session.get('role') != 'admin':
        return redirect('/')

    cursor.execute("SELECT doctor_id, doctor_name, specialization, phone FROM Doctors")
    doctors = cursor.fetchall()
    return render_template('doctors.html', doctors=doctors)

# ---------- DOCTOR PROFILE ----------
@app.route('/doctor_profile/<int:doctor_id>')
def doctor_profile(doctor_id):
    if session.get('role') != 'admin':
        return redirect('/')

    # Doctor details
    cursor.execute("""
        SELECT doctor_id, doctor_name, specialization, phone
        FROM Doctors
        WHERE doctor_id = %s
    """, (doctor_id,))
    doctor = cursor.fetchone()

    # Total earnings
    cursor.execute("""
        SELECT IFNULL(SUM(pay.amount), 0) AS total_earnings
        FROM Appointments a
        JOIN Payments pay ON a.appointment_id = pay.appointment_id
        WHERE a.doctor_id = %s AND pay.payment_status = 'Paid'
    """, (doctor_id,))
    earnings = cursor.fetchone()

    # Total patients handled
    cursor.execute("""
        SELECT COUNT(DISTINCT patient_id) AS total_patients
        FROM Appointments
        WHERE doctor_id = %s
    """, (doctor_id,))
    patients_count = cursor.fetchone()

    # Patients list
    cursor.execute("""
        SELECT DISTINCT 
            p.patient_id,
            p.patient_name,
            p.age,
            p.gender
        FROM Appointments a
        JOIN Patients p ON a.patient_id = p.patient_id
        WHERE a.doctor_id = %s
        ORDER BY p.patient_name
    """, (doctor_id,))
    patients = cursor.fetchall()

    return render_template(
        "doctor_profile.html",
        doctor=doctor,
        total_earnings=earnings['total_earnings'],
        total_patients=patients_count['total_patients'],
        patients=patients
    )


# ---------- APPOINTMENTS ----------
# ---------- APPOINTMENTS ----------
@app.route('/appointments')
def appointments():
    if session.get('role') != 'admin':
        return redirect('/')

    cursor.execute("""
        SELECT 
            a.appointment_id,
            p.patient_name,
            d.doctor_name,
            st.status_name,
            a.appointment_date,
            pay.amount,
            pay.payment_status
        FROM Appointments a
        JOIN Patients p ON a.patient_id = p.patient_id
        JOIN Doctors d ON a.doctor_id = d.doctor_id
        LEFT JOIN AppointmentStatus st ON a.status_id = st.status_id
        LEFT JOIN Payments pay ON a.appointment_id = pay.appointment_id
        ORDER BY a.appointment_date DESC
    """)
    data = cursor.fetchall()

    return render_template('appointments.html', appointments=data)


# ---------- APPOINTMENT PROFILE ----------
@app.route('/appointment_profile/<int:appointment_id>')
def appointment_profile(appointment_id):
    if session.get('role') != 'admin':
        return redirect('/')

    cursor.execute("""
        SELECT 
            a.appointment_id,
            a.appointment_date,
            p.patient_id,
            p.patient_name,
            d.doctor_name,
            st.status_name,
            pay.amount,
            pay.payment_status
        FROM Appointments a
        JOIN Patients p ON a.patient_id = p.patient_id
        JOIN Doctors d ON a.doctor_id = d.doctor_id
        LEFT JOIN AppointmentStatus st ON a.status_id = st.status_id
        LEFT JOIN Payments pay ON a.appointment_id = pay.appointment_id
        WHERE a.appointment_id = %s
    """, (appointment_id,))
    appt = cursor.fetchone()

    # All statuses
    cursor.execute("SELECT status_id, status_name FROM AppointmentStatus")
    statuses = cursor.fetchall()

    # Medicines
    cursor.execute("""
        SELECT m.medicine_name, pr.dosage
        FROM Prescriptions pr
        JOIN Medicines m ON pr.medicine_id = m.medicine_id
        WHERE pr.appointment_id = %s
    """, (appointment_id,))
    medicines = cursor.fetchall()

    # Tests
    cursor.execute("""
        SELECT test_name, test_result
        FROM Tests
        WHERE appointment_id = %s
    """, (appointment_id,))
    tests = cursor.fetchall()

    return render_template(
        "appointment_profile.html",
        appt=appt,
        medicines=medicines,
        tests=tests,
        statuses=statuses
    )
# ---------- UPDATE APPOINTMENT STATUS ----------
@app.route('/update_appointment_status/<int:appointment_id>', methods=['POST'])
def update_appointment_status(appointment_id):
    if session.get('role') != 'admin':
        return redirect('/')

    status_id = request.form['status_id']

    cursor.execute("""
        UPDATE Appointments
        SET status_id = %s
        WHERE appointment_id = %s
    """, (status_id, appointment_id))
    db.commit()

    return redirect(f"/appointment_profile/{appointment_id}")

# ---------- ADD APPOINTMENT FORM ----------
@app.route('/add_appointment')
def add_appointment():
    if session.get('role') != 'admin':
        return redirect('/')

    cursor.execute("SELECT patient_id, patient_name FROM Patients ORDER BY patient_name")
    patients = cursor.fetchall()

    cursor.execute("SELECT doctor_id, doctor_name FROM Doctors ORDER BY doctor_name")
    doctors = cursor.fetchall()

    cursor.execute("SELECT status_id, status_name FROM AppointmentStatus")
    statuses = cursor.fetchall()

    return render_template(
        "add_appointment.html",
        patients=patients,
        doctors=doctors,
        statuses=statuses
    )

# ---------- SAVE NEW APPOINTMENT ----------
@app.route('/save_appointment', methods=['POST'])
def save_appointment():
    if session.get('role') != 'admin':
        return redirect('/')

    patient_id = request.form['patient_id']
    doctor_id = request.form['doctor_id']
    appointment_date = request.form['appointment_date']
    status_id = request.form['status_id']

    cursor.execute("""
        INSERT INTO Appointments (patient_id, doctor_id, appointment_date, status_id)
        VALUES (%s, %s, %s, %s)
    """, (patient_id, doctor_id, appointment_date, status_id))
    db.commit()

    return redirect('/appointments')


# ---------- PATIENT DASHBOARD ----------
@app.route('/patient_dashboard')
def patient_dashboard():
    if 'patient_id' not in session:
        return redirect('/')

    pid = session['patient_id']

    cursor.execute("""
        SELECT 
            a.appointment_id,
            a.appointment_date,
            d.doctor_name,
            st.status_name,
            pay.amount,
            pay.payment_status,
            m.medicine_name,
            pr.dosage
        FROM Appointments a
        JOIN Doctors d ON a.doctor_id = d.doctor_id
        LEFT JOIN AppointmentStatus st ON a.status_id = st.status_id
        LEFT JOIN Payments pay ON a.appointment_id = pay.appointment_id
        LEFT JOIN Prescriptions pr ON a.appointment_id = pr.appointment_id
        LEFT JOIN Medicines m ON pr.medicine_id = m.medicine_id
        WHERE a.patient_id = %s
        ORDER BY a.appointment_date DESC
    """, (pid,))
    appointments = cursor.fetchall()

    cursor.execute("""
        SELECT disease_name, diagnosis_date
        FROM MedicalHistories
        WHERE patient_id = %s
        ORDER BY diagnosis_date DESC
    """, (pid,))
    histories = cursor.fetchall()

    cursor.execute("""
        SELECT 
            t.test_name,
            t.test_result,
            a.appointment_date
        FROM Tests t
        JOIN Appointments a ON t.appointment_id = a.appointment_id
        WHERE a.patient_id = %s
        ORDER BY a.appointment_date DESC
    """, (pid,))
    tests = cursor.fetchall()

    return render_template(
        "patient_dashboard.html",
        appointments=appointments,
        histories=histories,
        tests=tests
    )

# ---------- LOGOUT ----------
@app.route('/logout')
def logout():
    session.clear()
    return redirect('/')

if __name__ == '__main__':
    app.run(debug=True)
