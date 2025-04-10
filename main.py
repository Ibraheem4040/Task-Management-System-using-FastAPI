from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import google.oauth2.id_token
from google.auth.transport import requests
from google.cloud import firestore
import starlette.status as status
from datetime import datetime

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
    print(user_token)
    if not user_token:
        return RedirectResponse("/")
    
    board_ref = firestore_db.collection("boards").document(board_id)
    board = board_ref.get()
    
    can_see = user_token["user_id"] in board.to_dict().get("members", []) or user_token["user_id"] == board.to_dict().get("owner_id", None)
    if not board.exists or not can_see:
        return RedirectResponse("/")
    
    board_data = board.to_dict()
    owner = firestore_db.collection("users").document(board_data["owner_id"]).get()
    
    return templates.TemplateResponse(
        "task-list.html",
        {
            "request": request,
            "board": board_data | {
                "id": board_id,
                "owner_email": owner.to_dict().get("email", "") if owner.exists else "Unknown"
            },
            "user_token": user_token
        }
    )
    
@app.get("/tasks", response_class=HTMLResponse)
async def task_list(request: Request):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    user_id = user_token["user_id"]
    boards = firestore_db.collection("boards") \
        .where("members", "array_contains", user_id).stream()

    tasks = []
    for board in boards:
        board_data = board.to_dict()
        board_id = board.id
        board_name = board_data.get("name", "Unnamed Board")

        task_docs = firestore_db.collection("boards").document(board_id).collection("tasks").stream()
        for task_doc in task_docs:
            task = task_doc.to_dict()
            task["id"] = task_doc.id
            task["board_id"] = board_id
            task["board_name"] = board_name
            tasks.append(task)

    return templates.TemplateResponse("task-list.html", {
        "request": request,
        "tasks": tasks,
        "user_token": user_token
    })

@app.get("/board/{board_id}/task/{task_id}", response_class=HTMLResponse)
async def task_details(request: Request, board_id: str, task_id: str):
    user_token = validateFirebaseToken(request.cookies.get("token"))
    if not user_token:
        return RedirectResponse("/")

    board_ref = firestore_db.collection("boards").document(board_id)
    board_doc = board_ref.get()

    if not board_doc.exists:
        return RedirectResponse("/")

    board_data = board_doc.to_dict()
    if user_token["user_id"] not in board_data.get("members", []) and user_token["user_id"] != board_data.get("owner_id"):
        return RedirectResponse("/")

    task_ref = board_ref.collection("tasks").document(task_id)
    task_doc = task_ref.get()

    if not task_doc.exists:
        return RedirectResponse("/")

    task_data = task_doc.to_dict()

    return templates.TemplateResponse("task-details.html", {
        "request": request,
        "task": task_data | {"id": task_id},
        "board_name": board_data.get("name", "Unnamed Board"),
        "user_token": user_token
    })
