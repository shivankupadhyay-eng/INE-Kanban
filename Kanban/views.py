from rest_framework import generics, status, viewsets
from rest_framework.response import Response
from rest_framework.permissions import IsAuthenticated
from .models import Board, Column, Card, AuditLog
from .serializers import BoardSerializer, ColumnSerializer, CardSerializer, AuditLogSerializer
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework.views import APIView
from django.contrib.auth import get_user_model

User = get_user_model()

class GetOrCreateUserAPIView(APIView):
    authentication_classes = []  # disable global auth for signup/login
    permission_classes = []       # allow anyone

    def post(self, request):
        email = request.data.get("email")
        password = request.data.get("password")

        if not email or not password:
            return Response({"error": "Email and password are required"},
                            status=status.HTTP_400_BAD_REQUEST)

        # get or create user
        user, created = User.objects.get_or_create(email=email)

        if created:
            # set password if new user
            user.set_password(password)
            user.save()
        else:
            # check password if existing user
            if not user.check_password(password):
                return Response({"error": "Invalid credentials"},
                                status=status.HTTP_401_UNAUTHORIZED)

        # generate JWT tokens
        refresh = RefreshToken.for_user(user)
        return Response({
            "user": {
                "id": user.id,
                "email": user.email,
            },
            "tokens": {
                "refresh": str(refresh),
                "access": str(refresh.access_token),
            },
            "created": created  # tells if it's signup (True) or login (False)
        }, status=status.HTTP_200_OK)

# Board APIs
class BoardViewSet(viewsets.ModelViewSet):
    queryset = Board.objects.all()
    serializer_class = BoardSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        board = serializer.save(owner=self.request.user)
        AuditLog.objects.create(board=board, user=self.request.user, action="BoardCreated", details={"title": board.title})


# Column APIs
class ColumnViewSet(viewsets.ModelViewSet):
    queryset = Column.objects.all()
    serializer_class = ColumnSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        column = serializer.save()
        AuditLog.objects.create(board=column.board, user=self.request.user, action="ColumnCreated", details={"title": column.title})


# Card APIs
class CardViewSet(viewsets.ModelViewSet):
    queryset = Card.objects.all()
    serializer_class = CardSerializer
    permission_classes = [IsAuthenticated]

    def perform_create(self, serializer):
        card = serializer.save()
        AuditLog.objects.create(board=card.column.board, user=self.request.user, action="CardCreated", details={"title": card.title})

    def perform_update(self, serializer):
        card = serializer.save()
        AuditLog.objects.create(board=card.column.board, user=self.request.user, action="CardUpdated", details={"id": card.id})

    def perform_destroy(self, instance):
        AuditLog.objects.create(board=instance.column.board, user=self.request.user, action="CardDeleted", details={"id": instance.id})
        instance.delete()


# Audit Logs
class AuditLogListView(generics.ListAPIView):
    serializer_class = AuditLogSerializer
    permission_classes = [IsAuthenticated]

    def get_queryset(self):
        board_id = self.kwargs["board_id"]
        return AuditLog.objects.filter(board_id=board_id).order_by("-timestamp")
