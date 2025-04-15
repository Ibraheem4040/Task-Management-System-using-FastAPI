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
async def root(request: Request, ):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    boards = []
    
    error = request.query_params.get("error")

    if user_token:
        owner_boards = (
            firestore_db.collection("boards")
            .where("owner_id", "==", user_token["user_id"])
            .stream()
        )

        member_boards = (
            firestore_db.collection("boards")
            .where("members", "array_contains", user_token["user_id"])
            .stream()
        )

        boards = [
            *[doc.to_dict() | {"id": doc.id} for doc in owner_boards],
            *[doc.to_dict() | {"id": doc.id} for doc in member_boards],
        ]

        # Get owner emails
        for board in boards:
            owner = firestore_db.collection("users").document(board["owner_id"]).get()
            if owner.exists:
                board["owner_email"] = owner.to_dict().get("email", "")

    return templates.TemplateResponse(
        "main.html", {"request": request, "user_token": user_token, "boards": boards, "error": error }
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
        "tasks": [],
    }

    # Board and user document create if not exists
    board_ref = firestore_db.collection("boards").document()
    board_ref.set(board_data)

    user_ref = firestore_db.collection("users").document(user_token["user_id"])
    if not user_ref.get().exists:
        user_ref.set({"email": user_token["email"], "created_at": datetime.now()})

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
    if user_id not in board_data.get("members", []) and user_id != board_data.get(
        "owner_id"
    ):
        return RedirectResponse("/")

    # Get tasks
    tasks = []
    tasks_ref = board_ref.collection("tasks").stream()
    users_ref = firestore_db.collection("users")
    for task_doc in tasks_ref:
        task = task_doc.to_dict()
        task["id"] = task_doc.id
        assigned_user = users_ref.document(task_doc.to_dict().get("assigned_to")).get() if task.get("assigned_to","") else None
        
        task["assigned_to"] = {
            "id": assigned_user.id,
            "email": assigned_user.to_dict().get("email", None)
        } if assigned_user else {
            "id": None, "email": None
        }
        tasks.append(task)

    
    owner = firestore_db.collection("users").document(board_data["owner_id"]).get()
    
   # Get all users from Firestore
    available_users_docs = firestore_db.collection("users").get()
    available_users_list = [{"id": user.id, **user.to_dict()} for user in available_users_docs]

    
    board_ref = firestore_db.collection("boards").document(board_id)
    board_data = board_ref.get().to_dict()

    owner_id = board_data["owner_id"]
    member_ids = board_data.get("members", [])
    
    print(available_users_list)

    # Filter out owner and members
    filtered_users = [
        user for user in available_users_list 
        if user["id"] != owner_id and user["id"] not in member_ids
    ]

    
    tasks_ref = board_ref.collection("tasks")
    total_tasks = 0
    active_tasks = 0
    completed_tasks = 0
    
    for task in tasks_ref.stream():
        total_tasks += 1
        if task.to_dict().get("completed", False):
            completed_tasks += 1
        else:
            active_tasks += 1

    return templates.TemplateResponse(
        "board-details.html",
        {
            "request": request,
            "board": board_data
            | {
                "id": board_id,
                "owner_email": (
                    owner.to_dict().get("email", "") if owner.exists else "Unknown"
                ),
            },
            "tasks": tasks,
            "user_token": user_token,
            "rename_error": request.query_params.get("rename_error", "").replace("+", " "),
            "available_users": filtered_users,
            "total_tasks": total_tasks,
            "active_tasks": active_tasks,
            "completed_tasks": completed_tasks
        },
        
    )


# new task creation route
@app.post("/board/{board_id}/create-task", response_class=RedirectResponse)
async def create_task(request: Request, board_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    form = await request.form()
    title = form["title"].strip()

    board_ref = firestore_db.collection("boards").document(board_id)
    existing_tasks = board_ref.collection("tasks").where("title", "==", title).get()

    if existing_tasks:
        return RedirectResponse(
            f"/board/{board_id}?error=Task+with+this+title+already+exists",
            status_code=status.HTTP_302_FOUND
        )

    task_data = {
        "title": title,
        "description": form["description"],
        "due_date": datetime.strptime(form["due_date"], "%Y-%m-%d"),
        "created_at": datetime.now(),
        "completed": False,
        "created_by": user_token["user_id"],
        "assigned_to": [],
    }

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
    if user_id not in board_data.get("members", []) and user_id != board_data.get(
        "owner_id"
    ):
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
                "owner_email": (
                    owner.to_dict().get("email", "") if owner.exists else "Unknown"
                ),
            },
            "task": task_data
            | {
                "id": task_id,
                "due_date": task_data.get("due_date", datetime.now()),
                "created_at": task_data.get("created_at", datetime.now()),
                "completed": task_data.get("completed", False),
                "completed_at": task_data.get("completed_at", None),
            },
            "user_token": user_token,
        },
    )


@app.post(
    "/board/{board_id}/task/{task_id}/toggle-status", response_class=RedirectResponse
)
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

    if (
        user_id not in board_data.get("members", [])
        and user_id != board_data["owner_id"]
    ):
        return RedirectResponse("/")

    form = await request.form()
    completed = "completed" in form 

    # Prepare update data
    update_data = {"completed": completed}

    if completed:
        update_data["completed_at"] = datetime.now()
    else:
        update_data["completed_at"] = DELETE_FIELD

    task_ref = board_ref.collection("tasks").document(task_id)
    task_ref.update(update_data)

    return RedirectResponse(f"/board/{board_id}", status_code=status.HTTP_302_FOUND)


# Add member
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
    users_ref = firestore_db.collection("users").where("email", "==", email).limit(1)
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
        return RedirectResponse(f"/board/{board_id}?error=User+already+a+member")

    # Update board members
    board_ref.update({"members": firestore.ArrayUnion([user_id])})

    return RedirectResponse(f"/board/{board_id}?success=Member+added+successfully", status.HTTP_302_FOUND)


# template helper
def get_member_email(member_id: str):
    user_ref = firestore_db.collection("users").document(member_id)
    user = user_ref.get()
    return user.to_dict().get("email", "Unknown") if user.exists else "Unknown"


templates.env.globals["get_member_email"] = get_member_email


# Edit Task Page
@app.get("/board/{board_id}/task/{task_id}/edit", response_class=HTMLResponse)
async def edit_task_page(request: Request, board_id: str, task_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    # try:
    board_ref = firestore_db.collection("boards").document(board_id)
    board = board_ref.get()
    
    if not board.exists:
        return RedirectResponse("/?error=Board+not+found")
        
    board_data = board.to_dict()

    if not (user_token["user_id"] in board_data.get("members", []) or user_token["user_id"] == board_data.get("owner_id", "")):
        return RedirectResponse("/?error=Unauthorized+access")

    task_ref = board_ref.collection("tasks").document(task_id)
    task = task_ref.get()
    
    if not task.exists:
        return RedirectResponse(f"/board/{board_id}?error=Task+not+found")

    # get all member for assignment
    members = board_data.get("members", [])
    member_emails = {
        member_id: get_member_email(member_id) 
        for member_id in members
        if member_id != board_data["owner_id"]
    }
    
    print(member_emails)

    return templates.TemplateResponse(
        "edit-task.html",
        {
            "request": request,
            "board": board_data | {"id": board_id},
            "task": task.to_dict() | {"id": task_id}, 
            "member_emails": member_emails,
            "user_token": user_token
        }
    )

    
# Update Task
@app.post("/board/{board_id}/task/{task_id}/update", response_class=RedirectResponse)
async def update_task(request: Request, board_id: str, task_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    
    board = firestore_db.collection("boards").document(board_id).get()
    if not board:
        return RedirectResponse(f"/board/{board_id}", status.HTTP_302_FOUND)
    
    if not (user_token or user_token["user_id"] in get_board_members(board_id) or user_token["user_id"] == board["owner_id"]):
        return RedirectResponse(f"/board/{board_id}", status.HTTP_302_FOUND)
    
    form = await request.form()
    
    print(form)
    
    try:
        task_data = {
            "title": form["title"],
            "description": form["description"],
            "due_date": datetime.strptime(form["due_date"], "%Y-%m-%d"),
            "assigned_to": form["assigned_to"]
        }
    except ValueError:
        return RedirectResponse(f"/board/{board_id}/task/{task_id}/edit?error=Invalid+date+format")
    
    # Update task document directly
    task_ref = firestore_db.collection("boards").document(board_id) \
                          .collection("tasks").document(task_id)
    
    task_ref.update(task_data)
    
    return RedirectResponse(
        f"/board/{board_id}?success=Task+updated", 
        status_code=status.HTTP_302_FOUND
    )

# Delete Task
@app.post("/board/{board_id}/task/{task_id}/delete", response_class=RedirectResponse)
async def delete_task(request: Request, board_id: str, task_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not (user_token or user_token["user_id"] in get_board_members(board_id) or user_token["user_id"] == board_id["owner_id"]):
        return RedirectResponse(f"/board/{board_id}", status.HTTP_302_FOUND)


    firestore_db.collection("boards").document(board_id).collection("tasks").document(
        task_id
    ).delete()

    return RedirectResponse(
        f"/board/{board_id}?success=Task+deleted", status_code=status.HTTP_302_FOUND
    )


# Helper function
def get_board_members(board_id: str) -> list:
    board = firestore_db.collection("boards").document(board_id).get()
    return board.to_dict().get("members", []) if board.exists else []


@app.post("/board/{board_id}/rename", response_class=RedirectResponse)
async def rename_board(request: Request, board_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")
    
    try:
        form = await request.form()
        new_name = form.get("new_name", "").strip()
        
        if not new_name:
            raise ValueError("Board name cannot be empty")
        
        board_ref = firestore_db.collection("boards").document(board_id)
        board = board_ref.get()
        
        if not board.exists:
            return RedirectResponse("/?error=Board+not+found")
        
        if user_token["user_id"] != board.to_dict().get("owner_id"):
            return RedirectResponse(f"/board/{board_id}?error=Unauthorized")
        
        board_ref.update({"name": new_name})
        
        # 303
        return RedirectResponse(
            f"/board/{board_id}?success=Board+renamed",
            status_code=status.HTTP_303_SEE_OTHER
        )
    
    except ValueError as e:
        return RedirectResponse(f"/board/{board_id}?rename_error={str(e)}")
    except Exception as e:
        print(f"Rename error: {str(e)}")
        return RedirectResponse(f"/board/{board_id}?rename_error=Internal+error", status_code=status.HTTP_302_FOUND)
    


@app.post("/board/{board_id}/remove-member/{member_id}", response_class=RedirectResponse)
async def remove_member(request: Request, board_id: str, member_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    try:
        board_ref = firestore_db.collection("boards").document(board_id)
        board = board_ref.get()
        board_data = board.to_dict()
        
        if user_token["user_id"] != board_data.get("owner_id"):
            return RedirectResponse(f"/board/{board_id}?error=Unauthorized")
        
        
        board_ref.update({
            "members": firestore.ArrayRemove([member_id])
        })
        
        tasks_ref = board_ref.collection("tasks") \
            .where("assigned_to", "==", member_id)
        
        batch = firestore_db.batch()
        for task in tasks_ref.stream():
            task_ref = board_ref.collection("tasks").document(task.id)
            batch.update(task_ref, {
                "assigned_to": None,
            })
        
        batch.commit()
        
        return RedirectResponse(
            f"/board/{board_id}?success=Member+removed",
            status_code=status.HTTP_302_FOUND
        )
    
    except Exception as e:
        print(f"Remove member error: {str(e)}")
        return RedirectResponse(f"/board/{board_id}?error=Removal+failed")


@app.post("/board/{board_id}/delete", response_class=RedirectResponse)
async def delete_board(request: Request, board_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/", status_code=status.HTTP_302_FOUND)

    board_ref = firestore_db.collection("boards").document(board_id)
    board_doc = board_ref.get()

    if not board_doc.exists:
        return RedirectResponse("/", status_code=status.HTTP_302_FOUND)

    board_data = board_doc.to_dict()
    if board_data["owner_id"] != user_token["user_id"]:
        return RedirectResponse("/", status_code=status.HTTP_302_FOUND)

    # Check if board has any members other than the owner
    members = board_data.get("members", [])
    if len(members) > 1:
        return RedirectResponse(
            f"/?error=Board+has+members", status_code=status.HTTP_302_FOUND
        )

    tasks = board_ref.collection("tasks").stream()
    if any(True for _ in tasks):
        return RedirectResponse(
            f"/?error=Board+has+tasks", status_code=status.HTTP_302_FOUND
        )

    board_ref.delete()

    return RedirectResponse("/?success=Board+deleted", status_code=status.HTTP_302_FOUND)
