
import logging

from django.conf import settings
from rest_framework.authentication import CSRFCheck
from rest_framework.exceptions import PermissionDenied
from rest_framework_simplejwt.authentication import JWTAuthentication


logger = logging.getLogger("django")


class CookieJWTAuthentication(JWTAuthentication):

    def authenticate(self, request):

        raw_token = request.COOKIES.get(
            settings.JWT_ACCESS_COOKIE_NAME
        )

        # Temporary authentication debugging
        logger.info(
            "JWT Auth | Method: %s | Path: %s | "
            "Access cookie: %s | CSRF cookie: %s",
            request.method,
            request.path,
            bool(raw_token),
            settings.CSRF_COOKIE_NAME in request.COOKIES
        )

        if not raw_token:
            return None

        validated_token = self.get_validated_token(raw_token)

        user = self.get_user(validated_token)

        self.enforce_csrf(request)

        return (user, validated_token)

    def enforce_csrf(self, request):

        check = CSRFCheck(lambda request: None)

        check.process_request(request)

        reason = check.process_view(
            request, None, (), {}
        )

        if reason:
            logger.warning(
                "CSRF validation failed | Path: %s | Reason: %s",
                request.path,
                reason
            )

            raise PermissionDenied(
                f"CSRF Failed: {reason}"
            )
