
import os
import re
import html
import io
import sys
import inspect
import bcrypt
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

# Load the project-root environment file and prioritize the user's actual
# database module in backend/db.py. Do not accidentally import another db.py.
APP_DIR = Path(__file__).resolve().parent
BACKEND_DIR = APP_DIR / "backend"
load_dotenv(APP_DIR / ".env", override=False)
if BACKEND_DIR.is_dir():
    backend_path = str(BACKEND_DIR.resolve())
    sys.path = [entry for entry in sys.path if str(Path(entry or ".").resolve()) != backend_path]
    sys.path.insert(0, backend_path)

try:
    from db import get_connection, test_connection, authenticate_user
except ModuleNotFoundError as import_error:
    if import_error.name == "db":
        raise ModuleNotFoundError(
            "CMED could not locate backend\\db.py. Confirm that the existing backend folder is beside streamlit_app.py."
        ) from import_error
    raise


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


def rating_star_color(rating):
    """Return the requested star color for a 1–5 rating."""
    try:
        score = int(round(float(rating)))
    except (TypeError, ValueError):
        score = 0
    if score <= 2:
        return "#D62828"  # red for 1–2
    if score == 3:
        return "#F28C28"  # orange for 3
    if score == 4:
        return "#F4D35E"  # light yellow for 4
    return "#FFC629"      # gold for 5


def rating_stars_html(rating, size=18):
    """Render stars with the agreed rating color."""
    try:
        score = max(0, min(5, int(round(float(rating)))))
    except (TypeError, ValueError):
        score = 0
    color = rating_star_color(score)
    stars = "★" * score + "☆" * (5 - score)
    return (
        f'<span style="color:{color};font-size:{size}px;letter-spacing:1px;'
        f'font-weight:700;white-space:nowrap">{stars}</span>'
    )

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

/* Keep data tables readable without wasting vertical space. */
[data-testid="stDataFrame"] [role="gridcell"],
[data-testid="stDataFrame"] [role="columnheader"] {
    padding-top: 5px !important;
    padding-bottom: 5px !important;
}
[data-testid="stTable"] th,
[data-testid="stTable"] td {
    padding: 5px 9px !important;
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
# DATABASE: TIME FORMATTING
# =========================================================

def format_db_time(value):
    """Format MySQL TIME values consistently (mysql-connector may return timedelta)."""
    if value is None or value == "":
        return "Time not set"
    if isinstance(value, datetime):
        return value.strftime("%I:%M %p").lstrip("0")
    if isinstance(value, time):
        return value.strftime("%I:%M %p").lstrip("0")
    if isinstance(value, timedelta):
        total_seconds = int(value.total_seconds()) % 86400
        hours, remainder = divmod(total_seconds, 3600)
        minutes = remainder // 60
        return time(hours, minutes).strftime("%I:%M %p").lstrip("0")
    text_value = str(value).strip()
    for fmt in ("%H:%M:%S", "%H:%M", "%I:%M %p", "%I:%M%p"):
        try:
            parsed = datetime.strptime(text_value, fmt).time()
            return parsed.strftime("%I:%M %p").lstrip("0")
        except ValueError:
            continue
    return text_value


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

                start_text = format_db_time(start)
                end_text = format_db_time(end)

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
                "Student Feedback",
                "Give Feedback"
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

def student_registration_page():
    """Dedicated, colorful student registration screen."""
    st.markdown("""
    <style>
    [data-testid="stSidebar"] {display:none !important;}
    html, body, .stApp, [data-testid="stAppViewContainer"],
    [data-testid="stAppViewContainer"] > .main, [data-testid="stMain"],
    .block-container {
        background:linear-gradient(135deg,#fff8fb 0%,#f7f3f7 48%,#fffaf0 100%) !important;
        color:#29232b !important;
    }
    .block-container {max-width:1250px !important;padding:1.2rem clamp(1rem,4vw,3rem) 3rem !important;margin:0 auto !important;}
    .register-topbar {
        display:flex;align-items:center;justify-content:space-between;gap:20px;
        padding:18px 28px;background:linear-gradient(105deg,#52002b,#76003d 72%,#8c124e);
        border-bottom:5px solid #ffc629;border-radius:16px;color:#fff;
        box-shadow:0 10px 28px rgba(82,0,43,.16);margin-bottom:28px;
    }
    .register-topbar-name {font-size:19px;font-weight:900;letter-spacing:.7px;color:#fff;line-height:1.25;}
    .register-topbar-sub {font-size:13px;color:#ffe8f1;margin-top:5px;}
    .register-topbar-tag {font-size:12px;font-weight:800;letter-spacing:1.5px;color:#ffc629;text-align:right;}
    .register-hero {
        min-height:530px;padding:42px 34px;border-radius:18px 0 0 18px;
        background:linear-gradient(150deg,#52002b 0%,#76003d 65%,#941653 100%);
        border-bottom:7px solid #ffc629;color:#fff;box-sizing:border-box;
        box-shadow:0 12px 30px rgba(82,0,43,.14);
    }
    .register-hero-kicker {color:#ffc629;font-size:11px;font-weight:900;letter-spacing:2px;margin-bottom:24px;}
    .register-hero h1 {color:#fff !important;font-size:clamp(32px,3.2vw,46px) !important;line-height:1.12 !important;font-weight:900 !important;margin:0 0 18px 0 !important;}
    .register-hero p {color:#fff !important;font-size:14px;line-height:1.8;}
    .register-benefits {margin-top:28px;color:#fff;font-size:14px;font-weight:650;line-height:2.7;}
    [data-testid="stVerticalBlockBorderWrapper"] {
        background:#fff !important;border:1px solid #eadde5 !important;
        border-top:5px solid #ffc629 !important;border-radius:16px !important;
        padding:24px 28px !important;box-shadow:0 12px 30px rgba(40,0,25,.09) !important;
    }
    .register-heading {color:#76003d;font-size:27px;font-weight:850;text-align:center;margin:0;}
    .register-copy {color:#756a73;text-align:center;font-size:13px;margin:5px 0 20px;}
    div[data-testid="stForm"] {background:transparent !important;border:0 !important;padding:0 !important;}
    div[data-testid="stForm"] label {color:#352b33 !important;font-weight:650 !important;}
    div[data-testid="stForm"] input {background:#fff !important;color:#29232b !important;border:1px solid #d8cbd3 !important;min-height:46px !important;border-radius:9px !important;}
    div[data-testid="stForm"] input:focus {border-color:#9b3c6c !important;box-shadow:0 0 0 2px rgba(118,0,61,.10) !important;}
    div[data-testid="stForm"] button[kind="primary"] {background:linear-gradient(90deg,#b8324b,#76003d) !important;border:0 !important;color:#fff !important;min-height:49px !important;font-weight:750 !important;border-radius:9px !important;}
    div[data-testid="stForm"] button[kind="primary"]:hover {background:linear-gradient(90deg,#98263e,#52002b) !important;}
    @media(max-width:900px) {
        .register-hero {min-height:unset;border-radius:16px 16px 0 0;padding:28px 24px;}
        [data-testid="stVerticalBlockBorderWrapper"] {padding:22px 18px !important;}
        .register-topbar {padding:16px 18px;}
    }
    </style>
    """, unsafe_allow_html=True)

    st.markdown('''<div class="register-topbar">
      <div><div class="register-topbar-name">CENTRAL MICHIGAN UNIVERSITY</div>
      <div class="register-topbar-sub">College of Medicine · CMED Tutoring Hub</div></div>
      <div class="register-topbar-tag">PEER SUPPORT<br>SHARED SUCCESS</div>
    </div>''', unsafe_allow_html=True)

    left, right = st.columns([0.88, 1.12], gap="small")
    with left:
        st.markdown('''<div class="register-hero">
          <div class="register-hero-kicker">WELCOME TO THE CMED COMMUNITY</div>
          <h1>Learn together.<br>Go further.</h1>
          <p>Create your student account to connect with peer tutors, find support in your coursework and keep your tutoring sessions organized.</p>
          <div class="register-benefits">
            ✦ &nbsp; Find tutors across medical subjects<br>
            ✦ &nbsp; Book sessions that fit your schedule<br>
            ✦ &nbsp; Track your learning progress<br>
            ✦ &nbsp; Share feedback and improve together
          </div>
        </div>''', unsafe_allow_html=True)

    with right:
        with st.container(border=True):
            st.markdown('<div class="register-heading">Create Student Account</div><div class="register-copy">Join the CMED Tutoring Hub and connect with peer tutors.</div>', unsafe_allow_html=True)
            with st.form("student_registration_form", clear_on_submit=True):
                new_name = st.text_input("Full Name :red[*]", placeholder="Enter your full name")
                new_email = st.text_input("CMED Email Address :red[*]", placeholder="name@cmed.edu")
                school_year = st.selectbox("Medical School Year :red[*]", [1, 2], format_func=lambda value: f"Year {value}")
                new_password = st.text_input("Create Password :red[*]", type="password", help="Required. Use at least 8 characters.")
                confirm_password = st.text_input("Confirm Password :red[*]", type="password")
                register_submitted = st.form_submit_button("Create Student Account", type="primary", use_container_width=True)
            if register_submitted:
                clean_name = new_name.strip()
                clean_email = new_email.strip().lower()
                if not clean_name or not clean_email or not new_password or not confirm_password:
                    st.warning("Please complete every field.")
                elif not re.match(r"^[^@\s]+@[^@\s]+\.[^@\s]+$", clean_email):
                    st.warning("Enter a valid email address.")
                elif len(new_password) < 8:
                    st.warning("Your password must contain at least 8 characters.")
                elif new_password != confirm_password:
                    st.warning("The passwords do not match.")
                else:
                    registration_connection = None
                    registration_cursor = None
                    try:
                        registration_connection = get_connection()
                        registration_cursor = registration_connection.cursor(dictionary=True)
                        registration_cursor.execute("""
                            SELECT TABLE_NAME, COLUMN_NAME
                            FROM INFORMATION_SCHEMA.COLUMNS
                            WHERE TABLE_SCHEMA = DATABASE()
                              AND TABLE_NAME IN ('STUDENT', 'TUTOR', 'ADMIN')
                        """)
                        schema_columns = {}
                        for column in registration_cursor.fetchall():
                            schema_columns.setdefault(column["TABLE_NAME"].upper(), set()).add(column["COLUMN_NAME"].lower())
                        student_columns = schema_columns.get("STUDENT", set())
                        required_columns = {"studentid", "studentname", "email", "medicalschoolyear", "accountstatus", "passwordhash"}
                        missing_columns = required_columns - student_columns
                        if missing_columns:
                            raise ValueError("Student registration needs these columns in the STUDENT table: " + ", ".join(sorted(missing_columns)))
                        for table_name in ("STUDENT", "TUTOR", "ADMIN"):
                            if table_name in schema_columns:
                                registration_cursor.execute(f"SELECT Email FROM {table_name} WHERE LOWER(Email) = %s LIMIT 1", (clean_email,))
                                if registration_cursor.fetchone():
                                    raise ValueError("An account with this email address already exists.")
                        # Keep existing student IDs and all related records unchanged.
                        # New registrations receive a five-digit StudentID (10000+).
                        registration_cursor.execute("SELECT COALESCE(MAX(StudentID), 0) AS MaxID FROM STUDENT")
                        current_max_id = int(registration_cursor.fetchone()["MaxID"] or 0)
                        new_student_id = max(10000, current_max_id + 1)
                        password_hash = bcrypt.hashpw(new_password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")
                        registration_cursor.execute("""
                            INSERT INTO STUDENT (StudentID, StudentName, Email, MedicalSchoolYear, AccountStatus, PasswordHash)
                            VALUES (%s, %s, %s, %s, 'Active', %s)
                        """, (new_student_id, clean_name, clean_email, school_year, password_hash))
                        registration_connection.commit()
                        st.session_state.registration_success = True
                        st.session_state.registration_student_id = new_student_id
                        st.session_state.auth_view = "login"
                        st.rerun()
                    except Exception as registration_error:
                        if registration_connection:
                            registration_connection.rollback()
                        st.error(str(registration_error))
                    finally:
                        if registration_cursor:
                            registration_cursor.close()
                        if registration_connection:
                            registration_connection.close()
            st.markdown('</div>', unsafe_allow_html=True)
    if st.button("← Back to Sign In", use_container_width=True):
        st.session_state.auth_view = "login"
        st.rerun()


def login_page():
    """Clean CMED split-screen login with a plain white login area."""

    st.markdown("""
    <style>
    [data-testid="stSidebar"] {display:none !important;}
    html, body, .stApp, [data-testid="stAppViewContainer"],
    [data-testid="stAppViewContainer"] > .main,
    [data-testid="stMain"], .block-container {
        background:#ffffff !important;
        background-image:none !important;
        color:#29232b !important;
    }
    .block-container {
        max-width:1500px !important;
        padding:1rem clamp(1rem,3vw,2.5rem) 2rem !important;
        margin:0 auto !important;
    }
    .cmed-topbar {
        display:flex; align-items:center; gap:15px; min-height:68px;
        padding:10px 30px; background:#fff; border:1px solid #eee7eb;
        border-bottom:3px solid #FFC629; border-radius:12px 12px 0 0;
        box-sizing:border-box; width:100%;
    }
    .cmed-mark {color:#76003D;font-size:31px;line-height:1;font-weight:900;
        font-style:italic;text-shadow:2px 2px 0 #FFC629;}
    .cmed-brand-name {color:#76003D;font-size:12px;line-height:1.15;
        font-weight:900;text-transform:uppercase;}
    .cmed-brand-college {color:#5f535b;font-size:13px;font-weight:700;
        border-left:1px solid #ded4da;padding-left:16px;margin-left:5px;}
    .cmed-left-panel {
        min-height:570px; height:100%; box-sizing:border-box;
        padding:48px 38px; color:#fff; border-radius:0 0 0 15px;
        border-bottom:7px solid #FFC629;
        background:linear-gradient(145deg,#52002B,#76003D);
    }
    .cmed-eyebrow {color:#FFC629;font-size:11px;font-weight:900;
        letter-spacing:2px;margin-bottom:27px;}
    .cmed-left-panel h1 {color:#fff !important;font-size:clamp(34px,3.4vw,51px) !important;
        line-height:1.08 !important;font-weight:900 !important;margin:0 0 20px 0 !important;}
    .cmed-left-panel p {color:#fff !important;font-size:14px;line-height:1.8;}
    .cmed-features {margin-top:28px;line-height:2.8;font-size:14px;font-weight:600;color:#fff;}
    [data-testid="stVerticalBlockBorderWrapper"] {
        width:100% !important; max-width:590px !important; margin:auto !important;
        background:#fff !important; background-image:none !important;
        border:1px solid #e8dfe5 !important; border-bottom:6px solid #FFC629 !important;
        border-radius:18px !important; padding:30px 34px !important;
        box-shadow:0 8px 26px rgba(30,0,20,.08) !important;
    }
    .cmed-login-heading {text-align:center;color:#76003D;font-weight:800;}
    .cmed-login-sub {text-align:center;color:#756a73;font-size:13px;margin-bottom:10px;}
    div[data-testid="stForm"] {background:#fff !important;border:0 !important;padding:0 !important;}
    div[data-testid="stForm"] label {color:#352b33 !important;font-size:15px !important;font-weight:600 !important;}
    div[data-testid="stForm"] input {background:#fff !important;color:#29232b !important;
        border:1px solid #cfc6cd !important;min-height:52px !important;font-size:16px !important;}
    div[data-testid="stForm"] input::placeholder {color:#817984 !important;opacity:1 !important;}
    div[data-testid="stForm"] button[kind="primary"] {background:#76003D !important;
        border:1px solid #76003D !important;color:#fff !important;min-height:52px !important;
        font-size:16px !important;font-weight:700 !important;}
    div[data-testid="stForm"] button[kind="primary"]:hover {background:#52002B !important;}
    @media(max-width:850px) {
        .cmed-left-panel {min-height:330px;padding:30px 24px;border-radius:0;}
        [data-testid="stVerticalBlockBorderWrapper"] {padding:22px 16px !important;}
    }
    </style>
    """, unsafe_allow_html=True)

    st.markdown("""
    <div class="cmed-topbar">
      <div class="cmed-brand-name">CENTRAL MICHIGAN UNIVERSITY</div>
      <div class="cmed-brand-college">College of Medicine</div>
    </div>
    """, unsafe_allow_html=True)

    left, right = st.columns([1, 1], gap="medium")

    with left:
        st.markdown("""
        <div class="cmed-left-panel">
          <div class="cmed-eyebrow">PEER SUPPORT · SHARED SUCCESS</div>
          <h1>CMED<br>Tutoring Hub</h1>
          <p><b>Learn together. Go further.</b></p>
          <p>Connect with CMED peer tutors, build confidence in your coursework, and make every study session count.</p>
          <div class="cmed-features">
            ♧ &nbsp; Connect with peer tutors<br>
            ▦ &nbsp; Schedule tutoring sessions<br>
            ↗ &nbsp; Track academic progress<br>
            ✓ &nbsp; Support medical education
          </div>
        </div>
        """, unsafe_allow_html=True)

    with right:
        with st.container(border=True):
            st.markdown(
                '<div class="cmed-login-heading" style="font-size:22px">College of Medicine</div>'
                '<div class="cmed-login-sub">CMED Tutoring Hub</div>'
                '<div class="cmed-login-heading" style="font-size:26px;margin-top:24px">Welcome Back</div>'
                '<div class="cmed-login-sub">Sign in to access your tutoring hub account.</div>',
                unsafe_allow_html=True
            )

            if st.session_state.pop("registration_success", False):
                created_student_id = st.session_state.pop("registration_student_id", None)
                if created_student_id is not None:
                    st.success(f"Your student account has been created. Your Student ID is {int(created_student_id):05d}. Please save this ID. You can now sign in with your email and password.")
                else:
                    st.success("Your student account has been created. You can now sign in with your email and password.")

            with st.form("login_form", clear_on_submit=False):
                email = st.text_input("Email Address", placeholder="Enter your CMED email")
                password = st.text_input("Password", type="password", placeholder="Enter your password")
                submitted = st.form_submit_button("Sign In", type="primary", use_container_width=True)

            if submitted:
                if not email.strip() or not password:
                    st.warning("Please enter your email and password.")
                else:
                    try:
                        test_connection()
                        auth_parameter_count = len(inspect.signature(authenticate_user).parameters)
                        if auth_parameter_count >= 3:
                            user = authenticate_user("Student", email.strip(), password)
                            if not user:
                                user = authenticate_user("Tutor", email.strip(), password)
                            if not user:
                                user = authenticate_user("Admin", email.strip(), password)
                        else:
                            user = authenticate_user(email.strip(), password)

                        if user and isinstance(user, dict):
                            # The two-argument authenticator may not return a role.
                            # Identify the account type using the existing tables.
                            user_role = user.get("role") or user.get("Role")
                            if user_role not in ("Student", "Tutor", "Admin"):
                                connection = get_connection()
                                try:
                                    cursor = connection.cursor(dictionary=True)
                                    for account_role, table in (
                                        ("Student", "STUDENT"),
                                        ("Tutor", "TUTOR"),
                                        ("Admin", "ADMIN"),
                                    ):
                                        try:
                                            cursor.execute(
                                                f"SELECT 1 FROM {table} WHERE LOWER(Email) = LOWER(%s) LIMIT 1",
                                                (email.strip(),)
                                            )
                                            if cursor.fetchone():
                                                user_role = account_role
                                                break
                                        except Exception:
                                            # A missing optional role table should not
                                            # prevent checking the other account types.
                                            continue
                                finally:
                                    connection.close()
                            if user_role not in ("Student", "Tutor", "Admin"):
                                raise ValueError(
                                    "Credentials were accepted, but the account role could not be identified from STUDENT, TUTOR, or ADMIN."
                                )
                            user["role"] = user_role
                            user.setdefault("email", email.strip())
                            user.setdefault("name", user.get("StudentName") or user.get("TutorName") or user.get("AdminName") or "CMED User")
                        if user:
                            st.session_state.user = user
                            st.session_state.page = "Dashboard"
                            if COOKIE_SECRET:
                                create_login_cookie(user)
                            st.rerun()
                        else:
                            st.error("Invalid email or password. Check that your account is active.")
                    except Exception as error:
                        st.error("Unable to complete login. Check the database connection and try again.")
                        st.code(str(error))

            st.markdown("---")
            st.caption("New to CMED Tutoring Hub?")
            if st.button("Create Student Account", use_container_width=True):
                st.session_state.auth_view = "register"
                st.rerun()

            if not COOKIE_SECRET:
                st.caption("Persistent login is not configured. Add COOKIE_SECRET to the .env file beside streamlit_app.py.")
            st.caption("Need help accessing your account? Contact the project administrator.")

    st.markdown('<div style="height:28px;background:#fff;border-bottom:4px solid #FFC629;border-radius:0 0 12px 12px"></div>', unsafe_allow_html=True)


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

    # Load live dashboard information for the signed-in student.
    dashboard_conn = None
    dashboard_cursor = None
    upcoming_sessions = []
    pending_count = 0
    completed_count = 0

    try:
        dashboard_conn = get_connection()
        dashboard_cursor = dashboard_conn.cursor(dictionary=True)

        dashboard_cursor.execute("""
            SELECT COUNT(*) AS Total
            FROM TUTORING_REQUEST
            WHERE StudentID = (
                SELECT StudentID
                FROM STUDENT
                WHERE LOWER(Email) = LOWER(%s)
                LIMIT 1
            )
            AND LOWER(RequestStatus) = 'pending'
        """, (user["email"],))
        pending_row = dashboard_cursor.fetchone() or {}
        pending_count = int(pending_row.get("Total") or 0)

        dashboard_cursor.execute("""
            SELECT COUNT(*) AS Total
            FROM TUTORING_SESSION ts
            JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
            JOIN STUDENT st ON st.StudentID = tr.StudentID
            WHERE LOWER(st.Email) = LOWER(%s)
              AND LOWER(ts.Status) = 'completed'
        """, (user["email"],))
        completed_row = dashboard_cursor.fetchone() or {}
        completed_count = int(completed_row.get("Total") or 0)

        dashboard_cursor.execute("""
            SELECT
                ts.SessionID,
                ts.StartDateTime,
                ts.EndDateTime,
                ts.Status AS SessionStatus,
                sub.SubjectName,
                t.TutorName,
                a.LocationType
            FROM TUTORING_SESSION ts
            JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
            JOIN STUDENT st ON st.StudentID = tr.StudentID
            JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
            JOIN TUTOR t ON t.TutorID = ts.TutorID
            LEFT JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
            WHERE LOWER(st.Email) = LOWER(%s)
              AND LOWER(ts.Status) IN ('scheduled', 'approved', 'accepted', 'confirmed')
              AND ts.StartDateTime >= NOW()
            ORDER BY ts.StartDateTime ASC
        """, (user["email"],))
        upcoming_sessions = dashboard_cursor.fetchall() or []

    except Exception as error:
        st.error("Unable to load your dashboard information from MySQL.")
        st.caption("Please check your database connection and table structure.")
        st.code(str(error))
        return
    finally:
        if dashboard_cursor:
            dashboard_cursor.close()
        if dashboard_conn:
            dashboard_conn.close()

    c1, c2, c3 = st.columns(3)
    c1.metric("Upcoming Sessions", len(upcoming_sessions))
    c2.metric("Pending Requests", pending_count)
    c3.metric("Completed Sessions", completed_count)

    left, right = st.columns(2)

    with left:
        with st.container(border=True):
            st.subheader("Upcoming Sessions")
            if upcoming_sessions:
                for session in upcoming_sessions:
                    start_value = session.get("StartDateTime")
                    date_label = (
                        start_value.strftime("%b %d, %Y")
                        if hasattr(start_value, "strftime")
                        else str(start_value or "Date not set")
                    )
                    time_label = (
                        start_value.strftime("%I:%M %p")
                        if hasattr(start_value, "strftime")
                        else ""
                    )
                    st.markdown(
                        f"**{html.escape(str(session.get('SubjectName') or 'Tutoring Session'))}**"
                    )
                    st.write(f"📅 {date_label} · {time_label}")
                    st.write(f"**Tutor:** {html.escape(str(session.get('TutorName') or 'To be assigned'))}")
                    st.write(f"**Status:** {html.escape(str(session.get('SessionStatus') or 'Scheduled').title())}")
                    if session.get("LocationType"):
                        st.caption(f"Location: {html.escape(str(session['LocationType']))}")
                    st.divider()
            else:
                st.info("You do not have any upcoming scheduled sessions right now.")
                st.caption("Approved future sessions will appear here automatically.")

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
            start_time_text = format_db_time(start_time) if start_time is not None else ""

        end_value = row.get("EndDateTime")
        if isinstance(end_value, datetime):
            end_time_text = end_value.strftime("%I:%M %p")
        else:
            end_time = row.get("AvailabilityEnd")
            end_time_text = format_db_time(end_time) if end_time is not None else ""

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
                ts.TutorID,
                ts.Status AS SessionStatus,
                s.SubjectName,
                t.TutorName,
                f.SessionID AS FeedbackID,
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
                f.SessionID AS FeedbackID,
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
            ORDER BY f.DateSubmitted DESC, f.SessionID DESC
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
            st.markdown(
                f'<div style="display:flex;align-items:center;gap:10px;margin:8px 0 12px 0">'
                f'<span style="font-size:24px;font-weight:650;color:#352b33">{average_rating:.1f} / 5.0</span>'
                f'{rating_stars_html(average_rating, 21)}</div>',
                unsafe_allow_html=True
            )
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

                    if len(combined_comments) > 500:
                        st.error("Please keep your combined feedback within 500 characters.")
                        st.stop()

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
                                SELECT SessionID
                                FROM FEEDBACK
                                WHERE SessionID = %s
                            """, (selected_session["SessionID"],))
                            existing_feedback = save_cursor.fetchone()

                            if existing_feedback:
                                st.warning("Feedback has already been submitted for this session.")
                            else:
                                save_cursor.execute("""
                                    SELECT COALESCE(MAX(FeedbackID), 0) + 1 AS NextFeedbackID
                                    FROM FEEDBACK
                                """)
                                next_feedback_id = save_cursor.fetchone()["NextFeedbackID"]

                                save_cursor.execute("""
                                    INSERT INTO FEEDBACK
                                        (FeedbackID, SessionID, StudentID, Rating, Comments, DateSubmitted)
                                    VALUES (%s, %s, %s, %s, %s, %s)
                                """, (
                                    next_feedback_id,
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
                    "Rating": f"{int(item['Rating'])}.0 / 5.0",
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
                    "Rating": st.column_config.TextColumn("Rating (out of 5)", width="medium"),
                    "Comments": st.column_config.TextColumn("Comments", width="large")
                }
            )
            for item in feedback_history:
                st.markdown(
                    f'<div style="display:flex;align-items:center;gap:9px;margin:2px 0 6px 0;">'
                    f'<span style="font-size:12px;color:#554b53">S-{item["SessionID"]} · {html.escape(str(item["SubjectName"]))} · {int(item["Rating"])}/5</span>'
                    f'{rating_stars_html(item["Rating"], 16)}</div>',
                    unsafe_allow_html=True
                )
        else:
            st.info("Your submitted feedback will appear here.")



# =========================================================
# SHARED PAGE HEADING
# =========================================================

def page_heading(portal, title, subtitle):
    st.markdown(
        f'<div class="eyebrow">{html.escape(str(portal)).upper()} PORTAL</div>',
        unsafe_allow_html=True
    )
    st.title(title)
    st.markdown(
        f'<div class="subtitle">{html.escape(str(subtitle))}</div>',
        unsafe_allow_html=True
    )


# =========================================================
# TUTOR DASHBOARD
# =========================================================

def tutor_dashboard(user):
    tutor_id = user.get("id")
    page_heading(
        "Tutor",
        "Tutor Dashboard",
        "Manage your availability, student requests, tutoring sessions and feedback."
    )

    try:
        request_rows = tutor_db_rows("""
            SELECT tr.RequestStatus
            FROM TUTORING_REQUEST tr
            JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
            WHERE a.TutorID = %s
        """, (tutor_id,))

        session_rows = tutor_db_rows("""
            SELECT Status
            FROM TUTORING_SESSION
            WHERE TutorID = %s
        """, (tutor_id,))

        feedback_rows = tutor_db_rows("""
            SELECT f.Rating
            FROM FEEDBACK f
            JOIN TUTORING_SESSION ts ON ts.SessionID = f.SessionID
            WHERE ts.TutorID = %s
        """, (tutor_id,))

        pending_count = sum(
            1 for row in request_rows
            if str(row.get("RequestStatus", "")).lower() == "pending"
        )
        upcoming_count = sum(
            1 for row in session_rows
            if str(row.get("Status", "")).lower() == "scheduled"
        )
        completed_count = sum(
            1 for row in session_rows
            if str(row.get("Status", "")).lower() == "completed"
        )
        ratings = [int(row["Rating"]) for row in feedback_rows if row.get("Rating") is not None]
        average_rating = round(sum(ratings) / len(ratings), 1) if ratings else 0

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Pending Requests", pending_count)
        c2.metric("Upcoming Sessions", upcoming_count)
        c3.metric("Completed Sessions", completed_count)
        c4.metric("Average Rating", f"{average_rating:.1f} / 5.0" if ratings else "—")
        if ratings:
            c4.markdown(rating_stars_html(average_rating, 17), unsafe_allow_html=True)

    except Exception as error:
        st.warning("Your dashboard summary could not be loaded from MySQL.")
        st.caption("You can still open the Tutor Workspace sections from the sidebar.")
        with st.expander("Database details"):
            st.code(str(error))

    st.markdown("### Tutor Workspace")
    st.caption("Choose a section to manage your tutoring activity.")

    cards = [
        ("My Availability", "Add and manage your available tutoring times.", "availability"),
        ("Session Requests", "Review student requests and respond to them.", "inbox"),
        ("My Sessions", "View upcoming and completed tutoring sessions.", "calendar-days"),
        ("Student Feedback", "Read student ratings and comments.", "star"),
        ("Give Feedback", "Provide feedback about student participation.", "message-square")
    ]

    for start in range(0, len(cards), 2):
        cols = st.columns(2)
        for col, item in zip(cols, cards[start:start + 2]):
            title, description, _ = item
            with col:
                with st.container(border=True):
                    st.markdown(f"**{title}**")
                    st.caption(description)
                    if st.button(
                        f"Open {title}",
                        key=f"tutor_dashboard_open_{title}",
                        use_container_width=True,
                        type="primary"
                    ):
                        st.session_state.page = title
                        st.rerun()


# =========================================================
# TUTOR WORKSPACE PAGES
# These pages use the existing CMED tables only.
# =========================================================

def tutor_db_rows(query, params=()):
    """Run a read-only query and return dictionary rows."""
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(query, params)
        return cursor.fetchall()
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def tutor_db_write(query, params=()):
    """Run one database write and commit it."""
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor()
        cursor.execute(query, params)
        conn.commit()
        return cursor.lastrowid
    except Exception:
        if conn:
            conn.rollback()
        raise
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def ensure_tutor_feedback_table():
    """Create TUTOR_FEEDBACK only if missing, matching the established project schema."""
    tutor_db_write("""
        CREATE TABLE IF NOT EXISTS TUTOR_FEEDBACK (
            SessionID INT NOT NULL PRIMARY KEY,
            TutorID INT NOT NULL,
            Participation TINYINT NOT NULL,
            Preparation TINYINT NOT NULL,
            Engagement TINYINT NOT NULL,
            Comments VARCHAR(1000),
            DateSubmitted DATE NOT NULL,
            CONSTRAINT fk_tutor_feedback_session
                FOREIGN KEY (SessionID) REFERENCES TUTORING_SESSION(SessionID),
            CONSTRAINT fk_tutor_feedback_tutor
                FOREIGN KEY (TutorID) REFERENCES TUTOR(TutorID)
        ) ENGINE=InnoDB
    """)


def tutor_format_date(value):
    return value.strftime("%b %d, %Y") if hasattr(value, "strftime") else str(value or "—")


def tutor_format_time(value):
    return format_db_time(value)


def tutor_load_sessions(tutor_id):
    return tutor_db_rows("""
        SELECT
            ts.SessionID,
            ts.RequestID,
            ts.StartDateTime,
            ts.EndDateTime,
            ts.Status AS SessionStatus,
            tr.RequestStatus,
            tr.RequestDetails,
            st.StudentID,
            st.StudentName,
            st.Email AS StudentEmail,
            sub.SubjectName,
            a.LocationType,
            a.`Date` AS AvailabilityDate,
            a.StartTime AS AvailabilityStart,
            a.EndTime AS AvailabilityEnd
        FROM TUTORING_SESSION ts
        JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
        JOIN STUDENT st ON st.StudentID = tr.StudentID
        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
        JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
        WHERE ts.TutorID = %s
        ORDER BY ts.StartDateTime DESC
    """, (tutor_id,))


def tutor_load_requests(tutor_id):
    return tutor_db_rows("""
        SELECT
            tr.RequestID,
            tr.RequestCreatedAt,
            tr.RequestDetails,
            tr.RequestStatus,
            st.StudentID,
            st.StudentName,
            st.Email AS StudentEmail,
            sub.SubjectName,
            a.AvailabilityID,
            a.`Date` AS SessionDate,
            a.StartTime,
            a.EndTime,
            a.LocationType
        FROM TUTORING_REQUEST tr
        JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
        JOIN STUDENT st ON st.StudentID = tr.StudentID
        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
        WHERE a.TutorID = %s
        ORDER BY
            CASE WHEN tr.RequestStatus = 'Pending' THEN 0 ELSE 1 END,
            a.`Date`, a.StartTime
    """, (tutor_id,))


def tutor_my_availability(user):
    tutor_id = user["id"]
    page_heading("Tutor", "My Availability",
                 "Set your available tutoring times, choose your session format, and manage your weekly schedule.")

    try:
        availability = tutor_db_rows("""
            SELECT AvailabilityID, `Date`, StartTime, EndTime, IsAvailable, LocationType
            FROM AVAILABILITY
            WHERE TutorID = %s
            ORDER BY `Date`, StartTime
        """, (tutor_id,))
    except Exception as error:
        st.error("Could not load your availability from the database.")
        st.code(str(error))
        return

    total = len(availability)
    active = sum(1 for row in availability if bool(row.get("IsAvailable")))
    online = sum(1 for row in availability if row.get("LocationType") == "Online" and bool(row.get("IsAvailable")))
    in_person = sum(1 for row in availability if row.get("LocationType") == "In-person" and bool(row.get("IsAvailable")))

    a, b, c, d = st.columns(4)
    a.metric("Total Slots", total)
    b.metric("Available Slots", active)
    c.metric("Online Slots", online)
    d.metric("In-person Slots", in_person)

    st.markdown('<div class="section-title">Weekly availability</div>', unsafe_allow_html=True)
    week_start = st.date_input("Week starting", value=date.today(), key="tutor_availability_week")
    week_start = week_start - timedelta(days=week_start.weekday())
    week_end = week_start + timedelta(days=6)
    week_rows = [r for r in availability if week_start <= r["Date"] <= week_end]

    if week_rows:
        calendar_rows = []
        for row in week_rows:
            calendar_rows.append({
                "Day": row["Date"].strftime("%a, %b %d"),
                "Time": f"{tutor_format_time(row['StartTime'])} – {tutor_format_time(row['EndTime'])}",
                "Session Format": row.get("LocationType") or "Not specified",
                "Status": "Available" if bool(row.get("IsAvailable")) else "Booked"
            })
        st.dataframe(calendar_rows, use_container_width=True, hide_index=True)
    else:
        st.info("No availability has been added for this week yet.")

    st.markdown('<div class="section-title">Add availability</div>', unsafe_allow_html=True)
    with st.form("tutor_add_availability_form", clear_on_submit=True):
        c1, c2 = st.columns(2)
        with c1:
            slot_date = st.date_input("Date", min_value=date.today(), key="new_availability_date")
            start_time = st.time_input("Start time", value=time(9, 0), key="new_availability_start")
        with c2:
            end_time = st.time_input("End time", value=time(10, 0), key="new_availability_end")
            location_type = st.selectbox("Session format", ["In-person", "Online", "Hybrid"], key="new_availability_mode")
        add_slot = st.form_submit_button("＋ Add Availability", type="primary", use_container_width=True)

    if add_slot:
        if end_time <= start_time:
            st.error("End time must be later than start time.")
        else:
            try:
                overlap = tutor_db_rows("""
                    SELECT AvailabilityID
                    FROM AVAILABILITY
                    WHERE TutorID = %s AND `Date` = %s
                      AND StartTime < %s AND EndTime > %s
                    LIMIT 1
                """, (tutor_id, slot_date, end_time, start_time))
                if overlap:
                    st.warning("This time overlaps with an existing availability slot.")
                else:
                    next_id_rows = tutor_db_rows("SELECT COALESCE(MAX(AvailabilityID), 0) + 1 AS NextID FROM AVAILABILITY")
                    next_id = next_id_rows[0]["NextID"]
                    tutor_db_write("""
                        INSERT INTO AVAILABILITY
                        (AvailabilityID, TutorID, `Date`, StartTime, EndTime, IsAvailable, LocationType)
                        VALUES (%s, %s, %s, %s, %s, TRUE, %s)
                    """, (next_id, tutor_id, slot_date, start_time, end_time, location_type))
                    st.success("Availability added.")
                    st.rerun()
            except Exception as error:
                st.error("Availability could not be saved.")
                st.code(str(error))

    st.markdown('<div class="section-title">My availability slots</div>', unsafe_allow_html=True)
    if not availability:
        st.info("Your saved availability slots will appear here.")
    else:
        for row in availability:
            left, middle, right = st.columns([5, 2, 1])
            left.markdown(
                f"**{tutor_format_date(row['Date'])}**  ·  "
                f"{tutor_format_time(row['StartTime'])} – {tutor_format_time(row['EndTime'])}  "
                f"·  {row.get('LocationType', '—')}"
            )
            middle.write("Available" if bool(row.get("IsAvailable")) else "Booked")
            if right.button("Delete", key=f"delete_availability_{row['AvailabilityID']}"):
                try:
                    linked = tutor_db_rows(
                        "SELECT RequestID FROM TUTORING_REQUEST WHERE AvailabilityID = %s LIMIT 1",
                        (row["AvailabilityID"],)
                    )
                    if linked:
                        st.warning("This slot is linked to a tutoring request and cannot be deleted.")
                    else:
                        tutor_db_write(
                            "DELETE FROM AVAILABILITY WHERE AvailabilityID = %s AND TutorID = %s",
                            (row["AvailabilityID"], tutor_id)
                        )
                        st.success("Availability slot deleted.")
                        st.rerun()
                except Exception as error:
                    st.error("Could not delete this slot.")
                    st.code(str(error))


def tutor_session_requests(user):
    tutor_id = user["id"]
    page_heading("Tutor", "Session Requests",
                 "Review student tutoring requests and accept or decline each request.")

    try:
        rows = tutor_load_requests(tutor_id)
    except Exception as error:
        st.error("Could not load session requests.")
        st.code(str(error))
        return

    pending = [r for r in rows if str(r.get("RequestStatus", "")).lower() == "pending"]
    accepted = [r for r in rows if str(r.get("RequestStatus", "")).lower() in ("accepted", "approved", "completed")]
    declined = [r for r in rows if str(r.get("RequestStatus", "")).lower() in ("declined", "rejected", "cancelled")]

    m1, m2, m3 = st.columns(3)
    m1.metric("Pending Requests", len(pending))
    m2.metric("Accepted", len(accepted))
    m3.metric("Declined", len(declined))

    tabs = st.tabs([f"Pending ({len(pending)})", f"Accepted ({len(accepted)})", f"Declined ({len(declined)})"])
    for tab, items, show_actions in zip(tabs, [pending, accepted, declined], [True, False, False]):
        with tab:
            if not items:
                st.info("There are no requests in this category.")
                continue
            for item in items:
                with st.container(border=True):
                    top1, top2 = st.columns([4, 1])
                    top1.markdown(f"### {html.escape(str(item.get('StudentName', 'Student')))}")
                    top1.caption(f"{item.get('SubjectName', 'Subject')} · Request #{item['RequestID']}")
                    top2.caption(str(item.get("RequestStatus", "")))
                    d1, d2, d3 = st.columns(3)
                    d1.markdown("**Date**")
                    d1.write(tutor_format_date(item.get('SessionDate')))
                    d2.markdown("**Time**")
                    d2.write(f"{tutor_format_time(item.get('StartTime'))} – {tutor_format_time(item.get('EndTime'))}")
                    d3.markdown("**Format**")
                    d3.write(item.get('LocationType') or 'Not specified')
                    if item.get("RequestDetails"):
                        st.info(f"Student message: {item['RequestDetails']}")
                    if show_actions:
                        accept_col, decline_col = st.columns(2)
                        with accept_col:
                            if st.button("✓ Accept Request", type="primary", use_container_width=True, key=f"accept_request_{item['RequestID']}"):
                                try:
                                    # Create the session and update the request in one transaction.
                                    conn = get_connection()
                                    cur = conn.cursor()
                                    cur.execute("SELECT SessionID FROM TUTORING_SESSION WHERE RequestID = %s", (item["RequestID"],))
                                    existing = cur.fetchone()
                                    if existing:
                                        cur.execute("UPDATE TUTORING_REQUEST SET RequestStatus = 'Accepted' WHERE RequestID = %s", (item["RequestID"],))
                                    else:
                                        cur.execute("SELECT COALESCE(MAX(SessionID), 0) + 1 FROM TUTORING_SESSION")
                                        new_session_id = cur.fetchone()[0]
                                        cur.execute("""
                                            INSERT INTO TUTORING_SESSION
                                            (SessionID, RequestID, TutorID, StartDateTime, EndDateTime, Status)
                                            VALUES (%s, %s, %s, TIMESTAMP(%s, %s), TIMESTAMP(%s, %s), 'Scheduled')
                                        """, (new_session_id, item["RequestID"], tutor_id,
                                              item["SessionDate"], item["StartTime"],
                                              item["SessionDate"], item["EndTime"]))
                                        cur.execute("UPDATE TUTORING_REQUEST SET RequestStatus = 'Accepted' WHERE RequestID = %s", (item["RequestID"],))
                                        cur.execute("UPDATE AVAILABILITY SET IsAvailable = FALSE WHERE AvailabilityID = %s", (item["AvailabilityID"],))
                                    conn.commit()
                                    cur.close()
                                    conn.close()
                                    st.success("Request accepted and session scheduled.")
                                    st.rerun()
                                except Exception as error:
                                    try:
                                        conn.rollback()
                                        conn.close()
                                    except Exception:
                                        pass
                                    st.error("Could not accept this request.")
                                    st.code(str(error))
                        with decline_col:
                            if st.button("✕ Decline Request", use_container_width=True, key=f"decline_request_{item['RequestID']}"):
                                try:
                                    tutor_db_write(
                                        "UPDATE TUTORING_REQUEST SET RequestStatus = 'Declined' WHERE RequestID = %s",
                                        (item["RequestID"],)
                                    )
                                    st.success("Request declined.")
                                    st.rerun()
                                except Exception as error:
                                    st.error("Could not decline this request.")
                                    st.code(str(error))


def tutor_my_sessions(user):
    tutor_id = user["id"]
    page_heading("Tutor", "My Sessions",
                 "View your upcoming, completed, and cancelled tutoring sessions.")

    try:
        rows = tutor_load_sessions(tutor_id)
    except Exception as error:
        st.error("Could not load your tutoring sessions.")
        st.code(str(error))
        return

    upcoming = [r for r in rows if str(r.get("SessionStatus", "")).lower() == "scheduled"]
    completed = [r for r in rows if str(r.get("SessionStatus", "")).lower() == "completed"]
    cancelled = [r for r in rows if str(r.get("SessionStatus", "")).lower() == "cancelled"]

    a, b, c = st.columns(3)
    a.metric("Upcoming", len(upcoming))
    b.metric("Completed", len(completed))
    c.metric("Cancelled", len(cancelled))

    tab1, tab2, tab3 = st.tabs([f"Upcoming ({len(upcoming)})", f"Completed ({len(completed)})", f"Cancelled ({len(cancelled)})"])
    for tab, items in zip([tab1, tab2, tab3], [upcoming, completed, cancelled]):
        with tab:
            if not items:
                st.info("No sessions in this category.")
                continue
            for item in items:
                with st.container(border=True):
                    c1, c2, c3, c4 = st.columns([2, 2, 2, 1])
                    c1.markdown(f"**{html.escape(str(item.get('StudentName', 'Student')))}**")
                    c1.caption(item.get("SubjectName", "Subject"))
                    c2.write(tutor_format_date(item.get("StartDateTime")))
                    c2.caption(f"{tutor_format_time(item.get('StartDateTime'))} – {tutor_format_time(item.get('EndDateTime'))}")
                    c3.write(item.get("LocationType") or "Format not listed")
                    c3.caption(f"Session #{item['SessionID']}")
                    c4.write(str(item.get("SessionStatus", "")))
                    if item.get("SessionStatus") == "Scheduled":
                        if st.button("Mark Completed", key=f"complete_session_{item['SessionID']}", type="primary"):
                            try:
                                tutor_db_write(
                                    "UPDATE TUTORING_SESSION SET Status = 'Completed' WHERE SessionID = %s AND TutorID = %s",
                                    (item["SessionID"], tutor_id)
                                )
                                st.success("Session marked as completed.")
                                st.rerun()
                            except Exception as error:
                                st.error("Could not update the session.")
                                st.code(str(error))


def tutor_student_feedback(user):
    tutor_id = user["id"]
    page_heading("Tutor", "Student Feedback",
                 "Review ratings and comments students have submitted after your tutoring sessions.")
    try:
        rows = tutor_db_rows("""
            SELECT
                f.SessionID AS FeedbackID,
                f.SessionID,
                f.Rating,
                f.Comments,
                f.DateSubmitted,
                st.StudentName,
                sub.SubjectName,
                ts.StartDateTime
            FROM FEEDBACK f
            JOIN TUTORING_SESSION ts ON ts.SessionID = f.SessionID
            JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
            JOIN STUDENT st ON st.StudentID = f.StudentID
            JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
            WHERE ts.TutorID = %s
            ORDER BY f.DateSubmitted DESC, f.SessionID DESC
        """, (tutor_id,))
    except Exception as error:
        st.error("Could not load student feedback.")
        st.code(str(error))
        return

    count = len(rows)
    average = round(sum(int(r["Rating"]) for r in rows) / count, 1) if count else 0
    a, b = st.columns(2)
    if count:
        a.markdown(
            f'<div style="font-size:13px;color:#554b53;margin-bottom:4px">Average Rating</div>'
            f'<div style="display:flex;align-items:center;gap:9px">'
            f'<span style="font-size:22px;font-weight:650;color:#352b33">{average:.1f} / 5.0</span>'
            f'{rating_stars_html(average, 20)}</div>',
            unsafe_allow_html=True
        )
    else:
        a.metric("Average Rating", "—")
    b.metric("Total Reviews", count)

    search = st.text_input("Search by student or subject", placeholder="Type a student or subject name...")
    filtered = [r for r in rows if not search or search.lower() in (str(r.get("StudentName", "")) + " " + str(r.get("SubjectName", "")) + " " + str(r.get("Comments", ""))).lower()]
    if not filtered:
        st.info("Student feedback will appear here after students submit their reviews.")
        return

    display = []
    for r in filtered:
        display.append({
            "Student": r.get("StudentName"),
            "Subject": r.get("SubjectName"),
            "Rating": f"{int(r.get('Rating', 0))}.0 / 5.0",
            "Comments": r.get("Comments") or "No written comment",
            "Session Date": tutor_format_date(r.get("StartDateTime")),
            "Submitted": tutor_format_date(r.get("DateSubmitted")),
            "Session ID": f"S-{r.get('SessionID')}"
        })
    st.dataframe(display, use_container_width=True, hide_index=True, column_config={
        "Rating": st.column_config.TextColumn("Rating (out of 5)", width="medium"),
        "Session Date": st.column_config.TextColumn("Session Date", width="small"),
        "Submitted": st.column_config.TextColumn("Submitted Date", width="small")
    })
    for r in filtered:
        st.markdown(
            f'<div style="display:flex;align-items:center;gap:9px;margin:2px 0 6px 0;">'
            f'<span style="font-size:12px;color:#554b53">{html.escape(str(r.get("StudentName", "Student")))} · {html.escape(str(r.get("SubjectName", "Subject")))} · {int(r.get("Rating", 0))}/5</span>'
            f'{rating_stars_html(r.get("Rating", 0), 16)}</div>',
            unsafe_allow_html=True
        )


def tutor_give_feedback(user):
    tutor_id = user["id"]
    page_heading("Tutor", "Give Feedback",
                 "Share feedback about a student's participation after a completed tutoring session.")

    try:
        ensure_tutor_feedback_table()
        completed = tutor_db_rows("""
            SELECT
                ts.SessionID, ts.StartDateTime, ts.EndDateTime,
                st.StudentID, st.StudentName, sub.SubjectName,
                a.LocationType,
                tf.SessionID AS TutorFeedbackID
            FROM TUTORING_SESSION ts
            JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
            JOIN STUDENT st ON st.StudentID = tr.StudentID
            JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
            JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
            LEFT JOIN TUTOR_FEEDBACK tf ON tf.SessionID = ts.SessionID
            WHERE ts.TutorID = %s AND LOWER(ts.Status) = 'completed'
            ORDER BY ts.StartDateTime DESC
        """, (tutor_id,))
    except Exception as error:
        st.error("Could not load tutor feedback or prepare its database table.")
        st.code(str(error))
        st.caption("If your database account cannot create tables, ask your database administrator to run the TUTOR_FEEDBACK table creation SQL.")
        return

    eligible = [row for row in completed if row.get("TutorFeedbackID") is None]
    if not eligible:
        if completed:
            st.success("You have already submitted feedback for all your completed sessions.")
        else:
            st.info("Completed sessions will appear here when you are ready to provide student feedback.")
        return

    options = {
        f"{tutor_format_date(r['StartDateTime'])} · {tutor_format_time(r['StartDateTime'])} · {r['SubjectName']} · {r['StudentName']}": r
        for r in eligible
    }
    chosen_label = st.selectbox("Select a completed session", list(options.keys()))
    chosen = options[chosen_label]

    with st.container(border=True):
        st.markdown("### Session Details")
        c1, c2, c3 = st.columns(3)
        c1.markdown("**Student**")
        c1.write(chosen["StudentName"])
        c2.markdown("**Subject**")
        c2.write(chosen["SubjectName"])
        c3.markdown("**Session**")
        c3.write(tutor_format_date(chosen["StartDateTime"]))

    with st.container(border=True):
        st.markdown("### Provide Feedback")
        with st.form(f"tutor_feedback_form_{chosen['SessionID']}"):
            score_col1, score_col2, score_col3 = st.columns(3)
            with score_col1:
                participation = st.slider(
                    "Student Participation", 1, 5, 5,
                    key=f"tutor_participation_{chosen['SessionID']}"
                )
            with score_col2:
                preparation = st.slider(
                    "Student Preparation", 1, 5, 5,
                    key=f"tutor_preparation_{chosen['SessionID']}"
                )
            with score_col3:
                engagement = st.slider(
                    "Student Engagement", 1, 5, 5,
                    key=f"tutor_engagement_{chosen['SessionID']}"
                )
            comments = st.text_area(
                "Feedback Comments", max_chars=1000,
                key=f"tutor_comments_{chosen['SessionID']}",
                placeholder="Comment on preparation, participation, understanding, progress, and areas for improvement."
            )
            submitted = st.form_submit_button(
                "Submit Feedback", type="primary", use_container_width=True
            )

        if submitted:
            try:
                tutor_db_write("""
                    INSERT INTO TUTOR_FEEDBACK
                        (SessionID, TutorID, Participation, Preparation, Engagement, Comments, DateSubmitted)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """, (
                    chosen["SessionID"], tutor_id, int(participation),
                    int(preparation), int(engagement), comments.strip(), date.today()
                ))
                st.success("Student feedback submitted successfully.")
                st.rerun()
            except Exception as error:
                st.error("Could not submit student feedback.")
                st.code(str(error))


# =========================================================
# ADMIN DASHBOARD
# =========================================================

def admin_db_rows(query, params=()):
    """Run a read-only admin dashboard query and return dictionary rows."""
    conn = None
    cursor = None
    try:
        conn = get_connection()
        cursor = conn.cursor(dictionary=True)
        cursor.execute(query, params)
        return cursor.fetchall()
    finally:
        if cursor:
            cursor.close()
        if conn:
            conn.close()


def admin_db_value(query, params=(), default=0):
    rows = admin_db_rows(query, params)
    if not rows:
        return default
    return next(iter(rows[0].values()), default)



def admin_dashboard(user):
    """Live analytics dashboard based only on the existing CMED database tables."""
    import pandas as pd

    st.markdown('<div class="eyebrow">ADMIN PORTAL</div>', unsafe_allow_html=True)
    st.title("Admin Dashboard")
    st.markdown(
        f'<div class="subtitle">Welcome back, {html.escape(str(user.get("name", "Administrator")))}. '
        'Here is the latest overview of the CMED Tutoring Hub.</div>',
        unsafe_allow_html=True
    )
    st.write("")


    try:
        student_count = int(admin_db_value("SELECT COUNT(*) AS total FROM STUDENT") or 0)
        tutor_count = int(admin_db_value("SELECT COUNT(*) AS total FROM TUTOR") or 0)
        admin_count = int(admin_db_value("SELECT COUNT(*) AS total FROM ADMIN") or 0)
        subject_count = int(admin_db_value("SELECT COUNT(*) AS total FROM SUBJECT") or 0)
        session_count = int(admin_db_value("SELECT COUNT(*) AS total FROM TUTORING_SESSION") or 0)
        feedback_average = admin_db_value("SELECT AVG(Rating) AS average_rating FROM FEEDBACK")
        average_rating = float(feedback_average) if feedback_average is not None else None
        request_count = int(admin_db_value("SELECT COUNT(*) AS total FROM TUTORING_REQUEST") or 0)
        active_student_count = int(admin_db_value("SELECT COUNT(*) AS total FROM STUDENT WHERE LOWER(AccountStatus) = 'active'") or 0)
        active_tutor_count = int(admin_db_value("SELECT COUNT(*) AS total FROM TUTOR WHERE LOWER(AccountStatus) = 'active'") or 0)
        connected_student_count = int(admin_db_value("SELECT COUNT(DISTINCT StudentID) AS total FROM TUTORING_REQUEST") or 0)
        connected_tutor_count = int(admin_db_value("""
            SELECT COUNT(DISTINCT a.TutorID) AS total
            FROM TUTORING_REQUEST tr
            JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
        """) or 0)

        total_users = student_count + tutor_count + admin_count
        k1, k2, k3, k4 = st.columns(4)
        k1.metric("Total Users", total_users)
        k2.metric("Total Courses", subject_count)
        k3.metric("Total Sessions", session_count)
        k4.metric("Avg. Feedback Rating", f"{average_rating:.1f} / 5.0" if average_rating is not None else "—")

        interaction_kpis = st.columns(4)
        interaction_kpis[0].metric("Active Students", active_student_count)
        interaction_kpis[1].metric("Active Tutors", active_tutor_count)
        interaction_kpis[2].metric("Students with Requests", connected_student_count)
        interaction_kpis[3].metric("Tutors with Requests", connected_tutor_count)

        st.write("")
        left, right = st.columns([1.15, 1])

        with left:
            with st.container(border=True):
                st.markdown("### Student & Tutor Interaction Trends")
                st.caption("Real tutoring requests, scheduled sessions, and unique participants · last 12 months")
                interaction_rows = admin_db_rows("""
                    SELECT
                        DATE_FORMAT(tr.RequestCreatedAt, '%Y-%m') AS MonthKey,
                        COUNT(DISTINCT tr.RequestID) AS RequestCount,
                        COUNT(DISTINCT tr.StudentID) AS ActiveStudents,
                        COUNT(DISTINCT a.TutorID) AS ActiveTutors
                    FROM TUTORING_REQUEST tr
                    JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
                    WHERE tr.RequestCreatedAt >= DATE_SUB(CURDATE(), INTERVAL 11 MONTH)
                      AND tr.RequestCreatedAt < DATE_ADD(CURDATE(), INTERVAL 1 DAY)
                    GROUP BY DATE_FORMAT(tr.RequestCreatedAt, '%Y-%m')
                """)
                session_rows = admin_db_rows("""
                    SELECT DATE_FORMAT(ts.StartDateTime, '%Y-%m') AS MonthKey,
                           COUNT(DISTINCT ts.SessionID) AS SessionCount
                    FROM TUTORING_SESSION ts
                    WHERE ts.StartDateTime >= DATE_SUB(CURDATE(), INTERVAL 11 MONTH)
                      AND ts.StartDateTime < DATE_ADD(CURDATE(), INTERVAL 1 DAY)
                    GROUP BY DATE_FORMAT(ts.StartDateTime, '%Y-%m')
                """)
                interactions = {str(r["MonthKey"]): r for r in interaction_rows}
                sessions_by_month = {str(r["MonthKey"]): int(r["SessionCount"]) for r in session_rows}
                today = date.today()
                monthly_data = []
                for offset in range(11, -1, -1):
                    month_index = today.year * 12 + today.month - 1 - offset
                    y, m0 = divmod(month_index, 12)
                    month_number = m0 + 1
                    key = f"{y:04d}-{month_number:02d}"
                    record = interactions.get(key, {})
                    monthly_data.append({
                        "Month": datetime(y, month_number, 1),
                        "Requests": int(record.get("RequestCount", 0)),
                        "Sessions": sessions_by_month.get(key, 0),
                        "Active Students": int(record.get("ActiveStudents", 0)),
                        "Active Tutors": int(record.get("ActiveTutors", 0)),
                    })
                interaction_df = pd.DataFrame(monthly_data).set_index("Month")
                st.line_chart(interaction_df, use_container_width=True)
                st.caption("Counts reflect actual student requests and tutoring sessions recorded in the CMED database.")

        with right:
            with st.container(border=True):
                st.markdown("### Users by Role")
                st.caption("Current account counts")
                role_df = pd.DataFrame(
                    {"Users": [student_count, tutor_count, admin_count]},
                    index=["Students", "Tutors", "Admins"]
                )
                st.bar_chart(role_df, horizontal=True, use_container_width=True)
                st.caption(f"{total_users} total accounts")

        bottom_left, bottom_right = st.columns([1.05, 1])
        with bottom_left:
            with st.container(border=True):
                st.markdown("### Recent Activity")
                activity_rows = admin_db_rows("""
                    SELECT ActivityDate, Activity FROM (
                        SELECT ts.StartDateTime AS ActivityDate,
                               CONCAT(
                                   CASE
                                       WHEN ts.StartDateTime > NOW() THEN 'Upcoming tutoring session'
                                       ELSE CONCAT('Tutoring session ', ts.Status)
                                   END,
                                   ' · ', sub.SubjectName, ' · ', st.StudentName
                               ) AS Activity
                        FROM TUTORING_SESSION ts
                        JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
                        JOIN STUDENT st ON st.StudentID = tr.StudentID
                        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
                        UNION ALL
                        SELECT f.DateSubmitted AS ActivityDate,
                               CONCAT('Feedback submitted by ', st.StudentName,
                                      ' · Rating ', f.Rating, '/5') AS Activity
                        FROM FEEDBACK f
                        JOIN STUDENT st ON st.StudentID = f.StudentID
                        WHERE f.DateSubmitted <= CURDATE()
                    ) AS activity_log
                    ORDER BY ActivityDate DESC
                    LIMIT 8
                """)
                if activity_rows:
                    for item in activity_rows:
                        activity_date = item.get("ActivityDate")
                        if isinstance(activity_date, (datetime, date)):
                            date_label = activity_date.strftime("%b %d, %Y")
                        else:
                            date_label = str(activity_date or "")
                        st.markdown(
                            f"""
                            <div style="padding:5px 0 7px;margin:0;border-bottom:1px solid #eee7eb;">
                                <div style="font-size:12px;line-height:1.35;font-weight:650;color:#332a32;">
                                    {html.escape(str(item.get('Activity', 'Activity')))}
                                </div>
                                <div style="font-size:10px;line-height:1.2;color:#817984;margin-top:2px;">
                                    {html.escape(date_label)}
                                </div>
                            </div>
                            """,
                            unsafe_allow_html=True
                        )
                else:
                    st.info("No session or feedback activity is available yet.")

        with bottom_right:
            with st.container(border=True):
                st.markdown("### Tutoring Requests by Subject")
                st.caption("Request volume by subject based on actual tutoring requests")
                subject_rows = admin_db_rows("""
                    SELECT sub.SubjectName, COUNT(tr.RequestID) AS RequestCount
                    FROM SUBJECT sub
                    LEFT JOIN TUTORING_REQUEST tr ON tr.SubjectID = sub.SubjectID
                    GROUP BY sub.SubjectID, sub.SubjectName
                    ORDER BY RequestCount DESC, sub.SubjectName
                """)
                if subject_rows:
                    subject_df = pd.DataFrame(
                        [(r["SubjectName"], int(r["RequestCount"])) for r in subject_rows],
                        columns=["Subject", "Requests"]
                    ).set_index("Subject")
                    st.bar_chart(subject_df, horizontal=True, use_container_width=True)
                else:
                    st.info("No subject records are available yet.")

        st.write("")
        st.subheader("Student–Tutor Connections")
        st.caption("These charts use real requests and sessions already recorded in the database. No sample interactions are added.")
        connection_left, connection_right = st.columns([1.15, 1])
        with connection_left:
            with st.container(border=True):
                st.markdown("### Most active tutor connections")
                tutor_connection_rows = admin_db_rows("""
                    SELECT t.TutorName AS Tutor, COUNT(DISTINCT tr.RequestID) AS Requests,
                           COUNT(DISTINCT ts.SessionID) AS Sessions
                    FROM TUTORING_REQUEST tr
                    JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
                    JOIN TUTOR t ON t.TutorID = a.TutorID
                    LEFT JOIN TUTORING_SESSION ts ON ts.RequestID = tr.RequestID
                    GROUP BY t.TutorID, t.TutorName
                    ORDER BY Requests DESC, Sessions DESC, t.TutorName
                    LIMIT 10
                """)
                if tutor_connection_rows:
                    tutor_connection_df = pd.DataFrame(tutor_connection_rows).set_index("Tutor")
                    st.bar_chart(tutor_connection_df[["Requests", "Sessions"]], horizontal=True, use_container_width=True)
                    st.dataframe(tutor_connection_df.reset_index(), use_container_width=True, hide_index=True)
                else:
                    st.info("No tutor connections have been recorded yet. Students can create real connections by submitting tutoring requests.")
        with connection_right:
            with st.container(border=True):
                st.markdown("### Most engaged students")
                student_connection_rows = admin_db_rows("""
                    SELECT st.StudentName AS Student, COUNT(DISTINCT tr.RequestID) AS Requests,
                           COUNT(DISTINCT ts.SessionID) AS Sessions,
                           COUNT(DISTINCT f.SessionID) AS FeedbackGiven
                    FROM STUDENT st
                    LEFT JOIN TUTORING_REQUEST tr ON tr.StudentID = st.StudentID
                    LEFT JOIN TUTORING_SESSION ts ON ts.RequestID = tr.RequestID
                    LEFT JOIN FEEDBACK f ON f.SessionID = ts.SessionID AND f.StudentID = st.StudentID
                    GROUP BY st.StudentID, st.StudentName
                    ORDER BY Requests DESC, Sessions DESC, st.StudentName
                    LIMIT 10
                """)
                if student_connection_rows:
                    student_connection_df = pd.DataFrame(student_connection_rows).set_index("Student")
                    st.bar_chart(student_connection_df[["Requests", "Sessions"]], horizontal=True, use_container_width=True)
                    st.dataframe(student_connection_df.reset_index(), use_container_width=True, hide_index=True)
                else:
                    st.info("No student accounts are available yet.")

        st.caption(
            f"Database totals · {student_count} students · {tutor_count} tutors · "
            f"{admin_count} admins · {request_count} tutoring requests"
        )

    except Exception as error:
        st.error("The admin dashboard could not load all analytics from MySQL.")
        st.caption("Check the database connection and confirm the existing CMED table names and columns.")
        with st.expander("Database details"):
            st.code(str(error))




# =========================================================
# ADMIN MANAGEMENT PAGES
# =========================================================

def admin_students_page(user):
    import pandas as pd

    st.markdown('<div class="eyebrow">ADMIN PORTAL</div>', unsafe_allow_html=True)
    st.title("Students")
    st.caption("View and manage student accounts. Student ID updates also maintain linked tutoring records.")

    rows = admin_db_rows("""
        SELECT StudentID, StudentName, Email, AccountStatus
        FROM STUDENT
        ORDER BY StudentName
    """)
    if not rows:
        st.info("No student accounts found.")
        return

    df = pd.DataFrame(rows)
    c1, c2 = st.columns([2, 1])
    with c1:
        search = st.text_input("Search students", placeholder="Name, email or student ID")
    with c2:
        statuses = ["All"] + sorted(df["AccountStatus"].dropna().astype(str).unique().tolist())
        status_filter = st.selectbox("Account status", statuses, key="admin_student_status_filter")

    filtered = df.copy()
    if search.strip():
        term = search.strip().lower()
        filtered = filtered[
            filtered.apply(
                lambda row: term in str(row["StudentID"]).lower()
                or term in str(row["StudentName"]).lower()
                or term in str(row["Email"]).lower(),
                axis=1
            )
        ]
    if status_filter != "All":
        filtered = filtered[filtered["AccountStatus"].astype(str) == status_filter]

    st.metric("Students shown", len(filtered))
    st.dataframe(filtered, use_container_width=True, hide_index=True)
    st.download_button(
        "Download student list (CSV)",
        filtered.to_csv(index=False).encode("utf-8"),
        file_name="cmed_students.csv",
        mime="text/csv",
        use_container_width=True
    )

    st.divider()
    st.subheader("Update student account status")
    student_options = {
        f'{int(r["StudentID"])} · {r["StudentName"]} ({r["Email"]})': r
        for r in rows
    }
    selected = st.selectbox("Select student", list(student_options), key="admin_student_action_select")
    selected_row = student_options[selected]
    current = str(selected_row["AccountStatus"])
    new_status = st.selectbox(
        "New status",
        ["Active", "Inactive"],
        index=0 if current.lower() == "active" else 1,
        key="admin_student_new_status"
    )
    if st.button("Save student status", key="admin_save_student_status"):
        try:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE STUDENT SET AccountStatus = %s WHERE StudentID = %s",
                (new_status, int(selected_row["StudentID"]))
            )
            conn.commit()
            cur.close()
            conn.close()
            st.success("Student account status updated.")
            st.rerun()
        except Exception as error:
            st.error("Could not update the student account.")
            st.code(str(error))


def admin_tutors_page(user):
    import pandas as pd

    st.markdown('<div class="eyebrow">ADMIN PORTAL</div>', unsafe_allow_html=True)
    st.title("Tutors")
    st.caption("View tutor profiles, account status and availability.")

    rows = admin_db_rows("""
        SELECT
            t.TutorID,
            t.TutorName,
            t.Email,
            t.AccountStatus,
            t.IsActive,
            COUNT(a.AvailabilityID) AS AvailableSlots,
            MIN(a.`Date`) AS NextAvailableDate
        FROM TUTOR t
        LEFT JOIN AVAILABILITY a
            ON a.TutorID = t.TutorID
           AND a.IsAvailable = 1
           AND a.`Date` >= CURDATE()
        GROUP BY t.TutorID, t.TutorName, t.Email, t.AccountStatus, t.IsActive
        ORDER BY t.TutorName
    """)
    if not rows:
        st.info("No tutor accounts found.")
        return

    df = pd.DataFrame(rows)
    df["Availability"] = df.apply(
        lambda row: (
            f"Available · {int(row['AvailableSlots'])} slot(s)"
            if int(row.get("AvailableSlots") or 0) > 0
            else "No upcoming availability"
        ),
        axis=1
    )
    df["Next Available Date"] = df["NextAvailableDate"].apply(
        lambda value: value.strftime("%b %d, %Y") if hasattr(value, "strftime") else "—"
    )
    c1, c2 = st.columns([2, 1])
    with c1:
        search = st.text_input("Search tutors", placeholder="Name, email or tutor ID")
    with c2:
        statuses = ["All"] + sorted(df["AccountStatus"].dropna().astype(str).unique().tolist())
        status_filter = st.selectbox("Account status", statuses, key="admin_tutor_status_filter")

    filtered = df.copy()
    if search.strip():
        term = search.strip().lower()
        filtered = filtered[
            filtered.apply(
                lambda row: term in str(row["TutorID"]).lower()
                or term in str(row["TutorName"]).lower()
                or term in str(row["Email"]).lower(),
                axis=1
            )
        ]
    if status_filter != "All":
        filtered = filtered[filtered["AccountStatus"].astype(str) == status_filter]

    st.metric("Tutors shown", len(filtered))
    tutor_display_columns = [
        "TutorID", "TutorName", "Email", "AccountStatus",
        "Availability", "Next Available Date"
    ]
    st.dataframe(filtered[tutor_display_columns], use_container_width=True, hide_index=True)
    st.download_button(
        "Download tutor list (CSV)",
        filtered[tutor_display_columns].to_csv(index=False).encode("utf-8"),
        file_name="cmed_tutors.csv",
        mime="text/csv",
        use_container_width=True
    )

    st.divider()
    st.subheader("Update tutor account status")
    tutor_options = {
        f'{int(r["TutorID"])} · {r["TutorName"]} ({r["Email"]})': r
        for r in rows
    }
    selected = st.selectbox("Select tutor", list(tutor_options), key="admin_tutor_action_select")
    selected_row = tutor_options[selected]
    current_status = str(selected_row["AccountStatus"])
    new_status = st.selectbox(
        "Account status",
        ["Active", "Inactive"],
        index=0 if current_status.lower() == "active" else 1,
        key="admin_tutor_new_status"
    )
    current_active = bool(selected_row["IsActive"])
    active_flag = st.checkbox(
        "Tutor is available for new assignments",
        value=current_active,
        key=f'admin_tutor_active_{int(selected_row["TutorID"])}'
    )
    if st.button("Save tutor status", key="admin_save_tutor_status"):
        try:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE TUTOR SET AccountStatus = %s, IsActive = %s WHERE TutorID = %s",
                (new_status, int(active_flag), int(selected_row["TutorID"]))
            )
            conn.commit()
            cur.close()
            conn.close()
            st.success("Tutor account status updated.")
            st.rerun()
        except Exception as error:
            st.error("Could not update the tutor account.")
            st.code(str(error))


def admin_requests_page(user):
    import pandas as pd

    st.markdown('<div class="eyebrow">ADMIN PORTAL</div>', unsafe_allow_html=True)
    st.title("Tutoring Requests")
    st.caption("Review requests, students, requested subjects and current request status.")

    rows = admin_db_rows("""
        SELECT
            tr.RequestID,
            st.StudentName,
            st.Email AS StudentEmail,
            sub.SubjectName,
            a.`Date` AS RequestedDate,
            a.StartTime,
            a.EndTime,
            a.LocationType,
            tr.RequestCreatedAt,
            CASE
                WHEN ts.StartDateTime > NOW() THEN 'Scheduled'
                ELSE tr.RequestStatus
            END AS RequestStatus,
            tr.RequestDetails,
            tu.TutorName,
            ts.SessionID,
            CASE
                WHEN ts.StartDateTime > NOW() THEN 'Upcoming'
                ELSE ts.Status
            END AS SessionStatus
        FROM TUTORING_REQUEST tr
        JOIN STUDENT st ON st.StudentID = tr.StudentID
        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
        JOIN AVAILABILITY a ON a.AvailabilityID = tr.AvailabilityID
        LEFT JOIN TUTORING_SESSION ts ON ts.RequestID = tr.RequestID
        LEFT JOIN TUTOR tu ON tu.TutorID = ts.TutorID
        ORDER BY tr.RequestCreatedAt DESC, tr.RequestID DESC
    """)
    if not rows:
        st.info("No tutoring requests found.")
        return

    df = pd.DataFrame(rows)
    c1, c2 = st.columns([2, 1])
    with c1:
        search = st.text_input("Search requests", placeholder="Student, subject or request ID")
    with c2:
        status_values = ["All"] + sorted(df["RequestStatus"].dropna().astype(str).unique().tolist())
        status_filter = st.selectbox("Request status", status_values, key="admin_request_status_filter")

    filtered = df.copy()
    if search.strip():
        term = search.strip().lower()
        filtered = filtered[
            filtered.apply(
                lambda row: term in str(row["RequestID"]).lower()
                or term in str(row["StudentName"]).lower()
                or term in str(row["SubjectName"]).lower()
                or term in str(row["StudentEmail"]).lower(),
                axis=1
            )
        ]
    if status_filter != "All":
        filtered = filtered[filtered["RequestStatus"].astype(str) == status_filter]

    st.metric("Requests shown", len(filtered))
    display_columns = [
        "RequestID", "StudentName", "SubjectName", "RequestedDate",
        "StartTime", "EndTime", "LocationType", "RequestStatus",
        "TutorName", "SessionStatus", "RequestDetails"
    ]
    request_display = filtered[display_columns].rename(columns={
        "RequestID": "Request ID",
        "StudentName": "Student",
        "SubjectName": "Subject",
        "RequestedDate": "Session Date",
        "StartTime": "Start Time",
        "EndTime": "End Time",
        "LocationType": "Session Format",
        "RequestStatus": "Request Status",
        "TutorName": "Tutor",
        "SessionStatus": "Session Status",
        "RequestDetails": "Request Details"
    })
    st.dataframe(request_display, use_container_width=True, hide_index=True)
    st.download_button(
        "Download requests (CSV)",
        request_display.to_csv(index=False).encode("utf-8"),
        file_name="cmed_tutoring_requests.csv",
        mime="text/csv",
        use_container_width=True
    )

    st.divider()
    st.subheader("Update request status")
    request_options = {
        f'Request #{int(r["RequestID"])} · {r["StudentName"]} · {r["SubjectName"]} · {r["RequestStatus"]}': r
        for r in rows
    }
    selected = st.selectbox("Select request", list(request_options), key="admin_request_action_select")
    selected_row = request_options[selected]
    allowed_statuses = ["Pending", "Accepted", "Declined", "Completed", "Cancelled"]
    current = str(selected_row["RequestStatus"])
    new_status = st.selectbox(
        "New request status",
        allowed_statuses,
        index=allowed_statuses.index(current) if current in allowed_statuses else 0,
        key="admin_request_new_status"
    )
    if st.button("Save request status", key="admin_save_request_status"):
        try:
            conn = get_connection()
            cur = conn.cursor()
            cur.execute(
                "UPDATE TUTORING_REQUEST SET RequestStatus = %s WHERE RequestID = %s",
                (new_status, int(selected_row["RequestID"]))
            )
            conn.commit()
            cur.close()
            conn.close()
            st.success("Tutoring request status updated.")
            st.rerun()
        except Exception as error:
            st.error("Could not update the tutoring request.")
            st.code(str(error))


def admin_reports_page(user):
    import pandas as pd

    st.markdown('<div class="eyebrow">ADMIN PORTAL</div>', unsafe_allow_html=True)
    st.title("Reports")
    st.caption("Live reports generated from the CMED MySQL database.")

    session_rows = admin_db_rows("""
        SELECT ts.SessionID, ts.StartDateTime, ts.EndDateTime,
               CASE
                   WHEN ts.StartDateTime > NOW() THEN 'Upcoming'
                   ELSE ts.Status
               END AS Status,
               st.StudentName, tu.TutorName, sub.SubjectName
        FROM TUTORING_SESSION ts
        JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
        JOIN STUDENT st ON st.StudentID = tr.StudentID
        JOIN TUTOR tu ON tu.TutorID = ts.TutorID
        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
        ORDER BY ts.StartDateTime DESC
    """)
    request_rows = admin_db_rows("""
        SELECT tr.RequestID, tr.RequestCreatedAt,
               CASE
                   WHEN ts.StartDateTime > NOW() THEN 'Scheduled'
                   ELSE tr.RequestStatus
               END AS RequestStatus,
               st.StudentName, sub.SubjectName
        FROM TUTORING_REQUEST tr
        JOIN STUDENT st ON st.StudentID = tr.StudentID
        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
        LEFT JOIN TUTORING_SESSION ts ON ts.RequestID = tr.RequestID
        ORDER BY tr.RequestCreatedAt DESC
    """)
    feedback_rows = admin_db_rows("""
        SELECT f.FeedbackID, f.DateSubmitted, f.Rating, f.Comments,
               st.StudentName, sub.SubjectName, tu.TutorName
        FROM FEEDBACK f
        JOIN TUTORING_SESSION ts ON ts.SessionID = f.SessionID
        JOIN TUTORING_REQUEST tr ON tr.RequestID = ts.RequestID
        JOIN STUDENT st ON st.StudentID = f.StudentID
        JOIN SUBJECT sub ON sub.SubjectID = tr.SubjectID
        JOIN TUTOR tu ON tu.TutorID = ts.TutorID
        ORDER BY f.DateSubmitted DESC
    """)

    r1, r2, r3 = st.columns(3)
    r1.metric("Requests", len(request_rows))
    r2.metric("Sessions", len(session_rows))
    avg = sum(float(r["Rating"]) for r in feedback_rows if r.get("Rating") is not None) / max(
        1, sum(1 for r in feedback_rows if r.get("Rating") is not None)
    )
    r3.metric("Student feedback average", f"{avg:.1f} / 5.0" if feedback_rows else "—")
    if feedback_rows:
        r3.markdown(rating_stars_html(avg, 18), unsafe_allow_html=True)

    tab1, tab2, tab3 = st.tabs(["Sessions", "Requests", "Student Feedback"])
    with tab1:
        sessions_df = pd.DataFrame(session_rows)
        if not sessions_df.empty:
            sessions_df["Session Date"] = pd.to_datetime(sessions_df["StartDateTime"]).dt.strftime("%b %d, %Y")
            sessions_df["Time"] = (
                pd.to_datetime(sessions_df["StartDateTime"]).dt.strftime("%I:%M %p")
                + " – " + pd.to_datetime(sessions_df["EndDateTime"]).dt.strftime("%I:%M %p")
            )
            sessions_df = sessions_df.drop(columns=["StartDateTime", "EndDateTime"])
            sessions_df = sessions_df.rename(columns={
                "SessionID": "Session ID",
                "Status": "Session Status",
                "StudentName": "Student",
                "TutorName": "Tutor",
                "SubjectName": "Subject"
            })
            st.dataframe(sessions_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download sessions CSV",
                sessions_df.to_csv(index=False).encode("utf-8"),
                "cmed_sessions_report.csv",
                "text/csv"
            )
        else:
            st.info("No session records found.")
    with tab2:
        requests_df = pd.DataFrame(request_rows)
        if not requests_df.empty:
            requests_df["Request Date"] = pd.to_datetime(requests_df["RequestCreatedAt"]).dt.strftime("%b %d, %Y")
            requests_df = requests_df.drop(columns=["RequestCreatedAt"])
            requests_df = requests_df.rename(columns={
                "RequestID": "Request ID",
                "RequestStatus": "Request Status",
                "StudentName": "Student",
                "SubjectName": "Subject"
            })
            st.dataframe(requests_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download requests CSV",
                requests_df.to_csv(index=False).encode("utf-8"),
                "cmed_requests_report.csv",
                "text/csv"
            )
        else:
            st.info("No request records found.")
    with tab3:
        feedback_df = pd.DataFrame(feedback_rows)
        if not feedback_df.empty:
            feedback_df["Rating"] = feedback_df["Rating"].apply(
                lambda value: f"{int(value)}/5  " + "★" * int(value) + "☆" * (5 - int(value))
                if pd.notna(value) else "—"
            )
            feedback_df = feedback_df.rename(columns={
                "FeedbackID": "Feedback ID",
                "DateSubmitted": "Submitted Date",
                "StudentName": "Student",
                "SubjectName": "Subject",
                "TutorName": "Tutor",
                "Comments": "Feedback Comments"
            })
            st.dataframe(feedback_df, use_container_width=True, hide_index=True)
            st.download_button(
                "Download feedback CSV",
                feedback_df.to_csv(index=False).encode("utf-8"),
                "cmed_feedback_report.csv",
                "text/csv"
            )
        else:
            st.info("No student feedback records found.")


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

    elif role == "Tutor" and page == "My Availability":
        tutor_my_availability(user)

    elif role == "Tutor" and page == "Session Requests":
        tutor_session_requests(user)

    elif role == "Tutor" and page == "My Sessions":
        tutor_my_sessions(user)

    elif role == "Tutor" and page == "Student Feedback":
        tutor_student_feedback(user)

    elif role == "Tutor" and page == "Give Feedback":
        tutor_give_feedback(user)

    elif role == "Admin" and page == "Students":
        admin_students_page(user)

    elif role == "Admin" and page == "Tutors":
        admin_tutors_page(user)

    elif role == "Admin" and page == "Tutoring Requests":
        admin_requests_page(user)

    elif role == "Admin" and page == "Reports":
        admin_reports_page(user)

    else:
        st.title(page)
        st.info("This page is not available for the current account role.")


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

        if st.session_state.get("auth_view") == "register":
            student_registration_page()
        else:
            login_page()

    else:

        user = st.session_state.user

        show_sidebar(user)
        show_header(user)
        show_page(user)


if __name__ == "__main__":
    main()
