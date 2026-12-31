from .models import Address
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated, IsAdminUser
from rest_framework.response import Response
from rest_framework.views import APIView
from django.contrib.auth import get_user_model
from django.db.models import Q
from .serializers import (
    RegisterSerializer,
    LoginSerializer,
    AddressSerializer,
    ProfileUpdateSerializer,
    AdminUserSerializer,
    AdminUserStatusSerializer,
)
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from django.middleware.csrf import get_token
from django.utils.decorators import method_decorator
from django.views.decorators.csrf import csrf_protect
from django.conf import settings
from rest_framework_simplejwt.serializers import TokenRefreshSerializer

User = get_user_model()


class CSRFTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    def get(self, request):
        csrf_token = get_token(request)

        return Response({
            "csrfToken": csrf_token
        })

@method_decorator(csrf_protect, name="dispatch")
class RegisterView(APIView):
    permission_classes = [AllowAny]
    def post(self, request):
        serializer = RegisterSerializer(
            data=request.data
        )
        serializer.is_valid(
            raise_exception=True
        )
        user = serializer.save()
        return Response(
            {
                "message": "Registered successfully",
                "id": user.id,
                "email": user.email,
            },
            status=status.HTTP_201_CREATED
        )

@method_decorator(csrf_protect,name='dispatch')
class LoginView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]
    throttle_scope = "login_attempt"
    def post(self,request):
        serializer=LoginSerializer(
            data=request.data
        )
        serializer.is_valid(
            raise_exception=True
        )
        data=serializer.validated_data
        access=data['access_token']
        refresh=data['refresh_token']

        response= Response(
            {
                'message': "Logged in Successfully.",
            },
           status=status.HTTP_200_OK
        )
        response.set_cookie(
            key=settings.JWT_ACCESS_COOKIE_NAME,
            value=str(access),
            httponly=True,
            secure=settings.JWT_COOKIE_SECURE,
            samesite=settings.JWT_COOKIE_SAMESITE,
            max_age=int(
    settings.SIMPLE_JWT["ACCESS_TOKEN_LIFETIME"].total_seconds()
    ),
            path=settings.JWT_ACCESS_COOKIE_PATH
        )
        response.set_cookie(
            key=settings.JWT_REFRESH_COOKIE_NAME,
            value=str(refresh),
            httponly=True,
            secure=settings.JWT_COOKIE_SECURE,
            samesite=settings.JWT_COOKIE_SAMESITE,
            max_age=int(
                settings.SIMPLE_JWT[
                    "REFRESH_TOKEN_LIFETIME"
                ].total_seconds()
            ),
            path=settings.JWT_REFRESH_COOKIE_PATH
        )
        return response



@method_decorator(csrf_protect, name="dispatch")
class RefreshTokenView(APIView):
    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        refresh_token = request.COOKIES.get(
            settings.JWT_REFRESH_COOKIE_NAME
        )

        if not refresh_token:
            return Response(
                {"message": "Refresh token not found"},
                status=status.HTTP_401_UNAUTHORIZED
            )

        serializer = TokenRefreshSerializer(
            data={"refresh": refresh_token}
        )

        try:
            serializer.is_valid(raise_exception=True)
        except TokenError:
            return Response(
                {"message": "Refresh token is invalid or expired."},
                status=status.HTTP_401_UNAUTHORIZED
            )

        access = serializer.validated_data["access"]
        refresh = serializer.validated_data["refresh"]

        response = Response(
            {
                "message": "Token refreshed successfully."
            },
            status=status.HTTP_200_OK
        )

        response.set_cookie(
            key=settings.JWT_ACCESS_COOKIE_NAME,
            value=str(access),
            httponly=True,
            secure=settings.JWT_COOKIE_SECURE,
            samesite=settings.JWT_COOKIE_SAMESITE,
            max_age=int(
                settings.SIMPLE_JWT[
                    "ACCESS_TOKEN_LIFETIME"
                ].total_seconds()
            ),
            path=settings.JWT_ACCESS_COOKIE_PATH
        )

        response.set_cookie(
            key=settings.JWT_REFRESH_COOKIE_NAME,
            value=str(refresh),
            httponly=True,
            secure=settings.JWT_COOKIE_SECURE,
            samesite=settings.JWT_COOKIE_SAMESITE,
            max_age=int(
                settings.SIMPLE_JWT[
                    "REFRESH_TOKEN_LIFETIME"
                ].total_seconds()
            ),
            path=settings.JWT_REFRESH_COOKIE_PATH
        )

        return response



class Meview(APIView):
    permission_classes = [IsAuthenticated]
    def get(self,request):
        user=request.user
        return Response(
            {
                'message': "Here is your details.",
                'first_name':user.first_name,
                'last_name':user.last_name,
                'email': user.email,
                'phone': user.phone
            },
            status=status.HTTP_200_OK
        )

    def patch(self, request):
        serializer = ProfileUpdateSerializer(
            request.user,
            data=request.data,
            partial=True
        )

        serializer.is_valid(raise_exception=True)

        serializer.save()

        return Response(
            {
                "message": "Profile updated successfully.",
                "user": serializer.data
            },
            status=status.HTTP_200_OK
        )

@method_decorator(csrf_protect, name="dispatch")
class LogoutView(APIView):

    authentication_classes = []
    permission_classes = [AllowAny]

    def post(self, request):
        refresh_token = request.COOKIES.get(
            settings.JWT_REFRESH_COOKIE_NAME
        )
        if refresh_token:
            try:
                token = RefreshToken(refresh_token)
                token.blacklist()
            except TokenError:
                pass
        response = Response(
            {"message": "Logged out successfully."},
            status=status.HTTP_200_OK
        )
        response.delete_cookie(
            settings.JWT_ACCESS_COOKIE_NAME,
            path=settings.JWT_ACCESS_COOKIE_PATH,
            samesite=settings.JWT_COOKIE_SAMESITE
        )

        response.delete_cookie(
            settings.JWT_REFRESH_COOKIE_NAME,
            path=settings.JWT_REFRESH_COOKIE_PATH,
            samesite=settings.JWT_COOKIE_SAMESITE
        )
        return response

class AdminTestView(APIView):
    permission_classes = [IsAdminUser]
    def get(self,request):
       return Response(
           {
               "Admin access granted."
           },
           status=status.HTTP_200_OK
       )


class AdminUserListView(APIView):
    permission_classes = [IsAdminUser]

    def get(self, request):
        users = User.objects.filter(is_staff=False).order_by("-date_joined")
        search = request.query_params.get("search", "").strip()
        if search:
            users = users.filter(
                Q(email__icontains=search)
                | Q(first_name__icontains=search)
                | Q(last_name__icontains=search)
                | Q(phone__icontains=search)
            )
        return Response(AdminUserSerializer(users, many=True).data)


class AdminUserDetailView(APIView):
    permission_classes = [IsAdminUser]

    def patch(self, request, user_id):
        try:
            user = User.objects.get(id=user_id, is_staff=False)
        except User.DoesNotExist:
            return Response(
                {"detail": "Customer not found."},
                status=status.HTTP_404_NOT_FOUND,
            )
        serializer = AdminUserStatusSerializer(
            user,
            data=request.data,
            partial=True,
        )
        serializer.is_valid(raise_exception=True)
        serializer.save()
        return Response(AdminUserSerializer(user).data)


class AddressView(APIView):
    permission_classes = [IsAuthenticated]
    def get(self,request,):
        user=request.user
        address=AddressSerializer(user.addresses.all(),many=True)
        return Response(
            {
                'message':'Your Address.',
                'address':address.data
            },
            status=status.HTTP_200_OK
        )
    def post(self,request):
        data=request.data
        serializer=AddressSerializer(data=data,context={'request': request})
        if not serializer.is_valid():

            return Response(
                {
                    'message':'Unable to save address',
                    'error':serializer.errors
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        serializer.save()

        return Response(
            {
                'message':'Address saved successfully.'
            },
            status=status.HTTP_201_CREATED
        )
    def patch(self,request,address_id):
        user=request.user
        try:
            address = user.addresses.get(id=address_id)
        except Address.DoesNotExist:
            return Response(
                {
                    'message': 'Address not found'
                },
                status=status.HTTP_404_NOT_FOUND
            )
        address_update=request.data
        serializer=AddressSerializer(instance=address,data=address_update,partial=True,context={'request': request})
        if not serializer.is_valid():
            return Response(
                {
                    'message':"Failed to update address",
                    'Error':serializer.errors,
                },
                status=status.HTTP_400_BAD_REQUEST
            )
        serializer.save()
        return Response(
            {
                'message':"Address updated successfully"
            },
            status=status.HTTP_200_OK
        )

    def delete(self,request,address_id):
        user=request.user
        try:
            address=user.addresses.get(id=address_id)
        except Address.DoesNotExist:
            return Response(
                {
                    'message': 'Address not found'
                },
                status=status.HTTP_404_NOT_FOUND
            )
        address.delete()
        return Response(
            status=status.HTTP_204_NO_CONTENT
        )
