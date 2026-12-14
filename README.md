# CMED Tutoring Hub

**BIS 698 – Group 5 | Central Michigan University**

## 1. Project Overview

The CMED Tutoring Hub is a web-based application developed to support peer tutoring within the College of Medicine.

The system connects students with tutors, allows students to request tutoring sessions, and provides tools for managing tutoring activities. It also includes role-based access for Students, Tutors, and Administrators.

The application is built using Python and Streamlit and connects to a MySQL database.

## 2. Main Features

### Student Features
- Student login and account registration
- Student dashboard
- Find available tutors
- Submit tutoring session requests
- Upload supporting files with tutoring requests
- View and track tutoring sessions
- Download session information as a PDF
- Submit feedback and ratings
- View feedback history

### Tutor Features
- Tutor login
- Tutor dashboard
- Manage tutoring availability
- View tutoring requests
- Manage tutoring sessions
- Review student feedback

### Administrator Features
- Administrator login
- Administrative dashboard
- View and manage system information
- Access administrative reports
- Monitor tutoring activities

## 3. Technology Stack

| Component | Technology |
|---|---|
| Programming Language | Python |
| Frontend | Streamlit |
| Database | MySQL |
| Database Connectivity | mysql-connector-python |
| Authentication | bcrypt |
| Session Persistence | itsdangerous and signed cookies |
| Environment Configuration | python-dotenv |
| Data Processing | Pandas |
| PDF Generation | ReportLab |
| Backend API | FastAPI |
| API Server | Uvicorn |
| Development Environment | Visual Studio Code |

## 4. Project Folder Structure

```text
CMED_Tutoring_Hub_Submission/
│
├── backend/
│   ├── .env
│   ├── api.py
│   ├── app.py
│   ├── create_admin.py
│   ├── db.py
│   ├── requirements.txt
│   ├── set_student_password.py
│   ├── set_tutor_passwords.py
│   └── request_uploads/
│
├── request_uploads/
│
├── streamlit_app.py
├── CMED_streamlit_app_with_feedback.py
├── streamlit_app_backup.py
├── requirements.txt
└── README.md
```

The `request_uploads` folders are used for uploaded supporting documents. The application creates the root upload folder automatically if it does not exist.

## 5. System Requirements

Before running the application, make sure the following are installed:

- Python 3.10 or later
- MySQL database access
- Visual Studio Code or another Python IDE
- Internet or network access to the configured MySQL server

## 6. Installation and Setup

### Step 1: Extract the Project

Extract the submitted ZIP file to your computer.

Open the extracted project folder in Visual Studio Code.

### Step 2: Open the Terminal

In Visual Studio Code, select:

**Terminal → New Terminal**

Make sure the terminal is opened in the project root directory.

### Step 3: Create a Virtual Environment

Run:

```powershell
python -m venv .venv
```

### Step 4: Activate the Virtual Environment

For Windows PowerShell:

```powershell
.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy RemoteSigned
```

Then activate the environment again:

```powershell
.venv\Scripts\Activate.ps1
```

### Step 5: Install Dependencies

Run:

```powershell
python -m pip install --upgrade pip
```

Then install the required packages:

```powershell
python -m pip install -r requirements.txt
```

Wait until the installation is complete.

## 7. Environment Configuration

The application uses environment variables for database connectivity and session persistence.

### Database Configuration

The database configuration is maintained in:

```text
backend/.env
```

The file contains the database connection settings:

```env
DB_HOST=your_mysql_host
DB_PORT=3306
DB_USER=your_mysql_username
DB_PASSWORD=your_mysql_password
DB_NAME=your_database_name
```

Use the database credentials supplied with the project or the credentials authorized by the database administrator.

### Session Persistence Configuration

The main Streamlit application reads the cookie secret from the project root `.env` file.

Create a file named `.env` in the project root if it is not already present:

```env
COOKIE_SECRET=your_secure_random_secret
```

Use a strong random secret. Do not share it publicly.

**Note:** The database settings and cookie secret are read from their respective `.env` locations. Keep the configuration files in the correct folders.

## 8. Running the Application

After completing the installation and configuration steps, run the following command from the project root:

```powershell
python -m streamlit run streamlit_app.py
```

Streamlit will start the application and display a local URL in the terminal.

Open the URL in your web browser.

The default local address is:

```text
http://localhost:8501
```

If port 8501 is already in use, run:

```powershell
python -m streamlit run streamlit_app.py --server.port 8503
```

Then open:

```text
http://localhost:8503
```

## 9. Test Login Credentials

The following accounts are provided for instructor testing.

| User Role | Email Address | Password |
|---|---|---|
| Student | aisha.khan@cmed.edu | Cmed@123 |
| Tutor | aditya.kulkarni@cmed.edu | Cmed@123 |
| Administrator | admin@cmed.edu | Cmedadmin@123 |

### Testing Instructions

1. Start the application using the command provided above.
2. Open the application in your browser.
3. Enter the email address and password for the required account.
4. Click **Sign In**.
5. Verify that the correct dashboard and role-specific features are available.

These credentials are provided for testing the three different user roles.

## 10. Database Information

The application uses a MySQL database to store and retrieve system information.

The database supports the application's student, tutor, administrator, tutoring request, tutoring session, availability, and feedback functionality.

The application connects to the configured MySQL database through the database connection functions in `backend/db.py`.

A working database connection is required to use the application's login and database-connected features.

The instructor should use the authorized database connection settings provided with the project.

## 11. Important Notes

- Keep the project folder structure unchanged.
- Ensure the MySQL database is accessible before starting the application.
- Keep the `.env` configuration files in their required locations.
- Install all dependencies before running the application.
- Do not run password-reset scripts unless a password reset is specifically required.
- Keep uploaded request documents in the application's designated upload folder.
- Use the provided test accounts to check the Student, Tutor, and Administrator roles.
- Do not share database passwords or application secrets with unauthorized individuals.

## 12. Project Submission

The submitted ZIP file contains the CMED Tutoring Hub application, backend files, database connectivity code, dependency files, and project documentation.

### Submission Checklist

- Complete project source code
- Streamlit application
- Backend database connectivity files
- Requirements files
- Environment configuration files
- README setup and execution instructions
- Student test account
- Tutor test account
- Administrator test account

## 13. Project Information

**Project:** CMED Tutoring Hub  
**Course:** BIS 698  
**Group:** Group 5  
**University:** Central Michigan University  
**Application:** Python and Streamlit  
**Database:** MySQL

---

**CMED Tutoring Hub**

*Learn together. Go further.*

## Quick Start for Instructor (Windows)

1. Extract the complete ZIP folder.
2. Make sure Python 3.10, 3.11, 3.12, or 3.13 is installed. Internet access is needed the first time to install Python packages.
3. Double-click `start_cmed.cmd` in the extracted `CMED-File` folder.
4. The launcher creates a local virtual environment, installs `requirements.txt`, checks the configured MySQL connection, and starts the Streamlit application.
5. Keep the black Command Prompt window open while using the website. Press `Ctrl+C` in that window to stop it.

The launcher starts the Streamlit source file `streamlit_app.py`. It uses the existing `backend/db.py` module and the database settings in `backend/.env`. The root `.env` contains the cookie secret used by the Streamlit login persistence feature.

### Database access requirement

The application connects to the existing configured MySQL server; it does not create or host a MySQL server locally. The instructor's computer must be able to reach that same server over the network (including any required university VPN/firewall access), and the database account in `backend/.env` must remain valid and authorized. The launcher performs a connection test before starting. If that test fails, the website may open but database-backed login and features will not work until connectivity is restored.

### Keep configuration private

`backend/.env` contains live database connection credentials and the root `.env` contains the login cookie secret. Share this ZIP only with the intended instructor through an approved secure channel. If these credentials should not be distributed, ask the database administrator to issue instructor-specific credentials before submission.

### Project contents

This submission keeps the Streamlit application, backend source, request upload folder, dependency files, project documentation, and existing project assets. Local development-only folders (`.venv`, `node_modules`, `.git`, and Python cache files) are excluded because the launcher rebuilds the Python environment on the instructor's computer.
