# 📝 Kanban Board Backend

A real-time **Kanban board API** built with **Django REST Framework, Django Channels, Redis, and JWT authentication**.  
Supports boards, columns, cards, audit logs, notifications, and real-time collaboration over WebSockets.  

---

## 🚀 Features
- **User Authentication** (JWT-based login/signup in one endpoint).  
- **Board, Column, and Card Management** with audit logging.  
- **Real-time collaboration** (WebSockets + Channels).  
- **Redis-powered presence tracking** (who’s online).  
- **Typing indicators, notifications, and mentions**.  
- **Optimistic concurrency** for card updates/moves.  

---

## ⚙️ Tech Stack
- Django 5.x  
- Django REST Framework  
- Django Channels (ASGI)  
- Redis (Pub/Sub + Presence)  
- SimpleJWT (Authentication)  

---

## 📦 Installation

```bash
# Clone repo
git clone <your_repo_url>


# Create venv
python -m venv venv
source venv/bin/activate   # Linux/Mac
venv\Scripts\activate      # Windows

# Install dependencies
pip install -r requirements.txt

# Run migrations
python manage.py migrate

# Create superuser (optional)
python manage.py createsuperuser

# Start Redis (local)
redis-server

# Run server
python manage.py runserver

#For WebSockets you need ASGI:

daphne -p 8000 INE_Assignment.asgi:application

POST /auth/

{
  "email": "test@example.com",
  "password": "strongpassword"
}

Response

{
  "user": { "id": 1, "email": "test@example.com" },
  "tokens": { "refresh": "xxx", "access": "yyy" },
  "created": true
}

All endpoints require Authorization: Bearer <access_token>.

Boards
GET /boards/ → List boards.
POST /boards/ → Create a board.

{"title": "My Project Board" }

Columns

POST /columns/

{ "board": 1, "title": "To Do", "order": 1 }

Cards

POST /cards/

{"title": "Fix bug", "description": "Login issue", "column": 1, "assignee": 2 }

Audit Logs

GET /boards/{board_id}/logs/

Notifications

GET /notifications/

###🔌 WebSocket Usage ###

Connect to:
ws://localhost:8000/ws/board/{board_id}/

Create Board
{ "title": "Project Alpha" }

Create Column
{ "board": 1, "title": "To Do", "order": 1 }

Create Card
{ "title": "Setup CI/CD", "description": "Use GitHub Actions", "column": 1, "assignee": 2 }

Move card
{"event":"move_card","card_id":"2","new_column_id":"2"}

Typing Start
{ "event": "typing_start", "card_id": 5 }

Server broadcasts updates in real-time to all connected users.
