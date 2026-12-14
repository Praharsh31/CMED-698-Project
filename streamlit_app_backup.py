import streamlit as st
import requests

# ---------------- CONFIG ----------------
API_URL = "http://127.0.0.1:8000"

st.set_page_config(
    page_title="CMED Tutoring Hub",
    page_icon="🎓",
    layout="wide",
    initial_sidebar_state="expanded"
)

# ---------------- DESIGN ----------------
st.markdown("""
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700;800&display=swap');

html, body, [class*="css"] {
    font-family: 'Inter', sans-serif;
}

.stApp {
    background: #f5f6fa;
}

section[data-testid="stSidebar"] {
    background: #ffffff;
    border-right: 1px solid #e7e7eb;
}

section[data-testid="stSidebar"] p {
    color: #333333;
}

.brand {
    color: #6a0032;
    font-size: 27px;
    font-weight: 800;
    margin-bottom: 3px;
}

.subtitle {
    color: #777777;
    font-size: 13px;
    margin-bottom: 25px;
}

.main-title {
    color: #6a0032;
    font-size: 30px;
    font-weight: 800;
    margin-bottom: 5px;
}

.muted {
    color: #777777;
    font-size: 14px;
}

.metric-card {
    background: white;
    padding: 22px;
    border-radius: 13px;
    border: 1px solid #eeeeef;
    min-height: 125px;
}

.metric-label {
    color: #777777;
    font-size: 13px;
}

.metric-value {
    color: #6a0032;
    font-size: 29px;
    font-weight: 800;
    margin-top: 8px;
}

.login-card {
    background: white;
    padding: 35px;
    border-radius: 18px;
    border: 1px solid #eeeeef;
}

.stButton > button {
    background: #6a0032;
    color: white;
    border-radius: 8px;
    border: none;
    padding: 10px 18px;
    font-weight: 600;
    width: 100%;
}

.stButton > button:hover {
    background: #85003e;
    color: white;
}

div[data-testid="stForm"] {
    background: white;
    padding: 22px;
    border-radius: 12px;
    border: 1px solid #eeeeef;
}
</style>
""", unsafe_allow_html=True)


# ---------------- SESSION STATE ----------------
if "logged_in" not in st.session_state:
    st.session_state.logged_in = False

if "user" not in st.session_state:
    st.session_state.user = {}

if "page" not in st.session_state:
    st.session_state.page = "Dashboard"


# ---------------- API HELPERS ----------------
def api_get(endpoint, params=None):
    try:
        response = requests.get(
            f"{API_URL}{endpoint}",
            params=params,
            timeout=15
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        st.error(f"Unable to connect to the server: {error}")
        return None


def api_post(endpoint, payload):
    try:
        response = requests.post(
            f"{API_URL}{endpoint}",
            json=payload,
            timeout=15
        )
        response.raise_for_status()
        return response.json()
    except requests.RequestException as error:
        st.error(f"Request failed: {error}")
        return None


# ---------------- LOGIN ----------------
def login_screen():
    left, center, right = st.columns([1, 1.2, 1])

    with center:
        st.markdown("<br><br>", unsafe_allow_html=True)

        st.markdown(
            '<div class="login-card">'
            '<div class="brand">CMED</div>'
            '<div class="subtitle">COLLEGE OF MEDICINE · TUTORING HUB</div>'
            '<h2 style="color:#252525;">Welcome back</h2>'
            '<p style="color:#777;">Sign in to access your tutoring portal.</p>',
            unsafe_allow_html=True
        )

        role = st.selectbox(
            "Sign in as",
            ["Student", "Tutor", "Admin"]
        )

        email = st.text_input("Email address")
        password = st.text_input("Password", type="password")

        if st.button("Sign In", use_container_width=True):
            if not email or not password:
                st.warning("Please enter your email and password.")
            else:
                result = api_post("/api/login", {
                    "role": role,
                    "email": email,
                    "password": password
                })

                if result:
                    # Supports common FastAPI response formats
                    user_data = result.get("user", result)

                    if result.get("success") is False or result.get("detail"):
                        st.error(
                            result.get("detail", "Login failed. Check your credentials.")
                        )
                    else:
                        st.session_state.logged_in = True
                        st.session_state.user = {
                            **user_data,
                            "role": role
                        }
                        st.session_state.page = "Dashboard"
                        st.rerun()

        st.markdown(
            '<p style="text-align:center;color:#888;font-size:12px;">'
            'Central Michigan University · College of Medicine'
            '</p></div>',
            unsafe_allow_html=True
        )


# ---------------- SIDEBAR ----------------
def sidebar():
    user = st.session_state.user
    role = user.get("role", "Student")

    st.sidebar.markdown(
        '<div class="brand">CMED</div>'
        '<div class="subtitle">TUTORING HUB</div>',
        unsafe_allow_html=True
    )

    st.sidebar.markdown("---")
    st.sidebar.markdown("**MAIN MENU**")

    if role == "Student":
        pages = [
            "Dashboard",
            "Find a Tutor",
            "Request Session",
            "My Sessions",
            "Feedback"
        ]
    elif role == "Tutor":
        pages = [
            "Dashboard",
            "My Availability",
            "Session Requests",
            "My Sessions",
            "Student Feedback"
        ]
    else:
        pages = [
            "Dashboard",
            "Manage Students",
            "Manage Tutors",
            "Session Requests",
            "Reports"
        ]

    for page in pages:
        if st.sidebar.button(page, key=f"nav_{page}"):
            st.session_state.page = page
            st.rerun()

    st.sidebar.markdown("---")
    st.sidebar.markdown(f"**{user.get('name', user.get('full_name', 'User'))}**")
    st.sidebar.caption(role)

    if st.sidebar.button("Sign Out"):
        st.session_state.logged_in = False
        st.session_state.user = {}
        st.session_state.page = "Dashboard"
        st.rerun()


# ---------------- PAGE HEADER ----------------
def page_header(title, description):
    st.markdown(f'<div class="main-title">{title}</div>', unsafe_allow_html=True)
    st.markdown(f'<div class="muted">{description}</div>', unsafe_allow_html=True)
    st.write("")


# ---------------- DASHBOARD ----------------
def dashboard():
    role = st.session_state.user.get("role", "Student")
    user = st.session_state.user

    page_header("Dashboard", f"Welcome to your CMED {role} portal.")

    if role == "Student":
        sessions = api_get(
            "/api/student/sessions",
            {"student_email": user.get("email", "")}
        )

        sessions = sessions if isinstance(sessions, list) else []

        a, b, c = st.columns(3)

        with a:
            st.markdown(
                f'<div class="metric-card"><div class="metric-label">Total Sessions</div>'
                f'<div class="metric-value">{len(sessions)}</div></div>',
                unsafe_allow_html=True
            )

        with b:
            scheduled = sum(
                1 for s in sessions
                if str(s.get("SessionStatus", "")).lower() == "scheduled"
            )
            st.markdown(
                f'<div class="metric-card"><div class="metric-label">Scheduled</div>'
                f'<div class="metric-value">{scheduled}</div></div>',
                unsafe_allow_html=True
            )

        with c:
            completed = sum(
                1 for s in sessions
                if str(s.get("SessionStatus", "")).lower() == "completed"
            )
            st.markdown(
                f'<div class="metric-card"><div class="metric-label">Completed</div>'
                f'<div class="metric-value">{completed}</div></div>',
                unsafe_allow_html=True
            )

        st.write("")
        st.subheader("Recent Sessions")

        if sessions:
            st.dataframe(sessions, use_container_width=True, hide_index=True)
        else:
            st.info("You don't have any sessions yet.")

    elif role == "Tutor":
        st.info("Welcome to your Tutor Portal. Use the navigation menu to manage availability and session requests.")

    else:
        st.info("Welcome to the CMED Administration Portal.")


# ---------------- FIND A TUTOR ----------------
def find_tutor():
    page_header("Find a Tutor", "Explore available tutors and their subject areas.")

    tutors = api_get("/api/tutors")

    if tutors is None:
        return

    if not isinstance(tutors, list) or not tutors:
        st.info("No tutors are currently available.")
        return

    for tutor in tutors:
        with st.container(border=True):
            col1, col2 = st.columns([3, 1])

            with col1:
                name = tutor.get("TutorName", tutor.get("name", "Tutor"))
                st.subheader(name)
                st.write("**Subjects:**", tutor.get("Subjects", tutor.get("subjects", "Not listed")))
                st.write("**Year:**", tutor.get("Year", tutor.get("year", "Not listed")))

            with col2:
                st.write("")
                st.write("")
                if st.button("Request Session", key=f"tutor_{tutor.get('TutorID', tutor.get('id'))}"):
                    st.session_state.selected_tutor = tutor
                    st.session_state.page = "Request Session"
                    st.rerun()


# ---------------- REQUEST SESSION ----------------
def request_session():
    page_header("Request a Session", "Submit a tutoring request.")

    tutors = api_get("/api/tutors")

    if not isinstance(tutors, list) or not tutors:
        st.info("No tutors are available right now.")
        return

    tutor_options = {
        f"{t.get('TutorName', t.get('name', 'Tutor'))} (ID: {t.get('TutorID', t.get('id'))})": t
        for t in tutors
    }

    selected = st.selectbox("Select Tutor", list(tutor_options.keys()))
    tutor = tutor_options[selected]

    with st.form("request_form"):
        subject = st.text_input("Subject")
        availability_id = st.number_input("Availability ID", min_value=1, step=1)
        details = st.text_area("Tell the tutor what you need help with")

        submitted = st.form_submit_button("Submit Request")

        if submitted:
            result = api_post("/api/tutoring-requests", {
                "student_email": st.session_state.user.get("email", ""),
                "tutor_id": tutor.get("TutorID", tutor.get("id")),
                "subject_name": subject,
                "availability_id": int(availability_id),
                "request_details": details
            })

            if result is not None:
                st.success("Your tutoring request was submitted.")


# ---------------- MY SESSIONS ----------------
def my_sessions():
    page_header("My Sessions", "View your tutoring session history.")

    user = st.session_state.user
    role = user.get("role", "Student")

    if role == "Student":
        data = api_get(
            "/api/student/sessions",
            {"student_email": user.get("email", "")}
        )
    else:
        data = api_get(
            "/api/tutor/sessions",
            {
                "tutor_id": user.get("id", user.get("TutorID", "")),
                "tutor_email": user.get("email", "")
            }
        )

    if data is None:
        return

    if data:
        st.dataframe(data, use_container_width=True, hide_index=True)
    else:
        st.info("No sessions found.")


# ---------------- TUTOR AVAILABILITY ----------------
def my_availability():
    page_header("My Availability", "Add your available tutoring times.")

    user = st.session_state.user

    with st.form("availability_form"):
        session_date = st.date_input("Available Date")
        start_time = st.time_input("Start Time")
        end_time = st.time_input("End Time")

        location_type = st.selectbox(
            "Location Type",
            ["In Person", "Online"]
        )

        location = st.text_input("Location Details")
        platform = st.text_input("Meeting Platform")
        meeting_link = st.text_input("Meeting Link")

        submitted = st.form_submit_button("Save Availability")

        if submitted:
            result = api_post("/api/tutor/availability", {
                "tutor_id": user.get("id", user.get("TutorID")),
                "tutor_email": user.get("email"),
                "session_date": str(session_date),
                "start_time": str(start_time),
                "end_time": str(end_time),
                "location_type": location_type,
                "location_details": location,
                "meeting_platform": platform,
                "meeting_link": meeting_link
            })

            if result is not None:
                st.success("Availability saved.")


# ---------------- SESSION REQUESTS ----------------
def session_requests():
    page_header("Session Requests", "Review and respond to tutoring requests.")
    st.info("The request management screen will be connected to the verified tutor session data in the next step.")


# ---------------- FEEDBACK ----------------
def feedback_page():
    page_header("Feedback", "Share your experience after a completed session.")

    user = st.session_state.user
    role = user.get("role", "Student")

    with st.form("feedback_form"):
        session_id = st.number_input("Session ID", min_value=1, step=1)

        if role == "Student":
            rating = st.slider("Overall Rating", 1, 5, 5)
            comments = st.text_area("Your Comments")

            submitted = st.form_submit_button("Submit Feedback")

            if submitted:
                result = api_post("/api/student/feedback", {
                    "student_email": user.get("email"),
                    "session_id": int(session_id),
                    "rating": rating,
                    "comments": comments
                })

                if result is not None:
                    st.success("Thank you for your feedback.")

        else:
            participation = st.slider("Student Participation", 1, 5, 5)
            preparation = st.slider("Student Preparation", 1, 5, 5)
            engagement = st.slider("Student Engagement", 1, 5, 5)
            comments = st.text_area("Your Comments")

            submitted = st.form_submit_button("Submit Feedback")

            if submitted:
                result = api_post("/api/tutor/feedback", {
                    "tutor_id": user.get("id", user.get("TutorID")),
                    "tutor_email": user.get("email"),
                    "session_id": int(session_id),
                    "participation": participation,
                    "preparation": preparation,
                    "engagement": engagement,
                    "comments": comments
                })

                if result is not None:
                    st.success("Student feedback submitted.")


# ---------------- ADMIN PAGES ----------------
def admin_page(page):
    page_header(page, "CMED Tutoring Hub administration")

    if page == "Reports":
        st.info("The reports screen will be connected after we verify the admin database queries.")
    elif page == "Manage Students":
        st.info("Student management screen.")
    elif page == "Manage Tutors":
        st.info("Tutor management screen.")
    elif page == "Session Requests":
        st.info("Request management screen.")


# ---------------- MAIN APP ----------------
if not st.session_state.logged_in:
    login_screen()

else:
    sidebar()

    current_page = st.session_state.page
    role = st.session_state.user.get("role", "Student")

    if current_page == "Dashboard":
        dashboard()

    elif current_page == "Find a Tutor":
        find_tutor()

    elif current_page == "Request Session":
        request_session()

    elif current_page == "My Sessions":
        my_sessions()

    elif current_page == "My Availability":
        my_availability()

    elif current_page == "Feedback":
        feedback_page()

    elif current_page == "Student Feedback":
        feedback_page()

    elif current_page == "Session Requests":
        session_requests()

    else:
        admin_page(current_page)