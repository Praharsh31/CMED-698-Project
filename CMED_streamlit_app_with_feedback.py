
import os
import re
import html
import io
from pathlib import Path
from datetime import date, datetime, time, timedelta, timezone

import streamlit as st
import extra_streamlit_components as stx
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from dotenv import load_dotenv

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle

from db import get_connection, test_connection, authenticate_user


# =========================================================
# CONFIGURATION
# =========================================================

load_dotenv(Path(__file__).parent / ".env")

st.set_page_config(
    page_title="CMED Tutoring Hub",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

MAROON = "#76003D"
DARK_MAROON = "#52002B"
GOLD = "#FFC629"

COOKIE_SECRET = os.getenv("COOKIE_SECRET", "").strip()
COOKIE_NAME = "cmed_login"
COOKIE_MAX_AGE = 7 * 24 * 60 * 60

UPLOAD_DIR = Path(__file__).parent / "request_uploads"
UPLOAD_DIR.mkdir(exist_ok=True)

cookie_manager = stx.CookieManager(key="cmed_cookie_manager")

if "user" not in st.session_state:
    st.session_state.user = None

if "page" not in st.session_state:
    st.session_state.page = "Dashboard"

if "request_step" not in st.session_state:
    st.session_state.request_step = 1

if "request_data" not in st.session_state:
    st.session_state.request_data = {}

if "request_success" not in st.session_state:
    st.session_state.request_success = None

if "selected_tutor_id" not in st.session_state:
    st.session_state.selected_tutor_id = None


# =========================================================
# COOKIE HELPERS
# =========================================================

def get_serializer():
    if not COOKIE_SECRET:
        return None

    return URLSafeTimedSerializer(
        COOKIE_SECRET,
        salt="cmed-tutoring-login"
    )


def create_login_cookie(user):

    serializer = get_serializer()

    if not serializer:
        return False

    token = serializer.dumps({
        "email": user["email"],
        "role": user["role"]
    })

    cookie_manager.set(
        COOKIE_NAME,
        token,
        expires_at=datetime.now(timezone.utc) + timedelta(days=7),
        key="cmed_login_cookie"
    )

    return True


def restore_user_from_cookie():

    if st.session_state.user:
        return

    serializer = get_serializer()

    if not serializer:
        return

    try:
        token = cookie_manager.get(COOKIE_NAME)

        if not token:
            return

        payload = serializer.loads(
            token,
            max_age=COOKIE_MAX_AGE
        )

        email = payload.get("email")
        role = payload.get("role")

        if not email or role not in ["Student", "Tutor", "Admin"]:
            return

        accounts = {
            "Student": ("STUDENT", "StudentID", "StudentName"),
            "Tutor": ("TUTOR", "TutorID", "TutorName"),
            "Admin": ("ADMIN", "AdminID", "AdminName")
        }

        table, id_column, name_column = accounts[role]

        conn = get_connection()

        try:
            cursor = conn.cursor(dictionary=True)

            if role == "Tutor":
                cursor.execute(f"""
                    SELECT
                        {id_column} AS user_id,
                        {name_column} AS user_name,
                        Email
                    FROM {table}
                    WHERE LOWER(Email) = LOWER(%s)
                      AND AccountStatus = 'Active'
                      AND IsActive = 1
                    LIMIT 1
                """, (email,))
            else:
                cursor.execute(f"""
                    SELECT
                        {id_column} AS user_id,
                        {name_column} AS user_name,
                        Email
                    FROM {table}
                    WHERE LOWER(Email) = LOWER(%s)
                      AND AccountStatus = 'Active'
                    LIMIT 1
                """, (email,))

            account = cursor.fetchone()
            cursor.close()

            if account:
                st.session_state.user = {
                    "id": account["user_id"],
                    "name": account["user_name"],
                    "email": account["Email"],
                    "role": role
                }

        finally:
            conn.close()

    except (BadSignature, SignatureExpired):
        cookie_manager.delete(COOKIE_NAME, key="delete_expired_cookie")

    except Exception as error:
        print("Login restoration error:", error)


def logout():

    st.session_state.user = None
    st.session_state.page = "Dashboard"
    st.session_state.request_step = 1
    st.session_state.request_data = {}
    st.session_state.request_success = None
    st.session_state.selected_tutor_id = None

    try:
        cookie_manager.delete(
            COOKIE_NAME,
            key="cmed_logout_cookie"
        )
    except Exception:
        pass

    st.rerun()


# =========================================================
# DESIGN CSS
# =========================================================

st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

:root {
    --maroon: #76003D;
    --dark-maroon: #52002B;
    --gold: #FFC629;
}

html, body, [class*="css"] {
    font-family: 'Inter', Arial, sans-serif;
}

.stApp {
    background: #F7F6F8;
    color: #29232B;
}

.block-container {
    max-width: 1550px;
    padding-top: 1.2rem;
    padding-bottom: 2rem;
}

h1, h2, h3 {
    color: #29232B;
}

.university-header {
    background: linear-gradient(110deg, #52002B, #76003D);
    border-bottom: 4px solid #FFC629;
    border-radius: 11px;
    padding: 17px 25px;
    display: flex;
    justify-content: space-between;
    align-items: center;
    margin-bottom: 25px;
}

.university-brand {
    display: flex;
    align-items: center;
    gap: 17px;
}

.university-logo {
    font-size: 38px;
    font-weight: 900;
    color: #FFC629;
}

.university-name {
    color: white;
    font-size: 15px;
    font-weight: 800;
}

.college-name {
    color: white;
    font-size: 13px;
    margin-top: 5px;
}

.header-user {
    color: white;
    font-size: 12px;
    text-align: right;
}

[data-testid="stSidebar"] {
    background: white;
    border-right: 1px solid #EAE5E9;
}

.sidebar-title {
    color: #76003D;
    font-size: 19px;
    font-weight: 800;
}

.sidebar-subtitle {
    color: #8C818C;
    font-size: 11px;
    margin-top: 5px;
}

.sidebar-section {
    color: #9B909A;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 1.5px;
    margin: 24px 0 10px;
}

[data-testid="stSidebar"] .stButton button {
    background: white;
    color: #49414A;
    border: none;
    text-align: left;
    border-radius: 9px;
    min-height: 43px;
    font-weight: 600;
}

[data-testid="stSidebar"] .stButton button:hover {
    background: #F8EAF1;
    color: #76003D;
}

[data-testid="stSidebar"] .stButton button[kind="primary"] {
    background: #F8EAF1;
    color: #76003D;
    font-weight: 800;
}

.eyebrow {
    color: #A25379;
    font-size: 10px;
    font-weight: 800;
    letter-spacing: 2px;
    margin-bottom: 7px;
}

.subtitle {
    color: #817984;
    font-size: 13px;
    margin-top: -5px;
}

.panel {
    background: white;
    border: 1px solid #EAE4E8;
    border-radius: 14px;
    padding: 20px;
    box-shadow: 0 3px 12px rgba(40,0,25,.025);
    margin-bottom: 15px;
}

.panel-title {
    font-size: 16px;
    font-weight: 800;
    color: #29232B;
}

.panel-divider {
    border-top: 1px solid #EEE7EB;
    margin: 15px 0;
}

.welcome-card {
    background: white;
    border: 1px solid #EEE5EA;
    border-radius: 14px;
    padding: 23px;
    display: flex;
    align-items: center;
    gap: 20px;
    margin: 18px 0;
}

.avatar-circle {
    width: 70px;
    min-width: 70px;
    height: 70px;
    border-radius: 50%;
    background: #F5E2EB;
    color: #76003D;
    display: flex;
    justify-content: center;
    align-items: center;
    font-size: 22px;
    font-weight: 800;
}

.tutor-card {
    background: white;
    border: 1px solid #EAE4E8;
    border-radius: 14px;
    padding: 19px;
    box-shadow: 0 4px 14px rgba(28,20,28,.035);
}

.tutor-avatar {
    width: 58px;
    height: 58px;
    border-radius: 50%;
    background: #F5E4EC;
    color: #76003D;
    font-size: 20px;
    font-weight: 800;
    display: flex;
    justify-content: center;
    align-items: center;
    margin: auto;
}

.tutor-name {
    text-align: center;
    font-size: 15px;
    font-weight: 800;
    margin-top: 12px;
}

.tutor-detail {
    text-align: center;
    color: #817984;
    font-size: 11px;
    margin-top: 5px;
}

.subject-chip {
    display: inline-block;
    background: #F8EAF1;
    color: #76003D;
    border-radius: 6px;
    padding: 5px 8px;
    font-size: 10px;
    margin: 4px 3px 0 0;
}

.available-chip {
    background: #E8F5EC;
    color: #267848;
    padding: 7px;
    text-align: center;
    border-radius: 7px;
    font-size: 10px;
    font-weight: 700;
    margin-top: 13px;
}

.stepper {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin: 28px 12px;
}

.step-item {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 8px;
    min-width: 110px;
}

.step-circle {
    width: 39px;
    height: 39px;
    border-radius: 50%;
    display: flex;
    align-items: center;
    justify-content: center;
    font-weight: 800;
    border: 2px solid #D8D2D8;
    color: #817984;
    background: white;
}

.step-circle.active {
    background: #76003D;
    border-color: #76003D;
    color: white;
}

.step-circle.done {
    background: #E8F5EC;
    border-color: #239B56;
    color: #239B56;
}

.step-label {
    font-size: 11px;
    font-weight: 700;
    color: #817984;
    text-align: center;
}

.step-label.active {
    color: #76003D;
}

.success-popup {
    background: #E8F7ED;
    border: 1px solid #A6DDB8;
    border-left: 6px solid #239B56;
    border-radius: 12px;
    padding: 18px 22px;
    margin: 15px 0 20px;
    color: #176B39;
}

.success-title {
    font-size: 16px;
    font-weight: 800;
}

.success-copy {
    font-size: 12px;
    margin-top: 5px;
}

.stTextInput input,
.stTextArea textarea,
.stSelectbox div[data-baseweb="select"] {
    border-radius: 9px;
}

.stButton button,
.stFormSubmitButton button {
    border-radius: 9px;
    min-height: 40px;
    font-weight: 700;
}

.stButton button[kind="primary"],
.stFormSubmitButton button[kind="primary"] {
    background: #76003D;
    border: 1px solid #76003D;
    color: white;
}

.stButton button[kind="primary"]:hover,
.stFormSubmitButton button[kind="primary"]:hover {
    background: #52002B;
    color: white;
}

[data-testid="stMetric"] {
    background: white;
    border: 1px solid #EEE7EB;
    border-top: 4px solid #FFC629;
    padding: 15px;
    border-radius: 12px;
}

@media(max-width: 800px) {
    .university-header {
        flex-wrap: wrap;
    }
    .step-label {
        font-size: 9px;
    }
}
</style>
""", unsafe_allow_html=True)


# =========================================================
# DATABASE: LOAD TUTORS AND AVAILABILITY
# =========================================================

def load_tutors():

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT
                t.TutorID,
                t.TutorName,
                s.SubjectName,
                a.AvailabilityID,
                a.`Date` AS AvailabilityDate,
                a.StartTime,
                a.EndTime,
                a.LocationType,
                a.LocationDetails,
                a.MeetingPlatform,
                a.MeetingLink
            FROM TUTOR t
            LEFT JOIN TUTOR_SUBJECT ts
                ON t.TutorID = ts.TutorID
            LEFT JOIN SUBJECT s
                ON ts.SubjectID = s.SubjectID
                AND s.IsActive = 1
            LEFT JOIN AVAILABILITY a
                ON t.TutorID = a.TutorID
                AND a.IsAvailable = 1
                AND a.`Date` >= CURDATE()
            WHERE t.AccountStatus = 'Active'
              AND t.IsActive = 1
            ORDER BY t.TutorName, a.`Date`, a.StartTime
        """)

        rows = cursor.fetchall()
        tutors = {}

        for row in rows:

            tutor_id = row["TutorID"]

            if tutor_id not in tutors:
                tutors[tutor_id] = {
                    "id": tutor_id,
                    "name": row["TutorName"],
                    "subjects": [],
                    "availabilityDetails": []
                }

            tutor = tutors[tutor_id]

            subject = row["SubjectName"]

            if subject and subject not in tutor["subjects"]:
                tutor["subjects"].append(subject)

            if row["AvailabilityID"] is not None:

                available_date = row["AvailabilityDate"]
                start = row["StartTime"]
                end = row["EndTime"]

                date_text = (
                    available_date.strftime("%Y-%m-%d")
                    if isinstance(available_date, (date, datetime))
                    else str(available_date)
                )

                start_text = (
                    start.strftime("%I:%M %p")
                    if isinstance(start, time)
                    else str(start)
                )

                end_text = (
                    end.strftime("%I:%M %p")
                    if isinstance(end, time)
                    else str(end)
                )

                slot = {
                    "id": row["AvailabilityID"],
                    "date": date_text,
                    "startTime": start_text,
                    "endTime": end_text,
                    "locationType": row["LocationType"] or "",
                    "location": row["LocationDetails"] or "",
                    "meetingPlatform": row["MeetingPlatform"] or "",
                    "meetingLink": row["MeetingLink"] or ""
                }

                if not any(
                    x["id"] == slot["id"]
                    for x in tutor["availabilityDetails"]
                ):
                    tutor["availabilityDetails"].append(slot)

        return list(tutors.values()), None

    except Exception as error:
        return [], str(error)

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# =========================================================
# DATABASE: SAVE REQUEST
# =========================================================

def save_tutoring_request(
    student_email,
    tutor_id,
    subject_name,
    availability_id,
    request_details
):

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT StudentID
            FROM STUDENT
            WHERE LOWER(Email) = LOWER(%s)
              AND AccountStatus = 'Active'
            LIMIT 1
        """, (student_email,))

        student = cursor.fetchone()

        if not student:
            return False, "Active student account was not found.", None

        cursor.execute("""
            SELECT s.SubjectID
            FROM TUTOR t
            JOIN TUTOR_SUBJECT ts
                ON t.TutorID = ts.TutorID
            JOIN SUBJECT s
                ON ts.SubjectID = s.SubjectID
            WHERE t.TutorID = %s
              AND t.AccountStatus = 'Active'
              AND t.IsActive = 1
              AND s.SubjectName = %s
              AND s.IsActive = 1
            LIMIT 1
        """, (tutor_id, subject_name))

        subject = cursor.fetchone()

        if not subject:
            return False, "The selected tutor is not linked to this subject.", None

        cursor.execute("""
            SELECT AvailabilityID
            FROM AVAILABILITY
            WHERE AvailabilityID = %s
              AND TutorID = %s
              AND IsAvailable = 1
              AND `Date` >= CURDATE()
        """, (availability_id, tutor_id))

        availability = cursor.fetchone()

        if not availability:
            return False, "This time slot is no longer available. Please select another.", None

        cursor.execute("""
            INSERT INTO TUTORING_REQUEST (
                StudentID,
                SubjectID,
                AvailabilityID,
                RequestCreatedAt,
                RequestDetails,
                RequestStatus
            )
            VALUES (%s, %s, %s, NOW(), %s, 'Pending')
        """, (
            student["StudentID"],
            subject["SubjectID"],
            availability_id,
            request_details
        ))

        request_id = cursor.lastrowid
        conn.commit()

        return True, "Tutoring request submitted successfully.", request_id

    except Exception as error:

        if conn:
            conn.rollback()

        return False, str(error), None

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


# =========================================================
# SAVE UPLOADED FILES
# =========================================================

def save_uploaded_materials(request_id, uploaded_files):

    if not uploaded_files:
        return []

    request_folder = UPLOAD_DIR / f"request_{request_id}"
    request_folder.mkdir(parents=True, exist_ok=True)

    saved_files = []

    for uploaded_file in uploaded_files:

        original_name = Path(uploaded_file.name).name
        safe_name = re.sub(
            r"[^A-Za-z0-9._-]",
            "_",
            original_name
        )

        destination = request_folder / safe_name

        with open(destination, "wb") as file:
            file.write(uploaded_file.getvalue())

        saved_files.append(str(destination))

    return saved_files


# =========================================================
# HEADER
# =========================================================

def show_header(user):

    name = html.escape(str(user.get("name", "Student")))
    role = html.escape(str(user.get("role", "")))

    st.html(f"""
    <div class="university-header">
        <div class="university-brand">
            <div class="university-logo">C</div>
            <div>
                <div class="university-name">
                    CENTRAL MICHIGAN UNIVERSITY
                </div>
                <div class="college-name">
                    College of Medicine · CMED Tutoring Hub
                </div>
            </div>
        </div>
        <div class="header-user">
            <b>{name}</b><br>{role}
        </div>
    </div>
    """)


# =========================================================
# SIDEBAR
# =========================================================

def show_sidebar(user):

    with st.sidebar:

        st.markdown("""
        <div style="padding:8px 4px 22px">
            <div class="sidebar-title">Tutoring Hub</div>
            <div class="sidebar-subtitle">Learn together. Go further.</div>
        </div>
        """, unsafe_allow_html=True)

        role = user["role"]

        if role == "Student":

            st.markdown(
                '<div class="sidebar-section">LEARNING</div>',
                unsafe_allow_html=True
            )

            pages = [
                "Dashboard",
                "Find a Tutor",
                "Request Session",
                "My Sessions",
                "Feedback"
            ]

        elif role == "Tutor":

            st.markdown(
                '<div class="sidebar-section">TUTOR WORKSPACE</div>',
                unsafe_allow_html=True
            )

            pages = [
                "Dashboard",
                "My Availability",
                "Session Requests",
                "My Sessions",
                "Feedback"
            ]

        else:

            st.markdown(
                '<div class="sidebar-section">ADMIN WORKSPACE</div>',
                unsafe_allow_html=True
            )

            pages = [
                "Dashboard",
                "Students",
                "Tutors",
                "Tutoring Requests",
                "Reports"
            ]

        for page in pages:

            if st.button(
                page,
                key=f"nav_{page}",
                use_container_width=True,
                type=(
                    "primary"
                    if st.session_state.page == page
                    else "secondary"
                )
            ):
                st.session_state.page = page
                st.rerun()

        st.divider()
        st.caption(f"Signed in as {user['name']}")
        st.caption(user["role"])

        if st.button("Sign Out", use_container_width=True):
            logout()


# =========================================================
# LOGIN PAGE
# =========================================================

def login_page():

    st.markdown("""
    <style>
    [data-testid="stSidebar"] {
        display: none;
    }
    </style>
    """, unsafe_allow_html=True)

    st.html("""
    <div style="
        background:linear-gradient(110deg,#52002B,#76003D);
        border-bottom:4px solid #FFC629;
        padding:23px 30px;
        border-radius:12px;
        margin-bottom:25px;
        color:white;
    ">
        <div style="font-size:35px;font-weight:900;color:#FFC629">C</div>
        <b style="font-size:17px">CENTRAL MICHIGAN UNIVERSITY</b><br>
        <span style="font-size:13px">
            College of Medicine · CMED Tutoring Hub
        </span>
    </div>
    """)

    left, right = st.columns(2, gap="large")

    with left:
        st.html("""
        <div style="
            background:linear-gradient(145deg,#52002B,#76003D);
            color:white;
            padding:45px 35px;
            min-height:470px;
            border-radius:14px;
            border-bottom:7px solid #FFC629;
        ">
            <div style="color:#FFC629;font-size:11px;font-weight:800;letter-spacing:2px">
                PEER SUPPORT · SHARED SUCCESS
            </div>
            <div style="font-size:42px;font-weight:800;line-height:1.15;margin-top:28px">
                CMED<br>Tutoring Hub
            </div>
            <p style="color:#F7EAF0;font-size:14px;line-height:1.8;margin-top:22px">
                Learn together. Go further.<br><br>
                Connect with CMED peer tutors,
                build confidence in your coursework,
                and make every study session count.
            </p>
            <div style="margin-top:28px;line-height:3">
                ♧ &nbsp; Connect with peer tutors<br>
                ▦ &nbsp; Schedule tutoring sessions<br>
                ↗ &nbsp; Track academic progress<br>
                ✓ &nbsp; Support medical education
            </div>
        </div>
        """)

    with right:

        with st.container(border=True):

            st.markdown(
                '<div style="font-size:28px;font-weight:800;color:#76003D">Welcome Back</div>',
                unsafe_allow_html=True
            )

            st.caption("Sign in to access your CMED Tutoring Hub account.")

            with st.form("login_form"):

                email = st.text_input(
                    "Email Address",
                    placeholder="Enter your CMED email"
                )

                password = st.text_input(
                    "Password",
                    type="password",
                    placeholder="Enter your password"
                )

                submitted = st.form_submit_button(
                    "Sign In",
                    type="primary",
                    use_container_width=True
                )

            if submitted:

                if not email.strip() or not password:
                    st.warning("Please enter your email and password.")

                elif not COOKIE_SECRET:
                    st.error(
                        "Persistent login is not configured. "
                        "Add COOKIE_SECRET to your backend/.env file."
                    )

                else:
                    try:
                        user = authenticate_user(email, password)

                        if user:

                            st.session_state.user = user
                            st.session_state.page = "Dashboard"

                            create_login_cookie(user)

                            st.rerun()

                        else:
                            st.error("Invalid email or password.")

                    except Exception as error:
                        st.error("Unable to complete login.")
                        st.code(str(error))

            st.caption(
                "Need help accessing your account? Contact the project administrator."
            )


# =========================================================
# STUDENT DASHBOARD
# =========================================================

def student_dashboard(user):

    name = html.escape(str(user.get("name", "Student")))

    initials = "".join(
        word[0] for word in name.split()[:2]
    ).upper() or "ST"

    st.markdown(
        '<div class="eyebrow">STUDENT PORTAL</div>',
        unsafe_allow_html=True
    )

    heading, action = st.columns([5, 1])

    with heading:
        st.title("Dashboard")
        st.markdown(
            '<div class="subtitle">Manage your tutoring experience in one place.</div>',
            unsafe_allow_html=True
        )

    with action:
        st.write("")
        if st.button("Find a Tutor", type="primary", use_container_width=True):
            st.session_state.page = "Find a Tutor"
            st.rerun()

    st.html(f"""
    <div class="welcome-card">
        <div class="avatar-circle">{initials}</div>
        <div>
            <div style="font-size:20px;font-weight:800">
                Welcome back, {name}!
            </div>
            <div style="font-size:12px;color:#817984;margin-top:7px">
                Your learning journey continues here. Connect with experienced
                medical students and achieve your goals.
            </div>
            <div style="font-size:12px;color:#76003D;font-weight:700;margin-top:10px">
                Fall 2026 Semester
            </div>
        </div>
    </div>
    """)

    c1, c2, c3 = st.columns(3)

    c1.metric("Upcoming Sessions", "—")
    c2.metric("Pending Requests", "—")
    c3.metric("Completed Sessions", "—")

    left, right = st.columns(2)

    with left:
        with st.container(border=True):
            st.subheader("Upcoming Sessions")
            st.caption("Your scheduled tutoring sessions will appear here.")

    with right:
        with st.container(border=True):
            st.subheader("Quick Actions")
            st.caption("Find a tutor and request your next session.")

            if st.button(
                "Request a Session →",
                type="primary",
                use_container_width=True
            ):
                st.session_state.page = "Request Session"
                st.session_state.request_step = 1
                st.rerun()


# =========================================================
# FIND A TUTOR
# =========================================================

def find_a_tutor_page(user):

    st.markdown(
        '<div class="eyebrow">STUDENT PORTAL</div>',
        unsafe_allow_html=True
    )

    st.title("Find a Tutor")

    st.markdown(
        '<div class="subtitle">Browse active CMED tutors and their available time slots.</div>',
        unsafe_allow_html=True
    )

    with st.spinner("Loading tutors from your database..."):
        tutors, error = load_tutors()

    if error:
        st.error("Unable to load tutors from MySQL.")
        st.code(error)
        return

    if not tutors:
        st.info("No active tutors were found.")
        return

    subjects = sorted({
        subject
        for tutor in tutors
        for subject in tutor["subjects"]
    })

    c1, c2 = st.columns([2, 1])

    with c1:
        search = st.text_input(
            "Search tutors",
            placeholder="Search by tutor name or subject"
        )

    with c2:
        subject_filter = st.selectbox(
            "Subject",
            ["All Subjects"] + subjects
        )

    filtered = []

    for tutor in tutors:

        searchable = (
            str(tutor["name"]) + " " +
            " ".join(tutor["subjects"])
        ).lower()

        if search and search.lower() not in searchable:
            continue

        if (
            subject_filter != "All Subjects"
            and subject_filter not in tutor["subjects"]
        ):
            continue

        filtered.append(tutor)

    st.caption(f"{len(filtered)} tutor(s) found")

    for start in range(0, len(filtered), 3):

        columns = st.columns(3)

        for column, tutor in zip(columns, filtered[start:start + 3]):

            with column:

                name = html.escape(str(tutor["name"] or "CMED Tutor"))

                initials = "".join(
                    word[0] for word in name.split()[:2]
                ).upper() or "T"

                chips = "".join(
                    f'<span class="subject-chip">{html.escape(str(s))}</span>'
                    for s in tutor["subjects"]
                )

                st.html(f"""
                <div class="tutor-card">
                    <div class="tutor-avatar">{initials}</div>
                    <div class="tutor-name">{name}</div>
                    <div class="tutor-detail">CMED Peer Tutor</div>
                    <div style="margin-top:12px">{chips}</div>
                    <div class="available-chip">
                        {len(tutor["availabilityDetails"])} available slot(s)
                    </div>
                </div>
                """)

                if st.button(
                    "Request Session",
                    key=f"tutor_request_{tutor['id']}",
                    type="primary",
                    use_container_width=True
                ):
                    st.session_state.selected_tutor_id = tutor["id"]
                    st.session_state.request_step = 1
                    st.session_state.request_data = {}
                    st.session_state.page = "Request Session"
                    st.rerun()


# =========================================================
# REQUEST SESSION STEPPER
# =========================================================

def request_stepper(current_step):

    steps = [
        "Session Details",
        "Upload Materials",
        "Review & Submit"
    ]

    columns = st.columns([1, 0.35, 1, 0.35, 1])

    for index, step in enumerate(steps):

        number = index + 1

        if number < current_step:
            circle_class = "done"
            symbol = "✓"
        elif number == current_step:
            circle_class = "active"
            symbol = str(number)
        else:
            circle_class = ""
            symbol = str(number)

        with columns[index * 2]:

            st.html(f"""
            <div class="step-item">
                <div class="step-circle {circle_class}">{symbol}</div>
                <div class="step-label {'active' if number == current_step else ''}">
                    {step}
                </div>
            </div>
            """)

        if index < 2:
            with columns[index * 2 + 1]:
                st.html(
                    '<div style="height:2px;background:#DED8DE;margin-top:19px"></div>'
                )


# =========================================================
# REQUEST SESSION
# =========================================================

def request_session_page(user):

    st.markdown(
        '<div class="eyebrow">STUDENT PORTAL</div>',
        unsafe_allow_html=True
    )

    st.title("Request a Tutoring Session")

    st.markdown(
        '<div class="subtitle">Select a tutor, choose a time, and tell us what you need help with.</div>',
        unsafe_allow_html=True
    )

    if st.session_state.request_success:

        st.html(f"""
        <div class="success-popup">
            <div class="success-title">✓ Request Sent Successfully!</div>
            <div class="success-copy">
                {html.escape(st.session_state.request_success)}
            </div>
        </div>
        """)

        if st.button("Start Another Request", type="primary"):
            st.session_state.request_success = None
            st.session_state.request_data = {}
            st.session_state.request_step = 1
            st.session_state.selected_tutor_id = None
            st.rerun()

        return

    with st.spinner("Loading tutors and available time slots..."):
        tutors, error = load_tutors()

    if error:
        st.error("Unable to load tutor information.")
        st.code(error)
        return

    if not tutors:
        st.warning("There are currently no active tutors in the database.")
        return

    tutor_map = {
        tutor["id"]: tutor
        for tutor in tutors
    }

    selected_id = st.session_state.selected_tutor_id

    if selected_id not in tutor_map:
        selected_id = next(iter(tutor_map))

    request_stepper(st.session_state.request_step)

    with st.container(border=True):

        # STEP 1

        if st.session_state.request_step == 1:

            st.subheader("▣  Session Information")
            st.caption("Choose the tutor, subject, and available time.")

            tutor_ids = list(tutor_map.keys())

            selected_id = st.selectbox(
                "Select Tutor",
                tutor_ids,
                index=tutor_ids.index(selected_id),
                format_func=lambda tid: tutor_map[tid]["name"],
                key="request_tutor_choice"
            )

            tutor = tutor_map[selected_id]

            if not tutor["subjects"]:
                st.warning("This tutor has no assigned subjects.")
                return

            if not tutor["availabilityDetails"]:
                st.warning("This tutor has no upcoming available time slots.")
                return

            c1, c2 = st.columns(2)

            with c1:
                subject = st.selectbox(
                    "Subject",
                    tutor["subjects"],
                    key=f"request_subject_{selected_id}"
                )

            slots = tutor["availabilityDetails"]

            slot_map = {
                (
                    f"{slot['date']} · {slot['startTime']} - "
                    f"{slot['endTime']} · "
                    f"{slot['locationType'] or 'Format not listed'}"
                ): slot
                for slot in slots
            }

            with c2:
                slot_label = st.selectbox(
                    "Preferred Date & Time",
                    list(slot_map.keys()),
                    key=f"request_availability_{selected_id}"
                )

            selected_slot = slot_map[slot_label]

            st.markdown("---")
            st.markdown("**Selected Session Format**")

            f1, f2, f3 = st.columns(3)

            f1.info(
                f"Format: {selected_slot['locationType'] or 'Not specified'}"
            )

            f2.info(
                f"Location: {selected_slot['location'] or 'Not provided'}"
            )

            f3.info(f"Date: {selected_slot['date']}")

            st.markdown("---")

            if st.button(
                "Continue to Upload Materials →",
                type="primary",
                use_container_width=True
            ):

                st.session_state.selected_tutor_id = selected_id

                st.session_state.request_data.update({
                    "tutor_id": selected_id,
                    "tutor_name": tutor["name"],
                    "subject": subject,
                    "availability_id": selected_slot["id"],
                    "slot_label": slot_label,
                    "slot": selected_slot
                })

                st.session_state.request_step = 2
                st.rerun()

        # STEP 2

        elif st.session_state.request_step == 2:

            st.subheader("↑  Upload Study Materials")
            st.caption(
                "Share relevant notes, lecture slides, diagrams, or study materials."
            )

            data = st.session_state.request_data

            st.markdown(
                f"""
                <div class="panel">
                    <b>Selected Tutor:</b> {html.escape(str(data.get("tutor_name", "")))}<br>
                    <b>Subject:</b> {html.escape(str(data.get("subject", "")))}<br>
                    <b>Time:</b> {html.escape(str(data.get("slot_label", "")))}
                </div>
                """,
                unsafe_allow_html=True
            )

            uploaded_files = st.file_uploader(
                "Choose files (optional)",
                type=[
                    "pdf", "png", "jpg", "jpeg",
                    "doc", "docx", "ppt", "pptx"
                ],
                accept_multiple_files=True
            )

            notes = st.text_area(
                "Additional Details",
                value=data.get("notes", ""),
                placeholder="Describe the topic or course material you would like help with...",
                max_chars=400,
                height=130,
                key="request_notes"
            )

            if uploaded_files:
                st.markdown("**Selected Materials**")

                for file in uploaded_files:
                    st.write(
                        f"📎 {file.name} · {file.size / 1024:.1f} KB"
                    )

            back, forward = st.columns(2)

            with back:
                if st.button(
                    "← Back to Session Details",
                    use_container_width=True
                ):
                    st.session_state.request_data["notes"] = notes
                    st.session_state.request_step = 1
                    st.rerun()

            with forward:
                if st.button(
                    "Continue to Review →",
                    type="primary",
                    use_container_width=True
                ):
                    st.session_state.request_data["notes"] = notes
                    st.session_state.request_data["uploaded_files"] = uploaded_files or []
                    st.session_state.request_step = 3
                    st.rerun()

        # STEP 3

        elif st.session_state.request_step == 3:

            st.subheader("✓  Review Your Request")
            st.caption("Please check your information before submitting.")

            data = st.session_state.request_data
            slot = data.get("slot", {})

            st.markdown("### Session Summary")

            st.markdown(f"**Tutor:** {data.get('tutor_name', '')}")
            st.markdown(f"**Subject:** {data.get('subject', '')}")
            st.markdown(f"**Date:** {slot.get('date', '')}")
            st.markdown(
                f"**Time:** {slot.get('startTime', '')} – {slot.get('endTime', '')}"
            )
            st.markdown(
                f"**Session Format:** {slot.get('locationType', '')}"
            )
            st.markdown(
                f"**Location:** {slot.get('location', '') or 'Not provided'}"
            )
            st.markdown(
                f"**Additional Details:** {data.get('notes', '') or 'None provided'}"
            )

            files = data.get("uploaded_files", [])

            st.markdown("**Uploaded Materials:**")

            if files:
                for file in files:
                    st.write(f"📎 {file.name}")
            else:
                st.write("No files uploaded.")

            st.warning(
                "Your request will be sent to the selected tutor for review. "
                "The initial status will be Pending."
            )

            back, submit = st.columns(2)

            with back:
                if st.button(
                    "← Back to Upload Materials",
                    use_container_width=True
                ):
                    st.session_state.request_step = 2
                    st.rerun()

            with submit:

                if st.button(
                    "✓ Submit Tutoring Request",
                    type="primary",
                    use_container_width=True
                ):

                    notes = data.get("notes", "").strip()

                    filenames = [file.name for file in files]

                    if filenames:
                        notes += "\nUploaded materials: " + ", ".join(filenames)

                    notes = notes[:500] or None

                    with st.spinner("Submitting your tutoring request..."):

                        success, message, request_id = save_tutoring_request(
                            student_email=user["email"],
                            tutor_id=data["tutor_id"],
                            subject_name=data["subject"],
                            availability_id=data["availability_id"],
                            request_details=notes
                        )

                    if success:

                        try:
                            save_uploaded_materials(request_id, files)
                        except Exception as upload_error:
                            st.warning(
                                "The request was saved, but uploaded files "
                                f"could not all be saved: {upload_error}"
                            )

                        st.session_state.request_success = (
                            f"Your request for {data['subject']} with "
                            f"{data['tutor_name']} has been submitted. "
                            f"Request ID: {request_id}. Status: Pending."
                        )

                        st.toast(
                            "Request sent successfully!",
                            icon="✅"
                        )

                        st.session_state.request_step = 1
                        st.session_state.request_data = {}
                        st.session_state.selected_tutor_id = None
                        st.rerun()

                    else:
                        st.error(f"Unable to submit request: {message}")




def build_my_sessions_pdf(student, sessions, summary_counts, selected_filter, search_term):
    """Create a detailed PDF report for the currently displayed My Sessions results."""
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        rightMargin=12 * mm,
        leftMargin=12 * mm,
        topMargin=14 * mm,
        bottomMargin=16 * mm,
        title="CMED Tutoring Hub - My Sessions",
        author="CMED Tutoring Hub"
    )

    styles = getSampleStyleSheet()
    styles.add(ParagraphStyle(
        name="CMEDTitle",
        parent=styles["Title"],
        fontName="Helvetica-Bold",
        fontSize=19,
        leading=23,
        textColor=colors.HexColor("#76003D"),
        alignment=TA_CENTER,
        spaceAfter=5
    ))
    styles.add(ParagraphStyle(
        name="CMEDSub",
        parent=styles["Normal"],
        fontSize=9,
        leading=13,
        textColor=colors.HexColor("#555555"),
        alignment=TA_CENTER
    ))
    styles.add(ParagraphStyle(
        name="CMEDCell",
        parent=styles["BodyText"],
        fontName="Helvetica",
        fontSize=7.5,
        leading=9
    ))
    styles.add(ParagraphStyle(
        name="CMEDSmall",
        parent=styles["BodyText"],
        fontSize=8,
        leading=11
    ))

    story = [
        Paragraph("CENTRAL MICHIGAN UNIVERSITY", styles["CMEDTitle"]),
        Paragraph("College of Medicine · CMED Tutoring Hub", styles["CMEDSub"]),
        Spacer(1, 4 * mm),
        Paragraph("MY SESSIONS REPORT", styles["Heading1"]),
        Paragraph(
            f"<b>Student:</b> {html.escape(str(student.get('name') or student.get('full_name') or 'Student'))}"
            f"&nbsp;&nbsp;&nbsp; <b>Email:</b> {html.escape(str(student.get('email') or ''))}",
            styles["CMEDSmall"]
        ),
        Paragraph(
            f"<b>Generated:</b> {datetime.now().strftime('%B %d, %Y at %I:%M %p')}"
            f"&nbsp;&nbsp;&nbsp; <b>Filter:</b> {html.escape(selected_filter)}"
            f"&nbsp;&nbsp;&nbsp; <b>Search:</b> {html.escape(search_term or 'None')}",
            styles["CMEDSmall"]
        ),
        Spacer(1, 4 * mm),
        Paragraph("Session Summary", styles["Heading2"])
    ]

    summary_data = [[
        "Total Sessions", "Completed", "Scheduled", "Pending", "Cancelled"
    ], [
        str(summary_counts["total"]),
        str(summary_counts["completed"]),
        str(summary_counts["scheduled"]),
        str(summary_counts["pending"]),
        str(summary_counts["cancelled"])
    ]]
    summary_table = Table(summary_data, colWidths=[45 * mm] * 5)
    summary_table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#76003D")),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("BACKGROUND", (0, 1), (-1, 1), colors.HexColor("#F8EEF3")),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTNAME", (0, 1), (-1, 1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#D8C5CF")),
        ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D8C5CF")),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    story.extend([summary_table, Spacer(1, 5 * mm)])
    story.append(Paragraph("Session Details", styles["Heading2"]))

    headers = [
        "Session / Request ID", "Subject", "Tutor", "Date",
        "Time", "Location", "Status"
    ]
    table_data = [[Paragraph(f"<b>{h}</b>", styles["CMEDCell"]) for h in headers]]

    for item in sessions:
        record_id = item.get("SessionID") or item.get("RequestID")
        id_text = f"S-{record_id}" if item.get("SessionID") else f"R-{record_id}"
        values = [
            id_text,
            item.get("SubjectDisplay", ""),
            item.get("TutorDisplay", ""),
            item.get("DateText", ""),
            item.get("TimeText", ""),
            item.get("LocationDisplay", ""),
            item.get("DisplayStatus", "")
        ]
        table_data.append([
            Paragraph(html.escape(str(value or "—")), styles["CMEDCell"])
            for value in values
        ])

    if len(table_data) == 1:
        story.append(Paragraph("No sessions matched the selected filter.", styles["CMEDSmall"]))
    else:
        detail_table = Table(
            table_data,
            repeatRows=1,
            colWidths=[27 * mm, 36 * mm, 39 * mm, 29 * mm, 34 * mm, 35 * mm, 25 * mm]
        )
        detail_table.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#76003D")),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("ROWBACKGROUNDS", (0, 1), (-1, -1),
             [colors.white, colors.HexColor("#F8F5F7")]),
            ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#D9D2D6")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ]))
        story.append(detail_table)

    story.extend([
        Spacer(1, 5 * mm),
        Paragraph("Additional Request Information", styles["Heading2"])
    ])
    for item in sessions:
        details = item.get("RequestDetails")
        if details:
            record_id = item.get("SessionID") or item.get("RequestID")
            story.append(Paragraph(
                f"<b>{'Session' if item.get('SessionID') else 'Request'} {record_id}:</b> "
                f"{html.escape(str(details))}",
                styles["CMEDSmall"]
            ))

    story.extend([
        Spacer(1, 5 * mm),
        Paragraph(
            "This report contains the session information currently available in the CMED Tutoring Hub database.",
            styles["CMEDSmall"]
        )
    ])

    def add_footer(canvas, document):
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(colors.HexColor("#777777"))
        canvas.drawString(12 * mm, 8 * mm, "CMED Tutoring Hub · My Sessions")
        canvas.drawRightString(landscape(A4)[0] - 12 * mm, 8 * mm, f"Page {document.page}")
        canvas.restoreState()

    doc.build(story, onFirstPage=add_footer, onLaterPages=add_footer)
    buffer.seek(0)
    return buffer.getvalue()


# =========================================================
# STUDENT: MY SESSIONS
# =========================================================

def student_sessions_page(user):

    st.markdown(
        '<div class="eyebrow">STUDENT PORTAL</div>',
        unsafe_allow_html=True
    )
    st.title("My Sessions")
    st.markdown(
        '<div class="subtitle">Track your tutoring requests, scheduled sessions, and completed sessions.</div>',
        unsafe_allow_html=True
    )

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute("""
            SELECT
                ts.SessionID,
                tr.RequestID,
                s.SubjectName,
                t.TutorName,
                ts.StartDateTime,
                ts.EndDateTime,
                a.`Date` AS AvailabilityDate,
                a.StartTime AS AvailabilityStart,
                a.EndTime AS AvailabilityEnd,
                a.LocationType,
                tr.RequestStatus,
                ts.Status AS SessionStatus,
                tr.RequestCreatedAt,
                tr.RequestDetails
            FROM STUDENT st
            JOIN TUTORING_REQUEST tr ON st.StudentID = tr.StudentID
            JOIN SUBJECT s ON tr.SubjectID = s.SubjectID
            JOIN AVAILABILITY a ON tr.AvailabilityID = a.AvailabilityID
            LEFT JOIN TUTORING_SESSION ts ON tr.RequestID = ts.RequestID
            JOIN TUTOR t ON t.TutorID = COALESCE(ts.TutorID, a.TutorID)
            WHERE LOWER(st.Email) = LOWER(%s)
            ORDER BY
                COALESCE(ts.StartDateTime, TIMESTAMP(a.`Date`, a.StartTime)) DESC,
                tr.RequestCreatedAt DESC
        """, (user["email"],))
        rows = cursor.fetchall()

    except Exception as error:
        st.error("Unable to load your sessions from MySQL.")
        st.caption("Please check the database connection and try again.")
        st.code(str(error))
        return

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    sessions = []
    for row in rows:
        raw_status = str(
            row.get("SessionStatus") or row.get("RequestStatus") or "Pending"
        ).strip().lower()

        if raw_status in ("approved", "accepted", "confirmed", "scheduled"):
            display_status = "Scheduled"
        elif raw_status in ("completed", "complete"):
            display_status = "Completed"
        elif raw_status in ("cancelled", "canceled", "rejected"):
            display_status = "Cancelled"
        elif raw_status == "pending":
            display_status = "Pending"
        else:
            display_status = raw_status.title()

        start_value = row.get("StartDateTime") or row.get("AvailabilityDate")
        if isinstance(start_value, datetime):
            date_text = start_value.strftime("%b %d, %Y")
            start_time_text = start_value.strftime("%I:%M %p")
        else:
            date_text = (
                start_value.strftime("%b %d, %Y")
                if hasattr(start_value, "strftime")
                else str(start_value or "Not scheduled")
            )
            start_time = row.get("AvailabilityStart")
            start_time_text = (
                start_time.strftime("%I:%M %p")
                if hasattr(start_time, "strftime")
                else str(start_time or "")
            )

        end_value = row.get("EndDateTime")
        if isinstance(end_value, datetime):
            end_time_text = end_value.strftime("%I:%M %p")
        else:
            end_time = row.get("AvailabilityEnd")
            end_time_text = (
                end_time.strftime("%I:%M %p")
                if hasattr(end_time, "strftime")
                else str(end_time or "")
            )

        sessions.append({
            **row,
            "DisplayStatus": display_status,
            "DateText": date_text,
            "TimeText": (
                f"{start_time_text} – {end_time_text}"
                if start_time_text or end_time_text
                else "Time not listed"
            ),
            "TutorDisplay": row.get("TutorName") or "Tutor not assigned",
            "SubjectDisplay": row.get("SubjectName") or "Subject not listed",
            "LocationDisplay": row.get("LocationType") or "Not specified",
        })

    total_count = len(sessions)
    completed_count = sum(x["DisplayStatus"] == "Completed" for x in sessions)
    scheduled_count = sum(x["DisplayStatus"] == "Scheduled" for x in sessions)
    pending_count = sum(x["DisplayStatus"] == "Pending" for x in sessions)
    cancelled_count = sum(x["DisplayStatus"] == "Cancelled" for x in sessions)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Total Sessions", total_count)
    c2.metric("Completed", completed_count)
    c3.metric("Scheduled", scheduled_count)
    c4.metric("Pending", pending_count)

    with st.container(border=True):
        filter_col, search_col = st.columns([3, 2])
        with filter_col:
            status_filter = st.radio(
                "Filter sessions",
                ["All Sessions", "Completed", "Scheduled", "Pending", "Cancelled"],
                horizontal=True,
                label_visibility="collapsed",
                key="student_sessions_status_filter"
            )
        with search_col:
            search_text = st.text_input(
                "Search sessions",
                placeholder="Search by subject, tutor, or date...",
                label_visibility="collapsed",
                key="student_sessions_search"
            )

        filtered = sessions
        if status_filter != "All Sessions":
            filtered = [
                x for x in filtered if x["DisplayStatus"] == status_filter
            ]

        if search_text.strip():
            term = search_text.strip().lower()
            filtered = [
                x for x in filtered
                if term in " ".join(str(x.get(k) or "") for k in (
                    "SessionID", "RequestID", "SubjectDisplay", "TutorDisplay",
                    "DateText", "LocationDisplay", "DisplayStatus"
                )).lower()
            ]

        st.caption(f"Showing {len(filtered)} of {total_count} session(s)")

        pdf_bytes = build_my_sessions_pdf(
            student=user,
            sessions=filtered,
            summary_counts={
                "total": total_count,
                "completed": completed_count,
                "scheduled": scheduled_count,
                "pending": pending_count,
                "cancelled": cancelled_count,
            },
            selected_filter=status_filter,
            search_term=search_text.strip()
        )
        st.download_button(
            label="📄 Download My Sessions PDF",
            data=pdf_bytes,
            file_name=f"CMED_My_Sessions_{datetime.now().strftime('%Y%m%d')}.pdf",
            mime="application/pdf",
            use_container_width=False,
            key="download_my_sessions_pdf"
        )

        if not filtered:
            st.info("No sessions match your selected filter.")
        else:
            display_rows = []
            for item in filtered:
                record_id = item.get("SessionID") or item.get("RequestID")
                display_rows.append({
                    "Session ID": (
                        f"S-{record_id}" if item.get("SessionID")
                        else f"R-{record_id}"
                    ),
                    "Subject": item["SubjectDisplay"],
                    "Tutor": item["TutorDisplay"],
                    "Session Date": item["DateText"],
                    "Time": item["TimeText"],
                    "Location": item["LocationDisplay"],
                    "Status": item["DisplayStatus"],
                })

            st.dataframe(
                display_rows,
                use_container_width=True,
                hide_index=True
            )

            st.markdown('<div class="panel-divider"></div>', unsafe_allow_html=True)
            st.markdown("**Session Details**")

            for item in filtered:
                record_id = item.get("SessionID") or item.get("RequestID")
                label_id = (
                    f"S-{record_id}" if item.get("SessionID")
                    else f"R-{record_id}"
                )
                with st.expander(
                    f"{label_id} · {item['SubjectDisplay']} · {item['DisplayStatus']}"
                ):
                    left, right = st.columns(2)
                    with left:
                        st.write("**Tutor:**", item["TutorDisplay"])
                        st.write("**Subject:**", item["SubjectDisplay"])
                        st.write("**Date:**", item["DateText"])
                        st.write("**Time:**", item["TimeText"])
                    with right:
                        st.write("**Location:**", item["LocationDisplay"])
                        st.write("**Status:**", item["DisplayStatus"])
                        st.write("**Request ID:**", item.get("RequestID") or "—")
                        st.write(
                            "**Session ID:**",
                            item.get("SessionID") or "Not scheduled yet"
                        )
                    if item.get("RequestDetails"):
                        st.write("**Request Details:**", item["RequestDetails"])


# =========================================================
# STUDENT: FEEDBACK
# =========================================================

def student_feedback_page(user):

    st.markdown(
        '<div class="eyebrow">STUDENT PORTAL</div>',
        unsafe_allow_html=True
    )
    st.title("Feedback")
    st.markdown(
        '<div class="subtitle">Share your experience after a completed tutoring session to help us improve the tutoring program.</div>',
        unsafe_allow_html=True
    )

    conn = None
    cursor = None

    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)

        cursor.execute("""
            SELECT StudentID, StudentName, Email
            FROM STUDENT
            WHERE LOWER(Email) = LOWER(%s)
            LIMIT 1
        """, (user["email"],))
        student = cursor.fetchone()

        if not student:
            st.warning("Your student account could not be found in the database.")
            return

        cursor.execute("""
            SELECT
                ts.SessionID,
                ts.StartDateTime,
                ts.EndDateTime,
                ts.Status AS SessionStatus,
                s.SubjectName,
                t.TutorName,
                f.FeedbackID,
                f.Rating,
                f.Comments,
                f.DateSubmitted
            FROM TUTORING_SESSION ts
            JOIN TUTORING_REQUEST tr ON ts.RequestID = tr.RequestID
            JOIN SUBJECT s ON tr.SubjectID = s.SubjectID
            JOIN TUTOR t ON ts.TutorID = t.TutorID
            LEFT JOIN FEEDBACK f
                ON f.SessionID = ts.SessionID
                AND f.StudentID = tr.StudentID
            WHERE tr.StudentID = %s
              AND LOWER(ts.Status) = 'completed'
            ORDER BY ts.StartDateTime DESC
        """, (student["StudentID"],))
        completed_sessions = cursor.fetchall()

        cursor.execute("""
            SELECT
                f.FeedbackID,
                f.SessionID,
                f.Rating,
                f.Comments,
                f.DateSubmitted,
                s.SubjectName,
                t.TutorName,
                ts.StartDateTime
            FROM FEEDBACK f
            JOIN TUTORING_SESSION ts ON f.SessionID = ts.SessionID
            JOIN TUTORING_REQUEST tr ON ts.RequestID = tr.RequestID
            JOIN SUBJECT s ON tr.SubjectID = s.SubjectID
            JOIN TUTOR t ON ts.TutorID = t.TutorID
            WHERE f.StudentID = %s
            ORDER BY f.DateSubmitted DESC, f.FeedbackID DESC
        """, (student["StudentID"],))
        feedback_history = cursor.fetchall()

    except Exception as error:
        st.error("Unable to load feedback from MySQL.")
        st.caption("Please check the database connection and try again.")
        st.code(str(error))
        return

    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()

    submitted_count = len(feedback_history)
    average_rating = (
        sum(int(item["Rating"]) for item in feedback_history) / submitted_count
        if submitted_count else 0
    )

    summary_left, summary_right = st.columns([2, 1])
    with summary_left:
        st.markdown("### Your Average Rating")
        if submitted_count:
            st.metric("Average Rating", f"{average_rating:.1f} / 5")
            st.caption("★" * round(average_rating) + "☆" * (5 - round(average_rating)))
        else:
            st.metric("Average Rating", "—")
            st.caption("You have not submitted feedback yet.")
    with summary_right:
        st.markdown("### Total Feedback")
        st.metric("Submitted", submitted_count)

    st.divider()

    not_yet_reviewed = [
        item for item in completed_sessions if item.get("FeedbackID") is None
    ]

    form_col, history_col = st.columns([0.9, 1.1], gap="large")

    with form_col:
        st.markdown("## Submit Feedback")

        if not_yet_reviewed:
            session_options = {}
            for item in not_yet_reviewed:
                session_date = item["StartDateTime"]
                date_label = (
                    session_date.strftime("%b %d, %Y")
                    if hasattr(session_date, "strftime")
                    else str(session_date)
                )
                label = (
                    f"S-{item['SessionID']} – {item['SubjectName']} – "
                    f"{item['TutorName']} – {date_label}"
                )
                session_options[label] = item

            with st.form("student_feedback_form", clear_on_submit=True):
                selected_label = st.selectbox(
                    "Select Session *",
                    list(session_options.keys())
                )
                rating = st.select_slider(
                    "Overall Rating *",
                    options=[1, 2, 3, 4, 5],
                    value=5,
                    format_func=lambda value: "★" * value + "☆" * (5 - value)
                )
                comments = st.text_area(
                    "Feedback on the Tutor *",
                    placeholder="Share how the tutor supported your learning.",
                    height=110
                )
                went_well = st.text_area(
                    "What went well?",
                    placeholder="For example: clear explanations, useful examples, interactive session.",
                    height=75
                )
                improvements = st.text_area(
                    "Suggestions for Improvement",
                    placeholder="Share any suggestions for future sessions.",
                    height=75
                )

                submitted = st.form_submit_button(
                    "Submit Feedback",
                    use_container_width=True,
                    type="primary"
                )

            if submitted:
                if not comments.strip():
                    st.error("Please enter feedback on the tutor before submitting.")
                else:
                    selected_session = session_options[selected_label]
                    combined_comments = comments.strip()

                    if went_well.strip():
                        combined_comments += "\n\nWhat went well: " + went_well.strip()
                    if improvements.strip():
                        combined_comments += (
                            "\n\nSuggestions for improvement: "
                            + improvements.strip()
                        )

                    save_conn = None
                    save_cursor = None
                    try:
                        save_conn = get_connection()
                        save_cursor = save_conn.cursor(dictionary=True)

                        # Recheck ownership, completion and duplicate feedback at submit time.
                        save_cursor.execute("""
                            SELECT ts.SessionID
                            FROM TUTORING_SESSION ts
                            JOIN TUTORING_REQUEST tr ON ts.RequestID = tr.RequestID
                            WHERE ts.SessionID = %s
                              AND tr.StudentID = %s
                              AND LOWER(ts.Status) = 'completed'
                        """, (
                            selected_session["SessionID"],
                            student["StudentID"]
                        ))
                        valid_session = save_cursor.fetchone()

                        if not valid_session:
                            st.error("This session is no longer eligible for feedback.")
                        else:
                            save_cursor.execute("""
                                SELECT FeedbackID
                                FROM FEEDBACK
                                WHERE SessionID = %s
                            """, (selected_session["SessionID"],))
                            existing_feedback = save_cursor.fetchone()

                            if existing_feedback:
                                st.warning("Feedback has already been submitted for this session.")
                            else:
                                save_cursor.execute("""
                                    SELECT COALESCE(MAX(FeedbackID), 0) + 1 AS NextID
                                    FROM FEEDBACK
                                """)
                                next_id = save_cursor.fetchone()["NextID"]

                                save_cursor.execute("""
                                    INSERT INTO FEEDBACK
                                        (FeedbackID, SessionID, StudentID, Rating, Comments, DateSubmitted)
                                    VALUES (%s, %s, %s, %s, %s, %s)
                                """, (
                                    next_id,
                                    selected_session["SessionID"],
                                    student["StudentID"],
                                    rating,
                                    combined_comments,
                                    date.today()
                                ))
                                save_conn.commit()
                                st.success("Thank you! Your feedback has been submitted.")
                                st.rerun()

                    except Exception as error:
                        if save_conn:
                            save_conn.rollback()
                        st.error("Feedback could not be saved.")
                        st.code(str(error))
                    finally:
                        if save_cursor:
                            save_cursor.close()
                        if save_conn:
                            save_conn.close()

        else:
            if completed_sessions:
                st.success("You have submitted feedback for all your completed sessions.")
            else:
                st.info("Completed sessions will appear here when feedback is available.")

    with history_col:
        st.markdown("## My Feedback History")

        if feedback_history:
            history_rows = []
            for item in feedback_history:
                session_date = item.get("StartDateTime")
                date_label = (
                    session_date.strftime("%b %d, %Y")
                    if hasattr(session_date, "strftime")
                    else str(session_date or "")
                )
                history_rows.append({
                    "Session": f"S-{item['SessionID']} · {item['SubjectName']}",
                    "Tutor": item["TutorName"],
                    "Date": date_label,
                    "Rating": "★" * int(item["Rating"]) + "☆" * (5 - int(item["Rating"])),
                    "Comments": item.get("Comments") or ""
                })

            st.dataframe(
                history_rows,
                use_container_width=True,
                hide_index=True,
                column_config={
                    "Session": st.column_config.TextColumn("Session", width="medium"),
                    "Tutor": st.column_config.TextColumn("Tutor", width="medium"),
                    "Date": st.column_config.TextColumn("Date", width="small"),
                    "Rating": st.column_config.TextColumn("Rating", width="small"),
                    "Comments": st.column_config.TextColumn("Comments", width="large")
                }
            )
        else:
            st.info("Your submitted feedback will appear here.")

# =========================================================
# TUTOR DASHBOARD
# =========================================================

def tutor_dashboard(user):

    st.markdown(
        '<div class="eyebrow">TUTOR PORTAL</div>',
        unsafe_allow_html=True
    )

    st.title("Tutor Dashboard")
    st.write(f"Welcome back, {user['name']}!")

    a, b, c = st.columns(3)

    a.metric("Session Requests", "—")
    b.metric("Upcoming Sessions", "—")
    c.metric("Completed Sessions", "—")

    st.info("Tutor dashboard features will be connected to your existing backend next.")


# =========================================================
# ADMIN DASHBOARD
# =========================================================

def admin_dashboard(user):

    st.markdown(
        '<div class="eyebrow">ADMIN PORTAL</div>',
        unsafe_allow_html=True
    )

    st.title("Admin Dashboard")
    st.write(f"Welcome back, {user['name']}!")

    a, b, c, d = st.columns(4)

    a.metric("Students", "—")
    b.metric("Tutors", "—")
    c.metric("Requests", "—")
    d.metric("Sessions", "—")

    st.info("Admin reports and management features will be connected next.")


# =========================================================
# PAGE ROUTING
# =========================================================

def show_page(user):

    page = st.session_state.page
    role = user["role"]

    if page == "Dashboard":

        if role == "Student":
            student_dashboard(user)

        elif role == "Tutor":
            tutor_dashboard(user)

        else:
            admin_dashboard(user)

    elif page == "Find a Tutor" and role == "Student":
        find_a_tutor_page(user)

    elif page == "Request Session" and role == "Student":
        request_session_page(user)

    elif page == "My Sessions" and role == "Student":
        student_sessions_page(user)

    elif page == "Feedback" and role == "Student":
        student_feedback_page(user)

    else:
        st.title(page)
        st.info(
            f"{page} is not yet connected in this version of the Streamlit application."
        )


# =========================================================
# DATABASE CONNECTION TEST
# =========================================================

def database_test():

    with st.expander("🗄️ Database Connection Test"):

        if st.button("Test MySQL Connection"):

            try:
                database, version = test_connection()

                st.success("MySQL connection successful!")
                st.write("Database:", database)
                st.write("MySQL Version:", version)

            except Exception as error:
                st.error("MySQL connection failed.")
                st.code(str(error))


# =========================================================
# MAIN APPLICATION
# =========================================================

def main():

    # Restore the account from its signed cookie after refresh.
    restore_user_from_cookie()

    if st.session_state.user is None:

        login_page()
        database_test()

    else:

        user = st.session_state.user

        show_sidebar(user)
        show_header(user)
        show_page(user)


if __name__ == "__main__":
    main()
