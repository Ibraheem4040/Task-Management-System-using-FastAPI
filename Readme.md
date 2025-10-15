Task Management System (FastAPI + Firebase + Firestore)

This is a multi-user Task Management Web Application built with FastAPI, Firebase Authentication, and Google Firestore.
It allows users to create, manage, and collaborate on task boards — similar to Trello — with authentication and data persistence in Firestore.

🚀 Features
🔑 Authentication

Login and logout implemented via firebase-login.js (Firebase Auth only).

Logged-in users can access their own task boards and shared boards.

🧩 Firestore Collections

Users → Can create or join task boards.

Task Boards → Contain multiple tasks and members.

Tasks → Contain title, due date, completion status, and assigned users.

🛠️ Functionalities

Create, view, and delete task boards (only the board creator can delete).

Add and remove users from boards.

Add, edit, and delete tasks within boards.

Mark tasks as completed (with timestamp).

Highlight unassigned tasks in red.

Real-time task counters (active, complete, total).

UI built for simplicity and clarity.

📁 Project Structure
Assignment02/
│
├── static/
│   ├── firebase-login.js       # Handles Firebase authentication
│   └── styles.css              # UI styling
│
├── templates/
│   ├── add-board.html          # Add a new task board
│   ├── board-details.html      # View and manage a specific board
│   ├── edit-task.html          # Edit existing tasks
│   ├── main.html               # Dashboard and board list
│   └── task-details.html       # View task details
│
├── task_venv/                  # Virtual environment (local)
│
└── main.py                 

⚙️ Setup Instructions
1️⃣ Create and Activate Virtual Environment
python -m venv task_venv


Windows:

task_venv\Scripts\activate.bat

Install Dependencies
pip install -r requirements.txt

3️⃣ Run the FastAPI Server
python main.py

4️⃣ Access the App

Open your browser at:
👉 http://127.0.0.1:8000