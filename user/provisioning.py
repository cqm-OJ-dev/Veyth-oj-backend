import logging
import time

import requests
from django.conf import settings


logger = logging.getLogger(__name__)


def provision_external_user(*, username, email, password, nickname):
    authorization = getattr(settings, 'NOCODB_AUTHORIZATION', '')
    if not authorization:
        logger.warning('Skipping external user provisioning: authorization is not configured.')
        return False

    url = getattr(
        settings,
        'NOCODB_USER_CREATE_URL',
        'https://noco.cqiming.com/api/users:create',
    )
    attempts = max(1, int(getattr(settings, 'NOCODB_CREATE_RETRIES', 3)))
    timeout = max(0.1, float(getattr(settings, 'NOCODB_REQUEST_TIMEOUT', 5)))
    retry_delay = max(0, float(getattr(settings, 'NOCODB_RETRY_DELAY', 0.5)))
    payload = {
        'email': email or '',
        'password': password,
        'confirmPassword': password,
        'nickname': nickname or username,
        'username': username,
        'authenticator': 'basic',
    }

    for attempt in range(1, attempts + 1):
        try:
            response = requests.post(
                url,
                headers={
                    'Authorization': authorization,
                    'Content-Type': 'application/json',
                },
                json=payload,
                timeout=timeout,
            )
            response.raise_for_status()
            return True
        except requests.RequestException as error:
            status_code = getattr(
                getattr(error, 'response', None),
                'status_code',
                None,
            )
            if attempt == attempts:
                logger.warning(
                    'External user provisioning failed after %s attempts '
                    '(username=%s, status=%s, error_type=%s); continuing locally.',
                    attempts,
                    username,
                    status_code or 'unavailable',
                    type(error).__name__,
                )
                return False
            if retry_delay:
                time.sleep(retry_delay * attempt)

    return False
