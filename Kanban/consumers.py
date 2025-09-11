import redis
import re
from datetime import datetime
from channels.generic.websocket import AsyncJsonWebsocketConsumer
from django.utils import timezone
from asgiref.sync import sync_to_async
from .models import Card, AuditLog, Notification, Board, Column, CustomUser
from .serializers import CardSerializer, ColumnSerializer, BoardSerializer
from Kanban import models

r = redis.from_url("redis://localhost:6379")  # update with Upstash if needed


class BoardConsumer(AsyncJsonWebsocketConsumer):
    async def connect(self):
        self.board_id = self.scope["url_route"]["kwargs"]["board_id"]
        self.group_name = f"board_{self.board_id}"
        self.user = self.scope["user"]

        # Verify board access
        try:
            board = await sync_to_async(Board.objects.get)(id=self.board_id)
            # Add permission check here if needed
        except Board.DoesNotExist:
            await self.close()
            return

        # Join board group
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

        if self.user.is_authenticated:
            # Mark user online (Presence)
            r.sadd(f"board:{self.board_id}:online", str(self.user.id))
            
            # Set user info with timestamp
            user_data = {
                'id': self.user.id,
                'email': self.user.email,
                'first_name': self.user.first_name,
                'last_name': self.user.last_name,
                'joined_at': datetime.now().isoformat()
            }
            r.hset(f"board:{self.board_id}:user:{self.user.id}", mapping=user_data)
            r.expire(f"board:{self.board_id}:user:{self.user.id}", 3600)  # 1 hour expiry

            # Broadcast updated presence
            await self.broadcast_presence_update()

            # Send initial state
            await self.send_initial_state()

    async def disconnect(self, close_code):
        if self.user.is_authenticated:
            # Remove user from online set
            r.srem(f"board:{self.board_id}:online", str(self.user.id))
            
            # Clean up typing indicators
            r.delete(f"board:{self.board_id}:typing:{self.user.id}")
            
            # Remove user data
            r.delete(f"board:{self.board_id}:user:{self.user.id}")
            
            # Broadcast updated presence
            await self.broadcast_presence_update()
            
            # Broadcast typing stop for all cards this user was typing on
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "broadcast_typing_cleanup",
                    "user_id": self.user.id,
                },
            )

        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive_json(self, content, **kwargs):
        try:
            event = content.get("event")
            
            # Resolve the lazy user object to get actual CustomUser instance
            user = self.scope['user']
            if hasattr(user, '_wrapped'):
                user = user._wrapped
            
            # Check if user is authenticated
            if not user.is_authenticated:
                print(f"Received WebSocket event: {event} from unauthenticated user")
                await self.send_json({
                    "event": "error", 
                    "message": "Authentication required"
                })
                return
                
            print(f"Received WebSocket event: {event} from user {user.id}")

            if event == "create_board":
                await self.create_board(content, user)
            elif event == "create_column":
                await self.create_column(content, user)
            elif event == "move_card":
                await self.move_card(content, user)
            elif event == "update_card":
                await self.update_card(content, user)
            elif event == "create_card":
                await self.create_card(content, user)
            elif event == "typing_start":
                await self.typing_start(content, user)
            elif event == "typing_stop":
                await self.typing_stop(content, user)
            elif event == "request_presence":
                await self.broadcast_presence_update()
            elif event == "send_notification":
                await self.send_notification(content)
            else:
                await self.send_json({"event": "error", "message": f"Unknown event: {event}"})
        
        except Exception as e:
            print(f"WebSocket receive error: {e}")
            await self.send_json({"event": "error", "message": "Failed to process message"})

    # -------------------------------
    # Initial State
    async def send_initial_state(self):
        """Send initial board state to newly connected user"""
        try:
            # Get all cards for this board
            cards = await sync_to_async(list)(
                Card.objects.filter(column__board_id=self.board_id).select_related('assignee', 'column')
            )
            serialized_cards = [CardSerializer(card).data for card in cards]
            
            await self.send_json({
                "event": "initial_state",
                "cards": serialized_cards,
                "board_id": self.board_id
            })
        except Exception as e:
            print(f"Error sending initial state: {e}")

    # -------------------------------
    # Presence Management
    async def broadcast_presence_update(self):
        """Broadcast updated presence to all users in the board"""
        try:
            online_user_ids = [int(uid) for uid in r.smembers(f"board:{self.board_id}:online")]
            
            # Get user details for online users
            online_users = []
            for user_id in online_user_ids:
                try:
                    user_data = r.hgetall(f"board:{self.board_id}:user:{user_id}")
                    if user_data:
                        # Convert bytes to strings
                        user_info = {k.decode() if isinstance(k, bytes) else k: 
                                   v.decode() if isinstance(v, bytes) else v 
                                   for k, v in user_data.items()}
                        online_users.append(user_info)
                except Exception as redis_error:
                    print(f"Redis error getting user data for {user_id}: {redis_error}")
                    continue

            await self.channel_layer.group_send(
                self.group_name,
                {"type": "presence_update", "online_users": online_users},
            )
        except Exception as e:
            print(f"Error broadcasting presence: {e}")

    async def presence_update(self, event):
        await self.send_json({"event": "presence", "online_users": event["online_users"]})

    # -------------------------------
    # Typing Indicators
    async def typing_start(self, content, user):
        card_id = content.get("card_id")
        if not card_id:
            return

        try:
            # Store typing state in Redis with TTL
            typing_key = f"board:{self.board_id}:typing:{user.id}"
            r.hset(typing_key, f"card:{card_id}", "typing")
            r.expire(typing_key, 30)  # Auto-expire after 30 seconds

            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "broadcast_typing",
                    "user_id": user.id,
                    "username": user.email,  # Use email since CustomUser doesn't have username
                    "card_id": card_id,
                    "status": "start",
                },
            )
        except Exception as e:
            print(f"Error handling typing start: {e}")

    async def typing_stop(self, content, user):
        card_id = content.get("card_id")
        if not card_id:
            return

        try:
            # Remove typing state
            typing_key = f"board:{self.board_id}:typing:{user.id}"
            r.hdel(typing_key, f"card:{card_id}")

            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "broadcast_typing",
                    "user_id": user.id,
                    "username": user.email,  # Use email since CustomUser doesn't have username
                    "card_id": card_id,
                    "status": "stop",
                },
            )
        except Exception as e:
            print(f"Error handling typing stop: {e}")

    async def broadcast_typing(self, event):
        # Don't send typing indicators back to the sender
        if event["user_id"] != self.user.id:
            await self.send_json({
                "event": "typing",
                "user_id": event["user_id"],
                "username": event["username"],
                "card_id": event["card_id"],
                "status": event["status"],
            })

    async def broadcast_typing_cleanup(self, event):
        """Clean up typing indicators when user disconnects"""
        if event["user_id"] != self.user.id:
            await self.send_json({
                "event": "typing_cleanup",
                "user_id": event["user_id"],
            })

# Create Board
    async def create_board(self, content, user):
        """Handles the creation of a new board."""
        try:
            title = content.get("title", "").strip()
            if not title:
                await self.send_json({
                    "event": "BoardCreateFailed",
                    "reason": "Title is required to create a new board."
                })
                return

            board = await sync_to_async(Board.objects.create)(
                title=title,
                owner=user
            )

            # Audit log
            await sync_to_async(AuditLog.objects.create)(
                board=board,
                user=user,
                action="BoardCreated",
                details={
                    "board_id": board.id,
                    "title": title
                },
            )

            board_data = BoardSerializer(board).data
            await self.send_json({
                "event": "BoardCreated",
                "board": board_data,
            })

        except Exception as e:
            print(f"Error creating board: {e}")
            await self.send_json({
                "event": "BoardCreateFailed",
                "reason": "Internal server error"
            })


    # -------------------------------
    # Create Column
    async def create_column(self, content, user):
        """Handles the creation of a new column for a board."""
        try:
            board_id = content.get("board_id")
            title = content.get("title", "").strip()
            order = content.get("order")

            if not all([board_id, title]):
                await self.send_json({
                    "event": "ColumnCreateFailed",
                    "reason": "Board ID and title are required"
                })
                return

            try:
                board = await sync_to_async(Board.objects.get)(id=board_id)
            except Board.DoesNotExist:
                await self.send_json({
                    "event": "ColumnCreateFailed",
                    "reason": "Board not found"
                })
                return

            # if you want permission check -> implement board.is_member(user)
            # skipping for now

            # Find the next available order if not provided
            if order is None:
                max_order = await sync_to_async(board.columns.aggregate)(max_order=models.Max('order'))
                order = (max_order.get('max_order') or 0) + 1

            column = await sync_to_async(Column.objects.create)(
                board=board,
                title=title,
                order=order,
            )

            # Audit log
            await sync_to_async(AuditLog.objects.create)(
                board=board,
                user=user,
                action="ColumnCreated",
                details={
                    "column_id": column.id,
                    "title": title
                },
            )

            # Broadcast to all users in the board group
            column_data = ColumnSerializer(column).data
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "broadcast_column_created",
                    "column": column_data,
                    "created_by": user.email,
                },
            )

        except Exception as e:
            print(f"Error creating column: {e}")
            await self.send_json({
                "event": "ColumnCreateFailed",
                "reason": "Internal server error"
            })


    async def broadcast_column_created(self, event):
        await self.send_json({
            "event": "ColumnCreated",
            "column": event["column"],
            "created_by": event["created_by"]
        })
        
    # -------------------------------
    # Create Card
    async def create_card(self, content, user):
        try:
            title = content.get("title", "").strip()
            description = content.get("description", "")
            column_id = content.get("column_id")
            assignee_id = content.get("assignee")

            if not title or not column_id:
                await self.send_json({
                    "event": "CardCreateFailed", 
                    "reason": "Title and column_id are required"
                })
                return

            # Get the column to validate it exists and belongs to the board
            try:
                column = await sync_to_async(Column.objects.get)(
                    id=column_id, 
                    board_id=self.board_id
                )
            except Column.DoesNotExist:
                await self.send_json({
                    "event": "CardCreateFailed", 
                    "reason": "Invalid column_id"
                })
                return

            # Validate assignee if provided
            assignee_user = None
            if assignee_id:
                try:
                    assignee_user = await sync_to_async(CustomUser.objects.get)(id=assignee_id)
                except CustomUser.DoesNotExist:
                    await self.send_json({
                        "event": "CardCreateFailed", 
                        "reason": "Invalid assignee"
                    })
                    return

            # Create the card
            card = await sync_to_async(Card.objects.create)(
                title=title,
                description=description,
                column=column,
                assignee=assignee_user,
            )

            # Audit log
            await sync_to_async(AuditLog.objects.create)(
                board_id=self.board_id,
                user=user,
                action="CardCreated",
                details={
                    "card_id": card.id,
                    "title": title,
                    "column_id": column_id,
                    "assignee_id": assignee_id
                },
            )

            # Handle mentions in description
            await self.process_mentions(card, description, user)

            # Create notification for assignee
            if assignee_user and assignee_user.id != user.id:
                await sync_to_async(Notification.objects.create)(
                    user=assignee_user,
                    type="card_assignment",
                    payload={
                        "card_id": card.id, 
                        "board_id": self.board_id,
                        "title": title,
                        "message": f"You have been assigned to card: {title}"
                    }
                )

            # Serialize card data
            card_data = {
                "id": card.id,
                "title": card.title,
                "description": card.description,
                "column_id": card.column.id,
                "assignee_id": card.assignee.id if card.assignee else None,
                "assignee_email": card.assignee.email if card.assignee else None,
                "order": card.order,
                "created_at": card.created_at.isoformat(),
                "updated_at": card.updated_at.isoformat(),
            }

            # Broadcast to all users
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "broadcast_card_created",
                    "card": card_data,
                    "created_by": user.email,
                },
            )

        except Exception as e:
            print(f"Error creating card: {e}")
            await self.send_json({
                "event": "CardCreateFailed", 
                "reason": "Internal server error"
            })

    # Add the missing broadcast handler
    async def broadcast_card_created(self, event):
        """Handle broadcasting card creation to all connected clients"""
        await self.send_json({
            "event": "CardCreated",
            "card": event["card"],
            "created_by": event["created_by"]
        })

    # -------------------------------
    # Move Card with Ephemeral Lock + Optimistic Updates
    async def move_card(self, content, user):
        card_id = content.get("card_id")
        new_column_id = content.get("new_column_id")
        expected_updated_at = content.get("expected_updated_at")

        if not all([card_id, new_column_id]):
            await self.send_json({
                "event": "CardMoveFailed", 
                "reason": "Missing required fields"
            })
            return

        # Ephemeral lock with 5-second expiry
        lock_key = f"card:{card_id}:lock"
        lock_acquired = r.set(lock_key, user.id, nx=True, ex=5)
        
        if not lock_acquired:
            current_lock_owner = r.get(lock_key)
            await self.send_json({
                "event": "CardMoveFailed", 
                "reason": "locked",
                "locked_by": current_lock_owner.decode() if current_lock_owner else "unknown"
            })
            return

        try:
            card = await sync_to_async(Card.objects.get)(id=card_id, column__board_id=self.board_id)
            old_column_id = card.column_id

            # Optimistic concurrency check
            if expected_updated_at and str(card.updated_at) != expected_updated_at:
                await self.send_json({
                    "event": "CardMoveConflict", 
                    "server_card": CardSerializer(card).data
                })
                return

            # Update card
            card.column_id = new_column_id
            card.updated_at = timezone.now()
            await sync_to_async(card.save)()

            # Audit log
            await sync_to_async(AuditLog.objects.create)(
                board_id=self.board_id,
                user=user,
                action="CardMoved",
                details={
                    "card_id": card_id,
                    "from_column": old_column_id,
                    "to_column": new_column_id
                },
            )

            # Broadcast to all users
            serialized_card = CardSerializer(card).data
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "broadcast_card_moved",
                    "card": serialized_card,
                    "moved_by": user.email,  # Use email instead of username
                    "from_column": old_column_id,
                    "to_column": new_column_id
                },
            )

        except Card.DoesNotExist:
            await self.send_json({
                "event": "CardMoveFailed", 
                "reason": "Card not found"
            })
        except Exception as e:
            print(f"Error moving card: {e}")
            await self.send_json({
                "event": "CardMoveFailed", 
                "reason": "Internal server error"
            })
        finally:
            r.delete(lock_key)

    async def broadcast_card_moved(self, event):
        await self.send_json({
            "event": "CardMoved", 
            "card": event["card"],
            "moved_by": event["moved_by"],
            "from_column": event["from_column"],
            "to_column": event["to_column"]
        })

    # -------------------------------
    # Update Card with Optimistic Locking
    async def update_card(self, content, user):
        card_id = content.get("card_id")
        updates = content.get("updates", {})
        expected_updated_at = content.get("expected_updated_at")

        if not card_id or not updates:
            await self.send_json({
                "event": "CardUpdateFailed", 
                "reason": "Missing card_id or updates"
            })
            return

        # Ephemeral lock
        lock_key = f"card:{card_id}:lock"
        if not r.set(lock_key, user.id, nx=True, ex=5):
            current_lock_owner = r.get(lock_key)
            await self.send_json({
                "event": "CardUpdateFailed", 
                "reason": "locked",
                "locked_by": current_lock_owner.decode() if current_lock_owner else "unknown"
            })
            return

        try:
            card = await sync_to_async(Card.objects.get)(id=card_id, column__board_id=self.board_id)
            old_assignee_id = card.assignee_id

            # Optimistic concurrency check
            if expected_updated_at and str(card.updated_at) != expected_updated_at:
                await self.send_json({
                    "event": "CardUpdateConflict", 
                    "server_card": CardSerializer(card).data
                })
                return

            # Apply updates to allowed fields
            allowed_fields = ['title', 'description', 'assignee_id', 'due_date']
            changes = {}
            
            for field, value in updates.items():
                if field in allowed_fields:
                    old_value = getattr(card, field)
                    if old_value != value:
                        changes[field] = {"old": old_value, "new": value}
                        setattr(card, field, value)

            if changes:
                card.updated_at = timezone.now()
                await sync_to_async(card.save)()

                # Audit log
                await sync_to_async(AuditLog.objects.create)(
                    board_id=self.board_id,
                    user=user,
                    action="CardUpdated",
                    details={"card_id": card_id, "changes": changes},
                )

                # Handle mentions in updated description
                if "description" in updates:
                    await self.process_mentions(card, updates["description"], user)

                # Handle assignee change notifications
                new_assignee_id = updates.get("assignee_id")
                if "assignee_id" in updates and new_assignee_id != old_assignee_id:
                    # Notify old assignee of removal
                    if old_assignee_id and old_assignee_id != user.id:
                        try:
                            old_assignee = await sync_to_async(CustomUser.objects.get)(id=old_assignee_id)
                            await sync_to_async(Notification.objects.create)(
                                user=old_assignee,
                                type="card_unassignment",
                                payload={
                                    "card_id": card_id, 
                                    "board_id": self.board_id,
                                    "title": card.title,
                                    "message": f"You have been unassigned from card: {card.title}"
                                },
                            )
                        except CustomUser.DoesNotExist:
                            pass
                    
                    # Notify new assignee
                    if new_assignee_id and new_assignee_id != user.id:
                        try:
                            new_assignee = await sync_to_async(CustomUser.objects.get)(id=new_assignee_id)
                            await sync_to_async(Notification.objects.create)(
                                user=new_assignee,
                                type="card_assignment",
                                payload={
                                    "card_id": card_id, 
                                    "board_id": self.board_id,
                                    "title": card.title,
                                    "message": f"You have been assigned to card: {card.title}"
                                },
                            )
                        except CustomUser.DoesNotExist:
                            pass

                # Broadcast update
                serialized_card = CardSerializer(card).data
                await self.channel_layer.group_send(
                    self.group_name,
                    {
                        "type": "broadcast_card_updated",
                        "card": serialized_card,
                        "updated_by": user.email,  # Use email instead of username
                        "changes": list(changes.keys())
                    },
                )
            else:
                await self.send_json({
                    "event": "CardUpdateSuccess", 
                    "message": "No changes to apply"
                })

        except Card.DoesNotExist:
            await self.send_json({
                "event": "CardUpdateFailed", 
                "reason": "Card not found"
            })
        except Exception as e:
            print(f"Error updating card: {e}")
            await self.send_json({
                "event": "CardUpdateFailed", 
                "reason": "Internal server error"
            })
        finally:
            r.delete(lock_key)

    async def broadcast_card_updated(self, event):
        await self.send_json({
            "event": "CardUpdated", 
            "card": event["card"],
            "updated_by": event["updated_by"],
            "changes": event["changes"]
        })

    # -------------------------------
    # Mention Processing
    async def process_mentions(self, card, text, user):
        """Process @email mentions in card descriptions"""
        try:
            # Find all @email mentions (more flexible pattern)
            mentions = re.findall(r'@([a-zA-Z0-9._%+-]+@[a-zA-Z0-9.-]+\.[a-zA-Z]{2,})', text)
            
            for email in mentions:
                try:
                    mentioned_user = await sync_to_async(CustomUser.objects.get)(email=email)
                    if mentioned_user.id != user.id:  # Don't notify self
                        await sync_to_async(Notification.objects.create)(
                            user=mentioned_user,
                            type="mention",
                            payload={
                                "card_id": card.id, 
                                "board_id": self.board_id,
                                "mentioned_by": user.id,
                                "title": f"You were mentioned by {user.email}",
                                "message": f"You were mentioned in card: {card.title}"
                            },
                        )
                except CustomUser.DoesNotExist:
                    continue  # Skip invalid emails
        except Exception as e:
            print(f"Error processing mentions: {e}")

    # -------------------------------
    # Notification Broadcasting
    async def send_notification(self, event):
        """Send in-app notification to user"""
        await self.send_json({
            "event": "notification",
            "notification": event["notification"]
        })