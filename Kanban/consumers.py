import json
from channels.generic.websocket import AsyncWebsocketConsumer
from channels.db import database_sync_to_async
from .models import Card, Column, Board, AuditLog
from django.contrib.auth.models import User


class BoardConsumer(AsyncWebsocketConsumer):
    async def connect(self):
        self.board_id = self.scope["url_route"]["kwargs"]["board_id"]
        self.group_name = f"board_{self.board_id}"

        # Join board group
        await self.channel_layer.group_add(self.group_name, self.channel_name)
        await self.accept()

    async def disconnect(self, close_code):
        # Leave group
        await self.channel_layer.group_discard(self.group_name, self.channel_name)

    async def receive(self, text_data):
        data = json.loads(text_data)
        action = data.get("action")

        if action == "move_card":
            card_id = data["card_id"]
            new_column_id = data["new_column_id"]

            await self.move_card(card_id, new_column_id)

            # Broadcast update
            await self.channel_layer.group_send(
                self.group_name,
                {
                    "type": "board_update",
                    "event": "CardMoved",
                    "card_id": card_id,
                    "new_column_id": new_column_id,
                }
            )

    async def board_update(self, event):
        # Send update to WebSocket client
        await self.send(text_data=json.dumps(event))

    @database_sync_to_async
    def move_card(self, card_id, new_column_id):
        card = Card.objects.get(id=card_id)
        card.column_id = new_column_id
        card.save()

        # Save to audit log
        AuditLog.objects.create(
            board=card.column.board,
            user=None,  # You can fetch from self.scope["user"] if auth is enabled
            action="CardMoved",
            details={"card_id": card_id, "new_column_id": new_column_id},
        )
