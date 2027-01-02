"""
What the browser is told when something goes wrong.

Exceptions and the answers of Home Assistant may contain addresses, file paths
or other details of the servers. They are written to the server log only; the
user gets a plain sentence, and the code of the error tells the frontend what
to show. UserError and its subclasses (ValidationError, AccessError) are
written for the user and are kept as they are.
"""
import logging

from odoo.exceptions import UserError

_logger = logging.getLogger(__name__)

NOT_CONNECTED = 'not_connected'
TIMEOUT = 'timeout'
SYSTEM_ERROR = 'system_error'

# Codes of Home Assistant that mean the same to the user
_ALIASES = {
    'invalid_auth': 'unauthorized',
    'service_validation_error': 'rejected',
    'home_assistant_error': 'rejected',
    'unknown_error': 'rejected',
    'invalid_format': 'rejected',
    'not_supported': 'unknown_command',
}


class HAError(Exception):
    """A request to Home Assistant failed. The message is safe to show to the user"""

    def __init__(self, message, code=SYSTEM_ERROR):
        super().__init__(message)
        self.code = code


def error_sentence(env, code):
    """The plain sentence for an error code, in the user's language"""
    messages = {
        NOT_CONNECTED: env._('The WebSocket service is not connected. Please check that it is running.'),
        TIMEOUT: env._('Home Assistant did not answer in time. Please try again.'),
        'unauthorized': env._('Home Assistant does not allow this with the access token that is configured.'),
        'not_found': env._('Home Assistant does not know this item any more. Please synchronize again.'),
        'unknown_command': env._('This Home Assistant does not support this function.'),
        'rejected': env._('Home Assistant did not accept the request. Please check the device in Home Assistant.'),
    }
    return messages.get(_ALIASES.get(code, code)) or env._(
        'An unexpected error occurred. The server log has the details.')


def public_error(env, error, context, logger=None):
    """
    Log an unexpected exception completely and return what the user may see.

    Call it in the ``except`` block: the traceback goes to the log.

    Args:
        env: Odoo environment (for the language)
        error: the exception
        context: what was being done, for the log

    Returns:
        tuple: (sentence, code)
    """
    if isinstance(error, HAError):
        (logger or _logger).warning("%s: %s (%s)", context, error, error.code)
        return str(error), error.code
    if isinstance(error, UserError):
        (logger or _logger).info("%s: %s", context, error)
        return str(error), 'user_error'
    (logger or _logger).error("%s: %s", context, error, exc_info=True)
    return error_sentence(env, SYSTEM_ERROR), SYSTEM_ERROR
