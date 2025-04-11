from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import google.oauth2.id_token
from google.auth.transport import requests
from google.cloud import firestore
import starlette.status as status
from datetime import datetime
from google.cloud.firestore_v1 import DELETE_FIELD


app = FastAPI()
firestore_db = firestore.Client()
firebase_request_adapter = requests.Request()

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

def validateFirebaseToken(id_token):
    if not id_token:
        return None
    try:
        return google.oauth2.id_token.verify_firebase_token(
            id_token, firebase_request_adapter
        )
    except ValueError:
        return None

@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    boards = []
    
    if user_token:
        # Get boards where user is owner or member
        owner_boards = firestore_db.collection("boards") \
            .where("owner_id", "==", user_token["user_id"]) \
            .stream()
        
        member_boards = firestore_db.collection("boards") \
            .where("members", "array_contains", user_token["user_id"]) \
            .stream()
        
        boards = [
            *[doc.to_dict() | {"id": doc.id} for doc in owner_boards],
            *[doc.to_dict() | {"id": doc.id} for doc in member_boards]
        ]
        
        # Get owner emails
        for board in boards:
            owner = firestore_db.collection("users").document(board["owner_id"]).get()
            if owner.exists:
                board["owner_email"] = owner.to_dict().get("email", "")

    return templates.TemplateResponse(
        "main.html",
        {"request": request, "user_token": user_token, "boards": boards}
    )

@app.get("/create-board-page", response_class=HTMLResponse)
async def create_board_page(request: Request):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")
    return templates.TemplateResponse("add-board.html", {"request": request})

@app.post("/create-board", response_class=RedirectResponse)
async def create_board(request: Request):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")
    
    form = await request.form()
    board_data = {
        "name": form["board_name"],
        "owner_id": user_token["user_id"],
        "created_at": datetime.now(),
        "members": [],
        "tasks": []
    }
    
    # Create board and user document if not exists
    board_ref = firestore_db.collection("boards").document()
    board_ref.set(board_data)
    
    user_ref = firestore_db.collection("users").document(user_token["user_id"])
    if not user_ref.get().exists:
        user_ref.set({
            "email": user_token["email"],
            "created_at": datetime.now()
        })
    
    return RedirectResponse("/", status_code=status.HTTP_302_FOUND)


@app.get("/board/{board_id}", response_class=HTMLResponse)
async def board_details(request: Request, board_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    board_ref = firestore_db.collection("boards").document(board_id)
    board_doc = board_ref.get()
    
    if not board_doc.exists:
        return RedirectResponse("/")
    
    board_data = board_doc.to_dict()
    user_id = user_token["user_id"]
    
    # Check permissions
    if user_id not in board_data.get("members", []) and user_id != board_data.get("owner_id"):
        return RedirectResponse("/")

    # Get tasks
    tasks = []
    tasks_ref = board_ref.collection("tasks").stream()
    for task_doc in tasks_ref:
        task = task_doc.to_dict()
        task["id"] = task_doc.id
        tasks.append(task)

    # Get owner email
    owner = firestore_db.collection("users").document(board_data["owner_id"]).get()
    
    return templates.TemplateResponse(
        "board-details.html",
        {
            "request": request,
            "board": board_data | {
                "id": board_id,
                "owner_email": owner.to_dict().get("email", "") if owner.exists else "Unknown"
            },
            "tasks": tasks,
            "user_token": user_token
        }
    )

# Add new task creation route
@app.post("/board/{board_id}/create-task", response_class=RedirectResponse)
async def create_task(request: Request, board_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    form = await request.form()
    task_data = {
        "title": form["title"],
        "description": form["description"],
        "due_date": datetime.strptime(form["due_date"], "%Y-%m-%d"),
        "created_at": datetime.now(),
        "completed": False,
        "created_by": user_token["user_id"],
        "assigned_to": []
    }

    # Add task to board's tasks subcollection
    board_ref = firestore_db.collection("boards").document(board_id)
    board_ref.collection("tasks").add(task_data)

    return RedirectResponse(f"/board/{board_id}", status_code=status.HTTP_302_FOUND)


@app.get("/board/{board_id}/task/{task_id}", response_class=HTMLResponse)
async def task_details(request: Request, board_id: str, task_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    # Get board reference and validate access
    board_ref = firestore_db.collection("boards").document(board_id)
    board_doc = board_ref.get()
    
    if not board_doc.exists:
        return RedirectResponse("/")
    
    board_data = board_doc.to_dict()
    user_id = user_token["user_id"]
    
    # Check permissions
    if user_id not in board_data.get("members", []) and user_id != board_data.get("owner_id"):
        return RedirectResponse("/")

    # Get task details
    task_ref = board_ref.collection("tasks").document(task_id)
    task_doc = task_ref.get()
    
    if not task_doc.exists:
        return RedirectResponse(f"/board/{board_id}")

    task_data = task_doc.to_dict()

    # Get owner email
    owner = firestore_db.collection("users").document(board_data["owner_id"]).get()
    
    return templates.TemplateResponse(
        "task-details.html",
        {
            "request": request,
            "board": {
                "id": board_id,
                "name": board_data.get("name", "Unnamed Board"),
                "owner_email": owner.to_dict().get("email", "") if owner.exists else "Unknown"
            },
            "task": task_data | {
                "id": task_id,
                "due_date": task_data.get("due_date", datetime.now()),
                "created_at": task_data.get("created_at", datetime.now()),
                "completed": task_data.get("completed", False),
                "completed_at": task_data.get("completed_at", None)
            },
            "user_token": user_token
        }
    )
    


@app.post("/board/{board_id}/task/{task_id}/toggle-status", response_class=RedirectResponse)
async def toggle_task_status(request: Request, board_id: str, task_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")
    
    # Verify board access
    board_ref = firestore_db.collection("boards").document(board_id)
    board = board_ref.get()
    
    if not board.exists:
        return RedirectResponse("/")
    
    board_data = board.to_dict()
    user_id = user_token["user_id"]
    
    if user_id not in board_data.get("members", []) and user_id != board_data["owner_id"]:
        return RedirectResponse("/")

    # Get current completion status from form
    form = await request.form()
    completed = "completed" in form  # Checkbox returns 'on' when checked
    
    # Prepare update data
    update_data = {
        "completed": completed
    }
    
    if completed:
        update_data["completed_at"] = datetime.now()
    else:
        update_data["completed_at"] = DELETE_FIELD
    
    # Update task in Firestore
    task_ref = board_ref.collection("tasks").document(task_id)
    task_ref.update(update_data)
    
    return RedirectResponse(f"/board/{board_id}", status_code=status.HTTP_302_FOUND)    


# Add after board_details route
@app.post("/board/{board_id}/add-member", response_class=RedirectResponse)
async def add_member(request: Request, board_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")
    
    form = await request.form()
    email = form.get("email", "").strip().lower()
    
    # Get board and verify ownership
    board_ref = firestore_db.collection("boards").document(board_id)
    board_doc = board_ref.get()
    
    if not board_doc.exists:
        return RedirectResponse("/")
    
    board_data = board_doc.to_dict()
    
    # Authorization check
    if user_token["user_id"] != board_data.get("owner_id"):
        return RedirectResponse(f"/board/{board_id}")
    
    # Find user by email
    users_ref = firestore_db.collection("users") \
        .where("email", "==", email) \
        .limit(1)
    users = users_ref.get()
    
    if not users:
        return RedirectResponse(
            f"/board/{board_id}?error=User+with+this+email+not+found"
        )
    
    user_id = users[0].id
    
    # Prevent adding owner
    if user_id == board_data["owner_id"]:
        return RedirectResponse(
            f"/board/{board_id}?error=Cannot+add+board+owner+as+member"
        )
    
    # Check if already member
    if user_id in board_data.get("members", []):
        return RedirectResponse(
            f"/board/{board_id}?error=User+already+a+member"
        )
    
    # Update board members
    board_ref.update({
        "members": firestore.ArrayUnion([user_id])
    })
    
    return RedirectResponse(
        f"/board/{board_id}?success=Member+added+successfully"
    )

# Add template helper (put near top of file)
def get_member_email(member_id: str):
    user_ref = firestore_db.collection("users").document(member_id)
    user = user_ref.get()
    return user.to_dict().get("email", "Unknown") if user.exists else "Unknown"

templates.env.globals["get_member_email"] = get_member_email



# @app.get("/tasks", response_class=HTMLResponse)
# async def task_list(request: Request):
#     user_token = validateFirebaseToken(request.cookies.get("token"))
#     if not user_token:
#         return RedirectResponse("/")

#     user_id = user_token["user_id"]
#     boards = firestore_db.collection("boards") \
#         .where("members", "array_contains", user_id).stream()

#     tasks = []
#     for board in boards:
#         board_data = board.to_dict()
#         board_id = board.id
#         board_name = board_data.get("name", "Unnamed Board")

#         task_docs = firestore_db.collection("boards").document(board_id).collection("tasks").stream()
#         for task_doc in task_docs:
#             task = task_doc.to_dict()
#             task["id"] = task_doc.id
#             task["board_id"] = board_id
#             task["board_name"] = board_name
#             tasks.append(task)

#     return templates.TemplateResponse("task-list.html", {
#         "request": request,
#         "tasks": tasks,
#         "user_token": user_token
#     })

# @app.get("/board/{board_id}/task/{task_id}", response_class=HTMLResponse)
# async def task_details(request: Request, board_id: str, task_id: str):
#     user_token = validateFirebaseToken(request.cookies.get("token"))
#     if not user_token:
#         return RedirectResponse("/")

#     board_ref = firestore_db.collection("boards").document(board_id)
#     board_doc = board_ref.get()

#     if not board_doc.exists:
#         return RedirectResponse("/")

#     board_data = board_doc.to_dict()
#     if user_token["user_id"] not in board_data.get("members", []) and user_token["user_id"] != board_data.get("owner_id"):
#         return RedirectResponse("/")

#     task_ref = board_ref.collection("tasks").document(task_id)
#     task_doc = task_ref.get()

#     if not task_doc.exists:
#         return RedirectResponse("/")

#     task_data = task_doc.to_dict()

#     return templates.TemplateResponse("task-details.html", {
#         "request": request,
#         "task": task_data | {"id": task_id},
#         "board_name": board_data.get("name", "Unnamed Board"),
#         "user_token": user_token
#     })
